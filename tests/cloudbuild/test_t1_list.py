"""T0-36: T1 names the tests that disappear.

Domain: t1.py and its plugin, with pytest really running on small made-up folders, in one process and with pytest-xdist; and the
list of this repository, t1_list.json, by its form and its files. That the list has the right numbers shows T1 itself in the image.
Not covered: a hook in a conftest.py that also changes what the plugin sees. Such files are reviewed (scripts/merge.sh).
"""
import importlib.util
import json
import shutil
import sys
from importlib.util import find_spec

import pytest
import t1
from test_cloudbuild import NOTHING, ROOT, small_t1

HEAD = "import pytest\n"
BODY = HEAD + """def test_a():
    pass
@pytest.mark.parametrize("n", [1, 2, 3])
def test_c(n):
    pass
def test_s():
    pytest.skip("no dataset")
@pytest.mark.xfail(reason="known")
def test_x():
    assert 0
"""
Y = "def test_y():\n    pass\n"
LISTED = {"files": {"test_x.py": 6, "test_y.py": 1}, "skipped": {"test_x.py::test_s": "no dataset"}, "xfailed": {"test_x.py::test_x": "known"},
          "deselected": []}
NEW_Y = "test_y.py::test_y"


def skip(name, reason):
    return f"skipped, not on the list: {name} ({reason})"


def mark(name, reason):
    return f"marked xfail, not on the list: {name} ({reason})"


def fewer(file, now, old):
    return f"fewer tests in {file}: {now}, on the list {old}"


