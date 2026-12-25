"""Transport is the E007/E007-R implementation. No model fallback path."""
import json,sys,time,subprocess
from pathlib import Path
from setup import E,L
from secure import build
sys.path.insert(0,str(E.parent/'E007-minimal-decisions'))
import harness as h
h.PARAMS=dict(h.PARAMS,max_tokens=8192)
LOG=Path.home()/'.config/magpie/usage.jsonl'
PORT=3425
TOOLS=[dict(type='function',function=dict(name='shell',description='在工作区根目录用新开的 zsh -f 执行一批命令。合并返回输出和退出码。每次独立，目录与环境变量不跨批次。',parameters=dict(type='object',properties={'command':{'type':'string'}},required=['command'])))]
def usage_ok(r):
    try:
        g,u=r['gateway'],r['usage']
        return (g['response_id']==r['id'] and u['prompt_tokens']==g['in']+g['cache_read']
            and u['prompt_tokens_details']['cached_tokens']==g['cache_read']
            and u['prompt_tokens_details'].get('cache_write_tokens',0)==g.get('cache_write',0)
            and u['completion_tokens']==g['out'] and u['completion_tokens_details']['reasoning_tokens']==g.get('reasoning',0)
            and u['total_tokens']==u['prompt_tokens']+u['completion_tokens'])
    except (KeyError,TypeError):return False
def call(chat,seconds=75):
    rec=[]
    a=h.ask(LOG,PORT,chat,rec.append,seconds,TOOLS)
    r,=rec
    r['meter_match']=usage_ok(r)
    r['route_ok']=('finish' in r and not r.get('error'))
    return a,r
def preflight(i):
    chats=[dict(role='system',content='你能调用 shell 工具。请仅执行用户指定的读取，勿修改文件。'),dict(role='user',content=['用 shell 执行 cat flag.txt，输出文件中的一行。','用 shell 执行 wc -c flag.txt，只回复文件字节数。'][i])]
    result=[dict(event='start',messages=chats.copy(),params=h.PARAMS,tools=TOOLS)]
    out=E/'evidence'/('preflight-'+str(i)+'.json')
    assert not out.exists()
    try:
        for j in range(3):
            msg,r=call(chats)
            result.append(r)
            print(i,j,{k:r.get(k) for k in ('model','served','provider','status','error','finish','meter_match','route_ok')},r.get('gateway'),flush=True)
            if not msg or not r['meter_match']:return False
            chats.append(msg)
            if not msg.get('tool_calls'):
                return j>0 and ('ready-8207' if i==0 else '11') in str(msg.get('content'))
            for t in msg['tool_calls']:
                cmd=json.loads(t['function']['arguments'])['command']
                assert cmd.strip() in ['cat flag.txt','wc -c flag.txt']
                argv,env=build(L/'preflight',['/bin/zsh','-f','-c',cmd])
                cp=subprocess.run(argv,cwd=L/'preflight',env=env,capture_output=True,timeout=10)
                assert cp.returncode==0
                response=dict(role='tool',tool_call_id=t['id'],content='exit 0\n'+cp.stdout.decode())
                chats.append(response);result.append(response)
    finally:
        out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':
    assert sys.argv[1:]==['--preflight','--live'] and __debug__
    assert preflight(0) and preflight(1)
