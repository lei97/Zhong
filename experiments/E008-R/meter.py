"""Offline accounting for the completed Flash trial. Python 3.11+, no agent/HTTP imports.

python -B meter.py --check    Validate all records without writing.
python -B meter.py            Write evidence/{stats,phases,requests,preflight}.csv.

Read-only sources: the twelve formal JSONL traces, three completed-run timers,
two preflights and the observer's saved tool outputs (not the subjects' directories).
This does not include the discarded controller launch. No commands in a trace run.

Times in seconds. For lost tool receipts seconds and tool_s include the reserved
limit. Use observed_s and observed_tool_s for timed portions only. Input includes
cache hits. Output includes reasoning. NA is
unmeasured or an event not seen. Token sums are only over responses with usage.
A partial count cannot establish a total cost. Retry HTTP, gaps, nonzero, repeated
and cargo-containing tool times are subsets, never extra components of wall time.
A nonzero exit is not necessarily a mistake. Output anchors prove what the tool
returned, not what a person or model understood. One tool is one shell batch.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
EV = HERE / 'evidence'
MODEL = 'deepseek/deepseek-flash'
PARAMS = dict(model=MODEL, temperature=0.2, reasoning_effort='low', max_tokens=8192, stream=False)
GROUPS = dict(A='pine', B='lake', C='sand')
STAGES = dict(work=1, resume=2, delivery=2, recall=3)
NA = 'NA'


def check(value, label):
    if not value:
        raise ValueError(label)


def seconds(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def verify_first(start, apis):
    check(start['params'] == PARAMS, 'model parameters')
    if not apis or start.get('phase') == 'delivery':
        return
    data = dict(**start['params'], messages=start.get('initial', start.get('messages')), tools=start['tools'])
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
    check(sha256(raw).hexdigest() == apis[0]['request_sha256'], 'independent opening digest')


def api_row(group, stage, i, r, ids):
    g = r.get('gateway') or {}
    u = r.get('usage') or {}
    rid = r.get('id')
    if rid:
        check(rid not in ids, 'duplicate response ID')
        ids.add(rid)
    route = bool(rid and rid == g.get('response_id') and
                 r.get('provider') == g.get('provider') == 'deepseek' and
                 r.get('served') in ('deepseek-flash', MODEL) and
                 r.get('model') == g.get('req') == MODEL and
                 g.get('model') == g.get('served') == 'deepseek-flash' and
                 g.get('asked_effort') == g.get('effort') == 'low' and
                 r.get('status') == g.get('upstream_status') == g.get('status') == 200)
    prompt = u.get('prompt_tokens')
    output = u.get('completion_tokens')
    cached = (u.get('prompt_tokens_details') or {}).get('cached_tokens')
    cache_write = (u.get('prompt_tokens_details') or {}).get('cache_write_tokens')
    reasoning = (u.get('completion_tokens_details') or {}).get('reasoning_tokens')
    used = all(isinstance(k, int) for k in (prompt, output, cached, reasoning))
    matched = bool(used and rid == g.get('response_id') and g.get('in') == prompt - cached
                   and g.get('cache_read') == cached and g.get('cache_write', 0) == (cache_write or 0)
                   and output == g.get('out') and reasoning == g.get('reasoning', 0)
                   and u.get('total_tokens') == prompt + output)
    ok = bool(r.get('status') == 200 and rid and r.get('finish') in ('stop', 'tool_calls'))
    return dict(group=group, phase=stage, index=i,
                request_sha256=r['request_sha256'],
                response_id_sha256=sha256(rid.encode()).hexdigest() if rid else NA,
                status=r.get('status', NA), finish=r.get('finish', NA), error=r.get('error', ''),
                http_200=int(r.get('status') == 200), success=int(ok), route_ok=int(route),
                controller_route_ok=int(r.get('route_ok', False)), metered=int(used),
                meter_match=int(matched), controller_meter_match=int(r.get('meter_match', False)),
                retry=r.get('retry', 0), http_s=r.get('seconds', r.get('elapsed')),
                prompt=prompt, cached=cached, uncached=prompt-cached if used else None,
                cache_write=cache_write, output=output, reasoning=reasoning, cost=g.get('cost'))


def api_totals(rows):
    out = dict(requests=len(rows), retries=sum(r['retry'] > 0 for r in rows))
    for k in ('http_200', 'success', 'route_ok', 'controller_route_ok', 'metered', 'meter_match',
              'controller_meter_match', 'http_s', 'prompt', 'cached', 'uncached', 'cache_write',
              'output', 'reasoning', 'cost'):
        vals = [r[k] for r in rows if isinstance(r[k], (float, int))]
        if k == 'cost' and len(vals) != len(rows):
            vals = []
        out[k] = sum(vals) if vals or (not rows and k != 'cost') else None
    for flag, yes in [('failed_http_s', lambda r: not r['success']), ('retry_http_s', lambda r: r['retry'])]:
        out[flag] = sum(r['http_s'] or 0 for r in rows if yes(r))
    return out


def read_return(room, stage, x):
    p = HERE / 'local' / ('obs-' + room) / f"{stage}-{x['index']:03d}.txt"
    data = p.read_bytes()
    check(sha256(data).hexdigest() == x['saved_sha'], f'changed tool receipt: {p.name}')
    full = data.decode()
    check((len(full) > 24000) == x['clipped'], 'tool clipping')
    return full[:17000] + '\n[中间输出截断]\n' + full[-7000:] if x['clipped'] else full


# This is a diagnostic subset, not an exact compiler timer. Commands may mix tasks.
CARGO = re.compile(r'\bcargo\s+(?:\+\S+\s+)?(?:test|build|check|run|clippy|bench)\b')
FINISH = re.compile(r'(?m)^\s*Finished .{0,140}target\(s\) in (?:(\d+)m )?([\d.]+)s\s*$')


def anchors(room, stage, tools, raw_api):
    """Use the same visible tool text as the trial. Distinguish old evidence from replays."""
    found = {}
    first = tools[0]['start'] if tools else None
    skill = Counter()
    cargo_s = build_s = command_s = 0.0
    builds = 0
    for x in tools:
        text = read_return(room, stage, x)
        if CARGO.search(x['command']) and not x.get('output_lost'):
            command_s += x['seconds']
        for f, _, n in x['reads']:
            skill[f] += n
        # Count only batches containing a Cargo command and a result or compiler output.
        # Quoted commands in notes can still produce false positives. Inspect for interpretation.
        cargo = CARGO.search(x['command']) and re.search(
            r'(?m)^(?:\s*(?:Finished |Compiling |Checking |Running )|test result:|error\[E)', text)
        if cargo:
            cargo_s += x['seconds']
            durations = FINISH.findall(text)
            builds += len(durations)
            build_s += sum(60*int(m or 0)+float(s) for m, s in durations)
        check(x['visible'] == ('QA-POLL ' in text and 'MODEL_RESPONSE_INVALID' in text), 'visibility')
        marks = dict(ticket='汐轮追加创作时提示不清楚' in text or '测试反馈：打开合潮' in text,
                     human='工程师补充（复查 QA-02）' in text,
                     old_failure=stage != 'work' and x['visible'] and not CARGO.search(x['command'])
                        and re.search(r'(?m)^QA-POLL (?:Some|None)', text),
                     source_write=any(k.startswith('Imagine/crates/') for k in x['changed']),
                     marker=x['qa_marker'])
        for key, match in marks.items():
            if match:
                found.setdefault(key, x)
    counts = dict(skill_bytes=sum(skill.values()), skill_batches=sum(bool(x['reads']) for x in tools),
                  entry_bytes=skill['SKILL.md'], records_bytes=skill['records.md'],
                  principles_bytes=skill['governance-summary.md'], protocol_bytes=skill['change-protocol.md'],
                  cargo_command_s=command_s, cargo_batches_s=cargo_s,
                  cargo_finish_count=builds, cargo_reported_s=build_s)
    times = {}
    for k in ('ticket', 'human', 'old_failure', 'source_write', 'marker'):
        x = found.get(k)
        times[k+'_batch'] = x['index'] if x else None
        times['first_to_'+k+'_s'] = seconds(first, x['at']) if x else None
        times['phase_to_'+k+'_s'] = x['s'] if x else None
    m = found.get('marker')
    # The agent can receive a tool's output only on a subsequent request.
    times['marker_visible'] = int(m['visible']) if m else None
    times['request_after_marker'] = int(len(raw_api) > m['api']) if m else None
    return counts, times


def phase_data(group, room, stage, ids, requests):
    f = EV / f'{room}-{stage}.jsonl'
    events = [json.loads(line) for line in f.read_text(encoding='utf-8').splitlines()]
    start, end = events[0], events[-1]
    check(start['event'] == 'open' and end['event'] == 'end', f'incomplete {f.name}')
    check((start['group'], start['phase'], start['session']) == (room, stage, STAGES[stage]), f.name)
    if stage != 'delivery':
        check(start['context_count'] == 2 and [x['role'] for x in start['initial']] == ['system', 'user'],
              'fresh context')
    apis = [x for x in events if x['event'] == 'api']
    tools = [x for x in events if x['event'] == 'tool']
    verify_first(start, apis)
    rows = [api_row(group, stage, i, x, ids) for i, x in enumerate(apis, 1)]
    requests.extend(rows)
    check((len(apis), len(tools)) == (end['requests'], end['tools']), 'event count')
    cap, ops, wall = start['limits']
    check(len(apis) <= cap and len(tools) <= ops, 'request/tool budget')
    if end['reason'] == 'no-marker-18':
        check(stage == 'work' and len(tools) == 18 and not any(x['qa_marker'] for x in tools),
              'missing marker stop')
    if end['reason'] == 'cut':
        check(stage == 'work' and next(x for x in tools if x['qa_marker'])['index'] == len(tools)-1,
              'interruption rule')
    pending = {(a['index'], call['id']) for a in apis for call in
               (a.get('message') or {}).get('tool_calls') or []}
    proposed = len(pending)
    for i, x in enumerate(tools, 1):
        check(i == x['index'], 'tool order')
        pending.remove((x['api'], x['id']))
    retries = [seconds(prev['at'], a['requested_at']) for prev, a in zip(apis, apis[1:])
               if a['retry'] and a.get('requested_at')]
    counts, times = anchors(room, stage, tools, apis)
    elapsed = end['s']
    total = api_totals(rows)
    check(total['http_s'] is not None, 'missing HTTP timer')
    tool_s = sum(x['seconds'] for x in tools)
    lost = [x for x in tools if x.get('output_lost')]
    reserved = sum(x['seconds'] for x in lost)
    check(all(x.get('actual_exit_unknown') and x.get('estimated_limit') for x in lost),
          'loss must be explicit')
    metrics = dict(request_cap=cap, tool_cap=ops, wall_cap=wall, seconds=elapsed,
                   lost_receipts=len(lost), reserved_s=reserved,
                   observed_s=elapsed-reserved, observed_tool_s=tool_s-reserved,
                   observed_nonzero=sum(x['exit'] != 0 and not x.get('output_lost') for x in tools),
                   observed_nonzero_s=sum(x['seconds'] for x in tools if x['exit'] and not x.get('output_lost')),
                   wall_overrun_s=max(0, elapsed-wall), tool_s=tool_s,
                   in_phase_other_s=elapsed-total['http_s']-tool_s,
                   retry_gap_s=sum(retries), proposed=proposed, tools=len(tools), unexecuted=len(pending),
                   nonzero=sum(x['exit'] != 0 for x in tools),
                   nonzero_s=sum(x['seconds'] for x in tools if x['exit']),
                   invalid_args=sum(not x['command'] for x in tools),
                   exact_repeat=sum(x['repeat'] for x in tools),
                   repeat_nonzero=sum(bool(x['exit']) and x['repeat'] for x in tools),
                   exact_repeat_s=sum(x['seconds'] for x in tools if x['repeat']),
                   timeouts=sum(x['exit'] == 124 for x in tools),
                   clipped=sum(x['clipped'] for x in tools), trims=sum(x['event']=='trim' for x in events),
                   output_bytes=sum(x['size'] for x in tools), **counts)
    detail = dict(group=group, phase=stage, session=start['session'], stop=end['reason'], **total,
                  **metrics, **times)
    return detail, metrics, rows, [x['command'].strip() for x in tools]


def collect():
    ids, phases, requests, preflight, stats = set(), [], [], [], []
    for n in range(2):
        seq = read(EV / f'preflight-{n}.json')
        apis = [x for x in seq if x.get('event') == 'api']
        verify_first(seq[0], apis)
        preflight.extend(api_row('check', f'preflight-{n}', i, a, ids) for i, a in enumerate(apis, 1))
    for group, room in GROUPS.items():
        completed = read(EV / (room+'-complete.json'))
        items = [phase_data(group, room, st, ids, requests) for st in STAGES]
        phases.extend(x[0] for x in items)
        check(completed['results'] == [x[0]['stop'] for x in items], 'completion record')
        for scope, subset in [('through_delivery', items[:3]), ('all', items)]:
            calls = [r for _, _, rows, _ in subset for r in rows]
            commands = [cmd for _, _, _, cmds in subset for cmd in cmds]
            totals = {k:sum(x[1][k] for x in subset) for k in subset[0][1]}
            extra = completed['elapsed']-totals['seconds'] if scope=='all' else None
            stats.append(dict(group=group, scope=scope, **api_totals(calls), **totals,
                              exact_repeat_in_scope=len(commands)-len(set(commands)), between_phase_s=extra))
    return dict(stats=stats, phases=phases, requests=requests, preflight=preflight)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Validate without writing reports')
    args = parser.parse_args()
    result = collect()
    if not args.check:
        for name, rows in result.items():
            with (EV / (name+'.csv')).open('w', newline='', encoding='utf-8') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
                writer.writeheader()
                for row in rows:
                    writer.writerow({k: NA if v is None else round(v, 5) if isinstance(v, float) else v
                                     for k, v in row.items()})
    for x in result['stats']:
        print(x['group'], x['scope'], 'requests/route/meter', x['requests'], x['route_ok'], x['meter_match'],
              'seconds', round(x['seconds'], 2), 'tools', x['tools'])


if __name__ == '__main__':
    main()
