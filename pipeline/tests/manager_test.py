import unittest,tempfile
from unittest.mock import patch
import manager as m

class Flow(unittest.TestCase):
 def setUp(self):
    t=tempfile.TemporaryDirectory()
    self.addCleanup(t.cleanup)
    self.p=m.Path(t.name)
    self.r=self.p/'00001';self.r.mkdir()
    m.save(self.r/'sealed','ok')
    m.save(self.r/'response.txt','SUBMIT\nresult')
 def test_approval(self):
    for status in ['WEAK','UNCERTAIN','UNVERIFIED']:
        self.assertIsNone(m.candidate('ml','problem',status,'why','local',1))
    for feedback in ['COVERED HOLD','CHECK TESTABLE','OPEN MATERIAL','技术难，无论文，无设备']:
        self.assertTrue(m.candidate('ml','problem','SUPPORTED',feedback,'local',1))
 def vote(self,role,v):m.put(self.r/role/'result.json',dict(decision=v,feedback=v))
 def test_order(self):
    self.assertEqual(m.stage(self.r),'technical')
    self.vote('novelty','PASS')
    self.assertEqual(m.stage(self.r),'technical')
    self.vote('credibility','PASS')
    self.assertEqual(m.stage(self.r),'impact')
    for v,s in [('REVISE','revise'),('STOP','refuted'),('PASS','ready')]:
        self.vote('impact',v)
        self.assertEqual(m.stage(self.r),s)
 def test_revisions(self):
    self.vote('novelty','STOP');self.vote('credibility','PASS')
    self.assertEqual(m.stage(self.r),'revise')
    self.vote('credibility','REVISE')
    self.assertEqual(m.stage(self.r),'revise')
    self.vote('credibility','STOP')
    self.assertEqual(m.stage(self.r),'refuted')
 def test_resume(self):
    x=m.candidate('ml','test topic','SUPPORTED','important','local',1)
    d=self.p/x['id']
    m.put(d/'item.json',x)
    with patch('research.workspace',return_value=dict(origin='fresh')):
        self.r=m.start(d)
        m.save(self.r/'response.txt','SUBMIT\nfirst report');m.save(self.r/'sealed','ok')
        self.vote('novelty','PASS');self.vote('credibility','REVISE')
        r=m.start(d)
        self.assertEqual(r.name,'00002')
        self.assertIn('first report',m.read(r/'context.md'))
        self.assertIn('REVISE',m.read(r/'context.md'))
        self.assertEqual(m.stage(r),'running')
 def test_return(self):
    from followup import record
    x=m.candidate('ml','topic','SUPPORTED','reason','local',2)
    d=self.p/x['id'];m.put(d/'item.json',x)
    with patch('research.workspace',return_value=dict(origin='fresh')):
        self.r=m.start(d)
        m.save(self.r/'response.txt','SUBMIT');m.save(self.r/'sealed','yes')
        for role in ('novelty','credibility','impact'):self.vote(role,'PASS')
        record(d,self.r,'new independent comparison')
        self.assertEqual(m.stage(self.r),'followup')
        self.assertEqual(m.result(self.r,'novelty'),'PASS')
        new=m.start(d)
        self.assertIn('new independent comparison',m.read(new/'context.md'))
        self.assertEqual(m.stage(new),'running')
        self.assertIn('new independent comparison',m.read(m.start(d)/'target.md'))
 def test_no_success_for_progress(self):
    r=self.p/'00003';r.mkdir();self.r=r
    m.save(r/'sealed','ok');m.save(r/'response.txt','CONTINUE')
    for role in ('novelty','credibility','impact'):self.vote(role,'PASS')
    self.assertEqual(m.stage(r),'revise')
 def test_queue(self):
    items=[(self.p/str(i),dict(area=a,created=i),None,'waiting') for i,a in enumerate(list(m.topics)*5)]
    chosen=list(m.choose(items,16))
    self.assertEqual(len({x[0] for x in chosen}),16)
    self.assertEqual(set(m.collections.Counter(x[1]['area'] for x in chosen).values()),{4})
    self.assertFalse(m.eligible((self.p,{},self.r,'ready')))
 def test_recovers(self):
    m.save(self.r/'response.txt','')
    self.assertEqual(m.stage(self.r),'retry')
    m.save(self.r/'response.txt','BLOCKED\nGPU')
    self.assertEqual(m.stage(self.r),'resource')
    m.save(self.r/'response.txt','CONTINUE\nmore')
    self.assertEqual(m.stage(self.r),'continue')
if __name__=='__main__':unittest.main()
