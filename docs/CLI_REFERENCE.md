# Command line

`python -m nexuswave_tools report [folder]` prints the name, version and maturity of every NEXUSWAVE repository in a folder.

`python -m nexuswave_tools check [folder] [--config file]` checks the manifest of every NEXUSWAVE repository in a folder: required keys, known evidence and maturity levels, the evidence a maturity level allows (a scaffolding repository cannot claim bench or field evidence), a boolean `hardware_bound`, `version` equal to `native_version` and to the version of `pyproject.toml`, `package.json` or the `versionName` of an Android or Wear OS build file. It prints one line per problem and exits with 1 if there is any. The rules are read from `config/checks.json`.

`python -m nexuswave_tools server [url] [--timeout seconds]` reads `/healthz`, `/api/v1/info` and `/api/v1/nodes` of a running NEXUSWAVE-SERVER (default `http://127.0.0.1:18190`). It sends the read token of `NEXUSWAVE_READ_TOKEN` when it is set, never prints it and follows no redirect. It exits with 0 when every known node is online, 1 when one is offline and 2 when the server cannot be read.

`python -m nexuswave_tools sign [--server SOURCE] [--studio SOURCE] [--hmi-local SOURCE]` signs the releases; see [SIGNING.md](SIGNING.md).
