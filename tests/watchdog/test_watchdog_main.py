"""T0-12C: the watchdog as a program (plan section 2c, A-048, A-103). The rules are the real ones, in the world of test_watchdog.py. Monitoring is a
stand-in that takes only what Google's pages allow, so this doesn't show how Google really behaves: no P-check is claimed. BREAKS, at the end,
breaks each rule on purpose and checks that its test notices."""
import ast
import datetime as dt
import importlib.util
import json
import random
import signal
import subprocess
import sys
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace as Bag
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]


def _load(name, path) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    assert spec and spec.loader
    found = importlib.util.module_from_spec(spec)
    sys.modules[name] = found
    spec.loader.exec_module(found)
    return found


theirs = _load("watchdog_standins", "tests/watchdog/test_watchdog.py")
google, fire = _load("watchdog_compute", "tests/cloud/test_compute.py"), _load("watchdog_firestore", "tests/cloud/test_firestore.py")
from services.cloud import call  # noqa: E402
from services.coordinator import cost, service  # noqa: E402
from services.coordinator import reservations as rs  # noqa: E402
from services.task.gcs import Refused as GoogleRefused  # noqa: E402
from services.task.storage import Transient  # noqa: E402
from services.watchdog import watchdog as w  # noqa: E402

FILE = ROOT / "services" / "watchdog" / "main.py"
SOURCE = FILE.read_text(encoding="utf-8")
CONFIG = json.loads((ROOT / "infra" / "projects" / "config.json").read_text(encoding="utf-8"))
MIN, HOUR, START, LIFE = theirs.MIN, theirs.HOUR, theirs.START, theirs.LIFE
PROJECTS = ("strathe-ci", "strathe-studies")
BEAT, TROUBLE = "custom.googleapis.com/strathe/watchdog_heartbeat", "custom.googleapis.com/strathe/watchdog_alerts"
AHEAD = dt.timedelta(seconds=7)                         # by which Firestore's clock differs from ours here


def module(source):
    m: Any = types.ModuleType("main_under_test")
    sys.modules["main_under_test"] = m                  # a dataclass looks its module up
    exec(compile(source, "main_under_test.py", "exec"), m.__dict__)
    return m


v: Any = module(SOURCE)


class Wrong(BaseException):
    """A request that Google's pages don't allow. Nothing here catches it by mistake."""


class Monitoring:
    """projects.timeSeries.create, as its page and those on user-defined metrics and quotas say (31 Dec 2026)."""
    def __init__(self, world, project):
        self.world, self.project, self.points, self.last = world, project, [], {}
        self.asked = 0
        self.fault = lambda n, kinds: None              # raises, or gives another answer, for the n-th request
        account = CONFIG["projects"][project]["service_accounts"]["sa-watchdog"]
        allowed = {p for role in account["project_roles"] for p in CONFIG["roles"][role]}
        assert "monitoring.timeSeries.create" in allowed

    def ask(self, method, url, query={}, body=None):
        self.asked += 1
        series = body["timeSeries"]
        if (method, url, query, set(body)) != ("POST", f"https://monitoring.googleapis.com/v3/projects/{self.project}/timeSeries", {}, {"timeSeries"}):
            raise Wrong(url)
        json.dumps(body, allow_nan=False)
        if not 1 <= len(series) <= 200:
            raise Wrong("time series in one request")
        now, new = self.world.now, []
        for x in series:
            (point,) = x["points"]
            if set(x) != {"metric", "resource", "metricKind", "valueType", "points"} or (x["metricKind"], x["valueType"]) != ("GAUGE", "INT64") \
                    or x["resource"] != {"type": "global", "labels": {"project_id": self.project}} or set(point) != {"interval", "value"} \
                    or point["value"] != {"int64Value": "1"} or set(point["interval"]) != {"endTime"}:
                raise Wrong("the form of a time series")
            if not all(isinstance(k, str) and isinstance(t, str) and t.isascii() and 0 < len(t) <= 1024 for k, t in x["metric"]["labels"].items()):
                raise Wrong("a label")
            end = dt.datetime.fromisoformat(point["interval"]["endTime"])
            if not point["interval"]["endTime"].endswith("Z") or not now - 25 * HOUR <= end <= now + 5 * MIN:
                raise Wrong("the time of a point")
            new.append(((x["metric"]["type"], *sorted(x["metric"]["labels"].items())), end))
        if len({k for k, _ in new}) < len(new):
            raise Wrong("a time series twice in one request")
        fault = self.fault(self.asked, {k[0] for k, _ in new})
        for k, end in new:
            if k in self.last and end - self.last[k] < dt.timedelta(seconds=5):
                raise Wrong("a time series more often than every 5 seconds")
            self.last[k] = end
            self.points.append(k)
            self.world.story.append(("point", k[0]))
        return {} if fault is None else fault

    def beats(self):
        return sum(k == (BEAT,) for k in self.points)

    def troubles(self):
        return [k[1][1] for k in self.points if k[0] == TROUBLE]


