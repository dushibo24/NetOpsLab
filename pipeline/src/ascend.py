"""On-demand Ascend scheduling, used only by admitted main work orders."""
import layout
import os,base64,io,zipfile,json,re,shlex,time,tempfile,hashlib
from pathlib import Path
import ascend_link,trial,resource_gate as gate
from ledger import load,put,P,verify
POLICY=P/'config/ascend.json'
STATE=P/'scheduler'/'accelerators.json'
GUIDE='可用 lab.ascend 派单到 已配置的昇腾设备，每任务独占一张空闲卡。协议允许时，ML 训练优先试昇腾。开发实测单次冷启动连传输约 26 秒，短任务合并多个种子或配置到一次派单，逐项保存结果。小型 CPU 任务不必迁移。先在本机 run 编写 Python 文件，显式 import torch,torch_npu 并使用 npu:0。指定公开输入与输出。至少 1 MiB 的数据输入按内容自动复用，容器内原相对路径只读，全机本项目共享 50 GiB 缓存。保留原数据。CUDA/NCCL 或指定 A100 的实验继续用 run(gpu=true)，不可混用硬件计时。'
DESCRIPTION=('Run a project Python script on one idle Ascend 910B3 (64 GiB) via automatic placement. '
 'No network. ARM64 Python3.10, torch 2.6.0, torch_npu 2.6.0.post5, numpy 1.26.4, scipy, sklearn. '
 'Use import torch, torch_npu and device npu:0. Public or synthetic inputs only, no private data. '
 'script is a relative .py path. inputs and outputs are comma-separated relative filenames (public inputs >=1 MiB are automatically cached read-only by content, up to 50 GiB shared; 256 MiB inline, 64 MiB out). '
 'Outputs must be new files. 5 GiB scratch, 16 GiB host RAM, 4 CPU. Default 600s, max 3600. No CUDA. '
 'Return true device and timings, preserve failures. DEFERRED means wait or do other work.')
def request(policy,seconds=0,payload=b''):
 image=policy['image']
 if policy.get('enabled') is not True or not re.fullmatch('sha256:[0-9a-f]{64}',image):raise ValueError('Ascend not configured')
 if type(seconds)!=int or not 0<=seconds<=3600:raise ValueError('invalid seconds')
 script=(layout.CODE/'ascend_node.py').read_text()
 data=ascend_link.ssh('python3 -I -c '+shlex.quote(script)+' '+image+' '+str(seconds),payload,timeout=seconds+(180 if seconds else 35))
 if not data.startswith(b'ASCEND '):raise ValueError('bad accelerator response')
 return json.loads(data[7:])
def status(refresh=True):
 if not refresh:return load(STATE)
 config=load(POLICY)
 try:
  v=request(config);cards=v['cards']
  if v.get('status')!='ok' or not cards:raise ValueError('inventory')
  v.update(idle=sum(bool(c['idle']) for c in cards.values()),leased=sum(bool(c['reserved']) for c in cards.values()),detected=len(cards))
 except Exception as e:v=dict(status='unavailable',error=type(e).__name__)
 v.update(at=time.time(),type='Ascend 910B3',enabled=bool(config.get('enabled')))
 put(STATE,v);return v
def names(arg):
 if not isinstance(arg,str):raise ValueError('expected comma-separated paths')
 return [trial.validpath(x.strip()) for x in arg.split(',')] if arg else []
class CacheBusy(Exception):pass
def stage(plan,key='',data=b''):
 script=(layout.CODE/'ascend_node.py').read_text()
 command=shlex.join(['python3','-I','-c',script,'stage',json.dumps(plan),key])
 answer=ascend_link.ssh(command,data,timeout=180+plan.get(key,0)//2**20)
 if not answer.startswith(b'ASCEND '):raise ValueError('invalid cache response')
 info=json.loads(answer[7:])
 if info.get('status')=='busy':raise CacheBusy()
 return info
def publish(plan,files,stats):
 if not plan:return
 from ascend_node import validate_plan
 validate_plan(plan)
 missing=stage(plan)['missing']
 for key in missing:
  stream=files[key]
  stream.seek(0)
  result=stage(plan,key,stream)
  if result.get('status') not in ('hit','stored'):raise ValueError('unconfirmed cache upload')
  if result['status']=='stored':stats['uploaded_bytes']+=plan[key]
 stats['reused_bytes']=sum(plan.values())-stats['uploaded_bytes']
def package(home,script,inputs,outputs,*,cache=None):
 import contextlib
 src=[trial.validpath(script)]+names(inputs);dst=names(outputs)
 if not script.endswith('.py') or len(src)>65 or len(dst)>32 or len(set(src+dst))!=len(src+dst):
  raise ValueError('invalid script, too many files or repeated name')
 buf=io.BytesIO();left=256*2**20;hashes={};plan={};cached={};files={}
 with contextlib.ExitStack() as stack,zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_STORED) as z:
  for name in src:
   if cache is not None and name!=script:
    stream,size=stack.enter_context(trial.public_file(home,name,50*2**30))
    if size>=2**20:
     dig=hashlib.sha256();remaining=size
     while remaining:
      block=stream.read(min(remaining,4*2**20))
      if not block:raise ValueError('short file')
      dig.update(block);remaining-=len(block)
     if stream.read(1):raise ValueError('input grew')
     key=dig.hexdigest()
     cached[name]=hashes[name]=key;plan[key]=size;files[key]=stream
     if sum(plan.values())>50*2**30:raise ValueError('Ascend cache set exceeds 50 GiB')
     continue
   data=trial.fetch(home,name,left);left-=len(data)
   hashes[name]=trial.digest(data);z.writestr('input/'+name,data)
  if cache is not None:
   cache.update(uploaded_bytes=0,reused_bytes=0,files=len(plan))
   publish(plan,files,cache)
  z.writestr('job.json',json.dumps(dict(script=script,inputs=src,outputs=dst,cached=cached,plan=plan)))
 return buf.getvalue(),dst,hashes
