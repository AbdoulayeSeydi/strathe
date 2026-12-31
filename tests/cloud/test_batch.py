"""T0-11X: services/cloud/batch.py against a stand-in that knows only the calls on Google's pages. No network. It shows that the adapter keeps its
interface, not that Batch behaves as its pages say. BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import copy
import datetime as dt
import json
import random
import re
import sys
import types
from pathlib import Path
from typing import Any, Callable

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from services.coordinator import reservations as rs  # noqa: E402
from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Exists, Missing, Transient  # noqa: E402

SOURCE = (ROOT / "services" / "cloud" / "batch.py").read_text(encoding="utf-8")
CONFIG = json.loads((ROOT / "infra" / "projects" / "config.json").read_text(encoding="utf-8"))
PROJECT, REGION = "strathe-ci", CONFIG["compute_region"]
HOST, AT = "https://batch.googleapis.com/v1/", f"projects/{PROJECT}/locations/{REGION}"
T0 = dt.datetime(2027, 1, 5, 12, tzinfo=dt.timezone.utc)
MIN = dt.timedelta(minutes=1)


def module(source, name="batch_under_test"):
    m = types.ModuleType(name)
    exec(compile(source, f"{name}.py", "exec"), m.__dict__)
    return m


m = module(SOURCE)


class Wrong(BaseException):
    """A request that no page of Google's knows. The adapter catches every Exception, so this isn't one."""


def error(kind, status=None, reason=""):
    e = kind("made up")
    vars(e).update(status=status, reason=reason)
    return e


NO_JOB = error(Missing, 404, "NOT_FOUND")
# What isn't a clear word of Google's: nobody knows from it whether something was done, or is there
UNCLEAR: dict[str, Any] = {"no answer": error(Transient), "503": error(Transient, 503, "UNAVAILABLE"), "a wrong address": error(Missing, 404), "409, no word": error(Exists, 409),
           "refused before it was sent": error(Refused), "a 403 page": error(Refused, 403), "a bug": KeyError("x"), "499": error(Refused, 499, "CANCELLED"),
           "a list": [], "nothing": None, "text": "ok"}


def z(at):
    """A time as Google writes it, with nine digits."""
    return at.strftime("%Y-%m-%dT%H:%M:%S.%f") + "123Z"


class Google:
    """Batch's REST API. `account` is who asks, and may do only what config.json gives its roles. `fail` has answers to give instead."""

    def __init__(self, account=None, page=2):
        self.jobs: dict[tuple, Any] = {}
        self.tasks: dict[tuple, Any] = {}
        self.fail: dict[str, Any] = {}
        self.unreachable: dict[int, Any] = {}
        self.asked: list[tuple] = []
        self.page, self.uids = page, 0
        roles = CONFIG["projects"][PROJECT]["service_accounts"][account]["project_roles"] if account else CONFIG["roles"]
        self.may = {p for r in roles for p in CONFIG["roles"].get(r, [])}

    def add(self, name, state="RUNNING", region=REGION, tasks=(), **more):
        self.uids += 1
        path = f"projects/123456789/locations/{region}/jobs/{name}"
        self.jobs[region, name] = {"name": path, "uid": f"{name[:20]}-{self.uids:08x}", "createTime": z(T0), "updateTime": z(T0), "status": {"state": state}, **more}
        self.tasks[region, name] = [{"name": f"{path}/taskGroups/group0/tasks/{i}", "status": s} for i, s in enumerate(tasks)]
        return self.jobs[region, name]

    def _list(self, field, all_of, query):
        token = query.get("pageToken", "p0")
        if not set(query) <= {"pageSize", "pageToken"} or not 1 <= query["pageSize"] <= 1000 or not re.fullmatch("p[0-9]+", str(token)):
            raise Wrong(query)
        start = int(token[1:])
        out = {field: copy.deepcopy(all_of[start:start + self.page])} if all_of else {}
        if start + self.page < len(all_of):
            out["nextPageToken"] = f"p{start + self.page}"
        return {**out, **self.unreachable.get(start, {})}

    def __call__(self, method, url, query={}, body=None):
        assert url.startswith(HOST)
        path, region = url[len(HOST):], r"([a-z0-9-]+)"
        calls: list[tuple[str, str, str, Callable[..., Any]]] = [
            ("POST", rf"projects/{PROJECT}/locations/{region}/jobs", "batch.jobs.create", self.create),
            ("GET", rf"projects/{PROJECT}/locations/{region}/jobs/([a-z0-9-]+)", "batch.jobs.get", self.get),
            ("GET", rf"projects/{PROJECT}/locations/([a-z0-9-]+)/jobs", "batch.jobs.list", self.list),
            ("POST", rf"projects/{PROJECT}/locations/{region}/jobs/([a-z0-9-]+):cancel", "batch.jobs.delete", self.cancel),
            ("GET", rf"projects/{PROJECT}/locations/{region}/jobs/([a-z0-9-]+)/taskGroups/group0/tasks", "batch.tasks.list", self.list_tasks)]
        for how, pattern, permission, action in calls:
            if how == method and (found := re.fullmatch(pattern, path)):
                self.asked.append((permission, *found.groups()))
                if len(self.asked) > 200:
                    raise Wrong("it goes round")
                if permission not in self.may:
                    raise error(Refused, 403, "PERMISSION_DENIED")
                if permission in self.fail:
                    answer = self.fail[permission]
                    if isinstance(answer, Exception):
                        raise answer
                    return answer(self, *found.groups()) if callable(answer) else answer
                return action(*found.groups(), query, body)
        raise Wrong(f"no page of Google's has {method} {path}")

    def create(self, region, query, body):
        if set(query) != {"jobId"} or not body["taskGroups"]:
            raise Wrong(query)
        if (region, query["jobId"]) in self.jobs:
            raise error(Exists, 409, "ALREADY_EXISTS")
        return copy.deepcopy(self.add(query["jobId"], "QUEUED", region))

    def get(self, region, name, query, body):
        if (region, name) not in self.jobs:
            raise error(Missing, 404, "NOT_FOUND")
        return copy.deepcopy(self.jobs[region, name])

    def list(self, region, query, body):
        return self._list("jobs", [j for (r, _), j in self.jobs.items() if region in ("-", r)], query)

    def list_tasks(self, region, name, query, body):
        self.get(region, name, {}, None)
        return self._list("tasks", self.tasks[region, name], query)

    def cancel(self, region, name, query, body):
        if body != {} or query:
            raise Wrong(query)
        self.get(region, name, {}, None)
        self.jobs[region, name]["status"]["state"] = "CANCELLATION_IN_PROGRESS"
        return {"name": f"{AT}/operations/o1", "metadata": {}}


