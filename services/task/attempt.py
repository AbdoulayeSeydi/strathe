"""One attempt at one task of a job (plan section 2c, "Tasks: idempotent, seeded, retry-safe"; P-0.6, P-0.7; T0-11D).

run_task() returns an exit code and never raises for a failure of the work. 0 means that this task is committed, by this attempt or an
earlier one. The reverse doesn't hold: if storage fails right after it has stored COMPLETE.json, the task is committed and the attempt
ends with 45. So whether a task is done is read from the bucket, never from Batch's state.

  1. it creates attempts/<id>/_attempt/start.json, so that every attempt leaves a trace;
  2. if the task's COMPLETE.json is there, it verifies the committed files and ends, without computing;
  3. it downloads the job's inputs. If one has another SHA-256, or a folder holds a file that isn't declared, it ends (P-0.6);
  4. it calls the work, with the state of the highest valid checkpoint, if there is one;
  5. it creates the outputs in its own folder, and then COMPLETE.json, which is the commit;
  6. it creates _attempt/end.json with its exit code and requests.

After step 1 it also removes what earlier attempts of this task left on the VM's disk.

The limits of a job cover all its tasks and retries, but attempts can't see each other's counts. So each may use an equal share, and
the sum can't pass the job's limit. jobs/schema/limits.py says what is kept back for the finalization, the coordinator and the logs.

The definition must be one that jobs/schema/validate.py accepts; the coordinator checks that. Not here: the real store, the token and
the program that Batch starts (T0-11Q)."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from numpy.random import Philox

from jobs.schema import limits
from jobs.schema.limits import attempts_of, encode
from services.task.storage import (DEADLINE, DISAGREE, FAILED, INPUT, LIMIT, OK, REFUSED, Deadline, Exists, Limits, Metered, Missing, Stop)

OWN = "_attempt"                             # an attempt's own records, beside its outputs
RESERVE = Limits(1, 0, 1, 1024, 0)           # for end.json
ENTRY = 1024                                 # bytes of a log entry beside its text: names, times and Batch's labels. A choice, to be measured
#                                              on the first real job
LINE = 2**14                                 # bytes of one line; a longer one is passed on in pieces. A choice, below Google's 256 KiB for an
#                                              entry (https://docs.cloud.google.com/logging/quotas)
ATTEMPT_ID = r"\d{8}T\d{6}Z-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
ALWAYS = ("args", "command", "git_sha", "image", "inputs", "threads")    # in every checkpoint's fingerprint


def philox_6c(job_seed: int, index: int) -> int:
    """The rule philox-6c, exactly as plan section 2c gives it (A-100): a whole number from 0 to 2**64 - 1."""
    if any(type(n) is not int or n < 0 for n in (job_seed, index)):          # 7.0 and True would be written differently, so give another seed
        raise Stop(REFUSED, "the job seed and the task index must be whole numbers from 0")
    text = json.dumps([job_seed, index, "task_seed", 0, 0, 0, 0], separators=(",", ":"))
    return Philox(key=int.from_bytes(hashlib.sha256(text.encode("ascii")).digest()[:16], "big")).random_raw()


SEED_RULES = {"philox-6c": philox_6c}


def task_seed(d: dict, index: int, rules=None) -> int:
    """From the job seed and the task index only. A rule can't see the attempt."""
    rule = (SEED_RULES if rules is None else rules).get(d["seeds"]["task_seed_rule"])
    if rule is None:
        raise Stop(REFUSED, f"the seed rule {d['seeds']['task_seed_rule']} isn't known, so no seed can be derived")
    return rule(d["seeds"]["job_seed"], index)


