---
name: session-pause
description: Use when the user pauses or resumes a conversation (挂起、保存现场、恢复现场、继续上次任务).
---

# Session pause

**Pause.** Use only the conversation. Leave a short handoff with the next action and any decision, constraint or uncertainty the next session could lose. Refer to existing work by ID. Skip investigation, Git, patches, builds and tests. This saves context only.

Use the host's private thread note if available. Otherwise the reply in a retained thread is enough. If persistence fails or is unknown, give the user the handoff to copy and say so. Never create a project file.

Only after confirmed persistence, use the host's rename action if available. Prepend `[挂起]` once to the current title. Preserve the rest. Never claim an unconfirmed rename.

**Resume.** Start with the latest handoff and current instructions. Check only what matters to the next action. Respect intervening edits. Continue authorized work without replaying patches. Once work actually resumes, remove one leading `[挂起]` from the current title if supported. Leave it on a preview or blocked handoff.
