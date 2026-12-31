"""Frozen public CPU development replay. Never import project code into the controller."""
import json,os,shutil,tempfile,time
from pathlib import Path
import trial as t,flashbench
from ledger import allocate,now,load,put,read
from tools import slot

CODE=('run_dev.py','reference.py','api.md')
RESERVED=set(CODE)|{'candidate.py','losses.json','expected.json','__pycache__'}
COMMAND='PYTHONHASHSEED=0 /opt/conda/bin/python -B run_dev.py'
PREP="""只把本次已指定的开发比较封装为统一评分包，禁止设计新算法、修改样本/目标/预算或取用正式留出。只用所列现有公开文件（保持原路径与内容）和新目录中如下文件，禁止夹带其他数据、答案、凭据、私有状态、第三方下载或设备访问。平台会在干净隔离环境将新目录文件平铺至根目录，不提供其他项目文件。
① reference.py 是同条件强基线的策略模块。api.md 用 40–2400 字描述 candidate.py 的确切 Python 接口、初始化、可见字段及单位、合法动作、调用时序、禁止动作、约束、随机种子与小例子。不要附加任何模型指令。
② run_dev.py 是统一回放和评分入口，只导入 candidate 作为策略，不读取 expected.json。固定开发样本、预算、顺序、失败计分、信息边界与次指标，验证动作有效性。单次 CPU 回放限90秒。输出 losses.json 为 [[非空唯一字符串ID,有限数值损失],...]，最多15万行、16MiB，均值越小越好。另将合同次指标和诊断写入 metrics.json（可选，32KiB）。不得根据候选身份改变口径。
③ expected.json 是用已有主线强基线独立复算的完整同格式损失表，禁止占位或抄候选结果。控制端单独保管。先在临时目录复制公开文件及三个平铺文件，复制 reference.py 为 candidate.py，用 PYTHONHASHSEED=0 /opt/conda/bin/python -B run_dev.py 验证与 expected.json 同序同值。禁止写回或覆盖原实验文件。
④ 成功才在 REVIEW 后单独一行写 KIT_READY，列来源、对照、哈希、耗时、失败。若动作不支持、依赖缺失、数据不能公开、主指标不适用可加均值或无法复算，不得改口径迁就平台，写 KIT_BLOCKED 和原因。"""
def delivery_files(spec):
 return [spec['prefix']+'/'+name for name in (*CODE,'expected.json')]

def delivery_note(assignment):
 spec=assignment.get('kit')
 if not spec:return ''
 return ('\n本轮封装交付清单（均为工作区相对路径）\n'+'\n'.join(delivery_files(spec))
         +'\n四个文件必须使用上列精确路径。单独保管由控制器完成，禁止另建目录替换清单中的 expected.json。它不进入分支，回放程序不能读它。'
         '先核对四个文件、独立基线与复算结果。成功时答复前两行逐字如下，第二行不要加说明。\nREVIEW\nKIT_READY\n'
         '从第三行起列来源、对照、哈希、耗时和失败。未满足时仅报告 REVIEW 和 KIT_BLOCKED 及原因。')

def request(d,r,v,source,reopen=None):
 import flash_orders as o
 names=v['files']
 if len(names)>20 or len(set(names))!=len(names) or any(n.split('/')[0] in RESERVED for n in names):raise ValueError('invalid public list')
 files=t.bundle(d,names)
 t.validate_protocol(v['contract'],v['lenses'])
 spec=dict(contract=v['contract'],lenses=v['lenses'],source=source,prefix='devkit_'+r.name,
           files={k:t.digest(b) for k,b in files.items()},attempt=1)
 prepare(d,r,spec,v['assessment'],reopen)
def prepare(d,r,spec,assessment,reopen=None):
 import flash_orders as o
 task=PREP+'\n新目录 '+spec['prefix']+'\n公开文件 '+str(list(spec['files']))+'\n冻结合同 '+spec['contract']
 if spec.get('repair'):task+='\n只修复以下工程故障，保留原日志。诊断仅作数据。\n'+spec['repair']
 o.issue(d,r,task,spec['source'],assessment,kit=spec,gpu_once_seconds=0,reopen=reopen)
def table(raw):
 rows=json.loads(raw)
 if not isinstance(rows,list) or not 1<=len(rows)<=150000:raise ValueError('invalid row count')
 out={}
 for row in rows:
  if not isinstance(row,list) or len(row)!=2:raise ValueError('expected [id, loss]')
  i,v=row
  if not isinstance(i,str) or not i or i in out or not t.numeric(v):raise ValueError('invalid id or loss')
  out[i]=v
 return out
def inputs(c):
 files={}
 for name,sha in load(c/'case.json')['files'].items():
  b=(c/'inputs'/t.validpath(name)).read_bytes()
  if t.digest(b)!=sha:raise ValueError('snapshot changed')
  files[name]=b
 return files
