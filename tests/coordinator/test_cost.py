"""T0-11B: the cost of a job (plan section 2c; P-0.4's refusals that need only numbers). Every expected amount is worked out by hand in
a comment. BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import copy
import datetime as dt
import sys
import types
from decimal import Decimal as D
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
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
prices:
""" + "".join(f"  {n}: {{price: '{p}', unit: {u}, region: {r}, sku: AAAA-BBBB-CCCC, name: x, checked: 2027-01-01}}\n" for n, p, u, r in [
    ("cpu_t", "0.03", "vcpu_hour", "us-central1"), ("memory_t", "0.005", "gib_hour", "us-central1"),
    ("disk_pd-standard", "0.04", "gib_month", "us-central1"), ("disk_pd-ssd", "0.17", "gib_month", "us-central1"),
    ("storage", "0.02", "gib_month", "us-central1"), ("class_a", "0.005", "thousand", "global"),
    ("class_b", "0.0004", "thousand", "global"), ("egress", "0.12", "gib", "global"), ("logging", "0.50", "gib", "global")]) + """
machines:
  t-4: {series: t, vcpu: 4, memory_gib: 16}
  t-32: {series: t, vcpu: 32, memory_gib: 128}
"""
# Appendix A's job: 1,000 tasks, 10 at once, 16.5 h; 50 GiB boot disk; 1 GiB of logs; 10 GiB of results
JOB = {
    "tier": "T2", "region": "us-central1", "provisioning": "STANDARD", "tasks_per_vm": 1, "task_count": 1000, "parallelism": 10,
    "machine": {"type": "t-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "x"},
    "disks": [{"kind": "boot", "type": "pd-standard", "size_bytes": 50 * GIB}],
    "resource_gate": {"runtime_per_task": 600, "memory_bytes": GIB, "failure_rate": "0.01"},
    "boot_allowance": 360, "vm_overhead": "0.10", "max_wall_clock": 59400,
    "max_output_bytes": 10 * GIB, "max_checkpoint_bytes": 0, "max_log_bytes": GIB,
    "max_objects": 0, "max_class_a_ops": 112_000, "max_class_b_ops": 120_000,
    "max_estimated_cost_usd": "81.66", "max_cost_usd_hard": "39.18"}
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
        "export_reads": D("0"),
        "results": D("2.4"),                    # 10 GiB x 12 months x $0.02
        "checkpoints": D("0"),
        "export": D("1.2")}                     # 10 GiB x $0.12
    assert w.total == D("39.18")                # 39.1737..., which the plan prints as $39.17


def test_worst_case_without_requests_and_export():
    j = job(max_class_a_ops=0, max_class_b_ops=0)
    assert c.worst_case_cost(j, prices("'0.12'", "'0.0000000001'"), year(), L).total == D("37.37")     # the plan's $37.37


def test_checkpoints_and_objects():
    w = c.worst_case_cost(job(max_checkpoint_bytes=20 * GIB, max_objects=50_000), prices(), c.Storage(365, 10), L)
    assert w.terms["checkpoints"] == D("0.526028")          # 20 GiB x (30 + 10) x 24 / 730 months x $0.02 = 0.5260274
    assert w.terms["export_reads"] == D("0.02")             # 50 x $0.0004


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
        "vms": D("77"),                         # 1,000 x (600 x 1.5 + 360) s = 350 h; x 1.1 = 385 h; x $0.20
        "disks": D("1.054795"),                 # 385 h x 50 x 0.04 / 730
        "results": D("2.4"), "checkpoints": D("0"), "export": D("1.2")}
    assert e.total == D("81.66")                # 81.654794...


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
    for name in ("logging", "class_a", "class_b", "egress", "storage"):
        table = "\n".join(x for x in TABLE.splitlines() if not x.startswith(f"  {name}:"))
        d = decide(table=c.load_prices(table))
        assert not d.admitted and name in d.reasons[0]


def test_an_entry_for_another_region_is_refused():
    refused("storage is for another region", prices, "unit: gib_month, region: us-central1, sku: AAAA-BBBB-CCCC, name: x, checked: "
            "2027-01-01}\n  class_a", "unit: gib_month, region: us-east4, sku: AAAA-BBBB-CCCC, name: x, checked: 2027-01-01}\n  class_a")
    refused("cpu_t is for another region", prices, "unit: vcpu_hour, region: us-central1", "unit: vcpu_hour, region: global")
    refused("the price table is for", c.expected_cost, job(), prices("us-central1", "us-east4", 6), year())


def test_a_malformed_table_is_refused():
    for old, new, why in [
            ("'0.03'", "0.03", "string"), ("'0.03'", "'0'", "zero"), ("vcpu_hour", "gib_hour", "per vcpu_hour"),
            ("currency: USD", "currency: EUR", "USD"), ("  cpu_t:", "  gpu_t:", "known price"), ("  cpu_t:", "  cpu_:", "known price"),
            ("  storage:", "  storage2:", "known price"), ("  memory_t:", "  cpu_t:", "repeated"),
            ("t-32: {series: t", "t-32: {series: u", "t-32 has no price"), ("vcpu: 32", "vcpu: 0", "vcpu"), ("currency: USD\n", "", "top")]:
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
    d = decide(b=budget(allowance="93.18"))                 # 15 + 39 + 39.18
    assert d.admitted and d.reasons == () and not d.needs_approval
    assert (d.expected.total, d.worst_case.total) == (D("81.66"), D("39.18"))


