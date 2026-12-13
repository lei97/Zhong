# Zhong YAML records

Use the supplied Zhong root, `ZHONG_ROOT`, legacy `ENGINEERING_GOVERNANCE_ROOT`, or `../..` from the resolved Skill directory, in order.

Require `schemas/knowledge.schema.json` and the exact line `<!-- change-protocol-version: 4 -->` in `specifications/change-protocol.md`. If the installation is incomplete or incompatible, skip the validator and report structural validation as unavailable.

With a compatible root, read `specifications/source-of-truth.md` and `specifications/yaml-profile.md`. Run its `scripts/validate_truth.py` on the target project's entire record directory. Check meaning and authorization against original sources.