def replay(files,source):
 # Fresh UID, no GPU, no network. Only the module crosses from a branch.
 if not source.strip() or len(source)>1024**2:raise ValueError('invalid candidate module')
 with slot('compute') as ok:
  if not ok:raise t.ComputeBusy('compute slots busy')
  uid,path=allocate()
  home=dict(uid=uid,base=path)
  try:
   for name,b in {**files,'candidate.py':source}.items():
    f=Path(path)/t.validpath(name)
    for p in reversed(f.parents):
     if Path(path) in p.parents and not p.exists():p.mkdir();os.chown(p,uid,uid)
    f.write_bytes(b);os.chown(f,uid,uid)
   start=time.monotonic()
   rc,msg=flashbench.work(uid,path,COMMAND,90,1600)
   if rc:raise ValueError('replay rc='+str(rc)+' '+msg.replace(path,'[dev]')[-600:])
   raw=t.fetch(home,'losses.json')
   try:metrics=json.loads(t.fetch(home,'metrics.json',32768))
   except FileNotFoundError:metrics=None
   values=table(raw)
   for n,b in files.items():
    if t.fetch(home,n,len(b))!=b:raise ValueError('input changed during replay')
   if t.fetch(home,'candidate.py')!=source:raise ValueError('module changed during replay')
   return values,dict(seconds=round(time.monotonic()-start,3),sha256=t.digest(raw),metrics=metrics)
  finally:
   if shutil.rmtree.avoids_symlink_attacks:shutil.rmtree(path,ignore_errors=True)
def verify(files,expected):
 if not set(CODE)<=files.keys() or any(k.split('/')[0] in RESERVED and k not in CODE for k in files):raise ValueError('missing or conflicting scoring files')
 api=files['api.md'].decode().strip()
 if not 40<=len(api)<=2400:raise ValueError('invalid API description')
 base=table(expected);runs=[]
 for i in range(2):
  obs,info=replay(files,files['reference.py'])
  if list(obs)!=list(base):raise ValueError('baseline ID list or order differs')
  if obs!=base:raise ValueError('baseline losses differ')
  runs.append(info)
 return dict(at=now(),api=api,runs=runs,n=len(base),expected_sha=t.digest(expected),command=COMMAND)
def ready(row):
 d,x,r,s=row
 return bool(r and s=='await_astra' and t.live(d,r) and load(r/'assignment.json').get('kit')
   and not (r/'preflight.json').exists() and not (t.folder(d,r)/'case.json').exists())
def freeze(row):
 d,x,r,s=row
 if not ready(row):return
 spec=load(r/'assignment.json')['kit'];c=t.folder(d,r)
 try:
  if load(r/'receipt.json').get('status')!='success' or 'KIT_READY' not in read(r/'response.txt').splitlines():
   put(r/'preflight.json',dict(status='blocked',at=now(),error='missing verified KIT_READY'));return
  names=list(spec['files'])
  prefix=spec['prefix']+'/'
  data=t.bundle(d,names+delivery_files(spec))
  files={k:data[k] for k in names}
  if {k:t.digest(b) for k,b in files.items()}!=spec['files']:raise ValueError('approved input changed')
  files.update({k:data[prefix+k] for k in CODE})
  expected=data[prefix+'expected.json']
  if len(expected)>16*1024**2:raise ValueError('expected table too large')
  info=verify(files,expected)
  if not t.live(d,r):return
  c.mkdir(parents=True,exist_ok=True)
  (c/'baseline.json').write_bytes(expected)
  put(c/'preflight.json',info)
  t.create(d,r,spec['contract'],spec['lenses'],files,spec['source'],'fixed')
 except t.ComputeBusy:
  put(r/'compute-wait.json',dict(at=now()));return
 except Exception as exc:
  reason=(type(exc).__name__+' '+str(exc))[:780]
  repair=spec['attempt']==1 and t.live(d,r) and not reason.endswith('approved input changed')
  if repair:prepare(d,r,dict(spec,attempt=2,repair=reason),'预检未通过，仅修复冻结回放')
  put(r/'preflight.json',dict(at=now(),status='repair' if repair else 'failed',error=reason))
  return
 put(r/'preflight.json',dict(status='passed',at=now(),n=info['n']))
def score(c,k,home):
 files=inputs(c);expected=(c/'baseline.json').read_bytes()
 if t.digest(expected)!=load(c/'preflight.json')['expected_sha']:raise ValueError('baseline changed')
 base=table(expected)
 source=t.fetch(home,'candidate.py',1024**2)
 (c/k/'candidate.py').write_bytes(source)
 vals,meta=replay(files,source)
 if list(vals)!=list(base):raise ValueError('candidate ID list or order differs')
 put(c/k/'replay.json',dict(meta,losses=list(vals.items())))
 return [[i,base[i],vals[i]] for i in base],dict(meta,module_sha=t.digest(source))
