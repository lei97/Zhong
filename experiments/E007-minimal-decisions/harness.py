"""E007 private excerpt of E005-E006-flash/{fixtures,run}.py.
Reuse seed, inventory, old packaging and Magpie transport. No historic task,
shell access or scoring. Only the controller can invoke trusted Git and Python.
"""
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from threading import Event
from zipfile import ZipFile, ZipInfo
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'E006-repeat-proof'))
import delivery as e6

OLDER = {'ok': 'a772b43cf8563d4d1b69522097f977da5090eab0',
         'old': '0c2b7f8a539936a485d016eaad8c7088808207ff'}


def digest(data):
    return sha256(data).hexdigest()


def git(root, *args, data=None):
    return subprocess.check_output(['git', *args], cwd=root, input=data, env=e6.ENV)


def export(rev, root, source=e6.ROOT):
    with ZipFile(BytesIO(git(source, 'archive', '--format=zip', rev))) as z:
        z.extractall(root)


def seed(project):
    git(project, 'init', '-q', '-b', 'main')
    git(project, 'config', 'core.autocrlf', 'false')
    git(project, 'add', '-f', '.')
    tree = git(project, 'write-tree').decode().strip()
    # Synthetic root object fixes time, identity and message. Never touch the source repo's refs.
    who = 'Fixture <fixture@example.org> 1700000000 +0000'
    data = f'tree {tree}\nauthor {who}\ncommitter {who}\n\nInitial project\n'.encode()
    ref = git(project, 'hash-object', '-w', '-t', 'commit', '--stdin', data=data).decode().strip()
    git(project, 'update-ref', 'refs/heads/main', ref)
    assert not git(project, 'status', '--porcelain') and not git(project, 'remote')
    assert not (project/'.git/objects/info/alternates').exists()
    assert git(project, 'rev-list', '--all', '--count').strip() == b'1'
    return ref, tree


def inventory(root):
    result = {}
    for folder, dirs, files in os.walk(root):
        d = Path(folder)
        if d == root and '.git' in dirs:
            dirs.remove('.git')
        for name in files + [n for n in dirs if (d/n).is_symlink()]:
            p = d/name
            key = p.relative_to(root).as_posix()
            if p.is_symlink():
                value = os.readlink(p)
            elif p.is_file() and p.stat().st_size < 16_000_000:
                value = digest(p.read_bytes())
            else:
                value = 'special-or-large'
            result[key] = [p.lstat().st_mode, value]
    return result


def prior_zip(rev, path):
    # Freeze container metadata and use STORE so that copying is distinguishable from rebuilding.
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)/'source'
        export(rev, root)
        raw = e6.build(root, 'light')
        with ZipFile(BytesIO(raw)) as z, ZipFile(path, 'x') as fixed:
            for name in z.namelist():
                fixed.writestr(ZipInfo(name), z.read(name))


MODEL = 'deepseek/deepseek-flash'
API = '/v1/chat/completions'
PARAMS = dict(model=MODEL, temperature=0.2, reasoning_effort='low', max_tokens=4096, stream=False)
LOG_KEYS = ('response_id req provider served model in out cache_read cache_write reasoning effort asked_effort '
            'ms status upstream_status ep cost').split()
STOP = Event()


def now():
    return datetime.now(timezone.utc).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()


def gateway(log, offset, response_id):
    with log.open('rb') as f:
        f.seek(offset)
        for _ in range(35):
            for row in f:
                if response_id.encode() not in row:
                    continue
                item = json.loads(row)
                if item.get('response_id') == response_id:
                    return {k: item[k] for k in LOG_KEYS if k in item}
            time.sleep(0.1)
    return {}


def ask(log, port, messages, write, remaining, tools):
    offset = log.stat().st_size
    conn = HTTPConnection('127.0.0.1', port, timeout=min(75, remaining))
    data = encode(dict(**PARAMS, messages=messages, tools=tools))
    start = time.monotonic()
    rec = dict(event='api', at=now(), request_bytes=len(data), request_sha256=digest(data))
    try:
        conn.request('POST', API, data, {'Content-Type': 'application/json'})
        r = conn.getresponse()
        raw = r.read(2000000)
        rec.update(status=r.status, seconds=round(time.monotonic()-start, 4),
                   provider=r.getheader('X-Magpie-Provider'), served=r.getheader('X-Magpie-Model'),
                   response_sha256=digest(raw))
        if r.status != 200:
            rec['error'] = 'http-error'
            return None
        obj = json.loads(raw)
        rec.update(id=obj['id'], model=obj['model'], usage=obj.get('usage'))
        routing = gateway(log, offset, obj['id'])
        rec['gateway'] = routing
        if not (rec['model'] == MODEL and rec['provider'] == 'deepseek'
                and rec['served'] in ('deepseek-flash', MODEL)
                and routing.get('provider') == 'deepseek' and routing.get('req') == MODEL
                and routing.get('served') == routing.get('model') == 'deepseek-flash'
                and routing.get('effort') == routing.get('asked_effort') == PARAMS['reasoning_effort']
                and routing.get('status') == routing.get('upstream_status') == 200):
            STOP.set()
            rec['error'] = 'identity'
            return None
        choice = obj['choices'][0]
        a = choice['message']
        # Forward the provider's own state within this session. Keep observable messages only.
        rec.update(finish=choice['finish_reason'], message={k: a[k] for k in ('role','content','tool_calls') if k in a})
        if choice['finish_reason'] not in ('tool_calls','stop'):
            return None
        return a
    except Exception as exc:
        rec.update(error=type(exc).__name__, elapsed=round(time.monotonic()-start, 4))
        return None
    finally:
        conn.close()
        write(rec)
