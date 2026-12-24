"""NEXUSWAVE-TOOLS - jitter buffer of a received stream: order, loss, duplicates, jitter, clock drift and counts.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

Packets are held until the one that is missing before them arrives, or until `depth` later packets have come: then it is
given up and its frames are silence. The clock drift is measured, not corrected: the audio comes out frame for frame as it
was sent, at the pace of the clock of the sender.
"""

from __future__ import annotations

from dataclasses import dataclass

from nexuswave_tools.aes67 import rtp

MAX_DEPTH = 4096
MAX_JUMP = 3000  # a sequence number this far from the expected one restarts the numbering


@dataclass
class Stats:
    received: int = 0     # packets taken, without duplicates
    lost: int = 0         # numbers given up
    reordered: int = 0    # came after a later one and still in time
    duplicates: int = 0
    late: int = 0         # came after being given up
    rejected: int = 0     # not RTP, another payload type or source, or a payload of a wrong length
    redundant: int = 0    # the copy of a packet that already came by the other path
    restarts: int = 0
    silent_frames: int = 0
    jitter_us: float = 0.0


class JitterBuffer:
    def __init__(self, payload_type: int, bits: int, rate: int, channels: int, depth: int = 60,
                 reorder: bool = True, fill_losses: bool = True, statistics: bool = True) -> None:
        if bits not in (16, 24) or not 1 <= channels <= 8 or not 8000 <= rate <= 384000 or not 1 <= depth <= MAX_DEPTH:
            raise ValueError("format or depth out of range")
        self.payload_type, self.bits, self.rate, self.channels, self.depth = payload_type, bits, rate, channels, depth
        self.frame_bytes = bits // 8 * channels
        if not reorder:
            self.depth = 0  # a missing packet is given up at once
        self.fill_losses, self.statistics = fill_losses, statistics
        self.stats = Stats()
        self._ssrc: int | None = None
        self._held: dict[int, rtp.Packet] = {}
        self._given: set[int] = set()  # numbers given up, to tell a late packet from a duplicate
        self._next = 0
        self._highest = -1
        self._stamp: int | None = None  # timestamp expected next
        self._transit: float | None = None
        self._first: tuple[float, int] | None = None
        self._media = 0
        self._sums = [0.0, 0.0, 0.0, 0.0, 0.0]  # count, x, y, xx, xy of arrival against media time
        self._span = 0.0
        self._paths: dict[int, int] = {}  # the path each recent number came by
        self.by_path = [0, 0]

    def source(self) -> tuple[int | None, int]:
        """The source being followed and its highest sequence number, extended."""
        return self._ssrc, max(0, self._highest)

    def push(self, data: bytes, arrival_s: float, path: int = 0) -> list[int]:
        """Takes a datagram and returns the samples that are ready, interleaved."""
        packet = rtp.parse(data)
        if (packet is None or packet.payload_type != self.payload_type or not packet.payload
                or len(packet.payload) > rtp.MAX_PAYLOAD or len(packet.payload) % self.frame_bytes):
            self.stats.rejected += 1
            return []
        out: list[int] = []
        if self._ssrc is None:
            self._ssrc = packet.ssrc
            self._next, self._highest = packet.sequence, packet.sequence - 1
        elif packet.ssrc != self._ssrc:
            self.stats.rejected += 1
            return []
        number = self._highest + ((packet.sequence - self._highest + 0x8000) & 0xFFFF) - 0x8000
        if abs(number - self._next) > MAX_JUMP:
            out = self.flush()
            self.stats.restarts += 1
            self._next, self._highest, self._stamp, self._first = number, number - 1, None, None
            self._given.clear()
        if number < self._next and number in self._given:
            self._given.discard(number)
            self.stats.late += 1
            return out
        if number < self._next or number in self._held:
            if self._paths.get(number, path) != path:
                self.stats.redundant += 1
            else:
                self.stats.duplicates += 1
            return out
        self._paths[number] = path
        self._paths.pop(number - MAX_DEPTH, None)
        self.by_path[path] += 1
        if self.statistics:
            self._measure(packet.timestamp, arrival_s)
        if number < self._highest:
            self.stats.reordered += 1
        self._highest = max(self._highest, number)
        self._held[number] = packet
        self.stats.received += 1
        while self._next <= self._highest and (self._next in self._held or self._highest - self._next >= self.depth):
            out += self._step()
        return out

    def flush(self) -> list[int]:
        """What is still held, at the end of a stream."""
        out: list[int] = []
        while self._next <= self._highest:
            out += self._step()
        return out

    def drift_ppm(self) -> float | None:
        """How fast the clock of the sender runs against the one of this computer; None before 5 s of stream."""
        count, x, y, xx, xy = self._sums
        divisor = count * xx - x * x
        if self._span < 5.0 or divisor <= 0:
            return None
        return ((count * xy - x * y) / divisor - 1.0) * 1.0e6

    def _step(self) -> list[int]:
        packet = self._held.pop(self._next, None)
        if packet is None:
            self.stats.lost += 1
            self._given.add(self._next)
            self._given.discard(self._next - MAX_DEPTH)
            self._next += 1
            return []
        self._next += 1
        out: list[int] = []
        if self._stamp is not None:
            gap = (packet.timestamp - self._stamp) & 0xFFFFFFFF
            if self.fill_losses and 0 < gap <= self.rate:  # up to a second of lost audio is silence; more is a new start
                self.stats.silent_frames += gap
                out = [0] * (gap * self.channels)
        self._stamp = (packet.timestamp + len(packet.payload) // self.frame_bytes) & 0xFFFFFFFF
        return out + rtp.decode(packet.payload, self.bits)

    def _measure(self, timestamp: int, arrival_s: float) -> None:
        # RFC 3550, 6.4.1: the change of the transit time, smoothed.
        if self._first is None:
            self._first, self._media, self._transit = (arrival_s, timestamp), 0, None
            self._sums, self._span = [0.0] * 5, 0.0
        step = ((timestamp - self._first[1] - self._media + 0x80000000) & 0xFFFFFFFF) - 0x80000000
        self._media += step
        arrived = arrival_s - self._first[0]
        media = self._media / self.rate
        transit = arrived - media
        if self._transit is not None and abs(transit - self._transit) < 1.0:
            self.stats.jitter_us += (abs(transit - self._transit) * 1.0e6 - self.stats.jitter_us) / 16.0
        self._transit = transit
        for index, value in enumerate((1.0, arrived, media, arrived * arrived, arrived * media)):
            self._sums[index] += value
        self._span = max(self._span, arrived)
