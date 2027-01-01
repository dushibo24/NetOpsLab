"""Advisory research comparisons. Never write orders, votes or lead assignments."""
from collections import Counter
import hashlib
import json
import random
import re
import time
import hybrid_ops as h
import model_policy as models
import priorities
from ledger import load, read, put, now

URL = re.compile(r'https?://[^\s)）\]，。；]+')
CARD = ('beneficiary','difficulty','observation','contribution','rival','evidence','falsifier')
OPINION = ('claim','challenge','test','quote','reference')
STANCES = ('continue','redirect','separate','pause')
REPLIES = ('adopt','adapt','disagree','defer')


def text(v, limit=320):
    return v.strip()[:limit] if isinstance(v,str) else ''


def features(q):
    words = re.findall(r'[a-z0-9]+|[\u4e00-\u9fff]+', URL.sub(' ',q.lower()))
    return {w[i:i+2] for w in words for i in range(len(w)-1)} | {w for w in words if w.isascii()}


def memory(rows):
    """Include stopped and positive projects. Retrieval is not a duplicate verdict."""
    import flash_orders
    for d,x,r,_ in rows:
        order=flash_orders.assignment(d,r)
        q=x['problem']
        yield dict(id=d.name[:10],question=q[:400],links=sorted(set(URL.findall(q))),
                   decision=order.get('decision',''),lesson=text(order.get('assessment'),400),
                   reopen=text(order.get('task'),600) if order.get('decision')=='HOLD' else '')


def related(question, records, exclude=''):
    tokens=features(question)
    sources=set(URL.findall(question))
    candidates=[]
    for item in records:
        if item['id']==exclude:continue
        shared=sorted(sources.intersection(item['links']))
        other=features(item['question'])
        score=2*len(tokens & other)/max(1,len(tokens)+len(other))
        if shared or score>=0.30:
            candidates.append((bool(shared),score,dict(item,shared=shared,match="共同公开来源" if shared else "仅文字相似")))
    return [v for _,_,v in sorted(candidates,key=lambda a:a[:2],reverse=True)[:3]]


def active_memory():
    import manager
    return list(memory(manager.selected(manager.rows())))


def catalog(rows):
    # Compact index for ideation. Full stop/restart conditions go to the matched project.
    return [dict(id=v['id'],q=v['question'][:86],state=v['decision'],why=v['reopen'][-95:])
            for v in memory(rows)]


def pending():
    return sorted((f.parent for f in (h.P/'intake').glob('*/await-review.json')
                   if not (f.parent/'result.json').exists()),
                  key=lambda p:(p/'await-review.json').stat().st_mtime)


def history():
    for path in sorted((h.H/'reviews').glob('[0-9]*/accepted.json')):
        if not path.parent.name.isdigit():continue
        receipt=load(path)
        for pid,record in receipt.get('directions',{}).items():
            if (re.fullmatch('[0-9a-f]{64}',pid) and pid[:10] in receipt.get('projects',[])
                and isinstance(record,dict) and re.fullmatch('[0-9]{5,}',str(record.get('after','')))):
                yield path.parent.name,pid,record


def register():
    first={}
    last={}
    for _,pid,record in history():
        if record.get('thesis'):first.setdefault(pid,record['thesis'])
        last[pid]={k:v for k,v in record.items() if k!='issued_order'}
    return first,last


def evidence(r):
    """Bound input to measurement excerpts. Do not include recommendations or prior votes."""
    # Split rather than rewrite so a quotation remains searchable in its original file.
    cuts=re.compile(r'第[一二三四五六七八九十百零两\d]+轮|\b(?:round\s*|[rv]|raw|freeze)\d+\b|'
                    r'\b[a-f0-9]{10,}\b|\S+\.(?:md|py|json|csv|zip)\b|[。；]',re.I)
    parts=[]
    for name in ('response.txt','evidence.md'):
        rows=[]
        for line in read(r/name).splitlines():
            if re.search(r'建议|请示|待审|投入|负责人|下轮|下一|重启|工单|推荐|Astra|Flash|'
                         r'\b(?:RUN|HOLD|FORK|SUBMIT|DELEGATE)\b|/(?:root|home|mnt|var)/|'
                         r'SHA256|manifest|材料 |wall.clock|token.成本|轮次',line,re.I):continue
            for chunk in cuts.split(line):
                value=chunk.strip()[:440]
                if len(value)>=8 and re.search(r'\d',value):rows.append(value)
        parts.append('\n'.join(dict.fromkeys(rows)))
    return '\n'.join(v for v in (parts[0][:2600],parts[1][:1200]) if v)


def fingerprint(question,excerpt):
    return hashlib.sha256(json.dumps([question,excerpt],ensure_ascii=False).encode()).hexdigest()


