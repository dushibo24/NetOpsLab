"""Run in a private empty directory on the host that owns the cc-switch profile."""
import json,os,sys,subprocess as sp,tempfile,threading,time,signal,itertools
from pathlib import Path
init=json.loads(sys.stdin.readline())
profile=init['profile']
assert profile in ('glm53-bigmodel','kimi','deepseek-public')
server=r'''import sys,json,time
from pathlib import Path
n=0
for line in sys.stdin:
 q=json.loads(line)
 if 'id' not in q:continue
 k=q['method']
 if k=='initialize':data={'protocolVersion':q['params']['protocolVersion'],'capabilities':{'tools':{}},'serverInfo':{'name':'lab','version':'1'}}
 elif k=='tools/list':data={'tools':json.loads(Path('schemas').read_text())}
 elif k=='tools/call':
  n+=1
  Path('temp').write_text(json.dumps(q['params']))
  Path('temp').replace('ask'+str(n))
  f=Path('res'+str(n))
  while not f.is_file():time.sleep(.05)
  data=json.loads(f.read_text())
  f.unlink()
 elif k=='ping':data={}
 else:continue
 print(json.dumps({'jsonrpc':'2.0','id':q['id'],'result':data}),flush=True)
'''
def send(obj):print(json.dumps(obj),flush=True)
def forward():
 for i in itertools.count(1):
  inp=d/('ask'+str(i))
  while not inp.exists():time.sleep(.05)
  send({'call':json.loads(inp.read_text())})
  inp.unlink()
  line=sys.stdin.readline()
  if not line:os.killpg(proc.pid,signal.SIGTERM);return
  (d/'tmpres').write_text(line)
  (d/'tmpres').replace(d/('res'+str(i)))
def stop(*_):
 try:os.killpg(proc.pid,signal.SIGTERM)
 except ProcessLookupError:pass
 raise SystemExit(1)
with tempfile.TemporaryDirectory() as tmp:
 d=Path(tmp)
 (d/'mcp.py').write_text(server)
 (d/'schemas').write_text(json.dumps(init['tools']))
 env={k:os.environ[k] for k in ['HOME','PATH','LANG','LC_ALL'] if k in os.environ}
 env.update(CLAUDE_CONFIG_DIR=tmp+'/.claude',TMPDIR=tmp,CLAUDE_CODE_TMPDIR=tmp,CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1',DISABLE_AUTOUPDATER='1',ENABLE_TOOL_SEARCH='false',MCP_TOOL_TIMEOUT='3980000')
 version=sp.check_output(['claude','--version'],env=env,text=True).strip()
 mcp=json.dumps({'mcpServers':{'lab':{'command':'/usr/bin/python3','args':['-I',str(d/'mcp.py')],'cwd':tmp}}})
 args=['cc-switch','start','claude',profile,'--','-p','--bare','--setting-sources','','--no-session-persistence','--tools','','--strict-mcp-config','--mcp-config',mcp,'--allowedTools',','.join('mcp__lab__'+x['name'] for x in init['tools']),'--output-format','json']
 if init['turns'] is not None:args+=['--max-turns',str(init['turns'])]
 if profile=='deepseek-public':args+=['--model','deepseek-flash']
 proc=sp.Popen(args,cwd=d,env=env,text=True,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,start_new_session=True)
 signal.signal(signal.SIGTERM,stop)
 threading.Thread(target=forward,daemon=True).start()
 try:out,_=proc.communicate(init['prompt'],timeout=init['timeout'])
 except sp.TimeoutExpired:stop()
 j=json.loads(out.strip().splitlines()[-1])
 ok=proc.returncode==0 and not j.get('is_error') and j.get('subtype')=='success'
 send(dict(ok=ok,rc=proc.returncode,returned=list(j.get('modelUsage',{})),version=version,fingerprint=j.get('system_fingerprint'),usage={k:v for k,v in j.get('usage',{}).items() if 'token' in k and isinstance(v,int)},turns=j.get('num_turns'),status=j.get('subtype'),denied=len(j.get('permission_denials',[])),answer=j.get('result','') if ok else ''))
