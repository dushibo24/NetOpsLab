from pathlib import Path
from unittest.mock import patch
from contextlib import chdir
import os,time,tempfile,unittest
import agent_cleanup as a,resource_gate as g,hybrid_ops as h,idle_cache as caches,hybrid_cc as cc
from ledger import put,load
class Maintenance(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  self.p=Path(tmp.name);self.base=self.p/'workspace';self.base.mkdir()
  self.enterContext(patch.object(a,'J',self.p/'projects'))
  self.enterContext(patch.object(g,'ROOT',self.p/'resources'))
  self.enterContext(patch.object(a,'checkhome',side_effect=lambda home:home))
  self.d=a.J/('a'*64);self.r=self.d/'00001';self.r.mkdir(parents=True)
  put(self.d/'workspace.json',dict(base=str(self.base),uid=os.getuid()))
  self.cfg=load(g.POLICY)
 def test_real_threshold(self):
  self.assertFalse(a.due(dict(charged_bytes=12*g.G,tracked_bytes=89*g.G),self.cfg))
  self.assertTrue(a.due(dict(charged_bytes=90*g.G),self.cfg))
  self.assertTrue(a.due(dict(tracked_bytes=90*g.G),self.cfg))
  self.assertEqual(cc.route('cleanup','kimi'),'deepseek-public')
 def test_live_and_branch(self):
  g.observe(self.base.name,91*g.G,time.time()-1)
  self.assertEqual(a.reminder(self.p/'branch'/'00001'),'')
  self.assertIn('存储提醒',a.reminder(self.r))
  self.assertEqual('',a.reminder(self.r))
  a.finish(self.r)
  self.assertIn('checked',load(a.key(self.d)/'notice.json'))
 def test_cache_identity(self):
  self.enterContext(chdir(self.base))
  root=Path('.cache/go-build');folder=root/'00';folder.mkdir(parents=True)
  (root/'README').write_text('cached build artifacts from the Go build system')
  keep=folder/'experiment.json';keep.write_text('keep')
  path=folder/('0'*64+'-d')
  link=folder/('0'*64+'-a');link.symlink_to('experiment.json')
  # Use tiny fixture files and emulate occupied block counts.
  from types import SimpleNamespace
  original=Path.lstat
  def fake(p):
   s=original(p)
   if p!=path:return s
   return SimpleNamespace(**{k:getattr(s,k) for k in ('st_mode','st_uid','st_nlink','st_ino','st_size','st_mtime_ns','st_ctime_ns')},st_blocks=70000)
  self.enterContext(patch.object(Path,'lstat',fake))
  path.write_bytes(b'a')
  v=caches.run([])['items']
  self.assertEqual(v[0]['files'],1)
  path.write_bytes(b'changed')
  with self.assertRaises(ValueError):caches.run(v)
  self.assertTrue(path.exists())
  caches.run(caches.run([])['items'])
  self.assertTrue(link.is_symlink());self.assertFalse(path.exists());self.assertEqual(keep.read_text(),'keep')
 def test_idle_selection(self):
  with patch.object(h,'cc',return_value='{"remove":[-1],"reason":"invalid"}'):
   with self.assertRaises(ValueError):a.choose(self.d,self.r,[{}])
  with patch.object(h,'cc',return_value='{"remove":[],"reason":"keep"}'):
   self.assertEqual(a.choose(self.d,self.r,[{}]),[])
 def test_sweep_does_not_conflict(self):
  self.enterContext(patch.object(h,'active',return_value=True))
  g.observe(self.base.name,91*g.G,time.time()-1)
  check=self.enterContext(patch.object(a,'inspect',return_value={'items':[{}]}))
  a.sweep();check.assert_not_called()
  s=self.r/'sealed';s.touch();os.utime(s,(1,1))
  def restart(*args):
   (self.d/'00002').mkdir()
   return [{}]
  with patch.object(a,'choose',side_effect=restart):a.sweep()
  self.assertEqual(check.call_count,1)
  self.assertEqual(load(g.ROOT/'cleanup.json')['released'],0)