def opinions():
    for f in sorted((h.H/'directions').glob('[0-9]*/accepted.json'),reverse=True):
        v=load(f)
        if f.parent.name.isdigit() and v.get('id')==f.parent.name:yield v


def latest():
    result={}
    for v in opinions():
        for pid,item in v['items'].items():
            result.setdefault(pid,dict(item,id=v['id'],at=v['at'],comparison=v['comparison']))
    return result


def valid(r):
    return bool(r and (r/'sealed').is_file() and not (r/'interruption').exists()
                and load(r/'receipt.json').get('status')=='success'
                and read(r/'response.txt').strip().splitlines()[:1]==['REVIEW'])


def context(d,x,r,records,advice,index):
    thesis,last=(part.get(d.name,{}) for part in index)
    ctx=dict(original=x['problem'],thesis=thesis,last=last)
    if not thesis or not r or advice:
        ctx['precedents']=related(x['problem'],records,d.name[:10])
    if advice and valid(r) and advice['after']==r.name and advice['digest']==fingerprint(x['problem'],evidence(r)):
        ctx['independent']=advice
    return ctx


def record(value,ctx,order):
    """Retain disagreement too. Missing fields cannot manufacture adoption or invalidate orders."""
    raw=value.get('direction')
    if not isinstance(raw,dict):raw={}
    data=dict(after=order['after'])
    card=raw.get('thesis')
    if not ctx['thesis'] and isinstance(card,dict) and all(text(card.get(k)) for k in CARD):
        data['thesis']={k:text(card[k]) for k in CARD}
    if raw.get('stance') in STANCES and text(raw.get('reason')):
        data.update(stance=raw['stance'],reason=text(raw['reason'],550))
    if ctx.get('precedents'):data['retrieved']=[v['id'] for v in ctx['precedents']]
    if 'independent' in ctx:
        data['seen']=ctx['independent']['id']
        data['issued_order']={k:order[k] for k in ('at','decision','task','source')}
        if raw.get('reply') in REPLIES and text(raw.get('effect')):
            data.update(reply=raw['reply'],effect=text(raw['effect'],450))
    return data


def choose(pending_rows,lanes,leads,policy,family,log,ts,cap):
    """One optional comparison after regular decisions. Never wait for advice to issue work."""
    gap=cap['direction_every']
    if not gap:return
    recent=[v for v in log if v['job'] in h.ASTRA and v.get('backend','codex')==family]
    attempts=[i for i,v in enumerate(recent) if v.get('target','').startswith('direction/')]
    if attempts:
        i=attempts[-1]
        if len(recent)-i<gap and ts-recent[i]['time']<7200:return
    seen=latest()
    changes=None
    eligible=[]
    for p in pending_rows:
        d,x,r,s=p.row
        if p.action!='review' or s!='await_astra' or not valid(r):continue
        code=lanes[p.name]
        route=models.select('review',code,policy)
        if route['backend']!=family:continue
        old=seen.get(p.name)
        if old:
            age=int(r.name)-int(old['after'])
            if age<=0:continue
            if changes is None:changes=register()[1]
            last=changes.get(d.name,{})
            pivot=last.get('stance') in ('redirect','separate') and last['after']>=old['after']
            if not pivot:
                if age<cap['direction_rounds']:continue
                comparison=load(h.H/'trials'/d.name/r.name/'comparison.json')
                if comparison.get('eligible') is not True:continue
        excerpt=evidence(r)
        if not excerpt:continue
        eligible.append((old['at'] if old else '',p.name not in leads,(r/'sealed').stat().st_mtime,
                         code,route,(d,x,r,excerpt)))
    if not eligible:return
    eligible.sort(key=lambda a:a[:3])
    _,_,_,code,route,_=eligible[0]
    return route,[a[-1] for a in eligible if a[3]==code][:4]


def compare(route,batch):
    import flash_orders
    # Ephemeral review role, separate path from both PI threads and formal jury records.
    batch=list(batch)
    random.SystemRandom().shuffle(batch)
    cases={chr(65+i):dict(question=x['problem'],observations=e) for i,(d,x,r,e) in enumerate(batch)}
    target='direction/'+route['lane']+'/'+','.join(d.name[:10] for d,_,_,_ in batch)
    if route['role']!='review' or not 1<=len(batch)<=4:raise ValueError('expected review cohort')
    if any(models.lane(d,x)!=route['lane'] or load(d/'item.json')!=x or not valid(r)
           or flash_orders.assignment(d,r) or evidence(r)!=e for d,x,r,e in batch):return
    if not h.reserve('review',target,route):return
    ident=str(time.time_ns())
    folder=h.H/'directions'/ident
    folder.mkdir(parents=True)
    put(folder/'inputs.json',{k:dict(project=d.name,after=r.name) for k,(d,x,r,e) in zip(cases,batch)})
    start=time.monotonic()
    try:
        assess(folder,ident,route,cases,batch)
    except Exception as exc:
        put(folder/'timing.json',dict(seconds=round(time.monotonic()-start,3),error=type(exc).__name__))
        raise
    put(folder/'timing.json',dict(seconds=round(time.monotonic()-start,3)))


