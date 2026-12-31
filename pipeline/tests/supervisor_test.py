"""Exercise real process exits and heartbeat loss with disposable children only."""
import json,tempfile,unittest,sys,subprocess as sp
from pathlib import Path
class Supervision(unittest.TestCase):
 def drill(self,fault):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);(p/'scheduler').mkdir();(p/'DEPLOYED').touch()
   child="""from pathlib import Path
import time
h=Path('scheduler')
for i in range(5):
 p=h/str(i)
 if not p.exists():p.touch();break
if i==0:
 """+fault+"""
(h/'PAUSE_RESEARCH').touch()
"""
   outer="""import supervisor,sys,pathlib
supervisor.supervise(pathlib.Path(sys.argv[1]),[sys.executable,'-c',sys.argv[2]],interval=.04,stale=.45)"""
   sp.run([sys.executable,'-B','-c',outer,td,child],timeout=8,check=True,capture_output=True,cwd=Path(__file__).parent)
   self.assertTrue((p/'scheduler/0').exists())
   self.assertTrue((p/'scheduler/1').exists())
   self.assertFalse((p/'scheduler/2').exists())
   result=json.loads((p/'scheduler/supervisor.json').read_text())
   self.assertEqual((result['starts'],result['state']),(2,'stopped'))
 def test_crash_restart_and_explicit_pause(self):self.drill('raise SystemExit(17)')
 def test_lost_heartbeat_and_explicit_pause(self):self.drill('time.sleep(3)')
