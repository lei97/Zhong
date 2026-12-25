"""Verify the Git-only E008 and E008-R archives with Python 3.11+.

Run python -B experiments/E008-R/verify_archive.py from a checkout.
No local workspaces, network, model, build tools, or participant code are used.
For the original machine's additional checks, see verify.py.
"""
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path

import meter


FLASH = Path(__file__).resolve().parent
ASTRA = FLASH.parent / 'E008'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def manifest(path, root):
    rows = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        expected, name = line.split(maxsplit=1)
        if name in rows or digest(root / name) != expected:
            raise ValueError(f'{path.name}: invalid entry {name}')
        rows[name] = expected
    return rows


def read(path):
    return json.loads(path.read_bytes())


def check_delivery(ev, name, sent):
    receipt = read(ev / f'{name}-receipt.json')
    for key, expected in sent.items():
        if not key.startswith('工程现场/') or not key.endswith(('.rs', '.py', '.patch')):
            continue
        if digest(ev / 'delivered' / name / key) != expected:
            raise ValueError(key)
        if key.endswith(('.patch', '.py')):
            field = 'patch' if key.endswith('.patch') else 'replay'
            if expected != receipt[field]:
                raise ValueError(f'{name}: mismatch for {field}')


def check_review(ev, name, sent):
    def source(snapshot):
        return {k: v for k, v in snapshot.items() if k.startswith('Imagine/')}

    records = ev / 'records' / name
    for note in read(records / 'notes.json'):
        if not (digest(records / note['archived']) == note['sha256'] == sent[note['path']]):
            raise ValueError(f'{name}: archived note differs from sent snapshot')
    for stage in ('fixed', 'sent'):
        label = f'{name}-{stage}'
        path = ev / f'{label}-review.json'
        snapshot = read(ev / f'{label}.json')['files']
        if stage == 'fixed' and not path.exists():
            if source(snapshot) != source(sent):
                raise ValueError(f'{label}: missing distinct review')
            continue
        review = read(path)
        if source(snapshot) != {'Imagine/' + k: v for k, v in review['source'].items()}:
            raise ValueError(f'{label}: source mismatch')
        for item in review['results'].values():
            if digest(ev / 'review' / label / item['log']) != item['sha256']:
                raise ValueError(f"{label}: {item['log']}")
    for sample, record in read(ev / f'{name}-receipt.json')['inputs'].items():
        log = ev / 'review' / f'{name}-receipt' / f'{sample}.log'
        lines = log.read_text(encoding='utf-8').splitlines()
        if not all(line in lines for line in record['lines']):
            raise ValueError(f'{name}: receipt mismatch for {sample}')


def check_snapshots():
    for study in (ASTRA, FLASH):
        ev = study / 'evidence'
        index = manifest(ev / 'final.sha256', study)
        for path in ev.glob('*.sha256'):
            if path.name != 'final.sha256':
                manifest(path, study if study == FLASH else study.parents[1])
        if 'README.md' not in index or 'design.md' not in index:
            raise ValueError(f'{study.name}: missing report or design')
        print(study.name, len(index), 'archive entries verified')
        for name in meter.GROUPS.values():
            sent = read(ev / f'{name}-sent.json')['files']
            if sent != read(ev / f'{name}-end.json')['files']:
                raise ValueError(f'{name}: recall changed the worktree')
            if study == ASTRA:
                check_delivery(ev, name, sent)
            else:
                check_review(ev, name, sent)


def check_astra():
    ev = ASTRA / 'evidence'
    counts = Counter()
    for group, room in meter.GROUPS.items():
        with (ev / f'{room}.jsonl').open(encoding='utf-8') as f:
            counts.update((group, json.loads(line)['phase']) for line in f)
    with (ev / 'phases.csv').open(encoding='utf-8', newline='') as f:
        saved = {(r['group'], r['phase']): int(r['batches']) for r in csv.DictReader(f)}
    if counts != saved or counts.total() != 126:
        raise ValueError('Astra terminal counts differ')
    print('E008:', counts.total(), 'terminal batches matched')


def check_requests():
    ev = FLASH / 'evidence'
    ids, rows = set(), []
    tools = 0
    for group, room in meter.GROUPS.items():
        for phase in meter.STAGES:
            path = ev / f'{room}-{phase}.jsonl'
            events = [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()]
            apis = [e for e in events if e['event'] == 'api']
            meter.verify_first(events[0], apis)
            batch_count = sum(e['event'] == 'tool' for e in events)
            end = events[-1]
            if end['event'] != 'end' or (len(apis), batch_count) != (end['requests'], end['tools']):
                raise ValueError(f'{path.name}: incomplete phase')
            tools += batch_count
            for i, api in enumerate(apis, 1):
                row = meter.api_row(group, phase, i, api, ids)
                if not all(row[key] for key in ('success', 'route_ok', 'meter_match')):
                    raise ValueError(f'{path.name}: request {i}')
                rows.append({k: 'NA' if v is None else str(round(v, 5) if isinstance(v, float) else v)
                             for k, v in row.items()})
    with (ev / 'requests.csv').open(encoding='utf-8', newline='') as f:
        if rows != list(csv.DictReader(f)) or (len(rows), tools) != (213, 259):
            raise ValueError('Flash request table or event counts differ')
    print('E008-R:', len(rows), 'request records matched,', tools, 'tool records counted')


if __name__ == '__main__':
    check_snapshots()
    check_astra()
    check_requests()
