"""services/task/main.py: the program inside the job (plan section 2c; T0-11Q). No network: the metadata server and the coordinator are a
server on this machine, and storage is conftest.py's stand-in. How the process ends is tried on real processes.

    python tests/task/test_main.py [workers]       # breaks one rule at a time, as mutations.py does for the other modules"""
import datetime as dt
import functools
import http.server
import importlib
import importlib.util
import itertools
import json
import os
import random
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

_spec = importlib.util.spec_from_file_location("task_conftest", Path(__file__).resolve().parent / "conftest.py")
assert _spec and _spec.loader                               # by its path: the type check can't tell the folders' conftest.py apart
conftest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conftest)                       # it puts the repository on sys.path
from services.coordinator import render, tokens  # noqa: E402
from services.task import attempt  # noqa: E402
from services.task import main as m  # noqa: E402

FILES, RESULTS, ROOT, T0, Bucket = conftest.FILES, conftest.RESULTS, conftest.ROOT, conftest.T0, conftest.Bucket
definition, s, sha = conftest.definition, conftest.s, conftest.sha

COMMIT, RESERVATION, SECRET = "1" * 40, "e" * 32, "ya29.THE-SECRET"
WORK = """
import conftest
def study(task, *arguments):
    conftest.study(task)
    print("the work got", arguments)
def fails(task):
    raise ValueError("the work fails")
def leaves(task):
    raise SystemExit(0)
"""


class Out(m.Output):
    """Stands in for Output: keeps what would be logged at most, and how the process would end."""

    def __init__(self):
        self.limits, self.codes = [], []

    def begin(self, limit):
        self.limits.append(limit)

    def finish(self, code):
        self.codes.append(code)


class World:
    """A job whose definition is in the bucket. go() is one start of the program."""

    def __init__(self, tmp, monkeypatch):
        self.d, self.store, self.tmp, self.now = definition(), Bucket(), tmp, T0
        self.argv = ["made_up_work:study", "--rows", "7"]
        self.d["args"] = [*m.PROGRAM, *self.argv]
        for name, data in (("ntnu/run1.csv", b"5,6"), ("pool/one.csv", b"1,2"), ("pool/deep/two.csv", b"3,4")):
            self.store.objects["strathe-data-open", name] = data
        self.store.inputs = [("strathe-data-open", "ntnu/run1.csv"), ("strathe-data-open", "pool/")]
        self.asked, self.connected, self.slept, self.out = [], [], [], Out()
        (tmp / "made_up_work.py").write_text(WORK)
        monkeypatch.syspath_prepend(str(tmp))
        monkeypatch.setattr(m, "ROOT", Path(tmp).resolve())
        for name in ("made_up_work", "made_up_too"):                         # of an earlier test
            monkeypatch.delitem(sys.modules, name, raising=False)
        monkeypatch.setattr(m, "run_task", functools.partial(attempt.run_task, cpu=lambda: "Test CPU @ 2 GHz"))
        monkeypatch.setattr(m, "Deadline", lambda at, kill: s.Deadline(at, lambda: self.now, kill))
        monkeypatch.setattr(m, "Tokens", functools.partial(m.Tokens, now=lambda: self.now))
        self.define()

    def define(self):
        self.store.objects[RESULTS, "results/pilot-1/definition.json"] = attempt.encode(self.d)
        self.env = {"STRATHE_JOB_ID": "pilot-1", "STRATHE_RESERVATION_ID": RESERVATION, "STRATHE_RESULTS_BUCKET": RESULTS,
                    "STRATHE_COORDINATOR": "https://coordinator.example.org", "STRATHE_DEADLINE": "2027-01-10T13:15:00Z", "STRATHE_COMMIT": COMMIT,
                    "STRATHE_GIT_SHA": COMMIT, "STRATHE_DEFINITION_SHA256": sha(attempt.encode(self.d)[:-1]), "BATCH_TASK_INDEX": "0",
                    "STRATHE_WORK_DIR": str(self.tmp / "disk")}

    def new(self, address, reservation):
        self.asked.append((address, reservation))
        return m.Token(f"{SECRET}-{len(self.asked)}", self.now + dt.timedelta(minutes=14))

    def connect(self, token):
        self.connected.append(token)
        return self.store

    def go(self, argv=None, **env):
        return m.run(self.argv if argv is None else argv, {**self.env, **env}, self.out, self.connect, self.new, self.slept.append)

    def untouched(self):
        """Nothing was asked of storage, and nothing computed."""
        return not self.connected and not self.store.log


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


# ---------------------------------------------------------------- one task

def test_the_program_runs_a_task_with_its_arguments(world, capfd):
    assert world.go() == 0
    assert world.store.names("tasks/0/COMPLETE.json") and not world.store.names("tasks/1/")
    assert "the work got ('--rows', '7')" in capfd.readouterr().out
    assert world.asked == [("https://coordinator.example.org", RESERVATION)] and world.out.limits == [attempt.log_share(world.d)]
    assert world.go(BATCH_TASK_INDEX="1") == 0 and world.store.names("tasks/1/COMPLETE.json")
    assert (world.tmp / "disk" / "strathe" / "task-0").is_dir()


def test_without_a_disk_of_its_own_the_task_uses_the_boot_disk(world, monkeypatch):
    monkeypatch.setattr(m.tempfile, "gettempdir", lambda: str(world.tmp / "boot"))
    world.env.pop("STRATHE_WORK_DIR")
    assert world.go() == 0 and (world.tmp / "boot" / "strathe" / "task-0").is_dir()


@pytest.mark.parametrize("function, code", [("fails", 1), ("leaves", 1), ("isnt_there", 1)])
def test_the_exit_code_is_the_tasks(world, function, code):
    world.argv = [f"made_up_work:{function}"]
    world.d["args"] = [*m.PROGRAM, *world.argv]
    world.define()
    assert world.go() == code
    end, = world.store.names("_attempt/end.json")
    assert json.loads(world.store.objects[RESULTS, end])["exit_code"] == code


def test_a_work_that_cant_be_imported_leaves_a_record(world):
    (world.tmp / "made_up_too.py").write_text("import no_such_module_at_all")
    world.argv = ["made_up_too:study"]
    world.d["args"] = [*m.PROGRAM, *world.argv]
    world.define()
    assert world.go() == 1 and world.store.names("_attempt/end.json")


BAD = {"STRATHE_JOB_ID": ["", "Pilot", "a/b", "pilot-1\n", "x" * 64, "-a"], "STRATHE_RESERVATION_ID": ["", "e" * 31, "E" * 32, "e" * 33, "e" * 32 + "\n"],
       "STRATHE_RESULTS_BUCKET": ["", "strathe-results-other", "strathe-data-open"],
       "STRATHE_COORDINATOR": ["", "http://coordinator.example.org", "https://coordinator.example.org/x", "https://a@b.org", "https://localhost", "https://b.org:1"],
       "STRATHE_DEADLINE": ["", "2027-01-10", "2027-01-10T13:15:00", "2027-02-30T13:15:00Z", "2027-01-10T13:15:00+00:00"],
       "STRATHE_COMMIT": ["", "1" * 39, "2" * 40], "STRATHE_GIT_SHA": ["", "1" * 7, "2" * 40, "unknown"],
       "STRATHE_DEFINITION_SHA256": ["", "a" * 63], "BATCH_TASK_INDEX": ["", "-1", "01", "1.0", "\u0661", "1\u0661", "0\n", " 0"]}


@pytest.mark.parametrize("name, value", [(k, v) for k, values in BAD.items() for v in values])
def test_a_variable_that_is_missing_or_malformed_stops_everything(world, name, value, capfd):
    assert world.go(**{name: value}) == 44
    assert world.untouched() and not world.asked and world.slept == []
    assert "exit 44" in capfd.readouterr().out
    if not value:
        world.env.pop(name)
        assert world.go() == 44 and not world.asked


@pytest.mark.parametrize("name", m.FORMS)
def test_the_finalization_needs_the_same_variables(world, name):
    world.env.pop(name)
    assert world.go([m.FINALIZE]) == 44 and world.untouched() and not world.asked


