"""T0-12A: what the watchdog decides (plan section 2c), offline. Firestore and Batch are T0-11C's stand-ins; the rest is made up here. So
this shows that the rules are right, not that Google's services behave as assumed: no P-check is claimed. mutations.py breaks each
rule on purpose and checks that the test named there notices."""
import copy
import datetime as dt
import importlib.util
import json
import random
import sys
from fractions import Fraction
from pathlib import Path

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
LIFE = dt.timedelta(seconds=JOB["max_wall_clock"])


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
        self.all, self.gone, self.allowed, self.down = [], [], True, False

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
    def __init__(self, **options):
        super().__init__(**{"allowance": "900.00", **options})
        self.batch, self.compute, self.alerts, self.beats = Batch(), Compute(), [], []
        self.jobs, self.tries, self.broken = {}, {}, set()

    def start(self, job_id, **changes):
        """A reserved and submitted job whose one attempt starts now. Returns its Batch name."""
        self.jobs[job_id] = {**copy.deepcopy(JOB), "labels": {"job_id": job_id}, **changes}
        rid = self.reserve(job_id, **changes).reservation_id
        assert self.submit(rid) == "SUBMITTED"
        name = rs.job_name(rid)
        self.tries[name] = [w.Attempt(self.now, None)]
        return name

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
                        "definition": self.jobs.__getitem__, "compute": self.compute, "prices": PRICES, "alert": self.alert,
                        "heartbeat": self.beats.append, "clock": self.clock, **changes})

    def raised(self, part):
        return [text for key, text in self.alerts if part in key]

    def record(self, name):
        return self.store.docs.get(f"cancellations/{self.batch.all[name][0]}")

    def add(self, name="d", kind="disk", age=2 * HOUR, labels=None, users=(), type="pd-ssd", size=500 * cost.GIB):
        self.compute.all.append(w.Resource(kind, name, self.now - age, {"job_id": "gone"} if labels is None else labels, users, type, size))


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
    name = world.start("a", max_cost_usd_hard="40.00")
    j = world.jobs["a"]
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


@pytest.mark.parametrize("how", ["attempts", "definition", "another job's", "price", "attempt"])
def test_a_cost_that_cant_be_worked_out_cancels_nothing_and_stops_the_heartbeat(world, how):
    name, other = world.start("a"), world.start("b")
    if how == "attempts":
        world.broken.add(name)
    elif how == "definition":
        del world.jobs["a"]
    elif how == "another job's":
        world.jobs["a"] = world.jobs["b"]
    elif how == "price":
        world.jobs["a"]["machine"]["type"] = "z9-huge-1"
    else:
        world.tries[name] = [w.Attempt(START, START - MIN)]
    world.jobs["b"]["max_cost_usd_hard"] = "0.01"
    report = world.run(HOUR)
    assert world.batch.cancelled == [other]             # the other job is still judged
    assert len(report.problems) == 1 and world.raised(f"checking {name}") and not report.heartbeat and world.beats == []
    assert world.run(LIFE).cancelled.keys() == {name}   # the deadline doesn't need the cost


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
    world.settings = rs.Settings("strathe-studies", "900.00", "20.00", "100.00", 2, MIN, 2 * MIN)      # it was lowered meanwhile
    report = world.run()
    assert sorted(world.batch.cancelled) == sorted(names[2:]) and all("newest" in x for x in report.cancelled.values()) and quiet(report)
    assert world.record(names[3])["crossed"] == world.now.isoformat()
    world.run(MIN)
    assert len(world.batch.cancelled) == 2              # those on their way out don't make others go


def test_a_job_that_is_cancelled_anyway_doesnt_count_as_one_too_many(world):
    names = [world.start("old", max_wall_clock=LIFE.seconds + 86400 * LIFE.days), world.start("mid")]
    world.jobs["old"]["max_cost_usd_hard"] = "0.01"
    world.now += MIN
    names.append(world.start("new"))
    world.settings = rs.Settings("strathe-studies", "900.00", "20.00", "100.00", 2, MIN, 2 * MIN)
    world.run(HOUR)
    assert world.batch.cancelled == names[:1]


def test_a_cancellation_that_batch_accepted_counts_even_if_saving_that_fails(world):
    names = [world.start("old", max_wall_clock=7200)]
    world.now += MIN
    names += [world.start("mid"), world.start("new")]
    world.settings = rs.Settings("strathe-studies", "900.00", "20.00", "100.00", 2, MIN, 2 * MIN)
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
    assert quiet(world.run(rs.LEASE)) and world.state(lost) == "RECOVERING" and world.state(done[4:]) == "ENDED"
    assert quiet(world.run(5 * MIN)) and world.state(lost) == "RELEASED"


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
    assert world.raised("running after its end")


def test_a_cancellation_slower_than_l_watch_raises_an_alert(world):
    name = world.start("a")
    world.run(LIFE)
    world.run(standins.L * dt.timedelta(seconds=1))
    assert world.batch.all[name][1] == "CANCELLATION_IN_PROGRESS" and not world.raised("slow cancellation")
    world.run(dt.timedelta(seconds=1))
    assert name in world.raised("slow cancellation")[0]


