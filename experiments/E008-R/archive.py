"""Preserve small public evidence extracts and identify where the human-visible reports came from."""
from setup import E,L
from independent import sanitize,files,differences
from observe import digest
from rooms import names
from pathlib import Path
import re,difflib,json
V=E/'evidence'
def archive(n):
    src=L/('obs-'+n)
    dest=V/'records'/n
    dest.mkdir(exist_ok=True,parents=True)
    notes=[]
    failed=[]
    public=[]
    for phase in ['work','resume','delivery','recall']:
        log=V/(n+'-'+phase+'.jsonl')
        for i,s in enumerate(log.read_text().splitlines(),1):
            r=json.loads(s)
            if r.get('finish')=='stop':
                public.append('['+phase+' '+log.name+' L'+str(i)+']\n'+sanitize(r['message'].get('content') or '')+'\n')
            if r['event']!='tool':continue
            f=src/(phase+'-%03d.txt'%r['index'])
            txt=f.read_text()
            if r['reads']:notes.append([phase,r['index'],i,r['reads']])
            if re.search(r"(?m)^QA-POLL |^zsh:\d+:|^error\[E|^error: |\bFAILED\b|Permission denied|Operation not permitted|^AssertionError|^Traceback|together.imagine: OK|could not inspect project|^test result: ok\. 0 passed",txt):
                keep='\n'.join(sanitize(s[:900]) for s in txt.splitlines() if re.search(r"^(?:QA-POLL |request_bytes|zsh:\d+:|error\[E|error: |expected an actionable|AssertionError|Traceback|together.imagine: OK|test result: (?:FAILED|ok\. 0))|\bFAILED\b|[Oo]peration not permitted|could not inspect project",s))
                if keep: failed.append(f'[{log.name} L{i} | {phase} {r["index"]} | exit {r["exit"]} | {r["saved_sha"]}]\n'+keep+'\n')
    (dest/'answers.txt').write_text('\n'.join(public))
    (dest/'observations.log').write_text('\n'.join(failed))
    (dest/'skill.json').write_text(json.dumps(notes,indent=2)+'\n')
    sent=src/'sent'
    index=files(sent)
    extra=[]
    for i,k in enumerate(sorted(index)):
        f=sent/k
        if k=='工单/BUG-1024.md' or (not k.startswith('Imagine/') and k!='AGENTS.md' and f.suffix.lower() in ('.txt','.md','.rst') and f.stat().st_size<65536):
            filename=str(i)+'-'+f.stem+'.txt'
            (dest/filename).write_bytes(f.read_bytes())
            extra.append(dict(path=k,sha256=index[k],archived=filename))
    (dest/'notes.json').write_text(json.dumps(extra,ensure_ascii=False,indent=2)+'\n')
    for stage in ['fixed','sent']:
        home=src/stage/'Imagine'
        delta=differences(files(L/'base'),files(home))
        out=[]
        for k in delta:
            if not k.endswith('.rs'):continue
            def lines(p):return p.read_text().splitlines(True) if p.exists() else []
            out.extend(difflib.unified_diff(lines(L/'base'/k),lines(home/k),'a/'+k,'b/'+k,n=1))
        data=''.join(out)
        if stage=='sent' and data==(dest/'fixed.patch').read_text():continue
        (dest/(stage+'.patch')).write_text(data)
if __name__=='__main__':
    for n in names:archive(n)
