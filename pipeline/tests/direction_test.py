"""Sealed evidence -> independent advice -> authorized decision -> dashboard, offline."""
import json,time,unittest
from unittest.mock import patch,Mock
import direction as dr, workflow_test, hybrid_manager as b, hybrid_ops as h
import flash_orders as o, dashboard, model_policy as mp
from ledger import put,load,save,key

QUOTE='strong baseline 42/50 vs proposal 39/50'
CARD={k:'original '+k for k in dr.CARD}

class Directions(unittest.TestCase):
    plan=workflow_test.Lifecycle.plan
    state=workflow_test.Lifecycle.state

    def setUp(self):
        workflow_test.Lifecycle.setUp(self)
        self.enterContext(patch.object(dashboard,'H',h.H))
        self.enterContext(patch.object(h.meter,'refresh',return_value={}))
        self.enterContext(patch.object(b.m.jury,'searched',return_value=True))
        self.policy=mp.read()
        self.now=time.time()
        self.meter()

    def meter(self):
        t=time.time()
        put(h.H/'quota.json',dict(at=t,used=20,initial=20,reset=t+60000,start=t,blocked=False))

    def complete(self,r):
        put(r/'admission.json',dict(mode='execution',model='deepseek-flash'))
        put(r/'receipt.json',dict(status='success'))
        save(r/'sealed','ok')
        save(r/'response.txt','REVIEW\n'+QUOTE+'\n下轮建议 secret recommendation 7')

    def decide(self,decision='RUN',**details):
        payload=dict(assessment='original owner recommendation',task='frozen controlled offline test',decision=decision,direction=details)
        self.meter()
        with patch.object(o,'ask',return_value=json.dumps({self.d.name[:10]:payload})) as ask:
            o.review([self.plan()[0].row])
        return ask.call_args.args[1]

    def select(self):
        plan=self.plan()
        return dr.choose(plan,{p.name:'ml' for p in plan},{},self.policy,'codex',[],self.now,self.cap)

    def answer(self,n=1,quote=QUOTE):
        labels=list('ABCD'[:n])
        item=dict(stance='pause',claim='scientific value',challenge='strong rival <script>',test='next decisive control',
                  quote=quote,reference='https://example.org/paper')
        return json.dumps(dict(comparison='cost of another week',order=labels,items=dict.fromkeys(labels,item)))

    def test_full_cycle(self):
        self.decide(thesis=CARD,stance='continue',reason='initial position')
        self.complete(self.r)
        self.meter()
        pool=Mock()
        with patch.object(b,'supply') as supply:
            supply.due.return_value={}
            b.cycle(pool,{})
        call=next(v for v in pool.submit.call_args_list if v.args[0]==dr.compare)
        with patch.object(h,'ask',return_value=self.answer()) as ask:
            dr.compare(*call.args[1:])
        prompt=ask.call_args.args[1]
        for secret in ('original owner recommendation',self.d.name,'00001','secret recommendation','original contribution'):
            self.assertNotIn(secret,prompt)
        self.assertIn(QUOTE,prompt)
        self.assertEqual(self.state(),'review')
        self.assertFalse(o.assignment(self.d,self.r))
        self.assertIsNone(self.select())
        self.assertEqual(dr.summary()['seen'],0)
        prompt=self.decide(thesis=dict.fromkeys(CARD,'replacement'),stance='redirect',reason='counterexample',
                           reply='disagree',effect='test the physical constraint first')
        self.assertIn('cost of another week',prompt)
        self.assertIn('original contribution',prompt)
        self.assertEqual(self.state(),'execute')
        self.assertEqual(dr.register()[0][self.d.name],CARD)
        self.assertEqual(dr.summary()['responses'],{'disagree':1})
        self.assertEqual(dr.summary()['orders'],{'RUN':1})
        self.assertNotIn('issued_order',dr.register()[1][self.d.name])
        self.assertEqual(dr.summary(True)['first_ten'][0]['decision'],'RUN')
        self.assertNotIn('direction',o.assignment(self.d,self.r))
        card=dashboard.direction_cards()[self.d.name]
        self.assertIn('disagree',card['reply'])
        self.assertNotIn(b'<script>',dashboard.encode(card))
        self.complete(self.d/'00002')
        self.assertTrue(self.select())
        self.assertNotIn('cost of another week',self.decide('HOLD'))
        self.assertEqual(self.state(),'hold')

    def test_pause_bad_quote_stale_and_restart(self):
        self.complete(self.r)
        args=self.select()
        h.STOP.touch()
        with patch.object(h,'ask') as ask:
            dr.compare(*args)
            ask.assert_not_called()
        h.STOP.unlink()
        with patch.object(h,'ask',return_value=self.answer(quote='invented score 50/50')):
            with self.assertRaises(ValueError):dr.compare(*args)
        self.assertFalse(dr.latest())
        self.meter()
        def race(*_):
            self.complete(self.d/'00002')
            return self.answer()
        with patch.object(h,'ask',side_effect=race):dr.compare(*args)
        self.assertFalse(dr.latest())
        self.assertEqual(self.state(),'review')
        self.assertIsNone(dr.choose(self.plan(),{self.d.name:'ml'},{},self.policy,'codex',h.history(),time.time(),self.cap))
        self.assertTrue(self.select())

    def test_round_count_alone_does_not_trigger_comparison(self):
        self.complete(self.r)
        with patch.object(h,'ask',return_value=self.answer()):dr.compare(*self.select())
        self.decide(stance='continue',reason='existing plan')
        r=self.d/'00005'
        self.complete(r)
        self.assertIsNone(self.select())
        put(h.H/'trials'/self.d.name/r.name/'comparison.json',dict(eligible=True))
        self.assertTrue(self.select())

    def test_peer_comparison_and_routing(self):
        self.complete(self.r)
        second=self.d.parent/key('second')
        put(second/'item.json',dict(self.x,problem='second'))
        self.complete(second/'00001')
        route,batch=self.select()
        self.assertEqual(len(batch),2)
        with patch.object(h,'ask',return_value=self.answer(2)):dr.compare(route,batch)
        self.assertEqual({v['rank'] for v in dr.latest().values()},{1,2})
        self.assertTrue(all(v.action=='review' for v in self.plan()))
        self.complete(self.d/'00005')
        put(h.H/'trials'/self.d.name/'00005'/'comparison.json',dict(eligible=True))
        self.policy['roles']['review']='flash'
        self.assertIsNone(self.select())
        opts=dr.choose(self.plan(),{p.name:'ml' for p in self.plan()},{},self.policy,'claude',[],self.now,self.cap)
        self.assertEqual(opts[0]['backend'],'claude')
        self.assertEqual(len(opts[1]),1)

    def test_memory_without_reopening(self):
        q='数据库异常后接手续做 https://example.org/a'
        old=dict(self.x,problem=q)
        o.issue(self.d,None,'two new cases required','old','rule solved six','HOLD')
        index=list(dr.memory([(self.d,old,None,'waiting')]))
        match=dr.related('当前数据满足约束吗 https://example.org/a',index)
        self.assertEqual(match[0]['reopen'],'two new cases required')
        self.assertEqual(dr.related('数据库异常后接手新业务',index)[0]['lesson'],'rule solved six')
        self.assertEqual(dr.related('不相关',index),[])
        self.assertFalse(dr.related(q,index,self.d.name[:10]))
        self.assertEqual(self.state(),'hold')

    def test_no_candidate_leaks_from_an_interrupted_first_review(self):
        self.complete(self.r)
        src='round33 protocol\n第十六轮复核完成\n原数字 27/42 超时，出现 9 次重试\n建议下一轮更换方案 888'
        save(self.r/'evidence.md',src)
        data=dr.evidence(self.r)
        self.assertIn('27/42',data)
        self.assertNotIn('33',data)
        self.assertNotIn('十六',data)
        self.assertNotIn('888',data)
        save(self.r/'interruption','lost response')
        self.assertIsNone(self.select())

    def test_intake_queue_rotates_after_failure(self):
        paths=[]
        for i in range(2):
            d=self.p/'intake'/key(str(i))
            put(d/'question.json',dict(scope='traffic-ml-v1',area='ml',problem='q'))
            put(d/'await-review.json',dict(lane='ml'))
            paths.append(d)
        d=b.pending_intake('codex')
        log=[dict(job='review',time=self.now,target='intake/'+d.name[:10])]
        self.assertEqual(dr.summary()['pending_intake'],2)
        other=b.pending_intake('codex',None,log,self.now+1)
        self.assertNotEqual(d,other)
        put(other/'result.json',dict(application='WEAK'))
        self.assertIsNone(b.pending_intake('codex',None,log,self.now+1))
        self.assertEqual(b.pending_intake('codex',None,log,self.now+91),d)

    def test_missing_search_and_policy_off(self):
        self.complete(self.r)
        with patch.object(b.m.jury,'searched',return_value=False),patch.object(h,'ask',return_value=self.answer()):
            with self.assertRaises(ValueError):dr.compare(*self.select())
        self.assertFalse(dr.latest())
        self.assertEqual(dr.summary()['failures'],1)
        self.assertGreaterEqual(dr.summary()['seconds'],0)
        self.cap['direction_every']=0
        self.assertIsNone(self.select())

    def test_first_ten_retain_issued_task(self):
        self.complete(self.r)
        with patch.object(h,'ask',return_value=self.answer()):dr.compare(*self.select())
        self.decide('HOLD',reply='adapt',effect='reopen only with new evidence')
        put(o.file(self.d,self.r),dict(source='different review',decision='RUN',task='changed'))
        report=dr.summary(True)
        self.assertEqual(report['orders'],{'HOLD':1})
        self.assertEqual(report['first_ten'][0]['task'],'frozen controlled offline test')
        self.assertEqual(report['first_ten'][0]['next_test'],'unavailable')
