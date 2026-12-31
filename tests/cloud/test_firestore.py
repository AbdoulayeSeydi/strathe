"""T0-11W: services/cloud/firestore.py against a stand-in for Firestore's REST API that is written from Google's pages (named in
firestore.py), not from firestore.py. So this shows that the store keeps its promises if Firestore keeps those of its pages, and no more.
All tests of reservations.py run on it too, and once over HTTP with call.py. BREAKS, at the end, breaks each rule on purpose."""
import base64
import copy
import datetime as dt
import json
import math
import random
import re
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "coordinator"), str(Path(__file__).parent)]
import test_call as tc  # noqa: E402
import test_reservations as tr  # noqa: E402
from services.coordinator.reservations import Contention  # noqa: E402
from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Transient  # noqa: E402

SOURCE = (ROOT / "services" / "cloud" / "firestore.py").read_text(encoding="utf-8")
f = tc.module(SOURCE, "firestore_under_test")
DOCS = "projects/strathe-studies/databases/(default)/documents"
BASE = f"https://firestore.googleapis.com/v1/{DOCS}:"
START = dt.datetime(2027, 1, 10, 12, tzinfo=dt.timezone.utc)


# ---------------------------------------------------------------- the stand-in

class Error(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason


def bad(why):
    return Error(400, "INVALID_ARGUMENT")


def value(x, depth=0):
    """From Firestore's form, as strict as the page on Value is."""
    if not isinstance(x, dict) or len(x) != 1 or depth > 20:
        raise bad("one kind")
    (kind, v), = x.items()
    if kind == "nullValue" and v is None or kind == "booleanValue" and type(v) is bool or kind == "stringValue" and type(v) is str and len(v.encode()) < 1048488:
        return v
    if kind == "integerValue" and type(v) is str and str(int(v)) == v and -2**63 <= int(v) < 2**63:
        return int(v)
    if kind == "doubleValue" and type(v) in (int, float):
        return float(v)
    if kind == "arrayValue" and set(v) <= {"values"} and not any("arrayValue" in y for y in v.get("values", [])):
        return [value(y, depth + 1) for y in v.get("values", [])]
    if kind == "mapValue" and set(v) <= {"fields"}:
        return fields(v.get("fields", {}), depth + 1)
    raise bad(kind)


def fields(x, depth=0):
    if any(not k or len(k.encode()) > 1500 or re.fullmatch("__.*__", k) for k in x):
        raise bad("a field's name")
    return {k: value(v, depth) for k, v in x.items()}


def form(v):
    """Into Firestore's form. What is empty comes back without its field, and a whole double without its point, as JSON allows."""
    if v is None or type(v) is bool or type(v) is str:
        return {"nullValue" if v is None else "booleanValue" if type(v) is bool else "stringValue": v}
    if type(v) is int:
        return {"integerValue": str(v)}
    if type(v) is float:
        return {"doubleValue": int(v) if v == int(v) and str(v) != "-0.0" else v}
    if type(v) is list:
        return {"arrayValue": {"values": [form(x) for x in v]} if v else {}}
    assert type(v) is dict
    return {"mapValue": {"fields": {k: form(x) for k, x in v.items()}} if v else {}}


class Google:
    """Firestore over the documents of a FakeStore. A transaction that read what another one has changed since is aborted: at its commit, or, if
    `early`, at whatever it asks next, as when Firestore takes its locks away. `fault(call, count)` may say what happens to a request:
    None, "before" (it isn't carried out), "after" (it is, but the answer is lost), or an answer to give instead."""

    def __init__(self, store, early=False):
        self.store, self.early, self.fault = store, early, lambda call, count: None
        self.open: dict = {}
        self.calls: list = []
        self.count: Counter = Counter()
        self.ids, self.lock, self.nanos = 0, threading.RLock(), 0

    def now(self):
        t = self.store.clock().astimezone(dt.timezone.utc)
        self.nanos = (self.nanos + 1) % 1000                 # beyond a microsecond, as Firestore's times are
        return t.replace(tzinfo=None).isoformat(timespec="microseconds") + f"{self.nanos:03}Z"

    def ask(self, method, url, query={}, body=None):
        assert method == "POST" and url.startswith(BASE) and not query
        call = url[len(BASE):]
        with self.lock:
            self.calls.append((call, json.loads(json.dumps(body))))
            self.count[call] += 1
            fault = self.fault(call, self.count[call])
        if fault not in (None, "before", "after"):
            if isinstance(fault, Exception):
                raise fault
            return fault
        if fault == "before":
            raise tc.c.failure(Transient, "lost", None)
        try:
            answer = self.answer(call, body)
        except Error as e:
            raise tc.c._failed("firestore.googleapis.com", method, e.status, e.reason, {}) from None
        if fault == "after":
            raise tc.c.failure(Transient, "lost", None)
        return json.loads(json.dumps(answer))

    def stale(self, t):
        s = self.store
        return s.checks_conflicts and any(s.version.get(p, 0) != v for p, v in t["read"].items())

    def transaction(self, body, last=False):
        t = self.open.get(body["transaction"])
        if t is None:
            raise bad("no such transaction")
        if (last or self.early) and self.stale(t):
            del self.open[body["transaction"]]
            self.store.conflicts += 1
            raise Error(409, "ABORTED")
        return t

    def document(self, path, data):
        return {"name": f"{DOCS}/{path}", **({"fields": {k: form(v) for k, v in data.items()}} if data else {}), "createTime": self.now(), "updateTime": self.now()}

    def answer(self, call, body):
        s = self.store
        if call == "beginTransaction":
            if set(body) != {"options"} or set(body["options"]) != {"readWrite"} or not set(body["options"]["readWrite"]) <= {"retryTransaction"}:
                raise bad("options")
            with self.lock:
                self.ids += 1
                name = base64.b64encode(b"t%d" % self.ids).decode()
                self.open[name] = {"read": {}, "meet": None if body["options"]["readWrite"] else s.meet}
            return {"transaction": name}
        if call == "batchGet":
            if set(body) != {"documents", "transaction"}:
                raise bad("without the transaction")
            with s.lock:
                t, out = self.transaction(body), []
                for name in body["documents"]:
                    if not name.startswith(DOCS + "/") or len(name[len(DOCS) + 1:].split("/")) != 2:
                        raise bad("a name")
                    path = name[len(DOCS) + 1:]
                    data = copy.deepcopy(s.beat(s.clock()) if path == "watchdog/heartbeat" else s.docs.get(path))
                    if path != "watchdog/heartbeat":
                        t["read"].setdefault(path, s.version.get(path, 0))
                    out.append({"readTime": self.now(), **({"missing": name} if data is None else {"found": self.document(path, data)})})
                meet, t["meet"] = t["meet"], None
            if meet:                                        # everyone has read before anyone writes
                meet.wait(timeout=20)
            return [{}, *out]                               # one can be empty, the page says
        if call == "runQuery":
            q = body["structuredQuery"]
            if set(body) != {"structuredQuery", "transaction"} or set(q) != {"from"} or len(q["from"]) != 1 or set(q["from"][0]) != {"collectionId"}:
                raise bad("another query")
            c = q["from"][0]["collectionId"]
            with s.lock:
                t = self.transaction(body)
                found = {p: d for p, d in s.docs.items() if p.startswith(c + "/")}
                for p in (*found, c):
                    t["read"].setdefault(p, s.version.get(p, 0))
                return [{"document": self.document(p, d), "readTime": self.now()} for p, d in sorted(found.items())] or [{"readTime": self.now()}]
        if call == "commit":
            if set(body) != {"writes", "transaction"}:
                raise bad("without the transaction")
            with s.lock:
                self.transaction(body, last=True)
                new = {}
                for w in body["writes"]:
                    if set(w) != {"update"} or set(w["update"]) != {"name", "fields"} or not w["update"]["name"].startswith(DOCS + "/"):
                        raise bad("a write")
                    new[w["update"]["name"][len(DOCS) + 1:]] = fields(w["update"]["fields"])
                for p in {p.split("/")[0] for p in new if p not in s.docs}:
                    s.version[p] = s.version.get(p, 0) + 1
                for p, d in new.items():
                    s.docs[p], s.version[p] = d, s.version.get(p, 0) + 1
                del self.open[body["transaction"]]
            return {"writeResults": [{"updateTime": self.now()} for _ in new], "commitTime": self.now()}
        if call == "rollback":
            if self.open.pop(body["transaction"], None) is None:
                raise bad("no such transaction")
            return {}
        raise Error(404, "NOT_FOUND")


tr_store = tr.FakeStore


class RealStore(tr.FakeStore):
    """What the tests of reservations.py expect of their stand-in, with the real client in between."""
    early = False

    def __init__(self, steps=lambda: None, attempts=50):
        super().__init__(steps, attempts)
        self.google = Google(self, self.early)
        self.ask = self.google.ask

    def run(self, change):
        self.steps()
        try:
            result = f.Store(self.ask, "strathe-studies", self.attempts, lambda _: None).run(change)
        except Contention:
            raise tr.r.Contention from None
        self.steps()
        return result


class Early(RealStore):
    early = True


# ---------------------------------------------------------------- the tests of reservations.py, on this store

# The first breaks reservations.py itself. The second walks 2,008 ways, a minute here; it passed on this store on 30 Dec 2026, and
# test_random_faults has a part of it. Those of CARELESS show that a store without transactions is noticed.
OTHERS = {"test_a_broken_rule_is_noticed", "test_random_faults_in_random_order"}
CARELESS = {n for n, x in vars(tr).items() if n.startswith("test_") and "Careless" in x.__code__.co_names}
for _name, _test in list(vars(tr).items()):
    if _name.startswith("test_") and callable(_test) and _name not in OTHERS | CARELESS:
        globals()[_name.replace("test_", "test_reservations_", 1)] = _test


@pytest.fixture(autouse=True)
def on_firestore(monkeypatch, request):
    """An early abort for one half of them, a late one for the other."""
    monkeypatch.setattr(tr, "r", tr.module(tr.SOURCE))
    if request.node.name.startswith("test_reservations_"):
        kind = [RealStore, Early][sum(map(ord, request.node.name)) % 2]
        monkeypatch.setattr(tr, "FakeStore", kind)
        d = tr.World.__init__.__defaults__
        monkeypatch.setattr(tr.World.__init__, "__defaults__", tuple(kind if x is d[4] else x for x in d))


def test_they_did_run_on_it():
    assert len([n for n in globals() if n.startswith("test_reservations_")]) > 90 and len(CARELESS) <= 3
    w = tr.World(store=RealStore)
    rid = w.reserve().reservation_id
    assert {x[0] for x in w.store.google.calls} == {"beginTransaction", "batchGet", "runQuery", "commit"} or "runQuery" not in {x[0] for x in w.store.google.calls}
    assert w.submit(rid) == "SUBMITTED" and not w.store.google.open
    w.audit()


@pytest.mark.parametrize("kind", [RealStore, Early])
def test_random_faults(kind, monkeypatch):
    monkeypatch.setattr(tr, "FakeStore", kind)
    d = tr.World.__init__.__defaults__
    monkeypatch.setattr(tr.World.__init__, "__defaults__", tuple(kind if x is tr_store else x for x in d))
    assert type(tr.World().store) is kind
    seen: set = set()
    for seed in (*range(kind is Early, 150, 2), 2980, 3335, 5450, 6754, 8839, 9511, 11431, 11810):
        seen |= tr.walk(seed)[0]
    assert seen == {"RESERVED", "RECOVERING", "SUBMITTED", "ENDED", "RECONCILED", "RELEASED"}


@pytest.mark.parametrize("kind", [RealStore, Early])
def test_twenty_at_once(kind):
    for limits, fit in ((dict(allowance="200.00"), 4), (dict(allowance="10000.00", slots=7), 7)):
        w = tr.World(store=kind, **limits)
        answers = tr.together(w, 20, lambda i: w.reserve(f"job-{i}"))
        w.audit()
        assert sum(a != "contention" and a.reservation_id is not None for a in answers) == fit and w.store.conflicts >= 19


def test_all_of_it_over_http():
    """call.py and firestore.py together."""
    server = tc.Server()
    try:
        w = tr.World(store=Early)

        def give(h):
            try:
                body = json.loads(server.seen[-1][3]) if False else json.loads(h.body)
                status, answer = 200, w.store.google.answer(h.path.rpartition(":")[2], body)
            except Error as e:
                status, answer = e.status, {"error": {"code": e.status, "status": e.reason, "message": "x"}}
                answer = [answer] if "batchGet" in h.path or "runQuery" in h.path else answer
            text = json.dumps(answer).encode()
            h.wfile.write(b"HTTP/1.1 %d X\r\nContent-Length: %d\r\n\r\n%s" % (status, len(text), text))
        take = server.http.RequestHandlerClass.do_POST

        def do(h):
            class Keep:
                def __init__(self, real):
                    self.real = real

                def read(self, n):
                    h.body = self.real.read(n)
                    return h.body
            h.rfile, real = Keep(h.rfile), h.rfile
            take(h)
            h.rfile = real
        server.http.RequestHandlerClass.do_POST = do
        server.answer = give
        w.store.ask = tc.asker(server)
        answers = tr.together(w, 8, lambda i: w.reserve(f"job-{i}"))
        w.audit()
        good = [a.reservation_id for a in answers if a != "contention" and a.reservation_id]
        assert len(good) == 4 and w.store.conflicts >= 7
        w.submit(good[0])
        w.end(good[0])
        assert w.state(good[0]) == "ENDED"
        assert len(server.asked) > 50 and all(x[2]["Authorization"] == f"Bearer {tc.TOKEN}" for x in server.asked)
    finally:
        server.close()


# ---------------------------------------------------------------- its own rules

@pytest.fixture
def one():
    s = RealStore()
    s.clock = lambda: START
    s.slept = []
    s.real = lambda tries=10: f.Store(s.google.ask, "strathe-studies", tries, s.slept.append)
    return s


def names(s):
    return [x[0] for x in s.google.calls]


def someone(rng, depth=0):
    kind = rng.randrange(9 if depth < 5 else 7)
    text = "".join(rng.choice("az_. /\\\"\u00e9\u2028\U0001f41f`") for _ in range(rng.randrange(6)))
    if kind == 7:
        return [x for x in (someone(rng, depth + 1) for _ in range(rng.randrange(4))) if type(x) is not list]
    if kind == 8:
        return {f"k{text}{i}": someone(rng, depth + 1) for i in range(rng.randrange(4))}
    return [None, True, False, rng.choice([0, -1, 2**63 - 1, -2**63, 2**53 + 1]), rng.choice([0.1, 3.0, -0.0, 1e300, 5e-324]), text, "12"][kind]


def exactly(x):
    return (type(x), [(k, exactly(v)) for k, v in sorted(x.items())] if type(x) is dict else [exactly(v) for v in x] if type(x) is list
            else (x, math.copysign(1, x)) if type(x) is float else x)


def test_what_was_saved_comes_back_exactly(one):
    rng = random.Random(11)
    for i in range(400):
        d = {f"a{j}": someone(rng) for j in range(rng.randrange(5))}
        one.real().run(lambda tx: tx.set(f"notes/n{i}", d))
        assert exactly(one.docs[f"notes/n{i}"]) == exactly(d) == exactly(one.real().run(lambda tx: tx.get(f"notes/n{i}")))
    assert {p: exactly(d) for p, d in one.real().run(lambda tx: tx.list("notes")).items()} == {p: exactly(d) for p, d in one.docs.items()}


@pytest.mark.parametrize("what", [2**63, -2**63 - 1, float("nan"), float("inf"), (1,), {1}, b"x", START, [[1]], [1, [2]], {"": 1}, {"__a__": 1}, {1: 2}, {"x" * 1501: 1}, {"a": {"b": (1,)}}])
def test_what_firestore_cant_keep_is_refused_before_it_is_sent(one, what):
    with pytest.raises((ValueError, TypeError)):
        one.real().run(lambda tx: tx.set("notes/a", {"x": what}))
    assert names(one) == ["beginTransaction", "rollback"] and not one.docs
    for d in (what, None, [1]):
        if type(d) is not dict:
            with pytest.raises((ValueError, TypeError)):
                one.real().run(lambda tx: tx.set("notes/a", d))


@pytest.mark.parametrize("path", ["notes", "notes/", "/a", "notes/a/b", "notes/a/b/c", "Notes/a", "notes/.", "notes/..", "notes/__a__", "notes/" + "x" * 1501, "", "no-tes/a", "notes\n/a"])
def test_only_the_path_of_a_document(one, path):
    for act in (lambda tx: tx.get(path), lambda tx: tx.set(path, {}), lambda tx: tx.list(path if path != "notes" else "notes/a")):
        with pytest.raises(ValueError):
            one.real().run(act)
    assert set(names(one)) == {"beginTransaction", "rollback"}


def test_the_project_is_checked():
    for p in ("", "a/b", "strathe-studies/x", "Strathe", "abc", "strathe-studies\n"):
        with pytest.raises(ValueError):
            f.Store(None, p)


def test_none_only_if_firestore_says_so(one):
    one.docs["notes/a"] = {}
    assert one.real().run(lambda tx: (tx.get("notes/a"), tx.get("notes/b"))) == ({}, None)
    name = {"name": f"{DOCS}/notes/b", "fields": {}}
    at = {"readTime": "2027-01-10T12:00:00Z"}
    answer: Any
    for answer in ([], [{}], [at], {}, None, [at, at], [{"missing": name["name"]}], [{**at, "missing": f"{DOCS}/notes/c"}], [{**at, "missing": name["name"]}] * 2, "x", [None],
                   [{**at, "found": {"name": f"{DOCS}/notes/c"}}], [{**at, "found": {}}], [{**at, "found": None}], [{**at, "found": name, "missing": name["name"]}],
                   [{**at, "found": {**name, "name": "projects/strathe-studiex/databases/(default)/documents/notes/b"}}], [{"readTime": "yesterday", "found": name}], [{"readTime": 5, "found": name}],
                   [{**at, "found": {**name, "fields": {"a": {"timestampValue": at["readTime"]}}}}], [{**at, "found": {**name, "fields": {"a": {}}}}], [{**at, "found": {**name, "fields": []}}],
                   [{**at, "found": {**name, "fields": {"a": {"integerValue": 5}}}}], [{**at, "found": {**name, "fields": {"a": {"doubleValue": "NaN"}}}}],
                   [{**at, "found": {**name, "fields": {"a": {"stringValue": "x", "nullValue": None}}}}], [{**at, "found": {**name, "fields": {"a": {"booleanValue": "false"}}}}]):
        one.google.fault = lambda call, n, answer=answer: ([answer] if answer is None else answer) if call == "batchGet" else None
        with pytest.raises(Refused):
            one.real().run(lambda tx: tx.set("notes/x", tx.get("notes/b") or {"none": True}))
    assert "notes/x" not in one.docs and "commit" not in names(one)[4:]


def test_a_database_that_isnt_there_is_no_missing_document(one):
    for call in ("beginTransaction", "batchGet", "runQuery", "commit"):
        for status in (404, 409, 403):
            one.google.fault = lambda now, n, call=call, status=status: tc.c._failed("x", "POST", status, "NOPE", {}) if now == call else None
            with pytest.raises(Refused):
                one.real().run(lambda tx: (tx.get("notes/a"), tx.list("notes"), tx.set("notes/a", {})))
    assert not one.docs and not one.slept


def test_a_list_has_all_of_the_collection_and_nothing_else(one):
    assert one.real().run(lambda tx: tx.list("notes")) == {}
    one.docs |= {"notes/a": {"x": 1}, "notes/b": {}, "note/c": {}, "notesandmore/d": {}}
    assert one.real().run(lambda tx: tx.list("notes")) == {"notes/a": {"x": 1}, "notes/b": {}}
    at, a = {"readTime": "2027-01-10T12:00:00Z"}, {"name": f"{DOCS}/notes/a"}
    answer: Any
    for answer in ([], [{}], {}, [{"document": a}], [{**at, "document": a}] * 2, [{**at, "document": {"name": f"{DOCS}/other/a"}}], [{**at, "document": {"name": f"{DOCS}/notes/a/b/c"}}], [{**at, "document": None}]):
        one.google.fault = lambda call, n, answer=answer: answer if call == "runQuery" else None
        with pytest.raises(Refused):
            one.real().run(lambda tx: tx.list("notes"))
    one.google.fault = lambda call, n: [{**at, "skippedResults": 0}, {**at, "document": a}, {"done": True}] if call == "runQuery" else None
    assert one.real().run(lambda tx: tx.list("notes")) == {"notes/a": {}}


def test_the_time_is_firestores_and_of_the_newest_read(one):
    at = {"n": 0}

    def fault(call, n):
        if call != "batchGet":
            return None
        at["n"] += 1
        return [{"readTime": ["2027-01-10T12:00:01.123456999Z", "2027-01-10T12:00:03Z", "2027-01-10T12:00:02.5Z"][at["n"] - 1], "missing": one.google.calls[-1][1]["documents"][0]}]
    one.google.fault = fault

    def change(tx):
        out = []
        for x in "abc":
            tx.get(f"notes/{x}")
            out.append(tx.time())
        tx.set("notes/a", {})
        return [*out, tx.time()]
    s = dt.timedelta(seconds=1)
    assert one.real().run(change) == [START + s + dt.timedelta(microseconds=123456), START + 3 * s, START + 3 * s, START + 3 * s]


def test_the_time_before_anything_was_read(one):
    got = one.real().run(lambda tx: tx.time())
    assert got == START and names(one) == ["beginTransaction", "batchGet", "commit"] and not one.docs
    one.real().run(lambda tx: tx.list("notes"))
    before = len(one.google.calls)
    assert one.real().run(lambda tx: (tx.list("notes"), tx.time()))[1] == START and names(one)[before:] == ["beginTransaction", "runQuery", "commit"]


def test_no_read_after_a_write(one):
    for read in (lambda tx: tx.get("notes/a"), lambda tx: tx.list("notes"), lambda tx: tx.time()):
        with pytest.raises(RuntimeError):
            one.real().run(lambda tx: (tx.set("notes/a", {}), read(tx)))
    assert not one.docs


def test_a_write_is_what_it_was_when_it_was_made(one):
    def change(tx):
        d = {"x": [1]}
        tx.set("notes/a", {"x": 0, "y": 1})
        tx.set("notes/a", d)
        d["x"].append(2)
    one.real().run(change)
    assert one.docs == {"notes/a": {"x": [1]}} and len(one.google.calls[-1][1]["writes"]) == 1


# ---------------------------------------------------------------- failures

def test_a_commit_without_an_answer_is_never_called_contention_and_never_sent_again(one):
    for fault, saved in (("before", False), ("after", True), (tc.c.failure(Transient, "x", 503, "UNAVAILABLE"), False)):
        one.docs.clear()
        one.google.calls.clear()
        ran: list = []

        def change(tx, ran=ran):
            ran.append(1)
            tx.get("notes/a")
            tx.set("notes/a", {"n": 1})
        one.google.fault = lambda call, n, fault=fault: fault if call == "commit" else None
        with pytest.raises(Transient):
            one.real().run(change)
        assert names(one) == ["beginTransaction", "batchGet", "commit"] and len(ran) == 1 and bool(one.docs) == saved
    assert not one.slept


def test_a_commit_without_writes_can_be_asked_again(one):
    one.google.fault = lambda call, n: "after" if call == "commit" and n < 3 else None
    assert one.real().run(lambda tx: tx.get("notes/a")) is None and names(one).count("commit") == 3


@pytest.mark.parametrize("call", ["beginTransaction", "batchGet", "runQuery"])
def test_no_answer_before_the_commit_is_tried_again(one, call):
    def change(tx):
        n = (tx.get("notes/a") or {"n": 0})["n"]
        tx.list("notes")
        tx.set("notes/a", {"n": n + 1})
        return n
    one.google.fault = lambda now, n: "after" if now == call and n < 4 else None
    assert one.real().run(change) == 0 and one.docs == {"notes/a": {"n": 1}} and len(one.slept) == 3
    assert names(one).count("rollback") == (0 if call == "beginTransaction" else 3)
    assert all(not x[1]["options"]["readWrite"] for x in one.google.calls if x[0] == "beginTransaction")
    one.google.calls.clear()
    one.google.fault = lambda now, n: "before" if now == call else None
    with pytest.raises(Contention):
        one.real(3).run(change)
    assert names(one).count("beginTransaction") == 3 and one.docs == {"notes/a": {"n": 1}}


@pytest.mark.parametrize("call", ["beginTransaction", "batchGet", "runQuery", "commit"])
def test_an_aborted_transaction_runs_again_and_says_so(one, call):
    ran: list = []

    def change(tx):
        ran.append(1)
        tx.get("notes/a")
        tx.list("notes")
        tx.set("notes/a", {"n": len(ran)})
        return len(ran)
    one.google.fault = lambda now, n: tc.c._failed("x", "POST", 409, "ABORTED", {}) if now == call and n < 3 else None
    assert one.real().run(change) == len(ran) == (1 if call == "beginTransaction" else 3) and one.docs == {"notes/a": {"n": len(ran)}}
    begun = [x[1]["options"]["readWrite"] for x in one.google.calls if x[0] == "beginTransaction"]
    ids = [base64.b64encode(b"t%d" % i).decode() for i in (1, 2)]
    assert begun == ([{}] * 3 if call == "beginTransaction" else [{}, *({"retryTransaction": x} for x in ids)])
    assert "rollback" not in names(one)                     # Firestore has ended it itself
    one.google.fault = lambda now, n: tc.c._failed("x", "POST", 409, "ABORTED", {}) if now == call else None
    with pytest.raises(Contention):
        one.real(4).run(change)


def test_it_waits_longer_each_time_and_then_gives_up(one, monkeypatch):
    asked: list = []

    def uniform(a, b):
        asked.append((a, b))
        return b
    monkeypatch.setattr(f.random, "uniform", uniform)
    one.google.fault = lambda call, n: "before"
    with pytest.raises(Contention):
        one.real().run(lambda tx: None)
    assert asked == [(0, x) for x in (0.1, 0.2, 0.4, 0.8, 1.6, 3.2, 4.0, 4.0, 4.0)] and one.slept == [b for _, b in asked]
    now = {"t": 0.0}
    monkeypatch.setattr(f, "time", type("T", (), {"monotonic": staticmethod(lambda: now["t"])}))
    one.google.calls.clear()

    def slow(call, n):
        now["t"] += 25
        return "before"
    one.google.fault = slow
    with pytest.raises(Contention):
        one.real().run(lambda tx: None)
    assert names(one) == ["beginTransaction"] * 3           # at 0, 25 and 50 seconds, and none at 75


def test_what_change_raises_comes_out_and_nothing_is_written(one):
    class Mine(Exception):
        pass
    e = Mine("x")

    def change(tx):
        tx.get("notes/a")
        tx.set("notes/a", {})
        raise e
    for one.google.fault in (lambda call, n: None, lambda call, n: "before" if call == "rollback" else None):
        with pytest.raises(Mine) as caught:
            one.real().run(change)
        assert caught.value is e and not one.docs and names(one)[-3:] == ["beginTransaction", "batchGet", "rollback"]

    def own(tx):
        raise Transient("of something else")                # not Firestore's, so there is nothing to try again
    one.google.fault = lambda call, n: None
    one.google.calls.clear()
    with pytest.raises(Transient, match="something else"):
        one.real().run(own)
    assert names(one) == ["beginTransaction", "rollback"]


@pytest.mark.parametrize("other", [False, True])
def test_a_failed_read_that_change_swallows_still_counts(one, other):
    def change(tx):
        try:
            tx.get("notes/a")
        except Exception:
            if other:
                raise KeyError("made of it") from None
        tx.set("notes/a", {"seen": "nothing"})
    one.google.fault = lambda call, n: tc.c._failed("x", "POST", 403, "PERMISSION_DENIED", {}) if call == "batchGet" else None
    with pytest.raises(Refused):
        one.real().run(change)
    one.google.fault = lambda call, n: "before" if call == "batchGet" else None
    with pytest.raises(Contention):
        one.real().run(change)
    one.google.fault = lambda call, n: [] if call in ("batchGet", "runQuery") else None
    with pytest.raises(Refused):
        one.real().run(change)

    def listing(tx):
        try:
            tx.list("notes")
        except Exception:
            tx.set("notes/a", {})
    one.google.fault = lambda call, n: [{"readTime": "2027-01-10T12:00:00Z", "document": 5}] if call == "runQuery" else None
    with pytest.raises(Refused):
        one.real().run(listing)
    assert not one.docs


def test_a_transaction_without_a_name(one):
    answer: Any
    for answer in ({}, [], {"transaction": ""}, {"transaction": 5}):
        one.google.fault = lambda call, n, answer=answer: answer
        with pytest.raises(Refused):
            one.real().run(lambda tx: None)
        assert set(names(one)) == {"beginTransaction"}


# ---------------------------------------------------------------- several at once

@pytest.mark.parametrize("kind", [RealStore, Early])
def test_a_document_that_appears_after_the_list_is_noticed(kind):
    """If Firestore does it as its page on contention promises. The first real calls have to show it."""
    s = kind()
    s.clock = lambda: START
    done: list = []

    def change(tx):
        n = len(tx.list("notes"))
        if not done:
            done.append(1)
            f.Store(s.google.ask, "strathe-studies").run(lambda t: t.set("notes/other", {}))
        tx.set(f"notes/{n}", {"n": n})
        return n
    assert f.Store(s.google.ask, "strathe-studies", 5, lambda _: None).run(change) == 1 and s.conflicts == 1


@pytest.mark.parametrize("seed", range(6))
def test_any_order_is_as_one_after_the_other(seed):
    """Random changes in eight threads, with lost answers. Run one after the other in the order of their commits, they give the same."""
    s: Any = (RealStore, Early)[seed % 2]()
    rng = random.Random(seed)
    s.clock = lambda: START
    order: list = []
    real = s.google.answer

    def answer(call, body):
        with s.google.lock:
            a = real(call, body)
            if call == "commit" and body["writes"]:
                order.append(body["transaction"])
            return a
    s.google.answer = answer
    lose = random.Random(seed + 100)
    s.google.fault = lambda call, n: lose.choice([None] * 12 + ["before", "after"]) if call != "commit" or n % 7 else None
    plans = [(i, [f"notes/{rng.randrange(5)}" for _ in range(rng.randrange(1, 4))], rng.random() < 0.4, f"notes/{rng.randrange(7)}") for i in range(60)]

    def change(plan, tx, saw=None):
        i, reads, whole, write = plan
        got = [tx.get(p) for p in reads] + ([sorted(tx.list("notes").items())] if whole else [])
        if saw is not None:
            saw.append((tx.id, i))
        tx.set(write, {"by": i, "of": tr.hashlib.sha256(repr(got).encode()).hexdigest()})
    saw: list = []

    def one(plan):
        try:
            f.Store(s.google.ask, "strathe-studies", 40, lambda _: None).run(lambda tx: change(plan, tx, saw))
        except Transient:
            pass                                            # saved or not: `order` knows
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, plans))
    who = dict(saw)
    docs: dict[str, dict] = {}

    class Plain:
        get = staticmethod(lambda p: copy.deepcopy(docs.get(p)))
        list = staticmethod(lambda c: copy.deepcopy(docs))
        set = staticmethod(docs.__setitem__)
    done = [who[t] for t in order]
    assert len(done) == len(set(done)) > 30                 # nobody's change was saved twice
    for i in done:
        change(plans[i], Plain)
    assert docs == s.docs