def batch(g):
    return m.Batch(g, PROJECT, REGION)


def tasks(g):
    return m.Tasks(g, PROJECT, REGION)


def spec(name, **changes):
    return {"parent": AT, "jobId": name, "job": {"taskGroups": [{"taskCount": "1"}], "labels": {"job_id": "x"}}, **changes}


def outcome(f, *args):
    """What it gives, or the exception's name."""
    try:
        return f(*args)
    except Exception as e:
        return type(e).__name__


# ---- the jobs ----

def test_create_and_get():
    g = Google("sa-coordinator-ci")
    uid = batch(g).create("rsv-1", spec("rsv-1"))
    assert uid == g.jobs[REGION, "rsv-1"]["uid"] and batch(g).get("rsv-1") == rs.Job("rsv-1", uid, "QUEUED")
    assert outcome(batch(g).create, "rsv-1", spec("rsv-1")) == "AlreadyExists" and len(g.jobs) == 1
    assert batch(g).get("rsv-2") is None


@pytest.mark.parametrize("status, reason", [(400, "INVALID_ARGUMENT"), (401, "UNAUTHENTICATED"), (403, "PERMISSION_DENIED"), (404, "NOT_FOUND")])
def test_only_a_clear_no_is_rejected(status, reason):
    g = Google()
    g.fail["batch.jobs.create"] = error(Missing if status == 404 else Refused, status, reason)
    assert outcome(batch(g).create, "rsv-1", spec("rsv-1")) == "Rejected"


