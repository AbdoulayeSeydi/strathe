"""T0-12A: what the watchdog decides (plan section 2c), offline. Firestore and Batch are T0-11C's stand-ins; the rest is made up here. So
this shows that the rules are right, not that Google's services behave as assumed: no P-check is claimed. mutations.py breaks each
rule on purpose and checks that the test named there notices."""
import copy
import dataclasses
import datetime as dt
import importlib.util
import json
import random
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "coordinator")]
from services.coordinator import cost  # noqa: E402
from services.coordinator import reservations as rs  # noqa: E402
from services.watchdog import watchdog as w  # noqa: E402

_spec = importlib.util.spec_from_file_location("coordinator_standins", ROOT / "tests" / "coordinator" / "test_reservations.py")
standins = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = standins
_spec.loader.exec_module(standins)
standins.r = rs                                         # the stand-ins raise the real module's exceptions, not those of their own copy

START, MIN, HOUR = standins.START, dt.timedelta(minutes=1), dt.timedelta(hours=1)
JOB, PRICES = standins.JOB, standins.PRICES
PRICES = dataclasses.replace(PRICES, machines={**PRICES.machines, "t-8": ("t", 8, 32)})       # twice as dear
LIFE = dt.timedelta(seconds=JOB["max_wall_clock"])
HALF = dt.timedelta(seconds=standins.L)                 # L_watch, 30 minutes


class Batch(standins.FakeBatch):
    """As in Batch, a cancelled job is on its way out for a while."""
    refuse = ()

    def cancel(self, name):
        if self.down or name in self.refuse:
            raise rs.Unavailable("no answer")
        self.cancelled.append(name)
        self.turn(name, "CANCELLATION_IN_PROGRESS")


class Compute:
    def __init__(self):
        self.all, self.gone, self.allowed, self.down, self.made = [], [], True, False, 100

    def list(self):
        if self.down:
            raise ConnectionError("no answer")
        return list(self.all)

    def delete(self, r):
        if not self.allowed:
            raise PermissionError("403")
        self.gone.append(r.name)
        self.all.remove(r)


class World(standins.World):
    settings: rs.Settings

    def __init__(self, **options):
        super().__init__(**{"allowance": "900.00", **options})
        self.batch, self.compute, self.alerts, self.beats = Batch(), Compute(), [], []
        self.tries, self.broken = {}, set()

    def start(self, job_id, **changes):
        """A reserved and submitted job whose one attempt starts now. Returns its Batch name."""
        rid = self.reserve(job_id, **changes).reservation_id
        assert self.submit(rid) == "SUBMITTED"
        name = rs.job_name(rid)
        self.tries[name] = [w.Attempt(self.now, None)]
        return name

    def facts(self, name):
        return self.doc(name[4:])

    def finalizing(self, job_id, **changes):
        """A job that has ended, with nothing left of it, and whose finalization has just started. Returns both names."""
        name = self.start(job_id, **changes)
        self.batch.turn(name, "SUCCEEDED")
        self.tries[name] = [w.Attempt(self.now, self.now)]
        self.run()
        assert self.finalize(name[4:]) == "STARTED"
        fin = rs.finalization_name(name[4:])
        self.tries[fin] = [w.Attempt(self.now, None)]
        return name, fin

    def slots(self, n):
        self.settings = dataclasses.replace(self.settings, max_concurrent_jobs=n)

    def attempts(self, job):
        if job.name in self.broken:
            raise rs.Unavailable("no answer")
        return self.tries[job.name]

    def alert(self, key, text):
        self.alerts.append((key, text))

    def run(self, after=dt.timedelta(0), **changes):
        self.now += after
        self.alerts.clear()
        return w.run(**{"settings": self.settings, "store": self.store, "batch": self.batch, "attempts": self.attempts,
                        "compute": self.compute, "prices": PRICES, "alert": self.alert,
                        "heartbeat": self.beats.append, "clock": self.clock, **changes})

    def raised(self, part):
        return [text for key, text in self.alerts if part in key]

    def record(self, name):
        return self.store.docs.get(f"cancellations/{self.batch.all[name][0]}")

    def add(self, name="d", kind="disk", age=2 * HOUR, labels=None, users=(), type="pd-ssd", size=500 * cost.GIB):
        """Returns Google's ID of it."""
        self.compute.made += 1
        x = w.Resource(kind, str(self.compute.made), name, self.now - age, {"job_id": "gone"} if labels is None else labels, users, type, size)
        self.compute.all.append(x)
        return x.id


@pytest.fixture
def world():
    return World()


def quiet(report):
    return not report.problems and report.heartbeat


# ---------------------------------------------------------------- 1. the deadline

def test_a_job_is_cancelled_at_its_deadline_and_not_before(world):
    name = world.start("a")
    world.now = START + LIFE - dt.timedelta(seconds=1)
    assert quiet(world.run()) and world.batch.cancelled == []
    report = world.run(dt.timedelta(seconds=1))
    assert list(report.cancelled) == world.batch.cancelled == [name] and "deadline" in report.cancelled[name] and quiet(report)
    at = (START + LIFE).isoformat()
    assert world.record(name) == {"job": name, "uid": "uid-0", "reason": report.cancelled[name], "crossed": at, "asked_at": at, "accepted_at": at}


def test_a_job_that_is_being_cancelled_or_has_ended_is_left_alone(world):
    for i, state in enumerate(("CANCELLATION_IN_PROGRESS", "DELETION_IN_PROGRESS", "SUCCEEDED", "FAILED", "CANCELLED")):
        world.batch.turn(world.start(f"j{i}"), state)
    assert quiet(world.run(LIFE)) and world.batch.cancelled == []


def test_the_first_reason_stays_when_a_cancellation_has_to_be_repeated(world):
    name = world.start("a")
    world.batch.refuse = (name,)
    report = world.run(LIFE)
    assert not report.heartbeat and not report.cancelled and world.raised(f"checking {name}")
    first = world.record(name)
    assert first["accepted_at"] is None
    world.batch.refuse = ()
    assert quiet(world.run(5 * MIN))
    assert world.record(name) == {**first, "accepted_at": (START + LIFE + 5 * MIN).isoformat()}


def test_the_reason_is_saved_before_the_request(world):
    name, seen = world.start("a"), []
    real = world.batch.cancel
    world.batch.cancel = lambda n: (seen.append(world.record(n)), real(n))
    world.run(LIFE)
    assert seen[0]["reason"].startswith("past its deadline") and world.batch.cancelled == [name]


# ---------------------------------------------------------------- 2. the accrued cost

ONE_VM = Fraction("0.20")                               # an hour of the machine: 4 x $0.03 + 16 x $0.005, worked out in test_cost.py


def simple(ceiling="1.00", overhead="0.10"):
    return {**copy.deepcopy(JOB), "max_cost_usd_hard": ceiling, "vm_overhead": overhead}


def rate(job):
    """Dollars an hour, by hand."""
    disks = sum(Fraction(d["size_bytes"], 2**30) * PRICES.price["disk_" + d["type"]] / 730 for d in job["disks"])
    return (ONE_VM + disks) * (1 + Fraction(job["vm_overhead"]))


def test_the_accrued_cost_is_every_attempts_vm_time():
    j, t = simple(), START
    tries = [w.Attempt(t, t + HOUR), w.Attempt(t + 30 * MIN, None), w.Attempt(t + 3 * HOUR, None)]
    assert w.accrued(j, tries, PRICES, t + 2 * HOUR) == Fraction(5, 2) * rate(j)            # 1 h, 1.5 h so far, and one not started yet
    assert w.accrued(j, [], PRICES, t) == 0


