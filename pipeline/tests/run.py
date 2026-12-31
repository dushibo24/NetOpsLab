"""Isolate every mutable binding before importing any scheduler module."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import layout


def fixture(tmp):
    layout.RUNTIME = tmp
    layout.STATE = tmp / "state"
    layout.INPUTS = tmp / "inputs"
    layout.PRIVATE = tmp / "devices"
    layout.DASHBOARD = tmp / "dashboard"
    for folder in (layout.INPUTS, layout.STATE / "scheduler", layout.PRIVATE,
                   layout.DASHBOARD, tmp / "pool", layout.STATE / "config"):
        folder.mkdir(parents=True)
    # Sandboxed subprocesses traverse only the pool. Other directories stay private.
    tmp.chmod(0o711)
    (tmp/"pool").chmod(0o711)
    areas = ("test", "llm", "ml", "systems", "p4")
    homes = {name: [2200000+i, str(tmp/"pool"/name)] for i, name in enumerate(areas)}
    (layout.INPUTS/"homes.json").write_text(json.dumps(homes))
    # Real sandbox tests use separate accounts and never consume a production UID.
    import sandbox_pool as core
    import project_paths
    project_paths.initialize()
    start = 3000000 + os.getpid()*32
    core.PROJECT_UIDS = range(start, start+32)
    import priorities as p
    lanes = [p.G,p.W,p.G,p.W] + [p.AI]*7
    cfg = {f"{i+4000:064x}": dict(track=k, order=int(i>=2)) for i,k in enumerate(lanes)}
    for key, data in (("priorities", cfg), ("ascend", {"enabled": True, "image":"sha256:"+"0"*64}), ("lead_projects", {})):
        (layout.STATE/"config"/f"{key}.json").write_text(json.dumps(data))
    import architecture
    (layout.STATE/"architecture.svg").write_text(
        architecture.render(json.loads((layout.CONFIG/"hybrid_policy.json").read_text())))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        fixture(Path(folder))
        suite = unittest.defaultTestLoader.discover(str(Path(__file__).parent), pattern="*_test.py")
        sys.exit(not unittest.TextTestRunner().run(suite).wasSuccessful())
