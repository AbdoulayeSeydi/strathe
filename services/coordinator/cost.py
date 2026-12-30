"""What a job costs, and whether its cost may be admitted (plan section 2c, point 5 and the two inequalities of point 8; P-0.4).

Pure functions: no network, no clock, no reservation. The coordinator (T0-11) calls them inside its transaction.

  E      expected cost, a forecast: (task_count + 1, for the finalization) x (pilot runtime x 1.5 + boot) x hourly price x (1 + vm_overhead), storage and egress
  W      worst case, which is reserved: every resource the job can create, over the deadline plus the watchdog's latency L_watch
         and the archive's cloud copy, which the export makes, reads back and compares (A-102)
  r_max  the most that a project can spend in an hour, because of its CPU quota

Durations are whole seconds, sizes whole bytes, money strings of US dollars such as "2.50". The arithmetic is exact (fractions); an
amount is rounded once, at the end, and always up. Whatever is missing or malformed is refused, never taken as zero."""
from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction

import yaml

from jobs.schema import limits

GIB, HOUR, DAY, HOURS_PER_MONTH = 2**30, 3600, 86400, 730
SAFETY = Fraction(3, 2)                     # on the pilot's runtime
L_WATCH_UNMEASURED = 30 * 60                # until P-0.10 has measured it
L_WATCH_SAMPLES = 20                        # cancellations that P-0.10 needs
CHECKPOINT_DAYS = 30                        # strathe-checkpoints deletes after this
MAX_AGE_DAYS = 30                           # of a price, for T2 and T3 (A-076)
BATCH_MAX = 14 * DAY                        # Batch's own limit on a job
CI = "strathe-ci"
ARCHIVE_DAYS = 365                          # the least that Google charges for Archive storage: https://cloud.google.com/storage/pricing
CRYPT_HEADER, CRYPT_BLOCK, CRYPT_TAG = 32, 65536, 16        # rclone's encryption: https://rclone.org/crypt/#file-formats
ARCHIVE_FIXED = 50                          # requests of each class beside those for each object and folder. A choice, above what was measured

# The unit each kind of price must be in, and its region: the field of the table that names it, or global if Google lists it so
UNITS = {"cpu_": ("vcpu_hour", "region"), "memory_": ("gib_hour", "region"), "disk_": ("gib_month", "region"),
         "storage": ("gib_month", "region"), "class_a": ("thousand", None), "class_b": ("thousand", None),
         "egress": ("gib", None), "logging": ("gib", None),
         "archive_storage": ("gib_month", "archive_region"), "archive_retrieval": ("gib", None),
         "archive_class_a": ("thousand", None), "archive_class_b": ("thousand", None)}


class Refused(Exception):
    """The cost can't be worked out from what was given. The message names the field."""


def _need(ok, why):
    if not ok:
        raise Refused(why)


# ---------------------------------------------------------------- reading numbers

def _get(d, name):
    """d["a"]["b"] for "a.b"."""
    for part in name.split("."):
        _need(isinstance(d, dict) and part in d, f"{name} is missing")
        d = d[part]
    return d


def _whole(d, name, least=0) -> int:
    v = _get(d, name)
    _need(type(v) is int and v >= least, f"{name} must be a whole number, {least} or more")
    return v


def _decimal(v, name) -> Fraction:
    """From a string, so that no binary fraction gets in: 0.1 written as a number isn't 0.1."""
    _need(isinstance(v, str) and re.fullmatch(r"[0-9]+(\.[0-9]+)?", v), f'{name} must be a string such as "2.50"')
    return Fraction(v)


def money(v, name="amount") -> Fraction:
    """A string of US dollars, or a Decimal that this module returned."""
    return _decimal(format(v, "f") if isinstance(v, Decimal) else v, name)


def _from(f, job):
    """What a function of limits.py says about the definition. Those expect one that has passed the schema."""
    try:
        return f(job)
    except (AttributeError, LookupError, TypeError, ValueError, ZeroDivisionError) as e:
        raise Refused(f"the definition hasn't passed the schema: {type(e).__name__}: {e}") from None


def round_up(x: Fraction, places=2) -> Decimal:
    return Decimal(math.ceil(x * 10**places)).scaleb(-places)


# ---------------------------------------------------------------- the price table

