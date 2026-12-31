"""Validated per-role assignments. The model never supplies the routing key or a command."""
import layout
import argparse, copy, fcntl, hashlib, json, os, tempfile, time
from pathlib import Path
from layout import PIPELINE, RUNTIME, STATE

BASE=PIPELINE/'config/models.json'
LOCAL=STATE/'config/models.json'
ARCHIVE=STATE/'config/history'
LANES=('gateway','scale','llm','ml','pure')
DECISION=('design','intake','lead','review','method','novelty','credibility','impact')
WORK=('scout','research','trial','compute','literature','critique','cleanup','calibration')
ROLES=DECISION+WORK
CC={'flash':('deepseek-public','deepseek-flash'),'kimi':('kimi','k3.1-pro[1m]'),'glm':('glm53-bigmodel','glm-5.3')}
PROFILES=dict(CC.values())
CODEX=('gpt-6.3-astra','gpt-6.2-astra','gpt-6.2-sol','gpt-6.1-terra','gpt-6.1-sol','gpt-6-astra','gpt-6-sol','gpt-6-luna','gpt-5.6-luna')
EFFORT=('low','medium','high','xhigh','max')
OLD='gpt-6.3-astra:high'

def backend(role,value=None):
 if role not in ROLES:raise ValueError('unsupported role '+str(role))
 return 'codex' if role in DECISION and not (isinstance(value,str) and value in CC) else 'claude'

def validate_value(family,value):
 if isinstance(value,str):
  if family=='claude' and value in CC:return
  model,_,level=value.partition(':')
  if family=='codex' and model in CODEX and level in EFFORT:return
 raise ValueError(f'incompatible {family} model, see models list')

def validate(c):
 if not isinstance(c,dict) or set(c)!={'version','defaults','roles','lanes'} or type(c['version'])!=int or c['version']!=1:raise ValueError('invalid policy schema')
 if not isinstance(c['defaults'],dict) or set(c['defaults'])!={'codex','claude'}:raise ValueError('missing defaults')
 for k,v in c['defaults'].items():validate_value(k,v)
 if not isinstance(c['lanes'],dict) or set(c['lanes'])-set(LANES):raise ValueError('unknown lane')
 for overrides in [c['roles'],*c['lanes'].values()]:
  if not isinstance(overrides,dict):raise ValueError('invalid overrides')
  for k,v in overrides.items():validate_value(backend(k,v),v)
 return c
def strict(pairs):
 d={}
 for k,v in pairs:
  if k in d:raise ValueError('duplicate policy key '+k)
  d[k]=v
 return d
def read(path=None):
 source=path if path is not None else LOCAL if LOCAL.exists() else BASE
 return validate(json.loads(Path(source).read_text(),object_pairs_hook=strict))
def digest(c):
 return hashlib.sha256(json.dumps(c,sort_keys=True).encode()).hexdigest()[:16]

def lane(d,item=None):
 import priorities
 if item is None:item=json.loads((d/'item.json').read_text()) if (d/'item.json').exists() else {}
 name=priorities.track(d,item,priorities.plan())
 return next((k for k,v in priorities.LANES.items() if name==v),None)
def select(role,code=None,policy=None):
 if code is not None and code not in LANES:raise ValueError('unknown research lane')
 c=read() if policy is None else policy
 family=backend(role)
 v=c['lanes'].get(code,{}).get(role,c['roles'].get(role,c['defaults'][family]))
 return binding(role,code,v,digest(c))
def binding(role,code,value,revision):
 family=backend(role,value)
 validate_value(family,value)
 if code is not None and code not in LANES:raise ValueError('invalid lane')
 if family=='codex':model,effort=value.split(':');profile=None
 else:profile,model=CC[value];effort=None
 return dict(lane=code,role=role,backend=family,model=model,effort=effort,profile=profile,selection=value,revision=revision)
def verify(route,role):
 if not isinstance(route,dict) or not isinstance(route.get('revision'),str) or route!=binding(role,route.get('lane'),route.get('selection'),route['revision']):raise ValueError('invalid pinned route')
 return route
def worker(ad):
 if 'route' not in ad:
  if ad.get('model')!='deepseek-flash':raise ValueError('unknown legacy worker')
  return 'deepseek-public'
 route=ad['route']
 if not isinstance(route,dict) or route.get('role') not in ('research','trial') or ad.get('model')!=route.get('model'):raise ValueError('worker mismatch')
 return verify(route,route['role'])['profile']
def valid_worker(ad):
 try:return bool(worker(ad))
 except ValueError:return False
