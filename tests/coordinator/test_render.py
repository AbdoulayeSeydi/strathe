"""T0-11E: the Batch request (plan section 2c; the offline part of P-0.13 d). It shows what we ask for, not what Batch does with it. BREAKS,
at the end, breaks each rule on purpose and checks that its test notices."""
import copy
import dataclasses
import datetime as dt
import hashlib
import json
import random
import re
import sys
import types
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "jobs"), str(Path(__file__).parent)]
from jobs.schema import validate  # noqa: E402
from services.coordinator import cost, reservations  # noqa: E402
from test_job_schema import definition as example  # noqa: E402
from test_limits import least  # noqa: E402

SOURCE = (ROOT / "services" / "coordinator" / "render.py").read_text(encoding="utf-8")
PRICES = cost.load_prices((ROOT / "jobs" / "prices.yaml").read_text(encoding="utf-8"))
KEEP, L, GIB = cost.Storage(365, 0), 1800, 2**30
RID = "0123456789abcdef" * 2
START = dt.datetime(2027, 1, 10, 12, 0, 0, 999_999, tzinfo=dt.timezone.utc)
AT = {"project": "strathe-ci", "runner": "sa-runner-03@strathe-ci.iam.gserviceaccount.com", "network": "jobs", "subnetwork": "jobs-1",
      "coordinator": "https://strathe-coordinator-abc123-uc.a.run.app"}


def module(source):
    m = types.ModuleType("render_under_test")
    sys.modules[m.__name__] = m                 # dataclasses look their module up
    exec(compile(source, "render.py", "exec"), m.__dict__)
    return m


s = module(SOURCE)