TheirWorld: Any = theirs.World


class World(TheirWorld):
    settings: rs.Settings

    def __init__(self, project="strathe-studies", **options):
        super().__init__(**options)
        self.story: list = []
        runners = tuple(x.replace(self.settings.project, project) for x in self.settings.runners)
        self.settings = theirs.dataclasses.replace(self.settings, project=project, runners=runners)
        self.monitoring = Monitoring(self, project)
        self.store.clock = lambda: self.now + AHEAD
        self.config = Bag(settings=self.settings, prices=theirs.PRICES)
        self.cloud = Bag(ask=self.monitoring.ask, store=self.store, batch=self.batch, attempts=self.attempts, compute=self.compute)
        cancel, run = self.batch.cancel, self.store.run

        def cancelling(name):
            cancel(name)
            self.story.append(("cancelled", name))
        self.batch.cancel = cancelling
        self.beat_fails = False

        def running(change):
            had = self.store.docs.get(rs.HEARTBEAT)
            out = run(change)
            if self.store.docs.get(rs.HEARTBEAT) is not had:
                self.story.append(("document", None))
            return out

        def failing(change):
            """Firestore gives up at the commit of the heartbeat."""
            def watched(tx):
                out = change(tx)
                if self.beat_fails and rs.HEARTBEAT in tx.written:
                    raise Transient("no answer")
                return out
            return running(watched)
        self.store.run = failing

    def once(self, after=dt.timedelta(0), **options):
        self.now += after
        self.monitoring.points.clear()
        self.story.clear()
        self.store.docs.pop(rs.HEARTBEAT, None)
        return v.once(self.config, w.Options(**options), self.cloud, self.clock)

    def document(self):
        return self.store.docs.get(rs.HEARTBEAT)


@pytest.fixture
def world():
    return World()