@pytest.mark.parametrize("argv", [[m.FINALIZE], ["made_up_work:study"]])
def test_an_image_of_another_commit_computes_nothing(world, argv, capfd):
    assert world.go(argv, STRATHE_GIT_SHA="2" * 40) == 44
    assert world.untouched() and not world.asked and "this image is of the commit 2222" in capfd.readouterr().out


@pytest.mark.parametrize("argv", [[], [""], ["made_up_work"], ["made_up_work:"], [":study"], ["a.:b"], ["a:b:c"], ["a:b.c"], ["../a:b"], ["a:b\n"], ["made_up_work:study.x"], ["made_up_work:study\n"],
                                  [m.FINALIZE, "x"], ["x", m.FINALIZE], ["--finalise"]])
def test_an_unknown_command_is_refused(world, argv):
    assert world.go(argv) == 44 and world.untouched() and not world.asked


@pytest.mark.parametrize("seconds, code", [(-1, 0), (0, 40), (1, 40), (10**6, 40)])
def test_past_the_deadline_nothing_is_asked_for(world, monkeypatch, seconds, code):
    monkeypatch.setattr(m, "finalize", lambda *_, **__: {"outputs": []})
    world.now = T0 + dt.timedelta(seconds=4500 + seconds)
    for argv in (None, [m.FINALIZE]):
        assert world.go(argv) == code
        assert code == 0 or world.untouched() and not world.asked


def test_a_finalization_stops_at_the_deadline_between_two_requests(world):
    assert world.go() == world.go(BATCH_TASK_INDEX="1") == 0
    facts(world)

    def hook(op, name, done):
        if name.endswith("facts.json") and done:
            world.now = T0 + dt.timedelta(seconds=4500)
    world.store.hook = hook
    assert world.go([m.FINALIZE]) == 40 and not world.store.names("manifest.json")


def test_the_deadline_is_armed_while_the_token_is_asked_for_and_disarmed_before_the_task(world, monkeypatch):
    made = []
    Deadline: Any = s.Deadline

    class Watched(Deadline):
        def __init__(self, at, kill):
            super().__init__(at, lambda: world.now, kill)
            self.steps = []
            made.append(self)

        def arm(self):
            self.steps.append(("arm", len(world.asked)))
            super().arm()

        def disarm(self):
            self.steps.append(("disarm", len(world.asked)))
            super().disarm()
    monkeypatch.setattr(m, "Deadline", Watched)
    assert world.go() == 0
    first, second = made
    assert first.steps == [("arm", 0), ("disarm", 1)] and second.steps[0] == ("arm", 1)
    assert first.kill == second.kill == world.out.finish and first.at == second.at == T0 + dt.timedelta(seconds=4500)
    assert world.go(STRATHE_DEFINITION_SHA256="0" * 64) == 44 and made[2].steps == [("arm", 1), ("disarm", 2)]
    monkeypatch.setattr(m, "finalize", lambda *_, deadline, **__: deadline.steps.append("finalize") or {"outputs": []})
    assert world.go([m.FINALIZE]) == 0 and made[3].steps == [("arm", 2), "finalize", ("disarm", 3)] and made[3].kill == world.out.finish


# ---------------------------------------------------------------- the definition

@pytest.mark.parametrize("change", ["missing", "another seed", "not JSON", "NaN", "a list", "empty"])
def test_only_the_reserved_definition_is_used(world, change):
    at = (RESULTS, "results/pilot-1/definition.json")
    if change == "missing":
        del world.store.objects[at]
    else:
        world.store.objects[at] = {"another seed": attempt.encode({**world.d, "seeds": {"job_seed": 8, "task_seed_rule": "philox-6c"}}), "not JSON": b"{",
                                   "NaN": b'{"a": NaN}', "a list": b"[]", "empty": b""}[change]
    assert world.go() == 44 and world.store.count("create") == 0 and world.store.count("get") == 1


def test_the_layout_of_the_file_doesnt_count(world):
    world.store.objects[RESULTS, "results/pilot-1/definition.json"] = json.dumps(world.d, indent=3).encode()
    assert world.go() == 0


@pytest.mark.parametrize("change", [{"args": ["-m", "services.task.main", "made_up_work:study"]}, {"args": ["-m", "study", "made_up_work:study", "--rows", "7"]},
                                    {"args": ["-m", "services.task.main", "made_up_work:study", "--rows", "8"]}, {"command": "sh"}])
def test_a_command_that_isnt_the_definitions_is_refused(world, change):
    world.d.update(change)
    world.define()
    assert world.go() == 44 and world.store.count("create") == 0


@pytest.mark.parametrize("failures, code", [(0, 0), (2, 0), (3, 45)])
def test_the_definition_is_read_again_if_storage_fails(world, failures, code, capfd):
    left = [failures]

    def hook(op, name, done):
        if op == "get" and name.endswith("definition.json") and not done and left[0]:
            left[0] -= 1
            raise s.Transient("503")
    world.store.hook = hook
    assert world.go() == code and world.slept == [1, 2, 4][:failures]
    if code:
        assert "storage still fails after 3 tries" in capfd.readouterr().out and world.store.count("create") == 0
    else:                                                                    # each try counts as a request of the attempt
        end, = world.store.names("_attempt/end.json")
        assert json.loads(world.store.objects[RESULTS, end])["class_b_ops"] == world.store.count("get")


def test_other_failures_of_storage_keep_their_code(world):
    def hook(op, name, done):
        world.now += dt.timedelta(hours=2)
        raise s.Transient("503")
    world.store.hook = hook
    assert world.go() == 40                                                  # the deadline came between two tries


def test_every_valid_definition_leaves_room_for_the_tries():
    d = definition()
    d["outputs"]["files"], d["inputs"], d["checkpoint"] = ["a"], [], None    # the least there is
    assert attempt.limits.needed(d)["class_b"] == m.READS <= s.TRIES           # finalize.py counts TRIES for an attempt that nothing shows


@pytest.mark.parametrize("name, good", [("services.task.attempt", True), ("scripts.ci_select", True), ("scripts.archive.delete_partner", True), ("scripts.archive.not_there", False), ("jobs.schema.limits", True), ("jobs", False), ("jobs.schema.not_there", False), ("json", False), ("os", False), ("sys", False),
                                        ("numpy.random", False), ("pytest", False), ("no_such_module_at_all.x", False)])
def test_the_work_is_in_our_own_code(world, monkeypatch, name, good):
    monkeypatch.setattr(m, "ROOT", ROOT)
    assert m.ours(name) is good
    if not good:
        assert world.go([f"{name}:x"]) == 44 and world.untouched() and not world.asked


def test_work_at_any_depth_is_found_as_python_finds_it(world, monkeypatch, tmp_path_factory):
    """Modules below 0 to 5 folders, each folder with and without an __init__.py: all 63 layouts, in our code and in a library. Python's own
    import, in a new process, says which file it loads."""
    library, layouts = tmp_path_factory.mktemp("library"), [x for n in range(6) for x in itertools.product("ab", repeat=n)]
    modules = {}
    for at, start in ((world.tmp, "ours_"), (library, "theirs_")):
        for layout in layouts:
            name = start + "".join(layout)
            folder = at
            for i, kind in enumerate(layout):
                folder = folder / f"{name}_{i}"
                folder.mkdir()
                if kind == "a":
                    (folder / "__init__.py").write_text("")
            (folder / f"{name}_study.py").write_text("")
            modules[".".join([*(f"{name}_{i}" for i in range(len(layout))), f"{name}_study"])] = folder / f"{name}_study.py"
    monkeypatch.setattr(sys, "path", [str(world.tmp), str(library), *sys.path])
    importlib.invalidate_caches()
    code = "import importlib, json, sys; sys.path[:0] = sys.argv[1:3]; print(json.dumps({n: importlib.import_module(n).__file__ for n in sys.argv[3].split()}))"
    r = subprocess.run([sys.executable, "-c", code, str(world.tmp), str(library), " ".join(modules)], capture_output=True, text=True, timeout=60, check=True)
    assert {n: Path(f) for n, f in json.loads(r.stdout).items()} == modules and len(modules) == 126
    before = set(sys.modules)
    assert {n: m.ours(n) for n in modules} == {n: n.startswith("ours_") for n in modules} and set(sys.modules) == before


