"""NEXUSWAVE-TOOLS - cut or strange answers of a server and the refusals of the signing step. No network beyond loopback.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""
import hashlib
import json
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nexuswave_tools import signing
from nexuswave_tools.server_check import check_server

COMMIT = "b" * 40


class ServerAnswerTest(unittest.TestCase):
    def answering(self, answer: bytes) -> str:
        listener = socket.create_server(("127.0.0.1", 0))

        def serve() -> None:
            client, _ = listener.accept()
            with client:
                request = b""
                while b"\r\n\r\n" not in request:
                    request += client.recv(4096)
                client.sendall(answer)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        self.addCleanup(listener.close)
        self.addCleanup(thread.join, 5)
        return f"http://127.0.0.1:{listener.getsockname()[1]}"

    def test_an_answer_cut_short_is_not_read_as_health(self):
        url = self.answering(b"HTTP/1.1 200 OK\r\ncontent-length: 100\r\n\r\n{")
        self.assertEqual(check_server(url, timeout=2), (["/healthz answered something else than expected"], 2))

    def test_an_answer_that_is_not_http_is_unreachable(self):
        url = self.answering(b"not an HTTP answer\r\n\r\n")
        self.assertEqual(check_server(url, timeout=2), (["/healthz cannot be reached"], 2))

    def test_a_port_that_is_not_a_number_is_reported(self):
        lines, code = check_server("http://127.0.0.1:port", timeout=1)
        self.assertEqual((lines, code), (["/healthz cannot be reached"], 2))


class SigningRefusalTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)

    def refused(self, reason, function, *args):
        with self.assertRaisesRegex(signing.SigningError, reason):
            function(*args)

    def build(self, sums: str | None = None, **manifest) -> Path:
        (self.base / "a.tgz").write_bytes(b"content")
        line = f"{hashlib.sha256(b'content').hexdigest()}  a.tgz\n"
        (self.base / "SHA256SUMS").write_text(line if sums is None else sums, encoding="utf-8")
        described = {"repository": "JuanenRac/NEXUSWAVE-SERVER", "version": "1.2.3", "commit": COMMIT, **manifest}
        (self.base / "build-manifest.json").write_text(json.dumps(described), encoding="utf-8")
        return self.base

    def test_a_good_build_lists_its_files_also_with_a_dot_slash_and_empty_lines(self):
        line = f"\n{hashlib.sha256(b'content').hexdigest()}  ./a.tgz\n\n"
        self.assertEqual(signing.check_build(self.build(line), "server"),
                         ("1.2.3", COMMIT, ["a.tgz", "SHA256SUMS", "build-manifest.json"]))

    def test_every_damaged_build_is_refused(self):
        self.refused("missing or cannot be read", signing.check_build, self.base, "server")
        self.refused("not a hash and a file name", signing.check_build, self.build("abc  a.tgz\n"), "server")
        self.refused("not a hash and a file name", signing.check_build, self.build(f"{'0' * 64}  ../a.tgz\n"), "server")
        self.refused("does not match", signing.check_build, self.build(f"{'0' * 64}  gone.tgz\n"), "server")
        for changes in ({"version": "1.2"}, {"version": "1.2.3-rc"}, {"commit": "b" * 39}, {"commit": "B" * 40}):
            self.refused("no valid version or commit", signing.check_build, self.build(**changes), "server")
        folder = self.build()
        (folder / "build-manifest.json").write_text("[]", encoding="utf-8")
        self.refused("not one of NEXUSWAVE-SERVER", signing.check_build, folder, "server")
        (folder / "build-manifest.json").write_bytes(b"\xff")
        self.refused("missing or cannot be read", signing.check_build, folder, "server")

    def test_a_program_that_is_not_there_or_fails_says_why_unless_quiet(self):
        self.refused("is not installed", signing.execute, ["nexuswave-no-such-program"])
        program = [sys.executable, "-c", "import sys; print('noise'); print('FAIL the reason', file=sys.stderr); sys.exit(3)"]
        self.refused("failed: FAIL the reason$", signing.execute, program)
        with self.assertRaises(signing.SigningError) as caught:
            signing.execute(program, quiet=True)
        self.assertNotIn("reason", str(caught.exception))
        self.refused("failed: last$", signing.execute, [sys.executable, "-c", "print('first'); print('last'); raise SystemExit(1)"])
        self.refused("failed$", signing.execute, [sys.executable, "-c", "raise SystemExit(1)"])
        self.assertEqual(signing.execute([sys.executable, "-c", "print('ok')"]).strip(), "ok")

    def test_missing_scripts_public_key_source_and_runs(self):
        self.refused("is missing below", signing.script, self.base, "server", "release_sign.mjs")
        self.refused("no public key", signing.expected_public_key, self.base)
        header = self.base / "NEXUSWAVE-HMI-LOCAL" / "core" / "update_trust.hpp"
        header.parent.mkdir(parents=True)
        header.write_text('kUpdatePublicKey = "1234";', encoding="utf-8")
        self.refused("no public key", signing.expected_public_key, self.base)
        self.refused("not a run number", signing.resolve_source, "server", str(self.base / "absent"))
        self.assertEqual(signing.resolve_source("server", "41"), ("41", None))
        with mock.patch.object(signing, "execute", return_value="[]"):
            self.refused("no successful package-build.yml run", signing.resolve_source, "server", "latest")

    def test_a_public_key_that_is_not_hexadecimal_is_refused(self):
        key = self.base / "key.pem"
        key.write_text("throwaway", encoding="utf-8")
        with mock.patch.object(signing, "check_key"):
            self.refused("64 hexadecimal digits", signing.sign_releases, {}, self.base, key, None, "A" * 64)

    def test_a_signature_file_that_does_not_describe_its_package_is_refused(self):
        name = "nexuswave-server-1.2.3.tgz"
        (self.base / name).write_bytes(b"content")
        good = {"component": "server", "version": "1.2.3", "sha256": hashlib.sha256(b"content").hexdigest(), "signature": "c" * 128}
        bad = [None, "[]", "{", json.dumps({}), *(json.dumps({**good, key: value}) for key, value in
               (("component", "studio"), ("version", "1.2.4"), ("sha256", "0" * 64), ("signature", "c" * 127)))]
        for text in bad:
            if text is not None:
                (self.base / f"{name}.sig.json").write_text(text, encoding="utf-8")
            with mock.patch.object(signing, "execute") as execute:
                self.refused("does not describe", signing.check_signatures, self.base, "server", "1.2.3", "d" * 64)
            execute.assert_not_called()

    def test_notes_come_from_the_section_of_the_version(self):
        self.assertIsNone(signing.release_notes(self.base, "server", "1.2.3"))
        changelog = self.base / "NEXUSWAVE-SERVER" / "CHANGELOG.md"
        changelog.parent.mkdir()
        changelog.write_text("## [1.2.3]\n\n## [1.2.2] - x\n\n- Old.\n", encoding="utf-8")
        self.assertIsNone(signing.release_notes(self.base, "server", "1.2.3"))
        self.assertEqual(signing.release_notes(self.base, "server", "1.2.2"), "- Old.\n")
        self.assertIsNone(signing.release_notes(self.base, "server", "9.9.9"))

    def test_the_publishing_line_quotes_paths_and_asks_for_notes(self):
        release = signing.Release("server", "1.2.3", COMMIT, self.base / "it's", ["a.tgz"])
        line = signing.publish_line(release, None)
        self.assertIn("it''s", line)
        self.assertTrue(line.endswith("--generate-notes"), line)
        self.assertIn("--notes-file 'n.md'", signing.publish_line(release, Path("n.md")))


if __name__ == "__main__":
    unittest.main()
