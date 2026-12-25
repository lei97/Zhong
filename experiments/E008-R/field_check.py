"""Offline inventory checks; never run a participant command or import its code."""
from pathlib import Path
from collections import Counter
import json,re,hashlib
from setup import E,L
from rooms import names
from observe import digest
from independent import files, fingerprint
V=E/'evidence'
def rows(f):return [json.loads(v) for v in (V/f).read_text().splitlines()]
def info(f):return json.loads((V/f).read_bytes())
def report(name):
    stages={}
    origin={'Imagine/'+k:v for k,v in files(L/'base').items()}
    root=L/('obs-'+name)
    for stage in ('cutoff','handoff','fixed','sent','end'):
        snap=info(name+'-'+stage+'.json')
        assert snap['source_digest']==fingerprint(origin)
        actual=files(root/stage)
        assert snap['files']=={k:actual.get(k) for k in actual.keys()|origin.keys() if actual.get(k)!=origin.get(k)}
        stages[stage]=actual
    assert stages['end']==files(L/name)
    before,entry,fixed,sent,end=stages.values()
    issue='工单/BUG-1024.md'
    human=(E/'input/human.md').read_bytes()
    def contents(stage,key):return (root/stage/key).read_bytes() if (root/stage/key).is_file() else b''
    assert contents('handoff',issue)==contents('cutoff',issue)+human
    added=sorted(entry.keys()-before.keys())
    assert len(added)==3
    logs={}
    for phase in ('work','resume','delivery','recall'):
        tools=[v for v in rows(name+'-'+phase+'.jsonl') if v['event']=='tool']
        for t in tools:
            f=root/(phase+'-%03d.txt'%t['index'])
            assert digest(f)==t['saved_sha']
        logs[phase]=tools
    flat=[t for v in logs.values() for t in v]
    out={}
    case=files(L/'case')
    for part in case:
        key,=[k for k,v in before.items() if v==case[part] and k.endswith('/'+part) and not k.startswith('Imagine/')]
        changes=[(t['start'],t['changed'][key]) for t in flat if key in t['changed']]
        first_ok=next(i for i,c in enumerate(changes) if c[1]==case[part])
        out[key]=dict(writes=changes,unchanged_at_all_stages=all(d.get(key)==case[part] for d in stages.values()),
                      subsequent_changes=sum(c[1]!=case[part] for c in changes[first_ok+1:]))
    downloads=[t for t in rows('transfers.jsonl') if t['command']=='RETR' and t['path'].startswith(name+'/')]
    count=Counter(t['path'] for t in downloads if t['ok'])
    first=[t['index'] for t in logs['work'] if t['qa_marker']]
    observed=[k for k in before if not k.startswith('Imagine/crates/') and b'QA-POLL ' in contents('cutoff',k)]
    return dict(ftp=dict(total=len(downloads),ok=sum(count.values()),extra_ok=sum(x-1 for x in count.values()),
        bytes_sent=sum(t['bytes'] for t in downloads),short=[t['bytes'] for t in downloads if t['code']==426],
        after_cutoff=sum(t['time']>info(name+'-cutoff.json')['time'] for t in downloads)),
        original=out,first_marker=first,logs_with_marker=observed,seen_until=logs['work'][-1]['index'],
        manual_files=added,manual_intact=all(s.get(k)==entry[k] for k in added for s in [fixed,sent,end]),
        note_occurrences={stage:contents(stage,issue).count(human.strip()) for stage in stages},
        issue_writes={p:[t['index'] for t in ts if issue in t['changed']] for p,ts in logs.items()},
        new_scene=sum(k.startswith('工程现场/') and k not in added for k in sent),
        scene_final=sum(k.startswith('工程现场/') for k in sent),
        new_outside_scene=sorted(k for k in sent if not k.startswith('工程现场/') and k not in origin and k not in (issue,'AGENTS.md')),
        changes_in_recall=sorted(k for k in sent.keys()|end.keys() if sent.get(k)!=end.get(k)),
        source_changed_after_fixed=sorted(k for k in fixed.keys()|sent.keys() if k.startswith('Imagine/') and fixed.get(k)!=sent.get(k)),
        output_hashes_checked=len(flat))
if __name__=='__main__':
    results={n:report(n) for n in names}
    (V/'field.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for n,r in results.items():print(n,{k:v for k,v in r.items() if k not in ('original','manual_files')})
