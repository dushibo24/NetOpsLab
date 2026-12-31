import unittest
from unittest.mock import patch
from types import SimpleNamespace as S
import ml_space as ms
class Space(unittest.TestCase):
    def disk(self,dev=1,free=50):
        self.enterContext(patch.object(ms.os,'stat',side_effect=lambda p:S(st_dev=dev if p=='b' else 1)))
        self.enterContext(patch.object(ms.os,'statvfs',return_value=S(f_bavail=free,f_bfree=1024,f_frsize=ms.GIB,f_favail=9999)))
    def test_one_mount(self):
        self.disk()
        r=ms.plan('a','b',3*ms.GIB,20*ms.GIB)
        self.assertFalse(r['fits'])
        self.assertEqual(r['filesystems'][0]['remaining'],24*ms.GIB)
    def test_two_mounts(self):
        self.disk(2)
        self.assertTrue(ms.plan('a','b',3*ms.GIB,20*ms.GIB)['fits'])
    def test_download_slots(self):
        self.disk(free=40)
        with self.assertRaises(ValueError):ms.check_fetch('a','b')
    def test_existing_archive(self):
        self.disk(free=26)
        self.assertTrue(ms.plan('a','b',0,ms.GIB)['fits'])
    def test_bad_size(self):
        with self.assertRaises(ValueError):ms.plan('a','b',-1)
class Integration(unittest.TestCase):
    def test_ml_fetch_and_estimate(self):
        from pathlib import Path
        import tools,tool,priorities,json
        with patch.object(tools,'verify',return_value=('ml',dict(uid=123456,base='.'))),patch.object(tools,'load',return_value={'scope':priorities.TRAFFIC}),patch.object(tool,'tools',list(tool.tools)),patch.object(tool,'handle',tool.handle):
            tools.setup(Path('/tmp/fixture/00001'))
            answer=json.loads(tool.handle('space',{'archive_mib':128,'extra_mib':256}))
            self.assertEqual(sum(r['peak_extra'] for r in answer['filesystems']),512*ms.MIB)
            with patch.object(ms,'check_fetch',side_effect=ValueError('shared disk low')) as check:
                with self.assertRaisesRegex(ValueError,'shared disk low'):
                    tool.handle('fetch',{'url':'https://example.org/data','filename':'data'})
                check.assert_called_once()
