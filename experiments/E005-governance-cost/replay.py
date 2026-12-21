"""Offline E005 controls. Python 3.12, Git history and repository requirements."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from statistics import median
from time import perf_counter
import os
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BASE = 'c3ab9f994dc916b1ba79541675d281914227ad74'  # b7672b8 differs only in E004
OLD = '2f2a7fe78171086aeb4af84538015f6f89c20b7f'
RULE = 'specifications/principles.md'
COPY = 'skills/zhong/references/governance-summary.md'
PROTO = 'specifications/change-protocol.md'
REF = 'skills/zhong/references/change-protocol.md'
BUILD = 'scripts/build_distribution.py'
DOC = 'docs/install.md'
PY = sys.executable
ENV = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
ENV.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, PYTHONDONTWRITEBYTECODE='1',
           GIT_NO_REPLACE_OBJECTS='1')


def run(path, *args, check=True):
    return subprocess.run(args, cwd=path, env=ENV, check=check, capture_output=True)


def blob(rev, path):
    return run(ROOT, 'git', 'show', f'{rev}:{path}').stdout


def variant(root, arm):
    # These are the two actual experimental substitutions, not supported builders.
    b = root / BUILD
    src = b.read_text()
    if arm not in ('C','D'):
        return
    mode = 'reject any input differing from HEAD' if arm == 'C' else 'read inputs directly from HEAD'
    src = src.replace('import argparse', 'import argparse\nimport subprocess').replace(
        'portable Zhong ZIP.', 'portable Zhong ZIP (' + mode + ').')
    func = """def source_bytes(path):
    blob = subprocess.check_output(["git", "-C", ROOT, "show", f"HEAD:{path.as_posix()}"])
"""
    if arm == 'C':
        func += """    data = required_file(path).read_bytes()
    if data != blob:
        raise OSError(f"Not the HEAD input: {path}")
    return data
