"""NEXUSWAVE-TOOLS - command line of the utilities.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from nexuswave_tools import backup
from nexuswave_tools.aes67 import cli as aes67
from nexuswave_tools.check import CONFIG_FILE, check_folder, load_config
from nexuswave_tools.report import collect_with_problems
from nexuswave_tools.server_check import check_server
from nexuswave_tools.signing import COMPONENTS, SigningError, publish_line, release_notes, sign_releases

# The folder that holds the clones of the family, side by side.
REPOS = Path(__file__).resolve().parents[3]


def sign(args: argparse.Namespace) -> int:
    sources = {name: value for name in COMPONENTS if (value := getattr(args, name.replace("-", "_"))) is not None}
    key = args.key or os.environ.get("NEXUSWAVE_UPDATE_KEY")
    try:
        if not sources:
            raise SigningError("give at least one of --server, --studio, --monitoring and --hmi-local")
        if not key:
            raise SigningError("no key file: --key or NEXUSWAVE_UPDATE_KEY")
        releases = sign_releases(sources, args.repos, Path(key), args.out, args.public_key)
    except (SigningError, OSError) as error:
        print(f"SIGNING=FAIL {error}")
        return 1
    for release in releases:
        text = release_notes(args.repos, release.component, release.version)
        notes = None
        if text:
            notes = release.folder / "NOTES.md"
            notes.write_text(text, encoding="utf-8")
        print(f"\n{release.repository} {release.version} signed in {release.folder}")
        for name in release.files:
            print(f"  {name}")
        print("To publish it (not done here):")
        print(f"  {publish_line(release, notes)}")
    print("\nSIGNING=PASS")
    return 0


def run_backup(args: argparse.Namespace) -> int:
    try:
        if args.action == "create":
            count, skipped = backup.create(args.file, args.root)
            for name in skipped:
                print(f"left out (not a plain file): {name}")
            print(f"{args.file}: {count} files. It holds tokens and the key of the certificate: keep it private.")
        else:
            entries = backup.read(args.file)
            files = [member.name for member, content in entries if content is not None]
            if not args.apply:
                for name in files:
                    print(f"  /{name}")
                print(f"plan only: {len(files)} files would be put back, nothing was changed. Add --apply to do it.")
                return 0
            active = backup.running_services()
            if active:
                raise backup.BackupError(f"stop these services first: {' '.join(active)}")
            print(f"{backup.restore(args.file, args.root)} files put back. Start the services again.")
    except (backup.BackupError, OSError) as error:
        print(f"BACKUP=FAIL {error}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexuswave-tools")
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("report", help="versions of the repositories in a folder")
    report.add_argument("folder", nargs="?", default="..")
    check = commands.add_parser("check", help="consistency of the manifests of the repositories in a folder")
    check.add_argument("folder", nargs="?", default="..")
    check.add_argument("--config", type=Path, default=CONFIG_FILE)
    signing = commands.add_parser("sign", help="download, check and sign the builds of a release")
    for component in COMPONENTS:
        signing.add_argument(f"--{component}", metavar="RUN|latest|FOLDER", help=f"the build of {component} to sign")
    signing.add_argument("--repos", type=Path, default=REPOS, help="folder with the clones of the repositories")
    signing.add_argument("--key", help="private key file (default: NEXUSWAVE_UPDATE_KEY); only its path is passed on")
    signing.add_argument("--public-key", help="public key the signatures must match (default: the one of the screen firmware)")
    signing.add_argument("--out", type=Path, help="output folder (default: dist/release-X.Y.Z in each repository)")
    server = commands.add_parser("server", help="read the state of a running server")
    server.add_argument("url", nargs="?", default="http://127.0.0.1:18190")
    server.add_argument("--timeout", type=float, default=5.0)
    keep = commands.add_parser("backup", help="keep or put back the settings and data of an installed machine")
    keep.add_argument("action", choices=("create", "restore"))
    keep.add_argument("file", type=Path, help="the archive")
    keep.add_argument("--root", type=Path, default=Path("/"), help="where the folders of the machine start (default /)")
    keep.add_argument("--apply", action="store_true", help="restore: do it; without it only the files are listed")
    aes67.add_commands(commands)
    args = parser.parse_args(argv)
    if args.command == "aes67":
        return aes67.run(args)
    if args.command == "backup":
        return run_backup(args)
    if args.command == "sign":
        return sign(args)
    if args.command == "server":
        lines, code = check_server(args.url, os.environ.get("NEXUSWAVE_READ_TOKEN"), args.timeout)
        print("\n".join(lines))
        return code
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
