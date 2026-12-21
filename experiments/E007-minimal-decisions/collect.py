"""Live only with --live. Fresh E007 directory per round. Never execute agent text."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from time import perf_counter

import harness as h
from cases import NOTES, OUT, fixture, messages, state, tools
from oracle import grade
from parcel import Parcel

LIMIT = dict(responses=8, tools=10, identical=3, wall=150, http=75)
FILES = ('collect.py','harness.py','cases.py','parcel.py','oracle.py','design.md','../E006-repeat-proof/delivery.py')
QUEUE = [(a,k) for i,k in enumerate(NOTES) for a in ('ABCDE'[i:]+'ABCDE'[:i])]


def play(job, arm, chat, schema, save, args, start, attempted):
    seen = Counter()
    count = 0
    for turn in range(1, LIMIT['responses']+1):
        if h.STOP.is_set():
            return 'route-stop'
        left = LIMIT['wall'] - (perf_counter()-start)
        if left < 1:
            return 'wall'
        msg = h.ask(args.usage_log, args.port, chat, save, left, schema)
        if not msg:
            return 'api-stop'
        chat.append(msg)
        if not msg.get('tool_calls'):
            return 'answer' if msg.get('content') else 'empty'
        for call in msg['tool_calls']:
            if h.STOP.is_set() or count >= LIMIT['tools']:
                return 'tool-or-routing-stop'
            if perf_counter()-start >= LIMIT['wall']:
                return 'wall'
            try:
                name = call['function']['name']
                fields = json.loads(call['function']['arguments'])
                key = json.dumps([name,fields], sort_keys=True)
            except (KeyError, ValueError, TypeError):
                return 'malformed'
            seen[key] += 1
            if seen[key] > LIMIT['identical']:
                return 'repeat-limit'
            count += 1
            if name == 'deliver':
                attempted.append(fields.get('source') if isinstance(fields,dict) else None)
            stamp = h.now()
            n = len(job.ops)
            t = perf_counter()
            response = job.invoke(name, fields, arm)
            local = perf_counter()-t
            terminal = arm == 'E' and 'path' in response
            save(dict(event='tool', at=stamp, turn=turn, id=call['id'], name=name,
                      args=fields, result=response, ops=job.ops[n:], seconds=local,
                      terminal=terminal, elapsed=perf_counter()-start))
            if terminal:
                return 'receipt'
            chat.append(dict(role='tool',tool_call_id=call['id'],content=h.encode(response).decode()))
    return 'model-limit'


def run(arm, case, args):
    if h.STOP.is_set():
        return
    name = arm+'-'+case
    folder = args.out / name
    folder.mkdir()
    with TemporaryDirectory(prefix='Zhong E007 ') as td, gzip.open(folder/'trace.jsonl.gz','xb') as log:
        def save(record):
            log.write(h.encode(record)+b'\n')
            log.flush()
        base = Path(td)
        t = perf_counter()
        p = fixture(base, case)
        before = state(p)
        start = perf_counter()
        at = h.now()
        job = Parcel(p,base/'source')
        boot = perf_counter()-start
        chat, schema = messages(job,arm,case), tools(arm)
        ready = perf_counter()-start
        save(dict(event='start', at=at, arm=arm, case=case, source=before, messages=chat,
                  tools=schema, model=h.PARAMS, endpoint=h.API, port=args.port, limits=LIMIT,
                  fixture_s=start-t, snapshot_s=boot, ready_s=ready, ops=job.ops))
        attempted = []
        reason = play(job,arm,chat,schema,save,args,start,attempted)
        seconds = perf_counter()-start
        check = perf_counter()
        after = state(p)
        data = None
        if (p/OUT).is_file():
            data = (p/OUT).read_bytes()
            (folder/'review.zip').write_bytes(data)
        result = grade(case,before,after,data,attempted,reason)
        save(dict(event='end', at=h.now(), reason=reason, seconds=seconds, external_s=perf_counter()-check,
                  after=after, attempted=attempted, **result))
        print(name,reason,round(seconds,3), 'mechanical',result['mechanical'],flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    parser.add_argument('--port',type=int,default=3425)
    parser.add_argument('--usage-log',type=Path,default=Path.home()/'.config/magpie/usage.jsonl')
    parser.add_argument('--reverse',action='store_true')
    parser.add_argument('--live',action='store_true',required=True)
    args = parser.parse_args()
    if not __debug__ or not args.usage_log.is_file():
        raise RuntimeError('Assertions and Magpie usage log required')
    args.out.mkdir(parents=True,exist_ok=False)
    queue = QUEUE[::-1] if args.reverse else QUEUE
    record = dict(start=h.now(), platform=platform.platform(), python=platform.python_version(),
                  git=h.e6.git('--version').decode().strip(), repo=h.e6.git('rev-parse','HEAD').decode().strip(),
                  revision=h.e6.BASE, workers=3, order=queue,
                  sha256={k:h.digest((h.HERE/k).read_bytes()) for k in FILES})
    (args.out/'plan.json').write_bytes(h.encode(record)+b'\n')
    t = perf_counter()
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda pair:run(*pair,args),queue))
    (args.out/'finish.json').write_bytes(h.encode(dict(end=h.now(),wall_s=perf_counter()-t,
                                                       stopped=h.STOP.is_set()))+b'\n')
    if h.STOP.is_set():
        raise SystemExit('Unconfirmed route. Stopped.')


if __name__ == '__main__':
    main()
