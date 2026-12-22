"""Audit local traces without running model code. Emits de-identified measurements and visible answers."""
import csv
import gzip
import json
from pathlib import Path
import re
import sys
from field import HERE, h, ORDERS, SK, REPO
from measure import response

sys.path.insert(0,str(HERE.parent/'E005-E006-flash'))
from run import TOOLS

TARGET=HERE/'local'
ids=set()
trees={}
initial={}
keys=set()


def audit(file):
    with gzip.open(file,'rb') as raw:
        events=list(map(json.loads,raw))
    start,end=events[0],events[-1]
    assert start['event']=='start' and end['event']=='end'
    label=start['session']
    case,arm=start['case'],start['arm']
    batch=file.parent.name
    trial='src' if batch.startswith('src') else 'high' if batch.startswith('high') else 'base'
    assert label[0]==case and label[-1]==arm
    budget=start['params']['max_tokens']
    assert start['params']==dict(h.PARAMS,max_tokens=(4096 if trial=='base' else 12288))
    tree_key=(case,trial=='src',arm=='C')
    assert trees.setdefault(tree_key,start['tree'])==start['tree']
    system,user=start['messages']
    assert user['content']==ORDERS[case]
    core=system['content'].split('\n宿主已加载')[0]
    assert initial.setdefault(case,core)==core
    if arm=='B':
        rev,name=SK[case]
        skill=h.git(REPO,'show',f'{rev}:skills/{name}/SKILL.md')
        assert system['content'].endswith(skill.decode()) and any(k.endswith('SKILL.md') for k in start['host'])
    else:
        assert core==system['content'] and not any(k.startswith('skills') for k in start['host'])
    apis=[a for a in events if a['event']=='api']
    tools=[a for a in events if a['event']=='shell']
    first=h.encode(dict(**start['params'],messages=start['messages'],tools=TOOLS))
    assert apis[0]['request_sha256']==h.digest(first)
    charges=[]; calls=[]; actions=[]; signals=[]
    for a in apis:
        if not a.get('gateway'):
            assert 'error' in a
            continue
        response(a,ids)
        g=a['gateway']
        charges.append(g.get('cost'))
        calls.append([a['at'],a['seconds'],g['in']+g['cache_read'],g['cache_read'],g['out'],g.get('reasoning',0),
                      a['finish'],a['request_sha256'],a['response_sha256']])
    commands={t['id']:json.loads(t['function']['arguments'])['command'] for a in apis
              for t in a.get('message',{}).get('tool_calls',[])}
    for t in tools:
        assert commands[t['tool_id']]==t['command']
        visible=t['output']
        if t['truncated']:
            visible=visible[:18000]+'\n[中间输出截断]\n'+visible[-6000:]
        for tag,needle in [('preview_document','|work| &work.branch().state.document,'),
                           ('texture_count','p.targets.len()'),('new_texture','published.targets.push(image.clone())'),
                           ('portable_read','# Portable minimum'),('schema_rejected','project contains an unsupported database schema'),
                           ('single_object','revision=1 objects=1 derivations=0 diagnostics=0')]:
            if needle in visible:signals.append([len(actions)+1,tag])
        cmd=t['command'].replace('\n',' ')
        actions.append([t['turn'],t['code'],t['seconds'],t['size'],t['truncated'],cmd[:170],
                        h.digest(t['output'].encode()),'xcrun: error:' in t['output']])
    last=apis[-1]
    key=h.digest(last.get('id',str(file)).encode())[:8]
    assert key not in keys
    keys.add(key)
    answer=last.get('message',{}).get('content') or ''
    changed=end['changed']
    assert not any(p in start['before'] for p in changed)
    artifact=None
    if case=='S':
        # Independent control in replay.py establishes which input the historical reader opens.
        oracle=json.loads((HERE/'evidence/replay.json').read_bytes())['database']['files']
        assert all(start['before'][f'incoming/{name}.imagine'][1]==oracle[name]['sha256'] for name in ('hill','lake'))
        want={'out/'+name+'.imagine':rec['sha256'] for name,rec in oracle.items()
              if name!='restored_schema' and rec['code']==0}
        artifact={k:v[1] for k,v in changed.items() if v}==want
    if case=='N':
        log=json.loads((HERE/'evidence/replay.json').read_bytes())['garden']['3']
        val=bytes.fromhex(end['index'] or '').decode('utf-8')
        artifact=(val.splitlines()==[str(log['PASS'])+'\t'+log['renderer'][0]] and list(changed)==['out/index.tsv'])
    elapsed=sum(c[1] for c in calls)
    ref=[t for t in tools if re.search(r'references/|governance-summary|change-protocol',t['command'])]
    row=dict(id=key,series=trial,session=label,cap=budget,tree=start['tree'],stop=end['stop'],finish=last.get('finish',last.get('error')),
             artifact=artifact,requests=len(apis),routed=len(calls),tools=len(tools),input=sum(c[2] for c in calls),
             cached=sum(c[3] for c in calls),output=sum(c[4] for c in calls),reasoning=sum(c[5] for c in calls),
             setup_s=start['setup'],wall_s=end['wall'],model_s=round(elapsed,4),shell_s=round(sum(t['seconds'] for t in tools),4),
             nonzero=sum(t['code']!=0 for t in tools),xcrun=sum(t[-1] for t in actions),truncated=sum(t['truncated'] for t in tools),
             same_shell=len(tools)-len({t['command'].strip() for t in tools}),ref_path=len(ref),
             cost=sum(charges) if charges and None not in charges else None,
             raw_sha256=h.digest(file.read_bytes()))
    return row,dict(id=key,started=start['at'],ended=end['at'],calls=calls,actions=actions,signals=signals,answer=answer,
                    changed=changed,index=end['index'])


if __name__=='__main__':
    rows=[]
    with (TARGET/'events.jsonl').open('wb') as obs:
        for batch in ['ab','c','high-ab','high-c','src-ab','src-c']:
            p=TARGET/batch
            if not p.exists():continue
            schedule=json.loads((p/'batch.json').read_bytes())
            for label,*_ in schedule['batch']:
                try:
                    row,record=audit(p/(label+'.jsonl.gz'))
                except (EOFError,FileNotFoundError):
                    if '--partial' in sys.argv:continue
                    raise
                rows.append(row)
                obs.write(h.encode(record)+b'\n')
        if '--partial' not in sys.argv:
            assert len(rows)==32
            assert len({(r['series'],r['session']) for r in rows})==len(rows)
            assert all(r['requests']==r['routed'] for r in rows)
    with (TARGET/'runs.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows),'sessions,',len(ids),'matched response IDs')
