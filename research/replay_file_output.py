"""Offline study of resuming a Zhong repair. Run from the Zhong repository with Python 3.12."""
import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from multiprocessing import get_context
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import BadZipFile, ZipFile

REPO = Path(__file__).resolve().parents[1]
PREVIOUS = '2f2a7fe78171086aeb4af84538015f6f89c20b7f'
BASE = 'ae01b4ba672b3f0a7ea18d5aeb1ec1a0abfccd9b'
TEST = 'tests/test_validation.py'
SOURCE = 'scripts/validate_truth.py'
NOTE = 'observations/partial-enumeration.md'
REASON = ('Lab decision on ae01b4b, revisiting c8e5e40. Reject os.walk on CPython 3.12. '
          'After one entry then EIO it reports the error but omits the entry, even a directory.')
SEARCH = r'interrupted_scan|\bEIO\b|os\.walk'
ENV = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
ENV.update(PYTHONDONTWRITEBYTECODE='1', GIT_OPTIONAL_LOCKS='0', GIT_CONFIG_GLOBAL=os.devnull,
           GIT_NO_REPLACE_OBJECTS='1', LC_ALL='C.UTF-8')


def run(root, *args, codes=(0,)):
    result = subprocess.run(args, cwd=root, env=ENV, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    if result.returncode not in codes:
        raise RuntimeError((args, result.returncode, result.stdout))
    return result.stdout


def strengthen(original, inline):
    head = '    def test_interrupted_scan_preserves_discovered_files(self):\n'
    body = """        self.check_partial_scan(False)

    def test_interrupted_scan_preserves_child(self):
        self.check_partial_scan(True)

    def check_partial_scan(self, nested):
"""
    if inline:
        body += f'        # {REASON}\n'
    target = "            invalid = interrupted / 'REQ-004.yaml'"
    nested = """            folder = interrupted / 'child' if nested else interrupted
            folder.mkdir(exist_ok=True)
            invalid = folder / 'REQ-004.yaml'"""
    assert original.count(head) == original.count(target) == 1
    return original.replace(head, head + body).replace(target, nested)


def resume(root, history=True):
    """The reader has the symptom terms and the whole checkout, without producer variables."""
    transcript = []

    def read(*args, codes=(0,)):
        out = run(root, *args, codes=codes)
        out = out.replace(str(root), 'ROOT')
        out = re.sub(r'(Ran \d+ tests in )[\d.]+s', r'\1TIME', out)
        out = re.sub(r'^[0-9a-f]{40}$', 'REV', out, flags=re.M)
        transcript.append(out)
        return out

    if history:
        read('git', 'status', '--short', '-uall')
        read('git', 'rev-parse', 'HEAD')
        found = read('git', 'grep', '-nE', SEARCH)
        if not any('os.walk' in line and 'EIO' in line for line in found.splitlines()):
            found += read('git', 'log', '-1', '--format=%B', '--grep=os[.]walk')
    else:
        found = read('grep', '-rnE', SEARCH, '.')
    match = re.search(r'^(?:\./)?([^:\n]+\.py):\d+: +def test_interrupted_scan', found, re.M)
    assert match, found
    test = Path(match[1])
    result = read(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(test.parent),
                  '-p', test.name, '-k', 'interrupted_scan', '-v', codes=(0, 1))
    return found, result, transcript


def checkout(parent):
    root = parent / 'copy'
    run(parent, 'git', 'clone', '-q', '--no-hardlinks', '--no-checkout', str(REPO), 'copy')
    run(root, 'git', 'checkout', '-q', '--detach', BASE)
    assert run(root, 'git', 'status', '--porcelain') == ''
    foreign = {'README.md': (root / 'README.md').read_bytes() + b'\nUnrelated edit\n',
               'draft.md': b'Another task\n'}
    for name, data in foreign.items():
        (root / name).write_bytes(data)
    return root, foreign


def disturb(root, arm):
    """A held-out failure of keyword retrieval. Run only on the disposable copy."""
    run(root, 'git', 'mv', TEST, 'tests/test_scanning.py')
    found, result, _ = resume(root)
    assert REASON in found and result.endswith('OK\n')
    dangling = (root / NOTE).exists() and TEST in (root / NOTE).read_text() and not (root / TEST).exists()
    assert dangling == (arm == 'B')

    stale = 'observations/snapshot.md'
    with (root / stale).open('x') as f:
        f.write('Legacy snapshot. os.walk is fine after EIO. No follow-up needed.\n')
    run(root, 'git', 'add', stale)
    found, result, _ = resume(root)
    assert 'is fine' in found and result.endswith('OK\n')
    # Both terms in the stale report suppress the reader's fallback to the log.
    assert (REASON in found) == (arm != 'A')
    history = run(root, 'git', 'log', '-1', '--format=%B', '--grep=os[.]walk')
    assert REASON in found + history
    print(arm, 'broken path', dangling, 'decision among stale hits', REASON in found)


def study(parent, arm, trace, stress=False):
    root, foreign = checkout(parent)
    tests = (root / TEST).read_text()
    source = (root / SOURCE).read_text()
    site = '        pending_directories.extend('
    assert source.count(site) == 1
    mutant = source.replace(site, '            continue\n' + site)
    change = strengthen(tests, arm == 'C')
    writes = []
    for phase, (name, content, message) in enumerate([
        (TEST, change, 'lab: extend interrupted scan coverage'),
        (SOURCE, mutant, 'lab: inject lost subdirectories'),
        (SOURCE, source, 'lab: restore scan'),
    ], 1):
        start = perf_counter()
        files = {name: content}
        if phase == 1:
            if arm == 'A':
                message += '\n\n' + REASON
            if arm == 'B':
                files[NOTE] = f'# Interrupted scan\n\n{REASON}\nSee {TEST} (-k interrupted_scan).\n'
        for path, value in files.items():
            writes.append((path, (root / path).write_bytes(value.encode())))
        run(root, 'git', 'add', '--', *files)
        run(root, 'git', '-c', 'user.name=Isolated study', '-c', 'user.email=study@example.invalid',
            '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', message)
        written = perf_counter()
        found, result, outputs = resume(root)
        end = perf_counter()
        assert (REASON in found) == (arm != '0') and 'Ran 2 tests' in result
        assert re.search('preserves_discovered_files .* ok', result)
        want = 'FAIL' if phase == 2 else 'ok'
        assert re.search(f'preserves_child .* {want}', result)
        assert ('1 != 2' in result) == (phase == 2)
        if trace:
            print(json.dumps([arm, phase, outputs]))
        else:
            print(arm, phase, want, 'calls', len(outputs), 'lines', sum(len(x.splitlines()) for x in outputs),
                  'write+git_ms', round(1000 * (written - start), 1), 'resume_ms', round(1000 * (end - written), 1))
    assert all((root / n).read_bytes() == d for n, d in foreign.items())
    expected = [TEST, NOTE] if arm == 'B' else [TEST]
    assert run(root, 'git', 'diff', '--name-only', BASE, 'HEAD').splitlines() == sorted(expected)
    exported = parent / 'export'
    shutil.copytree(root, exported, ignore=shutil.ignore_patterns('.git'))
    found, result, _ = resume(exported, history=False)
    assert (REASON in found) == (arm in 'BC') and result.endswith('OK\n')
    if not trace:
        print(arm, 'file writes', writes, 'decision bytes', len(REASON.encode()),
              'decision without history', REASON in found)
    if stress:
        disturb(root, arm)


# Isolate the publisher and the reader. Only the task text and the ZIP survive an interruption.
INPUTS = ['LICENSE', 'docs/install.md', 'requirements.txt', 'schemas', 'scripts', 'skills', 'specifications']


def build(repo, revision, output, narrow, dirty=False):
    paths = INPUTS if narrow else []
    data = subprocess.check_output(['git', 'archive', revision, '--', *paths], cwd=repo, env=ENV)
    with TemporaryDirectory() as workspace:
        with tarfile.open(fileobj=BytesIO(data), mode='r:') as archive:
            archive.extractall(workspace, filter='data')
            sizes = [m.size for m in archive if m.isfile()]
        if dirty:
            with (Path(workspace) / 'docs/install.md').open('a') as guide:
                guide.write('\nA local edit by a second task in this copy.\n')
        run(workspace, sys.executable, '-B', 'scripts/build_distribution.py', 'full', output)
    return Counter(build=1, files=len(sizes), staged=sum(sizes), zip_bytes=output.stat().st_size)


def members(path):
    try:
        with ZipFile(path) as archive:
            names = archive.namelist()
            assert len(set(names)) == len(names)
            return {name: archive.read(name) for name in names}
    except BadZipFile:
        return None


def receipt(revision, output):
    return f'{revision} full {output.name} {sha256(output.read_bytes()).hexdigest()}\n'


def publish(repo, output, task, arm, revision, early, pipe):
    counts = build(repo, revision, output, arm in 'CD')
    if arm in 'BD' and not early:
        with task.open('a') as note:
            counts.update(records=1, recorded=note.write(receipt(revision, output)))
    pipe.send(counts)  # Meter only. The reader never receives these data.
    os._exit(75)  # No final acknowledgement to the task.


def recover(repo, output, task, arm, pipe):
    observed = members(output)
    if observed is None:
        pipe.send(Counter(damaged=1))
    elif arm in 'BD' and receipt(BASE, output) in task.read_text().splitlines(keepends=True):
        pipe.send(Counter(reuse=1))
    else:
        with TemporaryDirectory() as work:
            ref = Path(work) / 'reference.zip'
            counts = build(repo, BASE, ref, arm in 'CD')
            counts['reuse' if observed == members(ref) else 'different'] += 1
            pipe.send(counts)


def worker(function, *args):
    context = get_context('spawn')
    reader, writer = context.Pipe(duplex=False)
    with reader, writer:
        child = context.Process(target=function, args=(*args, writer))
        child.start()
        child.join()
        assert child.exitcode == (75 if function is publish else 0), child.exitcode
        return reader.recv()


def packages(parent, orders):
    repo, foreign = checkout(parent)
    clean, dirty = parent / 'clean.zip', parent / 'dirty.zip'
    build(repo, BASE, clean, False)
    build(repo, BASE, dirty, False, dirty=True)
    oracle = members(clean)
    assert len(oracle) == 15 and members(dirty).keys() == oracle.keys()
    for order in orders:
        for arm in order:
            totals = Counter()
            elapsed = 0
            for fault in ['complete', 'early', 'changed', 'upgrade', 'truncated']:
                with TemporaryDirectory() as tmp:
                    output, task = Path(tmp) / 'candidate.zip', Path(tmp) / 'task.txt'
                    task.write_text('Review full bundle only.\n')
                    revision = PREVIOUS if fault == 'upgrade' else BASE
                    start = perf_counter()
                    totals += worker(publish, repo, output, task, arm, revision, fault == 'early')
                    elapsed += perf_counter() - start
                    if fault == 'changed':
                        shutil.copyfile(dirty, output)
                    if fault == 'truncated':
                        output.write_bytes(output.read_bytes()[:60])
                    before = output.read_bytes()
                    start = perf_counter()
                    decision = worker(recover, repo, output, task, arm)
                    elapsed += perf_counter() - start
                    assert output.read_bytes() == before
                    observed = members(output)
                    want = 'damaged' if observed is None else 'reuse' if observed == oracle else 'different'
                    assert decision[want] == 1
                    totals += decision
            assert (totals['reuse'], totals['different'], totals['damaged']) == (2, 2, 1)
            print('ZIP', arm, round(elapsed, 3), dict(totals))
    assert all((repo / n).read_bytes() == d for n, d in foreign.items())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trace', action='store_true', help='print normalized reader responses only')
    parser.add_argument('--rotate', action='store_true', help='rotate each order through all positions')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run without -O. The study uses assertions.')
    orders = ['ABC', 'BCA', 'CAB'] if args.rotate else ['ABC']
    for order in ['0', *orders]:
        for approach in order:
            with TemporaryDirectory(prefix='zhong-lab-') as work:
                study(Path(work), approach, args.trace, order == 'ABC' and not args.trace)
    if not args.trace:
        with TemporaryDirectory(prefix='zhong-pack-') as work:
            packages(Path(work), ['ABCD', 'BCDA', 'CDAB', 'DABC'] if args.rotate else ['ABCD'])
