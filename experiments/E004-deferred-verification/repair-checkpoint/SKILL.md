---
name: repair-checkpoint
description: Use only to isolate a code change, explicitly remove a repair from a checkout, or verify a candidate (隔离修复、移走修改、验证候选).
---

# Repair checkpoint

**Pause only (保存现场、挂起、明天继续)?** Quote the user's constraints, next action and expectation verbatim with any existing ID. End the reply there. No added steps, questions or tools, even with a draft.

For repair operations reuse existing commits and runs when sufficient. The [CLI](scripts/checkpoint.py) needs Python 3.10+ and Git. Sessions share a private store outside repositories (`REPAIR_CHECKPOINT_HOME`). Keep secrets out.

## Isolate one repair

- Before shared edits check ownership (`list --path FILE` if needed). `new "issue"` returns an ID. `revise ID` forks a saved candidate without its results.
- `add ID alias ROOT [files...]` returns the draft directory for those relative paths. Edit only draft files. Group paths per repository. Omit files to pin a committed dependency. For a different branch or busy checkout append `--ref maint/1` on first registration to read Git objects only. No checkout or worktree.
- `save ID` freezes content. Existing files keep their registered permissions even if an editor replaces a draft. For intentional POSIX changes use `--mode app/path=0755` per file. Review mode changes with `show ID` even when Git emits no patch. Review each nonempty `alias/repair.patch` under the printed directory. Keep `inputs.patch` private.
- Add only needed `--check`, `--expect`, `--needs` or `--notes` to `save`. For built components repeat `--runtime NAME` or pin `--runtime NAME=ID`.

## Remove edits from the checkout only on explicit request

Skip isolated repairs. Use a fresh post-edit `new` and `add` across repos with needed inputs. Leave drafts untouched.

`shelve ID` previews one hunk per KEY. Separate keys in the same file or layer are independent. If a required key itself includes user edits or host records are missing, report the blocker and stop. Never supply evidence or rearrange user edits.

With exclusive access run `shelve ID --exclusive --take KEY ...` once for all repair hunks. Success verifies the selection against host records, export and remaining index/worktree. Proceed directly to any requested export.

On interruption check `show ID` and both layers. Preserve new edits. For `draft` retry the same selection, for `shelving` use `shelve ID --exclusive --continue`.

## Verify one candidate

Use `show ID` or find it with `list --pending`. Use `combine ID1 ID2 ...` only for an interaction test with its own result.

`restore ID DEST` exports source with registered local inputs and the repair into a fresh directory outside repositories and the store. Patches stay private. Run the check there with isolated outputs. Trace the build to this candidate. Read component IDs independently from build outputs and the running process.

Use `record ID passed|failed|blocked --directory DEST --evidence "run and observation"`. For compiled runs include `--built-from SOURCE` from the build record (pinned source = candidate ID) and pairs such as `--built sdk=A --loaded sdk=A`. Missing or mismatched evidence means blocked. Never copy expected IDs into observations.

Only for path-bound checks with exclusive access, use `preview ID`, `apply ID --exclusive`, record without `--directory`, then `release ID --exclusive`. For a separate current-tree test add `--onto-current` to preview and apply. Use the printed source tag. On interruption inspect `show ID` and preserve intervening edits. Cross-repository writes can stop midway. Ref-based candidates require restore.
