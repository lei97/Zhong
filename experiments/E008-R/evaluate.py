"""Check explicit frozen candidates in separate worktrees. Never operate on the working copies."""
import json,os,sys,subprocess,time
from concurrent.futures import ThreadPoolExecutor
from setup import E
from rooms import names
def check(which):
    name,phase=which.split('-')
    assert name in names and phase in ('sent','fixed')
    env=dict(os.environ,E008_REVIEW_PREFIX=json.dumps([sys.executable,str(E/'secure.py'),'{root}']))
    subprocess.run([sys.executable,'-B',str(E/'independent.py'),name,phase],env=env,check=True)
if __name__=='__main__':
    assert len(sys.argv)>1 and __debug__
    with ThreadPoolExecutor(3) as pool:list(pool.map(check,sys.argv[1:]))