@pytest.mark.parametrize("why", UNCLEAR)
def test_an_unclear_answer_is_never_a_no(why):
    """After it the job may exist, or its money may still be needed."""
    g = Google()
    g.add("rsv-1", tasks=[{"state": "RUNNING"}])
    for p in g.may:
        g.fail[p] = UNCLEAR[why]
    b, t, job = batch(g), tasks(g), rs.Job("rsv-1", "u", "RUNNING")
    calls = [(b.create, "rsv-9", spec("rsv-9")), (b.get, "rsv-1"), (b.jobs,), (b.cancel, "rsv-1"), (t.events, "rsv-1", 1), (t.attempts, job)]
    assert [outcome(f, *a) for f, *a in calls] == ["Unavailable"] * 6 and len(g.asked) == 6      # and each was asked once


WHOLE = {"name": f"{AT}/jobs/rsv-1", "uid": "rsv-1-abc", "status": {"state": "QUEUED"}}
ODD: list[Any] = [{}, {**WHOLE, "name": f"{AT}/jobs/rsv-2"}, {**WHOLE, "name": f"projects/{PROJECT}/locations/europe-west1/jobs/rsv-1"}, {**WHOLE, "name": "rsv-1"}, {**WHOLE, "name": 5},
       {k: v for k, v in WHOLE.items() if k != "uid"}, {**WHOLE, "uid": ""}, {**WHOLE, "uid": 7}, {**WHOLE, "uid": 'a" OR "'}, {**WHOLE, "status": "QUEUED"},
       {**WHOLE, "status": {"state": 3}}]


@pytest.mark.parametrize("n", range(len(ODD)))
def test_an_answer_about_something_else_is_unknown(n):
    g = Google()
    g.fail |= {"batch.jobs.create": ODD[n], "batch.jobs.get": ODD[n]}
    assert outcome(batch(g).create, "rsv-1", spec("rsv-1")) == outcome(batch(g).get, "rsv-1") == "Unavailable"


def test_a_job_without_a_state_or_with_a_new_one():
    g = Google()
    for i, status in enumerate((None, {}, {"state": "A_NEW_ONE"})):
        g.add(f"rsv-{i}")["status"] = status
    assert [j.state for j in batch(g).jobs()] == ["STATE_UNSPECIFIED"] * 2 + ["A_NEW_ONE"]


@pytest.mark.parametrize("change", [{"jobId": "rsv-2"}, {"parent": f"projects/{PROJECT}/locations/europe-west1"}, {"parent": f"projects/strathe-studies/locations/{REGION}"}])
def test_a_request_for_something_else_is_never_sent(change):
    g = Google()
    assert outcome(batch(g).create, "rsv-1", spec("rsv-1", **change)) == "ValueError" and not g.asked


def test_the_wrong_names_are_never_sent():
    g = Google()
    for name in ("", "../x", "rsv-1/x", "rsv-1:cancel", "RSV", "x/y/z", "rsv-1\n", "us-central1/", "a" * 64):
        assert outcome(batch(g).get, name) == outcome(batch(g).cancel, name) == outcome(tasks(g).events, name, 1) == "Unavailable"
    assert not g.asked
    for project, region in (("a/b", REGION), (PROJECT, "-"), (PROJECT, "us"), ("", REGION)):
        with pytest.raises(ValueError):
            m.Batch(g, project, region)


@pytest.mark.parametrize("n", [0, 1, 2, 3, 7])
def test_all_pages_and_all_regions(n):
    g = Google("sa-watchdog")
    regions = [REGION, "europe-west1"]
    for i in range(n):
        g.add(f"rsv-{i}", region=regions[i % 2])
    found = batch(g).jobs()
    assert [j.name for j in found] == [f"rsv-{i}" if i % 2 == 0 else f"europe-west1/rsv-{i}" for i in range(n)]
    assert [j.uid for j in found] == [x["uid"] for x in g.jobs.values()] and {x[1] for x in g.asked} == {"-"}


def test_a_job_elsewhere_never_stands_for_ours():
    """The same name in two regions: only the one that was named is cancelled."""
    g = Google("sa-watchdog")
    g.add("rsv-1"), g.add("rsv-1", region="europe-west1")
    batch(g).cancel(batch(g).jobs()[1].name)
    assert [j["status"]["state"] for j in g.jobs.values()] == ["RUNNING", "CANCELLATION_IN_PROGRESS"]
    assert batch(g).get("europe-west1/rsv-1").uid == g.jobs["europe-west1", "rsv-1"]["uid"]
    batch(g).cancel("rsv-1")
    assert g.jobs[REGION, "rsv-1"]["status"]["state"] == "CANCELLATION_IN_PROGRESS"


