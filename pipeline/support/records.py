"""Shared record I/O, review checks and single-turn command execution."""
import datetime,hashlib,json,os,re
import subprocess as sp

topics={'ml':'非大模型网络机器学习与统计推断','llm':'大模型与网络运维','systems':'网络系统、协议与测量','p4':'P4 与可编程数据平面'}

def sha(s):return hashlib.sha256(s.encode()).hexdigest()

def save(p,t):
 p.parent.mkdir(exist_ok=True,parents=True)
 tmp=p.with_name(p.name+'.tmp.'+str(os.getpid()))
 tmp.write_text(t);tmp.replace(p)

def put(p,x):save(p,json.dumps(x,ensure_ascii=False,indent=2))

def read(p):
 try:return p.read_text()
 except FileNotFoundError:return ''

def load(p):
 try:return json.loads(read(p))
 except ValueError:return {}

def key(q):
 return sha(re.sub(r'\s+|https?://[^\s)]+','',q))

def now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')

def ask(d,prompt,cmd):
 (d/'prompt').write_text(prompt)
 with (d/'events.jsonl').open('w') as out,(d/'err').open('w') as err:
  r=sp.run(cmd,cwd=d,input=prompt,text=True,stdout=out,stderr=err)
 if r.returncode or not (d/'response.txt').is_file() or not (d/'response.txt').stat().st_size:
  raise RuntimeError('CLI exit '+str(r.returncode))
 return (d/'response.txt').read_text()

def searched(path):
    if not path.is_file():return False
    for line in path.open():
        try:e=json.loads(line)
        except ValueError:continue
        if e.get('type')=='item.completed' and e.get('item',{}).get('type')=='web_search':return True
    return False

def approved(d):
    app=json.loads(read(d/'admission.json') or '{}')
    return app.get('status')=='SUPPORTED' and bool(app.get('problem') and app.get('feedback'))
