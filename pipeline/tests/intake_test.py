"""Offline regression. No real search, CLI, or live queue."""
import tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import intake as m

Q = '已有技术解决且需要昂贵硬件的网络业务如何保障？'
class IntakeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        for name in ('S','I'):
            p = base/name
            p.mkdir()
            mock = patch.object(m, name, p)
            mock.start()
            self.addCleanup(mock.stop)

    def test_review(self):
        with ThreadPoolExecutor(4) as pool:
            claimed = [p for p in pool.map(lambda area:m.claim(area, Q),m.topics) if p]
        self.assertEqual(len(claimed), 1)
        self.assertIsNone(m.claim('p4', Q+' https://example.org/foo'))
        d, = claimed
        first = 'UNCERTAIN\n仍缺后果依据 https://example.org/1'
        second = 'SUPPORTED\n已有部署证实价值 https://example.org/2'
        with patch.object(m, 'searched', return_value=True), patch.object(m,'ask', side_effect=[first,RuntimeError(),second]) as ask:
            with self.assertRaises(RuntimeError):
                m.review(d)
            self.assertFalse((d/'result.json').exists())
            m.review(d)
            self.assertEqual(ask.call_count,3)
            self.assertIn(first,ask.call_args.args[1])
        x = m.load(d/'result.json')
        self.assertEqual((x['application'],x['rounds'],x['problem']), ('SUPPORTED',2,Q))

    def test_missing_search(self):
        d = m.claim('ml', Q)
        with patch.object(m,'ask', return_value='WEAK\nhttps://example.org'):
            with self.assertRaises(ValueError):
                m.review(d)
        self.assertFalse((d/'result.json').exists())

    def test_scout(self):
        with patch.object(m,'ask', side_effect=['题面 '+Q,'WEAK\nhttps://example.org']), patch.object(m, 'searched',return_value=True):
            m.scout('llm')
        result, = m.I.glob('*/result.json')
        x=m.load(result)
        self.assertEqual((x['area'],x['application'],x['rounds']),('llm','WEAK',1))

    def test_depth(self):
        with ThreadPoolExecutor(4) as pool, patch.object(m,'work') as job:
            for depth,count in ((0,4),(12,2),(80,1)):
                futures={}
                m.tick(pool,futures,depth)
                self.assertEqual(len(futures),count)
                for f in futures.values():
                    f.result()
            (m.S/'ml-last').mkdir()
            m.tick(pool,futures,80)
            self.assertFalse(futures)
            d = m.claim('p4',Q)
            m.tick(pool,futures,80)
            futures['p4'].result()
            job.assert_called_with('p4',d)

if __name__ == '__main__':
    unittest.main()
