---
name: repair-checkpoint
description: Isolate overlapping repairs before the first shared edit, or resume uncommitted patches across repositories when verification must wait. Handles 并行修复、保存现场、恢复现场、现在可以验证了.
---

# Repair checkpoint · E004 experiment

Use the existing issue, commits and run logs when they suffice. Skip this helper for ordinary exclusive edits. Keep authorization, decisions, open questions and acceptance in the project's records. Link them by issue or candidate ID.

Run [checkpoint.py](scripts/checkpoint.py) with Python 3.10+ and Git on Windows, macOS or Linux. Sessions on the same machine share a private store outside repositories. Set `REPAIR_CHECKPOINT_HOME` or use the default (`%LOCALAPPDATA%\repair-checkpoint` on Windows, `~/.local/state/repair-checkpoint` on POSIX). Exclude secrets. Registration captures file contents. No background watcher runs.

## Before editing or switching tasks

1. Inspect local changes and ownership. Use `list --path FILE` or `list --repo ROOT` for relevant work. Shared paths suggest possible interactions. Never assign mixed edits from a whole working diff.
2. Use `new "issue or symptom"` for an independent fix, or `revise ID` to continue a saved candidate in a new draft at its original revisions. Follow parent IDs for context.
3. As scope grows, use `add ID alias ROOT [relative/files ...]`. Omitting files pins only the committed dependency. Register relevant local inputs explicitly. Edit only your own `STORE/ID/draft/alias/` copies.
4. Before deferring verification, use `save ID`. Add only useful `--needs`, `--check`, `--expect`, `--notes` or repeated `--runtime name=build-ID` options. Review each nonempty `repair.patch`. Keep pre-existing `inputs.patch` private. Report the ID and outstanding checks. Interrupted drafts can be resumed.

## When verification is possible

Use `list --pending --needs LABEL` and `show ID`. Request `--history` only for earlier reports. Reconcile current instructions, versions, dependencies and evidence. Use `combine ID1 ID2 ...` only for a justified interaction check. A combination has its own results.

Prefer `restore ID DESTINATION` with a new directory outside repositories and the store. For path-bound tools, use `preview ID` and obtain authorized exclusive access for the entire run before `apply ID --exclusive`. Add `--onto-current` to both commands to test today's combination separately.

Run the project check. Confirm the actual loaded components when stale artifacts could affect attribution. Use `record ID passed|failed|blocked --evidence "run reference, environment and observation"` with `--directory DIR` for exports and `--loaded name=build-ID` for observed identities. Missing or mismatched required identities leave verification blocked. A caller report alone cannot establish acceptance.

Return borrowed paths with `release ID --exclusive`. On interruption or drift, inspect actual files and `show ID` first. Preserve intervening work. After authorized manual reconciliation, `detach ID --exclusive --reason "..."` only clears the hold.

Use regular files, existing directories and locally available commits. Cross-repository writes are journaled but non-atomic. External writers can race checks. Replacing files can lose custom ACLs and extended attributes.
