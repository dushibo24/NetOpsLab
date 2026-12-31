import tempfile,json,base64,io,zipfile,unittest,os,time
from pathlib import Path
from unittest.mock import patch,Mock
import ascend as a,ascend_node as node,hybrid_ops as h,tool,jury
from ledger import put,save,load

class NodeTests(unittest.TestCase):
 def test_inventory(self):
  data='''| 2    910B3 | OK | 92.3 23 0 / 0 |
| 0 | 0000:A2:00.0 | 0 0 / 0 3203 / 65536 |
| 7    910B3 | OK | 98.3 21 0 / 0 |
| 0 | 0000:07:00.0 | 0 0 / 0 3203 / 65536 |
| No running processes found in NPU 2     |'''
  v=node.parse(data)
  self.assertTrue(node.free(v[2]))
  self.assertFalse(node.free(v[7]))
  self.assertFalse(node.free({}))
  for k,x in [('util',1),('health','Warning'),('no_process',False),('used',5000),('total',0)]:
   self.assertFalse(node.free(dict(v[2],**{k:x})))
 def test_lease_and_recheck(self):
  good=dict(no_process=True,health='OK',util=0,total=65536,used=3204)
  with tempfile.TemporaryDirectory() as tmp,patch.object(node,'ROOT',Path(tmp)),patch.object(node.time,'sleep'),patch.object(node,'read',return_value={2:good}):
   with node.lease(0):
    i,lock=node.select({0:good,1:good,2:good})
    self.assertEqual(i,2)
    with lock:self.assertEqual(node.select({0:good,2:good}),(None,None))
    with node.lease(1) as released:self.assertTrue(released)
 def test_container(self):
  cmd=node.command(6,'image',120,'job')
  for v in ['--network=none','--read-only','--cap-drop=ALL','--user=65534:65534','--security-opt=no-new-privileges','--rm']:
   self.assertIn(v,cmd)
  self.assertNotIn('--privileged',cmd)
  self.assertEqual([s for s in cmd if s.startswith('--device=/dev/davinci') and 'manager' not in s],['--device=/dev/davinci6:/dev/davinci6:rw'])
  self.assertTrue(all(x.endswith(',readonly') for x in cmd if x.startswith('type=bind')))
 def test_status_failure(self):
  with tempfile.TemporaryDirectory() as d,patch.object(a,'STATE',Path(d)/'a'),patch.object(a,'request',side_effect=TimeoutError):
   self.assertEqual(a.status()['status'],'unavailable')
   self.assertNotIn('idle',a.status(False))
class Orders(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);p=Path(tmp.name)
  self.r=p/'projects'/('a'*64)/'00001';self.r.mkdir(parents=True)
  self.home=dict(base=str(p),uid=os.getuid())
  save(p/'x.py','print(1)')
  self.order=dict(decision='RUN',project=self.r.parent.name,gpu_once_seconds=50)
  put(self.r/'assignment.json',self.order)
  self.enterContext(patch.object(a,'verify',return_value=('ml',self.home)))
  self.enterContext(patch.object(a,'P',p))
  save(p/'ascend_node.py','test')
  self.enterContext(patch.object(h,'active',return_value=True))
  self.enterContext(patch.object(a.gate,'check_storage'))
  self.enterContext(patch.object(tool,'logdir',self.r,create=True))
  self.request=self.enterContext(patch.object(a,'request'))
  self.enterContext(patch.object(a,'save_files'))
 def test_input(self):
  b,dst,hashes=a.package(self.home,'x.py','','out.json')
  self.assertEqual(dst,['out.json'])
  with zipfile.ZipFile(io.BytesIO(b)) as z:self.assertEqual(z.read('input/x.py'),b'print(1)')
  (Path(self.home['base'])/'link.py').symlink_to('x.py')
  for n in ['../src.py','/etc/x.py','link.py','secret.py','holdout.py']:
   with self.assertRaises((ValueError,OSError)):a.package(self.home,n,'','')
  with self.assertRaises(ValueError):a.receive({'bad':'eA=='},['out'])
 def test_deferred_then_success(self):
  self.request.return_value={'status':'busy'}
  self.assertTrue(a.invoke(self.r,'x.py').startswith('DEFERRED'))
  self.assertFalse((self.r/'gpu_attempt').exists())
  self.request.return_value=dict(status='ran',card=4,result=dict(rc=0,log='measured',files={}))
  self.assertTrue(a.invoke(self.r,'x.py').startswith('exit 0 '))
  self.assertEqual(self.request.call_args.args[1],50)
  self.assertTrue(a.invoke(self.r,'x.py').startswith('DEFERRED'))
  self.assertEqual(self.request.call_count,2)
  self.assertEqual(len(jury.traces(self.r)[1]),1)
  self.assertEqual(load(next((self.r/'accelerator').glob('*.json')))['card'],4)
 def test_restrictions(self):
  for change in [dict(trial='A'),dict(kit='prepare'),dict(decision='HOLD'),dict(project='unrelated')]:
   put(self.r/'assignment.json',dict(self.order,**change))
   with self.assertRaises(ValueError):a.invoke(self.r,'x.py')
  put(self.r/'assignment.json',dict(self.order,gpu_once_seconds=0))
  self.assertTrue(a.invoke(self.r,'x.py').startswith('DEFERRED'))
  self.request.assert_not_called()
 def test_pause_or_expiry(self):
  with patch.object(h,'active',return_value=False):
   with self.assertRaises(ValueError):a.invoke(self.r,'x.py')
  with patch.object(a,'verify',side_effect=ValueError):
   with self.assertRaises(ValueError):a.invoke(self.r,'x.py')
  self.request.assert_not_called()
 def test_error_not_success(self):
  self.request.return_value=dict(status='timeout',card=0)
  self.assertTrue(a.invoke(self.r,'x.py').startswith('exit 124 '))
  self.assertFalse(jury.traces(self.r)[1])

