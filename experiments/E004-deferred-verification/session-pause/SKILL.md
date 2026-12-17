---
name: session-pause
description: Use when the user pauses or resumes a conversation (挂起、保存现场、恢复现场、继续上次任务).
---

# Session pause

**Pause.** Leave a brief handoff from the conversation alone. Quote the stated next action, expectation and constraints. Keep known decisions, uncertainties and IDs. Add no steps. Skip investigation, files, Git, patches, builds and tests.

Use a private thread note if available. A retained reply alone counts as saved. Only if neither is confirmed, give a copyable handoff and explain the limitation.

**Resume.** Follow current instructions and the latest handoff. For a safe, authorized read-only check, run just that check in the current project. Its output is the state check. Even a failed check means work resumed. Report actual versus expected and the prior decision. Stop unless more was requested. Do not infer causes or current source.

Inspect files, Git or prior checks only for a specific unresolved dependency. Verify relevant inputs and run status before edits or costly work. Preserve intervening edits. Never replay patches on resume.

**Title.** Skip silently without a rename action. After confirmed persistence, prepend `[挂起]` once. Remove one leading marker only when work resumes, never on preview or a blocked handoff. Preserve the rest. Never claim an unconfirmed rename.
