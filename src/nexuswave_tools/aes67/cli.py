"""NEXUSWAVE-TOOLS - the `aes67` commands: write a description, send, receive, announce and find streams.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import argparse
import math
import random
import time
import wave
from collections.abc import Iterator
from pathlib import Path

from nexuswave_tools.aes67 import net, rtp, sap, sdp, switches
from nexuswave_tools.aes67.receiver import JitterBuffer

PACKET_TIMES_MS = (0.125, 0.25, 0.333, 1.0, 4.0)
ANNOUNCE_EVERY_S = 30.0


class UsageError(ValueError):
    pass


def frames_per_packet(rate: int, ptime_ms: float) -> int:
    return max(1, round(rate * ptime_ms / 1000.0))


def tone(rate: int, channels: int, bits: int, frames: int, hz: float = 1000.0) -> Iterator[list[int]]:
    """Blocks of a tone at half scale in every channel, without end."""
    top = (1 << (bits - 1)) - 1
    index = 0
    while True:
        block: list[int] = []
        for n in range(index, index + frames):
            block += [round(0.5 * math.sin(2 * math.pi * hz * n / rate) * top)] * channels
        index += frames
        yield block


def wav_blocks(path: Path, rate: int, channels: int, bits: int, frames: int) -> Iterator[list[int]]:
    """Blocks of a WAV file of the same rate and channels, 16 or 24 bits; nothing is converted but the width."""
    with wave.open(str(path), "rb") as audio:
        width = audio.getsampwidth()
        if audio.getframerate() != rate or audio.getnchannels() != channels or width not in (2, 3):
            raise UsageError(f"{path}: it must be {rate} Hz, {channels} channels, 16 or 24 bits")
        shift = bits - 8 * width
        while data := audio.readframes(frames):
            samples = [int.from_bytes(data[at:at + width], "little", signed=True)
                       for at in range(0, len(data), width)]
            yield [value << shift if shift >= 0 else value >> -shift for value in samples]


def stream_of(args: argparse.Namespace) -> sdp.Stream:
    stream = sdp.Stream(net.destination(args.address), args.port, args.payload_type, args.bits, args.rate,
                        args.channels, args.ptime, args.name)
    if not (1024 <= args.port <= 65535 and 96 <= args.payload_type <= 127 and 1 <= args.channels <= 8):
        raise UsageError("port 1024 to 65535, payload type 96 to 127 and 1 to 8 channels")
    size = frames_per_packet(args.rate, args.ptime) * args.channels * args.bits // 8
    if size > rtp.MAX_SENT_PAYLOAD:
        raise UsageError(f"packets of {size} bytes do not fit: use a shorter packet time or fewer channels")
    return stream


def allowed(args: argparse.Namespace, *names: str) -> None:
    for name in names:
        if not args.on[name]:
            raise UsageError(f"{name} is off: turn it on with `aes67 switches {name}=on`")


def send(args: argparse.Namespace) -> int:
    stream = stream_of(args)
    allowed(args, "send", *(["announce"] if args.announce else []),
            *(["multicast"] if net.is_group(stream.connection) else []))
    frames = frames_per_packet(stream.rate, args.ptime)
    blocks = (wav_blocks(args.wav, stream.rate, stream.channels, stream.bits, frames) if args.wav
              else tone(stream.rate, stream.channels, stream.bits, frames))
    description = sdp.build(stream, args.interface, ttl=args.ttl)
    ssrc, sequence, stamp = random.getrandbits(32), random.getrandbits(16), random.getrandbits(32)
    count = int(args.seconds * stream.rate / frames)
    sent = 0
    with (net.sender(args.interface, args.ttl, args.on["dscp"]) as media,
          net.sender(args.interface, args.ttl, False) as announcer):
        def announce(deletion: bool = False) -> None:
            if args.announce:
                announcer.sendto(sap.build(description, args.interface, deletion), (args.sap_group, sap.PORT))

        start = time.monotonic()
        next_announce = start
        try:
            for block in blocks:
                if sent >= count:
                    break
                if time.monotonic() >= next_announce:
                    announce()
                    next_announce += ANNOUNCE_EVERY_S
                packet = rtp.Packet(stream.payload_type, sequence + sent, stamp + sent * frames, ssrc,
                                    rtp.encode(block, stream.bits))
                media.sendto(rtp.pack(packet), (stream.connection, stream.port))
                sent += 1
                time.sleep(max(0.0, start + sent * frames / stream.rate - time.monotonic()))
        finally:
            announce(deletion=True)
    print(f"sent {sent} packets of {frames} frames to {stream.connection}:{stream.port}")
    return 0


def receive(args: argparse.Namespace) -> int:
    if args.sdp.stat().st_size > sdp.MAX_BYTES:
        raise UsageError(f"{args.sdp}: too long for a description")
    stream = sdp.parse(args.sdp.read_text(encoding="utf-8", errors="replace"))
    if stream is None or stream.port < 1024:
        raise UsageError(f"{args.sdp}: not a description this receiver can take")
    allowed(args, "receive", *(["multicast"] if net.is_group(stream.connection) else []))
    buffer = JitterBuffer(stream.payload_type, stream.bits, stream.rate, stream.channels, args.depth,
                          args.on["reorder"], args.on["fill_losses"], args.on["statistics"])
    output = None
    with net.receiver(stream.connection, stream.port, args.interface) as sock:
        if args.wav:
            output = wave.open(str(args.wav), "wb")
            output.setnchannels(stream.channels)
            output.setsampwidth(stream.bits // 8)
            output.setframerate(stream.rate)

        def write(samples: list[int]) -> None:
            if output is not None and samples:
                output.writeframes(b"".join(value.to_bytes(stream.bits // 8, "little", signed=True)
                                            for value in samples))

        print(f"listening on {stream.connection}:{stream.port}; clock reference of the sender: "
              f"{stream.ts_refclk or 'not given'} (not followed)", flush=True)
        end = time.monotonic() + args.seconds
        try:
            while (left := end - time.monotonic()) > 0:
                quiet = args.idle > 0 and buffer.stats.received > 0
                sock.settimeout(min(left, args.idle) if quiet else left)
                try:
                    data = sock.recv(rtp.MAX_DATAGRAM + 1)
                except TimeoutError:
                    break
                write(buffer.push(data, time.monotonic()))
            write(buffer.flush())
        finally:
            if output is not None:
                output.close()
    stats = buffer.stats
    drift = buffer.drift_ppm()
    print(f"received={stats.received} lost={stats.lost} reordered={stats.reordered} duplicates={stats.duplicates} "
          f"late={stats.late} rejected={stats.rejected} restarts={stats.restarts} silent_frames={stats.silent_frames} "
          f"jitter_us={stats.jitter_us:.0f} drift_ppm={'n/a' if drift is None else f'{drift:.1f}'}")
    return 0 if stats.received else 1


def describe(args: argparse.Namespace) -> int:
    print(sdp.build(stream_of(args), net.local_host(args.interface), ttl=args.ttl), end="")
    return 0


def discover(args: argparse.Namespace) -> int:
    allowed(args, "discover", "multicast")
    found: dict[tuple[str, int], str] = {}
    with net.receiver(args.sap_group, sap.PORT, args.interface) as sock:
        end = time.monotonic() + args.seconds
        while (left := end - time.monotonic()) > 0 and len(found) < 256:
            sock.settimeout(left)
            try:
                data = sock.recv(sap.MAX_BYTES + 1)
            except TimeoutError:
                break
            announcement = sap.parse(data)
            if announcement is None:
                continue
            key = (announcement.origin, announcement.identifier)
            stream = sdp.parse(announcement.sdp)
            if announcement.deletion:
                found.pop(key, None)
            elif stream is not None:
                found[key] = (f"{stream.name}: {stream.connection}:{stream.port} L{stream.bits}/{stream.rate}/"
                              f"{stream.channels} from {announcement.origin}")
    for line in found.values():
        print(line)
    print(f"{len(found)} streams announced")
    return 0


def add_commands(commands: argparse._SubParsersAction) -> None:
    group = commands.add_parser("aes67", help="audio over RTP in the form of AES67 (without PTP)")
    group.add_argument("--config", type=Path, help="file of the switches (default config/aes67.json, or "
                                                   "NEXUSWAVE_AES67_CONFIG)")
    actions = group.add_subparsers(dest="action", required=True)
    switch = actions.add_parser("switches", help="show the switches of the features, or turn them on and off")
    switch.add_argument("orders", nargs="*", metavar="NAME=on|off")
    for name, text in (("sdp", "print the description of a stream"), ("send", "send a tone or a WAV file")):
        action = actions.add_parser(name, help=text)
        action.add_argument("address", help="multicast group of 239.0.0.0/8 or address of the receiver")
        action.add_argument("--port", type=int, default=5004)
        action.add_argument("--payload-type", type=int, default=96)
        action.add_argument("--bits", type=int, choices=(16, 24), default=24)
        action.add_argument("--rate", type=int, choices=(44100, 48000, 96000), default=48000)
        action.add_argument("--channels", type=int, default=2)
        action.add_argument("--ptime", type=float, choices=PACKET_TIMES_MS, default=1.0, help="milliseconds")
        action.add_argument("--name", default="NEXUSWAVE")
        action.add_argument("--interface", default="127.0.0.1", help="address of the interface to send from")
        action.add_argument("--ttl", type=int, choices=range(1, 33), default=1, metavar="1..32")
        if name == "send":
            action.add_argument("--seconds", type=float, default=10.0)
            action.add_argument("--wav", type=Path)
            action.add_argument("--announce", action="store_true", help="announce the stream with SAP while sending")
            action.add_argument("--sap-group", default=sap.GROUP)
    hear = actions.add_parser("receive", help="receive the stream of a description and count what came")
    hear.add_argument("sdp", type=Path)
    hear.add_argument("--interface", default="127.0.0.1", help="address of the interface to join a group on")
    hear.add_argument("--seconds", type=float, default=10.0, help="longest time to listen")
    hear.add_argument("--idle", type=float, default=0.0, help="stop after this long without packets; 0: never")
    hear.add_argument("--depth", type=int, default=60, help="packets to wait for a missing one")
    hear.add_argument("--wav", type=Path)
    find = actions.add_parser("discover", help="list the streams announced with SAP")
    find.add_argument("--interface", default="127.0.0.1")
    find.add_argument("--seconds", type=float, default=35.0)
    find.add_argument("--sap-group", default=sap.GROUP)


def show_switches(args: argparse.Namespace) -> int:
    for name, state in switches.change(args.file, args.orders).items():
        print(f"{name:12} {'on' if state else 'off'}")
    return 0


def run(args: argparse.Namespace) -> int:
    handler = {"sdp": describe, "send": send, "receive": receive, "discover": discover,
               "switches": show_switches}[args.action]
    try:
        args.file = args.config or switches.default_file()
        if args.action != "switches":
            args.on = switches.load(args.file)
        if getattr(args, "seconds", 1.0) <= 0 or getattr(args, "seconds", 1.0) > 86400:
            raise UsageError("seconds above 0 and at most a day")
        if hasattr(args, "sap_group") and not net.is_group(args.sap_group):
            raise UsageError("the announcement group must be of 239.0.0.0/8")
        return handler(args)
    except (ValueError, OSError, wave.Error, EOFError) as error:
        print(f"AES67=FAIL {error}")
        return 1
    except KeyboardInterrupt:
        return 130
