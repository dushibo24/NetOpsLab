import json, tempfile, unittest, time
from unittest.mock import patch
from pathlib import Path
import dashboard as dash
import dashboard_post as post
class Observer(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
  self.root=Path(temp.name);self.pid='b'*64
  p=patch.multiple(dash,P=self.root,H=self.root/'scheduler');p.start();self.addCleanup(p.stop)
  self.r=self.root/'projects'/self.pid/'00001'
  self.r.mkdir(parents=True)
  self.a=self.root/'scheduler'/'reviews'/'123'
  self.a.mkdir(parents=True)
  self.t=int(time.time())
 def save(self,f,x):
  f.parent.mkdir(parents=True,exist_ok=True);f.write_text(json.dumps(x))
 def seed(self):
  self.save(self.root/'scheduler'/'workflow.json',dict(at=self.t,issues=[],projects_by_id={self.pid:dict(after='00001',action='running')}))
  self.save(self.root/'scheduler'/'status.json',dict(at=self.t))
  self.save(self.r.parent/'item.json',dict(problem='网络状态改变后怎样判断工单',scope='ainet-v1',area='llm'))
 def test_explicit_post(self):
  self.seed()
  post.checkpoint_post(self.r,'普通进度，应该只保留在进度记录中')
  self.assertEqual(dash.data()['news'],[])
  for i in range(2):
   post.checkpoint_post(self.r,'【卡点】外推失败｜两组未覆盖｜扩大验证\n不进入摘要')
  news=dash.data()['news'];self.assertEqual(len(news),1)
  self.assertEqual(news[0]['limit'],'扩大验证')
  self.assertEqual(news[0]['n'],1)
 def test_order_accepted_only(self):
  self.seed()
  self.save(self.a/'response.txt',{self.pid[:10]:dict(decision='RUN',bulletin=dict(kind='进展',title='少了重试',result='减少9次',limit='需复核'))})
  order=dict(project=self.pid,after='00000',decision='RUN',source='hybrid/reviews/123',at=self.t)
  self.save(self.root/'scheduler'/'orders'/self.pid/'00000.json',order)
  self.assertEqual(dash.data()['news'],[])
  self.save(self.a/'accepted.json',dict(projects=[self.pid[:10]]))
  self.assertEqual(dash.data()['news'][0]['by'],'Codex')
  self.assertIsNone(dash.bulletin(self.pid,0,dict(order,source='../reviews/123')))
 def test_delegation_binding(self):
  order=dict(source='hybrid/reviews/123',at=self.t,decision='DELEGATE')
  self.save(self.a/'response.txt',{self.pid[:10]:dict(decision='DELEGATE',bulletin=dict(kind='卡点',title='缺少对照',result='完成一组',limit='需复核'))})
  self.save(self.a/'delegated.json',dict(project=self.pid,after='00001'))
  self.assertIsNone(dash.bulletin(self.pid,0,order))
  self.assertEqual(dash.bulletin(self.pid,1,order)['kind'],'卡点')
 def test_escape(self):
  data='</script><svg/onload=x> /root/folder sk-xxxxxxxxxxxxxxxx 10.0.0.1'
  raw=dash.encode(dict(note=dash.clean(data)))
  for token in (b'<',b'folder',b'sk-',b'10.0.0.1'):self.assertNotIn(token,raw)
  self.assertIn('</script>',json.loads(raw)['note'])
 def test_field_questions(self):
  self.seed()
  self.save(self.root/'scheduler'/'status.json',dict(at=self.t,studies=[
   dict(field='distributed',title='分布式',question='选择是否改变？ /root/private secret https://example.com',at=self.t,note='private draft'),
   dict(field='language',title='语言模型',question='',at=None)]))
  notes=dash.data()['studies']
  self.assertEqual(len(notes),2)
  self.assertIn('选择是否改变',notes[0]['question'])
  self.assertNotIn('private',str(notes))
  self.assertNotIn('https://',str(notes))
  self.assertFalse(notes[1]['at'])
 def test_partial_transition(self):
  self.seed()
  (self.root/'scheduler'/'transitions.jsonl').write_text(json.dumps(dict(project=self.pid,after='00001',at=self.t-8,action='running'))+'\n{"at"')
  self.assertEqual(dash.data()['projects'][0]['since'],self.t-8)
 def test_unavailable(self):
  with self.assertRaises(ValueError):dash.data()

class DashboardTransport(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory()
  self.addCleanup(temp.cleanup)
  root=Path(temp.name)
  p=patch.multiple(dash,SOCK=root/'viewer.sock',PASSWORD=root/'password',LOOPBACK=('127.0.0.1',0))
  p.start()
  self.addCleanup(p.stop)
  self.snap=(b'{"ok":true}',b'private research')
 def fetch(self,port,path='/',**headers):
  import http.client
  c=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
  try:
   c.request('GET',path,headers=headers)
   r=c.getresponse()
   return r.status,r.read()
  finally:c.close()
 def test_vscode_forward(self):
  import base64
  with dash.listeners(self.snap) as (unix,tcp):
   self.assertEqual(tcp.server_address[0],'127.0.0.1')
   self.assertEqual(unix.port,tcp.server_port)
   self.assertIn('forward '+str(unix.port),dash.listener_status())
   password=dash.password()
   self.assertNotIn(password.decode(),dash.listener_status())
   self.assertEqual(dash.PASSWORD.stat().st_mode&0o777,0o600)
   self.assertEqual(dash.SOCK.stat().st_mode&0o777,0o600)
   auth='Basic '+base64.b64encode(b'lab:'+password).decode()
   for path in ('/','/data','/snapshot.html'):
    self.assertEqual(self.fetch(unix.port,path),(401,b''))
    self.assertEqual(self.fetch(unix.port,path,Authorization='Basic wrong'),(401,b''))
    self.assertEqual(self.fetch(unix.port,path,Authorization=auth)[0],200)
   self.assertEqual(self.fetch(unix.port,Authorization=auth,Host='localhost:38765'),(200,self.snap[1]))
   self.assertEqual(self.fetch(unix.port,'/data',Authorization=auth),(200,self.snap[0]))
   self.assertEqual(self.fetch(unix.port,Authorization=auth,Host='example.org')[0],403)
   self.assertEqual(self.fetch(unix.port,Authorization=auth,**{'Sec-Fetch-Site':'cross-site'})[0],403)
  with dash.listeners(self.snap) as (unix,tcp):
   self.assertEqual(dash.password(),password)
   self.assertEqual(self.fetch(unix.port,Authorization=auth)[0],200)
 def test_busy_port_preserves_private_socket(self):
  import socket
  with socket.socket() as s:
   s.bind(('127.0.0.1',0))
   s.listen()
   with patch.object(dash,'LOOPBACK',s.getsockname()), dash.listeners(self.snap) as servers:
    self.assertEqual(len(servers),1)
    self.assertIn('TCP unavailable',dash.listener_status())
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
     c.settimeout(3)
     c.connect(str(dash.SOCK))
     c.sendall(b'GET / HTTP/1.0\r\nHost: localhost\r\n\r\n')
     with c.makefile('rb') as stream:self.assertTrue(stream.read().endswith(self.snap[1]))
