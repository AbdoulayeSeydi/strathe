"""Check the agent task registry and list the tasks that may be worked on.

    python scripts/agent_tasks.py check    # exit 1 and one line for each fault
    python scripts/agent_tasks.py ready    # what is ready or in progress, and what is pending with everything done that it waits for

check refuses:
  fields     an unknown, repeated, missing or empty field; depends_on and files that aren't lists of names ([] for none); an unknown status or owner;
             an ID that two tasks have
  waits      a dependency that doesn't exist or is named twice, a cycle, and a task that is ready, in progress, in review or done while
             one that it depends on isn't at least in review (branches are stacked, and some tasks wait only for the owner)
  files      a file or folder of two tasks that are both ready, in progress or in review, unless one of them names the other's ID in
             its title, depends_on or done_when: then somebody has thought about the order
"""
import itertools
import posixpath
import re
import sys
from pathlib import Path

import yaml

STATUSES = {"pending", "ready", "in_progress", "review", "done", "blocked"}
ACTIVE = {"ready", "in_progress", "review"}
ENOUGH = {"review", "done"}             # of a dependency, for a task that has started
OWNERS = {"admin", "orchestrator", "platform", "data", "physics", "statistician"}
TEXTS = ("id", "title", "owner", "machine", "done_when", "status")
LISTS = {"depends_on": True, "files": True, "decisions": False}        # may it be empty?
FIELDS = {*TEXTS, *LISTS}
OPTIONAL = {"decisions"}
REGISTRY = Path(__file__).resolve().parent.parent / "AGENT_TASKS.yaml"


class Fault(Exception):
    """The registry can't be read."""


class Loader(yaml.SafeLoader):
    """Plain YAML, except that a repeated field is an error."""


def _mapping(loader, node, deep=False):
    seen = set()
    for key, _ in node.value:
        if key.tag != "tag:yaml.org,2002:str":
            raise yaml.constructor.ConstructorError(None, None, "a field's name isn't plain text", key.start_mark)
        if key.value in seen:
            raise yaml.constructor.ConstructorError(None, None, f"field {key.value!r} is there twice", key.start_mark)
        seen.add(key.value)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


Loader.add_constructor("tag:yaml.org,2002:map", _mapping)


def load(path=REGISTRY):
    try:
        data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader)       # noqa: S506 - a SafeLoader
    except (yaml.YAMLError, ValueError, RecursionError) as e:        # bad UTF-8, a day 45, a number too long, brackets too deep
        raise Fault(f"the registry can't be read: {e}") from None
    if not (isinstance(data, dict) and set(data) == {"version", "tasks"} and isinstance(data["tasks"], list) and data["tasks"]
            and all(isinstance(t, dict) for t in data["tasks"])):
        raise Fault("the registry needs the two fields version and tasks, and tasks is a list of tasks")
    return data["tasks"]


def _names(t, field):
    """The texts in a list; what is wrong with the list itself is field_problems()'s to say."""
    value = t.get(field)
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def field_problems(t, name):
    out = [f"{name}: unknown field {k!r}" for k in t if k not in FIELDS]
    out += [f"{name}: no field {k!r}" for k in (*TEXTS, *LISTS) if k not in t and k not in OPTIONAL]
    out += [f"{name}: {k} is empty or isn't text" for k in TEXTS if k in t and not (isinstance(t[k], str) and t[k].strip())]
    for k, may_be_empty in LISTS.items():
        v = t.get(k, ["-"])
        if not isinstance(v, list):
            out.append(f"{name}: {k} isn't a list" + (" (write [] for none)" if may_be_empty else ""))
        elif not (v or may_be_empty):
            out.append(f"{name}: {k} is empty")
        elif not all(str(x).strip() if k == "decisions" else isinstance(x, str) and x.strip() for x in v):
            out.append(f"{name}: {k} has an entry that is empty or isn't text")
    if t.get("status") not in tuple(STATUSES):
        out.append(f"{name}: bad status {t.get('status')!r}")
    if t.get("owner") not in tuple(OWNERS):
        out.append(f"{name}: bad owner {t.get('owner')!r}")
    return out


