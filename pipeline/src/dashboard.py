"""Read-only observer with a private socket and an authenticated loopback endpoint."""
import base64,contextlib,http.client,secrets,socket,stat
import layout
import model_policy as routespec
import functools,gzip,collections,datetime as dt,fcntl,http.server,json,os,re,socketserver,sys,tempfile,threading,time
from pathlib import Path
import priorities
from layout import STATE as P
H=P/'scheduler'
ROOT=layout.DASHBOARD
SOCK=ROOT/'dashboard.sock'
PAGE=ROOT/'dashboard.html'
LOOPBACK=('127.0.0.1',8765)
PASSWORD=ROOT/'viewer.password'
TZ=dt.timezone(dt.timedelta(hours=8))
ID=re.compile('[0-9a-f]{64}')
def epoch(s):
 try:return int(s) if type(s) in (int,float) else int(dt.datetime.fromisoformat(s).timestamp())
 except (ValueError,TypeError,OverflowError):return 0
def mtime(f):
 try:return int(f.stat().st_mtime)
 except OSError:return 0
def text(f,n=120000):
 try:
  if f.is_symlink() or not f.is_file():return ''
  with f.open('rb') as fd:return fd.read(n).decode('utf8','replace')
 except OSError:return ''
def obj(f):
 try:
  s=text(f,3000000).strip().removeprefix('```json').removesuffix('```').strip()
  d=json.loads(s)
  if isinstance(d,dict):return d
 except ValueError:pass
 return {}
@functools.lru_cache(2100)
def clean(v,n=600):
 if not isinstance(v,str):return ''
 s=re.sub(r'\[([^\]\n]{1,120})\]\(https?://[^)\s]+\)',r'\1',v[:24000])
 s=re.sub(r'(?i)(?:https?|ssh|sftp|file)://[^\s，。；）]+|(?:/(?:home|root|mnt|var|tmp|srv|data|opt|etc|usr|workspace|dev|run)/|\.secrets/)[^\s，。；）]+','〔已略〕',s)
 s=re.sub(r'(?i)(?:\b(?:sk-|ghp_|github_pat_)[a-zA-Z0-9_.-]{8,}|(?:bearer\s+|(?:password|passwd|token|secret|api[_ -]?key|密码|密钥|令牌)\s*[:=：]\s*)[^\s，。]+|[\w.+-]+@[\w.-]+|(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)|[a-zA-Z0-9_=+-]{32,})','〔已略〕',s)
 s=re.sub(r'[\u0000-\u001f\u202a-\u202e\u2066-\u2069]+|\s+',' ',s.replace('`','').replace('**','')).strip()
 return s[:n]+('…' if len(s)>n else '')
def write(f,b):
 with tempfile.NamedTemporaryFile(dir=f.parent,delete=False) as t:t.write(b)
 os.replace(t.name,f)
def transitions(f):
 out=collections.defaultdict(list)
 try:
  with f.open('rb') as fd:
   fd.seek(max(f.stat().st_size-8000000,0))
   for line in fd:
    try:
     a=json.loads(line)
     out[a['project']].append([epoch(a['at']),a['action'],int(a.get('after',0))])
    except (ValueError,TypeError,KeyError):pass
 except OSError:pass
 return out
def card(pid,roundno,at,by,title,result,limit,kind):
 if not all(isinstance(x,str) and x.strip() for x in (title,result,limit)) or kind not in ('进展','卡点'):return None
 return dict(id=pid[:10],n=roundno,t=at,by=by,title=clean(title,40),result=clean(result,220),limit=clean(limit,170),kind=kind)
def bulletin(pid,n,v):
 source=v.get('source','')
 if not isinstance(source,str) or not re.fullmatch('hybrid/reviews/[0-9]+',source):return
 a=H/'reviews'/source.split('/')[-1]
 if v.get('decision')=='DELEGATE':
  receipt=obj(a/'delegated.json')
  if (receipt.get('project'),receipt.get('after'))!=(pid,f'{n:05d}'):return
 elif pid[:10] not in obj(a/'accepted.json').get('projects',[]):return
 r=obj(a/'response.txt').get(pid[:10])
 if not isinstance(r,dict) or r.get('decision')!=v.get('decision'):return
 b=r.get('bulletin')
 if isinstance(b,dict):
  author='Claude Code' if obj(a/'model-route.json').get('backend')=='claude' else 'Codex'
  return card(pid,n,epoch(v['at']),author,b.get('title'),b.get('result'),b.get('limit'),b.get('kind'))
