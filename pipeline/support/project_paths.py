"""Stable, private project directories. Only the controller creates the ancestors."""
import os
from pathlib import Path
import re
import stat
import subprocess

import layout
from records import load

# A reserved local group is used only for directory traversal, never for file access.
TRAVERSE_GID = 2399999
RETIRED = "_retired"
LANES = ("gateway", "scale", "llm", "ml", "pure")
SLUG = r"[a-zA-Z0-9\u4e00-\u9fff][a-zA-Z0-9\u4e00-\u9fff_-]{0,47}"
NAME = SLUG + r"--[0-9a-f]{12}"
BRANCH = r"--[0-9]{5,}-[AB]"


def root():
    return layout.RUNTIME / "workspaces"


def ancestors():
    yield root()
    for lane in (*LANES, RETIRED):
        yield root()/lane
        yield root()/lane/"_trials"


def group_directory(path):
    st = path.lstat()
    return (stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and
            st.st_gid == TRAVERSE_GID and stat.S_IMODE(st.st_mode) == 0o710)


def initialize():
    for path in ancestors():
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            pass
        else:
            os.chown(path, -1, TRAVERSE_GID)
            path.chmod(0o710)
        if not group_directory(path):
            raise ValueError(f"unexpected workspace parent {path.name}")


def traversal_only(path):
    # A POSIX ACL mask appears as group mode bits. Check the actual entries.
    if path.is_symlink() or not path.is_dir() or path.stat().st_uid != os.getuid():
        return False
    result = subprocess.run(["getfacl", "-cnp", "--", path], capture_output=True, text=True)
    want = {"user::rwx", "group::---", f"group:{TRAVERSE_GID}:--x", "mask::--x", "other::---"}
    return result.returncode == 0 and set(result.stdout.strip().splitlines()) == want


def label(pid, item):
    explicit = load(layout.STATE/"config/workspace-names.json").get(pid)
    if explicit is not None:
        if not isinstance(explicit, str) or not re.fullmatch(SLUG, explicit):
            raise ValueError("invalid workspace name")
        return explicit
    text = item.get("title") or item.get("problem", "")
    text = re.sub(r"https?://\S+|\d{4}年\d{1,2}月", "", text)
    return "-".join(re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]+", text))[:28].strip("-") or "project"


def destination(project, *, branch=None):
    import model_policy
    pid = project.name
    if not re.fullmatch("[0-9a-f]{64}", pid):
        raise ValueError("invalid project id")
    item = load(project/"item.json")
    if item.get("id", pid) != pid:
        raise ValueError("mismatched item")
    lane = model_policy.lane(project, item) or RETIRED
    if lane not in (*LANES, RETIRED):
        raise ValueError("invalid lane")
    name = label(pid, item) + "--" + pid[:12]
    parent = root()/lane
    if branch is not None:
        suffix = "--" + branch
        if not re.fullmatch(BRANCH, suffix):
            raise ValueError("invalid trial id")
        parent = parent/"_trials"
        name += suffix
    return parent/name


def validate_parent(path):
    parts = path.relative_to(root()).parts
    if (len(parts) not in (2, 3) or parts[0] not in (*LANES, RETIRED)
            or (len(parts) == 3 and parts[1] != "_trials")
            or not re.fullmatch(NAME + (BRANCH if len(parts) == 3 else ""), parts[-1])):
        raise ValueError("invalid workspace path")
    parent = root()
    for component in ("", *parts[:-1]):
        parent = parent/component
        if not group_directory(parent):
            raise ValueError("unsafe workspace ancestor")


def validate_binding(record, home):
    path = Path(home["base"])
    if not path.is_relative_to(root()):
        import workspace_moves
        if workspace_moves.pending(record, home):
            return home
        raise ValueError("unregistered workspace")
    validate_parent(path)
    if record.parent == layout.STATE/'projects':
        suffix = ""
    else:
        case = record.parent.parent
        if (case.parent.parent != layout.STATE/"scheduler/trials" or
                case.parent.name != record.name or record.parent.name not in ("A","B")):
            raise ValueError("unexpected trial record")
        suffix = "--" + case.name + "-" + record.parent.name
    if not path.name.endswith("--"+record.name[:12]+suffix):
        raise ValueError("workspace bound to wrong record")
    return home
