"""Paid only with --live. Reuse the existing local Flash command sandbox and loop."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from field import HERE, h, prepare

sys.path.insert(0,str(HERE.parent/"E005-E006-flash"))
import run
import isolated

run.ask = lambda log,port,msg,write,remaining: h.ask(log,port,msg,write,remaining,run.TOOLS)
run.STOP = h.STOP
LOG = Path.home()/".config/magpie/usage.jsonl"


def canary(base, case):
    # No real home, other case, network or writes to host.
    cmd = """set -e
git status --porcelain
test -z "$(git remote)"
test "$(git rev-list --all --count)" = 1
test ! -r ../../canary.txt
if (echo x > ../host/write) 2>/dev/null; then exit 23; fi
python3 -c 'import socket,sqlite3,zlib; print(socket.socket().connect_ex(("127.0.0.1",3425)))' 2>/dev/null || echo denied
rg --version | head -1
which python3
"""
    if case=='S':
        cmd += '../host/imagine inspect incoming/hill.imagine\n'
    result = isolated.shell(base,cmd)
    assert not result['code'] and '0\n' not in result['output'].splitlines(keepends=True)[:1], result
    print(case, result['output'][:260], flush=True)


def launch(item):
    key,case,arm=item
    start=time.monotonic()
    with tempfile.TemporaryDirectory(prefix="ix-") as d:
        base=Path(d).resolve()
        msg,tree=prepare(base,case,arm)
        before=h.inventory(base/'project')
        setup=time.monotonic()-start
        path=out/(key+'.jsonl.gz')
        with gzip.open(path,'xb') as f:
            def write(row):
                f.write(h.encode(row)+b'\n')
                f.flush()
            write(dict(event='start',at=h.now(),session=key,case=case,arm=arm,tree=tree,
                       setup=round(setup,4),messages=msg.copy(),params=h.PARAMS,
                       host=h.inventory(base/'host'),before=before))
            t=time.monotonic()
            stop=run.play(base,msg,write,LOG,3425)
            wall=time.monotonic()-t
            after=h.inventory(base/'project')
            # No execution or host Git use on model-writable files.
            changed={k:after.get(k) for k in sorted(after.keys()|before.keys()) if before.get(k)!=after.get(k)}
            idx=base/'project/out/index.tsv'
            raw=idx.read_bytes().hex() if idx.is_file() and not idx.parent.is_symlink() and not idx.is_symlink() and idx.stat().st_size<1024 else None
            write(dict(event='end',at=h.now(),stop=stop,wall=round(wall,4),changed=changed,index=raw))
            print(key,stop,round(wall,2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',choices=['AB','C'])
    parser.add_argument('--folder',type=Path)
    parser.add_argument('--cases',default='PSGN')
    args=parser.parse_args()
    isolated.check_host()
    assert LOG.is_file()
    if not args.live:
        with tempfile.TemporaryDirectory(prefix="check-") as d:
            root=Path(d).resolve()
            (root/'canary.txt').write_text('private')
            for case in args.cases:
                base=root/case
                base.mkdir()
                _,tree=prepare(base,case,'B')
                print(tree,flush=True)
                canary(base,case)
    else:
        out=args.folder
        out.mkdir(parents=True,exist_ok=False)
        batch=[]
        for i,cases in enumerate((args.cases,args.cases[::-1])):
            for j,case in enumerate(cases):
                arms=args.live if (args.cases.index(case)+i)%2==0 else args.live[::-1]
                for arm in arms:
                    batch.append((f'{case}{i+1}{arm}',case,arm))
        meta=dict(at=h.now(),batch=batch,files={str(p.name):h.digest(p.read_bytes()) for p in
                  [HERE/'design.md',HERE/'field.py',HERE/'collect.py',Path(isolated.__file__),Path(run.__file__),Path(h.__file__)]
                  +([HERE/'adjust.py'] if args.live=='C' else [])})
        (out/'batch.json').write_bytes(h.encode(meta))
        with ThreadPoolExecutor(max_workers=2) as pool:
            for i in range(0,len(batch),2):
                list(pool.map(launch,batch[i:i+2]))
                if h.STOP.is_set():
                    raise SystemExit('route mismatch')
