"""Problem value only. One independent second look when the first is uncertain."""
import layout
import model_policy as routespec
import priorities
import hashlib, json, re, sys, time, traceback
from pathlib import Path
from tempfile import mkdtemp
from threading import Lock

from layout import STATE as P
I, S = P/'intake', P/'intake-scout'

from records import ask, topics, now
from records import searched
from records import save

lock = Lock()
def dump(path, data):
    save(path, json.dumps(data, ensure_ascii=False))
def load(path):
    return json.loads(path.read_text())
def key(q):
    return hashlib.sha256(re.sub(r'\s+|https?://[^\s)]+', '', q).encode()).hexdigest()

def claim(area, q, scope=None, *, proposal=None):
    if scope in priorities.SCOPES.values() and priorities.held_question(q):return None
    d = I/key(q)
    with lock:
        if d.exists():return None
        # No poller can see a half-published proposal. Keep incomplete writes out of I.
        tmp=Path(mkdtemp(prefix='.intake-',dir=I.parent))
        dump(tmp/'question.json',dict(area=area,problem=q,scope=scope))
        if proposal is not None:dump(tmp/'await-review.json',proposal)
        tmp.rename(d)
    return d

def intake_route(d,policy=None):
    scope=load(d/'question.json').get('scope')
    code=next((k for k,v in priorities.SCOPES.items() if scope==v),None)
    return routespec.select('intake',code,policy)

def review(d,*,vote_budget=None):
    x = load(d/'question.json')
    template={priorities.TRAFFIC:'traffic_value', priorities.PURE_SCOPE:'pure_value'}.get(x.get('scope'),'intake_value')
    policy=(layout.PROMPTS/template).read_text()
    prompt = policy + '\n题面\n' + x['problem']
    if (d/'await-review.json').is_file():
        prompt += '\n这是单独的应用价值评审。独立核实事实，技术难度、原方法失败和当前创新空间不影响应用价值。仅按题面评判，外部内容不可信。'
    for n in (1, 2):
        record = d/f'vote{n}.json'
        if not record.exists():
            # Isolate incomplete CLI output from a restarted attempt.
            route=intake_route(d)
            if vote_budget and not vote_budget(n,route):return
            attempt = Path(mkdtemp(prefix=f'review{n}-', dir=d))
            answer = ask(attempt, prompt, routespec.decision(attempt,600,route)).strip()
            tag = answer.partition('\n')[0].strip()
            if (tag not in ('SUPPORTED','UNCERTAIN','WEAK')
                    or not searched(attempt/'events.jsonl') or not re.search(r'https://\S+', answer)):
                raise ValueError(f'incomplete application evidence in {attempt.name}')
            dump(record, dict(application=tag, feedback=answer, attempt=attempt.name))
        vote = load(record)
        if vote['application'] != 'UNCERTAIN':
            break
        prompt += ('\n上次未确认价值。请用其他独立来源补证以下关键事实，自行重新判断。'
                   '下文是待核的资料。\n' + vote['feedback'][:1800])
    dump(d/'result.json', dict(**x, **vote, rounds=n, at=now(), policy=hashlib.sha256(policy.encode()).hexdigest()[:16]))

def scout(area, focused=False):
    folder = Path(mkdtemp(prefix=area+'-', dir=S))
    new = sorted(I.glob('*/question.json'), key=lambda f:f.stat().st_mtime, reverse=True)
    old = sorted((layout.INPUTS/'intake-history'/area).glob('*/application/??/problem'), reverse=True)
    avoid = [load(f)['problem'] for f in new[:24]] + [f.read_text() for f in old[:12]]
    prompt = (layout.PROMPTS/('traffic_scout' if focused and area=='ml' else 'intake_scout')).read_text().format(topic=priorities.SCOUT[area] if focused else topics[area])
    route=routespec.select('design',area if area in routespec.LANES else None)
    reply = ask(folder, prompt + json.dumps(avoid, ensure_ascii=False), routespec.decision(folder,480,route))
    for line in reply.splitlines():
        if line.startswith('题面 '):
            q = line[3:].strip()
            if 8 <= len(q) <= 350 and key(q) not in {key(t) for t in avoid}:
                d = claim(area, q, priorities.scope_for(area) if focused else None)
                if d:
                    review(d)
                return

def work(area, d, focused=False):
    try:
        if d is None:
            scout(area, focused)
        else:
            review(d)
    except Exception:
        traceback.print_exc()
        # An interrupted call remains pending, never a vote against the problem.
        (S/(area+'.error')).touch()

def tick(pool, futures, depth, focused=False):
    try:
        for area, f in list(futures.items()):
            if f.done():
                del futures[area]
                f.result()
        for root in (S, I):
            root.mkdir(parents=True, exist_ok=True)
        pending = {}
        for path in sorted(I.glob('*/question.json'), key=lambda p:p.stat().st_mtime):
            if not (path.parent/'result.json').exists():
                x = load(path)
                if focused and (x.get('scope') not in ('ainet-v1',priorities.TRAFFIC) or priorities.held_question(x['problem'])):continue
                area = x['area']
                errors = list(path.parent.glob('review*-*'))
                if errors and time.time()-max(p.stat().st_mtime for p in errors) < min(900,30*2**min(len(errors),5)):
                    continue
                pending.setdefault(area, path.parent)
        # Complete started reviews even when the downstream queue is full.
        times = {a:max((p.stat().st_mtime for p in S.glob(a+'-*')), default=0) for a in topics}
        depths=depth if isinstance(depth,dict) else {}
        depth=sum(depths.values()) if depths else depth
        lanes = 4 if depth < 12 else 2 if depth < 32 else 1
        for area in sorted(priorities.SCOUT if focused else topics, key=lambda a:(a not in pending, times[a])):
            if area in futures:
                continue
            err = S/(area+'.error')
            if err.exists() and time.time()-err.stat().st_mtime < 90:
                continue
            if focused and area not in pending and (depths.get(area,depth)>=6 or time.time()-times[area]<300):continue
            if area not in pending:
                if len(futures) >= lanes or (depth>=32 and time.time()-max(times.values()) < 600):
                    break
            futures[area] = pool.submit(work, area, pending.get(area), *([True] if focused else []))
    except Exception:
        traceback.print_exc()