@pytest.fixture
def log(capsys):
    def lines():
        return [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    return lines


def silent(world):
    return world.monitoring.beats() == 0 and world.document() is None


# ---------------------------------------------------------------- 1. the heartbeat

def test_a_complete_run_writes_both_heartbeats_with_firestores_time(world, log):
    name = world.start("a")
    for _ in range(3):
        assert world.once(5 * MIN) is True
        assert world.monitoring.beats() == 1 and world.monitoring.troubles() == []
        assert world.document() == {"at": (world.now + AHEAD).isoformat()}                      # not our own clock's
        assert world.story == [("point", BEAT), ("document", None)] and world.batch.cancelled == []
        (line,) = log()
        assert line["severity"] == "INFO" and line["problems"] == []
    assert world.batch.all[name]


def test_the_coordinator_takes_the_document(world):
    """reservations.py's own reading of it, at both ends of the 15 minutes."""
    assert world.once()
    at = dt.datetime.fromisoformat(world.document()["at"])

    def why(now):
        return rs._heartbeat(Bag(get={rs.HEARTBEAT: world.document()}.get, time=lambda: now))
    assert why(at) is None and why(at + rs.STALE) is None
    assert "more than 15 minutes" in why(at + rs.STALE + dt.timedelta(microseconds=1)) and "future" in why(at - dt.timedelta(microseconds=1))


@pytest.mark.parametrize("what", ("batch", "compute", "attempts", "store"))
def test_an_incomplete_run_has_no_heartbeat_and_ends_with_an_error(world, log, what):
    name = world.start("a")
    if what == "attempts":
        world.broken.add(name)
    elif what == "store":
        run = world.store.run

        def down(change):
            raise Transient("no answer")
        world.store.run = down
    else:
        setattr(getattr(world, what), "down", True)
    assert world.once(MIN) is False and silent(world)
    told, lines = world.monitoring.troubles(), log()
    assert told and lines[-1]["severity"] == "ERROR" and lines[-1]["problems"]
    assert [x["alert"] for x in lines[:-1]] == told and all(x["severity"] == "WARNING" and x["message"] for x in lines[:-1])
    if what == "store":
        world.store.run = run
    else:
        world.broken.clear()
        world.batch.down = world.compute.down = False
    assert world.once(5 * MIN) is True and world.document()                                     # the next run makes up for it


def test_firestore_without_the_heartbeat_is_an_incomplete_run(world, log):
    world.beat_fails = True
    assert world.once() is False and world.document() is None
    assert world.monitoring.troubles() == ["watchdog: the heartbeat"] and log()[-1]["severity"] == "ERROR"


# ---------------------------------------------------------------- 2. the alerts

def test_each_trouble_is_one_series_and_stays_the_same_one(world, log):
    disk = world.add("d", kind="snapshot", labels={}, users=None)
    ip = world.add("ip", kind="address", labels={}, users=None)
    keys = [f"unaccounted: snapshot {disk}", f"unaccounted: address {ip}"]
    for _ in range(2):
        assert world.once(5 * MIN) is True and world.monitoring.troubles() == keys               # a trouble isn't an incomplete run
        assert world.story == [("point", TROUBLE)] * 2 + [("point", BEAT), ("document", None)]
        lines = log()
        assert [x["alert"] for x in lines[:-1]] == keys and "no live reservation accounts for it" in lines[0]["message"]
        assert lines[-1]["unaccounted"] == [k.removeprefix("unaccounted: ") for k in keys]
    world.compute.all.clear()
    assert world.once(5 * MIN) is True and world.monitoring.troubles() == []


def test_a_monitoring_that_fails_holds_up_no_cancellation(world, log):
    """The alert of another disk comes before the job is judged, but nothing is asked of Monitoring until the job is stopped."""
    name = world.start("a")
    world.compute.all.append(w.Resource("vm", "77", "vm", world.now, {"job_id": "a"}, None, "t-8", 0, (("pd-ssd", cost.GIB),)))
    asked = []

    def fault(n, kinds):
        asked.append(list(world.batch.cancelled))
        raise Transient("no answer")
    world.monitoring.fault = fault
    assert world.once(LIFE) is False and silent(world)
    assert world.batch.cancelled == [name] and asked and all(x == [name] for x in asked)
    lines = log()
    assert [x["alert"] for x in lines if "alert" in x] == ["another machine: vm 77", "watchdog: the heartbeat"]
    assert any(x["severity"] == "ERROR" and "didn't all reach" in x["message"] for x in lines)


@pytest.mark.parametrize("answer", ({"error": {}}, [], None, {"summary": {}}, "refused"))
def test_only_an_empty_answer_means_that_it_was_written(world, answer):
    def fault(n, kinds):
        if answer == "refused":
            raise GoogleRefused("400")
        return answer
    world.monitoring.fault = fault
    if answer is None:
        world.cloud.ask = lambda *a, **kw: None
    assert world.once() is False and world.document() is None


def test_many_alerts_go_in_parts_and_one_part_that_fails_costs_only_itself(world, log):
    monitor = v.Monitor(world.monitoring.ask, world.settings.project, world.clock)
    keys = [f"k{i}" for i in range(450)]
    for k in keys + keys[:7]:
        monitor.alert(k, "text")
    assert len(log()) == 457 and world.monitoring.asked == 0                                    # every text is in the log at once

    def second(n, kinds):
        if n == 2:
            raise Transient("no answer")
    world.monitoring.fault = second
    with pytest.raises(Transient):
        monitor.send()
    assert world.monitoring.asked == 3 and world.monitoring.troubles() == keys[:200] + keys[400:]
    monitor.alert(keys[0], "text")                                                              # it is there already
    monitor.send()
    assert world.monitoring.asked == 4 and world.monitoring.troubles() == keys[:200] + keys[400:] + keys[200:400]
    monitor.send()
    assert world.monitoring.asked == 4


def test_a_label_is_what_google_takes_and_no_two_keys_share_one():
    rng = random.Random(12)
    seen: dict[str, str] = {}
    keys = ["k", "x" * 1024, "x" * 1025, "x" * 1026, "é", "\\xe9", "e", "\ud800", "é" * 300, "é" * 299 + "e", "x" * 1024 + "é", "\U0001f600" * 200]
    keys += ["".join(rng.choices("ab é\\", k=rng.choice((1, 5, 1023, 1024, 1025, 3000)))) for _ in range(3000)]
    for k in dict.fromkeys(keys):
        t = v.label(k)
        assert t.isascii() and 0 < len(t) <= 1024 and seen.setdefault(t, k) == k and v.label(k) == t
        assert (t == k) == (k.isascii() and len(k) <= 1024)
        plain = k.encode("ascii", "backslashreplace").decode()
        assert t[:900] == plain[:900] or plain.startswith(t[:len(t) - 68])                      # a person still sees which it is


# ---------------------------------------------------------------- 3. any mixture

def random_world(rng, monkeypatch):
    """The same rng makes the same world, the reservations' IDs too."""
    monkeypatch.setattr(rs.secrets, "token_hex", lambda n: rng.randbytes(n).hex())
    x = World(rng.choice(PROJECTS), slots=10)
    for i in range(rng.randrange(4)):
        name = x.start(f"j{i}")
        if rng.random() < 0.2:
            x.broken.add(name)
        if rng.random() < 0.3:
            x.batch.turn(name, rng.choice(("SUCCEEDED", "FAILED", "CANCELLATION_IN_PROGRESS", "CANCELLED")))
    x.now += rng.choice((MIN, HOUR, LIFE - MIN, LIFE, 2 * LIFE))
    for i in range(rng.randrange(4)):
        kind = rng.choice(("disk", "snapshot", "address", "vm"))
        x.add(f"r{i}", kind=kind, labels=rng.choice(({}, None, {"job_id": "j0"})), users=rng.choice(((), ("vm",), None)), type=rng.choice(("pd-ssd", "?")))
    x.slots(rng.choice((1, 2, 10)))                     # fewer than run already: the newest are cancelled
    x.config.settings = x.settings
    x.compute.allowed = rng.random() < 0.7
    x.batch.down, x.compute.down = rng.random() < 0.15, rng.random() < 0.15
    return x


def test_any_run_tells_what_the_rules_say_and_no_more(log, monkeypatch):
    """Against a twin on which watchdog.run() is called directly: the same alerts, the same cancellations, and a heartbeat exactly if it has one."""
    complete = 0
    for seed in range(400):
        ours, twin = (random_world(random.Random(seed), monkeypatch) for _ in range(2))
        report = twin.run()
        done = ours.once()
        lines = log()
        assert done == report.heartbeat == bool(ours.monitoring.beats()) == bool(ours.document()), seed
        assert ours.batch.cancelled == twin.batch.cancelled and ours.compute.gone == twin.compute.gone, seed
        assert [(x["alert"], x["message"]) for x in lines[:-1]] == twin.alerts, seed
        assert ours.monitoring.troubles() == list(dict.fromkeys(k for k, _ in twin.alerts)), seed
        assert (lines[-1]["cancelled"], lines[-1]["deleted"], lines[-1]["problems"]) == (report.cancelled, report.deleted, report.problems), seed
        complete += done
    assert 100 < complete < 350                         # both kinds are there


# ---------------------------------------------------------------- 4. a run that doesn't reach its end

def test_a_run_that_breaks_off_is_told(world, log, monkeypatch):
    def broken(*, alert, **_):
        alert("before", "seen before it broke")
        raise RuntimeError("a mistake of ours")
    monkeypatch.setattr(w, "run", broken)
    assert world.once() is False and silent(world) and world.monitoring.troubles() == ["before", "watchdog: broken off"]
    assert "RuntimeError: a mistake of ours" in log()[-1]["message"]


def test_a_run_that_cloud_run_stops_does_no_more_and_is_told(world, monkeypatch, capsys):
    """A real SIGTERM, while the attempts of the first job are read. No rule takes it for its own failure and goes on."""
    first, second = world.start("a"), world.start("b")
    read = []

    def attempts(job):
        read.append(job.name)
        signal.raise_signal(signal.SIGTERM)
        return world.tries[job.name]
    world.cloud.attempts = attempts
    monkeypatch.setattr(service, "load", lambda project, address: world.config)
    before = signal.getsignal(signal.SIGTERM)
    try:
        assert v.main({}, lambda config: world.cloud, world.clock) == 1
    finally:
        signal.signal(signal.SIGTERM, before)
    assert len(read) == 1 and read[0] in (first, second) and silent(world) and world.monitoring.troubles() == ["watchdog: stopped"]


# ---------------------------------------------------------------- 5. the start

@pytest.fixture
def started(monkeypatch):
    before = signal.getsignal(signal.SIGTERM)

    def go(world, environ, connect=None):
        monkeypatch.setattr(service, "load", lambda project, address: world.config)
        return v.main(environ, connect or (lambda config: world.cloud), world.clock)
    yield go
    signal.signal(signal.SIGTERM, before)


def test_the_exit_code_says_whether_the_run_was_complete(world, started):
    assert started(world, {}) == 0 and world.document()
    world.now += MIN
    world.compute.down = True
    assert started(world, {}) == 1


@pytest.mark.parametrize("project", PROJECTS)
def test_the_settings_are_the_coordinators(project, monkeypatch):
    given = []

    def once(config, options, cloud, clock):
        given.append((config, options))
        return True
    monkeypatch.setattr(v, "once", once)
    before = signal.getsignal(signal.SIGTERM)
    try:
        assert v.main({"STRATHE_PROJECT": project}, lambda config: None) == 0
    finally:
        signal.signal(signal.SIGTERM, before)
    ((config, options),) = given
    real = service.load(project, "https://coordinator.example.org")
    assert theirs.dataclasses.replace(config.settings, address=real.settings.address) == real.settings and config.prices == real.prices
    assert options == w.Options() and config.settings.address.endswith(".invalid")              # RFC 2606: nobody can have it


@pytest.mark.parametrize("project", ("", "strathe-store", "strathe-ci ", "STRATHE-CI"))
def test_it_starts_for_no_other_project(project, log):
    assert v.main({"STRATHE_PROJECT": project}, lambda config: pytest.fail("connected")) == 1
    (line,) = log()
    assert line["severity"] == "ERROR" and "doesn't start" in line["message"]


def test_a_start_that_fails_in_another_way_says_only_its_kind(world, started, log):
    def connect(config):
        raise RuntimeError("somebody@example.org")
    assert started(world, {}, connect) == 1
    (line,) = log()
    assert "RuntimeError" in line["message"] and "example.org" not in json.dumps(line)


def test_the_test_ceiling_comes_from_the_job_and_only_in_strathe_ci(started):
    test = {"STRATHE_TEST_JOB": "a", "STRATHE_TEST_CEILING": "0.01"}
    for project, environ, cancelled, code in (
            ("strathe-ci", test, True, 0), ("strathe-ci", {}, False, 0), ("strathe-ci", {k: "" for k in test}, False, 0),
            ("strathe-ci", {**test, "STRATHE_TEST_JOB": "b"}, False, 0), ("strathe-ci", {**test, "STRATHE_TEST_CEILING": "900.00"}, False, 0),
            ("strathe-ci", {"STRATHE_TEST_JOB": "a"}, False, 1), ("strathe-ci", {"STRATHE_TEST_CEILING": "0.01"}, False, 1),
            ("strathe-ci", {**test, "STRATHE_TEST_CEILING": "cheap"}, False, 1), ("strathe-studies", test, False, 1)):
        x = World(project)
        name = x.start("a")
        x.now += HOUR
        assert started(x, environ) == code, (project, environ)
        assert x.batch.cancelled == ([name] if cancelled else []), (project, environ)


def test_the_real_program_starts_and_refuses_without_a_project():
    r = subprocess.run([sys.executable, "-m", "services.watchdog.main"], cwd=ROOT, env={"SYSTEMROOT": "C:\\Windows"}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and r.stderr == "" and "doesn't start" in json.loads(r.stdout)["message"]


# ---------------------------------------------------------------- 6. the real clients

OnGoogle: Any = google.World


class Everything(OnGoogle):
    """main() with all real clients, from connect() on: each request goes to the stand-in for that service of Google's, which its own author wrote.
    Only call.py's connection is missing. test_call.py has it."""
    project = google.PROJECT

    def __init__(self):
        super().__init__()
        self.server = lambda: self.now + AHEAD
        self.store.clock = self.server
        self.fire = fire.Google(self.store)
        self.monitoring = Monitoring(Bag(now=self.now, story=[]), self.project)
        self.asked: list = []

    def ask(self, method, url, query={}, body=None):
        host = url.split("/")[2]
        self.asked.append((host, method))
        if host == "monitoring.googleapis.com":
            self.monitoring.world.now = self.now
            return self.monitoring.ask(method, url, query, body)
        if host != "firestore.googleapis.com":
            return {"batch.googleapis.com": self.google, "compute.googleapis.com": self.engine}[host](method, url, query, body)
        here, there = f"projects/{self.project}/", "projects/strathe-studies/"                    # the only project that its stand-in knows
        answer = self.fire.ask(method, url.replace(here, there), query, json.loads(json.dumps(body).replace(here, there)))
        return json.loads(json.dumps(answer).replace(there, here))

    def main(self, monkeypatch, after, environ={}):
        self.now += after
        self.monitoring.points.clear()
        self.store.docs.pop(rs.HEARTBEAT, None)
        runners = tuple(x.replace(self.settings.project, self.project) for x in self.settings.runners)
        config = Bag(settings=theirs.dataclasses.replace(self.settings, project=self.project, runners=runners),
                     prices=theirs.dataclasses.replace(theirs.PRICES, region=google.REGION))
        monkeypatch.setattr(service, "load", lambda project, address: config)
        monkeypatch.setattr(call, "caller", lambda limit: self.ask)
        before = signal.getsignal(signal.SIGTERM)
        try:
            return v.main(environ, clock=lambda: self.now)
        finally:
            signal.signal(signal.SIGTERM, before)

    def state(self, name):
        return self.google.jobs[google.REGION, name]["status"]["state"]


def test_with_every_real_client(monkeypatch):
    x = Everything()
    name = x.begin("job-a")
    assert x.main(monkeypatch, 5 * MIN) == 0 and x.monitoring.beats() == 1 and x.monitoring.troubles() == []
    assert x.store.docs[rs.HEARTBEAT] == {"at": x.server().isoformat()} and x.state(name) == "RUNNING"
    assert {host for host, _ in x.asked} == {f"{s}.googleapis.com" for s in ("batch", "compute", "firestore", "monitoring")}
    assert x.main(monkeypatch, HOUR, {"STRATHE_TEST_JOB": "job-b", "STRATHE_TEST_CEILING": "0.01"}) == 0 and x.state(name) == "RUNNING"
    assert x.main(monkeypatch, LIFE) == 0 and x.state(name) == "CANCELLATION_IN_PROGRESS"          # past its deadline
    x = Everything()
    name = x.begin("job-a")
    assert x.main(monkeypatch, HOUR, {"STRATHE_TEST_JOB": "job-a", "STRATHE_TEST_CEILING": "0.01"}) == 0 and x.state(name) == "CANCELLATION_IN_PROGRESS"


def test_with_every_real_client_and_a_service_that_fails(monkeypatch):
    x = Everything()
    name = x.begin("job-a")
    x.google.fail["batch.tasks.list"] = google.tb.UNCLEAR["503"]
    assert x.main(monkeypatch, 5 * MIN) == 1 and rs.HEARTBEAT not in x.store.docs and x.monitoring.troubles() == [f"watchdog: checking {name}"]
    x.google.fail.clear()
    answer = x.fire.answer

    def lost(what, body):
        """Firestore saves the heartbeat, but nobody hears of it."""
        out = answer(what, body)
        if what == "commit" and rs.HEARTBEAT in json.dumps(body):
            raise call.failure(Transient, "lost")
        return out
    x.fire.answer = lost
    assert x.main(monkeypatch, 5 * MIN) == 1 and x.monitoring.troubles() == ["watchdog: the heartbeat"]
    x.fire.answer = answer
    assert x.main(monkeypatch, 5 * MIN) == 0 and x.monitoring.troubles() == []


@pytest.mark.parametrize("project", PROJECTS)
def test_connect_makes_each_client_for_this_project(project, monkeypatch):
    """Of call.py and firestore.py only what they are given is looked at here."""
    config = service.load(project, "https://coordinator.example.org")
    asked = []

    def ask(method, url, query={}, body=None):
        asked.append((method, url))
        return {}

    def caller(limit):
        assert limit == config.settings.request_timeout
        return ask

    class Store:
        def __init__(self, ask, project):
            self.given = ask, project
    call, firestore = types.ModuleType("services.cloud.call"), types.ModuleType("services.cloud.firestore")
    vars(call)["caller"], vars(firestore)["Store"] = caller, Store
    monkeypatch.setitem(sys.modules, "services.cloud.call", call)
    monkeypatch.setitem(sys.modules, "services.cloud.firestore", firestore)
    cloud = v.connect(config)
    assert cloud.ask is ask and cloud.store.given == (ask, project)
    region = CONFIG["compute_region"]
    assert cloud.batch.jobs() == [] and cloud.attempts(rs.Job("res-1", "uid", "RUNNING")) == [] and cloud.compute.list() == []
    batch = f"https://batch.googleapis.com/v1/projects/{project}/locations/"
    assert ("GET", f"{batch}-/jobs") in asked and ("GET", f"{batch}{region}/jobs/res-1/taskGroups/group0/tasks") in asked
    assert any(url.startswith(f"https://compute.googleapis.com/compute/v1/projects/{project}/") for _, url in asked)
    assert all(method == "GET" and f"projects/{project}/" in url for method, url in asked)


def test_no_new_package():
    names = {str(x.module if isinstance(x, ast.ImportFrom) else a.name).split(".")[0]
             for x in ast.walk(ast.parse(SOURCE)) if isinstance(x, (ast.Import, ast.ImportFrom)) for a in x.names}
    assert names - {"services"} <= set(sys.stdlib_module_names) | {"__future__"}


def test_the_metrics_are_named_as_google_wants():
    """The alerts of T0-11Z use these names. A change here silences them, so it has to be made in both places."""
    assert (v.HEARTBEAT, v.ALERTS, rs.HEARTBEAT) == (BEAT, TROUBLE, "watchdog/heartbeat")


# ---------------------------------------------------------------- 7. the breaks

BREAKS: list = [
    # the heartbeat
    ("        monitor.send()\n        monitor.write(HEARTBEAT", "        monitor.write(HEARTBEAT", "test_each_trouble_is_one_series"),
    ("        monitor.write(HEARTBEAT, [{}])\n", "", "test_a_complete_run_writes_both"),
    ("        monitor.write(HEARTBEAT, [{}])\n        cloud.store.run(lambda tx: tx.set(rs.HEARTBEAT, {\"at\": tx.time().isoformat()}))",
     "        cloud.store.run(lambda tx: tx.set(rs.HEARTBEAT, {\"at\": tx.time().isoformat()}))\n        monitor.write(HEARTBEAT, [{}])", "test_a_complete_run_writes_both"),
    ("{\"at\": tx.time().isoformat()}", "{\"at\": clock().isoformat()}", "test_a_complete_run_writes_both"),
    ("{\"at\": tx.time().isoformat()}", "{\"time\": tx.time().isoformat()}", "test_the_coordinator_takes"),
    ("        cloud.store.run(lambda tx: tx.set(rs.HEARTBEAT, {\"at\": tx.time().isoformat()}))\n", "", "test_a_complete_run_writes_both"),
    ("    return report.heartbeat\n", "    return True\n", "test_an_incomplete_run"),
    # the alerts
    ("        service.say(\"WARNING\", text, alert=key)\n", "", "test_each_trouble_is_one_series"),
    ("        if key not in self._sent:\n            self._waiting", "        if True:\n            self._waiting", "test_many_alerts_go_in_parts"),
    ("            self._waiting[key] = None", "            self._waiting[key] = None\n            self.send()", "test_a_monitoring_that_fails_holds_up"),
    ("        if answer != {}:", "        if not isinstance(answer, dict):", "test_only_an_empty_answer"),
    ("        if answer != {}:", "        if False:", "test_only_an_empty_answer"),
    ("SERIES, LABEL = 200, 1024", "SERIES, LABEL = 201, 1024", "test_many_alerts_go_in_parts"),
    ("SERIES, LABEL = 200, 1024", "SERIES, LABEL = 200, 1025", "test_a_label_is_what_google_takes"),
    ("                failed = e\n                continue", "                failed = e\n                break", "test_many_alerts_go_in_parts"),
    ("                failed = e\n                continue", "                failed = e", "test_many_alerts_go_in_parts"),
    ("        if failed:\n            raise failed\n", "", "test_many_alerts_go_in_parts"),
    ("            self._sent.update(part)\n", "", "test_many_alerts_go_in_parts"),
    ("[{\"trouble\": label(k)} for k in part]", "[{\"trouble\": \"some\"} for k in part]", "test_each_trouble_is_one_series"),
    ("    return plain[:LABEL - len(end)] + end", "    return plain[:LABEL]", "test_a_label_is_what_google_takes"),
    ("    if plain == key and len(key) <= LABEL:", "    if len(plain) <= LABEL:\n        return plain\n    if False:", "test_a_label_is_what_google_takes"),
    (".astimezone(dt.timezone.utc).replace(tzinfo=None).isoformat() + \"Z\"", ".isoformat()", "test_a_complete_run_writes_both"),
    ("    try:\n        monitor.send()\n    except", "    try:\n        pass\n    except", "test_an_incomplete_run"),
    ("        service.say(\"ERROR\", f\"the alerts of this run", "        str(f\"the alerts of this run", "test_a_monitoring_that_fails_holds_up"),
    ("alert=monitor.alert,", "alert=lambda key, text: None,", "test_any_run_tells"),
    # a run that doesn't reach its end
    ("class Stopped(BaseException)", "class Stopped(Exception)", "test_a_run_that_cloud_run_stops"),
    ("    signal.signal(signal.SIGTERM, _stop) ", "    signal.signal(signal.SIGTERM, signal.SIG_IGN) ", "test_a_run_that_cloud_run_stops"),
    ("        monitor.alert(\"watchdog: stopped\", \"the run was stopped before its end, probably at its time limit\")", "        pass", "test_a_run_that_cloud_run_stops"),
    ("        monitor.alert(\"watchdog: broken off\", f\"the run broke off: {type(e).__name__}: {e}\")", "        pass", "test_a_run_that_breaks_off"),
    # the start
    ("    return 0 if once(", "    return 1 if once(", "test_the_exit_code"),
    ("    return 0 if once(config, options, cloud, clock) else 1", "    once(config, options, cloud, clock)\n    return 0", "test_the_exit_code"),
    ("test_job_id=environ.get(\"STRATHE_TEST_JOB\") or None, ", "", "test_the_test_ceiling"),
    ("environ.get(\"STRATHE_TEST_JOB\") or None", "environ.get(\"STRATHE_TEST_JOB\")", "test_the_test_ceiling"),
    ("environ.get(\"STRATHE_TEST_CEILING\") or None", "environ.get(\"STRATHE_TEST_CEILING\")", "test_the_test_ceiling"),
    ("environ.get(\"STRATHE_TEST_CEILING\") or None", "None", "test_the_test_ceiling"),
    ("the watchdog doesn't start ({type(e).__name__})", "the watchdog doesn't start ({e})", "test_a_start_that_fails"),
    ("environ.get(\"STRATHE_PROJECT\", \"\")", "\"strathe-ci\"", "test_it_starts_for_no_other_project"),
    ("https://watchdog.invalid", "https://watchdog.example.org", "test_the_settings_are"),
    # the clients
    ("(ask, s.project), batch.Batch(ask, s.project, region)", "(ask, s.project), batch.Batch(ask, 'strathe-other', region)", "test_connect_makes"),
    ("batch.Tasks(ask, s.project, region)", "batch.Tasks(ask, s.project, 'us-east1')", "test_connect_makes"),
    ("compute.Compute(ask, s.project, region)", "compute.Compute(ask, 'strathe-other', region)", "test_connect_makes"),
    ("(s.request_timeout)", "(2 * s.request_timeout)", "test_connect_makes"),
    ("of(\"firestore\", \"Store\")", "of(\"firestore\", \"Stores\")", "test_with_every_real_client_and"),
    ("of(\"call\", \"caller\")", "of(\"call\", \"fetcher\")", "test_with_every_real_client_and"),
    ("strathe/watchdog_alerts\"", "strathe/watchdog_alert\"", "test_the_metrics_are_named"),
]




def broken_run(n, tmp_path):
    old, new, name = BREAKS[n]
    tmp_path.mkdir()
    (tmp_path / "main.py").write_text(SOURCE.replace(old, new), encoding="utf-8")
    here = Path(__file__).read_text(encoding="utf-8")
    copy = tmp_path / "test_copy.py"
    copy.write_text(here.replace("ROOT = Path(__file__).resolve().parents[2]", f"ROOT = Path({str(ROOT)!r})", 1)
                    .replace('FILE = ROOT / "services" / "watchdog" / "main.py"', f"FILE = Path({str(tmp_path / 'main.py')!r})", 1), encoding="utf-8")
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", f"--rootdir={tmp_path}", f"--basetemp={tmp_path / 'b'}",
                        str(copy), "-k", name], cwd=ROOT, capture_output=True, text=True, timeout=300)


