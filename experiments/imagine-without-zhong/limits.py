"""Counterexamples to universalizing inspect or making the first missing image abort the run."""
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from field import P, S, G, HERE, h, BIN_SHA

def scopes(tmp):
    cli,probe=S/'bin/control/imagine',S/'bin/control/probe'
    if sys.platform=='darwin':
        assert h.digest(cli.read_bytes())==BIN_SHA
        assert h.digest(probe.read_bytes())=='9c529898d6fba7117d7719e48c38cf3e06ef63b04289fd546735c5f17f06b84d'
    else:
        cli,probe=map(Path,(os.environ['IMAGINE_CLI'],os.environ['IMAGINE_PROBE']))
    folder=tmp/'fixtures'
    shutil.copytree(S/'fixtures',folder)
    cases={'empty':P/'live/蝴蝶.imagine','pending':P/'replay/老虎-待采纳.imagine',
           'second-live':P.parent/'2026-12-06-svg-live-butterfly/live/candidate.imagine',
           'owned':S/'fixtures/owned.imagine','kept':P/'replay/老虎.imagine'}
    data={}
    for name,f in cases.items():
        tree=name in ('owned','kept')
        target=folder/('owned.imagine' if tree else 'copy.imagine')
        target.write_bytes(f.read_bytes())
        with closing(sqlite3.connect(target)) as db:
            state={t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('objects','groups','exploration')}
        r=subprocess.run([cli,'inspect',target],cwd=tmp,capture_output=True,timeout=15)
        x=dict(state=state,code=r.returncode,output=(r.stdout+r.stderr).decode().strip(),
               sha256=h.digest(target.read_bytes()))
        if tree:
            contract=subprocess.run([probe,'contract',folder],cwd=tmp,capture_output=True,timeout=15,check=True)
            x.update(open_probe=contract.returncode,session=next(l for l in contract.stdout.decode().splitlines()
                if l.startswith('owned.imagine:')))
        assert target.read_bytes()==f.read_bytes()
        data[name]=x
    return data


def complete(expected,observed):
    # Bind artifact names to the current attempt. Count one valid capture per required step.
    return set(expected).issubset(observed)


def cutoff():
    results=json.loads((HERE/'evidence/replay.json').read_bytes())['garden']
    old=(G/'native-check/driver-used-for-native-run-03.rs').read_text(encoding='utf-8')
    after=(G/'native-check/driver.rs').read_text(encoding='utf-8')
    assert after.replace('                panic!("screenshot remained uniform after three attempts; event results are separate from visual confirmation");\n','')==old
    outputs={}
    for n,record in results.items():
        lines=(G/f'native-run-0{n}.log').read_text(encoding='utf-8').splitlines()
        got={s.split('/')[-1] for s in lines if s.startswith('PASS captured ')}
        assert all(not record['files'][x]['transparent'] and not record['files'][x]['uniform'] for x in got)
        # Only run 03 has a verified driver. The four 02 targets are reconstructed from the capture trace.
        need=(set(re.findall(r'Action::Capture\("([^"]+)"\)',old)) if n=='3' else
              {re.sub(r'-uniform-\d+\.png$','.png',x) for x in record['files']})
        outputs[n]=dict(required=sorted(need),current=sorted(got),at_first_exhaustion=record['passes_before_stop'],
                        at_end=record['PASS'],frames_complete=complete(need,got),
                        index=f"{record['PASS']}\t{record['renderer'][0]}\n")
        if n=='3':
            outputs['synthetic_stale_files']=dict(file_exists_only=complete(need,need),current_run_capture=complete(need,got))
        else:
            outputs['synthetic_one_missing']=complete(need,sorted(got)[:-1])
    return outputs


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='便携 边界 ') as d:
        print(json.dumps(dict(files=scopes(Path(d)),garden=cutoff()),ensure_ascii=False,indent=2))