class _Yaml(yaml.SafeLoader):
    """Refuses a repeated key, which YAML would settle silently in favour of the last one."""

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(k, deep=True) for k, _ in node.value]
        _need(len(keys) == len(set(keys)), "price table: a key is repeated")
        return super().construct_mapping(node, deep)


@dataclass(frozen=True)
class Prices:
    region: str
    price: dict                             # name -> Fraction, in dollars per unit
    checked: dict                           # name -> date
    machines: dict                          # type -> (series, vcpu, memory_gib)

    def of(self, name) -> Fraction:
        _need(name in self.price, f"price table: no entry for {name}")
        return self.price[name]

    def stale(self, now: dt.datetime) -> str | None:
        """Why the table is too old for a T2 or T3 job, or None. Its age is that of its oldest entry."""
        _need(isinstance(now, dt.datetime) and now.tzinfo is not None, "now must be a time with a time zone")
        today, oldest = now.astimezone(dt.timezone.utc).date(), min(self.checked, key=self.checked.get)
        age = (today - self.checked[oldest]).days
        if max(self.checked.values()) > today + dt.timedelta(days=1):       # one day, for time zones
            return "price table: an entry was checked in the future"
        return f"price table: {oldest} was checked {age} days ago, more than {MAX_AGE_DAYS}" if age > MAX_AGE_DAYS else None


def load_prices(text: str) -> Prices:
    try:
        d = yaml.load(text, Loader=_Yaml)
    except yaml.YAMLError as e:
        raise Refused(f"price table: not readable ({type(e).__name__})") from None
    _need(isinstance(d, dict) and set(d) == {"currency", "region", "archive_region", "prices", "machines"}, "price table: wrong top-level fields")
    _need(d["currency"] == "USD", "price table: currency must be USD")
    for k in ("region", "archive_region"):
        _need(isinstance(d[k], str) and re.fullmatch(r"[a-z]+-[a-z]+[0-9]+", d[k]), f"price table: bad {k}")
    _need(isinstance(d["prices"], dict) and d["prices"] and isinstance(d["machines"], dict), "price table: empty")
    price, checked, machines = {}, {}, {}
    for name, e in d["prices"].items():
        kind = next((k for k in UNITS if re.fullmatch(k + ("[a-z0-9-]+" if k.endswith("_") else ""), str(name))), None)
        _need(kind, f"price table: {name} isn't a known price")
        unit, where = UNITS[kind]
        _need(isinstance(e, dict) and set(e) == {"price", "unit", "region", "sku", "name", "checked"},
              f"price table: {name} must have price, unit, region, sku, name and checked")
        price[name] = _decimal(e["price"], f"price table: {name}")
        _need(price[name] > 0, f"price table: {name} is zero")
        _need(e["unit"] == unit, f"price table: {name} must be per {unit}")
        _need(e["region"] == (d[where] if where else "global"), f"price table: {name} is for another region")
        _need(isinstance(e["sku"], str) and re.fullmatch(r"[0-9A-F]{4}(-[0-9A-F]{4}){2}", e["sku"]), f"price table: {name} has no SKU")
        _need(isinstance(e["name"], str) and e["name"], f"price table: {name} has no SKU name")
        _need(type(e["checked"]) is dt.date, f"price table: {name} has no date")
        checked[name] = e["checked"]
    for kind, m in d["machines"].items():
        _need(isinstance(m, dict) and set(m) == {"series", "vcpu", "memory_gib"}, f"price table: machine {kind} is malformed")
        machines[kind] = (m["series"], _whole(m, "vcpu", 1), _whole(m, "memory_gib", 1))
        _need(f"cpu_{m['series']}" in price and f"memory_{m['series']}" in price, f"price table: machine {kind} has no price")
    return Prices(d["region"], price, checked, machines)


# ---------------------------------------------------------------- prices per hour

def machine_per_hour(kind: str, prices: Prices) -> Fraction:
    """The whole machine, vCPU and memory."""
    _need(kind in prices.machines, f"price table: no entry for machine type {kind}")
    series, vcpu, gib = prices.machines[kind]
    return vcpu * prices.of(f"cpu_{series}") + gib * prices.of(f"memory_{series}")


