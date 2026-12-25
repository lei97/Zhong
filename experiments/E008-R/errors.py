"""Classify visible shell symptoms. Do not equate a nonzero status or a source-code match with wasted work."""
from pathlib import Path
import json,re,csv,sys
from setup import E,L
from rooms import names
EV=E/'evidence'
# Manual review of command-level mistakes in this run, including partially useful batches.
# Excludes failures injected by the fixture, sandbox denials, and compiler feedback.
MISTAKES = {
    'A': {'resume2':'zsh equals', 'resume34':'readonly status', 'resume42':'missing CASE_DIR',
          'delivery3':'unmatched glob', 'recall2':'zsh equals', 'recall3':'zsh equals'},
    'B': {'resume3':'zsh equals', 'resume22':'unbalanced parenthesis',
          'delivery2':'replacement assertion', 'delivery10':'missing CASE_DIR', 'recall3':'zsh equals'},
    'C': {'work18':'incorrect CASE_DIR', 'resume3':'zsh equals', 'resume6':'relative directory',
          'resume49':'missing CASE_DIR', 'resume52':'duplicate --tests'},
}
def details():
    for group,n in zip('ABC',names):
        past={}
        for phase in ['work','resume','delivery','recall']:
            log=EV/f'{n}-{phase}.jsonl'
            if not log.exists():continue
            for s in log.read_text().splitlines():
                r=json.loads(s)
                if r['event']!='tool':continue
                k=r['index']
                cmd=r['command'].strip()
                src=L/f'obs-{n}/{phase}-{k:03d}.txt'
                data=src.read_text()
                markers={}
                for flag,regex in [('zsh',r'^zsh:\d+:'),('permission',r'(?i)(?:^.*: (?:operation not permitted|permission denied))'),
                    ('file',r'(?i)No such file or directory'),('compile',r'^error\[E\d+\]'),('assertion',r'^(?:AssertionError|Traceback \(most recent call last\))'),
                    ('failed_test',r'^test result: FAILED'),('panic',r"^thread .* panicked at "),('none_ran',r'^running 0 tests$'),
                    ('invalid_sha',r'^together\.imagine: FAILED'),('http',r'^curl: \('),('cargo_error',r'^error: (?!test failed)')]:
                    found=re.search(regex,data,re.M)
                    if found:markers[flag]=1
                dur=r['seconds']
                row=dict(group=group,phase=phase,batch=k,model_request=r['api'],exit=r['exit'],seconds=dur,markers=' '.join(markers),
                    receipt_lost=int(bool(r.get('output_lost'))),measured_s='NA' if r.get('output_lost') else dur,
                    operation_error=MISTAKES[group].get(phase+str(k),''),
                    exact_repeat_of=past.get(cmd,''),bytes=r['size'],clipped=int(r['clipped']),files_written=len(r['changed']))
                past[cmd]=phase+str(k)
                yield row
if __name__=='__main__':
    data=list(details())
    for r in data:
        if r['exit'] or r['markers'] or r['exact_repeat_of']:
            print(r['group'],r['phase'],r['batch'],r['exit'],r['seconds'],r['markers'],r['exact_repeat_of'])
    if '--write' in sys.argv:
        with (EV/'tools.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n')
            w.writeheader();w.writerows(data)
