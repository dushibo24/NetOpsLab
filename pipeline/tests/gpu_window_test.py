from pathlib import Path
import unittest,tempfile
from unittest.mock import patch
from contextlib import nullcontext
import tools,tool,flash_orders,ledger
class Calibration(unittest.TestCase):
 def test_claim(self):
  with tempfile.TemporaryDirectory() as tmp:
   r=Path(tmp)/'00001';r.mkdir()
   with patch.object(tools,'verify',return_value=('llm',dict(uid=123456,base='.'))),patch.object(tool,'tools',list(tool.tools)),patch.object(tools,'slot',return_value=nullcontext(True)),patch.object(tool,'handle',side_effect=['DEFERRED: no idle GPU. CPU work remains available.', 'exit 0','exit 0']) as calls:
    tools.setup(r)
    def run():return tool.handle('run',dict(gpu=True,command='test',seconds=180))
    ledger.put(r/'assignment.json',dict(gpu_once_seconds=0))
    self.assertIn('No more GPU',run())
    ledger.put(r/'assignment.json',dict(gpu_once_seconds=60))
    self.assertIn('DEFERRED',run())
    self.assertFalse((r/'gpu_attempt').exists())
    self.assertEqual(run(),'exit 0')
    self.assertEqual(calls.call_args.args[1]['seconds'],60)
    self.assertIn('No more GPU',run())
    self.assertEqual(calls.call_count,2)
    self.assertEqual(tool.handle('run',dict(command='test',seconds=180)),'exit 0')
    self.assertEqual(calls.call_args.args[1]['seconds'],180)
