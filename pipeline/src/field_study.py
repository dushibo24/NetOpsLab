"""Long-lived research notes in the existing design ledger. No execution rights."""
import json
import time

import hybrid_ops as h
import model_policy as models
import priorities
from ledger import load, now, put, read

# Interests share five execution lanes, never a working directory or review thread.
FIELDS = {
    'recommendation': ('pure', '推荐与用户行为'),
    'distributed': ('scale', '分布式系统与 Network for AI'),
    'networks': ('llm', '网络运维与决策'),
    'language': ('pure', '语言模型、Agent 与其他机器学习'),
    'inference': ('gateway', '推理服务与网关'),
    'traffic': ('ml', '流量表征与学习'),
}


def choose(log, policy, family):
    # Count attempts too, so a broken endpoint cannot starve the other fields.
    last = {v['target']: v['time'] for v in log if v['job'] == 'design'}
    options = (k for k, (code, _) in FIELDS.items()
               if models.select('design', code, policy)['backend'] == family)
    return min(options, key=lambda k: last.get('study/'+k, 0), default=None)


def notebooks():
    import reconsider
    result = {k: [] for k in FIELDS}
    for batch, v in reconsider.designs():
        name = v.get('field')
        if name in result and len(result[name]) < 3 and v.get('note'):
            result[name].append(dict(v, batch=batch))
    return result


def status():
    return [dict(field=k, title=FIELDS[k][1], at=v[0]['at'] if v else None,
                 question=v[0]['question'] if v else '', batch=v[0]['batch'] if v else None)
            for k, v in notebooks().items()]


def context(field, rows, books):
    import direction, flash_orders, manager, reconsider
    code, title = FIELDS[field]
    history = books[field]
    own = []
    for entry in history:
        item = {k: entry.get(k) for k in ('at','question','note','follow','advice')}
        if entry.get('nomination'):
            vote = load(h.P/'intake'/entry['nomination']/'result.json')
            item.update(application=vote.get('application','pending'), feedback=vote.get('feedback','')[:1800])
        own.append(item)
    peers = {k: dict(question=v[0]['question'], note=v[0]['note'][:800], at=v[0]['at'])
             for k, v in books.items() if v and k != field}
    follow = history[0].get('follow') if history else None
    subjects, samples = {}, {}
    # A returned ID only selects within the controller's own filtered rows.
    # Never read a path supplied by a model.
    def ranking(row):
        d,x,r,s = row
        held = flash_orders.assignment(d,r).get('decision') == 'HOLD'
        interest = len(direction.features(title) & direction.features(x['problem']))
        if field == 'recommendation' and '推荐' in x['problem']:
            interest += 5
        if field == 'language' and '语言模型' in x['problem']:
            interest += 5
        return (d.name == follow, interest, not held, x.get('created',0))
    for d,x,r,s in sorted(rows, key=ranking, reverse=True):
        if not r or s in ('ready','refuted','technical','impact'):
            continue
        order = flash_orders.assignment(d,r)
        if order.get('decision') == 'HOLD' and not reconsider.eligible((d,x,r,s),order):
            continue
        tag = d.name[:10]
        reports = []
        for old in reversed(manager.rounds(d)):
            if not (old/'sealed').is_file():
                continue
            report = read(old/'response.txt')
            if not report:
                continue
            reports.append(dict(round=old.name, report=report[:4200], evidence=read(old/'evidence.md')[:1800],
                                interrupted=(old/'interruption').exists(), receipt=load(old/'receipt.json').get('status')))
            if len(reports) >= (3 if d.name == follow else 1):
                break
        if not reports:
            continue
        subjects[tag] = [d.name, reports[0]['round']]
        samples[tag] = dict(problem=x['problem'], application=x.get('feedback','')[:1500], reports=reports,
                            assessment=order.get('assessment','')[:900], decision=order.get('decision'),
                            reopen=order.get('task','')[:800] if order.get('decision') == 'HOLD' else '')
        if len(samples) == 4:
            break
    papers = sorted((h.H/'scouts').glob('*-'+code+'/done'))
    return subjects, dict(field=title, scope=priorities.GUIDE[priorities.LANES[code]], notebook=own,
                          peers=peers, catalog=direction.catalog(rows), samples=samples,
                          literature=read(papers[-1].parent/'response.txt')[:2200] if papers else '')


def pending(code):
    import direction
    return any(load(d/'await-review.json').get('lane') == code for d in direction.pending())


def study(field, family):
    import direction, intake, jury, layout, manager
    code, _ = FIELDS[field]
    binding = models.select('design', code)
    cap = h.limits()
    if not cap.get('field_study') or binding['backend'] != family:
        return
    target = 'study/'+field
    if not h.reserve('design', target, binding):
        return
    folder = h.H/'design'/str(time.time_ns())
    folder.mkdir(parents=True)
    cfg = priorities.plan()
    rows = [row for row in manager.selected(manager.rows())
            if priorities.track(*row[:2],cfg) == priorities.LANES[code]]
    subjects, data = context(field, rows, notebooks())
    data['can_nominate'] = not pending(code)
    prompt = read(layout.PROMPTS/'field_study') + json.dumps(data, ensure_ascii=False)
    answer = h.ask(folder, prompt, models.decision(folder, cap['astra_seconds'], binding))
    if not jury.searched(folder/'events.jsonl'):
        raise ValueError('missing field search evidence')
    x = json.loads(answer.strip().removeprefix('```json').removesuffix('```').strip())
    if not isinstance(x, dict) or not direction.text(x.get('question')) or 'https://' not in direction.text(x.get('note'),6000):
        raise ValueError('missing research note or public source')
    ids = {d.name[:10]: d.name for d,_,_,_ in rows}
    receipt = dict(field=field, target=target, at=now(), subjects=subjects, advice={}, proposed={},
                   question=direction.text(x['question'],500), note=direction.text(x['note'],6000),
                   follow=ids.get(direction.text(x.get('follow'),12)))
    advice = x.get('advice')
    if isinstance(advice,dict) and len(advice)==1:
        tag, text = next(iter(advice.items()))
        if tag in subjects and direction.text(text):
            receipt['advice'][tag] = direction.text(text,1500)
            # Evidence can precede an in-flight round. Deliver only at the
            # decision point observed at sampling, never on subsequent rounds.
            receipt['deliver_after'] = next(r.name for d,_,r,_ in rows if d.name == ids[tag])
            receipt['follow'] = receipt['follow'] or ids[tag]
    idea = x.get('nomination')
    if isinstance(idea,dict) and not receipt['advice'] and data['can_nominate'] and not pending(code):
        q = direction.text(idea.get('problem'),351)
        if (8 <= len(q) <= 350 and len(q.splitlines()) == 1 and 'https://' in q
                and 'https://' in direction.text(idea.get('basis'),1800)):
            candidate = intake.claim('ml' if code=='ml' else 'llm', q, priorities.scope_for(code),
                                     proposal=dict(proposed=now(),design=folder.name,lane=code))
            if candidate:
                receipt.update(nomination=candidate.name, proposed={code:1}, follow=receipt['follow'] or candidate.name)
    put(folder/'accepted.json',receipt)


if __name__ == '__main__':
    print(json.dumps(dict(enabled=bool(h.limits().get('field_study')), fields=notebooks()),ensure_ascii=False,indent=2))
