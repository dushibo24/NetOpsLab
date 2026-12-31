"""Resource feedback for dispatch and isolated tools. Only trusted control state is read."""
import layout
import fcntl,os,shutil,subprocess,time,resource
from pathlib import Path
from contextlib import contextmanager
from ledger import P,load,put,checkhome

G=1<<30
CG=Path('/sys/fs/cgroup')
ROOT=P/'scheduler'/'resources'
POLICY=layout.CONFIG/'resource_policy.json'

@contextmanager
def locked(root):
 root.mkdir(parents=True,exist_ok=True)
 with (root/'lock').open('a') as f:
  fcntl.flock(f,fcntl.LOCK_EX)
  yield

def size(path):
 # Physical blocks, no following links, no reading project files.
 v=subprocess.run(['nice','-n','15','ionice','-c3','du','-s','-x','-B1','--',str(path)],
                  capture_output=True,timeout=75)
 if v.returncode:
  # Concurrent experiments can rename transient files while du is walking.
  # Never publish a partial observation.
  raise OSError('incomplete disk sample')
 return int(v.stdout.split()[0])

def observe(key,amount,ts):
 with locked(ROOT):
  data=load(ROOT/'usage.json')
  series=data.setdefault(key,[])
  if series and series[-1][0]>=ts:return
  # Keep one point immediately before the rolling interval. Coalesce samples in a minute.
  while len(series)>1 and series[1][0]<=ts-86400:series.pop(0)
  if len(series)>1 and ts-series[-2][0]<60:series.pop()
  series.append([ts,amount])
  put(ROOT/'usage.json',data)

def sample(path,minimum_age=300):
 path=Path(path)
 key='framework' if path==P else path.name
 ts=time.time()
 prev=load(ROOT/'usage.json').get(key)
 if prev and ts-prev[-1][0]<minimum_age:return
 try:n=size(path)
 except OSError:
  time.sleep(.15)
  n=size(path)
 observe(key,n,ts)

def survey():
 # Scan only the active framework, active projects and recently completed rounds.
 from ledger import J
 try:
  failed=[];seen=set()
  for f in [*J.glob('*/workspace.json'),*(P/'scheduler/trials').glob('*/*/[AB]/*/workspace.json')]:
   rr=max(f.parent.glob('[0-9][0-9][0-9][0-9][0-9]'),default=None)
   if not rr:continue
   done=rr/'sealed'
   if done.exists() and time.time()-done.stat().st_mtime>1200:continue
   try:
    home=Path(checkhome(load(f))['base'])
    if home in seen:continue
    seen.add(home);sample(home)
   except (OSError,ValueError,KeyError,subprocess.TimeoutExpired) as e:failed.append([f.parent.name[:10],type(e).__name__])
  try:sample(P)
  except (OSError,subprocess.TimeoutExpired) as e:failed.append(['framework',type(e).__name__])
  put(ROOT/'sample.json',dict(at=time.time(),errors=len(failed),failed=failed,workspaces=len(seen)))
 finally:
  put(ROOT/'attempt.json',dict(at=time.time()))

def usage(data,ts):
 growth={}
 for k,points in data.items():
  if not points or points[-1][0]<=ts-86400:continue
  base=next((p[1] for p in reversed(points) if p[0]<=ts-86400),points[0][1])
  growth[k]=max(0,points[-1][1]-base)
 return growth

def accounted(ts):
 # Unobserved copies consume capacity until a complete sample taken AFTER
 # publication. Download bandwidth and net storage are separate counters.
 data=load(ROOT/'usage.json');g=usage(data,ts)
 reserved=0
 for lease in load(ROOT/'copies.json').get('entries',[]):
  k=lease['key'];end=lease.get('end')
  if end and data.get(k) and data[k][-1][0]>=end:continue
  if ts-lease['start']>86400:continue
  reserved+=lease['bytes']
  g[k]=g.get(k,0)+lease['bytes']
 return g,reserved

