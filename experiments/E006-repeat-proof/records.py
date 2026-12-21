"""Compare isolated implementations. No candidate is imported by Zhong."""
from collections import Counter
from textwrap import dedent, indent
from io import BytesIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from zipfile import ZipFile
import runpy
import subprocess
import sys
import tracemalloc
import yaml

from delivery import BASE, ENV, git

SCRIPT = 'scripts/validate_truth.py'
A = git('show', BASE + ':' + SCRIPT).decode()
# Use the original three profile checks and mapping constructor in every variant.
guard = A[A.index('        if isinstance(event,'):A.index('    if sum(isinstance(e,')]
hook = """    seen = False

    def get_event(self):
        event = super().get_event()
""" + guard + """        if isinstance(event, yaml.events.DocumentStartEvent):
            if self.seen:
                raise ValueError('expected exactly one YAML document')
            self.seen = True
        return event
"""
B = A.replace('    pass\n\ndef mapping', hook + '\ndef mapping')
B = B[:B.index('    events = list(')] + """    data = yaml.load(source, Loader=Loader)
    if data is None:
        raise ValueError('expected exactly one YAML document')
""" + A[A.index('    if not isinstance(data, dict):'):]
# Restore diagnostic order without reading the file a second time.
checks = "def check(event):\n" + indent(dedent(guard), "    ") + "\n"
shared = B.replace('class Loader(', checks + 'class Loader(').replace(guard, '        check(event)\n')
C = shared.replace('    data = yaml.load(source, Loader=Loader)', """    try:
        data = yaml.load(source, Loader=Loader)
    except (ValueError, yaml.YAMLError):
        events = list(yaml.parse(source))
        for event in events:
            check(event)
        if sum(isinstance(e, yaml.events.DocumentStartEvent) for e in events) != 1:
            raise ValueError('expected exactly one YAML document')
        raise""")
# D deliberately tests the cost of using PyYAML's internal parser state.
D = A.replace('    data = yaml.load(source, Loader=Loader)', """    loader = Loader('')
    try:
        loader.state = iter(events).__next__
        data = loader.get_single_data()
    finally:
        loader.dispose()""")
# On early rejection finish syntax parsing. A second document may itself
# contain a forbidden event, which outranks the document count error.
E = shared.replace(hook.replace(guard, '        check(event)\n'), """    seen = False

    def get_event(self):
        event = super().get_event()
        multiple = self.seen and isinstance(event, yaml.events.DocumentStartEvent)
        self.seen = self.seen or isinstance(event, yaml.events.DocumentStartEvent)
        try:
            check(event)
            if multiple:
                raise ValueError('expected exactly one YAML document')
        except ValueError:
            tail = list(iter(super().get_event, None))
            if multiple:
                for item in tail:
                    check(item)
            raise
        return event
""")
VARIANTS = dict(A=A, B=B, C=C, D=D, E=E)
assert len(set(VARIANTS.values())) == len(VARIANTS)


def result(fn, path):
    try:
        return 'value', fn(path)
    except (ValueError, yaml.YAMLError, UnicodeError) as exc:
        return type(exc).__name__, str(exc)


def count_parses(fn, paths):
    starts = 0
    start = yaml.parser.Parser.parse_stream_start
    def count(loader):
        nonlocal starts
        starts += 1
        return start(loader)
    with patch.object(yaml.parser.Parser, 'parse_stream_start', count):
        for path in paths:
            result(fn, path)
    return starts


def benchmark(loaders, paths):
    timings = {k: [] for k in loaders}
    for i in range(2 * len(loaders)):
        order = list(loaders)
        for k in order[i % len(order):] + order[:i % len(order)]:
            t = perf_counter()
            for _ in range(3):
                for p in paths:
                    result(loaders[k], p)
            timings[k].append((perf_counter() - t) * 1000 / 3)
    return {k: round(median(v), 2) for k, v in timings.items()}


