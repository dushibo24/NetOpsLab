"""No provider calls. Tests keep the same authorization, sample and review boundaries."""
import json,uuid,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import model_policy as mp, native_lead as native, native_lead_test, workflow_test, supply_test
import hybrid_manager as hm, hybrid_ops as h, manager as m, ledger as l, trial, trial_test
class Sandbox(unittest.TestCase):
 def setUp(self):
  td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
  self.tmp=Path(td.name)
  self.enterContext(patch.multiple(mp,LOCAL=self.tmp/'models.json',ARCHIVE=self.tmp/'history'))
  self.cfg=mp.read(mp.BASE)
 def configure(self,**overrides):
  self.cfg['lanes']['ml'].update(overrides);mp.atomic(mp.LOCAL,self.cfg)

class Routing(Sandbox):
 def test_default(self):
  for lane in mp.LANES:
   for role in mp.ROLES:
    got=mp.select(role,lane)
    self.assertEqual(got['selection'],mp.OLD if role in mp.DECISION else 'flash')
 def test_precedence_and_rollback(self):
  base=mp.read()
  def op(c):
   c['defaults']['claude']='glm';c['roles']['compute']='kimi';c['lanes']['ml']['compute']='flash';return c
  dry=mp.update(op,True)
  self.assertTrue(dry['changes']);self.assertFalse(mp.LOCAL.exists())
  mp.update(op)
  self.assertEqual(mp.select('compute','ml')['model'],'deepseek-flash')
  self.assertEqual(mp.select('compute','scale')['profile'],'kimi')
  self.assertEqual(mp.select('literature','scale')['profile'],'glm53-bigmodel')
  mp.update(lambda _:mp.read(next(mp.ARCHIVE.glob('*.json'))))
  self.assertEqual(base,mp.read())
 def test_reject_wrong_role_or_backend(self):
  for role,value in [('lead','unregistered'),('research',mp.OLD),('baseline','glm'),('impact','bad:high'),('novelty','gpt-6.3-astra:unknown')]:
   with self.assertRaises(ValueError):mp.update(lambda c:dict(c,roles={role:value}))
  self.assertFalse(mp.LOCAL.exists())
  with self.assertRaises(ValueError):mp.strict([('ml',0),('ml',1)])
 def test_pin_validation(self):
  r=mp.select('research','ml')
  self.assertTrue(mp.valid_worker(dict(model=r['model'],route=r)))
  self.assertFalse(mp.valid_worker(dict(model='glm-5.3',route=r)))
  self.assertFalse(mp.valid_worker(dict(model=r['model'],route=dict(r,model='inconsistent'))))
  self.assertFalse(mp.valid_worker(dict(model='glm-5.3')))
  self.assertTrue(mp.valid_worker(dict(model='deepseek-flash')))
 def test_group_separates_models(self):
  self.configure(review='gpt-6.2-sol:medium')
  a=(self.tmp/'a',dict(scope='traffic-ml-v1',area='ml'),None,'waiting')
  b=(self.tmp/'b',dict(scope='ainet-v1',area='llm'),None,'waiting')
  rows,route=mp.group([a,b],'review',mp.read())
  self.assertEqual(rows,[a]);self.assertEqual(route['model'],'gpt-6.2-sol')
  self.assertEqual(len(mp.group([a,b],'lead',mp.read())[0]),2)
 def test_independent_jury(self):
  self.configure(novelty='gpt-6.2-sol:medium',credibility='gpt-6.3-astra:xhigh')
  for role,model,effort in [('novelty','gpt-6.2-sol','medium'),('credibility','gpt-6.3-astra','xhigh'),('impact','gpt-6.3-astra','high')]:
   route=mp.select(role,'ml');cmd=mp.decision(self.tmp,60,route)
   self.assertEqual(cmd[-2:],[model,effort])
   self.assertEqual(l.load(self.tmp/'model-route.json'),route)
 def test_switch_lead_session(self):
  native_lead_test.Sessions.setUp(self)
  tid1=str(uuid.uuid4());tid2=str(uuid.uuid4())
  native_lead_test.Sessions.turn(self,tid1,self.key,1)
  self.cfg['roles']['lead']='gpt-6.2-sol:medium';mp.atomic(mp.LOCAL,self.cfg)
  a=native_lead_test.Sessions.turn(self,tid2,self.key,2)
  self.assertEqual(l.load(a/'native-turn.json')['mode'],'start')
  self.assertEqual(native.state(self.key)['previous'],tid1)
  self.assertIn('OLD',l.read(a/'effective_prompt'))
  self.assertEqual(native.state(self.key)['thread'],tid2)

class Flow(Sandbox):
 meter=supply_test.Supply.meter
 plan=workflow_test.Lifecycle.plan
 state=workflow_test.Lifecycle.state
 def test_receipt_and_jury_after_edit(self):
  workflow_test.Lifecycle.setUp(self)
  self.configure(research='glm')
  workflow_test.Lifecycle.run_round(self)
  self.configure(research='kimi')
  r=self.r
  self.assertEqual(l.load(r/'admission.json')['model'],'glm-5.3')
  self.assertEqual(self.state(),'running')
  l.save(r/'sealed','ok');l.save(r/'response.txt','SUBMIT\nclaim')
  for model,expected in [('k3.1-pro[1m]','review'),('glm-5.3','technical')]:
   l.put(r/'receipt.json',dict(returned=[model],ok=True,version='test (Claude Code)',status='success',successful_runs=1))
   self.assertEqual(self.state(),expected)
  for phase,after in [('novelty','technical'),('credibility','impact'),('impact','ready')]:
   l.put(r/phase/'result.json',dict(decision='PASS'))
   self.assertEqual(self.state(),after)
 def test_pair_pinning(self):
  trial_test.Trial.setUp(self)
  self.cfg['lanes']['llm'].update(trial='kimi',method='gpt-6.2-sol:high');mp.atomic(mp.LOCAL,self.cfg)
  trial_test.Trial.make(self)
  mp.atomic(mp.LOCAL,mp.read(mp.BASE))
  case=l.load(self.c/'case.json')
  self.assertEqual(case['execution_route']['profile'],'kimi')
  self.assertEqual(case['design_route']['model'],'gpt-6.2-sol')
 def test_separate_intake(self):
  supply_test.Supply.setUp(self)
  self.configure(intake='gpt-6.2-sol:medium')
  idea=dict(area='ml',problem='Normal load modeling for real time meetings https://example.org/a',vote='SUPPORTED',feedback='paper https://example.org/b')
  with patch.object(h,'ask',return_value=json.dumps(dict(ideas=[idea],advice={}))):h.strategy(['ml'])
  folder=hm.pending_intake()
  self.assertTrue(folder);self.assertFalse((folder/'result.json').exists())
  l.save(self.p/'traffic_value','instructions')
  l.save(self.p/'intake_value','other instructions')
  with patch.object(m.intake,'ask',return_value='SUPPORTED\nevidence https://example.org/b') as invoke,patch.object(m.intake,'searched',return_value=True),patch.object(h,'reserve',return_value=True):
   hm.screen(folder)
   self.assertEqual(invoke.call_args.args[2][-2:],['gpt-6.2-sol','medium'])
  self.assertEqual(l.load(folder/'result.json')['application'],'SUPPORTED')
  self.assertIsNone(hm.pending_intake())