def direction_cards():
 cards={}
 for path in sorted((H/'reviews').glob('[0-9]*/accepted.json')):
  a=obj(path)
  for pid,v in a.get('directions',{}).items():
   if not ID.fullmatch(pid) or pid[:10] not in a.get('projects',[]):continue
   row=cards.setdefault(pid,{})
   thesis=v.get('thesis')
   if thesis and not row.get('thesis'):
    row['thesis']=' · '.join(clean(thesis.get(k),180) for k in ('beneficiary','difficulty','observation','contribution','rival','evidence','falsifier'))
   if v.get('reason'):row['change']=clean(v.get('stance'),14)+' · '+clean(v['reason'],400)
   if v.get('seen'):
    row['reply']=clean(v.get('reply'),14)+' · '+clean(v.get('effect'),360) if v.get('effect') else '未记录回应'
    row['seen']=v['seen']
 for path in sorted((H/'directions').glob('[0-9]*/accepted.json')):
  v=obj(path)
  if v.get('id')!=path.parent.name:continue
  for pid,x in v.get('items',{}).items():
   if not ID.fullmatch(pid):continue
   row=cards.setdefault(pid,{})
   row['opinion']=' · '.join(clean(x.get(k),320) for k in ('claim','challenge','test'))
   row['comparison']=clean(v.get('comparison'),420)
   if row.get('seen')!=v['id']:row['reply']='尚无对应决策记录'
 return cards
