"""NEXUSWAVE-TOOLS - the signing step of the releases of the server, Studio, monitoring and the local screen, in one command.

The signatures are made by the programs of each repository (release_sign.mjs of the server, sign_firmware.mjs of the screen).
This module only hands them the PATH of the private key: it never opens, reads or prints it. It publishes nothing.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

OWNER = "JuanenRac"
COMPONENTS = ("server", "studio", "monitoring", "hmi-local")
WORKFLOWS = {"server": "package-build.yml", "studio": "package-build.yml", "monitoring": "package-build.yml", "hmi-local": "firmware-build.yml"}
SEMVER = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}")
FILE_NAME = re.compile(r"[A-Za-z0-9._-]+")
SUM_LINE = re.compile(r"([0-9a-f]{64}) {2}(?:\./)?([A-Za-z0-9._-]+)")
FIRMWARE = re.compile(r"nexuswave-hmi-local-([0-9.]+)-(jc1060-rev[13]-(?:new|old)panel)\.bin")
PUBLIC_KEY = re.compile(r'kUpdatePublicKey\s*=\s*"([0-9a-f]{64})"')
# Ed25519 check of one signature with the public half only: arguments are the key, the message and the signature.
VERIFY_JS = (
    "const c=require('node:crypto');const [k,m,s]=process.argv.slice(1);"
    "const key=c.createPublicKey({key:{kty:'OKP',crv:'Ed25519',x:Buffer.from(k,'hex').toString('base64url')},format:'jwk'});"
    "process.exit(c.verify(null,Buffer.from(m),key,Buffer.from(s,'hex'))?0:1)"
)


class SigningError(Exception):
    """A reason not to sign; its text is shown to the person who signs."""


@dataclass
class Release:
    component: str
    version: str
    commit: str
    folder: Path
    files: list[str]

    @property
    def repository(self) -> str:
        return repository_of(self.component)


def repository_of(component: str) -> str:
    return f"NEXUSWAVE-{component.upper()}"


def execute(command: list[str], quiet: bool = False) -> str:
    """Runs a program and returns what it printed. With quiet, a failure shows nothing of its output."""
    program = shutil.which(command[0])
    if program is None:
        raise SigningError(f"{command[0]} is not installed or not in PATH")
    done = subprocess.run([program, *command[1:]], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        lines = [line for line in (done.stderr + done.stdout).splitlines() if line.strip()]
        # The signing programs say why in a line with FAIL; a crash of Node ends with its version, so look for the error.
        telling = [line for line in lines if "FAIL" in line or "Error" in line] or lines[-1:]
        detail = "" if quiet or not telling else f": {telling[0].strip()}"
        raise SigningError(f"{command[0]} failed{detail}")
    return done.stdout


def check_key(key: Path) -> None:
    """The key file must exist and be outside every git repository. It is not opened."""
    if not key.is_file():
        raise SigningError("there is no key file at the given path (--key or NEXUSWAVE_UPDATE_KEY)")
    for folder in key.resolve().parents:
        if (folder / ".git").exists():
            raise SigningError("the key is inside a git repository: keep it outside every repository")


def script(repos: Path, component: str, name: str) -> Path:
    path = repos / repository_of(component) / "tools" / name
    if not path.is_file():
        raise SigningError(f"{repository_of(component)}/tools/{name} is missing below {repos} (--repos)")
    return path


def expected_public_key(repos: Path) -> str:
    """The public key that the screen firmware carries; the releases must be signed with its private half."""
    header = repos / "NEXUSWAVE-HMI-LOCAL" / "core" / "update_trust.hpp"
    found = PUBLIC_KEY.search(header.read_text(encoding="utf-8")) if header.is_file() else None
    if found is None:
        raise SigningError(f"no public key of the releases in {header}: clone NEXUSWAVE-HMI-LOCAL or give --public-key")
    return found.group(1)


def key_matches(repos: Path, key: Path, public_key: str) -> None:
    signer = script(repos, "server", "sign_package.mjs")
    printed = execute(["node", str(signer), "--key", str(key), "--public"], quiet=True)
    if f"NEXUSWAVE_UPDATE_PUBLIC_KEY={public_key}" not in printed.split():
        raise SigningError("the key is not the one of the releases: the machines and screens would refuse what it signs")


def latest_run(component: str) -> str:
    found = json.loads(execute([
        "gh", "run", "list", "--repo", f"{OWNER}/{repository_of(component)}", "--workflow", WORKFLOWS[component],
        "--branch", "main", "--status", "success", "--limit", "1", "--json", "databaseId",
    ]))
    if not found:
        raise SigningError(f"{repository_of(component)} has no successful {WORKFLOWS[component]} run on main")
    return str(found[0]["databaseId"])


def resolve_source(component: str, source: str) -> tuple[str | None, Path | None]:
    """(run number, None) or (None, folder) for what was given: a run number, "latest" or a folder."""
    if source == "latest":
        return latest_run(component), None
    if source.isdigit():
        return source, None
    folder = Path(source)
    if not folder.is_dir():
        raise SigningError(f"{source!r} is not a run number, 'latest' or a folder")
    return None, folder


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_build(folder: Path, component: str) -> tuple[str, str, list[str]]:
    """(version, commit, file names) of a downloaded build whose sums and manifest agree."""
    try:
        sums = (folder / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        manifest = json.loads((folder / "build-manifest.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise SigningError("SHA256SUMS or build-manifest.json is missing or cannot be read") from None
    names = []
    for line in filter(None, sums):
        found = SUM_LINE.fullmatch(line)
        if found is None:
            raise SigningError("SHA256SUMS has a line that is not a hash and a file name")
        path = folder / found.group(2)
        if not path.is_file() or sha256_of(path) != found.group(1):
            raise SigningError(f"{found.group(2)} does not match SHA256SUMS")
        names.append(found.group(2))
    if not isinstance(manifest, dict) or manifest.get("repository") != f"{OWNER}/{repository_of(component)}":
        raise SigningError(f"the build is not one of {repository_of(component)}")
    version, commit = str(manifest.get("version", "")), str(manifest.get("commit", ""))
    if not SEMVER.fullmatch(version) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SigningError("build-manifest.json has no valid version or commit")
    return version, commit, [*names, "SHA256SUMS", "build-manifest.json"]


def sign_package(repos: Path, component: str, run: str | None, folder: Path | None, key: Path, staging: Path) -> None:
    """Server, Studio and monitoring: release_sign.mjs of the server downloads, checks and signs."""
    tool = script(repos, "server", "release_sign.mjs")
    source = ["--run", run] if run is not None else ["--folder", str(folder)]
    execute(["node", str(tool), "--component", component, *source, "--out", str(staging), "--key", str(key)])


def sign_firmware(repos: Path, run: str | None, folder: Path | None, key: Path, staging: Path) -> None:
    """The local screen: download and check here, then sign_firmware.mjs signs each application image."""
    tool = script(repos, "hmi-local", "sign_firmware.mjs")
    repository = f"{OWNER}/NEXUSWAVE-HMI-LOCAL"
    with tempfile.TemporaryDirectory(prefix="nexuswave-firmware-") as temporary:
        if run is not None:
            folder = Path(temporary)
            execute(["gh", "run", "download", run, "--repo", repository, "--dir", temporary, "--pattern", "firmware-hmi-local-*"])
            # gh may put the files of an artifact in a folder of its name.
            nested = [entry for entry in folder.iterdir() if entry.is_dir()]
            if len(nested) == 1:
                folder = nested[0]
        assert folder is not None
        _, commit, names = check_build(folder, "hmi-local")
        if run is not None:
            for name in names:
                execute([
                    "gh", "attestation", "verify", str(folder / name), "--repo", repository,
                    "--signer-workflow", f"{repository}/.github/workflows/{WORKFLOWS['hmi-local']}", "--source-digest", commit,
                ])
        images = [name for name in names if FIRMWARE.fullmatch(name)]
        if not images:
            raise SigningError("the build has no application image to sign")
        staging.mkdir(parents=True, exist_ok=True)
        for name in names:
            shutil.copyfile(folder / name, staging / name)
        for name in images:
            execute(["node", str(tool), "--key", str(key), str(staging / name)])


def check_signatures(folder: Path, component: str, version: str, public_key: str) -> list[str]:
    """Every file that must carry a signature has one that holds; returns the names of the signature files."""
    if component == "hmi-local":
        signed = {
            path.name: f"hmi-local-{found.group(2)}" for path in sorted(folder.iterdir()) if (found := FIRMWARE.fullmatch(path.name))
        }
    else:
        signed = {f"nexuswave-{component}-{version}.tgz": component}
    signatures = []
    for name, expected in signed.items():
        try:
            data = json.loads((folder / f"{name}.sig.json").read_text(encoding="utf-8"))
            sha256, signature = data["sha256"], data["signature"]
            holds = data["component"] == expected and data["version"] == version and sha256 == sha256_of(folder / name)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
            holds = False
        if not holds or not re.fullmatch(r"[0-9a-f]{128}", str(signature)):
            raise SigningError(f"{name}.sig.json does not describe {name}")
        try:
            execute(["node", "-e", VERIFY_JS, public_key, f"nexuswave-pkg/1|{expected}|{version}|{sha256}", signature], quiet=True)
        except SigningError:
            raise SigningError(f"the signature of {name} does not hold with the public key of the releases") from None
        signatures.append(f"{name}.sig.json")
    return signatures


def release_notes(repos: Path, component: str, version: str) -> str | None:
    """The CHANGELOG section of the version, or None when the clone does not have it."""
    path = repos / repository_of(component) / "CHANGELOG.md"
    if not path.is_file():
        return None
    found = re.search(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", path.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL
    )
    return found.group(1).strip() + "\n" if found and found.group(1).strip() else None


def quoted(text: str) -> str:
    """A PowerShell single-quoted string."""
    return "'" + text.replace("'", "''") + "'"


def publish_line(release: Release, notes: Path | None) -> str:
    """The command that publishes the release; it is printed for the owner and never run here."""
    parts = ["gh", "release", "create", f"v{release.version}"]
    parts += [quoted(str(release.folder / name)) for name in release.files]
    parts += ["--repo", f"{OWNER}/{release.repository}", "--target", release.commit]
    parts += ["--title", quoted(f"{release.repository} {release.version}")]
    parts += ["--notes-file", quoted(str(notes))] if notes else ["--generate-notes"]
    return " ".join(parts)


def sign_releases(
    sources: dict[str, str], repos: Path, key: Path, out: Path | None = None, public_key: str | None = None
) -> list[Release]:
    """Signs every given build. Nothing is left in the output folders unless all of them pass."""
    check_key(key)
    public_key = public_key or expected_public_key(repos)
    if not re.fullmatch(r"[0-9a-f]{64}", public_key):
        raise SigningError("the public key is not 64 hexadecimal digits")
    key_matches(repos, key, public_key)
    releases: list[Release] = []
    with tempfile.TemporaryDirectory(prefix="nexuswave-release-") as temporary:
        staged: list[tuple[Path, Release]] = []
        for component in (name for name in COMPONENTS if name in sources):
            run, folder = resolve_source(component, sources[component])
            staging = Path(temporary) / component
            if component == "hmi-local":
                sign_firmware(repos, run, folder, key, staging)
            else:
                sign_package(repos, component, run, folder, key, staging)
            version, commit, names = check_build(staging, component)
            signatures = check_signatures(staging, component, version, public_key)
            base = out / f"{repository_of(component)}-{version}" if out else repos / repository_of(component) / "dist" / f"release-{version}"
            if base.exists() and any(base.iterdir()):
                raise SigningError(f"{base} already has files; released files are not overwritten")
            staged.append((staging, Release(component, version, commit, base, [*names, *signatures])))
        for staging, release in staged:
            release.folder.mkdir(parents=True, exist_ok=True)
            for name in release.files:
                shutil.copyfile(staging / name, release.folder / name)
            releases.append(release)
    return releases
