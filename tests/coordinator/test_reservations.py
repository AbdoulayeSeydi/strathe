"""T0-11C: P-0.11 (a) to (g), offline. Firestore and Batch are stand-ins here, so this shows that the logic is right, not that the real
services behave as assumed: no P-check is claimed. BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import copy
import datetime as dt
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
W = Fraction("39.18")                           # Appendix A's job, worked out by hand in test_cost.py
PRICES, KEEP, L = cost.load_prices(TABLE), cost.Storage(365, 0), 1800
APPROVAL = {"approver": "a person", "time": "2027-01-10T11:00:00Z", "build_id": "b-1"}


# ---------------------------------------------------------------- the stand-ins

class Crash(Exception):
    """The process is killed here."""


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
        with self.store.lock:
            self.read.setdefault(path, self.store.version.get(path, 0))
            value = copy.deepcopy(self.store.docs.get(path))
        if self.meet:                           # everyone has read before anyone writes
            meet, self.meet = self.meet, None
            meet.wait(timeout=20)
        return value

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
        self.settings = r.Settings("strathe-studies", allowance, contingency, threshold, slots, MIN, 2 * MIN)
        r.open_budget(self.store)

    def clock(self):
        return self.now

    def reserve(self, job_id="job-1", approval=None, needs="none", **changes):
        j = {**copy.deepcopy(JOB), "approval": needs, "labels": {"job_id": job_id}, **changes}
        return r.reserve(self.store, j, PRICES, KEEP, L, self.settings, self.clock, approval)

    def submit(self, rid):
        return r.submit(self.store, self.batch, rid, "spec", self.clock)

    def recover(self):
        return r.recover(self.store, self.batch, self.settings, self.clock)

    def state(self, rid):
        return self.store.docs[f"reservations/{rid}"]["state"]

    def budget(self):
        b = self.store.docs["budget/current"]
        return Fraction(b["committed"]), len(b["holders"])

    def audit(self):
        """What must hold at every moment, whatever failed. Worked out from the reservations, not from the code's own sums."""
        rs = {p.split("/")[1]: d for p, d in self.store.docs.items() if p.startswith("reservations/")}
        b = self.store.docs["budget/current"]
        assert Fraction(b["committed"]) == sum(
            (Fraction(d["actual"] if d["state"] == "RECONCILED" else d["w"]) for d in rs.values() if d["state"] != "RELEASED"), Fraction(0))
        assert sorted(b["holders"]) == sorted(i for i, d in rs.items() if d["state"] in ("RESERVED", "RECOVERING", "SUBMITTED"))
        assert Fraction(b["committed"]) + Fraction(self.settings.contingency) <= Fraction(self.settings.allowance)
        assert len(b["holders"]) <= self.settings.max_concurrent_jobs
        assert len(self.batch.made) == len(set(self.batch.made))
        for name, (uid, _) in self.batch.all.items():       # no job without its money
            d = rs[name.removeprefix("rsv-")]
            assert d["state"] != "RELEASED" and d["uid"] in (None, uid)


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
    world = World()                             # (200 - 20) / 39.18 = 4.59, so 4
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
    assert world.store.docs[f"reservations/{rid}"] == {
        "state": "RESERVED", "job_id": "job-1", "e": "81.66", "w": "39.18", "l_watch_s": 1800, "approval": APPROVAL,
        "reserved_at": "2027-01-10T12:00:00+00:00", "lease_expires": "2027-01-10T12:10:00+00:00",
        "deadline": "2027-01-11T04:30:00+00:00",                        # 59,400 s = 16.5 h later
        "create_requests": 0, "uid": None, "absent_since": None}


def test_the_last_cent_and_the_last_slot_can_be_used():
    assert World(allowance="59.18", slots=1).reserve().reservation_id
    assert World(allowance="59.17", slots=1).reserve().reservation_id is None


def test_a_refusal_writes_nothing():
    world = World()
    world.reserve("job-0")
    before = copy.deepcopy(world.store.docs)
    refused = [world.reserve("job-0"), world.reserve(max_cost_usd_hard="39.17"), world.reserve(max_wall_clock=None),
               world.reserve(tier="T4"), *(world.reserve(bad) for bad in ("", "A", "a/b", "../x", "a" * 64, "a\n", 7, None))]
    assert all(a.reservation_id is None and a.reasons for a in refused) and world.store.docs == before


