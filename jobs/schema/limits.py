"""How a job's limits are divided (plan section 2c, A-101 to A-103): what is kept back, each attempt's share, and the least it needs.

validate.py refuses a definition by these functions before anything is reserved, and services/task/ keeps to them while it runs, so the
two can't disagree. Only whole numbers, no network. The definition's fields must have passed job.schema.json.

Attempts can't see each other's counts, so each may use an equal share of what is left after this is kept back:
  the finalization   may run as often as a task, max_retry_count + 1 times
  the record         NO_MANIFEST.json needs less than one more run of the finalization (A-101), and can stand beside manifest.json (A-102)
  the coordinator    creates definition.json, facts.json and the two exported logs, and may have to try again or look what is there
  the logs           max_log_bytes covers the job's log and the finalization's, and what Batch's agent writes about both (A-103)"""
from __future__ import annotations

import json

PAGE = 1000                 # objects in one page of a listing: services/task/storage.py; a test compares them
SPARE = 10                  # requests for tries that fail: of one run of the finalization, and of the coordinator
OWN_FILES = 6               # definition.json, facts.json, the two logs, manifest.json, NO_MANIFEST.json
WRITTEN = 4                 # of them by the coordinator, before NO_MANIFEST.json
END_RECORD = 1024           # bytes kept back in each attempt for end.json: RESERVE in services/task/attempt.py; a test compares them
START_RECORD = 512          # bytes for start.json: a time and the CPU's name, which Linux cuts at 64 (x86_model_id in struct cpuinfo_x86)
EVENTS = 8                  # events of Batch's list that facts.json has room for, for each attempt. Batch knows 7 states of a task:
#                             https://docs.cloud.google.com/batch/docs/reference/rest/v1/projects.locations.jobs.taskGroups.tasks
EVENT_BYTES = 1024          # bytes of one event in facts.json, with its comma. A choice: only the description is long, and is shortened to fit
EVENT = ("type", "description", "eventTime", "taskExecution", "taskState")  # the fields of a StatusEvent, on the same page
REASON = 1000               # characters of a cancellation's reason in facts.json and the manifest. A choice
FINALIZE_LOG = 2**16        # bytes that one run of the finalization may log. A choice: it says one line, or a refusal and its reason
LOG_LEAST = 2**13           # bytes of log that an attempt needs. A choice: its last line, a reason, and the note that the log was cut
CHECKPOINT_LEAST = 148      # bytes of a checkpoint without any state: the line with its fingerprint (83) and its .sha256 (65); a test compares
FIELDS = {"class_a": "max_class_a_ops", "class_b": "max_class_b_ops", "objects": "max_objects", "output_bytes": "max_output_bytes",
          "checkpoint_bytes": "max_checkpoint_bytes", "log_bytes": "max_log_bytes"}


def encode(value) -> bytes:
    """The one way our records are written, so that a size worked out here is the size in the bucket."""
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def checkpoint_bucket(tier: str) -> str:
    """T1 runs in strathe-ci, T2 and T3 in strathe-studies, and neither may use the other's bucket: the studies' may hold what was made from
    partner data (A-103)."""
    return "strathe-checkpoints-ci" if tier == "T1" else "strathe-checkpoints"


def attempts_of(d: dict) -> int:
    return d["task_count"] * (d["max_retry_count"] + 1)


# ---------------------------------------------------------------- what is kept back