GONE_A = "deselected, not on the list: test_x.py::test_a"
# what changed: (test_x.py, the other files, what T1 says)
GONE: dict = {
    "a new skip": (BODY, {"test_y.py": HEAD + "def test_y():\n    pytest.skip('later')\n"}, [skip(NEW_Y, "later")]),
    "a skip mark": (BODY, {"test_y.py": HEAD + "@pytest.mark.skipif(True, reason='later')\n" + Y}, [skip(NEW_Y, "later")]),
    "a skip in a fixture": (BODY, {"test_y.py": HEAD + "@pytest.fixture\ndef f():\n    pytest.skip('later')\ndef test_y(f):\n    pass\n"}, [skip(NEW_Y, "later")]),
    "a skip when it ends": (BODY, {"test_y.py": HEAD + "@pytest.fixture\ndef f():\n    yield\n    pytest.skip('later')\ndef test_y(f):\n    pass\n"},
                            [skip(NEW_Y, "later")]),
    "a skip in a part of a test": (BODY, {"test_y.py": HEAD + "def test_y(subtests):\n    with subtests.test():\n        pytest.skip('later')\n"},
                                   [skip(NEW_Y, "later")]),
    "a library that is missing": (BODY, {"test_y.py": HEAD + "def test_y():\n    pytest.importorskip('no_such_package')\n"},
                                  [skip(NEW_Y, "could not import 'no_such_package': No module named 'no_such_package'")]),
    "a file that skips itself": (BODY, {"test_y.py": HEAD + "pytest.skip('later', allow_module_level=True)\n" + Y},
                                 [skip("test_y.py", "later"), fewer("test_y.py", 0, 1)]),
    "a new file that skips itself": (BODY, {"test_y.py": Y, "test_z.py": HEAD + "pytest.skip('later', allow_module_level=True)\n" + Y}, [skip("test_z.py", "later")]),
    "a listed skip for another reason": (BODY.replace("no dataset", "too slow"), {"test_y.py": Y}, [skip("test_x.py::test_s", "too slow")]),
    "a listed test is skipped instead": (BODY.replace("assert 0", "pytest.skip('known')"), {"test_y.py": Y}, [skip("test_x.py::test_x", "known")]),
    "a new xfail": (BODY, {"test_y.py": HEAD + "@pytest.mark.xfail(reason='bug')\ndef test_y():\n    assert 0\n"}, [mark(NEW_Y, "bug")]),
    "a new xfail that passes": (BODY, {"test_y.py": HEAD + "@pytest.mark.xfail(reason='bug')\n" + Y}, [mark(NEW_Y, "bug")]),
    "an xfail that never runs": (BODY, {"test_y.py": HEAD + "@pytest.mark.xfail(run=False, reason='bug')\n" + Y}, [mark(NEW_Y, "[NOTRUN] bug")]),
    "an xfail inside the test": (BODY, {"test_y.py": HEAD + "def test_y():\n    pytest.xfail('bug')\n"}, [mark(NEW_Y, "bug")]),
    "an xfail from a hook": (BODY, {"test_y.py": Y, "conftest.py": HEAD + "def pytest_collection_modifyitems(items):\n    items[-1].add_marker(pytest.mark.xfail(reason='bug'))\n"},
                             [mark(NEW_Y, "bug")]),
    "a listed xfail for another reason": (BODY.replace("known", "bug"), {"test_y.py": Y}, [mark("test_x.py::test_x", "bug")]),
    "several at once": (BODY.replace("def test_a", "@pytest.mark.slow\ndef test_a"),
                        {"test_y.py": HEAD + "pytest.skip('later', allow_module_level=True)\n" + Y,
                         "test_z.py": HEAD + "@pytest.mark.xfail(reason='bug')\ndef test_1():\n    pass\n@pytest.mark.xfail(reason='bug')\ndef test_2():\n    assert 0\n"
                                             "def test_3():\n    pytest.skip('not now')\n"},
                        [skip("test_y.py", "later"), skip("test_z.py::test_3", "not now"), mark("test_z.py::test_1", "bug"), mark("test_z.py::test_2", "bug"),
                         GONE_A, fewer("test_x.py", 5, 6), fewer("test_y.py", 0, 1)]),
    "a slow test": (BODY.replace("def test_a", "@pytest.mark.slow\ndef test_a"), {"test_y.py": Y}, [GONE_A, fewer("test_x.py", 5, 6)]),
    "a new slow test": (BODY + "@pytest.mark.slow\ndef test_new():\n    pass\n", {"test_y.py": Y}, ["deselected, not on the list: test_x.py::test_new"]),
    "deselected by a setting": (BODY, {"test_y.py": Y, "pytest.ini": "[pytest]\naddopts = --deselect test_x.py::test_a\n"}, [GONE_A, fewer("test_x.py", 5, 6)]),
    "chosen by a setting": (BODY, {"test_y.py": Y, "pytest.ini": "[pytest]\naddopts = -k 'not test_a'\n"}, [GONE_A, fewer("test_x.py", 5, 6)]),
    "taken out by a hook": (BODY, {"test_y.py": Y, "conftest.py": "def pytest_collection_modifyitems(items):\n    del items[0]\n"}, [fewer("test_x.py", 5, 6)]),
    "a value less": (BODY.replace("[1, 2, 3]", "[1, 2]"), {"test_y.py": Y}, [fewer("test_x.py", 5, 6)]),
    "a new name": (BODY.replace("test_a", "check_a"), {"test_y.py": Y}, [fewer("test_x.py", 5, 6)]),
    "a package that is missing": (BODY, {"test_y.py": HEAD + "pytest.importorskip('no_such_package')\n" + Y},
                                  [skip("test_y.py", "could not import 'no_such_package': No module named 'no_such_package'"), fewer("test_y.py", 0, 1)]),
    "it stops early": (BODY, {"test_y.py": Y, "test_z.py": HEAD + "def test_1():\n    pytest.exit('enough', returncode=0)\ndef test_2():\n    pass\n"},
                       ["collected, but it didn't run: test_z.py::test_1", "collected, but it didn't run: test_z.py::test_2",
                        "no test was collected in test_z.py"]),
    "a file that is gone": (BODY, {}, [fewer("test_y.py", 0, 1)]),
    "a file with a new name": (BODY, {"y.py": Y}, [fewer("test_y.py", 0, 1)]),
    "a file left out": (BODY, {"test_y.py": Y, "conftest.py": "collect_ignore = ['test_y.py']\n"}, ["no test was collected in test_y.py", fewer("test_y.py", 0, 1)]),
    "a new file left out": (BODY, {"test_y.py": Y, "test_z.py": Y, "pytest.ini": "[pytest]\naddopts = --ignore=test_z.py\n"}, ["no test was collected in test_z.py"]),
    "a new file of the other form, left out": (BODY, {"test_y.py": Y, "z_test.py": Y, "conftest.py": "collect_ignore = ['z_test.py']\n"},
                                               ["no test was collected in z_test.py"]),
    "other names for files": (BODY, {"test_y.py": Y, "test_z.py": Y, "pytest.ini": "[pytest]\npython_files = test_[xy].py\n"}, ["no test was collected in test_z.py"]),
    "a new file without tests": (BODY, {"test_y.py": Y, "test_z.py": "def tset_z():\n    pass\n"}, ["no test was collected in test_z.py"]),
}
FINE: dict = {
    "nothing changed": (BODY, {"test_y.py": Y}),
    "more tests": (BODY.replace("[1, 2, 3]", "[1, 2, 3, 4]") + "def test_new():\n    pass\n", {"test_y.py": Y, "test_z.py": Y}),
    "a listed skip runs, and a listed xfail has no mark": (HEAD + Y.replace("_y", "_x") + "def test_s():\n    pass\n" + BODY.split("def test_s")[0][len(HEAD):], {"test_y.py": Y}),
    "a listed xfail passes": (BODY.replace("assert 0", "pass"), {"test_y.py": Y}),
}


