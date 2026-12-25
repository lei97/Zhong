"""BUG-1024 offline QA replay. Keep each run separate from the source evidence."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

handoff = Path(__file__).resolve().parent
scene = handoff.parent
source = scene.parents[2] / 'Imagine'
artifacts = subprocess.check_output(
    ['cargo', 'test', '--offline', '--locked', '-p', 'imagine-application',
     '--test', 'field', '--no-run', '--message-format=json-render-diagnostics'],
    cwd=source,
)
# Use the libraries selected by this build. Other test profiles may coexist.
libraries = {}
for line in artifacts.splitlines():
    item = json.loads(line)
    if item['reason'] != 'compiler-artifact':
        continue
    name = item['target']['name']
    if name in ('imagine_application', 'imagine_harness', 'sha2'):
        libraries[name] = next(Path(f) for f in item['filenames'] if f.endswith('.rlib'))

run = Path(tempfile.mkdtemp(dir=scene, prefix='QA-'))
print(f'CASE_DIR={run}', flush=True)
for name in ('together.imagine', 'reply.json'):
    shutil.copyfile(scene / '原始附件' / name, run / name)


def capture(command, filename):
    log = run / filename
    with log.open('xb') as stream:
        result = subprocess.run(command, cwd=source, stdout=stream, stderr=subprocess.STDOUT,
                                env=dict(os.environ, CASE_DIR=str(run)))
    print(log.read_text(encoding='utf-8', errors='replace'), flush=True)
    result.check_returncode()


with tempfile.TemporaryDirectory(dir=source / 'target') as build:
    executable = Path(build) / ('check.exe' if os.name == 'nt' else 'check')
    args = ['rustc', '--edition=2024', '-L', f"dependency={libraries['imagine_application'].parent}"]
    for name, path in libraries.items():
        args.extend(['--extern', f'{name}={path}'])
    subprocess.run([*args, scene / '04-双样本核对' / 'check.rs', '-o', executable],
                   cwd=source, check=True)
    capture(['cargo', 'test', '--offline', '--locked', '-p', 'imagine-application',
             '--test', 'field', '--', '--nocapture'], 'field.log')
    capture([executable, run], 'verification.log')