def data():
 directions=direction_cards()
 w=obj(H/'workflow.json');s=obj(H/'status.json');res=s.get('resources',{});q=s.get('quota',{})
 if not w.get('projects_by_id') or not s.get('at'):raise ValueError('scheduler data unavailable')
 now=int(time.time());cfg=priorities.plan();trans=transitions(H/'transitions.jsonl')
 leads={v['project']:v for v in w.get('leads',{}).values() if 'project' in v}
 policy=routespec.read()
 projects=[];news=[];seeds=obj(P/'dashboard_notes.json')
 for pid,x in w['projects_by_id'].items():
  if not ID.fullmatch(pid):continue
  d=P/'projects'/pid;item=obj(d/'item.json')
  code=next((k for k,v in priorities.LANES.items() if v==priorities.track(d,item,cfg)),'other')
  lead=leads.get(pid,{});tag=pid[:10];n=int(x['after']);r=d/f'{n:05d}';state=x['action']
  changes=trans[pid];since=changes[-1][0] if changes and changes[-1][1:]==[state,n] else 0
  problem=clean(item.get('problem'),620);title=clean(lead.get('title') or seeds.get(tag,{}).get('name'),40) or clean(problem,34) or tag
  history=[];recent=None
  for i in range(n,-1,-1):
   op=H/'orders'/pid/f'{i:05d}.json'
   decision=obj(op)
   if decision.get('project')!=pid or decision.get('after')!=f'{i:05d}':continue
   t=epoch(decision.get('at'))
   if not recent:recent=decision
   if len(history)<(6 if lead else 2):
    history.append(dict(t=t,n=i,decision=decision.get('decision'),assessment=clean(decision.get('assessment'),880),task=clean(decision.get('task'),650)))
   note=seeds.get(tag,{})
   if note.get('round')==i:news.append(card(pid,i,t,'复盘',*note['data']))
   if t>=now-30*86400:
    post=bulletin(pid,i,decision)
    if post:news.append(post)
   if news and news[-1] and news[-1]['id']==tag and news[-1]['n']==i:
    news[-1]['evidence']=clean(decision.get('assessment'),400)
  recent=recent or {}
  ad=obj(r/'admission.json');sealed=mtime(r/'sealed')
  last=max([mtime(r/f) for f in ('progress.txt','events.jsonl','actions.jsonl','response.txt','sealed','assignment.json')]+[epoch(recent.get('at')),since])
  progress=clean(text(r/'progress.txt'),850)
  # Only deliberate checkpoint posts become public to the observer, never arbitrary tool output.
  for message in d.glob('[0-9][0-9][0-9][0-9][0-9]/bulletins/*.json'):
   post=obj(message)
   if post.get('project')!=pid or not message.parent.parent.name.isdigit():continue
   news.append(card(pid,int(message.parent.parent.name),mtime(message),'执行员',post.get('title'),post.get('result'),post.get('limit'),post.get('kind')))
  wave={};jobs=[]
  for f in sorted((H/'subtasks'/pid).glob('[0-9]*/[0-9]*/wave.json'),reverse=True):
   u=obj(f);source=f.parent.name
   if u.get('project')!=pid or u.get('source')!=source or not source.isdigit() or not f.parent.parent.name.isdigit():continue
   k=int(f.parent.parent.name)
   if k==n and not wave:
    wave=dict(t=epoch(u.get('at')),assessment=clean(u.get('assessment'),420))
    for j,task in enumerate(u.get('subtasks',[])):
     sub=f.parent/str(j);ret=obj(sub/'result.json')
     jobs.append(dict(job=clean(task.get('task'),160),state=clean(ret.get('status'),24) or ('运行中' if mtime(sub/'started') else '排队中')))
     last=max(last,mtime(sub/'started'),mtime(sub/'result.json'))
   news.append(bulletin(pid,k,dict(at=u.get('at'),decision='DELEGATE',source='hybrid/reviews/'+source)))
  plan={role:routespec.select(role,code,policy)['selection'] for role in (*routespec.DECISION,'research','trial')} if code!='other' else {}
  actual=obj(r/'receipt.json').get('returned',[])
  payload=dict(policy=plan,worker=clean(ad.get('model'),60),received=clean(', '.join(str(x) for x in actual),100) if isinstance(actual,list) else '',wave=wave,jobs=jobs,id=tag,lane=code,title=title,problem=problem,lead=bool(lead),why=clean(lead.get('why'),250),n=n,state=state,
    reason=clean(x.get('reason'),250),since=since,last=last,start=epoch(ad.get('started')),end=sealed,history=history,
    active=tag in s.get('active_leads',[]),pending=x.get('pending_flash',0),priority=recent.get('priority')=='replication',
    phases=[v for j,v in enumerate(changes) if j==len(changes)-1 or changes[j+1][0]>now-86400],
    progress=progress,report=clean(text(r/'response.txt'),1200) if sealed else '',
    gates=[clean(obj(r/k/'result.json').get('decision'),22) for k in ('novelty','credibility','impact')])
  # Show only controller-accepted records, never draft model output.
  payload['direction']=directions.get(pid,{})
  projects.append(payload)
 a=obj(H/'accelerators.json')
 stats=s.get('direction',{})
 return dict(direction={k:stats[k] for k in ('pending_intake','comparisons','seen','opinions','anchored','projects') if type(stats.get(k))==int},now=now,at=epoch(w['at']),statusAt=epoch(s['at']),paused=(H/'PAUSE_RESEARCH').exists(),issues=len(w['issues']),
  quota={k:q.get(k) for k in ('remaining','asof','reset','state','planned_pct','advance_pp')},flash=s.get('active_flash'),sub=s.get('subtasks_active'),
  studies=[dict(title=clean(v.get('title'),60),question=clean(v.get('question'),500),at=epoch(v.get('at')))
           for v in s.get('studies',[]) if isinstance(v,dict)],
  cpuWaiting=len(res.get('cpu_waiting',[])),
  resources={k:res.get(k) for k in ('cores','load','storage_pct','storage_slow','ram_free','launch_budget')},
  reasons=[{'memory':'内存余量不足或存在内存压力，暂缓新实验','cpu':'CPU 负载或等待过高','io':'磁盘读写压力过高','disk':'可用磁盘低于保留空间','growth':'24 小时存储增量已达上限'}.get(v,clean(str(v),100)) for v in res.get('reasons',[])],npu={k:a.get(k) for k in ('at','idle','leased','detected')},
  projects=projects,news=sorted(filter(None,news),key=lambda x:-x['t'])[:180])
