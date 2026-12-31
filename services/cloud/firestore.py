"""The real store of reservations.py: Firestore's REST API (plan section 2c, point 8; A-055, T0-11W).

    Store(ask, project)      ask is call.caller(...); it raises Missing, Exists, Transient or Refused

run() is one read-write transaction: begin, the reads that `change` makes, and one commit with all that it sets. It keeps what Store and
Transaction in reservations.py say:

    get, list   each is one request inside the transaction. None only if Firestore names the document as missing
    time        Firestore's own time of the newest read so far
    set         kept here until the commit. A read after it is refused, as Firestore's rule is
    Contention  Firestore said ABORTED, or gave no usable answer before the commit, and that ten times or for a minute. Nothing was written

**A commit whose answer is lost raises Transient, never Contention, and isn't sent again:** it may have been carried out, and no page says
that a second one with the same transaction would do nothing. Then `change` would run on what it wrote itself. The callers settle that: they ask
again, and find what was saved. If nothing was to be written, it is simply run again.
A transaction that reads only is committed too. If Firestore's database works optimistically, only that shows that its reads belong together.

Pages, read on 30 Dec 2026, below https://docs.cloud.google.com/firestore/: docs/reference/rest/v1/projects.databases.documents and there
beginTransaction, batchGet, runQuery, commit and rollback; docs/reference/rest/v1/Value, TransactionOptions, StructuredQuery and Write;
native/docs/transaction-data-contention, manage-data/transactions, understand-error-codes, security/iam; quotas.

What the pages don't settle, and the first real calls have to show:
  - that a list in a transaction notices a document that appears later: two transactions that both list and then each create one. The page on
    contention promises serializable isolation, but speaks of the documents that a transaction read
  - that all reads of a transaction see one moment also where the database is set to OPTIMISTIC (Standard edition's default is PESSIMISTIC)
  - that ABORTED comes as 409, and at which call; what an expired transaction is answered with (270 s in all, 60 s without a request)
  - whether a text above 1,500 bytes is accepted: one page says that it is cut in the index, another that it is refused
  - whether an empty list or map comes back without its field: both are read"""
from __future__ import annotations

import datetime as dt
import math
import random
import re
import time
from typing import Any, Callable

from services.coordinator.reservations import Contention
from services.task.gcs import Refused
from services.task.storage import Exists, Missing, Transient

HOST = "https://firestore.googleapis.com/v1/"
TRIES, PATIENCE = 10, 60                    # of one run(), and seconds after which no other try begins; our choice
FIRST, LONGEST = 0.1, 4.0                   # seconds before the second try, twice as many before each one after it; our choice
CLOCK = "clock/now"                         # nobody writes it: asked for only if the time is wanted before anything was read


def _bad(what: str) -> Refused:
    return Refused(f"Firestore's answer has another form: {what}")


def _name(name) -> str:
    """Firestore's rule for a field's name, a collection's and a document's."""
    if not isinstance(name, str) or not name or len(name.encode("utf-8", "replace")) > 1500 or re.fullmatch(r"(?s)__.*__", name):
        raise ValueError("not a name that Firestore takes")
    return name


def _path(path: str) -> str:
    collection, _, name = path.partition("/")
    if not re.fullmatch(r"[a-z]+", collection) or "/" in name or name in (".", ".."):
        raise ValueError("not the path of a document")
    _name(name)
    return path


def encode(value) -> dict:
    """A value in Firestore's form. What it can't keep exactly as it is, is refused."""
    if value is None:
        return {"nullValue": None}
    if type(value) is bool:
        return {"booleanValue": value}
    if type(value) is int:
        if not -2**63 <= value < 2**63:
            raise ValueError("a whole number beyond 64 bits")
        return {"integerValue": str(value)}
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("not a finite number")
        return {"doubleValue": value}
    if type(value) is str:
        return {"stringValue": value}
    if type(value) is list:
        if any(type(x) is list for x in value):
            raise ValueError("Firestore takes no list directly inside a list")
        return {"arrayValue": {"values": [encode(x) for x in value]}}
    if type(value) is dict:
        return {"mapValue": {"fields": _fields(value)}}
    raise TypeError(f"a {type(value).__name__} can't be kept")


def _fields(document: dict) -> dict:
    return {_name(k): encode(v) for k, v in document.items()}


def decode(value) -> Any:
    try:
        (kind, x), = value.items()
        if kind == "nullValue":
            return None
        if kind == "booleanValue" and type(x) is bool or kind == "stringValue" and type(x) is str:
            return x
        if kind == "integerValue" and re.fullmatch(r"-?[0-9]{1,19}", x):
            return int(x)
        if kind == "doubleValue" and type(x) in (int, float) and math.isfinite(x):
            return float(x)
        if kind == "arrayValue":
            return [decode(v) for v in x.get("values", [])]
        if kind == "mapValue":
            return {k: decode(v) for k, v in x.get("fields", {}).items()}
    except (AttributeError, TypeError, ValueError):
        pass
    raise _bad("a value of a kind that is never written here")


def _when(text) -> dt.datetime:
    """Firestore's time has up to nine digits after the point. What is beyond a microsecond is cut off, so that no time is later than it was."""
    m = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z", text, re.ASCII) if isinstance(text, str) else None
    if m is None:
        raise _bad("the time of a read")
    return dt.datetime.fromisoformat(f"{m[1]}.{(m[2] or '').ljust(6, '0')[:6]}+00:00")