def cycles(deps):
    out, state = [], {}

    def visit(n, path):
        if state.get(n) == 1:
            out.append("cycle: " + " -> ".join([*path[path.index(n):], n]))
        elif n not in state:
            state[n] = 1
            for d in deps[n]:
                visit(d, [*path, n])
            state[n] = 2

    for n in deps:
        visit(n, [])
    return out


def _path(name):
    """Windows and the Mac don't tell capitals from small letters in a file's name."""
    return posixpath.normpath(name.strip().replace("\\", "/")).casefold()


def _overlap(a, b):
    """One is the other, or a folder around it."""
    return a == b or "." in (a, b) or a.startswith(b + "/") or b.startswith(a + "/")


def _mentions(t, other):
    """Its ID as a whole: T0-11 isn't named by T0-11H or A-T0-11."""
    text = " ".join([str(t.get("title")), str(t.get("done_when")), *_names(t, "depends_on")])
    return re.search(rf"(?<![\w-]){re.escape(other)}(?![\w-])", text) is not None


def file_problems(active):
    out = []
    for a, b in itertools.combinations(active, 2):
        shared = sorted({f for f in _names(b, "files") for g in _names(a, "files") if _overlap(_path(f), _path(g))})
        if shared and not (_mentions(a, b["id"]) or _mentions(b, a["id"])):
            out.append(f"{a['id']} and {b['id']} are both active on {', '.join(shared)}, and neither names the other")
    return out


def problems(tasks):
    out = []
    for i, t in enumerate(tasks, 1):
        out += field_problems(t, t["id"] if isinstance(t.get("id"), str) else f"task {i}")
    named = [t for t in tasks if isinstance(t.get("id"), str)]
    ids = [t["id"] for t in named]
    by_id = {t["id"]: t for t in named}
    out += [f"duplicate id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for t in named:
        deps = _names(t, "depends_on")
        out += [f"{t['id']}: unknown dependency {d}" for d in dict.fromkeys(deps) if d not in by_id]
        out += [f"{t['id']}: dependency {d} is there twice" for d in dict.fromkeys(deps) if deps.count(d) > 1]
        if t.get("status") in ("done", *ACTIVE):
            out += [f"{t['id']} is {t['status']}, but it depends on {d}, which is {by_id[d].get('status')}"
                    for d in dict.fromkeys(deps) if d in by_id and by_id[d].get("status") not in tuple(ENOUGH)]
    out += cycles({i: [d for d in _names(t, "depends_on") if d in by_id] for i, t in by_id.items()})
    return out + file_problems([t for t in by_id.values() if t.get("status") in tuple(ACTIVE)])


def ready(tasks):
    """What CLAUDE.md lets an agent work on, and the pending tasks that the orchestrator may mark ready."""
    done = {t["id"] for t in tasks if t["status"] == "done"}
    return [t for t in tasks if t["status"] in ("ready", "in_progress") or t["status"] == "pending" and set(t["depends_on"]) <= done]


def main(argv):
    if argv[1:] not in (["check"], ["ready"]):
        print(__doc__)
        return 2
    try:
        tasks = load()
    except Fault as e:
        print(e)
        return 1
    found = problems(tasks)
    if argv[1] == "check":
        print("\n".join(found) if found else f"ok: {len(tasks)} tasks")
    elif any(field_problems(t, "") for t in tasks):
        print("\n".join(found) + "\nNo list: with a wrong field it could name a task that has to wait.")
    else:
        for t in ready(tasks):
            print(f"{t['id']:8s} {t['status']:11s} {t['owner']:12s} {t['title']}")
        if found:
            print(f"Faults in the registry: {len(found)}; see check.", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