class CacheTests(unittest.TestCase):
 def setUp(self):
  self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
  self.enterContext(patch.object(node,'ROOT',self.root))
  self.enterContext(patch.multiple(node,CACHE_LIMIT=50,TRIM_AT=45,TRIM_TO=40,RESERVE=10))
 def store(self,b):
  key=node.hashlib.sha256(b).hexdigest()
  result=node.stage({key:len(b)},key,io.BytesIO(b))
  return key,result['status']
 def test_pin_and_lru(self):
  import contextlib
  k,_=self.store(b'a'*20)
  with contextlib.ExitStack() as stack:
   mounts=node.pin({k:20},stack)
   self.assertIn('/ml-cache/'+k+',readonly',mounts[1])
   other,_=self.store(b'b'*20)
   newest,code=self.store(b'c'*11)
   self.assertEqual(code,'stored')
   self.assertEqual(node.stage({k:20,other:20})['missing'],[other])
   self.assertEqual(node.usage()['cache_bytes'],31)
   self.assertEqual(self.store(b'd'*31)[1],'busy')
   self.assertTrue((self.root/'inputs'/k).is_file())
  self.assertEqual(self.store(b'd'*31)[1],'stored')
  self.assertEqual(node.usage()['cache_bytes'],31)
 def test_atomicity_and_limits(self):
  key=node.hashlib.sha256(b'abc').hexdigest()
  for data in [b'a',b'abd',b'abcd']:
   with self.assertRaises(ValueError):node.stage({key:3},key,io.BytesIO(data))
   self.assertEqual(list((self.root/'inputs').iterdir()),[])
  with patch.object(node.shutil,'disk_usage',return_value=Mock(free=12)):
   self.assertEqual(self.store(b'abc')[1],'busy')
  for k,size in [(key,51),('../file',1),(key,-1)]:
   with self.assertRaises(ValueError):node.stage({k:size})
  self.assertEqual(self.store(b'abc')[1],'stored')
  self.assertEqual(self.store(b'abc')[1],'hit')
 def test_cached_payload(self):
  p=self.root
  (p/'t.py').write_text('print(1)')
  for name in ('a.dat','b.dat'):(p/name).write_bytes(b'a'*2**20)
  def simulated(plan,key='',data=b''):return node.stage(plan,key,data)
  with patch.object(a,'stage',side_effect=simulated),patch.multiple(node,CACHE_LIMIT=2**30,TRIM_AT=2**29,TRIM_TO=2**28):
   for i in range(2):
    stats={}
    b,dst,sha=a.package(dict(base=str(p),uid=os.getuid()),'t.py','a.dat,b.dat','',cache=stats)
    self.assertLess(len(b),2048)
    self.assertEqual(stats,dict(files=1,uploaded_bytes=(1-i)*2**20,reused_bytes=i*2**20))
    with zipfile.ZipFile(io.BytesIO(b)) as z:
     self.assertEqual(json.loads(z.read('job.json'))['cached'],{k:sha[k] for k in ('a.dat','b.dat')})
     self.assertNotIn('input/a.dat',z.namelist())
