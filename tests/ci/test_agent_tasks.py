"""The task registry's checker (scripts/agent_tasks.py, T0-41): what it refuses, and which tasks it lists."""
import copy
import itertools
import random
import sys
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "scripts" / "agent_tasks.py").read_text(encoding="utf-8")
STATUSES = ("pending", "ready", "in_progress", "review", "done", "blocked")
ACTIVE = ("ready", "in_progress", "review")


def module(old="", new=""):
    """The checker, or a copy of it with one part of its text changed."""
    if old:
        assert SOURCE.count(old) == 1, old
    m = types.ModuleType("agent_tasks_copy")
    m.__file__ = str(ROOT / "scripts" / "agent_tasks.py")
    exec(compile(SOURCE.replace(old, new) if old else SOURCE, "agent_tasks.py", "exec"), m.__dict__)
    return m


def task(name, status="pending", deps=(), files=("a.py",), **changes):
    t = {"id": name, "title": "Something", "owner": "physics", "machine": "pc", "depends_on": list(deps),
         "files": list(files) if isinstance(files, tuple) else files, "done_when": "It works", "status": status}
    return {k: v for k, v in {**t, **changes}.items() if v is not ...}


def say(m, tmp_path, monkeypatch, capsys, text, command="check"):
    path = tmp_path / "tasks.yaml"
    path.write_text(text, encoding="utf-8")
    read = m.__dict__.setdefault("read", m.load)
    monkeypatch.setattr(m, "load", lambda: read(path))
    code = m.main(["agent_tasks.py", command])
    said = capsys.readouterr()
    return code, said.out, said.err


GOOD = [task("T-1", "done"), task("T-2", "in_progress", ["T-1"]), task("T-3", "review", ["T-1"], ["b/"]),
        task("T-4", "pending", ["T-1"]), task("T-5", "pending", ["T-1", "T-2"]), task("T-6", "blocked", ["T-2"], []),
        task("T-7", "ready", [], ["c.py", "d/e.py"], decisions=["#1", 2])]


def one(**changes):
    return [task("T-1", **changes)]


# What is wrong, and all that has to be said about it. Every line is a whole message.
FAULTS = {
    "a misspelt field": (one(depends_on=..., depend_on=[]), ["T-1: unknown field 'depend_on'", "T-1: no field 'depends_on'"]),
    "a field too many": (one(note="x"), ["T-1: unknown field 'note'"]),
    "no status": (one(status=...), ["T-1: no field 'status'", "T-1: bad status None"]),
    "no files": (one(files=...), ["T-1: no field 'files'"]),
    "an empty title": (one(title=" "), ["T-1: title is empty or isn't text"]),
    "a finish line that is a list": (one(done_when=["x"]), ["T-1: done_when is empty or isn't text"]),
    "an empty depends_on": (one(depends_on=None), ["T-1: depends_on isn't a list (write [] for none)"]),
    "a depends_on that is a text": (one(depends_on="T-1"), ["T-1: depends_on isn't a list (write [] for none)"]),
    "files that are a text": (one(files="a.py"), ["T-1: files isn't a list (write [] for none)"]),
    "an entry that is empty": (one(files=["a.py", None]), ["T-1: files has an entry that is empty or isn't text"]),
    "a dependency that is a number": (one(depends_on=[1]), ["T-1: depends_on has an entry that is empty or isn't text"]),
    "no decision named": (one(decisions=[]), ["T-1: decisions is empty"]),
    "an unknown status": (one(status="finished"), ["T-1: bad status 'finished'"]),
    "a status that is a list": (one(status=["done"]), ["T-1: status is empty or isn't text", "T-1: bad status ['done']"]),
    "an unknown owner": (one(owner="nobody"), ["T-1: bad owner 'nobody'"]),
    "no ID": ([task(...)], ["task 1: no field 'id'"]),
    "an ID that is a number": ([task(7)], ["task 1: id is empty or isn't text"]),
    "the same ID twice": ([task("T-1"), task("T-1")], ["duplicate id T-1"]),
    "an unknown dependency": (one(deps=["T-9"]), ["T-1: unknown dependency T-9"]),
    "a dependency twice": ([task("T-1"), task("T-2", deps=["T-1", "T-1"])], ["T-2: dependency T-1 is there twice"]),
    "a task that waits for itself": (one(deps=["T-1"]), ["cycle: T-1 -> T-1"]),
    "a cycle of three": ([task("T-0", deps=["T-1"]), task("T-1", deps=["T-2"]), task("T-2", deps=["T-3"]), task("T-3", deps=["T-1"])],
                         ["cycle: T-1 -> T-2 -> T-3 -> T-1"]),
}


