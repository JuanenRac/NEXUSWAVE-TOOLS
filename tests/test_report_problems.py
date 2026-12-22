"""NEXUSWAVE-TOOLS - the version report names broken manifests; minified package files are read.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nexuswave_tools.check import declared_version
from nexuswave_tools.cli import main
from nexuswave_tools.report import collect, collect_with_problems

GOOD = {"name": "NEXUSWAVE-OK", "version": "0.0.1", "maturity": "scaffolding"}


class ReportProblemsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.add("NEXUSWAVE-OK", json.dumps(GOOD))

    def add(self, name, text):
        (self.base / name).mkdir()
        (self.base / name / "nexuswave.project.json").write_text(text, encoding="utf-8")

    def test_invalid_json_is_reported_and_the_others_are_kept(self):
        self.add("NEXUSWAVE-BAD", "{not json")
        rows, problems = collect_with_problems(self.base)
        self.assertEqual(rows, [("NEXUSWAVE-OK", "0.0.1", "scaffolding")])
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("NEXUSWAVE-BAD: manifest is not valid JSON"))

    def test_missing_key_is_reported(self):
        self.add("NEXUSWAVE-BAD", json.dumps({"name": "NEXUSWAVE-BAD", "version": "0.0.1"}))
        _, problems = collect_with_problems(self.base)
        self.assertEqual(problems, ["NEXUSWAVE-BAD: key 'maturity' is missing"])

    def test_non_object_is_reported(self):
        self.add("NEXUSWAVE-BAD", "[1, 2]")
        _, problems = collect_with_problems(self.base)
        self.assertEqual(problems, ["NEXUSWAVE-BAD: manifest is not a JSON object"])

    def test_undecodable_file_is_reported(self):
        (self.base / "NEXUSWAVE-BAD").mkdir()
        (self.base / "NEXUSWAVE-BAD" / "nexuswave.project.json").write_bytes(b"\xff\xfe\x00{")
        _, problems = collect_with_problems(self.base)
        self.assertEqual(len(problems), 1)

    def test_collect_never_raises(self):
        self.add("NEXUSWAVE-BAD", "")
        self.assertEqual(collect(self.base), [("NEXUSWAVE-OK", "0.0.1", "scaffolding")])

    def test_command_line_prints_problems_and_fails(self):
        self.add("NEXUSWAVE-BAD", "{")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = main(["report", str(self.base)])
        self.assertEqual(code, 1)
        self.assertIn("NEXUSWAVE-OK", buffer.getvalue())
        self.assertIn("NEXUSWAVE-BAD: manifest is not valid JSON", buffer.getvalue())

    def test_minified_package_json_version_is_found(self):
        (self.base / "NEXUSWAVE-OK" / "package.json").write_text(
            '{"name":"x","native_version":"9.9.9","version":"1.2.3"}', encoding="utf-8")
        self.assertEqual(declared_version(self.base / "NEXUSWAVE-OK", ["package.json"]), ("package.json", "1.2.3"))

    def test_minified_version_first_key_and_native_version_not_confused(self):
        (self.base / "NEXUSWAVE-OK" / "package.json").write_text('{"version":"3.0.0"}', encoding="utf-8")
        self.assertEqual(declared_version(self.base / "NEXUSWAVE-OK", ["package.json"]), ("package.json", "3.0.0"))
        (self.base / "NEXUSWAVE-OK" / "package.json").write_text('{"native_version":"9.9.9"}', encoding="utf-8")
        self.assertIsNone(declared_version(self.base / "NEXUSWAVE-OK", ["package.json"]))


if __name__ == "__main__":
    unittest.main()
