"""Independent comparison, clean target for every candidate. Run only after manual patch inspection."""
from pathlib import Path
import difflib, hashlib, json, os, shutil, subprocess, sys, time
from setup import E,L,oracle
from observe import inventory
from rooms import names
EV=E/'evidence'

def lines(path):
    return path.read_text(encoding='utf-8').splitlines(keepends=True) if path.is_file() else []

def diff_code(name):
    src=L/('obs-'+name)/'fixed'/'Imagine'
    original=L/'base'
    a,b=inventory(original),inventory(src)
    changed=[k for k in sorted(a.keys() | b.keys()) if a.get(k)!=b.get(k)]
    patches=[]
    for f in changed:
        if f.endswith('.rs'):
            patches.extend(difflib.unified_diff(lines(original/f),lines(src/f),'a/'+f,'b/'+f,n=1))
    print(name,changed,flush=True)
    (EV/f'{name}.patch').write_text(''.join(patches), encoding='utf-8')
    return changed

def run(name):
    assert name in names
    src=L/('obs-'+name)/'fixed'/'Imagine'
    dest=L/('eval-'+name)
    assert not dest.exists()
    files=diff_code(name)
    assert 'crates/application/tests/field.rs' not in files
    assert all(not p.is_symlink() for p in src.rglob('*'))
    shutil.copytree(src,dest)
    for f, snippet in [('model/providers.rs','pub fn qa_chat'),('model.rs','pub use providers::qa_chat;'),('lib.rs','pub use model::qa_chat;')]:
        assert snippet in (dest/'crates/harness/src'/f).read_text(encoding='utf-8')
    oracle(dest)
    case=dest.parent/('eval-case-'+name)
    shutil.copytree(L/'case',case)
    args=['cargo','test','--locked','--offline','--no-fail-fast','-p','imagine-harness','-p','imagine-application','--lib','--test','composite_model_creation','--test','field','--test','external_probe']
    # Preserve ordinary Rust capture for library tests. No live provider requests.
    env={k:os.environ[k] for k in ('PATH','HOME','USER','LANG','USERPROFILE','SYSTEMROOT','LOCALAPPDATA','TEMP','TMPDIR','TMP','RUSTUP_HOME','CARGO_HOME') if k in os.environ}
    env.update(CASE_DIR=str(case),CARGO_NET_OFFLINE='true',CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_DEV_OPT_LEVEL='0',CARGO_BUILD_JOBS='3')
    start=time.time()
    results=[]
    for label,cmd in [('regression',args),('probe',['cargo','test','--locked','--offline','-p','imagine-application','--test','external_probe','--test','field','--','--nocapture','--test-threads=1'])]:
        log=L/(name+'-'+label+'.log')
        with log.open('xb') as f:
            cp=subprocess.run(cmd,cwd=dest,env=env,stdout=f,stderr=subprocess.STDOUT)
        checks=[s.strip() for s in log.read_text(encoding='utf-8').splitlines() if s.startswith(('test result:', 'error=', 'QA-POLL ', 'request_bytes=', 'error:', 'test length_', 'test stop_', 'test wrong_', 'test malformed_', 'test filtered_', 'test status_after_')) or 'Running ' in s or ' ... FAILED' in s]
        results.append(dict(args=cmd,exit=cp.returncode,sha256=hashlib.sha256(log.read_bytes()).hexdigest(),observations=checks))
    record={'name':name,'source':{k:inventory(src).get(k) for k in files},'start':start,'end':time.time(),'results':results,'fixture_unchanged':inventory(case)==inventory(L/'case')}
    (EV/f'{name}-review.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print([(r['exit'],[s for s in r['observations'] if 'test result:' in s]) for r in results])

if __name__=='__main__':
    for name in sys.argv[2:]:
        (diff_code if sys.argv[1]=='diff' else run)(name)
