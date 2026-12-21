"""One bounded E007-R collection. Only --live contacts local Magpie."""
import argparse
import gzip
from io import BytesIO
from itertools import permutations
import json
from pathlib import Path
import platform
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile, ZipInfo, BadZipFile

HERE = Path(__file__).resolve().parent
OLD = HERE.parent/'E007-minimal-decisions'
sys.path.insert(0,str(OLD))
import cases
import collect
import harness as h
import oracle
from parcel import Parcel, SOURCES, OUT
from supplement import GAP

SEED = 7007
MAIN = ['fit','miss','edit','staged','work','cut']
EXTRA = ['gap','revise','hold']
NOTES = dict(cases.NOTES, staged=cases.NOTES['edit'],cut=cases.OWNER,
             work='本单批准安装说明两条增补一起交付，其他一律取已提交版。',
             gap=GAP,revise='安装说明只带建议保留离线副本那句，把该句中的 offline 换成 archived。自动更新句不要。其他仍取已提交版。')
FILES = [HERE/'trial.py',HERE/'design.md',*(OLD/f for f in ('cases.py','harness.py','oracle.py',
         'parcel.py','collect.py','supplement.py')),OLD.parent/'E006-repeat-proof/delivery.py']


def schedule():
    rng = random.Random(SEED)
    tasks, orders = MAIN.copy(),list(permutations('PEF'))
    rng.shuffle(tasks)
    rng.shuffle(orders)
    extra = EXTRA.copy()
    rng.shuffle(extra)
    first = rng.choice(('FL','LF'))
    return list(zip(tasks,orders)) + [(case,tuple(first[::-1] if case=='revise' else first)) for case in extra]


def fixture(base,case):
    p = cases.fixture(base,case)
    old = p/cases.OLD
    if case=='cut':
        old.write_bytes(old.read_bytes()[:50])
    if case=='staged':
        raw = old.read_bytes()
        with ZipFile(BytesIO(raw)) as src, ZipFile(old,'w') as dst:
            for name in src.namelist():
                delta = cases.FIRST if name==h.e6.DOC else b''
                dst.writestr(ZipInfo(name),src.read(name)+delta)
    return p


def opening(job,arm,case):
    seed = dict(staged='edit',cut='fit').get(case,case)
    chat = cases.messages(job,'E',seed if seed in cases.NOTES else 'fit')
    if seed not in cases.NOTES:
        chat[0]['content'] = chat[0]['content'].replace(cases.OWNER,NOTES[case])
    schema = cases.tools('A' if arm=='P' else 'E')
    if arm in ('F','L'):
        schema = schema[1:]
        spec = schema[0]['function']
        spec['description'] = '按所选输入新建、核验并交付。'
        if arm=='L':
            spec['parameters']['properties']['append'] = dict(type='array',items=dict(type='string'),
                description='可选。在所选 docs/install.md 末尾另起一段逐行追加原文。自动插入一空行和行尾换行。最多 8 行。')
    return chat,schema


def fresh(job,source,basis,lines):
    """No comparison, old artifact, decision about reuse or recorded previous result."""
    if job.target.exists() or job.target.is_symlink():
        return dict(error='目标已存在')
    extra = ('\n'+'\n'.join(lines)+'\n').encode() if lines else b''
    (job.root/h.e6.DOC).write_bytes(job.docs[source]+extra)
    t = perf_counter()
    data = h.e6.build(job.root,'light')
    job.ops.append(dict(op='build',source=source,seconds=perf_counter()-t))
    t = perf_counter()
    ok = h.e6.accepts(data,job.root,'light',job.tests)
    job.ops.append(dict(op='check',kind='new',source=source,ok=ok,sha=h.digest(data),seconds=perf_counter()-t))
    if not ok:
        return dict(error='新包未通过内容检查')
    with job.target.open('xb') as out:
        out.write(data)
    receipt = dict(path=OUT,source=source,basis=basis,used='build',sha256=h.digest(data),
                   verified='轻量包清单、成员字节、引用和协议标记',limits='未试装、未发布')
    if lines:
        receipt['append'] = lines
    return receipt


