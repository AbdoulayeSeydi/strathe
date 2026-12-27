"""Reservations of money and job slots, and their recovery (plan section 2c, point 8; P-0.11; A-055, A-061).

A job may be created only after one transaction has reserved its worst case W and a slot. The logic is here; the real Firestore and
Batch are adapters (T0-11), and the tests use stand-ins. The amounts and the decision come from cost.py.

    reserve -> RESERVED -> submit -> SUBMITTED -> follow -> ENDED (slot free, W still committed) -> reconcile -> RECONCILED
                  |                      ^
                  | lease over           | the job exists
                  +----> RECOVERING -----+----> RELEASED (only after two confirmed absences)

Whatever is uncertain keeps the money and the slot. Only two things release them: Batch's own refusal of the only create request
ever sent for the reservation, or two confirmed absences."""
from __future__ import annotations

import datetime as dt
import re
import secrets
from dataclasses import dataclass
from typing import Callable, Protocol

from services.coordinator import cost

RESERVED, RECOVERING, SUBMITTED, ENDED, RECONCILED, RELEASED = (
    "RESERVED", "RECOVERING", "SUBMITTED", "ENDED", "RECONCILED", "RELEASED")
LEASE = dt.timedelta(minutes=10)                        # plan section 2c, point 8
# Batch's final states: https://docs.cloud.google.com/batch/docs/reference/rest/v1/projects.locations.jobs (State), read 26 Dec 2026.
# CANCELLATION_IN_PROGRESS and DELETION_IN_PROGRESS aren't final: the job's resources are still being cleaned up.
FINAL = frozenset({"SUCCEEDED", "FAILED", "CANCELLED"})
BUDGET = "budget/current"                               # {"committed": "12.34", "holders": [IDs of the reservations with a slot]}


class Broken(Exception):
    """The documents contradict each other. Nothing is written, and a person has to look."""


class Contention(Exception):
    """The store gave up on a transaction. Nothing was written."""


class AlreadyExists(Exception):
    """Batch has a job of that name."""


class Rejected(Exception):
    """Batch answered that it didn't create the job. A timeout or a lost answer is never this."""


class Unavailable(Exception):
    """Batch gave no usable answer: whether the request did anything is unknown."""


class Transaction(Protocol):
    """Every read comes before the first write, as Firestore demands."""
    def get(self, path: str) -> dict | None: ...
    def set(self, path: str, value: dict) -> None: ...


class Store(Protocol):
    def run(self, change: Callable[[Transaction], object]):
        """Run `change` as one serializable transaction and return its result. If another transaction changed what it read, it is run
        again or fails with Contention; so `change` has no effect outside the store. If `change` raises, nothing is written."""


@dataclass(frozen=True)
class Job:
    name: str
    uid: str
    state: str


class Batch(Protocol):
    def create(self, name: str, spec) -> str: ...       # the UID; raises AlreadyExists, Rejected or Unavailable
    def get(self, name: str) -> Job | None: ...         # None only if Batch says there is none; otherwise raises Unavailable
    def jobs(self) -> list[Job]: ...
    def cancel(self, name: str) -> None: ...


@dataclass(frozen=True)
class Settings:
    """The coordinator's configuration for one project. It changes only in a reviewed PR, so it isn't in the store."""
    project: str
    allowance: str
    contingency: str
    approval_threshold: str
    max_concurrent_jobs: int
    request_timeout: dt.timedelta                       # the longest that any request to Batch may take
    grace: dt.timedelta                                 # between the two confirmed absences

    def __post_init__(self):
        if not dt.timedelta(0) < self.request_timeout < self.grace:
            raise ValueError("the grace period must be longer than the longest request timeout, and both above 0")


@dataclass(frozen=True)
class Answer:
    reservation_id: str | None
    reasons: tuple = ()                                 # why it was refused


# ---------------------------------------------------------------- reading and changing the documents

