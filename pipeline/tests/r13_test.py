import unittest,json,copy
from unittest.mock import patch
from studies.llm.paired_agent import r13, r13_client as c, r13_pair as pair
from flashbench import complete,digest
class R13Tests(unittest.TestCase):
 def test_final_usage(self):
  u=dict(zip(c.FIELDS,(41,256,0,22)))
  data=[dict(type='message_start',message=dict(model='deepseek-flash',usage={'input_tokens':999})),dict(type='message_delta',usage=dict(output_tokens=16)),dict(type='message_delta',delta=dict(stop_reason='end_turn'),usage=u),dict(type='message_stop')]
  s=lambda items:b'\n'.join(b'data: '+json.dumps(i).encode() for i in items)
  self.assertEqual(c.final_usage(s(data),True),(u,'deepseek-flash',None,'end_turn'))
  for z in (data[:-1],data[1:],data[:1]+data,data[:1]+data[-1:]):
   with self.assertRaises(ValueError):c.final_usage(s(z),True)
  self.assertEqual(c.final_usage(json.dumps(dict(model='deepseek-flash',usage=u)),False)[0],u)
 def test_reserve(self):
  item=dict(zip(c.FIELDS,(100,100,0,58000)),complete=True)
  self.assertEqual(c.allowance(r13.CAPS,[item],50,60000),2000)
  for row in [dict(item,cache_read_input_tokens=998000), dict(item,output_tokens=59999)]:
   with self.assertRaises(ValueError):c.allowance(r13.CAPS,[row],50,60000)
  with self.assertRaises(ValueError):c.allowance(r13.CAPS,[],200000,5000)
 def test_isolation(self):
  with self.assertRaises(ValueError):r13.run(None,'test wrong pack',b'{}')
  self.assertIsNone(r13.score(None,None,None,'python3 -B run_dev.py solution.py; echo hello',[],None,1))
  with self.assertRaises(ValueError):r13.score(None,None,None,'python3 -B run_dev.py solution.py',[dict(traces_run=108)],None,1)
  self.assertEqual(pair.notice('other'),'')
 def test_acceptance(self):
  row=dict(zip(c.FIELDS,(444,100,0,480)),complete=True,model='deepseek-flash',seq=0)
  a=dict(command='echo ok',rc=0)
  result=dict(model=row['model'],returned=[row['model']],status='success',version='1 (Claude Code)',error=False,rc=0,denied=0,errors=[],seconds=100,tools=1,requests=[row],usage=c.total([row]),cli_usage=c.total([row]),tool_log=[dict(args_sha256=r13.cmd_hash(a['command']))],delivery=dict(sha256=digest(b'abc')),budget=dict(requested=r13.CAPS,enforced=True,truncated=False,cap_exceeded=[]),sweeps=dict(traces_run=0,log=[],full_sweeps=0),execution=dict(affinity_enforced=True,allowed_cpus=[2]))
  v=dict(contract='R13',task_sha=r13.KIT,rc=0,model=row['model'],result=result,actions=[a],solution='abc')
  self.assertTrue(r13.eligible(v))
  self.assertFalse(complete(v))
  for z in [dict(cli_usage={}),dict(requests=[]),dict(seconds=1801),dict(denied=1),dict(usage={}),dict(sweeps=dict(traces_run=9,full_sweeps=.5,log=[dict(rc=0,traces_run=9)]))]:
   self.assertFalse(r13.eligible(dict(v,result=dict(result,**z))))
  self.assertFalse(r13.eligible(dict(v,solution='changed')))
 def test_no_delivery_before_validation(self):
  import tempfile, pathlib
  from ledger import put
  r=pair.J/pair.PROJECT/'00019'
  with tempfile.TemporaryDirectory() as t,patch.object(pair,'BASE',pathlib.Path(t)),patch('ledger.verify',return_value=('test',{})),patch.object(pair.h,'active',return_value=True),patch('tool.run') as work:
   put(pair.BASE/'manifest.json',{'started':'test'})
   self.assertIn('执行',pair.deliver(r))
   put(pair.BASE/'done.json',dict(valid=False))
   self.assertIn('未通过',pair.deliver(r))
   with self.assertRaises(ValueError):pair.deliver(pair.J/'other'/'00019')
   work.assert_not_called()

 def test_large_metered_history(self):
  huge='x'*220000
  prior=dict(zip(c.FIELDS,(900,100,0,41000)),complete=True)
  m=dict(messages=[dict(role='assistant',content=[dict(type='thinking',thinking=huge),dict(type='text',text='answer')]),dict(role='user',content='ok')])
  size=len(json.dumps(m))
  n=c.reserve_size(m,[prior],size)
  self.assertGreater(n,41000)
  self.assertEqual(c.allowance(r13.CAPS,[prior],n,60000),19000)
  self.assertEqual(c.reserve_size(m,[],size),size)
  m['messages'][0]['role']='user'
  self.assertEqual(c.reserve_size(m,[prior],size),size)
  with self.assertRaises(ValueError):c.allowance(r13.CAPS,[prior],size,60000)
 def test_new_order_required(self):
  import tempfile,pathlib
  from ledger import put
  with tempfile.TemporaryDirectory() as tmp,patch('ledger.verify'),patch.object(pair,'J',pathlib.Path(tmp)),patch.object(pair,'PREVIOUS',pathlib.Path(tmp)/'prior'):
   r=pair.J/pair.PROJECT/'00020'
   cfg=dict(decision='RUN',project=pair.PROJECT,task='no approval')
   put(pair.PREVIOUS/'done.json',dict(valid=False));put(r/'assignment.json',cfg)
   self.assertFalse(pair.approved(r))
   put(r/'assignment.json',dict(cfg,task='new study\nR13_TRANSPORT3'))
   self.assertTrue(pair.approved(r))
   put(pair.PREVIOUS/'done.json',dict(valid=True))
   self.assertFalse(pair.approved(r))
