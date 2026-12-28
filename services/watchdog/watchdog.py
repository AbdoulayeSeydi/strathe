"""One run of the watchdog (plan section 2c, "The watchdog (A-048)" and the sweep, A-068; P-0.10, P-0.13; T0-12A).

run() applies every rule once, on what the adapters show it; Cloud Scheduler starts it every 5 minutes. The adapters come with T0-12:

    store, batch       as in services/coordinator/reservations.py
    attempts(job)      [Attempt], from Batch's task records
    compute.list()     [Resource]: every disk, snapshot, VM and reserved IP address of the project; raises if any part is missing
    compute.delete(r)  deletes that disk
    alert(key, text)   the same key means the same trouble as in an earlier run
    heartbeat(time)    written only after a complete run
    clock()            the time, with its time zone

A rule that can't be applied to something, because a lookup or a cancellation fails, makes the run incomplete and raises an alert, but
the other rules go on. Then there is no heartbeat, and the coordinator accepts no new jobs once it is stale. A failed lookup never
cancels, deletes or releases anything.

Recovery, slots, runner accounts and unregistered jobs are reservations.py's, and prices are cost.py's. What a job may cost comes from the
facts in its reservation (A-101), so no definition is read. Its finalization, fin-<id>, counts as the same job: one deadline, one ceiling."""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from fractions import Fraction

from services.coordinator import cost
from services.coordinator import reservations as rs

GRACE_AGE = dt.timedelta(hours=1)                       # of a resource that nothing accounts for (A-068)
# Batch is already stopping these: https://docs.cloud.google.com/batch/docs/reference/rest/v1/projects.locations.jobs (State)
STOPPING = frozenset({"CANCELLATION_IN_PROGRESS", "DELETION_IN_PROGRESS"})
NOT_DONE = ("lookup failed", "busy", "broken")          # how an answer of reservations.py begins that settles nothing
CI = "strathe-ci"


@dataclass(frozen=True)
class Options:
    """The watchdog's own settings. Like the coordinator's, they change only in a reviewed PR."""
    # Google's clock and this one are both kept to well under a second, so a resource made "in 5 minutes" is a mistake, not a clock. 5 minutes
    # is our choice: one interval between two runs.
    clock_ahead: dt.timedelta = dt.timedelta(minutes=5)
    # For P-0.10, in strathe-ci only: one test job is cancelled at this ceiling, if it is below the job's own (A-102 b)
    test_job_id: str | None = None
    test_ceiling_usd: str | None = None


@dataclass(frozen=True)
class Attempt:
    """One attempt at one task: when its VM time started, and ended or None."""
    started: dt.datetime
    ended: dt.datetime | None


@dataclass(frozen=True)
class Resource:
    kind: str                                           # disk, snapshot, vm or address
    id: str                                             # Google's own: a name is unique only in its zone, and can be used again
    name: str
    created: dt.datetime
    labels: dict
    users: tuple | None = None                          # what a disk is attached to; () only if Google says nothing, None if unknown
    type: str = ""                                      # of a disk or a machine, for its price
    size_bytes: int = 0                                 # 0: not known, so it has no price


@dataclass
class Report:
    cancelled: dict = field(default_factory=dict)       # job name -> reason
    deleted: list = field(default_factory=list)
    unaccounted: dict = field(default_factory=dict)     # "kind ID" -> dollars per hour, or None without a price
    problems: list = field(default_factory=list)        # rules that couldn't be applied
    heartbeat: bool = False


# ---------------------------------------------------------------- the accrued cost

def _rate(job: dict, prices) -> Fraction:
    """Dollars for a second of one VM with its disks, on demand, with the overhead. `job` is a reservation, with the job's facts."""
    hour = cost.machine_per_hour(job["machine"]["type"], prices) + cost.disks_per_hour(job["disks"], prices)
    return hour * (1 + cost.money(job["vm_overhead"], "vm_overhead")) / cost.HOUR


