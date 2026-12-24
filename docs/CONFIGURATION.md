# Configuration

## `config/checks.json`

| Key | Meaning |
|---|---|
| `required_keys` | keys every manifest must have |
| `evidence_levels`, `maturity_levels` | accepted values |
| `evidence_allowed_by_maturity` | for a maturity, the evidence it may claim; a maturity that is not listed may claim any |
| `version_files` | files looked at, in order, for the declared version; the first that declares one is compared |

## Environment

| Variable | Used by | Meaning |
|---|---|---|
| `NEXUSWAVE_READ_TOKEN` | `server` | sent to the server when set |
| `NEXUSWAVE_UPDATE_KEY` | `sign` | path of the private key file |

`config/aes67.json` holds the switches of the AES67 commands (see [AES67.md](AES67.md)); `NEXUSWAVE_AES67_CONFIG` names another file.
