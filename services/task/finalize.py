"""The finalization of a job: verify every committed task, then create manifest.json, once (plan section 2c; T0-11D).

finalize() reads every COMPLETE.json, every committed file and every attempt's records, and returns the manifest. It creates none if
something is missing or wrong, because a result is citable only with a complete manifest. Running it again after it has succeeded
returns the manifest that is there, if it is of the same definition, commit and image.

The coordinator writes two files into the job's folder, each once (A-103). definition.json is the merged definition, and facts.json, which
limits.facts_file() makes, says what the bucket can't show:
    project, job_definition_sha256, uv_lock_sha256, approval, cancellation, logs and cost: as in jobs/schema/manifest.schema.json
    classes         {output file: "A", "B" or "C"} (plan section 2d), for each of the definition's outputs.files
    registry_codes  the partners' codes in the metadata of definition.json: also those that came with our own earlier results
    batch           for each task in order {"events", "dropped", "shortened"}: Batch's own list of events, as limits.batch_events() keeps it

How an attempt ended is its own word, from end.json. Without one, _ends() looks for it in Batch's list, by the number that Batch gave the
attempt. If that list doesn't hold together it is unknown, which the manifest says; finished work is never refused for it.

Each log must be in the bucket with the size and MD5 that the facts give. Its SHA-256 is the coordinator's word: the log isn't read here.

Attempts that didn't commit stay in the bucket and are listed as orphaned. Their files aren't in `outputs`, which names the job's results.
If two attempts of a task made different files, there is no manifest; that of a cancelled job, which is never citable, names them instead.

`requests` is an upper bound on what the job sent until manifest.json was created: what each end.json reports; the whole share of an
attempt that reported nothing, and of each that Batch lists or, without a usable list, may have started; the tries to read
definition.json and to store start.json of every other attempt that the definition allows, because a list can lack an attempt, or all of them, without looking wrong; those kept
back for the coordinator; and all that is kept back for the finalization, as if Batch ran it as often as the definition's max_retry_count
allows. A run can't know how many came before it, so it always counts the most."""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import re
import time
from pathlib import Path

from jobs.schema import limits
from jobs.schema.limits import encode, finalize_requests
from services.task.attempt import ATTEMPT_ID, OWN, check_reservation, read_commit, shares, stamp, task_folder, task_seed, verify_commit
from services.task.storage import DISAGREE, LIMIT, REFUSED, TRIES, Exists, Limits, Metered, Missing, Stop, hashes, utcnow

_spec = importlib.util.spec_from_file_location("strathe_job_schema", Path(__file__).resolve().parents[2] / "jobs" / "schema" / "validate.py")
schema = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(schema)

COPIED = ("project", "job_definition_sha256", "uv_lock_sha256", "approval", "cancellation", "logs", "cost")
FACTS = {*COPIED, "classes", "registry_codes", "batch"}
FIELDS = schema.load_schema("manifest.schema.json")["properties"]
NUMBER = {"type": "integer", "minimum": 0}
FORMS = {**{k: FIELDS[k] for k in COPIED}, "registry_codes": {"type": "array", "items": {"type": "string", "pattern": schema.CODE}}}
BATCHS_OWN = range(50001, 50007)     # exit codes that Batch gives by itself: https://docs.cloud.google.com/batch/docs/troubleshooting, 27 Dec 2026
UNKNOWN = {"ended_at": None, "exit_code": None, "preempted": None, "ending": "unknown"}


def _check_facts(facts: dict, d: dict) -> None:
    """Each fact has the form that the manifest wants, so that nothing below stops on it halfway."""
    if set(facts) != FACTS:
        raise Stop(REFUSED, f"facts: missing or unknown: {sorted(set(facts) ^ FACTS)}")
    if not isinstance(facts["classes"], dict) or set(facts["classes"]) != set(d["outputs"]["files"]):
        raise Stop(REFUSED, "facts.classes: must name exactly the definition's output files")
    errors = [e for k, form in FORMS.items() for e in schema.field_errors(facts[k], form, f"facts.{k}")]
    lists = facts["batch"] if isinstance(facts["batch"], list) else []
    if len(lists) != d["task_count"] or not all(isinstance(x, dict) and set(x) == {"events", "dropped", "shortened"} and isinstance(x["events"], list)
                                                and not schema.field_errors([x["dropped"], x["shortened"]], {"type": "array", "items": NUMBER}) for x in lists):
        errors.append("facts.batch: must have {events, dropped, shortened} for each task")
    if isinstance(facts["logs"], list) and len(facts["logs"]) > 1:
        errors.append(f"facts.logs: {len(facts['logs'])} files, but the job's limits keep back one exported log before manifest.json")
    if d["approval"] == "human" and facts["approval"] is None:
        errors.append("facts.approval: the definition asks for a person's approval, and there is none")
    if errors:
        raise Stop(REFUSED, errors[0])


