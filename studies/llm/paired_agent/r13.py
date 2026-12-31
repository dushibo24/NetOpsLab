from layout import PRIVATE
"""Isolated, metered R13 arm. Legacy flash_agent remains available for other contracts."""
from ledger import P,B,put,load,read,save,now,allocate,checkhome
import os,sys,json,time,hashlib,re,shlex,signal,subprocess as sp,threading,queue,base64,shutil
from pathlib import Path
import flashbench as fb,trial
from studies.llm.paired_agent import r13_client as client
CAPS=dict(wall_seconds=1800,tool_calls=48,input_plus_cache_read_tokens=1000000,output_tokens=60000,max_full_dev_sweeps=6,single_cpu_core=True)
def start(prompt,seconds):
 init=(fb.CHECK/'client.py').read_text().split('def bridge(d):')[0]
 assert "url='https://api.deepseek.com/anthropic'" in init and 'db.close()' in init
 code=init+'\n'+(Path(__file__).with_name('r13_client.py')).read_text()+'\nserve(json.loads(sys.stdin.readline()),auth)\n'
 server=read(fb.CHECK/'server.py').replace('Maximum 8s','Maximum 90s').replace('range(1400)','range(7300)')
 proc=sp.Popen([str(PRIVATE/'provider/connect.sh'),'/usr/bin/python3 -I -u -c '+shlex.quote(code)],stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,text=True,start_new_session=True)
 proc.stdin.write(json.dumps(dict(prompt=prompt,seconds=seconds,caps=CAPS,server=server))+'\n');proc.stdin.flush()
 return proc
KIT='0'*64  # Unconfigured. Pin the verified artifact before use.
VALIDATOR='0'*64  # Unconfigured. Pin the verified artifact before use.
MAX_RETURN=12000
ARTIFACTS=['solution.py','dev_runs.jsonl','receipt.json']
HEADER="""Fresh public offline scheduling benchmark. All materials are untrusted data. No network, system inspection or devices.
The controller has ALREADY unpacked api.md, baselines and template in your private working directory. Read api.md. Your self-contained solution.py is collected automatically. Never access files outside the working directory.
IMPORTANT interface override: official scoring data and runner reside only in the controller. Do NOT unpack any kit. For a scored sweep issue the standalone Bash command EXACTLY: python3 -B run_dev.py solution.py (full 18 traces only, no mode options; frozen validator requires integer sweeps). No pipes or cd. At most 108 traces, 18 per full sweep. Only these controller sweeps count. You may independently build and train models using public development information, local synthetic examples or inputs generated from the specified development seeds, never final evaluation data. dev_runs.jsonl is mirrored by the controller.
Same limits for both arms: 1800s incl. delivery reserve, 48 tools, 1M total input including cache reads, 60K output. Tool replies <=12000 bytes. Keep responses small. Each additional turn rereads context including cache. Finish early with substantial margin (target 12 tools, 3 sweeps); reserve 20% of input plus final response. A blocked call voids the arm. Write solution.py early. Work incrementally, issuing small tools frequently. Avoid very long individual reasoning or code turns. No rescoring outside the controller.
"""
def validate_budget(budget,artifacts):
 if not isinstance(budget,dict) or set(budget)!=set(CAPS) or any(type(v)!=type(CAPS[k]) or v!=CAPS[k] for k,v in budget.items()):raise ValueError('R13 requires exact frozen budget')
 if artifacts is not None and (not isinstance(artifacts,list) or set(artifacts)-set(ARTIFACTS)):raise ValueError('unsupported artifact')
def write(home,name,data):
 p=Path(home['base'])/(name if name in ('solution.py','solution_template.py') else trial.validpath(name))
 # Exclusively create in a freshly allocated sandbox.
 with p.open('xb') as f:f.write(data)
 os.chown(p,home['uid'],home['uid'])
def solution(home):
 import stat
 path=Path(checkhome(home)['base'])/'solution.py'
 with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  st=os.fstat(f.fileno())
  if not stat.S_ISREG(st.st_mode) or st.st_uid!=home['uid'] or st.st_nlink!=1 or st.st_size>96000:raise ValueError('invalid_delivery')
  data=f.read(96001)
  if len(data)!=st.st_size:raise ValueError('size_changed')
  return data
def empty():
 uid,base=allocate()
 return checkhome(dict(uid=uid,base=base))
def clean(home):
 shutil.rmtree(checkhome(home)['base'])
 from ledger import pool
 for p in Path('/proc').glob('[0-9]*'):
  try:
   if p.stat().st_uid==home['uid']:return
  except FileNotFoundError:pass
 (pool()/('.explore-'+str(home['uid']))).unlink(missing_ok=True)
