"""Finish a controller-planned move only after the affected round releases its lease."""
import fcntl
import os
from pathlib import Path
import re

import layout
import project_paths
import sandbox_pool
from records import load, put
from resource_gate import locked

# Only controller-owned records are accepted. Never take destinations from experiment data.
def journal():
    return layout.STATE/"scheduler/workspace-moves.json"


def pending(record, home):
    if not journal().exists():
        return False
    spec = load(journal()).get(str(record.relative_to(layout.STATE)))
    return bool(spec and spec["source"] == home and Path(home["base"]).parent == sandbox_pool.pool())


def target(record):
    project = layout.STATE/"projects"/record.name
    if record == project:
        return project_paths.destination(project)
    arm = record.parent
    case = arm.parent
    if (case.parent != layout.STATE/"scheduler/trials"/project.name or
            arm.name not in ("A", "B") or not re.fullmatch("[0-9]{5,}",case.name)):
        raise ValueError("unknown branch")
    return project_paths.destination(project,branch=case.name+"-"+arm.name)


def commit(record, spec):
    import ledger
    old = spec["source"]
    src = Path(old["base"])
    if src.parent != sandbox_pool.pool() or not re.fullmatch("explore-[a-z0-9_]+",src.name):
        raise ValueError("invalid source")
    dest = target(record)
    new = dict(old,base=str(dest))
    project_paths.validate_binding(record, new)
    if load(record/"workspace.json") not in (old, new):
        raise ValueError("binding changed")
    resources = layout.STATE/"scheduler/resources"
    with locked(resources):
        original = os.path.lexists(src)
        if original and os.path.lexists(dest):
            raise FileExistsError(dest)
        ledger.checkhome(old if original else new)
        st = (src if original else dest).lstat()
        if [st.st_dev, st.st_ino] != spec["inode"]:
            raise ValueError("workspace changed")
        usage = load(resources/"usage.json")
        copies = load(resources/"copies.json")
        if src.name in usage and dest.name in usage:
            raise ValueError("duplicate disk history")
        if original:
            src.rename(dest)
        if src.name in usage:
            usage[dest.name] = usage.pop(src.name)
            put(resources/"usage.json",usage)
        for ticket in copies.get("entries",[]):
            if ticket["key"] == src.name:
                ticket["key"] = dest.name
        if copies:
            put(resources/"copies.json", copies)
        put(record/"workspace.json",new)


def reconcile():
    file = journal()
    if not file.exists():
        return
    jobs = load(file)
    if not jobs:
        raise ValueError("empty or damaged workspace journal")
    for key, spec in list(jobs.items()):
        record = layout.STATE/key
        if target_record_invalid(record) or not re.fullmatch("[0-9]{5,}",spec["round"]):
            raise ValueError("invalid move journal")
        last = record/spec["round"]
        if not (last/"sealed").exists():
            continue
        with (last/"lock").open("a") as fd:
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            if max(record.glob("[0-9]*/admission.json")).parent != last:
                raise RuntimeError("unexpected new round during relocation")
            commit(record,spec)
            del jobs[key]
            if jobs:
                put(file,jobs)
            else:
                file.unlink()


def target_record_invalid(record):
    if not record.is_relative_to(layout.STATE) or ".." in record.parts:
        return True
    if record.parent != layout.STATE/"projects" and not record.is_relative_to(layout.STATE/"scheduler/trials"):
        return True
    return not re.fullmatch("[0-9a-f]{64}",record.name) or record.is_symlink()
