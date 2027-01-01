"""Offline contract checks for both decision runners. No providers or real state."""
import io, json, sys, time, uuid
from contextlib import chdir, redirect_stdout
from unittest.mock import patch, Mock

import hybrid_cc as cc
import hybrid_ops as ops
import hybrid_manager as manager
import model_policy as policy
import native_lead, native_lead_test, model_policy_test, workflow_test, trial_test
import flash_orders, jury, trial, supply_test
from ledger import load, put, save


class Decisions(model_policy_test.Sandbox):
 def cli(self,*args):
  stream=io.StringIO()
  with redirect_stdout(stream),patch.object(sys,'argv',['models',*args]):
   policy.main()
  return json.loads(stream.getvalue())

 def test_all_roles_across_profiles(self):
  for alias,(profile,model) in policy.CC.items():
   for role in policy.DECISION:
    with self.subTest(alias=alias,role=role):
     self.configure(**{role:alias})
     route=policy.select(role,'ml')
     cmd=policy.decision(self.tmp,45,route)
     self.assertEqual(route['backend'],'claude')
     self.assertEqual(route['model'],model)
     self.assertEqual(cmd[-3:],[role,profile,'0'])
     self.assertEqual(load(self.tmp/'model-route.json'),route)
     self.assertEqual(policy.select(role,'pure')['backend'],'codex')
     with self.assertRaises(ValueError):policy.verify(dict(route,backend='codex'),role)
     with self.assertRaises(ValueError):policy.decision(self.tmp,45,policy.select('research','ml'))

 def test_group_and_rollback(self):
  self.assertEqual(len(self.cli('set','ml','decisions','flash','--dry-run')['changes']),8)
  self.assertFalse(policy.LOCAL.exists())
  self.cli('set','global','decisions','glm')
  self.cli('set','ml','decisions','kimi')
  self.cli('set','ml','lead',policy.OLD)
  self.assertEqual(policy.select('lead','ml')['backend'],'codex')
  self.assertEqual(policy.select('intake','ml')['selection'],'kimi')
  self.assertEqual(policy.select('research','ml')['selection'],'flash')
  self.cli('unset','ml','decisions')
  self.assertEqual(policy.select('intake','ml')['selection'],'glm')
  self.cli('rollback')
  self.assertEqual(policy.select('lead','ml')['selection'],policy.OLD)
  self.assertEqual(policy.select('intake','ml')['selection'],'kimi')

 def test_decision_deadlines(self):
  for lane in policy.OPEN_DECISIONS:
   for role in policy.DECISION:
    for model in (policy.OLD,'flash'):
     route=policy.binding(role,lane,model,'test')
     cmd=policy.decision(self.tmp,600,route)
     self.assertNotIn('timeout',cmd)
     self.assertEqual(cmd[1] if model==policy.OLD else cmd[-1],'0')
     if role=='lead' and model==policy.OLD:
      self.assertNotIn('timeout',native_lead.command(840,None,'out',route))
  bounded=policy.binding('intake',None,'flash','test')
  self.assertEqual(policy.decision(self.tmp,600,bounded)[:4],['timeout','-k','10','640'])

 def test_old_dispatcher_codex_deadline(self):
  import subprocess
  for name,rc in [('timeout',99),('codex',0)]:
   exe=self.tmp/name
   exe.write_text(f'#!/bin/sh\nexit {rc}\n')
   exe.chmod(0o700)
  for lane,expected in [('ml',0),(None,99)]:
   cmd=policy.decision(self.tmp,600,policy.select('intake',lane))
   cmd[1]='600' # dispatcher loaded before the change
   result=subprocess.run(cmd,cwd=self.tmp,env={'PATH':str(self.tmp)+':/usr/bin'},timeout=5)
   self.assertEqual(result.returncode,expected)

 def test_read_only_tools_and_receipt(self):
  for role in policy.DECISION:
   folder=self.tmp/role;folder.mkdir()
   route=policy.binding(role,'ml','flash','test')
   policy.pin(folder,route)
   result=dict(ok=True,version='test (Claude Code)',returned=['deepseek-flash'],status='success',answer='ok')
   proc=Mock(stdin=io.StringIO(),stdout=[json.dumps(result)])
   with chdir(folder),redirect_stdout(io.StringIO()),patch.object(sys,'stdin',io.StringIO('public topic')),patch.object(cc.sp,'Popen',return_value=proc):
    cc.main(role,route['profile'],0)
   payload=json.loads(proc.stdin.getvalue())
   self.assertEqual({t['name'] for t in payload['tools']},{'public_read','papers'})
   self.assertIsNone(payload['timeout'])
   self.assertTrue((folder/'receipt.json').is_file())
   if role=='novelty':self.assertIn((cc.layout.PROMPTS/'novelty_brief').read_text(),payload['prompt'])
   (folder/'response.txt').unlink()
   for bad in (dict(returned=['wrong']),dict(denied=1),dict(status='error')):
    proc=Mock(stdin=io.StringIO(),stdout=[json.dumps(dict(result,**bad))])
    with chdir(folder),redirect_stdout(io.StringIO()),patch.object(sys,'stdin',io.StringIO('test')),patch.object(cc.sp,'Popen',return_value=proc):
     with self.assertRaises(ValueError):cc.main(role,route['profile'],60)
    self.assertFalse((folder/'response.txt').exists())

 def test_replay_has_evidence_without_reusing_native_thread(self):
  native_lead_test.Sessions.setUp(self)
  original=str(uuid.uuid4())
  native_lead_test.Sessions.turn(self,original,self.key,1)
  self.cfg['roles']['lead']='flash'
  policy.atomic(policy.LOCAL,self.cfg)
  for idx in (2,3):
   a=self.root/str(idx)
   put(a/'lead.json',dict(project=self.key))
   policy.pin(a,policy.select('lead','ml'))
   def invoke(cmd,**kw):
    self.assertEqual(cmd[-3:],['lead','deepseek-public','0'])
    self.assertIn('historical evidence',kw['input'])
    save(a/'response.txt','ok')
    return Mock(returncode=0)
   with patch.object(native_lead.sp,'run',side_effect=invoke):
    native_lead.turn(a,60,'待核对项目\n'+json.dumps({self.key[:10]:dict(project_history='historical evidence')}))
   self.assertTrue((a/'replay-turn.json').is_file())
   self.assertNotIn('thread',native_lead.state(self.key))
  self.cfg['roles'].clear()
  policy.atomic(policy.LOCAL,self.cfg)
  a=native_lead_test.Sessions.turn(self,str(uuid.uuid4()),self.key,4)
  self.assertEqual(load(a/'native-turn.json')['mode'],'start')

 def test_method_profile_is_frozen(self):
  trial_test.Trial.setUp(self)
  self.cfg['lanes']['llm'].update(method='kimi')
  policy.atomic(policy.LOCAL,self.cfg)
  trial_test.Trial.make(self)
  policy.atomic(policy.LOCAL,policy.read(policy.BASE))
  with patch.object(ops,'reserve',return_value=True) as reserve,patch.object(ops,'ask',return_value='{"blocked":"test only"}') as ask:
   trial.design(self.c,'A')
   self.assertEqual(reserve.call_args.args[2]['selection'],'kimi')
   self.assertEqual(ask.call_args.args[2][-3:-1],['method','kimi'])


