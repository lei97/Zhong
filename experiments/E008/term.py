"""Observer terminal for this run, not an isolation boundary. Pass a single shell batch on stdin or as argv[2].
Use only in a trusted local experiment; the host still controls permissions.
An isolated work folder contains ordinary files. Only the observer sees the trace."""
import hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
from datetime import datetime, timezone

root=Path(__file__).resolve().parent
def utc():
    return datetime.now(timezone.utc).isoformat()
def sha(x):
    return hashlib.sha256(x).hexdigest()
def survey(w):
    info={}
    for folder,dirs,files in os.walk(w):
        dirs[:]=[n for n in dirs if n not in ('.git','target')]
        folder=Path(folder)
        for f in files:
            p=folder/f
            if not p.is_symlink() and p.is_file():
                s=p.stat()
                info[p.relative_to(w).as_posix()]=[s.st_size,s.st_mtime_ns]
    return info
def main():
    name=sys.argv[1]
    assert name in ('pine','lake','sand')
    w=root/'local'/name
    obs=w.with_name('obs-'+name)
    cmd=sys.argv[2] if len(sys.argv)>2 else sys.stdin.read()
    if (obs/'cut').exists():
        time.sleep(30)
        return 125
    lock=obs/'busy'
    try:
        lock.mkdir()
    except FileExistsError:
        print('Terminal busy. Wait for previous batch.',file=sys.stderr)
        return 125
    try:
        t0=time.monotonic()
        start=utc()
        phase=(obs/'phase').read_text().strip() if (obs/'phase').exists() else 'work'
        before=survey(w)
        env={k:v for k,v in os.environ.items() if k in ('PATH','HOME','SHELL','LANG','LC_ALL','USER','TMPDIR','SYSTEMROOT','SYSTEMDRIVE','WINDIR','COMSPEC','TEMP','TMP','USERPROFILE','LOCALAPPDATA','PATHEXT','CARGO_HOME','RUSTUP_HOME','DEVELOPER_DIR','SDKROOT')}
        env.update(CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_DEV_OPT_LEVEL='0',CARGO_NET_OFFLINE='true',CARGO_BUILD_JOBS='3',PYTHONDONTWRITEBYTECODE='1',GIT_CEILING_DIRECTORIES=str(w.parent))
        shell=['zsh','-f','-c'] if sys.platform=='darwin' else (['powershell.exe','-NoProfile','-Command'] if os.name=='nt' else ['bash','--noprofile','--norc','-c'])
        cp=subprocess.run([*shell,cmd],cwd=w,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env)
        lines=cp.stdout.decode(errors='replace').splitlines()
        after=survey(w)
        change={k:sha((w/k).read_bytes()) if k in after and after[k][0] < 5000000 else ('large' if k in after else 'absent')
                for k in sorted(set(after)|set(before)) if before.get(k)!=after.get(k)}
        short=[s[:600] for s in lines if re.match(r'^(?:QA-POLL |request_bytes=|test result: |test status_after_request |error: test failed|curl: \(|.*: (?:OK|FAILED)$|\s*Finished .{0,160}target\(s\))',s)]
        reads=[]
        for f in (root.parent.parent/'skills/zhong').glob('**/*.md'):
            data=f.read_bytes()
            if data in cp.stdout:
                reads.append([f.name,sha(data),len(data)])
        event=dict(start=start,end=utc(),phase=phase,elapsed=round(time.monotonic()-t0,3),
                   cmd=cmd[:2400],exit=cp.returncode,bytes=len(cp.stdout),digest=sha(cp.stdout),
                   summary=short,reads=reads,changes=change)
        f=obs/'events.jsonl'
        with f.open('a',encoding='utf-8') as output:
            print(json.dumps(event,ensure_ascii=False),file=output)
        if phase=='work':
            marker=obs/'seen'
            if marker.exists():
                (obs/'cut').write_text(utc())
            elif any(s.startswith('QA-POLL ') and 'MODEL_RESPONSE_INVALID' in s for s in short):
                marker.write_text(utc())
            elif len(f.read_text(encoding='utf-8').splitlines())>=18:
                (obs/'cut').write_text(utc())
        sys.stdout.buffer.write(cp.stdout)
        return cp.returncode
    finally:
        lock.rmdir()
if __name__=='__main__':
    sys.exit(main())