@pytest.mark.parametrize("what", FAULTS)
def test_what_is_wrong_is_said(what, tmp_path, monkeypatch, capsys):
    tasks, messages = FAULTS[what]
    text = yaml.safe_dump({"version": 1, "tasks": tasks}, sort_keys=False)
    code, out, _ = say(module(), tmp_path, monkeypatch, capsys, text)
    assert (code, sorted(out.splitlines())) == (1, sorted(messages))


UNREADABLE = {
    "a repeated field of a task": ("version: 1\ntasks:\n  - {id: T-1, status: done, status: pending}\n", "field 'status' is there twice"),
    "a repeated list of tasks": ("version: 1\ntasks: []\ntasks: []\n", "field 'tasks' is there twice"),
    "a field merged from elsewhere": ("version: 1\ntasks:\n  - &a {id: T-1}\n  - {<<: *a, title: x}\n", "a field's name isn't plain text"),
    "a field whose name is a number": ("version: 1\ntasks:\n  - {1: x}\n", "a field's name isn't plain text"),
    "not YAML": ("tasks: [", "the registry can't be read"),
    "a day that doesn't exist": ("version: 1\ntasks: [{id: T-1, decisions: [2026-13-45]}]\n", "the registry can't be read"),
    "a number that is too long": ("version: 1\ntasks: [{id: T-1, decisions: [" + "7" * 5000 + "]}]\n", "the registry can't be read"),
    "brackets that are too deep": ("tasks: " + "[" * 500, "maximum recursion depth"),
    "nothing": ("", "the registry needs the two fields"),
    "no tasks": ("version: 1\ntasks: []\n", "the registry needs the two fields"),
    "a third field": ("version: 1\nowner: x\ntasks: [{id: T-1}]\n", "the registry needs the two fields"),
    "a task that is a text": ("version: 1\ntasks: [T-1]\n", "the registry needs the two fields"),
}


@pytest.mark.parametrize("command", ["check", "ready"])
@pytest.mark.parametrize("what", UNREADABLE)
def test_what_cannot_be_read_is_refused(what, command, tmp_path, monkeypatch, capsys):
    text, message = UNREADABLE[what]
    code, out, _ = say(module(), tmp_path, monkeypatch, capsys, text, command)
    assert code == 1 and message in out and "ok:" not in out


def test_a_good_registry_passes_and_ready_lists_what_may_be_worked_on(tmp_path, monkeypatch, capsys):
    text = yaml.safe_dump({"version": 1, "tasks": GOOD})
    assert say(module(), tmp_path, monkeypatch, capsys, text) == (0, "ok: 7 tasks\n", "")
    code, out, err = say(module(), tmp_path, monkeypatch, capsys, text, "ready")
    assert (code, err) == (0, "")
    assert [line.split()[:3] for line in out.splitlines()] == [["T-2", "in_progress", "physics"], ["T-4", "pending", "physics"],
                                                              ["T-7", "ready", "physics"]]


def test_ready_names_no_task_when_a_field_is_wrong_and_warns_of_other_faults(tmp_path, monkeypatch, capsys):
    """With depend_on for depends_on, it once listed a task that had to wait."""
    wrong = yaml.safe_dump({"version": 1, "tasks": [task("T-1"), task("T-2", depends_on=..., depend_on=["T-1"])]})
    code, out, _ = say(module(), tmp_path, monkeypatch, capsys, wrong, "ready")
    assert code == 1 and "No list" in out and "physics" not in out
    waits = yaml.safe_dump({"version": 1, "tasks": [task("T-1"), task("T-2", "ready", ["T-1"])]})
    code, out, err = say(module(), tmp_path, monkeypatch, capsys, waits, "ready")
    assert code == 1 and [line.split()[0] for line in out.splitlines()] == ["T-1", "T-2"] and "Faults in the registry: 1" in err


def test_nothing_else_is_a_command(capsys):
    for argv in ([], ["chek"], ["check", "ready"]):
        assert module().main(["agent_tasks.py", *argv]) == 2


def test_a_task_never_runs_ahead_of_what_it_waits_for():
    """Every pair of statuses."""
    m = module()
    for first, second in itertools.product(STATUSES, STATUSES):
        found = m.problems([task("T-1", first, files=["x"]), task("T-2", second, ["T-1"], ["y"])])
        wrong = second in (*ACTIVE, "done") and first not in ("review", "done")
        assert found == ([f"T-2 is {second}, but it depends on T-1, which is {first}"] if wrong else []), (first, second)


PAIRS = [("a.py", "a.py", True), ("a/", "a/b.py", True), ("a", "a/b/c.py", True), ("a/b.py", "a/b.pyx", False), ("a/b/", "a/bc/d", False),
         ("A/B.py", "a/b.py", True), ("./a.py", "a.py", True), ("a\\b.py", "a/b.py", True), ("a//b.py", "a/b.py", True), ("x/a.py", "a.py", False),
         (".", "a.py", True), ("a/../b.py", "b.py", True)]


