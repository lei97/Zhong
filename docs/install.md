# Using Zhong in Another Project

## Install the Skill

Copy or link the entire [`skills/zhong/`](../skills/zhong/) directory from the source tree or either extracted ZIP into your agent host's Skill search path. Keep `references/` alongside `SKILL.md`. You can now use `$zhong`.

**Installation and ordinary use require no Python packages or Zhong environment variables.** The Skill includes the principles, five modes and change protocol. If you only need the Skill, installation is complete.

## Optional portable ZIP

The `light` bundle contains everything needed for the Skill. If you already have a ZIP, extract it to its own directory. To build and extract one from the Zhong repository, use Python 3 with its standard library and fresh output paths.

```sh
python3 scripts/build_distribution.py light /tmp/zhong-light.zip
python3 -m zipfile -e /tmp/zhong-light.zip /tmp/zhong-light
```

Copy or link `/tmp/zhong-light/skills/zhong/` as described above. To check the light build and its references without installing dependencies, run this optional test from the repository root.

```sh
python3 -S -m unittest discover -s tests -p test_distribution.py -k test_light
```

## Optional YAML validation

Only the validator needs PyYAML and jsonschema when using Zhong in another project. Use the source tree or a `full` bundle from the same revision as the Skill. The full bundle adds the canonical specifications, schema, validator and dependency list. Building it also uses only the standard library.

```sh
python3 scripts/build_distribution.py full /tmp/zhong-full.zip
python3 -m zipfile -e /tmp/zhong-full.zip /tmp/zhong-full
```

For a copied Skill, give the agent the full root or set `ZHONG_ROOT` in its environment. Existing installations can still use `ENGINEERING_GOVERNANCE_ROOT` as a fallback. A link into the source tree or full bundle resolves the root through the real Skill path. If the root is incomplete or its protocol marker differs from [the validation instructions](../skills/zhong/references/records.md), structural validation is unavailable. Upgrade both parts together.

To run the validator, install its dependencies in a dedicated Python environment. From the target project, point the validator to its records.

```sh
export ZHONG_ROOT=/tmp/zhong-full
python3 -m venv /tmp/zhong-venv
. /tmp/zhong-venv/bin/activate
python3 -m pip install -r "$ZHONG_ROOT/requirements.txt"
python3 "$ZHONG_ROOT/scripts/validate_truth.py" "$PWD/truth"
```

The validator exits with `0` on pass, `1` when records fail validation, or `2` for invalid arguments or unavailable Python dependencies. Read the diagnostics for the cause.

Source maintainers can refresh the standalone Skill's portable rules with `python scripts/build_summary.py`. ZIP builds copy the authoritative rules directly.