def _seconds(d: dt.timedelta) -> Fraction:
    return Fraction(d // dt.timedelta(microseconds=1), 10**6)


def _spans(attempts, now: dt.datetime) -> list[tuple]:
    """(start, end) of each attempt, as far as `now`. One that starts later, by another clock, has cost nothing yet."""
    out = []
    for a in attempts:
        if a.ended is not None and a.ended < a.started:
            raise ValueError("an attempt ends before it starts")
        end = now if a.ended is None else min(a.ended, now)
        out.append((a.started, max(a.started, end)))
    return out


def accrued(job: dict, attempts, prices, now: dt.datetime) -> Fraction:
    """Dollars so far: each attempt's VM time x the on-demand price x (1 + vm_overhead)."""
    return sum((_seconds(end - start) for start, end in _spans(attempts, now)), Fraction(0)) * _rate(job, prices)


def reached(job: dict, attempts, prices, now: dt.datetime) -> dt.datetime | None:
    """When the accrued cost reached max_cost_usd_hard, or None. L_watch counts from then, not from when the watchdog looked."""
    spans, left = _spans(attempts, now), cost.money(job["max_cost_usd_hard"], "max_cost_usd_hard") / _rate(job, prices)
    times = sorted({t for span in spans for t in span})
    for since, until in zip(times, times[1:]):
        running = sum(start <= since and end >= until for start, end in spans)
        if running and left <= running * _seconds(until - since):
            return since + dt.timedelta(microseconds=math.floor(left / running * 10**6))
        left -= running * _seconds(until - since)
    return None


# ---------------------------------------------------------------- L_watch

def measured_l_watch(cancellations) -> int:
    """L_watch in seconds, for W, from [(when the threshold was crossed, [when each of the job's VMs and disks was gone])]. One that
    isn't over yet is refused, because leaving it out would hide the slowest."""
    seconds = []
    for crossed, gone in cancellations:
        if not gone or None in gone:
            raise ValueError("a cancellation isn't over: its VMs or disks aren't all gone")
        if max(gone) <= crossed:
            raise ValueError("a cancellation was over before its threshold was crossed")
        seconds.append(math.ceil(_seconds(max(gone) - crossed)))
    return cost.l_watch(seconds)


# ---------------------------------------------------------------- one run

class _Run:
    def __init__(self, settings, options, store, batch, attempts, compute, prices, alert, clock):
        self.settings, self.options, self.store, self.batch, self.attempts = settings, options, store, batch, attempts
        self.compute, self.prices, self.sink, self.now, self.report = compute, prices, alert, clock, Report()

    def alert(self, key: str, text: str) -> None:
        try:
            self.sink(key, text)
        except Exception as e:
            self.report.problems.append(f"alert {key}: {type(e).__name__}: {e}")

    def problem(self, what: str, why) -> None:
        self.report.problems.append(f"{what}: {why}")
        self.alert(f"watchdog: {what}", f"{what} couldn't be done: {why}")

    def step(self, what: str, action, *args):
        """The action's result, or None if it failed."""
        try:
            return action(*args)
        except Exception as e:
            self.problem(what, f"{type(e).__name__}: {e}")

    # -------------------------------------------- jobs

    def cancel(self, job: rs.Job, reservation_id: str, reason: str, crossed: dt.datetime) -> None:
        """The reason is saved before the request, so that no cancellation is without one. The first reason stays. Only a job that runs on
        after its reservation was closed gets no record, but an alert (A-102 d)."""
        path, now = f"cancellations/{job.uid}", self.now()

        def ask(tx):
            return rs.record_cancellation(tx, reservation_id, job.name, job.uid, reason, crossed, now)

        def accept(tx):
            r = tx.get(path)
            if r["accepted_at"] is None:
                tx.set(path, {**r, "accepted_at": accepted.isoformat()})
        saved = self.store.run(ask)
        self.batch.cancel(job.name)
        accepted = self.now()
        self.report.cancelled[job.name] = reason
        if not saved:
            self.closed(job, reason)
            return
        self.step(f"saving that {job.name} is cancelled", self.store.run, accept)     # if this fails, the job is on its way out all the same

    def reservation(self, job: rs.Job) -> tuple[str, dict] | None:
        """(ID, reservation) that this job belongs to. None: cancel_unregistered() deals with the job."""
        return self.store.run(lambda tx: rs.owner(tx, job))

    def ceiling(self, r: dict) -> str:
        """The job's hard ceiling. The setting for a test can only lower it."""
        own, test = r["max_cost_usd_hard"], self.options
        return own if r["job_id"] != test.test_job_id else min(own, test.test_ceiling_usd, key=cost.money)

    def closed(self, job: rs.Job, reason: str) -> None:
        self.alert(f"cancelled after its end: {job.name}", f"{job.name} is being stopped although its reservation is closed: {reason}. "
                   "There is no record of that, and its results may look citable")

    def not_ours(self, job: rs.Job, reservation_id: str, r: dict) -> None:
        """A job that is stopping, though nobody saved a reason: a person did it, or another program. With a record, slow() watches it too."""
        why = rs.not_ours(job.state, r, self.now())
        if not self.store.run(lambda tx: rs.record_cancellation(tx, reservation_id, job.name, job.uid, **why)):
            self.closed(job, why["reason"])

    def judge(self, job: rs.Job, reservation_id: str, r: dict) -> bool:
        """Cancels the job past its deadline or at its cost ceiling. True if it was."""
        deadline = dt.datetime.fromisoformat(r["deadline"])
        if self.now() >= deadline:
            self.cancel(job, reservation_id, f"past its deadline, {r['deadline']}", deadline)
            return True
        tries, ceiling, first = self.attempts(job), self.ceiling(r), rs.job_name(reservation_id)
        if job.name != first:                           # the finalization goes on where the first job's cost stopped
            tries = [*tries, *self.attempts(rs.Job(first, r["uid"], r["batch_state"]))]
        crossed = reached({**r, "max_cost_usd_hard": ceiling}, tries, self.prices, self.now())
        if crossed is None:
            return False
        lowered = "" if ceiling == r["max_cost_usd_hard"] else ", lowered for a test"
        self.cancel(job, reservation_id, f"its accrued cost reached max_cost_usd_hard, ${ceiling}{lowered}", crossed)
        return True

    def slow(self, job: rs.Job, r: dict) -> None:
        """Section 12: a cancellation that takes longer than the L_watch in its W means that open reservations hold too little."""
        c = self.store.run(lambda tx: tx.get(f"cancellations/{job.uid}"))
        if c and self.now() - dt.datetime.fromisoformat(c["crossed"]) > dt.timedelta(seconds=r["l_watch_s"]):
            self.alert(f"slow cancellation: {job.name}", f"{job.name} still exists more than L_watch ({r['l_watch_s']} s) after {c['crossed']}")

    def jobs(self) -> None:
        listed = self.step("listing the jobs", self.batch.jobs)
        if listed is None:
            return
        running = []
        for job in listed:
            if job.state in rs.FINAL:
                continue
            found = self.step(f"reading the reservation of {job.name}", self.reservation, job)
            if found is None:
                continue
            reservation_id, r = found
            if job.state in STOPPING:
                self.step(f"recording the cancellation of {job.name}", self.not_ours, job, reservation_id, r)
            self.step(f"checking the cancellation of {job.name}", self.slow, job, r)
            if job.state in STOPPING:
                continue
            if ended := r["job_ended_at" if job.name == rs.job_name(reservation_id) else "fin_ended_at"]:
                self.alert(f"running after its end: {job.name}", f"{job.name} is {job.state}, but it had ended by {ended}")
            if not self.step(f"checking {job.name}", self.judge, job, reservation_id, r):
                since = self.step(f"reading the age of {job.name}", lambda r=r: dt.datetime.fromisoformat(r["reserved_at"]))
                if since is not None:
                    running.append((since, job.name, job, reservation_id))
        for _, name, job, reservation_id in sorted(running, key=lambda x: x[:2])[self.settings.max_concurrent_jobs:]:       # the newest
            self.step(f"cancelling {name}", self.cancel, job, reservation_id,
                      f"{len(running)} jobs ran at once, more than {self.settings.max_concurrent_jobs}; it was among the newest", self.now())

    def unregistered(self) -> None:
        """An unregistered job that has ended stays in Batch's list for weeks. It raises an alert only until its incident is on record."""
        jobs = self.batch.jobs()
        known = self.store.run(lambda tx: [j.name for j in jobs if tx.get(f"incidents/{j.uid}") is not None])
        for name, what in rs.cancel_unregistered(self.store, self.batch).items():
            if what.startswith("not cancelled"):
                self.problem(f"cancelling the unregistered job {name}", what)
            elif what == "cancelled":
                self.report.cancelled[name] = "it has no live reservation"
            if what != "ended" or name not in known:
                self.alert(f"unregistered job: {name}", f"{name} has no live reservation: {what}")

    def leases(self) -> None:
        for what, answers in (("recovering", rs.recover(self.store, self.batch, self.settings, self.now)),
                              ("following", rs.follow(self.store, self.batch, self.settings, self.remaining, self.now))):
            for reservation_id, answer in answers.items():
                if answer.startswith(NOT_DONE):
                    self.problem(f"{what} reservation {reservation_id}", answer)
                elif answer == "job missing":
                    self.alert(f"job missing: {reservation_id}", f"Batch no longer shows the job of reservation {reservation_id}; its money and slot stay")

    def remaining(self) -> set:
        """The job_ids that still have a VM or a disk."""
        return {x.labels.get("job_id") for x in self.compute.list() if x.kind in ("vm", "disk")}

    # -------------------------------------------- the sweep

    def paid_for(self) -> dict:
        """{job_id: until when its W pays for its VMs and disks}, of every reservation that may have some."""
        def read(tx):
            found = [rs._reservation(tx, x) for x in rs._budget(tx)["runners"].values()]
            return {r["job_id"]: rs.accounted_until(r) for r in found if r["state"] != rs.RELEASED}
        return self.store.run(read)

    def per_hour(self, r: Resource) -> Fraction | None:
        """What it costs, or None if the price table has no such price."""
        try:
            if r.kind == "disk" and r.size_bytes <= 0:
                return None
            if r.kind == "disk":
                return Fraction(r.size_bytes, cost.GIB) * self.prices.of(f"disk_{r.type}") / cost.HOURS_PER_MONTH
            return cost.machine_per_hour(r.type, self.prices) if r.kind == "vm" else None
        except cost.Refused:
            return None

    def sweep(self) -> None:
        found = self.compute.list()                     # before the reservations: a job's resources come after its reservation
        now = self.now()
        for x, why in (self.step("closing the incidents of resources that are gone", rs.resources_gone, self.store, {r.id for r in found}, now) or {}).items():
            self.problem(f"closing the incident of {x}", why)
        paid = self.paid_for()
        for r in found:
            self.step(f"judging {r.kind} {r.name}, ID {r.id}", self.sweep_one, r, paid, now)

    def sweep_one(self, r: Resource, paid: dict, now: dt.datetime) -> None:
        job_id = r.labels.get("job_id")
        if r.created - now > self.options.clock_ahead:
            raise ValueError(f"it was created at {r.created.isoformat()}, which is still to come")
        if now - r.created <= GRACE_AGE or job_id in paid and now <= paid[job_id]:
            return
        rate, name = self.per_hour(r), f"{r.kind} {r.name}, ID {r.id}"
        self.report.unaccounted[f"{r.kind} {r.id}"] = rate
        price = "without a price in the table" if rate is None else f"${cost.round_up(rate * cost.HOURS_PER_MONTH)} a month"
        delete = r.kind == "disk" and bool(job_id) and r.users == ()
        self.alert(f"unaccounted: {r.kind} {r.id}", f"{name}, created {r.created.isoformat()}, job {job_id}, {price}: no live reservation accounts for it. "
                   + ("It will be deleted" if delete else "Please decide what to do with it"))      # first, so that no failure is silent
        rs.record_resource(self.store, r.id, f"{r.kind} {r.name}", r.created, rate)     # the coordinator charges it to the allowance
        if not delete:
            return
        try:
            self.compute.delete(r)
            self.report.deleted.append(r.id)
        except Exception as e:
            self.alert(f"not deleted: {r.kind} {r.id}", f"{name} couldn't be deleted: {type(e).__name__}: {e}")


def _check_test(settings: rs.Settings, options: Options) -> None:
    if settings.project != CI:
        raise ValueError(f"it is refused for {settings.project}: a test ceiling is only for {CI}")
    if None in (options.test_job_id, options.test_ceiling_usd):
        raise ValueError("it needs both a job_id and an amount")
    cost.money(options.test_ceiling_usd, "test_ceiling_usd")


def run(*, settings: rs.Settings, options: Options = Options(), store, batch, attempts, compute, prices, alert, heartbeat, clock) -> Report:
    """Every rule, once. A failed deletion doesn't make a run incomplete: it has its own alert, and no limit depends on it."""
    r = _Run(settings, options, store, batch, attempts, compute, prices, alert, clock)
    if (options.test_job_id, options.test_ceiling_usd) != (None, None):
        r.step("reading the test ceiling", _check_test, settings, options)
        if r.report.problems:                           # it is refused, but the rules must go on
            r.options = Options(options.clock_ahead)
    r.step("checking the jobs", r.jobs)
    r.step("cancelling unregistered jobs", r.unregistered)
    r.step("the sweep", r.sweep)
    r.step("settling the reservations", r.leases)
    if not r.report.problems:
        r.step("the heartbeat", lambda: heartbeat(r.now()))
        r.report.heartbeat = not r.report.problems
    return r.report
