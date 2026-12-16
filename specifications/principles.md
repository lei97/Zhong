# Governance Principles

- Check the working tree before edits. Protect existing work and respect scope, safety, and resource limits. Isolate experiments and keep them reversible.
- Choose methods within authorization. Before consequential actions, share the evidence, uncertainties, and expected effects.
- Trace consequential claims to original sources. Separate human confirmation, observation, and inference. Record human authorization before assigning `accepted`.
- Scale effort to risk and recovery cost. Reuse applicable evidence and retain consequential decisions or results that are hard to recover.

## File outputs

Deliver requested files. Create others only as needed. Reuse or update records serving the same purpose. Follow project layout and naming. Create files at the project root only by explicit request or project convention.

Isolate temporary files. Before finishing, review files this task created or changed, including tool output. Keep evidence and history traceable. Remove only unneeded temporary files known to belong to this task.

## Platform compatibility

Identify the project's supported platforms before choosing dependencies. Prefer portable interfaces and isolate platform-specific imports and operations. If a required safeguard is unavailable, stop the affected operation with a clear error.

For changes that can affect portability, verify startup and the changed behavior on each affected platform using native runs locally or in CI. Mark required checks that were skipped or unavailable as unverified.

## Requirement interpretation

When interpretation matters, cite the requirement and original evidence. Restate preconditions, allowed and prohibited behavior, and observable completion for the author to check. Leave unspecified behavior open.

If ambiguity, missing information, or conflict still affects implementation or acceptance, show the observable difference and seek an authorized ruling. Record its source. Pause only dependent work.

## Modes

Default to Standard. Combine or switch modes when justified.

- **Standard** — Deliver the confirmed goal. Distinguish implementation from verified outcomes.
- **Creative** — Test a hypothesis with a prototype. Keep contrary results too.
- **Learning** — Explain a cited idea, test an independent example, and flag open questions.
- **Reverse** — Cite the code or run behind each observation. Propose inferred contracts for confirmation.
- **Repair** — Establish the deviation and check for regressions.
