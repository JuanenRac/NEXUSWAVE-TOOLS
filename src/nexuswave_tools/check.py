"""NEXUSWAVE-TOOLS - consistency checks of the project manifests.

The rules are read from a configuration file; the checks only read files.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

CONFIG_FILE = Path(__file__).resolve().parents[2] / "config" / "checks.json"
# A key at the start of a line, or after "{" or "," so that a minified one-line package.json is found too.
VERSION_LINE = re.compile(r'(?:^|[{,])\s*"?version(?:Name)?"?\s*[=:]\s*"([^"]+)"', re.MULTILINE)


def load_config(path: Path = CONFIG_FILE) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def declared_version(repo: Path, names: list[str]) -> tuple[str, str] | None:
    """(file, version) of the first packaging file that declares one."""
    for name in names:
        path = repo / name
        if path.is_file():
            found = VERSION_LINE.search(path.read_text(encoding="utf-8"))
            if found:
                return name, found.group(1)
    return None


def check_manifest(repo: Path, config: dict[str, Any]) -> list[str]:
    """Problems of one repository; empty means consistent."""
    label = repo.name
    try:
        manifest = json.loads((repo / "nexuswave.project.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [f"{label}: nexuswave.project.json is missing"]
    except (OSError, UnicodeDecodeError):
        return [f"{label}: manifest cannot be read"]
    except json.JSONDecodeError as error:
        return [f"{label}: manifest is not valid JSON ({error.msg})"]
    if not isinstance(manifest, dict):
        return [f"{label}: manifest is not a JSON object"]
    problems = [f"{label}: key {key!r} is missing" for key in config["required_keys"] if key not in manifest]
    evidence, maturity = manifest.get("evidence"), manifest.get("maturity")
    if evidence is not None and evidence not in config["evidence_levels"]:
        problems.append(f"{label}: evidence {evidence!r} is not a known level")
    if maturity is not None and maturity not in config["maturity_levels"]:
        problems.append(f"{label}: maturity {maturity!r} is not a known level")
    allowed = config["evidence_allowed_by_maturity"].get(maturity if isinstance(maturity, str) else None)
    if allowed is not None and evidence is not None and evidence not in allowed:
        problems.append(f"{label}: evidence {evidence!r} is not allowed at maturity {maturity!r}")
    if "hardware_bound" in manifest and not isinstance(manifest["hardware_bound"], bool):
        problems.append(f"{label}: hardware_bound must be true or false")
    if manifest.get("version") != manifest.get("native_version") and "native_version" in manifest:
        problems.append(f"{label}: version {manifest.get('version')!r} differs from native_version {manifest['native_version']!r}")
    try:
        declared = declared_version(repo, config["version_files"])
    except (OSError, UnicodeDecodeError):
        problems.append(f"{label}: a packaging file cannot be read")
        return problems
    if declared and "version" in manifest and declared[1] != manifest["version"]:
        problems.append(f"{label}: {declared[0]} says {declared[1]} but the manifest says {manifest['version']}")
    return problems


def check_folder(base: Path, config: dict[str, Any]) -> list[str]:
    """Checks every NEXUSWAVE repository inside a folder, in name order."""
    problems: list[str] = []
    for manifest in sorted(base.glob("*/nexuswave.project.json")):
        problems += check_manifest(manifest.parent, config)
    return problems
