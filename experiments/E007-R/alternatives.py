"""Offline falsification. Tiny controlled changes to real products, not new agent trials."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from zipfile import ZipFile, BadZipFile

from trial import HERE, MAIN, Parcel, accepted, cases, connect, fixture, h, oracle
import binding  # exact E007 equality check to challenge


def payload(data):
    with ZipFile(BytesIO(data)) as z:
        if sorted(z.namelist())!=sorted(oracle.CONTENT) or z.testzip() is not None:
            raise ValueError('invalid candidate')
        return {k:z.read(k) for k in z.namelist()}


def candidates(live):
    def product(name):
        data = (live/name/'review.zip').read_bytes()
        assert accepted(data,name.split('-')[1])
        return data
    a,b,c = map(product,['F-fit','P-staged','P-fit'])
    work = product('E-work')
    alt = product('L-gap')
    same_b = product('F-edit')
    assert payload(a)==payload(c) and payload(b)==payload(same_b) and b!=same_b
    base = {k:oracle.original(v) for k,v in oracle.CONTENT.items()}
    assert payload(a)==base
    initial = dict(A=a,B=b,C=c)
    tests = {
        'unchanged': initial,
        'other-now-eligible': dict(A=a,B=b,C=work),
        'fourth-added': dict(**initial,D=alt),
        'two-labels-one-change': dict(A=a,B=b,C=same_b),
        'repacked-unselected': dict(A=a,B=b,C=a),
        'unselected-removed': dict(A=a,B=b),
        'unreadable': dict(A=a,B=b,C=c[:50]),
    }
    prior = dict(head=h.e6.BASE,source='B',overlay=h.digest(payload(b)[h.e6.DOC]),note='唯一只改安装说明的候选',
                 contract='content',prompt=sorted(initial))
    output = {}
    for name,group in tests.items():
        fingerprint = {k:h.digest(v) for k,v in group.items()}
        current = prior | dict(prompt=sorted(group))
        carry = binding.permits(prior,current,None,name)['order_and_input']
        matches,unreadable = {},[]
        for label,raw in group.items():
            try:
                content = payload(raw)
            except (BadZipFile,ValueError):
                unreadable.append(label)
                continue
            if {k for k,v in content.items() if v!=base[k]}=={h.e6.DOC}:
                matches[label] = h.digest(content[h.e6.DOC])
        assert group['B']==b and matches.get('B')==prior['overlay']
        output[name] = dict(sha=fingerprint,eligible=matches,unreadable=unreadable,
            e007_order_and_input=carry,entire_listing=fingerprint==output.get('unchanged',{}).get('sha',fingerprint),
            named_B=accepted(group['B'],'staged'),
            unique_label=None if unreadable else len(matches)==1,
            unique_payload=None if unreadable else len(set(matches.values()))==1)
    return output


def controller(base,case):
    p = fixture(base,case)
    return Parcel(p,base/'source')


def local_costs(base):
    # Same already-selected source. Rotate order, ignore fixture and shared snapshot time.
    for case in MAIN:
        d = base/case
        d.mkdir()
        job = controller(d,case)
        source = dict(edit='index',staged='index',work='work').get(case,'head')
        invoke = job.invoke
        connect(job,'F')
        for i in range(3):
            routes = ['auto','fresh','ask-auto']
            for route in routes[i:]+routes[:i]:
                job.ops.clear()
                then = perf_counter()
                if route=='ask-auto':
                    job.compare(source)
                result = (job.invoke if route=='fresh' else invoke)('deliver',dict(source=source,basis='probe'),'E')
                elapsed = perf_counter()-then
                assert accepted(job.target.read_bytes(),case)
                job.target.unlink()
                yield dict(case=case,route=route,cycle=i,used=result['used'],seconds=elapsed,ops=list(job.ops))


def failures(base):
    job = controller(base,'fit')
    p,old,target = job.project,job.project/cases.OLD,job.target
    pristine = old.read_bytes()
    stale = (base/'miss'/'project'/cases.OLD).read_bytes()
    builder = job.root/h.e6.BUILDER
    text = builder.read_bytes()
    assert accepted(pristine,'fit') and not accepted(stale,'fit')
    auto = job.invoke
    connect(job,'F')
    fresh = job.invoke
    connect(job,'L')
    issue = dict(source='head',basis='probe')
    output = []
    def record(test,route,result,case='fit'):
        blob = target.read_bytes() if target.exists() else None
        output.append(dict(test=test,route=route,result=result,delivered=bool(blob),
                           correct_bytes=accepted(blob,case),same_old=blob==pristine))
        if target.exists():
            target.unlink()

    # Same preliminary proof, then mutate the file before the delivery action.
    approved = old.read_bytes()
    assert job.check('head',approved,'old')
    old.write_bytes(stale)
    for route in ('unchecked-path','retain-bytes'):
        target.write_bytes(old.read_bytes() if route=='unchecked-path' else approved)
        record('swapped',route,{'probe':True})
    for route in ('old','auto','build'):
        args = issue if route=='auto' else issue|dict(via=route)
        record('swapped',route,auto('deliver',args,'E' if route=='auto' else 'A'))
    old.write_bytes(pristine)
    # Eligibility vs a mandatory test of today's builder.
    builder.write_bytes(text.replace(b'Path("LICENSE"),',b''))
    assert text!=builder.read_bytes()
    for route,fn in [('auto',auto),('fresh',fresh)]:
        record('broken-builder',route,fn('deliver',issue,'E'))
    job.contract = 'fresh'
    record('require-fresh','auto',auto('deliver',issue,'E'))
    builder.write_bytes(text)
    job.contract,job.original = 'original',h.digest(pristine)
    record('original','auto',auto('deliver',issue,'E'))
    record('original','fresh-outside-contract',fresh('deliver',issue,'E'))
    job.contract = 'content'
    # A denied optional input can fail a project path even when a fresh build is valid.
    read = Path.read_bytes
    def denied(path):
        if path==old:
            raise PermissionError('simulated old file read failure')
        return read(path)
    with patch.object(Path,'read_bytes',denied):
        for route,fn in [('auto',auto),('fresh',fresh)]:
            record('unreadable-old',route,fn('deliver',issue,'E'))
        record('unreadable-old','explicit-build',auto('deliver',issue|dict(via='build'),'A'))
    # Build checks are relative to supplied text. They cannot verify a free-text approval.
    changed = issue|dict(append=['Enable automatic updates on all clients.','Unapproved note.'])
    record('extra-line','append',job.invoke('deliver',changed,'E'),'gap')
    record('wrong-approved-source','select-work',fresh('deliver',issue|dict(source='work'),'E'),'edit')
    # An old source claim and the same request can outlive a changed decision.
    for route,fn in [('auto',auto),('fresh',fresh)]:
        record('order-now-edit',route,fn('deliver',issue,'E'),'edit')
        record('order-withdrawn',route,fn('deliver',issue,'E'),'hold')
    return output


def show(data):
    for route in ('auto','fresh','ask-auto'):
        sums = [sum(r['seconds'] for r in data['timings'] if r['route']==route and r['cycle']==i)
                for i in range(3)]
        print(route,'six jobs, ms',*[round(v*1000,3) for v in sums],'median',round(median(sums)*1000,3))
    for k,row in data['selection'].items():
        print(k,*[row[n] for n in ('e007_order_and_input','entire_listing','named_B','unique_label','unique_payload')])
    for r in data['failures']:
        print(r['test'],r['route'],r['result'].get('error',r['result'].get('used','probe')),
              r['delivered'],r['correct_bytes'],r['same_old'])


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--live-dir',type=Path,default=HERE/'evidence/live')
    parser.add_argument('--write',type=Path,help='run on throwaway projects and create one JSON file')
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('Use assertions')
    if args.write:
        with TemporaryDirectory(prefix='E007-R 反例 ') as td:
            base = Path(td)
            data = dict(at=h.now(),script=h.digest(Path(__file__).read_bytes()),selection=candidates(args.live_dir),
                        timings=list(local_costs(base)),failures=failures(base))
        with args.write.open('xb') as f:
            f.write((json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode())
    else:
        data = json.loads((HERE/'evidence/offline.json').read_bytes())
        assert data['script']==h.digest(Path(__file__).read_bytes())
        assert candidates(args.live_dir)==data['selection']
    show(data)
