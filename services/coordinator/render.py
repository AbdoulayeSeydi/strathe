"""The request that creates a job in Google Batch, from a validated definition and its reservation (plan section 2c; P-0.13 d).

Only this module writes a Batch specification, and nobody can hand one in. It renders the job, rsv-<id>, and its finalization, fin-<id>
(A-101): one task on the same machine, disks and account, which runs our task program with FINALIZE. Each field comes from the definition, the reservation, the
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
from services.coordinator.reservations import RESERVED, SUBMITTED, definition_sha256, finalization_name, job_name
from services.coordinator.tokens import PROGRAM, results_bucket

GIB, MIB = 2**30, 2**20
IMAGE = "batch-cos"                         # Batch's Container-Optimized OS, its default for jobs that only run containers. Our first script needs
                                            # only sh and chown. No page says that it can't run there; the first real job shows it (T0-13)
USER = "10001:10001"                        # the image's own user (Dockerfile). Named here too, so that no image runs as root
WORK = "work"                               # the device name of the new disk
FINALIZE = "--finalize"                     # tells our task program (T0-11Q) to call finalize() instead of a task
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
    coordinator: str                        # its address, where the job asks for its token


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


def _check(d: dict, reservation_id: str, r: dict, at: Place, prices, keep, finalization: bool) -> dt.datetime:
    """Refuse whatever wasn't validated or isn't what was reserved. Returns the deadline.

    The finalization comes hours or days later. By its hash its definition is the one that passed here and was reserved, so a newer price
    table or a newer list of approved machines doesn't refuse it: the job has run, and W holds what its finalization can cost."""
    first = not finalization
    wrong = validate.check_definition(d) if first or not isinstance(r, dict) or r.get("definition_sha256") != definition_sha256(d) else []
    _need(not wrong, "definition: " + "; ".join(wrong))

    _need(isinstance(reservation_id, str) and re.fullmatch(r"[0-9a-f]{32}", reservation_id), "reservation: malformed ID")
    _need(isinstance(r, dict), "reservation: missing")
    state = RESERVED if first else SUBMITTED
    _need(r.get("state") == state, f"reservation: it is {r.get('state')}, not {state}")
    _need(first or r.get("job_gone_at") and not r.get("no_finalization"), "reservation: its job isn't gone, or no finalization may start any more")
    _need(r.get("job_id") == d["labels"]["job_id"], "reservation: it is another job's")
    deadline, start = _time(r.get("deadline"), "deadline"), _time(r.get("reserved_at"), "reserved_at")
    _need(deadline - start == dt.timedelta(seconds=d["max_wall_clock"]), "reservation: its deadline isn't this definition's max_wall_clock")
    if first:
        w = cost.worst_case_cost(d, prices, keep, r.get("l_watch_s"))
        _need(r.get("w") == str(w.total), f"reservation: it holds W ${r.get('w')}, but this definition's W is ${w.total}")
    _need(r.get("definition_sha256") == definition_sha256(d), "definition: it isn't the one that was reserved")
    _need(d["approval"] == "none" or r.get("approval"), "approval: the definition needs a person's approval, and the reservation has none")

    _need(isinstance(at.project, str) and re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", at.project), "project: malformed")
    # Section 2c: T1 runs in strathe-ci, T2 and T3 in strathe-studies, where a job exists only through an approved build (A-101)
    _need(at.project == (validate.CI if d["tier"] == "T1" else validate.STUDIES), "definition: its tier doesn't run in this project")
    _need(at.project != validate.STUDIES or r.get("approval"), "approval: a study needs a person's approval, and the reservation has none")
    _need(isinstance(at.runner, str) and re.fullmatch(rf"sa-runner-[0-9]{{2}}@{at.project}\.iam\.gserviceaccount\.com", at.runner),
          "runner: must be one of this project's sa-runner accounts")
    _need(at.runner == r.get("runner"), "runner: it isn't the one that is leased to this reservation")
    for name in ("network", "subnetwork"):
        _need(isinstance(getattr(at, name), str) and re.fullmatch(NAME, getattr(at, name)), f"{name}: malformed")
    _need(isinstance(at.coordinator, str) and re.fullmatch(r"https://[a-z0-9-]+(\.[a-z0-9-]+)+", at.coordinator), "coordinator: its address is malformed")
    return deadline


def _disk(x: dict) -> dict:
    return {"type": x["type"], "sizeGb": str(x["size_bytes"] // GIB)}


def batch_request(d: dict, reservation_id: str, reservation: dict, at: Place, prices, keep, finalization: bool = False) -> dict:
    """The parent, the job ID and the body for projects.locations.jobs/create. Raises cost.Refused, with the reason."""
    deadline = _check(d, reservation_id, reservation, at, prices, keep, finalization)
    m, retries = d["machine"], d["max_retry_count"]
    boot, new = ([x for x in d["disks"] if x["kind"] == k] for k in ("boot", "new"))
    variables = {**{k: str(v) for k, v in d["threads"].items()},
                 "STRATHE_JOB_ID": d["labels"]["job_id"], "STRATHE_RESERVATION_ID": reservation_id,
                 "STRATHE_COMMIT": d["git_sha"], "STRATHE_DEFINITION_SHA256": reservation["definition_sha256"],
                 "STRATHE_RESULTS_BUCKET": results_bucket(d), "STRATHE_COORDINATOR": at.coordinator,
                 # From the reservation, in whole seconds, never later. The task's own guard reads it.
                 "STRATHE_DEADLINE": deadline.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    program, *arguments = (*PROGRAM, FINALIZE) if finalization else (d["command"], *d["args"])
    task = {
        "runnables": [{"container": {"imageUri": d["image"], "entrypoint": program, "commands": arguments, "options": f"--user={USER}"}}],
        "computeResource": {"cpuMilli": str(m["vcpu"] * 1000), "memoryMib": str(m["memory_bytes"] // MIB)},     # the whole machine
        # Of one attempt; Batch has no field for the job's own deadline. The finalization reads every task's files, so one task's time could be
        # too short, and it can't be started twice. It gets max_wall_clock, which W pays for, and its own guard ends it at the deadline.
        "maxRunDuration": f"{d['max_wall_clock' if finalization else 'timeout_per_task']}s",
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
        # To write on a new disk, Google asks for "rw"; "async" stands beside it in its example. What happens without them it doesn't say:
        # https://docs.cloud.google.com/batch/docs/create-run-job-storage, read 30 Dec 2026
        task["volumes"] = [{"deviceName": WORK, "mountPath": f"/mnt/disks/{WORK}", "mountOptions": ["rw", "async"]}]
        variables["STRATHE_WORK_DIR"] = f"/mnt/disks/{WORK}"
        # A new ext4 disk belongs to root, so USER couldn't write there. Batch runs a script as root, in this order, and nothing after one
        # that fails (the reference under runAsNonRoot, runnables and alwaysRun, read 30 Dec 2026). A fixed text: a definition has no say in it.
        task["runnables"].insert(0, {"script": {"text": f"chown {USER} /mnt/disks/{WORK}"}})
    job = {
        "taskGroups": [{"taskSpec": task, "taskCount": "1" if finalization else str(d["task_count"]),
                        "parallelism": "1" if finalization else str(d["parallelism"]),
                        "taskCountPerNode": "1"}],          # one task on each VM (A-062)
        "allocationPolicy": {
            "location": {"allowedLocations": [f"regions/{d['region']}"]},
            "instances": [{"policy": policy, "blockProjectSshKeys": True}],      # by default whoever writes the project's metadata may log in
            "serviceAccount": {"email": at.runner},         # if left out, Batch takes the project's default account
            "labels": dict(d["labels"]),    # on the VMs and disks: for the bill and the sweep
            "network": {"networkInterfaces": [{
                "network": f"projects/{at.project}/global/networks/{at.network}",
                "subnetwork": f"projects/{at.project}/regions/{d['region']}/subnetworks/{at.subnetwork}",
                "noExternalIpAddress": True}]}},            # the default is an external address
        "labels": dict(d["labels"]),        # on the job and its log entries
        "logsPolicy": {"destination": "CLOUD_LOGGING"}}     # by default the logs are lost
    _need(not SECRETS.search(json.dumps(job)), "definition: something in it looks like a credential, and a job can be read")
    return {"parent": f"projects/{at.project}/locations/{d['region']}", "jobId": (finalization_name if finalization else job_name)(reservation_id), "job": job}
