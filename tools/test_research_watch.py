"""Offline checks for the read-only research observer."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import research_watch as watch


class ResearchWatchTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(watch, 'OUT', self.root))

    def test_rollout(self):
        start = self.root / 'start.txt'
        with self.assertRaises(ValueError):
            watch.watch_start()
        start.write_text('2000-01-01T00:00:00')
        with self.assertRaises(ValueError):
            watch.watch_start()
        start.write_text('2000-01-01T00:00:00+08:00')
        zero = watch.watch_start()
        self.assertEqual(watch.cohort(zero - 1, 0, zero), 'prior_order')
        self.assertEqual(watch.cohort(zero, 0, zero), 'later_order')
        self.assertEqual(watch.cohort(zero, zero, zero), 'new_proposal')

    def test_cumulative_usage(self):
        events = self.root / 'events.jsonl'
        last = {}

        def turn(i, c, o):
            usage = dict(input_tokens=i, cached_input_tokens=c, output_tokens=o)
            events.write_text(json.dumps(dict(thread_id='a')) + '\n' +
                              json.dumps(dict(type='turn.completed', usage=usage)) + '\n')
            return watch.native_usage(events, True, last)

        self.assertIsNone(turn(99, 10, 2))
        self.assertEqual(turn(130, 11, 4), (30, 1, 2))
        self.assertIsNone(turn(1, 0, 0))

    def test_window_and_evidence_corrections(self):
        row = dict(key='T', lane='ml', start=95, issued=90, end=100, ok=True,
                   interrupted=False, cohort='prior_order', preflight=110,
                   verified_minutes=0.25, output=11, paired_at=119,
                   eligible=True, dev_better=[])
        item = dict(id='one', key='T', lane='ml', at=110, kind='work',
                    evidence='fixture', scope='fixture', reviewed=True,
                    human=dict(type='matched', active_minutes=[10, 15, 20], source='test'))
        path = self.root / 'evidence.jsonl'
        path.write_text((json.dumps(item) + '\n') * 2)

        def window(a, b):
            return watch.summarize(a, b, [row], [], [], watch.ledger())

        self.assertEqual(window(1, 100)['closed'], 0)
        self.assertEqual(window(1, 100)['lanes']['ml']['pending'], 1)
        result = window(100, 120)
        self.assertEqual(result['matched_minutes'], {'one': 15})
        self.assertEqual(result['matched_coverage']['round_output_tokens'], 11)
        self.assertEqual(result['lanes']['ml']['carry_in'], 1)
        self.assertEqual(result['lanes']['ml']['scored_pair'], 1)
        self.assertEqual(result['lanes']['ml']['dev_better_pair'], 0)
        item['human'] = dict(type='analogy', minutes=30, source='test')
        with path.open('a') as stream:
            stream.write(json.dumps(item) + '\n')
        self.assertIsNone(window(100, 120)['matched_human_hours_per_elapsed_hour'])
        with path.open('a') as stream:
            stream.write(json.dumps(dict(id='one', kind='withdrawn')) + '\n')
        self.assertEqual(watch.ledger(), [])


if __name__ == '__main__':
    unittest.main()
