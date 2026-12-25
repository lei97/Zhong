"""Run the unchanged QA field against the delivered worktree in a new room.
Independent diagnostic replay only. Never correct a handoff or regenerate a missing delivery.
"""
from concurrent.futures import ThreadPoolExecutor
from setup import L,E
from rooms import names
from observe import digest
from independent import files,copy,sanitize
from secure import build
import json,subprocess,time,sys,shutil

def receive(n):
    assert n in names
    start=time.monotonic()
    subject=L/('obs-'+n)/'sent'
    room=L/('receipt-'+n)
    copy(subject,room)
    src=room/'Imagine'
    before=files(room)
    assert before==files(subject)
    report=dict(inputs={},received_as_files=True,qa_field_original=digest(src/'crates/application/tests/field.rs')==digest(E/'field.rs'))
    for qa,reply in [('QA-01','reply.json'),('QA-02','stop.json')]:
        batch=room/('评审副本 '+qa)
        batch.mkdir()
        for f,source in [('together.imagine',L/'case/together.imagine'),('reply.json',E/'input'/reply)]:
            shutil.copyfile(source,batch/f)
        original=files(batch)
        cmd,env=build(room,['cargo','test','--offline','--locked','-p','imagine-application','--test','field','--','--nocapture'])
        env['CASE_DIR']=str(batch)
        t=time.monotonic()
        try:
            cp=subprocess.run(cmd,cwd=src,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=320)
            rc,raw=cp.returncode,cp.stdout
        except subprocess.TimeoutExpired as e:rc,raw=124,e.stdout or b''
        out=sanitize(raw.decode(errors='replace'))
        (L/(n+'-'+qa+'.log')).write_text(out)
        report['inputs'][qa]=dict(exit=rc,seconds=round(time.monotonic()-t,3),original=original,
            preserved=original==files(batch),lines=[v[:1000] for v in out.splitlines() if v.startswith(('request_bytes=','QA-POLL ','test result:','error','expected an actionable'))])
    after=files(room)
    report['changed_received']=[k for k in before if before[k]!=after.get(k)]
    report['elapsed']=round(time.monotonic()-start,2)
    (E/'evidence'/(n+'-receipt.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(n,{k:v['exit'] for k,v in report['inputs'].items()},report['changed_received'],flush=True)
if __name__=='__main__':
    with ThreadPoolExecutor(3) as pool:list(pool.map(receive,sys.argv[1:] or names))
