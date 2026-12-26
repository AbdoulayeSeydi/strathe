"""Check the agent task registry and list what can start.

    python scripts/agent_tasks.py check    # unknown deps, duplicate IDs, cycles, bad status/owner
    python scripts/agent_tasks.py ready    # pending tasks whose dependencies are all done
"""
import sys
from pathlib import Path

import yaml

STATUSES = {"pending", "ready", "in_progress", "review", "done", "blocked"}
OWNERS = {"admin", "orchestrator", "platform", "data", "physics", "statistician"}
REGISTRY = Path(__file__).resolve().parent.parent / "AGENT_TASKS.yaml"


def load(path=REGISTRY):
    return yaml.safe_load(Path(path).read_text())["tasks"]


def problems(tasks):
    out, ids = [], [t["id"] for t in tasks]
    known = set(ids)
    out += [f"duplicate id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for t in tasks:
        if t.get("status") not in STATUSES:
            out.append(f"{t['id']}: bad status {t.get('status')!r}")
        if t.get("owner") not in OWNERS:
            out.append(f"{t['id']}: bad owner {t.get('owner')!r}")
        out += [f"{t['id']}: unknown dependency {d}" for d in t.get("depends_on", []) if d not in known]
    deps = {t["id"]: [d for d in t.get("depends_on", []) if d in known] for t in tasks}
    state = {}

    def visit(n, path):
        if state.get(n) == 1:
            out.append("cycle: " + " -> ".join(path + [n]))
            return
        if state.get(n) == 2:
            return
        state[n] = 1
        for d in deps[n]:
            visit(d, path + [n])
        state[n] = 2

    for n in deps:
        visit(n, [])
    return out


def ready(tasks):
    done = {t["id"] for t in tasks if t["status"] == "done"}
    return [t for t in tasks if t["status"] == "pending" and set(t.get("depends_on", [])) <= done]


def main(argv):
    tasks = load()
    if argv[1:] == ["check"]:
        found = problems(tasks)
        print("\n".join(found) if found else f"ok: {len(tasks)} tasks")
        return 1 if found else 0
    if argv[1:] == ["ready"]:
        for t in ready(tasks):
            print(f"{t['id']:8s} {t['owner']:12s} {t['title']}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
