"""P sensitivity only. Same user message, optional access to contemporaneous source."""
import runpy
import sys
from zipfile import ZipFile
from io import BytesIO
import field
from field import h, HERE, IM

baseline = field.prepare

def expanded(base,case,arm):
    msg,_ = baseline(base,case,arm)
    project = base/'project'
    raw = h.git(IM,'archive','--format=zip',field.REV[case],'Cargo.toml','Cargo.lock',
                'rust-toolchain.toml','crates')
    with ZipFile(BytesIO(raw)) as z:
        for p in z.namelist():
            if p.endswith('/') or p in ('crates/app/examples/clover_desktop_spike.swift',
                    'crates/harness/src/model/providers/evidence_tests.rs'):
                continue
            data=z.read(p)
            assert not any(b in data.lower() for b in (b'/users/',b'zhong',b'engineering-governance'))
            (project/p).parent.mkdir(parents=True,exist_ok=True)
            (project/p).write_bytes(data)
    # Replace the synthetic index and root instead of exposing the intervening committed source.
    import shutil
    shutil.rmtree(project/'.git')
    _,tree=h.seed(project)
    return msg,tree


if __name__=='__main__':
    if sys.argv[1:] != ['--live']:
        import tempfile
        from pathlib import Path
        for arm in 'ABC':
            with tempfile.TemporaryDirectory() as d:
                msg,tree=expanded(Path(d).resolve(),'P',arm)
                print(arm,tree)
        raise SystemExit()
    field.prepare=expanded
    h.PARAMS=dict(h.PARAMS,max_tokens=12288)
    for arms in ('AB','C'):
        sys.argv=['collect.py','--live',arms,'--cases','P','--folder','local/src-'+arms.lower()]
        runpy.run_path(str(HERE/'collect.py'),run_name='__main__')
