"""Reservations of money and job slots, and their recovery (plan section 2c, point 8; P-0.11; A-055, A-061).

A job may be created only after one transaction has reserved its worst case W and a slot. The logic is here; the real Firestore and
Batch are adapters (T0-11), and the tests use stand-ins. The amounts and the decision come from cost.py.

    reserve -> RESERVED -> submit -> SUBMITTED -> follow -> ENDED (slot free, W still committed) -> reconcile -> RECONCILED
                  |                      ^
                  | lease over           | the job exists
                  +----> RECOVERING -----+----> RELEASED (only after two confirmed absences)

While it is SUBMITTED, follow() records when the job has ended and when its VMs and disks are gone. Then start_finalization() may create
the reservation's second job, fin-<id>, until the same deadline. ENDED means that this one has ended too, or that it can't start any more.

Whatever is uncertain keeps the money and the slot. Only two things release them: Batch's own refusal of the only create request
ever sent for the reservation, or two confirmed absences. The runner account that is leased to the job (A-067) stays with it for longer:
until its VMs and disks are gone and its last token has expired.

It also charges the resources that nothing accounts for: the watchdog records them, and reserve() adds what they cost (A-068, A-101), and
keeps back what those that aren't gone will still cost until the new job is over (A-104). compare() sets the remainder: what the bill
shows and nothing here holds.

What the coordinator and the watchdog share in the store, beside their own documents: watchdog/heartbeat, {"at": Firestore's server time
as ISO text}, written by each complete run of the watchdog."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import secrets
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Callable, Mapping, Protocol

from services.coordinator import cost

RESERVED, RECOVERING, SUBMITTED, ENDED, RECONCILED, RELEASED = (
    "RESERVED", "RECOVERING", "SUBMITTED", "ENDED", "RECONCILED", "RELEASED")
LEASE = dt.timedelta(minutes=10)                        # plan section 2c, point 8
# Batch's final states: https://docs.cloud.google.com/batch/docs/reference/rest/v1/projects.locations.jobs (State), read 26 Dec 2026.
# The two of STOPPING aren't final: the job's resources are still being cleaned up. Such a job needs no further request to stop.
FINAL = frozenset({"SUCCEEDED", "FAILED", "CANCELLED"})
STOPPING = frozenset({"CANCELLATION_IN_PROGRESS", "DELETION_IN_PROGRESS"})
TOKEN_LIFE = dt.timedelta(minutes=15)                   # a job's storage token lives at most this long (plan section 2c, A-067)
RECORDS = ("manifest.json", "NO_MANIFEST.json")         # no reservation is closed before its job has one (A-101)
# {"committed": "12.34", "holders": [IDs of the reservations with a slot], "runners": {leased runner account: ID of its reservation},
#  "remainder": "0.12", "look": whether a person has to look at it, "bill_read_at": when the newest bill was read that a sum here came from}
BUDGET = "budget/current"
HEARTBEAT = "watchdog/heartbeat"
STALE = dt.timedelta(minutes=15)                        # plan section 2c, "If the watchdog itself fails" (A-103)
LOOK_SHARE, LOOK_USD = Fraction(1, 10), Fraction(5)             # above either, the remainder is investigated (section 2c, "Project-level check")
STUDIES = "strathe-studies"
OPEN = "sweep/open"                                     # {"resources": [Google's IDs of the incidents that aren't fully charged yet]}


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


class OldBill(Exception):
    """The bill was read before one that a sum in the budget came from. Read it again."""


class Transaction(Protocol):
    """Every read comes before the first write, as Firestore demands."""
    def get(self, path: str) -> dict | None: ...
    def list(self, collection: str) -> dict: ...        # {path: document} of all of them, as part of what the transaction has read
    def time(self) -> dt.datetime: ...                  # the server's own time of these reads, never this machine's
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
    runners: tuple                                      # the project's runner accounts
    given_prices: Mapping[str, str] = field(default_factory=dict)      # {Google's ID of a resource without a price: dollars per hour}
    overhead: str = "0.00"                              # this project's part of the shared-overhead line (decision #17). It is held back too
    explained: str = "0.00"                             # a remainder up to here has been looked at by a person, so studies go on
    network: str = ""                                   # of the jobs' VMs. Without these three no request can be rendered
    subnetwork: str = ""
    address: str = ""                                   # the coordinator's own, where a job asks for its token

    def __post_init__(self):
        if not dt.timedelta(0) < self.request_timeout < self.grace:
            raise ValueError("the grace period must be longer than the longest request timeout, and both above 0")
        account = rf"sa-runner-[0-9]{{2}}@{re.escape(self.project)}\.iam\.gserviceaccount\.com"
        if len(set(self.runners)) != len(self.runners) or not all(re.fullmatch(account, x) for x in self.runners):
            raise ValueError("the runner accounts must be this project's, each named once")
        if len(self.runners) < 2 * self.max_concurrent_jobs:            # plan section 2c: an account comes back later than its slot
            raise ValueError("there must be at least twice as many runner accounts as job slots")
        for name in ("overhead", "explained"):
            cost.money(getattr(self, name), name)
        for resource_id, price in self.given_prices.items():
            _google_id(resource_id)
            cost.money(price, f"the price of {resource_id}")


@dataclass(frozen=True)
class Answer:
    reservation_id: str | None
    reasons: tuple = ()                                 # why it was refused


# ---------------------------------------------------------------- reading and changing the documents

def job_name(reservation_id: str) -> str:
    """The Batch job ID. At most 63 characters, lowercase letters, digits and '-', and a letter first (projects.locations.jobs/create)."""
    return f"rsv-{reservation_id}"


def finalization_name(reservation_id: str) -> str:
    return f"fin-{reservation_id}"


def definition_sha256(job: dict) -> str:
    """Of the definition as JSON in ASCII, with sorted keys and without spaces: the order of its fields and the file's layout don't count."""
    return hashlib.sha256(json.dumps(job, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


def _google_id(resource_id) -> str:
    """Compute Engine's own `id` of a resource, "defined by the server" and written as a uint64 in digits, whereas names are used again:
    https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances, read 27 Dec 2026."""
    if not (isinstance(resource_id, str) and re.fullmatch(r"[0-9]{1,20}", resource_id)):
        raise ValueError(f"{resource_id!r} isn't Google's ID of a resource")
    return resource_id


def _path(reservation_id: str) -> str:
    return f"reservations/{reservation_id}"


def _budget(tx: Transaction) -> dict:
    """A missing document is never taken as zero: that would forget everything that was spent."""
    b = tx.get(BUDGET)
    if b is None:
        raise Broken("the budget document is missing")
    if (set(b) != {"committed", "holders", "runners", "remainder", "look", "bill_read_at"} or type(b["holders"]) is not list or len(set(b["holders"])) != len(b["holders"])
            or type(b["runners"]) is not dict or len(set(b["runners"].values())) != len(b["runners"])
            or not set(b["holders"]) <= set(b["runners"].values())):
        raise Broken("the budget document is malformed")
    try:
        for name in ("committed", "remainder"):
            cost.money(b[name], name)
    except cost.Refused as why:
        raise Broken(f"the budget document is malformed: {why}") from None
    return b


def _reservation(tx: Transaction, reservation_id: str) -> dict:
    r = tx.get(_path(reservation_id))
    if r is None:
        raise Broken(f"there is no reservation {reservation_id}")
    return r


def _open(tx: Transaction) -> list:
    o = tx.get(OPEN)
    if o is None or type(o.get("resources")) is not list:
        raise Broken("the list of open incidents is missing or malformed")
    return o["resources"]


def _when(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text)


def _time(clock) -> dt.datetime:
    now = clock()
    if now.tzinfo is None:
        raise ValueError("the clock must give a time zone")
    return now


def _held(r: dict) -> str:
    """What an open reservation holds: W, and what the open incidents may cost while its job lives (A-104)."""
    return str(cost.round_up(cost.money(r["w"]) + cost.money(r["incidents_usd"])))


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


def _without_runner(b: dict, reservation_id: str, r: dict) -> dict:
    if b["runners"].get(r["runner"]) != reservation_id:
        raise Broken(f"reservation {reservation_id} doesn't hold its runner account")
    return {k: v for k, v in b["runners"].items() if k != r["runner"]}


def _release(tx: Transaction, reservation_id: str, r: dict, why: str, no_job: bool, now: dt.datetime) -> str:
    """`no_job`: there is none and there can't be one. Otherwise the runner account waits for follow(), because a job that still appears
    would run under it."""
    b = _budget(tx)
    tx.set(BUDGET, {**b, "committed": _swap(b, _held(r), "0.00"), "holders": _without(b, reservation_id),
                    "runners": _without_runner(b, reservation_id, r) if no_job else b["runners"]})
    tx.set(_path(reservation_id), {**r, "state": RELEASED, "released_because": why, "runner_returned_at": now.isoformat() if no_job else None})
    return RELEASED


def open_budget(store: Store) -> None:
    """Once per project, before the first job."""
    def change(tx):
        if tx.get(BUDGET) is not None:
            raise Broken("there is a budget document already")
        tx.set(BUDGET, {"committed": "0.00", "holders": [], "runners": {}, "remainder": "0.00", "look": False, "bill_read_at": None})
        tx.set(OPEN, {"resources": []})
    store.run(change)


# ---------------------------------------------------------------- resources that nothing accounts for

def record_resource(store: Store, resource_id: str, what: str, created: dt.datetime, usd_per_hour: Fraction | None, job_id: str | None = None) -> None:
    """The watchdog has seen it. A higher price than before replaces the old one; a lower one doesn't. `job_id` is its label, "" if it has
    none, and None if the caller didn't say: then compare() doesn't take its charge off, which is the safe side."""
    path, rate = f"incidents/{_google_id(resource_id)}", None if usd_per_hour is None else format(cost.round_up(usd_per_hour, 9), "f")

    def change(tx):
        ids, old = _open(tx), tx.get(path)
        new = old or {"kind": "a resource without a live reservation", "what": what, "created": created.isoformat(), "usd_per_hour": rate,
                      "job_id": None, "gone_at": None, "charged_until": None, "cost_usd": "0"}
        if (new.get("what"), new.get("created")) != (what, created.isoformat()):       # Google doesn't say that a disk and a VM never share an ID
            raise Broken(f"{path} is of something else")
        known = new["usd_per_hour"]
        new = {**new, "gone_at": None, "usd_per_hour": rate if known is None or rate and cost.money(rate) > cost.money(known) else known,
               "job_id": new["job_id"] if job_id is None else job_id}
        if resource_id not in ids:
            tx.set(OPEN, {"resources": [*ids, resource_id]})
        if new != old:
            tx.set(path, new)
    store.run(change)


def resources_gone(store: Store, listed: set, now: dt.datetime) -> dict:
    """{ID: what went wrong}. Records which of the open incidents' resources aren't in Google's list any more. `now` is after the list."""
    def one(resource_id):
        def change(tx):
            i = tx.get(f"incidents/{resource_id}")
            if i is None:
                raise Broken(f"there is no incident {resource_id}")
            if i["gone_at"] is None:
                tx.set(f"incidents/{resource_id}", {**i, "gone_at": now.isoformat()})
        store.run(change)
    return {k: v for k, v in _each((x for x in store.run(_open) if x not in listed), one).items() if v}


