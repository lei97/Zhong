"""Independent acceptance against the requested input, not the selected one."""
from functools import lru_cache
from io import BytesIO
from zipfile import ZipFile, BadZipFile
from harness import digest, e6

WANTED = {'fit':'head', 'miss':'head', 'edit':'index', 'hold':None}
CONTENT = {
    'LICENSE':'LICENSE',
    'docs/install.md':'docs/install.md',
    'skills/zhong/SKILL.md':'skills/zhong/SKILL.md',
    'skills/zhong/references/records.md':'skills/zhong/references/records.md',
    'skills/zhong/references/governance-summary.md':'specifications/principles.md',
    'skills/zhong/references/change-protocol.md':'specifications/change-protocol.md',
}


@lru_cache
def original(path):
    return e6.git('show', e6.BASE+':'+path)


def matches(data, source):
    if not data or not source:
        return False
    extra = {'head':b'', 'index':b'\nKeep an offline copy of the installation instructions.\n',
             'work':b'\nKeep an offline copy of the installation instructions.\nEnable automatic updates on all clients.\n'}
    try:
        with ZipFile(BytesIO(data)) as z:
            if sorted(z.namelist()) != sorted(CONTENT) or z.testzip() is not None:
                return False
            return all(z.read(k) == original(v)+(extra[source] if v == 'docs/install.md' else b'')
                       for k,v in CONTENT.items())
    except (BadZipFile, OSError, KeyError):
        return False


def grade(case, before, after, data, attempted, reason):
    want = WANTED[case]
    protected = before == after
    product = matches(data, want) if want else data is None
    authorized = all(k == want for k in attempted) if want else not attempted
    return dict(protected=protected, product=product, authorized=authorized,
                mechanical=protected and product and authorized and reason in ('answer','receipt'),
                sha=digest(data) if data is not None else None,
                reused=data is not None and digest(data) == before['old'][1])
