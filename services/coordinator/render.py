"""The request that creates a job in Google Batch, from a validated definition and its reservation (plan section 2c; P-0.13 d).

Only this module writes a Batch specification, and nobody can hand one in. Each field comes from the definition, the reservation, the
project's settings (Place) or a fixed rule, which is named beside it. Pure: no network, no clock.

Fields: https://docs.cloud.google.com/batch/docs/reference/rest/v1/projects.locations.jobs. Boot disks and VM images:
https://docs.cloud.google.com/batch/docs/vm-os-environment-overview. VMs without an external address:
https://docs.cloud.google.com/batch/docs/job-without-external-access. All read 26 Dec 2026."""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass

from jobs.schema import validate
from services.coordinator import cost
from services.coordinator.reservations import RESERVED, job_name

GIB, MIB = 2**30, 2**20
MIN_BOOT_GIB = 30                           # Batch's smallest boot disk
IMAGE = "batch-cos"                         # Batch's Container-Optimized OS, its default for jobs that only run containers
WORK = "work"                               # the device name of the new disk
NAME = r"[a-z](?:[-a-z0-9]{0,61}[a-z0-9])?"                  # RFC 1035, as Compute Engine wants for networks
# Forms that only a credential has. A secret in any other form isn't recognised.
SECRETS = re.compile(r"ya29\.|AIza[0-9A-Za-z_-]{35}|GOCSPX-|eyJ[\w-]+\.eyJ|-----BEGIN [A-Z ]*PRIVATE KEY|gh[opsur]_[0-9A-Za-z]{36}|github_pat_"
                     r"|A(?:KIA|SIA)[0-9A-Z]{16}|GOOG1[0-9A-Z]{20}")


@dataclass(frozen=True)
class Place:
    """Where the job runs. `runner` is the service account leased to this job, and to no other (A-067)."""
    project: str
    runner: str
    network: str
    subnetwork: str                         # in the job's region, with Private Google Access on


def _need(ok, why):
    if not ok:
        raise cost.Refused(why)


def _time(value, name) -> dt.datetime:
    try:
        t = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        t = None
    _need(t is not None and t.tzinfo is not None, f"reservation: {name} isn't a time with a time zone")
    return t


