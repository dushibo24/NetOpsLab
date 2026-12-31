"""Exercise real UID isolation and path selection without production data."""
import os
from pathlib import Path
import unittest
import json
import layout
import project_paths as paths
import ledger
import sandbox_pool
import flashbench
import workspaces


class Projects(unittest.TestCase):
    def record(self, text, scope='scale-v1'):
        pid = ledger.key(text)
        project = layout.STATE/'projects'/pid
        ledger.put(project/'item.json', dict(id=pid, scope=scope, area="llm", problem=text))
        return project

    def test_names_and_isolation(self):
        if os.getuid() != 0:
            self.skipTest("UID sandbox requires controller")
        project = self.record("KV transfer")
        main = ledger.workspace(project)
        self.assertEqual(main, ledger.workspace(project))
        path = Path(main["base"])
        self.assertEqual(path.parent, paths.root()/'scale')
        self.assertEqual(path.name, "KV-transfer--"+project.name[:12])
        target = paths.destination(project, branch='00001-A')
        uid, folder = sandbox_pool.allocate(target)
        branch = layout.STATE/'scheduler/trials'/project.name/'00001/A'/project.name
        paths.validate_binding(branch, ledger.checkhome(dict(uid=uid, base=folder)))
        self.assertNotEqual(uid, main['uid'])
        with self.assertRaises(ValueError):
            paths.validate_binding(project, dict(base=folder))
        with self.assertRaises(ValueError):
            paths.validate_binding(self.record("Wrong project"), main)
        code = """import pathlib,os
p=pathlib.Path(os.environ['HOME'])
assert p==pathlib.Path.cwd()
(p/'sample').write_text('ok')
assert (p/'sample').read_text()=='ok'
for other in [p.parent,pathlib.Path(%r)]:
 try:list(other.iterdir())
 except PermissionError:continue
 raise AssertionError('unexpected access')
""" % folder
        import shlex
        rc, msg = flashbench.work(main['uid'],str(path),'/usr/bin/python3 -I -c '+shlex.quote(code))
        self.assertEqual(rc,0,msg)
        workspaces.validate({"projects_by_id":{project.name:{}}})
        self.assertIn(path.name,(paths.root()/'INDEX.md').read_text())

    def test_paths_fail_closed(self):
        d = self.record("../../hidden/unsafe?name")
        for bad in ('../../bad','00001-../','1-A','00000-C'):
            with self.assertRaises(ValueError):
                paths.destination(d,branch=bad)
        target = paths.destination(d)
        self.assertTrue(target.is_relative_to(paths.root()/'scale'))
        target.symlink_to(paths.root())
        with self.assertRaises((FileExistsError,ValueError)):
            sandbox_pool.allocate(target)
        with self.assertRaises(ValueError):
            ledger.checkhome(dict(base=str(target),uid=sandbox_pool.PROJECT_UIDS.start))
        target.unlink()

    def test_move_waits_and_preserves_snapshot(self):
        import workspace_moves as moves

        if os.getuid() != 0:
            self.skipTest("UID sandbox requires controller")
        d = self.record("Migrating a long experiment")
        r = d/"00042"
        ledger.put(r/"admission.json", {})
        uid, base = sandbox_pool.allocate()
        original = dict(uid=uid, base=base, origin="fresh")
        ledger.put(d/"workspace.json",original)
        src = Path(base)
        st = src.stat()
        key = str(d.relative_to(layout.STATE))
        spec = dict(source=original, inode=[st.st_dev,st.st_ino],round=r.name)
        ledger.put(moves.journal(),{key:spec})
        resources = layout.STATE/"scheduler/resources"
        ledger.put(resources/"usage.json",{src.name:[[10,12345]]})
        ledger.put(resources/"copies.json",dict(entries=[dict(key=src.name)]))
        moves.reconcile()
        self.assertTrue(src.exists())
        self.assertEqual(workspaces.locations(d.name)["work"], base)
        self.assertFalse(moves.pending(d,dict(original,uid=uid+1)))
        (r/"sealed").touch()
        # Simulate interruption after the rename and before updating the binding.
        dest=paths.destination(d)
        src.rename(dest)
        moves.reconcile()
        self.assertFalse(moves.journal().exists())
        self.assertEqual(dest.stat().st_ino,st.st_ino)
        self.assertEqual(workspaces.locations(d.name)["work"],str(dest))
        self.assertEqual(ledger.load(resources/"usage.json")[dest.name],[[10,12345]])
        self.assertEqual(ledger.load(resources/"copies.json")["entries"][0]["key"],dest.name)
        moves.reconcile()
