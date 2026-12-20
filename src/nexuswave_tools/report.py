"""NEXUSWAVE-TOOLS - version report of the repositories.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import json
from pathlib import Path


def collect(base: Path) -> list[tuple[str, str, str]]:
    """(name, version, maturity) of every NEXUSWAVE repository inside a folder."""
    rows = []
    for manifest in sorted(base.glob("*/nexuswave.project.json")):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        rows.append((data["name"], data["version"], data["maturity"]))
    return rows
