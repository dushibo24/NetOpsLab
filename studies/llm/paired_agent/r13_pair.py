"""One controlled comparison on public development data, never an automatic approval."""
import os,sys,json,uuid,time,base64,shlex
from concurrent.futures import ThreadPoolExecutor
from ledger import P,J,put,load,save,read,now
import hybrid_ops as h,resource_gate as gate,trial,tools
from studies.llm.paired_agent import r13
from studies.llm.paired_agent.r13 import fb
PROJECT='0'*64  # Bind a public project before use.
PREVIOUS=h.H/'r13-pair'/PROJECT
BASE=h.H/'r13-pair'/(PROJECT+'-transport3')
COMMON="""Public synthetic multi-campus write transactions: deliver deterministic Python 3.11 solution.py with schedule(s), stdlib only at inference. Maximize transactions meeting deadlines across both mod and nat6, 80 stress + 80 normal + up to 320 repayment slots. Check normal misses, total and worst repayment, preserve all legality, latency and backlog constraints in api.md. <=8ms process CPU per decision and <=90s per replay. Use only public dev seeds 5701/5901/6101. Ignore obsolete UNPACK and half-sweep instructions in docs. Both arms see C.py, C0.py and identical API. Test your final submission on a full controller sweep. Deliver short report (<=450 words) with method, sweeps, both metrics, latency and limitations.
"""
ARMS={'general':'''Design the best legal online policy you can independently. All heuristics, online planning, models trained on public development inputs, combinations and improvements on provided baselines allowed.''',
'special':'''Implement a joint replication reservation policy. In addition to meeting whole transactions and majorities, account for unpaid FIFO replication debt D on both source and directed link using visible state and own actions. For each resource r let M be the drain from no active sends, reserve R=min(M,ceil(D/16)). Start with C on cap-R. On conflicts protect *actual* FIFO drain S>=R, not just reserved link headroom. For each source scan inactive heads in (seq,sid,rem) adapter order. With source cap C, link caps c_e, total backlog heads T_e, P_e counts in prefix ending at last required reserved link token, proposed active v_e, V=sum v_e, enforce v_e<=c_e-R_e, V<=C-R_source, sum max(0,v_e-max(0,c_e-T_e)) <= sum min(T_e,c_e)-R_source, sum min(v_e,max(0,c_e-P_e))<=C-sum min(P_e,c_e). Repair or reopen blocked votes to complete majorities or whole transactions, using safe fallback. Clearly identify any approximations.'''}
def validate(data,receipt):
 if fb.digest(data['r13_contract_validator.py'])!=r13.VALIDATOR:raise ValueError('wrong validator')
 home=r13.empty()
 try:
  r13.write(home,'check.py',data['r13_contract_validator.py'])
  r13.write(home,'receipt.json',receipt)
  rc,out=r13.run_cmd(home,min(os.sched_getaffinity(0)),'python3 check.py receipt.json',8)
  if rc:raise ValueError('validator failed')
  return json.loads(out)['verdict']
 finally:r13.clean(home)
def preflight(data):
 example=data['r13_contract_acceptance_example.json']
 negatives=json.loads(data['r13_contract_negative_examples.json'])
 smoke=h.H/'smoke/r13'
 assert r13.eligible(load(smoke/'record.json'))
 assert fb.digest(data['r10_devkit.json'])==r13.KIT and len(negatives)==5
 assert validate(data,example)==validate(data,(smoke/'receipt.json').read_bytes())=='ACCEPT'
 for v in negatives.values():assert validate(data,json.dumps(v).encode())=='REJECT'
 return {n:fb.digest(b) for n,b in data.items()}
def inputs():
 d=J/PROJECT
 assert load(d/'item.json')['application']=='SUPPORTED' and fb.needed(d)
 return trial.bundle(d,['r10_devkit.json','r13_contract_validator.py','r13_contract_acceptance_example.json','r13_contract_negative_examples.json'])
if __name__=='__main__' and '--test' in sys.argv:print(preflight(inputs()))
def approved(r):
 from ledger import verify
 verify(r)
 work=load(r/'assignment.json')
 return (r.parent==J/PROJECT and work.get('decision')=='RUN' and work.get('project')==PROJECT
         and not work.get('trial') and not work.get('kit') and 'R13_TRANSPORT3' in work['task'].splitlines()
         and load(PREVIOUS/'done.json').get('valid') is False)
