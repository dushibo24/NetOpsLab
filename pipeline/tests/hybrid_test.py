import unittest, tempfile, json, time
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import hybrid_ops as h, hybrid_manager as b, hybrid_cc
class Budget(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory()
  self.addCleanup(t.cleanup)
  p=Path(t.name)
  cfg=h.limits()
  m=patch.multiple(h,H=p,LOG=p/'launches.jsonl',P=p,STOP=p/'PAUSE')
  m.start();self.addCleanup(m.stop)
  (p/'DEPLOYED').touch()
  (p/'hybrid_policy.json').write_text(json.dumps(cfg))
 def test_required_claude(self):
  for role in ['research','scout','calibration']:
   self.assertEqual(hybrid_cc.route(role,'kimi'),'deepseek-public')
  rec=dict(ok=True,returned=['deepseek-flash'],version='2.1.358 (Claude Code)')
  self.assertTrue(hybrid_cc.confirmed('deepseek-public',rec))
  self.assertFalse(hybrid_cc.confirmed('deepseek-public',dict(rec,version='Codex')))
  self.assertFalse(hybrid_cc.confirmed('deepseek-public',dict(rec,returned=['deepseek-pro'])))
  with self.assertRaises(ValueError):hybrid_cc.route('critique','codex')
 def meter(self,**kw):
  ts=time.time()
  q=dict(at=ts,initial=69,used=69,start=ts,reset=ts+6*86400,blocked=False)
  q.update(kw)
  h.put(h.H/'quota.json',q)
  return q
 def test_race(self):
  self.meter()
  with ThreadPoolExecutor(10) as pool:
   runs=list(pool.map(lambda _:h.reserve('design','test'),range(16)))
  self.assertEqual(sum(runs),1)
  self.assertFalse(h.reserve('jury','a'))
  for role in ('a','b','c'):
   self.meter()
   self.assertTrue(h.reserve('jury',role))
  self.assertEqual(len(h.history()),4)
 def test_removed_caps(self):
  self.meter()
  ts=time.time()
  rows=[dict(job='jury',time=ts-1000)]*30
  self.assertTrue(h.allowed(rows,'design',ts,h.limits()))
  self.assertTrue(h.allowed(rows,'jury',ts,h.limits()))
 def test_meter_conditions(self):
  for case,expected in [({},'normal'),(dict(used=70),'ahead'),(dict(used=99),'hold'),
                        (dict(used=68),'catch_up'),(dict(blocked=True),'hold'),
                        (dict(error='timeout'),'unknown'),(dict(at=time.time()-400),'unknown'),
                        (dict(reset=time.time()-60),'unknown')]:
   q=self.meter(**case)
   self.assertEqual(h.meter.pace(q,time.time(),h.limits())['state'],expected)
   self.assertTrue(h.allowed([],'research',time.time(),h.limits()))
   self.assertEqual(h.allowed([],'jury',time.time(),h.limits()),expected in ('normal','catch_up'))
 def test_priority(self):
  ts=time.time()
  self.meter(used=70,start=ts-6000)
  self.assertFalse(h.reserve('design','test'))
  self.assertTrue(h.reserve('jury','test'))
 def test_new_week(self):
  ts=time.time()
  self.meter(used=99,reset=ts-1)
  with patch.object(h.meter.subprocess,'run') as run:
   run.return_value.stdout=json.dumps(dict(at=ts,used=1,reset=ts+604799,blocked=False))
   q=h.meter.refresh(h.H,False)
  self.assertEqual(q['initial'],1)
  self.assertTrue(h.reserve('jury','new'))
 def test_early_budget_repaid_without_another_reset(self):
  t=time.time()
  cap=dict(h.limits(),astra_target_percent=99,astra_frontload_pp=12)
  def at(day,used,**kw):
   q=dict(at=t,initial=0,used=used,start=t-day*86400,reset=t+(7-day)*86400,blocked=False)
   return h.meter.pace(dict(q,**kw),t,cap)
  self.assertEqual(at(0,0)['planned_pct'],0)
  self.assertEqual(at(2,28)['advance_pp'],12)
  self.assertEqual(at(2,28)['state'],'catch_up')
  self.assertEqual(at(2,41)['state'],'jury_only')
  self.assertEqual(at(2,41,blocked=True)['state'],'hold')
  self.assertEqual(at(2,2,at=t-400)['state'],'unknown')
  self.assertEqual(at(6.999,99)['state'],'hold')
  curve=[at(i/24,0)['planned_pct'] for i in range(168)]
  self.assertEqual(sorted(curve),curve)
  self.assertLess(curve[-1],99)
  self.assertLess(at(6.999,98)['advance_pp'],.01)
  self.meter(start=t-2*86400,reset=t+5*86400,initial=0,used=31)
  self.assertTrue(h.allowed([],'lead',t+1,cap))
  self.assertFalse(h.allowed([],'lead',t+1,dict(cap,astra_frontload_pp=0)))
  self.assertFalse(h.allowed([{'job':'lead','time':t+.5}],'method',t+1,cap))
  h.STOP.touch()
  self.assertFalse(h.reserve('lead','paused'))
 def test_expiry_jitter_is_not_a_reset(self):
  t=time.time()
  self.meter(start=t-9000,initial=1,used=3,reset=t+560000)
  with patch.object(h.meter.subprocess,'run') as run:
   for delta in (1,-1,0):
    run.return_value.stdout=json.dumps(dict(at=t,used=4,reset=t+560000+delta,blocked=False))
    q=h.meter.refresh(h.H,False,force=True)
    self.assertEqual((q['initial'],q['start'],q['used']),(1,t-9000,4))
   run.return_value.stdout=json.dumps(dict(at=t,used=0,reset=t+604800,blocked=False))
   q=h.meter.refresh(h.H,False,force=True)
   self.assertEqual((q['initial'],q['start']),(0,t))
 def test_extra_decision_needs_capacity(self):
  for mode in ('normal','catch_up'):
   self.assertTrue(b.decision_room(mode,0,False))
   self.assertFalse(b.decision_room(mode,1,False))
   self.assertEqual(b.decision_room(mode,1,True),mode=='catch_up')
   self.assertFalse(b.decision_room(mode,2,True))
 def test_error(self):
  with patch.object(h.meter.subprocess,'run',side_effect=TimeoutError):
   q=h.meter.refresh(h.H,False)
  self.assertFalse(h.reserve('jury','bad'))
  self.assertTrue(h.reserve('research','x'))
 def test_two_windows(self):
  ts=time.time()
  w=dict(windowDurationMins=10080,usedPercent=69,resetsAt=ts+300)
  r=dict(limitId='codex',primary=dict(w,windowDurationMins=300,usedPercent=100),secondary=w)
  q=h.meter.extract(dict(rateLimits=r),ts)
  self.assertEqual(q['used'],69)
  self.assertTrue(q['blocked'])
 def test_legacy(self):
  (h.P/'DEPLOYED').write_text('traffic-switch')
  self.assertFalse(h.reserve('research','d'))
  (h.P/'DEPLOYED').unlink()
  self.assertFalse(h.reserve('design','batch'))
 def test_pause(self):
  h.STOP.touch()
  self.assertFalse(h.reserve('research','d'))
  self.assertFalse(h.reserve('jury','d'))
 def test_invalid(self):
  with self.assertRaises(ValueError):h.reserve('unknown','test')
 def test_scout(self):
  with patch.object(h,'cc',side_effect=TimeoutError) as cc:
   with self.assertRaises(TimeoutError):h.collect('ml')
   self.assertEqual(cc.call_args.args[3],'deepseek-public')
   self.assertEqual(len(h.history()),1)
 def test_order_required(self):
  r=h.H/'project'/'00003'
  r.mkdir(parents=True)
  (r/'sealed').touch()
  (r/'response.txt').write_text('REVIEW\nreport')
  row=(r.parent,{},r,b.m.stage(r))
  self.assertEqual(row[3],'await_astra')
  (r/'audit').mkdir()
  (r/'audit/response.txt').write_text('PASS')
  self.assertEqual(list(b.candidates([row])),[])
  self.assertEqual(b.orders.queued([row]),[row])
  b.orders.issue(r.parent,r,'reproduce the specified measurement','astra')
  self.assertEqual(list(b.candidates([row])),[row])
  self.assertFalse(b.orders.queued([row]))
  self.assertFalse(b.orders.assignment(r.parent,r.parent/'00004'))
  self.assertFalse(b.orders.ready((*row[:3],'running')))
  self.assertFalse(b.orders.ready((*row[:3],'technical')))
 def test_unlimited(self):
  ts=time.time();self.meter()
  for job in ('research','scout','review'):
   self.assertTrue(h.allowed([dict(job=job,time=ts-200)]*1000,job,time.time(),h.limits()))
  self.assertIn('checkpoint',hybrid_cc.progress(300))
  with patch.object(h,'ask',return_value='ok') as a:
   h.cc('research',h.H,'p','deepseek-public')
   self.assertNotIn('timeout',a.call_args.args[2])
 def test_lease(self):
  r=h.H/'round';r.mkdir()
  h.put(r/'admission.json',dict(mode='execution',expires=time.time()+1,started=time.time()-10000))
  with b.m.lease(r):self.assertGreater(h.load(r/'admission.json')['expires'],time.time()+200)
  (r/'sealed').touch()
  self.assertFalse(b.m.renew(r))
 def test_partial(self):
  a=h.H/'00001';b=h.H/'00002';a.mkdir()
  self.assertEqual(hybrid_cc.carry(a),'')
  with self.assertRaises(ValueError):hybrid_cc.checkpoint(a,'')
  hybrid_cc.checkpoint(a,'temporary progress from measurements')
  self.assertEqual(hybrid_cc.carry(b),'')
  (a/'interruption').touch()
  self.assertIn('temporary progress',hybrid_cc.carry(b))
  self.assertFalse((a/'response.txt').exists())
  (a/'response.txt').write_text('CONTINUE')
  self.assertEqual(hybrid_cc.carry(b),'')
 def test_checkpoint_and_submission(self):
  import io,os,sys,tool,tools
  from contextlib import chdir,redirect_stdout
  from unittest.mock import Mock
  r=h.H/'00001';r.mkdir()
  proc=Mock()
  proc.stdin=io.StringIO()
  calls=[dict(call=dict(name='run',arguments={'command':'unit-test'}))]*299
  calls.append(dict(call=dict(name='checkpoint',arguments={'note':'measurements saved locally'})))
  calls.append(dict(ok=True,returned=['deepseek-flash'],version='2.1.358 (Claude Code)',answer='CONTINUE\nnew measurements'))
  proc.stdout=[json.dumps(x) for x in calls]
  with chdir(r),redirect_stdout(io.StringIO()),patch.object(sys,'stdin',io.StringIO('experiment')),patch.object(tools,'setup'),patch.object(tool,'handle',return_value='exit 0 ok'),patch.object(hybrid_cc.sp,'Popen',return_value=proc):
   hybrid_cc.main('research','deepseek-public',2700)
  parts=[json.loads(v) for v in proc.stdin.getvalue().splitlines()]
  self.assertIn('checkpoint',[x['name'] for x in parts[0]['tools']])
  self.assertIsNone(parts[0]['turns'])
  self.assertIsNone(parts[0]['timeout'])
  self.assertIn('checkpoint',parts[-1]['content'][0]['text'])
  self.assertEqual((r/'progress.txt').read_text(),'measurements saved locally')
  self.assertEqual((r/'response.txt').read_text(),'CONTINUE\nnew measurements')
 def test_review_and_return(self):
  import flash_orders as o
  d=h.H/('a'*64);r=d/'00001';r.mkdir(parents=True)
  (r/'response.txt').write_text('REVIEW\npaired results')
  (r/'sealed').touch()
  row=(d,{'problem':'p','area':'ml','scope':'traffic-ml-v1'},r,b.m.stage(r))
  self.meter()
  reply=json.dumps({'a'*10:dict(decision='RUN',assessment='check group split',task='rerun the frozen paired test with an independent split')})
  with patch.object(o,'P',h.H),patch.object(o,'ask',return_value=reply):
   o.review(o.queued([row]))
   self.assertEqual(o.ready(row)['assessment'],'check group split')
   self.assertEqual(h.history()[0]['job'],'review')
   self.assertFalse(o.queued([row]))
   self.assertFalse((r/'novelty/result.json').exists())
 def test_hold_not_dispatched(self):
  import flash_orders as o
  d=h.H/'project';r=d/'00001';r.mkdir(parents=True)
  (r/'sealed').touch()
  row=(d,{},r,'await_astra')
  o.issue(d,r,'','astra','data unavailable','HOLD')
  self.assertFalse(o.ready(row))
  self.assertFalse(o.queued([row]))
 def test_no_key_in_text(self):
  self.assertNotIn('abcde',hybrid_cc.safe('sk-abcdeabcdeabcde'))
  self.assertNotIn('/root/',hybrid_cc.safe('/root/test/example'))
if __name__=='__main__':unittest.main()
