"""Run python3 -B jury_test.py. No CLI, network or real project changes."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import jury

RESULT = 'PASS\nEMPIRICAL\n依据 https://example.org/paper 核对实测数 RUN#1\n原题 实证改进 同成本更快\n边界 仿真范围'
VETO = 'STOP\nEMPIRICAL\n依据 https://example.org/proof 检查决定性上界\n反证 给定硬上界排除该主张'
REVISE = 'REVISE\nEMPIRICAL\n依据 https://example.org/paper 没有实验\n补做 在独立留出上测'
TRACE = [
    dict(event='request', tool='run', args=dict(command='python evaluate.py')),
    dict(event='exit', rc=0, reason=''),
    dict(event='result', tool='run', output='exit 0 (1s)\nheld_out_count=14'),
    dict(event='request', tool='run', args=dict(command='failed')),
    dict(event='exit', rc=1, reason='timeout'),
    dict(event='result', tool='run', output='exit 0 (1s)\nfake'),
]

def fake(r, prompt, cmd):
    (r/'events.jsonl').write_text(json.dumps(dict(type='item.completed',item=dict(type='web_search',results=[{'domain':'example.org'}]))))
    (r/'prompt').write_text(prompt)
    return RESULT + ' ' + r.name + '-verdict'

class TestJury(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        for name in ('problem','response.txt','context.md','evidence.md'):
            (self.d/name).write_text(name)
        (self.d/'actions.jsonl').write_text('\n'.join(map(json.dumps,TRACE)))

    @patch.object(jury,'ask',side_effect=fake)
    def test_independent_technical_then_final_and_idempotent(self, ask):
        d=self.d
        with self.assertRaises(ValueError):
            jury.review(d,'impact')
        with ThreadPoolExecutor(4) as pool:
            votes=list(pool.map(lambda role:jury.review(d,role), ['credibility','novelty']*2))
        self.assertEqual(ask.call_count,2)
        self.assertTrue(all(v['decision']=='PASS' for v in votes))
        for role in ('novelty','credibility'):
            prompt=(d/role/'prompt').read_text()
            self.assertIn('held_out_count=14',prompt)
            self.assertNotIn('-verdict',prompt)
            self.assertFalse((d/role/'result.tmp').exists())
        self.assertEqual(jury.review(d,'impact')['decision'],'PASS')
        prompt=(d/'impact/prompt').read_text()
        self.assertIn('novelty-verdict',prompt)
        self.assertIn('credibility-verdict',prompt)

    def test_no_pivot(self):
        for text in [RESULT.replace('EMPIRICAL','THEORY'),RESULT.replace('原题 ','改题 ')]:
            vote=jury.parse(text,{1})
            for role in ('impact','novelty'):
                self.assertEqual(jury.original_goal(vote,role)['decision'],'REVISE')
            self.assertEqual(jury.original_goal(vote,'credibility')['decision'],'PASS')

    def test_failure_retry(self):
        d=self.d
        with patch.object(jury,'ask',return_value=RESULT):
            with self.assertRaises(RuntimeError):jury.review(d,'novelty')
        self.assertFalse((d/'novelty/result.json').exists())
        with patch.object(jury,'ask',side_effect=fake):
            self.assertEqual(jury.review(d,'novelty')['decision'],'PASS')
        with patch.object(jury,'ask',side_effect=lambda *a:fake(*a) and REVISE):
            self.assertEqual(jury.review(d,'credibility')['decision'],'REVISE')
        with self.assertRaises(ValueError):jury.review(d,'impact')
        with self.assertRaises(ValueError):jury.review(d,'../fake')

    def test_trace_and_decisions(self):
        _,ok=jury.traces(self.d)
        self.assertEqual(ok,{1})
        for bad in [RESULT.replace('https://',''), VETO.replace('反证 ','理由 '), 'READY', '']:
            with self.assertRaises(ValueError):jury.parse(bad,ok)
        self.assertEqual(jury.parse(RESULT.replace('RUN#1','RUN#4'),ok)['decision'],'REVISE')
        self.assertEqual(jury.parse(RESULT,set())['decision'],'REVISE')
        self.assertEqual(jury.parse(RESULT.replace('EMPIRICAL','THEORY').replace('RUN#1',''),set())['decision'],'PASS')
        self.assertEqual(jury.parse(VETO,set())['decision'],'STOP')
        self.assertEqual(jury.parse(REVISE,set())['decision'],'REVISE')

if __name__ == '__main__':
    unittest.main()