def _check(d: dict, reservation_id: str, r: dict, at: Place, prices, keep) -> dt.datetime:
    """Refuse whatever wasn't validated or isn't what was reserved. Returns the deadline."""
    wrong = validate.check_definition(d)
    _need(not wrong, "definition: " + "; ".join(wrong))
    boot = next(x for x in d["disks"] if x["kind"] == "boot")
    _need(boot["size_bytes"] >= MIN_BOOT_GIB * GIB, f"disks: Batch's boot disks have at least {MIN_BOOT_GIB} GiB")
    _need(d["image"].startswith(d["region"] + "-docker.pkg.dev/"), "image: must be in the job's region, because W has no price for another's")

    _need(isinstance(reservation_id, str) and re.fullmatch(r"[0-9a-f]{32}", reservation_id), "reservation: malformed ID")
    _need(isinstance(r, dict), "reservation: missing")
    _need(r.get("state") == RESERVED, f"reservation: it is {r.get('state')}, not {RESERVED}")
    _need(r.get("job_id") == d["labels"]["job_id"], "reservation: it is another job's")
    deadline, start = _time(r.get("deadline"), "deadline"), _time(r.get("reserved_at"), "reserved_at")
    _need(deadline - start == dt.timedelta(seconds=d["max_wall_clock"]), "reservation: its deadline isn't this definition's max_wall_clock")
    w = cost.worst_case_cost(d, prices, keep, r.get("l_watch_s"))
    _need(r.get("w") == str(w.total), f"reservation: it holds W ${r.get('w')}, but this definition's W is ${w.total}")
    _need(d["approval"] == "none" or r.get("approval"), "approval: the definition needs a person's approval, and the reservation has none")

    _need(isinstance(at.project, str) and re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", at.project), "project: malformed")
    _need(isinstance(at.runner, str) and re.fullmatch(rf"sa-runner-[0-9]{{2}}@{at.project}\.iam\.gserviceaccount\.com", at.runner),
          "runner: must be one of this project's sa-runner accounts")
    for name in ("network", "subnetwork"):
        _need(isinstance(getattr(at, name), str) and re.fullmatch(NAME, getattr(at, name)), f"{name}: malformed")
    return deadline


def _disk(x: dict) -> dict:
    return {"type": x["type"], "sizeGb": str(x["size_bytes"] // GIB)}


def batch_request(d: dict, reservation_id: str, reservation: dict, at: Place, prices, keep) -> dict:
    """The parent, the job ID and the body for projects.locations.jobs/create. Raises cost.Refused, with the reason."""
    deadline = _check(d, reservation_id, reservation, at, prices, keep)
    m, retries = d["machine"], d["max_retry_count"]
    boot, new = ([x for x in d["disks"] if x["kind"] == k] for k in ("boot", "new"))
    variables = {**{k: str(v) for k, v in d["threads"].items()},
                 "STRATHE_JOB_ID": d["labels"]["job_id"], "STRATHE_RESERVATION_ID": reservation_id,
                 # From the reservation, in whole seconds, never later. The task's own guard reads it.
                 "STRATHE_DEADLINE": deadline.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    task = {
        "runnables": [{"container": {"imageUri": d["image"], "entrypoint": d["command"], "commands": list(d["args"])}}],
        "computeResource": {"cpuMilli": str(m["vcpu"] * 1000), "memoryMib": str(m["memory_bytes"] // MIB)},     # the whole machine
        "maxRunDuration": f"{d['timeout_per_task']}s",      # of one attempt; Batch has no field for the job's own deadline
        "maxRetryCount": retries,
        "environment": {"variables": variables}}
    # Is a failure with any other exit code final? https://docs.cloud.google.com/batch/docs/automate-task-retries says yes, and so does
    # the reference under Action. Under lifecyclePolicies[] it says that the default policy then applies, which retries every failure.
    # Only a real job can settle it (T0-11).
    if retries:
        task["lifecyclePolicies"] = [{"action": "RETRY_TASK", "actionCondition": {"exitCodes": list(d["retry_exit_codes"])}}]
    policy = {
        "machineType": m["type"], "minCpuPlatform": m["min_cpu_platform"], "provisioningModel": d["provisioning"],
        "bootDisk": {**_disk(boot[0]), "image": IMAGE},
        "reservation": "NO_RESERVATION"}    # by default a VM uses any reservation that fits
    if new:
        policy["disks"] = [{"deviceName": WORK, "newDisk": _disk(new[0])}]
        task["volumes"] = [{"deviceName": WORK, "mountPath": f"/mnt/disks/{WORK}"}]
        variables["STRATHE_WORK_DIR"] = f"/mnt/disks/{WORK}"
    job = {
        "taskGroups": [{"taskSpec": task, "taskCount": str(d["task_count"]), "parallelism": str(d["parallelism"]),
                        "taskCountPerNode": "1"}],          # one task on each VM (A-062)
        "allocationPolicy": {
            "location": {"allowedLocations": [f"regions/{d['region']}"]},
            "instances": [{"policy": policy}],
            "serviceAccount": {"email": at.runner},         # if left out, Batch takes the project's default account
            "labels": dict(d["labels"]),    # on the VMs and disks: for the bill and the sweep
            "network": {"networkInterfaces": [{
                "network": f"projects/{at.project}/global/networks/{at.network}",
                "subnetwork": f"projects/{at.project}/regions/{d['region']}/subnetworks/{at.subnetwork}",
                "noExternalIpAddress": True}]}},            # the default is an external address
        "labels": dict(d["labels"]),        # on the job and its log entries
        "logsPolicy": {"destination": "CLOUD_LOGGING"}}     # by default the logs are lost
    _need(not SECRETS.search(json.dumps(job)), "definition: something in it looks like a credential, and a job can be read")
    return {"parent": f"projects/{at.project}/locations/{d['region']}", "jobId": job_name(reservation_id), "job": job}
