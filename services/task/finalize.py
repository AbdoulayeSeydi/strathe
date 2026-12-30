"""The finalization of a job: verify every committed task, then create manifest.json, once (plan section 2c; T0-11D).

finalize() reads every COMPLETE.json, every committed file and every attempt's records, and returns the manifest. It creates none if
something is missing or wrong, because a result is citable only with a complete manifest. Running it again after it has succeeded
returns the manifest that is there, if it is of the same definition, commit and image.

What the bucket can't show comes from the coordinator, as `facts`:
    project, job_definition_sha256, uv_lock_sha256, approval, cancellation, logs and cost: as in jobs/schema/manifest.schema.json
    classes    {output file: "A", "B" or "C"} (plan section 2d), for each of the definition's outputs.files
    vanished   {attempt_id: {"ended_at", "exit_code", "preempted"}}, from Batch's records, for each attempt without an end.json
    attempts   how many attempts Batch started, over all tasks. One that ended before its start.json left nothing in the bucket

Each log must be in the bucket with the size and MD5 that the facts give. Its SHA-256 is the coordinator's word: the log isn't read here.

Attempts that didn't commit stay in the bucket and are listed as orphaned. Their files aren't in `outputs`, which names the job's results.

`requests` is an upper bound on what the job sent until manifest.json was created: what each end.json reports; the whole share of an
attempt that reported nothing; those kept back for the coordinator; and all that is kept back for the finalization, as if Batch ran it as often as
the definition's max_retry_count allows. A run can't know how many came before it, so it always counts the most."""
from __future__ import annotations

import importlib.util
import json
import re
import time
from pathlib import Path

from jobs.schema import limits
from jobs.schema.limits import encode, finalize_requests
from services.task.attempt import ATTEMPT_ID, OWN, check_reservation, read_commit, shares, stamp, task_folder, task_seed, verify_commit
from services.task.storage import DISAGREE, LIMIT, REFUSED, Exists, Limits, Metered, Stop, hashes, utcnow

_spec = importlib.util.spec_from_file_location("strathe_job_schema", Path(__file__).resolve().parents[2] / "jobs" / "schema" / "validate.py")
schema = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(schema)

COPIED = ("project", "job_definition_sha256", "uv_lock_sha256", "approval", "cancellation", "logs", "cost")
FACTS = {*COPIED, "classes", "vanished", "attempts"}
FIELDS = schema.load_schema("manifest.schema.json")["properties"]
VANISHED = {k: FIELDS["tasks"]["items"]["properties"]["attempts"]["items"]["properties"][k] for k in ("ended_at", "exit_code", "preempted")}


def _check_facts(facts: dict, d: dict) -> None:
    """Each fact has the form that the manifest wants, so that nothing below stops on it halfway."""
    if set(facts) != FACTS:
        raise Stop(REFUSED, f"facts: missing or unknown: {sorted(set(facts) ^ FACTS)}")
    if not isinstance(facts["classes"], dict) or set(facts["classes"]) != set(d["outputs"]["files"]):
        raise Stop(REFUSED, "facts.classes: must name exactly the definition's output files")
    errors = [e for k in COPIED for e in schema.field_errors(facts[k], FIELDS[k], f"facts.{k}")]
    if not isinstance(facts["vanished"], dict):
        raise Stop(REFUSED, "facts.vanished: must be an object")
    for attempt_id, end in facts["vanished"].items():
        errors += schema.field_errors(end, {"type": "object", "properties": VANISHED, "required": list(VANISHED)}, f"facts.vanished.{attempt_id}")
    if isinstance(facts["logs"], list) and len(facts["logs"]) > 1:
        errors.append(f"facts.logs: {len(facts['logs'])} files, but the job's limits keep back one exported log before manifest.json")
    if d["approval"] == "human" and facts["approval"] is None:
        errors.append("facts.approval: the definition asks for a person's approval, and there is none")
    if errors:
        raise Stop(REFUSED, errors[0])


def _record(io: Metered, bucket: str, name: str, fields: dict) -> tuple[dict, dict]:
    raw = io.read(bucket, name)
    try:
        r = json.loads(raw)
        if not (isinstance(r, dict) and set(r) == set(fields) and all(type(r[k]) is t for k, t in fields.items())
                and all(r[k] >= 0 for k in ("class_a_ops", "class_b_ops") if k in fields)):
            raise ValueError
    except ValueError:
        raise Stop(REFUSED, f"{name} isn't readable") from None
    return r, hashes(raw)


def _existing(raw: bytes, d: dict, facts: dict) -> dict:
    """The manifest that is already there, if it is this job's: a definition that changed after it was written needs a job of its own."""
    job_id, m = d["labels"]["job_id"], None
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


