"""A single UID reservation pool for persistent projects and temporary jobs."""
import os
from pathlib import Path
import pwd
import tempfile

import layout
import project_paths
from records import load

PROJECT_UIDS = range(2400000, 2410000)


def pool():
    return Path(load(layout.INPUTS/"homes.json")["test"][1]).parent


def box_args(base):
    if Path(base).is_relative_to(project_paths.root()):
        project_paths.validate_parent(Path(base))
        return [str(pool()), str(project_paths.TRAVERSE_GID)]
    return []


def allocate(target=None):
    folder = pool()
    if target is not None:
        project_paths.validate_parent(target)
    for uid in PROJECT_UIDS:
        ticket = folder/(".explore-"+str(uid))
        if ticket.exists():
            continue
        try:
            pwd.getpwuid(uid)
            continue
        except KeyError:
            pass
        try:
            ticket.touch(exist_ok=False)
        except FileExistsError:
            continue
        path = None
        try:
            if target is None:
                path = Path(tempfile.mkdtemp(prefix="explore-", dir=folder))
            else:
                target.mkdir(mode=0o700)
                path = target
            os.chown(path, uid, uid)
            return uid, str(path)
        except BaseException:
            if path is not None:
                path.rmdir()
            ticket.unlink()
            raise
    raise RuntimeError("no project uid")