"""
    else:
        func += "    return blob\n"
        src = src[:src.index('def required_file')] + src[src.index('def main'):]
    src = src.replace('def main():', func+'\n\ndef main():')
    src = src.replace('required_file(source).read_bytes()', 'source_bytes(source)')
    src = src.replace('bundle.write(required_file(source), arcname=path.as_posix())',
                      'bundle.writestr(path.as_posix(), source_bytes(source))')
    b.write_text(src)


def matrix(work, clean, td):
    # Independent expected bytes from the pinned baseline, never from the dirty tree.
    expected = {k: blob(BASE, td.PORTABLE_SOURCES.get(k, k)) for k in td.LIGHT}
    for arm in ('A', 'C', 'D', 'snapshot'):
        root = work / arm
        shutil.copytree(clean, root)
        variant(root, arm)
        run(root, 'git', 'init', '-q')
        run(root, 'git', 'add', '.')
        run(root, 'git', '-c', 'user.name=Test', '-c', 'user.email=test@example.org', 'commit', '-qm', arm)
        approved = run(root, 'git', 'rev-parse', 'HEAD').stdout.decode().strip()
        target = root / DOC
        old = target.read_bytes()
        draft = old + b'\nEditorial note 271\nLocal note 213\n'

        def build(label, authorized=old):
            zip_path = work / f'{arm}-{label}.zip'
            checkout = root
            if arm == 'snapshot':
                checkout = work / ('export-' + label)
                src = work / (label + '.zip')
                if run(root, 'git', 'archive', '--format=zip', '-o', src, approved, check=False).returncode:
                    return 'stop'
                with ZipFile(src) as bundle:
                    bundle.extractall(checkout)
                    if label == 'clean':
                        print('snapshot files', sum(not f.is_dir() for f in bundle.infolist()))
            rc = run(checkout, PY, '-S', BUILD, 'light', zip_path, check=False).returncode
            if rc:
                assert not zip_path.exists()
                return 'stop'
            with ZipFile(zip_path) as z:
                ok = (sorted(z.namelist()) == sorted(expected) and z.testzip() is None
                      and all(z.read(k) == v for k, v in (expected | {DOC: authorized}).items()))
            return 'ok' if ok else 'wrong'

        result = [build('clean')]
        (root / 'specifications/field.md').write_bytes(b'draft')
        result.append(build('extra'))
        target.write_bytes(old + b'\nEditorial note 271\n')
        run(root, 'git', 'add', DOC)
        target.write_bytes(draft)
        result.extend([build('dirty'), build('authorized', draft)])
        run(root, 'git', 'update-index', '--assume-unchanged', DOC)
        result.append(build('hidden'))
        target.unlink()
        result.append(build('missing'))
        if os.name == 'posix':
            target.symlink_to(root / 'specifications/field.md')
            result.append(build('link'))
            target.unlink()
        target.write_bytes(old)
        b = root / BUILD
        saved = b.read_bytes()
        b.write_bytes(saved.replace(b'Path("LICENSE"),', b''))
        result.append(build('changed-builder'))
        b.write_bytes(saved)
        (root / '.git').rename(work / (arm+'-git'))
        result.append(build('no-git'))
        print(arm, 'clean extra dirty authorized hidden missing [link] changed-builder no-git', *result)


def delivery(work, clean, td):
    # Use the exact same assertions on the actual deliverable.
    case = td.DistributionTests()
    def verify(path):
        with ZipFile(path) as z:
            case.assert_contents(z, td.LIGHT, clean)
            case.assert_skill_routes(z)
            assert z.testzip() is None

    times = [[], []]
    for i in range(6):
        for extra in (i % 2, 1 - i % 2):
            path = work / f'delivery-{extra}-{i}.zip'
            start = perf_counter()
            if extra:
                run(clean, PY, '-S', '-m', 'unittest', 'discover', '-s', 'tests',
                    '-p', 'test_distribution.py', '-k', 'test_light')
            run(clean, PY, '-S', BUILD, 'light', path)
            verify(path)
            times[extra].append(round((perf_counter() - start) * 1000))
    print('ms, direct vs extra test', times, list(map(median, times)))
    for k in ('omitted', 'extra', 'changed'):
        bad = work / (k + '.zip')
        with ZipFile(path) as z, ZipFile(bad, 'w') as altered:
            for name in z.namelist():
                if k == 'omitted' and name == DOC:
                    continue
                altered.writestr(name, b'x' if k == 'changed' and name == DOC else z.read(name))
            if k == 'extra':
                altered.writestr('extra.md', b'x')
        try:
            verify(bad)
        except AssertionError:
            print('caught', k)
        else:
            raise AssertionError(k)

def single(work, clean, td):
    # Make the Skill the only source of principles. Emit the legacy path only in full ZIPs.
    one = work / 'one'
    shutil.copytree(clean, one)
    (one / RULE).unlink()
    summary = one / 'scripts/build_summary.py'
    summary.write_text(''.join(s for s in summary.read_text().splitlines(True) if RULE not in s))
    b = one / BUILD
    src = b.read_text().replace('*PORTABLE_RULES,', '*PORTABLE_RULES, Path("'+COPY+'"),')
    src = src.replace('*PORTABLE_RULES.values(),', '*PORTABLE_RULES.values(), Path("'+RULE+'"),')
    src = src.replace('source = PORTABLE_RULES.get(path, path)',
                      f'source = Path("{COPY}") if path == Path("{RULE}") else PORTABLE_RULES.get(path, path)')
    src = src.replace('in PORTABLE_RULES.values()}', f'in [*PORTABLE_RULES.values(), Path("{COPY}")]'+'}')
    b.write_text(src)
    normal = work / 'normal'
    shutil.copytree(clean, normal)
    for rev in ('ae01b4b', '7337d10', '52c0420'):
        data = blob(rev, RULE)
        (normal / RULE).write_bytes(data)
        (one / COPY).write_bytes(data)
        assert run(normal, PY, 'scripts/build_summary.py', '--check', check=False).returncode == 1
        run(normal, PY, 'scripts/build_summary.py')
        assert (normal / REF).read_bytes() == (one / REF).read_bytes()
        for kind, names in [('light', td.LIGHT), ('full', td.FULL)]:
            path = work / f'{rev}-{kind}.zip'
            run(one, PY, '-S', BUILD, kind, path)
            with ZipFile(path) as z:
                td.DistributionTests().assert_contents(z, names, normal)
                td.DistributionTests().assert_skill_routes(z)
        assert (one / COPY).read_bytes() == (normal / COPY).read_bytes() == data
        print(rev, 'source Skill and both ZIPs match')
    result = run(one, PY, '-m', 'unittest', 'discover', '-s', 'tests', '-p',
                 'test_distribution.py', check=False)
    print('unchanged distribution tests on one source',
          [line for line in result.stderr.decode().splitlines() if line.startswith(('FAIL','ERROR'))])
    (normal / REF).write_bytes(b'unrelated private draft')
    run(normal, PY, 'scripts/build_summary.py')
    print('unrelated copy overwritten', (normal / REF).read_bytes() == (normal / PROTO).read_bytes())


def records(work, clean):
    files = ('scripts/validate_truth.py', 'requirements.txt', 'schemas/knowledge.schema.json',
             'specifications/source-of-truth.md', 'specifications/yaml-profile.md')
    assert all(blob(BASE, f) == blob(OLD, f) for f in files)
    truth = work / 'truth'
    shutil.copytree(clean / 'truth', truth)
    f = truth / 'REQ-101.yaml'
    f.write_text(f.read_text().replace('The original three-group source-of-truth identification protocol is kept for later use.',
        'Also run the original three-group source-of-truth identification protocol in this round.').replace(
        'remain available for separate review.', 'must be run in the first round.'))
    earlier = work / 'earlier'
    for name in files:
        (earlier / name).parent.mkdir(exist_ok=True, parents=True)
        (earlier / name).write_bytes(blob(OLD, name))
    for path in (truth, clean / 'truth', clean / 'examples/valid', clean / 'examples/invalid'):
        result = run(clean, PY, files[0], path, check=False)
        old = run(earlier, PY, files[0], path, check=False)
        assert (old.returncode, old.stdout, old.stderr) == (result.returncode, result.stdout, result.stderr)
        assert result.returncode == int(path.name == 'invalid')
        print(path.relative_to(work), result.returncode, result.stdout.splitlines()[-1:])
    # Equal protocol marker, but a different restriction on the schema.
    import json
    changed = work / 'different'
    shutil.copytree(clean, changed)
    schema = changed / files[2]
    data = json.loads(schema.read_bytes())
    data['not'] = {'properties': {'id': {'const': 'REQ-101'}}}
    schema.write_text(json.dumps(data))
    assert (changed / PROTO).read_bytes() == (clean / PROTO).read_bytes()
    r = run(changed, PY, files[0], clean / 'truth', check=False)
    assert r.returncode == 1 and b'REQ-101' in r.stdout + r.stderr
    print('same protocol, changed schema rejects REQ-101')


def main():
    if not __debug__:
        raise RuntimeError('Run with assertions enabled')
    with TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        clean = work / 'clean'
        archive = work / 'base.zip'
        run(ROOT, 'git', 'archive', '--format=zip', '-o', archive, BASE)
        with ZipFile(archive) as z:
            z.extractall(clean)
        sys.path.insert(0, str(clean / 'tests'))
        import test_distribution as td
        matrix(work, clean, td)
        delivery(work, clean, td)
        single(work, clean, td)
        records(work, clean)


if __name__ == '__main__':
    main()
