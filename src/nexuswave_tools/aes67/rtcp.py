"""NEXUSWAVE-TOOLS - RTCP (RFC 3550, section 6): sender and receiver reports with the name of who sends them.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

SENDER, RECEIVER, DESCRIPTION = 200, 201, 202
MAX_BYTES = 1500
NTP_EPOCH_S = 2208988800  # from 1900 to 1970


@dataclass(frozen=True)
class Report:
    kind: int
    ssrc: int
    ntp_middle: int = 0      # sender reports
    packets: int = 0
    octets: int = 0
    source: int = 0          # receiver reports
    fraction_lost: int = 0
    lost: int = 0
    highest_sequence: int = 0
    jitter: int = 0
    last_sr: int = 0
    delay_since_sr: int = 0


def _named(ssrc: int, name: str) -> bytes:
    text = name.encode("ascii", "replace")[:64]
    item = struct.pack("!IBB", ssrc, 1, len(text)) + text + b"\0"
    item += b"\0" * (-len(item) % 4)
    return struct.pack("!BBH", 0x81, DESCRIPTION, len(item) // 4) + item


def sender_report(ssrc: int, unix_time: float, timestamp: int, packets: int, octets: int, name: str) -> bytes:
    seconds = int(unix_time) + NTP_EPOCH_S
    fraction = int((unix_time % 1.0) * 2**32) & 0xFFFFFFFF
    body = struct.pack("!BBHIIIIII", 0x80, SENDER, 6, ssrc, seconds & 0xFFFFFFFF, fraction, timestamp & 0xFFFFFFFF,
                       packets & 0xFFFFFFFF, octets & 0xFFFFFFFF)
    return body + _named(ssrc, name)


def receiver_report(ssrc: int, source: int, lost: int, fraction_lost: int, highest_sequence: int, jitter: int,
                    last_sr: int, delay_since_sr: int, name: str) -> bytes:
    body = struct.pack("!BBHIIIIIII", 0x81, RECEIVER, 7, ssrc, source,
                       (min(255, max(0, fraction_lost)) << 24) | min(0x7FFFFF, max(0, lost)),
                       highest_sequence & 0xFFFFFFFF, jitter & 0xFFFFFFFF, last_sr & 0xFFFFFFFF,
                       delay_since_sr & 0xFFFFFFFF)
    return body + _named(ssrc, name)


def parse(data: bytes) -> Report | None:
    """The first sender or receiver report of a compound packet, or None."""
    at = 0
    while len(data) <= MAX_BYTES and at + 4 <= len(data):
        first, kind, words = struct.unpack_from("!BBH", data, at)
        size = 4 * (words + 1)
        if first >> 6 != 2 or size > len(data) - at:
            return None
        if kind == SENDER and size >= 28:
            ssrc, high, low, _, packets, octets = struct.unpack_from("!IIIIII", data, at + 4)
            return Report(kind, ssrc, ((high << 16) | (low >> 16)) & 0xFFFFFFFF, packets, octets)
        if kind == RECEIVER and size >= 32 and first & 0x1F:
            ssrc, source, loss, highest, jitter, last, since = struct.unpack_from("!IIIIIII", data, at + 4)
            return Report(kind, ssrc, source=source, fraction_lost=loss >> 24, lost=loss & 0xFFFFFF,
                          highest_sequence=highest, jitter=jitter, last_sr=last, delay_since_sr=since)
        at += size
    return None
