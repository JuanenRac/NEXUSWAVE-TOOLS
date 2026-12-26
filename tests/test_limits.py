"""NEXUSWAVE-TOOLS - limits and contract of the manifest checks and of the version report.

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

from nexuswave_tools.check import check_folder, check_manifest, declared_version, load_config
from nexuswave_tools.cli import main
from nexuswave_tools.report import collect

GOOD = {"name": "NEXUSWAVE-X", "version": "0.0.1", "native_version": "0.0.1", "maturity": "scaffolding",
        "evidence": "none", "hardware_bound": False}
FILES = ["pyproject.toml", "package.json"]


class Base(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "config" / "checks.json")
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.base = Path(self.folder.name)

    def repo(self, name="NEXUSWAVE-X", manifest=GOOD, raw=None, **files):
        path = self.base / name
        path.mkdir(exist_ok=True)
        if raw is not None:
            (path / "nexuswave.project.json").write_text(raw, encoding="utf-8")
        elif manifest is not None:
            (path / "nexuswave.project.json").write_text(json.dumps(manifest), encoding="utf-8")
        for file, text in files.items():
            (path / file.replace("_", ".")).write_text(text, encoding="utf-8")
        return path

    def run_cli(self, *args):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = main(list(args))
        return code, buffer.getvalue()


class DeclaredVersionTest(Base):
    def test_toml_and_json_styles(self):
        repo = self.repo(manifest=None, pyproject_toml='[project]\nversion = "1.2.3"\n')
        self.assertEqual(declared_version(repo, FILES), ("pyproject.toml", "1.2.3"))
        other = self.repo("NEXUSWAVE-Y", manifest=None, package_json='{\n  "version": "4.5.6"\n}')
        self.assertEqual(declared_version(other, FILES), ("package.json", "4.5.6"))

    def test_first_file_that_declares_wins(self):
        repo = self.repo(manifest=None, pyproject_toml='version = "1.0.0"', package_json='{"version": "2.0.0"}')
        self.assertEqual(declared_version(repo, FILES), ("pyproject.toml", "1.0.0"))

    def test_a_file_without_a_version_falls_through_to_the_next(self):
        repo = self.repo(manifest=None, pyproject_toml='[project]\nname = "x"\n', package_json='{\n  "version": "2.0.0"\n}')
        self.assertEqual(declared_version(repo, FILES), ("package.json", "2.0.0"))

    def test_nothing_declared(self):
        self.assertIsNone(declared_version(self.repo(manifest=None), FILES))
        self.assertIsNone(declared_version(self.repo("NEXUSWAVE-Y", manifest=None, pyproject_toml=""), FILES))
        self.assertIsNone(declared_version(self.base / "missing", FILES))

    def test_no_file_names_means_nothing_declared(self):
        repo = self.repo(manifest=None, pyproject_toml='version = "1.0.0"')
        self.assertIsNone(declared_version(repo, []))

    def test_only_a_version_key_counts(self):
        repo = self.repo(manifest=None, pyproject_toml='name = "x"\nnative_version = "9.9.9"\n')
        self.assertIsNone(declared_version(repo, FILES))


class MalformedManifestTest(Base):
    def test_manifest_that_is_not_an_object_is_reported_not_raised(self):
        for raw in ("[]", "null", '"text"', "3", "true"):
            with self.subTest(raw):
                self.assertEqual(check_manifest(self.repo(raw=raw), self.config),
                                 ["NEXUSWAVE-X: manifest is not a JSON object"])

    def test_empty_manifest_file_is_invalid_json(self):
        found = check_manifest(self.repo(raw=""), self.config)
        self.assertEqual(len(found), 1)
        self.assertIn("not valid JSON", found[0])

    def test_empty_object_reports_every_required_key_once(self):
        found = check_manifest(self.repo(manifest={}), self.config)
        self.assertEqual(found, [f"NEXUSWAVE-X: key {key!r} is missing" for key in self.config["required_keys"]])

    def test_unhashable_values_are_reported_not_raised(self):
        for field in ("maturity", "evidence"):
            for value in ([], ["alpha"], {"a": 1}):
                with self.subTest(field=field, value=value):
                    found = check_manifest(self.repo(manifest={**GOOD, field: value}), self.config)
                    self.assertIn(f"NEXUSWAVE-X: {field} {value!r} is not a known level", found)

    def test_wrong_types_of_the_version(self):
        found = check_manifest(self.repo(manifest={**GOOD, "version": 1, "native_version": 1}), self.config)
        self.assertEqual(found, [])
        found = check_manifest(self.repo(manifest={**GOOD, "version": 1}), self.config)
        self.assertEqual(found, ["NEXUSWAVE-X: version 1 differs from native_version '0.0.1'"])

    def test_null_values_count_as_present(self):
        found = check_manifest(self.repo(manifest={**GOOD, "evidence": None}), self.config)
        self.assertEqual(found, [])

    def test_hardware_bound_rejects_numbers_and_null(self):
        for value in (0, 1, None, "true", []):
            found = check_manifest(self.repo(manifest={**GOOD, "hardware_bound": value}), self.config)
            self.assertEqual(found, ["NEXUSWAVE-X: hardware_bound must be true or false"], repr(value))

    def test_hardware_bound_true_is_accepted(self):
        self.assertEqual(check_manifest(self.repo(manifest={**GOOD, "hardware_bound": True}), self.config), [])


class ConsistencyLimitsTest(Base):
    def test_every_level_pair_follows_the_configuration(self):
        allowed = self.config["evidence_allowed_by_maturity"]
        for maturity in self.config["maturity_levels"]:
            for evidence in self.config["evidence_levels"]:
                manifest = {**GOOD, "maturity": maturity, "evidence": evidence}
                found = check_manifest(self.repo(manifest=manifest), self.config)
                expected_ok = maturity not in allowed or evidence in allowed[maturity]
                self.assertEqual(found == [], expected_ok, f"{maturity}/{evidence}: {found}")

    def test_maturity_without_a_rule_allows_any_evidence(self):
        self.assertEqual(check_manifest(self.repo(manifest={**GOOD, "maturity": "established", "evidence": "field"}),
                                        self.config), [])

    def test_several_problems_come_in_a_fixed_order(self):
        manifest = {**GOOD, "evidence": "x", "maturity": "y", "hardware_bound": 1, "native_version": "9"}
        first = check_manifest(self.repo(manifest=manifest), self.config)
        self.assertEqual(first, check_manifest(self.repo(manifest=manifest), self.config))
        self.assertEqual(len(first), 4)
        self.assertIn("evidence 'x'", first[0])
        self.assertIn("maturity 'y'", first[1])

    def test_native_version_absent_is_not_compared(self):
        manifest = {key: value for key, value in GOOD.items() if key != "native_version"}
        self.assertEqual(check_manifest(self.repo(manifest=manifest), self.config),
                         ["NEXUSWAVE-X: key 'native_version' is missing"])

    def test_packaging_version_is_only_compared_when_the_manifest_has_one(self):
        manifest = {key: value for key, value in GOOD.items() if key not in ("version", "native_version")}
        found = check_manifest(self.repo(manifest=manifest, pyproject_toml='version = "7.7.7"'), self.config)
        self.assertEqual(sorted(found), sorted(f"NEXUSWAVE-X: key {key!r} is missing" for key in ("version", "native_version")))

    def test_matching_packaging_version_adds_no_problem(self):
        self.assertEqual(check_manifest(self.repo(pyproject_toml='[project]\nversion = "0.0.1"'), self.config), [])

    def test_check_does_not_write_anything(self):
        repo = self.repo(pyproject_toml='version = "0.0.1"')
        before = sorted(path.name for path in repo.iterdir())
        check_manifest(repo, self.config)
        self.assertEqual(sorted(path.name for path in repo.iterdir()), before)


class FolderLimitsTest(Base):
    def test_only_direct_children_are_checked(self):
        nested = self.base / "group" / "deep"
        nested.mkdir(parents=True)
        (nested / "nexuswave.project.json").write_text("{", encoding="utf-8")
        self.assertEqual(check_folder(self.base, self.config), [])

    def test_folders_without_a_manifest_are_ignored(self):
        self.repo("plain", manifest=None)
        self.assertEqual(check_folder(self.base, self.config), [])

    def test_missing_folder_and_empty_folder_are_clean(self):
        self.assertEqual(check_folder(self.base, self.config), [])
        self.assertEqual(check_folder(self.base / "nowhere", self.config), [])

    def test_a_broken_repository_does_not_hide_the_others(self):
        self.repo("NEXUSWAVE-A", raw="{")
        self.repo("NEXUSWAVE-B", manifest={**GOOD, "evidence": "bench"})
        self.repo("NEXUSWAVE-C")
        found = check_folder(self.base, self.config)
        self.assertEqual([line.split(":")[0] for line in found], ["NEXUSWAVE-A", "NEXUSWAVE-B"])

    def test_command_line_prints_one_line_per_problem(self):
        self.repo("NEXUSWAVE-B", manifest={**GOOD, "evidence": "x", "maturity": "gold"})
        code, output = self.run_cli("check", str(self.base))
        self.assertEqual(code, 1)
        self.assertEqual(len(output.splitlines()), 2)

    def test_clean_folder_prints_nothing(self):
        self.repo()
        self.assertEqual(self.run_cli("check", str(self.base)), (0, ""))

    def test_command_line_needs_a_command(self):
        with self.assertRaises(SystemExit):
            self.run_cli()

    def test_missing_configuration_file_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            self.run_cli("check", str(self.base), "--config", str(self.base / "none.json"))


class ShippedConfigurationTest(unittest.TestCase):
    def test_shipped_rules_accept_a_scaffolding_manifest_and_their_levels_are_ordered(self):
        config = load_config(ROOT / "config" / "checks.json")
        self.assertEqual(config["evidence_levels"][0], "none")
        self.assertEqual(config["maturity_levels"][0], "scaffolding")
        self.assertEqual(len(set(config["required_keys"])), len(config["required_keys"]))
        for key in ("evidence", "hardware_bound", "native_version"):
            self.assertIn(key, config["required_keys"])

    def test_this_repository_passes_its_own_checks(self):
        config = load_config(ROOT / "config" / "checks.json")
        self.assertEqual(check_manifest(ROOT, config), [])


class ReportLimitsTest(Base):
    def test_rows_are_in_name_order_of_the_folders(self):
        for name in ("NEXUSWAVE-B", "NEXUSWAVE-A", "NEXUSWAVE-C"):
            self.repo(name, manifest={"name": name, "version": "0.0.1", "maturity": "scaffolding"})
        self.assertEqual([row[0] for row in collect(self.base)], ["NEXUSWAVE-A", "NEXUSWAVE-B", "NEXUSWAVE-C"])

    def test_nested_manifests_are_not_collected(self):
        nested = self.base / "group" / "deep"
        nested.mkdir(parents=True)
        (nested / "nexuswave.project.json").write_text(json.dumps(GOOD), encoding="utf-8")
        self.assertEqual(collect(self.base), [])

    def test_missing_folder_gives_no_rows(self):
        self.assertEqual(collect(self.base / "nowhere"), [])

    def test_report_prints_name_version_and_maturity(self):
        self.repo(manifest={"name": "NEXUSWAVE-X", "version": "0.1.2", "maturity": "alpha"})
        code, output = self.run_cli("report", str(self.base))
        self.assertEqual(code, 0)
        self.assertEqual(output.split(), ["NEXUSWAVE-X", "0.1.2", "alpha"])

    def test_report_of_an_empty_folder_prints_nothing_and_fails(self):
        self.assertEqual(self.run_cli("report", str(self.base)), (1, ""))


if __name__ == "__main__":
    unittest.main()