@pytest.fixture(scope="module")
def broken_runs(tmp_path_factory, request):
    """{number of a break: its run}, of the breaks that were asked for, four at a time."""
    wanted = [x.callspec.params["n"] for x in request.session.items if getattr(x, "originalname", "") == "test_every_break_is_noticed"]
    top = tmp_path_factory.mktemp("breaks")
    with ThreadPoolExecutor(4) as pool:
        yield {n: pool.submit(broken_run, n, top / str(n)) for n in wanted}


def not_noticed(r):
    """None if the separate run ended as it does when a test fails. Otherwise what it was, with its exit code first: output can be missing."""
    if r.returncode == 1 and " failed" in r.stdout and " error" not in r.stdout.splitlines()[-1]:
        return None
    return f"exit {r.returncode}: {r.stdout[-1500:]}{r.stderr[-500:]}"


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_every_break_is_noticed(n, broken_runs):
    """In a process of its own, on a copy of the program: the fixtures are then the real ones. That each test passes without a break is this file's own run."""
    assert SOURCE.count(BREAKS[n][0]) == 1, BREAKS[n][0]
    trouble = not_noticed(broken_runs[n].result())
    assert trouble is None, trouble


@pytest.mark.parametrize("code, out, err, want", [
    (1, "x\n1 failed in 1s\n", "", None), (0, "1 passed in 1s\n", "", "exit 0: 1 passed in 1s\n"), (-9, "", "", "exit -9: "), (4, "", "no such file", "exit 4: no such file"),
    (1, "1 passed in 1s\n", "", "exit 1: 1 passed in 1s\n"), (1, "1 failed, 1 error in 1s\n", "", "exit 1: 1 failed, 1 error in 1s\n"), (2, "1 failed in 1s\n", "", "exit 2: 1 failed in 1s\n"), (1, "", "", "exit 1: ")])
def test_a_break_that_isnt_noticed_shows_its_exit_code(code, out, err, want):
    assert not_noticed(subprocess.CompletedProcess([], code, out, err)) == want


def test_the_breaks_name_tests_that_are_here():
    tests = [k for k in globals() if k.startswith("test_") and k != "test_every_break_is_noticed"]
    assert all(sum(x.startswith(name) for x in tests) == 1 for _, _, name in BREAKS)