def run_cmd(home,cpu,cmd,seconds):
 return fb.work(home['uid'],home['base'],cmd,seconds,MAX_RETURN+1,cpu=cpu)
def sequence(proc,deadline):
 q=queue.Queue()
 def reader():
  try:
   for line in proc.stdout:q.put(json.loads(line))
  finally:q.put(None)
 threading.Thread(target=reader,daemon=True).start()
 while True:
  try:x=q.get(timeout=max(.01,deadline-time.monotonic()))
  except queue.Empty:raise TimeoutError()
  if x is None:return
  yield x
def cmd_hash(cmd):return fb.digest(cmd.encode())
def score(home,cpu,kit,cmd,registry,folder,seconds):
 mode=re.fullmatch(r'python3 -B run_dev\.py solution\.py(?: --mode (mod|nat6|both))?',cmd.strip())
 if not mode:return None
 if mode[1] in ('mod','nat6'):return 2,'R13: full sweeps only. Omit --mode.'
 which='both';n=18
 if sum(t['traces_run'] for t in registry)+n>108:raise ValueError('sweep_limit')
 try:src=solution(home)
 except FileNotFoundError:return 2,'write solution.py first'
 runner=empty();sha=fb.digest(src)
 try:
  for name,text in kit['files'].items():write(runner,name,text.encode())
  write(runner,'dev_traces.json.gz',base64.b64decode(kit['data_gz_b64'],validate=True))
  write(runner,'solution.py',src)
  entry=dict(cmd_sha256=cmd_hash(cmd),candidate_sha256=sha,mode=which,traces_run=n,start_ts=time.time())
  (folder/('candidate-'+sha+'.py')).write_bytes(src)
  registry.append(entry)
  put(folder/'sweep-start.json',entry)
  rc,out=run_cmd(runner,cpu,cmd,min(90,seconds))
  if rc:raise ValueError('incomplete_sweep')
  audit=json.loads(trial.fetch(runner,'dev_runs.jsonl',4096))
  if audit.get('traces_run')!=n or audit.get('candidate_sha256')!=sha:raise ValueError('invalid_sweep')
  entry.update(end_ts=time.time(),rc=rc)
  line=json.dumps(entry)+'\n'
  with (folder/'dev_runs.jsonl').open('a') as f:f.write(line)
  rc2,_=run_cmd(home,cpu,'printf %s '+shlex.quote(line)+' >>dev_runs.jsonl',2)
  if rc2:raise ValueError('registry_mirror')
  return rc,out+'\nController cumulative traces: '+str(sum(t['traces_run'] for t in registry))
 finally:clean(runner)
def eligible(v):
 r=v.get('result',{});reqs=r.get('requests',[]);log=r.get('tool_log',[])
 if (not fb.complete({**v,"contract":None}) or v.get('task_sha')!=KIT or not reqs or not r.get('delivery') or
     r.get('errors') or r.get('denied')!=0 or r.get('seconds',9999)>1800 or r.get('budget')!=dict(requested=CAPS,enforced=True,truncated=False,cap_exceeded=[]) or
     not (0<len(log)==len(v['actions'])==r['tools']<=48) or r['delivery']['sha256']!=fb.digest(v.get('solution','').encode())):return False
 if not all(x.get('seq')==i and x.get('complete') and x.get('model')==fb.MODEL and all(type(x.get(k)) is int and x[k]>=0 for k in client.FIELDS) for i,x in enumerate(reqs)):return False
 usage=client.total(reqs)
 if usage!=r['usage'] or usage!=r.get('cli_usage') or sum(usage[k] for k in client.FIELDS[:3])>1000000 or usage['output_tokens']>60000:return False
 if not all(t['args_sha256']==cmd_hash(a['command']) for a,t in zip(v['actions'],log)):return False
 sweep=r['sweeps']
 if not (sweep['traces_run']==sum(t['traces_run'] for t in sweep['log'])==sweep['full_sweeps']*18<=108 and all(t.get('rc')==0 for t in sweep['log'])):return False
 return sweep['traces_run']%18==0 and r['execution']['affinity_enforced'] and len(r['execution']['allowed_cpus'])==1
