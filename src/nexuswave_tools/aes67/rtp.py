"""NEXUSWAVE-TOOLS - RTP packets (RFC 3550) with L16 (RFC 3551) and L24 (RFC 3190) audio.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

Audio is handled as whole numbers, interleaved: one per channel and frame.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

HEADER = struct.Struct("!BBHII")
# The payload of an AES67 packet fits in one Ethernet frame.
MAX_SENT_PAYLOAD = 1440
MAX_PAYLOAD = 8192
MAX_DATAGRAM = 9216


@dataclass(frozen=True)
class Packet:
    payload_type: int
    sequence: int
    timestamp: int
    ssrc: int
    payload: bytes
    marker: bool = False


def pack(packet: Packet) -> bytes:
    head = HEADER.pack(0x80, (0x80 if packet.marker else 0) | (packet.payload_type & 0x7F), packet.sequence & 0xFFFF,
                       packet.timestamp & 0xFFFFFFFF, packet.ssrc & 0xFFFFFFFF)
    return head + packet.payload


def parse(data: bytes) -> Packet | None:
    """The packet of a datagram, or None when it is not a well formed RTP packet of version 2."""
    if not HEADER.size <= len(data) <= MAX_DATAGRAM:
        return None
    first, second, sequence, timestamp, ssrc = HEADER.unpack_from(data)
    if first >> 6 != 2:
        return None
    start = HEADER.size + 4 * (first & 0x0F)
    end = len(data)
    if start > end:
        return None
    if first & 0x10:
        if end - start < 4:
            return None
        words = int.from_bytes(data[start + 2:start + 4], "big")
        start += 4 + 4 * words
        if start > end:
            return None
    if first & 0x20:
        count = data[-1]
        if count == 0 or count > end - start:
            return None
        end -= count
    return Packet(second & 0x7F, sequence, timestamp, ssrc, data[start:end], bool(second & 0x80))


def encode(samples: list[int], bits: int) -> bytes:
    """Big-endian two's complement; values out of range are held at the limit."""
    width = bits // 8
    top = (1 << (bits - 1)) - 1
    return b"".join(max(-top - 1, min(top, value)).to_bytes(width, "big", signed=True) for value in samples)


def decode(payload: bytes, bits: int) -> list[int]:
    width = bits // 8
    return [int.from_bytes(payload[at:at + width], "big", signed=True)
            for at in range(0, len(payload) - width + 1, width)]
