# Command line

`python -m nexuswave_tools report [folder]` prints the name, version and maturity of every NEXUSWAVE repository in a folder.

`python -m nexuswave_tools check [folder] [--config file]` checks the manifest of every NEXUSWAVE repository in a folder: required keys, known evidence and maturity levels, the evidence a maturity level allows (a scaffolding repository cannot claim bench or field evidence), a boolean `hardware_bound`, `version` equal to `native_version` and to the version of `pyproject.toml`, `package.json` or the `versionName` of an Android or Wear OS build file. It prints one line per problem and exits with 1 if there is any. The rules are read from `config/checks.json`.

`python -m nexuswave_tools server [url] [--timeout seconds]` reads `/healthz`, `/api/v1/info` and `/api/v1/nodes` of a running NEXUSWAVE-SERVER (default `http://127.0.0.1:18190`). It sends the read token of `NEXUSWAVE_READ_TOKEN` when it is set, never prints it and follows no redirect. It exits with 0 when every known node is online, 1 when one is offline and 2 when the server cannot be read.

`python -m nexuswave_tools sign [--server SOURCE] [--studio SOURCE] [--monitoring SOURCE] [--hmi-local SOURCE]` signs the releases; see [SIGNING.md](SIGNING.md).

`python -m nexuswave_tools aes67 {switches|sdp|send|receive|discover|ptp}` handles audio over RTP in the form of AES67, with an optional PTP clock in software, two paths, RTCP and drift correction. Every feature has a switch and everything that uses the network is off as delivered; see [AES67.md](AES67.md).

`python -m nexuswave_tools backup create FILE` keeps the settings (`/opt/nexuswave/etc`: settings, tokens, certificate and its key) and the data (`/var/lib/nexuswave`: nodes, accounts, audit log) of an installed machine; run it as root. The programs are not kept: the installer puts them back. The archive is **not encrypted** and holds secrets: it is created readable by its owner only, never over an existing file, and links are left out. For a copy that does not change while it is read, stop the services first.

`python -m nexuswave_tools backup restore FILE` lists what would be put back; with `--apply` it does it. It refuses while a NEXUSWAVE service runs (`sudo systemctl stop nexuswave-server nexuswave-web nexuswave-maintenance nexuswave-monitoring`), checks every entry before writing any, writes only below the two folders and never through a link, and leaves the files that are not in the backup. Install first on a new machine, so that the service user exists. `--root DIR` works on a folder that stands for the machine. Tried over temporary folders only, not on a real machine.
