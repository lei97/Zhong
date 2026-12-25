"""Separate post-hoc diagnostics for warnings seen during collection. No candidate or model."""
from trial_run import execute,L,EV
import json
rows=[]
for key,cmd in [
    ('heredoc',"cat <<'EOF'\nhello\nEOF"),
    ('tmp-prefix',"TMPPREFIX=\"$TMPDIR/zsh\"\ncat <<'EOF'\nhello\nEOF"),
    ('separator','echo ==='),
    ('quoted',"echo '==='"),
    ('pipe','false | tail -10'),
    ('pipefail','set -o pipefail; false | tail -10')]:
    raw,rc,t,delta=execute(L/'preflight',cmd,10)
    rows.append(dict(check=key,command=cmd,exit=rc,text=raw.decode(),seconds=t,delta=delta))
with (EV/'shell-control.json').open('x') as f:json.dump(rows,f,ensure_ascii=False,indent=2)
print([(r['check'],r['exit']) for r in rows])
