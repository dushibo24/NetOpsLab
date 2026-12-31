"""Offline protocol test with a stub CC process and the actual MCP forwarding loop."""
import layout
import unittest,os,tempfile,json,sys,subprocess as sp
from pathlib import Path
class Bridge(unittest.TestCase):
 def test_300_calls(self):
  with tempfile.TemporaryDirectory() as td:
   d=Path(td)
   (d/'claude').write_text('#!/bin/sh\necho "test (Claude Code)"\n')
   (d/'cc-switch').write_text("""#!/usr/bin/python3
import sys,json,subprocess as sp
assert '--max-turns' not in sys.argv
assert sys.argv[sys.argv.index('--model')+1]=='deepseek-flash'
m=json.loads(sys.argv[sys.argv.index('--mcp-config')+1])['mcpServers']['lab']
with sp.Popen([m['command'],*m['args']],text=True,stdin=-1,stdout=-1) as server:
 for n in range(300):
  print(json.dumps({'id':n,'method':'tools/call','params':{'name':'run','arguments':{'n':n}}}),file=server.stdin,flush=True)
  assert json.loads(server.stdout.readline())['result']['n']==n
 server.stdin.close()
print(json.dumps({'subtype':'success','modelUsage':{'deepseek-flash':{}},'num_turns':301,'result':'REVIEW'}))
""")
   for name in ['cc-switch','claude']:(d/name).chmod(0o700)
   code=(layout.CODE/'client.py').read_text().replace('time.sleep(.05)','time.sleep(.001)')
   payload=dict(profile='deepseek-public',prompt='test',tools=[],turns=None,timeout=None)
   lines=[payload]+[dict(n=i) for i in range(300)]
   output=sp.run([sys.executable,'-I','-c',code],env=dict(HOME=td,PATH=td+':/usr/bin'),text=True,input=''.join(json.dumps(x)+'\n' for x in lines),capture_output=True,timeout=15)
   self.assertEqual(output.returncode,0,output.stderr)
   messages=[json.loads(line) for line in output.stdout.splitlines()]
   self.assertEqual(len(messages),301)
   self.assertTrue(messages[-1]['ok'])
   self.assertEqual(messages[-1]['turns'],301)
