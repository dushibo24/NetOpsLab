import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import hybrid_ops as h,flash_orders as o,manager as m,ledger as l,reconsider as rc,hybrid_manager as b

class Holds(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  self.p=root=Path(tmp.name)
  self.enterContext(patch.object(h,'H',root/'scheduler'))
  self.enterContext(patch.object(o,'P',root))
  self.x=dict(problem='test question',area='llm',scope='ainet-v1',application='SUPPORTED')
  self.d=d=root/'projects'/l.key(self.x['problem'])
  self.r=r=d/'00003';self.row=d,self.x,r,'await_astra';self.tag=d.name[:10]
  l.put(d/'item.json',self.x);l.save(r/'response.txt','REVIEW\nmeasurements')
  l.save(r/'sealed','done')
  l.put(h.H/'reviews/123/accepted.json',dict(projects=[self.tag]))
  o.issue(d,r,'evidence needed','hybrid/reviews/123','old explanation','HOLD')
  prev=o.assignment(d,r);prev['at']='2026-01-02T00:00:00+08:00';l.put(o.file(d,r),prev)
  self.prev=prev;self.design()
 def design(self,ident=20,advice='different causal hypothesis',date='2026-01-03T00:00:00+08:00',rnd='00003'):
  l.put(h.H/'design'/str(ident)/'accepted.json',dict(at=date,advice={self.tag:advice},subjects={self.tag:[self.d.name,rnd]}))
 def review(self,decision):
  response=json.dumps({self.tag:dict(decision=decision,task='run paired measurements with a new mechanism',assessment='recheck the new evidence')})
  with patch.object(h,'reserve',return_value=True),patch.object(o,'ask',return_value=response) as ask:
   o.review(o.queued([self.row]))
   self.assertIn('old explanation',ask.call_args.args[1])
   self.assertIn('different causal hypothesis',ask.call_args.args[1])
 def test_resume(self):
  self.design(21,advice='')
  self.assertEqual(o.queued([self.row]),[self.row])
  self.assertFalse(o.ready(self.row))
  self.review('RUN')
  self.assertEqual(o.ready(self.row)['reconsidered'],'20')
  self.assertFalse(o.queued([self.row]))
  self.assertEqual(l.load(h.H/'reconsider'/self.d.name/self.r.name/'20/prior.json'),self.prev)
  with self.assertRaises(ValueError):o.issue(self.d,self.r,'second','test')
 def test_reject(self):
  # Keep the second decision between the two dated design fixtures.
  with patch.object(o,'now',return_value='2026-12-31T12:00:00+08:00'):
   self.review('HOLD')
  self.assertFalse(o.queued([self.row]))
  self.design(22,'Different causal hypothesis!','2027-01-01T00:00:00+08:00')
  self.assertFalse(o.queued([self.row]))
  self.design(23,'new instrument','2027-01-01T00:00:01+08:00')
  self.assertEqual(o.queued([self.row]),[self.row])
 def test_filters(self):
  self.assertFalse(rc.current(self.row,dict(self.prev,source='manual')))
  for state in ['technical','impact','refuted','running','ready']:
   self.assertFalse(o.queued([(*self.row[:3],state)]))
  self.assertFalse(o.queued([(self.d,dict(self.x,scope='paused-by-user'),self.r,self.row[3])]))
  self.design(rnd='00002')
  self.assertFalse(o.queued([self.row]))
  self.design(date='2026-01-01T01:01:01+08:00')
  self.assertFalse(o.queued([self.row]))
 def test_late(self):
  advice=rc.current(self.row,self.prev)
  (self.d/'00004').mkdir()
  with self.assertRaises(ValueError):rc.revise(self.d,self.r,self.prev,advice,dict(decision='RUN'))
  self.assertEqual(o.assignment(self.d,self.r),self.prev)
 def test_strategy(self):
  with patch.object(h,'reserve',return_value=True),patch.object(h,'ask',return_value='{"ideas":[],"advice":{}}') as ask,patch.object(m,'rows',return_value=[self.row]),patch.object(m,'sync'),patch.object(m.jury,'searched',return_value=True):
   h.strategy()
   self.assertIn('old explanation',ask.call_args.args[1])
   self.assertEqual(h.latest_design()['subjects'][self.tag],[self.d.name,self.r.name])
