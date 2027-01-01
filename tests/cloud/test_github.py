"""T0-11Y: services/cloud/github.py on a stand-in for GitHub's REST API, made from its pages. No network.
BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import base64
import hashlib
import random
import sys
import types
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SOURCE = (ROOT / "services" / "cloud" / "github.py").read_text(encoding="utf-8")

from scripts import cloud_batch_runner as runner  # noqa: E402
from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Exists, Missing, Transient  # noqa: E402

API = "https://api.github.com/repos/AbdoulayeSeydi/strathe"
A, B, C = ("a" * 40, "b" * 40, "c" * 40)


def module(source):
    m = types.ModuleType("github_under_test")
    exec(compile(source, "github_under_test.py", "exec"), m.__dict__)
    return m


g: Any = module(SOURCE)


def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


class Hub:
    """GitHub. `cap`: the most entries that it gives on one page, whatever was asked for."""

    def __init__(self):
        self.tips, self.files, self.status, self.runs, self.cap = [("main", A)], {}, "behind", [], 100
        self.seen: list = []

    def ask(self, method, url, query={}, body=None):
        assert method == "GET" and body is None and url.startswith(API)
        self.seen.append((url[len(API):], dict(query)))
        path = url[len(API):]
        if path == "/branches":
            n, page = min(query["per_page"], self.cap), query["page"]
            return [{"name": k, "commit": {"sha": v, "url": "u"}, "protected": False} for k, v in self.tips[(page - 1) * n:page * n]]
        if path.startswith("/compare/"):
            return {"url": "u", "status": self.status, "ahead_by": 0, "behind_by": 2, "commits": []}
        if path.endswith("/check-runs"):
            return {"total_count": len(self.runs), "check_runs": self.runs}
        ref, name = query["ref"], path[len("/contents/"):]
        if (ref, name) in self.files:
            return self.entry(name, self.files[ref, name], True)
        inside = {k[1][len(name) + 1:].split("/")[0]: k[1] for k in self.files if k[0] == ref and k[1].startswith(name + "/")}
        if not inside:
            raise Missing
        return [self.entry(f"{name}/{x}", self.files.get((ref, f"{name}/{x}")), False) for x in inside]

    def entry(self, path, data, content):
        if data is None or data in ("symlink", "submodule"):
            return {"type": data or "dir", "size": 0, "name": path.rsplit("/", 1)[-1], "path": path, "sha": C}
        out = {"type": "file", "size": len(data), "name": path.rsplit("/", 1)[-1], "path": path, "sha": blob(data)}
        if content:
            big = len(data) > 1_000_000
            out |= {"encoding": "none", "content": ""} if big else {"encoding": "base64", "content": base64.encodebytes(data).decode()}
        return out


def world(m):
    hub = Hub()
    return hub, m.GitHub(hub.ask)


def refused(act, *args, kind=Refused):
    with pytest.raises(kind) as e:
        act(*args)
    assert type(e.value) is kind
    return str(e.value)


# ---------------------------------------------------------------- the tests; each takes the module, so that BREAKS can hand it a broken one

def branches_all_pages(m):
    r = random.Random(1)
    for n in [1, 99, 100, 101, 199, 200, 201, *(r.randrange(1, 450) for _ in range(30))]:
        hub, hubs = world(m)
        hub.cap = r.choice([100, 100, 30, 7])                               # GitHub may give fewer than were asked for, and doesn't say so
        hub.tips = [(f"agent/{i}", f"{r.getrandbits(160):040x}") for i in range(n)]
        assert hubs.branches() == dict(hub.tips)
        assert [q["page"] for _, q in hub.seen] == list(range(1, -(-n // hub.cap) + 2)) and {q["per_page"] for _, q in hub.seen} == {100}


def branches_refuses(m):
    for tips in ([], [("main", "short")], [("main", None)], [("", A)], [(None, A)], [("main", A.upper())]):
        hub, hubs = world(m)
        hub.tips = tips
        refused(hubs.branches)
    page: Any
    for page in ({}, [1], [{"name": "x"}], [{"name": "x", "commit": A}], None, "x"):
        refused(m.GitHub(lambda *_: page).branches)
    calls: list = []

    def endless(*args):
        calls.append(args)
        assert len(calls) <= 1000
        return [{"name": f"b{len(calls)}", "commit": {"sha": A}}]
    refused(m.GitHub(endless).branches)


def compare(m):
    status: Any
    for status in ("ahead", "behind", "diverged", "identical"):
        hub, hubs = world(m)
        hub.status = status
        assert hubs.compare(A, B) == status and hub.seen == [(f"/compare/{A}...{B}", {"per_page": 1})]
    for status in (None, "", "Behind", 1, ["behind"]):
        hub, hubs = world(m)
        hub.status = status
        refused(hubs.compare, A, B)
    hub, hubs = world(m)
    for pair in ((A, "main"), ("main", A), (A, B + "\n"), (A + "\n", B), (A[1:], B), (A, "x:" + B)):
        refused(hubs.compare, *pair)
    assert not hub.seen


def check_runs(m):
    hub, hubs = world(m)
    hub.runs = [{"name": runner.CHECK, "app": {"id": runner.APP}, "head_sha": A, "status": "completed", "conclusion": "success"}]
    answer = hubs.check_runs(A)
    assert answer == {"total_count": 1, "check_runs": hub.runs} and runner.check_errors(answer, A) == []
    assert hub.seen == [(f"/commits/{A}/check-runs", {"check_name": "strathe-t1 (strathe-ci)", "app_id": 10529, "filter": "latest", "per_page": 100})]
    hub.runs = []
    assert runner.check_errors(hubs.check_runs(A), A)
    bad: Any
    for bad in ({"total_count": 2, "check_runs": [1]}, {"check_runs": []}, {"total_count": 0}, {"total_count": True, "check_runs": [1]}, []):
        refused(m.GitHub(lambda *_: bad).check_runs, A)
    refused(hubs.check_runs, "main")


def folder(m):
    hub, hubs = world(m)
    hub.files = {(A, "jobs/a.yaml"): b"1", (A, "jobs/b c.md"): b"", (A, "jobs/deep/c.yaml"): b"2", (A, "jobs/link.yaml"): "symlink", (B, "jobs/z.yaml"): b"3",
                 (A, "jobs/other"): "submodule"}
    assert sorted(hubs.folder(A, "jobs")) == ["a.yaml", "b c.md"] and hubs.folder(B, "jobs") == ["z.yaml"]
    assert hub.seen[0] == ("/contents/jobs", {"ref": A})
    refused(hubs.folder, A, "nothing")                                      # and never Missing, or an empty list
    refused(hubs.folder, A, "jobs/a.yaml")
    for n in (999, 1000, 1001):
        hub.files = {(A, f"jobs/{i}.yaml"): b"" for i in range(n)}
        if n < 1000:
            assert len(hubs.folder(A, "jobs")) == n
        else:
            refused(hubs.folder, A, "jobs")
    good = {"name": "a", "path": "jobs/a", "type": "file"}
    for bad in ({**good, "name": 1}, {**good, "path": "other/a"}, {**good, "type": None}, "a"):
        refused(m.GitHub(lambda *_: [good, bad]).folder, A, "jobs")


def files(m):
    r = random.Random(2)
    hub, hubs = world(m)
    for i in range(60):
        data = r.randbytes(r.choice([0, 1, 44, 45, 46, 1000, 200_000]))
        hub.files = {("main", "data_registry/sources/x.yaml"): data, (A, "uv.lock"): b"another"}
        assert hubs.file("main", "data_registry/sources/x.yaml") == data and hubs.file(A, "uv.lock") == b"another"
    assert hub.seen[0] == ("/contents/data_registry/sources/x.yaml", {"ref": "main"})
    refused(hubs.file, B, "uv.lock", kind=Missing)
    refused(hubs.file, "main", "data_registry/sources")                     # a folder
    hub.files = {(A, "big"): b"x" * 1_000_001, (A, "link"): "symlink", (A, "module"): "submodule"}
    for name in ("big", "link", "module"):
        refused(hubs.file, A, name)


def file_checked(m):
    good = Hub().entry("a", b"hello", True)
    assert m.GitHub(lambda *_: good).file(A, "a") == b"hello"
    other = base64.b64encode(b"jello").decode()
    for bad in ({"content": other}, {"sha": blob(b"jello")}, {"size": 4}, {"size": None}, {"encoding": "utf-8"}, {"content": None}, {"content": "aGVsbG8"}, {"content": "aGVs*bG8="},
                {"type": "dir"}, {"content": "", "encoding": "none"}):
        refused(m.GitHub(lambda *_: {**good, **bad}).file, A, "a")


def names(m):
    hub, hubs = world(m)
    for ref in ("agent/x", "", "refs/heads/main", "main\n", A[:7], A + "\n", "MAIN"):
        for act in (hubs.file, hubs.folder):
            refused(act, ref, "jobs")
    for path in ("", "/jobs", "jobs/", "jobs//a", "../x", "jobs/../a", "jobs/.", "a?ref=x", "a#b", "a b", "jobs\n", "a%2Fb", "."):
        for act in (hubs.file, hubs.folder):
            refused(act, A, path)
    assert not hub.seen


def failures_pass(m):
    """The hourly limit is Transient, and it never becomes an answer, Missing or Refused. A 404 is Missing for a file only."""
    acts = {"branches": (), "compare": (A, B), "check_runs": (A,), "folder": (A, "jobs"), "file": (A, "uv.lock")}
    for name, args in acts.items():
        for given, expected in ((Transient, Transient), (Refused, Refused), (Exists, Exists), (Missing, Missing if name == "file" else Refused)):
            seen: list = []

            def ask(*_):
                seen.append(1)
                raise given("api.github.com: 403")
            refused(getattr(m.GitHub(ask), name), *args, kind=expected)
            assert len(seen) == 1                                           # never repeated
    hub, hubs = world(m)
    hub.tips = [(f"b{i}", A) for i in range(150)]
    real = hub.ask

    def later(method, url, query={}):
        if query["page"] == 2:
            raise Transient
        return real(method, url, query)
    refused(m.GitHub(later).branches, kind=Transient)                       # not the first page alone


TESTS = [branches_all_pages, branches_refuses, compare, check_runs, folder, files, file_checked, names, failures_pass]


@pytest.mark.parametrize("test", TESTS, ids=lambda t: t.__name__)
def test_github(test):
    test(g)


BREAKS = [
    (branches_all_pages, "if not answer:", "if len(answer) < PAGE:"),
    (branches_all_pages, '"page": page}', '"page": 1}'),
    (branches_all_pages, "PAGE = 100 ", "PAGE = 10 "),
    (branches_refuses, '_need(out, "no branch at all")', "pass"),
    (branches_refuses, "and SHA.fullmatch(sha), \"a branch", "and sha, \"a branch"),
    (branches_refuses, "isinstance(name, str) and name and", "isinstance(name, str) and"),
    (branches_refuses, 'raise Refused("GitHub: the list of branches doesn\'t end")', "return out"),
    (check_runs, '_need(isinstance(answer, kind), "the answer has another form")', "pass"),
    (compare, "{base}...{head}", "{head}...{base}"),
    (compare, "_need(status in STATUS", "_need(status"),
    (compare, "_need(SHA.fullmatch(base) and SHA.fullmatch(head)", "_need(SHA.match(base) and SHA.fullmatch(head)"),
    (compare, "_need(SHA.fullmatch(base) and SHA.fullmatch(head)", "_need(SHA.fullmatch(base) and SHA.match(head)"),
    (check_runs, "and len(runs) == total", ""),
    (check_runs, "type(total) is int", "isinstance(total, int)"),
    (check_runs, '"filter": "latest"', '"filter": "all"'),
    (check_runs, '"app_id": APP, ', ""),
    (check_runs, '_need(SHA.fullmatch(sha), "not a full SHA")', "pass"),
    (folder, "len(answer) < FOLDER", "len(answer) <= FOLDER"),
    (folder, 'if x["type"] == "file":', 'if x["type"] != "dir":'),
    (folder, """x.get("path") == f"{path}/{x['name']}" and """, ""),
    (folder, '{"ref": ref}, list)', '{}, list)'),
    (files, """/contents/{quote(path)}", {"ref": ref})""", """/contents/{quote(path)}", {"ref": "main"})"""),
    (file_checked, 'x.get("encoding") == "base64" and ', ""),
    (file_checked, 'x.get("size") == len(data) and ', ""),
    (file_checked, 'and x.get("sha") == hashlib.sha1(b"blob %d\\0" % len(data) + data, usedforsecurity=False).hexdigest()', ""),
    (file_checked, 'x.get("type") == "file"', "True"),
    (file_checked, ", validate=True)", ")"),
    (names, 'REF = re.compile(r"main|', 'REF = re.compile(r".*|'),
    (names, 'PATH = re.compile(r"', 'PATH = re.compile(r".*|'),
    (failures_pass, 'raise Refused("GitHub: 404") from None', "raise"),
    (failures_pass, "except Missing:", "except (Missing, Transient):"),
    (failures_pass, "except Missing:", "except Exception:"),
]


@pytest.mark.parametrize("test, old, new", BREAKS, ids=range(len(BREAKS)))
def test_a_broken_rule_is_noticed(test, old, new):
    assert SOURCE.count(old) >= 1 and old != new
    test(g)
    try:
        test(module(SOURCE.replace(old, new)))
    except (Exception, pytest.fail.Exception):
        return
    pytest.fail(f"{test.__name__} doesn't notice {old!r} -> {new!r}")
