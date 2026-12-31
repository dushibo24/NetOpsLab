"""Replay state transitions using the actual scheduler with temporary ledgers and no live models."""
import fcntl,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import hybrid_manager as b,workflow as w,manager as m,hybrid_ops as h,flash_orders as o,trial
from ledger import load,put,save,key,read

class Lifecycle(unittest.TestCase):
 def setUp(self):
  self.enterContext(patch.object(b.gate,'snapshot',return_value=dict(launch_budget=3,reasons=[])))
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
  p=self.p=Path(t.name);cap=self.cap=h.limits()
  put(p/'hybrid_policy.json',cap);save(p/'DEPLOYED','')
  for mod in (b,m,h,o):self.enterContext(patch.object(mod,'P',p))
  for mod in (m,trial):self.enterContext(patch.object(mod,'J',p/'projects'))
  root=p/'scheduler';root.mkdir()
  self.enterContext(patch.multiple(h,H=root,LOG=root/'launches.jsonl',STOP=root/'pause'))
  self.enterContext(patch.object(b,'H',root))
  self.enterContext(patch.object(m.priorities,'plan',return_value={}))
  self.x=dict(area='ml',scope='traffic-ml-v1',problem='offline study',application='SUPPORTED',feedback='relevant')
  self.d=m.J/key(self.x['problem']);put(self.d/'item.json',self.x)
  self.r=self.d/'00001'
 def plan(self):
  return w.routes(m.selected(m.rows()))
 def state(self):
  self.assertEqual(len(self.plan()),1)
  return self.plan()[0].action
 def run_round(self):
  self.assertEqual(self.state(),'review')
  put(h.H/'reviews/101/accepted.json',dict(projects=[self.d.name[:10]]))
  o.issue(self.d,None,'fixed development task','hybrid/reviews/101')
  self.assertEqual(self.state(),'execute')
  with patch('research.workspace',return_value=dict(origin='fresh')):
   m.start(self.d,hybrid=True,order=o.assignment(self.d,None))
  self.assertEqual(self.state(),'running')
 def test_all_gates(self):
  self.run_round()
  r=self.r
  save(r/'sealed','done');save(r/'response.txt','SUBMIT\nclaim')
  self.assertEqual(self.state(),'review')
  put(r/'receipt.json',dict(ok=True,status='success',version='v (Claude Code)',returned=['deepseek-flash'],successful_runs=3))
  self.assertEqual(self.state(),'technical')
  for role,expected in [('novelty','technical'),('credibility','impact'),('impact','ready')]:
   put(r/role/'result.json',dict(decision='PASS'))
   self.assertEqual(self.state(),expected)
  put(r/'impact/result.json',dict(decision='REVISE'))
  self.assertEqual(self.state(),'review')
  put(r/'impact/result.json',dict(decision='STOP'))
  self.assertEqual(self.state(),'refuted')
 def test_old_non_submission(self):
  put(self.r/'admission.json',dict(model='gpt-6.3-astra'))
  save(self.r/'sealed','done');save(self.r/'response.txt','CONTINUE\nprogress')
  self.assertEqual(self.state(),'legacy_review')
  self.assertEqual(len(b.agenda(self.plan(),time.time(),self.cap,False)[2]),1)
  o.issue(self.d,self.r,'pause while awaiting evidence','manual',decision='HOLD')
  self.assertEqual(self.state(),'hold')
 def test_recover_never_steals(self):
  self.run_round()
  r=self.r;put(r/'admission.json',dict(load(r/'admission.json'),expires=1))
  self.assertEqual(self.state(),'expired')
  with (r/'lock').open('a') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX)
   self.assertFalse(w.recover(r))
  self.assertTrue(w.recover(r))
  self.assertFalse(w.recover(r))
  self.assertEqual(self.state(),'review')
 def test_exclusivity(self):
  self.run_round()
  save(self.r/'sealed','done');save(self.r/'response.txt','REVIEW')
  c=trial.folder(self.d,self.r)
  put(c/'case.json',dict(scorer='fixed'))
  self.assertEqual(self.state(),'trial')
  o.issue(self.d,self.r,'should not run','test')
  self.assertEqual(self.state(),'blocked')
  self.assertEqual(len(w.inspect(self.plan(),{},self.cap)['issues']),1)
 def test_history_and_scope(self):
  for _ in range(2):w.record(self.plan(),{},self.cap)
  self.assertEqual(len(read(h.H/'transitions.jsonl').splitlines()),1)
  put(self.d/'item.json',dict(self.x,scope='paused-by-user'))
  self.assertFalse(self.plan())
  w.record(self.plan(),{},self.cap)
  self.assertIn('out_of_scope',read(h.H/'transitions.jsonl'))
 def test_scheduler_roundtrip(self):
  pool=Mock();jobs={}
  with patch.object(h.meter,'refresh',return_value={}),patch.object(h,'allowed',side_effect=lambda l,k,t,c,*extra:k in ('research','review')),patch.object(b.shutil,'disk_usage',return_value=Mock(free=100*2**30)):
   b.cycle(pool,jobs)
   self.assertIs(pool.submit.call_args.args[0],o.review)
   rows=pool.submit.call_args.args[1]
   ans=json.dumps({self.d.name[:10]:dict(decision='RUN',task='test exact same public samples',assessment='defensible')})
   with patch.object(o,'ask',return_value=ans),patch.object(h,'reserve',return_value=True):o.review(rows)
   pool.reset_mock();b.cycle(pool,{})
   self.assertIs(pool.submit.call_args.args[0],b.start_one)
   self.assertEqual(load(h.H/'status.json')['workflow']['counts'],{'execute':1})
   self.assertIn('execute',read(self.p/'report.md'))
   # A scope change after enqueue must also stop the worker.
   put(self.d/'item.json',dict(self.x,scope='paused-by-user'))
   with patch.object(m,'start') as start:b.start_one(pool.submit.call_args.args[1]);start.assert_not_called()
 def test_no_self_authorization(self):
  o.issue(self.d,None,'I want to launch a job','flash')
  self.assertEqual(self.state(),'blocked')
 def test_wrong_project(self):
  o.issue(self.d,None,'scope mismatch','hybrid/reviews/333')
  put(h.H/'reviews/333/accepted.json',dict(projects=['unrelated']))
  self.assertEqual(self.state(),'blocked')
 def test_approval_state(self):
  self.run_round()
  save(self.r/'response.txt','SUBMIT\nclaims a breakthrough');save(self.r/'sealed','done')
  put(self.r/'receipt.json',dict(ok=True,status='success',version='x (Claude Code)',returned=['deepseek-pro'],successful_runs=3))
  self.assertEqual(self.state(),'review')
 def test_foreign_lease(self):
  self.run_round()
  put(self.r/'admission.json',dict(load(self.r/'admission.json'),expires=0))
  self.assertEqual(b.pending_starts(m.rows(),{self.d.name:None}),set())
  self.assertNotEqual(self.state(),'execute')