def test_only_calls_that_its_role_allows(one):
    """The permissions of each method, from the page native/docs/security/iam."""
    needs = {"beginTransaction": {"datastore.databases.get"}, "rollback": {"datastore.databases.get"}, "batchGet": {"datastore.entities.get"},
             "runQuery": {"datastore.entities.get", "datastore.entities.list"}, "commit": {"datastore.entities.create", "datastore.entities.update"}}
    have = json.loads((ROOT / "infra/projects/config.json").read_text(encoding="utf-8"))["roles"]["stratheRecordWriter"]
    calls = set(re.findall(r'(?:_ask|_read)\("(\w+)"', SOURCE))
    assert calls == set(needs) and set().union(*needs.values()) == set(have)


# ---------------------------------------------------------------- each rule is needed

def with_one(test, *args):
    def go():
        s = RealStore()
        s.clock = lambda: START
        s.slept = []
        s.real = lambda tries=10: f.Store(s.google.ask, "strathe-studies", tries, s.slept.append)
        test(s, *args)
    return go


def patched(test):
    def go():
        with pytest.MonkeyPatch.context() as m:
            with_one(test, m)()
    return go


EXACT, NONE, LIST = with_one(test_what_was_saved_comes_back_exactly), with_one(test_none_only_if_firestore_says_so), with_one(test_a_list_has_all_of_the_collection_and_nothing_else)
TIME, LOST, GONE = with_one(test_the_time_is_firestores_and_of_the_newest_read), with_one(test_a_commit_without_an_answer_is_never_called_contention_and_never_sent_again), with_one(test_a_database_that_isnt_there_is_no_missing_document)
RAISES, WAITS = with_one(test_what_change_raises_comes_out_and_nothing_is_written), patched(test_it_waits_longer_each_time_and_then_gives_up)
SWALLOWED, TOLD = with_one(test_a_failed_read_that_change_swallows_still_counts, False), with_one(test_a_failed_read_that_change_swallows_still_counts, True)