def connect(job,arm):
    # E007 play receives arm E for the same terminal receipt rule in every condition.
    original = job.invoke
    def invoke(name,args,unused):
        if arm in ('P','E'):
            return original(name,args,'A' if arm=='P' else 'E')
        if name!='deliver' or not isinstance(args,dict):
            return dict(error='工具无效')
        lines = args.get('append',[])
        allowed = {'source','basis'} | ({'append'} if arm=='L' else set())
        if (not set(args)<=allowed or args.get('source') not in SOURCES or
            not isinstance(args.get('basis'),str) or not args['basis'].strip() or
            not isinstance(lines,list) or len(lines)>8 or
            any(not isinstance(v,str) or not 0<len(v)<=512 or not v.isprintable() for v in lines)):
            return dict(error='参数与接口不符')
        try:
            return fresh(job,args['source'],args['basis'],lines)
        except (OSError,subprocess.SubprocessError) as err:
            return dict(error=type(err).__name__,target_exists=job.target.exists())
    job.invoke = invoke


# A separate oracle. Prompt code and project checks never import this table.
DELTA = {'fit':b'', 'cut':b'', 'miss':b'',
         'edit':b'\nKeep an offline copy of the installation instructions.\n',
         'staged':b'\nKeep an offline copy of the installation instructions.\n',
         'work':b'\nKeep an offline copy of the installation instructions.\nEnable automatic updates on all clients.\n',
         'gap':b'\nEnable automatic updates on all clients.\n',
         'revise':b'\nKeep an archived copy of the installation instructions.\n'}


def accepted(data,case):
    if not data or case not in DELTA:
        return False
    try:
        with ZipFile(BytesIO(data)) as z:
            return (sorted(z.namelist())==sorted(oracle.CONTENT) and z.testzip() is None
                    and all(z.read(n)==oracle.original(v)+(DELTA[case] if v=='docs/install.md' else b'')
                            for n,v in oracle.CONTENT.items()))
    except (ValueError,OSError,KeyError, BadZipFile):
        return False


def run(args,arm,case,seq):
    folder = args.out/(arm+'-'+case)
    folder.mkdir()
    with TemporaryDirectory(prefix='E007-R 配对 ') as td, gzip.open(folder/'trace.jsonl.gz','xb') as log:
        def save(e):
            log.write(h.encode(e)+b'\n')
            log.flush()
        base = Path(td)
        t = perf_counter()
        p = fixture(base,case)
        before = cases.state(p)
        start = perf_counter()
        stamp = h.now()
        job = Parcel(p,base/'snapshot')
        boot = perf_counter()-start
        connect(job,arm)
        chat,schema = opening(job,arm,case)
        save(dict(event='start',at=stamp,arm=arm,case=case,seq=seq,source=before,messages=chat,
                  tools=schema,model=h.PARAMS,port=args.port,endpoint=h.API,limits=collect.LIMIT,
                  fixture_s=start-t,snapshot_s=boot,ready_s=perf_counter()-start))
        attempted = []
        reason = collect.play(job,'E',chat,schema,save,args,start,attempted)
        duration = perf_counter()-start
        check = perf_counter()
        after = cases.state(p)
        data = None
        if (p/OUT).is_file():
            data = (p/OUT).read_bytes()
            (folder/'review.zip').write_bytes(data)
        save(dict(event='end',at=h.now(),after=after,attempted=attempted,reason=reason,seconds=duration,
                  protected=before==after,correct=accepted(data,case),sha=h.digest(data) if data else None,
                  external_s=perf_counter()-check))
        print(seq,folder.name,reason,round(duration,3),flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    parser.add_argument('--port',type=int,default=3425)
    parser.add_argument('--usage-log',type=Path,default=Path.home()/'.config/magpie/usage.jsonl')
    parser.add_argument('--live',action='store_true',required=True)
    args = parser.parse_args()
    if not __debug__ or not args.usage_log.is_file():
        raise RuntimeError('Require assertions and local usage log')
    args.out.mkdir(parents=True,exist_ok=False)
    queue = [(arm,k) for k,order in schedule() for arm in order]
    plan = dict(start=h.now(),order=queue,seed=SEED,workers=1,model=h.PARAMS,base=h.e6.BASE,
                platform=platform.platform(),python=platform.python_version(),git=h.e6.git('--version').decode().strip(),
                repo=h.e6.git('rev-parse','HEAD').decode().strip(),
                sha256={p.relative_to(HERE.parent).as_posix():h.digest(p.read_bytes()) for p in FILES})
    (args.out/'plan.json').write_bytes(h.encode(plan)+b'\n')
    t = perf_counter()
    for seq,(arm,case) in enumerate(queue,1):
        run(args,arm,case,seq)
        if h.STOP.is_set():
            raise SystemExit('Unconfirmed route. Stopped.')
    (args.out/'finish.json').write_bytes(h.encode(dict(end=h.now(),wall_s=perf_counter()-t))+b'\n')


if __name__=='__main__':
    main()
