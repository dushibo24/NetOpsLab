import unittest,hashlib,tempfile,json,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from contextlib import nullcontext
import timing,verified_fetch as vf,hybrid_manager as b,priorities as p,tools,tool,ledger

class Transfer(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  self.root=Path(tmp.name)
  self.url='https://zenodo.org/api/records/10/files/test.dat/content'
  self.data=b'abcdefgh'
  self.sha=hashlib.sha256(self.data).hexdigest()
  self.digest='sha256:'+self.sha
  self.sent=Mock(side_effect=lambda f,n,d,k:(f.read(),n,d,k))
 def fetch(self):
  return vf.receive(self.url,len(self.data),self.digest,self.root,self.sent)
 def stub(self,cmd,**kw):
  start,stop=map(int,cmd[cmd.index('--range')+1].split('-'))
  chunk=self.data[start:stop+1]
  Path(cmd[cmd.index('-o')+1]).write_bytes(chunk[:3])
  headers=f'HTTP/1.1 200 Connection established\r\n\r\nHTTP/2 206\r\ncontent-range: bytes {start}-{stop}/{len(self.data)}\r\n\r\n'
  return SimpleNamespace(stdout=headers.encode(),returncode=18 if len(chunk)>3 else 0)
 def test_resume(self):
  with patch.object(vf.subprocess,'run',side_effect=self.stub):
   self.assertEqual(self.fetch(),(self.data,8,self.sha,3))
  self.assertFalse(list(self.root.iterdir()))
 def test_bad_range(self):
  def bad(*args,**kw):
   ret=self.stub(*args,**kw)
   ret.stdout=ret.stdout.replace(b'0-7',b'1-8')
   return ret
  with patch.object(vf.subprocess,'run',side_effect=bad),self.assertRaisesRegex(ValueError,'range'):self.fetch()
  self.sent.assert_not_called()
 def test_damaged(self):
  self.digest='sha256:'+'0'*64
  with patch.object(vf.subprocess,'run',side_effect=self.stub),self.assertRaisesRegex(ValueError,'checksum'):self.fetch()
  self.sent.assert_not_called()
  self.assertFalse(list(self.root.iterdir()))
 def test_fail_closed(self):
  with patch.object(vf.subprocess,'run') as run:
   for url in ('http://zenodo.org/records/5/files/a',self.url+'?x=y',self.url.replace('org','org.example'),self.url.replace('test.dat','..')):
    with self.assertRaises(ValueError):vf.receive(url,8,self.digest,self.root,self.sent)
   for size in (0,2**30+1,True):
    with self.assertRaises(ValueError):vf.receive(self.url,size,self.digest,self.root,self.sent)
   run.assert_not_called()
 def test_integrated_fetch(self):
  r=self.root/'00001';r.mkdir()
  b.put(r.parent/'item.json',dict(scope=p.TRAFFIC))
  import copy,records as route
  with patch.object(tools,'verify',return_value=('ml',dict(uid=123456,base='.'))),patch.object(tool,'tools',copy.deepcopy(tool.tools)),patch.object(tool,'setup'),patch.object(tool,'logdir',r,create=True),patch.object(tool,'handle',tool.handle),patch.object(tool,'fetch',return_value='ordinary') as raw,patch.object(tool,'push',return_value='ok '),patch.object(tools,'slot',return_value=nullcontext(True)),patch.object(tools.ml_space,'check_fetch') as check,patch.object(route,'approved',return_value=True),patch.object(vf.subprocess,'run',side_effect=self.stub):
   tools.setup(r)
   args=dict(url=self.url,filename='a')
   self.assertEqual(tool.handle('fetch',args),'ordinary')
   out=tool.handle('fetch',dict(args,size_bytes=8,checksum=self.digest))
   self.assertIn(self.sha,out)
   self.assertEqual(check.call_count,2)
   self.assertEqual(raw.call_count,1)
   self.assertEqual([json.loads(l)['event'] for l in (r/'actions.jsonl').read_text().splitlines()],['request','result']*2)

class Latency(unittest.TestCase):
 def test_clip(self):
  with tempfile.TemporaryDirectory() as tmp:
   r=Path(tmp)
   events=[(1,'request','run'),(6,'exit',''),(7,'result','run'),(9,'request','fetch'),(11,'error','fetch'),(15,'request','flash_agent')]
   (r/'actions.jsonl').write_text(''.join(json.dumps(dict(at=f'1970-01-01T00:00:{t:02d}+00:00',event=e,tool=k,reason='wall timeout'))+'\n' for t,e,k in events)+'{')
   self.assertEqual(timing.elapsed(r,5,19),dict(wall_s=14,run_s=2,fetch_s=2,agent_s=4,fetch_errors=1,run_timeouts=1))
 def test_lane_and_kit(self):
  with tempfile.TemporaryDirectory() as tmp:
   def row(i,lane,active=False):
    d=Path(tmp)/('%064x'%i)
    x=dict(area='ml' if lane=='ml' else 'llm',scope=p.SCOPES[lane])
    if not active:return d,x,None,'waiting'
    r=d/'00001'
    b.put(r/'assignment.json',dict(task='running'))
    return d,x,r,'running'
   active=[row(i,n,True) for i,n in enumerate(['ml','gateway','scale','pure'])]
   kit,plain,gap=row(10,'ml'),row(11,'scale'),row(12,'llm')
   candidates=[kit,plain,gap]
   def ready(v):
    if v not in candidates:return {}
    return dict(at='2026-01-01T00:00:00+00:00',kit='yes' if v==kit else None)
   with patch.object(b.orders,'ready',side_effect=ready):
    self.assertEqual(list(b.order(active+candidates,[],{})),[gap,kit,plain])
    back=timing.backlog(candidates,{},timing.stamp(ready(kit)['at'])+7200)
    self.assertEqual(back[p.ML],dict(queued=1,kits=1,oldest_min=120))
   cap=dict(research_parallel=5,pure_parallel=1,total_parallel=8,trial_parallel=2)
   jobs={v[0].name:None for v in (kit,gap)}
   self.assertEqual(b.pending_starts(active+candidates,jobs),set(jobs))
 def test_score_windows(self):
  import os
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)
   for n,(scorer,end,ok) in enumerate([('fixed',11,True),('fixed',17,False),('paired',13,False),('fixed',24,True)]):
    c=root/'trials'/'example'/str(n)
    ledger.put(c/'case.json',dict(at='1970-01-01T00:00:07+00:00',scorer=scorer))
    ledger.put(c/'comparison.json',dict(eligible=ok))
    os.utime(c/'comparison.json',(end,end))
   result=timing.comparisons(root,'example',8,20)
   self.assertEqual(result['fixed'],dict(scored=1,scored_elapsed_s=4,unscored=1,pending=1))
   self.assertEqual(result['paired'],dict(unscored=1))
   self.assertEqual(timing.comparisons(root,'example',4,9)['fixed'],dict(frozen=3,pending=3))