def _charges(tx: Transaction, settings: Settings, now: dt.datetime) -> tuple[Fraction, Fraction, dict, tuple]:
    """(dollars to add, dollars per hour of those that aren't gone, {path: new document}, reasons to refuse). It charges the hours of each
    resource since its last charge, or since it was made.
    The sum in `cost_usd` is kept to 9 places, so that rounding up to a cent happens once and not at each reservation."""
    add, going, documents, unpriced, still = Fraction(0), Fraction(0), {}, [], []
    for resource_id in _open(tx):
        path = f"incidents/{resource_id}"
        i = tx.get(path)
        if i is None:
            raise Broken(f"there is no incident {resource_id}")
        rate = i["usd_per_hour"] or settings.given_prices.get(resource_id)
        if rate is None:
            unpriced.append(f"{i['what']}, ID {resource_id}, has no price; a person must give its price per hour in the coordinator's configuration")
            continue
        since = _when(i["charged_until"] or i["created"])
        until = max(since, _when(i["gone_at"]) if i["gone_at"] else now)
        hours, old = Fraction((until - since) // dt.timedelta(microseconds=1), 3600 * 10**6), cost.money(i["cost_usd"])
        total = cost.money(cost.round_up(old + hours * cost.money(rate), 9))
        add += cost.money(cost.round_up(total)) - cost.money(cost.round_up(old))
        documents[path] = {**i, "charged_until": until.isoformat(), "cost_usd": format(cost.round_up(total, 9), "f")}
        if not i["gone_at"]:
            still.append(resource_id)
            going += cost.money(rate)
    documents[OPEN] = {"resources": still}
    return add, going, documents, tuple(unpriced)


# ---------------------------------------------------------------- the bill

@dataclass(frozen=True)
class Bill:
    """What Google's billing export shows of this project since its budget was opened. All of it before credits, because the trial's credit
    would make every cost 0. `jobs` is {job_id: the cost of the rows with that label}."""
    total: str
    jobs: Mapping[str, str]
    read_at: dt.datetime


def compare(store: Store, bill: Bill, settings: Settings) -> tuple[str, bool]:
    """(the remainder, whether a person has to look at it). The project-level check (A-062, A-104): what the bill shows and nothing here holds is
    charged to the allowance, as one amount that each check sets anew. Taken off are, each once:
      - a closed job's cost, as it was settled, but for the part billed to strathe-store, which isn't in this bill;
      - an open job's rows. They can hold a disk that it left behind, so what was charged for that isn't taken off again. And never more than
        is held for them, which is its W and those charges;
      - what was charged for any other resource that nothing accounted for.
    So nothing is taken off that isn't held, and what is held, with the overhead line and the remainder, is never less than the bill. The
    reservations, the incidents and the budget are read in one transaction, and the reservation decides which case it is."""
    total = cost.money(bill.total, "the bill's total")
    rows = {job_id: cost.money(x, "the bill's rows of a job") for job_id, x in bill.jobs.items()}
    if bill.read_at.tzinfo is None:
        raise ValueError("the bill's time must have a time zone")

    def change(tx):
        b, off = _budget(tx), cost.money(settings.overhead)
        open_jobs: dict[str, Fraction] = {}
        if b["bill_read_at"] and bill.read_at < _when(b["bill_read_at"]):
            raise OldBill(f"this bill was read at {bill.read_at.isoformat()}, and a newer one, of {b['bill_read_at']}, counts already")
        for r in tx.list("reservations").values():
            if r["state"] == RECONCILED:
                off += cost.money(r["in_project_usd"])
            elif r["state"] != RELEASED:
                open_jobs[r["job_id"]] = cost.money(r["w"])
        for i in tx.list("incidents").values():
            if i.get("job_id") is not None:             # None: nobody said, or it is a job without a reservation, which is never charged
                charged = cost.money(cost.round_up(cost.money(i["cost_usd"])))
                if i["job_id"] in open_jobs:
                    open_jobs[i["job_id"]] += charged
                else:
                    off += charged
        off += sum(min(rows.get(job_id, Fraction(0)), held) for job_id, held in open_jobs.items())
        remainder = cost.round_up(max(Fraction(0), total - off))
        look = cost.money(remainder) > min(LOOK_USD, total * LOOK_SHARE)
        tx.set(BUDGET, {**b, "remainder": str(remainder), "look": look, "bill_read_at": bill.read_at.isoformat()})
        return str(remainder), look
    return store.run(change)


# ---------------------------------------------------------------- the VMs that a job had

def record_vms(store: Store, reservation_id: str, listed: dict, now: dt.datetime) -> None:
    """Keep the job's VMs that Google lists at `now`, and those that it doesn't list any more. `listed` is {Google's ID: {"type", "disks",
    "created", "usd_per_hour"}}, where the price is None if the table has none. `seen` is when it was last there. A dearer VM than before
    replaces the old one, a cheaper one doesn't. One document holds them all: at Firestore's limit of 1 MiB, some 3,000 VMs. Beyond
    that the write fails, and the watchdog reports it."""
    path = f"vms/{reservation_id}"

    def change(tx):
        known = tx.get(path) or {}
        new = dict(known)
        for vm_id, vm in listed.items():
            old = known.get(_google_id(vm_id))
            if old and old["created"] != vm["created"]:
                raise Broken(f"VM {vm_id} was created at {old['created']}, and now Google says at {vm['created']}")
            if old and (vm["usd_per_hour"] is None or old["usd_per_hour"] and cost.money(vm["usd_per_hour"]) <= cost.money(old["usd_per_hour"])):
                vm = old
            new[vm_id] = {**vm, "seen": (max(now, _when(old["seen"])) if old else now).isoformat()}
        if new != known:
            tx.set(path, new)
    store.run(change)


# ---------------------------------------------------------------- cancellations

def record_cancellation(tx: Transaction, reservation_id: str, name: str, uid: str, reason: str, crossed: dt.datetime,
                        asked_at: dt.datetime | None = None) -> bool:
    """Save why this job of the reservation is cancelled, unless there is a record already: the first reason stays. False if there is none
    and the reservation is closed. Then its record in the bucket can't name the cancellation any more, so nothing is written (A-102 d)."""
    path, r = f"cancellations/{uid}", _reservation(tx, reservation_id)
    if tx.get(path) is not None:
        return True
    if r["state"] == RECONCILED:
        return False
    tx.set(path, {"job": name, "uid": uid, "reason": reason, "crossed": crossed.isoformat(), "asked_at": asked_at and asked_at.isoformat(),
                  "accepted_at": None})
    return True


def not_ours(state: str, r: dict, now: dt.datetime) -> dict:
    """The reason and time for a job that is stopping or has been cancelled although nobody saved why."""
    return {"reason": f"not asked for by the watchdog; first seen as {state}", "crossed": min(now, _when(r["deadline"]))}


# ---------------------------------------------------------------- the coordinator

def _heartbeat(tx: Transaction) -> str | None:
    """Why no job may start now, or None. Both times are the server's: the watchdog has it written, and this is of the same read. So one
    from the future can only be a broken record (A-103)."""
    beat, now = tx.get(HEARTBEAT) or {}, tx.time()
    try:
        at = _when(beat["at"])
        age = now - at
    except (KeyError, TypeError, ValueError):
        return "the watchdog's heartbeat is missing or malformed"
    if age < dt.timedelta(0):
        return f"the watchdog's heartbeat, {at.isoformat()}, is from the future"
    return f"the watchdog's last heartbeat was at {at.isoformat()}, more than 15 minutes ago" if age > STALE else None


def _approved(approval) -> bool:
    return (isinstance(approval, dict) and set(approval) == {"approver", "time", "build_id"} and all(isinstance(v, str) and v for v in approval.values())
            and re.fullmatch(r"[A-Za-z0-9-]{1,64}", approval["build_id"]) is not None)       # it names a document


def reserve(store: Store, job: dict, prices, keep, l_watch_s: int, settings: Settings, clock, approval: dict | None = None) -> Answer:
    """Reserve W and a slot for a definition that has passed jobs/schema/validate.py, or say why not. A refusal writes nothing.

    `approval` is the record of a person's approval: approver, time and build_id. That it is genuine is the caller's to check. It counts for
    one reservation, ever: also if that one is given back (A-101).
    A job_id has one live reservation at most, because its results folder is written once. So a caller that lost the answer of the
    commit can ask again without reserving twice. Once a create request was sent for it, it is never used again, even after a release:
    that request may still arrive, and the folder may hold its files."""
    job_id = job["labels"]["job_id"]
    if not (isinstance(job_id, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", job_id)):    # job.schema.json's rule: it names a document
        return Answer(None, ("labels.job_id is malformed",))
    try:
        sha256 = definition_sha256(job)
    except (TypeError, ValueError) as why:
        return Answer(None, (f"the definition can't be written as JSON: {why}",))

    def change(tx):
        b, now = _budget(tx), _time(clock)
        earlier = tx.get(f"jobs/{job_id}")
        if earlier:
            e = _reservation(tx, earlier["reservation_id"])
            if e["state"] != RELEASED or e["create_requests"]:
                return Answer(None, (f"job_id {job_id} already has the reservation {earlier['reservation_id']}, {e['state']}",))
        if silent := _heartbeat(tx):
            return Answer(None, (silent,))
        if settings.project == STUDIES and b["look"] and cost.money(b["remainder"]) > cost.money(settings.explained):
            return Answer(None, (f"${b['remainder']} of the bill belongs to no job; a person must find out why, and say so in the coordinator's configuration",))
        used = tx.get(f"approvals/{approval['build_id']}") if approval is not None and _approved(approval) else None
        if approval is not None and used:
            return Answer(None, (f"the approval of build {approval['build_id']} was used already, by the reservation {used['reservation_id']}",))
        add, going, documents, unpriced = _charges(tx, settings, now)
        if unpriced:
            return Answer(None, unpriced)
        committed = str(cost.round_up(cost.money(b["committed"]) + add))
        wall = job.get("max_wall_clock")                # if it isn't a whole number, decide() refuses the job
        life = cost.money(cost.round_up(Fraction(wall + l_watch_s, cost.HOUR) * going)) if type(wall) is int and wall > 0 else Fraction(0)
        others = sum((cost.money(x) for x in (committed, b["remainder"], settings.overhead)), life)
        d = cost.decide(job, prices, keep, l_watch_s, cost.Budget(
            settings.allowance, settings.contingency, str(cost.round_up(others)), settings.approval_threshold, settings.max_concurrent_jobs,
            len(b["holders"])), settings.project, now)
        if not d.admitted:
            return Answer(None, d.reasons)
        # Over the cost threshold, or because the definition says so, as it must for partner data whatever the cost
        if (d.needs_approval or job.get("approval") != "none" or approval is not None) and not _approved(approval):
            return Answer(None, ("it needs a person's approval and has no complete approval record",))
        free = [x for x in settings.runners if x not in b["runners"]]
        if not free:
            return Answer(None, ("every runner account is still leased",))
        new = secrets.token_hex(16)
        if tx.get(_path(new)) is not None:
            raise Broken("a new reservation ID exists already")
        w, incidents = str(d.worst_case.total), str(cost.round_up(life))
        tx.set(BUDGET, {**b, "committed": _swap({**b, "committed": committed}, "0.00", _held({"w": w, "incidents_usd": incidents})), "holders": [*b["holders"], new],
                        "runners": {**b["runners"], free[0]: new}})
        for path, document in documents.items():
            tx.set(path, document)
        tx.set(f"jobs/{job_id}", {"reservation_id": new})
        if approval is not None:
            tx.set(f"approvals/{approval['build_id']}", {"reservation_id": new})
        # The deadline counts from here, a little before the submission: the job can only live shorter than W assumes.
        tx.set(_path(new), {
            "state": RESERVED, "job_id": job_id, "e": str(d.expected.total), "w": w, "incidents_usd": incidents, "l_watch_s": l_watch_s, "approval": approval,
            "reserved_at": now.isoformat(), "lease_expires": (now + LEASE).isoformat(),
            "deadline": (now + dt.timedelta(seconds=job["max_wall_clock"])).isoformat(),
            "create_requests": 0, "uid": None, "absent_since": None,
            # The job's facts (A-101): render.py refuses another definition, and the watchdog works out the accrued cost from them
            "definition_sha256": sha256, **{k: job[k] for k in ("machine", "disks", "vm_overhead", "max_cost_usd_hard")},
            "runner": free[0], "token_expires": None, "runner_returned_at": None,
            "job_ended_at": None, "job_gone_at": None, "fin_requests": 0, "fin_uid": None, "fin_ended_at": None, "fin_gone_at": None,
            "no_finalization": False})
        return Answer(new)
    return store.run(change)


def give_back(store: Store, reservation_id: str, why: str) -> str:
    """Release a reservation that no create request was ever sent for, because the job can't be created after all. Otherwise it changes
    nothing: only Batch can say then that there is no job. Returns the state."""
    def change(tx):
        r = _reservation(tx, reservation_id)
        if r["state"] != RESERVED or r["create_requests"]:
            return r["state"]
        return _release(tx, reservation_id, r, why, True, tx.time())
    return store.run(change)


def _request(d: dict, reservation_id: str, r: dict, settings: Settings, prices, keep, finalization: bool = False) -> dict:
    """The create request, from the definition and the reservation as it is in the store. Nobody can hand a finished one in. Raises cost.Refused."""
    from services.coordinator import render             # here, because it needs this module's names
    at = render.Place(settings.project, r["runner"], settings.network, settings.subnetwork, settings.address)
    return render.batch_request(d, reservation_id, r, at, prices, keep, finalization)


def submit(store: Store, batch: Batch, reservation_id: str, d: dict, settings: Settings, prices, keep, clock) -> str:
    """Create the job of the reservation with this definition, and save its UID. Returns the reservation's state. Safe to repeat: the name is
    fixed, so there is never a second job. RESERVED means that the outcome is unknown; repeat it within the lease, or leave it to recover().
    Raises cost.Refused, before anything is sent or written, if the definition isn't the reserved one or can't be rendered."""
    r = store.run(lambda tx: _reservation(tx, reservation_id))
    if r["state"] != RESERVED or _time(clock) >= _when(r["lease_expires"]):
        return r["state"]
    spec = _request(d, reservation_id, r, settings, prices, keep)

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
        return _release(tx, reservation_id, r, "Batch refused the job", True, _time(clock))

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


def rule_out_finalization(store: Store, reservation_id: str) -> bool:
    """Say that no finalization of this job can start any more, because one would only refuse it: a task isn't committed. From then on
    NO_MANIFEST.json may be written, and the slot is free (A-101). False if it is too early for that, or if a finalization was asked for: that
    one may be running, and follow() settles it."""
    def change(tx):
        r = _reservation(tx, reservation_id)
        if r["no_finalization"]:
            return True
        if r["state"] != SUBMITTED or r["job_gone_at"] is None or r["fin_requests"]:
            return False
        b = _budget(tx)
        tx.set(BUDGET, {**b, "holders": _without(b, reservation_id)})
        tx.set(_path(reservation_id), {**r, "state": ENDED, "no_finalization": True})
        return True
    return store.run(change)


def start_finalization(store: Store, batch: Batch, reservation_id: str, d: dict, settings: Settings, prices, keep, clock) -> str:
    """Create fin-<id>, the job that writes the manifest (A-101). Safe to repeat, as submit() is. STARTED, or why not: NOT YET until the
    watchdog has recorded that the first job's VMs and disks are gone, TOO LATE from the deadline on, REFUSED by Batch, or UNKNOWN.
    Raises cost.Refused, before anything is sent or written, if the definition isn't the reserved one or can't be rendered."""
    name = finalization_name(reservation_id)

    def look(r):
        if r["fin_uid"]:
            return "STARTED"
        if r["state"] != SUBMITTED or r["job_gone_at"] is None:
            return "TOO LATE" if r["state"] in (ENDED, RECONCILED, RELEASED) else "NOT YET"
        return "TOO LATE" if _time(clock) >= _when(r["deadline"]) else None

    def begin(tx):
        r = _reservation(tx, reservation_id)
        if answer := look(r):
            return answer
        tx.set(_path(reservation_id), {**r, "fin_requests": r["fin_requests"] + 1})

    r = store.run(lambda tx: _reservation(tx, reservation_id))
    if answer := look(r):
        return answer
    spec = _request(d, reservation_id, r, settings, prices, keep, True)
    if answer := store.run(begin):
        return answer
    try:
        uid = batch.create(name, spec)
    except Rejected:
        return "REFUSED"
    except Unavailable:
        return "UNKNOWN"
    except AlreadyExists:
        try:
            found = batch.get(name)
        except Unavailable:
            return "UNKNOWN"
        if found is None:
            return "UNKNOWN"
        uid = found.uid
    return "STARTED" if _save_finalization(store, reservation_id, uid) else "TOO LATE"


def _save_finalization(store: Store, reservation_id: str, uid: str) -> bool:
    """False if the reservation has ended without one meanwhile. Then cancel_unregistered() stops the job."""
    def change(tx):
        r = _reservation(tx, reservation_id)
        if r["fin_uid"] not in (None, uid):
            raise Broken(f"reservation {reservation_id} has another finalization's UID")
        if r["fin_uid"] is None and not r["no_finalization"]:
            tx.set(_path(reservation_id), {**r, "fin_uid": uid})
        return not r["no_finalization"]
    return store.run(change)


def grant_token(store: Store, reservation_id: str, runner: str, settings: Settings, clock) -> bool:
    """Whether the job may get a storage token now. It must be asked before the token is made, and the token must live at most TOKEN_LIFE.
    Its end is saved first, with the time that making it may take, so that the account isn't leased again while it is valid (A-067)."""
    def change(tx):
        r, now = _reservation(tx, reservation_id), _time(clock)
        first = r["create_requests"] > 0 and r["job_ended_at"] is None  # its UID may not be saved yet
        second = r["fin_requests"] > 0 and r["fin_ended_at"] is None
        if r["runner"] != runner or r["state"] not in (RESERVED, RECOVERING, SUBMITTED) or not (first or second) or now >= _when(r["deadline"]):
            return False
        tx.set(_path(reservation_id), {**r, "token_expires": (now + settings.request_timeout + TOKEN_LIFE).isoformat()})
        return True
    return store.run(change)


# ---------------------------------------------------------------- recovery, on every run of the watchdog

def _each(ids, step) -> dict:
    """{ID: what came of it}. One that is busy or broken doesn't keep the others waiting."""
    out = {}
    for x in ids:
        try:
            out[x] = step(x)
        except Contention:
            out[x] = "busy"
        except Exception as e:
            out[x] = f"broken: {type(e).__name__}: {e}"
    return out


def _holders(store: Store) -> list:
    return store.run(lambda tx: _budget(tx)["holders"])


def _leased(store: Store) -> list:
    """Every reservation with a runner account: those with a slot, and some without."""
    return store.run(lambda tx: list(_budget(tx)["runners"].values()))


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
            return _release(tx, reservation_id, r, "two confirmed absences", r["create_requests"] == 0, answered)
        return store.run(absent)
    return _each(_holders(store), one)


def follow(store: Store, batch: Batch, settings: Settings, remaining: Callable[[], set], clock) -> dict:
    """Follow each job, and its finalization, to the end. The slot is free once both have ended, and the runner account once their VMs and
    disks are gone too and the last token has expired. Its W stays committed until reconcile().

    `remaining` lists the project's VMs and disks and gives their job_id labels. It is asked only after Batch has said that a job has
    ended, because until then more could be made. A lookup that fails changes nothing."""
    late = settings.request_timeout                     # how long after its deadline a create request may still arrive

    def update(reservation_id, seen, slot=False, job=None, **new):
        """Writes only if the reservation is as it was seen. `job` is the one that has ended: if Batch shows it as cancelled, there must be a
        record of that, also when somebody else cancelled it and it was over before the watchdog's next run."""
        def change(tx):
            r, b = _reservation(tx, reservation_id), _budget(tx)
            if r != seen:
                return r["state"]
            if job and job.state == "CANCELLED":
                record_cancellation(tx, reservation_id, job.name, job.uid, **not_ours(job.state, r, _time(clock)))
            if slot:
                tx.set(BUDGET, {**b, "holders": _without(b, reservation_id)})
            tx.set(_path(reservation_id), {**r, **new})
            return new.get("state", r["state"])
        return store.run(change)

    def ask(reservation_id):
        r, now = store.run(lambda tx: _reservation(tx, reservation_id)), _time(clock)
        over = now > _when(r["deadline"]) + late
        try:
            if r["state"] == RELEASED:                  # its request was never answered: does its job run after all?
                if not over:
                    return "released; its runner account waits"         # after its deadline, a job that still appears ends itself at once
                found = batch.get(job_name(reservation_id))
                return "job running after its release" if found and found.state not in FINAL else RELEASED
            if r["state"] != SUBMITTED or r["job_ended_at"] and not r["job_gone_at"]:
                return r["state"]
            first = r["job_ended_at"] is None
            found = batch.get(job_name(reservation_id) if first else finalization_name(reservation_id))
        except Unavailable:
            return "lookup failed"
        uid = r["uid"] if first else r["fin_uid"]
        if uid is None:                                 # no finalization is registered
            if found and r["fin_requests"]:
                _save_finalization(store, reservation_id, found.uid)
            elif over and (found is None or found.state in FINAL):      # and none can start any more
                return update(reservation_id, r, slot=True, state=ENDED, no_finalization=True)
            return SUBMITTED
        if found is None or found.uid != uid:
            return "job missing"                        # it did exist, so this isn't an end: a person has to look
        if found.state not in FINAL:
            return SUBMITTED
        if first:
            return update(reservation_id, r, job=found, job_ended_at=now.isoformat(), batch_state=found.state)
        return update(reservation_id, r, slot=True, job=found, state=ENDED, fin_ended_at=now.isoformat(), fin_batch_state=found.state)

    def waits(r):
        """Whether this reservation's next step depends on what is left of its VMs and disks."""
        return r["job_ended_at"] and not r["job_gone_at"] or r["state"] in (ENDED, RECONCILED, RELEASED)

    out = _each(_leased(store), ask)
    seen = _each([x for x, answer in out.items() if answer in (SUBMITTED, ENDED, RECONCILED, RELEASED)],
                 lambda x: store.run(lambda tx: _reservation(tx, x)))
    seen = {x: r for x, r in seen.items() if isinstance(r, dict) and waits(r)}
    if not seen:
        return out
    try:
        left = remaining()
    except Exception:
        return out | dict.fromkeys(seen, "lookup failed")
    now = _time(clock)

    def gone(reservation_id):
        def change(tx):
            r, b = _reservation(tx, reservation_id), _budget(tx)
            # The account may be back already: another run of the watchdog was faster, and this one read the reservation after it.
            if r != seen[reservation_id] or r["job_id"] in left or r["runner_returned_at"]:
                return r["state"]
            new = dict(r)
            for job in ("job", "fin"):
                if r[f"{job}_ended_at"] and not r[f"{job}_gone_at"]:
                    new[f"{job}_gone_at"] = now.isoformat()
            if r["state"] != SUBMITTED and not (r["token_expires"] and now <= _when(r["token_expires"])):
                new["runner_returned_at"] = now.isoformat()
                tx.set(BUDGET, {**b, "runners": _without_runner(b, reservation_id, r)})
            if new != r:
                tx.set(_path(reservation_id), new)
            return r["state"]
        return store.run(change)
    return out | _each(seen, gone)


def reconcile(store: Store, reservation_id: str, actual_usd: str, record: str, named: tuple = (), in_project_usd: str = "0.00",
              read_at: dt.datetime | None = None, settled: bool = False) -> bool:
    """Replace W by the job's actual cost, and so close the reservation. True if the cost was above W: then the bound is wrong, which is a
    defect (section 12). `record` is the file that says how the job ended; that it is in the bucket is the caller's to check.
    `named` holds the UIDs of the jobs whose cancellation the manifest names. With any other cancellation of the job or of its finalization,
    the manifest doesn't close the reservation: a NO_MANIFEST.json must say that it was cancelled (A-102 d).
    `in_project_usd` is the part of the cost that this project is billed for, so all but the archive's copy, and `read_at` is when the bill was
    read. compare() takes that part off. If it isn't given, the job's cost is charged twice, which is the safe side.
    The bill must be at least as new as the last one that compare() used, or this raises OldBill: that check took off what its bill shows of
    the job, and an older one can show less, so too little would be held until the next check.
    `settled` says that this cost is in ledger/actual/ already, where it can't change. Then an older bill is taken, and the remainder grows by W
    until the next check: that is the most that the last one can have taken off for the job, beside what was charged for its left resources."""
    if record not in RECORDS:
        raise ValueError("a reservation is closed only once its job has a manifest.json or a NO_MANIFEST.json")
    actual, inside = (str(cost.round_up(cost.money(x, name))) for x, name in ((actual_usd, "actual_usd"), (in_project_usd, "in_project_usd")))
    if cost.money(inside) > cost.money(actual):
        raise ValueError("the part of the cost that this project is billed for is above the whole")
    if read_at is None and cost.money(inside) > 0 or read_at and read_at.tzinfo is None:
        raise ValueError("a cost from the bill needs the time when the bill was read, with a time zone")

    def change(tx):
        r = _reservation(tx, reservation_id)
        above = cost.money(actual) > cost.money(r["w"])
        if r["state"] == RECONCILED and (r["actual"], r["record"]) == (actual, record):
            return above
        if r["state"] != ENDED:
            raise Broken(f"reservation {reservation_id} is {r['state']}, so its cost can't be settled")
        if record == "NO_MANIFEST.json" and not all_gone(r):
            raise Broken(f"reservation {reservation_id}: something may still run, so it is too early to say that there is no manifest")
        cancelled = [x for x in (r["uid"], r["fin_uid"]) if x and tx.get(f"cancellations/{x}") is not None]
        if record == "manifest.json" and not set(cancelled) <= set(named):
            raise Broken(f"reservation {reservation_id}: its manifest doesn't name a cancellation, so it needs a NO_MANIFEST.json")
        b = _budget(tx)
        older = b["bill_read_at"] and (read_at is None or read_at < _when(b["bill_read_at"]))
        if older and not settled:
            raise OldBill(f"reservation {reservation_id}: its cost must come from a bill read at {b['bill_read_at']} or later")
        b = {**b, "remainder": str(cost.round_up(cost.money(b["remainder"]) + cost.money(r["w"])))} if older else {**b, "bill_read_at": read_at and read_at.isoformat()}
        tx.set(BUDGET, {**b, "committed": _swap(b, _held(r), actual)})
        tx.set(_path(reservation_id), {**r, "state": RECONCILED, "actual": actual, "in_project_usd": inside, "above_w": above, "record": record})
        return above
    return store.run(change)


def all_gone(r: dict) -> bool:
    """Whether every VM and disk of the job is gone and no finalization can start any more. Only then may NO_MANIFEST.json be written."""
    return bool(r["fin_gone_at"] or r["no_finalization"] and r["job_gone_at"])


def accounted_until(r: dict) -> dt.datetime | None:
    """Until when W pays for the reservation's VMs and disks: L_watch after its deadline, or after the end of its job if that is earlier."""
    if r["state"] == RELEASED:
        return None
    ended = r["fin_ended_at"] if r["fin_requests"] else r["job_ended_at"]
    return min(_when(x) for x in (r["deadline"], ended) if x) + dt.timedelta(seconds=r["l_watch_s"])


def owner(tx: Transaction, job: Job) -> tuple[str, dict] | None:
    """(ID, reservation) that this Batch job belongs to, or None if it is unregistered."""
    m = re.fullmatch(r"(rsv|fin)-([0-9a-f]{32})", job.name)
    if m is None:
        return None
    r = tx.get(_path(m[2]))
    if r is None or r["state"] == RELEASED:
        return None
    if m[1] == "rsv":
        return (m[2], r) if r["uid"] in (None, job.uid) else None
    started = r["job_gone_at"] and r["fin_requests"] and not r["no_finalization"]
    return (m[2], r) if started and r["fin_uid"] in (None, job.uid) else None


def cancel_unregistered(store: Store, batch: Batch) -> dict:
    """{job name: what came of it} for every job without a live reservation: an incident is recorded, and the job is cancelled, unless
    it has ended or is stopping already. It is no resource without a price: what it costs is found in the bill, by the weekly check (A-101)."""
    out = {}
    for job in batch.jobs():                            # listed first: a job exists only after its reservation
        def judge(tx):
            if owner(tx, job):
                return False
            path, m = f"incidents/{job.uid}", re.fullmatch(r"(?:rsv|fin)-([0-9a-f]{32})", job.name)
            r, known = tx.get(_path(m[1])) if m else None, tx.get(path)
            if known is None:
                tx.set(path, {"kind": "a job without a live reservation", "job": job.name, "uid": job.uid,
                              "reservation_state": r and r["state"]})
            return True
        try:
            if store.run(judge):
                if job.state not in FINAL | STOPPING:
                    batch.cancel(job.name)
                out[job.name] = "ended" if job.state in FINAL else "stopping" if job.state in STOPPING else "cancelled"
        except Exception as e:                          # whatever it is, the other jobs must still be cancelled
            out[job.name] = f"not cancelled: {type(e).__name__}"      # it is still listed at the next run
    return out
