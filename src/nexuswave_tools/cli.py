"""NEXUSWAVE-TOOLS - command line of the utilities.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from nexuswave_tools.check import CONFIG_FILE, check_folder, load_config
from nexuswave_tools.report import collect_with_problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexuswave-tools")
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("report", help="versions of the repositories in a folder")
    report.add_argument("folder", nargs="?", default="..")
    check = commands.add_parser("check", help="consistency of the manifests of the repositories in a folder")
    check.add_argument("folder", nargs="?", default="..")
    check.add_argument("--config", type=Path, default=CONFIG_FILE)
    args = parser.parse_args(argv)
    if args.command == "check":
        problems = check_folder(Path(args.folder), load_config(args.config))
        for problem in problems:
            print(problem)
        return 1 if problems else 0
    rows, problems = collect_with_problems(Path(args.folder))
    for name, version, maturity in rows:
        print(f"{name:40} {version:8} {maturity}")
    for problem in problems:
        print(problem)
    return 0 if rows and not problems else 1
