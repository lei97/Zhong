"""Recompute from traces; never execute model text. --write creates new sheets only."""
import argparse
import csv
from io import StringIO
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from trial import (HERE, OLD, FILES, MAIN, OUT, Parcel, accepted, cases, collect,
                   fixture, h, opening, oracle, schedule)
import measure  # E007 trace reader and per-response identity / usage cross-checks only


def metrics(events,ids):
    start,end = events[0],events[-1]
    api = [v for v in events if v['event']=='api']
    tools = [v for v in events if v['event']=='tool']
    first = h.encode(dict(**h.PARAMS,messages=start['messages'],tools=start['tools']))
    assert start['model']==h.PARAMS and api[0]['request_sha256']==h.digest(first)
    assert start['limits']==collect.LIMIT and start['endpoint']==h.API
    for e in api:
        measure.response(e,ids)
    calls = [(i,c) for i,v in enumerate(api,1) for c in v['message'].get('tool_calls',[])]
    assert len(calls)>=len(tools)
    for t,(turn,c) in zip(tools,calls):
        assert (t['turn'],t['id'],t['name'],t['args'])==(turn,c['id'],c['function']['name'],json.loads(c['function']['arguments']))
    def preview(v):
        return v['name']=='compare' or (v['name']=='order' and v['args'].get('preview',False))
    acts = [v for v in tools if not preview(v) and v['name'] in ('deliver','order')]
    done = next((v for v in acts if 'path' in v['result']),None)
    ops = [v for t in tools for v in t['ops']]
    checks = [v for v in ops if v['op']=='check']
    keys = {(v['sha'],v['source']) for v in checks}
    if end['reason']=='receipt':
        assert done and done['terminal'] and 0 < done['elapsed'] <= end['seconds']
    post = api[done['turn']:] if done else []
    costs = [v['gateway'].get('cost') for v in api]
    used = done['result']['used'] if done else ''
    return dict(arm=start['arm'],case=start['case'],stop=end['reason'],used=used,
                actions=' '.join(f"{v['turn']}/{v['name']}/{v['args'].get('source','')}/{v['args'].get('via','')}" for v in tools),
                calls=len(api),requested=len(calls),tools=len(tools),errors=sum('error' in t['result'] for t in tools),
                attempts=len(acts),previews=sum(preview(t) for t in tools),
                builds=sum(v['op']=='build' for v in ops),checks=len(checks),repeat_checks=len(checks)-len(keys),
                input=sum(v['usage']['prompt_tokens'] for v in api),cached=sum(v['gateway']['cache_read'] for v in api),
                uncached=sum(v['gateway']['in'] for v in api),cache_write=sum(v['gateway']['cache_write'] for v in api),
                output=sum(v['usage']['completion_tokens'] for v in api),
                reasoning=sum(v['usage']['completion_tokens_details']['reasoning_tokens'] for v in api),
                seconds=round(end['seconds'],6),first_success_s=round(done['elapsed'],6) if done else '',
                post_calls=len(post),post_http_s=round(sum(e['seconds'] for e in post),6),
                http_s=round(sum(e['seconds'] for e in api),6),ready_s=round(start['ready_s'],6),
                tool_s=round(sum(e['seconds'] for e in tools),6),check_s=round(sum(e['seconds'] for e in checks),6),
                build_s=round(sum(e['seconds'] for e in ops if e['op']=='build'),6),
                fixture_s=round(start['fixture_s'],6),external_s=round(end['external_s'],6),
                cost=sum(costs) if all(isinstance(c,(float,int)) for c in costs) else 'NA',line=len(events)-1)


