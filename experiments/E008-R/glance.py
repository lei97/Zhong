"""Read-only observer convenience, never passed to participants."""
from setup import E,L
import json,sys
from rooms import names
for name in names:
 for phase in sys.argv[1:] or ('work','resume','delivery','recall'):
    p=E/'evidence'/f'{name}-{phase}.jsonl'
    if not p.exists():continue
    items=[json.loads(s) for s in p.read_text().splitlines()]
    api=[r for r in items if r['event']=='api']
    print(name,phase,len(api),items[-1].get('reason',items[-1]['event']),round(items[-1]['s'],1))
    for r in items:
        if r['event']=='tool':
            cmd=r['command']
            if r['changed'] or r['qa_marker'] or r['exit']!=0 or 'cargo test ' in cmd or r['seconds']>0.6:
                print(r['index'],r['exit'],r['seconds'],','.join(k.split('/')[-1] for k in r['changed'])[:100],cmd.replace('\n',' ')[:72], [v[:45] for v in r['sample'] if v.startswith(('QA-POLL ','test result:','error['))][:4])
        if r['event']=='api' and (r.get('error') or r.get('finish') not in ('tool_calls','stop')):print('issue',r.get('error'),r.get('finish'))
        if r['event']=='trim':print('trim',len(r['indices']))
