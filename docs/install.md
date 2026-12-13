# Using Zhong in Another Project

| Bundle | Contents | Use when |
| --- | --- | --- |
| `light` | Skill, principles with five modes, change protocol, and validation instructions | Apply the governance workflow from a standalone Skill |
| `full` | Everything in `light`, plus the canonical specifications, Schema, validator, and dependency list | Inspect the full rules and check a project's truth records |

## Build and install

Build from the Zhong source directory using a new output path. If you already have a ZIP, start with extraction.

```sh
python3 scripts/build_distribution.py light /tmp/zhong-light.zip
python3 scripts/build_distribution.py full /tmp/zhong-full.zip
```

Extract either bundle to its own directory.

```sh
python3 -m zipfile -e /tmp/zhong-full.zip /tmp/zhong-full
```

Install or link `skills/zhong/` into your Agent host's Skill search path. For a copied Skill with a separate full installation, give the Agent the full bundle's root or set `ZHONG_ROOT` in the Agent's environment. Existing installations can still use `ENGINEERING_GOVERNANCE_ROOT` as a fallback. A link into the source tree or full bundle resolves the root through the real Skill path.

Both installations read the packaged principles and change protocol generated from `specifications/`. Ordinary tasks need only the Skill directory.

## Validating YAML in a target project

For Zhong YAML records, pair the Skill with a full bundle from the same revision. If the full installation is missing or its protocol marker differs from the one in [the validation instructions](../skills/zhong/references/records.md), the Skill reports structural validation as unavailable. Replace both parts together when upgrading.

Use the same Python environment for installation and validation. Run from the target project and point the validator to its records.

```sh
export ZHONG_ROOT=/tmp/zhong-full
python3 -m venv /tmp/zhong-venv
. /tmp/zhong-venv/bin/activate
python3 -m pip install -r "$ZHONG_ROOT/requirements.txt"
python3 "$ZHONG_ROOT/scripts/validate_truth.py" "$PWD/truth"
```

The validator exits with `0` on pass, `1` when records fail validation, or `2` for invalid arguments or unavailable Python dependencies. Read the diagnostics for the cause.

Source maintainers can refresh the standalone Skill's portable rules with `python scripts/build_summary.py`. ZIP builds copy the authoritative rules directly.
