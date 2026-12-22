# Command line

`python -m nexuswave_tools report [folder]` prints the name, version and maturity of every NEXUSWAVE repository in a folder.

`python -m nexuswave_tools check [folder] [--config file]` checks the manifest of every NEXUSWAVE repository in a folder: required keys, known evidence and maturity levels, the evidence a maturity level allows (a scaffolding repository cannot claim bench or field evidence), a boolean `hardware_bound`, `version` equal to `native_version` and to the version of `pyproject.toml` or `package.json`. It prints one line per problem and exits with 1 if there is any. The rules are read from `config/checks.json`.