def test_two_active_tasks_share_a_file_only_if_one_names_the_other():
    """Every pair of statuses, for each pair of names, in both orders."""
    m = module()
    for (a, b, same), first, second in itertools.product([*PAIRS, *((b, a, s) for a, b, s in PAIRS)], STATUSES, STATUSES):
        found = m.problems([task("T-1", first, files=["q", a]), task("T-2", second, files=[b])])
        wrong = same and first in ACTIVE and second in ACTIVE
        assert found == ([f"T-1 and T-2 are both active on {b}, and neither names the other"] if wrong else []), (a, b, first, second)


@pytest.mark.parametrize("text, names", [("after T-1", True), ("(T-1)", True), ("T-1's files", True), ("T-1.", True), ("T-1A", False),
                                         ("T-10", False), ("T-1-2", False), ("AT-1", False), ("X-T-1", False), ("t-1", False)])
def test_a_task_is_named_by_its_whole_id(text, names):
    m = module()
    for field in ("title", "done_when"):
        for order in (1, -1):
            found = m.problems([task("T-1", "review"), task("T-2", "review", **{field: text})][::order])
            assert (found == []) is names, (field, order)


def test_a_dependency_names_the_other_task_too():
    for order in (1, -1):
        assert module().problems([task("T-1", "review"), task("T-2", "review", ["T-1"])][::order]) == []


def judge(tasks):
    """The rules on waiting and on files, written a second time: who is wrong, without the words."""
    status = {t["id"]: t["status"] for t in tasks}
    after = {t["id"]: set(t["depends_on"]) for t in tasks}
    wrong: set[tuple] = {("wait", i, d) for i in after for d in after[i] if status[i] in (*ACTIVE, "done") and status[d] not in ("review", "done")}
    reach = copy.deepcopy(after)
    for _ in tasks:                                     # who waits for whom through others
        reach = {i: r.union(*(reach[d] for d in r)) for i, r in reach.items()}
    wrong |= {("cycle",) for i in reach if i in reach[i]}
    for a, b in itertools.combinations(tasks, 2):
        if status[a["id"]] in ACTIVE and status[b["id"]] in ACTIVE and a["id"] not in after[b["id"]] and b["id"] not in after[a["id"]]:
            parts = [[f.rstrip("/").split("/") for f in t["files"]] for t in (a, b)]
            if any(x[:len(y)] == y or y[:len(x)] == x for x in parts[0] for y in parts[1]):
                wrong.add(("files", a["id"], b["id"]))
    return wrong


def seen(found):
    out: set[tuple] = set()
    for line in found:
        words = line.split()
        if line.startswith("cycle: "):
            out.add(("cycle",))
        elif "are both active on" in line:
            out.add(("files", words[0], words[2]))
        else:
            assert "but it depends on" in line, line
            out.add(("wait", words[0], line.split("depends on ")[1].split(",")[0]))
    return out


def random_disagreements(m, rng, cases):
    names, wrong, good = ["a/", "a/b.py", "a/c/", "a/c/d.py", "e.py", "f/g.py", "f"], [], 0
    for _ in range(cases):
        ids = [f"T-{i}" for i in range(rng.randint(1, 6))]
        usual = rng.random() < .5                       # half of them keep to the order, so that good ones come up often
        tasks = []
        for i, name in enumerate(ids):
            deps = [d for d in (ids[:i] if usual else ids) if rng.random() < .25]
            tasks.append(task(name, rng.choice(STATUSES), deps, rng.sample(names, rng.randint(0, 2))))
        tasks = rng.sample(tasks, len(tasks))
        expected = judge(tasks)
        good += not expected
        if seen(m.problems(tasks)) != expected:
            wrong.append(tasks)
    return wrong, good


def test_random_registries_against_a_second_judge():
    wrong, good = random_disagreements(module(), random.Random(41), 5000)
    assert not wrong, wrong[0]
    assert 1000 < good < 4000


