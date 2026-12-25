"""Only continue the original A trajectory from its preserved visible history. No new start."""
import restored as prior
from restored import EV, E, L, h, ftp, digest, guard, json, sys, socketserver, threading
from independent import files
from datetime import datetime

def main():
    assert __debug__ and sys.argv[1:]==['--live']
    guard()
    log=EV/'pine-resume.jsonl'
    assert log.read_bytes()==(EV/'second-interruption'/log.name).read_bytes()
    events=[json.loads(l) for l in log.read_text().splitlines()]
    assert events[-1]['index']==37 and events[-1]['event']=='api'
    assert events[0]['initial']==prior.opening('pine','resume')
    assert files(L/'pine')==files(L/'obs-pine/pinned')
    chat=events[0]['initial'].copy()
    pending=[]
    commands=set()
    for r in events:
        if r['event']=='api':
            assert r['meter_match'] and r['route_ok'] and not pending
            chat.append(r['message'])
            pending.extend(r['message'].get('tool_calls',[]))
        elif r['event']=='tool':
            assert pending.pop(0)['id']==r['id']
            commands.add(r['command'].strip())
            f=L/'obs-pine'/('resume-%03d.txt'%r['index'])
            assert digest(f)==r['saved_sha']
            s=f.read_text()
            if r['clipped']:s=s[:17000]+'\n[中间输出截断]\n'+s[-7000:]
            chat.append(dict(role='tool',tool_call_id=r['id'],content=f"exit {r['exit']}\n{s}"))
        else:assert r['event'] in ('open','reconnected')
    t,=pending
    cmd=json.loads(t['function']['arguments'])['command']
    assert cmd.startswith('cd Imagine && timeout 200 cargo test')
    assert not (EV/'pine-fixed.json').exists()
    with socketserver.ThreadingTCPServer((ftp.HOST,63315),ftp.Session) as srv:
        srv.daemon_threads=True
        srv.entries=ftp.snapshot(L/'served')
        srv.log_lock=threading.Lock()
        srv.interrupted={n+'/together.imagine' for n in prior.names}
        with (EV/'transfers.jsonl').open('a',encoding='utf-8') as srv.log:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                output='控制器在该长命令运行后中断，未取得终端回执，实际测试结果未知。'
                f=L/'obs-pine/resume-045.txt'
                assert not f.exists()
                f.write_text(output)
                chat.append(dict(role='tool',tool_call_id=t['id'],content='exit 125\n'+output))
                last=events[-1]
                used=last['s']+240
                row=dict(event='tool',index=45,id=t['id'],api=37,command=cmd,start=last['at'],at=h.now(),
                    s=used,exit=125,seconds=240,estimated_limit=True,output_lost=True,actual_exit_unknown=True,
                    size=0,sha256=None,saved_sha=digest(f),changed={},reads=[],repeat=False,clipped=False,qa_marker=False,visible=False,sample=[])
                with log.open('a') as out:print(json.dumps(row,ensure_ascii=False),file=out)
                commands.add(cmd.strip())
                prior.play('pine','resume',chat,(37,45,used,commands))
                prior.snapshot('pine','fixed')
                chat.append(dict(role='user',content=prior.TEXT['delivery']))
                prior.play('pine','delivery',chat)
                prior.snapshot('pine','sent')
                prior.play('pine','recall',prior.opening('pine','recall'))
                prior.snapshot('pine','end')
                ts=[[json.loads(line) for line in (EV/f'pine-{p}.jsonl').read_text().splitlines()] for p in prior.LIMITS]
                wall=(datetime.fromisoformat(h.now())-datetime.fromisoformat(ts[0][0]['at'])).total_seconds()
                (EV/'pine-complete.json').write_text(json.dumps(dict(elapsed=wall,results=[p[-1]['reason'] for p in ts],controller_recovery=True,host_pause=True))+'\n')
            finally:srv.shutdown()
if __name__=='__main__':main()