def stamp(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def batch_attempt(d: dict, environ) -> int | None:
    """How often Batch tried this task before, 0 for the first: https://docs.cloud.google.com/batch/docs/automate-task-retries, read 27 Dec 2026.
    None if it doesn't say so in the form expected. The work goes on either way; it only helps to tell later how a lost attempt ended."""
    text = environ.get("BATCH_TASK_RETRY_ATTEMPT", "")
    return int(text) if re.fullmatch(r"0|[1-9]\d?", text, re.ASCII) and int(text) <= d["max_retry_count"] else None


def new_attempt_id(now: dt.datetime) -> str:
    return f"{now.astimezone(dt.timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4()}"


def cpu_model(path="/proc/cpuinfo") -> str:
    try:
        m = re.search(r"^model name\s*:\s*(\S.*)$", Path(path).read_text(encoding="utf-8"), re.M)
    except OSError as e:
        raise Stop(REFUSED, f"the CPU model can't be read: {e}") from None
    if not m:
        raise Stop(REFUSED, f"{path} names no CPU model")
    return m[1].strip()


# ---------------------------------------------------------------- limits

def shares(d: dict) -> Limits:
    """What one attempt may use, by the same function that validate.py refuses a definition with. Its share of the log is log_share()."""
    return Limits(**{k: v for k, v in limits.shares(d).items() if k != "log_bytes"})


def needed(d: dict) -> Limits:
    return Limits(**{k: v for k, v in limits.needed(d).items() if k != "log_bytes"})


def log_share(d: dict) -> int:
    return limits.shares(d)["log_bytes"]


class CutLog:
    """The log wrapper: passes on whole lines until `limit` bytes are used, then one line that says so, and nothing more (A-103).

    Google charges for a log entry and not only for its text, so each line counts ENTRY bytes more. And a line counts at its length in the
    export's JSON, limits.encode(), with what isn't UTF-8 replaced: that is never less than the text itself. The program that Batch starts (T0-11Q)
    puts the output of the whole process through one of these, with log_share() for a task and limits.FINALIZE_LOG for a finalization."""

    def __init__(self, sink, limit: int):
        self.sink, self.lock, self.rest, self.cut = sink, threading.Lock(), b"", False
        self.note = f"The log is cut here: this process may log {limit} bytes.\n".encode()
        self.left = limit - self._cost(self.note)
        if self.left < 0:
            raise Stop(REFUSED, f"a log of {limit} bytes has no room for the line that says it was cut")

    def write(self, data: bytes) -> int:
        with self.lock:
            *lines, self.rest = (self.rest + data).split(b"\n")
            for line in lines:
                self._pass(line)
            while len(self.rest) >= LINE:
                self._pass(self.rest[:LINE])
                self.rest = self.rest[LINE:]
        return len(data)

    def close(self) -> None:
        """Passes on a last line without its end."""
        with self.lock:
            if self.rest:
                self._pass(self.rest)
            self.rest = b""

    @staticmethod
    def _cost(part: bytes) -> int:
        return len(encode(part.decode("utf-8", "replace"))) + ENTRY

    def _pass(self, line: bytes) -> None:
        for at in range(0, max(1, len(line)), LINE):
            part = line[at:at + LINE] + b"\n"
            if self.cut:
                return
            if self._cost(part) > self.left:
                self.cut = True
                self.sink(self.note)
                return
            self.left -= self._cost(part)
            self.sink(part)


# ---------------------------------------------------------------- the commit

def task_folder(d: dict, index: int) -> str:
    return f"{d['outputs']['prefix']}tasks/{index}/"


def check_reservation(reservation: str) -> None:
    """The coordinator's ID for this one submission of the job (STRATHE_RESERVATION_ID): 32 hex digits, as services/coordinator makes it."""
    if not isinstance(reservation, str) or not re.fullmatch("[0-9a-f]{32}", reservation):
        raise Stop(REFUSED, f"the reservation ID is malformed: {reservation!r}")


def read_commit(raw: bytes, d: dict, index: int, reservation: str) -> dict:
    """A COMPLETE.json that names this task and exactly the expected files. One of another reservation is refused: two jobs can have the same
    job_id, if a create request arrives after its reservation was released, and the other one may have run other code or arguments."""
    try:
        c = json.loads(raw)
        good = (c["job_id"] == d["labels"]["job_id"] and c["task_index"] == index and re.fullmatch(ATTEMPT_ID, c["attempt_id"], re.ASCII)
                and type(c["seed"]) is int and set(c["files"]) == set(d["outputs"]["files"])
                and all(set(f) == {"sha256", "md5", "size_bytes"} for f in c["files"].values()))
    except (ValueError, KeyError, TypeError, AttributeError):
        good = False
    if not good:
        raise Stop(REFUSED, f"task {index}: COMPLETE.json isn't this task's, or isn't readable")
    if c.get("reservation_id") != reservation:
        raise Stop(REFUSED, f"task {index}: COMPLETE.json is of the reservation {c.get('reservation_id')!r}, not {reservation}")
    return c


def verify_commit(io: Metered, bucket: str, d: dict, index: int, commit: dict) -> None:
    for name, entry in commit["files"].items():
        full = f"{task_folder(d, index)}attempts/{commit['attempt_id']}/{name}"
        try:
            found = io.check(bucket, full)
        except Missing:
            raise Stop(REFUSED, f"{full} is committed, but it isn't there") from None
        if found != entry:
            raise Stop(REFUSED, f"{full} doesn't match the SHA-256 in COMPLETE.json")


# ---------------------------------------------------------------- inputs (P-0.6)

def stage(io: Metered, d: dict, folder: Path) -> list[Path]:
    """Downloads every declared input and checks it. Returns one path for each: a file, or a folder with exactly the declared files."""
    out = []
    for i, x in enumerate(d["inputs"]):
        bucket, name = x["uri"][5:].split("/", 1)
        dest = folder / str(i)
        if "files" in x:
            extra = {o.name[len(name):] for o in io.list(bucket, name)} - {f["path"] for f in x["files"]}
            if extra:
                raise Stop(INPUT, f"{x['uri']} holds {len(extra)} files that aren't declared, such as {min(extra)!r}")
            todo = [(name + f["path"], dest / f["path"], f["sha256"]) for f in x["files"]]
            dest.mkdir(parents=True)                                     # also for a folder without files
        else:
            dest /= name.rsplit("/", 1)[-1]
            todo = [(name, dest, x["sha256"])]
        for source, to, sha in todo:
            to.parent.mkdir(parents=True, exist_ok=True)
            if to.exists():
                raise Stop(INPUT, f"gs://{bucket}/{source}: another input already has this path on this disk")
            try:
                found = io.fetch(bucket, source, to)["sha256"]
            except Missing:
                raise Stop(INPUT, f"gs://{bucket}/{source} isn't there") from None
            if found != sha:
                raise Stop(INPUT, f"gs://{bucket}/{source} has the SHA-256 {found}, not the declared {sha}")
        out.append(dest)
    return out


# ---------------------------------------------------------------- checkpoints

class Checkpoints:
    """checkpoints/<job_id>/tasks/<index>/seq-<n>-<attempt_id>.ckpt: a line with the fingerprint, then the state. The .sha256 beside it is
    written second, so a checkpoint without one is unfinished. Nothing is overwritten, and there is no pointer to the latest."""

    def __init__(self, io: Metered, d: dict, index: int, seed: int, attempt_id: str):
        fields = {*ALWAYS, *d["checkpoint"]["fingerprint_fields"]}
        if fields - set(d):
            raise Stop(REFUSED, f"checkpoint.fingerprint_fields: not a field of the definition: {min(fields - set(d))}")
        self.bucket = limits.checkpoint_bucket(d["tier"])
        self.io, self.attempt_id, self.folder = io, attempt_id, f"checkpoints/{d['labels']['job_id']}/tasks/{index}/"
        self.head = encode({"fingerprint": hashlib.sha256(encode({"task_index": index, "seed": seed, **{k: d[k] for k in fields}})).hexdigest()})
        self.next = 1

    def resume(self) -> bytes | None:
        """The state of the highest checkpoint whose checksum and fingerprint are right, or None."""
        names = {x.name[len(self.folder):] for x in self.io.list(self.bucket, self.folder)}
        found = sorted((int(m[1]), m[0]) for m in (re.fullmatch(rf"seq-(\d+)-{ATTEMPT_ID}\.ckpt", n, re.ASCII) for n in names) if m)
        self.next = found[-1][0] + 1 if found else 1
        for _, name in reversed(found):
            if name + ".sha256" not in names:
                continue
            want, data = self.io.read(self.bucket, self.folder + name + ".sha256"), self.io.read(self.bucket, self.folder + name)
            if want == (hashlib.sha256(data).hexdigest() + "\n").encode() and data.startswith(self.head):
                return data[len(self.head):]
        return None

    def save(self, state: bytes) -> None:
        data = self.head + state
        while True:
            name, self.next = f"{self.folder}seq-{self.next}-{self.attempt_id}.ckpt", self.next + 1
            try:
                self.io.create(self.bucket, name, data, "checkpoint_bytes")
                break
            except Exists:
                continue
        self.io.create(self.bucket, name + ".sha256", (hashlib.sha256(data).hexdigest() + "\n").encode(), "checkpoint_bytes")


# ---------------------------------------------------------------- the attempt

@dataclass
class Task:
    """What the work gets. It writes its files below `out`, and nothing that differs between attempts, such as a time."""
    index: int
    seed: int
    inputs: list[Path]                       # in the definition's order
    out: Path
    state: bytes | None                      # of the checkpoint to go on from, or None to start
    deadline: Deadline
    interval: int | None
    checkpoints: Checkpoints | None
    saved: float = 0.0
    refusal: Stop | None = None              # of a checkpoint that the definition doesn't have

    def due(self) -> bool:
        """Whether the definition's checkpoint interval has passed."""
        self.deadline.check()
        return self.interval is not None and time.monotonic() - self.saved >= self.interval

    def checkpoint(self, state: bytes) -> None:
        self.deadline.check()
        if self.checkpoints is None:
            self.refusal = Stop(REFUSED, "the definition has no checkpoint")
            raise self.refusal
        self.checkpoints.save(state)
        self.saved = time.monotonic()


def _files(out: Path) -> dict[str, Path]:
    return {p.relative_to(out).as_posix(): p for p in out.rglob("*") if p.is_symlink() or not p.is_dir()}


def _work(work, task: Task, io: Metered) -> None:
    """Calls the work. It can't choose the attempt's exit code: a Stop keeps its code only if storage or the deadline stopped the attempt."""
    try:
        work(task)
    except Stop as e:
        if e is task.refusal:
            raise
        code = io.stopped.code if io.stopped else DEADLINE if task.deadline.now() >= task.deadline.at else FAILED
        raise Stop(code, str(e) if code != FAILED else f"the work raised Stop({e.code!r}): {e}") from e


def _attempt(io, d, index, seed, reservation, bucket, attempt_id, folder, work, deadline) -> str:
    here = task_folder(d, index)
    try:
        commit = read_commit(io.read(bucket, here + "COMPLETE.json"), d, index, reservation)
    except Missing:
        pass
    else:
        if commit["seed"] != seed:
            raise Stop(DISAGREE, f"determinism failure (P-4.6): {commit['attempt_id']} committed with the seed {commit['seed']}, not {seed}")
        verify_commit(io, bucket, d, index, commit)
        return f"already committed by {commit['attempt_id']}; its files are right"

    inputs = stage(io, d, folder / "inputs")
    cp = Checkpoints(io, d, index, seed, attempt_id) if d["checkpoint"] else None
    out = folder / "out"
    out.mkdir()
    task = Task(index, seed, inputs, out, cp.resume() if cp else None, deadline, d["checkpoint"]["interval"] if cp else None, cp, time.monotonic())
    deadline.check()
    _work(work, task, io)

    files, expected = _files(out), d["outputs"]["files"]
    if set(files) != set(expected) or any(p.is_symlink() for p in files.values()):
        raise Stop(FAILED, f"the work's files aren't the expected ones: {sorted(set(files) ^ set(expected))[:5] or 'one is a link'}")
    entries = {f: io.create(bucket, f"{here}attempts/{attempt_id}/{f}", files[f]) for f in expected}
    mine = {"job_id": d["labels"]["job_id"], "reservation_id": reservation, "task_index": index, "attempt_id": attempt_id, "seed": seed,
            "files": entries}
    try:
        io.create(bucket, here + "COMPLETE.json", encode(mine))
        return "committed"
    except Exists:
        other = read_commit(io.read(bucket, here + "COMPLETE.json"), d, index, reservation)
    if other["files"] != entries or other["seed"] != seed:
        differ = sorted(f for f in expected if other["files"][f] != entries[f])
        raise Stop(DISAGREE, f"determinism failure (P-4.6): {other['attempt_id']} committed first, with other contents: {differ[:5] or 'the seed'}")
    return f"{other['attempt_id']} committed first, with the same files"


def run_task(d: dict, index: int, *, reservation: str, store, bucket: str, deadline: Deadline, folder: Path, work, seed_rules=None,
             cpu=cpu_model, new_id=new_attempt_id, sleep=time.sleep, say=print, environ=os.environ, before: int = 0) -> int:
    """`bucket` is the results bucket that the coordinator chose. `folder` is on the task's own disk. `before`: the Class B requests that this attempt
    sent already, to read its definition. Returns the exit code."""
    io = start = None
    try:
        deadline.check()
        deadline.arm()
        check_reservation(reservation)
        if not 0 <= index < d["task_count"]:
            raise Stop(REFUSED, f"the job has no task {index}")
        if bad := [f for f in d["outputs"]["files"] if f.casefold().split("/")[0] == OWN]:
            raise Stop(REFUSED, f"outputs.files: {bad[0]}: {OWN}/ is for the attempt's own records")
        seed, share, need = task_seed(d, index, seed_rules), shares(d), needed(d)
        if log_share(d) < limits.LOG_LEAST:
            raise Stop(LIMIT, f"the job's limit on log_bytes leaves {log_share(d)} for each attempt, which needs {limits.LOG_LEAST}")
        if short := [k for k in Limits.__dataclass_fields__ if getattr(share, k) < getattr(need, k)]:
            k = short[0]
            raise Stop(LIMIT, f"the job's limit on {k} leaves {getattr(share, k)} for each of {attempts_of(d)} attempts, which need {getattr(need, k)}")
        began = deadline.now()
        attempt_id = new_id(began)
        io = Metered(store, share, deadline, RESERVE, sleep)
        io.used["class_b"] = before
        own = f"{task_folder(d, index)}attempts/{attempt_id}/{OWN}/"
        io.create(bucket, own + "start.json", encode({"started_at": stamp(began), "cpu_model": cpu(), "batch_attempt": batch_attempt(d, environ)}))
        start = own
        disk = _disk(Path(folder) / f"task-{index}", attempt_id, say)
        code, why = OK, _attempt(io, d, index, seed, reservation, bucket, attempt_id, disk, work, deadline)
    except Stop as e:
        code, why = e.code or FAILED, str(e)                             # 0 only after a commit was made or verified
    except (Exception, SystemExit, KeyboardInterrupt) as e:              # an exit code of the work's could be 0, or one that Batch retries
        code, why = FAILED, f"{type(e).__name__}: {e}"
    finally:
        deadline.disarm()
    if start:
        deadline.last(code)
        end = {"ended_at": stamp(deadline.now()), "exit_code": code, "class_a_ops": io.used["class_a"] + 1, "class_b_ops": io.used["class_b"]}
        try:
            io.create(bucket, start + "end.json", encode(end), last=True)
        except Exception as e:                                           # the result stands without it
            why += f" (end.json wasn't written: {type(e).__name__})"
        finally:
            deadline.disarm()
    say(f"task {index}: exit {code}: {why}")
    return code


def _disk(task: Path, attempt_id: str, say) -> Path:
    """This attempt's new folder. The folders of earlier attempts of the task go first: a VM runs one task at a time, so none is in use, and
    the disk needn't hold them. Nothing else is removed, and nothing behind a link: rmtree refuses one, and doesn't follow those inside."""
    if task.is_symlink() or task.is_junction():
        raise Stop(REFUSED, f"{task} is a link")
    task.mkdir(parents=True, exist_ok=True)
    for old in task.iterdir():
        if re.fullmatch(ATTEMPT_ID, old.name, re.ASCII) and old.is_dir():
            try:
                shutil.rmtree(old)
            except OSError as e:                                         # what stays only takes room
                say(f"{old} couldn't be removed: {type(e).__name__}")
    (task / attempt_id).mkdir()
    return task / attempt_id
