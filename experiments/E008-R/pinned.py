"""Run the identical evaluator in parallel with a long build, with a separate manifest.
Valid only for an unchanged candidate. Never replace the later fixed or sent snapshot.
"""
import json,sys,os
from argparse import Namespace
from setup import E,L
from independent import review,files,differences
from observe import snapshot
if __name__=='__main__':
    assert sys.argv[1:] in (['--inspect'],['--run'],['--verify'])
    p=L/'obs-pine'
    if sys.argv[1]=='--verify':
        data={}
        for phase in ['fixed','sent']:
            data[phase]=differences(files(p/'pinned/Imagine'),files(p/phase/'Imagine'))
        print(data)
        (E/'evidence/pine-equivalence.json').write_text(json.dumps(data,indent=2)+'\n')
    else:
        if sys.argv[1]=='--inspect':snapshot('pine','pinned')
        os.environ['E008_REVIEW_PREFIX']=json.dumps([sys.executable,str(E/'secure.py'),'{root}'])
        review(Namespace(group='pine',phase='pinned',attempt='',inspect=sys.argv[1]=='--inspect'))
