"""T0-11C: P-0.11 (a) to (g), offline. Firestore and Batch are stand-ins here, so this shows that the logic is right, not that the real
services behave as assumed: no P-check is claimed. BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import copy
import dataclasses
import datetime as dt
import hashlib
import json
import math
import random
import re
import secrets
import sys
import threading
import types
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
from services.coordinator import cost  # noqa: E402
from test_cost import JOB, TABLE  # noqa: E402

SOURCE = (ROOT / "services" / "coordinator" / "reservations.py").read_text(encoding="utf-8")


def module(source):
    m = types.ModuleType("reservations_under_test")
    sys.modules[m.__name__] = m                 # dataclasses look their module up
    exec(compile(source, "reservations.py", "exec"), m.__dict__)
    return m


r = module(SOURCE)
START = dt.datetime(2027, 1, 10, 12, tzinfo=dt.timezone.utc)
MIN = dt.timedelta(minutes=1)
W = Fraction("42.94")                           # Appendix A's job, worked out by hand in test_cost.py
PRICES, KEEP, L = cost.load_prices(TABLE), cost.Storage(365, 0), 1800
RUNNERS = tuple(f"sa-runner-{i:02}@strathe-studies.iam.gserviceaccount.com" for i in range(1, 41))
APPROVAL = {"approver": "a person", "time": "2027-01-10T11:00:00Z", "build_id": "b-1"}


# ---------------------------------------------------------------- the stand-ins

class Crash(BaseException):
    """The process is killed here. No `except Exception` can catch that."""


class Steps:
    """Counts the moments before and after each outside call, and kills the process at one of them."""
    def __init__(self):
        self.seen, self.stop_at = 0, None

    def __call__(self):
        self.seen += 1
        if self.seen == self.stop_at:
            raise Crash(self.seen)


class FakeStore:
    """Optimistic and serializable: a transaction commits only if nothing that it read has changed since. Otherwise it runs again."""
    checks_conflicts = True
    clock = staticmethod(lambda: START)         # the server's own
    beat = staticmethod(lambda now: {"at": now.isoformat()})     # what the watchdog last wrote, by default just now

    def __init__(self, steps=lambda: None, attempts=50):
        self.docs, self.version, self.lock = {}, {}, threading.Lock()
        self.steps, self.attempts, self.meet, self.conflicts = steps, attempts, None, 0

    def run(self, change):
        self.steps()
        for attempt in range(self.attempts):
            tx = FakeTransaction(self, self.meet if attempt == 0 else None)
            result = change(tx)
            with self.lock:
                if not self.checks_conflicts or all(self.version.get(p, 0) == v for p, v in tx.read.items()):
                    for p in {p.split("/")[0] for p in tx.written if p not in self.docs}:
                        self.version[p] = self.version.get(p, 0) + 1
                    for p, value in tx.written.items():
                        self.docs[p], self.version[p] = value, self.version.get(p, 0) + 1
                    break
                self.conflicts += 1
        else:
            raise r.Contention
        self.steps()                            # committed, but a process killed here never learns it
        return result


class FakeTransaction:
    def __init__(self, store, meet):
        self.store, self.meet, self.read, self.written = store, meet, {}, {}

    def get(self, path):
        assert not self.written, "Firestore refuses a read after a write"
        assert re.fullmatch(r"[a-z]+/[^/]+", path)
        if path == "watchdog/heartbeat":
            return self.store.beat(self.store.clock())
        with self.store.lock:
            self.read.setdefault(path, self.store.version.get(path, 0))
            value = copy.deepcopy(self.store.docs.get(path))
        if self.meet:                           # everyone has read before anyone writes
            meet, self.meet = self.meet, None
            meet.wait(timeout=20)
        return value

    def list(self, collection):
        """As a query in a transaction: also a document that appears later is a change of what was read."""
        assert not self.written and re.fullmatch("[a-z]+", collection)
        with self.store.lock:
            found = {p: copy.deepcopy(d) for p, d in self.store.docs.items() if p.startswith(collection + "/")}
            for p in found:
                self.read.setdefault(p, self.store.version.get(p, 0))
            self.read.setdefault(collection, self.store.version.get(collection, 0))
        return found

    def time(self):
        return self.store.clock()

    def set(self, path, value):
        self.written[path] = copy.deepcopy(value)


class Careless(FakeStore):
    checks_conflicts = False


class FakeBatch:
    """`fault` is what happens to the next create request: None, refused, never (it doesn't arrive), lost (the answer is lost), or
    late (it arrives only at arrive())."""
    def __init__(self, steps=lambda: None):
        self.all, self.steps, self.lock = {}, steps, threading.Lock()
        self.fault, self.down, self.under_way, self.made, self.cancelled = None, False, [], [], []

    def _make(self, name):
        with self.lock:
            if name in self.all:
                raise r.AlreadyExists
            uid = f"uid-{len(self.made)}"
            self.made.append(name)
            self.all[name] = (uid, "RUNNING")
            return uid

    def arrive(self):
        for name in self.under_way:
            if name not in self.all:
                self._make(name)
        self.under_way = []

    def create(self, name, spec):
        assert re.fullmatch(r"[a-z]([a-z0-9-]{0,61}[a-z0-9])?", name) and spec == "spec"       # Batch's rule for a job ID
        self.steps()
        fault, self.fault = self.fault, None
        if fault == "refused":
            raise r.Rejected
        if fault == "late":
            self.under_way.append(name)
        if fault in ("late", "never"):
            raise r.Unavailable
        uid = self._make(name)
        self.steps()
        if fault == "lost":
            raise r.Unavailable
        return uid

    def get(self, name):
        self.steps()
        if self.down:
            raise r.Unavailable
        return r.Job(name, *self.all[name]) if name in self.all else None

    def jobs(self):
        self.steps()
        return [r.Job(n, *v) for n, v in self.all.items()]

    def cancel(self, name):
        self.steps()
        if self.down:
            raise r.Unavailable
        self.cancelled.append(name)
        self.all[name] = (self.all[name][0], "CANCELLED")
        self.steps()

    def turn(self, name, state):
        self.all[name] = (self.all[name][0], state)


class World:
    def __init__(self, allowance="200.00", slots=10, contingency="20.00", threshold="100.00", store=FakeStore, attempts=50):
        self.now, self.steps = START, Steps()
        self.store, self.batch = store(self.steps, attempts), FakeBatch(self.steps)
        self.settings = r.Settings("strathe-studies", allowance, contingency, threshold, slots, MIN, 2 * MIN, RUNNERS)
        self.named = {}                                         # {reservation ID: the cancellations that its manifest names}
        self.left, self.lists = set(), 0                        # the job_ids that still have a VM or a disk; None: the list fails
        self.store.clock = self.clock
        r._request = lambda *a, **kw: "spec"                    # what is really asked for is test_render.py's
        r.open_budget(self.store)

    def clock(self):
        return self.now

    def reserve(self, job_id="job-1", approval=None, needs="none", **changes):
        j = {**copy.deepcopy(JOB), "approval": needs, "labels": {"job_id": job_id}, **changes}
        return r.reserve(self.store, j, PRICES, KEEP, L, self.settings, self.clock, approval)

    def submit(self, rid):
        return r.submit(self.store, self.batch, rid, JOB, self.settings, PRICES, KEEP, self.clock)

    def recover(self):
        return r.recover(self.store, self.batch, self.settings, self.clock)

    def remaining(self):
        self.steps()
        self.lists += 1
        if self.left is None:
            raise ConnectionError("no answer")
        return set(self.left)

    def follow(self):
        return r.follow(self.store, self.batch, self.settings, self.remaining, self.clock)

    def finalize(self, rid):
        return r.start_finalization(self.store, self.batch, rid, JOB, self.settings, PRICES, KEEP, self.clock)

    def token(self, rid, runner=None):
        return r.grant_token(self.store, rid, runner or self.doc(rid)["runner"], self.settings, self.clock)

    def end(self, rid, state="SUCCEEDED"):
        """The job and its finalization end, and nothing is left of them."""
        self.batch.turn(f"rsv-{rid}", state)
        self.follow()
        assert self.finalize(rid) == "STARTED"
        self.batch.turn(f"fin-{rid}", "SUCCEEDED")
        return self.follow()

    def doc(self, rid):
        return self.store.docs[f"reservations/{rid}"]

    def state(self, rid):
        return self.store.docs[f"reservations/{rid}"]["state"]

    def budget(self):
        b = self.store.docs["budget/current"]
        return Fraction(b["committed"]), len(b["holders"])

    def audit(self):
        """What must hold at every moment, whatever failed. Worked out from the reservations, not from the code's own sums."""
        rs = {p.split("/")[1]: d for p, d in self.store.docs.items() if p.startswith("reservations/")}
        b = self.store.docs["budget/current"]
        forgotten = sum(math.ceil(Fraction(d["cost_usd"]) * 100) for d in self.store.docs.values() if "cost_usd" in d)      # cents, rounded up
        assert Fraction(b["committed"]) == Fraction(forgotten, 100) + sum(
            (Fraction(d["actual"]) if d["state"] == "RECONCILED" else Fraction(d["w"]) + Fraction(d["incidents_usd"]) for d in rs.values() if d["state"] != "RELEASED"), Fraction(0))
        assert sorted(b["holders"]) == sorted(i for i, d in rs.items() if d["state"] in ("RESERVED", "RECOVERING", "SUBMITTED"))
        assert Fraction(b["committed"]) + Fraction(self.settings.contingency) <= Fraction(self.settings.allowance)
        approvals = [d["approval"]["build_id"] for d in rs.values() if d["approval"]]
        assert len(approvals) == len(set(approvals)) == sum(p.startswith("approvals/") for p in self.store.docs)
        assert len(b["holders"]) <= self.settings.max_concurrent_jobs
        leased = {i: d["runner"] for i, d in rs.items() if not d["runner_returned_at"]}
        assert b["runners"] == {a: i for i, a in leased.items()} and set(b["holders"]) <= set(leased)       # one job for each account
        for i, d in rs.items():
            if d["runner_returned_at"]:                     # nothing of it runs, and no token of it is valid
                assert not d["token_expires"] or d["runner_returned_at"] > d["token_expires"]
                assert all(self.batch.all.get(f"{x}-{i}", (0, "FAILED"))[1] in r.FINAL for x in ("rsv", "fin")) or self.now > r._when(d["deadline"])
            stopped = {d[u]: d.get(s) for u, s in (("uid", "batch_state"), ("fin_uid", "fin_batch_state")) if d[u]}
            assert all(f"cancellations/{u}" in self.store.docs for u, s in stopped.items() if s == "CANCELLED")
            assert d.get("record") != "manifest.json" or {u for u in stopped if f"cancellations/{u}" in self.store.docs} <= self.named.get(i, set())
        assert len(self.batch.made) == len(set(self.batch.made))
        for name, (uid, _) in self.batch.all.items():       # no job without its money
            d, first = rs[name[4:]], name.startswith("rsv-")
            assert d["state"] != "RELEASED" and d["uid" if first else "fin_uid"] in (None, uid) and (first or d["job_gone_at"])


# ---------------------------------------------------------------- (a) concurrent submissions

def together(world, n, act):
    """n threads that have all read before the first one writes."""
    world.store.meet = threading.Barrier(n)

    def one(i):
        try:
            return act(i)
        except r.Contention:
            return "contention"
    with ThreadPoolExecutor(n) as pool:
        out = list(pool.map(one, range(n)))
    world.store.meet = None
    return out


def twenty(world, fit):
    answers = together(world, 20, lambda i: world.reserve(f"job-{i}"))
    world.audit()
    assert sum(a != "contention" and a.reservation_id is not None for a in answers) == fit
    assert world.budget() == (fit * W, fit)
    assert len([p for p in world.store.docs if p.startswith("jobs/")]) == fit       # the refused ones left nothing
    return answers


def test_twenty_at_once_never_pass_the_allowance():
    world = World()                             # (200 - 20) / 42.94 = 4.19, so 4
    answers = twenty(world, 4)
    assert world.store.conflicts >= 19          # they did collide
    assert all("above the allowance $200.00" in a.reasons[0] for a in answers if a.reservation_id is None)


def test_twenty_at_once_never_pass_the_slots():
    answers = twenty(World(allowance="10000.00", slots=3), 3)
    assert {a.reasons for a in answers if a.reservation_id is None} == {("3 of 3 job slots are in use",)}


def test_twenty_at_once_when_the_store_gives_up():
    world = World(attempts=1)                   # one wins, and the other 19 fail
    assert twenty(world, 1).count("contention") == 19


def test_the_race_is_real():
    """On a store that doesn't check for conflicts, the first two tests fail. So they do depend on the transaction."""
    for limits, fit in (({}, 4), ({"allowance": "10000.00", "slots": 3}, 3)):
        with pytest.raises(AssertionError):
            twenty(World(store=Careless, **limits), fit)


def test_twenty_at_once_with_one_job_id():
    world = World(allowance="10000.00", slots=20)
    assert sum(a.reservation_id is not None for a in together(world, 20, lambda i: world.reserve())) == 1
    assert world.budget() == (W, 1)


# ---------------------------------------------------------------- reserving

def test_a_reservation_records_what_was_decided():
    world = World()
    rid = world.reserve(approval=APPROVAL).reservation_id
    assert re.fullmatch("[0-9a-f]{32}", rid)
    assert world.budget() == (W, 1) and world.store.docs["budget/current"]["runners"] == {RUNNERS[0]: rid}
    text = json.dumps({**JOB, "approval": "none", "labels": {"job_id": "job-1"}}, sort_keys=True).replace(": ", ":").replace(", ", ",")
    assert world.store.docs[f"reservations/{rid}"] == {
        "state": "RESERVED", "job_id": "job-1", "e": "81.74", "w": "42.94", "incidents_usd": "0.00", "l_watch_s": 1800, "approval": APPROVAL,
        "reserved_at": "2027-01-10T12:00:00+00:00", "lease_expires": "2027-01-10T12:10:00+00:00",
        "deadline": "2027-01-11T04:30:00+00:00",                        # 59,400 s = 16.5 h later
        "create_requests": 0, "uid": None, "absent_since": None,
        "definition_sha256": hashlib.sha256(text.encode()).hexdigest(), "machine": JOB["machine"], "disks": JOB["disks"],
        "vm_overhead": JOB["vm_overhead"], "max_cost_usd_hard": JOB["max_cost_usd_hard"],
        "runner": RUNNERS[0], "token_expires": None, "runner_returned_at": None,
        "job_ended_at": None, "job_gone_at": None, "fin_requests": 0, "fin_uid": None, "fin_ended_at": None, "fin_gone_at": None,
        "no_finalization": False}


def test_the_last_cent_and_the_last_slot_can_be_used():
    assert World(allowance="62.94", slots=1).reserve().reservation_id
    assert World(allowance="62.93", slots=1).reserve().reservation_id is None


def test_a_refusal_writes_nothing():
    world = World()
    world.reserve("job-0")
    before = copy.deepcopy(world.store.docs)
    refused = [world.reserve("job-0"), world.reserve(max_cost_usd_hard="42.93"), world.reserve(max_wall_clock=None),
               world.reserve(tier="T4"), *(world.reserve(bad) for bad in ("", "A", "a/b", "../x", "a" * 64, "a\n", 7, None))]
    assert all(a.reservation_id is None and a.reasons for a in refused) and world.store.docs == before


def test_a_job_over_the_threshold_needs_a_complete_approval():
    world = World(threshold="81.73")            # E is $81.74
    for bad in (None, {}, True, "yes", {**APPROVAL, "approver": ""}, {**APPROVAL, "time": None}, {**APPROVAL, "time": 7}, {**APPROVAL, "more": "x"},
                {k: v for k, v in APPROVAL.items() if k != "build_id"}):
        assert "approval" in world.reserve(approval=bad).reasons[0]
    assert world.budget() == (0, 0)
    assert world.reserve(approval=APPROVAL).reservation_id


def test_a_definition_that_asks_for_a_person_needs_one_whatever_it_costs():
    world = World(threshold="1000.00")          # far above E and W
    before = copy.deepcopy(world.store.docs)
    for needs in ("human", None, "None", ""):   # only "none" says that nobody is needed
        for record in (None, {**APPROVAL, "approver": ""}):
            assert "needs a person's approval" in world.reserve(needs=needs, approval=record).reasons[0]
    assert world.store.docs == before
    rid = world.reserve(needs="human", approval=APPROVAL).reservation_id
    assert world.store.docs[f"reservations/{rid}"]["approval"] == APPROVAL
    assert world.reserve("job-2").reservation_id


def test_a_job_id_can_be_used_again_only_if_nothing_was_ever_sent_for_it():
    world = World()
    rid = world.reserve().reservation_id
    assert rid in world.reserve().reasons[0]
    settle(world)                               # nobody submitted it, so its account needn't wait
    assert world.state(rid) == "RELEASED" and world.doc(rid)["runner_returned_at"] and not world.store.docs["budget/current"]["runners"]
    again = world.reserve().reservation_id
    assert again not in (None, rid)
    world.submit(again)
    world.end(again)
    r.reconcile(world.store, again, "1.00", "manifest.json")
    assert again in world.reserve().reasons[0]                          # its results exist, for good
    for i, fault in enumerate(("refused", "never")):
        sent = world.reserve(f"sent-{i}").reservation_id
        world.batch.fault = fault
        world.submit(sent)
        settle(world)
        assert world.state(sent) == "RELEASED" and sent in world.reserve(f"sent-{i}").reasons[0]


@pytest.mark.parametrize("bad", [
    None, {}, {"committed": "0.00"}, {"committed": "0.00", "holders": []}, {"committed": 0, "holders": [], "runners": {}},
    {"committed": "-1.00", "holders": [], "runners": {}}, {"committed": "0.00", "holders": None, "runners": {}},
    {"committed": "0.00", "holders": ["a", "a"], "runners": {"x": "a"}}, {"committed": "0.00", "holders": [], "runners": {}, "more": 1},
    {"committed": "0.00", "holders": [], "runners": []}, {"committed": "0.00", "holders": [], "runners": {"x": "a", "y": "a"}},
    {"committed": "0.00", "holders": ["a"], "runners": {}}])
def test_a_missing_or_malformed_budget_stops_everything(bad):
    world = World()
    world.store.docs.pop("budget/current")
    if bad is not None:
        world.store.docs["budget/current"] = {"remainder": "0.00", "look": False, "bill_read_at": None, **bad}
    before = copy.deepcopy(world.store.docs)
    for act in (world.reserve, world.recover, world.follow):
        with pytest.raises(r.Broken):
            act()
    assert world.store.docs == before


@pytest.mark.parametrize("change", [{"remainder": None}, {"remainder": "-0.01"}, *({k: ...} for k in ("remainder", "look", "bill_read_at"))])
def test_a_budget_without_a_good_remainder_stops_everything(change):
    world = World()
    b = {**world.store.docs["budget/current"], **change}
    world.store.docs["budget/current"] = {k: v for k, v in b.items() if v is not ...}
    for act in (world.reserve, world.recover, lambda: r.compare(world.store, bill("0.00"), world.settings)):
        with pytest.raises(r.Broken):
            act()


def test_an_id_that_exists_already_is_never_used_again():
    world = World()
    rid = world.reserve().reservation_id
    r.secrets = types.SimpleNamespace(token_hex=lambda n: rid)
    try:
        with pytest.raises(r.Broken):
            world.reserve("job-2")
    finally:
        r.secrets = secrets
    assert world.budget() == (W, 1)
    world.audit()


def test_the_budget_is_opened_once():
    world = World()
    world.reserve()
    with pytest.raises(r.Broken):
        r.open_budget(world.store)
    assert world.budget() == (W, 1)


def test_the_settings_and_the_clock_are_checked():
    zero = 0 * MIN
    for timeout, grace in ((MIN, MIN), (2 * MIN, MIN), (zero, MIN), (-MIN, MIN)):
        with pytest.raises(ValueError):
            r.Settings("strathe-studies", "1", "0", "1", 1, timeout, grace, RUNNERS)
    for slots, runners, prices in ((1, RUNNERS[:1], {}), (2, RUNNERS[:3], {}), (1, RUNNERS[:1] * 2, {}), (1, (RUNNERS[0], RUNNERS[1].replace("studies", "ci")), {}),
                                   (1, (RUNNERS[0], "sa-build@strathe-studies.iam.gserviceaccount.com"), {}), (1, RUNNERS, {"disk-1": "0.10"}),
                                   (1, RUNNERS, {"7": 0.1}), (1, RUNNERS, {"7": "-1"})):
        with pytest.raises((ValueError, cost.Refused)):
            r.Settings("strathe-studies", "1", "0", "1", slots, MIN, 2 * MIN, runners, prices)
    assert r.Settings("strathe-studies", "1", "0", "1", 2, MIN, 2 * MIN, RUNNERS[:4], {"7": "0.10"})
    for name in ("overhead", "explained"):
        for bad in ("-1", "", None, 1.5):
            with pytest.raises(cost.Refused):
                r.Settings("strathe-studies", "1", "0", "1", 2, MIN, 2 * MIN, RUNNERS[:4], **{name: bad})
    world = World()
    world.now = START.replace(tzinfo=None)
    with pytest.raises(ValueError):
        world.reserve()
    assert world.budget() == (0, 0)


# ---------------------------------------------------------------- (b) to (e): submitting and recovering

def test_an_ordinary_job():
    world = World()
    rid = world.reserve().reservation_id
    assert world.submit(rid) == "SUBMITTED" == world.submit(rid)
    assert world.batch.made == [f"rsv-{rid}"] and world.store.docs[f"reservations/{rid}"]["uid"] == "uid-0"
    world.now += 60 * MIN
    assert world.recover() == {rid: "SUBMITTED"}
    world.audit()


def killed(world, act, at):
    """Run act and kill it at its at-th step. False if it ended before."""
    world.steps.seen, world.steps.stop_at = 0, at
    try:
        act()
    except Crash:
        return True
    finally:
        world.steps.stop_at = None
    return False


def settle(world):
    for _ in range(3):
        world.now += 11 * MIN
        world.recover()


def test_a_stop_at_every_step_between_the_reservation_and_the_uid():
    """(b) and (c), and then a stop at every step of each recovery too."""
    ends, first = set(), 0
    while True:
        first, second, ended = first + 1, 0, True
        while True:
            second, world = second + 1, World(allowance="62.94")        # money for one job only
            if not killed(world, lambda: world.submit(world.reserve().reservation_id), first):
                break
            ended = False
            world.audit()
            world.now += 11 * MIN
            again = killed(world, world.recover, second)
            world.audit()
            world.now += 3 * MIN
            again |= killed(world, world.recover, second)
            world.audit()
            settle(world)
            world.audit()
            for p, d in list(world.store.docs.items()):
                if p.startswith("reservations/"):
                    exists = f"rsv-{p.split('/')[1]}" in world.batch.all
                    ends.add((exists, d["state"], d["uid"] is not None))
                    # Nobody else can spend the money of a job that exists; if there is none, they can
                    assert (world.reserve("job-2").reservation_id is None) == exists
            if not again:
                break
        if ended:
            break
    assert first == 11                          # 10 steps: before and after the reservation, its reading, the count, the creation and the UID
    assert ends == {(True, "SUBMITTED", True), (False, "RELEASED", False)}


def test_a_lost_answer_is_settled_by_asking_again():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.fault = "lost"
    assert world.submit(rid) == "RESERVED"
    assert world.submit(rid) == "SUBMITTED" and len(world.batch.made) == 1
    assert world.store.docs[f"reservations/{rid}"]["uid"] == "uid-0"


def test_twenty_creates_at_once_make_one_job():
    world = World()
    rid = world.reserve().reservation_id
    assert set(together(world, 20, lambda i: world.submit(rid))) == {"SUBMITTED"}
    assert world.batch.made == [f"rsv-{rid}"]
    world.audit()


def test_it_is_released_only_after_two_absences_a_grace_period_apart():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.fault = "never"
    assert world.submit(rid) == "RESERVED"
    second = dt.timedelta(seconds=1)
    world.now = START + 10 * MIN - second
    assert world.recover() == {rid: "RESERVED"}                         # the lease is still running
    world.now = START + 10 * MIN
    assert world.recover() == {rid: "RECOVERING"}                       # first absence
    world.now += 2 * MIN
    assert world.recover() == {rid: "RECOVERING"} and world.budget() == (W, 1)      # exactly the grace period isn't longer than it
    world.now += second
    assert world.recover() == {rid: "RELEASED"} and world.budget() == (0, 0)
    assert world.recover() == {}


def test_the_grace_period_runs_from_answer_to_question():
    """A lookup that takes long mustn't shorten it at either end."""
    world = World()
    rid = world.reserve().reservation_id
    world.now += 10 * MIN
    look = world.batch.get

    def slow(name):
        found = look(name)
        world.now += 5 * MIN
        return found
    world.batch.get = slow
    assert world.recover() == {rid: "RECOVERING"}                       # answered at 15 min
    world.now = START + 16 * MIN
    assert world.recover() == {rid: "RECOVERING"}                       # asked 1 min later, answered 6 min later


def test_a_failed_lookup_releases_nothing():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.down = True
    for _ in range(5):
        world.now += 20 * MIN
        assert world.recover() == {rid: "lookup failed"}
        assert world.budget() == (W, 1)
    world.batch.down = False
    assert world.recover() == {rid: "RECOVERING"}                       # the failures counted for nothing
    world.batch.down = True
    world.now += 20 * MIN
    assert world.recover() == {rid: "lookup failed"} and world.budget() == (W, 1)


def test_nothing_is_created_once_the_lease_is_over_or_recovery_began():
    world = World()
    rid = world.reserve().reservation_id
    world.now += 10 * MIN
    assert world.submit(rid) == "RESERVED" and not world.batch.made
    world.recover()
    world.now = START                           # even a clock that goes back
    assert world.submit(rid) == "RECOVERING" and not world.batch.made


@pytest.mark.parametrize("what", ["the lease ends", "recovery begins", "it is given back"])
def test_nothing_is_created_if_it_is_over_while_the_request_is_rendered(what):
    world = World()
    rid = world.reserve().reservation_id

    def meanwhile(*args, **kw):
        if what == "it is given back":
            r.give_back(world.store, rid, "why")
        else:
            world.now += 10 * MIN
            if what == "recovery begins":
                world.recover()
                world.now = START               # so that only the state says so
        return "spec"
    r._request = meanwhile
    assert world.submit(rid) == {"the lease ends": "RESERVED", "recovery begins": "RECOVERING", "it is given back": "RELEASED"}[what]
    assert world.batch.made == [] and world.doc(rid)["create_requests"] == 0
    world.audit()


@pytest.mark.parametrize("what", ["the deadline", "ruled out"])
def test_no_finalization_is_created_if_it_is_over_while_the_request_is_rendered(what):
    world, rid = ended()

    def meanwhile(*args, **kw):
        if what == "ruled out":
            assert r.rule_out_finalization(world.store, rid)
        else:
            world.now = START + LIFE
        return "spec"
    r._request = meanwhile
    assert world.finalize(rid) == "TOO LATE" and world.batch.made == [f"rsv-{rid}"] and world.doc(rid)["fin_requests"] == 0
    world.audit()


def test_a_refused_job_gives_its_money_back():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.fault = "refused"
    assert world.submit(rid) == "RELEASED" == world.submit(rid)
    assert world.budget() == (0, 0) and not world.batch.made


def test_a_refusal_after_an_unanswered_request_releases_nothing():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.fault = "late"
    world.submit(rid)
    world.batch.fault = "refused"
    assert world.submit(rid) == "RESERVED" and world.budget() == (W, 1)
    world.batch.arrive()                        # the first request did create it
    world.now += 10 * MIN
    assert world.recover() == {rid: "SUBMITTED"}
    world.audit()


def test_a_lookup_that_fails_after_already_exists():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.fault = "lost"
    world.submit(rid)
    world.batch.down = True
    assert world.submit(rid) == "RESERVED" and world.budget() == (W, 1)
    world.batch.down, world.batch.get = False, lambda name: None        # it exists, and yet it isn't found
    assert world.submit(rid) == "RESERVED" and world.budget() == (W, 1)


# Another process acts between a request to Batch and what is done with its answer

def meanwhile(world, call, act):
    """While `call` is under way, `act` happens once. The answer is the one from before it."""
    real = getattr(world.batch, call)

    def slow(*args):
        setattr(world.batch, call, real)
        try:
            return real(*args)
        finally:
            act()
    setattr(world.batch, call, slow)


def test_an_answer_that_comes_after_the_job_ended_changes_nothing():
    world = World()
    rid = world.reserve().reservation_id

    def all_of_it():
        world.now += 10 * MIN
        assert world.recover() == {rid: "SUBMITTED"}
        world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
        assert world.end(rid) == {rid: "ENDED"}
    meanwhile(world, "create", all_of_it)
    assert world.submit(rid) == "ENDED" == world.state(rid)
    world.audit()


def test_a_refusal_that_comes_after_the_release_gives_nothing_back_twice():
    world = World()
    world.reserve("job-0")
    rid = world.reserve().reservation_id
    world.batch.fault = "refused"
    meanwhile(world, "create", lambda: settle(world))
    assert world.submit(rid) == "RELEASED"
    world.audit()


def test_an_answer_that_comes_after_the_release_registers_nothing():
    world = World()
    rid = world.reserve().reservation_id
    exists = []

    def released():
        exists.append(world.batch.all.pop(f"rsv-{rid}"))                # Batch doesn't show it, for far longer than the grace period
        settle(world)
        world.batch.all[f"rsv-{rid}"] = exists[0]
    meanwhile(world, "create", released)
    assert world.submit(rid) == "RELEASED" and world.store.docs[f"reservations/{rid}"]["uid"] is None
    assert r.cancel_unregistered(world.store, world.batch) == {f"rsv-{rid}": "cancelled"}


def test_another_jobs_uid_is_never_accepted():
    world = World()
    rid = world.reserve().reservation_id

    def other():
        world.store.docs[f"reservations/{rid}"].update(state="SUBMITTED", uid="uid-other")
    meanwhile(world, "create", other)
    with pytest.raises(r.Broken):
        world.submit(rid)


def test_an_absence_that_is_out_of_date_counts_for_nothing():
    world = World()
    rid = world.reserve().reservation_id
    world.now += 10 * MIN

    def another_watchdog():
        world.batch._make(f"rsv-{rid}")
        assert world.recover() == {rid: "SUBMITTED"}
    meanwhile(world, "get", another_watchdog)
    assert world.recover() == {rid: "SUBMITTED"}
    assert world.store.docs[f"reservations/{rid}"]["absent_since"] is None


def test_two_watchdogs_free_a_slot_once():
    world, rid = running()
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    meanwhile(world, "get", world.follow)
    assert world.follow() == {rid: "SUBMITTED"} and world.doc(rid)["job_gone_at"]
    world.finalize(rid)
    world.batch.turn(f"fin-{rid}", "SUCCEEDED")
    world.token(rid)                            # so that the account is still leased when the first one looks again
    meanwhile(world, "get", world.follow)
    assert world.follow() == {rid: "ENDED"}
    world.audit()


@pytest.mark.parametrize("error,answer", [("busy", "busy"), ("missing", "broken: Broken: there is no reservation"), ("bug", "broken: KeyError")])
def test_one_reservation_that_fails_doesnt_hold_up_the_others(error, answer):
    world = World()
    a, b = (world.reserve(j).reservation_id for j in ("job-a", "job-b"))
    lost = world.reserve("job-c").reservation_id
    for rid in (a, b):
        world.submit(rid)
        world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    run, calls = world.store.run, []

    def busy(change):
        calls.append(1)
        if len(calls) == 2:                     # the list of reservations is the first
            raise r.Contention
        return run(change)
    if error == "busy":
        world.store.run = busy
    elif error == "missing":
        del world.store.docs[f"reservations/{a}"]
    else:
        del world.store.docs[f"reservations/{a}"]["state"]
    got = world.follow()
    assert got[a].startswith(answer) and got[b] == "SUBMITTED" and world.doc(b)["job_gone_at"]
    if error != "busy":
        world.now += 11 * MIN
        got = world.recover()
        assert got[a].startswith(answer) and got[lost] == "RECOVERING"


# ---------------------------------------------------------------- (f) a job that shouldn't exist

def test_a_job_that_appears_after_the_release_is_cancelled():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.fault = "late"
    world.submit(rid)
    settle(world)
    assert world.state(rid) == "RELEASED"
    world.batch.arrive()                        # far later than any request may take
    assert r.cancel_unregistered(world.store, world.batch) == {f"rsv-{rid}": "cancelled"}
    assert world.batch.cancelled == [f"rsv-{rid}"]
    incident = {"kind": "a job without a live reservation", "job": f"rsv-{rid}", "uid": "uid-0", "reservation_state": "RELEASED"}
    assert world.store.docs["incidents/uid-0"] == incident
    assert r.cancel_unregistered(world.store, world.batch) == {f"rsv-{rid}": "ended"} and len(world.batch.cancelled) == 1


@pytest.mark.parametrize("state", ["CANCELLATION_IN_PROGRESS", "DELETION_IN_PROGRESS"])
def test_an_unregistered_job_that_is_stopping_gets_no_further_request(state):
    world = World()
    world.batch._make("stray")
    world.batch.turn("stray", state)
    assert r.cancel_unregistered(world.store, world.batch) == {"stray": "stopping"} and world.batch.cancelled == []
    assert world.store.docs["incidents/uid-0"]["job"] == "stray"        # it is on record all the same


def test_only_jobs_without_a_live_reservation_are_cancelled():
    world = World()
    good, fresh = (world.reserve(j).reservation_id for j in ("job-a", "job-b"))
    world.submit(good)
    world.batch.fault = "lost"
    world.submit(fresh)                         # it exists, and its UID isn't saved yet
    strays = ["rsv-" + "0" * 32, "someone-elses", f"rsv-{fresh}x"]
    for name in strays:
        world.batch._make(name)
    assert r.cancel_unregistered(world.store, world.batch) == {name: "cancelled" for name in strays}
    assert world.batch.cancelled == strays
    world.batch.all[f"rsv-{good}"] = ("uid-other", "RUNNING")           # the same name, but not the job that was registered
    assert r.cancel_unregistered(world.store, world.batch)[f"rsv-{good}"] == "cancelled"


def test_a_job_that_cant_be_cancelled_doesnt_protect_the_others():
    world = World()
    for name in ("one", "two", "three"):
        world.batch._make(name)
    real = world.batch.cancel

    def cancel(name):
        if name == "one":
            raise PermissionError("403")
        real(name)
    setattr(world.batch, "cancel", cancel)
    assert r.cancel_unregistered(world.store, world.batch) == {"one": "not cancelled: PermissionError", "two": "cancelled", "three": "cancelled"}


def test_a_cancellation_that_fails_is_reported_and_tried_again():
    world = World()
    world.batch._make("stray")
    world.batch.down = True
    assert r.cancel_unregistered(world.store, world.batch) == {"stray": "not cancelled: Unavailable"}
    assert "incidents/uid-0" in world.store.docs                        # recorded before the attempt
    world.store.docs["incidents/uid-0"]["note"] = "written by a person"
    world.batch.down = False
    assert r.cancel_unregistered(world.store, world.batch) == {"stray": "cancelled"}
    assert world.store.docs["incidents/uid-0"]["note"] == "written by a person"


# ---------------------------------------------------------------- (g) the end of a job, and its actual cost

def running(**limits):
    world = World(**limits)
    rid = world.reserve().reservation_id
    world.submit(rid)
    return world, rid


GOING = ("STATE_UNSPECIFIED", "QUEUED", "SCHEDULED", "RUNNING", "CANCELLATION_IN_PROGRESS", "DELETION_IN_PROGRESS")


@pytest.mark.parametrize("state", ["SUCCEEDED", "FAILED", "CANCELLED"])
def test_an_ended_job_frees_its_slot_and_keeps_its_money(state):
    """Only once its finalization has ended too."""
    world, rid = running(slots=1)
    for going in GOING:
        world.batch.turn(f"rsv-{rid}", going)
        assert world.follow() == {rid: "SUBMITTED"} and world.doc(rid)["job_ended_at"] is None
    world.batch.turn(f"rsv-{rid}", state)
    assert world.follow() == {rid: "SUBMITTED"} and world.budget() == (W, 1)
    assert world.doc(rid)["batch_state"] == state and world.doc(rid)["job_ended_at"] == world.doc(rid)["job_gone_at"] == world.now.isoformat()
    assert world.finalize(rid) == "STARTED"
    for going in GOING:
        world.batch.turn(f"fin-{rid}", going)
        assert world.follow() == {rid: "SUBMITTED"} and world.budget() == (W, 1) and world.reserve("job-2").reservation_id is None
    world.batch.turn(f"fin-{rid}", state)
    assert world.follow() == {rid: "ENDED"} and world.budget() == (W, 0) and world.doc(rid)["fin_batch_state"] == state
    assert world.reserve("job-2").reservation_id


def test_a_job_that_cant_be_seen_keeps_its_slot():
    world, rid = running()
    world.batch.down = True
    assert world.follow() == {rid: "lookup failed"}
    world.batch.down = False
    world.batch.all[f"rsv-{rid}"] = ("uid-other", "SUCCEEDED")
    assert world.follow() == {rid: "job missing"}
    world.batch.all.clear()
    assert world.follow() == {rid: "job missing"} and world.budget() == (W, 1)
    settle(world)                               # its UID is known, so recovery has no say in it
    assert world.state(rid) == "SUBMITTED" and world.budget() == (W, 1)
    fresh = world.reserve("job-2").reservation_id
    assert world.follow() == {rid: "job missing", fresh: "RESERVED"} and world.lists == 0      # nothing has ended, so nothing is listed


def test_the_actual_cost_replaces_w():
    world, rid = running()
    world.reserve("job-2")
    with pytest.raises(r.Broken):
        r.reconcile(world.store, rid, "12.345", "manifest.json")        # it is still running
    world.end(rid)
    for bad in ("-1", "", "1e3", 12.34, None):
        with pytest.raises(cost.Refused):
            r.reconcile(world.store, rid, bad, "manifest.json")
    for bad in (None, "", "COMPLETE.json"):     # no job is closed without a record
        with pytest.raises(ValueError):
            r.reconcile(world.store, rid, "12.34", bad)
    assert world.budget() == (2 * W, 1)
    assert r.reconcile(world.store, rid, "12.341", "manifest.json") is False and world.doc(rid)["record"] == "manifest.json"
    assert world.budget() == (W + Fraction("12.35"), 1)                 # rounded up to the cent
    assert r.reconcile(world.store, rid, "12.341", "manifest.json") is False             # asked twice, counted once
    assert world.budget() == (W + Fraction("12.35"), 1)
    with pytest.raises(r.Broken):
        r.reconcile(world.store, rid, "13.00", "manifest.json")
    world.audit()


def test_a_cost_above_w_is_counted_and_reported():
    for actual, above in (("42.94", False), ("42.941", True)):
        world, rid = running()
        world.end(rid, "FAILED")
        assert r.reconcile(world.store, rid, actual, "manifest.json") is above
        assert world.store.docs[f"reservations/{rid}"]["above_w"] is above
        assert world.budget()[0] == (Fraction("42.95") if above else W)


def test_documents_that_contradict_each_other_stop_the_change():
    world, rid = running()
    world.end(rid)
    world.store.docs["budget/current"]["committed"] = "42.93"           # less than the reservation holds
    with pytest.raises(r.Broken):
        r.reconcile(world.store, rid, "1.00", "manifest.json")
    with pytest.raises(r.Broken):
        world.submit("0" * 32)                                          # no such reservation
    world = World()
    rid = world.reserve().reservation_id
    full = world.store.docs["budget/current"]
    changes: dict
    world.batch.fault = "refused"
    for changes in ({"holders": []}, {"runners": {RUNNERS[1]: rid}}):
        world.store.docs["budget/current"] = {**full, **changes}
        world.batch.fault, world.doc(rid)["create_requests"] = "refused", 0
        with pytest.raises(r.Broken):
            world.submit(rid)
        assert world.state(rid) == "RESERVED"


# ---------------------------------------------------------------- the finalization, and the runner accounts (A-067, A-101)

LIFE = dt.timedelta(seconds=JOB["max_wall_clock"])
SECOND = dt.timedelta(seconds=1)


def ended(**limits):
    """A job that has ended, with nothing left of it."""
    world, rid = running(**limits)
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    assert world.follow() == {rid: "SUBMITTED"}
    return world, rid


def test_the_finalization_waits_until_the_vms_and_disks_are_gone():
    world, rid = running()
    assert world.finalize(rid) == "NOT YET"
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    world.left = {"job-1"}
    world.follow()
    assert world.doc(rid)["job_ended_at"] and world.doc(rid)["job_gone_at"] is None and world.finalize(rid) == "NOT YET"
    world.left = None                           # the list fails
    assert world.follow() == {rid: "lookup failed"} and world.finalize(rid) == "NOT YET"
    world.left, world.now = {"job-2", None}, world.now + MIN
    world.follow()
    assert world.doc(rid)["job_gone_at"] == world.now.isoformat() and world.batch.made == [f"rsv-{rid}"]
    assert world.finalize(rid) == "STARTED" == world.finalize(rid) and world.batch.made == [f"rsv-{rid}", f"fin-{rid}"]
    assert world.doc(rid)["fin_uid"] == "uid-1" and world.doc(rid)["fin_requests"] == 1
    assert r.cancel_unregistered(world.store, world.batch) == {}
    world.audit()


def test_the_list_is_asked_after_the_end():
    """What was gone before the job ended proves nothing: it could still make more."""
    world, rid = running()
    order, get, left = [], world.batch.get, world.remaining

    def job(name):
        order.append("batch")
        return get(name)

    def listed():
        order.append("list")
        return left()
    world.batch.get, world.remaining = job, listed
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    world.follow()
    assert order == ["batch", "list"]


def test_a_finalization_starts_only_before_the_deadline():
    world, rid = ended()
    world.now = START + LIFE - SECOND
    world.batch.fault = "never"
    assert world.finalize(rid) == "UNKNOWN"
    world.now = START + LIFE
    assert world.finalize(rid) == "TOO LATE" and world.batch.made == [f"rsv-{rid}"]
    settle_late(world)
    assert world.state(rid) == "ENDED" and world.finalize(rid) == "TOO LATE"


def settle_late(world):
    """Past the deadline and the longest request."""
    world.now = START + LIFE + MIN + SECOND
    return world.follow()


@pytest.mark.parametrize("fault,answer", [("lost", "UNKNOWN"), ("refused", "REFUSED")])
def test_a_finalization_can_be_asked_for_again(fault, answer):
    world, rid = ended()
    world.batch.fault = fault
    assert world.finalize(rid) == answer and world.doc(rid)["fin_uid"] is None
    assert world.finalize(rid) == "STARTED" and world.batch.made.count(f"fin-{rid}") == 1
    world.audit()


def test_a_finalization_whose_answer_was_lost_is_found():
    world, rid = ended()
    world.batch.fault = "lost"
    world.finalize(rid)
    assert r.cancel_unregistered(world.store, world.batch) == {}       # it is ours, though its UID isn't saved
    assert world.follow() == {rid: "SUBMITTED"} and world.doc(rid)["fin_uid"] == "uid-1"


def test_a_lookup_of_the_finalization_that_fails():
    world, rid = ended()
    world.batch.fault = "lost"
    world.finalize(rid)
    world.batch.down = True
    assert world.finalize(rid) == "UNKNOWN"
    world.batch.down, world.batch.get = False, lambda name: None
    assert world.finalize(rid) == "UNKNOWN" and world.doc(rid)["fin_uid"] is None


@pytest.mark.parametrize("asked", [False, True])
def test_without_a_finalization_the_slot_waits_until_none_can_start(asked):
    world, rid = ended()
    if asked:
        world.batch.fault = "never"
        world.finalize(rid)
    world.now = START + LIFE + MIN              # exactly the longest request: it may arrive just now
    assert world.follow() == {rid: "SUBMITTED"} and world.budget() == (W, 1)
    world.now += SECOND
    world.batch.down = True
    assert world.follow() == {rid: "lookup failed"} and world.budget() == (W, 1)
    world.batch.down = False
    assert world.follow() == {rid: "ENDED"} and world.budget() == (W, 0) and world.doc(rid)["no_finalization"]
    assert world.doc(rid)["runner_returned_at"] and r.all_gone(world.doc(rid))
    world.audit()


def test_a_finalization_that_arrives_in_the_last_minute_is_followed():
    world, rid = ended()
    world.batch.fault = "late"
    world.finalize(rid)
    world.batch.arrive()
    settle_late(world)
    assert world.state(rid) == "SUBMITTED" and world.doc(rid)["fin_uid"] == "uid-1" and r.cancel_unregistered(world.store, world.batch) == {}
    world.batch.turn(f"fin-{rid}", "FAILED")
    assert world.follow() == {rid: "ENDED"} and not world.doc(rid)["no_finalization"]


def test_a_finalization_that_arrives_after_all_that_is_cancelled():
    world, rid = ended()
    world.batch.fault = "late"
    world.finalize(rid)
    settle_late(world)
    assert world.state(rid) == "ENDED"
    world.batch.arrive()                        # far later than any request may take
    assert r.cancel_unregistered(world.store, world.batch) == {f"fin-{rid}": "cancelled"}
    assert world.store.docs["incidents/uid-1"]["reservation_state"] == "ENDED" and world.store.docs["sweep/open"] == {"resources": []}


def test_a_start_that_is_answered_after_the_end_registers_nothing():
    world, rid = ended()

    def over():
        there = world.batch.all.pop(f"fin-{rid}")
        settle_late(world)
        world.batch.all[f"fin-{rid}"] = there
    meanwhile(world, "create", over)
    assert world.finalize(rid) == "TOO LATE" and world.doc(rid)["fin_uid"] is None
    assert r.cancel_unregistered(world.store, world.batch) == {f"fin-{rid}": "cancelled"}


def test_a_request_during_the_last_lookup_keeps_the_slot():
    """The lookup that found nothing is older than the request."""
    world, rid = ended()
    world.now = START + LIFE + MIN + SECOND

    def another_clock():
        now, world.now = world.now, START + LIFE - SECOND
        world.finalize(rid)
        world.now = now
    meanwhile(world, "get", another_clock)
    assert world.follow() == {rid: "SUBMITTED"} and world.budget() == (W, 1)
    world.audit()


def test_a_finalization_that_nobody_asked_for_is_unregistered():
    world, rid = running()
    world.batch._make(f"fin-{rid}")             # before the record
    assert r.cancel_unregistered(world.store, world.batch) == {f"fin-{rid}": "cancelled"}
    world, rid = ended()
    world.batch._make(f"fin-{rid}")             # after it, but not by the coordinator
    settle_late(world)
    assert world.state(rid) == "SUBMITTED"      # while it runs, it keeps the slot
    assert r.cancel_unregistered(world.store, world.batch) == {f"fin-{rid}": "cancelled"}
    assert world.follow() == {rid: "ENDED"} and world.doc(rid)["fin_uid"] is None


def test_another_finalizations_uid_is_never_accepted():
    world, rid = ended()
    meanwhile(world, "create", lambda: world.doc(rid).update(fin_uid="uid-other"))
    with pytest.raises(r.Broken):
        world.finalize(rid)
    world.batch.turn(f"fin-{rid}", "SUCCEEDED")
    assert world.follow() == {rid: "job missing"} and world.budget() == (W, 1)
    assert r.cancel_unregistered(world.store, world.batch) == {f"fin-{rid}": "ended"}


def test_a_runner_account_comes_back_only_when_all_is_gone():
    world, rid = ended()
    world.finalize(rid)
    world.batch.turn(f"fin-{rid}", "SUCCEEDED")
    world.left = {"job-1"}
    assert world.follow() == {rid: "ENDED"} and world.budget() == (W, 0)
    assert world.store.docs["budget/current"]["runners"] == {RUNNERS[0]: rid} and not r.all_gone(world.doc(rid))
    assert world.doc(world.reserve("job-2").reservation_id)["runner"] == RUNNERS[1]
    world.left = None
    assert world.follow()[rid] == "lookup failed" and world.doc(rid)["fin_gone_at"] is None
    world.left = set()
    world.follow()
    assert world.doc(rid)["fin_gone_at"] == world.doc(rid)["runner_returned_at"] == world.now.isoformat() and r.all_gone(world.doc(rid))
    assert world.doc(world.reserve("job-3").reservation_id)["runner"] == RUNNERS[0]
    world.audit()


def test_a_runner_account_waits_for_its_last_token():
    world, rid = ended()
    world.finalize(rid)
    assert world.token(rid)
    until = world.now + 16 * MIN                # 15 min, and at most 1 min for making it
    assert world.doc(rid)["token_expires"] == until.isoformat()
    world.batch.turn(f"fin-{rid}", "SUCCEEDED")
    world.now = until
    assert world.follow() == {rid: "ENDED"} and world.doc(rid)["fin_gone_at"] and not world.doc(rid)["runner_returned_at"]
    assert r.reconcile(world.store, rid, "1.00", "manifest.json") is False      # closing it changes nothing about the account
    world.now += SECOND
    assert world.follow() == {rid: "RECONCILED"} and world.doc(rid)["runner_returned_at"] == world.now.isoformat() and world.follow() == {}


def test_a_token_is_only_for_the_running_job_and_its_own_account():
    world = World()
    rid = world.reserve().reservation_id
    assert not world.token(rid)                 # nothing was sent yet
    world.batch.fault = "lost"
    world.submit(rid)
    assert world.token(rid) and not world.token(rid, RUNNERS[1])        # it runs, though its UID isn't saved
    world.submit(rid)
    assert world.token(rid)
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    world.follow()
    assert not world.token(rid)
    world.finalize(rid)
    assert world.token(rid)
    world.now = START + LIFE - SECOND
    assert world.token(rid)
    world.now = START + LIFE
    assert not world.token(rid)
    world.now = START
    world.batch.turn(f"fin-{rid}", "SUCCEEDED")
    world.follow()
    assert not world.token(rid)


def test_a_list_from_before_the_finalization_proves_nothing_about_it():
    """While this watchdog's list is under way, the finalization starts and ends."""
    world, rid = running()
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    real = world.remaining

    def slow():
        before = real()
        world.remaining = real
        world.follow()
        world.finalize(rid)
        world.batch.turn(f"fin-{rid}", "SUCCEEDED")
        world.left = {"job-1"}
        world.follow()
        return before
    world.remaining = slow
    assert world.follow() == {rid: "ENDED"} and world.doc(rid)["fin_gone_at"] is None and world.doc(rid)["runner_returned_at"] is None


def test_a_token_during_the_return_keeps_the_account():
    world, rid = ended()
    world.finalize(rid)
    world.batch.turn(f"fin-{rid}", "SUCCEEDED")
    real, seen = world.remaining, []

    def left():
        seen.append(world.doc(rid)["fin_ended_at"])
        world.doc(rid)["token_expires"] = (world.now + MIN).isoformat()
        return real()
    world.remaining = left
    world.follow()
    assert seen[0] and world.doc(rid)["runner_returned_at"] is None


def test_the_account_of_a_job_that_may_still_appear_is_kept_until_it_could_do_nothing():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.fault = "late"
    world.submit(rid)
    settle(world)
    assert world.state(rid) == "RELEASED" and world.budget() == (0, 0) and rid in world.store.docs["budget/current"]["runners"].values()
    world.now = START + LIFE + MIN
    world.follow()
    assert not world.doc(rid)["runner_returned_at"]
    world.now += SECOND
    world.batch.arrive()
    assert world.follow() == {rid: "job running after its release"} and not world.doc(rid)["runner_returned_at"]
    r.cancel_unregistered(world.store, world.batch)
    world.left = {"job-1"}
    world.follow()
    assert not world.doc(rid)["runner_returned_at"]
    world.left = set()
    assert world.follow() == {rid: "RELEASED"} and world.doc(rid)["runner_returned_at"] and world.follow() == {}


def test_no_job_starts_without_a_free_account():
    world = World(slots=1)
    world.settings = r.Settings("strathe-studies", "200.00", "20.00", "100.00", 1, MIN, 2 * MIN, RUNNERS[:2])
    for n, job in enumerate(("a", "b")):
        rid = world.reserve(job).reservation_id
        world.submit(rid)
        world.left = {"a", "b"} if n else {"a"}
        world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
        world.left -= {job}
        world.follow()
        world.finalize(rid)
        world.batch.turn(f"fin-{rid}", "SUCCEEDED")
        world.left |= {job}
        world.follow()
    assert world.budget()[1] == 0 and world.reserve("c").reasons == ("every runner account is still leased",)
    world.left = {"b"}
    world.follow()
    assert world.doc(world.reserve("c").reservation_id)["runner"] == RUNNERS[0]


def test_twenty_at_once_get_twenty_accounts():
    world = World(allowance="10000.00", slots=20)
    twenty(world, 20)
    assert len(world.store.docs["budget/current"]["runners"]) == 20
    with pytest.raises(AssertionError):         # the race is real
        twenty(World(allowance="10000.00", slots=20, store=Careless), 20)


@pytest.mark.parametrize("which", ["uid", "fin_uid"])
def test_a_cancellation_that_the_manifest_doesnt_name_keeps_the_reservation_open(which):
    world, rid = running()
    world.batch.turn(f"rsv-{rid}", "CANCELLED" if which == "uid" else "SUCCEEDED")
    world.follow()
    world.finalize(rid)
    world.batch.turn(f"fin-{rid}", "SUCCEEDED" if which == "uid" else "CANCELLED")
    world.follow()
    uid, before = world.doc(rid)[which], world.budget()
    for named in ((), ("uid-other",)):
        with pytest.raises(r.Broken, match="NO_MANIFEST"):
            r.reconcile(world.store, rid, "1.00", "manifest.json", named)
    assert world.budget() == before and world.state(rid) == "ENDED"
    other = copy.deepcopy(world.store.docs)
    assert r.reconcile(world.store, rid, "1.00", "manifest.json", (uid,)) is False
    with pytest.raises(r.Broken):               # asked again with the other record
        r.reconcile(world.store, rid, "1.00", "NO_MANIFEST.json")
    world.store.docs = other
    assert r.reconcile(world.store, rid, "1.00", "NO_MANIFEST.json") is False


def test_a_manifest_closes_the_reservation_while_a_disk_is_still_being_deleted():
    """The manifest is written, so nothing about the job is open. The runner account still waits."""
    world, rid = ended()
    world.finalize(rid)
    world.batch.turn(f"fin-{rid}", "SUCCEEDED")
    world.left = {"job-1"}
    world.follow()
    assert r.reconcile(world.store, rid, "1.00", "manifest.json") is False and not world.doc(rid)["runner_returned_at"]


def test_two_followers_at_once_give_the_account_back_once():
    """The second one comes whole between any two transactions of the first."""
    k, hits = 1, 0
    while True:
        world, rid = ended()
        world.finalize(rid)
        world.batch.turn(f"fin-{rid}", "SUCCEEDED")
        real, calls = world.store.run, []

        def run(change):
            calls.append(1)
            if len(calls) == k:
                world.store.run = real
                world.follow()
                world.store.run = run
            return real(change)
        world.store.run = run
        answers = world.follow()
        world.store.run = real
        if len(calls) < k:
            break
        assert not [x for x in answers.values() if x.startswith(("broken", "busy", "lookup"))], (k, answers)
        assert world.doc(rid)["runner_returned_at"] and world.store.docs[r.BUDGET]["runners"] == {}
        k, hits = k + 1, hits + 1
    assert hits > 2


def test_a_closed_reservation_takes_no_cancellation():
    world, rid = running()
    world.end(rid)
    r.reconcile(world.store, rid, "1.00", "manifest.json")
    before = copy.deepcopy(world.store.docs)
    assert world.store.run(lambda tx: r.record_cancellation(tx, rid, f"fin-{rid}", "uid-1", "late", START)) is False and world.store.docs == before


def test_the_first_reason_for_a_cancellation_stays_and_its_time_is_never_after_the_deadline():
    world, rid = running()
    first = {"reason": "the first", "crossed": START}
    world.store.run(lambda tx: r.record_cancellation(tx, rid, f"rsv-{rid}", "uid-0", **first))
    world.batch.turn(f"rsv-{rid}", "CANCELLED")
    world.follow()
    assert world.store.docs["cancellations/uid-0"]["reason"] == "the first"
    d = world.doc(rid)
    assert r.not_ours("CANCELLED", d, START + LIFE + MIN)["crossed"] == START + LIFE and r.not_ours("CANCELLED", d, START)["crossed"] == START


def test_there_is_no_manifest_only_once_nothing_can_run():
    world, rid = ended()
    world.finalize(rid)
    world.batch.turn(f"fin-{rid}", "FAILED")
    world.left = {"job-1"}
    world.follow()
    with pytest.raises(r.Broken):
        r.reconcile(world.store, rid, "1.00", "NO_MANIFEST.json")
    world.left = set()
    world.follow()
    assert r.reconcile(world.store, rid, "1.00", "NO_MANIFEST.json") is False


def test_until_when_w_pays_for_the_vms_and_disks():
    """L is 30 minutes."""
    world, rid = running()
    half = 30 * MIN
    assert r.accounted_until(world.doc(rid)) == START + LIFE + half
    world.now = START + MIN
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    world.follow()
    assert r.accounted_until(world.doc(rid)) == START + MIN + half
    world.finalize(rid)
    assert r.accounted_until(world.doc(rid)) == START + LIFE + half
    world.now = START + 2 * MIN
    world.batch.turn(f"fin-{rid}", "SUCCEEDED")
    world.follow()
    assert r.accounted_until(world.doc(rid)) == START + 2 * MIN + half
    assert r.accounted_until({**world.doc(rid), "fin_ended_at": (START + 2 * LIFE).isoformat()}) == START + LIFE + half
    assert r.accounted_until({**world.doc(rid), "state": "RELEASED"}) is None


def test_the_definitions_hash():
    assert r.definition_sha256({"b": "é", "a": [1, None]}) == hashlib.sha256(b'{"a":[1,null],"b":"\\u00e9"}').hexdigest()
    world = World()
    before = copy.deepcopy(world.store.docs)
    for bad in (float("nan"), {1, 2}):
        assert "can't be written as JSON" in world.reserve(purpose=bad).reasons[0] and world.store.docs == before


def test_a_disk_that_stays_beyond_the_deadline_keeps_the_slot():
    world, rid = running()
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    world.left = {"job-1"}
    world.follow()
    assert settle_late(world) == {rid: "SUBMITTED"} and world.budget() == (W, 1) and not world.doc(rid)["no_finalization"]
    world.left = set()
    world.follow()
    assert world.follow() == {rid: "ENDED"} and world.budget() == (W, 0)


def test_no_finalization_starts_after_the_end_even_if_the_clock_goes_back():
    world, rid = ended()
    settle_late(world)
    world.now = START
    assert world.finalize(rid) == "TOO LATE" and world.batch.made == [f"rsv-{rid}"]


def test_the_first_jobs_times_stay():
    world, rid = ended()
    before = world.doc(rid)["job_ended_at"], world.doc(rid)["job_gone_at"]
    world.finalize(rid)
    world.now += MIN
    world.batch.turn(f"fin-{rid}", "SUCCEEDED")
    world.follow()
    assert (world.doc(rid)["job_ended_at"], world.doc(rid)["job_gone_at"]) == before != (world.now.isoformat(),) * 2
    assert not r.all_gone({**world.doc(rid), "fin_gone_at": None}) and not r.all_gone({"fin_gone_at": None, "no_finalization": True, "job_gone_at": None})


def test_a_list_that_nobody_needs_isnt_asked_for():
    """So a list that fails says nothing about a job that is running."""
    world, rid = running()
    world.left = None
    assert world.follow() == {rid: "SUBMITTED"} and world.lists == 0
    world.left = set()
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    world.follow()
    world.left, asked = None, world.lists
    assert world.follow() == {rid: "SUBMITTED"} and world.lists == asked       # it waits for its finalization, not for a disk


def test_a_reservation_that_is_busy_at_the_second_reading_doesnt_hold_up_the_others():
    world = World()
    a, b = (world.reserve(j).reservation_id for j in ("job-a", "job-b"))
    for rid in (a, b):
        world.submit(rid)
        world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    run, calls = world.store.run, []

    def busy(change):
        calls.append(1)
        if len(calls) == 6:                     # the list, then a read and a write for each, and then the second reading
            raise r.Contention
        return run(change)
    world.store.run = busy
    world.follow()
    assert world.doc(a)["job_ended_at"] and not world.doc(a)["job_gone_at"] and world.doc(b)["job_gone_at"]


def test_the_account_of_a_request_that_never_arrived_comes_back():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.fault = "never"
    world.submit(rid)
    settle(world)
    assert world.follow() == {rid: "released; its runner account waits"}
    settle_late(world)
    assert world.doc(rid)["runner_returned_at"] and world.store.docs["budget/current"]["runners"] == {}


def test_a_token_after_the_release_or_the_end_is_refused():
    world = World()
    rid = world.reserve().reservation_id
    world.batch.fault = "never"
    world.submit(rid)
    settle(world)
    assert world.state(rid) == "RELEASED" and not world.token(rid)
    world, rid = ended()
    assert not world.token(rid)                 # between the two jobs
    world.finalize(rid)
    world.doc(rid)["fin_ended_at"] = world.now.isoformat()
    assert not world.token(rid)


def test_a_finalization_needs_the_record_and_a_request():
    world, rid = ended()
    world.finalize(rid)
    world.doc(rid)["job_gone_at"] = None
    assert r.cancel_unregistered(world.store, world.batch) == {f"fin-{rid}": "cancelled"}


def test_a_charge_never_goes_backwards():
    """The watchdog's list was older than the coordinator's last charge."""
    world = World(allowance="900.00")
    seen(world)
    world.now = START + 3 * HOUR
    world.reserve("a")
    r.resources_gone(world.store, set(), START + 2 * HOUR)
    world.reserve("b")
    assert world.budget()[0] == 2 * W + Fraction("0.30") + LATER and world.store.docs["incidents/7"]["charged_until"] == world.now.isoformat()


# ---------------------------------------------------------------- resources that nothing accounts for (A-068, A-101)

HOUR = 60 * MIN
LATER = Fraction("1.70")                        # what a resource of $0.10 an hour costs until a new job's deadline and L_watch: 16.5 h + 0.5 h


def seen(world, resource_id="7", rate="0.10", created=START, what="disk d", job_id=None):
    r.record_resource(world.store, resource_id, what, created, None if rate is None else Fraction(rate), job_id)


def test_a_forgotten_resource_is_charged_once_for_each_hour():
    world = World(allowance="900.00")
    seen(world)
    world.now = START + 3 * HOUR
    world.reserve("a")
    assert world.budget()[0] == W + Fraction("0.30") + LATER
    i = world.store.docs["incidents/7"]
    assert (i["charged_until"], i["cost_usd"]) == (world.now.isoformat(), "0.300000000")
    world.reserve("b")
    assert world.budget()[0] == 2 * W + Fraction("0.30") + 2 * LATER    # no time has passed
    world.now += HOUR
    seen(world)
    world.reserve("c")
    assert world.budget()[0] == 3 * W + Fraction("0.40") + 3 * LATER
    world.now += 2 * HOUR
    assert r.resources_gone(world.store, set(), world.now) == {}
    world.now += 5 * HOUR
    assert r.resources_gone(world.store, set(), world.now) == {}        # the first time stays
    world.reserve("d")
    assert world.budget()[0] == 4 * W + Fraction("0.60") + 3 * LATER and world.store.docs["sweep/open"] == {"resources": []}
    world.reserve("e")
    assert world.budget()[0] == 5 * W + Fraction("0.60") + 3 * LATER
    seen(world)                                 # Google lists it again after all: the time in between counts
    world.reserve("f")
    assert world.budget()[0] == 6 * W + Fraction("1.10") + 4 * LATER and world.store.docs["incidents/7"]["gone_at"] is None


def test_many_reservations_dont_round_up_many_times():
    world = World(allowance="9000.00", slots=20)
    seen(world, rate="0.001")
    for n in range(20):
        world.now += HOUR
        world.reserve(f"j{n}")
    assert world.budget()[0] == 20 * W + Fraction("0.02") + 20 * Fraction("0.02")       # 17 h x $0.001, rounded up


def test_what_is_charged_counts_towards_the_allowance():
    for allowance, fits in (("65.14", True), ("65.13", False)):          # 20 + 42.94 + 5 x 0.10 + 17 x 0.10
        world = World(allowance=allowance)
        seen(world)
        world.now += 5 * HOUR
        before = copy.deepcopy(world.store.docs)
        assert (world.reserve().reservation_id is not None) == fits
        assert fits or world.store.docs == before                       # a refusal writes nothing, so the hours are still to be charged


def test_a_resource_without_a_price_stops_every_reservation_until_a_person_gives_one():
    world = World(allowance="900.00")
    seen(world, rate=None, what="snapshot s")
    before = copy.deepcopy(world.store.docs)
    for prices in ({}, {"8": "0.10"}):
        world.settings = dataclasses.replace(world.settings, given_prices=prices)
        assert "snapshot s, ID 7, has no price" in world.reserve().reasons[0] and world.store.docs == before
    r.resources_gone(world.store, set(), START + HOUR)
    assert world.reserve().reservation_id is None                       # also once it is gone: it did cost something
    world.settings = dataclasses.replace(world.settings, given_prices={"7": "0.25"})
    world.now += 2 * HOUR
    assert world.reserve().reservation_id and world.budget()[0] == W + Fraction("0.25")


def test_an_unregistered_job_doesnt_stop_reservations():
    world = World()
    world.batch._make("stray")
    r.cancel_unregistered(world.store, world.batch)
    assert "incidents/uid-0" in world.store.docs and world.reserve().reservation_id and world.budget()[0] == W


def kept_vm(rate="0.20", created=START, type_="n2-standard-4"):
    return {"type": type_, "disks": [{"type": "pd-ssd", "size_bytes": 1}], "created": created.isoformat(), "usd_per_hour": rate}


def test_a_vm_is_kept_with_when_it_was_last_seen():
    world = World()

    def see(minute, **listed):
        r.record_vms(world.store, "x", {k[1:]: v for k, v in listed.items()}, START + minute * MIN)
        return world.store.docs.get("vms/x")

    def seen(minute, **v):
        return {**kept_vm(**v), "seen": (START + minute * MIN).isoformat()}
    assert see(0) is None                                               # nothing to keep, nothing written
    assert see(1, _7=kept_vm()) == {"7": seen(1)}
    assert see(6, _7=kept_vm(), _8=kept_vm()) == {"7": seen(6), "8": seen(6)}
    assert see(11, _8=kept_vm()) == {"7": seen(6), "8": seen(11)}       # 7 is gone, and stays
    assert see(9, _8=kept_vm()) == {"7": seen(6), "8": seen(11)}        # a slower run of the watchdog
    dear = {"rate": "0.40", "type_": "n2-standard-8"}
    assert see(12, _8=kept_vm(**dear))["8"] == seen(12, **dear)
    assert see(13, _8=kept_vm())["8"] == seen(13, **dear)               # it isn't cheaper for what it was before
    assert see(14, _8=kept_vm(None))["8"] == seen(14, **dear)
    assert see(15, _9=kept_vm(None))["9"] == seen(15, rate=None)
    assert see(16, _9=kept_vm("0.01"))["9"] == seen(16, rate="0.01")
    before = copy.deepcopy(world.store.docs)
    for bad in ({"_7": kept_vm(created=START + MIN)}, {"_x": kept_vm()}):
        with pytest.raises((r.Broken, ValueError)):
            see(20, **bad)
    assert world.store.docs == before


def test_a_higher_price_counts_and_a_lower_one_doesnt():
    world = World()
    seen(world, rate=None)
    for rate, want in (("0.10", "0.100000000"), ("0.20", "0.200000000"), ("0.10", "0.200000000"), (None, "0.200000000")):
        seen(world, rate=rate)
        assert world.store.docs["incidents/7"]["usd_per_hour"] == want
    assert world.store.docs["sweep/open"] == {"resources": ["7"]}


def test_one_id_is_one_resource():
    world = World()
    seen(world)
    for changes in ({"what": "vm d"}, {"created": START + MIN}):
        with pytest.raises(r.Broken):
            seen(world, **changes)
    for bad in ("", "d", "7/8", "7" * 21, 7, None, "7\n"):
        with pytest.raises(ValueError):
            seen(world, bad)


def test_an_incident_that_is_missing_stops_reservations_and_not_the_others():
    world = World()
    seen(world)
    seen(world, "8")
    del world.store.docs["incidents/7"]
    assert list(r.resources_gone(world.store, set(), START + HOUR)) == ["7"] and world.store.docs["incidents/8"]["gone_at"]
    with pytest.raises(r.Broken):
        world.reserve()
    for bad in (None, {}, {"resources": None}):
        world.store.docs["sweep/open"] = bad
        with pytest.raises(r.Broken):
            world.reserve()


def test_a_resource_that_is_found_during_a_reservation_isnt_missed():
    """As in Firestore, the reservation runs again, because the list that it read has changed."""
    world = World()
    real = r.cost.decide
    first: list = []

    def decide(*args):
        if not first:
            first.append(1)
            seen(world, rate=None)
        return real(*args)
    r.cost.decide = decide
    try:
        assert "has no price" in world.reserve().reasons[0]
    finally:
        r.cost.decide = real


# ---------------------------------------------------------------- what open incidents will still cost (A-104, P-0.11 i)

def test_what_an_open_incident_will_still_cost_is_kept_back():
    """Of all that aren't gone, at their own price, until the new job's deadline plus L_watch: 17 hours. 17 x (0.10 + 0.0333) = 2.2661, so $2.27."""
    for allowance, fits in (("65.21", True), ("65.20", False)):         # 20 + 42.94 + 2.27
        world = World(allowance=allowance)
        seen(world)
        seen(world, "8", rate=None)
        seen(world, "9", rate="5.00")
        r.resources_gone(world.store, {"7", "8"}, START)                # it was gone at once, so it costs nothing any more
        world.settings = dataclasses.replace(world.settings, given_prices={"8": "0.0333"})
        before, answer = copy.deepcopy(world.store.docs), world.reserve()
        if not fits:
            assert "come to $65.21, above the allowance $65.20" in answer.reasons[0] and world.store.docs == before
            continue
        assert world.doc(answer.reservation_id)["incidents_usd"] == "2.27" and world.budget() == (W + Fraction("2.27"), 1)
        world.audit()


def test_a_longer_job_keeps_back_more():
    world = World(allowance="900.00")
    seen(world)
    rid = world.reserve(max_wall_clock=2 * 59_400, max_cost_usd_hard="200.00").reservation_id
    assert world.doc(rid)["incidents_usd"] == "3.35"                    # 33 h + 0.5 h


@pytest.mark.parametrize("how", ["given back", "refused", "never there", "reconciled"])
def test_what_was_kept_back_comes_back_with_the_reservation(how):
    """And what the resource did cost by then is charged by the next one, so it isn't lost."""
    world = World(allowance="900.00")
    seen(world)
    rid = world.reserve().reservation_id
    assert world.budget()[0] == W + LATER
    if how == "given back":
        assert r.give_back(world.store, rid, "no") == "RELEASED"
    elif how == "refused":
        world.batch.fault = "refused"
        assert world.submit(rid) == "RELEASED"
    elif how == "never there":
        settle(world)
    else:
        world.submit(rid)
        world.end(rid)
        r.reconcile(world.store, rid, "10.00", "manifest.json")
    left = Fraction("10.00") if how == "reconciled" else 0
    assert world.budget()[0] == left
    world.audit()
    world.now = START + 10 * HOUR
    world.reserve("next")
    assert world.budget()[0] == left + W + LATER + 1                    # 10 h x $0.10


def test_a_job_whose_length_is_malformed_is_refused_beside_an_open_incident():
    world = World()
    seen(world)
    for bad in (None, "59400", 0, -1, 1.5, True):
        assert "max_wall_clock" in world.reserve(max_wall_clock=bad).reasons[0]


# ---------------------------------------------------------------- the bill (A-104, P-0.11 h)

def bill(total, read_at=START, **jobs):
    return r.Bill(total, jobs, read_at)


def month(jobs=(), resources=(), **settings):
    """Documents by hand. jobs: (job_id, W, state, what this project was billed for it when it was settled). resources: (job_id label, charged)."""
    world = World(allowance="900.00")
    world.settings = dataclasses.replace(world.settings, **settings)
    for n, (job_id, w, state, settled) in enumerate(jobs):
        world.store.docs[f"reservations/{n:032x}"] = {"job_id": job_id, "w": w, "state": state, "in_project_usd": settled}
    for n, (label, charged) in enumerate(resources):
        world.store.docs[f"incidents/{n}"] = {"job_id": label, "cost_usd": charged}
    world.store.docs["incidents/uid-1"] = {"kind": "a job without a live reservation", "job": "x", "uid": "uid-1", "reservation_state": None}
    return world


def compared(world, total, **jobs):
    got = r.compare(world.store, bill(total, **jobs), world.settings)
    b = world.store.docs["budget/current"]
    assert got == (b["remainder"], b["look"])
    return got[0]


def test_the_examples_of_the_plans_readers():
    """The data-engineer's: a job cost $100 and a forgotten disk $10. Its file in ledger/actual/ is there, but its reservation is still open: it
    is taken off once, and $110 is held. The physics-engineer's: a disk that an open job left behind. $37.90 were spent, and taking the disk
    off twice would hold $35.00."""
    assert compared(month([("a", "100.00", "ENDED", None)]), "110.00", a="100.00") == "10.00"
    assert compared(month([("a", "100.00", "RECONCILED", "100.00")]), "110.00", a="100.00") == "10.00"
    world = month([("a", "5.00", "ENDED", None)], [("a", "3.00")], overhead="25.00")
    assert compared(world, "37.90", a="7.90") == "5.00"                 # W 5 + the disk 3 + 5 + the overhead line 25 = 38.00
    world.store.docs[f"reservations/{0:032x}"].update(state="RECONCILED", in_project_usd="7.90")
    assert compared(world, "37.90", a="7.90") == "2.00"                 # now the job's 7.90 and the disk's 3 are both held: 7.90 + 3 + 2 + 25 = 37.90


def test_a_charge_that_arrives_after_the_job_was_settled_is_in_the_next_remainder_once():
    """(h). Each check sets the amount anew, it is never below zero, and it counts in the next reservation."""
    world = month([("a", "20.00", "RECONCILED", "10.00")], explained="5.00")
    assert compared(world, "10.00", a="10.00") == "0.00"
    for _ in range(3):
        assert compared(world, "13.50", a="13.50") == "3.50"            # not 7.00 at the second check
    before = copy.deepcopy(world.store.docs)
    world.settings = dataclasses.replace(world.settings, allowance="66.43")
    assert "come to $66.44, above" in world.reserve("next").reasons[0] and world.store.docs == before      # 20 + 42.94 + 3.50
    world.settings = dataclasses.replace(world.settings, allowance="66.44")
    assert world.reserve("next").reservation_id
    assert compared(world, "9.00") == "0.00" and world.budget()[0] == W                # it is no part of the committed total


def test_what_isnt_taken_off():
    world = month([("a", "5.00", "RELEASED", None), ("b", "5.00", "SUBMITTED", None), ("c", "9.00", "RECONCILED", "4.00")],
                  [(None, "2.00"), ("", "1.000000001"), ("gone", "0.50")])
    # 100, less b's rows, c as it was settled, the disk without a label at $1.01 as it was charged, and that of a job without a reservation
    assert compared(world, "100.00", a="3.00", b="4.50", c="8.00", stranger="7.00") == str(cost.round_up(Fraction("100") - Fraction("4.50") - 4 - Fraction("1.01") - Fraction("0.50")))
    assert compared(world, "100.00", b="50.00") == "89.49"              # b's rows are above its W, so only W is held for them
    assert compared(world, "2.001") == "0.00" and compared(world, "5.511") == "0.01"


def test_what_is_held_is_never_less_than_the_bill():
    """20,000 random months. The truth is made up here, piece by piece, and what is held is summed again from the documents."""
    rng, exact = random.Random(1104), 0

    def cents(top):
        return Fraction(rng.randrange(top * 100), 100) if rng.random() < 0.8 else Fraction(0)
    for _ in range(20_000):
        jobs, resources, rows, total, overhead = [], [], {}, Fraction(0), cents(25)
        for n in range(rng.randrange(5)):
            w, state = cents(40), rng.choice(["RESERVED", "RECOVERING", "SUBMITTED", "ENDED", "RECONCILED", "RELEASED"])
            spent, disk, late = w * Fraction(rng.randrange(101), 100), cents(9), cents(5) if state == "RECONCILED" else 0
            if disk:                            # left behind. The watchdog may not have said whose it was, and the charge can be above or below the bill
                resources.append((rng.choice([f"j{n}", f"j{n}", None]), str(cost.round_up(disk * rng.choice([1, 1, Fraction(3, 2)])))))
            rows[f"j{n}"] = str(cost.round_up(spent + disk + late))
            jobs.append((f"j{n}", str(cost.round_up(w)), state, str(cost.round_up(spent + disk * rng.randrange(2)))))
            total += Fraction(rows[f"j{n}"])
        for _ in range(rng.randrange(3)):
            charged = cents(9)
            resources.append(("", str(cost.round_up(charged))))
            total += charged
        total += cents(40)
        store = FakeStore()
        r.open_budget(store)
        world = month(jobs, resources, overhead=str(cost.round_up(overhead)))
        remainder = Fraction(compared(world, str(cost.round_up(total)), **rows))
        held = overhead + sum(Fraction(x) for _, x in resources) + sum(
            (Fraction(settled if state == "RECONCILED" else w) for _, w, state, settled in jobs if state != "RELEASED"), Fraction(0))
        assert held + remainder >= total
        assert remainder <= total
        exact += held + remainder == total and remainder > 0
    assert exact > 1000                         # so it often holds not a cent too much


def test_a_label_that_was_said_once_stays():
    world = World()
    seen(world)
    assert world.store.docs["incidents/7"]["job_id"] is None
    seen(world, job_id="a")
    seen(world)
    assert world.store.docs["incidents/7"]["job_id"] == "a"


def test_a_large_remainder_stops_studies_until_a_person_has_looked():
    """Above 10% of the total or above $5 (section 2c). strathe-ci's jobs aren't studies."""
    for total, off, look in (("40.00", "36.00", False), ("40.00", "35.99", True), ("100.00", "95.00", False), ("100.00", "94.99", True), ("0.00", "0.00", False),
                             ("0.05", "0.00", True)):
        world = month([("a", "100.00", "RECONCILED", off)])
        assert r.compare(world.store, bill(total), world.settings)[1] is look
        assert (world.reserve().reservation_id is None) is look
    rest = Fraction(world.store.docs["budget/current"]["remainder"])
    assert rest == Fraction("0.05") and "a person must find out why" in world.reserve().reasons[0]
    for explained, fits in (("0.04", False), ("0.05", True)):
        world.settings = dataclasses.replace(world.settings, explained=explained)
        assert (world.reserve("b").reservation_id is not None) is fits
    ci = tuple(x.replace("studies", "ci") for x in RUNNERS)
    world.settings = dataclasses.replace(world.settings, project="strathe-ci", runners=ci, explained="0.00", approval_threshold="500.00")
    assert world.reserve("c").reservation_id


def test_the_overhead_line_is_held_back():
    for allowance, fits in (("77.94", True), ("77.93", False)):         # 20 + 42.94 + 15
        world = World(allowance=allowance)
        world.settings = dataclasses.replace(world.settings, overhead="15.00")
        assert (world.reserve().reservation_id is not None) == fits


def test_an_older_bill_never_replaces_a_newer_one():
    """A job can be settled by a bill that was read after the one that a check still has in hand."""
    world, rid = running()
    world.end(rid)
    assert r.compare(world.store, bill("3.00", START + HOUR), world.settings) == ("3.00", True)
    r.reconcile(world.store, rid, "12.00", "manifest.json", in_project_usd="10.00", read_at=START + 3 * HOUR)
    before = copy.deepcopy(world.store.docs)
    with pytest.raises(r.OldBill):
        r.compare(world.store, bill("9.00", START + 3 * HOUR - SECOND), world.settings)
    assert world.store.docs == before
    assert r.compare(world.store, bill("11.00", START + 3 * HOUR), world.settings) == ("1.00", False)       # 10 of the 12 are in this project
    world.reserve("other")
    for path, d in list(world.store.docs.items()):                      # nor is a job settled by one: the check took off what its own bill shows
        if d.get("job_id") == "other":
            world.submit(path[13:])
            world.end(path[13:])
            before = copy.deepcopy(world.store.docs)
            old: tuple = ({"in_project_usd": "1.00", "read_at": START + 3 * HOUR - SECOND}, {"read_at": START + HOUR}, {})
            for how in old:
                with pytest.raises(r.OldBill):
                    r.reconcile(world.store, path[13:], "1.00", "manifest.json", **how)
            for how in ({"in_project_usd": "1.00"}, {"in_project_usd": "1.00", "read_at": (START + 9 * HOUR).replace(tzinfo=None)}):
                with pytest.raises(ValueError):
                    r.reconcile(world.store, path[13:], "1.00", "manifest.json", **how)
            assert world.store.docs == before
            r.reconcile(world.store, path[13:], "1.00", "manifest.json", in_project_usd="1.00", read_at=START + 3 * HOUR)
    assert world.store.docs["budget/current"]["bill_read_at"] == (START + 3 * HOUR).isoformat()
    with pytest.raises(ValueError):
        r.compare(world.store, bill("1.00", START.replace(tzinfo=None)), world.settings)
    for bad in ("-1", None, 1.0):
        with pytest.raises(cost.Refused):
            r.compare(world.store, bill(bad), world.settings)
        with pytest.raises(cost.Refused):
            r.compare(world.store, bill("1.00", a=bad), world.settings)


def test_what_is_held_is_never_less_than_the_last_checks_bill_whenever_jobs_are_closed():
    """2,000 random months of up to three jobs and six bills that only grow, with checks and closings in any order and by any bill, old ones too
    (the orchestrator's finding of 30 Dec 2026: closing by an older bill held up to $10.45 too little)."""
    rng, old, closed = random.Random(1230), 0, 0
    for _ in range(2000):
        n, bills = rng.randint(1, 3), []
        rows, rest = [Fraction(0)] * n, Fraction(0)
        for hour in range(6):
            rows = [x + Fraction(rng.randrange(600), 100) for x in rows]
            rest += Fraction(rng.randrange(300), 100)
            bills.append((START + hour * HOUR, list(rows), sum(rows) + rest))
        world, last = month([(f"j{i}", "40.00", "ENDED", None) for i in range(n)]), None
        for i in range(n):
            world.store.docs[f"reservations/{i:032x}"].update(uid=f"u{i}", fin_uid=None, incidents_usd="0.00")
        world.store.docs["budget/current"]["committed"] = f"{40 * n}.00"
        for _ in range(8):
            at, seen_rows, total = rng.choice(bills)
            try:
                if rng.random() < 0.5:
                    r.compare(world.store, bill(str(cost.round_up(total)), at, **{f"j{i}": str(cost.round_up(x)) for i, x in enumerate(seen_rows)}), world.settings)
                    last = total
                else:
                    i, inside = rng.randrange(n), None
                    inside = str(cost.round_up(seen_rows[i]))
                    if world.store.docs[f"reservations/{i:032x}"]["state"] == "ENDED":
                        r.reconcile(world.store, f"{i:032x}", inside, "manifest.json", in_project_usd=inside, read_at=at)
                        closed += 1
            except r.OldBill:
                old += 1
            b = world.store.docs["budget/current"]
            assert last is None or Fraction(b["committed"]) + Fraction(b["remainder"]) >= last
    assert old > 2000 and closed > 1000


def test_a_cost_that_is_settled_already_may_come_from_an_older_bill():
    """T0-11H, part 3: ledger/actual/ holds the cost, and it can't change. 3,000 random months as above, now with jobs whose rows can pass their W and
    with charged resources that they left. No bill is too old, and what is held is never less than the last check's bill."""
    rng, older = random.Random(1233), 0
    for _ in range(3000):
        n, bills = rng.randint(1, 3), []
        rows, rest = [Fraction(0)] * n, Fraction(0)
        for hour in range(6):
            rows = [x + Fraction(rng.randrange(600), 100) for x in rows]
            rest += Fraction(rng.randrange(300), 100)
            bills.append((START + hour * HOUR, list(rows), sum(rows) + rest))
        w, charged = [Fraction(rng.randrange(1, 2000), 100) for _ in range(n)], [Fraction(rng.choice([0, rng.randrange(900)]), 100) for _ in range(n)]
        world, last = month([(f"j{i}", str(cost.round_up(w[i])), "ENDED", None) for i in range(n)]), None
        for i in range(n):
            world.store.docs[f"reservations/{i:032x}"].update(uid=f"u{i}", fin_uid=None, incidents_usd="0.00")
            world.store.docs[f"incidents/{i}"] = {"job_id": f"j{i}", "cost_usd": str(cost.round_up(charged[i]))}
        world.store.docs["budget/current"]["committed"] = str(cost.round_up(sum(w + charged, Fraction(0))))
        for _ in range(8):
            at, seen_rows, total = rng.choice(bills)
            i, b = rng.randrange(n), world.store.docs["budget/current"]
            newest = b["bill_read_at"] and dt.datetime.fromisoformat(b["bill_read_at"])
            if rng.random() < 0.5:
                if not newest or at >= newest:
                    r.compare(world.store, bill(str(cost.round_up(total)), at, **{f"j{i}": str(cost.round_up(x)) for i, x in enumerate(seen_rows)}), world.settings)
                    last = total
            elif world.store.docs[f"reservations/{i:032x}"]["state"] == "ENDED":
                inside = str(cost.round_up(seen_rows[i]))
                r.reconcile(world.store, f"{i:032x}", inside, "manifest.json", in_project_usd=inside, read_at=at, settled=True)
                older += bool(newest and at < newest)
                assert world.store.docs["budget/current"]["bill_read_at"] == max(at, newest or at).isoformat()
            b = world.store.docs["budget/current"]
            assert last is None or Fraction(b["committed"]) + Fraction(b["remainder"]) >= last
    assert older > 1000


def test_the_part_of_the_cost_in_this_project_is_never_above_the_whole():
    world, rid = running()
    world.end(rid)
    with pytest.raises(ValueError, match="above the whole"):
        r.reconcile(world.store, rid, "1.00", "manifest.json", in_project_usd="1.01", read_at=START)
    r.reconcile(world.store, rid, "1.00", "manifest.json")
    assert r.compare(world.store, bill("1.00"), world.settings)[0] == "1.00"           # it wasn't said, so it isn't taken off


def test_a_job_that_is_settled_during_the_check_is_taken_off_once():
    """The check runs again, because what it read has changed."""
    world, rid = running()
    world.end(rid)
    first: list = []
    real = r.cost.round_up

    def round_up(*args):
        if not first:
            first.append(1)
            r.reconcile(world.store, rid, "30.00", "manifest.json", in_project_usd="30.00", read_at=START)
        return real(*args)
    r.cost.round_up = round_up
    try:
        got = r.compare(world.store, bill("50.00", **{"job-1": "40.00"}), world.settings)
    finally:
        r.cost.round_up = real
    assert first and got == ("20.00", True) and world.store.conflicts == 1


# ---------------------------------------------------------------- the heartbeat (A-103), an approval's single use (A-101), and giving up

def test_a_stale_heartbeat_stops_every_reservation():
    """By the server's time of the same read, whatever this machine's clock says. Exactly 15 minutes is still good."""
    minute = 60 * SECOND
    for age, fits in ((0 * SECOND, True), (15 * minute, True), (15 * minute + SECOND / 1000, False), (-SECOND / 1000, False), (-HOUR, False), (24 * HOUR, False)):
        world = World()
        server = START + 7 * HOUR               # far from the coordinator's own clock
        world.store.clock = lambda: server
        world.store.beat = lambda now, age=age: {"at": (now - age).isoformat()}
        before, answer = copy.deepcopy(world.store.docs), world.reserve()
        assert (answer.reservation_id is not None) == fits, age
        assert fits or "heartbeat" in answer.reasons[0] and world.store.docs == before
    for bad in (None, {}, {"at": None}, {"at": "now"}, {"at": 5}, {"at": START.replace(tzinfo=None).isoformat()}):
        world.store.beat = lambda now, bad=bad: bad
        assert world.reserve().reasons == ("the watchdog's heartbeat is missing or malformed",)


def test_an_approval_counts_for_one_reservation_ever():
    world = World()
    rid = world.reserve("a", approval=APPROVAL).reservation_id
    assert world.store.docs["approvals/b-1"] == {"reservation_id": rid}
    r.give_back(world.store, rid, "it can't be rendered")
    before = copy.deepcopy(world.store.docs)
    for job_id in ("a", "b"):                   # also for the same job, and also after it was given back
        assert "the approval of build b-1 was used already" in world.reserve(job_id, approval=APPROVAL).reasons[0]
    assert world.store.docs == before
    assert world.reserve("a", approval={**APPROVAL, "build_id": "b-2"}).reservation_id
    world.audit()


def test_a_refused_job_doesnt_use_its_approval_up():
    world = World(allowance="50.00")
    assert world.reserve(approval=APPROVAL).reservation_id is None and "approvals/b-1" not in world.store.docs


def test_twenty_at_once_with_one_approval():
    world = World(allowance="900.00", slots=20)
    got = together(world, 20, lambda i: world.reserve(f"job-{i}", approval=APPROVAL))
    assert sum(a.reservation_id is not None for a in got) == 1 and world.budget() == (W, 1)
    world.audit()


@pytest.mark.parametrize("build_id", ["", "a/b", "..", "a b", "x" * 65, 7, None])
def test_an_approval_that_isnt_whole_is_refused_even_if_none_is_needed(build_id):
    world = World()
    assert "complete approval" in world.reserve(approval={**APPROVAL, "build_id": build_id}).reasons[0] and world.budget() == (0, 0)


def test_a_reservation_is_given_back_only_if_nothing_was_ever_sent():
    world = World()
    rid = world.reserve().reservation_id
    assert r.give_back(world.store, rid, "why") == "RELEASED" and world.doc(rid)["released_because"] == "why"
    assert world.budget() == (0, 0) and world.store.docs["budget/current"]["runners"] == {}
    assert r.give_back(world.store, rid, "again") == "RELEASED" and world.doc(rid)["released_because"] == "why"
    world.audit()
    rid = world.reserve().reservation_id        # the job can be tried again
    world.batch.fault = "late"
    assert world.submit(rid) == "RESERVED" and r.give_back(world.store, rid, "why") == "RESERVED" and world.budget() == (W, 1)
    world.batch.arrive()
    assert world.submit(rid) == "SUBMITTED" and r.give_back(world.store, rid, "why") == "SUBMITTED" and world.budget() == (W, 1)
    world.audit()


def test_a_request_beside_giving_back_never_leaves_a_job_without_money():
    """The request is counted between the reading and the writing of give_back(), so that runs again and finds it."""
    world = World()
    rid = world.reserve().reservation_id
    first: list = []
    real = r._release

    def release(*args):
        if not first:
            first.append(1)
            world.submit(rid)
        return real(*args)
    r._release = release
    try:
        assert r.give_back(world.store, rid, "why") == "SUBMITTED"
    finally:
        r._release = real
    assert world.budget() == (W, 1)
    world.audit()


def test_a_finalization_is_ruled_out_only_when_all_is_gone_and_none_was_asked_for():
    world, rid = running()
    assert r.rule_out_finalization(world.store, rid) is False           # it runs
    world.batch.turn(f"rsv-{rid}", "FAILED")
    world.left.add("job-1")
    world.follow()
    assert world.doc(rid)["job_ended_at"] and r.rule_out_finalization(world.store, rid) is False      # a disk is left, so a late commit may come
    world.left.clear()
    world.follow()
    assert not r.all_gone(world.doc(rid)) and r.rule_out_finalization(world.store, rid) is True and r.all_gone(world.doc(rid))
    assert (world.state(rid), world.budget()) == ("ENDED", (W, 0)) and world.finalize(rid) == "TOO LATE" and world.batch.made == [f"rsv-{rid}"]
    after = copy.deepcopy(world.store.docs)
    assert r.rule_out_finalization(world.store, rid) is True and world.store.docs == after
    world.follow()
    assert world.doc(rid)["runner_returned_at"] and r.reconcile(world.store, rid, "1.00", "NO_MANIFEST.json") is False
    world.audit()


@pytest.mark.parametrize("fault", [None, "late", "lost", "never"])
def test_a_finalization_that_was_asked_for_isnt_ruled_out(fault):
    world, rid = ended()
    world.batch.fault = fault
    world.finalize(rid)
    before = copy.deepcopy(world.store.docs)
    assert r.rule_out_finalization(world.store, rid) is False and world.store.docs == before
    world.audit()


# ---------------------------------------------------------------- everything together

def walk(seed, more=False):
    """A hundred actions in random order. Requests get lost, late or refused, lookups fail, and the process is killed at random steps. A
    request arrives within the request timeout or never, as Settings assumes."""
    rng, world, seen = random.Random(seed), World(allowance="150.00", slots=2), set()

    def forward():
        world.batch.arrive()
        world.now += rng.choice([MIN, 3 * MIN, 11 * MIN, 11 * MIN, LIFE / 2])

    def any_reservation(state=None):
        ids = [p.split("/")[1] for p, d in world.store.docs.items() if p.startswith("reservations/") and state in (None, d["state"])]
        return rng.choice(ids) if ids else None

    def submit():
        if rid := any_reservation():
            world.batch.fault = rng.choice([None, None, "lost", "late", "never", "refused"])
            world.submit(rid)

    def end():
        if world.batch.all:
            name = rng.choice(sorted(world.batch.all))
            world.batch.turn(name, rng.choice(["SUCCEEDED", "FAILED", "CANCELLED"]))
            if rng.random() < 0.3:              # its VMs and disks take a while
                world.left.add(world.doc(name[4:])["job_id"])

    def settle_cost():
        if rid := any_reservation("ENDED"):
            named = {u for u in (world.doc(rid)["uid"], world.doc(rid)["fin_uid"]) if u and rng.random() < 0.5}
            world.named[rid] = named            # first: the process may be killed right after the commit
            try:
                r.reconcile(world.store, rid, rng.choice(["0", "7.77", "42.94"]), rng.choice(r.RECORDS), tuple(named), read_at=world.now)
            except r.Broken as why:             # it isn't the time for it, or a cancellation isn't named
                assert "NO_MANIFEST" in str(why) or "no manifest" in str(why)

    def finalize():
        if rid := any_reservation("SUBMITTED"):
            world.batch.fault = rng.choice([None, None, "lost", "late", "never", "refused"])
            world.finalize(rid)

    def token():
        if rid := any_reservation():
            world.token(rid)
    acts = [lambda: world.reserve(f"job-{rng.randrange(60)}"), submit, submit, world.recover, end,
            world.follow, world.follow, finalize, token, settle_cost, world.left.clear, lambda: r.cancel_unregistered(world.store, world.batch)]

    def bill_arrives():
        r.compare(world.store, bill(str(rng.randrange(60)), world.now), world.settings)

    def approved():
        world.reserve(f"job-{rng.randrange(60)}", approval={**APPROVAL, "build_id": f"b-{rng.randrange(20)}"})
    if more:                                    # apart, so that the seeds of the first kind still do what they did
        world.settings = dataclasses.replace(world.settings, project="strathe-studies", explained="900.00")
        acts += [lambda: (rid := any_reservation()) and r.give_back(world.store, rid, "why"), approved, bill_arrives,
                 lambda: (rid := any_reservation("SUBMITTED")) and r.rule_out_finalization(world.store, rid)]
    for _ in range(100):
        if rng.random() < 0.3:
            forward()
        world.batch.down = rng.random() < 0.2
        killed(world, rng.choice(acts), rng.choice([None, *range(1, 10)]))
        world.batch.fault = None
        world.audit()
        seen |= {d["state"] for p, d in world.store.docs.items() if p.startswith("reservations/")}
    world.batch.down = False
    world.batch.arrive()
    settle(world)
    world.follow()
    world.audit()
    returned = sum(bool(d.get("runner_returned_at")) for d in world.store.docs.values())
    r.cancel_unregistered(world.store, world.batch)
    assert not world.batch.cancelled and not any(p.startswith("incidents/") for p in world.store.docs)
    assert all(d["state"] not in ("RESERVED", "RECOVERING") for p, d in world.store.docs.items() if p.startswith("reservations/"))
    return seen, returned, world


def test_random_faults_with_giving_back_approvals_and_the_bill():
    given = ruled = 0
    for seed in range(1100):
        world = walk(seed, more=True)[2]
        given += sum(d.get("released_because") == "why" for d in world.store.docs.values())
        ruled += sum(bool(d.get("no_finalization")) and not d["fin_requests"] for d in world.store.docs.values())
    assert given > 50 and ruled > 50


def test_random_faults_in_random_order():
    """The last eight of the ten seeds are ones on which the walk itself was wrong before T0-12B: it noted what a manifest names only after
    the reservation was closed, and the kill came in between."""
    seen: set = set()
    returned = 0
    for seed in (*range(2000), 2980, 3335, 5450, 6754, 8839, 9511, 11431, 11810):       # 454 and 1319 are the first two
        states, accounts, _ = walk(seed)
        seen, returned = seen | states, returned + accounts
    assert returned > 200
    assert seen == {"RESERVED", "RECOVERING", "SUBMITTED", "ENDED", "RECONCILED", "RELEASED"}


# ---------------------------------------------------------------- each rule, broken on purpose

AGAIN = test_a_job_id_can_be_used_again_only_if_nothing_was_ever_sent_for_it
OTHERS, SETTINGS = test_one_reservation_that_fails_doesnt_hold_up_the_others, test_the_settings_and_the_clock_are_checked
LATE_JOB = test_the_account_of_a_job_that_may_still_appear_is_kept_until_it_could_do_nothing
RETURN, LAST_TOKEN = test_a_runner_account_comes_back_only_when_all_is_gone, test_a_runner_account_waits_for_its_last_token
TOKEN = test_a_token_is_only_for_the_running_job_and_its_own_account
VMS = test_a_vm_is_kept_with_when_it_was_last_seen
ONCE, PRICELESS = test_a_forgotten_resource_is_charged_once_for_each_hour, test_a_resource_without_a_price_stops_every_reservation_until_a_person_gives_one


def NAMED(which):
    test_a_cancellation_that_the_manifest_doesnt_name_keeps_the_reservation_open(which)


def FREE():
    test_an_ended_job_frees_its_slot_and_keeps_its_money("FAILED")


KEPT, READERS = test_what_an_open_incident_will_still_cost_is_kept_back, test_the_examples_of_the_plans_readers
ARRIVES, LOOK = test_a_charge_that_arrives_after_the_job_was_settled_is_in_the_next_remainder_once, test_a_large_remainder_stops_studies_until_a_person_has_looked
OLD, BEAT = test_an_older_bill_never_replaces_a_newer_one, test_a_stale_heartbeat_stops_every_reservation
SETTLED = test_a_cost_that_is_settled_already_may_come_from_an_older_bill
CLOSINGS = test_what_is_held_is_never_less_than_the_last_checks_bill_whenever_jobs_are_closed
GIVE, RULE = test_a_reservation_is_given_back_only_if_nothing_was_ever_sent, test_a_finalization_is_ruled_out_only_when_all_is_gone_and_none_was_asked_for


def MALFORMED(budget):
    return lambda: test_a_missing_or_malformed_budget_stops_everything(budget)


BREAKS = [
    ("dt.timedelta(minutes=10)  ", "dt.timedelta(minutes=9)  ", test_it_is_released_only_after_two_absences_a_grace_period_apart),
    ('"SUCCEEDED", "FAILED", "CANCELLED"})', '"SUCCEEDED", "FAILED", "CANCELLED", "CANCELLATION_IN_PROGRESS"})',
     lambda: test_an_ended_job_frees_its_slot_and_keeps_its_money("SUCCEEDED")),
    ('"SUCCEEDED", "FAILED", "CANCELLED"})', '"SUCCEEDED", "FAILED"})',
     lambda: test_an_ended_job_frees_its_slot_and_keeps_its_money("CANCELLED")),
    ("self.request_timeout < self.grace", "self.request_timeout <= self.grace", test_the_settings_and_the_clock_are_checked),
    ("dt.timedelta(0) < self.request", "dt.timedelta(0) <= self.request", test_the_settings_and_the_clock_are_checked),
    ("if now.tzinfo is None:", "if False:", test_the_settings_and_the_clock_are_checked),
    ('return f"rsv-{reservation_id}"', 'return f"rsv-{secrets.token_hex(16)}"', test_a_lost_answer_is_settled_by_asking_again),
    ('        raise Broken("the budget document is missing")', '        b = {"committed": "0.00", "holders": [], "runners": {}, "remainder": "0.00", "look": False, "bill_read_at": None}',
     lambda: test_a_missing_or_malformed_budget_stops_everything(None)),
    ('len(set(b["holders"])) != len(b["holders"])', "False",
     lambda: test_a_missing_or_malformed_budget_stops_everything({"committed": "0.00", "holders": ["a", "a"], "runners": {"x": "a"}})),
    ("    if left < 0:", "    if False:", test_documents_that_contradict_each_other_stop_the_change),
    ("    if reservation_id not in b[\"holders\"]:", "    if False:", test_documents_that_contradict_each_other_stop_the_change),
    ("        if tx.get(BUDGET) is not None:", "        if False:", test_the_budget_is_opened_once),
    ("    if not (isinstance(job_id, str) and", "    if False and not (isinstance(job_id, str) and", test_a_refusal_writes_nothing),
    ("        if earlier:", "        if False:", test_twenty_at_once_with_one_job_id),
    ('e["state"] != RELEASED or e["create_requests"]:', 'e["create_requests"]:', AGAIN),
    ('e["state"] != RELEASED or e["create_requests"]:', 'e["state"] != RELEASED:', AGAIN),
    ('e["state"] != RELEASED or e["create_requests"]:', "True:", AGAIN),
    ("        if not d.admitted:", "        if False:", test_twenty_at_once_never_pass_the_allowance),
    ("            len(b[\"holders\"])), settings", "            0), settings", test_twenty_at_once_never_pass_the_slots),
    ('settings.contingency, str(', '"0.00", str(', test_the_last_cent_and_the_last_slot_can_be_used),
    ('(d.needs_approval or job.get("approval") != "none" or approval is not None)', "(d.needs_approval or approval is not None)", test_a_definition_that_asks_for_a_person_needs_one_whatever_it_costs),
    ('(d.needs_approval or job.get("approval") != "none" or approval is not None)', '(job.get("approval") != "none" or approval is not None)',
     test_a_job_over_the_threshold_needs_a_complete_approval),
    ('job.get("approval") != "none"', 'job.get("approval") == "human"', test_a_definition_that_asks_for_a_person_needs_one_whatever_it_costs),
    ("isinstance(v, str) and v for v", "isinstance(v, str) for v", test_a_job_over_the_threshold_needs_a_complete_approval),
    ('"incidents_usd": incidents})), "holders": [*b["holders"], new]', '"incidents_usd": incidents})), "holders": b["holders"]',
     lambda: running()[0].audit()),
    ('"committed": _swap({**b, "committed": committed}, "0.00", _held({"w": w, "incidents_usd": incidents}))', '"committed": committed', test_twenty_at_once_never_pass_the_allowance),
    ('dt.timedelta(seconds=job["max_wall_clock"])', "LEASE", test_a_reservation_records_what_was_decided),
    ('if r["state"] != RESERVED or _time(clock) >= dt', 'if _time(clock) >= dt', lambda: test_nothing_is_created_if_it_is_over_while_the_request_is_rendered("recovery begins")),
    ('RESERVED or _time(clock) >= dt.datetime.fromisoformat(r["lease_expires"]):', "RESERVED:",
     lambda: test_nothing_is_created_if_it_is_over_while_the_request_is_rendered("the lease ends")),
    ("        if answer := look(r):\n            return answer\n", "", lambda: test_no_finalization_is_created_if_it_is_over_while_the_request_is_rendered("ruled out")),
    ('or r["create_requests"] != 1', "", test_a_refusal_after_an_unanswered_request_releases_nothing),
    ('return _release(tx, reservation_id, r, "Batch refused the job", True, _time(clock))', 'return r["state"]', test_a_refused_job_gives_its_money_back),
    ("    except Unavailable:\n        return RESERVED\n    except AlreadyExists", "    except Unavailable:\n        return store.run(refused)\n    except AlreadyExists",
     test_a_lost_answer_is_settled_by_asking_again),
    ('if r["state"] in (RESERVED, RECOVERING):', 'if r["state"] == RESERVED:', test_a_refusal_after_an_unanswered_request_releases_nothing),
    ('            tx.set(_path(reservation_id), {**r, "state": SUBMITTED, "uid": uid})', "            pass", test_an_ordinary_job),
    ("        except Contention:\n            out[x]", "        except AlreadyExists:\n            out[x]", lambda: OTHERS("busy", "busy")),
    ("        except Exception as e:\n            out[x]", "        except Contention as e:\n            out[x]", lambda: OTHERS("missing", "broken: Broken")),
    ("        except Exception as e:\n            out[x]", "        except Broken as e:\n            out[x]", lambda: OTHERS("bug", "broken: KeyError")),
    ('if r["state"] == RESERVED and _time(clock) >=', 'if r["state"] == RESERVED or _time(clock) >=',
     test_it_is_released_only_after_two_absences_a_grace_period_apart),
    ('            return "lookup failed"\n        if found is not None:', '            found = None\n        if found is not None:',
     test_a_failed_lookup_releases_nothing),
    ("            return _save_uid(store, reservation_id, found.uid)\n        answered", "            pass\n        answered",
     test_a_stop_at_every_step_between_the_reservation_and_the_uid),
    ('            if r["absent_since"] is None:', "            if False:", test_a_failed_lookup_releases_nothing),
    ("<= settings.grace:", "< settings.grace:", test_it_is_released_only_after_two_absences_a_grace_period_apart),
    ("<= settings.grace:", "<= settings.grace * 0:", test_it_is_released_only_after_two_absences_a_grace_period_apart),
    ("            if asked - dt", "            if _time(clock) - dt", test_the_grace_period_runs_from_answer_to_question),
    ('"absent_since": answered.isoformat()', '"absent_since": asked.isoformat()', test_the_grace_period_runs_from_answer_to_question),
    ("found is None or found.uid != uid:", "found is None:", test_a_job_that_cant_be_seen_keeps_its_slot),
    ('            return "job missing"  ', "            return update(reservation_id, r, slot=True, state=ENDED)  ", test_a_job_that_cant_be_seen_keeps_its_slot),
    ('if slot:\n                tx.set(BUDGET, {**b, "holders"', 'if slot:\n                tx.set(BUDGET, {**b, "committed": _swap(b, r["w"], "0.00"), "holders"', FREE),
    ('if slot:\n                tx.set(BUDGET, {**b, "holders": _without(b, reservation_id)})', "if slot:\n                pass", FREE),
    ('if r["state"] == RECONCILED and (r["actual"], r["record"]) == (actual, record):', "if False:", test_the_actual_cost_replaces_w),
    ('if r["state"] == RECONCILED and (r["actual"], r["record"]) == (actual, record):', 'if r["state"] == RECONCILED:', test_the_actual_cost_replaces_w),
    ('        if r["state"] != ENDED:', "        if False:", test_the_actual_cost_replaces_w),
    ('"committed": _swap(b, _held(r), actual)', '"committed": b["committed"]', test_the_actual_cost_replaces_w),
    ("cost.money(actual) > cost.money(r", "cost.money(actual) >= cost.money(r", test_a_cost_above_w_is_counted_and_reported),
    ('if r is None or r["state"] == RELEASED:', "if r is None:", test_a_job_that_appears_after_the_release_is_cancelled),
    ('if r["uid"] in (None, job.uid) else None', 'if r["uid"] == job.uid else None', test_only_jobs_without_a_live_reservation_are_cancelled),
    ('if r["uid"] in (None, job.uid) else None', "if True else None", test_only_jobs_without_a_live_reservation_are_cancelled),
    ('re.fullmatch(r"(rsv|fin)-', 're.match(r"(rsv|fin)-', test_only_jobs_without_a_live_reservation_are_cancelled),
    ("                    batch.cancel(job.name)", "                    pass", test_a_job_that_appears_after_the_release_is_cancelled),
    ("                if job.state not in FINAL | STOPPING:", "                if True:", test_a_job_that_appears_after_the_release_is_cancelled),
    ("not in FINAL | STOPPING:", "not in STOPPING:", test_a_job_that_appears_after_the_release_is_cancelled),
    ("not in FINAL | STOPPING:", "not in FINAL:", lambda: test_an_unregistered_job_that_is_stopping_gets_no_further_request("CANCELLATION_IN_PROGRESS")),
    ('"stopping" if job.state in STOPPING else "cancelled"', '"cancelled"', lambda: test_an_unregistered_job_that_is_stopping_gets_no_further_request("DELETION_IN_PROGRESS")),
    ('STOPPING = frozenset({"CANCELLATION_IN_PROGRESS", "DELETION_IN_PROGRESS"})', 'STOPPING = frozenset({"CANCELLATION_IN_PROGRESS"})',
     lambda: test_an_unregistered_job_that_is_stopping_gets_no_further_request("DELETION_IN_PROGRESS")),
    ("        except Exception as e:                          #", "        except (Contention, Unavailable) as e:  #", test_a_job_that_cant_be_cancelled_doesnt_protect_the_others),
    ("            if known is None:", "            if True:", test_a_cancellation_that_fails_is_reported_and_tried_again),
    ("isinstance(v, str) and v for v", "v for v", test_a_job_over_the_threshold_needs_a_complete_approval),
    ("        if tx.get(_path(new)) is not None:", "        if False:", test_an_id_that_exists_already_is_never_used_again),
    ('r["state"] != RESERVED or r["create_requests"] !=', 'r["create_requests"] !=',
     test_a_refusal_that_comes_after_the_release_gives_nothing_back_twice),
    ("        if found is None:\n            return RESERVED\n", "", test_a_lookup_that_fails_after_already_exists),
    ('if r["state"] in (RESERVED, RECOVERING):', "if True:", test_an_answer_that_comes_after_the_job_ended_changes_nothing),
    ('if r["state"] in (RESERVED, RECOVERING):', "if True:", test_an_answer_that_comes_after_the_release_registers_nothing),
    ('r["state"] != RELEASED and r["uid"] != uid:', "False:", test_another_jobs_uid_is_never_accepted),
    ('r["state"] != RELEASED and r["uid"] != uid:', 'r["uid"] != uid:', test_an_answer_that_comes_after_the_release_registers_nothing),
    ('if r["state"] == RESERVED and _time(clock) >=', "if _time(clock) >=", test_a_job_that_cant_be_seen_keeps_its_slot),
    ('            if r["state"] != RECOVERING:', "            if False:", test_an_absence_that_is_out_of_date_counts_for_nothing),
    ('            if r["state"] != SUBMITTED or r["job_ended_at"] and', '            if r["job_ended_at"] and', test_a_job_that_cant_be_seen_keeps_its_slot),
    ("            if r != seen:\n", "            if False:\n", test_two_watchdogs_free_a_slot_once),
    ("            if r != seen:\n", "            if False:\n", test_a_request_during_the_last_lookup_keeps_the_slot),
    # the settings and the definition
    ("len(set(self.runners)) != len(self.runners) or", "", SETTINGS), ("or not all(re.fullmatch(account, x) for x in self.runners)", "", SETTINGS),
    ("< 2 * self.max_concurrent_jobs", "< 2 * self.max_concurrent_jobs - 1", SETTINGS), ("< 2 * self.max_concurrent_jobs", "<= 2 * self.max_concurrent_jobs", SETTINGS),
    ("            _google_id(resource_id)\n", "", SETTINGS), ('            cost.money(price, f"the price of {resource_id}")', "            pass", SETTINGS),
    ("sort_keys=True, ", "", test_the_definitions_hash), (", allow_nan=False", "", test_the_definitions_hash),
    ("except (TypeError, ValueError) as why:", "except TypeError as why:", test_the_definitions_hash),
    ("except (TypeError, ValueError) as why:", "except ValueError as why:", test_the_definitions_hash),
    ('            or type(b["runners"]) is not dict', "", MALFORMED({"committed": "0.00", "holders": [], "runners": []})),
    ('or len(set(b["runners"].values())) != len(b["runners"])', "", MALFORMED({"committed": "0.00", "holders": [], "runners": {"x": "a", "y": "a"}})),
    ('            or not set(b["holders"]) <= set(b["runners"].values())', "", MALFORMED({"committed": "0.00", "holders": ["a"], "runners": {}})),
    ('"definition_sha256": sha256', '"definition_sha256": ""', test_a_reservation_records_what_was_decided),
    (' or r["runner_returned_at"]:', ":", test_two_followers_at_once_give_the_account_back_once),
    # the cancellations
    ('    if r["state"] == RECONCILED:\n        return False\n', "", test_a_closed_reservation_takes_no_cancellation),
    ('if record == "manifest.json" and not set(cancelled) <= set(named):', "if False:", lambda: NAMED("uid")),
    ('if record == "manifest.json" and not set', "if not set", lambda: NAMED("uid")),
    ('not set(cancelled) <= set(named)', "cancelled and not named", lambda: NAMED("uid")),
    ('for x in (r["uid"], r["fin_uid"]) if x and', 'for x in (r["uid"],) if x and', lambda: NAMED("fin_uid")),
    ('for x in (r["uid"], r["fin_uid"]) if x and', 'for x in (r["fin_uid"],) if x and', lambda: NAMED("uid")),
    ('if record == "NO_MANIFEST.json" and not all_gone(r):', "if not all_gone(r):", test_a_manifest_closes_the_reservation_while_a_disk_is_still_being_deleted),
    ('(r["actual"], r["record"]) == (actual, record)', 'r["actual"] == actual', lambda: NAMED("uid")),
    ('            if job and job.state == "CANCELLED":', "            if False:", lambda: NAMED("uid")),
    ('            if job and job.state == "CANCELLED":', "            if job:", test_the_actual_cost_replaces_w),
    ("r, job=found, job_ended_at", "r, job_ended_at", lambda: NAMED("uid")), ("slot=True, job=found, state", "slot=True, state", lambda: NAMED("fin_uid")),
    ("    if tx.get(path) is not None:\n        return True\n", "", test_the_first_reason_for_a_cancellation_stays_and_its_time_is_never_after_the_deadline),
    ('min(now, _when(r["deadline"]))', "now", test_the_first_reason_for_a_cancellation_stays_and_its_time_is_never_after_the_deadline),
    ('min(now, _when(r["deadline"]))', '_when(r["deadline"])', test_the_first_reason_for_a_cancellation_stays_and_its_time_is_never_after_the_deadline),
    # the runner accounts
    ("if x not in b[\"runners\"]]", "]", test_twenty_at_once_get_twenty_accounts),
    ('        if not free:\n            return Answer(None, ("every runner account is still leased",))\n', "", test_no_job_starts_without_a_free_account),
    ('if b["runners"].get(r["runner"]) != reservation_id:', "if False:", test_documents_that_contradict_each_other_stop_the_change),
    ("if no_job else b[\"runners\"]", "", LATE_JOB), ('"two confirmed absences", r["create_requests"] == 0,', '"two confirmed absences", True,', LATE_JOB),
    ('"two confirmed absences", r["create_requests"] == 0,', '"two confirmed absences", False,', AGAIN),
    ("                if not over:", "                if False:", LATE_JOB), ("over = now > _when", "over = now >= _when", LATE_JOB),
    ('if found and found.state not in FINAL else RELEASED', "if False else RELEASED", LATE_JOB),
    ('or r["job_id"] in left or', "or", RETURN), ('or r["job_id"] in left or', "or", LATE_JOB),
    ('        return out | dict.fromkeys(seen, "lookup failed")', "        left = set()", RETURN),
    ("now <= _when(r[\"token_expires\"])", "now < _when(r[\"token_expires\"])", LAST_TOKEN), ('not (r["token_expires"] and now <=', "not (False and now <=", LAST_TOKEN),
    ('if r["state"] != SUBMITTED and not (r["token', 'if not (r["token', test_the_finalization_waits_until_the_vms_and_disks_are_gone),
    ("            if r != seen[reservation_id] or", "            if", test_a_list_from_before_the_finalization_proves_nothing_about_it),
    # the tokens
    ('r["runner"] != runner or r["state"] not in', 'r["state"] not in', TOKEN), ('r["create_requests"] > 0 and r["job_ended_at"] is None', 'r["job_ended_at"] is None', TOKEN),
    ('r["create_requests"] > 0 and r["job_ended_at"] is None', 'r["create_requests"] > 0', TOKEN), ('and r["fin_ended_at"] is None', "", lambda: test_a_token_after_the_release_or_the_end_is_refused()),
    ('or r["state"] not in (RESERVED, RECOVERING, SUBMITTED)', "", lambda: test_a_token_after_the_release_or_the_end_is_refused()),
    ('r["fin_requests"] > 0 and', "True and", lambda: test_a_token_after_the_release_or_the_end_is_refused()),
    ('or now >= _when(r["deadline"]):', "or now > _when(r[\"deadline\"]):", TOKEN), ("now + settings.request_timeout + TOKEN_LIFE", "now + TOKEN_LIFE", LAST_TOKEN),
    ("TOKEN_LIFE = dt.timedelta(minutes=15)  ", "TOKEN_LIFE = dt.timedelta(minutes=14)  ", LAST_TOKEN),
    # the finalization
    ('or r["job_gone_at"] is None:', ":", test_the_finalization_waits_until_the_vms_and_disks_are_gone),
    ('return "TOO LATE" if _time(clock) >= _when(r["deadline"]) else None', 'return "TOO LATE" if _time(clock) > _when(r["deadline"]) else None', test_a_finalization_starts_only_before_the_deadline),
    ('        if r["fin_uid"]:\n            return "STARTED"\n', "", test_the_finalization_waits_until_the_vms_and_disks_are_gone),
    ('if r["fin_uid"] not in (None, uid):', "if False:", test_another_finalizations_uid_is_never_accepted),
    ('if r["fin_uid"] is None and not r["no_finalization"]:', 'if r["fin_uid"] is None:', test_a_start_that_is_answered_after_the_end_registers_nothing),
    ('        return not r["no_finalization"]\n', "        return True\n", test_a_start_that_is_answered_after_the_end_registers_nothing),
    ('if found and r["fin_requests"]:', "if found:", test_a_finalization_that_nobody_asked_for_is_unregistered),
    ("(found is None or found.state in FINAL)", "True", test_a_finalization_that_nobody_asked_for_is_unregistered),
    ("(found is None or found.state in FINAL)", "found is None", test_a_finalization_that_nobody_asked_for_is_unregistered),
    ("            elif over and", "            elif", lambda: test_without_a_finalization_the_slot_waits_until_none_can_start(True)),
    ("over = now > _when", "over = now >= _when", lambda: test_without_a_finalization_the_slot_waits_until_none_can_start(False)),
    ("    late = settings.request_timeout  ", "    late = dt.timedelta(0)  ", lambda: test_without_a_finalization_the_slot_waits_until_none_can_start(True)),
    ("slot=True, job=found, state=ENDED", "slot=False, job=found, state=ENDED", FREE), ("slot=True, state=ENDED, no_finalization", "slot=False, state=ENDED, no_finalization",
     lambda: test_without_a_finalization_the_slot_waits_until_none_can_start(False)),
    ('started = r["job_gone_at"] and r["fin_requests"] and', 'started = r["fin_requests"] and', lambda: test_a_finalization_needs_the_record_and_a_request()),
    ('started = r["job_gone_at"] and r["fin_requests"] and', 'started = r["job_gone_at"] and', test_a_finalization_that_nobody_asked_for_is_unregistered),
    (' and not r["no_finalization"]\n    return (m[2]', "\n    return (m[2]", test_a_finalization_that_arrives_after_all_that_is_cancelled),
    ('if started and r["fin_uid"] in (None, job.uid)', "if started", test_another_finalizations_uid_is_never_accepted),
    ('if started and r["fin_uid"] in (None, job.uid)', 'if started and r["fin_uid"] == job.uid', test_a_finalization_whose_answer_was_lost_is_found),
    ("    if record not in RECORDS:", "    if False:", test_the_actual_cost_replaces_w),
    ('if record == "NO_MANIFEST.json" and not all_gone(r):', "if False:", test_there_is_no_manifest_only_once_nothing_can_run),
    ('or r["no_finalization"] and r["job_gone_at"])', ")", lambda: test_without_a_finalization_the_slot_waits_until_none_can_start(False)),
    ('r["fin_ended_at"] if r["fin_requests"] else r["job_ended_at"]', 'r["job_ended_at"]', test_until_when_w_pays_for_the_vms_and_disks),
    ('for x in (r["deadline"], ended) if x', 'for x in (r["deadline"],) if x', test_until_when_w_pays_for_the_vms_and_disks),
    ('for x in (r["deadline"], ended) if x', 'for x in (ended or r["deadline"],) if x', test_until_when_w_pays_for_the_vms_and_disks),
    # forgotten resources
    ('since = _when(i["charged_until"] or i["created"])', 'since = _when(i["created"])', ONCE), ('since = _when(i["charged_until"] or i["created"])', 'since = _when(i["charged_until"] or now.isoformat())', ONCE),
    ("until = max(since, ", "until = (lambda a, b: b)(since, ", lambda: test_a_charge_never_goes_backwards()),
    ('_when(i["gone_at"]) if i["gone_at"] else now)', "now)", ONCE), ('            if i["gone_at"] is None:', "            if True:", ONCE),
    ('        if not i["gone_at"]:\n            still', "        if True:\n            still", ONCE), ('        new = {**new, "gone_at": None, ', "        new = {**new, ", ONCE),
    ("        if resource_id not in ids:", "        if False:", ONCE), ("        if resource_id not in ids:", "        if True:", test_a_higher_price_counts_and_a_lower_one_doesnt),
    ("        if rate is None:\n            unpriced", "        if False:\n            unpriced", PRICELESS), ("        if unpriced:", "        if False:", PRICELESS),
    ("or settings.given_prices.get(resource_id)", "", PRICELESS), ("- cost.money(cost.round_up(old))", "- old", test_many_reservations_dont_round_up_many_times),
    ("cost.money(cost.round_up(old + hours * cost.money(rate), 9))", "cost.money(cost.round_up(old + hours * cost.money(rate)))", test_many_reservations_dont_round_up_many_times),
    ('cost.money(b["committed"]) + add)', 'cost.money(b["committed"]))', test_what_is_charged_counts_towards_the_allowance),
    ('"seen": (max(now, _when(old["seen"])) if old else now)', '"seen": (now)', VMS), ("        new = dict(known)\n", "        new = {}\n", VMS), ("        if new != known:\n", "        if True:\n", VMS),
    ('            if old and old["created"] != vm["created"]:', "            if False:", VMS), ("known.get(_google_id(vm_id))", "known.get(vm_id)", VMS),
    ('            if old and (vm["usd_per_hour"] is None or', "            if False and (vm['usd_per_hour'] is None or", VMS), ('or old["usd_per_hour"] and cost.money(vm["usd_per_hour"]) <=', 'or cost.money(vm["usd_per_hour"]) <=', VMS),
    ('cost.money(vm["usd_per_hour"]) <= cost.money(old["usd_per_hour"])', "True", VMS),
    ("rate and cost.money(rate) > cost.money(known)", "rate", test_a_higher_price_counts_and_a_lower_one_doesnt), ("rate and cost.money(rate) > cost.money(known)", "False", test_a_higher_price_counts_and_a_lower_one_doesnt),
    ('if (new.get("what"), new.get("created")) != (what, created.isoformat()):', "if False:", test_one_id_is_one_resource), ('r"[0-9]{1,20}"', 'r"[0-9]+"', test_one_id_is_one_resource),
    ('            if i is None:\n                raise Broken(f"there is no incident {resource_id}")\n', "            i = i or {'gone_at': 1}\n", test_an_incident_that_is_missing_stops_reservations_and_not_the_others),
    ('        if i is None:\n            raise Broken(f"there is no incident {resource_id}")\n        rate', "        if i is None:\n            continue\n        rate", test_an_incident_that_is_missing_stops_reservations_and_not_the_others),
    ('if o is None or type(o.get("resources")) is not list:\n        raise Broken("the list of open incidents is missing or malformed")', "if not o or not o.get('resources'):\n        return []", test_an_incident_that_is_missing_stops_reservations_and_not_the_others),
    # what open incidents will still cost
    ("            going += cost.money(rate)", "            pass", KEPT), ("            going += cost.money(rate)", "            going = cost.money(rate)", KEPT),
    ("            still.append(resource_id)\n            going +=", "            still.append(resource_id)\n        if True:\n            going +=", KEPT),
    ("Fraction(wall + l_watch_s, cost.HOUR)", "Fraction(wall, cost.HOUR)", KEPT), ("Fraction(wall + l_watch_s, cost.HOUR)", "Fraction(59_400 + l_watch_s, cost.HOUR)", test_a_longer_job_keeps_back_more),
    ("settings.overhead)), life)", "settings.overhead)), Fraction(0))", KEPT), ("if type(wall) is int and wall > 0 else", "if True else", test_a_job_whose_length_is_malformed_is_refused_beside_an_open_incident),
    ('return str(cost.round_up(cost.money(r["w"]) + cost.money(r["incidents_usd"])))', 'return r["w"]', KEPT),
    ('"committed": _swap(b, _held(r), "0.00")', '"committed": _swap(b, r["w"], "0.00")', lambda: test_what_was_kept_back_comes_back_with_the_reservation("given back")),
    ('"committed": _swap(b, _held(r), actual)', '"committed": _swap(b, r["w"], actual)', lambda: test_what_was_kept_back_comes_back_with_the_reservation("reconciled")),
    # the bill
    ('off += cost.money(r["in_project_usd"])', "pass", READERS), ('off += cost.money(r["in_project_usd"])', 'off += cost.money(r["w"])', READERS),
    ('            elif r["state"] != RELEASED:\n                open_jobs', "            elif True:\n                open_jobs", test_what_isnt_taken_off),
    ("off += sum(min(rows.get(job_id, Fraction(0)), held) for", "off += sum(rows.get(job_id, Fraction(0)) for", test_what_isnt_taken_off),
    ("off += sum(min(rows.get(job_id, Fraction(0)), held) for", "off += sum(held for", test_what_isnt_taken_off),
    ("                    open_jobs[i[\"job_id\"]] += charged", "                    off += charged", READERS), ("                    open_jobs[i[\"job_id\"]] += charged", "                    pass", READERS),
    ("                    off += charged", "                    pass", READERS), ('if i.get("job_id") is not None:             #', 'if "cost_usd" in i:  #', test_what_isnt_taken_off),
    ("charged = cost.money(cost.round_up(cost.money(i[\"cost_usd\"])))", "charged = cost.money(i['cost_usd'])", lambda: test_what_isnt_taken_off()),
    ("cost.round_up(max(Fraction(0), total - off))", "cost.round_up(abs(total - off))", ARRIVES), ('"remainder": str(remainder), "look"', '"remainder": str(cost.round_up(cost.money(b["remainder"]) + cost.money(remainder))), "look"', ARRIVES),
    ('_budget(tx), cost.money(settings.overhead)\n', "_budget(tx), Fraction(0)\n", READERS), ('(committed, b["remainder"], settings.overhead)', "(committed, settings.overhead)", ARRIVES),
    ('(committed, b["remainder"], settings.overhead)', '(committed, b["remainder"])', test_the_overhead_line_is_held_back),
    ("> min(LOOK_USD, total * LOOK_SHARE)", ">= min(LOOK_USD, total * LOOK_SHARE)", LOOK), ("> min(LOOK_USD, total * LOOK_SHARE)", "> LOOK_USD", LOOK), ("> min(LOOK_USD, total * LOOK_SHARE)", "> total * LOOK_SHARE", LOOK),
    ('settings.project == STUDIES and b["look"]', 'b["look"]', LOOK), ('and b["look"] and cost.money', "and False and cost.money", LOOK),
    ('cost.money(b["remainder"]) > cost.money(settings.explained)', "True", LOOK), ('cost.money(b["remainder"]) > cost.money(settings.explained)', 'cost.money(b["remainder"]) >= cost.money(settings.explained)', LOOK),
    ('if b["bill_read_at"] and bill.read_at <', "if False and bill.read_at <", OLD), ('and bill.read_at < _when', "and bill.read_at <= _when", OLD), ('"bill_read_at": read_at and read_at.isoformat()', '"bill_read_at": b["bill_read_at"]', OLD),
    ("        if older and not settled:", "        if older:", SETTLED), ("        if older and not settled:", "        if False:", OLD), ('cost.money(b["remainder"]) + cost.money(r["w"])', 'cost.money(b["remainder"])', SETTLED),
    ('cost.money(b["remainder"]) + cost.money(r["w"])', 'cost.money(b["remainder"]) + cost.money(actual)', SETTLED), ("_when(b[\"bill_read_at\"]))\n        if older and", "_when(b[\"bill_read_at\"])) and False\n        if older and", SETTLED),
    ("(read_at is None or read_at < _when", "(read_at and read_at < _when", OLD), ("(read_at is None or read_at < _when", "(read_at is None or read_at <= _when", OLD), ('older = b["bill_read_at"] and (read_at', 'older = False and (read_at', OLD),
    ('older = b["bill_read_at"] and (read_at', 'older = False and (read_at', CLOSINGS), ("read_at is None and cost.money(inside) > 0 or", "", OLD), ("or read_at and read_at.tzinfo is None:", ":", OLD), ("    if bill.read_at.tzinfo is None:", "    if False:", OLD),
    ("    if cost.money(inside) > cost.money(actual):", "    if False:", test_the_part_of_the_cost_in_this_project_is_never_above_the_whole), ('"in_project_usd": inside', '"in_project_usd": actual', test_the_part_of_the_cost_in_this_project_is_never_above_the_whole),
    ('for name in ("committed", "remainder"):', 'for name in ("committed",):', lambda: test_a_budget_without_a_good_remainder_stops_everything({"remainder": "-0.01"})),
    ('        for name in ("overhead", "explained"):\n            cost.money(getattr(self, name), name)\n', "", SETTINGS),
    ('"job_id": new["job_id"] if job_id is None else job_id}', '"job_id": job_id}', test_a_label_that_was_said_once_stays), ('"job_id": new["job_id"] if job_id is None else job_id}', '"job_id": new["job_id"]}', test_a_label_that_was_said_once_stays),
    # the heartbeat, the approval, and giving up
    ("        if silent := _heartbeat(tx):\n            return Answer(None, (silent,))\n", "", BEAT), ("beat, now = tx.get(HEARTBEAT) or {}, tx.time()", "beat, now = tx.get(HEARTBEAT) or {}, dt.datetime.now(dt.timezone.utc)", BEAT),
    ("if age > STALE else None", "if age >= STALE else None", BEAT), ("    if age < dt.timedelta(0):", "    if False:", BEAT), ("STALE = dt.timedelta(minutes=15)", "STALE = dt.timedelta(minutes=16)", BEAT),
    ("    except (KeyError, TypeError, ValueError):\n        return \"the", "    except (KeyError, TypeError):\n        return \"the", BEAT), ("    except (KeyError, TypeError, ValueError):\n        return \"the", "    except (KeyError, ValueError):\n        return \"the", BEAT),
    ("    except (KeyError, TypeError, ValueError):\n        return \"the", "    except (TypeError, ValueError):\n        return \"the", BEAT),
    ("        if approval is not None and used:\n", "        if False:\n", test_an_approval_counts_for_one_reservation_ever), ("            tx.set(f\"approvals/{approval['build_id']}\", {\"reservation_id\": new})", "            pass", test_an_approval_counts_for_one_reservation_ever),
    ("        if approval is not None and used:\n", "        if False:\n", test_twenty_at_once_with_one_approval), ('or approval is not None) and not _approved', ") and not _approved", lambda: test_an_approval_that_isnt_whole_is_refused_even_if_none_is_needed("a/b")),
    ('r"[A-Za-z0-9-]{1,64}"', 'r"(?s).*"', lambda: test_an_approval_that_isnt_whole_is_refused_even_if_none_is_needed("a/b")),
    ('if r["state"] != RESERVED or r["create_requests"]:\n            return r["state"]\n        return _release', 'if r["state"] != RESERVED:\n            return r["state"]\n        return _release', GIVE),
    ('if r["state"] != RESERVED or r["create_requests"]:\n            return r["state"]\n        return _release', 'if r["create_requests"]:\n            return r["state"]\n        return _release', GIVE),
    ('return _release(tx, reservation_id, r, why, True, tx.time())', 'return _release(tx, reservation_id, r, why, False, tx.time())', GIVE),
    ('r["job_gone_at"] is None or r["fin_requests"]:', 'r["job_gone_at"] is None:', lambda: test_a_finalization_that_was_asked_for_isnt_ruled_out("lost")),
    ('r["job_gone_at"] is None or r["fin_requests"]:', 'r["fin_requests"]:', RULE), ('        if r["no_finalization"]:\n            return True\n', "", RULE),
    ('        tx.set(BUDGET, {**b, "holders": _without(b, reservation_id)})\n        tx.set(_path(reservation_id), {**r, "state": ENDED, "no_f', '        tx.set(_path(reservation_id), {**r, "state": ENDED, "no_f', RULE),
]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, test = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in reservations.py {SOURCE.count(old)} times"
    test()                                      # passes on the real code
    monkeypatch.setitem(globals(), "r", module(SOURCE.replace(old, new)))
    try:
        test()
    except NameError:                           # the break itself is wrong, so it shows nothing
        raise
    except (Exception, pytest.fail.Exception):
        return
    pytest.fail(f"{test.__name__} doesn't notice {new!r}")