def _fixed(io: Metered, bucket: str, name: str) -> tuple[dict, dict]:
    """One of the coordinator's two files, and its size and hashes."""
    try:
        raw = io.read(bucket, name)
        value = schema.read_manifest(raw)
        if not isinstance(value, dict):
            raise ValueError("it isn't an object")
    except Missing:
        raise Stop(REFUSED, f"{name} isn't there") from None
    except ValueError as e:
        raise Stop(REFUSED, f"{name}: {e}") from None
    return value, hashes(raw)


def _instant(text) -> tuple[dt.datetime, str] | None:
    """Batch's time as (its whole second, its nine decimals), which compare in order. None if it isn't one."""
    m = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z", text, re.ASCII) if isinstance(text, str) else None
    if not m:
        return None
    second = schema._time(m[1] + "Z")
    return (second, (m[2] or "").ljust(9, "0")) if second else None


def _ends(d: dict, listed: dict, ours: list[dict], now: dt.datetime) -> tuple[list, int] | None:
    """([(when, exit code) of Batch's attempts of one task, in order], how many it started), or None if the list can't be trusted: then nothing
    in it is used. ours: {"started_at", "batch_attempt", "exit_code"} of each attempt that left a start.json, the exit code from its end.json
    or None. The rule and its trial on 400,000 made-up tasks: AGENT_LOGS/data_calibration.md, 27 Dec 2026."""
    ends: list = []
    runs, running, last, ended = [], 0, None, None
    for e in listed["events"]:
        at = _instant(e.get("eventTime")) if isinstance(e, dict) else None
        if at is None or last and at < last or ends and ends[-1][1] == 0:                      # out of order, or something after a success
            return None
        last, state = at, e.get("taskState")
        if state == "RUNNING":
            running += 1
        elif state in ("SUCCEEDED", "FAILED"):
            execution = e.get("taskExecution", {})
            code = execution.get("exitCode", 0) if isinstance(execution, dict) else None     # Google's JSON leaves out a number that is 0
            twice = ends and not running and at == ended                 # one end entered twice: no other attempt ended then without a RUNNING
            if twice or type(code) is not int or (code == 0) != (state == "SUCCEEDED"):
                return None
            ended = at
            ends.append((at[0], code))
            runs.append(running)
            running = 0
        if running > 1:
            return None
    started, numbers = len(ends) + running, [x["batch_attempt"] for x in ours if x["batch_attempt"] is not None]
    if (listed["dropped"] or started > d["max_retry_count"] + 1 or started < len(ours) or len(set(numbers)) < len(numbers)
            or any(k >= len(ends) for k in numbers) or ends and ends[-1][0] - now > schema.CLOCKS):
        return None
    for x in ours:
        if (k := x["batch_attempt"]) is not None:
            begin, (end, code) = schema._time(x["started_at"]), ends[k]
            if (runs[k] != 1 or begin is None or begin - end > schema.CLOCKS or k and ends[k - 1][0] - begin > schema.CLOCKS
                    or x["exit_code"] is not None and code != x["exit_code"] and code not in BATCHS_OWN):
                return None
    return ends, started


def _record(io: Metered, bucket: str, name: str, fields: dict) -> tuple[dict, dict]:
    raw = io.read(bucket, name)
    try:
        r = json.loads(raw)
        if not (isinstance(r, dict) and set(r) == set(fields) and all(type(r[k]) in t for k, t in fields.items())
                and all(r[k] is None or r[k] >= 0 for k, t in fields.items() if int in t and k != "exit_code")):
            raise ValueError
    except ValueError:
        raise Stop(REFUSED, f"{name} isn't readable") from None
    return r, hashes(raw)


def _existing(raw: bytes, d: dict, facts: dict) -> dict:
    """The manifest that is already there, if it is this job's: a definition that changed after it was written needs a job of its own."""
    job_id = d["labels"]["job_id"]
    m: dict = {}
    try:
        m = schema.read_manifest(raw)
        errors = schema.check_manifest(m, job_id)
    except ValueError as e:
        errors = [str(e)]
    mine = {"job_definition_sha256": facts["job_definition_sha256"], "git_sha": d["git_sha"], "image": d["image"]}
    errors = errors or [f"{k}: {m[k]}, but this job's is {v}" for k, v in mine.items() if m[k] != v]
    if errors:
        raise Stop(REFUSED, f"{job_id} already has a manifest.json, and it is refused: {errors[0]}")
    return m


