"""Measure only the ML experiment directories. Inspect ZIP metadata without extracting."""
import json,shlex,os
import ledger as l,priorities,flashbench,ml_space
from pathlib import Path
check=l.B/'meeting_data'
store=check/'verified.json'
def usage():
    archive=l.load(store)
    sizes=[]
    for f in l.J.glob('*/item.json'):
        x=l.load(f)
        if x.get('scope')!=priorities.TRAFFIC or not (f.parent/'workspace.json').is_file():continue
        w=l.checkhome(l.load(f.parent/'workspace.json'))
        statement="""import json,subprocess,zipfile,os
data={'allocated':int(subprocess.check_output(['du','-sx','-B1','.']).split()[0])}
name='meeting_data.zip'
if os.path.isfile(name):
    with zipfile.ZipFile(name) as z:
        members=z.infolist()
        data['zip']={'files':len(members),'archive':os.stat(name).st_size,'unpacked':sum(a.file_size for a in members),'largest':max(a.file_size for a in members)}
print(json.dumps(data))
"""
        rc,out=flashbench.work(w['uid'],w['base'],'/usr/bin/python3 -I -B -c '+shlex.quote(statement),40,1500)
        if rc!=0:raise RuntimeError('usage failed on '+f.parent.name[:10])
        row=json.loads(out)
        row['project']=f.parent.name[:10]
        if row.get('zip'):
            z=row['zip']
            row['archive_verified_at_stage']=archive.get('project')==f.parent.name and archive.get('bytes')==z['archive']
            row['copy_peak']=2*z['archive']
            row['zip_plus_expansion']=z['archive']+z['unpacked']
        row['plan']=ml_space.plan(l.B,w['base'],0,row.get('zip',{}).get('unpacked',0))
        sizes.append(row)
    tmp=os.statvfs('/tmp')
    return dict(at=l.now(),projects=sizes,total_allocated=sum(r['allocated'] for r in sizes),system_tmp_free=tmp.f_bavail*tmp.f_frsize,staging_bytes=(check/'download.partial').stat().st_size if (check/'download.partial').exists() else 0)
if __name__=='__main__':
    snapshot=usage()
    l.put(l.P/'ml_usage.json',snapshot)
    print(json.dumps(snapshot,indent=2))
