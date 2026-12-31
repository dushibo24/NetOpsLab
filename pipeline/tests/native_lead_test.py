import unittest,tempfile,json,uuid,time
from pathlib import Path
from unittest.mock import patch,Mock
import native_lead as n,hybrid_ops as h,delegation as de,flash_orders as o,leadership,workflow_test
from ledger import load,save,put,read

class Sessions(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
  self.root=Path(t.name)
  self.enterContext(patch.object(h,'H',self.root))
  self.key='f'*64
 def test_command(self):
  tid=str(uuid.uuid4())
  for thread in [None,tid]:
   cmd=n.command(50,thread,Path('response.txt'))
   self.assertNotIn('--last',cmd);self.assertNotIn('--ephemeral',cmd)
   self.assertIn('read-only',cmd);self.assertIn('shell_tool',cmd)
   self.assertEqual('resume' in cmd,bool(thread))
   if thread:self.assertEqual(cmd[-2],thread)
 def turn(self,tid,key,idx,done=True):
  a=self.root/str(idx)
  put(a/'lead.json',dict(project=key))
  def proc(cmd,**kw):
   save(a/'response.txt','reply')
   p=Mock();p.wait.return_value=0
   p.stdout=[json.dumps(dict(type='thread.started',thread_id=tid))]
   if done:p.stdout.append(json.dumps(dict(type='turn.completed')))
   from contextlib import nullcontext
   return nullcontext(p)
  with patch.object(n.sp,'Popen',side_effect=proc),patch('builtins.print'):
   n.turn(a,5,'prompt\n待核对项目\n'+json.dumps({key[:10]:dict(project_history='OLD',report='new')}))
  return a
 def test_resume_and_no_crosstalk(self):
  tid=str(uuid.uuid4());other=str(uuid.uuid4())
  a=self.turn(tid,self.key,1);b=self.turn(tid,self.key,2)
  self.assertIn('OLD',read(a/'effective_prompt'));self.assertNotIn('OLD',read(b/'effective_prompt'))
  self.assertIn('new',read(b/'effective_prompt'))
  self.assertEqual(load(b/'native-turn.json')['mode'],'resume')
  with self.assertRaises(RuntimeError):self.turn(other,self.key,3)
  c=self.turn(other,'a'*64,4)
  self.assertEqual(load(c/'native-turn.json')['mode'],'start')
  self.assertEqual(n.state(self.key)['thread'],tid)
 def test_failclosed(self):
  tid=str(uuid.uuid4())
  with self.assertRaises(RuntimeError):self.turn(tid,self.key,1,False)
  self.assertEqual(n.state(self.key)['thread'],tid)
  self.assertEqual(load(self.turn(tid,self.key,2)/'native-turn.json')['mode'],'resume')
  (n.folder(self.key)/'session.json').unlink()
  with self.assertRaises(RuntimeError):n.state(self.key)
  with self.assertRaises(ValueError):n.folder('../bad')
class Waves(unittest.TestCase):
 setUp=workflow_test.Lifecycle.setUp
 plan=workflow_test.Lifecycle.plan
 run_round=workflow_test.Lifecycle.run_round
 state=workflow_test.Lifecycle.state
 def setup_wave(self):
  self.run_round()
  put(self.p/'config/lead_projects.json',dict(ml=[dict(project=self.d.name,title='test',why='reason')]))
  self.roster=leadership.select(self.plan(),{})
  self.lead=self.roster['ml']
  self.v=dict(decision='DELEGATE',assessment='needed',subtasks=[dict(kind='compute',task='do this computation'),dict(kind='literature',task='verify a research paper')])
 def review(self,v):
  row=self.plan()[0].row
  with patch.object(h,'reserve',return_value=True),patch.object(o,'ask',return_value=json.dumps({self.d.name[:10]:v})) as ask:
   o.review([row],self.lead)
   return ask
 def test_concurrent_and_resume(self):
  self.setup_wave();self.assertTrue(de.needs_kickoff(self.d,self.r,time.time()))
  self.review(self.v);self.assertFalse(de.needs_kickoff(self.d,self.r,time.time()))
  self.assertFalse(o.assignment(self.d,self.r))
  tasks=de.pending(self.d,self.r)
  self.assertEqual(len(tasks),2)
  submit=Mock()
  waiting,budget=de.schedule(self.plan(),{self.d.name},1,{},submit)
  self.assertEqual(budget,0);self.assertEqual(waiting,{self.d.name});submit.assert_called_once()
  put(tasks[0][0]/'result.json',dict(status='returned',report='measured'))
  save(self.r/'sealed','yes');save(self.r/'response.txt','REVIEW\nreport')
  self.review(self.v).assert_not_called()
  put(tasks[1][0]/'result.json',dict(status='failed'))
  ask=self.review(dict(decision='RUN',assessment='new method',task='implement revised method'))
  self.assertIn('measured',ask.call_args.args[1]);self.assertIn('failed',ask.call_args.args[1])
  self.assertEqual(self.state(),'execute')
 def test_stale_and_inflight(self):
  self.setup_wave()
  with self.assertRaises(ValueError):self.review(dict(decision='RUN',assessment='stale',task='overwrite running'))
  self.v['subtasks'][0]['files']=['dev.csv']
  with self.assertRaises(ValueError):self.review(self.v)
  self.review(dict(decision='WAIT',assessment='long run'))
  self.review(self.v).assert_not_called()
  self.assertFalse(o.assignment(self.d,self.r))
 def test_malformed(self):
  self.setup_wave();save(self.r/'sealed','yes');save(self.r/'response.txt','REVIEW\nreport')
  for name in ['../other','secret','holdout.json','/etc/foo']:
   self.v['subtasks'][0]['files']=[name]
   with self.assertRaises(ValueError):self.review(self.v)
  self.assertFalse(de.latest(self.d,self.r))
 def test_interrupted(self):
  self.setup_wave();self.review(self.v)
  p,t=de.pending(self.d,self.r)[0];save(p/'started','before restart')
  with patch.object(h,'cc') as launch:
   de.worker(self.d,self.r,p);launch.assert_not_called()
   self.assertEqual(load(p/'result.json')['status'],'interrupted')