def encode(d):
 return json.dumps(d,ensure_ascii=False,separators=(',',':'),allow_nan=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026').encode()
def page(raw,mode):
 return (layout.UI/'dashboard.template.html').read_bytes().replace(b'__MODE__',mode.encode()).replace(b'__RESEARCH_DATA__',raw)
def generate():
 raw=encode(data())
 write(PAGE,page(raw,'file'))
 return raw,page(raw,'live')
def password():
 st=PASSWORD.lstat()
 if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
  raise ValueError('private viewer password file required')
 value=PASSWORD.read_bytes()
 if not re.fullmatch(rb'[a-f0-9]{32}',value):raise ValueError('invalid viewer password file')
 return value

class Handler(http.server.BaseHTTPRequestHandler):
 timeout=10
 def log_message(self,*args):pass
 def do_HEAD(self):
  # The local control command asks the private socket about the actual listener.
  if self.path!='/' or self.server.address_family!=socket.AF_UNIX:return self.send_error(404)
  self.send_response(200)
  self.send_header('X-Dashboard-Port',str(self.server.port))
  self.end_headers()
 def do_GET(self):
  if not re.fullmatch(r'(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?',self.headers.get('Host','')) or self.headers.get('Sec-Fetch-Site','')=='cross-site':
   return self.send_error(403)
  if self.server.address_family!=socket.AF_UNIX:
   supplied=self.headers.get('Authorization','').encode('latin1')
   if not secrets.compare_digest(supplied,self.server.authorization):
    self.send_response(401)
    self.send_header('WWW-Authenticate','Basic realm="NetOpsLab"')
    self.send_header('Cache-Control','no-store')
    self.send_header('Content-Length','0')
    self.end_headers()
    return
  raw,html=self.server.snap
  if self.path=='/':content=html;mime='text/html'
  elif self.path=='/data':content=raw;mime='application/json'
  elif self.path=='/snapshot.html':content=page(raw,'snapshot');mime='text/html'
  else:return self.send_error(404)
  self.send_response(200)
  self.send_header('Cache-Control','no-store')
  self.send_header('X-Content-Type-Options','nosniff')
  self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
  self.send_header('Content-Type',mime+'; charset=utf-8')
  if 'gzip' in self.headers.get('Accept-Encoding',''):
   content=gzip.compress(content,compresslevel=2);self.send_header('Content-Encoding','gzip')
  self.send_header('Content-Length',str(len(content)));self.end_headers()
  self.wfile.write(content)
class Server(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
 daemon_threads=True
 def handle_error(self,request,client_address):pass
class ForwardServer(http.server.ThreadingHTTPServer):
 def handle_error(self,request,client_address):pass

@contextlib.contextmanager
def listeners(snap):
 if SOCK.is_socket():SOCK.unlink()
 with contextlib.ExitStack() as stack:
  unix=stack.enter_context(Server(str(SOCK),Handler))
  SOCK.chmod(0o600)
  servers=[unix]
  unix.port=0
  try:
   if not os.path.lexists(PASSWORD):write(PASSWORD,secrets.token_hex(16).encode())
   auth=b'Basic '+base64.b64encode(b'lab:'+password())
   tcp=stack.enter_context(ForwardServer(LOOPBACK,Handler))
   tcp.authorization=auth
   servers.append(tcp)
   unix.port=tcp.server_port
  except (OSError,ValueError) as e:
   print('Dashboard TCP unavailable, keeping private socket',type(e).__name__,getattr(e,'errno',None),flush=True)
  for srv in servers:
   srv.snap=snap
   threading.Thread(target=srv.serve_forever,kwargs={'poll_interval':0.1},daemon=True).start()
   stack.callback(srv.shutdown)
  yield servers

def listener_status():
 with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
  sock.settimeout(2)
  try:
   sock.connect(str(SOCK))
   sock.sendall(b'HEAD / HTTP/1.0\r\nHost: localhost\r\n\r\n')
   with http.client.HTTPResponse(sock) as res:
    res.begin()
    port=int(res.getheader('X-Dashboard-Port','0'))
  except (OSError,ValueError,http.client.HTTPException):
   return 'Observer socket not ready'
 if not port:return 'TCP unavailable. Check observer.log and restart the dashboard.'
 return f'VS Code Remote SSH: forward {port} (127.0.0.1), user lab, password via ./pipeline/control dashboard password'

def serve():
 with (H/'observer.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  while True:
   try:snap=generate();break
   except (ValueError,OSError,KeyError):
    time.sleep(15)
  with listeners(snap) as servers:
   while True:
    time.sleep(30)
    try:
     snap=generate()
     for srv in servers:srv.snap=snap
    except Exception as e:print('Observer kept last successful snapshot',type(e).__name__,flush=True)
if __name__=='__main__':
 os.umask(0o077)
 if sys.argv[1:]==['serve']:serve()
 elif sys.argv[1:]==['password']:print(password().decode())
 elif sys.argv[1:]==['listeners']:print(listener_status())
 elif len(sys.argv)==3 and sys.argv[1]=='export':write(Path(sys.argv[2]),page(encode(data()),'snapshot'))
 elif sys.argv[1:]==['build']:generate()
 else:raise SystemExit('serve | build | export PATH | listeners | password')
