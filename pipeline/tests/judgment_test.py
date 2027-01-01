"""Exercise decision receipts using fake calls in disposable ledgers."""
import json,unittest
from unittest.mock import patch
import workflow_test as fixtures,judgment as j,flash_orders as o,hybrid_ops as h
from ledger import put,save,load

PRED=dict(kind='method',p=.7423,event='Score at least 14% on set A vs fixed method B',risk='shared input artifact')
OBS=dict(result='missed',quote='fixed score 12.35%',lesson='cheap baseline accounts for gain')
DATA=dict(receipt='success',report='REVIEW\nfixed score 12.35%',area='ml')
class Judgments(unittest.TestCase):
 setUp=fixtures.Lifecycle.setUp
 plan=fixtures.Lifecycle.plan
 def test_mechanism_examples_without_order_authority(self):
  self.start_forecast()
  self.decide(decision='HOLD',outcome=OBS)
  hits=j.context(query='cheap baseline shared input artifact')['related']
  self.assertEqual([r['lesson'] for r in hits],[OBS['lesson']])
  self.assertFalse(j.context(exclude=[self.d.name[:10]],query=OBS['lesson'])['related'])
  self.assertFalse(j.context(query='unrelated')['related'])
  self.assertEqual(o.assignment(self.d,self.r)['decision'],'HOLD')
  self.assertFalse(j.related_lessons([dict(forecast=PRED,resolution=dict(OBS,result='unknown'))],PRED['event']))
 def decide(self,**value):
  with patch.object(o,'ask',return_value=json.dumps({self.d.name[:10]:dict(assessment='test',**value)})) as ask,patch.object(h,'reserve',return_value=True):
   o.review([self.plan()[0].row])
   return ask.call_args.args[1]
 def start_forecast(self):
  self.decide(decision='RUN',task='fixed development task',forecast=PRED)
  order=o.assignment(self.d,None)
  self.assertNotIn('forecast',order)
  put(self.r/'assignment.json',order)
  put(self.r/'admission.json',dict(mode='execution',model='deepseek-flash'))
  put(self.r/'receipt.json',dict(status='success'))
  save(self.r/'sealed','yes');save(self.r/'response.txt',DATA['report'])
  self.assertEqual(j.context()['summary']['counts']['unresolved'],1)
  return order
 def test_actual_orders(self):
  self.start_forecast()
  prompt=self.decide(decision='HOLD',outcome=OBS)
  self.assertIn(PRED['event'],prompt);self.assertNotIn('.7423',prompt)
  self.assertNotIn(PRED['risk'],prompt)
  result=j.context()
  self.assertEqual(result['summary']['resolved']['brier'],round(.7423**2,4))
  self.assertEqual(result['examples'][0]['lesson'],OBS['lesson'])
  self.assertEqual(j.context([self.d.name[:10]])['summary']['counts']['orders'],0)
 def test_identity(self):
  order=self.start_forecast()
  for key,value in [('project','wrong'),('after','00009'),('at','old'),('source','resume-transport')]:
   put(self.r/'assignment.json',dict(order,**{key:value}))
   self.assertIsNone(j.previous(self.d,self.r))
 def test_missing_evidence_keeps_order(self):
  self.start_forecast()
  self.decide(decision='RUN',task='another fixed task',outcome=dict(OBS,quote='made up result 21%'))
  self.assertEqual(j.context()['summary']['counts'],dict(orders=2,forecasted=1,no_forecast=1,unknown=1))
  self.assertIsNone(j.context()['summary']['resolved']['brier'])
 def test_invalid(self):
  for v in [True,1.1,-1,'x',float('nan'),[],None]:
   self.assertIsNone(j.forecast(dict(PRED,p=v)))
  for data in [dict(DATA,failed=True),dict(DATA,receipt='error'),dict(DATA,report='')]:
   self.assertEqual(j.observation(OBS,data)['result'],'unknown')
  for value in [None,dict(OBS,quote='fixed score'),dict(OBS,lesson=None)]:
   self.assertEqual(j.observation(value,DATA)['result'],'unknown')
  self.assertEqual(j.observation(OBS,dict(DATA,report='',evidence=OBS['quote']))['result'],'missed')
 def test_fork_repair(self):
  order=dict(decision='RUN',after='00001',at='now')
  self.assertNotIn('forecast',j.record(dict(decision='FORK',forecast=PRED),DATA,order))
 def test_aggregates(self):
  good=dict(forecast=dict(PRED,kind='setting',p=.75),resolution=dict(result='met'))
  bad=dict(forecast=dict(PRED,p=.25),resolution=dict(result='missed'))
  result=j.summary([good,bad,dict(forecast=PRED),{},dict(forecast=PRED,resolution=dict(result='unknown'))])
  self.assertEqual(result['resolved'],dict(n=2,mean_p=.5,observed=.5,brier=.0625))
  self.assertEqual(result['by_kind']['method']['n'],1)
