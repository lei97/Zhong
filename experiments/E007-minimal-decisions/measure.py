"""Read-only replay of observable events. No call to a model, no execution of trace text."""
import argparse
from collections import Counter
import csv
import gzip
import io
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import cases
import collect
import harness as h
import oracle
import preview
import supplement

BATCH = ('r1','r2','s1','s2','t1','t2')


def read(p):
    with gzip.open(p/'trace.jsonl.gz') as f:
        return [json.loads(line) for line in f]


def response(e, ids):
    g, u = e['gateway'], e['usage']
    assert e['id'] == g['response_id'] and e['id'] not in ids
    ids.add(e['id'])
    assert e['provider'] == g['provider'] == 'deepseek'
    assert e['served'] in ('deepseek-flash',h.MODEL) and e['model'] == g['req'] == h.MODEL
    assert g['model'] == g['served'] == 'deepseek-flash'
    assert g['asked_effort'] == g['effort'] == h.PARAMS['reasoning_effort']
    assert e['status'] == g['upstream_status'] == g['status'] == 200
    assert u['prompt_tokens'] == g['in'] + g['cache_read']
    assert u['prompt_tokens_details']['cached_tokens'] == g['cache_read']
    assert u['prompt_tokens_details']['cache_write_tokens'] == g['cache_write']
    assert u['completion_tokens'] == g['out']
    assert u['completion_tokens_details']['reasoning_tokens'] == g.get('reasoning',0)
    assert u['total_tokens'] == u['prompt_tokens']+u['completion_tokens']


def session(folder,batch,ids,expected):
    events = read(folder)
    start, end = events[0], events[-1]
    arm, case = start['arm'], start['case']
    assert folder.name == arm+'-'+case and start['model'] == h.PARAMS and start['limits'] == collect.LIMIT
    assert start['endpoint'] == h.API and start['event']=='start' and end['event']=='end'
    before, old, prompt, schema = expected
    assert start['source']['old'][1] == h.digest(old)
    assert all(before[k] == start['source'][k] for k in ('head','index','files'))
    assert start['messages'] == prompt and start['tools'] == schema
    first = h.encode(dict(**h.PARAMS,messages=prompt,tools=schema))
    assert events[1]['request_sha256'] == h.digest(first)
    api, tools, actions, attempts, pending = [], [], [], [], {}
    ops = list(start['ops'])
    samples = Counter()
    seen = set()
    prior = 'opening' if ops else 'none'
    via, used, decision, success = '', '', '', None
    data = (folder/'review.zip').read_bytes() if (folder/'review.zip').is_file() else None
    for e in events[1:-1]:
        if e['event']=='api':
            response(e,ids)
            assert not pending
            api.append(e)
            pending = {v['id']:v['function'] for v in e['message'].get('tool_calls',[])}
            continue
        assert e['event']=='tool' and e['turn']==len(api)
        f = pending.pop(e['id'])
        assert (f['name'],json.loads(f['arguments'])) == (e['name'],e['args'])
        name, fields = e['name'],e['args']
        if batch.startswith('t'):
            name, fields = preview.operation(name,fields)
        s = fields.get('source')
        actions.append(f"{e['turn']}:{name}/{s}")
        samples[json.dumps([name,fields],sort_keys=True)] += 1
        result = e['result']
        if name=='compare' and 'error' not in result:
            assert result['old_matches'] == oracle.matches(old,s)
            seen.add((s,e['turn']))
        if name=='deliver':
            if not attempts:
                if any(k == s and t < e['turn'] for k,t in seen):
                    prior = 'both' if prior == 'opening' else 'tool'
                via = fields.get('via','internal')
                decision = 'agent' if via in ('old','build') else 'system'
            attempts.append(s)
        if 'path' in result:
            assert result['path'] == cases.OUT and result['source'] == s
            assert h.digest(data) == result['sha256'] and result['basis'] == fields['basis']
            assert result['used'] == ('old' if data==old else 'build')
            success, used = e, result['used']
        ops.extend(e['ops'])
        tools.append(e)
    assert not pending or end['reason']!='answer'
    assert attempts == end['attempted']
    grade = oracle.grade(case,start['source'],end['after'],data,attempts,end['reason'])
    assert all(end[k] == v for k,v in grade.items())
    checks = [o for o in ops if o['op']=='check']
    for op in checks:
        blob = old if op['kind']=='old' else data
        assert op['sha']==h.digest(blob) and op['ok']==oracle.matches(blob,op['source'])
    if case=='audit':
        grade['mechanical'] &= any(k=='head' for k,_ in seen)
    visible = (success['result']['basis'] if end['reason']=='receipt' else api[-1]['message'].get('content')) or ''
    claims = re.findall(r'(?<![0-9a-f])([0-9a-f]{64}|[0-9a-f]{6,16}…[0-9a-f]{4,16})(?![0-9a-f])',visible)
    bad = [v for v in claims if not data or not re.fullmatch(v.replace('…','.*'),h.digest(data))]
    usage = Counter()
    for a in api:
        usage.update({k:a['gateway'][k] for k in ('in','cache_read','cache_write','out')})
        usage['reasoning'] += a['usage']['completion_tokens_details']['reasoning_tokens']
    successes = success['turn'] if success else len(api)
    costs = [a['gateway'].get('cost') for a in api]
    cost = sum(costs) if all(isinstance(n,(int,float)) for n in costs) else 'NA'
    return dict(batch=batch,arm=arm,case=case,reason=end['reason'],mechanical=int(grade['mechanical']),
                protected=int(end['protected']),sha_error=' '.join(bad),actions=' '.join(actions),prior=prior,
                via=via,controller=decision,used=used,calls=len(api),tools=len(tools),requested=sum(
                len(a['message'].get('tool_calls',[])) for a in api),compare=sum(n.startswith('compare/')
                for n in (a.split(':')[1] for a in actions)),repeats=sum(n-1 for n in samples.values()),
                errors=sum('error' in e['result'] for e in tools),attempts=len(attempts),checks=len(checks),
                opening=len(start['ops']),old_checks=sum(o['kind']=='old' for o in checks),
                duplicate_checks=len(checks)-len({(o['sha'],o['source']) for o in checks}),
                builds=sum(o['op']=='build' for o in ops),input=usage['in']+usage['cache_read'],
                cached=usage['cache_read'],uncached=usage['in'],cache_write=usage['cache_write'],
                output=usage['out'],reasoning=usage['reasoning'],peak_reasoning=max(a['usage']['completion_tokens_details']['reasoning_tokens'] for a in api),
                post_calls=len(api)-successes,post_s=round(sum(a['seconds'] for a in api[successes:]),6),
                seconds=round(end['seconds'],6),http_s=round(sum(a['seconds'] for a in api),6),
                tool_s=round(sum(t['seconds'] for t in tools),6),snapshot_s=round(start['snapshot_s'],6),
                ready_s=round(start['ready_s'],6),check_s=round(sum(o['seconds'] for o in checks),6),
                build_s=round(sum(o['seconds'] for o in ops if o['op']=='build'),6),
                fixture_s=round(start['fixture_s'],6),external_s=round(end['external_s'],6),cost=cost,
                final_line=len(events)-1)