def test_a_job_over_the_threshold_needs_a_complete_approval():
    world = World(threshold="81.65")            # E is $81.66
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


def test_a_job_id_can_be_used_again_only_after_a_release():
    world = World()
    rid = world.reserve().reservation_id
    assert rid in world.reserve().reasons[0]
    world.batch.fault = "refused"
    assert world.submit(rid) == "RELEASED"
    again = world.reserve().reservation_id
    assert again not in (None, rid)
    world.submit(again)
    world.batch.turn(f"rsv-{again}", "SUCCEEDED")
    r.follow(world.store, world.batch)
    r.reconcile(world.store, again, "1.00")
    assert again in world.reserve().reasons[0]                          # its results exist, for good


@pytest.mark.parametrize("bad", [
    None, {}, {"committed": "0.00"}, {"committed": 0, "holders": []}, {"committed": "-1.00", "holders": []},
    {"committed": "0.00", "holders": None}, {"committed": "0.00", "holders": ["a", "a"]},
    {"committed": "0.00", "holders": [], "more": 1}])
def test_a_missing_or_malformed_budget_stops_everything(bad):
    world = World()
    world.store.docs.pop("budget/current")
    if bad is not None:
        world.store.docs["budget/current"] = bad
    before = copy.deepcopy(world.store.docs)
    for act in (world.reserve, world.recover, lambda: r.follow(world.store, world.batch)):
        with pytest.raises(r.Broken):
            act()
    assert world.store.docs == before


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
            r.Settings("p", "1", "0", "1", 1, timeout, grace)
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
            second, world = second + 1, World(allowance="59.18")        # money for one job only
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
    assert first == 9                           # 8 steps: before and after the reservation, the count, the creation and the UID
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
        assert r.follow(world.store, world.batch) == {rid: "ENDED"}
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
    world = World()
    rid = world.reserve().reservation_id
    world.submit(rid)
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    meanwhile(world, "get", lambda: r.follow(world.store, world.batch))
    assert r.follow(world.store, world.batch) == {rid: "ENDED"}
    world.audit()


def test_a_busy_reservation_doesnt_hold_up_the_others():
    world = World()
    a, b = (world.reserve(j).reservation_id for j in ("job-a", "job-b"))
    for rid in (a, b):
        world.submit(rid)
        world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    run, calls = world.store.run, []

    def busy(change):
        calls.append(1)
        if len(calls) == 2:                     # the list of holders is the first
            raise r.Contention
        return run(change)
    world.store.run = busy
    assert r.follow(world.store, world.batch) == {a: "busy", b: "ENDED"}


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


@pytest.mark.parametrize("state", ["SUCCEEDED", "FAILED", "CANCELLED"])
def test_an_ended_job_frees_its_slot_and_keeps_its_money(state):
    world, rid = running(slots=1)
    for going in ("STATE_UNSPECIFIED", "QUEUED", "SCHEDULED", "RUNNING", "CANCELLATION_IN_PROGRESS", "DELETION_IN_PROGRESS"):
        world.batch.turn(f"rsv-{rid}", going)
        assert r.follow(world.store, world.batch) == {rid: "SUBMITTED"} and world.budget() == (W, 1)
    world.batch.turn(f"rsv-{rid}", state)
    assert r.follow(world.store, world.batch) == {rid: "ENDED"} and world.budget() == (W, 0)
    assert world.store.docs[f"reservations/{rid}"]["batch_state"] == state
    assert world.reserve("job-2").reservation_id


def test_a_job_that_cant_be_seen_keeps_its_slot():
    world, rid = running()
    world.batch.down = True
    assert r.follow(world.store, world.batch) == {rid: "lookup failed"}
    world.batch.down = False
    world.batch.all[f"rsv-{rid}"] = ("uid-other", "SUCCEEDED")
    assert r.follow(world.store, world.batch) == {rid: "job missing"}
    world.batch.all.clear()
    assert r.follow(world.store, world.batch) == {rid: "job missing"} and world.budget() == (W, 1)
    settle(world)                               # its UID is known, so recovery has no say in it
    assert world.state(rid) == "SUBMITTED" and world.budget() == (W, 1)
    fresh = world.reserve("job-2").reservation_id
    assert r.follow(world.store, world.batch) == {rid: "job missing", fresh: "RESERVED"}


