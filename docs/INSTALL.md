# Installation

A Python 3.11 package with no dependency outside the standard library.

```bash
git clone https://github.com/JuanenRac/NEXUSWAVE-TOOLS
cd NEXUSWAVE-TOOLS
python -m pip install .
```

`check` and `server` need nothing else. `sign` also needs what [SIGNING.md](SIGNING.md) lists. `check` reads `config/checks.json` of the repository; with an installed wheel give `--config`.
