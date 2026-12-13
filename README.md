# Zhong · 中 v0.2.2

Zhong studies knowledge, contracts, evidence, cost, and efficiency in engineering. Its experimental Skill checks changes and delivery claims against the project's authorized requirements and evidence. It uses existing project records. [Principles](specifications/principles.md) · [Change protocol](specifications/change-protocol.md)

For example, ask `$zhong` to resume a release review after a device run timed out. It checks whether the run took effect, which results apply to the current build, and which criteria still need evidence.

## Install and verify

The light bundle carries the Skill and its essential governance rules. The full bundle adds the complete specifications and structural YAML validator. Each project owns its requirements and evidence. [Installation guide](docs/install.md)

```sh
python -m pip install -r requirements.txt
python scripts/validate_truth.py truth
python scripts/validate_truth.py examples/valid
python -m unittest discover -s tests -v
```

The validator checks record format and references. Review intent, authorization, and acceptance against the original evidence. [Source of truth](specifications/source-of-truth.md)

## Project history

Earlier releases used the name Engineering Governance.

The repository's confirmed goals are to make requirement interpretations checkable and to compare interpretations of one confirmed requirement in the first v0.1 experiment. [REQ-100](truth/REQ-100.yaml) · [REQ-101](truth/REQ-101.yaml)

The v0.1 experiments support checkable YAML structure and references. Their case-level comparisons showed no clear interpretation or delivery advantage from the added structures tested. [E001 and E002 retrospective](docs/v0.1-experiment-retrospective.md) · [E003 retrospective](experiments/E003-knowledge-graph/retrospective.md)

See the v0.2 redesign record for the comparison, compatibility notes, and verification limits. Active guidance is in English. Historical evidence retains its original wording. [v0.2 redesign](docs/v0.2-redesign.md) · [Engineering observations](observations/README.md)
