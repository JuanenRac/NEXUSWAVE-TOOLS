"""NEXUSWAVE-TOOLS - command line of the utilities.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from nexuswave_tools.report import collect


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexuswave-tools")
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("report", help="versions of the repositories in a folder")
    report.add_argument("folder", nargs="?", default="..")
    args = parser.parse_args(argv)
    rows = collect(Path(args.folder))
    for name, version, maturity in rows:
        print(f"{name:40} {version:8} {maturity}")
    return 0 if rows else 1
