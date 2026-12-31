"""Single-session DeepSeek accounting transport for the existing CC benchmark client."""
import http.server,http.client,hashlib,secrets,threading,time,subprocess as sp,json,os,tempfile,sys,signal,shutil
from pathlib import Path
FIELDS=('input_tokens','cache_read_input_tokens','cache_creation_input_tokens','output_tokens')
def final_usage(raw,stream):
 if not stream:
  obj=json.loads(raw)
  return obj['usage'],obj.get('model'),obj.get('system_fingerprint'),obj.get('stop_reason')
 opened=closed=False;final=None;model=fingerprint=stop=None
 for line in raw.splitlines():
  if not line.startswith(b'data:'):continue
  v=json.loads(line[5:])
  if 'error' in v:raise ValueError('stream error')
  if v['type']=='message_start':
   if opened:raise ValueError('duplicate start')
   opened=True;model=v['message'].get('model');fingerprint=v['message'].get('system_fingerprint')
  if v['type']=='message_delta':
   if 'usage' in v:final=v['usage']
   stop=v.get('delta',{}).get('stop_reason') or stop
   fingerprint=v.get('system_fingerprint') or fingerprint
  if v['type']=='message_stop':closed=True
 if not (opened and closed and final):raise ValueError('incomplete stream')
 return final,model,fingerprint,stop
def total(records):return {k:sum(r[k] for r in records if r.get('complete')) for k in FIELDS}
def reserve_size(obj,records,size):
 # CLI-authored history can carry very long previous assistant reasoning.
 # Charge all previously generated tokens again for every replay, plus
 # serialized bytes of the rest. Never deduct tool results or user inputs.
 if not records or not all(x.get('complete') for x in records):return size
 stripped=[];removed=False
 for m in obj['messages']:
  if m.get('role')=='assistant' and type(m.get('content')) is list:
   kept=[b for b in m['content'] if b.get('type') not in ('thinking','redacted_thinking')]
   removed |= len(kept)!=len(m['content'])
   stripped.append(dict(m,content=kept))
  else:stripped.append(m)
 if not removed:return size
 rest=json.dumps(dict(obj,messages=stripped),ensure_ascii=False,separators=(',',':')).encode()
 return min(size,len(rest)+total(records)['output_tokens'])
def allowance(caps,records,rawlen,requested):
 used=total(records)
 prior=sum(used[k] for k in FIELDS[:3])
 # Reserve serialized UTF-8 plus template margin before admitting a request.
 upper=rawlen+4096
 if prior+upper>caps['input_plus_cache_read_tokens']:raise ValueError('input_reserve')
 if upper>200000:raise ValueError('context_reserve')
 tokens=min(requested,caps['output_tokens']-used['output_tokens'],200000-upper)
 if tokens<256:raise ValueError('output_reserve')
 return tokens
