"""NEXUSWAVE-TOOLS - backup and restore of the settings and data of an installed machine.

It keeps what an installation cannot make again: /opt/nexuswave/etc (settings, tokens, certificate and its key) and
/var/lib/nexuswave (nodes, accounts, audit log). The programs are not kept: the installer puts them back.
The archive holds secrets and is not encrypted: it is made readable by its owner only and is to be kept that way.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import stat
import subprocess
import tarfile
import zlib
from pathlib import Path, PurePosixPath

SCHEMA = "nexuswave-backup/1"
FOLDERS = ("opt/nexuswave/etc", "var/lib/nexuswave")
SERVICES = ("nexuswave-server", "nexuswave-web", "nexuswave-maintenance", "nexuswave-monitoring")
MANIFEST = "backup.json"
MAX_MEMBER_BYTES = 256 * 1024 * 1024


class BackupError(Exception):
    """A reason not to go on; its text is shown to the person."""


def _names(info: tarfile.TarInfo, path: Path) -> None:
    """Owner and group by name, so that a restore on another machine gives them to the same service."""
    try:
        import grp
        import pwd
    except ImportError:
        return
    status = path.lstat()
    info.uid, info.gid = status.st_uid, status.st_gid
    try:
        info.uname = pwd.getpwuid(status.st_uid).pw_name
    except KeyError:
        info.uname = ""
    try:
        info.gname = grp.getgrgid(status.st_gid).gr_name
    except KeyError:
        info.gname = ""


def _walk(folder: Path, skipped: list[str]):
    """The folder and everything below it; links and special files are named in skipped and never followed."""
    yield folder
    for entry in sorted(folder.iterdir()):
        mode = entry.lstat().st_mode
        if stat.S_ISDIR(mode):
            yield from _walk(entry, skipped)
        elif stat.S_ISREG(mode):
            yield entry
        else:
            skipped.append(str(entry))


def create(output: Path, root: Path) -> tuple[int, list[str]]:
    """Writes a new archive (never over a file) and returns how many files it holds and what was left out."""
    present = []
    for name in FOLDERS:
        folder = root / name
        if folder.is_symlink():
            raise BackupError(f"{folder} is a link: it is not followed")
        if folder.is_dir():
            present.append(name)
    if not present:
        raise BackupError(f"there is nothing to keep below {root}: neither /{FOLDERS[0]} nor /{FOLDERS[1]}")
    try:
        descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError:
        raise BackupError(f"{output} is there already: a backup is never written over") from None
    count, skipped, complete = 0, [], False
    try:
        with os.fdopen(descriptor, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz", format=tarfile.PAX_FORMAT) as archive:
            data = json.dumps({"schema": SCHEMA, "folders": present}).encode()
            header = tarfile.TarInfo(MANIFEST)
            header.size, header.mode = len(data), 0o600
            archive.addfile(header, io.BytesIO(data))
            for name in present:
                for path in _walk(root / name, skipped):
                    info = tarfile.TarInfo(path.relative_to(root).as_posix())
                    status = path.lstat()
                    info.mode, info.mtime = stat.S_IMODE(status.st_mode), int(status.st_mtime)
                    _names(info, path)
                    if path.is_dir():
                        info.type = tarfile.DIRTYPE
                        archive.addfile(info)
                    else:
                        content = path.read_bytes()
                        info.size = len(content)
                        archive.addfile(info, io.BytesIO(content))
                        count += 1
        complete = True
    finally:
        # A half written archive is not left looking like a backup.
        if not complete:
            output.unlink(missing_ok=True)
    return count, skipped


def _allowed(name: str) -> bool:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or str(path) != name:
        return False
    return any(name == folder or name.startswith(folder + "/") for folder in FOLDERS)


def read(archive_path: Path) -> list[tuple[tarfile.TarInfo, bytes | None]]:
    """Every entry of a backup, after checking all of them; nothing is written while one is wrong."""
    try:
        with tarfile.open(archive_path, "r:gz") as archive:
            members = archive.getmembers()
            if not members or members[0].name != MANIFEST or not members[0].isfile():
                raise BackupError("this is not a NEXUSWAVE backup")
            manifest = json.loads(archive.extractfile(members[0]).read(4096))
            if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
                raise BackupError("this is not a NEXUSWAVE backup of a known kind")
            entries, seen = [], set()
            for member in members[1:]:
                if not (member.isfile() or member.isdir()) or not _allowed(member.name) or member.name in seen:
                    raise BackupError(f"the backup holds an entry that is not allowed: {member.name!r}")
                if member.size > MAX_MEMBER_BYTES:
                    raise BackupError(f"{member.name} is larger than a backup of these folders can hold")
                seen.add(member.name)
                content = archive.extractfile(member).read() if member.isfile() else None
                entries.append((member, content))
            return entries
    except (OSError, EOFError, tarfile.TarError, zlib.error, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BackupError(f"the backup cannot be read: {type(error).__name__}") from None


def running_services() -> list[str]:
    """The NEXUSWAVE services that are running now; none where there is no systemd."""
    if shutil.which("systemctl") is None:
        return []
    return [name for name in SERVICES if subprocess.run(["systemctl", "is-active", "--quiet", name]).returncode == 0]


def _check_way(root: Path, name: str) -> None:
    """No part of the way to a destination is a link: the data folder belongs to the service, not to root."""
    path = root
    for part in PurePosixPath(name).parts:
        path = path / part
        if path.is_symlink():
            raise BackupError(f"{path} is a link: nothing is written through it")


def _own(path: Path, member: tarfile.TarInfo) -> None:
    os.chmod(path, member.mode & 0o777)
    if not hasattr(os, "chown") or os.geteuid() != 0:
        return
    import grp
    import pwd
    try:
        user = pwd.getpwnam(member.uname).pw_uid if member.uname else member.uid
        group = grp.getgrnam(member.gname).gr_gid if member.gname else member.gid
    except KeyError:
        raise BackupError(f"the user {member.uname!r} or group {member.gname!r} is not on this machine: install first") from None
    os.chown(path, user, group, follow_symlinks=False)


def restore(archive_path: Path, root: Path) -> int:
    """Puts the files of a backup back, each one replaced in one step. Files that are not in the backup stay."""
    entries = read(archive_path)
    for member, _ in entries:
        _check_way(root, member.name)
    count = 0
    for member, content in entries:
        _check_way(root, member.name)
        target = root / member.name
        if content is None:
            target.mkdir(parents=True, exist_ok=True)
            _own(target, member)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".restore")
        temporary.unlink(missing_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        try:
            with os.fdopen(os.open(temporary, flags, 0o600), "wb") as handle:
                handle.write(content)
            _own(temporary, member)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)  # a secret is not left in a second file when a step fails
        count += 1
    return count
