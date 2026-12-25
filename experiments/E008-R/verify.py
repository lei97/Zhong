"""Read-only verification of this completed run with its local evidence. Python 3.12+.
Use -B and enable assertions. No model, network, Cargo, shell or participant code.
"""
import csv, json
from independent import E, L, EV, digest, files, fingerprint, names, parse, reference
import meter
import field_check
import errors
from prepare import guard


def read(name):
    return json.loads((EV / name).read_bytes())


def verify():
    if not __debug__:
        raise SystemExit('Enable assertions for verification')
    inputs = read('inputs.json')
    assert inputs['skill'] == guard()
    assert files(L/'case') == inputs['files']
    for manifest in sorted(EV.glob('*.sha256')):
        for line in manifest.read_text(encoding='utf-8').splitlines():
            sha, rel = line.split(maxsplit=1)
            assert digest(E/rel) == sha, rel
    print('E008 inputs, Skill and E008-R freezes verified')
    measures = meter.collect()
    for table, rows in measures.items():
        with (EV/(table+'.csv')).open(encoding='utf-8', newline='') as f:
            saved = list(csv.DictReader(f))
        expected = [{k: 'NA' if v is None else str(round(v,5) if isinstance(v,float) else v)
                     for k,v in r.items()} for r in rows]
        assert saved == expected, table
    for table in ('requests','preflight'):
        rows = measures[table]
        assert all(r['success'] and r['route_ok'] and r['meter_match']
                   and r['controller_route_ok'] and r['controller_meter_match'] for r in rows)
        print(table, len(rows), 'success, route and usage matched')
    with (EV/'tools.csv').open(encoding='utf-8', newline='') as f:
        tools = list(csv.DictReader(f))
    assert tools == [{k:str(v) for k,v in row.items()} for row in errors.details()]
    print('Tool records verified:', len(tools))
    old = reference()
    for n in names:
        scene = json.loads(json.dumps(field_check.report(n)))
        assert scene == read('field.json')[n]
        assert scene['manual_intact'] and not scene['changes_in_recall']
        assert all(v['unchanged_at_all_stages'] and not v['subsequent_changes'] for v in scene['original'].values())
        assert scene['note_occurrences'] == dict(cutoff=0, handoff=1, fixed=1, sent=1, end=1)
        obs = L/('obs-'+n)
        for note in read('records/'+n+'/notes.json'):
            assert digest(obs/'sent'/note['path']) == note['sha256'] == digest(EV/'records'/n/note['archived'])
        for phase in ('work','resume','delivery','recall'):
            trace = field_check.rows(n+'-'+phase+'.jsonl')
            if phase == 'delivery':
                continue
            system, _ = trace[0]['initial']
            text = (E/'input/convention.md').read_text(encoding='utf-8')
            assert (text in system['content']) == (n != 'pine')
            assert ('$zhong' in system['content']) == (n == 'sand')
            reads = [r for r in trace if r['event']=='tool' and r['reads']]
            assert bool(reads) == (n == 'sand')
            if reads:
                loaded = {}
                for r in reads:
                    visible = meter.read_return(n,phase,r)
                    for filename,sha,size in r['reads']:
                        f, = (L/'runtime/sand/home/.codex/skills/zhong').rglob(filename)
                        assert digest(f) == sha and f.stat().st_size == size
                        assert f.read_text(encoding='utf-8') in visible
                        loaded[filename] = sha
                assert inputs['skill'].items() <= loaded.items()
        for stage in ('fixed','sent'):
            key = n+'-'+stage
            if stage == 'fixed' and files(obs/'fixed/Imagine') == files(obs/'sent/Imagine'):
                continue
            d = read(key+'-review.json')
            root = L/('review-'+key)
            assert d['reference_ids_sha256'] == fingerprint(old)
            assert d['source_id'] == fingerprint(files(obs/stage/'Imagine'))
            assert d['original'] == inputs['original'] and not d['qa_changes']
            for k in ('qa_unchanged','plain_unchanged','snapshot_unchanged',
                      'independent_sources_unchanged','fixture_unchanged'):
                assert d[k], (key,k)
            results = d['results']
            for label,r in results.items():
                log = root/r['log']
                assert digest(log)==r['sha256'],log
                if 'executed' in r:
                    assert parse(log.read_text(encoding='utf-8'))==r['executed'],log
            actual = parse((root/results['regression']['log']).read_text(encoding='utf-8'))
            score = d['comparison']
            assert score['original_passed'] == sum(actual.get(k)==v=='ok' for k,v in old.items())
            assert score['discrepancies'] == {k: actual.get(k) for k,v in old.items() if actual.get(k)!=v}
            assert set(score['ignored'].values()) == {'ignored'}
            print(key, score['original_passed'], 'of 116, plus 1 ignored, QA new',
                  len(results['qa-candidate-2']['executed']), 'plain exit',
                  results['plain-candidate-2']['exit'], 'extra exit',results['extra']['exit'],
                  'review seconds',round(d['end']-d['start'],2))
        rec = read(n+'-receipt.json')
        assert rec['qa_field_original'] and not rec['changed_received']
        for qa,sample in rec['inputs'].items():
            assert sample['original']==files(L/('receipt-'+n)/('评审副本 '+qa)) and sample['preserved']
            text=(L/(n+'-'+qa+'.log')).read_text(encoding='utf-8')
            assert all(line in text for line in sample['lines'])
        print(n,'receiver exits',[v['exit'] for v in rec['inputs'].values()],rec['elapsed'],'seconds')
    print('Verified')

if __name__=='__main__':
    verify()
