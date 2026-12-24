"""NEXUSWAVE-TOOLS - AES67 style streams: bytes and descriptions written by hand after the RFCs, the jitter buffer with
loss, reordering and duplicates, and the commands end to end over the loopback.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""
import contextlib
import io
import math
import os
import random
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nexuswave_tools.aes67 import net, ptp, rtcp, rtp, sap, sdp, switches
from nexuswave_tools.aes67.resample import Resampler
from nexuswave_tools.aes67.receiver import JitterBuffer
from nexuswave_tools.cli import main

# Version 2, payload type 96, sequence 0x1234, timestamp 0x00010000, SSRC 0xCAFEBABE; two stereo frames of L24.
BY_HAND = bytes.fromhex("80601234" "00010000" "cafebabe" "7fffff800000" "000001ffffff")

AES67_SDP = """v=0
o=- 1311738121 1311738121 IN IP4 192.168.1.20
s=Studio one
c=IN IP4 239.69.11.44/32
t=0 0
a=clock-domain:PTPv2 0
m=audio 5004 RTP/AVP 98
a=rtpmap:98 L24/48000/8
a=ptime:1
a=ts-refclk:ptp=IEEE1588-2008:00-11-22-FF-FE-33-44-55:0
a=mediaclk:direct=0
""".replace("\n", "\r\n")


def hand_packet(number: int, frames: int = 48, ssrc: int = 5, payload_type: int = 96) -> bytes:
    """L16 stereo built with struct, apart from the module under test. The samples tell the packet and the frame."""
    head = struct.pack("!BBHII", 0x80, payload_type, (65530 + number) & 0xFFFF,
                       (0xFFFFFF00 + number * frames) & 0xFFFFFFFF, ssrc)
    return head + b"".join(struct.pack("!hh", number, frame) for frame in range(frames))


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class RtpTest(unittest.TestCase):
    def test_bytes_written_by_hand_are_read_and_written_back(self):
        packet = rtp.parse(BY_HAND)
        self.assertEqual((packet.payload_type, packet.sequence, packet.timestamp, packet.ssrc), (96, 0x1234, 65536,
                                                                                               0xCAFEBABE))
        self.assertEqual(rtp.decode(packet.payload, 24), [8388607, -8388608, 1, -1])
        self.assertEqual(rtp.encode([8388607, -8388608, 1, -1], 24), packet.payload)
        self.assertEqual(rtp.pack(packet), BY_HAND)
        self.assertEqual(rtp.encode([40000, -40000], 16), bytes.fromhex("7fff8000"))

    def test_padding_extension_and_sources_are_skipped(self):
        head = struct.pack("!BBHII", 0x80 | 0x20 | 0x10 | 1, 96, 1, 2, 3)
        data = head + b"SRC1" + struct.pack("!HH", 0xBEDE, 1) + b"EXT1" + b"abcd" + b"\0\0\0\x04"
        self.assertEqual(rtp.parse(data).payload, b"abcd")

    def test_malformed_datagrams_are_refused(self):
        random.seed(1)
        bad = [b"", BY_HAND[:11], b"\x40" + BY_HAND[1:], b"\xA0" + BY_HAND[1:-1] + b"\0",
               b"\x90" + BY_HAND[1:14], b"\x8F" + BY_HAND[1:], bytes(20000)]
        for data in bad:
            self.assertIsNone(rtp.parse(data), data[:16])
        for _ in range(3000):
            rtp.parse(random.randbytes(random.randrange(80)))


class SdpTest(unittest.TestCase):
    def test_an_aes67_description_is_read(self):
        stream = sdp.parse(AES67_SDP)
        self.assertEqual((stream.connection, stream.port, stream.payload_type, stream.bits, stream.rate,
                          stream.channels, stream.ptime_ms, stream.name),
                         ("239.69.11.44", 5004, 98, 24, 48000, 8, 1.0, "Studio one"))
        self.assertTrue(stream.ts_refclk.startswith("ptp="))

    def test_what_is_written_is_read_and_claims_no_ptp(self):
        stream = sdp.Stream("239.69.1.1", 5004, ptime_ms=0.125, channels=2, name="two\nlines")
        text = sdp.build(stream, "192.168.1.9", ttl=4)
        self.assertIn("c=IN IP4 239.69.1.1/4\r\n", text)
        self.assertIn("a=ts-refclk:local\r\n", text)
        self.assertIn("a=mediaclk:sender\r\n", text)
        self.assertNotIn("ptp", text)
        again = sdp.parse(text)
        self.assertEqual((again.connection, again.ptime_ms, again.name), ("239.69.1.1", 0.125, "two?lines"))

    def test_refused_texts(self):
        head = "v=0\nc=IN IP4 239.1.2.3\nm=audio 5004 RTP/AVP 96\n"
        for text in ["", head, "v=1\n" + head, head + "a=rtpmap:97 L24/48000/2\n", head + "a=rtpmap:96 L24/48000/9\n",
                     head + "a=rtpmap:96 L24/48000/2\na=ptime:abc\n", head + "no equals\n",
                     "v=0\nm=audio 5004 RTP/AVP 96\na=rtpmap:96 L24/48000/2\n",
                     "v=0\nc=IN IP4 host\nm=audio 5004 RTP/AVP 96\na=rtpmap:96 L24/48000/2\n",
                     AES67_SDP + "x" * 9000, "v=0\ns=" + "x" * 600]:
            self.assertIsNone(sdp.parse(text), text[:60])
        for size in range(len(AES67_SDP)):
            sdp.parse(AES67_SDP[:size])


class DuplicatedSdpTest(unittest.TestCase):
    def test_two_paths_are_written_and_read(self):
        stream = sdp.Stream("239.1.2.3", 5004, 96, 24, 48000, 2, ptime_ms=1.0, name="two",
                            second=("239.2.2.3", 5006))
        text = sdp.build(stream, "192.168.1.5")
        self.assertIn("a=group:DUP primary secondary\r\n", text)
        self.assertEqual(sdp.parse(text).second, ("239.2.2.3", 5006))
        self.assertEqual((sdp.parse(text).connection, sdp.parse(text).port), ("239.1.2.3", 5004))
        self.assertIsNone(sdp.parse(text.replace("a=group:DUP primary secondary\r\n", "")).second)


class PtpTest(unittest.TestCase):
    def test_a_follower_finds_the_offset_of_a_leader(self):
        """Simulated wire: 50 us each way, the clock of the leader 7 s ahead."""
        ahead, wire, now = 7_000_000_000, 50_000, 1_000_000_000_000
        leader = ptp.Leader(3, b"LEADER00", clock=lambda: 0)
        follower = ptp.Follower(3, b"FOLLOW00")
        for turn in range(8):
            now += 125_000_000
            follower.on_message(leader.announce(), now)
            sync, sequence = leader.sync()
            sent = now + ahead
            follower.on_message(sync, now + wire)
            follower.on_message(leader.follow_up(sequence, sent), now + wire)
            request = follower.request(now + 1_000_000)
            if request:
                reply = leader.answer(request, now + 1_000_000 + wire + ahead)
                follower.on_message(reply, now + 2_000_000)
        self.assertTrue(follower.locked(now))
        self.assertEqual((follower.offset_ns, follower.delay_ns), (ahead, wire))
        self.assertEqual(follower.grandmaster, b"LEADER00")
        self.assertFalse(follower.locked(now + 5_000_000_000))

    def test_noise_is_ignored(self):
        follower = ptp.Follower()
        random.seed(2)
        for _ in range(3000):
            follower.on_message(random.randbytes(random.randrange(100)), 1)
        self.assertEqual(follower.exchanges, 0)


class RtcpTest(unittest.TestCase):
    def test_reports_written_by_hand_and_back(self):
        by_hand = struct.pack("!BBHIIIIII", 0x80, 200, 6, 0x11, 0xE0000000, 0x80000000, 960, 10, 2880)
        seen = rtcp.parse(by_hand)
        self.assertEqual((seen.kind, seen.ssrc, seen.ntp_middle), (rtcp.SENDER, 0x11, 0x00008000))
        answer = rtcp.parse(rtcp.receiver_report(1, 0x11, 3, 5, 99, 4, seen.ntp_middle, 65536, "a"))
        self.assertEqual((answer.kind, answer.source, answer.lost, answer.fraction_lost, answer.jitter),
                         (rtcp.RECEIVER, 0x11, 3, 5, 4))
        for _ in range(2000):
            rtcp.parse(random.randbytes(random.randrange(60)))


class DriftTest(unittest.TestCase):
    def test_a_fast_sender_gives_fewer_frames_and_the_same_tone(self):
        source = [round(10000 * math.sin(n / 20)) for n in range(48000)]
        resampler = Resampler(1, 16)
        resampler.set_drift(500.0)
        out = []
        for start in range(0, len(source), 48):
            out += resampler.process(source[start:start + 48])
        out += resampler.flush()
        self.assertAlmostEqual(len(out), 48000 / 1.0005, delta=3)
        for n in (100, 20000, 40000):
            self.assertAlmostEqual(out[n], 10000 * math.sin(n * 1.0005 / 20), delta=15)


class TwoPathTest(unittest.TestCase):
    def test_what_one_path_loses_the_other_brings(self):
        buffer = JitterBuffer(96, 16, 48000, 2, 4, True, True, True)
        out = []
        for number in range(40):
            if number % 5 != 1:
                out += buffer.push(hand_packet(number), number * 0.001, 0)
            if number % 5 != 3:
                out += buffer.push(hand_packet(number), number * 0.001, 1)
        out += buffer.flush()
        self.assertEqual((buffer.stats.lost, buffer.stats.duplicates, buffer.stats.redundant), (0, 0, 24))
        self.assertEqual(len(out), 40 * 48 * 2)


class SapTest(unittest.TestCase):
    def test_an_announcement_written_by_hand(self):
        data = b"\x20\x00\xab\xcd" + socket.inet_aton("192.168.1.20") + b"application/sdp\0" + AES67_SDP.encode()
        seen = sap.parse(data)
        self.assertEqual((seen.origin, seen.identifier, seen.deletion), ("192.168.1.20", 0xABCD, False))
        self.assertEqual(sdp.parse(seen.sdp).channels, 8)
        # Without the optional content type, and as a deletion.
        self.assertTrue(sap.parse(b"\x24" + data[1:8] + AES67_SDP.encode()).deletion)

    def test_round_trip_and_refusals(self):
        data = sap.build(AES67_SDP, "10.0.0.1")
        self.assertEqual(sap.parse(data).sdp, AES67_SDP)
        for bad in (data[:8], b"\x40" + data[1:], b"\x22" + data[1:], b"\x21" + data[1:], b"\x20\xff" + data[2:],
                    data + bytes(9000)):
            self.assertIsNone(sap.parse(bad))


class AddressTest(unittest.TestCase):
    def test_only_the_local_network(self):
        for good in ("127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.1.1", "239.69.0.1"):
            self.assertEqual(net.destination(good), good)
        for bad in ("8.8.8.8", "224.0.0.1", "255.255.255.255", "0.0.0.0", "example.org", "::1"):
            with self.assertRaises(net.AddressError, msg=bad):
                net.destination(bad)


class JitterBufferTest(unittest.TestCase):
    def feed(self, numbers, depth=8):
        buffer = JitterBuffer(96, 16, 48000, 2, depth)
        out = []
        for at, number in enumerate(numbers):
            out += buffer.push(hand_packet(number), at * 0.001)
        out += buffer.flush()
        return buffer.stats, [tuple(out[at:at + 2]) for at in range(0, len(out), 2)]

    def test_order_loss_and_duplicates_across_the_wrap(self):
        numbers = list(range(200))
        del numbers[150]          # lost
        del numbers[40:43]        # three lost
        numbers[10], numbers[11] = numbers[11], numbers[10]
        numbers.insert(60, numbers[59])
        stats, frames = self.feed(numbers)
        self.assertEqual((stats.received, stats.lost, stats.reordered, stats.duplicates, stats.late), (196, 4, 1, 1, 0))
        self.assertEqual(stats.silent_frames, 4 * 48)
        self.assertEqual(len(frames), 200 * 48)
        for number in (0, 10, 11, 39, 43, 199):
            self.assertEqual(frames[number * 48 + 7], (number, 7))
        for number in (40, 41, 42, 150):
            self.assertEqual(frames[number * 48 + 7], (0, 0))

    def test_a_packet_after_its_place_is_late(self):
        numbers = [0, 1] + list(range(3, 30)) + [2]
        stats, frames = self.feed(numbers, depth=8)
        self.assertEqual((stats.lost, stats.late, stats.duplicates), (1, 1, 0))
        self.assertEqual(len(frames), 30 * 48)

    def test_other_sources_types_and_lengths_are_refused(self):
        buffer = JitterBuffer(96, 16, 48000, 2)
        buffer.push(hand_packet(0), 0.0)
        for data in (hand_packet(1, ssrc=6), hand_packet(1, payload_type=97), hand_packet(1)[:-1], b"junk"):
            self.assertEqual(buffer.push(data, 0.001), [])
        self.assertEqual(buffer.stats.rejected, 4)
        with self.assertRaises(ValueError):
            JitterBuffer(96, 20, 48000, 2)

    def test_jitter_and_clock_drift(self):
        steady = JitterBuffer(96, 16, 48000, 2)
        for number in range(6000):
            steady.push(hand_packet(number), number * 0.001 / 1.0001)  # a sender 100 ppm fast
        self.assertAlmostEqual(steady.drift_ppm(), 100.0, delta=1.0)
        self.assertLess(steady.stats.jitter_us, 5.0)
        shaky = JitterBuffer(96, 16, 48000, 2)
        for number in range(500):
            shaky.push(hand_packet(number), number * 0.001 + (number % 2) * 0.0005)
        self.assertAlmostEqual(shaky.stats.jitter_us, 500.0, delta=30.0)
        self.assertIsNone(shaky.drift_ppm())


def command(*arguments) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(["aes67", *arguments])
    return code, out.getvalue()


class SwitchTest(unittest.TestCase):
    def test_delivered_off_kept_and_refused_when_wrong(self):
        delivered = switches.load(switches.CONFIG_FILE)
        self.assertEqual(delivered, switches.DEFAULTS)
        for name in ("send", "receive", "discover", "announce", "multicast"):
            self.assertFalse(delivered[name], name)
        with tempfile.TemporaryDirectory() as folder:
            file = str(Path(folder) / "aes67.json")
            code, said = command("--config", file, "send", "127.0.0.1", "--seconds", "1")
            self.assertEqual(code, 1)
            self.assertIn("send is off", said)
            self.assertEqual(command("--config", file, "switches", "send=on")[0], 0)
            self.assertTrue(switches.load(Path(file))["send"])
            for arguments, name in ((["send", "239.69.1.1", "--seconds", "1"], "multicast"),
                                    (["send", "127.0.0.1", "--seconds", "1", "--announce"], "announce"),
                                    (["discover"], "discover")):
                code, said = command("--config", file, *arguments)
                self.assertEqual(code, 1, arguments)
                self.assertIn(f"{name} is off", said)
            for wrong in ("send=maybe", "other=on"):
                self.assertEqual(command("--config", file, "switches", wrong)[0], 1)
            Path(file).write_text('{"send": 1}', encoding="utf-8")
            self.assertEqual(command("--config", file, "send", "127.0.0.1")[0], 1)

    def test_the_parts_of_the_receiver_can_be_turned_off(self):
        order = [0, 2, 1, 3]
        plain = JitterBuffer(96, 16, 48000, 2, reorder=False, fill_losses=False, statistics=False)
        out = []
        for at, number in enumerate(order):
            out += plain.push(hand_packet(number), at * 0.003)
        out += plain.flush()
        self.assertEqual((plain.stats.lost, plain.stats.late, plain.stats.silent_frames, plain.stats.jitter_us),
                         (1, 1, 0, 0.0))
        self.assertEqual(len(out), 3 * 48 * 2)


class CommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        file = Path(folder.name) / "aes67.json"
        switches.change(file, [f"{name}=on" for name in switches.DEFAULTS])
        before = os.environ.get("NEXUSWAVE_AES67_CONFIG")
        os.environ["NEXUSWAVE_AES67_CONFIG"] = str(file)
        self.addCleanup(lambda: os.environ.__setitem__("NEXUSWAVE_AES67_CONFIG", before) if before
                        else os.environ.pop("NEXUSWAVE_AES67_CONFIG"))

    def test_two_paths_reports_and_a_common_clock(self):
        port = free_port()
        second = port + 10 if port < 65000 else port - 10
        clock_port = random.randrange(20000, 60000)
        common = ["--interface", "127.0.0.1", "--ptp", "--ptp-port", str(clock_port), "--rtcp"]
        with tempfile.TemporaryDirectory() as folder, ptp.Clock("leader", "127.0.0.1", 0, clock_port):
            description, sound = Path(folder) / "two.sdp", Path(folder) / "two.wav"
            stream = sdp.Stream("127.0.0.1", port, 96, 24, 48000, 2, ptime_ms=1.0, name="two",
                                mediaclk="direct=0", second=("127.0.0.1", second))
            description.write_text(sdp.build(stream, "127.0.0.1"), encoding="utf-8", newline="")
            heard = io.StringIO()
            result: list[int] = []

            def listen() -> None:
                result.append(main(["aes67", "receive", str(description), "--seconds", "20", "--idle", "1",
                                    "--wav", str(sound), "--link-offset", "200", *common]))

            with contextlib.redirect_stdout(heard):
                thread = threading.Thread(target=listen)
                thread.start()
                deadline = time.monotonic() + 10
                while "listening" not in heard.getvalue() and time.monotonic() < deadline:
                    time.sleep(0.05)
                code = main(["aes67", "send", "127.0.0.1", "--port", str(port), "--dup", "127.0.0.1",
                             "--dup-port", str(second), "--seconds", "7", *common])
                thread.join(30)
            said = heard.getvalue()
            self.assertEqual((code, result), (0, [0]), said)
            self.assertIn("PTP followed here", said)
            self.assertIn("sent 7000 packets", said)
            self.assertIn("received=7000 lost=0", said)
            self.assertIn("redundant=7000", said)
            self.assertIn("link_offset_ms=200", said)
            self.assertIn("receiver report: lost=0", said)
            with wave.open(str(sound)) as out:
                self.assertAlmostEqual(out.getnframes(), 336000, delta=200)

    def test_refusals(self):
        for arguments in (["send", "8.8.8.8"], ["sdp", "239.1.1.1", "--port", "80"],
                          ["sdp", "239.1.1.1", "--channels", "8", "--ptime", "4"],
                          ["send", "127.0.0.1", "--seconds", "0"], ["discover", "--sap-group", "10.0.0.1"]):
            code, said = command(*arguments)
            self.assertEqual(code, 1, arguments)
            self.assertIn("AES67=FAIL", said)

    def test_what_is_sent_is_received_and_announced(self):
        port = free_port()
        with tempfile.TemporaryDirectory() as folder:
            description, source, heard = Path(folder) / "s.sdp", Path(folder) / "in.wav", Path(folder) / "out.wav"
            code, text = command("sdp", "127.0.0.1", "--port", str(port), "--bits", "24")
            self.assertEqual(code, 0, text)
            description.write_bytes(text.encode())
            values = [int(100000 * math.sin(n / 7)) for n in range(48000)]
            with wave.open(str(source), "wb") as audio:
                audio.setnchannels(2)
                audio.setsampwidth(3)
                audio.setframerate(48000)
                audio.writeframes(b"".join(v.to_bytes(3, "little", signed=True) * 2 for v in values))
            results: list = []
            hearing = threading.Thread(target=lambda: results.append(main(
                ["aes67", "receive", str(description), "--seconds", "120", "--idle", "3", "--wav", str(heard)])))
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                hearing.start()
                for _ in range(500):
                    if "listening" in said.getvalue():
                        break
                    time.sleep(0.01)
                sent = main(["aes67", "send", "127.0.0.1", "--port", str(port), "--seconds", "1", "--wav",
                             str(source)])
                hearing.join(150)
            self.assertEqual((sent, results), (0, [0]), said.getvalue())
            self.assertIn("received=1000 lost=0 reordered=0 duplicates=0", said.getvalue())
            self.assertIn("clock reference of the sender: local", said.getvalue())
            with wave.open(str(heard), "rb") as audio:
                self.assertEqual(audio.getnframes(), 48000)
                data = audio.readframes(48000)
            self.assertEqual([int.from_bytes(data[at:at + 3], "little", signed=True) for at in range(0, 6000, 6)],
                             values[:1000])

    def test_a_multicast_stream_and_its_announcement(self):
        try:
            with net.receiver("239.69.200.1", free_port(), "127.0.0.1"), net.sender("127.0.0.1"):
                pass
        except OSError as error:
            self.skipTest(f"no multicast on the loopback: {error}")
        said = io.StringIO()
        results: list = []
        finding = threading.Thread(target=lambda: results.append(main(["aes67", "discover", "--seconds", "3"])))
        with contextlib.redirect_stdout(said):
            finding.start()
            time.sleep(0.5)
            with net.sender("127.0.0.1") as sock:
                description = sdp.build(sdp.Stream("239.69.200.1", 5004, name="Found me"), "127.0.0.1")
                sock.sendto(sap.build(description, "127.0.0.1"), (sap.GROUP, sap.PORT))
            finding.join(30)
        self.assertEqual(results, [0])
        self.assertIn("Found me: 239.69.200.1:5004 L24/48000/2 from 127.0.0.1", said.getvalue())


if __name__ == "__main__":
    unittest.main()
