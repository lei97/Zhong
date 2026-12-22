"""Recheck local immutable records. No live models, no historical code execution."""
import json
from collections import Counter
from pathlib import Path
from field import IM, ARCH, P, S, G, h, HERE

def sha(path):
    return h.digest(path.read_bytes())

def read(path):
    return json.loads(path.read_bytes())

def threads():
    path=ARCH/'zhong-effectiveness'
    old=read(path/'2026-12-10-e01/chat-evidence.json')
    new=read(path/'2026-12-21-e02/evidence.json')
    sample=read(HERE/'evidence/sessions.json')['rows']
    groups=[]
    for index,(source,subset) in enumerate(((old,sample[:13]), (new,sample[13:]))):
        entries=[]
        for r,s in zip(source['inventory'],subset,strict=True):
            if index==0:
                cmds=[(c['turn'],c['classification']) for c in old['entry_commands'] if c['thread']==r['id']]
                positive=r['invokingTurns']
            else:
                cmds=[(t['turn'],c['category']) for t in r['entryEvidence'] for c in t['commands']]
                positive=len(r['entryEvidence'])
                assert Counter(t[0] for t in s['turns'])==r['statuses']
            assert len(s['turns'])==r['turns'] and sum(t[1] for t in s['turns'])==positive
            assert sum(t[2] for t in s['turns'])==len(cmds)
            entries.extend(cmds)
        turns=[t for s in subset for t in s['turns']]
        groups.append(dict(sessions=len(subset),turns=len(turns),
              positive_sessions=sum(any(t[1] for t in s['turns']) for s in subset),
              statuses=Counter(t[0] for t in turns),indexed=sum(t[1] for t in turns),
              completed_indexed=sum(t[1] for t in turns if t[0]=='completed'),
              entry_commands=Counter(c[1] for c in entries),
              nonzero_entry=sum(t[3] for t in turns),
              entry_read_turns=len({t for t,k in entries if k!='path_probe'}),
              sessions_AGENTS_command=sum(any(t[6] for t in s['turns']) for s in subset),
              visible_thread_labels=Counter(s['model'] for s in subset)))
    manifests=[]
    for rec in new['manifests']:
        manifest=IM/rec['manifest']
        assert sha(manifest)==rec['manifest_sha256']
        root=manifest.parent.parent if manifest.name=='frozen-evidence.sha256' else manifest.parent
        if manifest.suffix=='.json':
            entries=list(read(manifest).items())
        else:
            entries=[]
            for line in manifest.read_text(encoding='utf-8').splitlines():
                if line.strip():
                    expected,name=line.split(None,1)
                    entries.append((name.lstrip('* '),expected))
        count=sum(sha(root/f)==v for f,v in entries)
        assert count==len(entries)==rec['entries']
        manifests.append([rec['manifest'],sha(manifest),count])
    return groups,manifests

def availability():
    # Only the 5 session IDs with local turn_context data. Never emit conversation text.
    recent=read(ARCH/'zhong-effectiveness/2026-12-21-e02/evidence.json')['inventory']
    result={}
    for i,s in enumerate(recent,1):
        files=list((Path.home()/'.codex/sessions/2026').glob('*/*/*'+s['thread']+'.jsonl'))
        if len(files)!=1:continue
        models={}; catalog=0; guide=0
        with files[0].open(encoding='utf-8') as fp:
            for line in fp:
                obj=json.loads(line); p=obj['payload']
                if obj['type']=='turn_context':
                    models[p.get('turn_id')]=p['model']
                if obj['type']=='response_item' and p.get('type')=='message':
                    catalog+=int(p.get('role')=='developer' and '- zhong:' in line and '/zhong/SKILL.md' in line)
                    guide+=int(p.get('role')=='user' and 'AGENTS.md instructions for' in line)
        result[f'Q{i:02}']=dict(turn_models=Counter(models.values()),catalog_messages=catalog,project_instruction_messages=guide)
    return result

def original():
    root=ARCH/'simplification/2026-12-13-01'
    a,b=root/'before',root/'final'
    assert (a/'trace.out').read_bytes()==(b/'trace.out').read_bytes()
    files=lambda d:{p.name:sha(p) for p in (d/'traces').glob('*.imagine')}
    first=files(a)
    assert first==files(b)
    ex=ARCH/'architecture-complexity/2026-12-08-e02/evidence'
    def lines(f,pattern):
        return [l for l in f.read_text(encoding='utf-8').splitlines() if l.startswith(pattern)]
    structure={k:lines(ex/k/'lifecycle-verified.log','flat-reopen syncs=') for k in ('control','h2')}
    structure['revision']=lines(S/'evidence/control-contract.txt','H3:')
    for k in ('control','h6'):
        structure[k+'_keep']=lines(S/f'evidence/{k}-keep-guard.log','radius=')
    trace=next((P/'live/trace').glob('creation-*.log'))
    return dict(report=sha(IM/'docs/zhong-effectiveness-2026-12-10.md'),
        guide={r:h.digest(h.git(IM,'show',r+':AGENTS.md')) for r in ['1d30455','de472c7','389212e','2c4af6b','bb6096d']},
        snapshot=dict(trace_lines=len((a/'trace.out').read_bytes().splitlines()),sha=sha(a/'trace.out'),
                      identical_databases=len(first),file_list_digest=h.digest(h.encode(sorted(first.items())))),
        structure=structure, butterfly=[l.split(' stage=')[-1] for l in trace.read_text().splitlines()
             if any(x in l for x in ['http_status=', 'reply_bytes=', 'outcome=preview'])]+lines(P/'live/window.log',('The desktop offers Keep','no native composite:')))

if __name__=='__main__':
    groups,files=threads()
    print(json.dumps(dict(periods=groups,manifests=files,total=sum(x[2] for x in files),
              availability=availability(),observations=original()),ensure_ascii=False,indent=2))
