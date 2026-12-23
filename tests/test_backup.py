"""NEXUSWAVE-TOOLS - backup and restore of the settings and data of a machine, over a temporary folder.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nexuswave_tools import backup
from nexuswave_tools.cli import main


def cli(*args):
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = main(list(args))
    return code, buffer.getvalue()


def archive(path, names, schema=backup.SCHEMA, kind=tarfile.REGTYPE):
    with tarfile.open(path, "w:gz") as handle:
        for name, data, entry_kind in [("backup.json", json.dumps({"schema": schema}).encode(), tarfile.REGTYPE),
                                       *((name, b"x", kind) for name in names)]:
            info = tarfile.TarInfo(name)
            info.type = entry_kind
            info.size = len(data) if entry_kind == tarfile.REGTYPE else 0
            info.linkname = "/etc/passwd" if entry_kind == tarfile.SYMTYPE else ""
            handle.addfile(info, io.BytesIO(data) if info.size else None)


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.machine = self.base / "machine"
        self.file = self.base / "all.tgz"
        self.settings = self.machine / "opt" / "nexuswave" / "etc" / "server.env"
        self.users = self.machine / "var" / "lib" / "nexuswave" / "users.json"
        for path, text in ((self.settings, "NEXUSWAVE_ADMIN_TOKEN=made-up\n"), (self.users, "[]")):
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf-8")
        patcher = mock.patch.object(backup, "running_services", return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)


class RoundTripTest(Base):
    def test_what_was_lost_comes_back(self):
        code, text = cli("backup", "create", str(self.file), "--root", str(self.machine))
        self.assertEqual(code, 0, text)
        self.assertIn("2 files", text)
        self.assertNotIn("made-up", text)
        if os.name == "posix":
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.users.unlink()
        self.settings.write_text("changed", encoding="utf-8")
        extra = self.users.parent / "new.json"
        extra.write_text("{}", encoding="utf-8")

        code, text = cli("backup", "restore", str(self.file), "--root", str(self.machine))
        self.assertEqual(code, 0, text)
        self.assertIn("nothing was changed", text)
        self.assertFalse(self.users.exists())

        code, text = cli("backup", "restore", str(self.file), "--root", str(self.machine), "--apply")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.users.read_text(encoding="utf-8"), "[]")
        self.assertEqual(self.settings.read_text(encoding="utf-8"), "NEXUSWAVE_ADMIN_TOKEN=made-up\n")
        self.assertTrue(extra.exists(), "a file that is not in the backup stays")
        self.assertEqual(list(self.machine.rglob("*.restore")), [])

    def test_a_backup_is_never_written_over(self):
        self.file.write_bytes(b"older")
        code, text = cli("backup", "create", str(self.file), "--root", str(self.machine))
        self.assertEqual(code, 1)
        self.assertIn("never written over", text)
        self.assertEqual(self.file.read_bytes(), b"older")

    def test_nothing_to_keep(self):
        code, text = cli("backup", "create", str(self.file), "--root", str(self.base / "empty"))
        self.assertEqual(code, 1)
        self.assertIn("nothing to keep", text)
        self.assertFalse(self.file.exists())

    def test_running_services_stop_a_restore(self):
        cli("backup", "create", str(self.file), "--root", str(self.machine))
        self.users.unlink()
        with mock.patch.object(backup, "running_services", return_value=["nexuswave-server"]):
            code, text = cli("backup", "restore", str(self.file), "--root", str(self.machine), "--apply")
        self.assertEqual(code, 1)
        self.assertIn("nexuswave-server", text)
        self.assertFalse(self.users.exists())


class RefusalTest(Base):
    def refused(self):
        code, text = cli("backup", "restore", str(self.file), "--root", str(self.machine), "--apply")
        self.assertEqual(code, 1, text)
        self.assertIn("BACKUP=FAIL", text)

    def test_entries_outside_the_two_folders(self):
        good = "opt/nexuswave/etc/first"
        for name in ("etc/passwd", "../x", "/etc/passwd", "opt/nexuswave/etc/../../x", "opt/nexuswave/etcetera", "var/lib"):
            with self.subTest(name):
                archive(self.file, [good, name])
                self.refused()
                self.assertFalse((self.machine / good).exists(), "nothing is written when one entry is wrong")

    def test_links_and_other_kinds(self):
        archive(self.file, ["var/lib/nexuswave/link"], kind=tarfile.SYMTYPE)
        self.refused()

    def test_another_kind_of_file(self):
        archive(self.file, [], schema="other/1")
        self.refused()
        self.file.write_bytes(b"not an archive")
        self.refused()

    @unittest.skipUnless(os.name == "posix", "needs links")
    def test_a_link_on_the_way_is_not_written_through(self):
        cli("backup", "create", str(self.file), "--root", str(self.machine))
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        self.users.unlink()
        self.users.parent.rmdir()
        os.symlink(elsewhere, self.users.parent)
        self.refused()
        self.assertEqual(list(elsewhere.iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "needs links")
    def test_a_link_in_the_data_is_left_out(self):
        os.symlink("/etc/hostname", self.users.parent / "link")
        code, text = cli("backup", "create", str(self.file), "--root", str(self.machine))
        self.assertEqual(code, 0, text)
        self.assertIn("left out", text)


if __name__ == "__main__":
    unittest.main()