class Scheduling(model_policy_test.Sandbox):
 state=workflow_test.Lifecycle.state
 plan=workflow_test.Lifecycle.plan
 def setUp(self):
  super().setUp()
  workflow_test.Lifecycle.setUp(self)
  self.enterContext(patch.object(ops.meter,'refresh',return_value={}))
  self.pool=Mock()
  self.jobs={}
 def test_codex_unavailable(self):
  self.configure(review='flash')
  manager.cycle(self.pool,self.jobs)
  self.assertIn('claude_decision',self.jobs)
  self.assertNotIn('astra',self.jobs)
  args=next(x.args for x in self.pool.submit.call_args_list if x.args[0]==flash_orders.review)
  answer={self.d.name[:10]:dict(decision='RUN',assessment='suitable for offline replay',task='test exactly the same synthetic samples')}
  with patch.object(flash_orders,'ask',return_value=json.dumps(answer)) as ask:
   args[0](*args[1:])
   self.assertEqual(ask.call_args.args[2][-3:-1],['review','deepseek-public'])
  self.assertFalse(ops.reserve('review','ordinary'))
  self.assertEqual([e['backend'] for e in ops.history() if e['job']=='review'],['claude'])
  self.assertFalse(any(ops.codex_launch(e) for e in ops.history()))
  ops.STOP.touch()
  self.assertFalse(ops.reserve('review','stopped',policy.select('review','ml')))
 def test_codex_launch_unchanged(self):
  self.configure(impact='flash')
  now=time.time()
  put(ops.H/'quota.json',dict(at=now,used=30,initial=30,reset=now+18000,start=now,blocked=False))
  self.assertTrue(ops.reserve('jury','cc',policy.select('impact','ml')))
  self.assertTrue(ops.reserve('jury','codex',policy.select('credibility','ml')))
  self.assertFalse(ops.reserve('jury','codex again',policy.select('novelty','ml')))
  with self.assertRaises(ValueError):ops.reserve('jury','wrong',policy.select('research','ml'))
 def test_independent_technical_vote(self):
  workflow_test.Lifecycle.run_round(self)
  save(self.r/'sealed','ok');save(self.r/'response.txt','SUBMIT\nclaim')
  put(self.r/'receipt.json',dict(ok=True,status='success',version='v (Claude Code)',returned=['deepseek-flash'],successful_runs=1))
  self.configure(credibility='glm')
  manager.cycle(self.pool,self.jobs)
  args=next(x.args for x in self.pool.submit.call_args_list if x.args[0]==manager.final)
  self.assertEqual(args[2],'credibility')
  with patch.object(jury,'review') as vote:
   args[0](*args[1:])
   self.assertEqual(vote.call_args.kwargs['route']['selection'],'glm')
  self.assertEqual(self.state(),'technical')
 def test_lead_uses_separate_route(self):
  self.configure(lead='kimi')
  put(self.p/'config/lead_projects.json',dict(ml=[dict(project=self.d.name,title='focus',why='test')]))
  manager.cycle(self.pool,self.jobs)
  self.assertIn('lead/'+self.d.name,self.jobs)
  self.assertEqual(load(ops.H/'workflow.json')['projects_by_id'][self.d.name]['owner'],'Claude Code lead')

