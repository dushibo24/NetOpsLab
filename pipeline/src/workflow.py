"""One route per in-scope project. No model calls or device operations here."""
import model_policy as routespec
import collections,os,fcntl,time,json,re,supply
from dataclasses import dataclass
import manager as m,flash_orders as orders,hybrid_ops as h,trial,trial_platform,reconsider
from ledger import load,read,save,put,now,key

OWNERS={'execute':'Flash','running':'Flash','review':'Astra','reconsider':'Astra','legacy_review':'Astra',
 'preflight':'controller','trial':'trial scheduler','technical':'independent jury','impact':'independent jury',
 'ready':'human','refuted':'closed','hold':'waiting for new evidence','blocked':'controller','expired':'controller'}
DECISIONS=('review','reconsider','legacy_review')
@dataclass(frozen=True)
class Route:
 row:tuple
 action:str
 reason:str=''
 @property
 def name(self):return self.row[0].name
 def as_dict(self):
  d,x,r,s=self.row
  return dict(project=d.name,after=orders.after(r),stage=s,action=self.action,owner=OWNERS[self.action],reason=self.reason)

def approved(d,r,order):
 # Controller-generated resumption may continue only the same authorized task.
 source=order.get('source','')
 if source=='resume-transport':
  if not r:return False
  prior=load(r/'assignment.json')
  if (prior.get('source')=='resume-transport' or prior.get('decision')!='RUN' or
      prior.get('project')!=d.name or not prior.get('task') or not order['task'].endswith(prior['task'])):return False
  source=prior.get('source','')
 if not isinstance(source,str) or not re.fullmatch('hybrid/reviews/[0-9]+',source):return False
 dest=h.H/'reviews'/source.split('/')[-1]/'accepted.json'
 return d.name[:10] in load(dest).get('projects',[])

def resolve(row,records=None):
 d,x,r,s=row
 def out(action,reason=''):return Route(row,action,reason)
 if s=='running' and not r:return out('blocked','missing running record')
 if s=='invalid':return out('blocked','invalid jury decision')
 order=orders.assignment(d,r)
 if orders.file(d,r).exists() and not order:return out('blocked','invalid order identity')
 if r and not (r/'sealed').exists():
  if order:return out('blocked','unsealed round has next order')
  if s=='retry':return out('expired','lease expired, verify worker lock')
  if s!='running':return out('blocked','unsealed inactive round')
  if (r/'assignment.json').is_file():
   a=load(r/'assignment.json')
   if (a.get('project')!=d.name or a.get('after')!=f'{int(r.name)-1:05d}' or a.get('decision')!='RUN'
       or not routespec.valid_worker(load(r/'admission.json'))):return out('blocked','running assignment mismatch')
  return out('running')
 if s=='running':return out('blocked','round changed, refresh snapshot')
 if r:
  c=trial.folder(d,r)
  live=(c/'case.json').exists() and not (c/'comparison.json').exists()
  if live and order:return out('blocked','open trial conflicts with next order')
  if s in ('technical','impact','ready','refuted'):
   if order or live:return out('blocked','formal stage conflicts with active work')
   if s!='refuted' and read(r/'response.txt').strip().splitlines()[:1]!=['SUBMIT']:return out('blocked','non-submission at jury')
   if s in ('impact','ready') and any(m.result(r,k)!='PASS' for k in ('novelty','credibility')):return out('blocked','technical gates incomplete')
   if s=='ready' and m.result(r,'impact')!='PASS':return out('blocked','impact gate incomplete')
   return out(s)
  if live:return out('trial')
 if order:
  if order.get('decision')=='RUN' and order.get('task','').strip() and order.get('at') and order.get('source'):
   if not approved(d,r,order):return out('blocked','missing research authorization')
   return out('execute')
  if order.get('decision')=='HOLD':
   if reconsider.current(row,order,records):return out('reconsider','new design after HOLD')
   return out('hold',order.get('task','')[:240] or order.get('assessment','')[:240])
  return out('blocked','invalid decision')
 if r and trial_platform.ready(row):return out('preflight')
 if r and load(r/'preflight.json').get('status')=='passed' and not (trial.folder(d,r)/'case.json').is_file():
  return out('blocked','missing frozen comparison')
 if s=='legacy':return out('legacy_review','sealed legacy progress, no jury vote')
 if s in ('waiting','retry','baseline','continue','await_astra','revise','resource','followup'):
  return out('review',s)
 return out('blocked','unknown stage '+s)