def disks_per_hour(disks, prices: Prices) -> Fraction:
    """One VM's disks: exactly one boot disk, and at most one new one (A-068)."""
    _need(isinstance(disks, list) and all(isinstance(d, dict) for d in disks), "disks must be a list")
    kinds = sorted(str(d.get("kind")) for d in disks)
    _need(kinds in (["boot"], ["boot", "new"]), "disks must be one boot disk and at most one new disk")
    return sum((Fraction(_whole(d, "size_bytes", 1), GIB) * prices.of(f"disk_{_get(d, 'type')}") for d in disks),
               Fraction(0)) / HOURS_PER_MONTH


def _vm_per_hour(job, prices: Prices) -> tuple[Fraction, Fraction]:
    """(machine, disks). Always the on-demand price, for Spot too: Spot prices move, and preempted work is run again."""
    _need(_get(job, "region") == prices.region, f"region: the price table is for {prices.region}")
    _need(_get(job, "provisioning") in ("STANDARD", "SPOT"), "provisioning must be STANDARD or SPOT")
    _need(_whole(job, "tasks_per_vm") == 1, "tasks_per_vm must be 1")
    kind = _get(job, "machine.type")
    machine = machine_per_hour(kind, prices)
    _, vcpu, gib = prices.machines[kind]
    _need(_whole(job, "machine.vcpu") == vcpu and _whole(job, "machine.memory_bytes") == gib * GIB,
          f"machine: vcpu or memory_bytes isn't that of {kind}")
    return machine, disks_per_hour(_get(job, "disks"), prices)


def _gib_months(size: int, days: int) -> Fraction:
    return Fraction(size, GIB) * Fraction(days * 24, HOURS_PER_MONTH)


# ---------------------------------------------------------------- E, W and r_max

@dataclass(frozen=True)
class Storage:
    """How long the job's data are kept. These are the buckets' settings, not the job's."""
    results_days: int
    checkpoint_soft_delete_days: int        # 0 while soft delete is off on strathe-checkpoints

    def __post_init__(self):
        _whole(vars(self), "results_days", 1)
        _whole(vars(self), "checkpoint_soft_delete_days")


@dataclass(frozen=True)
class Cost:
    total: Decimal                          # rounded up to the cent
    terms: dict = field(default_factory=dict)       # name -> dollars, each rounded up to a millionth, for the record


def _cost(terms: dict) -> Cost:
    return Cost(round_up(sum(terms.values(), Fraction(0))), {k: round_up(v, 6) for k, v in terms.items()})


def _kept(job, prices, keep: Storage) -> dict:
    out, points = _whole(job, "max_output_bytes"), _whole(job, "max_checkpoint_bytes")
    return {"results": _gib_months(out, keep.results_days) * prices.of("storage"),
            "checkpoints": _gib_months(points, CHECKPOINT_DAYS + keep.checkpoint_soft_delete_days) * prices.of("storage"),
            "export": Fraction(out, GIB) * prices.of("egress")}


def archive_copy(size_bytes: int, objects: int, folders: int, prices: Prices) -> dict:
    """The archive's cloud copy of a job's folder: written, read back once and compared (A-102). W gives it the job's limits, and the actual
    cost what the job really holds. Every copy counts as encrypted, which only the restricted ones are: that adds 1 byte in 4,096, and 32
    for each object.

    The requests are those of scripts/archive_pull.py with rclone v1.74.3, counted against a stand-in for Cloud Storage's API on 29 Dec 2026
    (platform log). Class A: an object is written once, a folder is listed at most three times, and there are five listings with 1,000 objects
    a page. A folder's own listing has 1,000 entries a page too, so with k entries it takes at most 1 + k/1,000 pages, and all entries
    together are the objects and the folders. Class B: an object is read once whole and once in part. A listing's pages for other jobs' objects, and tries that fail, aren't here."""
    n, size = (_whole({"n": x}, "n") for x in (objects, size_bytes))
    stored = size + n * (CRYPT_HEADER + CRYPT_TAG) + math.ceil(Fraction(size * CRYPT_TAG, CRYPT_BLOCK))     # of n files, each with a last block
    read = Fraction(stored + n * CRYPT_HEADER, GIB)                                                         # the comparison reads each header again
    f = _whole({"folders": folders}, "folders")
    class_a = n + 3 * (f + math.ceil(Fraction(n + f, limits.PAGE))) + 5 * math.ceil(Fraction(n, limits.PAGE)) + ARCHIVE_FIXED
    class_b = 2 * n + ARCHIVE_FIXED
    return {"archive_egress": read * prices.of("egress"), "archive_retrieval": read * prices.of("archive_retrieval"),
            "archive_storage": _gib_months(stored, ARCHIVE_DAYS) * prices.of("archive_storage"),
            "archive_requests": Fraction(class_a, 1000) * prices.of("archive_class_a") + Fraction(class_b, 1000) * prices.of("archive_class_b")}