def disk(ts):
 data=load(ROOT/'usage.json');g=usage(data,ts)
 fetched=sum(n for t,n in load(ROOT/'downloads.json').get('log',[]) if ts-t<86400)
 accounted_growth,pending=accounted(ts)
 return dict(growth_bytes=sum(g.values()),pending_bytes=pending,charged_bytes=sum(accounted_growth.values()),download_bytes=fetched,tracked_bytes=sum(p[-1][1] for p in data.values() if p),
             roots=len(data),sample=load(ROOT/'sample.json'))

def charge_download(path,n):
 # Serialize admission before publishing a temporary download into the workspace.
 if type(n)!=int or n<0:raise ValueError('invalid transfer size')
 cfg=load(POLICY);ts=time.time()
 with locked(ROOT):
  rows=[p for p in load(ROOT/'downloads.json').get('log',[]) if ts-p[0]<86400]
  g,_=accounted(ts)
  if (sum(p[1] for p in rows)+n>cfg['downloads_24h_gib']*G or
      sum(g.values())+n>cfg['growth_24h_gib']*G or
      g.get(Path(path).name,0)+n>cfg['workspace_24h_gib']*G or
      shutil.disk_usage(path).free-n<cfg['disk_floor_gib']*G):
   raise ValueError('storage budget: reuse existing files or a smaller public subset')
  key=Path(path).name
  enforce_bulk(cfg,g,key,n)
  rows.append([ts,n]);put(ROOT/'downloads.json',dict(log=rows))
  data=load(ROOT/'usage.json')
  entries=[v for v in load(ROOT/'copies.json').get('entries',[]) if ts-v['start']<86400 and
           not (v.get('end') and data.get(v['key']) and data[v['key']][-1][0]>=v['end'])]
  entries.append(dict(key=key,bytes=n,start=ts,pid=os.getpid()))
  put(ROOT/'copies.json',dict(entries=entries))
  return ts

def finish_copy(ticket):
 with locked(ROOT):
  rows=load(ROOT/'copies.json').get('entries',[])
  for v in rows:
   if v['start']==ticket and v['pid']==os.getpid():v['end']=time.time()
  put(ROOT/'copies.json',dict(entries=rows))

def enforce_bulk(cfg,g,key,n):
 if n<cfg['large_write_mib']*2**20:return
 if ((sum(g.values())+n)*100>cfg['bulk_pause_pct']*cfg['growth_24h_gib']*G or
    (g.get(key,0)+n)*100>cfg['bulk_pause_pct']*cfg['workspace_24h_gib']*G):
  raise ValueError('large transfer deferred: rolling storage reserve, reuse public inputs')

@contextmanager
def track_writes(path):
 # Monitor actual block writes, not stdout size. Throttle scanning to avoid
 # turning the storage monitor into a competing workload.
 before=resource.getrusage(resource.RUSAGE_CHILDREN).ru_oublock
 try:yield
 finally:
  delta=(resource.getrusage(resource.RUSAGE_CHILDREN).ru_oublock-before)*512
  if delta>=load(POLICY)['large_write_mib']*2**20:
   try:sample(path,15)
   except (OSError,subprocess.TimeoutExpired):pass


def pressure(name,which):
 lines=(CG/(name+'.pressure')).read_text().splitlines()
 return float(next(line.split()[1].split('=')[1] for line in lines if line.startswith(which+' ')))

def measure():
 quota,period=(CG/'cpu.max').read_text().split()
 cores=len(os.sched_getaffinity(0))
 if quota!='max':cores=min(cores,int(quota)/int(period))
 ceiling=(CG/'memory.max').read_text().strip()
 host=int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')))*1024
 ram=host if ceiling=='max' else min(host,int(ceiling)-int((CG/'memory.current').read_text()))
 return dict(cores=cores,load=round(os.getloadavg()[0],2),ram_free=ram,free=shutil.disk_usage(P).free,
             cpu=pressure('cpu','some'),io=pressure('io','full'),ram=pressure('memory','full'))