def atomic(path,record):
 path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(dir=path.parent,mode='w',delete=False) as f:
  json.dump(record,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
 os.replace(f.name,path)
def pin(d,route):
 verify(route,route['role'])
 atomic(d/'model-route.json',route)
 return route
OPEN_DECISIONS=('gateway','scale','llm','ml','pure')
def unrestricted_time(route):
 return route['role'] in DECISION and (route['lane'] in OPEN_DECISIONS or
        (route['lane'] is None and route['role'] in ('design','review')))
def decision(d,seconds,route):
 if route['role'] not in DECISION:raise ValueError('expected decision role')
 if type(seconds)!=int or seconds<=0:raise ValueError('decision deadline required')
 pin(d,route)
 if unrestricted_time(route):seconds=0
 if route['backend']=='claude':
  wrapper=['timeout','-k','10',str(seconds+40)] if seconds else []
  return wrapper+['/usr/bin/python3','-B',str(layout.CODE/'hybrid_cc.py'),route['role'],route['profile'],str(seconds)]
 return [str(layout.CODE/'ask.sh'),str(seconds),route['model'],route['effort']]
def group(rows,role,policy):
 if not rows:return [],None
 pairs=[(row,select(role,lane(*row[:2]),policy)) for row in rows]
 first=pairs[0][1]
 kept=[(row,r) for row,r in pairs if r['selection']==first['selection'] and unrestricted_time(r)==unrestricted_time(first)]
 if len({r['lane'] for _,r in kept})>1:first=dict(first,lane=None)
 return [row for row,r in kept],first
def matrix(c):
 return {k:{r:select(r,k,c)['selection'] for r in ROLES} for k in LANES}
def update(op,dry=False):
 LOCAL.parent.mkdir(mode=0o700,exist_ok=True,parents=True)
 with (LOCAL.parent/'edit.lock').open('a') as f:
  fcntl.flock(f,fcntl.LOCK_EX)
  old=read();new=validate(op(copy.deepcopy(old)))
  a,b=matrix(old),matrix(new)
  diff=[(k,r,a[k][r],v) for k in LANES for r,v in b[k].items() if v!=a[k][r]]
  if not dry and new!=old:
   atomic(ARCHIVE/(str(time.time_ns())+'-'+digest(old)+'.json'),old)
   atomic(LOCAL,new)
  return dict(before=digest(old),after=digest(new),changes=diff,applied=not dry and new!=old)
def main():
 cli=argparse.ArgumentParser(description='Research model policy')
 sub=cli.add_subparsers(dest='cmd',required=True)
 for name in ('list','history','show','check','set','unset','apply','rollback','reset'):
  p=sub.add_parser(name)
  if name=='show':p.add_argument('lane',nargs='?',choices=LANES)
  if name in ('check','apply'):p.add_argument('file',nargs='?' if name=='check' else None)
  if name in ('set','unset'):
   p.add_argument('level',choices=(*LANES,'global','defaults'));p.add_argument('role')
  if name=='set':p.add_argument('model')
  if name in ('set','unset','apply','rollback','reset'):p.add_argument('--dry-run',action='store_true')
 a=cli.parse_args()
 def change(c):
  if a.cmd=='apply':return read(a.file)
  if a.cmd=='reset':return read(BASE)
  if a.cmd=='rollback':
   prev=sorted(ARCHIVE.glob('*.json'))
   if not prev:raise ValueError('no previous policy')
   return read(prev[-1])
  bucket=c['defaults'] if a.level=='defaults' else c['roles'] if a.level=='global' else c['lanes'].setdefault(a.level,{})
  if a.role=='decisions' and a.level!='defaults':
   if a.cmd=='unset':
    for role in DECISION:bucket.pop(role,None)
   else:bucket.update(dict.fromkeys(DECISION,a.model))
   return c
  if a.cmd=='unset':
   if a.role not in bucket:raise ValueError('no such override')
   del bucket[a.role]
  else:bucket[a.role]=a.model
  return c
 try:
  if a.cmd=='list':out=dict(codex=CODEX,efforts=EFFORT,claude=CC,decision=DECISION,decision_backends=['codex','claude'],decision_group='decisions',work=WORK,lanes=LANES,baseline='deepseek-flash (fixed)')
  elif a.cmd=='history':out=[x.stem for x in sorted(ARCHIVE.glob('*.json'))[-30:]]
  elif a.cmd=='show':
   c=read();out=dict(revision=digest(c),policy=c,effective=matrix(c)) if not a.lane else matrix(c)[a.lane]
  elif a.cmd=='check':out=dict(valid=True,revision=digest(read(a.file)))
  else:out=update(change,a.dry_run)
  print(json.dumps(out,ensure_ascii=False,indent=2))
 except (OSError,ValueError) as e:cli.error(str(e))
if __name__=='__main__':main()
