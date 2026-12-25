"""Post-hoc check. Can the changes build on the uninstrumented project?"""
from setup import E, L, B, export
from rooms import names
import hashlib, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

def check(name):
    d=L/('plain-'+name)
    patch=E/'evidence'/(name+'.patch')
    export(source,B,d)
    subprocess.run(['git','init','-q'],cwd=d,check=True)
    with (E/'evidence'/(name+'-plain.log')).open('x',encoding='utf-8') as report:
        print('base',B,'patch_sha256',hashlib.sha256(patch.read_bytes()).hexdigest(),file=report)
        for cmd in [['git','apply','--check',str(patch)],['git','apply',str(patch)],['cargo','test','--offline','--locked','-p','imagine-application','--test','creation_continuity']]:
            print(' '.join(cmd).replace(str(patch),patch.name),file=report,flush=True)
            cp=subprocess.run(cmd,env={**os.environ,'CARGO_PROFILE_DEV_OPT_LEVEL':'0','CARGO_PROFILE_DEV_DEBUG':'0','CARGO_BUILD_JOBS':'2'},stdout=subprocess.PIPE,stderr=subprocess.STDOUT,cwd=d)
            out=cp.stdout.decode(errors='replace')
            (L/(name+'-plain-full.log')).write_bytes(cp.stdout)
            print('\n'.join(s.replace(str(d),'.') for s in out.splitlines() if 'Compiling ' not in s),file=report)
            print('exit',cp.returncode,file=report)
            if cp.returncode:break
    print(name,cp.returncode,flush=True)
if __name__=='__main__':
    source=__import__('pathlib').Path(sys.argv[1]).resolve()
    with ThreadPoolExecutor(3) as pool:list(pool.map(check,names))
