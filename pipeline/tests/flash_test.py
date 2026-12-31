"""Offline only. Never run provider setup or contact a model."""
import ast,sys,unittest
from unittest.mock import patch
from pathlib import Path

import models
class FlashTest(unittest.TestCase):
 def test_model(self):
    with patch.object(models,'deepseek',return_value=dict(returned='deepseek-flash')) as call:
        self.assertEqual(models.infer('test')['returned'],'deepseek-flash')
        for name in ('deepseek-v4-pro','deepseek-v4-flash'):
            with self.assertRaises(ValueError):models.infer('test',name)
        call.assert_called_once_with('test','deepseek-flash')
 def test_client(self):
    import layout
    if not (layout.REPO/'var/clients/llm/provider.py').is_file():self.skipTest('deployment adapter absent')
    tree=ast.parse((layout.REPO/'var/clients/llm/provider.py').read_text())
    script=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and n.targets[0].id=='script')
    src,sep,_=script.partition('try:\n names=')
    self.assertTrue(sep)
    fn=next(f for f in ast.parse(src).body if isinstance(f,ast.FunctionDef) and f.name=='call')
    fn.body=fn.body[:1]
    ns={}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'guard','exec'),ns)
    with self.assertRaises(ValueError):ns['call']('chat/completions',dict(model='deepseek-v4-pro'))
    ns['call']('chat/completions',dict(model='deepseek-flash'))
if __name__=='__main__':unittest.main()
