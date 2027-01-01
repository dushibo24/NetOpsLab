"""Read the Codex weekly meter. Only persist aggregate counters and timing."""
import json, time, subprocess, signal, os, sys
from ledger import load,put,P
WEEK=604800
def extract(reply,ts):
 r=(reply.get('rateLimitsByLimitId') or {}).get('codex') or reply['rateLimits']
 if r.get('limitId')!='codex':raise ValueError('unexpected meter')
 windows=[r[k] for k in ('primary','secondary') if r.get(k)]
 w,=[v for v in windows if v['windowDurationMins']==10080]
 used,reset=w['usedPercent'],w['resetsAt']
 if not (0<=used<=100 and ts<reset<=ts+WEEK+60):raise ValueError('invalid meter')
 return dict(at=ts,used=used,reset=reset,blocked=any(v['usedPercent']>=100 for v in windows) or reply.get('ordinaryUsageAllowed') is False)
def read_live():
 # A separate process bounds time spent in the CLI even if the pipe never responds.
 with subprocess.Popen(['/usr/bin/codex','app-server','--listen','stdio://'],stdin=-1,stdout=-1,stderr=-3,text=True) as p:
  def rpc(method,i=None,params=None):
   msg=dict(method=method)
   if i:msg.update(id=i,params=params or {})
   print(json.dumps(msg),file=p.stdin,flush=True)
   if i:
    for line in p.stdout:
     result=json.loads(line)
     if result.get('id')==i:return result['result']
    raise EOFError()
  def timeout(*args):raise TimeoutError()
  try:
   signal.signal(signal.SIGALRM,timeout);signal.alarm(14)
   rpc('initialize',1,dict(clientInfo=dict(name='netops_budget',title='NetOps budget',version='1.0')))
   rpc('initialized')
   return extract(rpc('account/rateLimits/read',2),time.time())
  finally:
   signal.alarm(0)
   p.terminate()
   try:p.wait(2)
   except subprocess.TimeoutExpired:p.kill()
def refresh(folder,draining,force=False):
 file=folder/'quota.json'
 old=load(file)
 if not force and 0<=time.time()-old.get('checked',0)<180 and (old.get('error') or old.get('reset',0)>time.time()):return old
 try:
  res=subprocess.run([sys.executable,'-B',__file__],capture_output=True,timeout=22,check=True)
  q=json.loads(res.stdout)
  # The service can round a single expiry to adjacent seconds. Keep the
  # spending origin, but always enforce the most recent expiry and usage.
  same=(old.get('reset',0)>q['at'] and abs(old['reset']-q['reset'])<=60
        and q['used']>=old['initial'])
  if same and not (old.get('draining') and not draining):
   q.update(start=old['start'],initial=old['initial'])
  else:
   q.update(start=q['at'],initial=q['used'])
  q.update(draining=draining,checked=time.time())
  with (folder/'meter.jsonl').open('a') as out:print(json.dumps(q),file=out)
 except Exception as e:
  q=dict(old,checked=time.time(),error=type(e).__name__)
 put(file,q)
 return q
def pace(q,ts,cfg):
 if q.get('error') or not 0<=ts-q.get('at',0)<360 or q.get('reset',0)<=ts:
  return dict(state='unknown')
 target=cfg['astra_target_percent']
 left=q['reset']-ts
 planned=q['initial']+(target-q['initial'])*(ts-q['start'])/(q['reset']-q['start'])
 # The advance peaks on day two and is fully repaid by expiry. Anchor
 # it to the actual meter window so restarts cannot stack advances.
 age=max(0,WEEK-left)
 # A meter first observed late in the week has no reliable early baseline.
 early_window=q['reset']-q['start']>=WEEK-86400
 extra=cfg.get('astra_frontload_pp',0)*min(age/172800,left/432000) if early_window else 0
 early=min(target,target*age/WEEK+extra)
 advance=min(extra,max(0,early-planned))
 credit=planned+advance-q['used']
 state=('hold' if q['blocked'] or q['used']>=target else
        'ahead' if credit<-.85 else 'jury_only' if credit<-.5 else
        'catch_up' if credit>=.5 or left<6*3600 else 'normal')
 return dict(state=state,remaining=100-q['used'],reset=q['reset'],asof=q['at'],
             planned_pct=round(planned+advance,3),advance_pp=round(advance,3),
             daily_pp=round(max(0,target-q['used'])*86400/left,3),credit_pp=round(credit,3))
if __name__=='__main__':print(json.dumps(read_live()))