def main(r):
 if not approved(r):raise ValueError('no new controller experiment ordered')
 data=inputs()
 proof=preflight(data)
 assert h.active() and gate.snapshot()['launch_budget']
 BASE.mkdir(parents=True,exist_ok=False)
 ids={k:'cc'+uuid.uuid4().hex[:16] for k in ARMS}
 plan=dict(started=now(),order=r.name,prior_failures=[PREVIOUS.name+'-invalid-request-limit',PREVIOUS.name],ids=ids,preflight=proof,budget=r13.CAPS,prompts={k:COMMON+v for k,v in ARMS.items()})
 put(BASE/'manifest.json',plan)
 def run(arm):
  f=J/PROJECT/'independent'/ids[arm]
  with tools.slot('flash') as ok:
   if not ok or not h.reserve('research','ai4net/r13-'+arm):raise RuntimeError('unavailable')
   v=r13.run(f,plan['prompts'][arm],data['r10_devkit.json'])
  valid=validate(data,(f/'receipt.json').read_bytes())=='ACCEPT' and v['certified'] and r13.eligible(v)
  if valid:
   valid=fb.digest((f/'solution.py').read_bytes())==v['solution_sha'] and [json.loads(line) for line in read(f/'dev_runs.jsonl').splitlines()]==v['result']['sweeps']['log']
  put(BASE/(arm+'.json'),dict(valid=valid,id=ids[arm],ended=now(),errors=v['result']['errors']))
  return valid
 with ThreadPoolExecutor(2) as pool:ok=all(list(pool.map(run,ARMS)))
 if ok:
  for arm,k in ids.items():
   f=J/PROJECT/'independent'/k
   rec=load(f/'record.json')
   r=rec['result']
   put(f/'arm.json',dict(project=PROJECT,arm=arm,verified=True,model=fb.MODEL,id=k,task=r13.KIT,sessions=1,version=r['version'],fingerprint=r['fingerprint'],seconds=r['seconds'],usage=r['usage'],solution=rec['solution_sha'],scope='R13 paired delivery only; scoring pending'))
  # The general arm alone is eligible for citation as a general baseline.
  f=J/PROJECT/'independent'/ids['general']
  put(f/'index.json',load(f/'arm.json'))
 put(BASE/'done.json',dict(valid=ok,finished=now(),ids=ids))
if __name__=='__main__' and len(sys.argv)==3 and sys.argv[1]=='--compare':
 try:main(J/PROJECT/sys.argv[2])
 except FileExistsError:raise
 except Exception as exc:
  if (BASE/'manifest.json').exists():put(BASE/'failure.json',dict(error=type(exc).__name__,at=now()))
  raise

def notice(key):
 if key!=PROJECT:return ''
 if not (BASE/'manifest.json').exists():
  if (BASE/'failure.json').exists():return '控制器启动失败，暂停基准。\n'
  return 'R13 待本地校验与授权。\n'
 s=load(BASE/'done.json')
 if s.get('valid'):
  return ('R13 控制端已通过正反例并完成冻结套件双臂交付。调用 lab.r13_pair() 领取两份独立实现、回执、开发日志，按原协议核对并重放。仅通用臂编号 '+s['ids']['general']+' 可作通用对照引用。开发分不等于留出结论，不重复派单。\n')
 if s or (BASE/'failure.json').exists() or time.time()-(BASE/'manifest.json').stat().st_mtime>2100:
  return 'R13 控制端双臂未通过或超时，查明失败前不可引用。lab.r13_pair() 只查状态，不重复派单。\n'
 return '控制端已在执行 R13 独立计量双臂。无需重复探针或派单。待交付后用 lab.r13_pair() 领取，当前可做其他授权开发工作。\n'

def deliver(r,start=False):
 import tool,tempfile
 from ledger import verify
 _,home=verify(r)
 if r.parent!=J/PROJECT or not h.active():raise ValueError('wrong assignment')
 s=load(BASE/'done.json')
 if start and not BASE.exists():
  if not approved(r):raise ValueError('requires a new explicit Astra work order')
  import subprocess
  log=h.H/'smoke'/'r13-transport3.log'
  cmd=shlex.join(['/usr/bin/python3','-B',str(Path(__file__).resolve()),'--compare',r.name])
  subprocess.run(['tmux','new-session','-d','-s','lab-r13-transport3','-c',str(P),'umask 077; '+cmd+' >'+shlex.quote(str(log))+' 2>&1'],check=True,timeout=5)
  return 'Controller requested. Check lab.r13_pair() for receipts. Do not retry.'
 if not s.get('valid'):return notice(PROJECT)
 files={};out={}
 for arm,i in s['ids'].items():
  f=J/PROJECT/'independent'/i
  v=load(f/'record.json')
  if not r13.eligible(v) or not v['certified'] or v['id']!=i:raise ValueError('invalid receipt')
  prefix='cc_runs/'+i+'/'
  for name in r13.ARTIFACTS:files[prefix+name]=(f/name).read_bytes()
  if (fb.digest(files[prefix+'solution.py'])!=v['solution_sha'] or json.loads(files[prefix+'receipt.json'])['result']!=v['result']
      or [json.loads(line) for line in files[prefix+'dev_runs.jsonl'].splitlines()]!=v['result']['sweeps']['log']):raise ValueError('tampered artifact')
  files[prefix+'prompt.txt']=v['prompt'].encode()
  out[arm]=dict(id=i,folder=prefix,sha=v['solution_sha'],usage=v['result']['usage'])
 gate.check_storage(home['base'],sum(map(len,files.values())))
 for dest,b in files.items():
  with tempfile.TemporaryFile(dir=P) as stream:
   stream.write(b);stream.seek(0)
   cmd='set -C; mkdir -p -- '+shlex.quote(os.path.dirname(dest))+' && { if ! test -e '+dest+'; then cat > '+dest+'; fi; } && sha256sum -- '+dest
   ans=tool.run(cmd,source=stream,seconds=10)
   if not ans.startswith('exit 0 ') or ans.splitlines()[1].split()[0]!=fb.digest(b):raise ValueError('controlled copy failed or path modified')
 return json.dumps(out)