def test_the_actual_cost_replaces_w():
    world, rid = running()
    world.reserve("job-2")
    with pytest.raises(r.Broken):
        r.reconcile(world.store, rid, "12.345")                         # it is still running
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    r.follow(world.store, world.batch)
    for bad in ("-1", "", "1e3", 12.34, None):
        with pytest.raises(cost.Refused):
            r.reconcile(world.store, rid, bad)
    assert world.budget() == (2 * W, 1)
    assert r.reconcile(world.store, rid, "12.341") is False
    assert world.budget() == (W + Fraction("12.35"), 1)                 # rounded up to the cent
    assert r.reconcile(world.store, rid, "12.341") is False             # asked twice, counted once
    assert world.budget() == (W + Fraction("12.35"), 1)
    with pytest.raises(r.Broken):
        r.reconcile(world.store, rid, "13.00")
    world.audit()


def test_a_cost_above_w_is_counted_and_reported():
    for actual, above in (("39.18", False), ("39.181", True)):
        world, rid = running()
        world.batch.turn(f"rsv-{rid}", "FAILED")
        r.follow(world.store, world.batch)
        assert r.reconcile(world.store, rid, actual) is above
        assert world.store.docs[f"reservations/{rid}"]["above_w"] is above
        assert world.budget()[0] == (Fraction("39.19") if above else W)


def test_documents_that_contradict_each_other_stop_the_change():
    world, rid = running()
    world.batch.turn(f"rsv-{rid}", "SUCCEEDED")
    r.follow(world.store, world.batch)
    world.store.docs["budget/current"]["committed"] = "39.17"           # less than the reservation holds
    with pytest.raises(r.Broken):
        r.reconcile(world.store, rid, "1.00")
    with pytest.raises(r.Broken):
        world.submit("0" * 32)                                          # no such reservation
    world = World()
    rid = world.reserve().reservation_id
    world.store.docs["budget/current"]["holders"] = []
    world.batch.fault = "refused"
    with pytest.raises(r.Broken):
        world.submit(rid)
    assert world.state(rid) == "RESERVED"


# ---------------------------------------------------------------- everything together

def walk(seed):
    """Forty actions in random order. Requests get lost, late or refused, lookups fail, and the process is killed at random steps. A
    request arrives within the request timeout or never, as Settings assumes."""
    rng, world, seen = random.Random(seed), World(allowance="150.00", slots=2), set()

    def forward():
        world.batch.arrive()
        world.now += rng.choice([MIN, 3 * MIN, 11 * MIN])

    def any_reservation(state=None):
        ids = [p.split("/")[1] for p, d in world.store.docs.items() if p.startswith("reservations/") and state in (None, d["state"])]
        return rng.choice(ids) if ids else None

    def submit():
        if rid := any_reservation():
            world.batch.fault = rng.choice([None, None, "lost", "late", "never", "refused"])
            world.submit(rid)

    def end():
        if world.batch.all:
            world.batch.turn(rng.choice(sorted(world.batch.all)), rng.choice(["SUCCEEDED", "FAILED"]))

    def settle_cost():
        if rid := any_reservation("ENDED"):
            r.reconcile(world.store, rid, rng.choice(["0", "7.77", "39.18"]))
    acts = [lambda: world.reserve(f"job-{rng.randrange(6)}"), submit, submit, world.recover, end,
            lambda: r.follow(world.store, world.batch), settle_cost, lambda: r.cancel_unregistered(world.store, world.batch)]
    for _ in range(40):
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
    world.audit()
    r.cancel_unregistered(world.store, world.batch)
    assert not world.batch.cancelled and not any(p.startswith("incidents/") for p in world.store.docs)
    assert all(d["state"] not in ("RESERVED", "RECOVERING") for p, d in world.store.docs.items() if p.startswith("reservations/"))
    return seen


def test_random_faults_in_random_order():
    seen = set()
    for seed in range(400):
        seen |= walk(seed)
    assert seen == {"RESERVED", "RECOVERING", "SUBMITTED", "ENDED", "RECONCILED", "RELEASED"}


