"""T0-11B: the cost of a job (plan section 2c; P-0.4's refusals that need only numbers). Every expected amount is worked out by hand in
a comment. BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import copy
import datetime as dt
import json
import random
import sys
import types
from decimal import Decimal as D
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))                   # for jobs.schema.limits
SOURCE = (ROOT / "services" / "coordinator" / "cost.py").read_text(encoding="utf-8")
REAL = (ROOT / "jobs" / "prices.yaml").read_text(encoding="utf-8")


def module(source):
    m = types.ModuleType("cost_under_test")
    sys.modules[m.__name__] = m                 # dataclasses look their module up
    exec(compile(source, "cost.py", "exec"), m.__dict__)
    return m


c = module(SOURCE)
GIB = 2**30
NOW = dt.datetime(2027, 1, 10, 12, tzinfo=dt.timezone.utc)

# The plan's illustrative prices (Appendix A): 4 x $0.03 + 16 x $0.005 = $0.20 an hour for the whole machine
TABLE = """
currency: USD
region: us-central1
archive_region: us-east1
prices:
""" + "".join(f"  {n}: {{price: '{p}', unit: {u}, region: {r}, sku: AAAA-BBBB-CCCC, name: x, checked: 2027-01-01}}\n" for n, p, u, r in [
    ("cpu_t", "0.03", "vcpu_hour", "us-central1"), ("memory_t", "0.005", "gib_hour", "us-central1"),
    ("disk_pd-standard", "0.04", "gib_month", "us-central1"), ("disk_pd-ssd", "0.17", "gib_month", "us-central1"),
    ("storage", "0.02", "gib_month", "us-central1"), ("class_a", "0.005", "thousand", "global"),
    ("class_b", "0.0004", "thousand", "global"), ("egress", "0.12", "gib", "global"), ("logging", "0.50", "gib", "global"),
    ("archive_storage", "0.0012", "gib_month", "us-east1"), ("archive_retrieval", "0.05", "gib", "global"),
    ("archive_class_a", "0.05", "thousand", "global"), ("archive_class_b", "0.04", "thousand", "global")]) + """
machines:
  t-4: {series: t, vcpu: 4, memory_gib: 16}
  t-32: {series: t, vcpu: 32, memory_gib: 128}