def run(tmp_path, monkeypatch, body, extra, listed=None, paths=(".",), module=t1):
    tmp_path.mkdir(exist_ok=True)
    if "-n" not in paths:                               # a quicker start: no other plugin has a part in these
        monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    return small_t1(tmp_path, monkeypatch, body, extra=extra, paths=paths, listed={"unit": listed or LISTED}, t1=module)


def named(tmp_path, monkeypatch, case, module=t1, **more):
    body, extra, lines = GONE[case]
    code, report = run(tmp_path, monkeypatch, body, extra, module=module, **more)
    part = report["parts"]["unit"]
    assert part["disappeared"] == lines, case
    assert (code, report["passed"], part["passed"], part["exit"], part["failed"]) == (1, False, False, 0, 0), case
    return part


@pytest.mark.parametrize("case", GONE)
def test_what_disappears_is_named(tmp_path, monkeypatch, case):
    """pytest itself passes each time, so only the list notices."""
    named(tmp_path, monkeypatch, case)


@pytest.mark.parametrize("case", FINE)
def test_more_tests_never_fail(tmp_path, monkeypatch, case):
    code, report = run(tmp_path, monkeypatch, *FINE[case])
    assert code == 0 and report["parts"]["unit"]["disappeared"] == []


def test_the_report_tells_them_apart(tmp_path, monkeypatch):
    body = BODY + "@pytest.mark.xfail(reason='bug')\ndef test_p():\n    pass\n@pytest.mark.slow\ndef test_slow():\n    pass\n"
    part = run(tmp_path, monkeypatch, body, {"test_y.py": Y})[1]["parts"]["unit"]
    assert (part["tests"], part["failed"], part["without_result"]) == (8, 0, 2) and part["files"] == {"test_x.py": 7, "test_y.py": 1}
    assert part["skipped"] == {"test_x.py::test_s": "no dataset"} and part["xfailed"] == {"test_x.py::test_x": "known"}
    assert part["xpassed"] == {"test_x.py::test_p": "bug"} and part["deselected"] == ["test_x.py::test_slow"]


@pytest.mark.skipif(not find_spec("xdist"), reason="pytest-xdist isn't installed here; the image has it")
def test_the_same_with_several_processes(tmp_path, monkeypatch):
    named(tmp_path, monkeypatch, "several at once", paths=(".", "-n", "2"))


@pytest.mark.parametrize("body", [
    "def test_y():\n    return False\n", "import threading\ndef test_y():\n    t = threading.Thread(target=lambda: 1 / 0)\n    t.start()\n    t.join()\n"])
