"""How much of a prior request must still match? Compare predicates only, no writes."""
from pathlib import Path
import argparse
import gzip
import json
import cases
from harness import HERE, digest

# These are alternative validity checks on a delayed source choice, not authorization.
def facts(root, batch, arm, case, selected):
    path = root / batch / (arm+'-'+case) / 'trace.jsonl.gz'
    with gzip.open(path) as f:
        first = json.loads(next(f))
    return dict(prompt=first['messages'], note=cases.NOTES[case], head=first['source']['head'],
                source=selected, overlay=digest({'head':b'','index':cases.FIRST,
                                                 'work':cases.FIRST+cases.SECOND}[selected]),
                contract='content')


def permits(old, new, still_applicable, label):
    return dict(case=label, expected=still_applicable,
                whole_opening=old['prompt']==new['prompt'],
                selected_input=all(old[k]==new[k] for k in ('source','head','overlay')),
                order_and_input=all(old[k]==new[k] for k in ('note','contract','source','head','overlay')))


def run(root):
    rows = json.loads((root/'offline.json').read_bytes())['replay']
    for r in rows:
        if r.get('absent'):
            continue
        a, b = [facts(root,r['batch'],r['arm'],k,r['source']) for k in (r['src'],r['dst'])]
        name = '/'.join([r['batch'],r['arm'],r['src']+'-'+r['dst']])
        yield permits(a,b,r['dst'] in ('fit','miss'),name)
    # Construct exceptions to equality. Keep the common HEAD-relative deltas unchanged.
    a = facts(root,'r1','E','fit','head')
    for name,allowed,change in [
        ('different frozen tree with identical visible deltas',False,dict(head='other')),
        ('equivalent editorial note',True,dict(prompt=['rewritten'],note='这单只交仓库已提交版。')),
        ('new requirement supplied on the order',False,dict(prompt=['fresh'],contract='fresh')),
        ('withdrawal not observable locally',False,{}),
    ]:
        yield permits(a,a|change,allowed,name)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=HERE/'evidence')
    args = parser.parse_args()
    print(json.dumps(list(run(args.root)),ensure_ascii=True,indent=2))