"""
# Appendix A's job: 1,000 tasks, 10 at once, 16.5 h; 50 GiB boot disk; 1 GiB of logs; 10 GiB of results. Its other fields are what limits.py reads
JOB = {
    "tier": "T2", "region": "us-central1", "provisioning": "STANDARD", "tasks_per_vm": 1, "task_count": 1000, "parallelism": 10,
    "machine": {"type": "t-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "x"},
    "disks": [{"kind": "boot", "type": "pd-standard", "size_bytes": 50 * GIB}],
    "resource_gate": {"runtime_per_task": 600, "memory_bytes": GIB, "failure_rate": "0.01", "agent_log_bytes": 2**14,
                      "output_bytes": 9 * 2**20, "checkpoint_bytes": 0},
    "labels": {"job_id": "job-1"}, "inputs": [], "outputs": {"files": ["fit.json"]}, "checkpoint": None, "max_retry_count": 0,
    "boot_allowance": 360, "vm_overhead": "0.10", "max_wall_clock": 59400,
    "max_output_bytes": 10 * GIB, "max_checkpoint_bytes": 0, "max_log_bytes": GIB,
    "max_objects": 10_000, "max_class_a_ops": 112_000, "max_class_b_ops": 120_000,
    "max_estimated_cost_usd": "81.74", "max_cost_usd_hard": "42.94"}
L = 1800


def job(**changes):
    j = copy.deepcopy(JOB)
    for k, v in changes.items():
        *path, last = k.split("__")
        d = j
        for p in path:
            d = d[p]
        if v is None:
            del d[last]
        else:
            d[last] = v
    return j


def prices(old="", new="", count=1):
    assert not old or TABLE.count(old) == count
    return c.load_prices(TABLE.replace(old, new) if old else TABLE)


def year():
    return c.Storage(365, 0)                    # 365 x 24 / 730 = 12 months


def budget(**changes):
    return c.Budget(**{"allowance": "250", "contingency": "39", "committed": "15", "approval_threshold": "100",
                       "max_concurrent_jobs": 2, "slots_in_use": 1, **changes})


def decide(j=None, table=None, b=None, project="strathe-studies", now=NOW):
    return c.decide(j or job(), table or prices(), year(), L, b or budget(), project, now)


def refused(match, f, *a, **k):
    with pytest.raises(c.Refused, match=match):
        f(*a, **k)


# ---------------------------------------------------------------- W

def test_worst_case_of_the_plans_example():
    w = c.worst_case_cost(job(), prices(), year(), L)
    assert w.terms == {
        "vms": D("34"),                         # 10 VMs x (16.5 + 0.5) h x $0.20
        "disks": D("0.465754"),                 # 10 x 17 h x 50 GiB x $0.04 / 730 h = 340 / 730, rounded up
        "logging": D("0.5"),                    # 1 GiB x $0.50
        "requests": D("0.608"),                 # 112 x $0.005 + 120 x $0.0004
        "export_reads": D("0.004"),             # 10 x $0.0004
        "results": D("2.4"),                    # 10 GiB x 12 months x $0.02
        "checkpoints": D("0"),
        "export": D("1.2"),                     # 10 GiB x $0.12
        # The archive's copy holds 10 x 2^30 + 48 x 10,000 + 10 x 2^30 / 4,096 = 10,740,519,680 bytes, and 320,000 more are read
        "archive_egress": D("1.200383"),        # 10,740,839,680 / 2^30 x $0.12
        "archive_retrieval": D("0.500160"),     # the same x $0.05
        "archive_storage": D("0.144042"),       # 10,740,519,680 / 2^30 x 12 months x $0.0012
        "archive_requests": D("1.910150")}      # 6 + 4 x 1,000 folders; 22.163 x $0.05 + 20.05 x $0.04
    assert w.total == D("42.94")                # 42.932487
    assert sum(v for k, v in w.terms.items() if "archive" not in k and k != "export_reads") == D("39.173754")       # the plan prints $39.17


def test_worst_case_without_requests_and_export():
    t = c.worst_case_cost(job(max_class_a_ops=0, max_class_b_ops=0), prices(), year(), L).terms
    assert t["requests"] == 0 and t["vms"] + t["disks"] + t["logging"] + t["results"] == D("37.365754")    # the plan's $37.37


def test_the_archives_copy_is_the_plans_illustration():
    """10 GiB: $1.20 for the download, $0.50 for the retrieval, $0.144 for 365 days: about $1.85, and the requests (A-102)."""
    t = c.archive_copy(10 * GIB, 0, 0, prices())
    assert 1.844 < t["archive_egress"] + t["archive_retrieval"] + t["archive_storage"] < 1.845
    assert t["archive_requests"] == c.Fraction(50 * 5 + 50 * 4, 10**5)                                     # what is there even without an object
    assert c.archive_copy(0, 0, 0, prices())["archive_egress"] == 0
    for bad in ((-1, 0, 0), (0, -1, 0), (0, 0, -1), (1.0, 0, 0), (0, True, 0), (0, 0, None)):
        refused("whole number", c.archive_copy, *bad, prices())


# What scripts/archive_pull.py and rclone v1.74.3 asked of a stand-in for Cloud Storage's API, for one job's files with the encryption, 29 Dec
# 2026: files, bytes of each, folders with those above; then Class A and Class B requests, bytes stored and bytes read
MEASURED = [(1, 0, 4, 14, 9, 32, 64), (40, 3000, 11, 67, 87, 121_920, 123_200), (40, 3000, 11, 69, 87, 121_920, 123_200),
            (30, 70_000, 125, 287, 67, 2_101_920, 2_102_880), (1100, 10, 4, 1118, 2207, 63_800, 99_000),
            (2, 9_437_184, 4, 17, 11, 18_879_040 , 18_879_104)]


def test_the_archives_copy_is_never_less_than_what_was_measured():
    unit = {"archive_storage": c.Fraction("0.0012") * 12 / GIB, "archive_retrieval": c.Fraction("0.05") / GIB, "archive_egress": c.Fraction("0.12") / GIB}
    for n, size, folders, a, b, stored, read in MEASURED:
        t = c.archive_copy(n * size, n, folders, prices())
        assert t["archive_storage"] >= stored * unit["archive_storage"] and t["archive_requests"] >= c.Fraction(a * 5 + b * 4, 10**5)
        assert t["archive_retrieval"] >= read * unit["archive_retrieval"] and t["archive_egress"] >= read * unit["archive_egress"]


def test_a_folder_with_many_entries_takes_more_than_one_page():
    """The physics-engineer's finding of 30 Dec 2026. Each tree is a list of its folders' parents and files, and its pages are counted folder by
    folder, 1,000 entries each: listed three times, with everything else that archive_copy() names."""
    def least(parents, files):
        inside = [n + sum(p == i for p in parents[1:]) for i, n in enumerate(files)]
        return sum(files) + 3 * sum(max(1, -(-k // 1000)) for k in inside) + 5 * -(-sum(files) // 1000) + 50

    table, rng, over, trees = prices(), random.Random(1230), 0, [([None], [0]), ([None], [1000]), ([None], [1001]), ([None, 0], [1000, 0]), ([None] + [0] * 200, [0] + [1001] * 200)]
    for _ in range(3000):
        k = rng.randint(1, 30)
        trees.append(([None] + [rng.randrange(i) for i in range(1, k)], [rng.choice((0, 1, 3, 998, 999, 1000, 1001, 2500)) for _ in range(k)]))
    for parents, files in trees:
        n, a = sum(files), least(parents, files)
        told = c.archive_copy(0, n, len(files), table)["archive_requests"]
        assert told >= c.Fraction(a * 5 + (2 * n + 50) * 4, 10**5), (parents, files)
        over += a > n + 3 * len(files) + 5 * -(-n // 1000) + 50                  # where one page for each folder isn't enough
    assert over > 2000


def test_the_folders_are_at_least_those_of_a_full_job():
    """Written out as the tasks create them, with every attempt used."""
    for tasks, retries, files in ((1, 0, ["a"]), (3, 2, ["a/b/c", "a/b/d", "a/e", "f", "g/h"]), (2, 1, ["x/y"])):
        j = {**job(), "task_count": tasks, "max_retry_count": retries, "outputs": {"files": files}}
        names = [f"04_cloud/results/j/{x}" for x in ("manifest.json", "logs/batch.jsonl")]
        names += [f"04_cloud/results/j/tasks/{t}/COMPLETE.json" for t in range(tasks)]
        names += [f"04_cloud/results/j/tasks/{t}/attempts/{r}/{f}" for t in range(tasks) for r in range(retries + 1) for f in [*files, "_attempt/end.json"]]
        assert c.limits.folders(j) == len({n[:i] for n in names for i, x in enumerate(n) if x == "/"}) + 1      # and the top


def test_checkpoints_and_objects():
    w = c.worst_case_cost(job(max_checkpoint_bytes=20 * GIB, max_objects=50_000), prices(), c.Storage(365, 10), L)
    assert w.terms["checkpoints"] == D("0.526028")          # 20 GiB x (30 + 10) x 24 / 730 months x $0.02 = 0.5260274
    assert w.terms["export_reads"] == D("0.02")             # 50 x $0.0004
    assert w.terms["archive_requests"] == D("7.12615")      # 50,000 + 3 x (4,006 + 55) + 5 x 50 + 50 = 62,483 x $0.05; 100,050 x $0.04


def test_a_new_disk_is_added_to_the_boot_disk():
    j = job(disks=JOB["disks"] + [{"kind": "new", "type": "pd-ssd", "size_bytes": 100 * GIB}])
    assert c.worst_case_cost(j, prices(), year(), L).terms["disks"] == D("4.424658")   # 170 h x (50 x 0.04 + 100 x 0.17) / 730


def test_vms_are_the_smaller_of_tasks_and_parallelism():
    assert c.worst_case_cost(job(task_count=3), prices(), year(), L).terms["vms"] == D("10.2")         # 3 x 17 x 0.20
    assert c.worst_case_cost(job(parallelism=7), prices(), year(), L).terms["vms"] == D("23.8")        # 7 x 17 x 0.20


def test_the_watchdogs_latency_is_in_the_worst_case():
    assert c.worst_case_cost(job(), prices(), year(), 3600).terms["vms"] == D("35")                    # 10 x 17.5 x 0.20
    for bad in (0, None, 1800.0):
        refused("L_watch", c.worst_case_cost, job(), prices(), year(), bad)


def test_the_watchdogs_latency_until_it_is_measured():
    assert c.l_watch() == 1800
    assert c.l_watch([400] * 19) == 1800                    # one short of P-0.10's 20
    assert c.l_watch([2000] * 3) == 3000                    # already seen slower than 30 minutes
    assert c.l_watch([400] * 19 + [501]) == 752             # 1.5 x 501 = 751.5, up
    refused("observed", c.l_watch, [0] * 20)


# ---------------------------------------------------------------- E

def test_expected_cost():
    e = c.expected_cost(job(), prices(), year())
    assert e.terms == {
        "vms": D("77.077"),                     # 1,001 x (600 x 1.5 + 360) s = 350.35 h; x 1.1 = 385.385 h; x $0.20
        "disks": D("1.055850"),                 # 385.385 h x 50 x 0.04 / 730
        "results": D("2.4"), "checkpoints": D("0"), "export": D("1.2")}
    assert e.total == D("81.74")                # 81.732849...


def test_spot_is_priced_as_on_demand():
    spot = job(provisioning="SPOT")
    assert c.expected_cost(spot, prices(), year()) == c.expected_cost(job(), prices(), year())
    assert c.worst_case_cost(spot, prices(), year(), L) == c.worst_case_cost(job(), prices(), year(), L)


# ---------------------------------------------------------------- r_max and the contingency

def test_r_max_of_the_plans_example():
    rate = c.r_max(32, ["t-4"], JOB["disks"], prices())
    assert rate == D("1.621918")                # 8 VMs x (0.20 + 50 x 0.04 / 730)
    assert c.contingency(rate, 24 * 3600) == D("38.93")     # the plan's "about $39"
    assert c.contingency(rate, 14 * 86400) == c.contingency(rate, 90 * 86400) == D("544.97")           # 14 days at most: "$545"


def test_r_max_is_the_highest_over_the_approved_types():
    """With 60 vCPUs, one 32-vCPU machine fits ($1.60) but fifteen 4-vCPU ones cost more: 15 x 0.20 + 15 x 2 / 730."""
    assert c.r_max(60, ["t-32", "t-4"], JOB["disks"], prices()) == D("3.041096")
    assert c.r_max(35, ["t-4"], JOB["disks"], prices()) == D("1.621918")                               # 8 whole VMs, not 8.75
    refused("fits", c.r_max, 3, ["t-4"], JOB["disks"], prices())
    refused("approved", c.r_max, 32, [], JOB["disks"], prices())
    refused("n9-huge", c.r_max, 32, ["n9-huge"], JOB["disks"], prices())
    refused("response", c.contingency, D("1"), 0)


# ---------------------------------------------------------------- rounding and missing fields

def test_money_is_rounded_up_and_never_through_a_float():
    assert c.round_up(c.Fraction("2.500000001")) == D("2.51") and c.round_up(c.Fraction("2.50")) == D("2.50")
    for bad in (2.5, 2, "2,50", "-1", "1e3", "", "NaN", " 2", None, "٣"):
        refused("must be a string", c.money, bad)


def test_every_missing_field_is_refused_by_name():
    names = ["region", "provisioning", "tasks_per_vm", "machine__type", "machine__vcpu", "machine__memory_bytes", "disks", "task_count",
             "max_output_bytes", "max_checkpoint_bytes"]
    for k in names + ["resource_gate__runtime_per_task", "boot_allowance", "vm_overhead"]:
        refused(k.replace("__", "."), c.expected_cost, job(**{k: None}), prices(), year())
    for k in names + ["parallelism", "max_wall_clock", "max_log_bytes", "max_objects", "max_class_a_ops", "max_class_b_ops"]:
        refused(k.replace("__", "."), c.worst_case_cost, job(**{k: None}), prices(), year(), L)
    for k in ("tier", "max_estimated_cost_usd", "max_cost_usd_hard"):
        d = decide(job(**{k: None}))
        assert not d.admitted and k in d.reasons[0]


def test_bad_values_are_refused_by_name():
    for k, bad in [("task_count", 0), ("task_count", True), ("task_count", "5"), ("task_count", 2.0), ("tasks_per_vm", 2),
                   ("machine__vcpu", 2), ("machine__memory_bytes", GIB), ("region", "europe-west1"), ("provisioning", "FREE"),
                   ("vm_overhead", 0.1), ("max_output_bytes", -1), ("resource_gate__runtime_per_task", 0)]:
        refused(k.split("__")[0], c.expected_cost, job(**{k: bad}), prices(), year())
    refused("max_wall_clock", c.worst_case_cost, job(max_wall_clock=0), prices(), year(), L)
    refused("results_days", c.Storage, 0, 0)
    refused("soft_delete", c.Storage, 365, None)


def test_disks_are_one_boot_and_at_most_one_new():
    boot, new = JOB["disks"][0], {**JOB["disks"][0], "kind": "new"}
    for bad in ([], [new], [boot, boot], [boot, new, new], [boot, {**boot, "kind": "existing"}], {"boot": 1}, ["boot"]):
        refused("disks", c.worst_case_cost, job(disks=bad), prices(), year(), L)
    refused("size_bytes", c.worst_case_cost, job(disks=[{**boot, "size_bytes": 0}]), prices(), year(), L)


# ---------------------------------------------------------------- the price table

def test_a_resource_without_a_price_is_refused():
    refused("disk_pd-extreme", c.worst_case_cost, job(disks=[{**JOB["disks"][0], "type": "pd-extreme"}]), prices(), year(), L)
    refused("n9-huge", c.worst_case_cost, job(machine__type="n9-huge"), prices(), year(), L)
    for name in ("logging", "class_a", "class_b", "egress", "storage", "archive_storage", "archive_retrieval", "archive_class_a", "archive_class_b"):
        table = "\n".join(x for x in TABLE.splitlines() if not x.startswith(f"  {name}:"))
        d = decide(table=c.load_prices(table))
        assert not d.admitted and name in d.reasons[0]


def test_an_entry_for_another_region_is_refused():
    refused("storage is for another region", prices, "unit: gib_month, region: us-central1, sku: AAAA-BBBB-CCCC, name: x, checked: "
            "2027-01-01}\n  class_a", "unit: gib_month, region: us-east4, sku: AAAA-BBBB-CCCC, name: x, checked: 2027-01-01}\n  class_a")
    refused("cpu_t is for another region", prices, "unit: vcpu_hour, region: us-central1", "unit: vcpu_hour, region: global")
    refused("archive_storage is for another region", prices, "gib_month, region: us-east1", "gib_month, region: us-central1")
    refused("the price table is for", c.expected_cost, job(), prices("us-central1", "us-east4", 6), year())


def test_a_malformed_table_is_refused():
    for old, new, why in [
            ("'0.03'", "0.03", "string"), ("'0.03'", "'0'", "zero"), ("vcpu_hour", "gib_hour", "per vcpu_hour"),
            ("currency: USD", "currency: EUR", "USD"), ("  cpu_t:", "  gpu_t:", "known price"), ("  cpu_t:", "  cpu_:", "known price"),
            ("  storage:", "  storage2:", "known price"), ("  memory_t:", "  cpu_t:", "repeated"),
            ("t-32: {series: t", "t-32: {series: u", "t-32 has no price"), ("vcpu: 32", "vcpu: 0", "vcpu"), ("currency: USD\n", "", "top"),
            ("archive_region: us-east1\n", "", "top"), ("archive_region: us-east1", "archive_region: moon", "bad archive_region")]:
        refused(why, prices, old, new)
    line = next(x for x in TABLE.splitlines() if x.startswith("  egress"))
    for old, new, why in [("AAAA-BBBB-CCCC", "unknown", "SKU"), (", checked: 2027-01-01", "", "must have"), ("name: x", "name: ''", "name"),
                          ("2027-01-01", "'soon'", "date")]:
        refused(why, prices, line, line.replace(old, new))
    refused("not readable", c.load_prices, "a: [")
    refused("top-level", c.load_prices, "")


def test_the_table_may_be_thirty_days_old_and_no_more():
    at = dt.datetime(2027, 1, 31, 23, 59, tzinfo=dt.timezone.utc)
    assert decide(now=at).admitted
    d = decide(now=at + dt.timedelta(minutes=1))
    assert not d.admitted and "31 days ago" in d.reasons[0]
    assert not decide(job(tier="T3"), now=at + dt.timedelta(days=1)).admitted
    assert decide(job(tier="T1"), now=at + dt.timedelta(days=1)).admitted                       # the plan's rule is for T2 and T3
    west = dt.datetime(2027, 1, 31, 20, tzinfo=dt.timezone(dt.timedelta(hours=-5)))
    assert not decide(now=west).admitted                                                        # already 1 February in UTC
    assert "future" in decide(now=NOW - dt.timedelta(days=30)).reasons[0]
    assert "time zone" in decide(now=NOW.replace(tzinfo=None)).reasons[0]


def test_one_old_entry_makes_the_table_old():
    line = next(x for x in TABLE.splitlines() if x.startswith("  disk_pd-ssd"))                 # a price that this job doesn't use
    d = decide(table=prices(line, line.replace("2027-01-01", "2026-12-01")))
    assert not d.admitted and "disk_pd-ssd was checked 40 days ago" in d.reasons[0]


# ---------------------------------------------------------------- the decision

def test_a_job_exactly_at_every_limit_is_admitted():
    d = decide(b=budget(allowance="96.94"))                 # 15 + 39 + 42.94
    assert d.admitted and d.reasons == () and not d.needs_approval
    assert (d.expected.total, d.worst_case.total) == (D("81.74"), D("42.94"))


def test_a_cent_over_each_limit_is_refused_with_its_reason():
    for d, why in [(decide(job(max_estimated_cost_usd="81.73")), "E $81.74 is above max_estimated_cost_usd $81.73"),
                   (decide(job(max_cost_usd_hard="42.93")), "W $42.94 is above max_cost_usd_hard $42.93"),
                   (decide(b=budget(allowance="96.93")), "committed, contingency and W come to $96.94, above the allowance $96.93"),
                   (decide(b=budget(slots_in_use=2)), "2 of 2 job slots are in use")]:
        assert not d.admitted and d.reasons == (why,)


def test_every_reason_is_given():
    """The shares, the prices' age, three ceilings, the allowance and the slots."""
    j = job(max_estimated_cost_usd="1", max_cost_usd_hard="1", max_objects=5)
    d = decide(j, b=budget(allowance="1", slots_in_use=9), now=NOW + dt.timedelta(days=99))
    assert len(d.reasons) == 7 and d.reasons[0].startswith("max_objects: leaves -1 for each of 1000 attempts")
    reasons, e, w = c.refusals(j, prices(), year(), L, NOW + dt.timedelta(days=99))
    assert reasons == d.reasons[:5] and (e, w) == (d.expected, d.worst_case)


