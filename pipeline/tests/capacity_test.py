"""Exercise scheduling without starting any model, GPU or live trial."""
from pathlib import Path
import unittest,tempfile,contextlib
from unittest.mock import patch
import hybrid_manager as b,hybrid_ops as h,tools,trial,priorities as p,workflow as w
from ledger import put

class Seats(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  self.p=Path(tmp.name)
  self.enterContext(patch.object(h,'H',self.p/'scheduler'))
  self.cap=dict(h.limits(),research_parallel=8,pure_parallel=1,trial_parallel=2,total_parallel=11)
 def row(self,i,lane='ml',active=True):
  d=self.p/('%064x'%i);r=d/'00001'
  x=dict(area='ml' if lane=='ml' else 'llm',scope=p.SCOPES[lane])
  put(r/'assignment.json',dict(task='running'))
  if not active:
   (r/'sealed').touch()
   b.orders.issue(d,r,'research task', 'hybrid/reviews/123')
  return d,x,r,'running' if active else 'await_astra'
 def test_first_coverage_then_replication(self):
  active=[self.row(1),self.row(2),self.row(3,'llm')]
  old=self.row(4,'llm',False);rep=self.row(5,'ml',False);gap=self.row(6,'scale',False)
  file=trial.folder(rep[0],rep[2])/'comparison.json'
  scores=dict(baseline=.02,arms=dict(A=dict(mean=.01),B=dict(mean=.025)))
  for eligible,expected in [(True,[gap,rep,old]),(False,[gap,old,rep])]:
   put(file,dict(eligible=eligible,scores=scores))
   self.assertEqual(list(b.order(active+[old,rep,gap],[],{})),expected)
  scores['arms']['A']['mean']=.02
  put(file,dict(eligible=True,scores=scores))
  self.assertFalse(b.replication(rep,b.orders.ready(rep)))
  self.assertTrue(b.replication(rep,dict(priority='replication')))
  self.assertFalse(b.replication(rep,dict(priority='replication',kit=dict(id=1))))
 def test_pressure_then_branch_admission(self):
  c=self.p/'fixture';row=self.row(22)
  for k in trial.ARMS:put(c/k/'plan.json',dict(mechanism=k,task=k))
  jobs={}
  def submit(key,*_):jobs[key]=True
  with patch.object(trial,'state',return_value='ready'):
   for free,expected in [(0,0),(1,1),(1,2),(2,2)]:
    _,listing,_,n=trial.schedule([(c,row)],jobs,submit,self.cap,free)
    self.assertEqual((len(jobs),n),(expected,expected))
 def test_no_task_count_gate(self):
  plan=[w.Route(self.row(i),'running') for i in range(32)]
  self.assertFalse(w.inspect(plan,{},h.limits())['issues'])
 def test_gpu_lock_independent_of_cpu_admission(self):
  with patch.object(tools.gate,'take_compute',return_value=False),patch.object(tools.time,'sleep'):
   with tools.resource('run',dict(gpu=True)) as ok:self.assertTrue(ok)
   with tools.slot(attempts=1) as ok:self.assertFalse(ok)
 def test_wait_before_execution_only(self):
  self.enterContext(patch.object(tools,'P',self.p))
  h.H.mkdir(exist_ok=True)
  self.enterContext(patch.object(h,'STOP',h.H/'PAUSE_RESEARCH'))
  r=self.p/'projects'/('f'*64)/'00001'
  order=dict(project=r.parent.name,decision='RUN',task='original')
  put(r/'admission.json',dict(mode='execution'))
  self.enterContext(patch.object(tools,'verify'))
  self.enterContext(patch.object(tools.gate,'tool_block',return_value=''))
  wait=r/'cpu-wait.json'
  for stop in ('resume','pause','changed','expired'):
   put(r/'assignment.json',order)
   def interrupt(_):
    self.assertTrue(wait.exists())
    if stop=='pause':h.STOP.touch()
    if stop=='changed':put(r/'assignment.json',dict(order,task='new'))
    if stop=='expired':raise ValueError('inactive')
   with patch.object(tools.time,'sleep',side_effect=interrupt),patch.object(tools.gate,'take_compute',side_effect=[False,True]) as gate:
    try:
     with tools.admission(r,'run',dict(seconds=10),self.p) as ok:
      self.assertEqual(ok,stop=='resume')
     self.assertNotEqual(stop,'expired')
    except ValueError:
     self.assertEqual(stop,'expired')
    self.assertFalse(wait.exists())
    self.assertEqual(gate.call_count,2 if stop=='resume' else 1)
   h.STOP.unlink(missing_ok=True)
