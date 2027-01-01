"""Local, read-only observer for the field-study rollout. No model or scheduler calls."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
import fcntl
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / 'var/state'
SCHED = STATE / 'scheduler'
OUT = ROOT / 'var/sessions/research-watch'
TZ = timezone(timedelta(hours=8))
DAY = 86400
PERIOD = DAY // 4


def iso(t):
    return datetime.fromtimestamp(t, TZ).isoformat(timespec='seconds')


def stamp(value):
    if not value:
        return 0
    return datetime.fromisoformat(value).timestamp() if isinstance(value, str) else value


def read(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}


def watch_start():
    path = OUT / 'start.txt'
    if not path.is_file():
        raise ValueError('Set the rollout timestamp with UTC offset in ' + str(path))
    start = datetime.fromisoformat(path.read_text().strip())
    if start.tzinfo is None or start.timestamp() >= time.time():
        raise ValueError('Expected a past timestamp with UTC offset in ' + str(path))
    return start.timestamp()


def cohort(issued, proposed, zero):
    if not issued:
        return 'unknown'
    if issued < zero:
        return 'prior_order'
    return 'new_proposal' if proposed >= zero else 'later_order'


def collect_rounds(projects, since, zero):
    for v in projects:
        d, lane = Path(v['folder']), v['lane']
        pid = d.name
        proposal = read(STATE / 'intake' / pid / 'await-review.json')
        for r in d.glob('[0-9]' * 5):
            if (r.stat().st_mtime < since and (r / 'sealed').exists()
                    and not (SCHED / 'trials' / pid / r.name).exists()):
                continue
            a = read(r / 'admission.json')
            if a.get('mode') != 'execution':
                continue
            sealed = r / 'sealed'
            end = stamp(sealed.read_text().strip()) if sealed.exists() else 0
            order = read(r / 'assignment.json')
            issue = stamp(order.get('at'))
            receipt = read(r / 'receipt.json')
            trial = SCHED / 'trials' / pid / r.name
            pre = read(trial / 'preflight.json')
            runs = pre.get('runs', [])
            verified = pre.get('expected_sha') and len(runs) >= 2 and all(
                x.get('sha256') == pre['expected_sha'] for x in runs)
            comp = trial / 'comparison.json'
            start = a.get('started') or 0
            passed = stamp(pre.get('at')) if verified else 0
            comparison = read(comp)
            scores = comparison.get('scores') or {}
            improved = [k for k, v in scores.get('arms', {}).items()
                        if v['mean'] < scores['baseline']]
            yield dict(key=pid[:10] + '/' + r.name, lane=lane, issued=issue,
                       cohort=cohort(issue, stamp(proposal.get('proposed')), zero),
                       design=proposal.get('design'), source=order.get('source'),
                       start=start, end=end, ok=receipt.get('ok'), kit=bool(order.get('kit')),
                       interrupted=(r / 'interruption').exists(),
                       output=(receipt.get('usage') or {}).get('output_tokens'),
                       worker_s=receipt.get('seconds'), preflight=passed, n=pre.get('n'),
                       verified_minutes=round((passed-start)/60, 2) if passed >= start > 0 else None,
                       paired_at=comp.stat().st_mtime if comp.exists() else 0,
                       eligible=comparison.get('eligible'), dev_better=improved)


# Only controller-owned outputs. Never descend into workspaces or read model prompts.
SOURCES = ('projects/*/?????', 'projects/*/?????/audit', 'projects/*/?????/novelty',
           'projects/*/?????/credibility', 'projects/*/?????/impact',
           'scheduler/subtasks/*/*/*/*', 'scheduler/scouts/*', 'scheduler/reviews/*',
           'scheduler/design/*', 'scheduler/directions/*', 'scheduler/calibration/*',
           'scheduler/trials/*/*/[AB]/*/*', 'intake/*/review*')


def native_usage(f, resume, last):
    with f.open('rb') as stream:
        first = stream.readline(4096)
        stream.seek(max(0, f.stat().st_size - 2048))
        tail = stream.read().splitlines()
    if not tail or b'turn.completed' not in tail[-1]:
        return None
    try:
        thread = json.loads(first)['thread_id']
        usage = json.loads(tail[-1])['usage']
        now = (usage['input_tokens'], usage.get('cached_input_tokens', 0), usage['output_tokens'])
    except (ValueError, KeyError):
        return None
    prev = last.get(thread)
    last[thread] = now
    if resume and not prev:
        return None
    raw, cache, out = (a-b for a, b in zip(now, prev or (0, 0, 0)))
    return (raw-cache, cache, out) if raw >= cache >= 0 and out >= 0 else None


def metering(since, lanes):
    files = []
    for pattern in SOURCES:
        for d in STATE.glob(pattern):
            receipt = d / 'receipt.json'
            f = receipt if receipt.exists() else d / 'events.jsonl'
            if f.is_file():
                files.append((f.stat().st_mtime, f))
    last = {}
    for when, f in sorted(files):
        d = f.parent
        if when < since and d.parent != SCHED / 'reviews':
            continue
        route = read(d / 'model-route.json')
        if f.name == 'receipt.json':
            rec = read(f)
            u = rec.get('usage') or {}
            values = (u['input_tokens'] + u.get('cache_creation_input_tokens', 0),
                      u.get('cache_read_input_tokens', 0), u['output_tokens']) if (
                          'input_tokens' in u and 'output_tokens' in u) else None
            model = ','.join(rec.get('returned') or []) or route.get('model', 'unknown')
        elif route.get('backend') == 'codex':
            native = read(d / 'native-turn.json')
            values = native_usage(f, native.get('mode') == 'resume', last)
            model = route['model']
        else:
            continue
        if when >= since:
            lane = route.get('lane') or next((lanes[x] for x in d.parts if x in lanes), 'shared')
            yield when, lane, model, values


def ledger():
    unique = {}
    for line in (OUT / 'evidence.jsonl').read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            unique[row['id']] = row
    records = [r for r in unique.values() if r['kind'] != 'withdrawn']
    for row in records:
        if not row.get('evidence') or not row.get('scope'):
            raise ValueError('Missing source or scope for ' + row['id'])
    return records


def summarize(start, stop, rounds, meters, designs, evidence):
    def within(t):
        return start <= t < stop

    counts = defaultdict(Counter)
    tokens = defaultdict(lambda: defaultdict(Counter))
    for t, lane, model, values in meters:
        if within(t):
            c = tokens[lane][model]
            if values is None:
                c['unresolved'] += 1
            else:
                c.update(receipts=1, fresh=values[0], cached=values[1], output=values[2])
    kits = []
    completed = {}
    for r in rounds:
        c = counts[r['lane']]
        if within(r['start']):
            c['started'] += 1
        if within(r['issued']):
            c['issued'] += 1
            if not r['end'] or r['end'] >= stop:
                c['pending'] += 1
        if within(r['end']):
            completed[r['key']] = r
            c['closed'] += 1
            c[r['cohort']] += 1
            if 0 < r['issued'] < start:
                c['carry_in'] += 1
            if r['interrupted'] or r['ok'] is False:
                c['failed_or_interrupted'] += 1
            elif r['ok'] is not True:
                c['unconfirmed'] += 1
        if within(r['preflight']):
            c['verified_kit'] += 1
            if r['verified_minutes'] is not None:
                kits.append(r['verified_minutes'])
        if within(r['paired_at']):
            c['scored_pair' if r['eligible'] is True else 'unscored_pair'] += 1
            if r['eligible'] is True and r['dev_better']:
                c['dev_better_pair'] += 1
    reviewed, direct, external = set(), {}, {}
    covered, analogues = set(), set()
    for e in evidence:
        if not within(stamp(e['at'])):
            continue
        counts[e['lane']]['evidence_' + e['kind']] += 1
        if e.get('reviewed'):
            reviewed.add(e['key'])
        if e['kind'] == 'work':
            h = e['human']
            if h['type'] == 'matched' and h.get('source') and h.get('active_minutes'):
                direct[e['id']] = median(h['active_minutes'])
                covered.add(e['key'])
            elif h['type'] == 'analogy' and h.get('source'):
                external[e['id']] = h['minutes']
                analogues.add(e['key'])
    def coverage(keys):
        found = keys & completed.keys()
        return dict(rounds=len(found), round_output_tokens=sum(completed[k]['output'] or 0 for k in found))

    return dict(start=iso(start), end=iso(stop), hours=round((stop-start)/3600, 3),
                fields=Counter(x.get('field','legacy') for x in designs if within(stamp(x['at']))),
                lanes=counts, tokens=tokens, closed=len(completed),
                reviewed=len(reviewed & completed.keys()), kit_minutes=sorted(kits),
                matched_minutes=direct, external_scenarios_minutes=external,
                matched_coverage=coverage(covered), analogue_coverage=coverage(analogues),
                matched_human_hours_per_elapsed_hour=(
                    round(sum(direct.values()) * 60 / (stop-start), 3) if direct else None))


def snapshot(zero):
    now = time.time()
    since = min(zero - DAY, now - 2*DAY)
    projects = json.loads(subprocess.check_output([ROOT / 'pipeline/control', 'projects', '--all'], cwd=ROOT))
    lanes = {Path(v['folder']).name: v['lane'] for v in projects}
    assert len({p[:10] for p in lanes}) == len(lanes)
    rounds = sorted(collect_rounds(projects, since, zero), key=lambda x: x['start'])
    meters = list(metering(since, lanes))
    evidence = ledger()
    designs = [read(f) for f in SCHED.glob('design/*/accepted.json')]
    days = int((now-zero)//DAY)
    spans = dict(pre24=(zero-DAY, zero), post=(zero, now),
                 last6=(max(zero, now-PERIOD), now), last24=(max(zero, now-DAY), now),
                 preceding=(max(zero, now-2*DAY), max(zero, now-DAY)))
    if days:
        spans['full_day'] = (zero + (days-1)*DAY, zero + days*DAY)
    windows = {name: summarize(a, b, rounds, meters, designs, evidence)
               for name, (a, b) in spans.items() if b > a}
    record = dict(asof=iso(now), quota=read(SCHED/'status.json').get('quota'),
                  windows=windows, open=[r['key'] for r in rounds if not r['end']])
    history = 'window-%06d' % ((now-zero)//PERIOD)
    files = [('latest', dict(record, rounds=rounds))]
    if not (OUT / (history + '.json')).exists():
        files.append((history, record))
    for name, obj in files:
        tmp = OUT / (name + '.tmp')
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
        tmp.replace(OUT / (name + '.json'))
    print(json.dumps(dict(at=iso(now), open=record['open'], last6=windows['last6']),
                     ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--observe', action='store_true')
    loop = parser.parse_args().observe
    os.umask(0o077)
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        zero = watch_start()
    except ValueError as exc:
        parser.error(str(exc))
    (OUT / 'evidence.jsonl').touch(exist_ok=True)
    if loop:
        guard = (OUT / '.observer').open('a')
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    while True:
        try:
            with (OUT / '.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                snapshot(zero)
        except Exception:
            if not loop:
                raise
            traceback.print_exc()
        if not loop:
            break
        time.sleep(PERIOD - (time.time() - zero) % PERIOD + 5)


if __name__ == '__main__':
    main()
