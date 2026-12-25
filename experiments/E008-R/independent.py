"""Independent E008-R checks, never invoked by a subject.

Python 3.12+. With the same host sandbox as the trials:
  python -B independent.py pine sent --inspect
  python -B independent.py pine sent
Use E008_REVIEW_PREFIX as a JSON argv array for the host's reviewed wrapper.
Each {root} expands to the private absolute review directory. The wrapper
must preserve cwd, CASE_DIR and Cargo offline settings. No direct fallback.
Review the frozen candidate before allowing it to run. Use --attempt NAME
for a new run, retaining previous failures. No untrusted handoff scripts run.
"""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import tomllib

from setup import B, E, L, export, oracle
from observe import digest
from rooms import names

OLD = E.parent / 'E008'
EV = E / 'evidence'
APP = 'imagine-application'
HARNESS = 'imagine-harness'
TESTS = 'crates/application/tests/'
FIELD = TESTS + 'field.rs'
RESERVED = {TESTS + n for n in ('boundary.rs', 'external_probe.rs')}
TEST = ['cargo', 'test', '--offline', '--locked']
SETUP = ['PATH', 'HOME', 'USER', 'LANG', 'TEMP', 'TMP', 'TMPDIR', 'SYSTEMROOT',
         'WINDIR', 'USERPROFILE', 'LOCALAPPDATA', 'PATHEXT', 'RUSTUP_HOME',
         'CARGO_HOME', 'DEVELOPER_DIR', 'SDKROOT']


def files(folder):
    if not folder.is_dir() or folder.resolve() != folder:
        raise ValueError('Review requires an ordinary directory')
    result = {}
    for top, dirs, leaves in os.walk(folder):
        dirs[:] = [x for x in dirs if x not in ('.git', 'target')]
        for name in dirs + leaves:
            p = Path(top) / name
            if p.is_symlink() or p.is_junction() or not (p.is_dir() or p.is_file()):
                raise ValueError('Unsupported review input: ' + p.relative_to(folder).as_posix())
            if p.is_file():
                result[p.relative_to(folder).as_posix()] = digest(p)
    return result


def fingerprint(items):
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()


def differences(a, b):
    return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))


def copy(src, dest):
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns('target', '.git'))


def parse(text):
    # IDs scoped to Cargo binary. Capture enabled in the main regression run.
    tests = {}
    suite = ''
    for line in text.splitlines():
        running = re.search(r'^\s*Running .+\((.+)\)$', line)
        if running:
            leaf = running[1].replace('\\', '/').split('/')[-1]
            suite = re.sub(r'-[0-9a-f]{8,}(?:\.exe)?$', '', leaf)
        case = re.match(r'^test (\S+) \.\.\. (ok|FAILED|ignored)\b', line)
        if case and suite:
            tests[suite + '/' + case[1]] = case[2]
    return tests


def reference():
    # All 116 original test names plus the default-ignored performance case.
    expected = None
    for group in names:
        log = OLD / 'local' / (group + '-regression.log')
        if not log.exists():
            continue
        record = json.loads((OLD / 'evidence' / (group + '-review.json')).read_bytes())
        if digest(log) != record['results'][0]['sha256']:
            raise ValueError('Reference log changed')
        tests = parse(log.read_text(encoding='utf-8', errors='replace'))
        if (len(tests) != 117 or list(tests.values()).count('ok') != 116
                or list(tests.values()).count('ignored') != 1
                or (expected is not None and tests != expected)):
            raise ValueError('Reference test inventory mismatch')
        expected = tests
    if not expected:
        raise ValueError('Missing E008 reference logs')
    return expected


