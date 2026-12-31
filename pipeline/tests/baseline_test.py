import manager as m,flashbench as b,unittest,tempfile
class Gate(unittest.TestCase):
 def setUp(self):
    p=tempfile.TemporaryDirectory()
    self.addCleanup(p.cleanup)
    self.d=m.Path(p.name)/'project'
    self.r=self.d/'00001'
    self.uid='cc0123456789abcdef'
    self.record=dict(id=self.uid,model=b.MODEL,rc=0,actions=[dict(rc=0)],task_sha='abc',prompt='q',
        result=dict(model=b.MODEL,returned=[b.MODEL],version='tested (Claude Code)',rc=0,error=False,status='success',answer='prediction'))
    m.save(self.r/'sealed','yes')
    m.save(self.r/'response.txt','SUBMIT\n通用对照 '+self.uid+' test')
    m.put(self.d/'item.json',dict(scope='ainet-v1',area='ml'))
 def test_block(self):
    for area in ('ml','llm'):
        m.put(self.d/'item.json',dict(scope='ainet-v1',area=area))
        self.assertTrue(b.needed(self.d))
        for role in ['novelty','credibility','impact']:m.put(self.r/role/'result.json',dict(decision='PASS'))
        self.assertEqual(m.stage(self.r),'baseline')
        self.assertTrue(m.eligible((self.d,{},self.r,'baseline')))
        v=dict(decision='PASS',feedback='通用核验 '+self.uid+' RUN#7')
        self.assertEqual(b.review_gate(self.r,v,{7})['decision'],'REVISE')
 def test_verified(self):
    m.put(self.r/'flash'/self.uid/'record.json',self.record)
    self.assertEqual(m.stage(self.r),'technical')
    v=dict(decision='PASS',feedback='通用核验 '+self.uid+' RUN#7')
    self.assertEqual(b.review_gate(self.r,v,{6})['decision'],'REVISE')
    m.put(self.r/'novelty'/'result.json',v)
    m.put(self.r/'credibility'/'result.json',b.review_gate(self.r,v,{7}))
    self.assertEqual(m.stage(self.r),'impact')
    m.put(self.r/'impact'/'result.json',v)
    self.assertEqual(m.stage(self.r),'ready')
    self.record['result']['returned']=['other-model']
    m.put(self.r/'flash'/self.uid/'record.json',self.record)
    self.assertEqual(m.stage(self.r),'baseline')
 def test_skip(self):
    m.put(self.d/'item.json',dict(area='llm'))
    self.assertEqual(m.stage(self.r),'technical')
    self.assertFalse(b.complete(dict(self.record,actions=[])))
class Binding(unittest.TestCase):
 def test_real_tool_in_both_tracks(self):
    import tools,tool
    from unittest.mock import patch
    for area,enabled in [('llm',True),('ml',True),('systems',False)]:
        with patch.object(tools,'verify',return_value=(area,dict(uid=123456,base='unused'))),patch.object(b,'needed',return_value=enabled),patch.object(tool,'tools',list(tool.tools)),patch.object(tool,'handle',tool.handle):
            tools.setup(m.Path('/tmp/fake/00001'))
            self.assertEqual('flash_agent' in {v['name'] for v in tool.tools},enabled)
            if enabled:
                with patch.object(b,'invoke',return_value='ok') as job:
                    self.assertEqual(tool.handle('flash_agent',dict(prompt='unit test',filename='data.json')),'ok')
                    job.assert_called_once()