def test_a_cent_over_each_limit_is_refused_with_its_reason():
    for d, why in [(decide(job(max_estimated_cost_usd="81.65")), "E $81.66 is above max_estimated_cost_usd $81.65"),
                   (decide(job(max_cost_usd_hard="39.17")), "W $39.18 is above max_cost_usd_hard $39.17"),
                   (decide(b=budget(allowance="93.17")), "committed, contingency and W come to $93.18, above the allowance $93.17"),
                   (decide(b=budget(slots_in_use=2)), "2 of 2 job slots are in use")]:
        assert not d.admitted and d.reasons == (why,)


def test_every_reason_is_given():
    d = decide(job(max_estimated_cost_usd="1", max_cost_usd_hard="1"), b=budget(allowance="1", slots_in_use=9),
               now=NOW + dt.timedelta(days=99))
    assert len(d.reasons) == 5


def test_a_job_over_the_approval_threshold():
    at, over = budget(approval_threshold="81.66"), budget(approval_threshold="81.65")
    assert not decide(b=at).needs_approval
    d = decide(b=over)
    assert d.admitted and d.needs_approval                  # in the studies project a person approves it
    d = decide(b=over, project="strathe-ci")
    assert not d.admitted and "approval threshold" in d.reasons[0]
    big = job(resource_gate__runtime_per_task=1)            # E is about $29 now, W still $39.18
    assert decide(big, b=budget(approval_threshold="39.17")).needs_approval


def test_a_bad_budget_is_refused():
    for k in ("allowance", "contingency", "committed", "approval_threshold", "max_concurrent_jobs", "slots_in_use"):
        d = decide(b=budget(**{k: None}))
        assert not d.admitted and k in d.reasons[0]
    assert decide(b=budget(contingency=D("39.00"))).admitted                                    # as contingency() returns it
    assert decide(job(tier="T9")).reasons == ("tier must be T1, T2 or T3",)


# ---------------------------------------------------------------- the real table

def test_the_real_price_table():
    p = c.load_prices(REAL)
    assert p.region == "us-central1"
    assert c.machine_per_hour("n2-standard-4", p) == c.Fraction("0.194236")     # 4 x 0.031611 + 16 x 0.004237
    assert c.machine_per_hour("n2d-standard-4", p) == c.Fraction("0.168984")    # 4 x 0.027502 + 16 x 0.003686
    j = job(machine={"type": "n2-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB})
    assert c.worst_case_cost(j, p, year(), L).total == D("38.20")               # 170 h x 0.194236 = 33.02012, and 5.173753 as above
    assert all(p.of(n) > 0 for n in ("disk_pd-balanced", "disk_pd-ssd", "class_a", "class_b", "egress", "logging", "storage"))


# ---------------------------------------------------------------- every rule, broken on purpose

BREAKS = [
    ("n_vm = min(_whole(job, \"task_count\", 1), _whole(job, \"parallelism\", 1))", "n_vm = _whole(job, 'parallelism', 1)",
     test_vms_are_the_smaller_of_tasks_and_parallelism),
    ("_whole(job, \"max_wall_clock\", 1) + l_watch_s", "_whole(job, 'max_wall_clock', 1)", test_the_watchdogs_latency_is_in_the_worst_case),
    ("type(l_watch_s) is int and l_watch_s > 0", "True", test_the_watchdogs_latency_is_in_the_worst_case),
    ("vcpu * prices.of(f\"cpu_{series}\") + gib * prices.of(f\"memory_{series}\")", "vcpu * prices.of(f'cpu_{series}')",
     test_worst_case_of_the_plans_example),
    ("\"vms\": hours * machine, \"disks\": hours * disks,\n        \"logging\"", "\"vms\": hours * machine, \"logging\"",
     test_worst_case_of_the_plans_example),
    ("Fraction(_whole(job, \"max_log_bytes\"), GIB) * prices", "0 * prices", test_worst_case_of_the_plans_example),
    ("Fraction(class_a, 1000)", "Fraction(0)", test_worst_case_of_the_plans_example),
    ("Fraction(class_b, 1000)", "Fraction(0)", test_worst_case_of_the_plans_example),
    ("Fraction(_whole(job, \"max_objects\"), 1000)", "Fraction(0)", test_checkpoints_and_objects),
    ("Fraction(out, GIB) * prices.of(\"egress\")", "Fraction(0)", test_worst_case_of_the_plans_example),
    ("_gib_months(out, keep.results_days)", "_gib_months(out, 30)", test_worst_case_of_the_plans_example),
    ("CHECKPOINT_DAYS + keep.checkpoint_soft_delete_days", "CHECKPOINT_DAYS", test_checkpoints_and_objects),
    ("CHECKPOINT_DAYS + keep.checkpoint_soft_delete_days", "keep.checkpoint_soft_delete_days", test_checkpoints_and_objects),
    ("HOURS_PER_MONTH = 2**30, 3600, 86400, 730", "HOURS_PER_MONTH = 10**9, 3600, 86400, 730", test_worst_case_of_the_plans_example),
    ("HOURS_PER_MONTH = 2**30, 3600, 86400, 730", "HOURS_PER_MONTH = 2**30, 3600, 86400, 720", test_worst_case_of_the_plans_example),
    ("SAFETY = Fraction(3, 2)", "SAFETY = Fraction(1)", test_expected_cost),
    ("* SAFETY + _whole(job, \"boot_allowance\")", "* SAFETY + 0 * _whole(job, 'boot_allowance')", test_expected_cost),
    ("(1 + _decimal(_get(job, \"vm_overhead\"), \"vm_overhead\"))", "1", test_expected_cost),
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
    ("(\"global\" if is_global else d[\"region\"])", "e[\"region\"]", test_an_entry_for_another_region_is_refused),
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
