"""Persist a structured first line from the existing checkpoint. No calls, no permissions."""
from pathlib import Path
import os,re,json,hashlib
def checkpoint_post(r,note):
 m=re.fullmatch(r'【(进展|卡点)】([^|｜]{1,60})[|｜]([^|｜]{1,300})[|｜]([^|｜]{1,220})',note.strip().splitlines()[0])
 if not m or not all(v.strip() for v in m.groups()):return
 if not re.fullmatch('[0-9a-f]{64}',r.parent.name) or not re.fullmatch('[0-9]{5}',r.name):return
 dest=r/'bulletins'
 if dest.is_symlink():return
 dest.mkdir(mode=0o700,exist_ok=True)
 rec=dict(zip(('kind','title','result','limit'),(v.strip() for v in m.groups())))
 rec.update(project=r.parent.name)
 body=json.dumps(rec,ensure_ascii=False)
 f=dest/(hashlib.sha256(body.encode()).hexdigest()+'.json')
 if f.exists():return
 tmp=f.with_suffix('.tmp')
 tmp.write_text(body);tmp.replace(f)