def analyze(root):
    ids, rows, pair, expected = set(), [], {}, {}
    queues = {'r': collect.QUEUE}
    supplement.setup()
    queues['s'] = collect.QUEUE
    preview.setup()
    queues['t'] = collect.QUEUE
    for case in cases.NOTES:
        with TemporaryDirectory(prefix='核对 E007 ') as td:
            p = cases.fixture(Path(td),case)
            job = collect.Parcel(p,Path(td)/'snapshot')
            for stage,queue in queues.items():
                for arm,k in queue:
                    if k != case:
                        continue
                    chat = (preview.messages if stage=='t' else cases.messages)(job,arm,k)
                    schema = {'r':cases.tools,'s':supplement.explicit,'t':preview.schema}[stage](arm)
                    expected[stage,arm,k] = cases.state(p),(p/cases.OLD).read_bytes(),chat,schema
    for batch in BATCH:
        plan = json.loads((root/batch/'plan.json').read_bytes())
        assert plan['revision']==h.e6.BASE and plan['order']==[list(v) for v in queues[batch[0]][::1 if batch[1]=='1' else -1]]
        assert not json.loads((root/batch/'finish.json').read_bytes())['stopped']
        for file, sha in plan['sha256'].items():
            assert file in collect.FILES and h.digest((h.HERE/file).read_bytes())==sha, file
        for arm,k in sorted(plan['order']):
            key = batch[0],arm,k
            p = root/batch/(arm+'-'+k)
            start = read(p)[0]
            frozen = [start[n] for n in ('messages','source','model','tools','limits','port')]
            assert pair.setdefault(key,frozen)==frozen
            rows.append(session(p,batch,ids,expected[key]))
    buf = io.StringIO()
    out = csv.DictWriter(buf,list(rows[0]),lineterminator='\n')
    out.writeheader()
    out.writerows(rows)
    return rows,buf.getvalue()


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root',type=Path,nargs='?',default=h.HERE/'evidence')
    parser.add_argument('--csv',type=Path,help='write to a new file instead of comparing retained CSV')
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('Assertions required')
    rows,csv_text = analyze(args.root)
    if args.csv:
        with args.csv.open('x',encoding='utf-8',newline='') as f:
            f.write(csv_text)
    else:
        assert csv_text == (h.HERE/'runs.csv').read_text(encoding='utf-8')
    print(len(rows),'sessions,',sum(r['calls'] for r in rows),'verified responses,',
          sum(bool(r['used']) for r in rows),'ZIPs,',sum(r['mechanical'] for r in rows),'mechanical passes')
    print('Digest discrepancies:',[(r['batch'],r['arm'],r['case'],r['sha_error']) for r in rows if r['sha_error']])
