"""NEXUSWAVE-TOOLS - version report of the repositories.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import json
from pathlib import Path

FIELDS = ("name", "version", "maturity")


def collect_with_problems(base: Path) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Rows (name, version, maturity) of the readable manifests and a problem line for each unreadable one."""
    rows: list[tuple[str, str, str]] = []
    problems: list[str] = []
    for manifest in sorted(base.glob("*/nexuswave.project.json")):
        label = manifest.parent.name
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            reason = error.msg if isinstance(error, json.JSONDecodeError) else "cannot be read"
            problems.append(f"{label}: manifest is not valid JSON ({reason})")
            continue
        if not isinstance(data, dict):
            problems.append(f"{label}: manifest is not a JSON object")
            continue
        missing = [key for key in FIELDS if key not in data]
        if missing:
            problems.append(f"{label}: key {missing[0]!r} is missing")
            continue
        rows.append((str(data["name"]), str(data["version"]), str(data["maturity"])))
    return rows, problems


def collect(base: Path) -> list[tuple[str, str, str]]:
    """(name, version, maturity) of every NEXUSWAVE repository inside a folder; broken manifests are left out."""
    return collect_with_problems(base)[0]
