"""Simulate shortages and admission without live quota, APIs or project files."""
import unittest,json,tempfile,time
from pathlib import Path
from unittest.mock import patch,Mock
from concurrent.futures import ThreadPoolExecutor
import ledger as l,hybrid_manager as b,hybrid_ops as h,priorities as p,supply as s
class Supply(unittest.TestCase):
 def setUp(self):
  self.enterContext(patch.object(b.gate,'snapshot',return_value={'launch_budget':3,'reasons':[]}))
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  root=self.p=Path(tmp.name);self.cap=h.limits();self.t=time.time()
  l.put(root/'hybrid_policy.json',self.cap);l.save(root/'DEPLOYED','')
  for mod in (l,b.m,b,h,b.orders,b.m.intake):self.enterContext(patch.object(mod,'P',root))
  self.enterContext(patch.object(l,'B',root))
  for mod in (l,b.m,b.trial):self.enterContext(patch.object(mod,'J',root/'projects'))
  self.enterContext(patch.object(b.m.intake,'I',root/'intake'))
  (root/'intake').mkdir()
  self.enterContext(patch.object(p,'plan',return_value={}))
  self.enterContext(patch.object(b.m.jury,'searched',return_value=True))
  self.enterContext(patch.object(b,'H',root/'scheduler'))
  self.enterContext(patch.multiple(h,H=b.H,LOG=b.H/'launches.jsonl',STOP=b.H/'pause'))
  self.meter()
 def meter(self,used=20):
  t=time.time()
  l.put(b.H/'quota.json',dict(at=t,used=used,initial=20,reset=t+60000,start=t,blocked=False))
 def test_tracks_separate(self):
  a=s.inventory({p.PURE:{'running':1,'hold':5,'legacy_review':6},p.ML:{'execute':20},p.AI:{'trial':1,'execute':1},p.G:{'review':1}},self.cap)
  self.assertEqual([a[k]['state'] for k in ('pure','ml','llm','gateway','scale')],['low','covered','covered','review_first','empty'])
  self.assertEqual(a['scale']['missing'],2)
  self.assertEqual(a['pure']['spare'],0)
  for k in ('technical','ready','refuted','impact','hold','blocked','expired'):
   self.assertEqual(s.inventory({p.PURE:{k:1}},self.cap)['pure']['state'],'empty')
 def test_quota_and_restart(self):
  self.assertTrue(h.reserve('design','batch'))
  self.assertFalse(h.reserve('design','refill/pure=low'))
  self.meter()
  with ThreadPoolExecutor(5) as pool:
   hits=list(pool.map(lambda _:h.reserve('design','refill/pure=low'),range(6)))
  self.assertEqual(sum(hits),1)
  self.meter()
  self.assertFalse(h.reserve('design','refill/pure=low'))
  self.assertTrue(h.reserve('design','refill/pure=empty'))
  self.meter()
  self.assertFalse(h.reserve('design','refill/pure=empty'))
  self.assertTrue(h.reserve('design','refill/llm=low'))
  self.meter(99)
  self.assertFalse(h.reserve('design','refill/gateway=empty'))
  self.meter()
  self.assertFalse(h.reserve('design','refill/other=empty'))
  h.STOP.touch()
  self.assertFalse(h.reserve('design','refill/ml=empty'))
 def test_cooldown(self):
  log=[dict(job='design',target='refill/pure=empty,scale=low',time=self.t)]
  self.assertFalse(s.eligible('pure','empty',log,self.t+1,self.cap))
  self.assertTrue(s.eligible('pure','empty',log,self.t+self.cap['refill_empty_seconds'],self.cap))
  self.assertFalse(s.eligible('scale','low',log,self.t+1,self.cap))
 def screen_pending(self):
  with patch.object(b.m.intake,'ask',return_value='SUPPORTED\nindependent https://example.org/b'),patch.object(b.m.intake,'searched',return_value=True):
   while (d:=b.pending_intake()):
    self.meter()
    b.screen(d)
    self.assertTrue((d/'result.json').exists())
 def test_admission(self):
  def idea(k,n,v='SUPPORTED'):
   return dict(area=k,problem=f'Ordinary public task {k} {n} https://example.org/x',vote=v,feedback='evidence https://example.org/x')
  requested=['gateway','scale','pure']
  items=[idea('llm',1),idea('pure','uncertain','UNCERTAIN'),idea('scale','卫星网络'),idea('pure',0),idea('pure',0)]
  for k in requested:items.extend(idea(k,n)for n in range(4))
  with patch.object(h,'ask',return_value=json.dumps(dict(ideas=items,advice={}))) as ask:
   h.strategy(requested)
   self.assertEqual(ask.call_count,1)
   self.assertEqual(h.latest_design()['proposed'],{k:2 for k in requested})
   self.assertFalse(b.m.rows())
   self.assertEqual(len(b.direction.pending()),6)
   self.screen_pending()
   a=b.workflow.inspect(b.workflow.routes(b.m.selected(b.m.rows())),{},self.cap)
   self.assertEqual(a['counts'],{'review':6})
   self.assertEqual([a['supply'][k]['state'] for k in requested],['review_first']*3)
   self.assertFalse(list(b.candidates(b.m.rows())))
   self.meter()
   h.strategy(requested)
   self.assertEqual(ask.call_count,1)
 def test_no_research_without_results(self):
  with patch.object(h,'ask',return_value='{"ideas":[],"advice":{}}') as ask:
   h.strategy(['pure'])
   self.meter()
   h.strategy(['pure'])
   self.assertEqual(ask.call_count,1);self.assertFalse(b.m.rows())
 def test_scheduler_serial(self):
  self.enterContext(patch.object(h,'limits',return_value=dict(self.cap,field_study=0)))
  pool=Mock();jobs={}
  with patch.object(h.meter,'refresh',return_value={}),patch.object(h,'allowed',side_effect=lambda rows,k,t,cap,*rest:k=='design'),patch.object(b.shutil,'disk_usage',return_value=Mock(free=100*2**30)):
   b.cycle(pool,jobs)
   self.assertIs(pool.submit.call_args.args[0],h.strategy)
   self.assertEqual(set(pool.submit.call_args.args[1]),set(p.LANES))
   pool.submit.return_value.done.return_value=False
   b.cycle(pool,jobs)
   self.assertEqual(pool.submit.call_count,1)
 def test_diagram_contract(self):
  import architecture,xml.etree.ElementTree as ET
  self.assertTrue(architecture.current(),'Review architecture.template.svg and regenerate with control diagram')
  info=dict(supply=s.inventory({p.PURE:{'running':1}},self.cap),at='2026-12-30T10:00:00+08:00')
  for snapshot in (None,info):
   svg=architecture.render(self.cap,snapshot)
   ET.fromstring(svg)
   self.assertNotIn('<!--LANES-->',svg)
   self.assertIn('可选提名' if self.cap.get('field_study') else '定向补题',svg)
   self.assertIn('定向补题',architecture.render(dict(self.cap,field_study=0),snapshot))
   self.assertIn('纯 AI',svg)
   self.assertNotIn('Post-Agent',svg)
   if not snapshot:self.assertIn('语言模型、推荐、Agent',svg)
   if snapshot:self.assertIn('执行 1 · 备用 0 · 缺备用',svg)
 def test_review_beats_replenishment(self):
  pending=s.inventory({p.PURE:{'review':1,'hold':9}},self.cap)
  self.assertNotIn('pure',s.due(pending,[],self.t,self.cap))
  ended=s.inventory({p.PURE:{'hold':10}},self.cap)
  self.assertEqual(s.due(ended,[],self.t,self.cap)['pure']['state'],'empty')
 def test_tight_capacity(self):
  cap=dict(self.cap,pure_parallel=0)
  self.assertEqual(s.inventory({},cap)['pure']['state'],'disabled')
 def test_admission_to_authorized_reserve(self):
  ideas=[dict(area='pure',problem='Public task %d for standalone agents https://example.org/source'%i,vote='SUPPORTED',feedback='public reference https://example.org/source')for i in range(2)]
  with patch.object(h,'ask',return_value=json.dumps(dict(ideas=ideas,advice={}))):
   h.strategy(['pure'])
  self.assertFalse(b.m.rows())
  self.screen_pending()
  def snapshot():
   plan=b.workflow.routes(b.m.selected(b.m.rows()))
   data=b.workflow.inspect(plan,{},self.cap)
   self.assertEqual(data['issues'],[])
   return data['supply']['pure']
  self.assertEqual(snapshot()['spare'],0)
  rows=b.orders.queued(b.m.selected(b.m.rows()))
  self.assertEqual(len(rows),2)
  self.meter()
  decisions={row[0].name[:10]:dict(decision='RUN',task='fixed test on approved dataset',assessment='agreed') for row in rows}
  with patch.object(b.orders,'ask',return_value=json.dumps(decisions)):
   b.orders.review(rows)
  after=snapshot()
  self.assertEqual((after['state'],after['queued'],after['spare']),('covered',2,1))
  self.assertFalse(b.orders.queued(b.m.selected(b.m.rows())))
  self.meter()
  with patch.object(h,'ask') as ask:
   h.strategy(['pure'])
   ask.assert_not_called()

 def test_independent_model_topics_from_scout_through_jury(self):
  import flashbench,hashlib,layout
  self.assertIn('语言模型',p.HYBRID_SCOUT['pure'])
  self.assertIn('推荐模型',p.HYBRID_SCOUT['pure'])
  topics=['语言模型的长上下文证据利用','推荐模型的时间漂移与长尾召回']
  ideas=[dict(area='pure',problem=q+' https://example.org/source',vote='SUPPORTED',
              feedback='evidence https://example.org/source') for q in topics]
  with patch.object(h,'ask',return_value=json.dumps(dict(ideas=ideas,advice={}))) as design:
   h.strategy(['pure'])
   self.assertIn(p.PURE_SEARCH,design.call_args.args[1])
  self.assertFalse(b.m.rows())
  with patch.object(b.m.intake,'ask',return_value='SUPPORTED\nindependent https://example.org/a') as ask,patch.object(b.m.intake,'searched',return_value=True):
   while (folder:=b.pending_intake()):
    self.meter()
    b.screen(folder)
    self.assertIn('纯 AI',ask.call_args.args[1])
    self.assertNotIn('独立预审网络研究',ask.call_args.args[1])
    self.assertEqual(l.load(folder/'result.json')['policy'],hashlib.sha256((layout.PROMPTS/'pure_value').read_bytes()).hexdigest()[:16])
  rows=b.orders.queued(b.m.selected(b.m.rows()))
  self.assertEqual(len(rows),2)
  self.meter()
  decisions={d.name[:10]:dict(decision='RUN',task='fixed offline comparison',assessment='research') for d,x,r,s in rows}
  with patch.object(b.orders,'ask',return_value=json.dumps(decisions)) as ask:
   b.orders.review(rows)
   self.assertIn('普通模型研究无需 Agent 对照',ask.call_args.args[1])
  for d,x,_,_ in rows:
   self.assertEqual(x['scope'],'postagent-v1')
   self.assertEqual(p.track(d,x,{}),p.PURE)
   self.assertFalse(flashbench.needed(d))
   with patch('research.workspace',return_value=dict(origin='fresh')):
    r=b.m.start(d,hybrid=True,order=b.orders.assignment(d,None))
   self.assertIn('普通模型研究无需 Agent 对照',l.read(r/'context.md'))
   l.save(r/'sealed','done');l.save(r/'response.txt','SUBMIT\nclaim')
   l.put(r/'receipt.json',dict(ok=True,status='success',version='v (Claude Code)',returned=['deepseek-flash'],successful_runs=3))
   self.assertEqual(b.m.stage(r),'technical')
   for role in ('novelty','credibility','impact'):
    msg,_=b.m.jury.materials(r,role)
    self.assertIn('普通模型研究无需 Agent 对照',msg)
    self.assertIn('候选集',msg)
    self.assertNotIn('通用核验 cc编号',msg)
    l.put(r/role/'result.json',dict(decision='PASS',feedback='verified'))
   self.assertEqual(b.m.stage(r),'ready')
