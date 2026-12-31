"""Trusted node controller. Invoked over pinned SSH, no untrusted code outside Docker."""
import fcntl,json,os,re,subprocess as sp,sys,time,tempfile,uuid,shutil
from pathlib import Path
ROOT=Path.home()/'.netopslab-ascend'
# Own immutable public inputs only. The cache directory is never shared with a container.
import hashlib,stat,contextlib,io,zipfile
GIB=2**30
CACHE_LIMIT=50*GIB
TRIM_AT=CACHE_LIMIT*9//10
TRIM_TO=CACHE_LIMIT*8//10
RESERVE=64*GIB
def items():
 for p in (ROOT/'inputs').glob('*'):
  if not re.fullmatch('[0-9a-f]{64}',p.name):continue
  try:s=p.lstat()
  except FileNotFoundError:continue
  if stat.S_ISREG(s.st_mode) and s.st_nlink==1:yield s.st_mtime_ns,s.st_size,p
def usage():
 entries=list(items())
 return dict(cache_bytes=sum(s for _,s,_ in entries),cache_files=len(entries),cache_limit_bytes=CACHE_LIMIT,cache_trim_bytes=TRIM_AT,free_reserve_bytes=RESERVE)
def validate_plan(plan):
 if (not isinstance(plan,dict) or not 1<=len(plan)<=64 or
     any(not re.fullmatch('[0-9a-f]{64}',k) or type(v)!=int or v<=0 for k,v in plan.items()) or sum(plan.values())>CACHE_LIMIT):
  raise ValueError('invalid cache plan')
def ensure_space(plan,need):
 entries=sorted(items());used=sum(s for _,s,_ in entries)
 target=TRIM_TO if used+need>=TRIM_AT else CACHE_LIMIT
 for _,s,p in entries:
  if used+need<=target and shutil.disk_usage(ROOT).free>=RESERVE+need:break
  if p.name in plan:continue
  with p.open('rb') as f:
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:continue
   p.unlink();used-=s
 return used+need<=CACHE_LIMIT and shutil.disk_usage(ROOT).free>=RESERVE+need
