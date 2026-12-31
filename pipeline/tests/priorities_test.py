import unittest
from unittest.mock import patch
import manager as m
import priorities as p
class Targets(unittest.TestCase):
    def test_held_topic(self):
        row=dict(area='ml',scope='ainet-v1',problem='手机直连卫星的语音通话如何切换波束？')
        self.assertIsNone(p.track(m.Path('new'),row,{}))
        self.assertIsNone(m.intake.claim('ml',row['problem'],'ainet-v1'))
        self.assertEqual(p.track(m.Path('new'),dict(row,problem='云服务语音网关切换'),{}),p.AI)
        self.assertIsNone(p.track(m.Path('old'),dict(scope='paused-by-user'),{'old':{'track':p.AI}}))
    def test_focus(self):
        cfg=p.plan()
        items=[(m.Path(k),dict(area='llm',created=0),None,'waiting') for k in cfg]
        items.extend((m.Path(str(i)),dict(area='ml',created=i,scope='ainet-v1'),None,'waiting') for i in range(30))
        items.append((m.Path('wrong'),dict(area='llm',created=-1),None,'waiting'))
        with patch.object(m,'eligible',return_value=True):
            batch=list(m.dispatch(items,16))
        self.assertEqual([p.track(d,x,cfg) for d,x,*_ in batch],[p.G,p.W,p.G,p.W]+[p.AI]*12)
        self.assertNotIn('wrong',[d.name for d,*_ in batch])
        self.assertEqual(len(set(d for d,*_ in batch)),16)
    def test_admission(self):
        with patch.object(m.intake,'ask',return_value='NONE') as ask,patch.object(m.intake,'S',m.Path('/tmp')):
            import tempfile
            with tempfile.TemporaryDirectory() as folder,patch.object(m.intake,'S',m.Path(folder)):
                m.intake.scout('ml',True)
                self.assertIn('独立 ML',ask.call_args.args[1])
                m.intake.scout('llm',True)
                self.assertIn('AI for Network',ask.call_args.args[1])
    def test_ml_track(self):
        for q in ['卫星网络拥塞控制','低轨星座组网','车联网','C-V2X','vehicular traffic','IoV modeling','Starlink']:
            self.assertTrue(p.held_question(q),q)
            self.assertIsNone(m.intake.claim('ml',q,p.TRAFFIC))
        self.assertFalse(p.held_question('流量模型在跨月分类中的迁移'))
        x=dict(area='ml',problem='流量模型',scope=p.TRAFFIC,created=0)
        row=(m.Path('study'),x,None,'waiting')
        self.assertEqual(p.track(*row[:2],{}),p.ML)
        self.assertFalse(m.flashbench.needed(*row[:2]))
        cfg=p.plan()
        test=[(m.Path(k),dict(area='llm',created=0),None,'waiting') for k in cfg]
        test.extend((m.Path(str(i)),dict(x,scope='ainet-v1'),None,'waiting') for i in range(15))
        test.extend((m.Path('ml'+str(i)),x,None,'waiting') for i in range(10))
        with patch.object(m,'eligible',return_value=True):
            tracks=[p.track(d,a,cfg) for d,a,*_ in m.dispatch(test,16)]
        self.assertEqual(tracks,[p.G,p.W,p.G,p.W]+[p.ML]*3+[p.AI]*9)
    def test_manual_stop(self):
        import hybrid_ops as h, tempfile
        with tempfile.TemporaryDirectory() as folder:
            root=m.Path(folder)
            with patch.multiple(h,P=root,STOP=root/'scheduler/PAUSE_RESEARCH'):
                m.save(root/'DEPLOYED','')
                self.assertTrue(h.active())
                m.save(h.STOP,'')
                self.assertFalse(h.active())
                self.assertTrue(h.STOP.exists())
