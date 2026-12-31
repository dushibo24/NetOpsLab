"""A new design can re-open a scientific decision, never a user pause or a jury vote."""
import hashlib,json,re,unicodedata
from datetime import datetime
import hybrid_ops as h,priorities
from ledger import load,put

def fingerprint(text):
 text=unicodedata.normalize('NFKC',text).casefold()
 return hashlib.sha256(''.join(c for c in text if c.isalnum()).encode()).hexdigest()

def eligible(row,order):
 d,x,r,s=row
 if (not r or s not in ('await_astra','revise','legacy','baseline','retry','followup','resource','continue') or x.get('application')!='SUPPORTED'
     or not priorities.track(d,x,priorities.plan()) or not (r/'sealed').is_file()
     or order.get('project')!=d.name or order.get('after')!=r.name or order.get('decision')!='HOLD'
     or not re.fullmatch(r'hybrid/reviews/[0-9]+',order.get('source',''))):return False
 return d.name[:10] in load(h.H/'reviews'/order['source'].split('/')[-1]/'accepted.json').get('projects',[])

def designs():
 for p in sorted((h.H/'design').glob('*/accepted.json'),reverse=True):
  if p.parent.name.isdigit():yield p.parent.name,load(p)

def current(row,order,records=None):
 if not eligible(row,order):return None
 d,x,r,s=row;tag=d.name[:10]
 seen=set(order.get('considered',[]))
 for batch,record in (designs() if records is None else records):
  suggestion=record.get('advice',{}).get(tag)
  if not isinstance(suggestion,str) or not suggestion.strip():continue
  try:
   if datetime.fromisoformat(record['at'])<=datetime.fromisoformat(order['at']):continue
  except (ValueError,TypeError,KeyError):continue
  # New designs carry exact project+round bindings. Legacy designs used ten digits.
  if 'subjects' in record and record['subjects'].get(tag)!=[d.name,r.name]:continue
  token=fingerprint(suggestion)
  if token in seen:continue
  return dict(batch=batch,at=record['at'],suggestion=suggestion,digest=token)
 return None

def revise(d,r,previous,proposal,replacement):
 """Archive before atomically replacing the order. Idempotent across cold starts."""
 import flash_orders as o,manager as m
 from fcntl import flock,LOCK_EX
 path=o.file(d,r)
 with (path.parent/'reconsider.lock').open('a') as lock:
  flock(lock,LOCK_EX)
  if (m.rounds(d) or [None])[-1]!=r or o.assignment(d,r)!=previous:raise ValueError('stale hold')
  row=(d,load(d/'item.json'),r,m.stage(r))
  if current(row,previous)!=proposal:raise ValueError('stale design')
  archive=h.H/'reconsider'/d.name/r.name/proposal['batch']
  put(archive/'prior.json',previous)
  put(archive/'advice.json',proposal)
  replacement.update(reconsidered=proposal['batch'],considered=previous.get('considered',[])+[proposal['digest']])
  put(archive/'decision.json',replacement)
  put(path,replacement)