def test_only_the_file_that_python_would_load_counts(world, monkeypatch, tmp_path_factory):
    other = tmp_path_factory.mktemp("library")
    for at, names in ((world.tmp, ("mine", "both")), (other, ("theirs", "both"))):
        (at / "in_two_places").mkdir()
        for x in names:
            (at / "in_two_places" / f"{x}.py").write_text("raise RuntimeError('nothing may be imported')")
    for first, last, both in ((world.tmp, other, True), (other, world.tmp, False)):
        monkeypatch.setattr(sys, "path", [str(first), str(last), *sys.path])
        importlib.invalidate_caches()
        assert [m.ours(f"in_two_places.{x}") for x in ("mine", "theirs", "both")] == [True, False, both]
    assert "in_two_places" not in sys.modules


def test_a_log_share_that_is_too_small_still_has_room_for_the_refusal(world):
    world.d["max_log_bytes"] = attempt.limits.kept_back(world.d)["log_bytes"]
    world.define()
    assert attempt.log_share(world.d) == 0 and world.go() == 41 and world.out.limits == [attempt.limits.LOG_LEAST]


# ---------------------------------------------------------------- the finalization

def facts(world, **more):
    log = b"{}\n"
    world.store.objects[RESULTS, "results/pilot-1/logs/batch.jsonl"] = log
    x = {"project": "strathe-ci", "job_definition_sha256": world.env["STRATHE_DEFINITION_SHA256"], "uv_lock_sha256": "c" * 64, "approval": None,
         "cancellation": None, "logs": [{"path": "logs/batch.jsonl", **s.hashes(log)}], "classes": {f: "B" for f in FILES}, "registry_codes": [],
         "batch": [attempt.limits.batch_events(world.d, []) for _ in range(2)],
         "cost": {"e_usd": "2.10", "w_usd": "8.70", "w_wall_usd": "8.00", "deadline": "2027-01-10T13:15:00Z", "accrued_usd": "1.02", "actual_usd": None}, **more}
    world.store.objects[RESULTS, "results/pilot-1/facts.json"] = attempt.encode(x)


def test_the_same_program_finalizes_the_job(world, monkeypatch, capfd):
    monkeypatch.setattr(m, "finalize", functools.partial(m.finalize, now=lambda: T0 + dt.timedelta(minutes=70)))
    assert world.go() == world.go(BATCH_TASK_INDEX="1") == 0
    facts(world)
    world.now, world.out.limits = T0 + dt.timedelta(seconds=4499), []
    assert world.go([m.FINALIZE]) == 0, capfd.readouterr().out
    assert json.loads(world.store.objects[RESULTS, "results/pilot-1/manifest.json"])["job_id"] == "pilot-1"
    assert world.out.limits == [attempt.limits.FINALIZE_LOG] and "manifest.json names" in capfd.readouterr().out
    assert world.go([m.FINALIZE]) == 0                                       # it is there already
    world.store.objects[RESULTS, "results/pilot-1/NO_MANIFEST.json"] = b"{}"
    assert world.go([m.FINALIZE]) == 44


def test_the_manifest_counts_the_attempts_that_ended_at_their_definition(world, monkeypatch, capfd):
    """Three attempts of each task try three times and leave nothing, and Batch's list has only the last one, which commits."""
    monkeypatch.setattr(m, "finalize", functools.partial(m.finalize, now=lambda: T0 + dt.timedelta(minutes=70)))
    for index in ("0", "1"):
        for _ in range(3):
            world.store.hook = lambda op, name, done: (_ for _ in ()).throw(s.Transient("503"))
            assert world.go(BATCH_TASK_INDEX=index) == 45
        world.store.hook = lambda *_: None
        assert world.go(BATCH_TASK_INDEX=index) == 0
    sent = world.store.count("get")
    events = [{"type": "STATUS_CHANGED", "description": f"Task state is {x}", "eventTime": f"{T0:%Y-%m-%dT%H:%M:%SZ}", "taskState": x} for x in ("ASSIGNED", "RUNNING", "SUCCEEDED")]
    facts(world, batch=[attempt.limits.batch_events(world.d, events)] * 2)
    assert world.go([m.FINALIZE]) == 0, capfd.readouterr().out
    counted = json.loads(world.store.objects[RESULTS, "results/pilot-1/manifest.json"])["requests"]["class_b_ops"]
    kept = 4 * attempt.limits.finalize_requests(world.d)[1] + 14              # four runs of the finalization, and the coordinator's
    assert counted - kept == sent + 6 * (s.TRIES - m.READS)


def test_a_finalization_that_cant_be_made_has_an_exit_code(world, monkeypatch, capfd):
    assert world.go() == 0
    facts(world)
    assert world.go([m.FINALIZE]) == 44 and "finalization: exit 44: task 1 isn't complete" in capfd.readouterr().out
    monkeypatch.setattr(m, "finalize", lambda *_, **__: 1 / 0)
    assert world.go([m.FINALIZE]) == 1 and "ZeroDivisionError" in capfd.readouterr().out


@pytest.mark.parametrize("error, code", [(s.Stop(0, "x"), 1), (s.Stop(43, "x"), 43), (SystemExit(0), 1), (KeyboardInterrupt(), 1), (OSError("x"), 1)])
def test_no_failure_ends_with_0(world, error, code):
    def connect(token):
        raise error
    world.connect = connect
    assert world.go() == world.go([m.FINALIZE]) == code


ALONE = """
import datetime as dt, functools, http.client, sys
port, root, tmp = int(sys.argv.pop(1)), sys.argv.pop(1), sys.argv.pop(1)
sys.path[:0] = [root, root + "/tests/task", tmp]
from pathlib import Path
from services.task import attempt, gcs, main as m, storage as s
gcs._connection = lambda: http.client.HTTPConnection("127.0.0.1", port, timeout=60)
m.ROOT, m.run_task = Path(tmp).resolve(), functools.partial(attempt.run_task, cpu=lambda: "Test CPU @ 2 GHz")
m.main(new=lambda *_: m.Token("ya29.THE-SECRET", s.utcnow() + dt.timedelta(minutes=14)))
"""


def test_a_whole_job_with_the_real_client(world):
    """The program as Batch starts it, once for each task and once for the finalization: its own process, arguments and variables, and gcs.py's
    client, which main() takes by itself. Only the server's address, the token, the CPU's name and the folder of our own code are made up.
    Every eleventh request is answered with an error, a create only after it was carried out."""
    spec = importlib.util.spec_from_file_location("task_test_gcs", Path(__file__).resolve().parent / "test_gcs.py")
    assert spec and spec.loader
    gcs_tests = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gcs_tests)
    assert gcs_tests.TOKEN == SECRET
    (world.tmp / "alone.py").write_text(ALONE, encoding="utf-8")
    world.env["STRATHE_DEADLINE"] = f"{s.utcnow() + dt.timedelta(minutes=10):%Y-%m-%dT%H:%M:%SZ}"
    n, google = [0], gcs_tests.Google(world.store)

    def hook(op, name, done):
        n[0] += not done                                                     # one request; `done` can come for each piece of an answer
        if done and n[0] % 11 == 0:
            raise s.Transient("503")

    def start(*argv, **env):
        r = subprocess.run([sys.executable, str(world.tmp / "alone.py"), str(google.port), str(ROOT), str(world.tmp), *argv], capture_output=True, text=True,
                           timeout=60, env={**os.environ, **world.env, **env, "PYTHONDONTWRITEBYTECODE": "1"})
        assert SECRET not in r.stdout + r.stderr
        return r.returncode, r.stdout + r.stderr
    world.store.hook = hook
    try:
        for index in ("0", "1"):
            code, said = start(*world.argv, BATCH_TASK_INDEX=index)
            assert code == 0 and f"task {index}: exit 0: committed" in said and "the work got ('--rows', '7')" in said, said
        facts(world)
        code, said = start(m.FINALIZE)
        assert code == 0 and "finalization: exit 0: manifest.json names" in said, said
        google.answer = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n"
        code, said = start(m.FINALIZE)
        assert code == s.STORAGE and "Refused: Cloud Storage: 403" in said, said
    finally:
        google.close()
    manifest = json.loads(world.store.objects[RESULTS, "results/pilot-1/manifest.json"])
    assert manifest["job_id"] == "pilot-1" and n[0] > 3 * 11                 # so at least three of them failed
    results = [x["path"] for x in manifest["outputs"] if x["path"].endswith(tuple(FILES))]
    assert sorted(p.split("/")[1] + p.split("/", 4)[4] for p in results) == sorted(i + f for i in "01" for f in FILES)
    for x in manifest["outputs"]:
        assert sha(world.store.objects[RESULTS, "results/pilot-1/" + x["path"]]) == x["sha256"]