def stage(plan,key='',stream=None):
 validate_plan(plan)
 root=ROOT/'inputs';root.mkdir(mode=0o700,exist_ok=True)
 # One publisher, atomic replacement. Readers hold shared locks for the entire job.
 with (ROOT/'publish.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  tmp=root/'.upload'
  tmp.unlink(missing_ok=True)
  sizes={p.name:s for _,s,p in items()}
  missing=[k for k,s in plan.items() if sizes.get(k)!=s]
  if not key:return dict(status='ok',missing=missing)
  if key not in plan:raise ValueError('wrong key')
  if key not in missing:return dict(status='hit')
  size=plan[key]
  if not ensure_space(plan,sum(plan[k] for k in missing)):return dict(status='busy')
  try:
   digest=hashlib.sha256();left=size
   with tmp.open('xb') as out:
    while left:
     block=stream.read(min(left,4*2**20))
     if not block or shutil.disk_usage(ROOT).free<RESERVE+len(block):raise ValueError('short input or disk low')
     out.write(block);digest.update(block);left-=len(block)
    if stream.read(1) or digest.hexdigest()!=key:raise ValueError('input changed')
    out.flush();os.fsync(out.fileno());os.fchmod(out.fileno(),0o444)
   tmp.replace(root/key)
   return dict(status='stored')
  finally:tmp.unlink(missing_ok=True)
def pin(plan,stack):
 if not plan:return []
 validate_plan(plan)
 mounts=[]
 for key,size in plan.items():
  p=ROOT/'inputs'/key
  handle=stack.enter_context(p.open('rb'))
  fcntl.flock(handle,fcntl.LOCK_SH)
  s=os.fstat(handle.fileno())
  if not stat.S_ISREG(s.st_mode) or s.st_size!=size or not os.path.samestat(s,p.lstat()):raise FileNotFoundError()
  os.utime(handle.fileno(),None)
  mounts.extend(['--mount',f'type=bind,src={p},dst=/ml-cache/{key},readonly'])
 return mounts

def parse(text):
 cards={};idx=None
 for line in text.splitlines():
  m=re.match(r'^\|\s*(\d+)\s+910B3\s*\|\s*(\S+)',line)
  if m:
   idx=int(m[1]);cards[idx]=dict(health=m[2],no_process=False)
  elif idx is not None and re.search(r'\|\s*0000:[0-9A-Fa-f]{2}:',line):
   vals=re.findall(r'\d+',line.split('|')[3])
   if len(vals)==5:
    u,_,_,used,total=map(int,vals);cards[idx].update(util=u,used=used,total=total)
   idx=None
  elif (m:=re.search(r'No running processes found in NPU (\d+)\s*\|',line)) and int(m[1]) in cards:
   cards[int(m[1])]['no_process']=True
 return cards
def read():
 return parse(sp.check_output(['npu-smi','info'],text=True,timeout=12,stderr=sp.DEVNULL))
def free(v):
 return v.get('health')=='OK' and v.get('no_process') and v.get('util')==0 and v.get('total')==65536 and 0<=v.get('used',99999)<=4096
def lease(i):
 f=(ROOT/('slot-'+str(i)+'.lock')).open('a')
 try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:f.close();return None
 return f
def select(cards):
 for i in sorted(cards):
  if not free(cards[i]):continue
  handle=lease(i)
  if not handle:continue
  time.sleep(2)
  if free(read().get(i,{})):return i,handle
  handle.close()
 return None,None
def command(index,image,seconds,name,mounts=()):
 cmd=['docker','run','-i','--rm','--pull=never','--name',name,'--network=none','--user=65534:65534','--cap-drop=ALL','--security-opt=no-new-privileges','--read-only','--memory=16g','--memory-swap=16g','--cpus=4','--pids-limit=256','--shm-size=1g','--log-driver=none','--ulimit','core=0','--tmpfs','/tmp:rw,nosuid,nodev,size=5g,mode=1777']
 for dev in ('davinci'+str(index),'davinci_manager','devmm_svm','hisi_hdc'):cmd+=['--device=/dev/'+dev+':/dev/'+dev+':rw']
 for n in ('driver/lib64','driver/version.info','ascend-toolkit','cann-8.5.0'):
  path='/usr/local/Ascend/'+n
  cmd+=['--mount','type=bind,src='+path+',dst='+path+',readonly']
 cmd+=list(mounts)
 cmd+=[image,'timeout','-k','4',str(seconds),'bash','-c',
       'mkdir -p /tmp/home /tmp/work; source /usr/local/Ascend/ascend-toolkit/set_env.sh >/dev/null; export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/common:/usr/local/Ascend/driver/lib64/driver:/usr/local/Ascend/driver/lib64:$LD_LIBRARY_PATH; export ASCEND_PROCESS_LOG_PATH=/tmp/home/ascend/log; export PYTHONPATH=/opt/netops:$PYTHONPATH; cd /tmp/work && exec python3 -c "$1"','runner',INSIDE]
 return cmd
INSIDE=r"""
import io,json,sys,os,zipfile,subprocess as sp,base64
from pathlib import Path
with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as z:
 job=json.loads(z.read('job.json'))
 for name in job['inputs']:
  p=Path(name)
  assert not p.is_absolute() and '..' not in p.parts
  p.parent.mkdir(parents=True,exist_ok=True)
  key=job.get('cached',{}).get(name)
  if key:p.symlink_to('/ml-cache/'+key)
  else:p.write_bytes(z.read('input/'+name))
with open('/tmp/output','wb') as out:
 rc=sp.run(['python3','-u',job['script']],stdin=sp.DEVNULL,stdout=out,stderr=sp.STDOUT).returncode
with open('/tmp/output','rb') as f:
 f.seek(max(0,os.fstat(f.fileno()).st_size-24000))
 report=dict(rc=rc,log=f.read().decode(errors='replace'),files={})
if rc==0:
 left=64*1024*1024
 for name in job['outputs']:
  p=Path(name)
  if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to('/tmp/work') or p.stat().st_size>left:
   report.update(rc=120,log=report['log']+' missing/invalid output '+name,files={});break
  with p.open('rb') as f:b=f.read(left+1)
  if len(b)>left:raise ValueError()
  left-=len(b)
  report['files'][name]=base64.b64encode(b).decode()
print('RESULT '+json.dumps(report))
"""
def main(image,seconds):
 if not re.fullmatch('sha256:[a-f0-9]{64}',image) or not 0<=seconds<=3600:raise ValueError()
 ROOT.mkdir(mode=0o700,exist_ok=True)
 sp.run(['docker','image','inspect','--format={{.Id}}',image],check=True,stdout=sp.DEVNULL,timeout=10)
 if not seconds:
  cards=read()
  for i,v in cards.items():
   f=lease(i);v['reserved']=not bool(f);v['idle']=bool(f) and free(v)
   if f:f.close()
  fs=shutil.disk_usage(ROOT)
  return dict(status='ok',cards=cards,storage=dict(mounted_total_bytes=fs.total,mounted_free_bytes=fs.free,scratch_per_job_bytes=5*2**30,**usage()))
 job=sys.stdin.buffer.read(270*1024**2+1)
 if not job or len(job)>270*1024**2:raise ValueError()
 if shutil.disk_usage(ROOT).free<20*2**30 or int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])<24*1024**2:return dict(status='busy')
 i,lock=select(read())
 if not lock:return dict(status='busy')
 with lock,contextlib.ExitStack() as stack:
  with zipfile.ZipFile(io.BytesIO(job)) as payload:
   plan=json.loads(payload.read('job.json')).get('plan',{})
  try:mounts=pin(plan,stack)
  except FileNotFoundError:return dict(status='busy',reason='cache changed before lease')
  name='netopslab-'+uuid.uuid4().hex
  cmd=command(i,image,seconds,name,mounts)
  with tempfile.TemporaryFile() as output:
   try:
    p=sp.run(cmd,input=job,stdout=output,stderr=sp.STDOUT,timeout=seconds+25)
   except sp.TimeoutExpired:
    sp.run(['docker','kill',name],stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=10)
    return dict(status='timeout',card=i)
   length=output.tell();output.seek(max(0,length-92*1024**2))
   buf=output.read()
   if p.returncode!=0 or b'RESULT ' not in buf:
    return dict(status='timeout' if p.returncode in (124,137) else 'runtime_error',card=i,log=buf[-1800:].decode(errors='replace'))
   result=json.loads(buf.rsplit(b'RESULT ',1)[1])
   return dict(status='ran',card=i,result=result)
if __name__=='__main__':
 if sys.argv[1]=='stage':
  ROOT.mkdir(mode=0o700,exist_ok=True)
  result=stage(json.loads(sys.argv[2]),sys.argv[3],sys.stdin.buffer)
 else:result=main(sys.argv[1],int(sys.argv[2]))
 print('ASCEND '+json.dumps(result))
