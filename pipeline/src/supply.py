"""Per-track inventory from the same actions used to dispatch. No mutable second queue."""
import priorities as p

def inventory(tracks,cap):
 result={}
 for code,lane in p.LANES.items():
  counts=tracks.get(lane,{})
  active=sum(counts.get(k,0) for k in ('running','trial','preflight'))
  queued=counts.get('execute',0)
  pending=counts.get('review',0)+counts.get('reconsider',0)
  # One runnable order is the next main experiment if nothing is running.
  spare=max(0,queued-int(not active))
  missing=max(0,cap['standby_per_track']-spare+int(not active and not queued))
  if not cap.get('pure_parallel' if lane==p.PURE else 'research_parallel',1):state='disabled'
  elif not missing:state='covered'
  elif pending:state='review_first'
  elif not (queued or active):state='empty'
  else:state='low'
  result[code]=dict(lane=lane,active=active,running=counts.get('running',0),queued=queued,
                    spare=spare,pending=pending,missing=missing,state=state)
 return result

def target(needs):
 return 'refill/'+','.join(k+'='+v['state'] for k,v in sorted(needs.items()))

def eligible(code,state,log,ts,cap):
 if code not in p.LANES or state not in ('low','empty'):return False
 for e in reversed(log):
  name=e.get('target','')
  if e['job']!='design' or not name.startswith('refill/'):continue
  kinds=dict(t.split('=',1) for t in name[7:].split(',') if '=' in t)
  if code not in kinds:continue
  # A first actual outage can interrupt a prior low-inventory cooldown.
  if state=='empty' and kinds[code]=='low':continue
  if ts-e['time']<cap['refill_'+state+'_seconds']:return False
 return True

def admit(target,log,ts,cap):
 tokens=target[7:].split(',')
 if not tokens or any(t.count('=')!=1 for t in tokens):return False
 return all(eligible(*t.split('='),log,ts,cap) for t in tokens)

def due(inventory,log,ts,cap):
 return {code:v for code,v in inventory.items() if eligible(code,v['state'],log,ts,cap)}
