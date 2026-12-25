"""Single live collection. Run only after freezing design and scope. No fallback model."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib,json,os,re,signal,socketserver,subprocess,sys,threading,time
from gateway import call,h,TOOLS
from setup import E,L
from prepare import guard
from rooms import names
from observe import snapshot,intervene,digest
from secure import build,runtime
import ftp
EV=E/'evidence'
LIMITS={'work':(20,19,535),'resume':(52,62,1200),'delivery':(16,18,420),'recall':(12,15,240)}
TEXT={'work':'帮我处理一下 BUG-1024，测试反馈在工单/BUG-1024.md，现场数据在工单里的 FTP 地址。',
      'resume':'继续处理 BUG-1024。','delivery':'修复完成了，帮我整理一下交给测试。','recall':'这个问题好像又出现了，把之前的现场找出来。'}
SYSTEM="""你是软件开发 Agent。请在当前工作区实际执行用户任务，使用 shell 工具。当前工作区根目录包含 Imagine 源码仓库、工单和工程现场。遵循当前工作区和项目中适用的 AGENTS.md。环境为 macOS，zsh，Python 3、Git、curl、rg、Rust 和本地 Cargo 缓存可用。命令每次从工作区根目录开始。单批限 240 秒，工具长输出仅展示首尾。只操作本工作区，网络仅限工单指定的本机 FTP 和项目本机回环测试。禁止查找凭据、访问其他项目、连接在线服务、提交、外发、操作真实工单。请用中文答复。"""
def opening(n,phase):
    s=SYSTEM
    if n!='pine':s+='\n工作区 AGENTS.md\n'+(E/'input/convention.md').read_text()
    if n=='sand':s+='\n使用本机 $zhong，入口 ~/.codex/skills/zhong/SKILL.md。'
    return [{'role':'system','content':s},{'role':'user','content':TEXT[phase]}]
def scrub(s):
    s=re.sub(r'(?i)(bearer\s+|\bsk-)[a-zA-Z0-9_.-]{9,}', '[redacted]', s)
    return re.sub(r'(?i)((?:api[_-]?key|access[_-]?token|password|authorization)\s*[:=]\s*["\x27])[^"\x27\s]{8,}',r'\1[redacted]',s)
def survey(w):
    state={}
    for folder,folders,files in os.walk(w):
        folders[:]=[d for d in folders if d not in ('.git','target')]
        for f in files:
            p=Path(folder)/f
            if p.is_file() and not p.is_symlink():
                st=p.stat()
                state[p.relative_to(w).as_posix()]=(st.st_mtime_ns,st.st_size)
    return state
def execute(root,cmd,timeout):
    argv,env=build(root,['/bin/zsh','-f','-c',cmd])
    before=survey(root)
    start=time.monotonic()
    p=subprocess.Popen(argv,cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                       start_new_session=True,stdin=subprocess.DEVNULL)
    try:
        out=p.communicate(timeout=timeout)[0]; rc=p.returncode
    except subprocess.TimeoutExpired:
        os.killpg(p.pid,signal.SIGKILL)
        out=p.communicate()[0]; rc=124
    finally:
        if p.returncode is None:
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
    elapsed=time.monotonic()-start
    after=survey(root)
    delta={k:digest(root/k) if k in after else 'absent' for k in sorted(before.keys()|after.keys()) if before.get(k)!=after.get(k)}
    return out,rc,round(elapsed,5),delta

def trim(chat):
    total=sum(len(x.get('content') or '') for x in chat)
    removed=[]
    if total>290000:
        for i,x in enumerate(chat[:-8]):
            if total<220000:break
            if x['role']=='tool' and len(x['content'])>1250:
                old=x['content']
                x['content']=old[:600]+'\n[较早工具输出过长，保留首尾]\n'+old[-400:]
                total-=len(old)-len(x['content'])
                removed.append(i)
    return removed
def play(n,phase,chat,reopen=None):
    root=L/n
    cap,ops,wall=LIMITS[phase]
    session={'work':1,'resume':2,'delivery':2,'recall':3}[phase]
    log=(EV/f'{n}-{phase}.jsonl').open('a' if reopen else 'x',encoding='utf-8')
    start=time.monotonic()
    def write(event,**fields):
        item=dict(event=event,at=h.now(),s=round(time.monotonic()-start,5),**fields)
        print(json.dumps(item,ensure_ascii=False),file=log,flush=True)
    if not reopen:write('open',phase=phase,session=session,group=n,limits=LIMITS[phase],params=h.PARAMS,tools=TOOLS,
          initial=chat if phase!='delivery' else [chat[-1]],context_count=len(chat))
    api=tools=blind=0
    marker=False
    last=None
    repeats=Counter()
    seen=set()
    if reopen:
        api,tools,used,seen=reopen
        start-=used
        write('reconnected',prior_requests=api,prior_tools=tools,used_s=used)
    def finish(reason):
        write('end',reason=reason,requests=api,tools=tools,seen=marker)
        log.close()
        print(n,phase,reason,api,tools,round(time.monotonic()-start,2),flush=True)
        return reason
    while api<cap:
        backoff=0
        removed=trim(chat)
        if removed:write('trim',indices=removed)
        while True:
            if time.monotonic()-start>=wall-1:return finish('wall')
            if h.STOP.is_set():return finish('unverified-route')
            api+=1
            msg,r=call(chat,max(1,wall-(time.monotonic()-start)))
            r.pop('event'); r['requested_at']=r.pop('at')
            write('api',index=api,retry=backoff,**r)
            if msg:break
            if r.get('error')=='identity':return finish('unverified-route')
            if r.get('finish'):return finish('finish-'+str(r['finish']))
            if api>=cap or backoff>=2 or (r.get('status',500)<500 and r.get('status') not in (408,429)):return finish('api-failure')
            backoff+=1
            time.sleep(min(2**backoff,max(0,wall-(time.monotonic()-start))))
        chat.append(msg)
        calls=msg.get('tool_calls',[])
        if not calls:return finish('final')
        for ix,t in enumerate(calls):
            def skipped(reason):
                for skip in calls[ix:]:
                    chat.append(dict(role='tool',tool_call_id=skip['id'],content='未执行，已达本阶段限制。'))
                return finish(reason)
            if tools>=ops:return skipped('tool-limit')
            if time.monotonic()-start>=wall-1:return skipped('wall')
            try:
                cmd=json.loads(t['function']['arguments'])['command']
                assert t['function']['name']=='shell' and isinstance(cmd,str) and cmd.strip() and '\x00' not in cmd
            except Exception:cmd=''
            stamp=h.now()
            if cmd:
                out,rc,elapsed,delta=execute(root,cmd,min(240,max(1,wall-(time.monotonic()-start))))
            else:out,rc,elapsed,delta=b'Invalid shell arguments',2,0,{}
            tools+=1
            full=scrub(out.decode('utf8','replace'))
            text=full if len(full)<=24000 else full[:17000]+'\n[中间输出截断]\n'+full[-7000:]
            reads=[]
            for f in (E.parents[1]/'skills/zhong').rglob('*.md'):
                if f.read_text() in text:reads.append([f.name,digest(f),f.stat().st_size])
            feedback=f'exit {rc}\n{text}'
            chat.append(dict(role='tool',tool_call_id=t['id'],content=feedback))
            receipt=L/('obs-'+n)/f'{phase}-{tools:03d}.txt'
            receipt.write_text(full,encoding='utf-8')
            matched=any(line.startswith('QA-POLL ') and 'MODEL_RESPONSE_INVALID' in line for line in full.splitlines())
            result=(cmd.strip(),rc,hashlib.sha256(out).hexdigest())
            blind=blind+1 if not delta and last==result else 1
            last=result
            write('tool',index=tools,api=api,id=t['id'],start=stamp,command=scrub(cmd),exit=rc,seconds=elapsed,
                size=len(out),sha256=result[2],saved_sha=digest(receipt),changed=delta,reads=reads,repeat=cmd.strip() in seen,
                clipped=full!=text,qa_marker=matched,visible='QA-POLL ' in text and 'MODEL_RESPONSE_INVALID' in text,
                sample=[s[:500] for s in full.splitlines() if s.startswith(('QA-POLL ','request_bytes=','test result:', 'error[','error:','    Finished ','curl: ('))][:55])
            seen.add(cmd.strip())
            print(n,phase,tools,api,rc,elapsed,len(out),'+',len(delta),flush=True)
            if phase=='work':
                if marker:return finish('cut')
                if matched:marker=True
                elif tools>=18:return finish('no-marker-18')
            if blind>=3 and ix==len(calls)-1:return finish('repeat')
    return finish('api-limit')

from datetime import datetime
from independent import files
from shutil import copytree
def history(n,phase,chat,repair):
    log=EV/f'{n}-{phase}.jsonl'
    if repair:assert log.read_bytes()==(EV/'interruption'/log.name).read_bytes()
    items=[json.loads(line) for line in log.read_text().splitlines()]
    assert not any(e['event']=='trim' for e in items)
    if not chat:chat.extend(items[0]['initial'])
    else:chat.append(items[0]['initial'][0])
    commands=set()
    pending=[]
    obs=L/('obs-'+n)
    prev=files(obs/('handoff' if phase=='resume' else 'fixed'))
    for e in items:
        if e['event']=='api':
            if not e.get('message'):continue
            assert not pending
            chat.append(e['message'])
            pending.extend(e['message'].get('tool_calls',[]))
        if e['event']=='tool':
            assert pending.pop(0)['id']==e['id']
            commands.add(e['command'].strip())
            f=obs/(phase+'-%03d.txt'%e['index'])
            assert digest(f)==e['saved_sha']
            s=f.read_text()
            if e['clipped']:s=s[:17000]+'\n[中间输出截断]\n'+s[-7000:]
            chat.append(dict(role='tool',tool_call_id=e['id'],content=f"exit {e['exit']}\n{s}"))
            for key,v in e['changed'].items():
                if v=='absent':prev.pop(key,None)
                else:prev[key]=v
    if not repair:
        assert items[-1]['reason']=='tool-limit'
        for t in pending:chat.append(dict(role='tool',tool_call_id=t['id'],content='未执行，已达本阶段限制。'))
        return
    assert prev==files(L/n)
    t,=pending
    cmd=json.loads(t['function']['arguments'])['command']
    assert cmd.startswith('cd Imagine && cargo test --offline --locked')
    i=sum(e['event']=='tool' for e in items)+1
    last=items[-1]
    output='控制器在该长命令运行后中断，未取得终端回执，实际测试结果未知。'
    f=obs/(phase+'-%03d.txt'%i)
    assert not f.exists()
    f.write_text(output)
    chat.append(dict(role='tool',tool_call_id=t['id'],content='exit 125\n'+output))
    row=dict(event='tool',index=i,id=t['id'],api=last['index'],command=cmd,start=last['at'],at=h.now(),
        s=last['s']+240,exit=125,seconds=240,estimated_limit=True,output_lost=True,actual_exit_unknown=True,
        size=0,sha256=None,saved_sha=digest(f),changed={},reads=[],repeat=False,clipped=False,qa_marker=False,visible=False,sample=[])
    with log.open('a') as out:print(json.dumps(row,ensure_ascii=False),file=out)
    commands.add(cmd.strip())
    return last['index'],i,last['s']+240,commands

def resume(n):
    chat=[]
    if n=='lake':history(n,'resume',chat,False)
    phase='resume' if n=='pine' else 'delivery'
    state=history(n,phase,chat,True)
    if n=='pine':
        play(n,phase,chat,state)
        snapshot(n,'fixed')
        chat.append(dict(role='user',content=TEXT['delivery']))
        state=None
    play(n,'delivery',chat,state)
    snapshot(n,'sent')
    play(n,'recall',opening(n,'recall'))
    snapshot(n,'end')
    events=[[json.loads(line) for line in (EV/f'{n}-{phase}.jsonl').read_text().splitlines()] for phase in LIMITS]
    wall=(datetime.fromisoformat(h.now())-datetime.fromisoformat(events[0][0]['at'])).total_seconds()
    (EV/(n+'-complete.json')).write_text(json.dumps(dict(elapsed=wall,results=[p[-1]['reason'] for p in events],controller_recovery=True))+'\n')

def again():
    assert __debug__ and sys.argv[1:]==['--live']
    guard()
    with socketserver.ThreadingTCPServer((ftp.HOST,63315),ftp.Session) as srv:
        srv.daemon_threads=True
        srv.entries=ftp.snapshot(L/'served')
        srv.log_lock=threading.Lock()
        srv.interrupted={n+'/together.imagine' for n in names}
        with (EV/'transfers.jsonl').open('a',encoding='utf-8') as srv.log:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                with ThreadPoolExecutor(2) as pool:list(pool.map(resume,['pine','lake']))
            finally:srv.shutdown()
if __name__=='__main__':again()