def assess(folder,ident,route,cases,batch):
    import jury,manager,flash_orders,layout
    prompt=read(layout.PROMPTS/'direction_compare')+'\n'+json.dumps(cases,ensure_ascii=False)
    answer=h.ask(folder,prompt,models.decision(folder,h.limits()['astra_seconds'],route))
    value=json.loads(answer.strip().removeprefix('```json').removesuffix('```').strip())
    if not jury.searched(folder/'events.jsonl') or not isinstance(value,dict):raise ValueError('missing direction evidence')
    results=value.get('items')
    order=value.get('order')
    if (not isinstance(results,dict) or set(results)!=set(cases) or not isinstance(order,list)
        or sorted(order)!=sorted(cases) or not text(value.get('comparison'))):raise ValueError('incomplete comparison')
    items={}
    for label,(d,x,r,e) in zip(cases,batch):
        row=results[label]
        if not isinstance(row,dict) or not all(text(row.get(k)) for k in OPINION):raise ValueError('incomplete opinion')
        if (row.get('stance') not in STANCES or not row['reference'].startswith('https://') or not URL.fullmatch(row['reference']) or
            not 8<=len(row['quote'].strip())<=180 or not re.search(r'\d',row['quote']) or
            not any(row['quote'] in line for line in e.splitlines())):raise ValueError('unverified direction excerpt')
        if ((manager.rounds(d) or [None])[-1]!=r or load(d/'item.json')!=x or not valid(r)
            or flash_orders.assignment(d,r) or manager.stage(r)!='await_astra' or evidence(r)!=e or models.lane(d,x)!=route['lane']):
            put(folder/'stale.json',dict(at=now()))
            return
        items[d.name]=dict(after=r.name,digest=fingerprint(x['problem'],e),label=label,rank=order.index(label)+1,
                           size=len(batch),stance=row['stance'],**{k:text(row[k],600) for k in OPINION})
    put(folder/'accepted.json',dict(id=ident,at=now(),lane=route['lane'],comparison=text(value['comparison'],700),items=items))


def summary(detailed=False):
    reports=list(opinions())
    answered=Counter()
    observed=set()
    measured=Counter()
    stances=Counter()
    projects=set()
    anchored=set()
    details=[]
    for source,pid,item in history():
        projects.add(pid)
        if item.get('thesis'):anchored.add(pid)
        stances[item.get('stance','missing')]+=1
        if not item.get('seen'):continue
        observed.add((item['seen'],pid))
        answered[item.get('reply','missing')]+=1
        order=item.get('issued_order',{})
        same=order.get('source')=='hybrid/reviews/'+source
        decision=order.get('decision','missing') if same else 'missing'
        measured[decision]+=1
        if detailed:
            details.append(dict(project=pid[:10],review=source,opinion=item['seen'],
                                after=item['after'],reply=item.get('reply'),effect=item.get('effect'),
                                decision=decision,task=text(order.get('task'),500) if same else ''))
    attempts=sum(1 for f in (h.H/'directions').glob('[0-9]*/inputs.json'))
    stale=sum(1 for f in (h.H/'directions').glob('[0-9]*/stale.json'))
    elapsed=[load(f) for f in (h.H/'directions').glob('[0-9]*/timing.json')]
    out=dict(attempts=attempts,stale=stale,failures=sum(bool(v.get('error')) for v in elapsed),
             seconds=round(sum(v.get('seconds',0) for v in elapsed),3),comparisons=len(reports),opinions=sum(len(v['items']) for v in reports),
             seen=len(observed),responses=dict(answered),orders=dict(measured),pending_intake=len(pending()),
             projects=len(projects),anchored=len(anchored),stances=dict(stances))
    if detailed:
        import judgment
        outcomes={(v['project'],v['source']):v.get('resolution') for v in judgment.history()}
        for detail in details:
            resolution=outcomes.get((detail['project'],'hybrid/reviews/'+detail['review']))
            detail['next_test']=(resolution or {}).get('result','unavailable')
        out['first_ten']=details[:10]
        out['recent_responses']=details[10:][-10:]
    return out


if __name__=='__main__':
    print(json.dumps(dict(summary=summary(True),recent=next(opinions(),None)),ensure_ascii=False,indent=2))