def finalize(job: str, *, reservation: str, store, bucket: str, seed_rules=None, now=utcnow, deadline=None, sleep=time.sleep) -> dict:
    """The manifest, created or already there. Raises Stop, with an exit code, if the job can't be finalized. After a cancellation the
    job's deadline may have passed, so the caller decides whether one applies here."""
    check_reservation(reservation)
    prefix = f"results/{job}/"
    io = Metered(store, Limits(0, 2 + limits.SPARE, 0, 0, 0), deadline, sleep=sleep)     # the least of what every definition keeps back
    d, its_hashes = _fixed(io, bucket, prefix + "definition.json")
    if errors := schema.field_errors(d, schema.load_schema("job.schema.json")):
        raise Stop(REFUSED, f"{prefix}definition.json: {errors[0]}")
    if (d["labels"]["job_id"], d["outputs"]["prefix"]) != (job, prefix):
        raise Stop(REFUSED, f"{prefix}definition.json is another job's")
    a, b = finalize_requests(d)
    io.limits = Limits(a, b, 1, d["max_output_bytes"], 0)                                 # what it has read stays counted
    facts, facts_hashes = _fixed(io, bucket, prefix + "facts.json")
    _check_facts(facts, d)
    if hashlib.sha256(encode(d)[:-1]).hexdigest() != facts["job_definition_sha256"]:      # as definition_sha256() in reservations.py
        raise Stop(REFUSED, f"{prefix}definition.json isn't the definition of facts.job_definition_sha256")
    there = {x.name[len(prefix):]: x for x in io.list(bucket, prefix)}
    if "NO_MANIFEST.json" in there:
        raise Stop(REFUSED, f"{prefix}NO_MANIFEST.json says that this job has no manifest")
    if "manifest.json" in there:
        return _existing(io.read(bucket, prefix + "manifest.json"), d, facts)
    for x in facts["logs"]:
        item = there.get(x["path"])
        if not item or (item.size, item.md5) != (x["size_bytes"], x["md5"]):
            raise Stop(REFUSED, f"facts.logs: {prefix}{x['path']} isn't in the bucket with this size and MD5")

    found: dict[int, dict[str, dict]] = {i: {} for i in range(d["task_count"])}        # task -> attempt -> its files' MD5s
    written = {*d["outputs"]["files"], f"{OWN}/start.json", f"{OWN}/end.json"}
    others = {*schema.FIXED} | {f"tasks/{i}/COMPLETE.json" for i in found} | {x["path"] for x in facts["logs"] if not x["path"].startswith("tasks/")}
    for name, item in there.items():
        m = re.fullmatch(rf"tasks/(0|[1-9]\d*)/attempts/({ATTEMPT_ID})/(.+)", name, re.ASCII)
        if m and int(m[1]) in found and m[3] in written:
            found[int(m[1])].setdefault(m[2], {})[m[3]] = item.md5
        elif name not in others:
            raise Stop(REFUSED, f"{prefix}{name} isn't something that a task or the log export creates")
    outputs, tasks, cpus, starts = [], [], set(), []
    used = {"class_a_ops": 0, "class_b_ops": 0}
    share, silent, unshown, runs, moment = shares(d), 0, 0, d["max_retry_count"] + 1, now().replace(tzinfo=None)

    def keep(path, entry, kind):
        outputs.append({"path": path, **entry, "class": kind})

    keep("definition.json", its_hashes, "B")
    keep("facts.json", facts_hashes, "B")
    for i, attempts in found.items():
        here, seed, commit = f"tasks/{i}/", task_seed(d, i, seed_rules), None
        if here + "COMPLETE.json" in there:
            raw = io.read(bucket, prefix + here + "COMPLETE.json")
            commit = read_commit(raw, d, i, reservation)
            if commit["seed"] != seed:
                raise Stop(REFUSED, f"task {i} was computed with the seed {commit['seed']}, not {seed}")
            if commit["attempt_id"] not in attempts:
                raise Stop(REFUSED, f"task {i}: the committed attempt {commit['attempt_id']} has no files")
            verify_commit(io, bucket, d, i, commit)
            keep(here + "COMPLETE.json", hashes(raw), "B")
            for f in d["outputs"]["files"]:
                keep(f"{here}attempts/{commit['attempt_id']}/{f}", commit["files"][f], facts["classes"][f])
        elif not facts["cancellation"]:
            raise Stop(REFUSED, f"task {i} isn't complete, and the job wasn't cancelled")
        differing = [f for f in sorted(d["outputs"]["files"]) if len({files[f] for files in attempts.values() if f in files}) > 1]
        if differing and not facts["cancellation"]:
            raise Stop(DISAGREE, f"determinism failure (P-4.6): task {i}: its attempts differ in {differing[:5]}")
        ours = []
        for attempt_id, files in sorted(attempts.items()):
            own = f"{here}attempts/{attempt_id}/{OWN}/"
            if f"{OWN}/start.json" not in files:
                raise Stop(REFUSED, f"{own}start.json isn't there")
            start, entry = _record(io, bucket, prefix + own + "start.json", {"started_at": (str,), "cpu_model": (str,), "batch_attempt": (int, type(None))})
            keep(own + "start.json", entry, "B")
            cpus.add(start["cpu_model"])
            starts.append(start["started_at"])
            if f"{OWN}/end.json" in files:
                end, entry = _record(io, bucket, prefix + own + "end.json",
                                     {"ended_at": (str,), "exit_code": (int,), "class_a_ops": (int,), "class_b_ops": (int,)})
                keep(own + "end.json", entry, "B")
                end.update(preempted=False, ending="attempt")            # it reached its own end
            else:
                end = {**UNKNOWN, "class_a_ops": share.class_a, "class_b_ops": share.class_b}
            for k in used:
                used[k] += end.pop(k)
            ours.append({"attempt_id": attempt_id, **{k: start[k] for k in ("started_at", "batch_attempt")}, **end,
                         "outcome": "committed" if commit and commit["attempt_id"] == attempt_id else "orphaned"})
        matched = _ends(d, facts["batch"][i], ours, moment)
        counted = max(matched[1] if matched else runs, len(ours))
        silent += counted - len(ours)
        unshown += runs - counted
        for x in ours:
            k = x.pop("batch_attempt")
            if matched and k is not None and x["ending"] == "unknown":
                when, code = matched[0][k]
                x.update(ended_at=f"{when:%Y-%m-%dT%H:%M:%SZ}", exit_code=code, preempted=code == schema.PREEMPTED, ending="batch")
        tasks.append({"index": i, "seed": seed, "attempts": ours, "differing": differing})
    if not starts:
        raise Stop(REFUSED, "no attempt ever started, so there is nothing to finalize")
    # An attempt that left no start.json, and that no list shows, sent nothing but the tries to store it. Before them it may have tried to read
    # definition.json (T0-11Q)
    requests = {"class_a_ops": used["class_a_ops"] + silent * share.class_a + unshown * min(TRIES, share.class_a) + runs * a + limits.WRITTEN + limits.SPARE,
                "class_b_ops": used["class_b_ops"] + silent * share.class_b + unshown * min(TRIES, share.class_b) + runs * b + limits.WRITTEN + limits.SPARE}

    entries = [{"sha256": f["sha256"], "rights_record": x["rights_record"]} for x in d["inputs"] for f in x.get("files", [x])]
    m = d["machine"]
    manifest = {
        "job_id": job, **{k: facts[k] for k in COPIED},
        "git_sha": d["git_sha"], "image": d["image"], "inputs": entries,
        "data_rights_record_ids": sorted({*facts["registry_codes"], *(x["rights_record"] for x in d["inputs"])} - {None}),
        "data_use_entries": sorted({x["data_use_entry"] for x in d["inputs"]} - {None}),
        "machine": {"type": m["type"], "series": m["type"].split("-")[0], "cpu_models": sorted(cpus), "region": d["region"],
                    "provisioning": d["provisioning"], "threads": d["threads"]},
        "seeds": d["seeds"], "started_at": min(starts), "ended_at": stamp(now()), "tasks": tasks, "outputs": outputs,
        "requests": requests}
    if errors := schema.check_manifest(manifest, job):
        raise Stop(REFUSED, f"the manifest would be refused: {errors[:3]}")
    raw, stored = encode(manifest), sum(x.size for x in there.values())
    log = sum(x["size_bytes"] for x in facts["logs"])
    # The finalization's own log and NO_MANIFEST.json can still come. Both logs together stay within max_log_bytes
    totals = {"max_output_bytes": stored - log + d["max_log_bytes"] + len(raw) + limits.record_bytes(d), "max_log_bytes": log + limits.finalize_log_bytes(d),
              "max_objects": len(there) + 3, "max_class_a_ops": requests["class_a_ops"],
              "max_class_b_ops": requests["class_b_ops"]}
    if over := {k: n for k, n in totals.items() if n > d[k]}:
        raise Stop(LIMIT, f"the job is over its own limits: {over}")
    try:
        io.create(bucket, prefix + "manifest.json", raw)
    except Exists:
        return _existing(io.read(bucket, prefix + "manifest.json"), d, facts)
    return manifest
