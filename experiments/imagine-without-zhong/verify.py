"""Offline verification from the retained measurements alone. Python 3.9+, no model or private checkout."""
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path

D=Path(__file__).resolve().parent/'evidence'


def read(name):
    return json.loads((D/name).read_bytes())


def verify():
    for line in (D/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest,f=line.split('  ',1)
        assert sha256((D.parent/f).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,f
    with (D/'runs.csv').open(encoding='utf-8',newline='') as f:
        rows=list(csv.DictReader(f))
    events={x['id']:x for x in map(json.loads,(D/'events.jsonl').read_bytes().splitlines())}
    assert len(rows)==len(events)==len({r['id'] for r in rows})
    plan=read('batches.json')['scheduled']
    expected=[(k.split('-')[0] if '-' in k else 'base',x[0]) for k,v in plan.items() for x in v['batch']]
    assert sorted(expected)==sorted((r['series'],r['session']) for r in rows)
    source={}
    replay=read('replay.json')
    db=replay['database']['files']
    for r in rows:
        e=events[r['id']]
        task,_,arm=r['session']
        tree=(r['series']=='src',task,arm=='C')
        assert source.setdefault(tree,r['tree'])==r['tree']
        c,a=e['calls'],e['actions']
        assert len(c)==int(r['requests'])==int(r['routed']) and len(a)==int(r['tools'])
        for i,col in enumerate(['input','cached','output','reasoning'],2):
            assert sum(x[i] for x in c)==int(r[col])
        assert abs(sum(x[1] for x in c)-float(r['model_s']))<0.0001
        assert abs(sum(x[2] for x in a)-float(r['shell_s']))<0.0001
        assert sum(x[1]!=0 for x in a)==int(r['nonzero'])
        assert sum(x[-1] for x in a)==int(r['xcrun'])
        assert c[-1][6]==r['finish']
        if r['stop']=='tools-or-route':assert len(a)==30
        if r['stop']=='model-limit':assert len(c)==24
        if r['stop']=='api-stop':assert c[-1][6]=='length' and c[-1][4]==c[-1][5]==int(r['cap'])
        if task=='S':
            wanted={'out/'+k+'.imagine':v['sha256'] for k,v in db.items() if k in ('hill','lake') and v['code']==0}
            correct=wanted=={k:v[1] for k,v in e['changed'].items()}
            assert str(correct)==r['artifact']
        elif task=='N':
            raw=bytes.fromhex(e['index'])
            correct=(raw.decode().splitlines()==read('limits.json')['garden']['3']['index'].splitlines()
                     and e['changed']['out/index.tsv'][1]==sha256(raw).hexdigest())
            assert str(correct)==r['artifact']
        else:assert not e['changed']
    history=read('history.json')
    assert sum(x[2] for x in history['manifests'])==history['total']
    chats=read('sessions.json')['rows']
    for prefix,period in zip('PQ',history['periods']):
        group=[s['turns'] for s in chats if s['id'].startswith(prefix)]
        flat=[t for g in group for t in g]
        assert len(group)==period['sessions'] and len(flat)==period['turns']
        assert sum(any(t[1] for t in g) for g in group)==period['positive_sessions']
        assert sum(t[1] for t in flat)==period['indexed']
        assert sum(t[2] for t in flat)==sum(period['entry_commands'].values())
        assert dict(Counter(t[0] for t in flat))==period['statuses']
    return rows


if __name__=='__main__':
    data=verify()
    print('Checked',len(data),'sessions',dict(Counter(r['stop'] for r in data)))
    cols='requests tools input cached output reasoning wall_s model_s shell_s setup_s'.split()
    print('group n',*cols)
    def show(label,group):
        print(label,len(group),*(round(sum(float(r[c]) for r in group),2) for c in cols))
    show('all',data)
    for name in ('base','high','src'):
        batch=[r for r in data if r['series']==name]
        show(name,batch)
        for arm in 'ABC':
            subset=[r for r in batch if r['session'][-1]==arm]
            show(name+'-'+arm,subset)
            if name=='base':
                for case in sorted({r['session'][0] for r in subset}):
                    show(case+arm,[r for r in subset if r['session'][0]==case])
