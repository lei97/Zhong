"""E006. Offline delivery probes on trusted historical trees. Run with Python 3.12."""
from io import BytesIO
from time import perf_counter
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile
from unittest.mock import patch
from collections import Counter
import os
import runpy
import subprocess
import sys
import warnings

ROOT = Path(__file__).resolve().parents[2]
BASE = 'c3ab9f994dc916b1ba79541675d281914227ad74'
ENV = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
ENV.update(PYTHONDONTWRITEBYTECODE='1', GIT_NO_REPLACE_OBJECTS='1',
           GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
TEST = 'tests/test_distribution.py'
DOC = 'docs/install.md'
BUILDER = 'scripts/build_distribution.py'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, env=ENV)


def build(root, kind):
    with TemporaryDirectory() as work:
        path = Path(work) / 'product.zip'
        subprocess.run([sys.executable, '-S', root / BUILDER, kind, path],
                       check=True, cwd=work, stdout=subprocess.PIPE, env=ENV)
        return path.read_bytes()


def verify(raw, root, kind, tests, extra=False):
    case = tests['DistributionTests']()
    with ZipFile(BytesIO(raw)) as z:
        case.assert_contents(z, tests[kind.upper()], root)
        case.assert_skill_routes(z)
        if extra:
            assert z.testzip() is None


def accepts(*args):
    try:
        verify(*args)
    except (AssertionError, BadZipFile, KeyError):
        return False
    return True


def history(work, tests):
    revisions = git('rev-list', '--first-parent', '--reverse', '892f6d8^..' + BASE).decode().split()
    groups = {k: {tests['PORTABLE_SOURCES'].get(p, p) for p in tests[k.upper()]}
              | {BUILDER, 'scripts/build_summary.py'} for k in ('light', 'full')}
    previous, kept, stats = {}, {}, Counter()
    mirrors = tests['PORTABLE_SOURCES']
    bodies = {p: set() for p in mirrors}
    markers = set()
    roots = []
    for rev in revisions:
        root = work / rev
        roots.append(root)
        with ZipFile(BytesIO(git('archive', '--format=zip', rev))) as tree:
            tree.extractall(root)
        changed = set(git('diff', '--name-only', rev+'^', rev).decode().splitlines())
        for target, source in mirrors.items():
            assert (root / target).read_bytes() == (root / source).read_bytes()
            bodies[target].add((root / source).read_bytes())
        markers.update(line for line in (root / 'specifications/change-protocol.md').read_bytes().splitlines()
                       if line.startswith(b'<!-- change-protocol-version:'))
        row = []
        for kind, inputs in groups.items():
            fresh = build(root, kind)
            verify(fresh, root, kind, tests)
            # Shadow build above is the oracle. Reuse only the immediately retained product.
            if kind in previous:
                raw_changed = fresh != previous[kind]
                with ZipFile(BytesIO(previous[kind])) as old, ZipFile(BytesIO(fresh)) as new:
                    delta = [p for p in new.namelist() if old.read(p) != new.read(p)]
                reuse = not (changed & inputs)
                assert reuse == accepts(kept[kind], root, kind, tests) == (not delta)
                stats[kind, 'unchanged'] += reuse
                stats[kind, 'different ZIP despite same payload'] += reuse and raw_changed
                row.append(f'{kind} {len(delta)}')
            else:
                reuse = False
            if not reuse:
                kept[kind] = fresh
            previous[kind] = fresh
        print(rev[:7], *row)
    print(len(revisions), 'revisions', dict(stats))
    print('unique texts', {p: len(values) for p, values in bodies.items()}, markers)
    return roots


def deliver(roots, tests, try_existing):
    # Second independent run. No diff or dependency list. One held product per kind.
    last = {}
    starts = checks = 0
    then = perf_counter()
    for root in roots:
        for kind in ('light', 'full'):
            if try_existing and kind in last:
                checks += 1
                if accepts(last[kind], root, kind, tests):
                    continue
            last[kind] = build(root, kind)
            starts += 1
            verify(last[kind], root, kind, tests)
            checks += 1
    print('existing first', try_existing, 'builds', starts, 'checks', checks,
          'seconds', round(perf_counter() - then, 3))
    return last


