"""NEXUSWAVE-TOOLS - the documentation stays in step with the code and the configuration.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nexuswave_tools.check import check_manifest, load_config

DOCS = ROOT / "docs"


class DocumentationTest(unittest.TestCase):
    def test_every_setting_and_variable_is_documented(self):
        text = (DOCS / "CONFIGURATION.md").read_text(encoding="utf-8")
        names = set(load_config())
        for source in (ROOT / "src").rglob("*.py"):
            names |= set(re.findall(r'environ(?:\.get\(|\[)"(NEXUSWAVE_[A-Z_]+)"', source.read_text(encoding="utf-8")))
        for name in sorted(names):
            with self.subTest(name):
                self.assertIn(f"`{name}`", text)

    def test_links_between_documents_resolve(self):
        for path in DOCS.glob("*.md"):
            for target in re.findall(r"\]\(([^)#:]+)\)", path.read_text(encoding="utf-8")):
                with self.subTest(f"{path.name} -> {target}"):
                    self.assertTrue((path.parent / target).is_file())


class AndroidVersionTest(unittest.TestCase):
    def test_the_version_name_of_a_gradle_build_is_compared(self):
        manifest = {"name": "NEXUSWAVE-X", "version": "0.0.2", "native_version": "0.0.2", "maturity": "scaffolding",
                    "evidence": "none", "hardware_bound": False}
        for folder in ("app", "wear"):
            with self.subTest(folder), tempfile.TemporaryDirectory() as temporary:
                repo = Path(temporary)
                (repo / "nexuswave.project.json").write_text(json.dumps(manifest), encoding="utf-8")
                (repo / folder).mkdir()
                build = repo / folder / "build.gradle.kts"
                build.write_text('android {\n    defaultConfig {\n        versionCode = 2\n'
                                 '        versionName = "0.0.1"\n    }\n}\n', encoding="utf-8")
                problems = check_manifest(repo, load_config())
                self.assertEqual(len(problems), 1, problems)
                self.assertIn("build.gradle.kts says 0.0.1", problems[0])


if __name__ == "__main__":
    unittest.main()
