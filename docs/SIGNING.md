# Signing a release

One command signs the server, Studio, the monitoring service and the local screen. It has been tried with test builds and a throwaway key, not yet for a real release.

## What is needed

* The clones of NEXUSWAVE-SERVER, NEXUSWAVE-STUDIO, NEXUSWAVE-MONITORING, NEXUSWAVE-HMI-LOCAL and NEXUSWAVE-TOOLS side by side, up to date (or `--repos FOLDER`).
* Python 3.11 or newer, Node.js 22 or newer and `gh`, signed in.
* The private key, outside every repository. Its path goes in `NEXUSWAVE_UPDATE_KEY` or `--key`. This command never opens or prints it.

## Steps

1. Once the version and its CHANGELOG section are on main, start the build workflows:

```
gh workflow run package-build.yml --repo JuanenRac/NEXUSWAVE-SERVER
gh workflow run package-build.yml --repo JuanenRac/NEXUSWAVE-STUDIO
gh workflow run package-build.yml --repo JuanenRac/NEXUSWAVE-MONITORING
gh workflow run firmware-build.yml --repo JuanenRac/NEXUSWAVE-HMI-LOCAL
```

2. When they have finished, in PowerShell, from the NEXUSWAVE-TOOLS clone:

```
$env:PYTHONPATH = "src"
$env:NEXUSWAVE_UPDATE_KEY = "C:\path\outside\nexuswave-release.pem"
py -3 -m nexuswave_tools sign --server latest --studio latest --monitoring latest --hmi-local latest
```

3. For each repository it prints the folder with the signed files (`dist/release-X.Y.Z`) and the `gh release create` line that publishes them. Check the version and run that line.

## What is checked

* The key is outside every git repository and its public half is the one the screen firmware carries (`core/update_trust.hpp`; `--public-key` replaces it).
* The hashes of the build and, for a run downloaded with `gh`, its attestation. A folder given by hand has no attestation check.
* Every signature, again, with the public key.

If anything fails for one of them, no release folder is written for any. A folder that already has files is never overwritten.