# ---------------------------------------------------------------- the token

@pytest.mark.parametrize("argv", [None, [m.FINALIZE]])
def test_without_a_token_nothing_is_computed(world, argv):
    def refused(*_):
        world.asked.append(1)
        raise s.Stop(44, "the coordinator refused: 403")
    world.new = refused
    assert world.go(argv) == 44 and world.untouched() and len(world.asked) == 1 and world.slept == []


@pytest.mark.parametrize("failures", range(9))
def test_the_first_token_is_asked_for_again_for_about_a_minute(world, failures):
    good = world.new

    def new(*a):
        if len(world.asked) < failures:
            world.asked.append(1)
            raise s.Transient("the coordinator doesn't answer: 503")
        return good(*a)
    world.new = new
    assert world.go() == (0 if failures < 7 else 45)
    assert world.slept == [1, 2, 4, 8, 16, 32][:failures] and (failures < 7 or world.untouched())


@pytest.mark.parametrize("minutes", [-1, 0, 0.5, 0.99])
def test_a_token_that_has_ended_or_soon_will_isnt_used(world, minutes):
    world.new = lambda *_: m.Token(SECRET, world.now + dt.timedelta(minutes=minutes))
    assert world.go() == 44 and world.untouched()


def test_a_token_is_renewed_in_time_whatever_happens():
    """20,000 random worlds, seed 5: every request gets a token with at least a minute left, a new one is asked for only in an old one's last
    five minutes, and an answer that doesn't come stops a request only if the old token is about to end."""
    rng, renewed, stopped = random.Random(5), 0, 0
    for _ in range(20000):
        now, tokens_, asked = [T0], {}, []

        def new():
            asked.append(now[0])
            now[0] += dt.timedelta(seconds=rng.choice((0, 0, 1, 30)))        # the answer takes its time
            if rng.random() < 0.3:
                raise s.Transient("x")
            t = m.Token(str(len(asked)), now[0] + dt.timedelta(seconds=rng.choice((840, 839, 400, 300, 61, 60))))
            tokens_[t.value] = t.expires
            return t
        box, last = m.Tokens(new, lambda: now[0]), None
        for _ in range(rng.randrange(1, 9)):
            now[0] += dt.timedelta(seconds=rng.choice((0, 1, 59, 240, 299, 300, 301, 540, 541, 779, 780, 781, 900)))
            before, start = len(asked), now[0]
            left = (tokens_[last] - start).total_seconds() if last else 0
            try:
                value = box.get()
            except s.Transient:
                stopped += 1
                assert left < 300 and (last is None or (tokens_[last] - now[0]).total_seconds() < 60)
                continue
            assert (tokens_[value] - now[0]).total_seconds() >= 60
            assert len(asked) - before == (left < 300)
            renewed += last is not None and value != last
            last = value
    assert renewed > 10000 and stopped > 10000


