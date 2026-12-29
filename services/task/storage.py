"""A task's only way to Cloud Storage (plan section 2c; T0-11D). It creates, reads and lists. It has no way to overwrite or delete,
because the task's token can't do either (A-060).

A store does exactly one HTTP request per call, and never retries by itself, so that Metered counts every request:

    create(bucket, name, data)   data is bytes or a Path; ifGenerationMatch=0; returns the stored object's MD5 in hex; Class A
    get(bucket, name, sink)      writes the object to sink.write(); Class B
    list(bucket, prefix, page)   ([Item], next page or None); Class A

It raises Exists, Missing, or Transient for a failure worth another try. Any other exception ends the attempt. The real store comes with
T0-11; the tests have a stand-in."""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

TRIES = 5                                    # of one request, 1, 2, 4 and 8 seconds apart
LAST_REQUEST = 30                            # seconds for an attempt's last record, which may be sent after the deadline; our choice
PAGE = 1000                                  # Cloud Storage's largest page of a listing

# A task's exit codes. Batch retries only the codes in retry_exit_codes, and jobs/schema/job.schema.json allows none of these there
OK, FAILED, DEADLINE, LIMIT, INPUT, DISAGREE, REFUSED, STORAGE = 0, 1, 40, 41, 42, 43, 44, 45


class Exists(Exception):
    """The object is already there."""


class Missing(Exception):
    """There is no such object."""


class Transient(Exception):
    """A failure that may pass: a lost connection, or 408, 429 or 5xx. The request may have been carried out all the same."""


class Stop(Exception):
    """Ends the attempt with this exit code. Batch doesn't retry it."""

    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code = code


@dataclass(frozen=True)
class Item:
    name: str
    size: int
    md5: str


@dataclass(frozen=True)
class Limits:
    class_a: int
    class_b: int
    objects: int
    output_bytes: int
    checkpoint_bytes: int


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Deadline:
    """The job's deadline: submission plus max_wall_clock, in UTC. check() stops the attempt from the deadline on. arm() ends the whole
    process at the deadline, for work that is far from its next checkpoint. last() takes over for the attempt's last request: it ends the
    process with the attempt's own exit code if that request hangs. Only a library call that holds Python's lock can delay either."""

    def __init__(self, at: dt.datetime, now=utcnow, kill=os._exit):
        if at.tzinfo is None:
            raise Stop(REFUSED, "the deadline has no time zone")
        self.at, self.now, self.kill = at, now, kill
        self.timer: threading.Timer | None = None
        self.last_timer: threading.Timer | None = None

    def check(self) -> None:
        if self.now() >= self.at:
            raise Stop(DEADLINE, f"past the job's deadline, {self.at:%Y-%m-%dT%H:%M:%SZ}")

    def _start(self, seconds: float, code: int) -> threading.Timer:
        timer = threading.Timer(seconds, self.kill, (code,))
        timer.daemon = True
        timer.start()
        return timer

    def arm(self) -> None:
        self.timer = self._start(max(0.0, (self.at - self.now()).total_seconds()), DEADLINE)

    def last(self, code: int) -> None:
        self.disarm()
        self.last_timer = self._start(LAST_REQUEST, code)

    def disarm(self) -> None:
        for timer in (self.timer, self.last_timer):
            if timer:
                timer.cancel()


class Hashes:
    """A sink that keeps an object's size and hashes, and passes the bytes on if there is somewhere to put them."""

    def __init__(self, sink=None):
        self.sink, self.size, self._sha, self._md5 = sink, 0, hashlib.sha256(), hashlib.md5(usedforsecurity=False)

    def write(self, data: bytes) -> None:
        self.size += len(data)
        self._sha.update(data)
        self._md5.update(data)
        if self.sink:
            self.sink.write(data)

    def entry(self) -> dict:
        return {"sha256": self._sha.hexdigest(), "md5": self._md5.hexdigest(), "size_bytes": self.size}


def hashes(data: bytes | Path) -> dict:
    h = Hashes()
    if isinstance(data, bytes):
        h.write(data)
    else:
        with open(data, "rb") as f:
            while block := f.read(1 << 20):
                h.write(block)
    return h.entry()


