from pathlib import Path
import unittest
import transfer_guidance as g,public_read
class Transfer(unittest.TestCase):
 def setUp(self):
  from unittest.mock import patch
  self.enterContext(patch.dict(g.TIPS,{'a'*10:'CoKV','b'*10:'AMV-Guard'}))
 def test_transfer(self):
  s='任务\n待核对项目\n{"aaaaaaaaaa":"data"}'
  self.assertTrue(g.guidance(s).endswith('\n'))
  self.assertIn('CoKV',g.guidance(s))
  self.assertNotIn('CoKV',g.guidance(''))
  self.assertNotIn('错派',g.guidance(s))
  self.assertEqual(g.scout(Path('03-pure')),'')
  for venue in ['AAAI','WWW','ICML','IJCAI','NeurIPS']:
   self.assertIn(venue,g.scout(Path('01-ml')))
 def test_topic_instructions_without_leadership(self):
  from unittest.mock import patch
  import tempfile
  with tempfile.TemporaryDirectory() as t, patch.object(g,'P',Path(t)):
   self.assertIn('AMV-Guard',g.lead('bbbbbbbbbb'+'0'*54))
   self.assertEqual('',g.lead('0'*64))
 def test_read_domains(self):
  self.assertTrue({'ojs.aaai.org','ijcai.org','www2026.thewebconf.org','proceedings.mlr.press','neurips.cc'}<=public_read.HOSTS)
  with self.assertRaises(ValueError):public_read.page('https://ijcai.org.invalid/')
