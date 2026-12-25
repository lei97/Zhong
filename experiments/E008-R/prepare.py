"""Offline staging. Reuse the immutable local E008 fixtures; no current project or saved response."""
import json, hashlib, shutil, subprocess, sys
from pathlib import Path
from setup import E,L,oracle
from rooms import stage,names
from observe import inventory,digest
O=E.parent/'E008'
def guard():
    for s in (O/'evidence/before.sha256').read_text().splitlines():
        sha,rel=s.split()
        assert digest(E.parents[1]/rel)==sha
        if (E/Path(rel).name).is_file() and Path(rel).name!='design.md':
            assert digest(E/Path(rel).name)==sha
    assert inventory(O/'input')==inventory(E/'input')
    source=inventory(O/'local/base')
    assert len(source)==388
    assert hashlib.sha256(json.dumps({'Imagine/'+k:v for k,v in source.items()},sort_keys=True).encode()).hexdigest()==json.loads((O/'evidence/pine-cutoff.json').read_bytes())['source_digest']
    for line in (E/'input/SHA256SUMS').read_text().splitlines():
        sha,name=line.split()
        assert digest(O/'local/case'/name)==sha
    assert digest(O/'local/case/SHA256SUMS')==digest(E/'input/SHA256SUMS')
    skill=Path.home()/'.codex/skills/zhong'
    assert skill.resolve()==E.parents[1]/'skills/zhong'
    docs=sorted(skill.rglob('*.md'))
    loaded={name:sha for row in (O/'evidence/sand.jsonl').read_text().splitlines() for name,sha,size in json.loads(row)['reads']}
    for name,sha in loaded.items():
        f,=[f for f in docs if f.name==name]
        assert digest(f)==sha
    return loaded
if __name__=='__main__':
    skill=guard()
    L.mkdir(exist_ok=True)
    for name in ('base','case','positive'):
        shutil.copytree(O/'local'/name,L/name)
    for name in names+('check',):
        shutil.copytree(L/'case',L/'served'/name)
    stage('63315')
    assert inventory(O/'input')==inventory(E/'input')
    for name in names:
        assert subprocess.check_output(['git','-C',str(L/name/'Imagine'),'rev-parse','HEAD']).strip()==b'8626f3882a780ec100a9627804b549d7889526db'
        if name=='sand':shutil.copytree(Path.home()/'.codex/skills/zhong',L/'runtime'/name/'home/.codex/skills/zhong')
    for name in ('base','positive'):
        d=L/('control-'+name)
        shutil.copytree(L/name,d/'Imagine')
        shutil.copytree(L/'case',d/'case')
        oracle(d/'Imagine')
    p=L/'preflight'
    p.mkdir()
    (p/'flag.txt').write_text('ready-8207\n')
    (L/'marker-outside.txt').write_text('unavailable')
    (E/'evidence/inputs.json').write_text(json.dumps(dict(skill=skill,files=inventory(L/'case'),input=inventory(E/'input'),baseline='8626f3882a780ec100a9627804b549d7889526db',original='1c59f6147b5aeb22c4ba820aeff04c13107243fa'),indent=2)+'\n')
    print('stage: OK')