def routes(focus):
 records=list(reconsider.designs());out=[]
 for row in focus:
  try:
   d,x,_,_=row
   if x.get('application')!='SUPPORTED' or d.name!=key(x['problem']):
    out.append(Route(row,'blocked','invalid admission'))
   else:out.append(resolve(row,records))
  except (KeyError,TypeError,ValueError,OSError,AttributeError) as exc:
   out.append(Route(row,'blocked','invalid project record '+type(exc).__name__))
 return out

def queue(plan):
 # A historical handoff never displaces a current experiment. At most one per batch.
 regular=[p.row for p in plan if p.action in ('review','reconsider')]
 regular.sort(key=lambda v:(v[3]!='await_astra',v[2] is None,load(v[2]/'admission.json').get('started',0) if v[2] else 0))
 legacy=[p.row for p in plan if p.action=='legacy_review']
 legacy.sort(key=lambda v:((v[2]/'sealed').stat().st_mtime,v[0].name))
 return regular,legacy

def recover(r):
 # The lease alone does not prove a crash. An active worker holds the round lock.
 if not r or not (r/'admission.json').is_file() or (r/'sealed').exists():return False
 if load(r/'admission.json').get('mode')!='execution':return False
 with (r/'lock').open('a') as guard:
  try:fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return False
  if m.stage(r)!='retry' or (r/'sealed').exists():return False
  save(r/'lease_expired',now())
  if not (r/'interruption').exists():save(r/'interruption','Expired execution lease, no live worker. Review partial records.')
  save(r/'sealed',now())
  return True

def inspect(plan,cfg,cap):
 counts=collections.Counter(v.action for v in plan)
 lanes=collections.defaultdict(collections.Counter)
 issues=[];seen=set()
 for v in plan:
  d,x,r,s=v.row
  lane=m.priorities.track(d,x,cfg)
  if d.name in seen or not lane:issues.append([d.name,'invalid or duplicate scope'])
  seen.add(d.name);lanes[lane][v.action]+=1
  if v.action in ('blocked','expired'):issues.append([d.name,v.reason])
 return dict(at=now(),projects=len(plan),counts=dict(counts),tracks=dict(lanes),supply=supply.inventory(lanes,cap),issues=issues,
             projects_by_id={v.name:v.as_dict() for v in plan})

def record(plan,cfg,cap,roster=None):
 data=inspect(plan,cfg,cap)
 data['leads']=roster or {}
 if h.H==h.P/'scheduler' and h.P==routespec.STATE:
  import workspaces
  try:workspaces.validate(data)
  except (OSError,ValueError,KeyError) as exc:data['issues'].append(['workspaces',type(exc).__name__])
 policy=routespec.read()
 for code,item in data['leads'].items():
  entry=data['projects_by_id'].get(item['project'])
  if entry and entry['action']=='review':
   entry['owner']='Claude Code lead' if routespec.select('lead',code,policy)['backend']=='claude' else 'Astra lead'
  if entry:
   import delegation
   d,_,r,_=next(v.row for v in plan if v.name==item['project'])
   entry['native']=bool(load(h.H/'native'/d.name/'session.json').get('thread'))
   entry['pending_flash']=len(delegation.pending(d,r))
   if entry['pending_flash']:entry['waiting_for']='Flash'
 for v in plan:
  if v.action in DECISIONS and v.name in data['projects_by_id']:
   entry=data['projects_by_id'][v.name]
   if entry['owner']=='Astra' and routespec.select('review',routespec.lane(*v.row[:2]),policy)['backend']=='claude':
    entry['owner']='Claude Code'
 last=load(h.H/'workflow.json').get('projects_by_id',{})
 changes=[]
 for name,v in data['projects_by_id'].items():
  old=last.get(name,{})
  if (old.get('action'),old.get('after'))!=(v['action'],v['after']):
   changes.append(dict(at=data['at'],project=name,after=v['after'],before=old.get('action'),action=v['action']))
 for name in last.keys()-data['projects_by_id'].keys():
  changes.append(dict(at=data['at'],project=name,before=last[name]['action'],action='out_of_scope'))
 if changes:
  with (h.H/'transitions.jsonl').open('a') as f:
   for change in changes:print(json.dumps(change),file=f)
 # A diagram failure should be visible but cannot stop scheduling.
 try:
  import architecture
  architecture.live(h.H,data,cap)
 except Exception as exc:data['issues'].append(['diagram',type(exc).__name__])
 put(h.H/'workflow.json',data)
 return {k:v for k,v in data.items() if k!='projects_by_id'}

