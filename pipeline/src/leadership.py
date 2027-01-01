"""One sustained research assignment per lane, with project-local, replayable evidence."""
import json,re,time,fcntl
from pathlib import Path
from contextlib import contextmanager,ExitStack
import hybrid_ops as h,priorities
from ledger import load,put,now,read

ACTIVE={'running','execute','review','trial','preflight','technical','impact','expired'}
GUIDE="""
你持续负责本题的科研判断。区分保住原问题和保住旧方法。自由查阅公开资料、推导、设计或否决路线。最值得解释的反常结果是什么？下一次测量能区分哪些解释，结果会改变什么决策？缺少有价值的动作时可暂停。related 是按实测假说与经验词组检索的其他项目线索，先核对适用条件，不得当成本题证据。
只决策本项目。关键先例给原文，批量查证与实现交 Flash。保留原目标、公平预算、强对照和正式三审。notebook 用短句写新增事实与轮次、改变判断的原因、下一项关键检验。无需重述完整历史。重要里程碑给 next_tests。
"""
NOMINATE="""
若已有实测证据表明某个项目值得连续专项攻关，可在该项目 JSON 中附 nominate 字符串，简述真实损失、强对照、可检验的技术空间和关键证据。仅已有实验的 RUN 或 FORK 可候选。不必凑数。提名不改变实验或评审授权。
"""

@contextmanager
def exclusive(rows):
 # A late batch result and a newly promoted PI can never issue competing orders.
 with ExitStack() as stack:
  for d in sorted({row[0] for row in rows}):
   folder=h.H/'ownership';folder.mkdir(parents=True,exist_ok=True)
   f=stack.enter_context((folder/(d.name+'.lock')).open('a'))
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:
    yield False;return
  yield True

def select(plan,cfg):
 seeds=load(h.P/'config/lead_projects.json')
 previous=load(h.H/'leadership.json')
 roster={}
 for code,lane in priorities.LANES.items():
  candidates={v.name:v for v in plan if v.action in ACTIVE and priorities.track(*v.row[:2],cfg)==lane}
  old=previous.get(code,{})
  choices=[old,*seeds.get(code,[])]
  for ident in candidates:
   proposal=load(h.H/'nominations'/ident/'candidate.json')
   if proposal.get('project')==ident and re.fullmatch('[0-9]+',str(proposal.get('review',''))):
    receipt=load(h.H/'reviews'/str(proposal['review'])/'accepted.json')
    if ident in receipt.get('nominations',{}) and ident[:10] in receipt.get('projects',[]):choices.append(proposal)
  for item in choices:
   ident=item.get('project')
   if ident not in candidates:continue
   route=candidates[ident]
   roster[code]=dict(project=ident,title=item['title'],why=item['why'],since=item.get('since') or now(),
                      action=route.action,after=route.as_dict()['after'])
   break
 if previous!=roster:put(h.H/'leadership.json',roster)
 return roster

def split(pending,roster):
 ids={x['project'] for x in roster.values()}
 return ([v for v in pending if v.name in ids],[v for v in pending if v.name not in ids])

def next_lead(waiting,jobs,log,ts):
 last={v['target'].split('/')[0]:v['time'] for v in log if v['job']=='lead'}
 allowed=[p for p in waiting if 'lead/'+p.name not in jobs and ts-last.get(p.name[:10],0)>90]
 return min(allowed,key=lambda p:(last.get(p.name[:10],0),p.name),default=None)

def history(d,r):
 # Reconstruct from immutable rounds and accepted review receipts. Never ingest another
 # project's model transcript or a draft that did not result in a valid authorization.
 import manager as m,flash_orders as orders,trial
 records=[]
 for old in m.rounds(d):
  if not r or old.name>=r.name or not (old/'sealed').is_file():continue
  x=orders.assignment(d,old)
  note=''
  source=x.get('source','')
  if re.fullmatch('hybrid/reviews/[0-9]+',source):
   acc=load(h.H/'reviews'/source.split('/')[-1]/'accepted.json')
   if d.name[:10] in acc.get('projects',[]):note=acc.get('notebooks',{}).get(d.name,'')
  rec=dict(round=old.name,decision=x.get('decision'),assessment=x.get('assessment','')[:950],
           findings=read(old/'response.txt')[:800],notebook=note)
  comp=load(trial.folder(d,old)/'comparison.json')
  if comp:rec.update(scored=comp.get('eligible'),metrics=str(comp.get('scores'))[:950])
  records.append(rec)
 # All decisions stay on disk. Carry the original anchor, old technical milestones
 # and recent evidence in a bounded prompt, without privileging positive results.
 selected=[];space=36000
 for rec in reversed(records):
  if len(selected)>=4:rec['notebook']=rec['notebook'][:1100]
  n=len(json.dumps(rec,ensure_ascii=False))
  if n<=space:selected.append(rec);space-=n
 return dict(rounds=len(records),first=records[0] if records and records[0] not in selected else None,
             recent=selected[::-1])

def enrich(row,item,data):
 d,x,r,s=row
 if item['project']!=d.name:raise ValueError('wrong lead')
 data['focus']=dict(title=item['title'],why=item['why'],since=item['since'])
 data['project_history']=history(d,r)
 if r:
  for key,file in [('report','response.txt'),('evidence','evidence.md'),('progress','progress.txt'),('audit','audit/response.txt')]:
   raw=read(r/file)
   data[key]=raw if len(raw)<=34000 else raw[:24000]+'\n[节选]\n'+raw[-10000:]
  data.pop('report_end',None)

def save_review(folder,accepted,judgments,notes,candidates,directions=None):
 put(folder/'accepted.json',dict(at=now(),projects=accepted,judgments=judgments,
                                notebooks=notes,nominations=candidates,directions=directions or {}))
 for ident,v in candidates.items():
  put(h.H/'nominations'/ident/'candidate.json',v)

def document(d,x,r,v,folder,item,notes,candidates):
 if item:
  note=v.get('notebook')
  note=note.strip() if isinstance(note,str) else ''
  notes[d.name]=(note or v['assessment'])[:5500]
 elif r and v.get('decision') in ('RUN','FORK') and isinstance(v.get('nominate'),str) and v['nominate'].strip():
  candidates[d.name]=dict(project=d.name,review=folder.name,title=x['problem'][:16],why=v['nominate'][:900])

def turn(mode,ongoing,contested,last):
 if mode not in ('catch_up','normal') or (ongoing and mode!='catch_up'):return False
 return ongoing or not contested or last!='lead'

def priority(rows,leads,running,cfg,replication,ready):
 # Keep coverage and independent reproduction ahead of research priority.
 active={priorities.track(d,x,cfg) for d,x,r,s in running}
 def rank(row):
  d,x,r,s=row
  return (priorities.track(d,x,cfg) in active,not replication(row,ready(row)),d.name not in leads)
 # Preserve the original interleaving: one candidate per uncovered lane first.
 first=set();front=[];rest=[]
 for row in rows:
  lane=priorities.track(*row[:2],cfg)
  if lane not in first|active:first.add(lane);front.append(row)
  else:rest.append(row)
 return sorted(front,key=rank)+sorted(rest,key=lambda row:rank(row)[1:])