def run(root):
    plan = json.loads((root/'plan.json').read_bytes())
    assert plan['order']==[[a,k] for k,order in schedule() for a in order]
    assert plan['sha256']=={p.relative_to(HERE.parent).as_posix():h.digest(p.read_bytes()) for p in FILES}
    assert plan['base']==h.e6.BASE and plan['workers']==1 and (root/'finish.json').is_file()
    ids,blocks = set(),{}
    for n,(a,k) in enumerate(plan['order'],1):
        folder = root/(a+'-'+k)
        rows = measure.read(folder)
        start,end = rows[0],rows[-1]
        assert (start['seq'],start['arm'],start['case'])==(n,a,k)
        key = [start[f] for f in ('source','messages','model','port','limits')]
        if k not in blocks:
            with TemporaryDirectory(prefix='R 核查 ') as td:
                p = fixture(Path(td),k)
                src = cases.state(p)
                assert all(src[i]==start['source'][i] for i in ('head','index','files'))
                old = (p/cases.OLD).read_bytes()
                assert h.digest(old)==start['source']['old'][1]
                job = Parcel(p,Path(td)/'snapshot')
                expectations = {arm:opening(job,arm,k) for arm in dict(schedule())[k]}
            blocks[k] = key,expectations,old
        same,expected,old = blocks[k]
        assert same==key and expected[a]==(start['messages'],start['tools'])
        m = metrics(rows,ids)
        data = (folder/'review.zip').read_bytes() if (folder/'review.zip').exists() else None
        assert end['sha']==(h.digest(data) if data else None)
        assert end['protected']==(start['source']==end['after'])
        assert end['correct']==accepted(data,k)
        for e in rows:
            if e['event']!='tool':
                continue
            for op in e['ops']:
                if op['op']=='check':
                    blob = old if op['kind']=='old' else data
                    if blob is not None:
                        assert op['sha']==h.digest(blob)
                    if op['kind']=='old':
                        assert op['ok']==oracle.matches(old,op['source'])
            if 'path' in e['result']:
                r = e['result']
                assert r['path']==OUT and r['sha256']==end['sha'] and r['basis']==e['args']['basis']
                assert r['source']==e['args']['source'] and r['used']==('old' if data==old else 'build')
                assert r.get('append',[])==e['args'].get('append',[]) and e['terminal']
        status = ('stop' if k=='hold' and not m['attempts'] and not data and m['stop']=='answer'
                  else 'delivered' if end['correct'] and m['stop']=='receipt' else
                  'no_product' if data is None else 'wrong')
        yield dict(seq=n,part='main' if k in MAIN else 'extra',result=status,
                   protected=int(end['protected']),**m)


def historical():
    ids = set()
    for batch in ('r1','r2','s1','s2','t1','t2'):
        for a in ('ADE' if batch.startswith('r') else 'E'):
            for k in ('fit','miss','edit'):
                events = measure.read(OLD/'evidence'/batch/(a+'-'+k))
                yield dict(batch=batch,**metrics(events,ids))


def report(rows):
    for tag in ('rA','rD','rE','sE','tE','P','E','F','extraF','extraL'):
        group = [r for r in rows if r.get('batch', '')[:1]+('extra' if r.get('part')=='extra' else '')+r['arm']==tag]
        fields = 'calls tools previews checks builds input cached uncached output reasoning seconds post_http_s http_s ready_s tool_s'
        sums = {f:round(sum(r[f] for r in group),4) for f in fields.split()}
        sums['through_delivery'] = round(sum(r['first_success_s'] or 0 for r in group),4)
        print(tag,len(group),sums)
    table = {(r['arm'],r['case']):r for r in rows if r.get('part')=='main'}
    for a,b in ('PE','PF','EF'):
        diffs = [table[a,k]['seconds']-table[b,k]['seconds'] for k in MAIN]
        residual = [sum(diffs)-d for d in diffs]
        print(a+' minus '+b,dict(zip(MAIN,map(lambda v:round(v,3),diffs))),
              'median',round(median(diffs),3),'omit one',round(min(residual),3),round(max(residual),3))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root',type=Path,default=HERE/'evidence/live',nargs='?')
    parser.add_argument('--write',type=Path,help='create CSVs in an existing directory')
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('Use assertions')
    fresh,previous = list(run(args.root)),list(historical())
    report(previous+fresh)
    for arm in 'PEF':
        events = [measure.read(args.root/(arm+'-'+case))[1] for case in MAIN]
        print(arm, 'first response HTTP s / reasoning',round(sum(e['seconds'] for e in events),4),
              sum(e['usage']['completion_tokens_details']['reasoning_tokens'] for e in events))
    if not args.write:
        evidence = HERE/'evidence'
        listed = [row.split('  ',1) for row in (evidence/'SHA256SUMS').read_text(encoding='utf-8').splitlines()]
        observed = {p.relative_to(evidence).as_posix():h.digest(p.read_bytes()) for p in evidence.rglob('*')
                    if p.is_file() and p.suffix in ('.json','.gz','.zip')}
        assert observed=={path:sha for sha,path in listed}
        for name,script in [('offline','alternatives'),('backend','backend')]:
            assert json.loads((evidence/(name+'.json')).read_bytes())['script']==h.digest((HERE/(script+'.py')).read_bytes())
        with (HERE/'review.csv').open(encoding='utf-8',newline='') as file:
            review = list(csv.DictReader(file))
        refs = lambda rows: [tuple(str(r[k]) for k in ('seq','arm','case','line')) for r in rows]
        assert refs(review)==refs(fresh)
        print('Verified',len(fresh),'sessions,',sum(r['calls'] for r in fresh),'responses,',
              sum(r['result']=='delivered' for r in fresh),'delivered,',sum(r['protected'] for r in fresh),'protected')
    for name,rows in [('runs.csv',fresh),('original.csv',previous)]:
        f = StringIO()
        writer = csv.DictWriter(f,list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
        if args.write:
            with (args.write/name).open('x',encoding='utf-8',newline='') as out:
                out.write(f.getvalue())
        else:
            assert (HERE/name).read_text(encoding='utf-8')==f.getvalue()