def test_a_ceiling_that_healthy_vms_can_reach_is_refused():
    """With an overhead of 0.75, 10 VMs x 16.5 h x (0.20 + 2 / 730) x 1.75 = $58.541095...: above W, and the first cent above it will do."""
    for hard, fits in (("58.54", False), ("58.55", True)):
        d = decide(job(vm_overhead="0.75", max_cost_usd_hard=hard, max_estimated_cost_usd="200"))
        assert d.admitted == fits and d.worst_case.total == D("42.94")
        assert fits or d.reasons == ("max_cost_usd_hard $58.54 can be reached before the deadline, so it must be at least $58.55",)
    # In whole dollars, a ceiling equal to what they cost can still be reached
    even = job(vm_overhead="1.5", max_wall_clock=36000 * 73, disks=[{"kind": "boot", "type": "pd-standard", "size_bytes": 73 * 50 * GIB}])
    accrued = c.accrued_by_the_deadline(even, prices())                                                     # 10 x 730 h x (0.20 + 0.20) x 2.5
    assert accrued == 7300
    for hard, fits in (("7300", False), ("7300.01", True)):
        got = c.refusals({**even, "max_cost_usd_hard": hard, "max_estimated_cost_usd": "9000"}, prices(), year(), L, NOW)[0]
        assert (got == ()) == fits and (fits or "at least $7300.01" in got[0])


