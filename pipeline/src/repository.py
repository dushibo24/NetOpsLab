"""Validate maintained files and optional local bindings, without executing studies."""
import argparse
import ast
import os
from pathlib import Path
import subprocess
import sys

from layout import REPO

SOURCE_DIRS = ("pipeline", "studies", "tools")
REQUIRED = ("pipeline/control", "pipeline/src/layout.py", "pipeline/config/models.json",
            "pipeline/tests/run.py", "pipeline/ui/architecture.template.svg",
            "pipeline/ui/dashboard.template.html", "AGENTS.md", "README.md", ".gitignore")
DEPLOYMENT = (
    "state/DEPLOYED", "state/config/priorities.json", "state/config/ascend.json",
    "state/config/lead_projects.json", "inputs/homes.json", "sessions/notification_id",
    "clients/llm/provider.py", "clients/llm/smoke.py", "clients/pilot.py",
    "clients/bench/client.py", "clients/bench/server.py",
)


def audit(root=REPO, deployment=False):
    root = Path(root)
    problems = []
    for key in REQUIRED:
        if not (root/key).is_file():
            problems.append(f"missing {key}")
    for path in root.iterdir():
        if path.suffix in (".py", ".sh", ".sock", ".jsonl", ".log"):
            problems.append(f"loose file {path.name}")
    for key in SOURCE_DIRS:
        folder = root/key
        if folder.is_symlink() or not folder.is_dir():
            problems.append(f"expected source directory {key}")
            continue
        for path in folder.rglob("*"):
            rel = path.relative_to(root)
            if path.is_symlink():
                problems.append(f"source link {rel}")
            elif path.is_file():
                if path.suffix in (".log", ".jsonl", ".sock", ".pt", ".npz", ".ckpt", ".pcap", ".env"):
                    problems.append(f"local artifact {rel}")
                elif path.suffix == ".py":
                    try:
                        ast.parse(path.read_bytes(), filename=str(rel))
                    except SyntaxError as exc:
                        problems.append(f"syntax {rel}:{exc.lineno}")
                elif path.suffix == ".sh" or path.name == "control":
                    if subprocess.run(["bash", "-n", path], capture_output=True).returncode:
                        problems.append(f"shell syntax {rel}")
    if (root/".gitignore").exists():
        ignored = (root/".gitignore").read_text().splitlines()
        for key in ("/var/", "/.secrets/"):
            if key not in ignored:
                problems.append(f"unprotected local directory {key}")
    if deployment:
        import project_paths
        for folder in (root, root/"var"):
            if not project_paths.traversal_only(folder):
                problems.append(f"unexpected traversal ACL for {folder.name}")
        for folder in project_paths.ancestors():
            if not folder.exists() or not project_paths.group_directory(folder):
                problems.append(f"invalid workspace parent {folder.name}")
        for key in (".secrets", "var/state", "var/state/projects",
                    "var/state/scheduler", "var/inputs", "var/clients"):
            d = root/key
            if d.is_symlink() or not d.is_dir() or d.stat().st_mode & 0o077:
                problems.append(f"expected private directory {key}")
        for key in DEPLOYMENT:
            path = root/"var"/key
            if path.is_symlink() or not path.is_file():
                problems.append(f"missing local binding {key}")
        for key in ("var/lab", "var/legacy", ".secrets/research", "var/experiments"):
            if os.path.lexists(root/key):
                problems.append(f"obsolete location {key}")
        for key in ("var", "var/state", "var/state/scheduler", ".secrets"):
            folder = root/key
            if not folder.is_dir() or folder.is_symlink():
                continue
            for path in folder.iterdir():
                if path.is_symlink() or path.suffix in (".py", ".sh"):
                    problems.append(f"unexpected entry in {key}: {path.name}")
    return problems


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--deployment", action="store_true")
    errors = audit(deployment=parser.parse_args().deployment)
    for error in errors:
        print(error, file=sys.stderr)
    if not errors:
        print("Repository checks passed")
    sys.exit(bool(errors))