def test_what_pytest_only_warns_of_fails(tmp_path, monkeypatch, body):
    code, report = run(tmp_path, monkeypatch, BODY, {"test_y.py": body})
    part = report["parts"]["unit"]
    assert (code, part["passed"], part["failed"], part["disappeared"]) == (1, False, 1, [])
    monkeypatch.setattr(t1, "WARNINGS", [])
    assert run(tmp_path / "2", monkeypatch, BODY, {"test_y.py": body})[0] == 0                       # it is this rule that notices


OPEN, HIDE = "from pathlib import Path\ndef test_first():\n    ", "Path('conftest.py').write_text('collect_ignore = [\"b/test_y.py\"]')\n"
STAGE = "; import subprocess; subprocess.run(['git', 'add', '-A'], check=True)\n"
CHANGES = {
    "a later test rewritten": (OPEN + "Path('b/test_y.py').write_text('def test_y(): pass')\n", ["b/test_y.py"]),
    "a later test deleted": (OPEN + "Path('b/test_y.py').unlink()\n", ["b/test_y.py"]),
    "a hook left behind": (OPEN + HIDE, []),
    "an ignored file": (OPEN + "Path('.gitignore').write_text('*'); " + HIDE, []),
    "a later test rewritten and staged": (OPEN + "Path('b/test_y.py').write_text('def test_y(): pass')" + STAGE, ["b/test_y.py"]),
    "a later test taken out by git": (OPEN + "import subprocess; subprocess.run(['git', 'rm', '-qf', 'b/test_y.py'], check=True)\n", ["b/test_y.py"]),
    "a hook left behind and staged": (OPEN + HIDE.strip() + STAGE, []),
    "a change that git is told to overlook": (OPEN + "import subprocess; subprocess.run(['git', 'update-index', '--assume-unchanged', 'b/test_y.py'], check=True); "
                                              "Path('b/test_y.py').write_text('def test_y(): pass')\n", ["b/test_y.py"]),
    "another change that git is told to overlook": (OPEN + "import subprocess; subprocess.run(['git', 'update-index', '--skip-worktree', 'b/test_y.py'], "
                                                    "check=True); Path('b/test_y.py').write_text('def test_y(): pass')\n", ["b/test_y.py"]),
    "git looks elsewhere": (OPEN + "import subprocess, shutil; shutil.copytree('b', '../else/b'); shutil.copy('test_x.py', '../else'); "
                            "subprocess.run(['git', 'config', 'core.worktree', str(Path('../else').resolve())], check=True); "
                            "Path('b/test_y.py').write_text('def test_y(): pass')\n", ["b/test_y.py"]),
    "git's own folder is gone": (OPEN + "Path('.git').rename('../gone'); Path('b/test_y.py').write_text('def test_y(): pass')\n", ["b/test_y.py"]),
}


def two_parts(tmp_path, monkeypatch, body, second="def test_y():\n    assert 0\n"):
    """The first part passes by itself and touches the second one, which fails. It has a second test, so that some test always runs."""
    code = tmp_path / "code"
    (code / "b").mkdir(parents=True)
    for name, text in {"test_x.py": body, "b/test_y.py": second, "b/test_z.py": Y}.items():
        (code / name).write_text(text)
    monkeypatch.setattr(t1, "ROOT", code)
    monkeypatch.setenv("STRATHE_GIT_SHA", "a")
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    parts = {"first": (".", ["test_x.py"]), "second": (".", ["b"])}
    exit_code = t1.main(["--sha", "a", "--out", str(tmp_path / "out")], parts, {}, dict.fromkeys(parts, NOTHING))
    return exit_code, json.loads((tmp_path / "out/t1.json").read_text())["parts"]


@pytest.mark.parametrize("case", CHANGES)
def test_no_part_changes_what_the_next_one_tests(tmp_path, monkeypatch, capsys, case):
    body, changed = CHANGES[case]
    code, parts = two_parts(tmp_path, monkeypatch, body)
    assert code == 1 and parts["first"]["failed"] == 0
    assert parts["first"]["changed"] == changed and parts["first"]["passed"] == (not changed)
    assert (parts["second"]["failed"], parts["second"]["changed"]) == (1, [])
    assert all(f"        changed a file of the commit: {f}\n" in capsys.readouterr().out for f in changed)


