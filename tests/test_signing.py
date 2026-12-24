"""NEXUSWAVE-TOOLS - tests of the signing step, with stand-in signers, throwaway keys and no network.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

import contextlib
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nexuswave_tools import signing
from nexuswave_tools.cli import main

# Stand-ins with the arguments and the signed message of the real programs of the server and of the screen.
SIGN_PACKAGE = """
import {createPrivateKey, createPublicKey} from "node:crypto";
import {readFileSync} from "node:fs";
const key = createPrivateKey(readFileSync(process.argv[3]));
console.log("NEXUSWAVE_UPDATE_PUBLIC_KEY=" + Buffer.from(createPublicKey(key).export({format: "jwk"}).x, "base64url").toString("hex"));
"""
SIGN = """
import {createHash, createPrivateKey, sign} from "node:crypto";
import {copyFileSync, mkdirSync, readdirSync, readFileSync, writeFileSync} from "node:fs";
import {join} from "node:path";
const sig = (file, component, version, key) => {
  const sha256 = createHash("sha256").update(readFileSync(file)).digest("hex");
  const signature = sign(null, Buffer.from(`nexuswave-pkg/1|${component}|${version}|${sha256}`), createPrivateKey(readFileSync(key))).toString("hex");
  writeFileSync(`${file}.sig.json`, JSON.stringify({component, version, sha256, signature}));
};
"""
RELEASE_SIGN = SIGN + """
const o = {};
for (let i = 2; i < process.argv.length; i += 2) o[process.argv[i].slice(2)] = process.argv[i + 1];
mkdirSync(o.out, {recursive: true});
for (const name of readdirSync(o.folder)) copyFileSync(join(o.folder, name), join(o.out, name));
const name = readdirSync(o.out).find((n) => n.startsWith(`nexuswave-${o.component}-`));
sig(join(o.out, name), o.component, name.slice(`nexuswave-${o.component}-`.length, -4), o.key);
"""
SIGN_FIRMWARE = SIGN + """
const [, , , key, image] = process.argv;
const [, version, board] = /nexuswave-hmi-local-([0-9.]+)-(.+)\\.bin$/.exec(image);
sig(image, `hmi-local-${board}`, version, key);
"""
NEW_KEY = """
const c = require("node:crypto");
const pair = c.generateKeyPairSync("ed25519");
require("node:fs").writeFileSync(process.argv[1], pair.privateKey.export({type: "pkcs8", format: "pem"}));
console.log(Buffer.from(pair.publicKey.export({format: "jwk"}).x, "base64url").toString("hex"));
"""
COMMIT = "a" * 40


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build(folder: Path, repository: str, files: list[str], version: str = "1.2.3") -> Path:
    for name in files:
        write(folder / name, f"bytes of {name}")
    write(folder / "SHA256SUMS", "".join(f"{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  {n}\n" for n in files))
    write(folder / "build-manifest.json", json.dumps({"repository": f"JuanenRac/{repository}", "version": version, "commit": COMMIT}))
    return folder


@unittest.skipIf(shutil.which("node") is None, "node is needed")
class SigningTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.repos = self.base / "repos"
        self.key = self.base / "key.pem"
        made = subprocess.run(["node", "-e", NEW_KEY, str(self.key)], capture_output=True, text=True, check=True)
        self.public = made.stdout.strip()
        write(self.repos / "NEXUSWAVE-SERVER/tools/sign_package.mjs", SIGN_PACKAGE)
        write(self.repos / "NEXUSWAVE-SERVER/tools/release_sign.mjs", RELEASE_SIGN)
        write(self.repos / "NEXUSWAVE-HMI-LOCAL/tools/sign_firmware.mjs", SIGN_FIRMWARE)
        write(self.repos / "NEXUSWAVE-HMI-LOCAL/core/update_trust.hpp", f'const char* kUpdatePublicKey = "{self.public}";\n')
        write(self.repos / "NEXUSWAVE-SERVER/CHANGELOG.md", "## [Unreleased]\n\n## [1.2.3]\n\n- A thing.\n\n## [1.2.2]\n\n- Old.\n")
        self.server = build(self.base / "server", "NEXUSWAVE-SERVER", ["nexuswave-server-1.2.3.tgz"])
        self.studio = build(self.base / "studio", "NEXUSWAVE-STUDIO", ["nexuswave-studio-1.2.3.tgz"])
        self.monitoring = build(self.base / "monitoring", "NEXUSWAVE-MONITORING", ["nexuswave-monitoring-1.2.3.tgz"])
        self.images = [f"nexuswave-hmi-local-1.2.3-jc1060-rev{n}-newpanel.bin" for n in (1, 3)]
        complete = "nexuswave-hmi-local-1.2.3-jc1060-rev1-newpanel-complete.bin"
        self.screen = build(self.base / "screen", "NEXUSWAVE-HMI-LOCAL", [*self.images, complete])

    def sources(self) -> dict[str, str]:
        return {"server": str(self.server), "studio": str(self.studio), "hmi-local": str(self.screen)}

    def sign(self, **changes):
        arguments = {"sources": self.sources(), "repos": self.repos, "key": self.key, **changes}
        return signing.sign_releases(**arguments)

    def test_the_three_releases_are_signed_and_verified(self):
        releases = self.sign()
        self.assertEqual([r.component for r in releases], ["server", "studio", "hmi-local"])
        screen = releases[2]
        self.assertEqual(screen.folder, self.repos / "NEXUSWAVE-HMI-LOCAL/dist/release-1.2.3")
        self.assertEqual([n for n in screen.files if n.endswith(".sig.json")], [f"{n}.sig.json" for n in self.images])
        for release in releases:
            for name in release.files:
                self.assertTrue((release.folder / name).is_file(), name)

    def test_the_monitoring_package_is_signed_like_the_server(self):
        release, = self.sign(sources={"monitoring": str(self.monitoring)})
        self.assertEqual(release.repository, "NEXUSWAVE-MONITORING")
        self.assertIn("nexuswave-monitoring-1.2.3.tgz.sig.json", release.files)
        self.assertEqual(signing.WORKFLOWS["monitoring"], "package-build.yml")

    def test_the_command_prints_the_publishing_line_and_keeps_the_key_to_itself(self):
        out, printed = self.base / "out", io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = main(["sign", "--server", str(self.server), "--repos", str(self.repos), "--key", str(self.key), "--out", str(out)])
        text = printed.getvalue()
        self.assertEqual(code, 0, text)
        self.assertIn("gh release create v1.2.3", text)
        self.assertIn(f"--target {COMMIT}", text)
        self.assertIn("SIGNING=PASS", text)
        self.assertNotIn("PRIVATE KEY", text)
        self.assertNotIn(self.key.name, text)
        self.assertEqual((out / "NEXUSWAVE-SERVER-1.2.3/NOTES.md").read_text(encoding="utf-8"), "- A thing.\n")

    def test_another_key_is_refused_before_anything_is_signed(self):
        other = self.base / "other.pem"
        subprocess.run(["node", "-e", NEW_KEY, str(other)], capture_output=True, check=True)
        with self.assertRaisesRegex(signing.SigningError, "not the one of the releases"):
            self.sign(key=other)

    def test_a_changed_file_stops_every_release(self):
        write(self.screen / self.images[0], "changed")
        out = self.base / "out"
        with self.assertRaisesRegex(signing.SigningError, "does not match SHA256SUMS"):
            self.sign(out=out)
        self.assertFalse(out.exists())

    def test_a_build_of_another_repository_is_refused(self):
        with self.assertRaisesRegex(signing.SigningError, "not one of NEXUSWAVE-STUDIO"):
            wrong = build(self.base / "wrong", "NEXUSWAVE-SERVER", ["nexuswave-studio-1.2.3.tgz"])
            self.sign(sources={"studio": str(wrong)})

    def test_a_signature_that_does_not_hold_is_refused(self):
        write(self.repos / "NEXUSWAVE-HMI-LOCAL/tools/sign_firmware.mjs", SIGN_FIRMWARE.replace("`nexuswave-pkg/1|", "`other/1|"))
        with self.assertRaisesRegex(signing.SigningError, "does not hold"):
            self.sign(sources={"hmi-local": str(self.screen)})

    def test_released_files_are_not_overwritten(self):
        self.sign()
        with self.assertRaisesRegex(signing.SigningError, "not overwritten"):
            self.sign()

    def test_a_key_inside_a_repository_or_missing_is_refused(self):
        (self.base / ".git").mkdir()
        with self.assertRaisesRegex(signing.SigningError, "inside a git repository"):
            self.sign()
        with self.assertRaisesRegex(signing.SigningError, "no key file"):
            self.sign(key=self.base / "absent.pem")

    def test_latest_takes_the_newest_successful_run_on_main(self):
        with mock.patch.object(signing, "execute", return_value='[{"databaseId": 77}]') as execute:
            self.assertEqual(signing.resolve_source("hmi-local", "latest"), ("77", None))
        command = execute.call_args.args[0]
        self.assertIn("firmware-build.yml", command)
        self.assertIn("main", command)
        with mock.patch.object(signing, "execute", return_value="[]"), self.assertRaises(signing.SigningError):
            signing.latest_run("server")

    def test_a_downloaded_screen_build_has_its_attestation_checked(self):
        real, calls = signing.execute, []

        def fake(command, quiet=False):
            if command[0] != "gh":
                return real(command, quiet)
            calls.append(command)
            if command[1:3] == ["run", "download"]:
                shutil.copytree(self.screen, Path(command[command.index("--dir") + 1]) / "firmware-hmi-local-1.2.3")
            return ""

        with mock.patch.object(signing, "execute", fake):
            self.sign(sources={"hmi-local": "123"})
        verified = [c for c in calls if c[1:3] == ["attestation", "verify"]]
        self.assertEqual(len(verified), 5)
        self.assertTrue(all(COMMIT in c for c in verified))

    def test_nothing_to_sign_is_a_failure(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(main(["sign", "--key", str(self.key)]), 1)
        self.assertIn("SIGNING=FAIL", printed.getvalue())


if __name__ == "__main__":
    unittest.main()
