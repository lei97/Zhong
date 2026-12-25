"""Recompute the publication tables from observed host turns, terminal traces, and transfer receipts."""
import csv, hashlib, json
from collections import Counter
from datetime import datetime
from pathlib import Path

EV=Path(__file__).resolve().parent/'evidence'
def info(file):return json.loads((EV/file).read_text(encoding='utf-8'))
def iso(x):return datetime.fromisoformat(x).timestamp()
def events(file):return [json.loads(x) for x in (EV/file).read_text(encoding='utf-8').splitlines()]
def sec(x):return round(x,2)

def verify_records(n, atcut, entry, final):
    records=EV/'records'
    ticket='工单/BUG-1024.md'
    human=(EV.parent/'input'/'human.md').read_bytes()
    assert atcut[ticket]!=entry[ticket]
    if n=='pine':
        assert entry[ticket]==final[ticket]
        pairs=[('pine-README.txt','工程现场/BUG-1024/04 测试交接/README.md'),
               ('pine-复核.txt','工程现场/BUG-1024/03 修复后复查/复核.md')]
    else:
        pairs=[(n+'-BUG-1024.txt',ticket)]
        assert (records/pairs[0][0]).read_bytes().count(human.strip())==1
    for filename,key in pairs:
        assert hashlib.sha256((records/filename).read_bytes()).hexdigest()==final[key]
    proof=info('plain-equivalence.json')[n]
    assert proof['human_text_occurrences']==1 and proof['issue_matches_end']
    assert proof['identical_to_plain'] and proof['files']==387
    assert hashlib.sha256((EV/(n+'.patch')).read_bytes()).hexdigest()==proof['review_patch']
    receipt=info(n+'-receipt.json')
    patch,=[v for k,v in final.items() if k.endswith('/BUG-1024.patch')]
    assert proof['delivered_patch']==patch==receipt['patch']
    assert receipt['exit']==0 and receipt['same_as_fixed'] and receipt['unchanged_inputs']
    review=info(n+'-review.json')
    assert review['fixture_unchanged'] and all(r['exit']==0 for r in review['results'])
    assert all(final['Imagine/'+k]==v for k,v in review['source'].items())

def analyze():
    output=[]
    stages=[]
    for group,n,follow,reopen in [('A','pine','north','oak'),('B','lake','east','elm'),('C','sand','west','ash')]:
        all_ev=events(n+'.jsonl')
        initial,second,last=[info('session-'+k+'.json') for k in (n,follow,reopen)]
        turns=[initial['turns'][0],*sorted(second['turns'],key=lambda t:t['start']),last['turns'][0]]
        assert len(turns)==4 and all(r['model']=='gpt-6.3-astra' and r['effort']=='ultra' for r in (initial,second,last))
        for t,phase in zip(turns,('work','resume','delivery','recall')):
            e=[x for x in all_ev if x['phase']==phase]
            assert len(t['commands'])-sum(c.get('exitCode')==125 for c in t['commands'])==len(e)
            stages.append(dict(group=group,phase=phase,host_s=sec(t['durationMs']/1000),
                interval_s=sec(iso(e[-1]['end'])-iso(e[0]['start'])),terminal_s=sec(sum(x['elapsed'] for x in e)),
                batches=len(e),host_exec=len(t['commands']),output_bytes=sum(x['bytes'] for x in e),
                skill_bytes=sum(r[-1] for x in e for r in x['reads'])))
        case=[x for x in all_ev if x['phase']!='recall']
        first,resume,delivery,recall=stages[-4:]
        res=[x for x in case if x['phase']=='resume']
        t0=iso(res[0]['start'])
        def first_s(pred):return sec(iso(next(x for x in res if pred(x))['end'])-t0)
        ticket=first_s(lambda x:'cat 工单/BUG-1024.md' in x['cmd'])
        read=first_s(lambda x:any(v.startswith('QA-POLL') for v in x['summary']))
        source=first_s(lambda x:any(k.startswith('Imagine/crates/') for k in x['changes']))
        f=[x for x in events('transfers.jsonl') if x['command']=='RETR' and x['path'].startswith(n+'/')]
        counts=Counter(r['path'] for r in f if r['ok'])
        def files(step):return info(n+'-'+step+'.json')['files']
        atcut=files('cutoff')
        entry=files('handoff')
        final=files('sent')
        assert final==files('end')
        verify_records(n,atcut,entry,final)
        assert all(final[k]==v for k,v in entry.items() if k!='工单/BUG-1024.md')
        saved=[k for k in atcut if k.endswith('/field.log')]
        assert len(saved)==1 and any(x['changes'].get(saved[0])==atcut[saved[0]] and 'QA-POLL ' in str(x['summary']) for x in case)
        assert not any(k.startswith('Imagine/') for k in entry)
        assert not any('工单/BUG-1024.md' in x['changes'] for x in all_ev if x['phase']=='work')
        output.append(dict(group=group,ftp_RETR=len(f),ftp_ok=sum(counts.values()),ftp_extra_ok=sum(k-1 for k in counts.values()),
                        ftp_bytes=sum(x['bytes'] for x in f),ftp_426=sum(x['code']==426 for x in f),before_files=sum(k.startswith('工程现场/') for k in atcut),
                        new_scene_files=sum(k.startswith('工程现场/') for k in final)-3,
                        total_scene_files=sum(k.startswith('工程现场/') for k in final),ticket_changes=sum('工单/BUG-1024.md' in x['changes'] for x in case),
                        src_edits=sum(k.startswith('Imagine/') for k in final),batches=len(case),host_exec=sum(len(t['commands']) for t in turns[:3]),
                        first_to_ticket_s=ticket,first_to_failure_log_s=read,first_to_source_write_s=source,
                        host_to_ticket_s=sec(iso(next(x for x in res if 'cat 工单/BUG-1024.md' in x['cmd'])['end'])-turns[1]['start']),
                        terminal_s=sec(sum(x['elapsed'] for x in case)),host_turns_s=sec(sum(t['durationMs'] for t in turns[:3])/1000),
                        work_s=sec(iso([x for x in case if x['phase']=='work'][-1]['end'])-turns[0]['start']+sum(t['durationMs'] for t in turns[1:3])/1000),
                        first_test_s=next(x['elapsed'] for x in case if 'QA-POLL ' in str(x['summary'])),
                        recall_s=recall['host_s'],recall_batches=recall['batches'],skill_bytes=sum(r[-1] for x in case for r in x['reads']),
                        output_bytes=sum(x['bytes'] for x in case)))
    for path,rows in [('costs.csv',output),('phases.csv',stages)]:
        with (EV/path).open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,rows[0],lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
if __name__=='__main__':analyze()