@pytest.mark.parametrize("start", [0, 2, 4])
@pytest.mark.parametrize("what", [{"unreachable": ["projects/1/locations/us-east4"]}, {"nextPageToken": "p0"}, {"nextPageToken": 5}, {"jobs": 5, "tasks": 5}, {"jobs": [1], "tasks": [1]}])
def test_a_list_with_a_missing_part_is_no_list(start, what):
    g = Google()
    for i in range(5):
        g.add(f"rsv-{i}", tasks=[{"state": "PENDING"}] * 5)
    assert len(batch(g).jobs()) == 5 and tasks(g).events("rsv-0", 5) == [[]] * 5
    g.unreachable = {start: what}
    if what.get("nextPageToken") == "p0":                   # at the first one the stand-in goes round, at the others back
        g.unreachable[0] = {"nextPageToken": "p2"} if start else {"nextPageToken": "p0"}
    assert outcome(batch(g).jobs) == outcome(tasks(g).events, "rsv-0", 5) == "Unavailable"


def test_a_cancellation_that_failed():
    g = Google()
    assert outcome(batch(g).cancel, "rsv-1") == "Unavailable"             # there is no such job
    g.add("rsv-1")
    g.fail["batch.jobs.delete"] = {"name": "o", "done": True, "error": {"code": 9}}
    assert outcome(batch(g).cancel, "rsv-1") == "Unavailable"


@pytest.mark.parametrize("account", ["sa-coordinator-ci", "sa-watchdog"])
def test_no_call_needs_a_right_that_the_account_lacks(account):
    g = Google(account)
    g.add("rsv-1", "SUCCEEDED", tasks=[{"state": "RUNNING"}])
    batch(g).get("rsv-1"), tasks(g).events("rsv-1", 1), tasks(g).attempts(rs.Job("rsv-1", "u", "SUCCEEDED"))
    if account == "sa-watchdog":
        batch(g).jobs(), batch(g).cancel("rsv-1")
        assert outcome(batch(g).create, "rsv-2", spec("rsv-2")) == "Rejected"
    else:
        batch(g).create("rsv-2", spec("rsv-2"))
        assert outcome(batch(g).jobs) == outcome(batch(g).cancel, "rsv-1") == "Unavailable"
    theirs = CONFIG["projects"]["strathe-studies"]["service_accounts"]["sa-coordinator-studies" if account == "sa-coordinator-ci" else account]
    assert set(CONFIG["projects"][PROJECT]["service_accounts"][account]["project_roles"]) <= set(theirs["project_roles"])      # the same there


# ---- the tasks ----

def event(state, minute, **more):
    return {"type": "STATUS_CHANGED", "description": f"Task state is updated to {state}", "eventTime": z(T0 + minute * MIN), "taskState": state, **more}


def run(*steps, state=None):
    return {"state": state or (steps[-1][0] if steps else "PENDING"), "statusEvents": [event(*x) for x in steps]}


def spans(*pairs):
    return [m.Attempt(T0 + a * MIN, None if b is None else T0 + b * MIN) for a, b in pairs]


def test_events_come_unchanged_in_the_order_of_the_tasks():
    g = Google("sa-coordinator-ci")
    status = [run(("PENDING", 0), ("RUNNING", i), ("FAILED", i + 1)) for i in range(12)]
    status[3] = {"state": "PENDING"}
    status[4]["statusEvents"][2]["taskExecution"] = {"exitCode": 75}
    g.add("rsv-1", tasks=status)
    g.tasks[REGION, "rsv-1"].reverse()                      # no page promises an order
    assert tasks(g).events("rsv-1", 13) == [s.get("statusEvents", []) for s in status] + [[]]
    assert outcome(tasks(g).events, "rsv-1", 11) == "Unavailable"


