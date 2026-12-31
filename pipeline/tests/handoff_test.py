import json,tempfile,unittest,zipfile,os
from pathlib import Path
from unittest.mock import patch
import handoff as x,trial as t,judgment as j
from ledger import put,load
class Delivery(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  self.p=p=Path(tmp.name)
  self.enterContext(patch.object(x,'J',p/'projects'))
  self.enterContext(patch.object(x.h,'H',p/'scheduler'))
  self.enterContext(patch.object(x.gate,'ROOT',p/'usage'))
  self.enterContext(patch.object(x.gate,'check_storage'))
  self.enterContext(patch.object(x,'checkhome',side_effect=lambda v:v))
  self.d=d=x.J/('1'*64);self.c=c=x.h.H/'trials'/d.name/'00001'
  (d/'00001').mkdir(parents=True);(d/'00001'/'sealed').touch()
  self.base=p/'workspace';self.base.mkdir(mode=0o700)
  put(d/'workspace.json',dict(base=str(self.base),uid=os.getuid()))
  files={k:t.digest(b'public') for k in ['reference.py','api.md','run_dev.py']}
  put(c/'case.json',dict(project=d.name,after=c.name,scorer='fixed',files=files,source='test'))
  (c/'inputs').mkdir()
  for k in files:(c/'inputs'/k).write_bytes(b'public')
  (c/'baseline.json').write_bytes(b'not for worker')
  arms={}
  for k in 'AB':
   (c/k).mkdir(); (c/k/'candidate.py').write_bytes(k.encode())
   arms[k]=dict(module_sha=t.digest(k.encode()),sha256=t.digest(b'results'))
  put(c/'comparison.json',dict(eligible=True,status=dict(A='done',B='done'),outcome='scored',source='test',input_hashes=files,arms=arms))
 def test_two_rounds_integrity(self):
  v,=x.ensure(self.d);dest=self.base/v['file'];ino=dest.stat().st_ino
  self.assertEqual(x.status(self.d)[0]['state'],'verified')
  self.assertEqual(x.ensure(self.d),[v]);self.assertEqual(dest.stat().st_ino,ino)
  with zipfile.ZipFile(dest) as f:
   self.assertEqual(set(f.namelist()),{'manifest.json','A.py','B.py','inputs/api.md','inputs/run_dev.py','inputs/reference.py'})
   for k,sha in json.loads(f.read('manifest.json'))['files'].items():self.assertEqual(t.digest(f.read(k)),sha)
  self.assertIn(v['sha256'],x.notice([v]))
  self.assertFalse(x.ensure(self.c/'A'/self.d.name))
  dest.unlink();self.assertEqual(x.ensure(self.d),[v])
 def test_mismatch_and_unpaired(self):
  (self.c/'A'/'candidate.py').write_bytes(b'new')
  self.assertEqual(x.ensure(self.d)[0]['state'],'blocked')
  self.assertFalse(list(self.base.iterdir()))
  p=self.c/'comparison.json';put(p,dict(load(p),eligible=False))
  self.assertEqual(x.ensure(self.d),[])
 def test_no_replace_or_follow(self):
  v,=x.ensure(self.d);p=self.base/v['file'];p.unlink()
  target=self.p/'old';target.write_bytes(b'kept');p.symlink_to(target)
  self.assertEqual(x.ensure(self.d)[0]['state'],'blocked')
  self.assertEqual(target.read_bytes(),b'kept')
 def test_wrong_project(self):
  p=self.c/'case.json';put(p,dict(load(p),project='other'))
  self.assertEqual(x.ensure(self.d)[0]['state'],'blocked')
 def test_missing_inputs(self):
  (self.c/'inputs'/'run_dev.py').write_bytes(b'modified')
  self.assertEqual(x.ensure(self.d)[0]['state'],'blocked')
 def test_calibration_separates_tasks(self):
  rows=[dict(project=str(i),forecast=dict(p=.4,kind='method'),resolution=dict(result='missed')) for i in range(12)]
  rows+= [dict(project=str(i),forecast=dict(p=.2,kind='setting'),resolution=dict(result='unknown')) for i in range(15)]
  data=j.calibration(rows)
  self.assertEqual(data['method']['signal'],'over')
  self.assertEqual(data['setting']['signal'],'insufficient')
  self.assertEqual(j.calibration([rows[0]]*100)['method']['signal'],'insufficient')
 def test_prompt_boundary(self):
  import research
  from contextlib import nullcontext
  self.enterContext(patch.object(research,'J',x.J))
  self.enterContext(patch.object(research,'lease',return_value=nullcontext()))
  call=self.enterContext(patch.object(x.h,'cc'))
  v,=x.ensure(self.d)
  for trial in [False,True]:
   r=self.d/('00003' if trial else '00002')
   put(r/'assignment.json',dict(trial=trial))
   put(r/'admission.json',dict(model='deepseek-flash'))
   call.reset_mock()
   research.run(r)
   self.assertFalse((r/'interruption').exists())
   call.assert_called_once()
   text=call.call_args.args[2]
   for key in ['file','sha256']:self.assertEqual(v[key] in text,not trial)
