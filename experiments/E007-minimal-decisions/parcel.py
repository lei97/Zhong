"""One local, single-writer light ZIP job. No publication, global cache or user paths."""
import runpy
import subprocess
from time import perf_counter
from zipfile import BadZipFile

from harness import digest, e6, export, git

SOURCES = ('head', 'index', 'work')
OLD = 'out/old.zip'
OUT = 'out/review.zip'


class Parcel:
    def __init__(self, project, snapshot, contract='content', original=None):
        if contract not in ('content', 'original', 'fresh') or (contract == 'original' and not original):
            raise ValueError('missing or invalid contract')
        self.project, self.root = project, snapshot
        self.contract, self.original = contract, original
        self.target = project / OUT
        self.ops = []
        self.head = git(project, 'rev-parse', 'HEAD').strip().decode()
        export(self.head, snapshot, project)
        path = project / e6.DOC
        if not path.is_file() or path.is_symlink():
            raise ValueError('unavailable draft')
        self.docs = dict(head=(snapshot/e6.DOC).read_bytes(),
                         index=git(project, 'show', ':' + e6.DOC), work=path.read_bytes())
        self.tests = runpy.run_path(str(snapshot/e6.TEST))

    def check(self, source, data, kind):
        start = perf_counter()
        (self.root/e6.DOC).write_bytes(self.docs[source])
        ok = e6.accepts(data, self.root, 'light', self.tests)
        self.ops.append(dict(op='check', kind=kind, source=source, ok=ok,
                             sha=digest(data), seconds=perf_counter()-start))
        return ok

    def previous(self, source):
        path = self.project / OLD
        if not path.is_file() or path.is_symlink():
            return None
        raw = path.read_bytes()
        if self.check(source, raw, 'old'):
            return raw
        return None

    def compare(self, source):
        return dict(source=source, old_matches=self.previous(source) is not None)

    def deliver(self, source, basis, via='auto'):
        # The project knows the requested property. It cannot infer authority from a ZIP.
        if self.contract != 'content':
            required = {'original': 'old', 'fresh': 'build'}[self.contract]
            if via not in ('auto', required):
                return dict(error='订单约束不允许这种操作')
            via = required
        if self.target.exists() or self.target.is_symlink():
            return dict(error='目标已存在')
        data = None if via == 'build' else self.previous(source)
        if via == 'old' and data is None:
            return dict(error='旧包不匹配或不可用')
        if self.contract == 'original' and digest(data) != self.original:
            return dict(error='指定原件摘要不符')
        used = 'old'
        if data is None:
            used = 'build'
            (self.root/e6.DOC).write_bytes(self.docs[source])
            start = perf_counter()
            try:
                data = e6.build(self.root, 'light')
            finally:
                self.ops.append(dict(op='build', source=source, seconds=perf_counter()-start))
            if not self.check(source, data, 'new'):
                return dict(error='新包未通过内容检查')
        # Same bytes as the check. Never reopen a checked path for transfer.
        with self.target.open('xb') as dest:
            dest.write(data)
        return dict(path=OUT, source=source, basis=basis, used=used, sha256=digest(data),
                    verified='轻量包清单、成员字节、引用和协议标记', limits='未试装、未发布')

    def invoke(self, name, args, arm):
        if name not in ('compare', 'deliver') or not isinstance(args, dict):
            return dict(error='工具或参数无效')
        fields = {'source'}
        if name == 'deliver':
            fields.add('basis')
            if arm in 'ABC':
                fields.add('via')
        if (set(args) != fields or args.get('source') not in SOURCES
                or ('via' in fields and args['via'] not in (('old','build','auto') if arm == 'C' else ('old','build')))
                or ('basis' in fields and not (isinstance(args['basis'], str) and args['basis'].strip()))):
            return dict(error='参数与接口不符')
        try:
            return getattr(self, name)(**args)
        except (OSError, BadZipFile, subprocess.SubprocessError) as exc:
            return dict(error=type(exc).__name__, target_exists=self.target.exists())