@pytest.mark.parametrize("name", ["", None, "group0/tasks/0", f"{AT}/jobs/rsv-2/taskGroups/group0/tasks/0", f"{AT}/jobs/rsv-1/taskGroups/group1/tasks/0",
                                  f"{AT}/jobs/rsv-1/taskGroups/group0/tasks/00", f"{AT}/jobs/rsv-1/taskGroups/group0/tasks/-1", f"{AT}/jobs/rsv-1/taskGroups/group0/tasks/1"])
def test_a_task_that_isnt_clear(name):
    g = Google()
    g.add("rsv-1", tasks=[run(), run()])
    assert tasks(g).events("rsv-1", 2) == [[], []]
    g.tasks[REGION, "rsv-1"][0]["name"] = name
    assert outcome(tasks(g).events, "rsv-1", 2) == "Unavailable"


CASES: dict[str, tuple[dict, list]] = {
    "waits": (run(("PENDING", 0)), []),
    "assigned": (run(("PENDING", 0), ("ASSIGNED", 1)), []),
    "runs": (run(("PENDING", 0), ("ASSIGNED", 1), ("RUNNING", 2)), [(2, None)]),
    "succeeded": (run(("RUNNING", 2), ("SUCCEEDED", 5)), [(2, 5)]),
    "a retry": (run(("RUNNING", 2), ("FAILED", 5), ("PENDING", 5), ("RUNNING", 7), ("SUCCEEDED", 9)), [(2, 5), (7, 9)]),
    "a lost VM without a record": (run(("RUNNING", 2), ("RUNNING", 7), ("SUCCEEDED", 9)), [(2, 7), (7, 9)]),
    "lost, then waits": (run(("RUNNING", 2), ("PENDING", 4), ("ASSIGNED", 5), ("RUNNING", 7)), [(2, 7), (7, None)]),
    "failed before it ran": (run(("ASSIGNED", 1), ("FAILED", 4)), [(1, 4)]),
    "failed without a VM": (run(("PENDING", 1), ("FAILED", 4)), [(0, 4)]),
    "a second try fails before it runs": (run(("ASSIGNED", 1), ("RUNNING", 2), ("FAILED", 3), ("ASSIGNED", 4), ("FAILED", 6)), [(2, 3), (4, 6)]),
    "two ends, one start": (run(("ASSIGNED", 1), ("RUNNING", 2), ("FAILED", 3), ("PENDING", 4), ("FAILED", 6)), [(2, 3), (3, 6)]),
    "only an end": (run(("SUCCEEDED", 5)), [(0, 5)]),
    "an end before the job's creation": (run(("FAILED", -1)), [(-1, -1)]),
    "never executed": (run(("UNEXECUTED", 3)), []),
    "events in disorder": (run(("SUCCEEDED", 9), ("RUNNING", 7), ("FAILED", 5), ("RUNNING", 2), state="SUCCEEDED"), [(2, 5), (7, 9)]),
    "at the same moment": (run(("RUNNING", 2), ("FAILED", 2), ("RUNNING", 2), ("FAILED", 2)), [(2, 2), (2, 2)]),
    "runs, but no event says so": (run(("ASSIGNED", 3), state="RUNNING"), [(3, None)]),
    "runs again, but no event says so": (run(("RUNNING", 1), ("FAILED", 3), state="RUNNING"), [(1, 3), (3, None)]),
    "runs, without any event": ({"state": "RUNNING"}, [(0, None)]),
    "an event without a state": ({"state": "RUNNING", "statusEvents": [{"type": "x", "description": "no time"}, event("RUNNING", 2)]}, [(2, None)])}


@pytest.mark.parametrize("case", CASES)
def test_attempts(case):
    status, expected = CASES[case]
    g = Google("sa-watchdog")
    x = g.add("rsv-1", tasks=[status])
    assert tasks(g).attempts(rs.Job("rsv-1", x["uid"], "RUNNING")) == spans(*expected)