def receive(files,expected):
 if not isinstance(files,dict) or set(files)!=set(expected):raise ValueError('mismatched outputs')
 out={};left=64*2**20
 for n in expected:
  data=base64.b64decode(files[n],validate=True);left-=len(data)
  if left<0:raise ValueError('oversized outputs')
  out[n]=data
 return out
def save_files(home,files):
 import tool
 root=Path(home['base'])
 gate.check_storage(root,sum(map(len,files.values())))
 for name,data in files.items():
  with tempfile.TemporaryFile(dir=P) as stream:
   stream.write(data);stream.seek(0)
   cmd='set -C; mkdir -p -- '+shlex.quote(str(Path(name).parent))+' && cat > '+shlex.quote(name)
   if not tool.run(cmd,source=stream).startswith('exit 0 '):raise ValueError('output already exists or cannot be written')
  if trial.fetch(home,name,len(data))!=data:raise ValueError('output transfer mismatch')
def invoke(r,script,inputs='',outputs='',seconds=600):
 import tool,hybrid_ops
 _,home=verify(r)
 order=load(r/'assignment.json')
 if (not hybrid_ops.active() or order.get('decision')!='RUN' or order.get('project')!=r.parent.name or
     order.get('trial') or order.get('kit') or not (r.parent.parent==P/'projects')):raise ValueError('requires active main RUN')
 if type(seconds)!=int or not 1<=seconds<=3600:raise ValueError('invalid duration')
 limit=order.get('gpu_once_seconds')
 if limit is not None:
  if type(limit)!=int or limit<=0 or (r/'gpu_attempt').exists():return 'DEFERRED: accelerator window unavailable'
  seconds=min(seconds,limit)
 policy=load(POLICY)
 if not policy.get('enabled'):return 'DEFERRED: Ascend disabled'
 gate.check_storage(Path(home['base']),0)
 started=time.time();cache={}
 try:payload,dst,hashes=package(home,script,inputs,outputs,cache=cache)
 except CacheBusy:return 'DEFERRED: Ascend disk reserve or leased files'
 tool.log(event='request',tool='run',args=dict(command='lab.ascend '+script,seconds=seconds,backend='ascend',cache=cache,files=hashes,outputs=dst))
 try:
  verify(r)
  if limit is not None:(r/'gpu_attempt').touch(exist_ok=False)
  x=request(policy,seconds,payload)
  if x.get('status')=='busy':
   if limit is not None:(r/'gpu_attempt').unlink(missing_ok=True)
   answer='DEFERRED: no idle Ascend card or host resource'
   tool.log(event='result',tool='run',output=answer)
   return answer
  if type(x.get('card'))!=int or not 0<=x['card']<8:raise ValueError('invalid placement')
  card=x['card'];res=x.get('result',{})
  rc=res.get('rc',124 if x.get('status')=='timeout' else 125)
  if type(rc)!=int or x.get('status')!='ran' and not rc:raise ValueError('invalid result')
  verify(r);files={}
  if not rc:
   files=receive(res['files'],dst)
   with gate.track_writes(Path(home['base'])):save_files(home,files)
  elapsed=round(time.time()-started,2)
  proof=dict(backend='Ascend910B3',card=card,image=policy['image'],input_sha256=hashes,cache=cache,
             output_sha256={k:trial.digest(v) for k,v in files.items()},rc=rc,seconds=elapsed,started=started)
  put(r/'accelerator'/('%d.json'%time.time_ns()),proof)
  tool.log(event='exit',rc=rc,gpu='ascend:'+str(card),reason='wall timeout' if rc==124 else '',seconds=elapsed,backend='ascend')
  answer=f'exit {rc} Ascend910B3 physical={card} logical=npu:0 end_to_end={elapsed}s cache={cache} '+x['status']+'\n'+res.get('log',x.get('log',''))[-20000:]
  tool.log(event='result',tool='run',output=answer)
  return answer
 except Exception as e:
  tool.log(event='error',tool='run',reason=type(e).__name__)
  raise
if __name__=='__main__':
 import sys
 result=status()
 if 'summary' in sys.argv:result={k:v for k,v in result.items() if k!='cards'}
 print(json.dumps(dict(ascend=result),indent=2))
