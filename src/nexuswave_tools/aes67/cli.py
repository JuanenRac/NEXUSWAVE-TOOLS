"""NEXUSWAVE-TOOLS - the `aes67` commands: write a description, send, receive, announce and find streams.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import argparse
import math
import random
import select
import time
import wave
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

from nexuswave_tools.aes67 import net, ptp, rtcp, rtp, sap, sdp, switches
from nexuswave_tools.aes67.receiver import JitterBuffer
from nexuswave_tools.aes67.resample import Resampler

PACKET_TIMES_MS = (0.125, 0.25, 0.333, 1.0, 4.0)
ANNOUNCE_EVERY_S = 30.0
REPORT_EVERY_S = 5.0
NAME = "nexuswave-tools"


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
    if args.dup:
        stream = replace(stream, second=(net.destination(args.dup), args.dup_port or args.port))
        if stream.second == (stream.connection, stream.port):
            raise UsageError("the second path needs another address or port")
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


def wait_until(due: float, clock, fine: bool) -> None:
    """Sleeps until clock() reaches due. With `fine`, for packets closer than the sleep of the system, the last part is
    waited busy."""
    while (left := due - clock()) > 0:
        if not fine or left > 0.002:
            time.sleep(min(1.0, left - 0.001 if fine else left))


def start_clock(args: argparse.Namespace) -> ptp.Clock:
    clock = ptp.Clock(args.ptp_role, args.interface, args.ptp_domain, args.ptp_port)
    if not clock.wait(args.ptp_wait):
        clock.close()
        raise UsageError(f"no PTP grandmaster heard in {args.ptp_wait:g} s")
    return clock


def send(args: argparse.Namespace) -> int:
    stream = stream_of(args)
    targets = [(stream.connection, stream.port, args.interface)]
    if stream.second:
        targets.append((*stream.second, args.dup_interface or args.interface))
    allowed(args, "send", *(["announce"] if args.announce else []), *(["rtcp"] if args.rtcp else []),
            *(["ptp"] if args.ptp else []), *(["redundancy"] if stream.second else []),
            *(["multicast"] if any(net.is_group(address) for address, _, _ in targets) else []))
    frames = frames_per_packet(stream.rate, args.ptime)
    if args.rtcp and (stream.port > 65534 or (stream.second or (None, 0))[1] == stream.port + 1):
        raise UsageError("RTCP uses the port above the one of the stream: it must exist and be free")
    blocks = (wav_blocks(args.wav, stream.rate, stream.channels, stream.bits, frames) if args.wav
              else tone(stream.rate, stream.channels, stream.bits, frames))
    ssrc, sequence = random.getrandbits(32), random.getrandbits(16)
    count = int(args.seconds * stream.rate / frames)
    opened: list = []
    sent = octets = answers = 0
    try:
        media = []
        for address, port, interface in targets:
            opened.append(net.sender(interface, args.ttl, args.on["dscp"]))
            media.append((opened[-1], (address, port)))
        announcer = net.sender(args.interface, args.ttl, False)
        opened.append(announcer)
        control = None
        if args.rtcp:
            control = net.sender(args.interface, args.ttl, False)
            opened.append(control)
            control.bind((args.interface, 0))
        clock = start_clock(args) if args.ptp else None
        if clock:
            opened.append(clock)
            # The timestamps are the common clock in units of the sample rate (mediaclk:direct=0).
            seconds = lambda: clock.now_or_last() / 1e9
            stream = replace(stream, ts_refclk=clock.reference(), mediaclk="direct=0")
            start = seconds()
            stamp = int(start * stream.rate)
        else:
            seconds = time.monotonic
            start, stamp = seconds(), random.getrandbits(32)
        description = sdp.build(stream, args.interface, ttl=args.ttl)
        if args.save_sdp:
            args.save_sdp.write_bytes(description.encode())

        def announce(deletion: bool = False) -> None:
            if args.announce:
                announcer.sendto(sap.build(description, args.interface, deletion), (args.sap_group, sap.PORT))

        next_announce = next_report = start
        try:
            for block in blocks:
                if sent >= count:
                    break
                now = seconds()
                if now >= next_announce:
                    announce()
                    next_announce += ANNOUNCE_EVERY_S * random.uniform(0.9, 1.1)
                if control and now >= next_report:
                    control.sendto(rtcp.sender_report(ssrc, time.time(), stamp + sent * frames, sent, octets, NAME),
                                   (stream.connection, stream.port + 1))
                    next_report += REPORT_EVERY_S
                packet = rtp.pack(rtp.Packet(stream.payload_type, sequence + sent, stamp + sent * frames, ssrc,
                                             rtp.encode(block, stream.bits)))
                for sock, target in media:
                    sock.sendto(packet, target)
                sent += 1
                octets += len(packet) - rtp.HEADER.size
                if control and select.select([control], [], [], 0)[0]:
                    try:
                        answer = rtcp.parse(control.recv(rtcp.MAX_BYTES + 1))
                    except ConnectionError:
                        answer = None  # Windows tells here that nobody took an earlier report
                    if answer and answer.kind == rtcp.RECEIVER and answer.source == ssrc:
                        answers += 1
                        print(f"receiver report: lost={answer.lost} fraction={answer.fraction_lost}/256 "
                              f"jitter={answer.jitter}")
                wait_until(start + sent * frames / stream.rate, seconds, args.ptime < 1.0)
        finally:
            announce(deletion=True)
    finally:
        for item in reversed(opened):
            item.close()
    print(f"sent {sent} packets of {frames} frames to {stream.connection}:{stream.port}"
          + (f" and {stream.second[0]}:{stream.second[1]}" if stream.second else "")
          + (f"; {answers} receiver reports" if args.rtcp else ""))
    return 0


def receive(args: argparse.Namespace) -> int:
    if args.sdp.stat().st_size > sdp.MAX_BYTES:
        raise UsageError(f"{args.sdp}: too long for a description")
    stream = sdp.parse(args.sdp.read_text(encoding="utf-8", errors="replace"))
    if stream is None or stream.port < 1024:
        raise UsageError(f"{args.sdp}: not a description this receiver can take")
    paths = [(stream.connection, stream.port, args.interface)]
    if stream.second and args.on["redundancy"]:
        paths.append((*stream.second, args.dup_interface or args.interface))
    allowed(args, "receive", *(["rtcp"] if args.rtcp else []), *(["ptp"] if args.ptp else []),
            *(["link_offset"] if args.link_offset else []),
            *(["multicast"] if any(net.is_group(address) for address, _, _ in paths) else []))
    if args.rtcp and (stream.port > 65534 or (stream.second or (None, 0))[1] == stream.port + 1):
        raise UsageError("RTCP uses the port above the one of the stream: it must exist and be free")
    if args.link_offset and not (args.ptp and stream.mediaclk == "direct=0"):
        raise UsageError("a link offset needs --ptp and a sender whose timestamps are the PTP clock (mediaclk:direct=0)")
    buffer = JitterBuffer(stream.payload_type, stream.bits, stream.rate, stream.channels, args.depth,
                          args.on["reorder"], args.on["fill_losses"], args.on["statistics"])
    resampler = Resampler(stream.channels, stream.bits) if args.on["drift_correction"] else None
    opened: list = []
    output = None
    beyond = 0
    latency: list[float] = []
    try:
        sockets = []
        for address, port, interface in paths:
            sockets.append(net.receiver(address, port, interface))
            opened.append(sockets[-1])
        control = None
        if args.rtcp:
            control = net.receiver(stream.connection, stream.port + 1, args.interface)
            opened.append(control)
        clock = start_clock(args) if args.ptp else None
        if clock:
            opened.append(clock)
        if args.wav:
            output = wave.open(str(args.wav), "wb")
            output.setnchannels(stream.channels)
            output.setsampwidth(stream.bits // 8)
            output.setframerate(stream.rate)

        def write(samples: list[int], last: bool = False) -> None:
            if resampler:
                drift = buffer.drift_ppm()
                if drift is not None:
                    resampler.set_drift(drift)
                samples = resampler.process(samples) + (resampler.flush() if last else [])
            if output is not None and samples:
                output.writeframes(b"".join(value.to_bytes(stream.bits // 8, "little", signed=True)
                                            for value in samples))

        print(f"listening on {stream.connection}:{stream.port}{' and a second path' if len(paths) > 1 else ''}; clock "
              f"reference of the sender: {stream.ts_refclk or 'not given'} "
              f"({'PTP followed here' if clock else 'not followed'})", flush=True)
        end = time.monotonic() + args.seconds
        report = None  # (the sender report, when it came, from where)
        next_report = 0.0
        lost_before = expected_before = 0
        watched = sockets + ([control] if control else [])
        while (left := end - time.monotonic()) > 0:
            quiet = args.idle > 0 and buffer.stats.received > 0
            ready = select.select(watched, [], [], min(left, args.idle) if quiet else left)[0]
            if not ready:
                break
            for sock in ready:
                if sock is control:
                    data, sender = sock.recvfrom(rtcp.MAX_BYTES + 1)
                    seen = rtcp.parse(data)
                    if seen and seen.kind == rtcp.SENDER:
                        report = (seen, time.monotonic(), sender)
                    continue
                data = sock.recv(rtp.MAX_DATAGRAM + 1)
                arrival = time.monotonic()
                if args.link_offset and (now := clock.now()) is not None and (packet := rtp.parse(data)):
                    ticks = (now * stream.rate // 1_000_000_000 - packet.timestamp + 0x80000000) & 0xFFFFFFFF
                    late_ms = (ticks - 0x80000000) * 1000 / stream.rate
                    latency = [min([late_ms, *latency[:1]]), max([late_ms, *latency[1:]])]
                    beyond += late_ms > args.link_offset
                write(buffer.push(data, arrival, sockets.index(sock)))
            if report and time.monotonic() >= next_report:
                next_report = time.monotonic() + REPORT_EVERY_S
                stats = buffer.stats
                expected = stats.received + stats.lost
                fraction = (stats.lost - lost_before) * 256 // max(1, expected - expected_before)
                lost_before, expected_before = stats.lost, expected
                seen, came, sender = report
                control.sendto(rtcp.receiver_report(
                    0x4E585754, seen.ssrc, stats.lost, fraction, buffer.source()[1],
                    int(stats.jitter_us * stream.rate / 1e6), seen.ntp_middle,
                    int((time.monotonic() - came) * 65536), NAME), sender)
        write(buffer.flush(), last=True)
    finally:
        if output is not None:
            output.close()
        for item in reversed(opened):
            item.close()
    stats = buffer.stats
    drift = buffer.drift_ppm()
    print(f"received={stats.received} lost={stats.lost} reordered={stats.reordered} duplicates={stats.duplicates} "
          f"late={stats.late} rejected={stats.rejected} restarts={stats.restarts} silent_frames={stats.silent_frames} "
          f"jitter_us={stats.jitter_us:.0f} drift_ppm={'n/a' if drift is None else f'{drift:.1f}'}")
    if len(paths) > 1:
        print(f"path_a={buffer.by_path[0]} path_b={buffer.by_path[1]} redundant={stats.redundant}")
    if latency:
        print(f"link_offset_ms={args.link_offset:g} latency_ms={latency[0]:.1f}..{latency[1]:.1f} beyond={beyond}")
    return 0 if stats.received else 1


def run_clock(args: argparse.Namespace) -> int:
    allowed(args, "ptp", "multicast")
    with ptp.Clock(args.ptp_role, args.interface, args.ptp_domain, args.ptp_port) as clock:
        end = time.monotonic() + args.seconds
        while (left := end - time.monotonic()) > 0:
            time.sleep(min(1.0, left))
            if args.ptp_role == "follower":
                follower = clock.follower
                print(f"{'locked' if clock.now() is not None else 'searching'} offset_ns={follower.offset_ns} "
                      f"delay_ns={follower.delay_ns} exchanges={follower.exchanges}", flush=True)
        locked = clock.now() is not None
    return 0 if locked else 1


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
            if announcement is not None and args.save and not announcement.deletion and len(found) < 256:
                args.save.mkdir(parents=True, exist_ok=True)
                (args.save / f"session-{announcement.identifier}.sdp").write_bytes(announcement.sdp.encode())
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


def add_clock(action: argparse.ArgumentParser) -> None:
    action.add_argument("--ptp-role", choices=("follower", "leader"), default="follower")
    action.add_argument("--ptp-domain", type=int, default=0)
    action.add_argument("--ptp-port", type=int, default=ptp.EVENT_PORT, help="event port; general messages use the next")
    action.add_argument("--ptp-wait", type=float, default=10.0, help="longest wait for a grandmaster, in seconds")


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
        action.add_argument("--dup", help="second destination that carries the same packets (ST 2022-7 style)")
        action.add_argument("--dup-port", type=int, default=0)
        if name == "send":
            action.add_argument("--dup-interface", help="address of the interface of the second path")
            action.add_argument("--rtcp", action="store_true", help="send sender reports to the port + 1")
            action.add_argument("--ptp", action="store_true", help="take the timestamps from a PTP clock")
            action.add_argument("--save-sdp", type=Path, help="write the description of what is sent")
            add_clock(action)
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
    hear.add_argument("--dup-interface", help="address of the interface of the second path")
    hear.add_argument("--rtcp", action="store_true", help="answer the sender reports of the port + 1")
    hear.add_argument("--ptp", action="store_true", help="follow the PTP clock")
    hear.add_argument("--link-offset", type=float, default=0.0, metavar="MS",
                      help="count the packets that arrive later than this after their timestamp (needs --ptp)")
    add_clock(hear)
    clock = actions.add_parser("ptp", help="run a PTP clock in software, as follower or leader")
    clock.add_argument("--interface", default="127.0.0.1")
    clock.add_argument("--seconds", type=float, default=30.0)
    add_clock(clock)
    find = actions.add_parser("discover", help="list the streams announced with SAP")
    find.add_argument("--interface", default="127.0.0.1")
    find.add_argument("--seconds", type=float, default=35.0)
    find.add_argument("--sap-group", default=sap.GROUP)
    find.add_argument("--save", type=Path, help="folder for the descriptions found")


def show_switches(args: argparse.Namespace) -> int:
    for name, state in switches.change(args.file, args.orders).items():
        print(f"{name:12} {'on' if state else 'off'}")
    return 0


def run(args: argparse.Namespace) -> int:
    handler = {"sdp": describe, "send": send, "receive": receive, "discover": discover,
               "switches": show_switches, "ptp": run_clock}[args.action]
    try:
        args.file = args.config or switches.default_file()
        if args.action != "switches":
            args.on = switches.load(args.file)
        if not 0 < getattr(args, "seconds", 1.0) <= 86400:  # "nan" is refused too
            raise UsageError("seconds above 0 and at most a day")
        if not 0 <= getattr(args, "link_offset", 0.0) <= 60000:
            raise UsageError("a link offset from 0 to 60000 ms")
        if hasattr(args, "sap_group") and not net.is_group(args.sap_group):
            raise UsageError("the announcement group must be of 239.0.0.0/8")
        return handler(args)
    except (ValueError, OSError, wave.Error, EOFError) as error:
        print(f"AES67=FAIL {error}")
        return 1
    except KeyboardInterrupt:
        return 130
