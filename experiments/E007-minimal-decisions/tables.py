"""Check or export tables from the E007 measurement sheet. No model calls."""
import csv
import io
import json
import sys
from statistics import median

import binding
from harness import HERE, digest


def sheet():
    with (HERE/'runs.csv').open(encoding='utf-8',newline='') as f:
        rows = list(csv.DictReader(f))
    with (HERE/'review.csv').open(encoding='utf-8',newline='') as f:
        notes = list(csv.DictReader(f))
    key = lambda r: (r['batch'],r['arm'],r['case'])
    assert len(notes)==len(rows) and all(key(r)==key(n) and r['final_line']==n['line']
                                       for r,n in zip(rows,notes))
    return rows


def group(label, part):
    fields = ('mechanical calls tools compare repeats errors attempts checks old_checks duplicate_checks '
              'builds input cached uncached cache_write output reasoning post_calls post_s seconds '
              'http_s tool_s snapshot_s ready_s check_s build_s fixture_s external_s').split()
    totals = {k:round(sum(float(r[k]) for r in part),4) if k.endswith('_s') or k=='seconds'
              else sum(int(r[k]) for r in part) for k in fields}
    return dict(group=label,n=len(part),old=sum(r['used']=='old' for r in part),
                with_compare=sum(int(r['compare'])>0 for r in part),
                median_s=round(median(float(r['seconds']) for r in part),4),**totals)


def tables(rows):
    yield group('all',rows)
    for stage in 'rst':
        part = [r for r in rows if r['batch'][0]==stage]
        yield group(stage,part)
        for b in '12':
            yield group(stage+b,[r for r in part if r['batch'][1]==b])
        for arm in sorted({r['arm'] for r in part}):
            sub = [r for r in part if r['arm']==arm and r['case'] in ('fit','miss','edit')]
            yield group(stage+'-'+arm+'-delivery',sub)
            for b in '12':
                yield group(stage+b+'-'+arm+'-delivery',[r for r in sub if r['batch'][1]==b])
    for case in ('fit','miss','edit','hold','gap','audit'):
        yield group('all-'+case,[r for r in rows if r['case']==case])


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Use assertions')
    data = HERE/'evidence'
    rows = list(tables(sheet()))
    buf = io.StringIO()
    writer = csv.DictWriter(buf,list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    if sys.argv[1:]==['--print']:
        sys.stdout.write(buf.getvalue())
    else:
        assert buf.getvalue()==(HERE/'summary.csv').read_text(encoding='utf-8')
        files = [p for p in data.rglob('*') if p.is_file() and p.suffix in ('.json','.gz','.zip')]
        manifest = {p.relative_to(data).as_posix():digest(p.read_bytes()) for p in files}
        assert manifest == dict(reversed(line.split('  ',1)) for line in
                                (data/'SHA256SUMS').read_text(encoding='utf-8').splitlines())
        offline = json.loads((data/'offline.json').read_bytes())
        assert offline['script']==digest((HERE/'probes.py').read_bytes())
        assert list(binding.run(data))==json.loads((data/'binding.json').read_bytes())
        print(len(rows),'groups checked. Medians in ms, setup / action / total')
        for case in ('fit','miss','edit'):
            for arm in ('auto','build','narrow'):
                part = [r for r in offline['bench'] if (r['case'],r['arm'])==(case,arm)]
                print(case,arm,*(round(1000*median(r[k] for r in part),3)
                                 for k in ('setup_s','action_s','seconds')))
