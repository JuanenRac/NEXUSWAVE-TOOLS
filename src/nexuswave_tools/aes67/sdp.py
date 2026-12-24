"""NEXUSWAVE-TOOLS - writes and reads the SDP description (RFC 8866) of a stream of linear audio.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

The text read comes from the network or from a file and is not trusted: its size is bounded and nothing is accepted out of
range. Only the first audio section with L16 or L24 is used.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_BYTES = 8192
MAX_LINE = 512
# RFC 7273 words for a sender whose clock follows no reference: what this sender is.
LOCAL_REFCLK = "local"
FREE_MEDIACLK = "sender"


@dataclass(frozen=True)
class Stream:
    connection: str
    port: int
    payload_type: int = 96
    bits: int = 24
    rate: int = 48000
    channels: int = 2
    ptime_ms: float | None = 1.0
    name: str = "NEXUSWAVE"
    ts_refclk: str = LOCAL_REFCLK
    mediaclk: str = FREE_MEDIACLK


def _printable(text: str) -> str:
    return "".join(letter if " " <= letter <= "~" else "?" for letter in text)[:80]


def build(stream: Stream, origin: str, session_id: int = 1, ttl: int = 1) -> str:
    multicast = stream.connection.split(".")[0] == "239"
    ptime = [] if stream.ptime_ms is None else [f"a=ptime:{stream.ptime_ms:g}"]
    return "\r\n".join([
        "v=0",
        f"o=- {session_id} {session_id} IN IP4 {origin}",
        f"s={_printable(stream.name) or '-'}",
        f"c=IN IP4 {stream.connection}{f'/{ttl}' if multicast else ''}",
        "t=0 0",
        f"m=audio {stream.port} RTP/AVP {stream.payload_type}",
        f"a=rtpmap:{stream.payload_type} L{stream.bits}/{stream.rate}/{stream.channels}",
        *ptime,
        f"a=ts-refclk:{stream.ts_refclk}",
        f"a=mediaclk:{stream.mediaclk}",
        "a=sendonly",
        "",
    ])


def parse(text: str) -> Stream | None:
    """The stream of a description, or None when it is not one this receiver can take."""
    if len(text.encode("utf-8", "replace")) > MAX_BYTES or "\0" in text:
        return None
    lines = [line.rstrip("\r") for line in text.split("\n")]
    if any(len(line) > MAX_LINE or (line and line[1:2] != "=") for line in lines):
        return None
    lines = [line for line in lines if line]
    if not lines or lines[0] != "v=0":
        return None
    name = ts_refclk = mediaclk = ""
    session_address = media_address = None
    port = 0
    offered: list[int] = []
    found: tuple[int, int, int, int] | None = None
    ptime = None
    seen_media = in_audio = False
    for line in lines[1:]:
        kind, value = line[0], line[2:]
        if kind == "m":
            seen_media, in_audio = True, False
            if port or not value.startswith("audio "):
                continue
            match = re.fullmatch(r"audio ([0-9]{1,5}) RTP/AVP((?: [0-9]{1,3}){1,8})", value)
            if not match or not 1 <= int(match[1]) <= 65535:
                return None
            port, offered = int(match[1]), [int(word) for word in match[2].split()]
            in_audio = True
        elif kind == "s" and not seen_media:
            name = _printable(value)
        elif kind == "c" and (not seen_media or in_audio):
            match = re.fullmatch(r"IN IP4 ([0-9.]{7,15})(/[0-9]{1,3})?(/[0-9]{1,3})?", value)
            if not match:
                return None
            if in_audio:
                media_address = match[1]
            else:
                session_address = match[1]
        elif kind == "a" and (not seen_media or in_audio):
            attribute, _, rest = value.partition(":")
            if attribute == "ts-refclk":
                ts_refclk = _printable(rest)
            elif attribute == "mediaclk":
                mediaclk = _printable(rest)
            elif attribute == "ptime" and in_audio:
                if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{0,6})?", rest) or not 0 < float(rest) <= 1000:
                    return None
                ptime = float(rest)
            elif attribute == "rtpmap" and in_audio and found is None:
                match = re.fullmatch(r"([0-9]{1,3}) (L16|L24)/([0-9]{4,6})(?:/([0-9]{1,2}))?", rest)
                if not match or int(match[1]) not in offered:
                    continue
                rate, channels = int(match[3]), int(match[4] or 1)
                if not 8000 <= rate <= 384000 or not 1 <= channels <= 8:
                    return None
                found = (int(match[1]), int(match[2][1:]), rate, channels)
    address = media_address or session_address
    if found is None or address is None:
        return None
    return Stream(address, port, *found, ptime_ms=ptime, name=name, ts_refclk=ts_refclk, mediaclk=mediaclk)
