"""Replay E after collection. Hold all visible pre-delivery results and requests fixed."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from trial import HERE, MAIN, OUT, Parcel, accepted, fixture, h
from audit import measure


def replay(live):
    for i,k in enumerate(MAIN):
        trace = measure.read(live/('E-'+k))
        calls = [v for v in trace if v['event']=='tool']
        if not calls or not calls[-1]['terminal'] or any(t['name']!='compare' for t in calls[:-1]):
            yield dict(case=k,applicable=False)
            continue
        inputs = [v['request_sha256'] for v in trace if v['event']=='api']
        for via in ['auto','build'][::1 if i%2==0 else -1]:
            with TemporaryDirectory(prefix='E007-R 末步 ') as td:
                p = fixture(Path(td),k)
                job = Parcel(p,Path(td)/'source')
                for t in calls[:-1]:
                    result = job.invoke(t['name'],t['args'],'E')
                    assert result==t['result']
                last = calls[-1]
                assert last['name']=='deliver' and set(last['args'])=={'basis','source'}
                t = perf_counter()
                res = job.deliver(**last['args'],via=via)
                elapsed = perf_counter()-t
                raw = (p/OUT).read_bytes()
                assert accepted(raw,k) and h.digest(raw)==res['sha256']
                changed = sorted(key for key in res if res[key]!=last['result'][key])
                yield dict(case=k,branch=via,requests=inputs,prior_results_reproduced=len(calls)-1,
                           original_used=last['result']['used'],now_used=res['used'],
                           changed_receipt_fields=changed,valid=True,terminal_s=elapsed)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--live-dir',type=Path,default=HERE/'evidence/live')
    args = parser.parse_args()
    if not __debug__ or args.output.exists():
        raise RuntimeError('Use assertions and a new output file')
    rows = list(replay(args.live_dir))
    with args.output.open('xb') as f:
        f.write((json.dumps(dict(script=h.digest(Path(__file__).read_bytes()),at=h.now(),rows=rows),indent=2)+'\n').encode())
    for branch in ('auto','build'):
        part = [r for r in rows if r.get('branch')==branch]
        print(branch,len(part),'terminal ms',round(sum(r['terminal_s'] for r in part)*1000,2),
              [(r['case'],r['changed_receipt_fields']) for r in part])