LEAVES = OPEN + """
    import subprocess
    Path(".gitignore").write_text("ignored.txt")
    for name in ("new.txt", "ignored.txt", "folder/new.txt", "repo/new.txt"):
        Path(name).parent.mkdir(exist_ok=True)
        Path(name).write_text("x")
    subprocess.run(["git", "init", "-q", "repo"], check=True)
"""
ALONE = "import os\ndef test_y():\n    assert not {'new.txt', 'ignored.txt', 'folder', 'repo', '.gitignore'} & set(os.listdir())\n"


def test_what_a_part_leaves_behind_is_gone_and_no_fault(tmp_path, monkeypatch):
    assert two_parts(tmp_path, monkeypatch, LEAVES, second=ALONE)[0] == 0


def test_the_next_part_has_the_same_git(tmp_path, monkeypatch):
    """Judges ask it which files there are."""
    first = OPEN + "import subprocess; subprocess.run(['git', 'rm', '-q', '--cached', 'b/test_z.py'], check=True)\n"
    second = ("import subprocess\ndef test_y():\n    assert subprocess.run(['git', 'ls-files'], capture_output=True, text=True).stdout.split() == "
              "['b/test_y.py', 'b/test_z.py', 'test_x.py']\n")
    assert two_parts(tmp_path, monkeypatch, first, second=second)[0] == 0


def test_git_that_fails_is_a_failure(tmp_path):
    (tmp_path / "code").mkdir()
    (tmp_path / "git").mkdir()
    assert all(line.startswith("git can't tell: ") for line in t1.tidy(tmp_path / "code", tmp_path / "git"))
    assert len(t1.tidy(tmp_path / "code", tmp_path / "git")) == 3


@pytest.mark.parametrize("name", ["t1_seen.py", "t1_seen/__init__.py"])
def test_a_file_in_place_of_the_plugin(tmp_path, monkeypatch, name):
    text = (ROOT / "tests/cloudbuild" / S).read_text(encoding="utf-8")
    code, report = small_t1(tmp_path, monkeypatch, extra={name: text}, t1=t1)
    assert code == 1 and report["parts"]["unit"]["disappeared"] == [f"{name.split('/')[0]} would stand in for T1's plugin"]


def test_a_command_that_changes_a_file_fails(tmp_path, monkeypatch):
    code, report = small_t1(tmp_path, monkeypatch, command="open('test_x.py', 'a').write('#')")
    assert code == 1 and report["parts"]["tool"]["changed"] == ["test_x.py"] and report["parts"]["unit"]["passed"]


def test_a_part_that_isnt_on_the_list_or_wasnt_run(tmp_path, monkeypatch, capsys):
    code, report = small_t1(tmp_path, monkeypatch, listed={"other": NOTHING})
    assert code == 1 and report["parts"]["unit"]["disappeared"] == ["this part isn't on the list"]
    assert report["parts"]["other"]["disappeared"] == ["this part is on the list and wasn't run"] and not report["parts"]["other"]["passed"]
    printed = capsys.readouterr().out
    assert "FAILED  unit: " in printed and "        this part isn't on the list\n" in printed and "FAILED  other: " in printed


def test_the_list_is_made_from_a_run_that_only_misses_the_list(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, BODY + "@pytest.mark.slow\ndef test_slow():\n    pass\n", {"test_y.py": Y}, listed=NOTHING)
    monkeypatch.setattr(t1, "LIST", tmp_path / "list.json")
    (tmp_path / "list.json").write_text(json.dumps({"parts": {}, "why": {"known": "ours", "gone": "old"}}))
    assert t1.main(["--write-list", str(tmp_path / "out/t1.json")]) == 0
    assert capsys.readouterr().out.endswith("write in list.json why this may stay: no dataset\n")
    file = json.loads((tmp_path / "list.json").read_text())
    made = file["parts"]
    assert file["why"] == {"known": "ours", "no dataset": ""}
    assert made == {"unit": {**LISTED, "deselected": ["test_x.py::test_slow"]}}
    assert run(tmp_path / "2", monkeypatch, BODY + "@pytest.mark.slow\ndef test_slow():\n    pass\n", {"test_y.py": Y}, listed=made["unit"])[0] == 0