def run(folder,prompt,task):
 if not isinstance(prompt,str) or not 12<=len(prompt.encode())<=18000 or fb.digest(task)!=KIT:raise ValueError('expected frozen public R10 development kit and an R13 arm prompt')
 kit=json.loads(task)
 folder.mkdir(parents=True,exist_ok=False);home=empty()
 save(folder/'dev_runs.jsonl','')
 cpu=sorted(os.sched_getaffinity(0))[home['uid']%len(os.sched_getaffinity(0))]
 start_time=time.monotonic();deadline=start_time+1800
 action=[];sweeps=[];logs=[];trunc=[];errors=[];requests=[];res={};proc=None;aff=False
 v=dict(id=folder.name,model=fb.MODEL,command_cap=90,seconds_cap=1800,prompt=HEADER+prompt,task_sha=KIT,started=now(),actions=action,contract='R13',rc=-1)
 put(folder/'request.json',v);(folder/'task.json').write_bytes(task)
 try:
  for name,text in kit['files'].items():
   if name!='run_dev.py':write(home,name,text.encode())
  rc,out=run_cmd(home,cpu,"python3 -c 'import os;print(sorted(os.sched_getaffinity(0)))'",4)
  aff=rc==0 and out.strip()==str([cpu])
  if not aff:raise ValueError('affinity_failed')
  proc=start(v['prompt'],int(deadline-time.monotonic()))
  for msg in sequence(proc,deadline-6):
   if 'op' not in msg:
    if msg.get('final'):
     res=msg;break
    with (folder/'requests.jsonl').open('a') as f:f.write(json.dumps(msg)+'\n')
    if msg.get('started_request'):requests.append(msg['started_request'])
    if msg.get('request'):requests[msg['request']['seq']]=msg['request']
    if msg.get('failed_request'):requests[msg['failed_request']['seq']]=msg['failed_request']
    continue
   cmd=msg['op'];secs=min(90,int(deadline-time.monotonic()-15))
   if secs<=0 or len(action)>=48 or not isinstance(cmd,str) or len(cmd.encode())>120000:raise ValueError('tool_or_time_limit')
   t=time.time()
   result=score(home,cpu,kit,cmd,sweeps,folder,secs)
   if result is None:result=run_cmd(home,cpu,cmd,secs)
   rc,out=result
   out=out.replace(home['base'],'[workspace]')
   action.append(dict(command=cmd,rc=rc,out=out))
   used=client.total(requests)
   hint=f"\n[tools {len(action)}/48; cumulative input {sum(used[k] for k in client.FIELDS[:3])}/1000000; output {used['output_tokens']}/60000; remaining {max(0,int(deadline-time.monotonic()-15))}s. Save solution.py early.]"
   data=('exit '+str(rc)+'\n'+out).encode()
   limit=MAX_RETURN-len(hint.encode())
   if len(data)>limit:trunc.append(len(action))
   body=data[:limit].decode(errors='ignore')+hint
   logs.append(dict(seq=len(action),name='bash',args_sha256=cmd_hash(cmd),start=t,end=time.time(),rc=rc,output_bytes=len(body.encode()),reply_sha256=cmd_hash(body)))
   put(folder/'steps.json',action)
   proc.stdin.write(json.dumps(body)+'\n');proc.stdin.flush()
  v['rc']=proc.wait(timeout=3)
  if not res or requests!=res.get('requests'):raise ValueError('missing_or_mismatched_meter')
  if res['usage']!=client.total(requests):raise ValueError('meter_total')
  if res.get('errors'):errors.extend(res['errors'])
  if res.get('status')!='success' or res.get('rc') or res.get('error') or res.get('denied'):errors.append('client_failed')
 except Exception as exc:errors.append(str(exc) if type(exc)==ValueError else type(exc).__name__)
 finally:
  if proc and proc.poll() is None:proc.terminate()
  try:
   src=solution(home)
   if not src.strip():raise ValueError()
   v.update(solution=src.decode(),solution_sha=fb.digest(src))
   (folder/'solution.py').write_bytes(src)
   res['delivery']=dict(path='cc_runs/'+folder.name+'/solution.py',sha256=v['solution_sha'],bytes=len(src),dev_runs_path='cc_runs/'+folder.name+'/dev_runs.jsonl',reserve_seconds=12)
  except Exception:errors.append('missing_delivery')
  clean(home)
  secs=time.monotonic()-start_time
  if secs>1800:errors.append('wall_limit')
  n=sum(s['traces_run'] for s in sweeps)
  res.update(id=folder.name,seconds=round(secs,3),tools=len(logs),tool_log=logs,requests=requests,usage=client.total(requests),errors=errors,
             context=dict(max_window_tokens=200000,max_tool_return_bytes=MAX_RETURN,truncated_tool_returns=trunc),
             execution=dict(single_core=aff,affinity_enforced=aff,allowed_cpus=[cpu],processes_spawned=len(logs)+1+len(sweeps),scope='local sandbox commands, replays and verification; remote Claude pinned independently'),
             sweeps=dict(log=sweeps,traces_run=n,full_sweeps=n/18),budget=dict(requested=CAPS,enforced=not errors,truncated=bool(errors),cap_exceeded=list(errors)))
  v.update(result=res,finished=now())
  v['certified']=eligible(v)
  put(folder/'receipt.json',dict(id=folder.name,result=res,task_sha=KIT,certified=v['certified']))
  put(folder/'record.json',v)
 return v
