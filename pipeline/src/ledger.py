"""Project identity is determined by the question, independently of the method or review round."""
import layout,project_paths,stat
import sys,os,time,json,fcntl,re,hashlib,shutil
from pathlib import Path
from layout import STATE as P
B=layout.INPUTS
J=P/'projects'

from sandbox_pool import allocate,pool,PROJECT_UIDS
from records import put,save,load,read
from records import now,topics,ask
from records import key
os.umask(0o077)
def candidate(area,q,app,feedback,source,t):
    if app!='SUPPORTED' or area not in topics or not q.strip() or not feedback.strip():return None
    return dict(area=area,problem=q,application=app,feedback=feedback,source=source,created=t,id=key(q))
def sources():
    import priorities
    for f in sorted((B/'intake-history').glob('*/*/application/??/result.json')):
        x=load(f);p=f.parent;dim=load(p/'dimensions.json')
        q=read(p/'problem')
        if q!=x.get('problem'):continue
        yield candidate(p.parents[2].name,q,dim.get('application',x.get('status')),read(p/'opinion.txt') or x.get('feedback',''),str(p.relative_to(B)),f.stat().st_mtime)
    for f in sorted((P/'intake').glob('*/result.json')):
        x=load(f)
        item=candidate(x.get('area'),x.get('problem',''),x.get('application'),x.get('feedback',''),str(f.parent.relative_to(P)),f.stat().st_mtime)
        if item and x.get('scope') in priorities.SCOPES.values():item['scope']=x['scope']
        yield item
def sync():
    J.mkdir(exist_ok=True)
    for item in sources():
        if not item:continue
        d=J/item['id']
        if (d/'item.json').is_file():continue
        put(d/'item.json',item)
        print(now(),'admit',item['area'],d.name[:10],item['source'],flush=True)
def checkhome(x):
    path=Path(x['base'])
    if path.parent==pool():
        if not re.fullmatch(r'explore-[a-z0-9_]+',path.name):raise ValueError('bad temporary sandbox')
    else:
        project_paths.validate_parent(path)
    st=path.lstat()
    if not (type(x['uid']) is int and x['uid'] in PROJECT_UIDS and stat.S_ISDIR(st.st_mode)
            and st.st_uid==x['uid'] and stat.S_IMODE(st.st_mode)==0o700):
        raise ValueError('bad sandbox')
    return x
def workspace(d):
    if (d/'workspace.json').exists():return project_paths.validate_binding(d,checkhome(load(d/'workspace.json')))
    target=project_paths.destination(d)
    old=B/'exploration'/d.name
    if (old/'outcome.json').is_file() and (old/'sealed').exists():
        x=checkhome(load(old/'permit.json'))
        project_paths.validate_parent(target)
        if os.path.lexists(target):raise FileExistsError(target)
        Path(x['base']).rename(target)
        home=dict(uid=x['uid'],base=str(target),origin='explore')
    else:
        uid,path=allocate(target)
        home=dict(uid=uid,base=path,origin='fresh')
    put(d/'workspace.json',home)
    return home
def verify(r):
    if r.parent.parent!=J:
        arm=r.parent.parent; case=arm.parent
        if (arm.name not in ('A','B') or case.parent.parent!=P/'scheduler/trials' or case.parent.name!=r.parent.name
            or not re.fullmatch(r'[0-9]{5,}',case.name) or not (case/'case.json').is_file()
            or not (J/r.parent.name/case.name/'sealed').is_file() or (case/'comparison.json').exists()
            or load(r/'assignment.json').get('trial')!=arm.name
            or load(r.parent/'item.json')!=load(J/r.parent.name/'item.json')
            or load(r.parent/'workspace.json').get('origin')!='trial'):raise ValueError('invalid trial')
    if not re.fullmatch(r'[a-f0-9]{64}',r.parent.name) or not re.fullmatch(r'[0-9]{5,}',r.name):raise ValueError('round')
    x=load(r.parent/'item.json');a=load(r/'admission.json')
    if not (a.get('status')==x.get('application')=='SUPPORTED' and a.get('problem')==x['problem']==read(r/'problem') and key(x['problem'])==r.parent.name and a['expires']>time.time() and not (r/'sealed').exists()):raise ValueError('inactive')
    return x['area'],project_paths.validate_binding(r.parent,checkhome(load(r.parent/'workspace.json')))