def rewrite(raw, name, action):
    out = BytesIO()
    with ZipFile(BytesIO(raw)) as src, ZipFile(out, 'w') as dst:
        for p in src.namelist():
            if p != name or action != 'omit':
                data = src.read(p)
                dst.writestr(p, data + b'x' if p == name and action == 'change' else data)
        if action == 'duplicate':
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                dst.writestr(name, src.read(name))
    return out.getvalue()


def run_summary(root):
    return subprocess.run([sys.executable, '-S', root / 'scripts/build_summary.py', '--check'],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV).returncode


def probe(root, kept, tests):
    assert run_summary(root) == 0
    for kind, raw in kept.items():
        # Same input, different container metadata. Inject a member read error too.
        repacked = rewrite(raw, DOC, 'store')
        with ZipFile(BytesIO(repacked)) as z:
            data = z.read(DOC)
        assert repacked.count(data) == 1
        corrupt = repacked.replace(data, b'X' + data[1:])
        cases = [raw, repacked, raw[:50], corrupt] + [
            rewrite(raw, DOC, op) for op in ('omit', 'duplicate', 'change')]
        for extra in (False, True):
            opened = []
            original = ZipFile.open
            def track(self, name, *args, **kwargs):
                opened.append(name)
                return original(self, name, *args, **kwargs)
            with patch.object(ZipFile, 'open', track):
                verify(raw, root, kind, tests, extra)
            ok = [accepts(x, root, kind, tests, extra) for x in cases]
            print(kind, 'extra CRC pass', extra, 'opens', len(opened), ok)
            assert ok == [True, True, False, False, False, False, False]
        assert raw != repacked
        # One site mutates between check and handover. Never touch the repository.
        staged = root / 'staged.zip'
        staged.write_bytes(raw)
        approved = staged.read_bytes()
        verify(approved, root, kind, tests)
        staged.write_bytes(cases[-1])
        assert not accepts(staged.read_bytes(), root, kind, tests)
        with (root / (kind + '.zip')).open('xb') as dst:
            dst.write(approved)
        assert (root / (kind + '.zip')).read_bytes() == raw
    # Transfer two claims separately. Changing a local copy does not change ZIP inputs.
    doc = root / DOC
    os.utime(doc, (946728000, 946728000))
    different = build(root, 'light')
    assert different != kept['light']
    verify(different, root, 'light', tests)
    local = root / 'skills/zhong/references/governance-summary.md'
    local.write_bytes(local.read_bytes() + b'\nLocal edit\n')
    assert run_summary(root) == 1
    verify(kept['light'], root, 'light', tests)
    print('mtime changed archive bytes only; local mirror stale but ZIP still valid')
    # Mutations outside a historical sequence can invalidate the decision rule.
    (root / 'scripts/validate_truth.py').write_text('raise SystemExit(9)\n')
    assert accepts(kept['light'], root, 'light', tests)
    assert not accepts(kept['full'], root, 'full', tests)
    b = root / BUILDER
    b.write_bytes(b.read_bytes().replace(b'Path("LICENSE"),', b''))
    assert accepts(kept['light'], root, 'light', tests)
    assert not accepts(build(root, 'light'), root, 'light', tests)
    # Existing test expectations are allowed to be stricter than the producer.
    script = (root / TEST).read_text()
    assert 'self.assertCountEqual(bundle.namelist(), expected)' in script
    (root / TEST).write_text(script.replace('self.assertCountEqual(bundle.namelist(), expected)',
        'self.assertCountEqual(bundle.namelist(), expected | {"NOTICE"})'))
    assert not accepts(kept['light'], root, 'light', runpy.run_path(str(root / TEST)))
    print('swap, full-only, builder and criteria controls passed')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without -O')
    with TemporaryDirectory() as directory:
        work = Path(directory).resolve()
        with ZipFile(BytesIO(git('archive', '--format=zip', BASE, TEST))) as archive:
            archive.extractall(work)
        tests = runpy.run_path(str(work / TEST))
        roots = history(work, tests)
        for reuse in (False, True, True, False):
            result = deliver(roots, tests, reuse)
        probe(roots[-1], result, tests)