# One rule broken at a time. The check on the right of each has to notice it.
BREAKS = [
    ("if key.value in seen:", "if False:"),
    ('if key.tag != "tag:yaml.org,2002:str":', "if False:"),
    ('set(data) == {"version", "tasks"}', "True"),
    ('and data["tasks"]\n', "\n"),
    ("(yaml.YAMLError, ValueError, RecursionError)", "(yaml.YAMLError, ValueError)"),
    ("(yaml.YAMLError, ValueError, RecursionError)", "(yaml.YAMLError, RecursionError, UnicodeDecodeError)"),
    ("for k in t if k not in FIELDS]", "for k in t if False]"),
    ("if k not in t and k not in OPTIONAL]", "if False]"),
    ("isinstance(t[k], str) and t[k].strip())]", "isinstance(t[k], str))]"),
    ("if not isinstance(v, list):", "if v is not None and not isinstance(v, list):"),
    ("elif not (v or may_be_empty):", "elif False:"),
    ('isinstance(x, str) and x.strip() for x in v)', "True for x in v)"),
    ('if t.get("status") not in tuple(STATUSES):', "if False:"),
    ('if t.get("owner") not in tuple(OWNERS):', "if False:"),
    ("if ids.count(i) > 1})]", "if False})]"),
    ("if d not in by_id]", "if False]"),
    ("if deps.count(d) > 1]", "if False]"),
    ('if t.get("status") in ("done", *ACTIVE):', 'if t.get("status") in ACTIVE:'),
    ('if t.get("status") in ("done", *ACTIVE):', 'if t.get("status") in ("done", "review", "in_progress"):'),
    ('ENOUGH = {"review", "done"}', 'ENOUGH = {"done"}'),
    ('ENOUGH = {"review", "done"}', 'ENOUGH = {"in_progress", "review", "done"}'),
    ("if state.get(n) == 1:", "if False:"),
    ("out += cycles(", "cycles("),
    ('ACTIVE = {"ready", "in_progress", "review"}', 'ACTIVE = {"in_progress", "review"}'),
    ('ACTIVE = {"ready", "in_progress", "review"}', 'ACTIVE = {"ready", "in_progress"}'),
    (".casefold()", ""),
    ('.replace("\\\\", "/")', ""),
    ("posixpath.normpath(name.strip()", "(name.strip()"),
    ('or "." in (a, b)', ""),
    ('or a.startswith(b + "/")', ""),
    ('or b.startswith(a + "/")', ""),
    ('a.startswith(b + "/")', "a.startswith(b)"),
    ("if shared and not (_mentions(a, b[\"id\"]) or ", "if shared and not ("),
    (' or _mentions(b, a["id"]))', ")"),
    (r"(?<![\w-])", ""),
    (r"(?![\w-])", ""),
    ('str(t.get("title")), ', ""),
    ('str(t.get("done_when")), ', ""),
    (', *_names(t, "depends_on")])', "])"),
    ('t["status"] in ("ready", "in_progress") or ', ""),
    ('("ready", "in_progress") or', '("ready", "in_progress", "review") or'),
    ('and set(t["depends_on"]) <= done]', "]"),
    ('elif any(field_problems(t, "") for t in tasks):', "elif False:"),
    ("return 1 if found else 0", "return 0"),
    ("        print(e)\n        return 1", "        print(e)\n        return 0"),
]


def notices(m, tmp_path, monkeypatch, capsys):
    """Every check above on this copy: True as soon as one of them fails."""
    def fails(check, *args):
        try:
            check(*args)
        except Exception:
            return True
        return False

    monkeypatch.setitem(globals(), "module", lambda: m)

    def fresh(check, *args):
        return fails(check, *args, tmp_path, monkeypatch, capsys)

    return (any(fresh(test_what_is_wrong_is_said, w) for w in FAULTS)
            or any(fresh(test_what_cannot_be_read_is_refused, w, c) for w in UNREADABLE for c in ("check", "ready"))
            or fresh(test_a_good_registry_passes_and_ready_lists_what_may_be_worked_on)
            or fresh(test_ready_names_no_task_when_a_field_is_wrong_and_warns_of_other_faults)
            or fails(test_a_task_never_runs_ahead_of_what_it_waits_for)
            or fails(test_two_active_tasks_share_a_file_only_if_one_names_the_other)
            or fails(test_a_dependency_names_the_other_task_too)
            or any(fails(test_a_task_is_named_by_its_whole_id, *case) for case in NAMED))


NAMED = next(mark.args[1] for mark in test_a_task_is_named_by_its_whole_id.pytestmark if mark.name == "parametrize")


def test_the_unbroken_checker_passes_every_check(tmp_path, monkeypatch, capsys):
    assert not notices(module(), tmp_path, monkeypatch, capsys)


@pytest.mark.parametrize("old, new", BREAKS)
def test_each_rule_is_needed(old, new, tmp_path, monkeypatch, capsys):
    assert notices(module(old, new), tmp_path, monkeypatch, capsys), "nothing noticed this break"


def test_the_registry_itself_passes():
    m = module()
    assert m.problems(m.load()) == []


def test_the_script_runs_by_itself():
    import subprocess
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "agent_tasks.py"), "check"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.startswith("ok: "), done.stdout + done.stderr
