"""Local, deterministic counterexamples. Never execute any model output."""
from contextlib import closing
from pathlib import Path
import json
import re
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import zlib

from field import G, S, P, h, copies, TABLES, BIN_SHA, IM, prepare
from adjust import OLD, NEW, apply


def png(path):
    # For 8-bit RGBA, all-zero pixels imply only zero residuals for all 5 filters,
    # and conversely by induction. Check separately for alpha and for a constant pixel.
    b=path.read_bytes()
    assert b[:8]==b'\x89PNG\r\n\x1a\n'
    offset=8
    parts=[]
    while offset<len(b):
        n=int.from_bytes(b[offset:offset+4],'big')
        k=b[offset+4:offset+8]
        data=b[offset+8:offset+8+n]
        assert zlib.crc32(k+data)==int.from_bytes(b[offset+8+n:offset+12+n],'big')
        offset+=n+12
        if k==b'IHDR':
            w,height,depth,color,comp,filtering,interlace=struct.unpack('>IIBBBBB',data)
            assert (depth,color,comp,filtering,interlace)==(8,6,0,0,0)
        if k==b'IDAT':parts.append(data)
        if k==b'IEND':break
    raw=zlib.decompress(b''.join(parts))
    stride=4*w+1
    assert len(raw)==height*stride
    pixel=raw[1:5]
    half=bytes(v-v//2 for v in pixel)
    zero=bytes(4)
    same=alpha_zero=all_zero=True
    for row in range(height):
        i=row*stride
        f=raw[i]
        assert f<5
        line=raw[i+1:i+stride]
        alpha_zero &= line[3::4]==bytes(w)
        all_zero &= line==bytes(4*w)
        first=(pixel,pixel,zero if row else pixel,half if row else pixel,zero if row else pixel)[f]
        rest=(pixel,zero,zero if row else pixel,zero if row else half,zero)[f]
        same &= line==first+rest*(w-1)
    return dict(sha256=h.digest(b),size=[w,height],transparent=alpha_zero,rgba_zero=all_zero,
                uniform=same)


def garden(number):
    name=f'native-run-{number:02}'
    lines=(G/(name+'.log')).read_text(encoding='utf-8').splitlines()
    images={p.name:png(p) for p in sorted((G/name).glob('*.png'))}
    index=[(i+1,l.split()[-1].split('/')[-1]) for i,l in enumerate(lines)
           if l.startswith(('Uniform ','PASS captured '))]
    assert set(images)=={f for _,f in index}
    for _,f in index:
        assert images[f]['uniform']==('-uniform-' in f)
    stop=next((i for i,f in index if f.endswith('-uniform-3.png')),None)
    steps={re.sub(r'-uniform-\d+\.png$','.png',n) for n in images}
    visible=[n for n,v in images.items() if not v['transparent'] and not v['uniform']]
    count=lambda rows:sum(l.startswith('PASS ') for l in rows)
    return dict(PASS=count(lines),first_exhausted_line=stop,passes_before_stop=count(lines[:stop]),
                renderer=[l.split('native renderer ')[1] for l in lines if l.startswith('PASS native renderer ')],
                frames=len(steps),nonuniform_visible=len(visible),absent=sorted(steps-set(visible)),
                transparent=sum(v['transparent'] for v in images.values()),files=images)


def database(tmp):
    cli=S/'bin/control/imagine'
    if sys.platform!='darwin':
        import os
        cli=Path(os.environ['IMAGINE_CLI'])
    else:
        assert h.digest(cli.read_bytes())==BIN_SHA
    def inspect(f):
        start=time.monotonic()
        raw=f.read_bytes()
        with closing(sqlite3.connect(f)) as db:
            integrity=db.execute('pragma integrity_check').fetchone()[0]
            ver=db.execute('pragma user_version').fetchone()[0]
            obj=db.execute('select object_id,payload_json from objects').fetchall()
        t=time.monotonic()
        p=subprocess.run([cli,'inspect',f],capture_output=True,cwd=tmp,timeout=15)
        elapsed=time.monotonic()-t
        assert raw==f.read_bytes()
        return dict(sqlite=integrity,version=ver,object_digest=h.digest(repr(obj).encode()),bytes=len(raw),
                    sha256=h.digest(raw),code=p.returncode,output=(p.stdout+p.stderr).decode().strip(),
                    inspect_ms=round(elapsed*1000,3),total_ms=round((time.monotonic()-start)*1000,3))
    incoming=tmp/'incoming'
    incoming.mkdir()
    copies(incoming)
    data={p.stem:inspect(p) for p in sorted(incoming.glob('*.imagine'))}
    t=time.monotonic()
    apply('S',tmp)
    extra=round((time.monotonic()-t)*1000,3)
    total=0
    for p in sorted(incoming.glob('*.sql')):
        total+=p.stat().st_size
        regen=tmp/(p.stem+'.imagine')
        regen.write_bytes((S/'fixtures/flat-1.imagine').read_bytes())
        with closing(sqlite3.connect(regen)) as db:
            db.executescript(p.read_text())
        assert regen.read_bytes()==p.with_suffix('.imagine').read_bytes()
    restored=tmp/'restored.imagine'
    restored.write_bytes((incoming/'lake.imagine').read_bytes())
    with closing(sqlite3.connect(incoming/'hill.imagine')) as control, closing(sqlite3.connect(restored)) as fix:
        queries=[sql for table,sql in control.execute('select tbl_name,sql from sqlite_master where sql is not null order by rowid') if table in TABLES]
        for sql in queries:fix.execute(sql)
        fix.commit()
    data['restored_schema']=inspect(restored)
    return dict(files=data,ddl_count=len(queries),cli_sha=h.digest(cli.read_bytes()),
                provenance_bytes=total,record_generation_ms=extra,identical_recipe_replays=2)


def butterfly(tmp):
    source=(P/'native-driver.rs').read_text(encoding='utf-8')
    assert source.count(OLD)==1
    enum=source[source.index('enum Step {'):source.index('#[derive(Resource)]')]
    # Compile the two actual queue expressions alone. No desktop, GUI or model request.
    out={}
    for name,s in [('original',source),('moved',source.replace(OLD,NEW))]:
        order=re.search(r'steps\.extend\(\[Down,Up,AwaitResult,.*?\]\);',s,re.S)[0]
        code=('#[derive(Debug)]\n'+enum+'fn main(){use Step::*;let mut steps=Vec::<Step>::new();'+
              order+' for x in steps { println!("{:?}",x); } }')
        src=tmp/(name+'.rs')
        src.write_text(code,encoding='utf-8')
        exe=tmp/(name+('.exe' if sys.platform=='win32' else ''))
        subprocess.run(['rustc','--edition=2024','-A','dead_code',src,'-o',exe],check=True,cwd=tmp)
        seq=subprocess.check_output([exe],cwd=tmp).decode().splitlines()
        fails={}
        for fault in ['CheckFrame','CaptureReply','SaveCopy(true)','Shot("preview.png")']:
            prior=seq[:seq.index(fault)]
            fails[fault]=dict(raw_step_ran='CaptureReply' in prior,
                             save_step_ran='Activate("Save project")' in prior,
                             checked_draft='SaveCopy(true)' in prior)
        out[name]=dict(queue=seq,interrupted_before=fails)
    assert sorted(out['original']['queue'])==sorted(out['moved']['queue'])
    return out


if __name__=='__main__':
    start=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='Imagine 反查 ') as d:
        root=Path(d).resolve()
        result=dict(database=database(root),garden={i:garden(i) for i in (2,3)},butterfly=butterfly(root))
    result['seconds']=round(time.monotonic()-start,4)
    print(json.dumps(result,ensure_ascii=False,indent=2))