# ---------------------------------------------------------------- the sweep

def test_only_a_forgotten_unattached_job_disk_is_deleted(world):
    world.start("a")
    world.add("orphan")
    world.add("attached", users=("vm-1",))
    world.add("unknown", users=None)
    world.add("unlabelled", labels={})
    world.add("other label", labels={"goog-batch": "x"})
    world.add("empty label", labels={"job_id": ""})
    world.add("live", labels={"job_id": "a"})
    world.add("young", age=HOUR)
    world.add("snap", "snapshot")
    world.add("vm", "vm", type=JOB["machine"]["type"])
    world.add("ip", "address")
    report = world.run()
    assert world.compute.gone == report.deleted == ["orphan"] and quiet(report)
    alerts = {k.split()[-1]: t for k, t in world.alerts}
    assert set(alerts) == {"orphan", "attached", "unknown", "unlabelled", "label", "snap", "vm", "ip"}      # two names end in "label"
    assert len(world.alerts) == 9 and "will be deleted" in alerts["orphan"] and all("Please decide" in t for k, t in alerts.items() if k != "orphan")
    assert report.unaccounted["vm vm"] == ONE_VM and report.unaccounted["snapshot snap"] is None and report.unaccounted["address ip"] is None
    assert report.unaccounted["disk attached"] == 500 * PRICES.price["disk_pd-ssd"] / 730
    assert f"${500 * PRICES.price['disk_pd-ssd']:.2f} a month" in alerts["attached"]


def test_a_resource_is_accounted_for_only_while_its_reservation_has_a_slot(world):
    name = world.start("a")
    world.batch.turn(name, "SUCCEEDED")
    world.add("d", labels={"job_id": "a"})
    assert not world.run().deleted                      # the job has just ended: Batch has until the next run
    assert world.run(5 * MIN).deleted == ["d"]


def test_the_alert_comes_first_and_a_failed_deletion_raises_another(world):
    world.add("one")
    world.add("two")
    world.compute.allowed = False
    report = world.run()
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
    real = world.compute.list

    def list_then_reserve():
        found = real()
        world.start("new")
        return found
    world.add("d", labels={"job_id": "new"})
    world.compute.list = list_then_reserve
    assert not world.run().deleted


def test_a_resource_that_cant_be_judged_doesnt_hide_the_others(world):
    world.add("orphan")
    world.compute.all.insert(0, w.Resource("disk", "bad", None, {"job_id": "gone"}, ()))
    report = world.run()
    assert report.deleted == ["orphan"] and not report.heartbeat and world.raised("judging disk bad")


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
    world.add("orphan")
    world.batch._make("handmade")

    def broken(key, text):
        raise ConnectionError("no answer")
    report = world.run(LIFE, alert=broken)
    assert sorted(world.batch.cancelled) == sorted([name, "handmade"]) and report.deleted == ["orphan"] and not report.heartbeat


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
    world.jobs["b"]["max_cost_usd_hard"] = "0.01"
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
    """Jobs, clocks and failures at random. After each run: what had to be cancelled is, unless something failed and was reported."""
    beats = cancelled = 0
    for n in range(60):
        r, world = random.Random(n), World(slots=5)
        for step in range(12):
            if r.random() < .6:
                a = world.reserve(f"job-{step}", max_wall_clock=r.choice([7200, 36000]))
                if a.reservation_id:
                    world.jobs[f"job-{step}"] = {**copy.deepcopy(JOB), "labels": {"job_id": f"job-{step}"},
                                                 "max_cost_usd_hard": r.choice(["0.40", "900.00"])}
                    if r.random() < .8 and world.submit(a.reservation_id) == "SUBMITTED":
                        world.tries[rs.job_name(a.reservation_id)] = [w.Attempt(world.now, None)]
            for name, (_, state) in list(world.batch.all.items()):
                if state == "CANCELLATION_IN_PROGRESS" or r.random() < .1:
                    world.batch.turn(name, "CANCELLED")
            world.batch.down = r.random() < .15
            world.broken = {x for x in world.batch.all if r.random() < .1}
            report = world.run(r.randrange(1, 90) * MIN)
            beats += report.heartbeat
            cancelled += len(report.cancelled)
            world.audit()
            assert report.heartbeat == (not report.problems) and bool(report.problems) == any(k.startswith("watchdog:") for k, _ in world.alerts)
            if report.heartbeat:
                for name, (_, state) in world.batch.all.items():
                    d = world.store.docs[f"reservations/{name[4:]}"]
                    late = world.now >= dt.datetime.fromisoformat(d["deadline"])
                    dear = w.accrued(world.jobs[d["job_id"]], world.tries.get(name, []), PRICES, world.now) >= Fraction(
                        world.jobs[d["job_id"]]["max_cost_usd_hard"])
                    assert state != "RUNNING" or not (late or dear)
                    assert state == "RUNNING" or state in rs.FINAL or world.record(name)["accepted_at"]
    assert beats > 100 and cancelled > 50
    json.dumps(world.store.docs)                        # what is saved is plain data