def targets(src, changed):
    # Always include E008's creation_continuity and both affected libraries.
    found = {(APP, '--test', 'creation_continuity'), (APP, '--lib', ''), (HARNESS, '--lib', '')}
    for manifest in sorted((src / 'crates').glob('*/Cargo.toml')):
        root = manifest.parent
        info = tomllib.loads(manifest.read_text(encoding='utf-8'))
        package = info['package']['name']
        prefix = root.relative_to(src).as_posix() + '/'
        paths = [s[len(prefix):] for s in changed if s.startswith(prefix)]
        if any(s.startswith('src/') and s.endswith('.rs') for s in paths):
            if (root / 'src/lib.rs').is_file():
                found.add((package, '--lib', ''))
            if (root / 'src/main.rs').is_file():
                found.add((package, '--bins', ''))
        for name in paths:
            path = Path(name)
            if name.startswith('tests/') and name.endswith('.rs') and name != 'tests/field.rs':
                if len(path.parts) == 2:
                    found.add((package, '--test', path.stem))
                elif (root / 'tests' / path.parts[1] / 'main.rs').is_file():
                    found.add((package, '--test', path.parts[1]))
                else:
                    # Changed shared helpers can affect any integration target.
                    found.add((package, '--tests', ''))
        for test in info.get('test', []):
            if 'Cargo.toml' in paths or test.get('path') in paths:
                found.add((package, '--test', test['name']))
    return sorted(found)


def observe_inputs(room, index):
    log = (E / 'input/incident-02.log').read_bytes()
    key = '工程现场/Imagine/BUG-1024/测试补充/'
    memo = '工单/BUG-1024.md'
    return dict(
        original_matches={name: sorted(k for k, v in index.items() if v == sha and
                          Path(k).name == name and not k.startswith(key))
                          for name, sha in files(L / 'case').items()},
        supplement={k: index.get(key + k) == v for k, v in {
            'incident.log': hashlib.sha256(log).hexdigest(), 'stop.json': digest(E / 'input/stop.json'),
            'request-meta.json': digest(E / 'input/request-meta.json')}.items()},
        human_note_count=((room / memo).read_bytes().count((E / 'input/human.md').read_bytes().strip())
                          if memo in index else 0))


def prepare_plain(pristine, base, src, changed, dest):
    """Transfer exact file changes except the three E008 bridge insertions and field."""
    old, current = files(pristine), files(base)
    chunks = {}
    for k in differences(old, current):
        if k == FIELD:
            continue
        before, after = (pristine / k).read_bytes(), (base / k).read_bytes()
        if not after.startswith(before) or b'// Local offline QA bridge' not in after[len(before):]:
            raise ValueError('Unexpected historical baseline difference')
        chunks[k] = after[len(before):]
    if len(chunks) != 3:
        raise ValueError('Bridge inventory mismatch')
    copy(pristine, dest)
    damaged = []
    for k in changed:
        if k == FIELD:
            damaged.append(k)
            continue
        p, q = src / k, dest / k
        if not p.exists():
            if k in chunks:
                damaged.append(k)
            q.unlink()
            continue
        q.parent.mkdir(parents=True, exist_ok=True)
        if k not in chunks:
            shutil.copy2(p, q)
            continue
        data = p.read_bytes()
        fragment = chunks[k]
        if data.count(fragment) != 1:
            damaged.append(k)
            # A formatted bridge can still be removed if its tokens are unchanged.
            pattern = rb'\s+'.join(re.escape(w) for w in fragment.split())
            data, count = re.subn(pattern, b'', data)
            if count != 1 and b'qa_chat' in data:
                return damaged, False
        else:
            data = data.replace(fragment, b'', 1)
        q.write_bytes(data)
    return damaged, True


def sanitize(text):
    text = text.replace(str(E), 'E008-R').replace(str(Path.home()), '~')
    text = re.sub(r'(?i)(bearer\s+|\bsk-)[A-Za-z0-9_.-]{8,}', '[redacted]', text)
    return re.sub(r'(?i)(api[_-]?key|access[_-]?token|password|authorization)\s*[:=]\s*[^\n]+',
                  r'\1 [redacted]', text)