def test_a_definition_that_leaves_an_attempt_too_little_is_refused_before_anything_is_reserved():
    least = 6 + 1000 * 4                                    # start.json, fit.json, COMPLETE.json and end.json for each attempt
    assert decide(job(max_objects=least)).admitted
    d = decide(job(max_objects=least - 1))
    assert d.reasons == ("max_objects: leaves 3 for each of 1000 attempts, which need 4, so it must be at least 4006",)
    for k in ("outputs", "inputs", "labels", "max_retry_count", "resource_gate__agent_log_bytes", "resource_gate__output_bytes"):
        d = decide(job(**{k: None}))
        assert not d.admitted and "hasn't passed the schema" in d.reasons[0] and d.worst_case is None


def test_a_job_over_the_approval_threshold():
    at, over = budget(approval_threshold="81.74"), budget(approval_threshold="81.73")
    assert not decide(b=at).needs_approval
    d = decide(b=over)
    assert d.admitted and d.needs_approval                  # in the studies project a person approves it
    d = decide(b=over, project="strathe-ci")
    assert not d.admitted and "approval threshold" in d.reasons[0]
    big = job(resource_gate__runtime_per_task=1)            # E is about $26 now, W still $42.94
    assert decide(big, b=budget(approval_threshold="42.93")).needs_approval