def test_when_the_ceiling_was_reached_is_worked_out_exactly():
    """At random, against small steps: the moment is right, and it exists exactly when the accrued cost has reached the ceiling."""
    seen = set()
    for n in range(300):
        r = random.Random(n)
        j = simple(ceiling=f"{r.uniform(.1, 2):.2f}")
        tries = []
        for _ in range(r.randrange(6)):
            a = START + r.randrange(600) * MIN
            tries.append(w.Attempt(a, r.choice([None, a + r.randrange(300) * MIN])))
        now = START + r.randrange(900) * MIN
        ceiling, at = Fraction(j["max_cost_usd_hard"]), w.reached(j, tries, PRICES, now)
        seen.add(at is None)
        assert (at is not None) == (w.accrued(j, tries, PRICES, now) >= ceiling)
        if at is not None:
            second = dt.timedelta(seconds=1)
            assert at <= now and w.accrued(j, tries, PRICES, at - second) < ceiling <= w.accrued(j, tries, PRICES, at + second)
    assert seen == {True, False}


def test_a_job_is_cancelled_when_its_cost_reaches_the_ceiling(world):
    name = world.start("a", max_cost_usd_hard="50.00")
    j = world.facts(name)
    j["max_cost_usd_hard"] = "0.50"                     # W was wrong, for the test: a tiny ceiling, as in P-0.10
    hours = Fraction("0.50") / rate(j)
    at = START + dt.timedelta(seconds=float(hours * 3600))
    world.now = at - dt.timedelta(seconds=1)
    assert quiet(world.run()) and world.batch.cancelled == []
    world.now = at + 4 * MIN
    report = world.run()
    assert world.batch.cancelled == [name] and "max_cost_usd_hard, $0.50" in report.cancelled[name] and quiet(report)
    crossed = dt.datetime.fromisoformat(world.record(name)["crossed"])
    assert abs(crossed - at) < dt.timedelta(milliseconds=1) and world.record(name)["asked_at"] == world.now.isoformat()


@pytest.mark.parametrize("how", ["attempts", "facts", "price", "attempt"])
def test_a_cost_that_cant_be_worked_out_cancels_nothing_and_stops_the_heartbeat(world, how):
    name, other = world.start("a"), world.start("b")
    if how == "attempts":
        world.broken.add(name)
    elif how == "facts":
        del world.facts(name)["machine"]
    elif how == "price":
        world.facts(name)["machine"]["type"] = "z9-huge-1"
    else:
        world.tries[name] = [w.Attempt(START, START - MIN)]
    world.facts(other)["max_cost_usd_hard"] = "0.01"
    report = world.run(HOUR)
    assert world.batch.cancelled == [other]             # the other job is still judged
    assert len(report.problems) == 1 and world.raised(f"checking {name}") and not report.heartbeat and world.beats == []
    assert world.run(LIFE).cancelled.keys() == {name}   # the deadline doesn't need the cost


# ---------------------------------------------------------------- the VMs that were seen, beside Batch's records (T0-12B)

JOBS_DISKS = tuple((x["type"], x["size_bytes"]) for x in JOB["disks"])


def vm(world, job_id, created, type=JOB["machine"]["type"], disks=JOBS_DISKS):
    """A VM of the job, since `created`. Returns it."""
    world.add("vm", "vm", world.now - created, {"job_id": job_id}, None, type, 0)
    world.compute.all[-1] = dataclasses.replace(world.compute.all[-1], disks=disks)
    return world.compute.all[-1]


def saved(world, name):
    return world.store.docs.get(f"vms/{name[4:]}", {})


def every_5(world, until):
    """Runs every 5 minutes, as Cloud Scheduler does. Returns when the job was cancelled, or None."""
    while world.now < until:
        world.run(5 * MIN)
        if world.batch.cancelled:
            return world.now
    return None


def poor(world, dollars, **changes):
    name = world.start("a", **changes)
    world.facts(name)["max_cost_usd_hard"] = dollars
    return name


def test_a_job_without_attempts_in_batchs_records_is_cancelled_at_its_ceiling(world):
    name = poor(world, "0.50")
    world.tries[name] = []
    vm(world, "a", START)
    at = START + dt.timedelta(seconds=float(Fraction("0.50") / rate(world.facts(name)) * 3600))
    assert at <= every_5(world, START + LIFE) <= at + 5 * MIN
    assert abs(dt.datetime.fromisoformat(world.record(name)["crossed"]) - at) < dt.timedelta(milliseconds=1)


def test_a_vm_that_is_gone_still_counts(world):
    """Batch lost the first attempt with its VM, and shows only the second."""
    name = poor(world, "0.50")
    hour = rate(world.facts(name))
    lost = vm(world, "a", START)
    world.run(HOUR)
    world.compute.all.remove(lost)
    vm(world, "a", START + HOUR)
    world.tries[name] = [w.Attempt(START + HOUR, None)]
    at = START + dt.timedelta(seconds=float(Fraction("0.50") / hour * 3600))
    assert at <= every_5(world, START + LIFE) <= at + 5 * MIN


def test_what_is_kept_of_a_vm(world):
    name = world.start("a")
    x = vm(world, "a", START - 2 * MIN)
    for kind in ("disk", "snapshot"):                   # they have IDs too, and are no machines
        world.add(kind, kind, dt.timedelta(0), {"job_id": "a"})
    for _ in range(2):
        assert quiet(world.run(5 * MIN))
    last = world.now
    world.compute.all.clear()
    world.run(5 * MIN)
    d = JOB["disks"]
    (vm_id, kept), = saved(world, name).items()
    assert vm_id == x.id and kept == {"type": x.type, "disks": [{"type": y["type"], "size_bytes": y["size_bytes"]} for y in d], "created": (START - 2 * MIN).isoformat(),
                    "seen": last.isoformat(), "usd_per_hour": kept["usd_per_hour"]}
    assert 0 <= Fraction(kept["usd_per_hour"]) - rate(world.facts(name)) / (1 + Fraction(JOB["vm_overhead"])) < Fraction(1, 10**9)


def test_at_each_moment_the_larger_number_counts():
    """Not the larger of the two sums, and no machine twice."""
    j, t = simple(), START
    usual = rate(j) / Fraction("1.10")

    def kept(a, b, price=usual):
        return {"created": (t + a * HOUR).isoformat(), "seen": (t + b * HOUR).isoformat(), "usd_per_hour": price if price is None else str(cost.round_up(price, 9))}

    def hours(tries, vms):
        found = w.accrued(j, [w.Attempt(t + a * HOUR, t + b * HOUR) for a, b in tries], PRICES, t + 9 * HOUR, vms) / rate(j)
        return round(float(found), 6)
    assert hours([(0, 2)], [kept(0, 2)]) == 2                       # one machine
    assert hours([(0, 2)], [kept(1, 3)]) == 3                       # one after the other, though each sum is 2
    assert hours([(0, 2), (0, 2)], [kept(0, 3)]) == 5
    assert hours([(0, 2)], [kept(0, 2), kept(0, 2)]) == 4
    assert hours([], [kept(8, 12)]) == hours([(8, 12)], []) == 1 and hours([(10, 12)], [kept(10, 12)]) == 0        # up to now, and not before
    assert hours([(0, 1)], [kept(0, 1, 3 * usual)]) == 3 and hours([(0, 1)], [kept(0, 1, usual / 4)]) == .25       # at its own price
    assert hours([(0, 1), (0, 1)], [kept(0, 1, 3 * usual)]) == 4
    assert hours([], [kept(0, 1, None)]) == 1