class _Transaction:
    def __init__(self, store: Store, transaction: str):
        self.store, self.id = store, transaction
        self.at: dt.datetime | None = None
        self.writes: dict[str, dict] = {}
        self.failed: Exception | None = None                # kept, in case `change` catches it

    def _read(self, call: str, body: dict) -> list:
        if self.writes:
            raise RuntimeError("every read comes before the first write")
        try:
            answer = self.store._ask(call, {**body, "transaction": self.id})
            if not isinstance(answer, list) or not all(isinstance(x, dict) for x in answer):
                raise _bad("not a list")
            times = [_when(x["readTime"]) for x in answer if "readTime" in x]
            if not times:
                raise _bad("no time of the read")
            self.at = max(times + [self.at] if self.at else times)
            return answer
        except Exception as e:
            self.failed = e
            raise

    def _document(self, found) -> tuple[str, dict]:
        try:
            before, name = found["name"][:len(self.store.root) + 1], found["name"][len(self.store.root) + 1:]
            if before != self.store.root + "/":
                raise ValueError
            return _path(name), {k: decode(v) for k, v in found.get("fields", {}).items()}
        except (KeyError, TypeError, ValueError, AttributeError):
            raise _bad("a document") from None

    def get(self, path: str) -> dict | None:
        name = f"{self.store.root}/{_path(path)}"
        answer = [x for x in self._read("batchGet", {"documents": [name]}) if "found" in x or "missing" in x]
        try:
            if len(answer) != 1 or "readTime" not in answer[0]:
                raise _bad("not one answer for one document")
            if "found" not in answer[0]:
                if answer[0]["missing"] != name:
                    raise _bad("another document")
                return None
            at, document = self._document(answer[0]["found"])
            if at != path or "missing" in answer[0]:
                raise _bad("another document")
            return document
        except Refused as e:
            self.failed = e
            raise

    def list(self, collection: str) -> dict:
        if not re.fullmatch(r"[a-z]+", collection):
            raise ValueError("not a collection")
        out: dict[str, dict] = {}
        answer = self._read("runQuery", {"structuredQuery": {"from": [{"collectionId": collection}]}})
        try:
            for x in answer:
                if "document" in x:
                    path, document = self._document(x["document"])
                    if path in out or not path.startswith(collection + "/"):
                        raise _bad("a document twice, or of another collection")
                    out[path] = document
        except Refused as e:
            self.failed = e
            raise
        return out

    def time(self) -> dt.datetime:
        if self.at is None:
            self.get(CLOCK)
        assert self.at is not None
        return self.at

    def set(self, path: str, value: dict) -> None:
        if type(value) is not dict:
            raise TypeError("a document is a dict")
        self.writes[_path(path)] = _fields(value)           # as it is now, whatever happens to `value` later


class Store:
    def __init__(self, ask: Callable[..., Any], project: str, tries: int = TRIES, sleep: Callable[[float], None] = time.sleep):
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
            raise ValueError("not a project's ID")
        self.root = f"projects/{project}/databases/(default)/documents"
        self._send, self._tries, self._sleep = ask, tries, sleep

    def _ask(self, call: str, body: dict):
        try:
            return self._send("POST", f"{HOST}{self.root}:{call}", {}, body)
        except Missing:                                     # of a document, Firestore says it in the answer
            raise Refused("the database isn't there") from None
        except Exists:                                      # only a condition could bring this, and none is sent
            raise Refused(f"Firestore refused {call}: 409") from None

    def _begin(self, before: str | None) -> _Transaction:
        """`before` is the transaction that was aborted: Firestore wants to know what is tried again."""
        a = self._ask("beginTransaction", {"options": {"readWrite": {"retryTransaction": before} if before else {}}})
        transaction = a.get("transaction") if isinstance(a, dict) else None
        if not isinstance(transaction, str) or not transaction:
            raise _bad("no transaction")
        return _Transaction(self, transaction)

    def _end(self, tx: _Transaction) -> None:
        """Gives the documents free that it has read. Without it they would stay locked for up to a minute."""
        try:
            self._ask("rollback", {"transaction": tx.id})
        except Exception:                                   # it ends by itself
            pass

    def run(self, change: Callable[[Any], Any]):
        over, before = time.monotonic() + PATIENCE, None
        for n in range(self._tries):
            if n:
                wait = random.uniform(0, min(LONGEST, FIRST * 2 ** (n - 1)))
                if time.monotonic() + wait > over:
                    break
                self._sleep(wait)
            try:
                tx = self._begin(before)
            except Transient:
                continue
            try:
                result = change(tx)
                if tx.failed:
                    raise tx.failed
            except Exception as e:
                before = tx.id if _aborted(tx.failed) else None
                if before is None:
                    self._end(tx)
                if isinstance(tx.failed, Transient):        # whatever `change` made of it
                    continue
                if tx.failed and e is not tx.failed:
                    raise tx.failed from None
                raise
            writes = [{"update": {"name": f"{self.root}/{path}", "fields": fields}} for path, fields in tx.writes.items()]
            try:
                self._ask("commit", {"transaction": tx.id, "writes": writes})
            except Transient as e:
                if writes and not _aborted(e):
                    raise Transient("Firestore doesn't say whether it saved this") from None
                before = tx.id if _aborted(e) else None
                continue
            return result
        raise Contention("Firestore gave up on a transaction, or doesn't answer; nothing was written")


def _aborted(e: Exception | None) -> bool:
    return getattr(e, "reason", "") == "ABORTED"
