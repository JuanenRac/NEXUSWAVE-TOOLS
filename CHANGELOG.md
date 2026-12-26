# Changelog

## [Unreleased]

- Project manifest: maturity `functional` and evidence `simulator`, shown by the README files and the banner. Tried with automated tests and simulation, not on real hardware.
- Fixed: `check` accepts the maturity levels the manifests use (`scaffolding`, `functional`, `established`, `production`).
- Shared project tool: `ctest` runs with `--no-tests=error`, so a test build that registers no test fails instead of passing.
- The changelog is no longer merged with `merge=union`, which left entries repeated or in the wrong section.

## [0.0.4] - AES67 reception and safer backup and restore

- A backup whose compressed data is damaged is answered with `BACKUP=FAIL` instead of ending with a traceback.
- A restore that stops half way no longer leaves the `.restore` file, which can hold a token or a key, next to the destination.
- `aes67 receive` asks the system for a larger receive buffer (1 MiB), so a busy computer drops fewer packets.
- `aes67`: `--seconds nan` and a negative or endless `--link-offset` are refused.
- More tests: damaged and refused backups, interrupted restores, and the limits of the `aes67` arguments.
- README (eight languages): the sections on what the repository does today and the number of automated tests are up to date.
- CI: a push starts the workflows only on `main`, so a pull request is no longer checked twice.
- New `aes67` commands: audio over RTP in the form of AES67 (L16 and L24, description, SAP announcement, sender, receiver with a jitter buffer and counts). No PTP. Every feature has a switch and everything that uses the network is off as delivered. Tried on the loopback only, not with AES67 equipment. See `docs/AES67.md`.
- `aes67`: a PTPv2 clock in software (follower or leader, `ptp` command and `--ptp`), a second path (`--dup`, `a=group:DUP`), RTCP reports, a link offset measure, clock drift correction of the received audio, `discover --save`, and steadier pacing below 1 ms. Each has a switch, off as delivered. Software timestamps: not the accuracy of hardware PTP. Tried on the loopback only.
- `sign --monitoring` signs the service package of NEXUSWAVE-MONITORING. `backup restore` also waits for the monitoring service to be stopped.
- CodeQL workflow: newer pinned version of the CodeQL action.
- The project manifest and the texts of the README files (eight languages) describe what the repository does today in place of calling it a skeleton.
- README (eight languages): the quick facts give the number of automated tests. The list of repositories includes NEXUSWAVE-IOS.
- README (eight languages): the number of automated tests is the one the CI of main runs.

## [0.0.3] - Release signing and checks

- `backup create` and `backup restore` keep and put back the settings and data of an installed machine (`/opt/nexuswave/etc` and `/var/lib/nexuswave`). The archive is not encrypted and is readable by its owner only; restoring needs `--apply` and stopped services. Tried over temporary folders only.

- README in eight languages brought up to date with what is on `main`, generated from NEXUSWAVE-DOCS.

- Fixed: the `server` command stopped with an error on an answer that was not HTTP, and on a port that is not a number; it now says that the server cannot be reached.
- Tests of those cases and of the refusals of the `sign` command: damaged builds and signature files, a failing or missing program and the release notes.
- `check` also compares the `versionName` of Android and Wear OS builds with the manifest; those repositories were not checked before.
- Documentation of installation, configuration, security and tests (`docs/`).
- New `sign` command: one step for the releases of NEXUSWAVE-SERVER, NEXUSWAVE-STUDIO and NEXUSWAVE-HMI-LOCAL. It takes a run of the build workflow (a number, `latest` or a folder), checks the hashes and the attestation, signs with the signing programs of each repository, verifies every signature with the public key of the releases and prints the command that publishes. It only passes on the path of the private key and publishes nothing. Not yet used for a real release. See `docs/SIGNING.md`.
- New `server` command: reads the health, the version and the nodes of a running NEXUSWAVE-SERVER.
- Screenshots in the eight READMEs, taken from the running software (`docs/screenshots/`); the captions say where the data comes from. The `Screenshots` workflow of NEXUSWAVE-DOCS takes them again.

### Changed

- README screenshot of the report taken again with the current versions.

## [0.0.2] - First release

- Manual build workflow (`.github/workflows/package-build.yml`): the Python wheel, with `SHA256SUMS`, a build manifest and a build-provenance attestation. It signs and publishes nothing.

- The repository structure figure lists the folders the repository has now.
- Fixed: the manifest check stopped with an error when a manifest or a packaging file could not be read (not text, or a folder); it now names the repository in a problem line and goes on with the others.
- Tests of the unreadable manifest and packaging files.
- Fixed: the `report` command stopped with an error on a manifest that was not valid JSON, not an object or without `name`, `version` or `maturity`; it now prints a problem line for each one, keeps the rest and exits with an error code.
- Fixed: the version of a minified one-line `package.json` was not detected; the key is now also found after `{` or `,`.
- Tests of the report with broken manifests and of minified version declarations.
- Tests of the limits of the checks and of the report: version declarations, malformed and non-object manifests, every evidence and maturity pair, folder scanning and the command line.
- Fixed: a manifest that is not a JSON object, or whose `maturity` is a list or an object, made the `check` command stop with an error; it is now reported as a problem.
- README (eight languages) regenerated from the shared source: the overview now states the check command for the project manifests.
- New `check` command: consistency checks of the project manifests of the repositories in a folder (required keys, evidence and maturity levels, evidence allowed per maturity, boolean `hardware_bound`, version equal to `native_version` and to the packaging file).
- The rules of the checks are read from the new `config/checks.json` file, or from the file given with `--config`.
- Tests of the checks and of the command, all deterministic and without hardware.
- The project manifest states its level of evidence (`evidence`: `none`, nothing has been shown to work on a bench or in use) and whether the repository depends on hardware (`hardware_bound`: `false`).

### Changed

- The banner has the same composition as in the sister ecosystem: the emblem on the left, the name, the group and the technologies.
- The name and e-mail of the author are now in the file headers and in an author section of the README in the eight languages.
- README (eight languages): NEXUSWAVE-UPDATER added to the related repositories.
- The shared validator requires `evidence` and `hardware_bound` in the project manifest.
- The workflows use the newer pinned versions of the actions they call.

## [0.0.1]

- Repository skeleton: manifest, documentation in eight languages, shared checks and CI.
- Test, diagnosis, configuration and maintenance utilities: first minimal structure with its tests.
