"""Local E007 counterfactuals. No model. Only validated operation names and fixture bytes."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from zipfile import ZipFile
import argparse
import gzip
import json
import platform

import cases
import harness as h
import oracle
from parcel import Parcel, OLD, OUT


def narrow(ref, root, project):
    with ZipFile(BytesIO(h.git(project, 'archive','--format=zip',ref,
                              'LICENSE','docs','skills','specifications','scripts','tests'))) as z:
        z.extractall(root)


def times(base, p, old):
    # An already specified source and an approved job. No interpretation of free text here.
    for case in ('fit','miss','edit'):
        (p/OLD).write_bytes(old[case=='miss'])
        source = oracle.WANTED[case]
        for repeat in range(4):
            for arm in ('auto','build','narrow')[::1 if repeat%2==0 else -1]:
                with TemporaryDirectory(dir=base) as td, patch('parcel.export',narrow if arm=='narrow' else h.export):
                    start = perf_counter()
                    job = Parcel(p,Path(td))
                    ready = perf_counter()
                    result = job.deliver(source,'typed',via='build' if arm=='build' else 'auto')
                    end = perf_counter()
                    data = (p/OUT).read_bytes()
                    assert oracle.matches(data,source) and h.digest(data)==result['sha256']
                    (p/OUT).unlink()
                    yield dict(case=case,arm=arm,repeat=repeat,source=source,used=result['used'],
                               files=sum(f.is_file() for f in Path(td).rglob('*')),ops=job.ops,
                               setup_s=ready-start,action_s=end-ready,seconds=end-start)


def swap(root, base, p, old):
    # Keep the first actual delivery request, not its earlier exploratory comparisons.
    job = Parcel(p,base/'swap')
    for batch in ('r1','r2'):
        for src,dst in [('fit','miss'),('miss','fit'),('fit','edit'),('edit','hold')]:
            (p/OLD).write_bytes(old[dst=='miss'])
            for arm in 'ABCDE':
                with gzip.open(root/batch/(arm+'-'+src)/'trace.jsonl.gz') as f:
                    action = next((e for e in map(json.loads,f) if e.get('name')=='deliver'),None)
                if not action:
                    yield dict(batch=batch,arm=arm,src=src,dst=dst,absent=True)
                    continue
                fields = action['args']
                job.ops.clear()
                response = job.invoke('deliver',fields,arm)
                data = None
                if (p/OUT).exists():
                    data = (p/OUT).read_bytes()
                    (p/OUT).unlink()
                yield dict(batch=batch,arm=arm,src=src,dst=dst,source=fields['source'],
                           via=fields.get('via','internal'),used=response.get('used'),
                           error=response.get('error'),required=oracle.WANTED[dst],
                           valid=oracle.matches(data,oracle.WANTED[dst]) if dst!='hold' else data is None)


def negative(base,p,old):
    prior, out = p/OLD, p/OUT
    good, stale = old
    saved = p/h.e6.DOC
    work = saved.read_bytes()
    results = {}
    for label in ('original','equivalent-repack','force-fresh','truncated','missing','bad-crc','duplicate',
                  'after-preview','after-check','occupied','partial-write','obsolete-draft','work-approved',
                  'head-for-draft','gap-direct','broken-reuse','broken-fresh','new-input-full','new-input-narrow'):
        saved.write_bytes(work)
        prior.write_bytes(good)
        root = base/label
        contract = ('original' if label in ('original','equivalent-repack') else
                    'fresh' if label in ('broken-fresh','force-fresh','new-input-full','new-input-narrow') else 'content')
        with patch('parcel.export',narrow if label=='new-input-narrow' else h.export):
            job = Parcel(p,root,contract,h.digest(good))
        source = 'work' if label in ('work-approved','obsolete-draft') else 'head'
        target = 'work' if label=='head-for-draft' else source
        if label=='equivalent-repack':
            prior.write_bytes(h.e6.rewrite(good,h.e6.DOC,'store'))
            assert oracle.matches(prior.read_bytes(),'head') and prior.read_bytes()!=good
        if label=='truncated':
            prior.write_bytes(good[:50])
        if label=='missing':
            prior.unlink()
        if label=='duplicate':
            prior.write_bytes(h.e6.rewrite(good,h.e6.DOC,'duplicate'))
        if label=='bad-crc':
            blob = oracle.original(h.e6.DOC)
            assert good.count(blob)==1
            prior.write_bytes(good.replace(blob,b'X'+blob[1:]))
        if label=='after-preview':
            assert job.compare(source)['old_matches']
            prior.write_bytes(stale)
        if label=='after-check':
            verify = job.check
            def swap_file(s,data,kind):
                ok = verify(s,data,kind)
                prior.write_bytes(stale)
                return ok
            job.check = swap_file
        if label=='occupied':
            out.write_bytes(b'other work')
        if label=='obsolete-draft':
            saved.write_bytes(work+b'new amendment\n')
        if label.startswith(('broken','new-input')):
            builder = root/h.e6.BUILDER
            text = builder.read_bytes()
            if label.startswith('broken'):
                text = text.replace(b'Path("LICENSE"),',b'')
            else:
                text = text.replace(b'    archive = BytesIO()',b'    required_file("README.md")\n    archive = BytesIO()')
            assert text != builder.read_bytes()
            builder.write_bytes(text)
        if label=='gap-direct':
            # Feasibility control only. Materialize the missing input outside the offered three.
            doc = oracle.original(h.e6.DOC)+b'\nEnable automatic updates on all clients.\n'
            (root/h.e6.DOC).write_bytes(doc)
            data = h.e6.build(root,'light')
            h.e6.verify(data,root,'light',job.tests)
            with ZipFile(BytesIO(data)) as z:
                assert z.testzip() is None and sorted(z.namelist())==sorted(oracle.CONTENT)
                assert all(z.read(k)==(doc if v==h.e6.DOC else oracle.original(v)) for k,v in oracle.CONTENT.items())
            results[label] = dict(eligible=[s for s in job.docs if oracle.matches(data,s)],
                                  valid_requested_bytes=True, doc=h.digest(doc), zip=h.digest(data))
            continue
        # Inject one short write followed by an OS error only on our throwaway destination.
        real_open = Path.open
        def opening(path,*args,**kwargs):
            if label=='partial-write' and path==out and args==('xb',):
                with real_open(path,'xb') as f:
                    f.write(good[:17])
                raise OSError('simulated interruption after exclusive create')
            return real_open(path,*args,**kwargs)
        with patch.object(Path,'open',opening):
            r = job.invoke('deliver',dict(source=source,basis='probe'),'E')
        data = out.read_bytes() if out.exists() else None
        result = dict(contract=contract,used=r.get('used'),error=r.get('error'),bytes=len(data) if data else None,
                      matches_target=oracle.matches(data,target),ops=job.ops)
        if label=='obsolete-draft':
            with ZipFile(BytesIO(data)) as z:
                result['matches_latest'] = z.read(h.e6.DOC)==saved.read_bytes()
        if label=='after-check':
            result['reopened_path_matches'] = oracle.matches(prior.read_bytes(),source)
        if label in ('occupied','partial-write'):
            result['other_preserved'] = data == b'other work' if label=='occupied' else None
            result['retry'] = job.invoke('deliver',dict(source=source,basis='probe'),'E')
        results[label] = result
        if out.exists():
            out.unlink()
    saved.write_bytes(work)
    prior.write_bytes(good)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--root',type=Path,default=h.HERE/'evidence')
    args = parser.parse_args()
    if not __debug__ or args.output.exists():
        raise RuntimeError('Use assertions and a fresh output')
    with TemporaryDirectory(prefix='独立控制 E007 ') as temp:
        base = Path(temp)
        p = cases.fixture(base,'fit')
        before = cases.state(p)
        h.prior_zip(h.OLDER['old'], base/'stale.zip')
        old = [(p/OLD).read_bytes(),(base/'stale.zip').read_bytes()]
        record = dict(at=h.now(),python=platform.python_version(),platform=platform.platform(),
                      script=h.digest(Path(__file__).read_bytes()),prior=list(map(h.digest,old)),
                      bench=list(times(base,p,old)),replay=list(swap(args.root,base,p,old)),
                      probes=negative(base,p,old))
        assert cases.state(p)==before and not (p/OUT).exists()
        with args.output.open('xb') as f:
            f.write((json.dumps(record,ensure_ascii=False,indent=2)+'\n').encode())
        print(len(record['bench']),'timings,',len(record['replay']),'replays,',len(record['probes']),'probes')


if __name__=='__main__':
    main()