class Metered:
    """Counts every request, object and byte before it is sent, and stops the attempt instead of passing a limit, or when storage fails.
    Every stop is final: each later call stops too, even if the work caught the first one. `reserve` is kept back for the attempt's last record."""

    def __init__(self, store, limits: Limits, deadline: Deadline | None = None, reserve: Limits = Limits(0, 0, 0, 0, 0), sleep=time.sleep):
        self.store, self.limits, self.reserve, self.deadline, self.sleep = store, limits, reserve, deadline, sleep
        self.used, self.stopped, self.lock = dict.fromkeys(Limits.__dataclass_fields__, 0), None, threading.Lock()

    def requests(self) -> dict:
        return {"class_a_ops": self.used["class_a"], "class_b_ops": self.used["class_b"]}

    def _halt(self, code: int, why: str) -> Stop:
        """The stop to raise, recorded so that every later call raises it too. The first one stays."""
        with self.lock:
            self.stopped = self.stopped or Stop(code, why)
        return Stop(code, why)

    def _spend(self, last=False, **amounts) -> None:
        with self.lock:
            if self.stopped and not last:
                raise self.stopped
            try:
                if self.deadline and not last:
                    self.deadline.check()
                for k, n in amounts.items():
                    limit = getattr(self.limits, k) - (0 if last else getattr(self.reserve, k))
                    if self.used[k] + n > limit:
                        raise Stop(LIMIT, f"over this attempt's share of the job's limit: {k}, {self.used[k]} used, {n} more asked, {limit} allowed")
            except Stop as e:
                self.stopped = self.stopped or e
                raise
            for k, n in amounts.items():
                self.used[k] += n

    def _send(self, kind: str, call, last=False, tries=TRIES):
        """(result, whether an earlier try failed). Each try is a request of its own."""
        for i in range(tries):
            self._spend(last, **{kind: 1})
            try:
                return call(), i > 0
            except Exists as e:
                e.after_a_failure = i > 0
                raise
            except Transient as e:
                if i == tries - 1:
                    raise self._halt(STORAGE, f"storage still fails after {tries} tries: {e}") from e
                self.sleep(2**i)
            except Missing:
                raise
            except Exception as e:
                raise self._halt(STORAGE, f"{type(e).__name__}: {e}") from e

    def create(self, bucket: str, name: str, data: bytes | Path, kind="output_bytes", last=False) -> dict:
        """Creates the object, or raises Exists. Returns its size and hashes."""
        entry = hashes(data)
        self._spend(last, objects=1, **{kind: entry["size_bytes"]})
        try:
            md5, _ = self._send("class_a", lambda: self.store.create(bucket, name, data), last, 1 if last else TRIES)
        except Exists as e:
            # A failed try may have stored the object before its answer was lost. Then it is ours if it has our bytes
            if not e.after_a_failure:
                raise
            md5 = next((x.md5 for x in self.list(bucket, name) if x.name == name), None)
            if md5 != entry["md5"]:
                raise
        if md5 != entry["md5"]:
            raise self._halt(STORAGE, f"{name}: the stored object's MD5 is {md5}, not {entry['md5']}")
        return entry

    def fetch(self, bucket: str, name: str, dest: Path) -> dict:
        """Downloads to a file. Returns its size and hashes."""
        def call():
            with open(dest, "wb") as f:                     # from the start again on each try
                h = Hashes(f)
                self.store.get(bucket, name, h)
            return h.entry()
        return self._send("class_b", call)[0]

    def check(self, bucket: str, name: str) -> dict:
        """Reads the object without keeping it. Returns its size and hashes."""
        def call():
            h = Hashes()
            self.store.get(bucket, name, h)
            return h.entry()
        return self._send("class_b", call)[0]

    def read(self, bucket: str, name: str) -> bytes:
        def call():
            parts = []
            self.store.get(bucket, name, type("Sink", (), {"write": lambda _, b: parts.append(bytes(b))})())
            return b"".join(parts)
        return self._send("class_b", call)[0]

    def list(self, bucket: str, prefix: str) -> list[Item]:
        out, page = [], None
        while True:
            (items, page), _ = self._send("class_a", lambda p=page: self.store.list(bucket, prefix, p))
            out += items
            if page is None:
                return out
