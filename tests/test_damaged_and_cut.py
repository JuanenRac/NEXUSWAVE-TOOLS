"""NEXUSWAVE-TOOLS - damaged backups, interrupted restores and arguments out of range.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""
import contextlib
import io
import random
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nexuswave_tools import backup
from nexuswave_tools.cli import main


def said(*arguments):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(list(arguments))
    return code, out.getvalue()


class Folder(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.root = self.folder / "machine"
        settings = self.root / "opt" / "nexuswave" / "etc"
        settings.mkdir(parents=True)
        (settings / "token").write_bytes(random.Random(7).randbytes(60000))
        self.archive = self.folder / "keep.tar.gz"
        backup.create(self.archive, self.root)


class DamagedBackupTest(Folder):
    def test_a_backup_with_bytes_changed_is_refused_or_read_whole(self):
        original = self.archive.read_bytes()
        chance = random.Random(2026)
        for case in range(150):
            data = bytearray(original)
            for _ in range(chance.randint(1, 4)):
                at = chance.randrange(min(len(data), 400) if case % 2 else len(data))
                data[at] ^= chance.randrange(1, 256)
            self.archive.write_bytes(data)
            try:
                backup.read(self.archive)
            except backup.BackupError:
                pass

    def test_a_cut_backup_is_refused_on_the_command_line(self):
        data = self.archive.read_bytes()
        for size in (0, 1, 10, len(data) // 2):
            self.archive.write_bytes(data[:size])
            code, text = said("backup", "restore", str(self.archive), "--root", str(self.folder / "other"))
            self.assertEqual(code, 1, size)
            self.assertIn("BACKUP=FAIL", text)
        self.assertFalse((self.folder / "other").exists())

    def test_a_file_that_is_another_archive_is_refused(self):
        with tarfile.open(self.archive, "w:gz") as archive:
            header = tarfile.TarInfo("something")
            archive.addfile(header, io.BytesIO(b""))
        with self.assertRaises(backup.BackupError):
            backup.read(self.archive)


class InterruptedRestoreTest(Folder):
    def test_no_second_file_stays_when_a_step_fails(self):
        target = self.folder / "other"
        for name in ("_own", "os.replace"):
            where = "nexuswave_tools.backup." + name
            real = backup._own

            def refuse(*arguments, _real=real, _name=name):
                if _name == "_own" and arguments[0].is_dir():
                    return _real(*arguments)
                raise OSError("no space left")

            with mock.patch(where, refuse), self.assertRaises(OSError):
                backup.restore(self.archive, target)
            self.assertEqual(list(target.rglob("*.restore")), [], name)


class ArgumentLimitsTest(unittest.TestCase):
    def test_times_that_are_not_times_are_refused(self):
        for value in ("nan", "inf", "0", "-1", "86401"):
            code, text = said("aes67", "ptp", "--seconds", value)
            self.assertEqual(code, 1, value)
            self.assertIn("AES67=FAIL", text)

    def test_a_link_offset_out_of_range_is_refused(self):
        for value in ("nan", "inf", "-5"):
            code, text = said("aes67", "receive", "none.sdp", "--link-offset", value)
            self.assertEqual(code, 1, value)
            self.assertIn("link offset", text)


if __name__ == "__main__":
    unittest.main()