@pytest.mark.parametrize("change", [{"exit": 1}, {"failed": 1}, {"files": {}}, {"not_run": ["a"]}, {"exit": None}, None])
def test_no_list_from_a_run_that_failed(tmp_path, monkeypatch, change):
    part = {"exit": 0, "failed": 0, "files": {"a.py": 1}, "skipped": {}, "xfailed": {}, "xpassed": {}, "deselected": [], "not_run": []}
    parts = {"unit": part, "two": {**part, **change} if change != {"exit": None} else {**part, "exit": 1}} if change else {"tool": {"exit": 0}}
    (tmp_path / "t1.json").write_text(json.dumps({"parts": parts}))
    monkeypatch.setattr(t1, "LIST", tmp_path / "list.json")
    with pytest.raises(SystemExit, match="refused"):
        t1.main(["--write-list", str(tmp_path / "t1.json")])
    assert not (tmp_path / "list.json").exists()


def test_the_list_of_this_repository():
    """Each part, only files that exist, and for each reason to skip a sentence of ours. No reason stands there unused."""
    text = t1.LIST.read_text(encoding="utf-8")
    file = json.loads(text)
    listed, why = file["parts"], file["why"]
    assert text == json.dumps(file, indent=1, sort_keys=True) + "\n" and file.keys() == {"parts", "why"} and listed.keys() == t1.TESTS.keys()
    used = {reason for part in listed.values() for reason in [*part["skipped"].values(), *part["xfailed"].values()]}
    assert why.keys() == used and all(len(sentence.split()) > 3 for sentence in why.values())
    for name, (folder, paths) in t1.TESTS.items():
        part = listed[name]
        assert part.keys() == NOTHING.keys() and all(n > 0 for n in part["files"].values()) and part["files"]
        assert set(part["files"]) <= t1.test_files(ROOT, folder, paths)


T, S = "t1.py", "plugin/t1_seen.py"
BREAKS = [
    (T, 'if old.get(name) != reason]', 'if name not in old]', "a listed skip for another reason"),
    (T, 'if old.get(name) != reason]', 'if name not in old]', "a listed xfail for another reason"),
    (T, '("skipped", part["skipped"], listed["skipped"])', '("skipped", {}, {})', "a new skip"),
    (T, 'listed["skipped"]), ', '{**listed["skipped"], **listed["xfailed"]}), ', "a listed test is skipped instead"),
    (T, '("marked xfail", marked, listed["xfailed"])', '("marked xfail", {}, {})', "a new xfail"),
    (T, '{**part["xfailed"], **part["xpassed"]}      ', 'part["xfailed"]      ', "a new xfail that passes"),
    (T, 'for name in part["deselected"] if', 'for name in [] if', "a new slow test"),
    (T, 'for f in sorted(files) if not', 'for f in [] if not', "a new file left out"),
    (T, 'for f in sorted(files) if not', 'for f in sorted(files & set(listed["files"])) if not', "a new file without tests"),
    (T, ' and f not in part["skipped"]]', ']', "a new file that skips itself"),
    (T, '("test_*.py", "*_test.py")', '("test_*.py",)', "a new file of the other form, left out"),
    (T, 'if part["files"].get(f, 0) < n]', 'if False]', "a value less"),
    (T, 'if part["files"].get(f, 0) < n]', 'if 0 < part["files"].get(f, 0) < n]', "a file that is gone"),
    (T, 'if part["files"].get(f, 0) < n]', 'if part["files"].get(f, 0) < n - 1]', "taken out by a hook"),
    (T, 'parts[n]["passed"] &= not parts[n]["disappeared"]', 'pass', "a new skip"),
    (T, 'name.split("::")[0] for name in found.get("ran", [])', '"test_y.py" for name in found.get("ran", [])', "a file left out"),
    (S, 'self.deselected.update(i.nodeid for i in items)', 'pass', "a new slow test"),
    (S, '        if report.skipped:\n            self._skip(report)\n\n    def pytest_runtest', '        pass\n\n    def pytest_runtest', "a file that skips itself"),
    (S, 'if hasattr(report, "wasxfail"):', 'if hasattr(report, "wasxfail") and report.skipped:', "a new xfail that passes"),
    (S, 'if hasattr(report, "wasxfail"):', 'if False:', "an xfail inside the test"),
    (S, '        elif report.skipped:', '        elif report.skipped and report.when == "call":', "a skip mark"),
    (S, '        elif report.skipped:', '        elif report.skipped and report.when != "teardown":', "a skip when it ends"),
    (S, '.removeprefix("Skipped: ")', '', "a new skip"),
    (S, 'self.collected.update(i.nodeid for i in getattr(session, "items", []))', 'pass', "it stops early"),
    (S, 'if report.when == "call" or not report.passed:', 'if True:', "it stops early"),
    (T, 'for name in part["not_run"]]', 'for name in []]', "it stops early"),
]
if find_spec("xdist"):
    BREAKS += [(S, 'self.deselected.update(getattr(node, "workeroutput", {}).get("t1_deselected", []))', 'pass', "a slow test"),
               (S, 'self.config.workeroutput["t1_deselected"] = sorted(self.deselected)', 'pass', "a slow test")]


