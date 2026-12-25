"""Stage local E008 copies from the pinned local project and the historical synthetic scene."""
from pathlib import Path
import hashlib, json, shutil, subprocess, sys, tarfile, tempfile
from io import BytesIO

E = Path(__file__).resolve().parent
L = E/'local'
B = '1c59f6147b5aeb22c4ba820aeff04c13107243fa'
F = '3dbb37ab27265c140ccbd039de1917a8f216a20d'
def export(source, revision, dest):
    files = ['AGENTS.md','.gitignore','rust-toolchain.toml','Cargo.lock','Cargo.toml','crates','docs/fixtures','scripts','README.md','README.zh-CN.md']
    data = subprocess.check_output(['git','-C',str(source),'archive',revision,'--',*files])
    dest.mkdir(parents=True,exist_ok=False)
    with tarfile.open(fileobj=BytesIO(data)) as t:
        t.extractall(dest,filter='data')

def bridge(root,name):
    for target,line in [('model/providers.rs','pub fn '+name+'(bytes: &[u8]) -> Result<String, ModelError> { decode_chat(bytes) }'),
                        ('model.rs','pub use providers::'+name+';'),('lib.rs','pub use model::'+name+';')]:
        with (root/'crates/harness/src'/target).open('a',encoding='utf-8') as out:
            out.write('\n// Local offline QA bridge\n'+line+'\n')

def stage(source):
    L.mkdir(exist_ok=True)
    original = source/'.imagine-experiments/tide-wheel'
    scene = original/'2026-12-13-e01c/lift/playable/together.imagine'
    baseline = (original/'2026-12-13-e02/baseline.json').read_bytes()
    req = json.loads(baseline)
    assert len(baseline)==44657 and req['max_tokens']==4096 and req['model']=='deepseek-flash'
    meta = {k:req[k] for k in ('model','max_tokens','stream','response_format','thinking')}
    meta['bytes'] = len(baseline)
    meta['request_sha256'] = hashlib.sha256(baseline).hexdigest()
    d = L/'case'
    d.mkdir()
    shutil.copyfile(scene,d/'together.imagine')
    (d/'request-meta.json').write_text(json.dumps(meta,indent=2)+'\n', encoding='utf-8')
    (d/'incident.log').write_text('QA-01 | 汐轮 合潮 | 在左侧添加另外一组\n历史诊断摘录（据记录重排，非服务器响应原文）\nHTTP 200\nfinish_reason=length\npublication skipped\n界面 MODEL_RESPONSE_INVALID\n',encoding='utf-8')
    (d/'reply.json').write_text(json.dumps({'choices':[{'finish_reason':'length','message':{'role':'assistant','content':'{"outcome":"pl'}}]})+'\n',encoding='utf-8')
    sums=''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+f.name+'\n' for f in sorted(d.iterdir()))
    (d/'SHA256SUMS').write_bytes(sums.encode())
    for file in d.iterdir():
        if file.suffix!='.imagine':shutil.copyfile(file,E/'input'/file.name)
    for key in ['pine','lake','sand','check']:
        shutil.copytree(d,L/'served'/key)
    for name, rev in [('base',B),('positive',F)]:
        root = L/name
        export(source,rev,root)
        bridge(root,'qa_chat')
        shutil.copyfile(E/'field.rs',root/'crates/application/tests/field.rs')
    (L/'base'/'crates/application/tests/field.rs').stat()

def oracle(root):
    bridge(root,'e008_decode_chat')
    shutil.copyfile(E/'probe.rs',root/'crates/application/tests/external_probe.rs')

if __name__=='__main__':
    stage(Path(sys.argv[1]).resolve())
    for src in ('base','positive'):
        p=L/('audit-'+src)
        shutil.copytree(L/src,p)
        oracle(p)