def test_a_job_whose_records_are_complete_isnt_stopped_early(world):
    """Its VM is there 6 minutes before the attempt and 4 minutes after it. The next attempt has a new one."""
    name = poor(world, "1.00")
    hour, tries, real = rate(world.facts(name)), [], Fraction(0)
    world.tries[name] = []
    while not world.batch.cancelled:
        x, start = vm(world, "a", world.now), world.now
        world.tries[name] = [*tries, w.Attempt(start + 6 * MIN, None)]
        every_5(world, start + 60 * MIN)
        tries = [*tries, w.Attempt(start + 6 * MIN, start + 56 * MIN)]
        world.compute.all.remove(x)
        real += Fraction((world.now - start) // MIN, 60) * hour
    assert real >= Fraction("1.00") > real - Fraction(1, 6) * hour      # `real` holds the overhead: 1.00 / 1.10 of real VM time


def test_the_finalization_counts_the_first_jobs_vms(world):
    name, fin = world.finalizing("a")
    world.facts(name)["max_cost_usd_hard"] = "0.50"
    world.tries[name] = world.tries[fin] = []
    vm(world, "a", world.now)
    at = world.now + dt.timedelta(seconds=float(Fraction("0.50") / rate(world.facts(name)) * 3600))
    world.compute.all[-1] = dataclasses.replace(world.compute.all[-1], created=world.now - HOUR)        # half an hour of it was the first job's
    assert at - HOUR <= every_5(world, START + LIFE) <= at - HOUR + 5 * MIN and world.batch.cancelled == [fin]


@pytest.mark.parametrize("type_, disks", [("z9-huge-1", (("pd-ssd", cost.GIB),)), (JOB["machine"]["type"], (("pd-new", cost.GIB),)),
                                          (JOB["machine"]["type"], None), (JOB["machine"]["type"], ()), (JOB["machine"]["type"], (("pd-ssd", 0),)), ("", None)])
def test_a_vm_without_a_price_is_a_problem_and_never_free(world, type_, disks):
    name = poor(world, "0.50")
    world.tries[name] = []
    x = vm(world, "a", START, type_, disks)
    report = world.run(5 * MIN)
    assert not report.heartbeat and len(report.problems) == 1 and world.raised(f"pricing VM {x.id}") and not report.cancelled
    assert saved(world, name)[x.id]["usd_per_hour"] is None
    at = START + dt.timedelta(seconds=float(Fraction("0.50") / rate(world.facts(name)) * 3600))
    assert at <= every_5(world, START + LIFE) <= at + 5 * MIN


@pytest.mark.parametrize("type_, disks, other", [
    (None, None, False), ("t-8", None, True), (None, (("pd-ssd", 10 * cost.GIB),), True), (None, "twice", True)])
def test_a_vm_that_isnt_the_reservations_raises_an_alert(world, type_, disks, other):
    own = [*JOB["disks"], {"kind": "new", "type": "pd-ssd", "size_bytes": 100 * cost.GIB}]
    planned = tuple((d["type"], d["size_bytes"]) for d in own)
    world.start("a", disks=own, max_cost_usd_hard="60.00", max_estimated_cost_usd="95.00")
    x = vm(world, "a", START, type_ or JOB["machine"]["type"], planned * 2 if disks == "twice" else disks or planned)
    assert quiet(world.run(5 * MIN)) and len(world.raised(f"another machine: vm {x.id}")) == other


def test_a_dearer_machine_costs_more(world):
    name = poor(world, "0.50")
    x = vm(world, "a", START, "t-8")          # Batch shows an attempt, but not on which machine
    dear = (rate(world.facts(name)) + ONE_VM * Fraction("1.10"))
    at = START + dt.timedelta(seconds=float(Fraction("0.50") / dear * 3600))
    assert at <= every_5(world, START + LIFE) <= at + 5 * MIN and world.batch.cancelled == [name] and x.id in saved(world, name)


def test_if_the_list_fails_the_jobs_are_judged_by_what_was_seen_before(world):
    name = poor(world, "0.50")
    world.tries[name] = []
    vm(world, "a", START)
    world.run(2 * HOUR)
    world.compute.down = True
    report = world.run(HOUR)
    assert not report.heartbeat and world.raised("keeping the VMs") and not report.cancelled        # nobody saw it in this hour
    world.facts(name)["max_cost_usd_hard"] = "0.30"
    assert world.run(MIN).cancelled.keys() == {name}


def test_vms_that_cant_be_saved_still_count_in_this_run(world):
    name, other = poor(world, "0.10"), world.start("b")
    world.tries[name] = []
    vm(world, "a", START)
    vm(world, "b", START)
    real = world.store.run

    def run(change):
        if "record_vms" in change.__qualname__ and "a" in [x.labels["job_id"] for x in world.compute.all][:1]:
            world.compute.all.append(world.compute.all.pop(0))          # the first one fails, the next one doesn't
            raise rs.Contention
        return real(change)
    world.store.run = run
    report = world.run(HOUR)
    assert report.cancelled.keys() == {name} and not report.heartbeat and world.raised("keeping the VMs of a") and saved(world, other)


def test_a_vm_that_no_reservation_accounts_for_isnt_kept(world):
    rid = world.reserve("lost").reservation_id
    world.run(rs.LEASE)
    world.run(5 * MIN)
    assert world.state(rid) == "RELEASED"
    vm(world, "lost", world.now)
    vm(world, "nobody", world.now)
    world.add("nameless", "vm", dt.timedelta(0), {}, None, "t-4", 0)
    world.add("disk", "disk", dt.timedelta(0), {"job_id": "lost"})
    assert quiet(world.run(5 * MIN)) and not [p for p in world.store.docs if p.startswith("vms/")]


def random_vms(seeds):
    """Jobs whose VMs start, overlap, are lost by Batch, and are of other types; runs at irregular times, some without the list. The judge
    knows every VM, and counts minute by minute. What is stopped has reached its ceiling, counted from what was seen; what has reached
    it by more than what nobody can see is stopped; and nothing is stopped that wasn't paid for."""
    prices = {"t-4": ONE_VM, "t-8": 2 * ONE_VM}
    stopped = lost = hidden = 0
    for n in seeds:
        r, world = random.Random(n), World()
        name = poor(world, f"{r.uniform(.2, 1.5):.2f}")
        job, x110 = world.facts(name), Fraction("1.10")
        ceiling, usual = Fraction(job["max_cost_usd_hard"]), rate(job) / 60
        disks, usual = usual / x110 - ONE_VM / 60, float(usual)
        real, runs, minute = [], {}, 0                  # real: [created, gone, start and end of its attempt or None, dollars a minute, type]
        for _ in range(r.randrange(1, 7)):
            a, long = r.randrange(300), r.randrange(1, 200)
            type_ = r.choice(["t-4"] * 4 + ["t-8"])
            boot, stop = r.randrange(5), r.randrange(4)
            tried = (a + boot, a + boot + long) if r.random() < .6 else None
            lost += tried is None
            real.append((a, a + boot + long + stop, tried, float((prices[type_] / 60 + disks) * x110), type_))
        ids = {}
        while minute < 600 and not world.batch.cancelled:
            minute += r.choice([1, 5, 5, 5, 5, 17])
            world.now = START + minute * MIN
            world.compute.all.clear()
            for i, (a, z, _, _, type_) in enumerate(real):
                if a <= minute < z:
                    x = vm(world, "a", START + a * MIN, type_)
                    ids.setdefault(i, x.id)
                    world.compute.all[-1] = dataclasses.replace(x, id=ids[i])
            world.tries[name] = [w.Attempt(START + t[0] * MIN, START + t[1] * MIN if t[1] <= minute else None)
                                 for _, _, t, _, _ in real if t and t[0] <= minute]
            world.compute.down = r.random() < .1
            if not world.compute.down:
                runs |= {i: minute for i, (a, z, *_) in enumerate(real) if a <= minute < z}
            report = world.run()
            counted = paid = unseen = 0.0
            crossed = None
            if not report.cancelled and r.random() < .8:
                continue                                # counting takes long; every cancellation is counted, and a fifth of the other runs
            for m in range(minute):
                seen = [price for i, (a, _, _, price, _) in enumerate(real) if a <= m < runs.get(i, 0)]
                trying = sum(t is not None and t[0] <= m < t[1] for _, _, t, _, _ in real)
                counted += sum(seen) + max(0, trying - len(seen)) * usual
                paid += sum(price for a, z, _, price, _ in real if a <= m < z)
                unseen += sum(price for i, (a, z, t, price, _) in enumerate(real) if a <= m < z and m >= runs.get(i, 0)
                               and (not t or price > usual or not t[0] <= m < t[1] or seen))
                if crossed is None and counted >= ceiling:
                    crossed = m
            slack = 1e-6                                # prices are kept to 9 places
            hidden += paid - counted > slack
            assert counted <= paid + slack and paid <= counted + unseen + slack
            assert abs(counted - ceiling) < slack or bool(report.cancelled) == (counted >= ceiling), (n, minute)
            if report.cancelled:
                stopped += 1
                at = (dt.datetime.fromisoformat(world.record(name)["crossed"]) - START) / MIN
                assert crossed is None or crossed - .01 <= at <= crossed + 1.01, (n, at, crossed)
            assert bool(report.problems) == world.compute.down
    return stopped, lost, hidden


def test_random_vms_against_a_count_by_the_minute():
    stopped, lost, hidden = random_vms(range(100))
    assert stopped > 40 and lost > 80 and hidden > 40, (stopped, lost, hidden)


# ---------------------------------------------------------------- 3. jobs without a reservation

def test_an_unregistered_job_is_cancelled_and_raises_an_alert(world):
    mine = world.start("a")
    world.batch._make("handmade")
    world.batch._make("rsv-" + "0" * 32)
    report = world.run()
    assert sorted(world.batch.cancelled) == ["handmade", "rsv-" + "0" * 32] == sorted(report.cancelled) and mine not in report.cancelled
    assert len(world.raised("unregistered job")) == 2 and quiet(report)


@pytest.mark.parametrize("how", ["released", "another UID"])
def test_a_job_is_never_judged_by_a_reservation_that_isnt_its_own(world, how):
    """It is unregistered, and that is the reason on record, although the reservation's deadline has passed too."""
    if how == "released":
        rid = world.reserve("a").reservation_id
        world.run(rs.LEASE)
        world.run(5 * MIN)
        assert world.state(rid) == "RELEASED"
        name = rs.job_name(rid)
        world.batch._make(name)                         # the request arrives late, P-0.11 (f)
    else:
        name = world.start("a")
        world.batch.all[name] = ("uid-9", "RUNNING")
    report = world.run(LIFE)
    assert world.batch.cancelled == [name] and "no live reservation" in report.cancelled[name] and world.record(name) is None


def test_an_unregistered_job_that_has_ended_raises_one_alert(world):
    world.batch._make("handmade")
    world.batch.turn("handmade", "SUCCEEDED")
    assert not world.run().cancelled and len(world.raised("unregistered job")) == 1
    assert quiet(world.run()) and not world.raised("unregistered job")


def test_an_unregistered_job_that_is_stopping_doesnt_stop_the_heartbeat(world):
    """Batch may refuse a second request. The alert stays until the job has ended."""
    world.batch._make("stray")
    assert world.run().cancelled == {"stray": "it has no live reservation"}
    world.batch.turn("stray", "CANCELLATION_IN_PROGRESS")

    def refuse(name):
        raise PermissionError("it is stopping already")
    world.batch.cancel = refuse
    for _ in range(3):
        report = world.run(MIN)
        assert quiet(report) and not report.cancelled and world.raised("unregistered job")


def test_an_unregistered_job_that_cant_be_cancelled_stops_the_heartbeat(world):
    world.batch._make("handmade")
    world.batch.refuse = ("handmade",)
    for _ in range(2):
        assert not world.run().heartbeat and world.raised("unregistered job")


# ---------------------------------------------------------------- 4. too many jobs

def test_the_newest_jobs_over_the_limit_are_cancelled(world):
    names = []
    for i in range(4):
        names.append(world.start(f"j{i}"))
        world.now += MIN
    world.slots(2)                                      # it was lowered meanwhile
    report = world.run()
    assert sorted(world.batch.cancelled) == sorted(names[2:]) and all("newest" in x for x in report.cancelled.values()) and quiet(report)
    assert world.record(names[3])["crossed"] == world.now.isoformat()
    world.run(MIN)
    assert len(world.batch.cancelled) == 2              # those on their way out don't make others go


def test_a_job_without_an_age_doesnt_stop_that_rule(world):
    names = []
    for i in range(4):
        names.append(world.start(f"j{i}"))
        world.now += MIN
    del world.facts(names[0])["reserved_at"]
    world.slots(2)
    report = world.run()
    assert world.batch.cancelled == names[3:] and not report.heartbeat and world.raised(f"reading the age of {names[0]}")


def test_a_job_that_is_cancelled_anyway_doesnt_count_as_one_too_many(world):
    names = [world.start("old", max_wall_clock=LIFE.seconds + 86400 * LIFE.days), world.start("mid")]
    world.facts(names[0])["max_cost_usd_hard"] = "0.01"
    world.now += MIN
    names.append(world.start("new"))
    world.slots(2)
    world.run(HOUR)
    assert world.batch.cancelled == names[:1]


def test_a_cancellation_that_batch_accepted_counts_even_if_saving_that_fails(world):
    names = [world.start("old", max_wall_clock=7200)]
    world.now += MIN
    names += [world.start("mid"), world.start("new")]
    world.slots(2)
    real = world.store.run

    def run(change):
        if change.__name__ == "accept":
            raise rs.Contention
        return real(change)
    world.store.run = run
    report = world.run(2 * HOUR)
    assert world.batch.cancelled == names[:1] == list(report.cancelled) and not report.heartbeat and world.raised("saving that")


# ---------------------------------------------------------------- 5. leases, slots and other alerts

def test_reservations_are_settled_by_reservations_py(world):
    lost = world.reserve("lost").reservation_id
    done = world.start("done")
    world.batch.turn(done, "SUCCEEDED")
    world.tries[done] = []
    assert quiet(world.run(rs.LEASE)) and world.state(lost) == "RECOVERING" and world.facts(done)["job_gone_at"]
    assert quiet(world.run(5 * MIN)) and world.state(lost) == "RELEASED" and world.state(done[4:]) == "SUBMITTED"
    assert world.finalize(done[4:]) == "STARTED"
    world.batch.turn(f"fin-{done[4:]}", "SUCCEEDED")
    assert quiet(world.run(5 * MIN)) and world.state(done[4:]) == "ENDED" and world.facts(done)["runner_returned_at"]
    assert world.store.docs["budget/current"]["runners"] == {}


def test_a_failed_lookup_releases_nothing_and_stops_the_heartbeat(world):
    lost, name = world.reserve("lost").reservation_id, world.start("a")
    real = world.batch.get

    def get(n):
        raise rs.Unavailable
    world.batch.get = get
    for _ in range(3):
        report = world.run(rs.LEASE)
        assert not report.heartbeat and len(report.problems) == 2 and world.state(lost) == "RECOVERING" and world.state(name[4:]) == "SUBMITTED"
    world.batch.get = real
    assert quiet(world.run(MIN)) and world.beats == [world.now]


def test_a_broken_reservation_stops_the_heartbeat_and_not_the_others(world):
    bad, good = world.start("a"), world.start("b")
    world.batch.turn(good, "SUCCEEDED")
    del world.facts(bad)["job_gone_at"], world.facts(bad)["job_ended_at"]
    world.tries[bad] = []
    world.batch.turn(bad, "SUCCEEDED")
    report = world.run()
    assert not report.heartbeat and world.raised(f"following reservation {bad[4:]}") and world.facts(good)["job_gone_at"]


def test_a_snapshot_keeps_no_account(world):
    """Only VMs and disks do: a snapshot holds no token and runs nothing."""
    name, fin = world.finalizing("a")
    world.batch.turn(fin, "SUCCEEDED")
    world.add("s", "snapshot", labels={"job_id": "a"})
    world.run()
    assert world.facts(name)["runner_returned_at"]


def test_a_job_that_batch_lost_raises_an_alert(world):
    name = world.start("a")
    del world.batch.all[name]
    assert quiet(world.run()) and world.raised("job missing") and world.state(name[4:]) == "SUBMITTED"


def test_a_job_that_runs_after_its_end_raises_an_alert(world):
    name = world.start("a")
    world.batch.turn(name, "SUCCEEDED")
    world.run()
    world.batch.turn(name, "RUNNING")
    world.run()
    assert len(world.raised("running after its end")) == 1
    _, fin = world.finalizing("b")
    world.batch.turn(name, "SUCCEEDED")
    world.run()
    assert not world.raised("running after its end")    # the first job had ended, and this is the second
    world.batch.turn(fin, "SUCCEEDED")
    world.run()
    world.batch.turn(fin, "RUNNING")
    world.run()
    assert len(world.raised("running after its end: " + fin)) == 1


def test_a_cancellation_slower_than_l_watch_raises_an_alert(world):
    name = world.start("a")
    world.run(LIFE)
    world.run(standins.L * dt.timedelta(seconds=1))
    assert world.batch.all[name][1] == "CANCELLATION_IN_PROGRESS" and not world.raised("slow cancellation")
    world.run(dt.timedelta(seconds=1))
    assert name in world.raised("slow cancellation")[0]


def test_a_job_that_someone_else_stops_is_watched_too(world):
    """The watchdog didn't ask, so nothing said since when it has been stopping."""
    name = world.start("a")
    world.batch.turn(name, "CANCELLATION_IN_PROGRESS")
    world.now += MIN
    assert quiet(world.run()) and world.batch.cancelled == []
    c = world.record(name)
    assert c == {"job": name, "uid": "uid-0", "reason": "not asked for by the watchdog; first seen as CANCELLATION_IN_PROGRESS",
                 "crossed": world.now.isoformat(), "asked_at": None, "accepted_at": None}
    world.run(HALF)
    assert not world.raised("slow cancellation") and world.record(name) == c
    world.run(dt.timedelta(seconds=1))
    assert world.raised("slow cancellation") and world.record(name) == c


def test_a_job_that_is_stopping_is_never_counted_from_later_than_its_deadline(world):
    name = world.start("a")
    world.batch.turn(name, "DELETION_IN_PROGRESS")
    world.run(LIFE + HALF + dt.timedelta(seconds=1))
    assert world.record(name)["crossed"] == (START + LIFE).isoformat() and world.raised("slow cancellation")


# ---------------------------------------------------------------- two runs at once

def overlap(k, which):
    """A whole second run before the first one's k-th transaction. True if there was such a transaction."""
    world = World()
    name, fin = world.finalizing("a")
    other = world.start("b")
    world.batch.turn(fin, "SUCCEEDED")
    if which == "two steps":
        world.batch.turn(other, "CANCELLED")
    real, calls, second = world.store.run, [], []

    def run(change):
        calls.append(1)
        if len(calls) == k:
            world.store.run = real
            second.append(world.run())
            world.store.run = run
        return real(change)
    world.store.run = run
    first = world.run()
    world.store.run = real
    if second:
        assert quiet(first) and quiet(second[0]), (k, first.problems, second[0].problems)
        assert world.facts(name)["runner_returned_at"] and world.state(name[4:]) == "ENDED"
        world.audit()
    return bool(second)


@pytest.mark.parametrize("which", ["one step", "two steps"])
def test_two_runs_at_once_dont_disturb_each_other(which):
    k = 1
    while overlap(k, which):
        k += 1
    assert k > 10


# ---------------------------------------------------------------- a cancellation and the closing of the reservation (A-102 d)

def closing(store=None):
    """Both jobs had ended, and then Batch shows the finalization as running again, past its deadline."""
    world = World() if store is None else World(store=store)
    name, fin = world.finalizing("a")
    world.batch.turn(fin, "SUCCEEDED")
    world.run()
    assert world.state(name[4:]) == "ENDED"
    world.batch.turn(fin, "RUNNING")
    world.now = START + LIFE
    return world, name[4:], fin


def close(world, rid, record="manifest.json"):
    return rs.reconcile(world.store, rid, "1.00", record)


def between(world, name, act):
    """`act` is committed while the transaction `name` runs for the first time, after its reads."""
    real = world.store.run
    done: list = []

    def run(change):
        def slow(tx):
            answer = change(tx)
            if not done and change.__name__ == name:
                done.append(1)
                act()
            return answer
        return real(slow)
    world.store.run = run
    return done


def test_a_reservation_isnt_closed_beside_a_cancellation():
    world, rid, fin = closing()
    world.run()
    assert world.batch.cancelled == [fin] and world.record(fin)
    with pytest.raises(rs.Broken, match="NO_MANIFEST"):
        close(world, rid)
    assert world.state(rid) == "ENDED"
    assert close(world, rid, "NO_MANIFEST.json") is False


def test_a_closed_reservation_gets_no_cancellation():
    world, rid, fin = closing()
    close(world, rid)
    report = world.run()
    assert world.batch.cancelled == [fin] == list(report.cancelled) and world.record(fin) is None and quiet(report)     # it is stopped all the same
    assert world.raised(f"cancelled after its end: {fin}")


def test_a_job_that_is_stopped_after_its_reservation_was_closed_raises_an_alert():
    world, rid, fin = closing()
    close(world, rid)
    world.batch.turn(fin, "CANCELLATION_IN_PROGRESS")
    assert quiet(world.run()) and world.record(fin) is None and world.raised(f"cancelled after its end: {fin}")


def both(world, rid, fin):
    """What must never be: closed with a manifest, beside a cancellation that it doesn't name."""
    return world.doc(rid).get("record") == "manifest.json" and world.record(fin) is not None


def test_a_cancellation_during_the_closing():
    world, rid, fin = closing()
    done = between(world, "change", world.run)
    with pytest.raises(rs.Broken, match="NO_MANIFEST"):
        close(world, rid)
    assert done and world.record(fin) and world.state(rid) == "ENDED"


def test_a_closing_during_the_cancellation():
    world, rid, fin = closing()
    done = between(world, "ask", lambda: close(world, rid))
    world.run()
    assert done and world.state(rid) == "RECONCILED" and world.record(fin) is None and world.batch.cancelled == [fin]


def test_the_two_races_are_real():
    """In a store that doesn't notice them, both end in what must never be."""
    world, rid, fin = closing(standins.Careless)
    between(world, "change", world.run)
    close(world, rid)
    assert both(world, rid, fin)
    world, rid, fin = closing(standins.Careless)
    between(world, "ask", lambda: close(world, rid))
    world.run()
    assert both(world, rid, fin)


@pytest.mark.parametrize("which", ["the job", "the finalization"])
def test_a_cancellation_that_was_over_between_two_runs_is_recorded(world, which):
    if which == "the job":
        name = world.start("a")
    else:
        _, name = world.finalizing("a")
    world.batch.turn(name, "CANCELLED")
    assert quiet(world.run(MIN))
    assert world.record(name) == {"job": name, "uid": world.batch.all[name][0], "reason": "not asked for by the watchdog; first seen as CANCELLED",
                                  "crossed": world.now.isoformat(), "asked_at": None, "accepted_at": None}


# ---------------------------------------------------------------- the finalization, fin-<id> (A-101)

def test_a_finalization_is_no_unregistered_job(world):
    name, fin = world.finalizing("a")
    assert quiet(world.run()) and world.alerts == [] and world.batch.cancelled == []


def test_a_finalization_ends_at_the_same_deadline(world):
    name, fin = world.finalizing("a")
    world.now = START + LIFE - dt.timedelta(seconds=1)
    world.facts(name)["max_cost_usd_hard"] = "900.00"
    assert quiet(world.run()) and world.batch.cancelled == []
    report = world.run(dt.timedelta(seconds=1))
    assert world.batch.cancelled == [fin] and "past its deadline" in report.cancelled[fin] and world.record(fin)["uid"] == "uid-1"


def test_both_jobs_share_one_ceiling(world):
    name, fin = world.finalizing("a")
    j = world.facts(name)
    world.tries[name] = [w.Attempt(START - 2 * HOUR, START)]
    j["max_cost_usd_hard"] = f"{float(3 * rate(j)):.9f}"        # 2 hours of the first, and 1 of the second
    at = START + dt.timedelta(seconds=float((Fraction(j["max_cost_usd_hard"]) / rate(j) - 2) * 3600))
    world.now = at - dt.timedelta(seconds=1)
    assert quiet(world.run()) and world.batch.cancelled == []
    assert world.run(dt.timedelta(seconds=2)).cancelled.keys() == {fin}
    assert abs(dt.datetime.fromisoformat(world.record(fin)["crossed"]) - at) < dt.timedelta(milliseconds=1)


def test_a_finalization_whose_first_job_cant_be_read_isnt_judged_by_half(world):
    name, fin = world.finalizing("a")
    world.broken.add(name)
    report = world.run()
    assert not report.heartbeat and world.raised(f"checking {fin}") and world.batch.cancelled == []


# ---------------------------------------------------------------- the ceiling for a test, P-0.10 and A-102 (b)

def ci(world):
    """The same world, as the project strathe-ci."""
    runners = tuple(x.replace("strathe-studies", "strathe-ci") for x in world.settings.runners)
    world.settings = dataclasses.replace(world.settings, project="strathe-ci", runners=runners)
    return world


def test_the_test_ceiling_cancels_one_job_earlier(world):
    a, b = ci(world).start("a"), world.start("b")
    options, hours = w.Options(test_job_id="a", test_ceiling_usd="0.30"), Fraction("0.30") / rate(world.facts(a))
    world.now = START + dt.timedelta(seconds=float(hours * 3600) - 1)
    assert quiet(world.run(options=options)) and world.batch.cancelled == []
    report = world.run(dt.timedelta(seconds=2), options=options)
    assert world.batch.cancelled == [a] and "$0.30, lowered for a test" in report.cancelled[a] and quiet(report)
    assert world.facts(a)["max_cost_usd_hard"] == JOB["max_cost_usd_hard"]


@pytest.mark.parametrize("own,ceiling", [("0.50", "0.50"), ("0.50", "0.51"), ("0.50", "900.00"), ("9.00", "10.00")])
def test_the_test_ceiling_never_raises_a_jobs_own(world, own, ceiling):
    a = ci(world).start("a")
    world.facts(a)["max_cost_usd_hard"] = own
    world.tries[a] = [w.Attempt(START - dt.timedelta(seconds=float(Fraction(own) / rate(world.facts(a)) * 3600)), None)]
    world.now += dt.timedelta(seconds=1)
    report = world.run(options=w.Options(test_job_id="a", test_ceiling_usd=ceiling))
    assert report.cancelled == {a: f"its accrued cost reached max_cost_usd_hard, ${own}"} and quiet(report)


@pytest.mark.parametrize("project,job_id,ceiling", [
    ("strathe-studies", "a", "0.01"), ("strathe-ci", "a", None), ("strathe-ci", None, "0.01"), ("strathe-ci", "a", "-1"), ("strathe-ci", "a", 0.01)])
def test_a_test_ceiling_that_isnt_allowed_is_reported_and_ignored(world, project, job_id, ceiling):
    if project == "strathe-ci":
        ci(world)
    a, b = world.start("a"), world.start("b")
    world.facts(b)["max_cost_usd_hard"] = "0.02"
    report = world.run(HOUR, options=w.Options(test_job_id=job_id, test_ceiling_usd=ceiling))
    assert world.batch.cancelled == [b]                 # the rules go on, by the jobs' own ceilings
    assert len(report.problems) == 1 and world.raised("reading the test ceiling") and not report.heartbeat and world.beats == []


# ---------------------------------------------------------------- the sweep

def test_only_a_forgotten_unattached_job_disk_is_deleted(world):
    world.start("a")
    ids = {"orphan": world.add("orphan"), "attached": world.add("attached", users=("vm-1",)), "unknown": world.add("unknown", users=None),
           "unlabelled": world.add("unlabelled", labels={}), "other": world.add("other label", labels={"goog-batch": "x"}),
           "empty": world.add("empty label", labels={"job_id": ""}), "snap": world.add("snap", "snapshot"),
           "vm": world.add("vm", "vm", type=JOB["machine"]["type"]), "ip": world.add("ip", "address")}
    world.add("live", labels={"job_id": "a"})
    world.add("young", age=HOUR)
    report = world.run()
    assert world.compute.gone == ["orphan"] and report.deleted == [ids["orphan"]] and quiet(report)
    alerts = {k.split()[-1]: t for k, t in world.alerts}
    assert set(alerts) == set(ids.values()) and len(world.alerts) == 9 and all(f"ID {x}," in alerts[x] for x in alerts)
    assert "will be deleted" in alerts[ids["orphan"]] and all("Please decide" in t for k, t in alerts.items() if k != ids["orphan"])
    assert report.unaccounted[f"vm {ids['vm']}"] == ONE_VM
    assert report.unaccounted[f"snapshot {ids['snap']}"] is None and report.unaccounted[f"address {ids['ip']}"] is None
    assert report.unaccounted[f"disk {ids['attached']}"] == 500 * PRICES.price["disk_pd-ssd"] / 730
    assert f"${500 * PRICES.price['disk_pd-ssd']:.2f} a month" in alerts[ids["attached"]]


def test_two_resources_with_one_name_are_two(world):
    """A name is unique only in its zone."""
    ids = [world.add("d", users=("vm-1",)), world.add("d", users=("vm-2",))]
    report = world.run()
    assert [k for k, _ in world.alerts] == [f"unaccounted: disk {x}" for x in ids] and len(report.unaccounted) == 2
    assert world.store.docs["sweep/open"] == {"resources": ids}


def test_a_resource_is_accounted_for_until_l_watch_after_the_end(world):
    """W pays for no longer than that, whether or not the slot is free."""
    name = world.start("a")
    world.batch.turn(name, "SUCCEEDED")
    x = world.add("d", labels={"job_id": "a"})
    assert not world.run().deleted                      # it has just ended
    assert not world.run(HALF).deleted
    assert world.run(dt.timedelta(seconds=1)).deleted == [x]


def test_a_resource_of_a_job_that_should_have_ended_is_swept(world):
    name = world.start("a")
    world.batch.refuse = (name,)                        # Batch doesn't cancel it
    x = world.add("d", labels={"job_id": "a"})
    assert not world.run(LIFE + HALF).unaccounted
    assert world.run(dt.timedelta(seconds=1)).deleted == [x] and world.state(name[4:]) == "SUBMITTED"


def test_the_finalizations_disk_is_accounted_for(world):
    name, fin = world.finalizing("a")
    x = world.add("d", labels={"job_id": "a"})
    assert not world.run(HALF + MIN).unaccounted        # the first job ended longer ago than L_watch
    world.batch.turn(fin, "SUCCEEDED")
    assert quiet(world.run()) and world.state(name[4:]) == "ENDED"
    assert not world.run(HALF).unaccounted
    assert world.run(dt.timedelta(seconds=1)).deleted == [x]


def test_a_forgotten_resource_is_recorded_and_charged_until_it_is_gone(world):
    x = world.add("old", users=("vm-1",), age=10 * HOUR)
    world.run()
    i, rate = world.store.docs[f"incidents/{x}"], 500 * PRICES.price["disk_pd-ssd"] / 730
    assert i["what"] == "disk old" and i["created"] == (START - 10 * HOUR).isoformat() and 0 <= Fraction(i["usd_per_hour"]) - rate < Fraction(1, 10**9)
    world.compute.all.clear()
    assert quiet(world.run(HOUR)) and world.store.docs[f"incidents/{x}"]["gone_at"] == world.now.isoformat()
    world.now += 5 * HOUR
    assert world.reserve("a").reservation_id
    paid = 11 * rate
    assert 0 <= world.budget()[0] - standins.W - paid < Fraction("0.01") and world.store.docs["sweep/open"] == {"resources": []}


def test_the_label_arrives_in_the_comparison_with_the_bill(world):
    """A disk that a job left behind, one without a label and one with an empty label. What was charged for them is taken off the bill once, so
    nothing is left over (A-104)."""
    ids = [world.add(name, users=("vm-1",), age=10 * HOUR, labels=labels) for name, labels in (("a", {"job_id": "left"}), ("b", {}), ("c", {"job_id": ""}))]
    world.run()
    assert [world.store.docs[f"incidents/{x}"]["job_id"] for x in ids] == ["left", "", ""]
    assert world.reserve("a").reservation_id                            # this charges them
    charged = [cost.round_up(Fraction(world.store.docs[f"incidents/{x}"]["cost_usd"])) for x in ids]
    assert min(charged) > 0
    assert rs.compare(world.store, rs.Bill(str(sum(charged)), {"left": str(charged[0])}, world.now), world.settings) == ("0.00", False)


def test_a_resource_without_a_price_stops_new_jobs(world):
    for changes in ({"size": 0}, {"size": -1}, {"type": "pd-new"}, {"kind": "snapshot"}):
        world = World()
        x = world.add("s", users=("vm-1",), **changes)
        report = world.run()
        assert report.unaccounted == {f"{changes.get('kind', 'disk')} {x}": None} and "without a price" in world.alerts[0][1] and quiet(report)
        assert "has no price" in world.reserve("a").reasons[0]


def test_a_vms_price_doesnt_need_a_size(world):
    x = world.add("v", "vm", type=JOB["machine"]["type"], size=0)
    assert world.run().unaccounted == {f"vm {x}": ONE_VM}


def test_without_the_list_of_incidents_every_resource_still_raises_its_alert(world):
    ids = [world.add("one"), world.add("two")]
    del world.store.docs["sweep/open"]
    report = world.run()
    assert len(world.raised("unaccounted")) == 2 and not report.heartbeat and list(report.unaccounted) == [f"disk {x}" for x in ids]
    assert not report.deleted                           # nothing is deleted without a record


def test_a_failed_list_closes_no_incident(world):
    x = world.add("old", users=("vm-1",))
    world.run()
    world.compute.down = True
    assert not world.run(HOUR).heartbeat and world.store.docs[f"incidents/{x}"]["gone_at"] is None


def test_an_incident_that_cant_be_closed_stops_the_heartbeat_and_not_the_sweep(world):
    x = world.add("old", users=("vm-1",))
    world.run()
    del world.store.docs[f"incidents/{x}"]
    world.compute.all.clear()
    y = world.add("orphan")
    report = world.run()
    assert report.deleted == [y] and not report.heartbeat and world.raised(f"closing the incident of {x}")


def test_a_resource_from_the_future_is_an_error(world):
    ahead = w.Options().clock_ahead
    world.add("now", age=-ahead)
    assert quiet(world.run())                           # two clocks may differ a little
    world.add("later", age=-ahead - dt.timedelta(seconds=1))
    x = world.add("orphan")
    report = world.run()
    assert report.deleted == [x] and not report.heartbeat and len(world.raised("judging disk later")) == 1 == len(report.problems)


def test_the_alert_comes_first_and_a_failed_deletion_raises_another(world):
    ids = [world.add("one"), world.add("two")]
    world.compute.allowed = False
    report = world.run()
    assert [k for k, _ in world.alerts if k.startswith("not")] == [f"not deleted: disk {x}" for x in ids]
    assert len(world.raised("unaccounted")) == 2 and len(world.raised("not deleted")) == 2 and not report.deleted
    assert world.alerts[0][0].startswith("unaccounted") and quiet(report)

    def killed(r):
        raise KeyboardInterrupt
    world.compute.delete = killed
    with pytest.raises(KeyboardInterrupt):
        world.run()
    assert world.raised("unaccounted")


@pytest.mark.parametrize("how", ["resources", "budget", "reservation"])
def test_a_failed_lookup_deletes_nothing(world, how):
    name = world.start("a")
    world.add("orphan")
    world.add("live", labels={"job_id": "a"})
    if how == "resources":
        world.compute.down = True
    else:
        del world.store.docs["budget/current" if how == "budget" else f"reservations/{name[4:]}"]
    report = world.run()
    assert world.compute.gone == [] and not report.heartbeat and world.raised("the sweep")


def test_the_reservations_are_read_after_the_resources(world):
    """Otherwise a job that is reserved in between looks forgotten."""
    real, lists = world.compute.list, []

    def list_then_reserve():
        found = real()
        lists.append(1)
        if len(lists) < 3:                              # the first list is for the VMs of the jobs, and the second for the sweep
            world.start(f"new{len(lists)}")
        return found
    for i in (1, 2):
        world.add("d", labels={"job_id": f"new{i}"})
    world.compute.list = list_then_reserve
    assert not world.run().deleted and len(lists) == 2


def test_a_resource_that_cant_be_judged_doesnt_hide_the_others(world):
    x = world.add("orphan")
    unknown: Any = None
    world.compute.all.insert(0, w.Resource("disk", "7", "bad", unknown, {"job_id": "gone"}, ()))
    report = world.run()
    assert report.deleted == [x] and not report.heartbeat and world.raised("judging disk bad")


# ---------------------------------------------------------------- the run as a whole

def test_a_complete_run_writes_one_heartbeat(world):
    world.start("a")
    assert quiet(world.run(MIN)) and world.beats == [START + MIN]


def test_when_batch_is_down_nothing_changes_and_there_is_no_heartbeat(world):
    world.start("a")
    world.reserve("b")
    world.batch.down = True

    def jobs():
        raise rs.Unavailable
    world.batch.jobs = jobs
    before = copy.deepcopy(world.store.docs)
    report = world.run(LIFE)
    assert not report.heartbeat and world.beats == [] and world.batch.cancelled == []
    changed = {k for k in world.store.docs if world.store.docs[k] != before.get(k)}
    assert all(world.store.docs[k]["state"] == "RECOVERING" for k in changed) and world.budget() == (2 * standins.W, 2)


def test_an_alert_that_cant_be_sent_stops_the_heartbeat_but_not_the_rules(world):
    name = world.start("a")
    x = world.add("orphan")
    world.batch._make("handmade")

    def broken(key, text):
        raise ConnectionError("no answer")
    report = world.run(LIFE, alert=broken)
    assert sorted(world.batch.cancelled) == sorted([name, "handmade"]) and report.deleted == [x] and not report.heartbeat


def test_a_heartbeat_that_fails_is_reported(world):
    def broken(now):
        raise ConnectionError("no answer")
    report = world.run(heartbeat=broken)
    assert not report.heartbeat and world.raised("the heartbeat")


def test_a_clock_without_a_time_zone_cancels_nothing(world):
    world.start("a")
    report = world.run(clock=lambda: dt.datetime(2099, 1, 1))
    assert world.batch.cancelled == [] and not report.heartbeat


@pytest.mark.parametrize("field", ["deadline", "reserved_at", "l_watch_s"])
def test_a_damaged_reservation_doesnt_hide_the_other_jobs(world, field):
    bad, good = world.start("a"), world.start("b")
    world.facts(good)["max_cost_usd_hard"] = "0.01"
    world.store.docs[f"cancellations/{world.batch.all[bad][0]}"] = {"crossed": START.isoformat()}
    del world.store.docs[f"reservations/{bad[4:]}"][field]
    report = world.run(HOUR)
    assert world.batch.cancelled == [good] and not report.heartbeat


# ---------------------------------------------------------------- L_watch

def test_l_watch_is_measured_to_the_last_vm_or_disk():
    t = START
    one = (t, [t + 200 * dt.timedelta(seconds=1), t + dt.timedelta(seconds=400, microseconds=1), t + MIN])
    assert w.measured_l_watch([one] * 19 + [(t, [t + 21 * MIN])]) == 1890                    # 1.5 x 1,260 s
    assert w.measured_l_watch([one] * 20) == 602                                             # 1.5 x 401 s, both rounded up
    assert w.measured_l_watch([one] * 19) == 1800                                            # fewer than 20 aren't a measurement
    for bad in ((t, []), (t, [t + MIN, None]), (t, [t])):
        with pytest.raises(ValueError):
            w.measured_l_watch([one] * 20 + [bad])


def test_random_runs_never_break_the_rules():
    """Jobs, finalizations, disks, clocks and failures at random. After each run: what had to be cancelled is, unless something failed and
    was reported; and the reservations' own rules hold."""
    beats = cancelled = finalized = returned = swept = 0
    for n in range(60):
        r, world = random.Random(n), World(slots=5)
        for step in range(16):
            if r.random() < .5:
                a = world.reserve(f"job-{step}", max_wall_clock=r.choice([7200, 36000]))
                if a.reservation_id:
                    world.doc(a.reservation_id)["max_cost_usd_hard"] = r.choice(["0.40", "900.00"])
                    if r.random() < .8 and world.submit(a.reservation_id) == "SUBMITTED":
                        world.tries[rs.job_name(a.reservation_id)] = [w.Attempt(world.now, None)]
                        if r.random() < .5:
                            world.add("scratch", age=dt.timedelta(0), labels={"job_id": f"job-{step}"})
            for name, (_, state) in list(world.batch.all.items()):
                if state not in rs.FINAL and (state == "CANCELLATION_IN_PROGRESS" or r.random() < .2):
                    world.batch.turn(name, "CANCELLED")
                    world.tries[name] = [w.Attempt(x.started, x.ended or world.now) for x in world.tries.get(name, [])]
                    if r.random() < .8:                 # otherwise Batch forgets its disk
                        job_id = world.facts(name)["job_id"]
                        world.compute.all = [x for x in world.compute.all if x.labels["job_id"] != job_id]
            for path in [p for p, d in world.store.docs.items() if p.startswith("reservations/") and d["job_gone_at"] and not d["fin_requests"]]:
                if r.random() < .6 and world.finalize(path[13:]) == "STARTED":
                    world.tries[f"fin-{path[13:]}"] = [w.Attempt(world.now, None)]
                    finalized += 1
            world.batch.down, world.compute.down = r.random() < .1, r.random() < .1
            world.broken = {x for x in world.batch.all if r.random() < .05}
            report = world.run(r.randrange(1, 90) * MIN)
            beats, cancelled, swept = beats + report.heartbeat, cancelled + len(report.cancelled), swept + len(report.deleted)
            world.audit()
            assert report.heartbeat == (not report.problems) and bool(report.problems) == any(k.startswith("watchdog:") for k, _ in world.alerts)
            left = {x.labels["job_id"] for x in world.compute.all}
            for d in (d for p, d in world.store.docs.items() if p.startswith("reservations/")):
                assert not (d["runner_returned_at"] and d["job_id"] in left)
            if report.heartbeat:
                for name, (_, state) in world.batch.all.items():
                    d = world.facts(name)
                    late = world.now >= dt.datetime.fromisoformat(d["deadline"])
                    tries = world.tries.get(name, []) + (world.tries.get(f"rsv-{name[4:]}", []) if name.startswith("fin-") else [])
                    dear = w.accrued(d, tries, PRICES, world.now) >= Fraction(d["max_cost_usd_hard"])
                    assert state != "RUNNING" or not (late or dear)
                    assert state == "RUNNING" or state in rs.FINAL or world.record(name)["accepted_at"]
        returned += sum(bool(d.get("runner_returned_at")) for d in world.store.docs.values())
    assert beats > 100 and cancelled > 50 and finalized > 50 and returned > 50 and swept > 5, (beats, cancelled, finalized, returned, swept)
    json.dumps(world.store.docs)                        # what is saved is plain data