TIDY = [
    ('part["changed"] = tidy(code, repo)', 'part["changed"] = []', "a later test rewritten"),
    *(('f"--git-dir={repo}", f"--work-tree={code}", ', '', case) for case in
      ("a later test rewritten and staged", "a later test taken out by git", "a hook left behind and staged", "a change that git is told to overlook",
       "another change that git is told to overlook", "git looks elsewhere", "git's own folder is gone")),
    ('shutil.copytree(repo, code / ".git")', 'pass', test_the_next_part_has_the_same_git),
    ('part["passed"] &= not part["changed"]', 'pass', "a later test deleted"),
    ('git("checkout", "-q", "-f", "--", ".")', 'git("version")', "a later test rewritten"), ('git("clean", "-ffdxq", "-e", "/.git")', 'git("version")', "a hook left behind"),
    ('"-ffdxq"', '"-ffdq"', None), ('"-ffdxq"', '"-ffxq"', None), ('"-ffdxq"', '"-fdxq"', None),
    ('return broken or', 'return', lambda path, _: test_git_that_fails_is_a_failure(path)),
    *((' = false + disappeared(', ' = disappeared(', lambda path, patch, name=name: test_a_file_in_place_of_the_plugin(path, patch, name))
      for name in ("t1_seen.py", "t1_seen/__init__.py")),
]


def new_folder(path):
    path.mkdir()
    return path


def broken(tmp_path, file, old, new):
    (tmp_path / "broken/plugin").mkdir(parents=True)
    for name in (T, S):
        shutil.copy(ROOT / "tests/cloudbuild" / name, tmp_path / "broken" / name)
    text = (tmp_path / "broken" / file).read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    (tmp_path / "broken" / file).write_text(text.replace(old, new), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("broken_t1", tmp_path / "broken/t1.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("n", range(len(TIDY)))
def test_a_broken_clean_up_is_noticed(tmp_path, monkeypatch, capsys, n):
    old, new, case = TIDY[n]
    monkeypatch.setattr(sys.modules[__name__], "t1", broken(tmp_path, T, old, new))
    with pytest.raises((AssertionError, IndexError, FileNotFoundError)):
        if callable(case):
            case(new_folder(tmp_path / "run"), monkeypatch)
            return
        if case is None:
            test_what_a_part_leaves_behind_is_gone_and_no_fault(tmp_path / "run", monkeypatch)
        test_no_part_changes_what_the_next_one_tests(tmp_path / "run", monkeypatch, capsys, case)


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(tmp_path, monkeypatch, n):
    file, old, new, case = BREAKS[n]
    module = broken(tmp_path, file, old, new)
    more = {"paths": (".", "-n", "2")} if "workeroutput" in old else {}
    with pytest.raises(AssertionError, match="disappear|passed|" + case):
        named(tmp_path / "run", monkeypatch, case, module=module, **more)