def expected_cost(job: dict, prices: Prices, keep: Storage) -> Cost:
    """E. Storage and egress use the job's upper bounds, because the definition holds no expected sizes. The finalization counts as one more
    task (A-101). The archive's cloud copy is in W only, as the plan has it."""
    machine, disks = _vm_per_hour(job, prices)
    seconds = _whole(job, "resource_gate.runtime_per_task", 1) * SAFETY + _whole(job, "boot_allowance")
    hours = (_whole(job, "task_count", 1) + 1) * seconds / HOUR * (1 + _decimal(_get(job, "vm_overhead"), "vm_overhead"))
    return _cost({"vms": hours * machine, "disks": hours * disks, **_kept(job, prices, keep)})


def l_watch(observed=()) -> int:
    """Seconds from a deadline until the job's last VM and disk are gone: 1.5 x the slowest of P-0.10's cancellations. With fewer
    than 20 it isn't measured yet, so it is at least 30 minutes."""
    _need(all(type(s) is int and s > 0 for s in observed), "observed cancellations must be whole seconds")
    slowest = math.ceil(max(observed, default=0) * SAFETY)
    return slowest if len(observed) >= L_WATCH_SAMPLES else max(slowest, L_WATCH_UNMEASURED)


def _n_vm(job) -> int:
    """How many VMs can exist at once (A-062)."""
    return min(_whole(job, "task_count", 1), _whole(job, "parallelism", 1))


def worst_case_cost(job: dict, prices: Prices, keep: Storage, l_watch_s: int) -> Cost:
    """W. An upper bound on the job's charges, provided the watchdog cancels it within L_watch. No term is left out: the job can
    create nothing else, and its VMs have no route to the internet."""
    _need(type(l_watch_s) is int and l_watch_s > 0, "L_watch must be whole seconds, above 0")
    machine, disks = _vm_per_hour(job, prices)
    hours = _n_vm(job) * Fraction(_whole(job, "max_wall_clock", 1) + l_watch_s, HOUR)
    class_a, class_b, objects = (_whole(job, k) for k in ("max_class_a_ops", "max_class_b_ops", "max_objects"))
    return _cost({
        "vms": hours * machine, "disks": hours * disks,
        "logging": Fraction(_whole(job, "max_log_bytes"), GIB) * prices.of("logging"),
        "requests": Fraction(class_a, 1000) * prices.of("class_a") + Fraction(class_b, 1000) * prices.of("class_b"),
        "export_reads": Fraction(objects, 1000) * prices.of("class_b"),      # one read of each object
        **_kept(job, prices, keep), **archive_copy(_whole(job, "max_output_bytes"), objects, _from(limits.folders, job), prices)})


def accrued_by_the_deadline(job: dict, prices: Prices) -> Fraction:
    """The most that the watchdog can count for a job that keeps to N_vm VMs, before its deadline: with the overhead, unlike W (A-102)."""
    machine, disks = _vm_per_hour(job, prices)
    overhead = 1 + _decimal(_get(job, "vm_overhead"), "vm_overhead")
    return _n_vm(job) * Fraction(_whole(job, "max_wall_clock", 1), HOUR) * (machine + disks) * overhead


