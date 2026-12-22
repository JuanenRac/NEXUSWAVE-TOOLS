"""NEXUSWAVE-TOOLS - a manifest or packaging file that cannot be read is a problem line, not a crash.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nexuswave_tools.check import check_folder, check_manifest, load_config

GOOD = {"name": "NEXUSWAVE-X", "version": "0.0.1", "native_version": "0.0.1", "maturity": "scaffolding",
        "evidence": "none", "hardware_bound": False}


class UnreadableFilesTest(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "config" / "checks.json")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.repo = self.base / "NEXUSWAVE-X"
        self.repo.mkdir()

    def test_a_manifest_that_is_not_text_is_reported(self):
        (self.repo / "nexuswave.project.json").write_bytes(b"\xff\xfe\x00{")
        self.assertEqual(check_manifest(self.repo, self.config), ["NEXUSWAVE-X: manifest cannot be read"])

    def test_a_manifest_that_is_a_folder_is_reported(self):
        (self.repo / "nexuswave.project.json").mkdir()
        self.assertEqual(check_manifest(self.repo, self.config), ["NEXUSWAVE-X: manifest cannot be read"])

    def test_a_packaging_file_that_is_not_text_is_reported(self):
        (self.repo / "nexuswave.project.json").write_text(json.dumps(GOOD), encoding="utf-8")
        (self.repo / "pyproject.toml").write_bytes(b"\xff\xfe\x00version")
        self.assertEqual(check_manifest(self.repo, self.config), ["NEXUSWAVE-X: a packaging file cannot be read"])

    def test_one_unreadable_repository_does_not_stop_the_folder(self):
        (self.repo / "nexuswave.project.json").write_bytes(b"\xff\xfe")
        other = self.base / "NEXUSWAVE-Y"
        other.mkdir()
        (other / "nexuswave.project.json").write_text(json.dumps({**GOOD, "name": "NEXUSWAVE-Y", "maturity": "bogus"}), encoding="utf-8")
        problems = check_folder(self.base, self.config)
        self.assertIn("NEXUSWAVE-X: manifest cannot be read", problems)
        self.assertTrue(any(line.startswith("NEXUSWAVE-Y: maturity") for line in problems), problems)


if __name__ == "__main__":
    unittest.main()
