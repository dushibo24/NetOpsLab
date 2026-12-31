import json,os,tempfile,unittest,time
from pathlib import Path
from unittest.mock import patch
from studies.gateway.controller import trial_gateway as gateway
import trial_platform as platform,trial as t,hybrid_ops as h,hybrid_manager as b,flash_orders as orders,ledger as l
class Trial(unittest.TestCase):
 def setUp(self):
  root=tempfile.TemporaryDirectory();self.addCleanup(root.cleanup)
  p=Path(root.name);self.p=p;self.cap=h.limits()
  for m in (patch.object(h,'H',p/'scheduler'),patch.object(t,'J',p/'projects')):
   m.start();self.addCleanup(m.stop)
  self.x={'application':'SUPPORTED','area':'llm','scope':'ainet-v1','problem':'a question'}
  self.d=t.J/l.key(self.x['problem']);self.r=self.d/'00004';self.r.mkdir(parents=True)
  l.put(self.d/'item.json',self.x);(self.r/'sealed').touch()
  self.row=self.d,self.x,self.r,'await_astra'
  self.c=t.folder(self.d,self.r)
 def make(self,plans=None):
  return t.create(self.d,self.r,'same data, paired by sample id, strong control, same wall time',['information','state dynamics'],{'data.csv':b'id,value'},'review',plans=plans)
 def test_snapshot(self):
  self.make()
  with self.assertRaises(ValueError):self.make()
  self.assertEqual(len(list(t.active_cases([self.row]))),1)
  (self.d/'00005').mkdir()
  self.assertEqual(list(t.active_cases([self.row])),[])
  with patch.object(h,'reserve') as reserve:
   t.start(self.c,'A');reserve.assert_not_called()
 def test_files(self):
  for name in ('/abc','../../p','.tmp/xx','a/../b','private/dat','a/hidden.json','a/b//f'):
   with self.assertRaises(ValueError):t.validpath(name)
  home=dict(uid=os.getuid(),base=str(self.p))
  f=self.p/'data';f.write_bytes(b'abc');(self.p/'sym').symlink_to(f)
  self.assertEqual(t.fetch(home,'data'),b'abc')
  with self.assertRaises(OSError):t.fetch(home,'sym')
  with self.assertRaises(ValueError):t.fetch(home,'data',1)
  os.link(f,self.p/'twin')
  with self.assertRaises(ValueError):t.fetch(home,'data')
 def test_paired(self):
  a=[['s1',2,1],['s2',1,2]]
  self.assertEqual(t.paired(dict(A=a,B=a[::-1]))['arms']['A']['wins'],1)
  for bad in (a[:1],[],a+a,[['s1',1,3],a[1]],[['s1',2,float('nan')],a[1]]):
   with self.assertRaises(ValueError):t.paired(dict(A=a,B=bad))
 def test_two_designs(self):
  self.make();prompts=[]
  def ask(a,p,cmd):
   prompts.append(p);k=a.parents[1].name
   return json.dumps(dict(mechanism='valid mechanism '+k,prediction='clear failure mode',prior='https://example.org/p',task='perform the frozen experiment, save the complete scores for '+k))
  with patch.object(h,'reserve',return_value=True),patch.object(h,'ask',side_effect=ask),patch.object(b.m.jury,'searched',return_value=True):
   for k in t.ARMS:t.design(self.c,k)
  self.assertNotIn('valid mechanism A',prompts[1])
  self.assertNotIn('state dynamics',prompts[0])
  self.assertNotIn('information',prompts[1])
  calls=[]
  def submit(*args):calls.append(args)
  ret=t.schedule(list(t.active_cases([self.row])),{},submit,self.cap,3)
  self.assertEqual(len(calls),2);self.assertEqual(ret[3],2)
  ret=t.schedule(list(t.active_cases([self.row])),{a[0]:0 for a in calls},submit,self.cap,3)
  self.assertEqual(len(calls),2)
  self.assertIn(self.d.name,ret[0])
 def test_gate_and_join(self):
  self.make({k:dict(task=k,mechanism=k,prediction=k) for k in t.ARMS})
  for k in t.ARMS:
   a=t.child(self.c,k);r=a/'00001';r.mkdir(parents=True);(r/'sealed').touch()
   l.put(r/'receipt.json',dict(status='success'));l.save(r/'response.txt','REVIEW')
   home=self.p/k;home.mkdir()
   l.put(a/'workspace.json',dict(base=str(home),uid=os.getuid()))
   l.put(home/'paired.json',[['one',3,1 if k=='A' else 2]])
  with patch.object(t,'checkhome',side_effect=lambda x:x):
   t.schedule(list(t.active_cases([self.row])),{},None,self.cap,2)
  self.assertTrue(t.summary(self.c)['eligible'])
  self.assertEqual(list(t.active_cases([self.row])),[])
  self.assertFalse(orders.assignment(self.d,self.r))
 def test_duplicate(self):
  self.make({k:dict(task=k,mechanism='same idea') for k in t.ARMS})
  t.schedule(list(t.active_cases([self.row])),{},None,self.cap,2)
  self.assertFalse(t.summary(self.c)['eligible'])
 def test_eligibility(self):
  self.make()
  a=t.child(self.c,'A');r=a/'00001';r.mkdir(parents=True)
  l.put(a/'item.json',self.x);l.put(a/'workspace.json',dict(origin='trial'));l.save(r/'problem',self.x['problem'])
  l.put(r/'admission.json',dict(status='SUPPORTED',expires=time.time()+60,problem=self.x['problem']))
  l.put(r/'assignment.json',dict(trial='A'))
  with patch.multiple(l,J=t.J,P=self.p,checkhome=lambda x:x),patch.object(l.project_paths,'validate_binding',side_effect=lambda d,x:x):
   self.assertEqual(l.verify(r)[0],'llm')
   l.put(r/'assignment.json',dict(trial='B'))
   with self.assertRaises(ValueError):l.verify(r)
 def test_resumption(self):
  l.put(self.r/'assignment.json',dict(task='do it'));l.save(self.r/'err','no Claude receipt, transport rc=255')
  self.assertTrue(orders.retry_transport((*self.row[:3],'retry')))
  self.assertFalse(orders.retry_transport((*self.row[:3],'retry')))
  self.assertEqual(orders.assignment(self.d,self.r)['source'],'resume-transport')
 def test_pilot(self):
  l.put(self.c/'labels.json',[[2,0,0,i] for i in range(502)]+[[2,1,5,0]])
  res=gateway.score(self.c,dict(A=[1]*502+[3],B=[0]*503))
  self.assertEqual(res['A']['2']['miss_user_min'],0)
  self.assertEqual(res['maxz']['2']['miss_user_min'],5)
  self.assertEqual(res['maxz']['2']['false_blocks'],2)
 def test_prioritize(self):
  self.assertEqual(b.choose(b.allocation([],0,self.cap),('review','method','design')),'method')
  self.assertEqual(b.choose(b.allocation([],0,self.cap),('review',)),'review')
 def test_restart_and_budget(self):
  self.make()
  for k in t.ARMS:
   l.put(self.c/k/'plan.json',dict(mechanism=k,task=k))
   r=t.child(self.c,k)/'00001'
   l.put(r/'admission.json',dict(expires=time.time()+120))
  def unexpected(*args):raise AssertionError('double launch')
  _,listing,_,n=t.schedule(list(t.active_cases([self.row])),{},unexpected,self.cap,3)
  self.assertEqual(n,2)
  self.assertEqual(listing[0]['arms'],dict(A='running',B='running'))
  with patch.object(h,'load',return_value=dict(at=time.time(),initial=70,used=71,start=time.time(),reset=time.time()+36000,blocked=False)):
   self.assertFalse(h.allowed([],'method',time.time(),self.cap))
 def test_fork_review(self):
  l.save(self.r/"response.txt","REVIEW\nprior evidence")
  tag=self.d.name[:10]
  inp=dict(decision='FORK',assessment='operational gap',contract='Use a shared trace, fixed budgets, error, baseline and identical examples.',files=['test.csv'],lenses=['multiscale residual','online allocation'])
  with patch.object(h,'reserve',return_value=True),patch.object(t,'bundle',return_value={'test.csv':b'data'}),patch.object(orders,'P',self.p),patch.object(orders,'ask',return_value=json.dumps({tag:inp})):
   orders.review([self.row])
   self.assertFalse((self.c/'case.json').exists())
  work=orders.ready(self.row)
  self.assertIn('kit',work)
  self.r=self.d/'00005';self.row=(*self.row[:2],self.r,'await_astra')
  self.c=t.folder(self.d,self.r)
  l.put(self.r/'assignment.json',work);l.put(self.r/'receipt.json',dict(status='success'))
  (self.r/'sealed').touch();l.save(self.r/'response.txt','REVIEW\nKIT_READY')
  self.assertTrue(platform.ready(self.row))
  data={'test.csv':b'data',**{'devkit_00004/'+n:b'demo' for n in (*platform.CODE,'expected.json')}}
  with patch.object(t,'bundle',return_value=data),patch.object(platform,'verify',return_value={'api':'test','n':1,'runs':[{},{}],'expected_sha':'test'}):
   platform.freeze(self.row)
  self.assertEqual(l.load(self.c/'case.json')['scorer'],'fixed')
  self.assertNotIn('expected.json',l.load(self.c/'case.json')['files'])
  self.assertFalse(orders.ready(self.row))
  self.assertEqual(t.state(self.c,'A'),'design')
  for k in t.ARMS:l.put(self.c/k/'plan.json',dict(blocked='no evidence for deployment'))
  t.schedule(list(t.active_cases([self.row])),{},None,self.cap,2)
  with patch.object(h,'reserve',return_value=True),patch.object(orders,'P',self.p),patch.object(orders,'ask',return_value=json.dumps({tag:dict(decision='HOLD',assessment='insufficient until field trace')})) as ask:
   orders.review([self.row])
   self.assertIn('independent_trials',ask.call_args.args[1])
   self.assertEqual(orders.assignment(self.d,self.r)['decision'],'HOLD')
 def test_incomplete_arm(self):
  self.make({'A':dict(blocked='no usable input'),'B':dict(mechanism='x',task='y')})
  t.schedule(list(t.active_cases([self.row])),{},None,self.cap,2)
  self.assertFalse(t.summary(self.c)['eligible'])
 def test_only_engineering_faults_retry(self):
  l.put(self.r/'assignment.json',dict(task='do it'));l.save(self.r/'err','wrong model')
  self.assertFalse(orders.retry_transport((*self.row[:3],'retry')))
 def test_delivery_manifest(self):
  self.make_kit()
  a=l.load(self.r/'assignment.json')
  note=platform.delivery_note(a)
  self.assertIn('\nREVIEW\nKIT_READY\n',note)
  self.assertEqual(platform.delivery_note({'trial':'A'}),'')
  with patch.object(t,'bundle',side_effect=FileNotFoundError) as get:
   platform.freeze(self.row)
  self.assertEqual(get.call_args.args[1][1:],note.splitlines()[2:6])
  self.assertIn('kit/expected.json',note.splitlines())
 def test_bad_marker_stays_blocked(self):
  self.make_kit()
  l.save(self.r/'response.txt','REVIEW\nKIT_READY 来源=不完整')
  with patch.object(t,'bundle') as bundle:
   platform.freeze(self.row)
   bundle.assert_not_called()
  self.assertEqual(l.load(self.r/'preflight.json')['status'],'blocked')
  self.assertFalse((self.c/'case.json').exists())
 def test_kit_repair(self):
  self.make_kit()
  with patch.object(t,'bundle',side_effect=FileNotFoundError('missing input')):
   platform.freeze(self.row)
   task=orders.assignment(self.d,self.r)
   self.assertEqual(task['kit']['attempt'],2)
   self.assertFalse((self.c/'case.json').exists())
   self.make_kit(task,'00005')
   platform.freeze(self.row)
   self.assertFalse(orders.assignment(self.d,self.r))
   self.assertEqual(l.load(self.r/'preflight.json')['status'],'failed')
   self.assertEqual(orders.queued([self.row]),[self.row])
 def make_kit(self,order=None,n='00004'):
  self.r=self.d/n;self.row=(*self.row[:2],self.r,'await_astra')
  self.c=t.folder(self.d,self.r)
  l.put(self.r/'assignment.json',order or dict(kit=dict(attempt=1,files={'data.csv':'abc'},prefix='kit',source='test',contract='stable')))
  l.put(self.r/'receipt.json',dict(status='success'));(self.r/'sealed').touch()
  l.save(self.r/'response.txt','REVIEW\nKIT_READY')
 def test_batch(self):
  ts=time.time()
  self.assertFalse(b.review_batch([self.row],ts,self.cap,True))
  self.assertTrue(b.review_batch([self.row],ts+301,self.cap,True))
  self.assertTrue(b.review_batch([self.row],ts,self.cap,False))
  self.assertTrue(b.review_batch([self.row]*3,ts,self.cap,True))
  self.assertTrue(b.review_batch([(self.d,self.x,None,'waiting')],ts,self.cap,True))
 def test_preflight(self):
  files=dict.fromkeys(platform.CODE,b'x'*60)
  with self.assertRaises(ValueError):platform.verify({'data.csv':b'x'},b'[]')
  expected=b'[["a",2],["b",3]]'
  for bad in (dict(b=3,a=2),dict(a=2),dict(a=2,b=0)):
   with patch.object(platform,'replay',side_effect=[(dict(a=2,b=3),{}),(bad,{})]):
    with self.assertRaises(ValueError):platform.verify(files,expected)
  for invalid in (b'[]',b'[["a",1],["a",2]]',b'[["a",NaN]]',b'[["a",true]]'):
   with self.assertRaises(ValueError):platform.table(invalid)
 def test_controller_ignores_branch_scores(self):
  files={'run_dev.py':b'pass','api.md':b'x'*41,'reference.py':b'pass'}
  t.create(self.d,self.r,'same data, paired by sample id, strong control, same wall time',['information','state dynamics'],files,'review','fixed')
  base=b'[["a",3],["b",4]]'
  l.put(self.c/'preflight.json',dict(expected_sha=t.digest(base),runs=[{},{}],n=2))
  (self.c/'baseline.json').write_bytes(base)
  (self.c/'A').mkdir()
  home=dict(uid=os.getuid(),base=str(self.p));(self.p/'candidate.py').write_bytes(b'test')
  l.put(self.p/'paired.json',[['a',3,-10000]])
  with patch.object(platform,'replay',return_value=(dict(a=7,b=2),{})):
   self.assertEqual(platform.score(self.c,'A',home)[0],[['a',3,7],['b',4,2]])
  with patch.object(platform,'replay',return_value=(dict(b=2),{})):
   with self.assertRaises(ValueError):platform.score(self.c,'A',home)
  (self.c/'inputs/run_dev.py').write_text('changed')
  with self.assertRaises(ValueError):platform.score(self.c,'B',home)
 def test_full_replay(self):
  # Same boundary as production, with all model responses and public data supplied here.
  if os.getuid()!=0:self.skipTest('local offline CPU sandbox requires the lab controller')
  from contextlib import nullcontext
  source={'events.csv':b'3,4'}
  v=dict(files=list(source),lenses=['local evidence','group evidence'],assessment='public data',
         contract='Use both public samples with the same two decisions and same loss.')
  with patch.object(t,'bundle',return_value=source):platform.request(self.d,self.r,v,'test')
  work=orders.ready(self.row)
  self.make_kit(work,'00005')
  pack=dict(source)
  for key,value in {
   'api.md':b'Provide loss(x) returning a finite value for the given event.',
   'reference.py':b'def loss(x):return x',
   'run_dev.py':b"""import candidate,json
xs=open('events.csv').read().split(',')
json.dump([[str(i),candidate.loss(int(x))] for i,x in enumerate(xs)],open('losses.json','w'))""",
   'expected.json':b'[["0",3],["1",4]]'}.items():pack['devkit_00004/'+key]=value
  with patch.object(t,'bundle',return_value=pack):
   with patch.object(platform,'slot',return_value=nullcontext(False)):
    platform.freeze(self.row)
   self.assertTrue((self.r/'compute-wait.json').exists())
   self.assertFalse((self.r/'preflight.json').exists())
   self.assertTrue(platform.ready(self.row))
   # Isolate the two-row sandbox fixture from unrelated host I/O pressure.
   self.enterContext(patch.object(platform,'slot',side_effect=lambda *args:nullcontext(True)))
   platform.freeze(self.row)
  self.assertEqual(l.load(self.r/'preflight.json')['status'],'passed',l.load(self.r/'preflight.json'))
  for k,op in zip(t.ARMS,('-','+')):
   l.put(self.c/k/'plan.json',dict(mechanism=k,task=k))
   a=t.child(self.c,k);r=a/'00001';l.put(r/'receipt.json',dict(status='success'))
   l.save(r/'response.txt','REVIEW');(r/'sealed').touch()
   home=self.p/k;home.mkdir()
   l.put(a/'workspace.json',dict(base=str(home),uid=os.getuid()))
   (home/'candidate.py').write_text('def loss(x):return x'+op+'1')
   l.put(home/'paired.json',[['fake',100,0]])
  def submit(key,f,c):f(c)
  with patch.object(t,'checkhome',side_effect=lambda x:x):
   with patch.object(platform,'slot',return_value=nullcontext(False)):
    t.schedule(list(t.active_cases([self.row])),{},submit,self.cap,2)
   self.assertFalse((self.c/'comparison.json').exists())
   self.assertTrue((self.c/'compute-wait.json').exists())
   t.schedule(list(t.active_cases([self.row])),{},submit,self.cap,2)
  v=t.summary(self.c)
  self.assertTrue(v['eligible'])
  self.assertEqual(v['scores']['baseline'],3.5)
  self.assertEqual([a['mean'] for a in v['scores']['arms'].values()],[2.5,4.5])
  self.assertFalse(platform.ready(self.row))