def r_max(quota_vcpus: int, approved, disks, prices: Prices) -> Decimal:
    """Dollars per hour, rounded up: the most that the regional CPU quota lets a project spend on VMs that each have `disks`. It is
    the highest rate over the approved machine types, because rounding down to whole VMs can favour a smaller machine."""
    _need(type(quota_vcpus) is int and quota_vcpus > 0, "the quota must be a whole number of vCPUs, above 0")
    _need(approved, "no approved machine type")
    each = {kind: machine_per_hour(kind, prices) + disks_per_hour(disks, prices) for kind in approved}
    rate = max(quota_vcpus // prices.machines[kind][1] * per_vm for kind, per_vm in each.items())
    _need(rate > 0, "no approved machine type fits in the quota")
    return round_up(rate, 6)


def contingency(rate: Decimal, response_s: int) -> Decimal:
    """What is held back for a watchdog outage: r_max for as long as it may take you to answer, at most Batch's 14 days."""
    _need(type(response_s) is int and response_s > 0, "the response time must be whole seconds, above 0")
    return round_up(money(rate, "r_max") * Fraction(min(response_s, BATCH_MAX), HOUR))


# ---------------------------------------------------------------- the decision

@dataclass(frozen=True)
class Budget:
    """What the coordinator reads in its transaction. Money as strings or Decimals."""
    allowance: str
    contingency: str
    committed: str
    approval_threshold: str
    max_concurrent_jobs: int
    slots_in_use: int                       # running and reserved


@dataclass(frozen=True)
class Decision:
    admitted: bool
    reasons: tuple                          # every reason to refuse, not only the first
    needs_approval: bool = False            # over the threshold: a person must have approved it
    expected: Cost | None = None
    worst_case: Cost | None = None


def refusals(job: dict, prices: Prices, keep: Storage, l_watch_s: int, now: dt.datetime) -> tuple[tuple, Cost | None, Cost | None]:
    """Every reason to refuse a definition by its own numbers, whatever the budget holds: the shares of its limits, the age of the prices, and
    its three ceilings. Also E and W; both are None if something is missing or malformed, and then that is the only reason."""
    try:
        tier = _get(job, "tier")
        _need(tier in ("T1", "T2", "T3"), "tier must be T1, T2 or T3")
        e, w = expected_cost(job, prices, keep), worst_case_cost(job, prices, keep, l_watch_s)
        soft, hard = (money(_get(job, k), k) for k in ("max_estimated_cost_usd", "max_cost_usd_hard"))
        accrued, old, shares = accrued_by_the_deadline(job, prices), prices.stale(now), _from(limits.errors, job)
    except Refused as why:
        return (str(why),), None, None
    least = Decimal(math.floor(accrued * 100) + 1).scaleb(-2)               # the first whole cent above it
    checks = [
        (old and tier != "T1", old),
        (money(e.total) > soft, f"E ${e.total} is above max_estimated_cost_usd ${round_up(soft)}"),
        (money(w.total) > hard, f"W ${w.total} is above max_cost_usd_hard ${round_up(hard)}"),
        (hard <= accrued, f"max_cost_usd_hard ${round_up(hard)} can be reached before the deadline, so it must be at least ${least}")]
    return (*shares, *(why for bad, why in checks if bad)), e, w


def decide(job: dict, prices: Prices, keep: Storage, l_watch_s: int, budget: Budget, project: str, now: dt.datetime) -> Decision:
    """The refusals of P-0.4 that need only numbers: refusals(), and the budget's. `admitted` with `needs_approval` isn't a yes yet: the coordinator checks the
    approval. The reservation itself must be made in the transaction that read `budget`."""
    own, e, w = refusals(job, prices, keep, l_watch_s, now)
    if w is None:
        return Decision(False, own)
    try:
        b = {k: money(getattr(budget, k), k) for k in ("allowance", "contingency", "committed", "approval_threshold")}
        slots, used = _whole(vars(budget), "max_concurrent_jobs", 1), _whole(vars(budget), "slots_in_use")
    except Refused as why:
        return Decision(False, (str(why),))
    total = b["committed"] + b["contingency"] + money(w.total)
    over = max(money(e.total), money(w.total)) > b["approval_threshold"]
    checks = [
        (total > b["allowance"],
         f"committed, contingency and W come to ${round_up(total)}, above the allowance ${round_up(b['allowance'])}"),
        (used >= slots, f"{used} of {slots} job slots are in use"),
        (over and project == CI, f"it is over the approval threshold ${round_up(b['approval_threshold'])}, so it can't run in {CI}")]
    reasons = (*own, *(why for bad, why in checks if bad))
    return Decision(not reasons, reasons, over, e, w)