def definition(**changes):
    d = {**example(), "machine": {"type": "n2-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "Intel Ice Lake"},
         "tier": "T1", "labels": {**example()["labels"], "tier": "t1"}, "checkpoint": {**example()["checkpoint"], "uri_prefix": "gs://strathe-checkpoints-ci/checkpoints/pilot-1/"}}
    return {**d, **changes}


def study(**changes):
    return definition(**{**{k: example()[k] for k in ("tier", "labels", "checkpoint")}, **changes})


def small(**changes):
    """No retries, no new disk, no checkpoint, not Spot."""
    return definition(provisioning="STANDARD", max_retry_count=0, retry_exit_codes=[], checkpoint=None, max_checkpoint_bytes=0,
                      resource_gate={**example()["resource_gate"], "checkpoint_bytes": 0},
                      disks=[{"kind": "boot", "type": "pd-standard", "size_bytes": 30 * GIB}], resources=["cpu_vm", "boot_disk"], **changes)


def reservation(d, **changes):
    return {"state": "RESERVED", "job_id": d["labels"]["job_id"], "w": str(cost.worst_case_cost(d, PRICES, KEEP, L).total), "l_watch_s": L,
            "definition_sha256": reservations.definition_sha256(d), "runner": AT["runner"], "approval": None, "reserved_at": START.isoformat(),
            "deadline": (START + dt.timedelta(seconds=d["max_wall_clock"])).isoformat(), **changes}


def render(d, r=None, rid=RID, finalization=False, **at):
    return s.batch_request(d, rid, reservation(d) if r is None else r, s.Place(**{**AT, **at}), PRICES, KEEP, finalization)


def refused(because, *args, **kw):
    with pytest.raises(cost.Refused, match=because):
        render(*args, **kw)


# ---------------------------------------------------------------- what is asked for

def test_the_whole_request():
    """Written by hand from Google's reference. 4 vCPUs are 4,000 milliCPU, and 16 GiB are 16,384 MiB."""
    d = definition()
    before = copy.deepcopy(d)
    labels = {"job_id": "pilot-1", "tier": "t1", "ledger_claim": "p-2_12"}
    assert render(d) == {
        "parent": "projects/strathe-ci/locations/us-central1", "jobId": f"rsv-{RID}",
        "job": {
            "taskGroups": [{
                "taskSpec": {
                    "runnables": [{"script": {"text": "chown 10001:10001 /mnt/disks/work"}}, {"container": {
                        "imageUri": "us-central1-docker.pkg.dev/strathe-ci/strathe/strathe@sha256:" + "a" * 64,
                        "entrypoint": "python", "commands": ["-m", "study"], "options": "--user=10001:10001"}}],
                    "computeResource": {"cpuMilli": "4000", "memoryMib": "16384"},
                    "maxRunDuration": "1200s", "maxRetryCount": 3,
                    "lifecyclePolicies": [{"action": "RETRY_TASK", "actionCondition": {"exitCodes": [50001, 50003]}}],
                    "environment": {"variables": {
                        "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "OPENBLAS_CORETYPE": "Haswell",
                        "STRATHE_JOB_ID": "pilot-1", "STRATHE_RESERVATION_ID": RID, "STRATHE_WORK_DIR": "/mnt/disks/work",
                        "STRATHE_COMMIT": "1" * 40, "STRATHE_DEFINITION_SHA256": hashlib.sha256(json.dumps(d, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
                        "STRATHE_RESULTS_BUCKET": "strathe-results", "STRATHE_COORDINATOR": "https://strathe-coordinator-abc123-uc.a.run.app",
                        "STRATHE_DEADLINE": "2027-01-10T13:30:00Z"}},           # 5,400 s = 1 h 30 min later, without the 0.999999 s
                    "volumes": [{"deviceName": "work", "mountPath": "/mnt/disks/work", "mountOptions": ["rw", "async"]}]},
                "taskCount": "10", "parallelism": "4", "taskCountPerNode": "1"}],
            "allocationPolicy": {
                "location": {"allowedLocations": ["regions/us-central1"]},
                "instances": [{"policy": {
                    "machineType": "n2-standard-4", "minCpuPlatform": "Intel Ice Lake", "provisioningModel": "SPOT",
                    "bootDisk": {"type": "pd-balanced", "sizeGb": "50", "image": "batch-cos"}, "reservation": "NO_RESERVATION",
                    "disks": [{"deviceName": "work", "newDisk": {"type": "pd-ssd", "sizeGb": "100"}}]}, "blockProjectSshKeys": True}],
                "serviceAccount": {"email": "sa-runner-03@strathe-ci.iam.gserviceaccount.com"}, "labels": labels,
                "network": {"networkInterfaces": [{
                    "network": "projects/strathe-ci/global/networks/jobs",
                    "subnetwork": "projects/strathe-ci/regions/us-central1/subnetworks/jobs-1", "noExternalIpAddress": True}]}},
            "labels": labels, "logsPolicy": {"destination": "CLOUD_LOGGING"}}}
    assert d == before


def test_the_tier_decides_the_project_and_a_study_has_an_approval():
    """The physics-engineer's finding of 30 Dec 2026: all eight were rendered. For a finalization too."""
    for fin in (False, True):
        more = {"state": "SUBMITTED", "job_gone_at": START.isoformat(), "no_finalization": False} if fin else {}
        for d, home in ((definition(), "strathe-ci"), (study(), "strathe-studies"), (study(tier="T3", labels={**example()["labels"], "tier": "t3"}), "strathe-studies")):
            for project in ("strathe-ci", "strathe-studies"):
                for approval in (None, {"approver": "a", "time": "t", "build_id": "b"}):
                    at = {"project": project, "runner": f"sa-runner-03@{project}.iam.gserviceaccount.com"}
                    r = reservation(d, approval=approval, runner=at["runner"], **more)
                    if project != home:
                        refused("tier doesn't run in this project", d, r=r, finalization=fin, **at)
                    elif project == "strathe-studies" and approval is None:
                        refused("a study needs a person's approval", d, r=r, finalization=fin, **at)
                    else:
                        assert render(d, r=r, finalization=fin, **at)["parent"].startswith(f"projects/{home}/")


def test_the_finalization_is_one_task_of_our_program_on_the_same_machine():
    """Written by hand, as the differences from the job: plan section 2c, "Where it runs (A-101)"."""
    d = definition()
    gone = {"state": "SUBMITTED", "job_gone_at": START.isoformat(), "no_finalization": False}
    job, fin = render(d), render(d, r=reservation(d, **gone), finalization=True)
    group, first = fin["job"]["taskGroups"][0], job["job"]["taskGroups"][0]
    assert fin["jobId"] == f"fin-{RID}" and (group.pop("taskCount"), group.pop("parallelism")) == ("1", "1")
    assert (int(first.pop("taskCount")), int(first.pop("parallelism"))) == (d["task_count"], d["parallelism"]) != (1, 1)
    container = {"imageUri": d["image"], "entrypoint": "python", "commands": ["-m", "services.task.main", "--finalize"], "options": "--user=10001:10001"}
    assert group["taskSpec"].pop("runnables") == [{"script": {"text": "chown 10001:10001 /mnt/disks/work"}}, {"container": container}] != first["taskSpec"].pop("runnables")
    assert (group["taskSpec"].pop("maxRunDuration"), first["taskSpec"].pop("maxRunDuration")) == (f"{d['max_wall_clock']}s", f"{d['timeout_per_task']}s")
    assert d["max_wall_clock"] != d["timeout_per_task"]
    assert fin["job"] == job["job"]             # the machine, the disks, the account, the labels, the variables and the retries
    wrong: list = [("not SUBMITTED", {"state": "RESERVED"}), ("not SUBMITTED", {"state": "ENDED"}), ("isn't gone", {"job_gone_at": None}),
                             ("isn't gone", {"no_finalization": True}), ("isn't the one that was reserved", {"definition_sha256": "0" * 64}),
                             ("isn't the one that is leased", {"runner": "sa-runner-04@strathe-ci.iam.gserviceaccount.com"})]
    for because, changes in wrong:
        refused(because, d, r=reservation(d, **{**gone, **changes}), finalization=True)
    refused("missing", d, r="x", finalization=True)
    assert render(d, r=reservation(d, **gone, w="0.01", l_watch_s=None), finalization=True)      # its W was checked when it was reserved


def test_the_job_is_told_its_results_bucket():
    """The most restrictive input decides (A-071): so a job on our own restricted results writes there."""
    runner = "sa-runner-03@strathe-studies.iam.gserviceaccount.com"
    open_one = {"uri": "gs://strathe-data-open/a.csv", "sha256": "1" * 64, "rights_record": "ooi", "data_use_entry": "x"}
    ours = {"uri": "gs://strathe-results-restricted/results/a/b.csv", "sha256": "2" * 64, "rights_record": "partner_a_pool", "data_use_entry": "y"}
    for inputs, expected in (([], "strathe-results"), ([open_one], "strathe-results"), ([open_one, ours], "strathe-results-restricted")):
        d = small(inputs=inputs, approval="human", tier="T2", labels=example()["labels"])
        r = reservation(d, runner=runner, approval={"approver": "a", "time": "t", "build_id": "b"})
        got = render(d, r=r, project="strathe-studies", runner=runner)
        assert got["job"]["taskGroups"][0]["taskSpec"]["environment"]["variables"]["STRATHE_RESULTS_BUCKET"] == expected


def test_nothing_in_a_definition_reaches_the_script_that_runs_as_root():
    """1,000 random definitions, and one with a shell's signs in its arguments. The user is the image's own, and never root."""
    rng, seen = random.Random(7), set()
    for d in [random_definition(rng) for _ in range(1000)] + [definition(args=["; id", "$(id)", "`id`"])]:
        first, *rest = render(d)["job"]["taskGroups"][0]["taskSpec"]["runnables"]
        disk = any(x["kind"] == "new" for x in d["disks"])
        assert not disk or first == {"script": {"text": "chown 10001:10001 /mnt/disks/work"}}
        container, = rest if disk else [first]
        assert list(container) == ["container"] and container["container"]["options"] == "--user=10001:10001"
        seen.add(disk)
    assert seen == {True, False}
    users = re.findall(r"^USER (.+)$", (ROOT / "Dockerfile").read_text(encoding="utf-8"), re.M)
    assert users[-1].strip() == s.USER == "10001:10001"


def test_a_small_job_asks_for_no_more():
    job = render(small())["job"]
    task, policy = job["taskGroups"][0]["taskSpec"], job["allocationPolicy"]["instances"][0]["policy"]
    assert task["maxRetryCount"] == 0 and "lifecyclePolicies" not in task and "volumes" not in task
    assert [list(x) for x in task["runnables"]] == [["container"]]
    assert "STRATHE_WORK_DIR" not in task["environment"]["variables"]
    assert "disks" not in policy and policy["bootDisk"]["sizeGb"] == "30" and policy["provisioningModel"] == "STANDARD"


def test_the_deadline_is_in_utc_whatever_the_reservations_time_zone():
    """13:30 UTC is 19:00 at +05:30 and 08:30 at -05:00."""
    d = definition()
    for hours, start, end in ((5.5, "17:30:00+05:30", "19:00:00+05:30"), (-5, "07:00:00-05:00", "08:30:00-05:00")):
        r = reservation(d, reserved_at=f"2027-01-10T{start}", deadline=f"2027-01-10T{end}")
        assert dt.datetime.fromisoformat(r["deadline"]).utcoffset() == dt.timedelta(hours=hours)
        got = render(d, r=r)["job"]["taskGroups"][0]["taskSpec"]["environment"]["variables"]["STRATHE_DEADLINE"]
        assert got == "2027-01-10T13:30:00Z"
    refused("max_wall_clock", d, r=reservation(d, reserved_at="2027-01-10T12:00:00+00:00", deadline="2027-01-10T13:30:00-05:00"))


def test_threads_reach_the_task():
    d = small(threads={"OMP_NUM_THREADS": 4, "OPENBLAS_NUM_THREADS": 2, "OPENBLAS_CORETYPE": "Haswell", "MKL_CBWR": "COMPATIBLE"})
    got = render(d)["job"]["taskGroups"][0]["taskSpec"]["environment"]["variables"]
    assert {k: got[k] for k in d["threads"]} == {
        "OMP_NUM_THREADS": "4", "OPENBLAS_NUM_THREADS": "2", "OPENBLAS_CORETYPE": "Haswell", "MKL_CBWR": "COMPATIBLE"}


# Every place where a request may hold a value. [] is a list, * a label or variable. Anything else is refused by the test below
FIELDS = set("""parent jobId job.labels.* job.logsPolicy.destination job.taskGroups[].taskCount job.taskGroups[].parallelism
job.taskGroups[].taskCountPerNode""".split()) | {"job.taskGroups[].taskSpec." + f for f in """runnables[].container.imageUri runnables[].container.options runnables[].script.text
runnables[].container.entrypoint runnables[].container.commands[] computeResource.cpuMilli computeResource.memoryMib maxRunDuration maxRetryCount
lifecyclePolicies[].action lifecyclePolicies[].actionCondition.exitCodes[] environment.variables.* volumes[].deviceName
volumes[].mountPath volumes[].mountOptions[]""".split()} | {"job.allocationPolicy." + f for f in """location.allowedLocations[] serviceAccount.email labels.*
instances[].blockProjectSshKeys network.networkInterfaces[].network network.networkInterfaces[].subnetwork network.networkInterfaces[].noExternalIpAddress
instances[].policy.machineType instances[].policy.minCpuPlatform instances[].policy.provisioningModel instances[].policy.reservation
instances[].policy.bootDisk.type instances[].policy.bootDisk.sizeGb instances[].policy.bootDisk.image instances[].policy.disks[].deviceName
instances[].policy.disks[].newDisk.type instances[].policy.disks[].newDisk.sizeGb""".split()}


def leaves(x, at=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from leaves(v, f"{at}.{'*' if at.endswith(('labels', 'variables')) else k}".lstrip("."))
    elif isinstance(x, list):
        for v in x:
            yield from leaves(v, at + "[]")
    else:
        yield at, x


def random_definition(rng):
    approved = validate.load_approved()["machines"]
    kind = rng.choice(sorted(approved))
    m = approved[kind]
    d = definition() if rng.random() < 0.5 else small()
    d["machine"] = {"type": kind, "vcpu": m["vcpu"], "memory_bytes": m["memory_bytes"], "min_cpu_platform": rng.choice(m["min_cpu_platforms"])}
    d["task_count"] = rng.choice([1, 2, 10, 999, 100_000])
    d["parallelism"] = rng.randint(1, min(d["task_count"], 4000))
    d["resource_gate"] = {"runtime_per_task": rng.randint(1, 30), "memory_bytes": GIB, "failure_rate": 0, "agent_log_bytes": rng.randint(1, 2**15),
                          "output_bytes": rng.randint(0, 2**20), "checkpoint_bytes": rng.randint(1, 2**20) if d["checkpoint"] else 0}
    d["boot_allowance"] = rng.randint(0, 5)
    planned = (-(-d["task_count"] // d["parallelism"]) + 1) * (d["resource_gate"]["runtime_per_task"] + d["boot_allowance"])
    if 3 * planned > 2 * 1_209_600:
        d["parallelism"], planned = min(d["task_count"], 4000), 26 * 35
    for x in d["disks"]:
        x["type"], x["size_bytes"] = rng.choice(["pd-standard", "pd-balanced", "pd-ssd"]), rng.randint(30, 100) * GIB
    # More than the least. max_output_bytes keeps back max_log_bytes and the merged definition with the limits' own digits, so it needs more again
    more = {k: rng.randint(100, 1000) for k in validate.limits.FIELDS.values()} | {"max_output_bytes": rng.randint(1100, 2000)}
    d = {k: v + more[k] if k in more and v else v for k, v in least(d).items()}
    # A-106, in tenths of a second: the last round is as long as the finalization's reads and bytes, if that is more than one task
    last = max(10 * d["resource_gate"]["runtime_per_task"], 2 + d["task_count"] * (len(d["outputs"]["files"]) + 3) + d["max_output_bytes"] // 5_000_000 + 1)
    planned = 10 * (planned - d["resource_gate"]["runtime_per_task"]) + last
    d["max_wall_clock"] = max(3 * planned // 20 + 901, 1300) + rng.randint(0, 1000)
    return d


def test_a_request_never_asks_for_more_than_w_prices():
    """300 random definitions. The machines and disks are priced again from the request alone, with this test's own arithmetic, over the
    reserved lifetime. That must be W's own terms, and no other field may be there."""
    rng, seen = random.Random(11), set()
    for _ in range(300):
        d = random_definition(rng)
        assert validate.check_definition(d) == []
        q = render(d)
        group, policy = q["job"]["taskGroups"][0], q["job"]["allocationPolicy"]["instances"][0]["policy"]
        fields = dict(leaves(q))
        assert set(fields) <= FIELDS
        seen |= set(fields)
        assert group["taskCountPerNode"] == "1" and policy["reservation"] == "NO_RESERVATION"
        assert fields["job.allocationPolicy.network.networkInterfaces[].noExternalIpAddress"] is True
        series, vcpu, gib = PRICES.machines[policy["machineType"]]
        assert group["taskSpec"]["computeResource"] == {"cpuMilli": str(1000 * vcpu), "memoryMib": str(1024 * gib)}
        hours = Fraction(min(int(group["taskCount"]), int(group["parallelism"])) * (d["max_wall_clock"] + L), 3600)
        machine = vcpu * PRICES.price[f"cpu_{series}"] + gib * PRICES.price[f"memory_{series}"]
        disks = [policy["bootDisk"], *(x["newDisk"] for x in policy.get("disks", []))]
        per_hour = sum(int(x["sizeGb"]) * PRICES.price[f"disk_{x['type']}"] for x in disks) / 730
        terms = cost.worst_case_cost(d, PRICES, KEEP, L).terms
        assert terms["vms"] == cost.round_up(hours * machine, 6) and terms["disks"] == cost.round_up(hours * per_hour, 6)
    assert seen == FIELDS                       # so the list above holds nothing that is never used


# ---------------------------------------------------------------- what can't be asked for

def test_no_raw_batch_json_gets_in():
    """Batch's own fields, at the top of a definition and inside each of its parts."""
    for name, value in {
            "allocationPolicy": {}, "taskGroups": [], "instances": [], "instanceTemplate": "x", "accelerators": [{"type": "nvidia-tesla-t4"}],
            "installGpuDrivers": True, "existingDisk": "x", "volumes": [{"nfs": {}}], "gcs": {"remotePath": "b"}, "reservation": "x",
            "options": "--privileged", "username": "x", "password": "x", "secretVariables": {}, "environment": {}, "notifications": [],
            "instanceFlexibilityPolicy": {}, "placement": {}, "tags": [], "serviceAccount": {}, "priority": "99", "taskCountPerNode": "8"}.items():
        refused(f"definition: {name}: not a known field", small(**{name: value}), r=reservation(small()))
        for part in ("machine", "network", "resource_gate", "labels", "threads"):
            d = small()
            d[part] = {**d[part], name: value}
            refused(f"definition: {part}.{name}: not a known field", d, r=reservation(small()))
        d = small()
        d["disks"][0][name] = value
        refused("not a known field", d, r=reservation(small()))


@pytest.mark.parametrize("changes", [
    {"machine": {"type": "a2-highgpu-1g", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "Intel Ice Lake"}},
    {"disks": [{"kind": "boot", "type": "local-ssd", "size_bytes": 375 * GIB}]}, {"disks": []},
    {"disks": [{"kind": "boot", "type": "pd-ssd", "size_bytes": 50 * GIB}, {"kind": "existing", "type": "pd-ssd", "size_bytes": GIB}]},
    {"resources": ["cpu_vm", "boot_disk", "gpu"]}, {"network": {"external_ip": True, "private_google_access": True, "region_only": True}},
    {"tasks_per_vm": 2}, {"region": "europe-west1"}, {"provisioning": "FLEX_START"}, {"max_retry_count": 11, "retry_exit_codes": [50001]},
    {"max_retry_count": 1, "retry_exit_codes": [1]}])
def test_what_w_has_no_price_for_is_refused(changes):
    refused("definition: ", {**small(), **changes}, r=reservation(small()))


def test_a_boot_disk_that_batch_would_enlarge_is_refused():
    d = small()
    d["disks"][0]["size_bytes"] = 29 * GIB
    refused("at least 30 GiB", d)


def test_an_image_from_another_region_is_refused():
    for host in ("europe-west1", "us", "us-central10", "xus-central1"):
        refused("image: ", small(image=f"{host}-docker.pkg.dev/strathe-ci/strathe/strathe@sha256:{'a' * 64}"))


def test_the_reservation_must_be_this_jobs_and_unused():
    d = small()
    for because, changes in [
            ("not RESERVED", {"state": "RECOVERING"}), ("not RESERVED", {"state": "RELEASED"}), ("not RESERVED", {"state": "SUBMITTED"}),
            ("another job's", {"job_id": "pilot-2"}), ("max_wall_clock", {"deadline": (START + dt.timedelta(seconds=5401)).isoformat()}),
            ("max_wall_clock", {"deadline": (START + dt.timedelta(seconds=5399)).isoformat()}), ("deadline isn't a time", {"deadline": None}),
            ("deadline isn't a time", {"deadline": "2027-01-10T13:15:00"}), ("reserved_at isn't a time", {"reserved_at": "yesterday"}),
            ("holds W", {"w": "0.01"}), ("holds W", {"w": None}), ("L_watch", {"l_watch_s": None}), ("holds W", {"l_watch_s": 3600})]:
        refused(because, d, r=reservation(d, **changes))
    refused("reservation: missing", d, r="x")
    for rid in ("", RID[:-1], RID + "0", RID.upper(), RID + "\n", None, "../" + RID):
        refused("malformed ID", d, rid=rid)


def test_a_definition_that_grew_after_the_reservation_is_refused():
    r = reservation(small())
    for bigger in ({"parallelism": 5}, {"max_log_bytes": 2 * GIB, "max_output_bytes": 4 * GIB},
                   {"machine": {"type": "n2-standard-8", "vcpu": 8, "memory_bytes": 32 * GIB, "min_cpu_platform": "Intel Ice Lake"}},
                   {"disks": [{"kind": "boot", "type": "pd-ssd", "size_bytes": 100 * GIB}]}):
        refused("holds W", small() | bigger, r=r)


def test_a_definition_that_was_changed_after_the_reservation_is_refused():
    """Whatever it is, even if W stays the same."""
    r = reservation(small())
    same_w = {"image": f"us-central1-docker.pkg.dev/strathe-ci/strathe/strathe@sha256:{'b' * 64}", "args": ["-m", "other"], "command": "sh",
              "timeout_per_task": 1201, "git_sha": "2" * 40, "vm_overhead": "0.20", "purpose": "Another one", "max_cost_usd_hard": "10.00",
              "seeds": {"job_seed": 8, "task_seed_rule": "philox-6c"}}
    for name, value in same_w.items():
        d = small(**{name: value})
        assert d[name] != small()[name] and reservation(d)["w"] == r["w"]
        refused("isn't the one that was reserved", d, r=r)
    d = small()
    assert render({k: d[k] for k in reversed(d)}, r=r)                  # the order of the fields means nothing
    for bad in (None, "", "0" * 64):
        refused("isn't the one that was reserved", d, r={**r, "definition_sha256": bad})


def test_only_the_leased_runner_account_is_used():
    d = small()
    for other in ("sa-runner-04@strathe-ci.iam.gserviceaccount.com", None):
        refused("isn't the one that is leased", d, r=reservation(d, runner=other))
    refused("isn't the one that is leased", d, runner="sa-runner-04@strathe-ci.iam.gserviceaccount.com")


def test_a_job_that_needs_a_person_isnt_rendered_without_one():
    d = small(approval="human")
    refused("approval: ", d)
    assert render(d, r=reservation(d, approval={"approver": "a person", "time": "t", "build_id": "b"}))


def test_the_place_is_checked():
    places: list[tuple[str, dict]] = [
            ("^project:", {"project": "Strathe"}), ("^project:", {"project": "x/y"}), ("^project:", {"project": None}), ("runner", {"runner": None}),
            ("runner", {"runner": "sa-runner-03@strathe-studies.iam.gserviceaccount.com"}),
            ("runner", {"runner": "sa-build@strathe-ci.iam.gserviceaccount.com"}), ("runner", {"runner": AT["runner"] + "\n"}),
            ("runner", {"runner": "123-compute@developer.gserviceaccount.com"}), ("^network", {"network": ""}),
            ("^network", {"network": "a/../b"}), ("subnetwork", {"subnetwork": "Jobs"}), ("subnetwork", {"subnetwork": None}),
            *(("^coordinator", {"coordinator": x}) for x in ("", None, "http://a.run.app", "https://a", "https://a.run.app/x", "https://a.run.app\n"))]
    for because, at in places:
        refused(because, small(), r=reservation(small(), runner=at.get("runner", AT["runner"])), **at)     # even if it is the leased one
    assert [f.name for f in dataclasses.fields(s.Place)] == list(AT)    # nothing else can be passed in


@pytest.mark.parametrize("secret", [
    "ya29." + "a" * 30, "AIza" + "b" * 35, "GOCSPX-" + "c" * 10, "eyJhbGciOi.eyJzdWIi.sig", "-----BEGIN PRIVATE" + " KEY-----",
    "-----BEGIN RSA PRIVATE" + " KEY-----", "ghp_" + "d" * 36, "github_pat_" + "e" * 20, "AKIA" + "F" * 16, "GOOG1" + "G" * 20])
def test_a_credential_is_refused_wherever_it_is(secret):
    refused("looks like a credential", small(args=["--token", f"x={secret}"]))
    refused("looks like a credential|definition: command: ", small(command=secret))      # a key has spaces, so it isn't one word


def test_ordinary_arguments_are_passed_as_they_are():
    args = ["-c", 'print("é $HOME ${X} \'q\'")', "a" * 64, "--sha=" + "0f" * 20, "gs://strathe-data-open/x", "AIzawa", ""]
    d = small(args=[a for a in args if a])
    assert render(d)["job"]["taskGroups"][0]["taskSpec"]["runnables"][0]["container"]["commands"] == args[:-1]


def test_the_longest_request_that_is_accepted_fits_into_batch():
    """Google's limit is 1 MB "roughly" (https://docs.cloud.google.com/batch/quotas), so we stay at half of it, and a few kB."""
    d = definition()
    room = validate.MAX_WORDS - len(json.dumps([d["image"], "python", *["x" * 120_000] * 3, *[""] * 1000]))
    d["args"] = ["x" * 120_000] * 3 + ["y" * (room // 1000)] * 1000
    assert 490_000 < len(json.dumps([d["image"], "python", *d["args"]])) <= 500_000
    assert len(json.dumps(render(d))) < 505_000
    refused("over 500000 bytes", {**d, "args": [*d["args"], "z" * 10_000]})


def test_a_real_reservation_can_be_rendered():
    """The documents of reservations.py and this module fit together, from the reservation to the create request."""
    import test_reservations as t
    store, batch, d, sent = t.FakeStore(), t.FakeBatch(), definition(max_estimated_cost_usd="9.00"), []
    runners = tuple(f"sa-runner-{i:02}@strathe-ci.iam.gserviceaccount.com" for i in (3, 1, 2, 4))
    r = t.module(t.SOURCE)                      # a copy whose _request() is no stand-in
    settings = r.Settings("strathe-ci", "50.00", "1.00", "20.00", 2, t.MIN, 2 * t.MIN, runners, network=AT["network"], subnetwork=AT["subnetwork"],
                          address=AT["coordinator"])
    r.open_budget(store)
    rid = r.reserve(store, d, PRICES, KEEP, L, settings, lambda: START).reservation_id
    request = render(d, r=store.docs[f"reservations/{rid}"], rid=rid)
    batch.create = lambda name, spec: sent.append((name, spec)) or "uid"
    before = copy.deepcopy(store.docs)
    for other in ({**d, "args": ["-m", "other"]}, {**d, "task_count": 0}):
        with pytest.raises(cost.Refused):
            r.submit(store, batch, rid, other, settings, PRICES, KEEP, lambda: START)
    with pytest.raises(cost.Refused, match="network"):
        r.submit(store, batch, rid, d, dataclasses.replace(settings, network=""), PRICES, KEEP, lambda: START)
    assert sent == [] and store.docs == before          # so the reservation can still be given back
    assert r.submit(store, batch, rid, d, settings, PRICES, KEEP, lambda: START) == "SUBMITTED"
    assert sent == [(request["jobId"], request)] and json.loads(json.dumps(request)) == request
    refused("not RESERVED", d, r=store.docs[f"reservations/{rid}"], rid=rid)

    # and its finalization, days later, with a newer price table
    dearer, sent[:] = dataclasses.replace(PRICES, price={k: 2 * v for k, v in PRICES.price.items()}), []
    store.docs[f"reservations/{rid}"].update(job_ended_at=START.isoformat(), job_gone_at=START.isoformat())
    before = copy.deepcopy(store.docs)
    with pytest.raises(cost.Refused, match="isn't the one that was reserved"):
        r.start_finalization(store, batch, rid, {**d, "args": ["-m", "other"]}, settings, dearer, KEEP, lambda: START)
    assert sent == [] and store.docs == before
    assert r.start_finalization(store, batch, rid, d, settings, dearer, KEEP, lambda: START) == "STARTED"
    (name, fin), = sent
    assert name == fin["jobId"] == f"fin-{rid}" and fin == render(d, r=before[f"reservations/{rid}"], rid=rid, finalization=True)


# ---------------------------------------------------------------- each rule, broken on purpose

W = test_the_whole_request
MORE = test_a_request_never_asks_for_more_than_w_prices
ROOTLESS = test_nothing_in_a_definition_reaches_the_script_that_runs_as_root
OURS = test_the_reservation_must_be_this_jobs_and_unused
FIN = test_the_finalization_is_one_task_of_our_program_on_the_same_machine
TIER = test_the_tier_decides_the_project_and_a_study_has_an_approval
BREAKS = [
    ("if finalization else (d[\"command\"], *d[\"args\"])", "if False else (d['command'], *d['args'])", FIN), ('FINALIZE = "--finalize"', 'FINALIZE = "--finalise"', FIN),
    ('"taskCount": "1" if finalization else', '"taskCount": "1" if False else', FIN), ('"parallelism": "1" if finalization else', '"parallelism": "1" if False else', FIN),
    ("(finalization_name if finalization else job_name)", "job_name", FIN), ("state = RESERVED if first else SUBMITTED", "state = r.get('state')", FIN),
    ('or r.get("job_gone_at") and not r.get("no_finalization")', 'or r.get("job_gone_at")', FIN), ('or r.get("job_gone_at") and not r.get("no_finalization")', 'or not r.get("no_finalization")', FIN),
    ("    if first:\n        w = cost", "    if True:\n        w = cost", FIN), ("if first or not isinstance(r, dict) or", "if first or", FIN),
    ('at.project == (validate.CI if d["tier"] == "T1" else validate.STUDIES)', "True", TIER), ('(validate.CI if d["tier"] == "T1" else validate.STUDIES)', '(validate.STUDIES if d["tier"] == "T2" else validate.CI)', TIER),
    ('at.project != validate.STUDIES or r.get("approval")', "True", TIER), (', "blockProjectSshKeys": True}', "}", W), (', "blockProjectSshKeys": True}', ', "blockProjectSshKeys": False}', W),
    ('"STRATHE_COMMIT": d["git_sha"], ', "", W), ('"STRATHE_DEFINITION_SHA256": reservation["definition_sha256"],', "", W),
    ('"STRATHE_RESULTS_BUCKET": results_bucket(d)', '"STRATHE_RESULTS_BUCKET": "strathe-results"', test_the_job_is_told_its_results_bucket),
    ('"STRATHE_COORDINATOR": at.coordinator', '"STRATHE_COORDINATOR": ""', test_the_whole_request), ('    _need(isinstance(at.coordinator, str) and', "    _need(True or", test_the_place_is_checked),
    ('r"https://[a-z0-9-]+', 'r"https?://[a-z0-9-]+', test_the_place_is_checked),
    ("    _need(not wrong,", "    _need(True,", test_no_raw_batch_json_gets_in),
    ("    _need(not wrong,", "    _need(True,", test_a_boot_disk_that_batch_would_enlarge_is_refused),
    ("    _need(not wrong,", "    _need(True,", test_an_image_from_another_region_is_refused),
    ('r"[0-9a-f]{32}"', 'r"(?s).*"', OURS), ("    _need(isinstance(r, dict),", "    _need(True,", OURS),
    ('r.get("state") == state,', "True,", OURS), ('r.get("job_id") == d["labels"]["job_id"],', "True,", OURS),
    ('deadline - start == dt', "deadline - start <= dt", OURS), ('deadline - start == dt', "deadline - start >= dt", OURS),
    (" and t.tzinfo is not None", "", OURS), ('r.get("w") == str(w.total),', "True,", OURS),
    ('r.get("w") == str(w.total),', "True,", test_a_definition_that_grew_after_the_reservation_is_refused),
    ('keep, r.get("l_watch_s"))', "keep, 1800)", OURS),
    ('r.get("definition_sha256") == definition_sha256(d)', "True", test_a_definition_that_was_changed_after_the_reservation_is_refused),
    ('at.runner == r.get("runner")', "True", test_only_the_leased_runner_account_is_used),
    ('d["approval"] == "none" or r.get("approval")', "True", test_a_job_that_needs_a_person_isnt_rendered_without_one),
    ('r"[a-z][a-z0-9-]{4,28}[a-z0-9]"', 'r".*"', test_the_place_is_checked),
    ("sa-runner-[0-9]{{2}}@{at.project}", "sa-runner-[0-9]{{2}}@[a-z-]+", test_the_place_is_checked),
    ("sa-runner-[0-9]{{2}}@{at.project}", "sa-[a-z0-9-]+@{at.project}", test_the_place_is_checked),
    ("re.fullmatch(NAME, getattr(at, name))", "True", test_the_place_is_checked),
    ('("network", "subnetwork"):', '("network",):', test_the_place_is_checked),
    (', "mountOptions": ["rw", "async"]', "", W), ('"mountOptions": ["rw", ', '"mountOptions": ["ro", ', W),
    (', "options": f"--user={USER}"', "", W), ('USER = "10001:10001"', 'USER = "0:0"', ROOTLESS), ('["runnables"].insert(0, ', '["runnables"].append(', ROOTLESS),
    ('f"chown {USER} /mnt', 'f"chown -R {USER} /mnt', W), ('/mnt/disks/{WORK}"}})', '/mnt/disks/{WORK} # {d[\'args\']}"}})', ROOTLESS),
    ('"entrypoint": program, ', "", W), ('x["size_bytes"] // GIB', 'x["size_bytes"] // 10**9', W),
    ('m["vcpu"] * 1000', 'm["vcpu"] * 500', MORE), ('m["memory_bytes"] // MIB', 'm["memory_bytes"] // 10**6', MORE),
    ("d['max_wall_clock' if finalization else 'timeout_per_task']", "d['max_wall_clock']", W), ("d['max_wall_clock' if finalization else 'timeout_per_task']", "d['timeout_per_task']", FIN), ('"maxRetryCount": retries,', '"maxRetryCount": 10,', W),
    ("    if retries:\n", "    if True:\n", test_a_small_job_asks_for_no_more), ("    if retries:\n", "    if False:\n", W),
    ('"RETRY_TASK"', '"FAIL_TASK"', W), ('"provisioningModel": d["provisioning"],', "", W), ('"minCpuPlatform": m["min_cpu_platform"], ', "", W),
    ('        "reservation": "NO_RESERVATION"}', "        }", MORE), ("    if new:", "    if False:", MORE),
    ('"taskCountPerNode": "1"', '"taskCountPerNode": "2"', MORE), ('                        "taskCountPerNode": "1"}],', "                        }],", MORE),
    ('else str(d["parallelism"])', 'else str(d["task_count"])', MORE),
    ("[f\"regions/{d['region']}\"]", '["regions/us-east1"]', W), ('            "serviceAccount": {"email": at.runner}, ', "            ", W),
    ('            "labels": dict(d["labels"]),    #', "            #", W), ('        "labels": dict(d["labels"]),        #', "        #", W),
    ('"noExternalIpAddress": True', '"noExternalIpAddress": False', MORE), ('"destination": "CLOUD_LOGGING"', '"destination": "PATH"', W),
    ("deadline.astimezone(dt.timezone.utc)", "(deadline + dt.timedelta(seconds=1))", W),
    ('dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")', "dt.timezone.utc).isoformat()", W),
    ("deadline.astimezone(dt.timezone.utc)", "deadline", test_the_deadline_is_in_utc_whatever_the_reservations_time_zone),
    ("**{k: str(v) for k, v in d[\"threads\"].items()}", "**{}", test_threads_reach_the_task),
    ("**{k: str(v) for k", "**{k: v for k", test_threads_reach_the_task),
    ("_need(not SECRETS.search(json.dumps(job)),", "_need(True,", lambda: test_a_credential_is_refused_wherever_it_is("GOCSPX-x")),
    ("(finalization_name if finalization else job_name)(reservation_id)", 'd["name"]', test_a_real_reservation_can_be_rendered),
]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, test = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in render.py {SOURCE.count(old)} times"
    test()                                      # passes on the real code
    monkeypatch.setitem(globals(), "s", module(SOURCE.replace(old, new)))
    try:
        test()
    except NameError:                           # the break itself is wrong, so it shows nothing
        raise
    except (Exception, pytest.fail.Exception):
        return
    pytest.fail(f"{test} doesn't notice {new!r}")
