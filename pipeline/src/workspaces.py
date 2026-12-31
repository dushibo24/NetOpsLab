"""Resolve actual project and sandbox paths without following an index of symlinks."""
import argparse
import json
import re
from pathlib import Path

import model_policy as policy
import project_paths
from layout import STATE
from ledger import checkhome, load, read, save


def locations(pid):
    if not re.fullmatch(r"[0-9a-f]{64}", pid):
        raise ValueError("invalid project id")
    record = STATE / "projects" / pid
    if record.is_symlink() or not (record / "item.json").is_file():
        raise ValueError("missing project record")
    paths = {"record": str(record)}
    for name in ("orders", "trials", "subtasks", "native"):
        path = STATE / "scheduler" / name / pid
        if path.is_dir():
            paths[name] = str(path)
    spec = record / "workspace.json"
    if spec.exists():
        paths["work"] = str(Path(project_paths.validate_binding(record, checkhome(load(spec)))["base"]))
    return paths


def validate(snapshot):
    # Only publish controller-generated labels and IDs, never render an untrusted problem.
    waiting = []
    rows = {lane: [] for lane in policy.LANES}
    for pid in snapshot.get("projects_by_id", {}):
        path = locations(pid).get("work")
        if path:
            base = Path(path)
            if base.parent.name in rows:
                rows[base.parent.name].append((base.name, pid))
            elif not base.is_relative_to(project_paths.root()):
                waiting.append(pid[:12])
    page = ["# 实验工作区", "", "由控制器更新。点击课题打开工作区，点击编号查看实验记录。", ""]
    for lane, entries in rows.items():
        page += [f"## {lane}（{len(entries)}）", ""]
        for name, pid in sorted(entries):
            page.append(f"- [{name.rsplit('--', 1)[0]}]({lane}/{name}/) · [{pid[:12]}](../state/projects/{pid}/)")
        page += [f"[配对实验]({lane}/_trials/)", ""]
    if waiting:
        page.append("等待现有轮次结束后迁移的项目 " + "、".join(sorted(waiting)))
    dest = project_paths.root()/"INDEX.md"
    data = "\n".join(page)
    if read(dest) != data:
        save(dest, data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("prefix", nargs="?", default="")
    parser.add_argument("--lane", choices=policy.LANES)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--path", choices=("record", "work", "orders", "trials", "subtasks", "native"))
    args = parser.parse_args()
    snapshot = load(STATE/"scheduler/workflow.json")
    leads = {v["project"]: v["title"] for v in snapshot.get("leads", {}).values()}
    rows = []
    for pid, row in snapshot.get("projects_by_id", {}).items():
        if not pid.startswith(args.prefix) or not re.fullmatch("[0-9a-f]{64}", pid):
            continue
        if not args.prefix and not args.all and pid not in leads:
            continue
        folder = STATE/"projects"/pid
        item = load(folder/"item.json")
        lane = policy.lane(folder, item)
        if not lane or args.lane and lane != args.lane:
            continue
        paths = locations(pid)
        rows.append(dict(id=pid[:10], lane=lane, name=leads.get(pid, item["problem"][:60]),
                         state=row["action"], round=int(row["after"]), folder=paths["record"],
                         workspace="work" in paths, paths=paths))
    if args.path:
        if len(rows) != 1 or args.path not in rows[0]["paths"]:
            parser.error("select one project with the requested path")
        print(rows[0]["paths"][args.path])
    else:
        print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
