import time,json,unittest
from unittest.mock import patch,Mock
from ledger import load,put,read,save,key
import workflow_test as fx,hybrid_manager as b,hybrid_ops as h,flash_orders as o
import leadership as lead,workflow as w

class Leads(unittest.TestCase):
 setUp=fx.Lifecycle.setUp
 plan=fx.Lifecycle.plan
 run_round=fx.Lifecycle.run_round
 state=fx.Lifecycle.state
 def seeds(self,*ds):
  put(self.p/'config/lead_projects.json',dict(ml=[dict(project=d.name,title='focus',why='evidence') for d in ds]))
 def second(self):
  item=dict(self.x,problem='independent case')
  d=b.m.J/key(item['problem'])
  put(d/'item.json',item)
  return d
 def test_switch_and_stickiness(self):
  d=self.second()
  self.seeds(self.d,d)
  plan=self.plan()
  first=lead.select(plan,{})
  self.assertEqual(first['ml']['project'],self.d.name)
  self.assertEqual(lead.select(plan,{}),first)
  special,ordinary=lead.split(plan,first)
  self.assertEqual([v.name for v in special],[self.d.name])
  self.assertEqual([v.name for v in ordinary],[d.name])
  o.issue(self.d,None,'reason','test',decision='HOLD')
  changed=lead.select(self.plan(),{})
  self.assertEqual(changed['ml']['project'],d.name)
  self.assertEqual(o.assignment(self.d,None)['decision'],'HOLD')
  self.assertEqual(lead.select(plan,{}),changed)
 def test_singleton_evidence_and_restart(self):
  self.run_round()
  save(self.r/'sealed','ok')
  save(self.r/'response.txt','REVIEW\n'+('x'*7200)+'raw metrics at tail')
  self.seeds(self.d)
  item=lead.select(self.plan(),{})['ml']
  row=self.plan()[0].row
  ans={self.d.name[:10]:dict(decision='RUN',assessment='good controls',task='execute this exact method',notebook='cross-turn control finding')}
  with patch.object(h,'reserve',return_value=True) as reserve,patch.object(o,'ask',return_value=json.dumps(ans)) as ask:
   with self.assertRaises(ValueError):o.review([row,row],item)
   o.review([row],item)
   self.assertEqual(reserve.call_args.args[0],'lead')
   self.assertIn('raw metrics at tail',ask.call_args.args[1])
   self.assertIn('project_history',ask.call_args.args[1])
   self.assertEqual(ask.call_args.args[2][-1],str(2*self.cap['astra_seconds']))
  self.assertEqual(self.state(),'execute')
  order=o.assignment(self.d,self.r)
  self.assertNotIn('notebook',order)
  self.assertEqual(lead.history(self.d,self.d/'00002')['recent'][0]['notebook'],'cross-turn control finding')
  self.assertEqual(lead.history(self.second(),None)['recent'],[])
  (self.p/'scheduler/reviews'/order['source'].split('/')[-1]/'accepted.json').unlink()
  self.assertEqual(lead.history(self.d,self.d/'00002')['recent'][0]['notebook'],'')
 def test_overlapping_review(self):
  row=self.plan()[0].row
  with lead.exclusive([row]) as yes,patch.object(h,'reserve') as reserve:
   self.assertTrue(yes);o.review([row]);reserve.assert_not_called()
  with lead.exclusive([row]) as again:self.assertTrue(again)
 def test_nomination(self):
  self.run_round()
  save(self.r/'sealed','ok');save(self.r/'response.txt','REVIEW\nold result')
  v=dict(decision='RUN',task='run the next control',assessment='evidence',nominate='candidate')
  with patch.object(h,'reserve',return_value=True),patch.object(o,'ask',return_value=json.dumps({self.d.name[:10]:v})):
   o.review([self.plan()[0].row])
  self.assertEqual(lead.select(self.plan(),{})['ml']['project'],self.d.name)
 def test_turns(self):
  self.assertFalse(lead.turn('normal',True,True,'review'))
  self.assertFalse(lead.turn('normal',False,True,'lead'))
  self.assertTrue(lead.turn('normal',False,True,'design'))
  self.assertTrue(lead.turn('catch_up',True,True,'review'))
  for mode in ('hold','jury_only','unknown','ahead'):self.assertFalse(lead.turn(mode,True,False,'review'))
 def test_isolated_cycle(self):
  self.seeds(self.d)
  pool=Mock();jobs={};ts=time.time()
  put(h.H/'quota.json',dict(at=ts,used=25,initial=25,reset=ts+50000,start=ts,blocked=False))
  with patch.object(h.meter,'refresh',return_value=load(h.H/'quota.json')):
   b.cycle(pool,jobs)
   self.assertIn('lead/'+self.d.name,jobs)
   self.assertNotIn('astra',jobs)
   s=load(h.H/'status.json')
   self.assertEqual(s['review_batch'],[])
   self.assertEqual(s['workflow']['leads']['ml']['project'],self.d.name)
   self.assertEqual(load(h.H/'workflow.json')['projects_by_id'][self.d.name]['owner'],'Astra lead')
   self.assertIsNone(lead.next_lead(self.plan(),jobs,[],ts))
   self.assertTrue(h.reserve('lead','focus'))
   self.assertFalse(h.reserve('review','regular'))
 def test_lead_diagram(self):
  import architecture,xml.etree.ElementTree as ET
  self.seeds(self.d)
  plan=self.plan();info=w.inspect(plan,{},self.cap)
  info['leads']=lead.select(plan,{})
  svg=architecture.render(self.cap,info);ET.fromstring(svg)
  self.assertIn('focus · 0 在跑',svg)
  self.assertIn('待选专项',svg)
  self.assertIn('专项单独决策',svg)
 def test_attribution_excludes_inherited_work(self):
  from lead_report import report
  self.seeds(self.d);self.run_round()
  lead.select(self.plan(),{})
  row=report(h.H,b.m.J,[])['current']['ml']
  self.assertEqual(row['started'],0)
  folder=h.H/'reviews/101'
  put(folder/'lead.json',dict(project=self.d.name))
  row=report(h.H,b.m.J,[])['current']['ml']
  self.assertEqual((row['calls'],row['accepted'],row['started']),(1,0,0))
  put(folder/'accepted.json',dict(projects=[self.d.name[:10]],notebooks={self.d.name:'decision'}))
  row=report(h.H,b.m.J,[])['current']['ml']
  self.assertEqual((row['accepted'],row['started'],row['sealed']),(1,1,0))
