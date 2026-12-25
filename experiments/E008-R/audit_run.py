"""Batch runner for approved, isolated, frozen snapshots only. No model traffic."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json,sys,subprocess,os
from setup import E,L
from independent import files,differences
from rooms import names
def audit(name):
    assert name in names
    p=L/('obs-'+name)
    group='sent'
    assert (p/'fixed').exists() and (p/'sent').exists()
    stages=['sent'] if files(p/'fixed/Imagine')==files(p/'sent/Imagine') else ['fixed','sent']
    env=dict(os.environ,E008_REVIEW_PREFIX=json.dumps([sys.executable,str(E/'secure.py'),'{root}']))
    for phase in stages:
        args=[sys.executable,'-B',str(E/'independent.py'),name,phase]
        if '--inspect' in sys.argv:
            record=json.loads(subprocess.check_output(args+['--inspect']))
            print(name,phase,sorted(record['source']),record['field']['human_note_count'],list(record['patches']),flush=True)
        else:
            assert '--run' in sys.argv
            subprocess.run(args,env=env,check=True)
if __name__=='__main__':
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(audit,[n for n in sys.argv[1:] if n in names] or names))
