import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import hybrid_manager as b,priorities as p,flashbench,hybrid_ops as h
class PostAgent(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory()
  self.addCleanup(tmp.cleanup)
  self.root=Path(tmp.name)
  self.cfg=dict(research_parallel=4,pure_parallel=1)
 def row(self,i,area,active=True):
  d=self.root/('%064x'%i)
  x=dict(scope=p.scope_for(area),area='llm' if area=='pure' else area,problem='ordinary task')
  b.put(d/'item.json',x)
  if active:
   r=d/'00001'
   b.put(r/'assignment.json',{})
   return d,x,r,'running'
  return d,x,None,'waiting'
 def test_tracks(self):
  pure,ai,ml=[self.row(i,t) for i,t in enumerate(('pure','llm','ml'))]
  self.assertEqual([p.track(*v[:2],{}) for v in (pure,ai,ml)],[p.PURE,p.AI,p.ML])
  self.assertTrue(flashbench.pure(pure[0]))
  self.assertFalse(flashbench.needed(pure[0]))
  self.assertTrue(flashbench.needed(ai[0]))
  self.assertFalse(flashbench.pure(ml[0]))
 def test_cover_idle_pure_before_extra_ml(self):
  rows=[self.row(i,'ml') for i in range(4)]
  pure=self.row(6,'pure',False);extra=self.row(7,'ml',False)
  with patch.object(b.orders,'ready',side_effect=lambda v:dict(at='2026') if v[3]=='waiting' else {}):
   self.assertEqual(list(b.order(rows+[extra,pure],[],{})),[pure,extra])
  pending={pure[0].name:None,rows[0][0].name:None}
  self.assertEqual(b.pending_starts(rows+[pure],pending),{pure[0].name})
 def test_strategy(self):
  with patch.object(h,'H',self.root),patch.object(b.m,'selected',return_value=[]),patch.object(b.m,'rows',return_value=[]),patch.object(b.m,'sync'),patch.object(b.m.intake,'claim',return_value=None) as claim,patch.object(b.m.jury,'searched',return_value=True),patch.object(h,'reserve',return_value=True),patch.object(h,'ask',return_value='{"advice":{},"ideas":[{"area":"pure","problem":"ordinary application tasks","vote":"SUPPORTED","feedback":"https://example.com/a"}]}') as ask:
   h.strategy()
   self.assertIn(p.PURE_SEARCH,ask.call_args.args[1])
   claim.assert_called_once()
   self.assertEqual(claim.call_args.args,('llm','ordinary application tasks',p.PURE_SCOPE))
   self.assertEqual(claim.call_args.kwargs['proposal']['lane'],'pure')
