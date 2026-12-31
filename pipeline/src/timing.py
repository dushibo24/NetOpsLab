"""Observe developer wall time without authorizing work or reading experiment outputs."""
from collections import Counter
from datetime import datetime
import json, time
from ledger import load

def stamp(value):
 try:return datetime.fromisoformat(value).timestamp()
 except (TypeError,ValueError,OverflowError):return None

def elapsed(r,start,end):
 # A request and its result span one serial tool call. Nested exit events are not additional work.
 c=Counter(wall_s=max(0,end-start))
 active=None
 def charge(stop):
  name,t=active
  bucket={'run':'run_s','fetch':'fetch_s','flash_agent':'agent_s'}.get(name,'other_tools_s')
  c[bucket]+=max(0,min(end,stop)-max(start,t))
 try:
  with (r/'actions.jsonl').open(errors='replace') as log:
   for line in log:
    try:x=json.loads(line)
    except ValueError:continue
    if not isinstance(x,dict):continue
    t=stamp(x.get('at'))
    if t is None:continue
    event=x.get('event')
    if event=='request':
     active=x.get('tool'),t
    elif event in ('result','error') and active and active[0]==x.get('tool'):
     charge(t)
     if start<=t<end and event=='error' and active[0]=='fetch':c['fetch_errors']+=1
     active=None
    elif event=='exit' and x.get('reason')=='wall timeout' and start<=t<end:c['run_timeouts']+=1
  if active:charge(end)
 except OSError:c['no_log']+=1
 return c

def previous(r):
 if not r or not (r/'sealed').exists():return {}
 start=load(r/'admission.json').get('started')
 if not isinstance(start,(int,float)):return {}
 return {k:round(v,1) for k,v in elapsed(r,start,(r/'sealed').stat().st_mtime).items()}

def backlog(rows,cfg,ts):
 import flash_orders,priorities
 out={}
 for row in rows:
  d,x,r,s=row
  a=flash_orders.ready(row)
  issued=stamp(a.get('at'))
  if issued is None:continue
  lane=priorities.track(d,x,cfg)
  info=out.setdefault(lane,dict(queued=0,kits=0,oldest_min=0))
  info['queued']+=1
  info['kits']+=int(bool(a.get('kit')))
  info['oldest_min']=max(info['oldest_min'],int((ts-issued)/60))
 return out

def comparisons(root,project,start,end):
 # Include all frozen attempts, including failures and pending cases. The
 # comparison write time includes replay, unlike its payload's start time.
 out={}
 for path in (root/'trials'/project).glob('*/case.json'):
  case=load(path);frozen=stamp(case.get('at'))
  if frozen is None or frozen>=end:continue
  f=path.parent/'comparison.json'
  done=f.stat().st_mtime if f.is_file() else None
  if done and done<start:continue
  row=out.setdefault(case.get('scorer','unknown'),Counter())
  if frozen>=start:row['frozen']+=1
  if not done or done>=end:row['pending']+=1
  elif load(f).get('eligible') is True:
   row['scored']+=1
   row['scored_elapsed_s']+=round(done-frozen,1)
  else:row['unscored']+=1
 return out

def report(start,end):
 import manager as m,priorities,workflow,hybrid_ops
 from statistics import median
 cfg=priorities.plan()
 agg={};scores={}
 for v in workflow.routes(m.selected(m.rows())):
  d,x,_,_=v.row
  lane=priorities.track(d,x,cfg)
  for scorer,vals in comparisons(hybrid_ops.H,d.name,start,end).items():
   scores.setdefault(lane,{}).setdefault(scorer,Counter()).update(vals)
  counts,waits=agg.setdefault(lane,(Counter(),[]))
  for r in m.rounds(d):
   a=load(r/'admission.json')
   if a.get('mode')!='execution':continue
   t=a['started']
   sealed=r/'sealed'
   done=sealed.stat().st_mtime if sealed.exists() else None
   kit=load(r/'preflight.json')
   if start<=(stamp(kit.get('at')) or 0)<end:
    counts['preflight_'+str(kit.get('status'))]+=1
   if t>=end or (done and done<start):continue
   counts.update(elapsed(r,max(start,t),min(end,done or end)))
   if t>=start:
    counts['starts']+=1
    issue=stamp(load(r/'assignment.json').get('at'))
    if issue and issue<=t:waits.append(t-issue)
   if done and done<end:
    counts['sealed']+=1
    if (r/'response.txt').is_file() and load(r/'receipt.json').get('ok'):counts['reports']+=1
   else:counts['in_flight']+=1
 out={}
 for lane,(tot,wait) in agg.items():
  out[lane]={k:round(v,1) for k,v in tot.items()}
  out[lane]['started_wait_median_s']=round(median(wait),1) if wait else None
 return dict(start=start,end=end,tracks=out,independent_pairs=scores)

if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser()
 p.add_argument('--hours',type=float,default=6)
 p.add_argument('--end',type=float,default=time.time())
 a=p.parse_args()
 if not 0<a.hours<=168 or not 0<a.end<=time.time()+1:p.error('expected 0 < hours <= 168 and past end in Unix seconds')
 print(json.dumps(report(a.end-a.hours*3600,a.end),ensure_ascii=False,indent=2))
