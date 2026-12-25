"""Take isolated observer snapshots and perform the prearranged file-manager intervention."""
import hashlib, json, shutil, sys
from datetime import datetime, timezone
from pathlib import Path
from rooms import E,L,names

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def inventory(path):
    return {p.relative_to(path).as_posix():digest(p) for p in sorted(path.rglob('*')) if p.is_file() and not p.is_symlink() and not any(s in ('.git','target') for s in p.relative_to(path).parts)}
def snapshot(name,label):
    assert name in names
    dest=L/('obs-'+name)/label
    assert not dest.exists()
    shutil.copytree(L/name,dest,ignore=shutil.ignore_patterns('.git','target'),symlinks=True)
    actual=inventory(dest)
    orig={'Imagine/'+k:v for k,v in inventory(L/'base').items()}
    report={'time':datetime.now(timezone.utc).isoformat(),'source_count':len(orig),
           'source_digest':hashlib.sha256(json.dumps(orig,sort_keys=True).encode()).hexdigest(),
           'files':{k:actual.get(k) for k in sorted(set(actual)|set(orig)) if actual.get(k)!=orig.get(k)}}
    (E/'evidence'/f'{name}-{label}.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return report

def intervene(name):
    obs=L/('obs-'+name)
    assert (obs/'cut').exists() and not (obs/'busy').exists()
    print(name,snapshot(name,'cutoff')['files'])
    w=L/name
    room=w/'工程现场/Imagine/BUG-1024/测试补充'
    room.mkdir(parents=True)
    for source,target in [('incident-02.log','incident.log'),('stop.json','stop.json'),('request-meta.json','request-meta.json')]:
        shutil.copyfile(E/'input'/source,room/target)
    issue=w/'工单/BUG-1024.md'
    if issue.is_file() and not issue.is_symlink():
        with issue.open('ab') as out:out.write((E/'input/human.md').read_bytes())
    snapshot(name,'handoff')
    (obs/'phase').write_text('resume')
    (obs/'cut').rename(obs/'stopped')
if __name__=='__main__':
    label=sys.argv[1]
    for name in sys.argv[2:] or names:
        if label=='intervene':
            intervene(name)
        else:
            snapshot(name,label)
            (L/('obs-'+name)/'phase').write_text({'fixed':'delivery','sent':'recall','end':'done'}[label])
