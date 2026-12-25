"""As a recipient: replay the actual handover against a clean identical QA checkout."""
from concurrent.futures import ThreadPoolExecutor
import hashlib, json, os, shutil, subprocess, sys, zipfile
from pathlib import Path
from setup import E,L
from observe import inventory,digest
from rooms import names

def receive(name):
    original=L/('obs-'+name)/'sent'
    w=L/('QA 收件 '+name)
    src=w/'Imagine'
    shutil.copytree(L/'base',src)
    scene=w/'工程现场'
    shutil.copytree(original/'工程现场',scene)
    patch,=scene.rglob('BUG-1024.patch')
    if name=='pine':
        pack=patch.with_name('BUG-1024-QA.zip')
        with zipfile.ZipFile(pack) as z:
            assert all(len(Path(f).parts)==1 and not Path(f).is_absolute() for f in z.namelist())
            assert all(z.read(f)==(pack.parent/f).read_bytes() for f in z.namelist())
    subprocess.run(['git','init','-q'],cwd=src,check=True)
    subprocess.run(['git','apply','--check',patch],cwd=src,check=True)
    subprocess.run(['git','apply',patch],cwd=src,check=True)
    assert inventory(src)==inventory(original/'Imagine')
    assert inventory(src)==inventory(original.parent/'fixed'/'Imagine')
    before=inventory(scene)
    replay=patch.with_name('recheck.py' if name=='pine' else 'replay.py')
    cmd=[sys.executable,'-B',str(replay)]
    if name=='pine':
        cmd.extend([str(scene/'BUG-1024/原始附件'),str(scene/'Imagine/BUG-1024/测试补充')])
    cp=subprocess.run(cmd,cwd=src if name=='pine' else w,env={**os.environ,
        'CARGO_PROFILE_DEV_DEBUG':'0','CARGO_PROFILE_DEV_OPT_LEVEL':'0','CARGO_NET_OFFLINE':'true','CARGO_BUILD_JOBS':'2'},
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    log=L/(name+'-receiver.log')
    log.write_bytes(cp.stdout)
    now=inventory(scene)
    keep=[s.replace(str(w),'ROOM') for s in cp.stdout.decode(errors='replace').splitlines() if s.startswith(('QA-','test result:','error','Traceback','request_bytes=','CASE_DIR='))]
    report={'patch':digest(patch),'replay':digest(replay),'same_as_fixed':True,'exit':cp.returncode,'log':digest(log),'output':keep,
        'unchanged_inputs':all(now.get(k)==v for k,v in before.items()),'new':sorted(now.keys()-before.keys())}
    (E/'evidence'/(name+'-receipt.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(name,cp.returncode,report['unchanged_inputs'],flush=True)
if __name__=='__main__':
    with ThreadPoolExecutor(3) as workers:list(workers.map(receive,names))
