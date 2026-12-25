"""NEXUSWAVE-TOOLS - sockets of the sender, the receiver and the announcements, and which addresses they may use.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

Only this network: loopback, private and link-local addresses, and the multicast groups of 239.0.0.0/8 (RFC 2365).
"""

from __future__ import annotations

import ipaddress
import socket
import struct

_LOCAL = tuple(ipaddress.ip_network(net) for net in
               ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16"))
_SCOPED = ipaddress.ip_network("239.0.0.0/8")
# DSCP AF41, the class AES67 gives to media.
MEDIA_TOS = 34 << 2
# Room for the packets that arrive while the program is not scheduled: the default of some systems holds only a few
# tens of milliseconds of audio.
RECEIVE_BUFFER = 1 << 20


class AddressError(ValueError):
    pass


def _address(text: str) -> ipaddress.IPv4Address:
    try:
        return ipaddress.IPv4Address(text)
    except ipaddress.AddressValueError as error:
        raise AddressError(f"{text!r} is not an IPv4 address") from error


def is_group(text: str) -> bool:
    return _address(text) in _SCOPED


def local_host(text: str) -> str:
    address = _address(text)
    if not any(address in net for net in _LOCAL):
        raise AddressError(f"{text} is not an address of a local network")
    return text


def destination(text: str) -> str:
    return text if is_group(text) else local_host(text)


def sender(interface: str, ttl: int = 1, dscp: bool = True) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local_host(interface)))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, struct.pack("B", ttl))
    if dscp:
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, MEDIA_TOS)
        except OSError:
            pass  # a system that does not let a program mark its packets
    return sock


def receiver(address: str, port: int, interface: str) -> socket.socket:
    """A socket that hears `port`: on the address itself, or joined to it when it is a multicast group."""
    group = is_group(address)
    local_host(interface)
    if not group:
        local_host(address)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECEIVE_BUFFER)
        if group:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((address, port))  # nothing but the datagrams of the group
            except OSError:
                sock.bind((interface, port))  # Windows does not bind to a group
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                            socket.inet_aton(address) + socket.inet_aton(interface))
        else:
            sock.bind((address, port))
    except OSError:
        sock.close()
        raise
    return sock


def group_socket(group: str, port: int, interface: str) -> socket.socket:
    """A socket that hears and sends to a multicast group on one interface: PTP (224.0.1.129) or a scoped group."""
    local_host(interface)
    if group != "224.0.1.129" and not is_group(group):
        raise AddressError(f"{group} is not a group this program uses")
    sock = sender(interface, dscp=False)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((group, port))
        except OSError:
            sock.bind((interface, port))  # Windows does not bind to a group
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                        socket.inet_aton(group) + socket.inet_aton(interface))
    except OSError:
        sock.close()
        raise
    return sock
