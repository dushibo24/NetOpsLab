"""Small public-input inference broker. Model outputs are never executed here."""
from pathlib import Path
import ast,os,json,subprocess as sp,shutil,time,tempfile,importlib.util
ROOT=Path(__file__).resolve().parents[2]
L=ROOT/'var/clients/llm'
def deepseek(prompt,model):
 # Reuse only the fixed authenticated client, with no model-supplied code or endpoint.
 mod=ast.parse((L/'provider.py').read_text())
 script=next(ast.literal_eval(n.value) for n in mod.body if isinstance(n,ast.Assign) and n.targets[0].id=='script')
 pre,sep,_=script.partition('try:\n names=')
 if not sep:raise RuntimeError('client changed')
 body=dict(model=model,thinking={'type':'disabled'},messages=[dict(role='user',content=prompt)],max_tokens=2048)
 code=pre+"""
try:
 d=call('chat/completions',json.loads(%r))
 print(json.dumps(dict(returned=d.get('model'),fingerprint=d.get('system_fingerprint'),usage=d.get('usage'),answer=d['choices'][0]['message']['content'])))
except Exception as e: print(json.dumps(dict(error=type(e).__name__,status=getattr(e,'code',None))))
""" % json.dumps(body)
 r=sp.run([str(ROOT/'.secrets/provider/connect.sh'),'/usr/bin/python3 -'],input=code,text=True,capture_output=True,timeout=100)
 if r.returncode:raise RuntimeError('inference unavailable')
 return json.loads(r.stdout)
def anthropic(prompt,model):
 spec=importlib.util.spec_from_file_location('fixture',L/'smoke.py')
 m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 url,key,name=m.config(model)
 with tempfile.TemporaryDirectory() as root:
  env={k:v for k,v in os.environ.items() if k.lower() in ('path','https_proxy','http_proxy','no_proxy','lang','lc_all')}
  env.update(HOME=root,TMPDIR=root,CLAUDE_CODE_TMPDIR=root,CLAUDE_CONFIG_DIR=root+'/.claude',ANTHROPIC_BASE_URL=url,ANTHROPIC_AUTH_TOKEN=key,ANTHROPIC_MODEL=name,DISABLE_TELEMETRY='1',DISABLE_ERROR_REPORTING='1',DISABLE_AUTOUPDATER='1',CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1')
  proc=sp.run([shutil.which('claude'),'-p','--bare','--model',name,'--output-format','json','--no-session-persistence','--tools','','--setting-sources','','--strict-mcp-config','--disable-slash-commands','--max-turns','1'],input=prompt,text=True,capture_output=True,cwd=root,env=env,timeout=140)
  if proc.returncode:raise RuntimeError('inference unavailable')
  value=json.loads(proc.stdout)
  return dict(returned=list(value.get('modelUsage',{})),fingerprint=None,usage=value.get('usage'),answer=value['result'][:12000])
def infer(prompt,model='deepseek-flash'):
 if not isinstance(prompt,str) or not 1<=len(prompt)<=16000:raise ValueError('1 to 16000 characters')
 if model not in ('deepseek-flash','glm','kimi'):raise ValueError('DeepSeek experiments require deepseek-flash. Do not retry with Pro or substitute models.')
 t=time.time()
 try:data=(deepseek if model.startswith('deepseek') else anthropic)(prompt,model)
 except Exception as e:return dict(error=type(e).__name__,requested=model)
 return dict(at=t,seconds=round(time.time()-t,3),requested=model,**data)