def budget(v,cfg,growth):
 reasons=[]
 cpu=v['cores']*cfg['cpu_target_pct']/100-v['load']
 mem=v['ram_free']/G-cfg['ram_reserve_gib']
 if cpu<1 or v['cpu']>=cfg['cpu_wait_pct']:reasons.append('cpu')
 if mem<1 or v['ram']>=cfg['ram_stall_pct']:reasons.append('memory')
 if v['io']>=cfg['io_stall_pct']:reasons.append('io')
 if v['free']<cfg['disk_floor_gib']*G:reasons.append('disk')
 if growth>=cfg['growth_24h_gib']*G:reasons.append('growth')
 # An unobserved launch initially costs the sandbox CPU affinity and a 2 GiB working set.
 # Spend at most 1/4 of current headroom per poll until actual consumption is visible.
 burst=0 if reasons else max(1,int(min(cpu/4,mem/2)/4))
 pressure=growth*100/(cfg['growth_24h_gib']*G)
 if pressure>=cfg['storage_slow_pct'] and burst:
  burst=max(1,int(burst*(100-pressure)/(100-cfg['storage_slow_pct'])))
 return dict(storage_pct=round(pressure,2),storage_slow=pressure>=cfg['storage_slow_pct'],reasons=reasons,launch_budget=burst,cpu_spare=round(cpu,2),ram_spare_gib=round(mem,2))

def snapshot():
 try:
  cfg=load(POLICY);v=measure();d=disk(time.time())
  return dict(**v,**budget(v,cfg,d['charged_bytes']),disk=d)
 except (OSError,ValueError,KeyError,StopIteration,IndexError):
  return dict(reasons=['telemetry'],launch_budget=0)

def take_compute(quick):
 # A short ramp reservation avoids simultaneous cold starts against one reading.
 # Actual load and PSI take over after three seconds. No lock is held during work.
 with locked(ROOT):
  v=snapshot()
  if set(v['reasons'])-{'growth'} or v['cpu_spare']<(1 if quick else 4) or v['ram_spare_gib']<(.25 if quick else 2):return False
  t=time.time();p=ROOT/'ramp.json'
  rows=[r for r in load(p).get('log',[]) if t-r[0]<3]
  cost=(1,.25) if quick else (4,2)
  if rows and (sum(r[1] for r in rows)+cost[0]>v['cpu_spare'] or
               sum(r[2] for r in rows)+cost[1]>v['ram_spare_gib']):return False
  put(p,dict(log=rows+[[t,*cost]]))
  return True

def ensure_baseline(path):
 if path.name in load(ROOT/'usage.json'):return
 try:sample(path)
 except (OSError,subprocess.TimeoutExpired):
  # Do not turn a slow inventory into a failed scientific result.
  return

def workspace_allowed(d):
 home=load(d/'workspace.json').get('base')
 if not home:return True
 return accounted(time.time())[0].get(Path(home).name,0)<load(POLICY)['workspace_24h_gib']*G

def tool_block(path,name,args):
 cfg=load(POLICY);g,_=accounted(time.time())
 if shutil.disk_usage(path).free<cfg['disk_floor_gib']*G:return 'shared disk low'
 if name=='run':return ''  # finish in-flight work and reclaim storage even at the launch limit
 if sum(g.values())>=cfg['growth_24h_gib']*G:return 'daily lab growth'
 if g.get(path.name,0)>=cfg['workspace_24h_gib']*G:return 'daily workspace growth'
 if name=='fetch' and type(args.get('size_bytes')) is int:
  try:enforce_bulk(cfg,g,path.name,args['size_bytes'])
  except ValueError:return 'bulk transfer reserve'
 if name=='fetch' and disk(time.time())['download_bytes']>=cfg['downloads_24h_gib']*G:return 'daily download budget'
 return ''

def check_storage(path,n):
 cfg=load(POLICY);g,_=accounted(time.time())
 if (shutil.disk_usage(path).free-n<cfg['disk_floor_gib']*G or
     sum(g.values())+n>cfg['growth_24h_gib']*G or
     g.get(Path(path).name,0)+n>cfg['workspace_24h_gib']*G):
  raise ValueError('storage headroom insufficient')