def serve(init,auth):
 cap=init['caps'];nonce=secrets.token_hex(24);lock=threading.Lock();write_lock=threading.Lock()
 cpu=min(os.sched_getaffinity(0));os.sched_setaffinity(0,{cpu})
 start=time.monotonic();until=start+init['seconds']-12
 calls=[];errors=[]
 def emit(obj):
  with write_lock:print(json.dumps(obj),flush=True)
 class Handler(http.server.BaseHTTPRequestHandler):
  def log_message(self,*a):pass
  def do_POST(self):
   if self.headers.get('Authorization')!='Bearer '+nonce or self.path.split('?')[0]!='/v1/messages':return self.send_error(404)
   with lock:
    if errors:return self.send_error(400)
    entry=None;conn=None
    try:
     size=int(self.headers.get('Content-Length',0))
     if not 0<size<=2*1024*1024:raise ValueError('request_size')
     obj=json.loads(self.rfile.read(size))
     if obj['model']!='deepseek-flash':raise ValueError('wrong_model')
     estimate=reserve_size(obj,calls,size)
     n=allowance(cap,calls,estimate,obj['max_tokens']);obj['max_tokens']=n
     raw=json.dumps(obj,separators=(',',':'),ensure_ascii=False).encode()
     seconds=until-time.monotonic()
     if seconds<=2:raise ValueError('delivery_reserve')
     entry=dict(seq=len(calls),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),reserved_input=estimate+4096,max_tokens=n,complete=False,at=time.time())
     calls.append(entry);emit({'started_request':entry})
     conn=http.client.HTTPSConnection('api.deepseek.com',timeout=min(600,seconds))
     conn.request('POST','/anthropic/v1/messages',body=raw,headers={'Content-Type':'application/json','Authorization':'Bearer '+auth,'anthropic-version':'2023-06-01','Accept':'text/event-stream' if obj.get('stream') else 'application/json'})
     res=conn.getresponse();entry['http']=res.status;body=res.read(8*1024**2+1)
     if res.status!=200 or len(body)>8*1024**2:raise ValueError('provider_status')
     u,returned,finger,stop=final_usage(body,obj.get('stream'))
     if not all(type(u.get(k))==int and u[k]>=0 for k in FIELDS):raise ValueError('missing_usage')
     entry.update({k:u[k] for k in FIELDS});entry.update(complete=True,model=returned,fingerprint=finger,stop=stop)
     cost=total(calls)
     if returned!='deepseek-flash':raise ValueError('unexpected_model')
     if sum(cost[k] for k in FIELDS[:3])>cap['input_plus_cache_read_tokens']:raise ValueError('input_over')
     if cost['output_tokens']>cap['output_tokens'] or stop=='max_tokens':raise ValueError('output_over_or_cut')
     if sum(u[k] for k in FIELDS)>200000:raise ValueError('context_over')
     if time.monotonic()>until:raise ValueError('deadline')
     emit({'request':entry})
     self.send_response(200);self.send_header('Content-Type','text/event-stream' if obj.get('stream') else 'application/json')
     self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    except Exception as e:
     reason=str(e) if type(e)==ValueError and str(e).replace('_','').isalpha() else type(e).__name__
     errors.append(reason);emit(dict(failed_request=entry,reason=reason))
     self.send_error(400,'request could not be certified')
    finally:
     if conn:conn.close()
 server=http.server.HTTPServer(('127.0.0.1',0),Handler)
 threading.Thread(target=server.serve_forever,daemon=True).start()
 with tempfile.TemporaryDirectory() as tmp:
  d=Path(tmp);(d/'tools.py').write_text(init['server'])
  env={k:os.environ[k] for k in ['PATH','LANG','LC_ALL'] if k in os.environ}
  env.update(HOME=tmp,TMPDIR=tmp,CLAUDE_CONFIG_DIR=tmp+'/.claude',CLAUDE_CODE_TMPDIR=tmp,ANTHROPIC_BASE_URL='http://127.0.0.1:'+str(server.server_port),ANTHROPIC_AUTH_TOKEN=nonce,ANTHROPIC_MODEL='deepseek-flash',ANTHROPIC_SMALL_FAST_MODEL='deepseek-flash',CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1',DISABLE_AUTOUPDATER='1',DISABLE_TELEMETRY='1',DISABLE_ERROR_REPORTING='1',ENABLE_TOOL_SEARCH='false',MCP_TOOL_TIMEOUT='120000',CLAUDE_CODE_MAX_OUTPUT_TOKENS=str(cap['output_tokens']))
  cli=shutil.which('claude');version=sp.check_output([cli,'--version'],env=env,text=True).strip()
  mcp=json.dumps(dict(mcpServers=dict(replay=dict(command='/usr/bin/python3',args=['-I',str(d/'tools.py')],cwd=tmp))))
  args=[cli,'-p','--bare','--setting-sources','','--model','deepseek-flash','--no-session-persistence','--tools','','--strict-mcp-config','--mcp-config',mcp,'--allowedTools','mcp__replay__bash','--output-format','json']
  proc=sp.Popen(args,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,cwd=d,env=env,text=True,start_new_session=True)
  def stop(*args):
   try:os.killpg(proc.pid,signal.SIGKILL)
   except ProcessLookupError:pass
  for sig in [signal.SIGHUP,signal.SIGTERM]:signal.signal(sig,stop)
  def bridge():
   for i in range(1,cap['tool_calls']+2):
    q=d/('q'+str(i))
    while not q.exists():
     if proc.poll()!=None:return
     time.sleep(.025)
    emit({'op':q.read_text()})
    text=sys.stdin.readline()
    if not text:stop();return
    (d/'tmpres').write_text(json.loads(text));(d/'tmpres').replace(d/('r'+str(i)))
  threading.Thread(target=bridge,daemon=True).start()
  j={}
  try:
   out,_=proc.communicate(init['prompt'],timeout=max(1,until-time.monotonic()))
   j=json.loads(out.strip().splitlines()[-1])
  except Exception as e:
   errors.append(type(e).__name__);stop();proc.wait()
  finally:server.shutdown();server.server_close()
  emit(dict(final=True,rc=proc.returncode,status=j.get('subtype'),error=j.get('is_error',True),version=version,model='deepseek-flash',returned=list(j.get('modelUsage',{})),usage=total(calls),cli_usage={k:j.get('usage',{}).get(k) for k in FIELDS},denied=len(j.get('permission_denials',[])),errors=errors,answer=str(j.get('result',''))[:9000].replace(nonce,'[private]'),requests=calls,client_core=cpu,fingerprint=next((v.get('fingerprint') for v in calls if v.get('fingerprint')),None)))