def finalize_requests(d: dict) -> tuple[int, int]:
    """Class A and Class B requests of one run of the finalization: the listing and manifest.json; definition.json, facts.json, and one
    read of every object it checks."""
    return (-(-d["max_objects"] // PAGE) + 1 + SPARE,
            2 + d["task_count"] * (1 + len(d["outputs"]["files"])) + 2 * attempts_of(d) + SPARE)


def manifest_bytes(d: dict) -> int:
    """An upper estimate of manifest.json's size: a fixed part, one entry for each output file, one for each attempt with its two records,
    and the entry of each input file. An output's name can come twice, with a cancelled job's differing files, and a character of it takes at
    most 12 bytes in JSON."""
    inputs = sum(len(encode({"sha256": "0" * 64, "rights_record": x["rights_record"]})) * len(x.get("files", [0]))
                 + len(encode([x["rights_record"], x["data_use_entry"]])) for x in d["inputs"])
    return 65536 + d["task_count"] * (300 + sum(404 + 24 * len(f) for f in d["outputs"]["files"])) + 1200 * attempts_of(d) + inputs


def facts_bytes(d: dict) -> int:
    """An upper bound on facts.json, which facts_file() keeps to: a fixed part, the class of each output file, and Batch's events of every task."""
    return 16384 + sum(len(encode(f)) + 8 for f in d["outputs"]["files"]) + 64 * d["task_count"] + EVENT_BYTES * EVENTS * attempts_of(d)


def _event(e: dict) -> dict | None:
    """The event as it is, or with its description shortened to EVENT_BYTES, or None if the rest alone is longer."""
    if len(encode(e)) <= EVENT_BYTES:
        return e
    text, e = e.get("description"), {k: e[k] for k in EVENT if k in e and k != "description"}
    room, n = EVENT_BYTES - len(encode({**e, "description": ""})), 0
    for c in text if isinstance(text, str) else "":
        room -= len(json.dumps(c)) - 2
        if room < 0:
            break
        n += 1
    return {**e, "description": text[:n]} if n else e if len(encode(e)) <= EVENT_BYTES else None


def batch_events(d: dict, events: list[dict]) -> dict:
    """What facts.json says of one task: Batch's events as they are and in their order, how many were left out, and how many shortened."""
    fit = [(e, _event(e)) for e in events]
    kept = [(old, new) for old, new in fit if new is not None][:EVENTS * (d["max_retry_count"] + 1)]
    return {"events": [new for _, new in kept], "dropped": len(events) - len(kept), "shortened": sum(old is not new for old, new in kept)}


def facts_file(d: dict, facts: dict, events: list[list[dict]]) -> bytes:
    """facts.json, never above facts_bytes(d). facts: all but `batch`. events: Batch's list for each task in order, [] if it isn't known.
    A long reason of a cancellation is cut. What is then still too long is a mistake of the caller's, and raises ValueError."""
    c = facts["cancellation"]
    if c and len(c["reason"]) > REASON:
        facts = {**facts, "cancellation": {**c, "reason": c["reason"][:REASON - 3] + "..."}}
    raw = encode({**facts, "batch": [batch_events(d, x) for x in events]})
    if len(events) != d["task_count"] or len(raw) > facts_bytes(d):
        raise ValueError(f"facts.json: {len(events)} tasks and {len(raw)} bytes, but the job has {d['task_count']} and keeps back {facts_bytes(d)}")
    return raw


def record_bytes(d: dict) -> int:
    """An upper bound on NO_MANIFEST.json: a fixed part with the reason, and the index of each committed task."""
    return 8192 + 12 * d["task_count"]


def finalize_log_bytes(d: dict) -> int:
    """The part of max_log_bytes for all runs of the finalization, with what Batch's agent writes about them."""
    return (d["max_retry_count"] + 1) * (FINALIZE_LOG + d["resource_gate"]["agent_log_bytes"])


def folders(d: dict) -> int:
    """The most folders that hold the job's files in the archive, with every one above them: the top, 04_cloud, results, the job's own, tasks
    and logs; two for each task; and for each attempt its own, _attempt/ and those of its outputs."""
    parts = [f.split("/")[:-1] for f in d["outputs"]["files"]]
    own = {"/".join(p[:n]) for p in parts for n in range(1, len(p) + 1)}
    return 6 + 2 * d["task_count"] + (2 + len(own)) * attempts_of(d)


def job_log_bytes(d: dict) -> int:
    """The most that the job's own exported log may hold: what isn't the finalization's. The export stops there, and finalize() refuses more."""
    return d["max_log_bytes"] - finalize_log_bytes(d)


def kept_back(d: dict) -> dict:
    runs, (a, b) = d["max_retry_count"] + 1, finalize_requests(d)
    return {"class_a": (runs + 1) * a + WRITTEN + SPARE, "class_b": (runs + 1) * b + WRITTEN + SPARE, "objects": OWN_FILES,
            "output_bytes": d["max_log_bytes"] + len(encode(d)) + facts_bytes(d) + manifest_bytes(d) + record_bytes(d), "checkpoint_bytes": 0,
            "log_bytes": finalize_log_bytes(d) + attempts_of(d) * d["resource_gate"]["agent_log_bytes"]}


# ---------------------------------------------------------------- one attempt

def shares(d: dict) -> dict:
    """What one attempt may use of each limit. It is below 0 if the limit doesn't even hold what is kept back."""
    kept = kept_back(d)
    return {k: (d[field] - kept[k]) // attempts_of(d) for k, field in FIELDS.items()}


def commit_bytes(d: dict) -> int:
    """The most that COMPLETE.json can take: its longest numbers, and the definition's own names."""
    entry = {"sha256": "0" * 64, "md5": "0" * 32, "size_bytes": 2**63}
    return len(encode({"job_id": d["labels"]["job_id"], "reservation_id": "0" * 32, "task_index": d["task_count"], "attempt_id": "0" * 53,
                       "seed": 2**64, "files": {f: entry for f in d["outputs"]["files"]}}))


def checkpoints_of(d: dict) -> int:
    """How many checkpoints an attempt saves by the pilot's runtime and the interval, at least one. Without room for them it would compute
    until the first that doesn't fit and then stop, and Batch wouldn't retry it."""
    return max(1, d["resource_gate"]["runtime_per_task"] // d["checkpoint"]["interval"]) if d["checkpoint"] else 0


def needed(d: dict) -> dict:
    """The least an attempt needs, if no request fails. Class A: start.json, each page of each input folder's listing, a page of the
    checkpoints', each checkpoint with its .sha256, the outputs, COMPLETE.json and end.json. Class B: definition.json, and whichever is more: an attempt that
    computes reads COMPLETE.json, a checkpoint with its .sha256, each input, and COMPLETE.json again if another one was faster; a retry after
    the commit reads COMPLETE.json and each output. The bytes are those of its own records, and of the outputs and checkpoints as the pilot measured them."""
    files, inputs = len(d["outputs"]["files"]), sum(len(x.get("files", [0])) for x in d["inputs"])
    pages = sum(max(1, -(-len(x["files"]) // PAGE)) for x in d["inputs"] if "files" in x)
    saves, points, pilot = bool(d["checkpoint"]), checkpoints_of(d), d["resource_gate"]
    return {"class_a": files + 3 + pages + saves + 2 * points, "class_b": 1 + max(1 + 2 * saves + inputs + 1, 1 + files),
            "objects": files + 3 + 2 * points, "output_bytes": START_RECORD + commit_bytes(d) + END_RECORD + pilot["output_bytes"],
            "checkpoint_bytes": (CHECKPOINT_LEAST + pilot["checkpoint_bytes"]) * points, "log_bytes": LOG_LEAST}


def errors(d: dict) -> list[str]:
    """Every limit that leaves an attempt less than it needs, with the least that would do."""
    share, need, kept, n = shares(d), needed(d), kept_back(d), attempts_of(d)
    return [f"{field}: leaves {share[k]} for each of {n} attempts, which need {need[k]}, so it must be at least {kept[k] + n * need[k]}"
            for k, field in FIELDS.items() if share[k] < need[k]]