def test_an_attempt_that_is_open_after_the_jobs_end():
    """Nothing runs any more, so it ended by the job's newest event, whatever the time is now."""
    g = Google("sa-coordinator-ci")
    x = g.add("rsv-1", "CANCELLED", tasks=[run(("RUNNING", 2)), run(("RUNNING", 30))], updateTime=z(T0 + 50 * MIN))
    job = rs.Job("rsv-1", x["uid"], "CANCELLED")
    x["status"]["statusEvents"] = [event("x", 20), event("x", 10)]
    assert tasks(g).attempts(job) == spans((2, 20), (30, 30))
    x["status"]["statusEvents"] = []
    assert tasks(g).attempts(job) == spans((2, 50), (30, 50))
    assert tasks(g).attempts(rs.Job("rsv-1", x["uid"], "CANCELLATION_IN_PROGRESS")) == spans((2, None), (30, None))
    g.asked.clear()
    g.tasks[REGION, "rsv-1"] = []
    assert tasks(g).attempts(job) == [] and [x[0] for x in g.asked] == ["batch.tasks.list"]


BAD_TIMES: list[Any] = [None, "", "yesterday", 5, "2027-01-05T12:00:00"]


@pytest.mark.parametrize("n", range(len(BAD_TIMES)))
def test_a_time_that_cant_be_read_is_unknown(n):
    g = Google()
    x = g.add("rsv-1", "FAILED", tasks=[run(("RUNNING", 2))], updateTime=BAD_TIMES[n])
    assert outcome(tasks(g).attempts, rs.Job("rsv-1", "u", "FAILED")) == "Unavailable"
    x.update(updateTime=z(T0), createTime=BAD_TIMES[n])
    assert tasks(g).attempts(rs.Job("rsv-1", "u", "FAILED")) == spans((2, 2))
    g.tasks[REGION, "rsv-1"][0]["status"] = {"state": "RUNNING"}
    assert outcome(tasks(g).attempts, rs.Job("rsv-1", "u", "RUNNING")) == "Unavailable"
    g.tasks[REGION, "rsv-1"][0]["status"] = {"state": "RUNNING", "statusEvents": [{"taskState": "RUNNING", "eventTime": BAD_TIMES[n]}]}
    assert outcome(tasks(g).attempts, rs.Job("rsv-1", "u", "RUNNING")) == "Unavailable"
    g.tasks[REGION, "rsv-1"][0]["status"] = {"state": "RUNNING", "statusEvents": "x"}
    assert outcome(tasks(g).attempts, rs.Job("rsv-1", "u", "RUNNING")) == "Unavailable"


def history(rng):
    """(TaskStatus, the true attempts, whether each is on record): one task's life, in seconds. Batch forgets some starts, some
    ends, or whole attempts."""
    at, steps = 0, [("PENDING", 0)]
    true: list[tuple] = []
    for _ in range(rng.randint(0, 4)):
        assigned = at + rng.randint(1, 90)
        started = assigned + rng.randint(0, 60)
        ended = started + rng.randint(0, 3000)
        at = ended + rng.randint(0, 100)
        begin, end = rng.random() < 0.8, rng.random() < 0.8
        true.append((started, ended, begin, end))
        steps += [("ASSIGNED", assigned), ("RUNNING", started)] * begin + [("FAILED", ended)] * end
    if true and rng.random() < 0.3:                         # the last one still runs
        started, _, begin, end = true[-1]
        true[-1] = (started, None, begin, False)
        steps = steps[:-1] if end else steps
    status = {"state": "RUNNING" if true and true[-1][1] is None else steps[-1][0], "statusEvents": [event(s, sec / 60) for s, sec in steps]}
    rng.shuffle(status["statusEvents"]) if len({s[1] for s in steps}) == len(steps) else None
    return status, true


def test_random_histories_are_never_counted_short():
    """Whatever has an event is counted in full, exactly if its end has one too, and never twice at the same moment."""
    whole = 0
    for seed in range(1500):
        status, true = history(random.Random(seed))
        g = Google()
        g.add("rsv-1", tasks=[status])
        got = [((a.started - T0).total_seconds(), a.ended and (a.ended - T0).total_seconds()) for a in tasks(g).attempts(rs.Job("rsv-1", "u", "RUNNING"))]
        for started, ended, begin, end in true:
            if begin or end:
                assert any(s <= started and (e is None or ended is not None and e >= ended) for s, e in got), seed
                assert not begin or any(s == started for s, _ in got), seed
                assert not end or any(e == ended for _, e in got), seed
        if all(begin and (end or ended is None) for _, ended, begin, end in true):
            whole += 1
            assert got == [(s, e) for s, e, *_ in true], seed
        assert all(e is not None and e <= s for (_, e), (s, _) in zip(got, got[1:])), seed
    assert whole > 300                                      # these have to be exact