def job_name(reservation_id: str) -> str:
    """The Batch job ID. At most 63 characters, lowercase letters, digits and '-', and a letter first (projects.locations.jobs/create)."""
    return f"rsv-{reservation_id}"


def _path(reservation_id: str) -> str:
    return f"reservations/{reservation_id}"


def _budget(tx: Transaction) -> dict:
    """A missing document is never taken as zero: that would forget everything that was spent."""
    b = tx.get(BUDGET)
    if b is None:
        raise Broken("the budget document is missing")
    if set(b) != {"committed", "holders"} or type(b["holders"]) is not list or len(set(b["holders"])) != len(b["holders"]):
        raise Broken("the budget document is malformed")
    try:
        cost.money(b["committed"], "committed")
    except cost.Refused as why:
        raise Broken(f"the budget document is malformed: {why}") from None
    return b


def _reservation(tx: Transaction, reservation_id: str) -> dict:
    r = tx.get(_path(reservation_id))
    if r is None:
        raise Broken(f"there is no reservation {reservation_id}")
    return r


def _time(clock) -> dt.datetime:
    now = clock()
    if now.tzinfo is None:
        raise ValueError("the clock must give a time zone")
    return now


def _swap(b: dict, old: str, new: str) -> str:
    """The committed total with one amount replaced by another."""
    left = cost.money(b["committed"]) - cost.money(old)
    if left < 0:
        raise Broken("a reservation holds more than the committed total")
    return str(cost.round_up(left + cost.money(new)))


def _without(b: dict, reservation_id: str) -> list:
    if reservation_id not in b["holders"]:
        raise Broken(f"reservation {reservation_id} has no slot to release")
    return [h for h in b["holders"] if h != reservation_id]


def _release(tx: Transaction, reservation_id: str, r: dict, why: str) -> str:
    b = _budget(tx)
    tx.set(BUDGET, {"committed": _swap(b, r["w"], "0.00"), "holders": _without(b, reservation_id)})
    tx.set(_path(reservation_id), {**r, "state": RELEASED, "released_because": why})
    return RELEASED


def open_budget(store: Store) -> None:
    """Once per project, before the first job."""
    def change(tx):
        if tx.get(BUDGET) is not None:
            raise Broken("there is a budget document already")
        tx.set(BUDGET, {"committed": "0.00", "holders": []})
    store.run(change)


# ---------------------------------------------------------------- the coordinator

