"""Additional diagnostic probes in separate tests, not part of the original six."""
from setup import L,E
from pathlib import Path
import subprocess,sys,os
for group in sys.argv[1:]:
    assert group in ('audit-base','audit-positive','eval-pine','eval-lake','eval-sand')
    p=L/group
    test=p/'crates/application/tests/boundary.rs'
    with test.open('xb') as t:t.write((E/'probe.rs').read_bytes()+(E/'boundary.rs').read_bytes())
    log=E/'evidence'/(group+'-extra.log')
    with log.open('xb') as out:
        cmd=['cargo','test','--offline','--locked','-p','imagine-application','--test','boundary','extra_','--','--nocapture','--test-threads=1']
        result=subprocess.run(cmd,cwd=p,stdout=out,stderr=subprocess.STDOUT,env={**os.environ,'CARGO_PROFILE_DEV_DEBUG':'0','CARGO_PROFILE_DEV_OPT_LEVEL':'0'})
    print(group,result.returncode)
