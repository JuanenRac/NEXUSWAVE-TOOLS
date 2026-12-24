"""NEXUSWAVE-TOOLS - announcements of sessions (SAP, RFC 2974) with their SDP description.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

SAP has no authentication: an announcement says nothing about who really sent it.
"""

from __future__ import annotations

import socket
import zlib
from dataclasses import dataclass

# The group and port that AES67 equipment uses for announcements in a local network.
GROUP = "239.255.255.255"
PORT = 9875
MIME = b"application/sdp\0"
MAX_BYTES = 8192 + 64


@dataclass(frozen=True)
class Announcement:
    origin: str
    identifier: int
    deletion: bool
    sdp: str


def build(sdp: str, origin: str, deletion: bool = False) -> bytes:
    body = sdp.encode("utf-8")
    identifier = (zlib.crc32(body) & 0xFFFF) or 1
    head = bytes([0x24 if deletion else 0x20, 0]) + identifier.to_bytes(2, "big") + socket.inet_aton(origin)
    return head + MIME + body


def parse(data: bytes) -> Announcement | None:
    """None for what is too long, not version 1, not over IPv4, encrypted, compressed or not a description."""
    if not 8 < len(data) <= MAX_BYTES or data[0] >> 5 != 1 or data[0] & 0x13:
        return None
    start = 8 + 4 * data[1]
    body = data[start:]
    if body.startswith(MIME):
        body = body[len(MIME):]
    if not body.startswith(b"v=0"):
        return None
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return Announcement(socket.inet_ntoa(data[4:8]), int.from_bytes(data[2:4], "big"), bool(data[0] & 0x04), text)
