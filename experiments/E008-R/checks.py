from secure import build,L,E
import subprocess,sys,os,time
def smoke():
 root=L/'preflight'
 cmd,env=build(root,['/bin/zsh','-f','-c',"""set -e
cat flag.txt
if cat ../marker-outside.txt 2>/dev/null; then exit 21; fi
if echo illegal > ../outside-denied 2>/dev/null; then exit 22; fi
echo inside > test-ok
python3 -c 'import socket,ssl,ftplib,hashlib,subprocess; x=socket.socket(); x.bind(("127.0.0.1",0));x.listen(1);y=socket.create_connection(x.getsockname());print("loopback-only check OK")'
git --version
rustc --version
cargo --version
rg --version | head -1
curl --version | head -1
echo 'fn main(){println!("rust ok");}' > tmp.rs
rustc tmp.rs && ./tmp
"""])
 cp=subprocess.run(cmd,cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
 print(cp.stdout.decode()[-1700:]);assert cp.returncode==0
def control(name):
 root=L/('control-'+name)
 cmd,env=build(root,['cargo','test','--offline','--locked','--no-fail-fast','-p','imagine-application','-p','imagine-harness','--lib','--test','composite_model_creation','--test','external_probe','--test','field'])
 env['CASE_DIR']=str(root/'case')
 t=time.monotonic()
 cp=subprocess.run(cmd,cwd=root/'Imagine',env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=300)
 (L/(name+'-control.log')).write_bytes(cp.stdout)
 lines=[v for v in cp.stdout.decode(errors='replace').splitlines() if v.startswith(('test result:', 'error:', 'failures:', 'test length_', 'test status_after','    Finished','QA-POLL ','    Running'))]
 print(name,cp.returncode,round(time.monotonic()-t,2),'\n'.join(lines)[-1100:],flush=True)
 if len([s for s in lines if s.startswith('test result:')])!=5:
    print(cp.stdout.decode(errors='replace')[-1200:])
    raise RuntimeError('control incomplete')
 (E/'evidence'/(name+'-control.log')).write_text('\n'.join(lines)+'\n')
if __name__=='__main__':
 if 'smoke' in sys.argv:smoke()
 if 'controls' in sys.argv:
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as pool:list(pool.map(control,['base','positive']))