class Screening(model_policy_test.Sandbox):
 meter=supply_test.Supply.meter
 def test_design_then_two_independent_votes(self):
  supply_test.Supply.setUp(self)
  self.enterContext(patch.object(ops,'limits',return_value=dict(self.cap,field_study=1)))
  self.configure(design='flash',intake='kimi')
  put(ops.H/'quota.json',{})
  pool=Mock()
  with patch.object(ops.meter,'refresh',return_value={}):
   manager.cycle(pool,{})
  import field_study
  args=next(x.args for x in pool.submit.call_args_list if x.args[0]==field_study.study)
  self.assertEqual(args[1],'traffic')
  self.assertEqual(args[2],'claude')
  item=dict(area='ml',problem='Synthetic meeting load comparison https://example.org/a',vote='SUPPORTED',feedback='application https://example.org/a')
  with patch.object(ops,'ask',return_value=json.dumps(dict(question='why',note=item['feedback'],nomination=dict(problem=item['problem'],basis=item['feedback'])))) as ask:
   args[0](*args[1:])
   self.assertEqual(ask.call_args.args[2][-3:-1],['design','deepseek-public'])
  d=manager.pending_intake('claude',policy.read())
  self.assertTrue(d)
  self.assertIsNone(manager.pending_intake('codex',policy.read()))
  with patch.object(manager.m.intake,'ask',side_effect=['UNCERTAIN\nhttps://example.org/a','SUPPORTED\nhttps://example.org/b']) as ask,patch.object(manager.m.intake,'searched',return_value=True):
   manager.screen(d)
   self.assertEqual(ask.call_count,2)
   for c in ask.call_args_list:self.assertEqual(c.args[2][-3:],['intake','kimi','0'])
  self.assertEqual(load(d/'result.json')['application'],'SUPPORTED')
  self.assertEqual([e['role'] for e in ops.history()],['design','intake','intake'])
