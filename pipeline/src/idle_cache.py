"""Executed only inside the isolated project. Match regenerable Go build records, never source/data."""
import hashlib,json,os,re,stat,sys
from pathlib import Path

def groups():
 for base in [Path('.cache'),Path('lab/.cache')]:
  if not base.is_dir() or base.resolve()!=Path.cwd()/base:continue
  for root in sorted(base.iterdir()):
   if not re.fullmatch('go-build|gocache(_[a-zA-Z0-9_-]+)?',root.name) or root.is_symlink() or not root.is_dir():continue
   marker=root/'README'
   if marker.is_symlink() or not marker.is_file() or marker.stat().st_size>4096 or b'cached build artifacts from the Go build system' not in marker.read_bytes():continue
   files=[];total=0;h=hashlib.sha256()
   for folder in sorted(root.glob('??')):
    if not re.fullmatch('[0-9a-f]{2}',folder.name) or folder.is_symlink() or not folder.is_dir():continue
    for p in sorted(folder.iterdir()):
     if p.parent.is_symlink() or not re.fullmatch('[0-9a-f]{64}-[ad]',p.name) or p.name[:2]!=p.parent.name:continue
     s=p.lstat()
     if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_nlink!=1:continue
     files.append(p);total+=s.st_blocks*512
     h.update(str((p.name,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)).encode())
   if total>=32*2**20:
    yield dict(path=str(root),bytes=total,files=len(files),stamp=h.hexdigest()),files

def run(picks):
 candidates=list(groups())
 if not picks:return {'items':[x for x,_ in candidates]}
 approved=[(x,files) for x,files in candidates if x in picks]
 if len(approved)!=len(picks):raise ValueError('cache changed')
 for x,files in approved:
  for p in files:p.unlink()
 return dict(removed=[x for x,_ in approved],released=sum(x['bytes'] for x,_ in approved))

if __name__=='__main__':print(json.dumps(run(json.loads(sys.argv[1]))))