def finalize(d: dict, facts: dict, *, reservation: str, store, bucket: str, seed_rules=None, now=utcnow, deadline=None,
             sleep=time.sleep) -> dict:
    """The manifest, created or already there. Raises Stop, with an exit code, if the job can't be finalized. After a cancellation the
    job's deadline may have passed, so the caller decides whether one applies here."""
    check_reservation(reservation)
    _check_facts(facts, d)
    job, prefix = d["labels"]["job_id"], d["outputs"]["prefix"]
    a, b = finalize_requests(d)
    io = Metered(store, Limits(a, b, 1, d["max_output_bytes"], 0), deadline, sleep=sleep)
    there = {x.name[len(prefix):]: x for x in io.list(bucket, prefix)}
    if "manifest.json" in there:
        return _existing(io.read(bucket, prefix + "manifest.json"), d, facts)
    for x in facts["logs"]:
        item = there.get(x["path"])
        if not item or (item.size, item.md5) != (x["size_bytes"], x["md5"]):
            raise Stop(REFUSED, f"facts.logs: {prefix}{x['path']} isn't in the bucket with this size and MD5")

    found: dict[int, dict[str, dict]] = {i: {} for i in range(d["task_count"])}        # task -> attempt -> its files' MD5s
    written = {*d["outputs"]["files"], f"{OWN}/start.json", f"{OWN}/end.json"}
    others = {f"tasks/{i}/COMPLETE.json" for i in found} | {x["path"] for x in facts["logs"] if not x["path"].startswith("tasks/")}
    for name, item in there.items():
        m = re.fullmatch(rf"tasks/(0|[1-9]\d*)/attempts/({ATTEMPT_ID})/(.+)", name, re.ASCII)
        if m and int(m[1]) in found and m[3] in written:
            found[int(m[1])].setdefault(m[2], {})[m[3]] = item.md5
        elif name not in others:
            raise Stop(REFUSED, f"{prefix}{name} isn't something that a task or the log export creates")
    outputs, tasks, cpus, starts = [], [], set(), []
    used = {"class_a_ops": 0, "class_b_ops": 0}
    share = shares(d)

    def keep(path, entry, kind):
        outputs.append({"path": path, **entry, "class": kind})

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
        history = []
        for attempt_id, files in sorted(attempts.items()):
            own = f"{here}attempts/{attempt_id}/{OWN}/"
            if commit:
                differ = [f for f, md5 in files.items() if f in commit["files"] and md5 != commit["files"][f]["md5"]]
                if differ:
                    raise Stop(DISAGREE, f"determinism failure (P-4.6): task {i}: {attempt_id} and {commit['attempt_id']} differ in {sorted(differ)[:5]}")
            if f"{OWN}/start.json" not in files:
                raise Stop(REFUSED, f"{own}start.json isn't there")
            start, entry = _record(io, bucket, prefix + own + "start.json", {"started_at": str, "cpu_model": str})
            keep(own + "start.json", entry, "B")
            cpus.add(start["cpu_model"])
            starts.append(start["started_at"])
            if f"{OWN}/end.json" in files:
                end, entry = _record(io, bucket, prefix + own + "end.json",
                                     {"ended_at": str, "exit_code": int, "class_a_ops": int, "class_b_ops": int})
                keep(own + "end.json", entry, "B")
                end["preempted"] = False                                 # it reached its own end
            elif attempt_id in facts["vanished"]:
                end = {**facts["vanished"][attempt_id], "class_a_ops": share.class_a, "class_b_ops": share.class_b}
            else:
                raise Stop(REFUSED, f"{attempt_id} has no end.json, so facts.vanished must say from Batch's records how it ended")
            for k in used:
                used[k] += end[k]
            history.append({"attempt_id": attempt_id, "started_at": start["started_at"], **{k: end[k] for k in ("ended_at", "exit_code", "preempted")},
                            "outcome": "committed" if commit and commit["attempt_id"] == attempt_id else "orphaned"})
        tasks.append({"index": i, "seed": seed, "attempts": history})
    if not starts:
        raise Stop(REFUSED, "no attempt ever started, so there is nothing to finalize")
    if type(facts["attempts"]) is not int or facts["attempts"] < len(starts):
        raise Stop(REFUSED, f"facts.attempts: {facts['attempts']}, but {len(starts)} attempts left their records")
    silent, runs = facts["attempts"] - len(starts), d["max_retry_count"] + 1
    requests = {"class_a_ops": used["class_a_ops"] + silent * share.class_a + runs * a + limits.WRITTEN + limits.SPARE,
                "class_b_ops": used["class_b_ops"] + silent * share.class_b + runs * b + limits.WRITTEN + limits.SPARE}

    entries = [{"sha256": f["sha256"], "rights_record": x["rights_record"]} for x in d["inputs"] for f in x.get("files", [x])]
    m = d["machine"]
    manifest = {
        "job_id": job, **{k: facts[k] for k in COPIED},
        "git_sha": d["git_sha"], "image": d["image"], "inputs": entries,
        "data_rights_record_ids": sorted({x["rights_record"] for x in d["inputs"]} - {None}),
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