def unkept(x):
    return with_one(test_what_firestore_cant_keep_is_refused_before_it_is_sent, x)


def path(x):
    return with_one(test_only_the_path_of_a_document, x)


def aborted(call):
    return with_one(test_an_aborted_transaction_runs_again_and_says_so, call)


def again(call):
    return with_one(test_no_answer_before_the_commit_is_tried_again, call)


BREAKS = [
    ("                if writes and not _aborted(e):\n", "                if False:\n", LOST), ("                if writes and not _aborted(e):\n", "                if not _aborted(e):\n", with_one(test_a_commit_without_writes_can_be_asked_again)),
    ("                if writes and not _aborted(e):\n", "                if writes:\n", aborted("commit")), ('raise Transient("Firestore doesn\'t say whether it saved this") from None', 'raise Contention from None', LOST),
    ('{**body, "transaction": self.id}', "body", NONE), ("            if tx.failed:\n", "            if False:\n", None),
    ("                if tx.failed:\n                    raise tx.failed\n", "", SWALLOWED), ("                if tx.failed and e is not tx.failed:\n                    raise tx.failed from None\n", "", TOLD),
    ("                if isinstance(tx.failed, Transient): ", "                if isinstance(e, Transient): ", RAISES), ("                if isinstance(tx.failed, Transient): ", "                if e is tx.failed: ", GONE),
    ("                if before is None:\n                    self._end(tx)\n", "", RAISES), ("                if before is None:\n                    self._end(tx)\n", "                self._end(tx)\n", aborted("batchGet")),
    ("        except Exception:                                   # it ends by itself\n            pass\n", "        except ValueError:\n            pass\n", RAISES),
    ('{"retryTransaction": before} if before else {}', "{}", aborted("commit")), ("before = tx.id if _aborted(e) else None", "before = None", aborted("commit")),
    ("before = tx.id if _aborted(tx.failed) else None", "before = tx.id", again("batchGet")), ("            except Transient:\n                continue\n", "            except ValueError:\n                continue\n", again("beginTransaction")),
    ("        except Missing: ", "        except ValueError: ", GONE), ("        except Exists: ", "        except ValueError: ", GONE),
    ("        if self.writes:\n", "        if False:\n", with_one(test_no_read_after_a_write)), ("self.at = max(times + [self.at] if self.at else times)", "self.at = max(times)", TIME),
    ("self.at = max(times + [self.at] if self.at else times)", "self.at = self.at or max(times)", TIME), (".ljust(6, '0')[:6]", ".ljust(6, '0')[:3]", TIME), ("            if not times:\n", "            if False:\n", LIST),
    ("        if self.at is None:\n            self.get(CLOCK)\n", "", with_one(test_the_time_before_anything_was_read)), ("        if self.at is None:\n            self.get(CLOCK)\n", "        self.get(CLOCK)\n", with_one(test_the_time_before_anything_was_read)),
    ("            if len(answer) != 1 or ", "            if not answer or ", NONE), (' or "readTime" not in answer[0]:', ":", None), ('                if answer[0]["missing"] != name:\n', "                if False:\n", NONE),
    ('            if at != path or "missing" in answer[0]:', '            if "missing" in answer[0]:', NONE), ('            if at != path or "missing" in answer[0]:', "            if at != path:", NONE),
    ('            if before != self.store.root + "/":\n                raise ValueError\n', "", NONE), ("if path in out or not", "if not", LIST), ('if path in out or not path.startswith(collection + "/"):', "if path in out:", LIST),
    ("self.writes[_path(path)] = _fields(value) ", "self.writes[path] = _fields(value) ", path("notes/a/b")), ('name = f"{self.store.root}/{_path(path)}"', 'name = f"{self.store.root}/{path}"', path("notes/a/b")),
    ('        if not re.fullmatch(r"[a-z]+", collection):\n            raise ValueError("not a collection")\n', "", path("notes")), (' or name in (".", "..")', "", path("notes/..")), (' or "/" in name', "", path("notes/a/b")),
    ("    _name(name)\n    return path", "    return path", path("notes/__a__")), ("    _name(name)\n    return path", "    return path", path("notes/")), (' or re.fullmatch(r"(?s)__.*__", name)', "", unkept({"__a__": 1})),
    (' or len(name.encode("utf-8", "replace")) > 1500', "", unkept({"x" * 1501: 1})), ("not isinstance(name, str) or ", "", unkept({1: 2})), ("        if not -2**63 <= value < 2**63:", "        if False:", unkept(2**63)),
    ("        if not math.isfinite(value):", "        if False:", unkept(float("inf"))), ("        if any(type(x) is list for x in value):", "        if False:", unkept([[1]])),
    ("    if type(value) is list:\n", "    if isinstance(value, (list, tuple)):\n", unkept((1,))), ('    if type(value) is bool:\n        return {"booleanValue": value}\n', "", unkept),
    ('{"integerValue": str(value)}', '{"doubleValue": value}', EXACT), ("            return float(x)", "            return x", EXACT), ('x.get("values", [])', 'x["values"]', EXACT), ('x.get("fields", {})', 'x["fields"]', EXACT),
    ('found.get("fields", {})', 'found["fields"]', LIST), ("        (kind, x), = value.items()", "        kind, x = next(iter(value.items()))", NONE), ('kind == "booleanValue" and type(x) is bool', 'kind == "booleanValue"', NONE),
    ("                if time.monotonic() + wait > over:\n                    break\n", "", WAITS), ("min(LONGEST, FIRST * 2 ** (n - 1))", "FIRST * 2 ** (n - 1)", WAITS), ("                self._sleep(wait)\n", "", WAITS),
    ("random.uniform(0, min", "random.uniform(1, min", WAITS), ("for n in range(self._tries):", "for n in range(self._tries + 1):", WAITS), ("        raise Contention(", "        raise Transient(", WAITS),
    ("isinstance(transaction, str) or not transaction", "isinstance(transaction, str)", with_one(test_a_transaction_without_a_name)), (r'r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project', r'r"(?s).*", project', test_the_project_is_checked),
    ("        except Refused as e:\n            self.failed = e\n            raise\n        return out", "        except ZeroDivisionError:\n            raise\n        return out", SWALLOWED),
    ("            return document\n        except Refused as e:\n            self.failed = e\n            raise\n", "            return document\n        except ZeroDivisionError:\n            raise\n", None),
    ("        except Exception as e:\n            self.failed = e\n            raise\n", "        except ZeroDivisionError:\n            raise\n", SWALLOWED),
]