# ---------------------------------------------------------------- each rule, broken on purpose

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
    ('        raise Broken("the budget document is missing")', '        b = {"committed": "0.00", "holders": []}',
     lambda: test_a_missing_or_malformed_budget_stops_everything(None)),
    ('len(set(b["holders"])) != len(b["holders"])', "False",
     lambda: test_a_missing_or_malformed_budget_stops_everything({"committed": "0.00", "holders": ["a", "a"]})),
    ("    if left < 0:", "    if False:", test_documents_that_contradict_each_other_stop_the_change),
    ("    if reservation_id not in b[\"holders\"]:", "    if False:", test_documents_that_contradict_each_other_stop_the_change),
    ("        if tx.get(BUDGET) is not None:", "        if False:", test_the_budget_is_opened_once),
    ("    if not (isinstance(job_id, str) and", "    if False and not (isinstance(job_id, str) and", test_a_refusal_writes_nothing),
    ("        if earlier and", "        if False and", test_twenty_at_once_with_one_job_id),
    ('["state"] != RELEASED:\n            return Answer', '["state"] in (RESERVED, SUBMITTED):\n            return Answer',
     test_a_job_id_can_be_used_again_only_after_a_release),
    ('["state"] != RELEASED:\n            return Answer', '["state"]:\n            return Answer',
     test_a_job_id_can_be_used_again_only_after_a_release),
    ("        if not d.admitted:", "        if False:", test_twenty_at_once_never_pass_the_allowance),
    ("            len(b[\"holders\"])), settings", "            0), settings", test_twenty_at_once_never_pass_the_slots),
    ('settings.contingency, b["committed"]', '"0.00", b["committed"]', test_the_last_cent_and_the_last_slot_can_be_used),
    ('(d.needs_approval or job.get("approval") != "none")', "d.needs_approval", test_a_definition_that_asks_for_a_person_needs_one_whatever_it_costs),
    ('(d.needs_approval or job.get("approval") != "none")', 'job.get("approval") != "none"',
     test_a_job_over_the_threshold_needs_a_complete_approval),
    ('job.get("approval") != "none"', 'job.get("approval") == "human"', test_a_definition_that_asks_for_a_person_needs_one_whatever_it_costs),
    ("isinstance(v, str) and v for v", "isinstance(v, str) for v", test_a_job_over_the_threshold_needs_a_complete_approval),
    ('_swap(b, "0.00", w), "holders": [*b["holders"], new]', '_swap(b, "0.00", w), "holders": b["holders"]',
     lambda: running()[0].audit()),
    ('"committed": _swap(b, "0.00", w)', '"committed": b["committed"]', test_twenty_at_once_never_pass_the_allowance),
    ('dt.timedelta(seconds=job["max_wall_clock"])', "LEASE", test_a_reservation_records_what_was_decided),
    ('if r["state"] != RESERVED or _time(clock) >= dt', 'if _time(clock) >= dt', test_nothing_is_created_once_the_lease_is_over_or_recovery_began),
    ('RESERVED or _time(clock) >= dt.datetime.fromisoformat(r["lease_expires"]):', "RESERVED:",
     test_nothing_is_created_once_the_lease_is_over_or_recovery_began),
    ('or r["create_requests"] != 1', "", test_a_refusal_after_an_unanswered_request_releases_nothing),
    ('return _release(tx, reservation_id, r, "Batch refused the job")', 'return r["state"]', test_a_refused_job_gives_its_money_back),
    ("    except Unavailable:\n        return RESERVED\n    except AlreadyExists", "    except Unavailable:\n        return store.run(refused)\n    except AlreadyExists",
     test_a_lost_answer_is_settled_by_asking_again),
    ('if r["state"] in (RESERVED, RECOVERING):', 'if r["state"] == RESERVED:', test_a_refusal_after_an_unanswered_request_releases_nothing),
    ('            tx.set(_path(reservation_id), {**r, "state": SUBMITTED, "uid": uid})', "            pass", test_an_ordinary_job),
    ("    except Contention:\n            out[reservation_id]", "    except AlreadyExists:\n            out[reservation_id]",
     test_a_busy_reservation_doesnt_hold_up_the_others),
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
    ('found.uid != r["uid"]:', "False:", test_a_job_that_cant_be_seen_keeps_its_slot),
    ('            return "job missing"  ', '            return store.run(lambda tx: _release(tx, reservation_id, r, ""))  ',
     test_a_job_that_cant_be_seen_keeps_its_slot),
    ('tx.set(BUDGET, {**b, "holders": _without(b, reservation_id)})', 'tx.set(BUDGET, {"committed": _swap(b, r["w"], "0.00"), "holders": _without(b, reservation_id)})',
     lambda: test_an_ended_job_frees_its_slot_and_keeps_its_money("FAILED")),
    ('            tx.set(BUDGET, {**b, "holders": _without(b, reservation_id)})\n', "",
     lambda: test_an_ended_job_frees_its_slot_and_keeps_its_money("FAILED")),
    ('if r["state"] == RECONCILED and r["actual"] == actual:', "if False:", test_the_actual_cost_replaces_w),
    ('if r["state"] == RECONCILED and r["actual"] == actual:', 'if r["state"] == RECONCILED:', test_the_actual_cost_replaces_w),
    ('        if r["state"] != ENDED:', "        if False:", test_the_actual_cost_replaces_w),
    ('"committed": _swap(b, r["w"], actual)', '"committed": b["committed"]', test_the_actual_cost_replaces_w),
    ("cost.money(actual) > cost.money(r", "cost.money(actual) >= cost.money(r", test_a_cost_above_w_is_counted_and_reported),
    ('r["state"] != RELEASED and r["uid"] in (None, job.uid)', 'r["uid"] in (None, job.uid)',
     test_a_job_that_appears_after_the_release_is_cancelled),
    ('r["uid"] in (None, job.uid):', 'r["uid"] == job.uid:', test_only_jobs_without_a_live_reservation_are_cancelled),
    (' and r["uid"] in (None, job.uid):', ":", test_only_jobs_without_a_live_reservation_are_cancelled),
    ("re.fullmatch(r\"rsv-", "re.match(r\"rsv-", test_only_jobs_without_a_live_reservation_are_cancelled),
    ("                    batch.cancel(job.name)", "                    pass", test_a_job_that_appears_after_the_release_is_cancelled),
    ("                if job.state not in FINAL:", "                if True:", test_a_job_that_appears_after_the_release_is_cancelled),
    ("except (Contention, Unavailable) as e:", "except Contention as e:", test_a_cancellation_that_fails_is_reported_and_tried_again),
    ("            if tx.get(path) is None:", "            if True:", test_a_cancellation_that_fails_is_reported_and_tried_again),
    ("isinstance(v, str) and v for v", "v for v", test_a_job_over_the_threshold_needs_a_complete_approval),
    ("        if tx.get(_path(new)) is not None:", "        if False:", test_an_id_that_exists_already_is_never_used_again),
    ('r["state"] != RESERVED or r["create_requests"]', 'r["create_requests"]',
     test_a_refusal_that_comes_after_the_release_gives_nothing_back_twice),
    ("        if found is None:\n            return RESERVED\n", "", test_a_lookup_that_fails_after_already_exists),
    ('if r["state"] in (RESERVED, RECOVERING):', "if True:", test_an_answer_that_comes_after_the_job_ended_changes_nothing),
    ('if r["state"] in (RESERVED, RECOVERING):', "if True:", test_an_answer_that_comes_after_the_release_registers_nothing),
    ('r["state"] != RELEASED and r["uid"] != uid:', "False:", test_another_jobs_uid_is_never_accepted),
    ('r["state"] != RELEASED and r["uid"] != uid:', 'r["uid"] != uid:', test_an_answer_that_comes_after_the_release_registers_nothing),
    ('if r["state"] == RESERVED and _time(clock) >=', "if _time(clock) >=", test_a_job_that_cant_be_seen_keeps_its_slot),
    ('            if r["state"] != RECOVERING:', "            if False:", test_an_absence_that_is_out_of_date_counts_for_nothing),
    ('        if r["state"] != SUBMITTED:', "        if False:", test_a_job_that_cant_be_seen_keeps_its_slot),
    ('            if now_r["state"] != SUBMITTED:', "            if False:", test_two_watchdogs_free_a_slot_once),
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
