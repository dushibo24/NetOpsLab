import json
import unittest
from unittest.mock import patch, Mock

import field_study as f
import hybrid_manager as b
import hybrid_ops as h
import ledger as l
import supply_test


class Study(unittest.TestCase):
    meter = supply_test.Supply.meter
    screen_pending = supply_test.Supply.screen_pending

    def setUp(self):
        supply_test.Supply.setUp(self)
        self.cap.update(field_study=1)
        self.enterContext(patch.object(h, 'limits', return_value=self.cap))
        self.note = dict(question='what explains the reversal?', note='table 4 https://example.org/source')
        self.idea = dict(problem='Why does the user decision change? https://example.org/task',
                         basis='evidence https://example.org/source')

    def write(self, name='recommendation', **changes):
        self.meter()
        with patch.object(h,'ask',return_value=json.dumps(dict(self.note,**changes))) as call:
            f.study(name,'codex')
            return call.call_args.args[1] if call.called else ''

    def test_no_refill_or_automatic_nomination(self):
        pool = Mock()
        with patch.object(h.meter,'refresh',return_value={}),patch.object(b.shutil,'disk_usage',return_value=Mock(free=100*2**30)):
            b.cycle(pool,{})
        self.assertIn(f.study,[c.args[0] for c in pool.submit.call_args_list])
        self.assertNotIn(h.strategy,[c.args[0] for c in pool.submit.call_args_list])
        self.assertEqual(l.load(h.H/'status.json')['refill_due'],[])
        self.write(follow='../../outside')
        self.assertIsNone(h.latest_design()['follow'])
        self.assertFalse(b.pending_intake())
        self.assertFalse(b.m.rows())
        self.assertEqual(self.write(), '')
        self.assertEqual(f.choose(h.history(),f.models.read(),'codex'),'distributed')
        h.STOP.touch()
        with patch.object(h,'allowed',return_value=True):
            self.assertFalse(self.write())
        h.STOP.unlink()
        with patch.object(h,'allowed',return_value=True):
            self.assertIn(self.note['question'],self.write())
            self.assertIn(self.note['note'],self.write('distributed'))
        self.assertEqual(len(f.notebooks()['recommendation']),2)
        self.assertFalse(b.pending_intake())

    def test_missing_search_and_invalid_response_do_not_replace_notes(self):
        with patch.object(b.m.jury,'searched',return_value=False),self.assertRaises(ValueError):
            self.write(nomination=self.idea)
        with patch.object(h,'allowed',return_value=True),self.assertRaises(ValueError):
            self.write(note='',nomination=self.idea)
        self.assertFalse(f.notebooks()['recommendation'])
        self.assertFalse(b.pending_intake())

    def test_nomination_is_blind_then_initial_evidence_reaches_owner(self):
        self.write(nomination=self.idea)
        self.assertTrue(b.pending_intake())
        self.assertFalse(b.m.rows())
        with patch.object(h,'allowed',return_value=True):
            self.assertIn('"can_nominate": false',self.write('language',nomination=dict(self.idea,problem='different task https://example.org')))
        self.assertEqual(len(b.direction.pending()),1)
        with patch.object(b.m.intake,'ask',return_value='SUPPORTED\nindependent https://example.org/b') as ask,patch.object(b.m.intake,'searched',return_value=True):
            self.meter()
            b.screen(b.pending_intake())
            self.assertNotIn(self.note['note'],ask.call_args.args[1])
        rows=b.orders.queued(b.m.selected(b.m.rows()))
        self.assertEqual(len(rows),1)
        d,x,r,s=rows[0]
        self.assertEqual(x['scope'],f.priorities.PURE_SCOPE)
        self.assertFalse(b.orders.ready(rows[0]))
        with patch.object(h,'allowed',return_value=True):
            self.assertIn('independent https://example.org/b',self.write())
        decision={d.name[:10]:dict(decision='RUN',task='test the observed mechanism',assessment='credible')}
        self.meter()
        with patch.object(b.orders,'ask',return_value=json.dumps(decision)) as call:
            b.orders.review(rows)
            self.assertIn('independent https://example.org/b',call.call_args.args[1])
            self.assertIn(self.note['note'],call.call_args.args[1])
        self.assertTrue(b.orders.ready(rows[0]))

    def test_follow_sealed_rounds_without_changing_orders(self):
        d=self.p/'projects'/('a'*64)
        l.put(d/'item.json',dict(problem='推荐',scope=f.priorities.PURE_SCOPE,area='llm',application='SUPPORTED'))
        for i in (1,2,3):
            r=d/f'{i:05}'
            l.save(r/'response.txt','REVIEW\nobservation '+str(i))
            if i<3:l.save(r/'sealed','ok')
        tag=d.name[:10]
        first=self.write(follow=tag,advice={tag:'different treatment test'},nomination=self.idea)
        import transfer_guidance
        self.assertEqual(transfer_guidance.guidance(first),'')
        self.assertEqual(h.latest_design()['deliver_after'],'00003')
        self.assertNotIn('observation 1',first)
        self.assertIn('observation 2',first)
        self.assertNotIn('observation 3',first)
        self.assertEqual(h.latest_design()['subjects'][tag],[d.name,'00002'])
        self.assertFalse(b.pending_intake())
        self.assertFalse(b.orders.assignment(d,r))
        with patch.object(h,'allowed',return_value=True):
            next_prompt=self.write()
        self.assertIn('observation 1',next_prompt)
        self.assertNotIn('observation 3',next_prompt)