def test_a_bad_budget_is_refused():
    for k in ("allowance", "contingency", "committed", "approval_threshold", "max_concurrent_jobs", "slots_in_use"):
        d = decide(b=budget(**{k: None}))
        assert not d.admitted and k in d.reasons[0]
    assert decide(b=budget(contingency=D("39.00"))).admitted                                    # as contingency() returns it
    assert decide(job(tier="T9")).reasons == ("tier must be T1, T2 or T3",)


# ---------------------------------------------------------------- the real table

def found(x):
    """Every object in a JSON document."""
    if isinstance(x, dict):
        yield x
    for y in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
        yield from found(y)


def test_the_real_price_table():
    p = c.load_prices(REAL)
    assert p.region == "us-central1"
    assert c.machine_per_hour("n2-standard-4", p) == c.Fraction("0.194236")     # 4 x 0.031611 + 16 x 0.004237
    assert c.machine_per_hour("n2d-standard-4", p) == c.Fraction("0.168984")    # 4 x 0.027502 + 16 x 0.003686
    j = job(machine={"type": "n2-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB})
    # 170 h x 0.194236 = 33.02012, 5.177753 + 1.844583 as above, and requests of 42.168 x $0.05 = 2.1084: 42.150857
    assert c.worst_case_cost(j, p, year(), L).total == D("42.16")
    config = json.loads((ROOT / "infra" / "projects" / "config.json").read_text(encoding="utf-8"))
    assert yaml.safe_load(REAL)["archive_region"] == next(x["archive_region"] for x in found(config) if "archive_region" in x)
    assert all(p.of(n) > 0 for n in ("disk_pd-balanced", "disk_pd-ssd", *(k for k in c.UNITS if not k.endswith("_"))))


# ---------------------------------------------------------------- every rule, broken on purpose

COPY, MEASURE = test_worst_case_of_the_plans_example, test_the_archives_copy_is_never_less_than_what_was_measured
PAGES = test_a_folder_with_many_entries_takes_more_than_one_page
BREAKS = [
    ("(_whole(job, \"task_count\", 1) + 1) * seconds", "_whole(job, 'task_count', 1) * seconds", test_expected_cost),
    ("read * prices.of(\"egress\")", "0 * read", COPY), ("read * prices.of(\"archive_retrieval\")", "0 * read", COPY),
    ("_gib_months(stored, ARCHIVE_DAYS)", "0", COPY), ("ARCHIVE_DAYS = 365", "ARCHIVE_DAYS = 90", COPY),
    ("Fraction(class_a, 1000) * prices.of(\"archive_class_a\")", "0", COPY),
    ("Fraction(class_b, 1000) * prices.of(\"archive_class_b\")", "0", COPY),
    ("prices.of(\"archive_class_b\")}", "prices.of('archive_class_a')}", COPY),
    ("n * (CRYPT_HEADER + CRYPT_TAG)", "0", MEASURE), ("math.ceil(Fraction(size * CRYPT_TAG, CRYPT_BLOCK))", "0", MEASURE),
    ("stored + n * CRYPT_HEADER", "stored", MEASURE), ("class_a = n + 3 * (f", "class_a = 3 * (f", MEASURE), ("class_a = n + 3 * (f", "class_a = n + (f", MEASURE),
    ("f + math.ceil(Fraction(n + f, limits.PAGE))", "f", PAGES), ("f + math.ceil(Fraction(n + f, limits.PAGE))", "f + (n + f) // limits.PAGE // 2", PAGES),
    ("3 * (f + math.ceil(Fraction(n + f, limits.PAGE)))", "3 * f + math.ceil(Fraction(n + f, limits.PAGE))", PAGES),
    ("+ 5 * math.ceil(Fraction(n, limits.PAGE))", "", COPY), ("class_b = 2 * n", "class_b = n", MEASURE),
    ("+ ARCHIVE_FIXED\n    class_b", "\n    class_b", test_the_archives_copy_is_the_plans_illustration),
    (", **archive_copy(_whole(job, \"max_output_bytes\"), objects, _from(limits.folders, job), prices)})", "})", COPY),
    ("objects, _from(limits.folders, job), prices)", "objects, 0, prices)", COPY),
    ("(\"region\", \"archive_region\"):", "(\"region\",):", test_a_malformed_table_is_refused),
    ("\"archive_storage\": (\"gib_month\", \"archive_region\")", "\"archive_storage\": (\"gib_month\", \"region\")", test_worst_case_of_the_plans_example),
    ("(hard <= accrued,", "(False,", test_a_ceiling_that_healthy_vms_can_reach_is_refused),
    ("(hard <= accrued,", "(hard < accrued,", test_a_ceiling_that_healthy_vms_can_reach_is_refused),
    ("math.floor(accrued * 100) + 1", "math.ceil(accrued * 100)", test_a_ceiling_that_healthy_vms_can_reach_is_refused),
    ("(machine + disks) * overhead", "machine * overhead", test_a_ceiling_that_healthy_vms_can_reach_is_refused),
    ("(machine + disks) * overhead", "(machine + disks)",
     test_a_ceiling_that_healthy_vms_can_reach_is_refused),
    ("return (*shares, *(why", "return (*(), *(why", test_a_definition_that_leaves_an_attempt_too_little_is_refused_before_anything_is_reserved),
    ("except (AttributeError, LookupError, TypeError, ValueError, ZeroDivisionError) as e", "except ZeroDivisionError as e",
     test_a_definition_that_leaves_an_attempt_too_little_is_refused_before_anything_is_reserved),
    ("reasons = (*own, *(why", "reasons = (*(), *(why", test_a_cent_over_each_limit_is_refused_with_its_reason),
    ("min(_whole(job, \"task_count\", 1), _whole(job, \"parallelism\", 1))", "_whole(job, 'parallelism', 1)",
     test_vms_are_the_smaller_of_tasks_and_parallelism),
    ("_whole(job, \"max_wall_clock\", 1) + l_watch_s", "_whole(job, 'max_wall_clock', 1)", test_the_watchdogs_latency_is_in_the_worst_case),
    ("type(l_watch_s) is int and l_watch_s > 0", "True", test_the_watchdogs_latency_is_in_the_worst_case),
    ("vcpu * prices.of(f\"cpu_{series}\") + gib * prices.of(f\"memory_{series}\")", "vcpu * prices.of(f'cpu_{series}')",
     test_worst_case_of_the_plans_example),
    ("\"vms\": hours * machine, \"disks\": hours * disks,\n        \"logging\"", "\"vms\": hours * machine, \"logging\"",
     test_worst_case_of_the_plans_example),
    ("Fraction(_whole(job, \"max_log_bytes\"), GIB) * prices", "0 * prices", test_worst_case_of_the_plans_example),
    ("Fraction(class_a, 1000) * prices.of(\"class_a\")", "Fraction(0)", test_worst_case_of_the_plans_example),
    ("Fraction(class_b, 1000) * prices.of(\"class_b\")", "Fraction(0)", test_worst_case_of_the_plans_example),
    ("Fraction(objects, 1000) * prices", "0 * prices", test_checkpoints_and_objects),
    ("Fraction(out, GIB) * prices.of(\"egress\")", "Fraction(0)", test_worst_case_of_the_plans_example),
    ("_gib_months(out, keep.results_days)", "_gib_months(out, 30)", test_worst_case_of_the_plans_example),
    ("CHECKPOINT_DAYS + keep.checkpoint_soft_delete_days", "CHECKPOINT_DAYS", test_checkpoints_and_objects),
    ("CHECKPOINT_DAYS + keep.checkpoint_soft_delete_days", "keep.checkpoint_soft_delete_days", test_checkpoints_and_objects),
    ("HOURS_PER_MONTH = 2**30, 3600, 86400, 730", "HOURS_PER_MONTH = 10**9, 3600, 86400, 730", test_worst_case_of_the_plans_example),
    ("HOURS_PER_MONTH = 2**30, 3600, 86400, 730", "HOURS_PER_MONTH = 2**30, 3600, 86400, 720", test_worst_case_of_the_plans_example),
    ("SAFETY = Fraction(3, 2)", "SAFETY = Fraction(1)", test_expected_cost),
    ("* SAFETY + _whole(job, \"boot_allowance\")", "* SAFETY + 0 * _whole(job, 'boot_allowance')", test_expected_cost),
    ("/ HOUR * (1 + _decimal(_get(job, \"vm_overhead\"), \"vm_overhead\"))", "/ HOUR", test_expected_cost),
    ("hours * machine, \"disks\": hours * disks, **_kept", "hours * machine, **_kept", test_expected_cost),
    ("L_WATCH_UNMEASURED = 30 * 60", "L_WATCH_UNMEASURED = 5 * 60", test_the_watchdogs_latency_until_it_is_measured),
    ("L_WATCH_SAMPLES = 20", "L_WATCH_SAMPLES = 19", test_the_watchdogs_latency_until_it_is_measured),
    ("else max(slowest, L_WATCH_UNMEASURED)", "else L_WATCH_UNMEASURED", test_the_watchdogs_latency_until_it_is_measured),
    ("math.ceil(max(observed, default=0) * SAFETY)", "int(max(observed, default=0) * SAFETY)",
     test_the_watchdogs_latency_until_it_is_measured),
    ("math.ceil(x * 10**places)", "round(x * 10**places)", test_money_is_rounded_up_and_never_through_a_float),
    ("isinstance(v, str) and re.fullmatch(r\"[0-9]+", "re.fullmatch(r\"[0-9]+", test_money_is_rounded_up_and_never_through_a_float),
    ("rate = max(", "rate = min(", test_r_max_is_the_highest_over_the_approved_types),
    ("quota_vcpus // prices", "quota_vcpus / prices", test_r_max_is_the_highest_over_the_approved_types),
    ("+ disks_per_hour(disks, prices) for kind in approved", "for kind in approved", test_r_max_of_the_plans_example),
    ("_need(rate > 0,", "_need(True,", test_r_max_is_the_highest_over_the_approved_types),
    ("min(response_s, BATCH_MAX)", "response_s", test_r_max_of_the_plans_example),
    ("part in d, f\"{name} is missing\"", "True, ''", test_every_missing_field_is_refused_by_name),
    ("type(v) is int and v >= least", "v >= least", test_bad_values_are_refused_by_name),
    ("type(v) is int and v >= least", "type(v) is int", test_bad_values_are_refused_by_name),
    ("_whole(job, \"tasks_per_vm\") == 1", "_whole(job, 'tasks_per_vm')", test_bad_values_are_refused_by_name),
    ("_whole(job, \"machine.vcpu\") == vcpu and", "_whole(job, 'machine.vcpu') and", test_bad_values_are_refused_by_name),
    ("_whole(job, \"machine.memory_bytes\") == gib * GIB", "_whole(job, 'machine.memory_bytes')", test_bad_values_are_refused_by_name),
    ("in (\"STANDARD\", \"SPOT\")", "!= ''", test_bad_values_are_refused_by_name),
    ("_need(kinds in ([\"boot\"], [\"boot\", \"new\"]),", "_need(True,", test_disks_are_one_boot_and_at_most_one_new),
    ("_need(name in self.price,", "_need(True,", test_a_resource_without_a_price_is_refused),
    ("_need(kind in prices.machines,", "_need(True,", test_a_resource_without_a_price_is_refused),
    ("(d[where] if where else \"global\")", "e[\"region\"]", test_an_entry_for_another_region_is_refused),
    ("_get(job, \"region\") == prices.region", "_get(job, 'region')", test_an_entry_for_another_region_is_refused),
    ("_need(price[name] > 0,", "_need(True,", test_a_malformed_table_is_refused),
    ("_need(e[\"unit\"] == unit,", "_need(True,", test_a_malformed_table_is_refused),
    ("_need(len(keys) == len(set(keys)),", "_need(True,", test_a_malformed_table_is_refused),
    ("_need(d[\"currency\"] == \"USD\",", "_need(True,", test_a_malformed_table_is_refused),
    ("_need(type(e[\"checked\"]) is dt.date,", "_need(True,", test_a_malformed_table_is_refused),
    ("re.fullmatch(r\"[0-9A-F]{4}(-[0-9A-F]{4}){2}\", e[\"sku\"])", "True", test_a_malformed_table_is_refused),
    ("if age > MAX_AGE_DAYS else None", "if age > 31 else None", test_the_table_may_be_thirty_days_old_and_no_more),
    ("if age > MAX_AGE_DAYS else None", "if age >= MAX_AGE_DAYS else None", test_the_table_may_be_thirty_days_old_and_no_more),
    ("now.astimezone(dt.timezone.utc).date()", "now.date()", test_the_table_may_be_thirty_days_old_and_no_more),
    ("if max(self.checked.values()) > today", "if False and today", test_the_table_may_be_thirty_days_old_and_no_more),
    ("(old and tier != \"T1\", old)", "(old, old)", test_the_table_may_be_thirty_days_old_and_no_more),
    ("(old and tier != \"T1\", old)", "(old and tier == 'T3', old)", test_the_table_may_be_thirty_days_old_and_no_more),
    ("min(self.checked, key=self.checked.get)", "max(self.checked, key=self.checked.get)", test_one_old_entry_makes_the_table_old),
    ("(money(e.total) > soft,", "(False,", test_a_cent_over_each_limit_is_refused_with_its_reason),
    ("(money(w.total) > hard,", "(False,", test_a_cent_over_each_limit_is_refused_with_its_reason),
    ("(money(w.total) > hard,", "(money(w.total) >= hard,", test_a_job_exactly_at_every_limit_is_admitted),
    ("(total > b[\"allowance\"],", "(False,", test_a_cent_over_each_limit_is_refused_with_its_reason),
    ("b[\"committed\"] + b[\"contingency\"] + money(w.total)", "b[\"committed\"] + money(w.total)",
     test_a_cent_over_each_limit_is_refused_with_its_reason),
    ("b[\"committed\"] + b[\"contingency\"] + money(w.total)", "b[\"contingency\"] + money(w.total)",
     test_a_cent_over_each_limit_is_refused_with_its_reason),
    ("(used >= slots,", "(used > slots,", test_a_cent_over_each_limit_is_refused_with_its_reason),
    ("(over and project == CI,", "(False,", test_a_job_over_the_approval_threshold),
    ("(over and project == CI,", "(over,", test_a_job_over_the_approval_threshold),
    ("max(money(e.total), money(w.total)) > b", "money(e.total) > b", test_a_job_over_the_approval_threshold),
    ("max(money(e.total), money(w.total)) > b", "money(w.total) > b", test_a_job_over_the_approval_threshold),
]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, test = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in cost.py {SOURCE.count(old)} times"
    test()                                      # passes on the real code
    monkeypatch.setitem(globals(), "c", module(SOURCE.replace(old, new)))
    try:
        test()
    except NameError:                           # the break itself is wrong, so it shows nothing
        raise
    except (Exception, pytest.fail.Exception):
        return
    pytest.fail(f"{test.__name__} doesn't notice {new!r}")
