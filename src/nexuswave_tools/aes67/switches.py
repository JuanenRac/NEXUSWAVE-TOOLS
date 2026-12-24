"""NEXUSWAVE-TOOLS - the switch of every AES67 feature, kept in a JSON file (config/aes67.json).

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

As delivered, everything that uses the network is off.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

CONFIG_FILE = Path(__file__).resolve().parents[3] / "config" / "aes67.json"
DEFAULTS = {"send": False, "receive": False, "discover": False, "announce": False, "multicast": False,
            "dscp": True, "reorder": True, "fill_losses": True, "statistics": True,
            "ptp": False, "rtcp": False, "redundancy": False, "link_offset": False, "drift_correction": False}


def default_file() -> Path:
    return Path(os.environ.get("NEXUSWAVE_AES67_CONFIG") or CONFIG_FILE)


def load(path: Path) -> dict[str, bool]:
    """The switches of a file; a key that is absent, or a file that does not exist, keeps the delivered value."""
    if not path.exists():
        return dict(DEFAULTS)
    if path.stat().st_size > 4096:
        raise ValueError(f"{path}: too long")
    values = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(values, dict) or any(key not in DEFAULTS or not isinstance(value, bool)
                                           for key, value in values.items()):
        raise ValueError(f"{path}: only {', '.join(DEFAULTS)}, each true or false")
    return {**DEFAULTS, **values}


def change(path: Path, orders: list[str]) -> dict[str, bool]:
    """Takes "name=on" and "name=off" and keeps the result; nothing is written when an order is wrong."""
    values = load(path)
    for order in orders:
        name, _, state = order.partition("=")
        if name not in DEFAULTS or state not in ("on", "off"):
            raise ValueError(f"{order!r}: use name=on or name=off with one of {', '.join(DEFAULTS)}")
        values[name] = state == "on"
    if orders:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
    return values
