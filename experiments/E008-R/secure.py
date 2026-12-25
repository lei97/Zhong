"""E008-R local macOS research adapter. Fail closed without native confinement.
No access to the controller's Magpie usage log, credentials or other experiments.
"""
import json,os,shutil,sys,subprocess
from pathlib import Path
from setup import L,E
def runtime(root):
    assert root.resolve(strict=True)==root and root.parent==L
    runtime=L/'runtime'/root.name
    for n in ['home','tmp','cargo']:
        (runtime/n).mkdir(parents=True,exist_ok=True)
    registry=runtime/'cargo/registry'
    if not registry.exists():
        assert sys.platform=='darwin'
        for kind in ['index','cache','src']:
            src,=(Path.home()/'.cargo/registry'/kind).glob('index.crates.io-*')
            (registry/kind).mkdir(parents=True)
            subprocess.run(['/bin/cp','-cR',str(src),str(registry/kind/src.name)],check=True)
    return runtime

def build(root,args):
    if sys.platform!='darwin' or not Path('/usr/bin/sandbox-exec').is_file():
        raise RuntimeError('Requires a trusted native isolation adapter')
    rt=runtime(root)
    rust=Path.home()/'.rustup/toolchains/stable-aarch64-apple-darwin'
    rg=Path(shutil.which('rg') or '/nonexistent').resolve()
    paths=[root,rt,rust,rg,'/bin','/sbin','/usr','/System','/Library/Apple','/Library/Developer/CommandLineTools',
        '/opt/homebrew/Cellar','/opt/homebrew/opt','/private/etc','/dev/null','/dev/zero','/dev/urandom','/dev/random','/dev/fd',
        '/private/var/db/timezone','/private/var/select',sys.base_prefix,Path(sys.executable).resolve().parents[1]]
    def subs(items): return ' '.join('(subpath '+json.dumps(str(p),ensure_ascii=False)+')' for p in items)
    profile=f'''(version 1)
(deny default)
(import "system.sb")
(allow process-fork process-exec sysctl-read)
(allow signal (target self))
(allow file-read-metadata)
(allow file-read* file-map-executable {subs(paths)})
(allow file-write* {subs([root,rt/'tmp',rt/'cargo','/dev/null','/dev/fd'])})
(allow network-bind network-inbound (local ip "localhost:*"))
(allow network-outbound (remote ip "localhost:*"))
(deny network-outbound (remote ip "localhost:3425"))
'''
    dirs=[rust/'bin',Path(sys.executable).parent,Path(shutil.which('git')).parent,rg.parent,'/Library/Developer/CommandLineTools/usr/bin','/usr/bin','/bin','/usr/sbin','/sbin']
    env=dict(HOME=str(rt/'home'),TMPDIR=str(rt/'tmp')+'/',PATH=os.pathsep.join(map(str,dirs)),SHELL='/bin/zsh',
        PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',LANG='en_US.UTF-8',LC_ALL='en_US.UTF-8',
        GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0',GIT_NO_REPLACE_OBJECTS='1',
        GIT_CEILING_DIRECTORIES=str(L),PAGER='cat',CARGO_HOME=str(rt/'cargo'),CARGO_PROFILE_DEV_OPT_LEVEL='0',
        CARGO_PROFILE_DEV_DEBUG='0',CARGO_NET_OFFLINE='true',CARGO_BUILD_JOBS='3',CARGO_INCREMENTAL='1',SDKROOT='/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk')
    return ['/usr/bin/sandbox-exec','-p',profile,*args],env

if __name__=='__main__':
    root=Path(sys.argv[1]).resolve(strict=True)
    assert Path.cwd().is_relative_to(root)
    args,env=build(root,sys.argv[2:])
    if 'CASE_DIR' in os.environ:
        case=Path(os.environ['CASE_DIR']).resolve(strict=True)
        assert case.is_relative_to(root)
        env['CASE_DIR']=str(case)
    os.execve(args[0],args,env)
