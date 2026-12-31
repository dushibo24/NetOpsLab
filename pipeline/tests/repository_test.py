"""Repository invariants cover relocation, session boundaries and isolated project lookup."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import layout
import ledger
import repository
import workspaces


class Boundaries(unittest.TestCase):
    def test_code_tree(self):
        self.assertEqual(repository.audit(), [])
        for item in sys.path:
            if item:
                self.assertFalse(Path(item).resolve().is_relative_to(layout.REPO/"var"))

    def test_reject_old_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp)
            (r/"pipeline").mkdir()
            (r/"pipeline/module.py").symlink_to(r/"missing")
            (r/"unexpected.sh").touch()
            (r/"var/lab").mkdir(parents=True)
            issues = repository.audit(r, deployment=True)
            self.assertIn("source link pipeline/module.py", issues)
            self.assertIn("loose file unexpected.sh", issues)
            self.assertIn("obsolete location var/lab", issues)

    def test_intake_source_and_project_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            r = Path(folder)
            state, inputs = r/"state", r/"inputs"
            with patch.multiple(ledger, P=state, J=state/"projects", B=inputs), patch.object(workspaces, "STATE", state):
                ledger.put(state/"intake/test/result.json",
                           dict(area="llm", scope="ainet-v1", problem="A new routing task",
                                application="SUPPORTED", feedback="useful"))
                ledger.sync()
                project, = ledger.J.iterdir()
                self.assertEqual(ledger.load(project/"item.json")["source"], "intake/test")
                self.assertEqual(workspaces.locations(project.name), {"record": str(project)})
                self.assertFalse(any(f.is_symlink() for f in r.rglob("*")))
                with self.assertRaises(ValueError):
                    workspaces.locations("../outside")

    def test_command_from_unrelated_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp)/"layout.py"
            bad.write_text("raise RuntimeError('untrusted module')")
            proc = subprocess.run([layout.PIPELINE/"control", "audit"], cwd=tmp, capture_output=True,
                                  env=dict(os.environ, PYTHONPATH=tmp))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(list(Path(tmp).iterdir()), [bad])

    def test_approval_is_still_required(self):
        import records
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp)
            self.assertFalse(records.approved(r))
            ledger.put(r/"admission.json", dict(status="SUPPORTED",problem="t",feedback="ok"))
            self.assertTrue(records.approved(r))
