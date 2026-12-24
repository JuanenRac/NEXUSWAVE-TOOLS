"""NEXUSWAVE-TOOLS - a PTPv2 clock (IEEE 1588-2008) over UDP with software timestamps: follower and leader.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

Two-step Sync and end-to-end delay. It gives programs a common time; it is not a certified profile and its accuracy is that
of timestamps taken by a program: from tens of microseconds to milliseconds, far from hardware timestamping. PTP carries no
authentication.
"""

from __future__ import annotations

import os
import select
import struct
import threading
import time

from nexuswave_tools.aes67 import net

GROUP = "224.0.1.129"
EVENT_PORT = 319  # the general messages use the next one
SYNC, DELAY_REQ, FOLLOW_UP, DELAY_RESP, ANNOUNCE = 0x0, 0x1, 0x8, 0x9, 0xB
HEADER = struct.Struct("!BBHBBHqI10sHBb")
# PTP time is atomic time, ahead of UTC by this many seconds.
UTC_OFFSET_S = 37


def stamp(nanos: int) -> bytes:
    return (nanos // 1_000_000_000).to_bytes(6, "big") + (nanos % 1_000_000_000).to_bytes(4, "big")


def read_stamp(data: bytes) -> int:
    return int.from_bytes(data[:6], "big") * 1_000_000_000 + int.from_bytes(data[6:10], "big")


def message(kind: int, domain: int, port: bytes, sequence: int, body: bytes, two_step: bool = False) -> bytes:
    control = {SYNC: 0, DELAY_REQ: 1, FOLLOW_UP: 2, DELAY_RESP: 3}.get(kind, 5)
    return HEADER.pack(kind, 2, HEADER.size + len(body), domain, 0, 0x0200 if two_step else 0, 0, 0, port,
                       sequence & 0xFFFF, control, 0) + body


def identity() -> bytes:
    """Eight bytes that name this program, made of random ones."""
    return os.urandom(3) + b"\xff\xfe" + os.urandom(3)


class Follower:
    """The bookkeeping of a follower: messages in, offset out. Times are whole nanoseconds of the clock of the caller."""

    def __init__(self, domain: int = 0, own: bytes | None = None) -> None:
        self.domain = domain
        self.port = (own or identity()) + b"\0\1"
        self.offset_ns = 0  # PTP time = local time + offset
        self.delay_ns = 0
        self.exchanges = 0
        self.grandmaster = b""
        self._master = b""
        self._rank = b""
        self._announced = 0
        self._t1: int | None = None
        self._t2 = 0
        self._sync_sequence = -1
        self._request: tuple[int, int, int, int] | None = None  # sequence, t1, t2, t3
        self._sequence = 0
        self._asked = 0
        self._window: list[tuple[int, int]] = []

    def locked(self, now_ns: int) -> bool:
        return self.exchanges >= 4 and now_ns - self._announced < 4_000_000_000

    def on_message(self, data: bytes, arrival_ns: int) -> None:
        if len(data) < HEADER.size + 10 or data[0] & 0x0F not in (SYNC, FOLLOW_UP, DELAY_RESP, ANNOUNCE):
            return
        kind, version, length, domain, _, flags, correction, _, port, sequence, _, _ = HEADER.unpack_from(data)
        if version & 0x0F != 2 or domain != self.domain or length > len(data):
            return
        kind &= 0x0F
        correction //= 65536
        if kind == ANNOUNCE:
            if len(data) >= 64:
                rank = data[47:52] + data[52:53] + data[53:61]
                silent = arrival_ns - self._announced >= 4_000_000_000
                if port != self._master and self._master and rank >= self._rank and not silent:
                    return
                if port != self._master:
                    self._master, self.exchanges, self._window = port, 0, []
                    self._t1 = self._request = None
                    self._asked = 0
                self._rank, self.grandmaster, self._announced = rank, data[53:61], arrival_ns
        elif port != self._master:
            return
        elif kind == SYNC:
            self._sync_sequence, self._t2 = sequence, arrival_ns
            self._t1 = None if flags & 0x0200 else read_stamp(data[34:44]) + correction
        elif kind == FOLLOW_UP and sequence == self._sync_sequence and self._t1 is None:
            self._t1 = read_stamp(data[34:44]) + correction
        elif kind == DELAY_RESP and len(data) >= 54 and data[44:54] == self.port:
            if self._request and self._request[0] == sequence:
                _, t1, t2, t3 = self._request
                self._request = None
                t4 = read_stamp(data[34:44]) - correction
                offset = -((t2 - t1) - (t4 - t3)) // 2
                self._window = [*self._window[-7:], (((t2 - t1) + (t4 - t3)) // 2, offset)]
                # The exchange that waited least in queues gives the best offset.
                self.delay_ns, self.offset_ns = min(self._window)
                self.exchanges += 1

    def request(self, now_ns: int) -> bytes | None:
        """A Delay_Req when one is due, stamped as sent at now_ns."""
        wait = 100_000_000 if self.exchanges < 4 else 1_000_000_000
        if self._t1 is None or (self._asked and now_ns - self._asked < wait):
            return None
        self._sequence = (self._sequence + 1) & 0xFFFF
        self._asked = now_ns
        self._request = (self._sequence, self._t1, self._t2, now_ns)
        return message(DELAY_REQ, self.domain, self.port, self._sequence, stamp(0))


class Leader:
    """Builds the messages of a grandmaster whose time is `clock()`, in nanoseconds."""

    def __init__(self, domain: int = 0, own: bytes | None = None, clock=None, priority: int = 200) -> None:
        self.domain = domain
        self.port = (own or identity()) + b"\0\1"
        self.clock = clock or (lambda: time.time_ns() + UTC_OFFSET_S * 1_000_000_000)
        self.priority = priority
        self.sequence = 0

    def announce(self) -> bytes:
        body = stamp(0) + struct.pack("!hBBBBHB8sHB", UTC_OFFSET_S, 0, self.priority, 248, 0xFE, 0xFFFF, self.priority,
                                      self.port[:8], 0, 0xA0)
        return message(ANNOUNCE, self.domain, self.port, self.sequence, body)

    def sync(self) -> tuple[bytes, int]:
        self.sequence += 1
        return message(SYNC, self.domain, self.port, self.sequence, stamp(0), two_step=True), self.sequence

    def follow_up(self, sequence: int, sent_ns: int) -> bytes:
        return message(FOLLOW_UP, self.domain, self.port, sequence, stamp(sent_ns))

    def answer(self, data: bytes, arrival_ns: int) -> bytes | None:
        if len(data) < 44 or data[0] & 0x0F != DELAY_REQ or data[1] & 0x0F != 2 or data[4] != self.domain:
            return None
        sequence = int.from_bytes(data[30:32], "big")
        return message(DELAY_RESP, self.domain, self.port, sequence, stamp(arrival_ns) + data[20:30])


class Clock:
    """Runs a follower or a leader in a thread, on the group of PTP."""

    def __init__(self, role: str, interface: str, domain: int = 0, port: int = EVENT_PORT) -> None:
        if role not in ("follower", "leader") or not 0 <= domain <= 127:
            raise ValueError("role follower or leader, domain 0 to 127")
        if not (port in (EVENT_PORT,) or 1024 <= port <= 65534):
            raise ValueError("PTP port 319 or 1024 to 65534")
        self.role, self.domain, self.event_port = role, domain, port
        self.follower = Follower(domain)
        self.leader = Leader(domain)
        self._event = net.group_socket(GROUP, port, interface)
        try:
            self._general = net.group_socket(GROUP, port + 1, interface)
        except OSError:
            self._event.close()
            raise
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def __enter__(self) -> "Clock":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(5.0)
        self._event.close()
        self._general.close()

    def now(self) -> int | None:
        """PTP time in nanoseconds; None while a follower has not locked."""
        if self.role == "leader":
            return self.leader.clock()
        local = time.monotonic_ns()
        with self._lock:
            return local + self.follower.offset_ns if self.follower.locked(local) else None

    def now_or_last(self) -> int:
        """Like now(), and after the grandmaster is lost, the time with the last offset."""
        return self.leader.clock() if self.role == "leader" else time.monotonic_ns() + self.follower.offset_ns

    def wait(self, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while self.now() is None and time.monotonic() < end:
            time.sleep(0.05)
        return self.now() is not None

    def reference(self) -> str:
        """The ts-refclk of RFC 7273 for this clock."""
        with self._lock:
            master = self.leader.port[:8] if self.role == "leader" else self.follower.grandmaster
        return f"ptp=IEEE1588-2008:{'-'.join(f'{byte:02X}' for byte in master)}:{self.domain}"

    def _send(self, data: bytes, general: bool) -> None:
        sock = self._general if general else self._event
        sock.sendto(data, (GROUP, self.event_port + (1 if general else 0)))

    def _run(self) -> None:
        due = 0.0
        count = 0
        while not self._stop.is_set():
            try:
                if self.role == "leader" and time.monotonic() >= due:
                    due = time.monotonic() + 0.125
                    if count % 8 == 0:
                        self._send(self.leader.announce(), True)
                    count += 1
                    sync, sequence = self.leader.sync()
                    sent = self.leader.clock()
                    self._send(sync, False)
                    self._send(self.leader.follow_up(sequence, sent), True)
                for sock in select.select([self._event, self._general], [], [], 0.02)[0]:
                    data = sock.recv(512)
                    if self.role == "leader":
                        reply = self.leader.answer(data, self.leader.clock())
                        if reply:
                            self._send(reply, True)
                    else:
                        arrival = time.monotonic_ns()
                        with self._lock:
                            self.follower.on_message(data, arrival)
                if self.role == "follower":
                    with self._lock:
                        request = self.follower.request(time.monotonic_ns())
                    if request:
                        self._send(request, False)
            except (OSError, ValueError, struct.error):
                time.sleep(0.05)  # a datagram or an interface that fails must not end the clock