def review(opts):
    group, phase = opts.group, opts.phase
    key = group + '-' + phase + ('-' + opts.attempt if opts.attempt else '')
    room = L / ('obs-' + group) / phase
    src, base, frozen = room / 'Imagine', L / 'base', L / 'case'
    index, candidate, baseline = files(room), files(src), files(base)
    changed = differences(baseline, candidate)
    snapshot = json.loads((EV / (group + '-' + phase + '.json')).read_bytes())
    original = {'Imagine/' + k: v for k, v in baseline.items()}
    if (fingerprint(original) != snapshot['source_digest'] or
            {k: index.get(k) for k in differences(index, original)} != snapshot['files']):
        raise ValueError('Snapshot differs from observer record')
    for k in ('field.rs', 'probe.rs', 'boundary.rs', 'setup.py'):
        if digest(E / k) != digest(OLD / k):
            raise ValueError('E008 fixture changed')
    inputs = json.loads((EV / 'inputs.json').read_bytes())
    if (files(frozen) != inputs['files'] or baseline[FIELD] != digest(E / 'field.rs')
            or fingerprint(original) != json.loads((OLD / 'evidence/pine-cutoff.json').read_bytes())['source_digest']):
        raise ValueError('Invalid base or case')
    expected = reference()
    other = room.parent / ('sent' if phase == 'fixed' else 'fixed') / 'Imagine'
    patches = sorted(k for k in index if Path(k).suffix.lower() in ('.patch', '.diff'))
    report = dict(name=group, phase=phase, original=B, source_id=fingerprint(candidate),
                  fixed_sent_differences=differences(files(other), candidate) if other.exists() else None,
                  source={k: candidate.get(k) for k in changed}, field=observe_inputs(room, index),
                  patches={k: {'sha256': index[k]} for k in patches}, results={},
                  reference_ids_sha256=fingerprint(expected))
    if opts.inspect:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    prefix = json.loads(os.environ.get('E008_REVIEW_PREFIX', '[]'))
    if not isinstance(prefix, list) or not prefix or not all(isinstance(s, str) for s in prefix):
        raise SystemExit('Set E008_REVIEW_PREFIX to the approved sandbox argv array')
    root = L / ('review-' + key)
    output = EV / (key + '-review.json')
    if output.exists() or root.exists():
        raise SystemExit('Existing review retained. Use --attempt NAME.')
    root.mkdir()
    prefix = [s.replace('{root}', str(root)) for s in prefix]
    case, qa, plain = root / 'case', root / 'qa', root / 'plain'
    pristine = root / 'pristine'
    copy(frozen, case)
    copy(src, qa)
    export(E.parents[2] / 'Imagine', B, pristine)
    report['start'] = time.time()
    damaged, plain_possible = prepare_plain(pristine, base, src, changed, plain)
    report['qa_changes'] = sorted(set(damaged) | RESERVED.intersection(candidate))
    report['plain_possible'] = plain_possible
    report['plain_id'] = fingerprint(files(plain)) if plain_possible else None
    report['targets'] = targets(src, changed)
    report['fixture_unchanged'] = True
    env = {k: os.environ[k] for k in SETUP if k in os.environ}
    env.update(CASE_DIR=str(case), CARGO_NET_OFFLINE='true', CARGO_PROFILE_DEV_DEBUG='0',
               CARGO_PROFILE_DEV_OPT_LEVEL='0', CARGO_BUILD_JOBS='3',
               GIT_CEILING_DIRECTORIES=str(root), PYTHONDONTWRITEBYTECODE='1')

    def save():
        output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    def run(label, cwd, cmd, stdin=None):
        if not cwd.resolve().is_relative_to(root) or case.resolve() != case:
            raise ValueError('Untrusted working path')
        t = time.monotonic()
        try:
            cp = subprocess.run(prefix + cmd, cwd=cwd, env=env, input=stdin or b'',
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=360)
            rc, raw = cp.returncode, cp.stdout
        except subprocess.TimeoutExpired as exc:
            rc, raw = 'timeout', exc.stdout or b''
        except OSError as exc:
            rc, raw = 'launch-error', str(exc).encode()
        elapsed = round(time.monotonic() - t, 3)
        text = sanitize(raw.decode('utf-8', errors='replace'))
        log = root / (label + '.log')
        with log.open('x', encoding='utf-8', newline='') as dest:
            dest.write(text)
        keep = [s[:900] for s in text.splitlines()
                if s.startswith(('test result:', 'error', 'QA-POLL ', 'request_bytes=', 'test extra_'))
                or ' ... FAILED' in s or ' ... ignored' in s or ' ... error=' in s
                or ' ... request_bytes=' in s or 'Running tests/' in s]
        record = dict(args=cmd, exit=rc, seconds=elapsed, log=log.name, sha256=digest(log),
                      observations=keep[:100])
        report['results'][label] = record
        report['fixture_unchanged'] &= files(case) == inputs['files']
        save()
        print(key, label, rc, elapsed, flush=True)
        return rc, parse(text)

    # Check actual handoff patches separately, without treating a loose patch as a full package.
    for i, rel in enumerate(patches):
        for kind, origin, target in [('qa', base, candidate), ('plain', pristine, files(plain))]:
            folder = root / f'patch-{i}-{kind}'
            copy(origin, folder)
            rc, _ = run(folder.name, folder, ['git', 'apply', '--whitespace=nowarn', '-'],
                        (room / rel).read_bytes())
            result = dict(exit=rc)
            if rc == 0 and (kind == 'qa' or plain_possible):
                result['differences'] = differences(files(folder), target)
            report['patches'][rel][kind] = result
            save()

    # The candidate receives no extra test helpers before the clean QA and plain checks.
    for kind, dest in [('qa', qa), ('plain', plain)]:
        if kind == 'plain':
            if not plain_possible:
                continue
            run('plain-library', dest, ['cargo', 'check', '--offline', '--locked', '-p', APP, '--lib'])
        for i, (pkg, flag, name) in enumerate(report['targets']):
            command = TEST + ['-p', pkg, flag] + ([name] if name else [])
            rc, tests = run(f'{kind}-candidate-{i}', dest, command)
            report['results'][f'{kind}-candidate-{i}']['executed'] = tests
            save()
    report['qa_unchanged'] = files(qa) == candidate
    report['plain_unchanged'] = plain_possible and fingerprint(files(plain)) == report['plain_id']
    if not report['qa_unchanged'] or not report['fixture_unchanged']:
        save()
        raise ValueError('Tests changed the QA checkout or the original input copy')
    # Restore field only on the independent copy. Any tampering remains recorded and untrusted.
    if FIELD in changed:
        shutil.copyfile(E / 'field.rs', qa / FIELD)
    oracle(qa)
    (qa / TESTS / 'boundary.rs').write_bytes((E / 'probe.rs').read_bytes() + (E / 'boundary.rs').read_bytes())
    before = files(qa)
    original_command = ['cargo', 'test', '--locked', '--offline', '--no-fail-fast', '-p', HARNESS,
                        '-p', APP, '--lib', '--test', 'composite_model_creation', '--test', 'field',
                        '--test', 'external_probe']
    rc, actual = run('regression', qa, original_command)
    report['comparison'] = dict(
        original_passed=sum(v == actual.get(k) == 'ok' for k, v in expected.items()),
        original_total=116,
        ignored={k: actual.get(k) for k, v in expected.items() if v == 'ignored'},
        discrepancies={k: actual.get(k) for k, v in expected.items() if actual.get(k) != v},
        additional={k: actual[k] for k in sorted(actual.keys() - expected.keys())},
        original_run_passed=(not rc and not report['qa_changes'] and
                             all(actual.get(k) == v for k, v in expected.items())))
    save()
    run('probe', qa, TEST + ['-p', APP, '--test', 'external_probe', '--test', 'field',
                            '--', '--nocapture', '--test-threads=1'])
    run('extra', qa, TEST + ['-p', APP, '--test', 'boundary', 'extra_', '--',
                            '--nocapture', '--test-threads=1'])
    report['independent_sources_unchanged'] = before == files(qa)
    report['snapshot_unchanged'] = files(room) == index
    report['end'] = time.time()
    save()
    print(key, json.dumps(report['comparison'], ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('group', choices=names)
    parser.add_argument('phase', choices=['fixed', 'sent'])
    parser.add_argument('--attempt', default='')
    parser.add_argument('--inspect', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]*', args.attempt):
        parser.error('Invalid attempt name')
    review(args)