def test_many_threads_ask_once():
    asked, start = [], threading.Barrier(16)

    def new():
        asked.append(1)
        time.sleep(0.05)
        return m.Token("t", s.utcnow() + dt.timedelta(minutes=14))
    box, got = m.Tokens(new), []

    def one():
        start.wait()
        got.append(box.get())
    threads = [threading.Thread(target=one) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert got == ["t"] * 16 and asked == [1]


def test_a_long_task_goes_on_with_a_new_token(world, monkeypatch):
    seen = []

    def connect(token):
        def hook(op, name, done):
            if not done:
                seen.append(token())
                world.now += dt.timedelta(minutes=3)
        world.store.hook = hook
        return world.store
    world.connect = connect
    assert world.go() == 0
    assert len(world.asked) > 2 and list(dict.fromkeys(seen)) == [f"{SECRET}-{i + 1}" for i in range(len(world.asked))]


# ---------------------------------------------------------------- Google's metadata server and the coordinator

IDENTITY = "eyJhbGci.eyJhdWQi.c2lnbmF0dXJl"
UNTIL = "2027-01-10T12:14:00+00:00"
GOOD = {"service": "strathe-coordinator", "token": SECRET, "expires": UNTIL}


class Servers:
    """Both, on this machine. `answers` holds what each path gives: (status, body, headers)."""

    def __init__(self, monkeypatch):
        self.seen: list = []
        self.answers: dict = {"/identity": (200, IDENTITY.encode(), {}), "/token": (200, json.dumps(GOOD).encode(), {})}
        servers = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                url = urllib.parse.urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                servers.seen.append((self.command, url.path, dict(urllib.parse.parse_qsl(url.query)), dict(self.headers), body))
                status, body, headers = servers.answers[url.path]
                if status is None:                                           # breaks off
                    self.close_connection = True
                    return
                if status == "garbage":
                    self.wfile.write(b"no status line\r\n\r\n")
                    return
                if callable(body):
                    body = body()
                self.send_response(status)
                for h in {"Content-Length": str(len(body)), **headers}.items():
                    self.send_header(*h)
                self.end_headers()
                self.wfile.write(body)
            do_POST = do_GET

            def log_message(self, *_):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        monkeypatch.setattr(m, "METADATA", self.address + "/identity")
        for name in ("http_proxy", "HTTP_PROXY", "https_proxy"):
            monkeypatch.setenv(name, "http://127.0.0.1:9")                   # nobody listens there: a proxy would see our identity

    def ask(self):
        return m.ask(self.address, RESERVATION)


@pytest.fixture
def servers(monkeypatch):
    x = Servers(monkeypatch)
    yield x
    x.server.shutdown()
    x.server.server_close()


def test_the_token_is_asked_for_with_the_vms_identity(servers):
    t = servers.ask()
    assert (t.value, t.expires) == (SECRET, dt.datetime(2027, 1, 10, 12, 14, tzinfo=dt.timezone.utc)) and SECRET not in repr(t)
    (get, _, query, headers, _), (post, _, none, more, body) = servers.seen
    assert (get, query, headers["Metadata-Flavor"]) == ("GET", {"audience": servers.address, "format": "full"}, "Google")
    assert (post, none, json.loads(body)) == ("POST", {}, {"reservation_id": RESERVATION})
    more = {k.lower(): v for k, v in more.items()}
    assert more["authorization"] == more["x-serverless-authorization"] == f"Bearer {IDENTITY}"
    assert "authorization" not in {k.lower() for k in headers}


@pytest.mark.parametrize("path", ["/identity", "/token"])
@pytest.mark.parametrize("status, again", [(301, False), (302, False), (307, False), (400, False), (401, False), (403, False), (404, False), (408, True), (409, False),
                                           (429, True), (500, True), (503, True), (204, False), (None, True)])
def test_what_an_answer_means(servers, path, status, again):
    servers.answers[path] = (status, SECRET.encode() if status not in (204, None) else b"", {"Location": servers.address + "/elsewhere"} if status and 300 < status < 400 else {})
    with pytest.raises(s.Transient if again else s.Stop) as e:
        servers.ask()
    assert SECRET not in repr(e.value) + str(e.value) and IDENTITY not in repr(e.value) + str(e.value)
    assert again or e.value.code == 44
    assert [x[1] for x in servers.seen] == (["/identity"] if path == "/identity" else ["/identity", "/token"])       # no redirect was followed


def test_no_proxy_sees_the_identity(servers):
    """In a new process, because Python reads the proxies when the opener is made."""
    code = "import sys; from services.task import main as m; m.METADATA = sys.argv[1] + '/identity'; print(m.ask(sys.argv[1], 'e' * 32).expires)"
    env = {k: v for k, v in os.environ.items() if k.lower() != "no_proxy"}
    r = subprocess.run([sys.executable, "-c", code, servers.address], cwd=ROOT, env={**env, "http_proxy": "http://127.0.0.1:9"}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip() == UNTIL.replace("T", " "), r.stderr


def test_an_answer_that_takes_too_long(servers, monkeypatch):
    monkeypatch.setattr(m, "TIMEOUT", 0.3)

    def slow():
        time.sleep(1.5)
        return b""
    servers.answers["/token"] = (200, slow, {})
    with pytest.raises(s.Transient, match="the coordinator doesn't answer"):
        servers.ask()


def test_an_answer_that_breaks_off(servers):
    servers.answers["/token"] = (200, json.dumps(GOOD).encode(), {"Content-Length": "5000"})
    with pytest.raises(s.Transient, match="cut short"):
        servers.ask()


def test_an_answer_that_isnt_http(servers):
    servers.answers["/token"] = ("garbage", b"", {})
    with pytest.raises(s.Transient, match="BadStatusLine"):
        servers.ask()


def test_nobody_answers(servers):
    servers.server.shutdown()
    servers.server.server_close()
    with pytest.raises(s.Transient):
        servers.ask()


@pytest.mark.parametrize("body", [b"", b"<html>", b"a.b", b"a.b.c\r\nX: y", b"a.b.c d", b"a.b." + b"x" * m.ANSWER], ids=range(6))
def test_an_identity_of_another_form_goes_nowhere(servers, body):
    servers.answers["/identity"] = (200, body, {})
    with pytest.raises(s.Stop) as e:
        servers.ask()
    assert e.value.code == 44 and len(servers.seen) == 1 and ("too long" in str(e.value)) == (len(body) > m.ANSWER)


@pytest.mark.parametrize("change", [None, [], "x", {"token": None}, {"token": ""}, {"token": "a b"}, {"token": "a\nb"}, {"token": 7}, {"expires": None}, {"expires": "soon"},
                                    {"expires": "2027-01-10T12:14:00"}, {"service": "another"}, {"service": None}, {"token": "x" * m.ANSWER}])
def test_an_answer_of_the_coordinator_in_another_form_is_refused(servers, change):
    servers.answers["/token"] = (200, json.dumps({**GOOD, **change} if isinstance(change, dict) else change).encode(), {})
    with pytest.raises(s.Stop) as e:
        servers.ask()
    assert e.value.code == 44 and SECRET not in str(e.value)


def test_the_interfaces_are_the_coordinators():
    assert tokens.PROGRAM == ("python", *m.PROGRAM) and render.FINALIZE == m.FINALIZE
    assert m.LEAST < m.RENEW < dt.timedelta(seconds=tokens.ASK_FOR) and sum(m.WAITS) == 63


@pytest.mark.parametrize("final", [False, True])
@pytest.mark.parametrize("which", ["definition", "study", "small"])
def test_the_program_takes_what_the_coordinator_gives(which, final):
    """The request that render.py makes for Batch, with test_render.py's jobs: in both projects, with a disk of its own and without."""
    sys.path.insert(0, str(ROOT / "tests" / "coordinator"))
    try:
        import test_render as r
    finally:
        sys.path.pop(0)
    d = {**getattr(r, which)(), "args": [*m.PROGRAM, "made_up_work:study", "--rows", "7"]}
    more = {"project": "strathe-studies", "runner": r.AT["runner"].replace("strathe-ci", "strathe-studies")} if which == "study" else {}
    record = r.reservation(d, **({"state": "SUBMITTED", "job_gone_at": r.START.isoformat()} if final else {}),
                           **({"runner": more["runner"], "approval": {"approver": "a", "time": "t", "build_id": "b"}} if more else {}))
    args = (d, r.RID, record, render.Place(**{**r.AT, **more}), r.PRICES, r.KEEP, final)
    task = render.batch_request(*args)["job"]["taskGroups"][0]["taskSpec"]
    box = task["runnables"][-1]["container"]                                 # a script may come before it, for the disk (T0-11H)
    given = task["environment"]["variables"]
    assert (box["entrypoint"], *box["commands"]) == ("python", *m.PROGRAM, *([m.FINALIZE] if final else ["made_up_work:study", "--rows", "7"]))
    e = m.settings({**given, "STRATHE_GIT_SHA": d["git_sha"]})               # the image gives this one, and Batch the task's index
    assert e["STRATHE_DEFINITION_SHA256"] == sha(attempt.encode(d)[:-1]) and e["STRATHE_JOB_ID"] == d["labels"]["job_id"]
    assert dt.timedelta(0) <= dt.datetime.fromisoformat(record["deadline"]) - e["STRATHE_DEADLINE"] < dt.timedelta(seconds=1)
    assert ("STRATHE_WORK_DIR" in given) == (which != "small")


def test_the_image_says_its_commit():
    assert "STRATHE_GIT_SHA=$GIT_SHA" in (ROOT / "Dockerfile").read_text(encoding="utf-8")


# ---------------------------------------------------------------- how the process ends

DRIVER = """
import datetime as dt, functools, os, subprocess, sys, threading, time
from pathlib import Path
root, tmp = sys.argv[1:3]
sys.path[:0] = [root, root + "/tests/task", tmp]
import pytest, test_main as t
from services.task import attempt, main as m, storage as s
world = t.World(Path(tmp), pytest.MonkeyPatch())
real = functools.partial(s.Deadline, now=lambda: dt.datetime.now(dt.timezone.utc))
m.Deadline = lambda at, kill: real(at, kill=kill)
m.Tokens = m.Tokens.func
m.DRAIN = 1
in_ = lambda seconds: (s.utcnow() + dt.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
world.new = lambda *_: m.Token(t.SECRET, s.utcnow() + dt.timedelta(minutes=14))
world.env["STRATHE_DEADLINE"] = in_(600)
def work(task):
    t.conftest.study(task)
"""
END = """
sys.modules["made_up_work"] = sys.modules["__main__"]
world.argv = ["made_up_work:work"]
world.d["args"] = [*m.PROGRAM, *world.argv]
deadline = world.env["STRATHE_DEADLINE"]
world.define()
world.env["STRATHE_DEADLINE"] = deadline
m.main(globals().get("start", world.argv), world.env, world.connect, world.new, world.slept.append)
print("never reached")
"""


def process(tmp_path, code, timeout=30, **more):
    (tmp_path / "driver.py").write_text(DRIVER + code + END, encoding="utf-8")
    start = time.monotonic()
    r = subprocess.run([sys.executable, str(tmp_path / "driver.py"), str(ROOT), str(tmp_path)], **{"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, **more},
                       timeout=timeout, env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    out = (r.stdout or b"").decode().replace("\r\n", "\n")
    assert SECRET not in out and "never reached" not in out and not r.stderr, r.stderr
    return r.returncode, out, time.monotonic() - start


def test_the_process_ends_with_the_tasks_code_and_all_its_output(tmp_path):
    code, out, _ = process(tmp_path, """
def work(task):
    print("from Python"); print("an error", file=sys.stderr); os.write(1, b"from below\\n")
    t.conftest.study(task)
    sys.stdout.write("without an end")
""")
    assert code == 0 and [x in out for x in ("from Python", "an error", "from below", "without an end", "task 0: exit 0: committed")] == [True] * 5, out
    code, out, _ = process(tmp_path, "def work(task): raise ValueError('the work fails')")
    assert code == 1 and "ValueError: the work fails" in out


def test_the_last_output_is_waited_for(tmp_path):
    """The log is slow, and the last line has no end."""
    code, out, _ = process(tmp_path, """
m.DRAIN, write = 20, m.CutLog.write
m.CutLog.write = lambda self, data: (time.sleep(1), write(self, data))[1]
def run(argv, environ, out, *_):
    out.begin(5000)
    print("a line"); sys.stdout.write("no end")
    return 3
m.run = run
""")
    assert code == 3 and out == "a line\nno end\n"


def test_only_one_thread_ends_the_process(monkeypatch):
    out = m.Output.__new__(m.Output)
    ended: list[int] = []
    out.ending, out.reader = threading.Lock(), threading.Thread()
    monkeypatch.setattr(m, "os", type("NoOs", (), {"_exit": staticmethod(ended.append), "open": staticmethod(lambda *_: 0), "dup2": staticmethod(lambda *_: 0),
                                                 "devnull": "", "O_WRONLY": 0}))
    monkeypatch.setattr(out, "reader", type("Reader", (), {"join": staticmethod(lambda _: None)}))
    out.ending.acquire()                                                     # the guard's thread is at it, with 40
    second = threading.Thread(target=out.finish, args=(0,), daemon=True)
    second.start()
    second.join(0.5)
    assert second.is_alive() and ended == []


def test_the_process_ends_also_if_a_thread_is_left(tmp_path):
    code, out, seconds = process(tmp_path, """
def work(task):
    threading.Thread(target=time.sleep, args=(300,)).start()
    t.conftest.study(task)
""")
    assert code == 0 and seconds < 30 and "exit 0" in out


# What the work does last, the exit code, what the last line says (None: it can't be said), and whether end.json is written.
ENDINGS: dict[str, tuple[str, int, str | None, bool]] = {
    "CancelledError": ("raise asyncio.CancelledError('stopped')", 1, "exit 1: RuntimeError: CancelledError: stopped", True),
    "GeneratorExit": ("raise GeneratorExit", 1, "exit 1: RuntimeError: GeneratorExit", True),
    "an error group": ("raise BaseExceptionGroup('two', [KeyboardInterrupt(), OSError()])", 1, "exit 1: RuntimeError: BaseExceptionGroup", True),
    "a cancelled import": ("(Path(tmp) / 'cancelled.py').write_text('raise GeneratorExit'); import cancelled", 1, "exit 1: RuntimeError: GeneratorExit", True),
    "SystemExit": ("raise SystemExit(0)", 1, "exit 1: SystemExit: 0", True),
    "an error without a text": ("raise Silent", 1, "exit 1: ValueError: no text", False),
    "a text that is no UTF-8": ("raise ValueError('\\udcff')", 1, "exit 1: ValueError: \\udcff", True),
    "stdout closed": ("t.conftest.study(task); sys.stdout.close()", 0, "exit 0: committed", True),
    "both closed": ("t.conftest.study(task); sys.stdout.close(); sys.stderr.close()", 0, "exit 0: committed", True),
    "no streams": ("t.conftest.study(task); sys.stdout = sys.stderr = None", 0, "exit 0: committed", True),
    "another stream": ("t.conftest.study(task); sys.stdout = io.StringIO()", 0, "exit 0: committed", True),
    "stdout closed, then an error": ("sys.stdout.close(); raise ValueError('it fails')", 1, "exit 1: ValueError: it fails", True),
    "descriptor 1 closed": ("t.conftest.study(task); os.close(1)", 0, None, True),
    "both descriptors closed": ("t.conftest.study(task); os.close(1); os.close(2)", 0, None, True),
    "a stream that hangs": ("t.conftest.study(task); sys.stdout = Hangs()", 0, None, True),
}


@pytest.mark.parametrize("ending", ENDINGS)
def test_the_process_ends_whatever_the_work_leaves(tmp_path, ending):
    """A thread is left each time, and the deadline is minutes away: if main() doesn't end the process, nothing does."""
    last, wanted, line, record = ENDINGS[ending]
    code, out, seconds = process(tmp_path, f"""
import asyncio, io
class Silent(ValueError):
    def __str__(self): raise ValueError("no text")
class Hangs(io.StringIO):
    def flush(self): time.sleep(300)
world.store.hook = lambda op, name, done: name.endswith("end.json") and done and (Path(tmp) / "recorded").touch()
def work(task):
    threading.Thread(target=time.sleep, args=(300,)).start()
    print("it works")
    {last}
""")
    assert code == wanted and seconds < 30 and "it works" in out, out
    assert (tmp_path / "recorded").exists() == record and (line is None or line in out), out


def test_an_error_of_any_kind_outside_the_work_ends_the_process(tmp_path):
    for i, name in enumerate(("GeneratorExit()", "Silent()")):
        (tmp_path / str(i)).mkdir()
        code, out, _ = process(tmp_path / str(i), f"""
class Silent(BaseException):
    def __str__(self): raise self
def connect(token):
    threading.Thread(target=time.sleep, args=(300,)).start()
    raise {name}
world.connect = connect
""")
        assert code == 1 and (i or "exit 1: GeneratorExit" in out), out


def test_the_process_ends_also_if_no_thread_can_be_started(tmp_path):
    code, _, _ = process(tmp_path, """
def work(task):
    threading.Thread(target=time.sleep, args=(300,)).start()
    t.conftest.study(task)
def none(self): raise RuntimeError("can't start new thread")
def run(*a):
    code = real_run(*a)
    threading.Thread.start = none
    return code
real_run, m.run = m.run, run
""")
    assert code == 0


def test_the_last_line_comes_after_what_the_work_wrote(monkeypatch, tmp_path):
    r, w = os.pipe()
    before = os.dup(1)
    try:
        os.dup2(w, 1)
        monkeypatch.setattr(sys, "stdout", open(1, "w", closefd=False, encoding="utf-8"))    # with a buffer, as Python's own on a pipe
        print("the work's line")
        m.say("the last line")
    finally:
        os.dup2(before, 1)
        os.close(before)
        os.close(w)
    with open(r, "rb") as f:
        assert f.read().split() == b"the work's line the last line".split()


def test_the_program_says_the_line_before_it_goes_on(monkeypatch):
    seen: list = []

    def slow_write(fd, data):
        time.sleep(0.3)
        seen.append((fd, data))
        return len(data)
    monkeypatch.setattr(m.os, "write", slow_write)
    m.say("a line")
    assert seen == [(1, b"a line\n")]


def test_a_line_that_cant_be_said_is_no_error(monkeypatch):
    """A closed descriptor, and a process that may start no more threads."""
    failed: list = []

    def no_write(fd, data):
        raise OSError("closed")
    monkeypatch.setattr(threading, "excepthook", failed.append)
    monkeypatch.setattr(m.os, "write", no_write)
    m.say("a line")

    def no_thread(self):
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(threading.Thread, "start", no_thread)
    m.say("a line")
    assert failed == []


def test_the_process_ends_also_if_a_stream_is_held(tmp_path):
    """Another thread holds sys.stdout, so that flush() would wait for ever."""
    code, _, seconds = process(tmp_path, """
class Held:
    def __init__(self, real): self.real, self.held = real, False
    def write(self, x): return self.real.write(x)
    def flush(self): time.sleep(300) if self.held else self.real.flush()
    def fileno(self): return 1
sys.stdout = Held(sys.stdout)
def work(task):
    t.conftest.study(task)
end = m.Output.finish
def finish(self, code): sys.stdout.held = True; end(self, code)
m.Output.finish = finish
""")
    assert code == 0 and seconds < 30


def test_the_process_ends_at_the_deadline(tmp_path):
    code, out, seconds = process(tmp_path, """
world.env["STRATHE_DEADLINE"] = in_(5)
def work(task):
    print("it works on"); time.sleep(300)
""")
    assert code == 40 and seconds < 30 and "it works on" in out


def test_a_finalization_that_hangs_ends_at_the_deadline(tmp_path):
    code, _, seconds = process(tmp_path, """
start, m.finalize = [m.FINALIZE], lambda *_, **__: time.sleep(300)
world.env["STRATHE_DEADLINE"] = in_(5)
""")
    assert code == 40 and seconds < 30


def test_the_process_ends_at_the_deadline_while_a_stream_is_held(tmp_path):
    code, _, seconds = process(tmp_path, """
world.env["STRATHE_DEADLINE"] = in_(5)
class Held:
    def __init__(self, real): self.real, self.held = real, False
    def write(self, x): return self.real.write(x)
    def flush(self): time.sleep(300) if self.held else self.real.flush()
    def fileno(self): return 1
sys.stdout = Held(sys.stdout)
def work(task):
    sys.stdout.held = True; time.sleep(300)
""")
    assert code == 40 and seconds < 30


def test_the_process_ends_at_the_deadline_also_before_the_task(tmp_path):
    code, _, seconds = process(tmp_path, """
world.env["STRATHE_DEADLINE"] = in_(4)
world.new = lambda *_: time.sleep(300)
""")
    assert code == 40 and seconds < 30


def test_the_log_is_cut_at_the_tasks_share(tmp_path):
    code, out, _ = process(tmp_path, """
def work(task):
    for i in range(20000): print("line", i)
    t.conftest.study(task)
""")
    share = attempt.log_share(definition())
    assert code == 0 and out.endswith(f"The log is cut here: this process may log {share} bytes.\n") and len(out) < share and "line 5\n" in out


def test_what_is_said_before_the_limit_is_known_isnt_lost(tmp_path):
    code, out, _ = process(tmp_path, """
def connect(token):
    print("early")
    raise s.Stop(44, "no storage")
world.connect = connect
""")
    assert code == 44 and out.splitlines()[0] == "early" and "exit 44: no storage" in out


def test_a_reader_of_the_output_that_goes_away_doesnt_stop_the_task(tmp_path):
    r, w = os.pipe()
    os.close(r)
    try:
        code, _, _ = process(tmp_path, """
def work(task):
    for i in range(3000): print("x" * 100)
    t.conftest.study(task)
""", stdout=w)
    finally:
        os.close(w)
    assert code == 0


@pytest.mark.skipif(os.name == "nt", reason="on Windows a child doesn't get the file descriptors 1 and 2 of its parent")
def test_a_child_process_writes_to_the_same_log_and_cant_hold_the_end(tmp_path):
    code, out, seconds = process(tmp_path, """
def work(task):
    subprocess.Popen(["sh", "-c", "echo from the child; echo its error >&2; sleep 300"])
    time.sleep(1)
    t.conftest.study(task)
""")
    assert code == 0 and seconds < 30 and "from the child" in out and "its error" in out


# ---------------------------------------------------------------- one broken rule at a time

M, A, L, R = "main.py", "attempt.py", "../../jobs/schema/limits.py", "../coordinator/render.py"
BREAKS = [
    (M, 'if e["STRATHE_GIT_SHA"] != e["STRATHE_COMMIT"]:', "if False:", "another_commit"),
    (M, "if not re.fullmatch(form, environ.get(name, \"\"), re.ASCII):", "if not re.match(form, environ.get(name, \"\"), re.ASCII):", "missing_or_malformed"),
    (M, "if not re.fullmatch(form, environ.get(name, \"\"), re.ASCII):", "if name in environ and not re.fullmatch(form, environ[name], re.ASCII):", "missing_or_malformed"),
    (M, 'r"https://[a-z0-9-]+(?:', 'r"https?://[a-z0-9-]+(?:', "missing_or_malformed"),
    (M, "    except ValueError:\n        raise Stop(REFUSED, \"STRATHE_DEADLINE", "    except KeyError:\n        raise Stop(REFUSED, \"STRATHE_DEADLINE", "missing_or_malformed"),
    (M, 'if not re.fullmatch(r"0|[1-9]\\d{0,8}", index, re.ASCII):', 'if not re.fullmatch(r"0|[1-9]\\d{0,8}", index):', "missing_or_malformed"),
    (M, 'if not re.fullmatch(r"0|[1-9]\\d{0,8}", index, re.ASCII):', 'if not re.fullmatch(r"\\d{1,9}", index, re.ASCII):', "missing_or_malformed"),
    (M, "int(index), store=store", "0, store=store", "runs_a_task_with_its_arguments"),
    (M, "if not argv or not re.fullmatch(WORK, argv[0], re.ASCII):", "if not argv or not re.match(WORK, argv[0], re.ASCII):", "unknown_command"),
    (M, "if not argv or not re.fullmatch(WORK, argv[0], re.ASCII):", "if not re.fullmatch(WORK, argv[0], re.ASCII):", "unknown_command"),
    (M, "argv == [FINALIZE]\n        if", "FINALIZE in argv\n        if", "unknown_command"),
    (M, 'if not ours(argv[0].split(":")[0]):', "if False:", "our_own_code"),
    (M, "return origin is not None and Path(origin).resolve().is_relative_to(ROOT)", "return origin is not None", "our_own_code"),
    (M, "return origin is not None and Path(", "return Path(", "our_own_code"),
    (M, "        if spec is None:\n            return False\n", "", "our_own_code"),
    (M, "PathFinder.find_spec(part, path)", "PathFinder.find_spec(part, path and path[:1])", "python_would_load"),
    (M, "PathFinder.find_spec(part, path)", "PathFinder.find_spec(part)", "any_depth"),
    (M, """    for part in module.split("."):
        spec = PathFinder.find_spec(part, path) ""","""    name = ""
    for part in module.split("."):
        name = f"{name}.{part}".strip(".")
        spec = PathFinder.find_spec(name, path) """, "any_depth"),
    (M, "function)(task, *arguments)", "function)(task)", "runs_a_task_with_its_arguments"),
    (M, "        guard.check()\n", "", "past_the_deadline"),
    (M, "        guard.arm()\n", "", "deadline_is_armed|also_before_the_task|finalization_that_hangs"),
    (M, "        guard.arm()\n", "        if not final:\n            guard.arm()\n", "finalization_that_hangs"),
    (M, "deadline=guard, ", "", "between_two_requests"),
    (M, "        guard.disarm()                              ", "        pass                              ", "deadline_is_armed"),
    (M, "    if guard:\n        guard.disarm()\n", "", "deadline_is_armed"),
    (M, 'deadline=Deadline(e["STRATHE_DEADLINE"], kill=out.finish), folder', 'deadline=Deadline(e["STRATHE_DEADLINE"], kill=lambda code: None), folder', "ends_at_the_deadline"),
    (M, "            out.begin(limits.FINALIZE_LOG)", "            out.begin(limits.LOG_LEAST)", "finalizes_the_job"),
    (M, "out.begin(max(log_share(d), limits.LOG_LEAST))", "out.begin(log_share(d))", "too_small_still_has_room"),
    (M, "out.begin(max(log_share(d), limits.LOG_LEAST))", "out.begin(limits.LOG_LEAST)", "runs_a_task_with_its_arguments"),
    (M, 'environ.get("STRATHE_WORK_DIR") or tempfile.gettempdir()', 'environ["STRATHE_WORK_DIR"]', "without_a_disk"),
    (M, 'environ.get("STRATHE_WORK_DIR") or tempfile.gettempdir()', "tempfile.gettempdir()", "runs_a_task_with_its_arguments"),
    (M, "before=before, ", "", "read_again_if_storage_fails"),
    (M, "READS = 3 ", "READS = 4 ", "leaves_room_for_the_tries"),
    (M, "        if stop.code == LIMIT:\n", "        if False:\n", "read_again_if_storage_fails"),
    (M, "        if stop.code == LIMIT:\n", "        if True:\n", "keep_their_code"),
    (M, 'if found != e["STRATHE_DEFINITION_SHA256"]:', "if found is None:", "only_the_reserved_definition"),
    (M, "    except ValueError:\n        found = None", "    except KeyError:\n        found = None", "only_the_reserved_definition"),
    (M, "    except Missing:\n        raise Stop(REFUSED", "    except Missing:\n        raise Stop(STORAGE", "only_the_reserved_definition"),
    (M, 'if (d["command"], d["args"]) != ("python", [*PROGRAM, *argv]):', 'if d["args"] != [*PROGRAM, *argv]:', "isnt_the_definitions"),
    (M, 'if (d["command"], d["args"]) != ("python", [*PROGRAM, *argv]):', 'if (d["command"], d["args"][2:]) != ("python", argv):', "isnt_the_definitions"),
    (M, 'if (d["command"], d["args"]) != ("python", [*PROGRAM, *argv]):', "if False:", "isnt_the_definitions"),
    (M, "code, why = e.code or FAILED, str(e)", "code, why = e.code, str(e)", "ends_with_0"),
    (M, "    except BaseException as e:    ", "    except Exception as e:    ", "ends_with_0"),
    (M, "    except BaseException as e:    ", "    except (Exception, SystemExit, KeyboardInterrupt) as e:    ", "outside_the_work"),
    # the token
    (M, "if self._left() < RENEW:", "if self._left() < LEAST:", "renewed_in_time"),
    (M, "if self._left() < RENEW:", "if self._left() <= RENEW:", "renewed_in_time"),
    (M, "if self._left() < RENEW:", "if self.token is None:", "renewed_in_time"),
    (M, "                    if self._left() < LEAST:\n                        raise\n", "                    raise\n", "renewed_in_time"),
    (M, "                    if self._left() < LEAST:\n                        raise\n", "                    if self.token is None:\n                        raise\n", "renewed_in_time"),
    (M, "            if self.token is None or self._left() < LEAST:\n                raise Stop", "            if False:\n                raise Stop", "soon_will_isnt_used"),
    (M, "        with self.lock:\n            if self._left() < RENEW:", "        if True:\n            if self._left() < RENEW:", "many_threads"),
    (M, "        sleep(wait)\n", "", "about_a_minute"),
    (M, "            if wait is None:\n", "            if False:\n", "about_a_minute"),
    (M, "        _first(tokens, sleep)\n", "", "without_a_token|about_a_minute"),
    (M, "store, job = connect(tokens.get), ", "t = tokens.get(); store, job = connect(lambda: t), ", "long_task_goes_on"),
    (M, "    value: str = field(repr=False)", "    value: str", "asked_for_with_the_vms"),
    # the two servers
    (M, '"format": "full"', '"format": "standard"', "asked_for_with_the_vms"),
    (M, 'headers={"Metadata-Flavor": "Google"}', "headers={}", "asked_for_with_the_vms"),
    (M, '"X-Serverless-Authorization": f"Bearer {me}", ', "", "asked_for_with_the_vms"),
    (M, '{"Authorization": f"Bearer {me}", ', "{", "asked_for_with_the_vms"),
    (M, "urllib.request.ProxyHandler({}), ", "", "no_proxy_sees"),
    (M, "ProxyHandler({}), _NoRedirect)", "ProxyHandler({}))", "what_an_answer_means"),
    (M, "status in (408, 429)", "status == 429", "what_an_answer_means"),
    (M, "status in (408, 429)", "status == 408", "what_an_answer_means"),
    (M, "status >= 500:", "status > 500:", "what_an_answer_means"),
    (M, "if status == 200 and", "if status < 300 and", "what_an_answer_means"),
    (M, "except (OSError, HTTPException) as e:", "except OSError as e:", "isnt_http"),
    (M, "            if r.length and len(body) <= ANSWER:", "            if False:", "breaks_off"),
    (M, "timeout=TIMEOUT", "timeout=None", "takes_too_long"),
    (M, "        e.close()\n", "        e.close()\n        raise Stop(REFUSED, f'{e.headers} {request.headers}')\n", "what_an_answer_means"),
    (M, 'if not re.fullmatch(r"[\\w-]+\\.', 'if not re.match(r"[\\w-]+\\.', "identity_of_another_form"),
    (M, "if status == 200 and len(body) <= ANSWER:", "if status == 200:", "identity_of_another_form"),
    (M, 'a["service"] == "strathe-coordinator" and ', "", "in_another_form"),
    (M, 're.fullmatch(r"[\\x21-\\x7e]+", value)', "value", "in_another_form"),
    (M, " and expires.tzinfo is not None", "", "in_another_form"),
    (M, "    except (ValueError, KeyError, TypeError):", "    except (ValueError, KeyError):", "in_another_form"),
    # the end of the process
    (M, "        out.finish(code)\n", "        sys.exit(code)\n", "thread_is_left"),
    (M, "    finally:                                # also if run()", "    except KeyError:                        # also if run()", "outside_the_work|thread_is_left"),
    (M, "            timer.start()\n", "", "stream_is_held"),
    (M, "        try:\n            timer = threading.Timer(DRAIN, os._exit, (code,))\n            timer.daemon = True\n            timer.start()\n",
        "        timer = threading.Timer(DRAIN, os._exit, (code,))\n        timer.daemon = True\n        timer.start()\n        try:\n", "no_thread_can_be_started"),
    (M, "        except Exception:                   # the work", "        except KeyError:                   # the work", "whatever_the_work_leaves"),
    (M, "        _flush(sys.stdout)\n        data", "        sys.stdout.flush()\n        data", "whatever_the_work_leaves"),
    (M, "        _flush(sys.stdout)\n        data", "        data", "after_what_the_work_wrote"),
    (M, "        writer.join(DRAIN)\n", "        writer.join()\n", "whatever_the_work_leaves"),
    (M, "        writer.join(DRAIN)\n", "", "says_the_line_before_it_goes_on"),
    (M, '"utf-8", "backslashreplace"', '"utf-8"', "whatever_the_work_leaves"),
    (M, "        except OSError:                     # the work", "        except KeyError:                     # the work", "cant_be_said"),
    (M, "    except RuntimeError:                    # no", "    except KeyError:                    # no", "cant_be_said"),
    (M, "        except BaseException as e:\n            raise RuntimeError", "        except KeyError as e:\n            raise RuntimeError", "whatever_the_work_leaves"),
    (M, "        except (Exception, SystemExit, KeyboardInterrupt):  ", "        except Exception:  ", "whatever_the_work_leaves"),
    (M, "threading.Timer(DRAIN, os._exit, (code,))", "threading.Timer(DRAIN, os._exit, (0,))", "ends_at_the_deadline_while_a_stream"),
    (M, "            reader.join(DRAIN)\n", "", "last_output_is_waited_for"),
    (M, "                os.dup2(nothing, n)", "                pass", "last_output_is_waited_for"),
    (M, "        for n in (1, 2):\n            os.dup2(end, n)", "        for n in (1,):\n            os.dup2(end, n)", "all_its_output"),
    (M, "self.reader or self.begin(limits.LOG_LEAST)", "self.reader", "before_the_limit_is_known"),
    (M, "        log.close()\n", "", "last_output_is_waited_for"),
    (M, "            threading.Event().wait() ", "            pass ", "only_one_thread_ends"),
    (M, "        except OSError:                     # nobody", "        except KeyError:                     # nobody", "goes_away"),
    # what the coordinator gives
    (R, '"STRATHE_COMMIT": d["git_sha"], ', "", "coordinator_gives"),
    (R, 'reservation["definition_sha256"],\n', 'reservation["l_watch_s"],\n', "coordinator_gives"),
    (R, "(*PROGRAM, FINALIZE) if", "(*PROGRAM, 'finalize') if", "coordinator_gives"),
    (R, '"%Y-%m-%dT%H:%M:%SZ")', '"%Y-%m-%dT%H:%M:%S+00:00")', "coordinator_gives"),
    # the client for Cloud Storage
    (M, "connect=Storage,", "connect=lambda token: Storage(token()),", "whole_job_with_the_real_client"),
    (M, "connect=Storage,", "connect=None,", "whole_job_with_the_real_client"),
    # the count in the other two files
    (A, '        io.used["class_b"] = before\n', "", "read_again_if_storage_fails"),
    ("finalize.py", "unshown * min(TRIES, share.class_b)", "0", "ended_at_their_definition"),
    (M, "before=before, ", "", "ended_at_their_definition"),
    (L, '"class_b": 1 + max(1', '"class_b": max(1', "leaves_room_for_the_tries"),
]

if __name__ == "__main__":
    import mutations
    mutations.BREAKS, mutations.CONTROL = BREAKS, (M, "import", "import", "test_main")
    sys.exit(mutations.main())
