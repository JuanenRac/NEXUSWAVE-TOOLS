"""NEXUSWAVE-TOOLS - tests of the version report.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import tempfile

from nexuswave_tools.cli import main
from nexuswave_tools.report import collect


class ReportTest(unittest.TestCase):
    def test_report(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder) / "NEXUSWAVE-X"
            repo.mkdir()
            (repo / "nexuswave.project.json").write_text(
                json.dumps({"name": "NEXUSWAVE-X", "version": "0.0.1", "maturity": "scaffolding"}), encoding="utf-8")
            self.assertEqual(collect(Path(folder)), [("NEXUSWAVE-X", "0.0.1", "scaffolding")])
            self.assertEqual(main(["report", folder]), 0)

    def test_empty_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(main(["report", folder]), 1)


if __name__ == "__main__":
    unittest.main()
