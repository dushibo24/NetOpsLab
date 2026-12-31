"""Track what actually followed a dedicated decision, including former leads."""
from collections import Counter
import json
from ledger import J,load
import hybrid_ops as h, judgment

def report(root,projects,history):
 groups={};sources=set()
 for path in root.glob('reviews/*/lead.json'):
  info=load(path);pid=info['project'];a=path.parent
  group=groups.setdefault(pid,Counter())
  group['calls']+=1
  if (a/'native-turn.json').is_file():group['native_decisions']+=1
  if (a/'replay-turn.json').is_file():group['replay_decisions']+=1
  if (a/'delegated.json').is_file():group['waves']+=1
  result=load(a/'accepted.json')
  if pid not in result.get('notebooks',{}) or pid[:10] not in result.get('projects',[]):continue
  group['accepted']+=1
  sources.add((pid,'hybrid/reviews/'+a.name))
 roster=load(root/'leadership.json')
 for key,item in roster.items():
  groups.setdefault(item['project'],Counter())
 for pid,stats in groups.items():
  for path in (projects/pid).glob('[0-9]*/assignment.json'):
   r=path.parent;v=load(path)
   if (pid,v.get('source')) not in sources or v.get('project')!=pid:continue
   stats['started']+=1
   if not (r/'sealed').is_file():continue
   stats['sealed']+=1
   if v.get('priority')=='replication':stats['replication_reports']+=1
   if load(root/'trials'/pid/r.name/'comparison.json').get('eligible') is True:stats['paired']+=1
   if (r/'response.txt').is_file() and (r/'response.txt').read_text().strip().splitlines()[:1]==['SUBMIT']:stats['submitted']+=1
   if all(load(r/role/'result.json').get('decision')=='PASS' for role in ('novelty','credibility','impact')):stats['passed']+=1
  for entry in history:
   if entry['project']==pid[:10] and (pid,entry['source']) in sources and (entry.get('forecast') or {}).get('kind')=='method':
    stats['method_'+(entry.get('resolution') or {}).get('result','pending')]+=1
 status=load(root/'status.json')
 def counts(pid):
  n=load(root/'native'/pid/'session.json')
  outcomes=Counter(load(f).get('status') for f in (root/'subtasks'/pid).glob('*/*/*/result.json'))
  return dict(id=pid[:10],native=bool(n.get('thread')),lead_model=n.get('selection'),continuity=bool(n.get('thread')) and (root/'native'/pid/'verified').is_file(),
              returned=outcomes['returned'],failed=sum(outcomes.values())-outcomes['returned'],**{k:groups[pid][k] for k in ('native_decisions','replay_decisions','waves','calls','accepted','started','sealed','replication_reports','paired','submitted','passed','method_met','method_missed','method_unknown','method_pending')})
 assigned={x['project'] for x in roster.values()}
 return dict(at=status.get('at'),active_leads=status.get('active_leads',[]),
             current={k:dict(title=x['title'],since=x['since'],stage=x['action'],round=x['after'],**counts(x['project'])) for k,x in roster.items()},
             previous=[counts(pid) for pid in groups if pid not in assigned])

if __name__=='__main__':print(json.dumps(report(h.H,J,judgment.history()),indent=2,ensure_ascii=False))