def test_a_document_of_another_form_that_change_swallows(one):
    def change(tx):
        try:
            tx.get("notes/a")
        except Exception:
            tx.set("notes/a", {})
    for answer in ([{"found": {"name": f"{DOCS}/notes/a"}}, {"readTime": "2027-01-10T12:00:00Z"}], [{"readTime": "2027-01-10T12:00:00Z", "found": 5}]):
        one.google.fault = lambda call, n, answer=answer: answer if call == "batchGet" else None
        with pytest.raises(Refused):
            one.real().run(change)
    assert not one.docs


SPECIAL = {' or "readTime" not in answer[0]:': with_one(test_a_document_of_another_form_that_change_swallows), "            return document\n        except Refused as e:": with_one(test_a_document_of_another_form_that_change_swallows)}


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, test = BREAKS[n]
    test = test or next((t for k, t in SPECIAL.items() if old.startswith(k)), SWALLOWED)
    test = EXACT if test is unkept else test
    assert SOURCE.count(old) == 1, f"{old!r} is in firestore.py {SOURCE.count(old)} times"
    test()                                                  # passes on the real code
    monkeypatch.setitem(globals(), "f", tc.module(SOURCE.replace(old, new), "firestore_under_test"))
    try:
        test()
    except NameError:                                       # the break itself is wrong, so it shows nothing
        raise
    except (Exception, pytest.fail.Exception):
        return
    pytest.fail(f"nobody notices {new!r}")