def reserve(store: Store, job: dict, prices, keep, l_watch_s: int, settings: Settings, clock, approval: dict | None = None) -> Answer:
    """Reserve W and a slot for a definition that has passed jobs/schema/validate.py, or say why not. A refusal writes nothing.

    `approval` is the record of a person's approval: approver, time and build_id. That it is genuine is the caller's to check.
    A job_id has one live reservation at most, because its results folder is written once. So a caller that lost the answer of the
    commit can ask again without reserving twice."""
    job_id = job["labels"]["job_id"]
    if not (isinstance(job_id, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", job_id)):    # job.schema.json's rule: it names a document
        return Answer(None, ("labels.job_id is malformed",))

    def change(tx):
        b, now = _budget(tx), _time(clock)
        earlier = tx.get(f"jobs/{job_id}")
        if earlier and _reservation(tx, earlier["reservation_id"])["state"] != RELEASED:
            return Answer(None, (f"job_id {job_id} already has the reservation {earlier['reservation_id']}",))
        d = cost.decide(job, prices, keep, l_watch_s, cost.Budget(
            settings.allowance, settings.contingency, b["committed"], settings.approval_threshold, settings.max_concurrent_jobs,
            len(b["holders"])), settings.project, now)
        if not d.admitted:
            return Answer(None, d.reasons)
        complete = (isinstance(approval, dict) and set(approval) == {"approver", "time", "build_id"}
                    and all(isinstance(v, str) and v for v in approval.values()))
        # Over the cost threshold, or because the definition says so, as it must for partner data whatever the cost
        if (d.needs_approval or job.get("approval") != "none") and not complete:
            return Answer(None, ("it needs a person's approval and has no complete approval record",))
        new = secrets.token_hex(16)
        if tx.get(_path(new)) is not None:
            raise Broken("a new reservation ID exists already")
        w = str(d.worst_case.total)
        tx.set(BUDGET, {"committed": _swap(b, "0.00", w), "holders": [*b["holders"], new]})
        tx.set(f"jobs/{job_id}", {"reservation_id": new})
        # The deadline counts from here, a little before the submission: the job can only live shorter than W assumes.
        tx.set(_path(new), {
            "state": RESERVED, "job_id": job_id, "e": str(d.expected.total), "w": w, "l_watch_s": l_watch_s, "approval": approval,
            "reserved_at": now.isoformat(), "lease_expires": (now + LEASE).isoformat(),
            "deadline": (now + dt.timedelta(seconds=job["max_wall_clock"])).isoformat(),
            "create_requests": 0, "uid": None, "absent_since": None})
        return Answer(new)
    return store.run(change)


def submit(store: Store, batch: Batch, reservation_id: str, spec, clock) -> str:
    """Create the reservation's job and save its UID. Returns the reservation's state. Safe to repeat: the name is fixed, so there is
    never a second job. RESERVED means that the outcome is unknown; repeat it within the lease, or leave it to recover()."""
    def begin(tx):
        r = _reservation(tx, reservation_id)
        if r["state"] != RESERVED or _time(clock) >= dt.datetime.fromisoformat(r["lease_expires"]):
            return r["state"], False
        tx.set(_path(reservation_id), {**r, "create_requests": r["create_requests"] + 1})
        return RESERVED, True

    def refused(tx):
        r = _reservation(tx, reservation_id)
        # An earlier request, whose answer was lost, may still create the job. Then this refusal proves nothing.
        if r["state"] != RESERVED or r["create_requests"] != 1:
            return r["state"]
        return _release(tx, reservation_id, r, "Batch refused the job")

    state, may_create = store.run(begin)
    if not may_create:
        return state
    try:
        uid = batch.create(job_name(reservation_id), spec)
    except Rejected:
        return store.run(refused)
    except Unavailable:
        return RESERVED
    except AlreadyExists:
        try:
            found = batch.get(job_name(reservation_id))
        except Unavailable:
            return RESERVED
        if found is None:
            return RESERVED
        uid = found.uid
    return _save_uid(store, reservation_id, uid)


def _save_uid(store: Store, reservation_id: str, uid: str) -> str:
    """If the reservation was released meanwhile, it stays so, and cancel_unregistered() stops the job."""
    def change(tx):
        r = _reservation(tx, reservation_id)
        if r["state"] in (RESERVED, RECOVERING):
            tx.set(_path(reservation_id), {**r, "state": SUBMITTED, "uid": uid})
            return SUBMITTED
        if r["state"] != RELEASED and r["uid"] != uid:
            raise Broken(f"reservation {reservation_id} has another job's UID")
        return r["state"]
    return store.run(change)


# ---------------------------------------------------------------- recovery, on every run of the watchdog

def _each_holder(store: Store, step) -> dict:
    """{reservation ID: what came of it}. One that is busy doesn't keep the others waiting."""
    out = {}
    for reservation_id in store.run(lambda tx: _budget(tx)["holders"]):
        try:
            out[reservation_id] = step(reservation_id)
        except Contention:
            out[reservation_id] = "busy"
    return out


def recover(store: Store, batch: Batch, settings: Settings, clock) -> dict:
    """Settle the reservations whose lease ended without a UID. If the lookup fails, nothing is released."""
    def one(reservation_id):
        def mark(tx):
            r = _reservation(tx, reservation_id)
            if r["state"] == RESERVED and _time(clock) >= dt.datetime.fromisoformat(r["lease_expires"]):
                tx.set(_path(reservation_id), {**r, "state": RECOVERING})      # from now on, submit() creates nothing for it
                return RECOVERING
            return r["state"]

        if (state := store.run(mark)) != RECOVERING:
            return state
        asked = _time(clock)
        try:
            found = batch.get(job_name(reservation_id))
        except Unavailable:
            return "lookup failed"
        if found is not None:
            return _save_uid(store, reservation_id, found.uid)
        answered = _time(clock)

        def absent(tx):
            r = _reservation(tx, reservation_id)
            if r["state"] != RECOVERING:
                return r["state"]
            if r["absent_since"] is None:
                tx.set(_path(reservation_id), {**r, "absent_since": answered.isoformat()})
                return RECOVERING
            if asked - dt.datetime.fromisoformat(r["absent_since"]) <= settings.grace:
                return RECOVERING
            return _release(tx, reservation_id, r, "two confirmed absences")
        return store.run(absent)
    return _each_holder(store, one)


def follow(store: Store, batch: Batch) -> dict:
    """Free the slot of every job that has ended. Its W stays committed until reconcile()."""
    def one(reservation_id):
        r = store.run(lambda tx: _reservation(tx, reservation_id))
        if r["state"] != SUBMITTED:
            return r["state"]
        try:
            found = batch.get(job_name(reservation_id))
        except Unavailable:
            return "lookup failed"
        if found is None or found.uid != r["uid"]:
            return "job missing"                        # it did exist, so this isn't an end: a person has to look
        if found.state not in FINAL:
            return SUBMITTED

        def end(tx):
            now_r, b = _reservation(tx, reservation_id), _budget(tx)
            if now_r["state"] != SUBMITTED:
                return now_r["state"]
            tx.set(BUDGET, {**b, "holders": _without(b, reservation_id)})
            tx.set(_path(reservation_id), {**now_r, "state": ENDED, "batch_state": found.state})
            return ENDED
        return store.run(end)
    return _each_holder(store, one)


def reconcile(store: Store, reservation_id: str, actual_usd: str) -> bool:
    """Replace W by the job's actual cost. True if the cost was above W: then the bound is wrong, which is a defect (section 12)."""
    actual = str(cost.round_up(cost.money(actual_usd, "actual_usd")))

    def change(tx):
        r = _reservation(tx, reservation_id)
        above = cost.money(actual) > cost.money(r["w"])
        if r["state"] == RECONCILED and r["actual"] == actual:
            return above
        if r["state"] != ENDED:
            raise Broken(f"reservation {reservation_id} is {r['state']}, so its cost can't be settled")
        b = _budget(tx)
        tx.set(BUDGET, {**b, "committed": _swap(b, r["w"], actual)})
        tx.set(_path(reservation_id), {**r, "state": RECONCILED, "actual": actual, "above_w": above})
        return above
    return store.run(change)


def cancel_unregistered(store: Store, batch: Batch) -> dict:
    """{job name: what came of it} for every job without a live reservation: an incident is recorded, and the job is cancelled."""
    out = {}
    for job in batch.jobs():                            # listed first: a job exists only after its reservation
        def judge(tx):
            m = re.fullmatch(r"rsv-([0-9a-f]{32})", job.name)
            r = tx.get(_path(m[1])) if m else None
            if r is not None and r["state"] != RELEASED and r["uid"] in (None, job.uid):
                return False
            path = f"incidents/{job.uid}"
            if tx.get(path) is None:
                tx.set(path, {"kind": "a job without a live reservation", "job": job.name, "uid": job.uid,
                              "reservation_state": r and r["state"]})
            return True
        try:
            if store.run(judge):
                if job.state not in FINAL:
                    batch.cancel(job.name)
                out[job.name] = "ended" if job.state in FINAL else "cancelled"
        except (Contention, Unavailable) as e:
            out[job.name] = f"not cancelled: {type(e).__name__}"      # it is still listed at the next run
    return out