def late_error(root, script):
    # Held out after testing the small combinations. Measure diagnostics, not just rc.
    batch = root / 'late'
    batch.mkdir()
    nested = batch / 'a.yaml'
    (batch / 'z.yaml').write_text('k: &x end\n')
    print('depth probe, recursion limit', sys.getrecursionlimit())
    for name, source in VARIANTS.items():
        script.write_bytes(source.encode())
        for suffix in ('b: *missing', ''):
            nested.write_text('a: ' + '[' * 500 + '1' + ']' * 500 + '\n' + suffix + '\n')
            proc = subprocess.run([sys.executable, '-B', SCRIPT, batch], cwd=root,
                                  env=ENV, capture_output=True, text=True)
            print(name, suffix or 'plain', proc.returncode, proc.stdout.strip(),
                  [s for s in ('RecursionError', 'aliases forbidden', 'anchors forbidden')
                   if s in proc.stderr])


def experiment(root):
    script = root / SCRIPT
    paths = sorted(root.rglob('*.yaml'))
    extra = root / 'extra'
    extra.mkdir()
    # Includes combinations where the first observed error need not be the primary error.
    first = ['', 'a: on', 'a: &x txt', 'a: *x', 'a: !!str 011', 'a: 2\na: 3',
             'a: [x, y]', '? [a, b]\n: c', '---', 'true', 'a: "123"']
    last = ['', 'b: [', '---\nb: 1', '---\nb: *x', 'b: !flag false', 'b: &t 0', 'b: *t']
    for i, prefix in enumerate(first):
        for j, suffix in enumerate(last):
            (extra / f'{i}-{j}.yaml').write_text(prefix + '\n' + suffix + '\n')
    tests = paths + sorted(extra.glob('*.yaml'))
    functions = {}
    for name, source in VARIANTS.items():
        script.write_bytes(source.encode())
        functions[name] = runpy.run_path(str(script))['load_restricted']
        proc = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests'],
                              cwd=root, env=ENV, capture_output=True, text=True)
        print(name, 'lines vs A', len(source.splitlines()) - len(A.splitlines()),
              proc.returncode, proc.stderr.splitlines()[-3:])
        if proc.returncode:
            print(proc.stderr[-1100:])
    print(yaml.__version__, 'repo', len(paths), 'extra', len(tests) - len(paths))
    baseline = [result(functions['A'], p) for p in tests]
    for name, fn in functions.items():
        changes = Counter()
        for p, before in zip(tests, baseline):
            after = result(fn, p)
            if before != after:
                changes['repo' if p.parent != extra else 'extra'] += 1
                changes['accepted value or verdict differs'] += int('value' in (before[0], after[0]))
        print(name, 'differences', dict(changes), 'sample', result(fn, extra / '2-1.yaml')[0])
    for group in (paths, tests[len(paths):]):
        print('parser starts', {k: count_parses(fn, group) for k, fn in functions.items()})
        print('ms/corpus', benchmark(functions, group))
    # Interleave actual fresh CLI invocations. Do not time writing a variant.
    cold = {'A': [], 'E': []}
    for i in range(6):
        for name in ('AE' if i % 2 else 'EA'):
            script.write_bytes(VARIANTS[name].encode())
            t = perf_counter()
            run = subprocess.run([sys.executable, '-B', SCRIPT, 'truth'], cwd=root,
                                 env=ENV, capture_output=True, check=True)
            cold[name].append(round((perf_counter() - t) * 1000))
            assert run.stdout.strip() == b'PASS: 4 YAML records; 0 errors'
    print('cold ms', cold)
    large = extra / 'large'
    large.write_text('v:\n' + '  - "0123"\n' * 1500)
    for name, fn in functions.items():
        tracemalloc.start()
        assert fn(large) == {'v': ['0123'] * 1500}
        print(name, 'peak KiB', tracemalloc.get_traced_memory()[1] // 1024)
        tracemalloc.stop()
    late_error(root, script)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without -O')
    with TemporaryDirectory() as tmp:
        with ZipFile(BytesIO(git('archive', '--format=zip', BASE))) as z:
            z.extractall(tmp)
        experiment(Path(tmp).resolve())
