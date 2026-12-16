# Repository Guidance

- Zhong explores verifiable engineering governance. It does not aim to grow the number of governance documents.
- Before changing anything, check the working tree, the task boundary, and existing user changes. Never overwrite unrelated work.
- The authoritative rules live in `specifications/`. The Skill is an entry point and dispatcher; it keeps no conflicting copy.
- Changing `schemas/` or the validator requires adding or updating positive and negative examples and tests.
- Keep user confirmation, experimental observation, and Agent inference strictly distinct. Nothing without evidence is written as verified fact.
- Request authorization for an unclear or unauthorised change to a formal requirement. Propose candidates; never set a status to `accepted` on your own.
- Keep experimental changes isolated and recoverable. Final reports include limitations and failures.
- Edit the canonical principles and change protocol in `specifications/`. Refresh their bundled copies with `python scripts/build_summary.py`.

## Cross-platform development

- Target native Windows, macOS and Linux for Zhong's user-facing scripts, tools and Skill helpers, including experiments. Windows setup and use must work without WSL. Document any authorized exception at the affected entry point.
- Apply the [platform compatibility rules](specifications/principles.md#platform-compatibility) to the copy or package users run. Check relevant differences in shell commands, paths with spaces or Unicode, line endings, file locks and permissions.
