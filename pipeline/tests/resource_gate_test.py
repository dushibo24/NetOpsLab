from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
import resource_gate as g
from ledger import load,put
G=g.G
class Feedback(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  self.p=Path(tmp.name)
  self.enterContext(patch.object(g,'ROOT',self.p))
  self.cfg=load(g.POLICY)
  self.v=dict(cores=128,load=22,ram_free=50*G,free=800*G,cpu=1,ram=0,io=0)
 def test_dynamic(self):
  self.assertEqual(g.budget(self.v,self.cfg,0)['launch_budget'],4)
  self.assertEqual(g.budget(dict(self.v,ram_free=24*G),self.cfg,0)['launch_budget'],1)
  for k,v in dict(free=120*G,ram_free=12*G,load=120,cpu=22,ram=8,io=60).items():
   self.assertFalse(g.budget(dict(self.v,**{k:v}),self.cfg,0)['launch_budget'])
  self.assertGreater(g.budget(self.v,self.cfg,12*G)['launch_budget'],0)
  self.assertIn('growth',g.budget(self.v,self.cfg,100*G)['reasons'])
 def test_sensor_loss(self):
  with patch.object(g,'measure',side_effect=OSError):
   self.assertEqual(g.snapshot()['launch_budget'],0)
 def test_ramp(self):
  with patch.object(g,'snapshot',return_value=dict(reasons=[],cpu_spare=6,ram_spare_gib=4)):
   with patch.object(g.time,'time',return_value=10):
    self.assertTrue(g.take_compute(False));self.assertFalse(g.take_compute(False))
    self.assertTrue(g.take_compute(True))
   with patch.object(g.time,'time',return_value=15):self.assertTrue(g.take_compute(False))
 def test_net_growth(self):
  for t,n in [(1,8),(301,9),(600,12),(900,11)]:g.observe('a',n*G,t)
  g.observe('b',10*G,1);g.observe('b',4*G,900)
  self.assertEqual(g.disk(901)['growth_bytes'],3*G)
  self.assertEqual(g.disk(86400+400)['growth_bytes'],2*G)
  self.assertEqual(g.disk(86400+990)['growth_bytes'],0)
 def test_download_charge(self):
  with patch.object(g.shutil,'disk_usage',return_value=type('Disk',(),dict(free=700*G))()):
   put(self.p/'downloads.json',dict(log=[[g.time.time(),99*G]]))
   g.charge_download(self.p/'x',G)
   with self.assertRaises(ValueError):g.charge_download(self.p,1)
   self.assertEqual(g.disk(g.time.time())['download_bytes'],100*G)
 def test_prior_usage_and_growth(self):
  import time
  d=self.p/'x';p=self.p/'workspace';p.mkdir()
  put(d/'workspace.json',{'base':str(p)})
  g.observe('workspace',8*G,time.time()-300)
  self.assertTrue(g.workspace_allowed(d))
  g.observe('workspace',11*G,time.time())
  self.assertTrue(g.workspace_allowed(d))
  g.observe('workspace',108*G,time.time()+1)
  self.assertFalse(g.workspace_allowed(d))
  with patch.object(g.shutil,'disk_usage',return_value=type('Disk',(),dict(free=700*G))()):
   self.assertEqual(g.tool_block(p,'run',{}),'')
   self.assertEqual(g.tool_block(p,'fetch',{}),'daily lab growth')
 def test_reserve_until_observed(self):
  import time
  with patch.object(g.shutil,'disk_usage',return_value=type('Disk',(),dict(free=700*G))()):
   g.observe('w',3*G,time.time()-20)
   t=g.charge_download(self.p/'w',G)
   self.assertEqual(g.disk(time.time())['pending_bytes'],G)
   g.finish_copy(t)
   self.assertEqual(g.disk(time.time())['charged_bytes'],G)
   g.observe('w',4*G,time.time()+1)
   self.assertEqual(g.disk(time.time())['pending_bytes'],0)
   self.assertEqual(g.disk(time.time())['charged_bytes'],G)
 def test_storage_ramp_and_bulk(self):
  self.assertTrue(g.budget(self.v,self.cfg,90*G)['storage_slow'])
  self.assertLess(g.budget(self.v,self.cfg,95*G)['launch_budget'],g.budget(self.v,self.cfg,0)['launch_budget'])
  self.assertGreater(g.budget(self.v,self.cfg,99*G)['launch_budget'],0)
  with self.assertRaises(ValueError):g.enforce_bulk(self.cfg,dict(a=98*G),'w',G)
  with self.assertRaises(ValueError):g.enforce_bulk(self.cfg,dict(w=98*G),'w',G)
  g.enforce_bulk(self.cfg,dict(w=98*G),'w',100)
 def test_race_retry(self):
  with patch.object(g,'size',side_effect=[OSError(),17]):
   g.sample(self.p)
  self.assertEqual(g.disk(g.time.time())['tracked_bytes'],17)
 def test_failed_scan_keeps_last_measurement(self):
  import time
  ts=time.time()
  g.observe(self.p.name,G,ts-800)
  g.observe(self.p.name,2*G,ts-400)
  with patch.object(g,'size',side_effect=OSError()):
   with self.assertRaises(OSError):g.sample(self.p)
  self.assertEqual(g.disk(time.time())['growth_bytes'],G)
 def test_partial_copy_settles_to_actual_bytes(self):
  import time
  with patch.object(g.shutil,'disk_usage',return_value=type('Disk',(),dict(free=700*G))()):
   g.observe('w',G,time.time()-60)
   ticket=g.charge_download(self.p/'w',G)
   g.finish_copy(ticket)
   g.observe('w',G+1024,time.time()+1)
   self.assertEqual(g.disk(time.time())['charged_bytes'],1024)
