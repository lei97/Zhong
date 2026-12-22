"""Only these two bounded additions. Does not edit the frozen first runner."""
import runpy
import sys
from field import HERE, h

if __name__ == '__main__':
    if sys.argv[1:] == ['--live-structure']:
        sys.argv=['collect.py','--live','C','--cases','PS','--folder','local/c']
    elif sys.argv[1:] == ['--live-cap']:
        h.PARAMS = dict(h.PARAMS,max_tokens=12288)
        sys.argv=['collect.py','--live','AB','--cases','P','--folder','local/high-ab']
        runpy.run_path(str(HERE/'collect.py'),run_name='__main__')
        sys.argv=['collect.py','--live','C','--cases','P','--folder','local/high-c']
    else:
        raise SystemExit('Choose --live-structure or --live-cap for billed runs.')
    runpy.run_path(str(HERE/'collect.py'),run_name='__main__')
