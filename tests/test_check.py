"""NEXUSWAVE-TOOLS - tests of the manifest checks.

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
from nexuswave_tools.cli import main

GOOD = {"name": "NEXUSWAVE-X", "version": "0.0.1", "native_version": "0.0.1", "maturity": "scaffolding",
        "evidence": "none", "hardware_bound": False}


def make(base, name="NEXUSWAVE-X", manifest=None, pyproject=None):
    repo = Path(base) / name
    repo.mkdir(exist_ok=True)
    if manifest is not None:
        (repo / "nexuswave.project.json").write_text(json.dumps(manifest), encoding="utf-8")
    if pyproject is not None:
        (repo / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    return repo


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "config" / "checks.json")
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def problems(self, **changes):
        manifest = {**GOOD, **changes}
        manifest = {key: value for key, value in manifest.items() if value is not None}
        return check_manifest(make(self.folder.name, manifest=manifest), self.config)

    def test_consistent_manifest(self):
        self.assertEqual(self.problems(), [])

    def test_simulator_evidence_is_allowed_while_scaffolding(self):
        self.assertEqual(self.problems(evidence="simulator"), [])

    def test_bench_evidence_is_not_allowed_while_scaffolding(self):
        self.assertEqual(self.problems(evidence="bench"),
                         ["NEXUSWAVE-X: evidence 'bench' is not allowed at maturity 'scaffolding'"])

    def test_unknown_levels(self):
        found = self.problems(evidence="verified", maturity="gold")
        self.assertIn("NEXUSWAVE-X: evidence 'verified' is not a known level", found)
        self.assertIn("NEXUSWAVE-X: maturity 'gold' is not a known level", found)

    def test_missing_key(self):
        self.assertEqual(self.problems(hardware_bound=None), ["NEXUSWAVE-X: key 'hardware_bound' is missing"])

    def test_hardware_bound_must_be_boolean(self):
        self.assertEqual(self.problems(hardware_bound="no"), ["NEXUSWAVE-X: hardware_bound must be true or false"])

    def test_native_version_must_match(self):
        self.assertEqual(self.problems(native_version="0.0.2"),
                         ["NEXUSWAVE-X: version '0.0.1' differs from native_version '0.0.2'"])

    def test_packaging_version_must_match(self):
        repo = make(self.folder.name, manifest=GOOD, pyproject='[project]\nname = "x"\nversion = "0.0.2"\n')
        self.assertEqual(check_manifest(repo, self.config),
                         ["NEXUSWAVE-X: pyproject.toml says 0.0.2 but the manifest says 0.0.1"])

    def test_missing_and_broken_manifest(self):
        self.assertEqual(check_manifest(make(self.folder.name), self.config),
                         ["NEXUSWAVE-X: nexuswave.project.json is missing"])
        (Path(self.folder.name) / "NEXUSWAVE-X" / "nexuswave.project.json").write_text("{", encoding="utf-8")
        self.assertTrue(check_manifest(Path(self.folder.name) / "NEXUSWAVE-X", self.config)[0].startswith(
            "NEXUSWAVE-X: manifest is not valid JSON"))

    def test_folder_in_name_order(self):
        make(self.folder.name, "NEXUSWAVE-B", {**GOOD, "evidence": "bench"})
        make(self.folder.name, "NEXUSWAVE-A", {**GOOD, "evidence": "bench"})
        found = check_folder(Path(self.folder.name), self.config)
        self.assertEqual([line.split(":")[0] for line in found], ["NEXUSWAVE-A", "NEXUSWAVE-B"])

    def test_command_line(self):
        make(self.folder.name, manifest=GOOD)
        self.assertEqual(main(["check", self.folder.name]), 0)
        make(self.folder.name, "NEXUSWAVE-Y", {**GOOD, "evidence": "bench"})
        self.assertEqual(main(["check", self.folder.name]), 1)

    def test_command_line_with_own_configuration(self):
        make(self.folder.name, manifest={**GOOD, "evidence": "bench"})
        relaxed = {**self.config, "evidence_allowed_by_maturity": {}}
        path = Path(self.folder.name) / "checks.json"
        path.write_text(json.dumps(relaxed), encoding="utf-8")
        self.assertEqual(main(["check", self.folder.name, "--config", str(path)]), 0)

    def test_shipped_configuration_is_consistent(self):
        for key in ("required_keys", "evidence_levels", "maturity_levels", "evidence_allowed_by_maturity", "version_files"):
            self.assertIn(key, self.config)
        for maturity, levels in self.config["evidence_allowed_by_maturity"].items():
            self.assertIn(maturity, self.config["maturity_levels"])
            self.assertTrue(set(levels) <= set(self.config["evidence_levels"]))


if __name__ == "__main__":
    unittest.main()
