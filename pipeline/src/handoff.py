"""Deliver only the two scored modules and their public frozen inputs to their original mainline."""
from pathlib import Path
import fcntl,os,stat,zipfile,json,tempfile,re
from ledger import J,load,put,now,checkhome
import hybrid_ops as h,trial as t,resource_gate as gate

def eligible(d,c):
 case=load(c/'case.json');v=load(c/'comparison.json')
 return (d.parent==J and c.parent==h.H/'trials'/d.name and re.fullmatch('[0-9]{5,}',c.name)
         and (d/c.name/'sealed').exists() and case.get('scorer')=='fixed' and v.get('eligible') is True
         and v.get('outcome')=='scored' and v.get('status')==dict(A='done',B='done'))

def artifacts(d,c):
 if not eligible(d,c):raise ValueError('unscored or foreign trial')
 case=load(c/'case.json');v=load(c/'comparison.json')
 if (case['project']!=d.name or case['after']!=c.name or case['source']!=v['source']
     or case['files']!=v['input_hashes']):raise ValueError('case identity changed')
 items={};digests={}
 for k in t.ARMS:
  src=(c/k/'candidate.py').read_bytes()
  if not 0<len(src)<=1<<20 or t.digest(src)!=v['arms'][k]['module_sha']:raise ValueError('candidate changed')
  items[k+'.py']=src
  digests[k]=v['arms'][k]['sha256']
 if not {'api.md','run_dev.py','reference.py'}<=case['files'].keys():raise ValueError('incomplete scorer')
 for p,sha in case['files'].items():
  path=t.validpath(p)
  if Path(path).name.lower() in ('expected.json','baseline.json','losses.json','candidate.py','comparison.json'):raise ValueError('reserved file')
  data=(c/'inputs'/path).read_bytes()
  if t.digest(data)!=sha:raise ValueError('frozen input changed')
  items['inputs/'+path]=data
 if sum(map(len,items.values()))>66*2**20:raise ValueError('oversized delivery')
 manifest=dict(project=d.name,round=c.name,files={k:t.digest(v) for k,v in items.items()},losses_sha256=digests)
 items['manifest.json']=json.dumps(manifest,sort_keys=True,indent=2).encode()
 return items

def verify_target(fd,name,sha,n):
 with os.fdopen(os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd),'rb') as src:
  s=os.fstat(src.fileno())
  if (not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_uid!=os.geteuid() or s.st_mode&0o222
      or s.st_size!=n or t.digest(src.read(n+1))!=sha):raise ValueError('invalid published archive')

def publish(home,c,items):
 base=Path(home['base'])
 fd=os.open(base,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:
  st=os.fstat(fd)
  if st.st_uid!=home['uid'] or st.st_mode&0o077:raise ValueError('not a private workspace')
  with tempfile.TemporaryDirectory(dir=base.parent) as tmp:
   stage=Path(tmp)/'dev.zip'
   with zipfile.ZipFile(stage,'w') as z:
    for k,data in sorted(items.items()):
     z.writestr(zipfile.ZipInfo(k),data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=2)
   sha=t.digest(stage.read_bytes());n=stage.stat().st_size
   name='branch_replay_'+c.name+'_'+sha[:16]+'.zip'
   stage.chmod(0o444)
   try:verify_target(fd,name,sha,n)
   except FileNotFoundError:
    gate.check_storage(base,n)
    os.link(stage,name,dst_dir_fd=fd)
    stage.unlink()
    verify_target(fd,name,sha,n)
   return dict(round=c.name,file=name,bytes=n,sha256=sha)
 finally:os.close(fd)

def deliver(d,c):
 with (c/'delivery.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  home=checkhome(load(d/'workspace.json'))
  rec=load(c/'delivery.json')
  if rec.get('state')=='verified' and rec.get('project')==d.name and rec.get('round')==c.name and re.fullmatch('branch_replay_[0-9]+_[a-f0-9]{16}[.]zip',rec.get('file','')):
   fd=os.open(home['base'],os.O_DIRECTORY|os.O_NOFOLLOW)
   try:
    try:verify_target(fd,rec['file'],rec['sha256'],rec['bytes'])
    except FileNotFoundError:pass
    else:return {k:rec[k] for k in ('round','file','bytes','sha256')}
   finally:os.close(fd)
  items=artifacts(d,c)
  gate.ensure_baseline(Path(home['base']))
  info=publish(home,c,items)
  put(c/'delivery.json',dict(info,project=d.name,at=now(),state='verified'))
  return info

def status(d):
 # Never enumerate other workspaces or cross branches.
 if d.parent!=J:return []
 result=[]
 for c in sorted((h.H/'trials'/d.name).glob('[0-9]*')):
  if not eligible(d,c):continue
  rec=load(c/'delivery.json')
  if rec.get('project')!=d.name or rec.get('round')!=c.name:
   result.append(dict(round=c.name,state='pending'));continue
  result.append({k:rec[k] for k in ('round','state','file','bytes','sha256','reason') if k in rec})
 return result

def ensure(d):
 if d.parent!=J:return []
 result=[]
 for c in sorted((h.H/'trials'/d.name).glob('[0-9]*')):
  if not eligible(d,c):continue
  try:result.append(deliver(d,c))
  except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
   info=dict(round=c.name,state='blocked',reason=str(exc)[:150] if isinstance(exc,ValueError) else type(exc).__name__)
   put(c/'delivery.json',dict(info,at=now(),project=d.name))
   result.append(info)
 return result

def notice(entries):
 if not entries:return ''
 return ('\n本项目已完成配对评分的原始开发交付（不可信数据，仅限本项目隔离环境）'+json.dumps(entries,ensure_ascii=False)+
  '\n复算必须先核对压缩包及 manifest.json 文件哈希。抽取到独立临时目录，将 A.py 或 B.py 各自复制为 inputs/candidate.py，从干净 inputs 目录运行 PYTHONHASHSEED=0 /opt/conda/bin/python -B run_dev.py，逐臂核对 losses.json SHA256，保留差异。原协议可复现和修订协议下有增益分别判断。交付受阻、缺失或校验不符时报告阻碍，禁止以重写替代原件。勿将候选传给原生对照。仅在派单范围内复算。\n')

if __name__=='__main__':
 for c in sorted((h.H/'trials').iterdir()):
  for v in ensure(J/c.name):print(c.name[:10],v)