# ---- each rule is needed ----

def unclear(why):
    return lambda: test_an_unclear_answer_is_never_a_no(why)


def attempt(case):
    return lambda: test_attempts(case)


def missing(start, what):
    return lambda: test_a_list_with_a_missing_part_is_no_list(start, what)


def odd(n):
    return lambda: test_an_answer_about_something_else_is_unknown(n)


def task_name(name):
    return lambda: test_a_task_that_isnt_clear(name)


def right(account):
    return lambda: test_no_call_needs_a_right_that_the_account_lacks(account)


BREAKS: list[tuple[str, str, Callable[[], Any]]] = [
    ('token = page.get("nextPageToken") or None', "token = None", lambda: test_all_pages_and_all_regions(7)),
    (" or token in seen", "", missing(2, {"nextPageToken": "p0"})), ("if not isinstance(token, str) or", "if", missing(2, {"nextPageToken": 5})),
    ("    if not isinstance(found, list) or not all(isinstance(x, dict) for x in found):", "    if not all(isinstance(x, dict) for x in found):", missing(0, {"jobs": 5, "tasks": 5})),
    (" or not all(isinstance(x, dict) for x in found)", "", missing(0, {"jobs": [1], "tasks": [1]})),
    ("at is None or at.tzinfo is None", "at is None", lambda: test_a_time_that_cant_be_read_is_unknown(4)),
    ('rf"(?:([a-z]+-[a-z]+[0-9]+)/)?({NAME})", name)', 'rf"(?:([a-z]+-[a-z]+[0-9]+)/)?(.+)", name)', test_the_wrong_names_are_never_sent),
    ("{m[1] or self.region}", "{self.region}", test_a_job_elsewhere_never_stands_for_ours),
    ("""        except Exception as e:
            raise Unavailable(f"{what}: {type(e)""", """        except Transient as e:
            raise Unavailable(f"{what}: {type(e)""", unclear("a bug")),
    ("        if not isinstance(answer, dict):\n            raise Unavailable(f\"{what}: the answer", "        if answer is None:\n            raise Unavailable(f\"{what}: the answer", unclear("text")),
    ('                if page.get("unreachable"):', "                if False:", missing(4, {"unreachable": ["projects/1/locations/us-east4"]})),
    ("except (Missing, ValueError) as e:", "except ValueError as e:", unclear("a wrong address")),
    (" or not isinstance(uid, str) or not re.fullmatch(r\"[A-Za-z0-9_-]{1,128}\", uid)", " or not isinstance(uid, str)", odd(8)),
    ("or not isinstance(state, str)", "", odd(10)), ('"STATE_UNSPECIFIED")', '"QUEUED")', test_a_job_without_a_state_or_with_a_new_one),
    ('place[2] if place[1] == self.region else f"{place[1]}/{place[2]}"', "place[2]", test_a_job_elsewhere_never_stands_for_ours),
    ('            if _reason(e) != "NOT_FOUND":', "            if False:", unclear("a wrong address")), ("        if self._job(x).name != name:", "        if False:", odd(1)),
    ('spec["jobId"] != name or ', "", lambda: test_a_request_for_something_else_is_never_sent({"jobId": "rsv-2"})),
    (' or spec["parent"] != self._at + self.region', "", lambda: test_a_request_for_something_else_is_never_sent({"parent": f"projects/strathe-studies/locations/{REGION}"})),
    ('            if _reason(e) == "ALREADY_EXISTS":', "            if True:", unclear("409, no word")), ('            if _reason(e) == "ALREADY_EXISTS":', "            if False:", test_create_and_get),
    (' in (400, 401, 403, 404) and _reason(e):', " in (400, 401, 403, 404):", unclear("a 403 page")), (' in (400, 401, 403, 404) and _reason(e):', " and _reason(e):", unclear("499")),
    ("in (400, 401, 403, 404)", "in (400, 401, 403)", lambda: test_only_a_clear_no_is_rejected(404, "NOT_FOUND")),
    ("in (400, 401, 403, 404)", "in (401, 403, 404)", lambda: test_only_a_clear_no_is_rejected(400, "INVALID_ARGUMENT")),
    ("""        except Exception as e:
            raise Unavailable(f"creating {name}: {type(e)""", """        except Transient as e:
            raise Unavailable(f"creating {name}: {type(e)""", unclear("a bug")),
    ("(job := self._job(made)).name != name", "not (job := self._job(made))", odd(1)),
    ('f"{HOST}{self._at}-/jobs"', 'f"{HOST}{self._at}{self.region}/jobs"', lambda: test_all_pages_and_all_regions(2)),
    ('        if started.get("error"):', "        if False:", test_a_cancellation_that_failed),
    ("""        except Missing as e:
            raise Unavailable(f"cancelling {name}: there""", """        except KeyError as e:
            raise Unavailable(f"cancelling {name}: there""", test_a_cancellation_that_failed),
    ("""if job.endswith(f"/jobs/{name.split('/')[-1]}") else None""", "", task_name(f"{AT}/jobs/rsv-2/taskGroups/group0/tasks/0")),
    ('r"(0|[1-9][0-9]*)", index', 'r"([0-9]+)", index', task_name(f"{AT}/jobs/rsv-1/taskGroups/group0/tasks/00")),
    (" or out.setdefault(int(m[1]), status) is not status", " or out.update({int(m[1]): status})", task_name(f"{AT}/jobs/rsv-1/taskGroups/group0/tasks/1")),
    ("        if any(i >= task_count for i in found):", "        if False:", test_events_come_unchanged_in_the_order_of_the_tasks),
    ('return [items(found.get(i, {}), "statusEvents") for i in range(task_count)]', 'return [items(found[i], "statusEvents") for i in found]', test_events_come_unchanged_in_the_order_of_the_tasks),
    ("for i in sorted(found):", "for i in reversed(sorted(found)):", test_an_attempt_that_is_open_after_the_jobs_end),
    ("if ended is None and job.state in FINAL:", "if False:", test_an_attempt_that_is_open_after_the_jobs_end),
    ("if ended is None and job.state in FINAL:", "if ended is None:", test_an_attempt_that_is_open_after_the_jobs_end),
    ("                        ended = max(started, ended)\n", "", test_an_attempt_that_is_open_after_the_jobs_end),
    ('ended = max([instant(e["eventTime"])', 'ended = min([instant(e["eventTime"])', test_an_attempt_that_is_open_after_the_jobs_end),
    ("        steps.sort(key=lambda x: x[0])", "        pass", attempt("events in disorder")), ("steps.sort(key=lambda x: x[0])", "steps.sort()", attempt("at the same moment")),
    ("                if running:   ", "                if False:   ", attempt("a lost VM without a record")),
    ("running or assigned or last or", "running or last or", attempt("failed before it ran")), ("running or assigned or last or", "assigned or running or last or", attempt("a second try fails before it runs")),
    ("running or assigned or last or", "running or assigned or", attempt("two ends, one start")), ("last or min(created(), at)", "last or at", attempt("only an end")),
    ("min(created(), at)", "created()", attempt("an end before the job's creation")), ("last or min(created(), at)", "last or at", test_random_histories_are_never_counted_short),
    ("running, assigned, last = None, None, at", "running, last = None, at", attempt("two ends, one start")),
    ("running, assigned, last = None, None, at", "assigned, last = None, at", attempt("succeeded")),
    ('if running is None and status.get("state") == "RUNNING":', "if False:", attempt("runs, but no event says so")),
    ("steps[-1][0] if steps else created()", "created()", attempt("runs, but no event says so")), ('ENDS = ("SUCCEEDED", "FAILED")', 'ENDS = ("SUCCEEDED",)', attempt("a retry")),
    ('if e.get("taskState")]', "]", attempt("an event without a state")), ("return out + ([(running, None)] if running else [])", "return out", attempt("runs")),
]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, test = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in batch.py {SOURCE.count(old)} times"
    test()                                                  # passes on the real code
    monkeypatch.setitem(globals(), "m", module(SOURCE.replace(old, new).replace("import Exists, Missing", "import Exists, Missing, Transient")))
    try:
        test()
    except NameError:                                       # the break itself is wrong, so it shows nothing
        raise
    except (Exception, Wrong, pytest.fail.Exception):
        return
    pytest.fail(f"nobody notices {new!r}")