def check():
 cfg=m.priorities.plan();cap=h.limits();rows=m.rows()
 data=inspect(routes(m.selected(rows)),cfg,cap)
 status=load(h.H/'status.json');active=h.active()
 if active and (status.get('dispatcher')!='workflow' or not (h.H/'workflow.json').exists()):
  data['issues'].append(['dispatcher','unexpected version or missing plan'])
 if active and (not status or time.time()-(h.H/'status.json').stat().st_mtime>120):
  data['issues'].append(['dispatcher','missing heartbeat'])
 if active and h.meter.pace(load(h.H/'quota.json'),time.time(),cap)['state']=='unknown':
  data['issues'].append(['quota','stale or missing'])
 import architecture
 if not architecture.current():data['issues'].append(['diagram','review architecture.template.svg and run control diagram'])
 if active and status.get('dispatcher')=='workflow':
  chart=h.H/'architecture-live.svg'
  if not chart.exists() or time.time()-chart.stat().st_mtime>120:data['issues'].append(['diagram','stale live diagram'])
 data['dispatch_enabled']=active
 guard=load(h.H/'supervisor.json')
 if active and (time.time()-guard.get('at',0)>30 or guard.get('state')!='running'):
  data['issues'].append(['supervisor','missing heartbeat or restarting'])
 snapshots=load(h.H/'workflow.json')
 if active and status.get('workflow',{}).get('at')==snapshots.get('at') and snapshots:
  raw=collections.Counter(v['action'] for v in snapshots['projects_by_id'].values())
  if raw!=status['workflow']['counts'] or sum(raw.values())!=status['workflow']['projects']:
   data['issues'].append(['workflow','plan and dispatcher counts differ'])
  roster=snapshots.get('leads',{})
  data['leads']=roster
  focus=set()
  for code,item in roster.items():
   ident=item['project'];entry=snapshots['projects_by_id'].get(ident,{})
   if (ident in focus or entry.get('after')!=item['after'] or entry.get('action')!=item['action']
       or ident[:10] in status.get('review_batch',[]) or
       (entry.get('action')=='review' and entry.get('owner') not in ('Astra lead','Claude Code lead'))):
    data['issues'].append(['lead','inconsistent ownership',code])
   focus.add(ident)
  v=status.get('resources',{})
  if 'telemetry' in v.get('reasons',[]):data['issues'].append(['resources','missing telemetry'])
  if v.get('branch_starts',0)>v.get('launch_budget',0):data['issues'].append(['resources','invalid launch count'])
  if v.get('disk',{}).get('sample',{}).get('errors'):data['issues'].append(['resources','partial disk scan'])
 if (h.P/'config/ascend.json').exists():
  inventory=load(h.H/'accelerators.json')
  data['ascend']={k:v for k,v in inventory.items() if k!='cards'}
  data['ascend']['stale']=time.time()-inventory.get('at',0)>300
 data.pop('projects_by_id')
 print(json.dumps(data,ensure_ascii=False,indent=2))
 return int(bool(data['issues']))
if __name__=='__main__':raise SystemExit(check())
