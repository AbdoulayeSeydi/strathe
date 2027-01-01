"""T0-11Y: services/cloud/bucket.py on a stand-in for Cloud Storage, made from its pages. No network.
BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import base64
import contextlib
import email
import email.policy
import hashlib
import json
import random
import sys
import types
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SOURCE = (ROOT / "services" / "cloud" / "bucket.py").read_text(encoding="utf-8")

from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Exists, Item, Missing, Transient  # noqa: E402

HERE, THERE = "strathe-results", "strathe-results-restricted"
HOST = "https://storage.googleapis.com"


def module(source):
    m = types.ModuleType("bucket_under_test")
    exec(compile(source, "bucket_under_test.py", "exec"), m.__dict__)
    return m


b: Any = module(SOURCE)


@contextlib.contextmanager
def gives_up(m):
    """While it is open, the module's json.loads gives up on deep nesting. At which depth the real one does depends on the machine's C stack:
    100,000 brackets raise RecursionError on one and a ValueError on another (GitHub's Linux, Python 3.14). This makes it certain."""
    def loads(*_, **__):
        raise RecursionError("maximum recursion depth exceeded")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(m, "json", types.SimpleNamespace(dumps=json.dumps, loads=loads))
        yield


def md5(data):
    return base64.b64encode(hashlib.md5(data).digest()).decode()


class Cloud:
    """Cloud Storage. `all`: {(bucket, name): (generation, data, metadata)}. `cap`: the most entries that it gives on one page. `before`: called
    before each request with what is asked, so that something can happen in between. `lost`: the next create is made and its answer is lost."""

    def __init__(self):
        self.buckets, self.all, self.cap, self.n, self.seen, self.lost = {HERE, THERE}, {}, 1000, 0, [], False
        self.before = lambda what: None

    def put(self, bucket, name, data, metadata=None):
        self.n += 1
        self.all[bucket, name] = (1_700_000_000_000_000 + self.n, data, metadata or {})

    def find(self, bucket, name):
        if (bucket, name) not in self.all:
            raise Missing
        return self.all[bucket, name]

    @staticmethod
    def split(url, start):
        assert url.startswith(HOST + start)
        bucket, _, rest = url[len(HOST + start):].partition("/o")
        assert not rest or rest[0] == "/" and "/" not in rest[1:]            # a name is one part of the path
        return bucket, unquote(rest[1:])

    def ask(self, method, url, query={}, body=None):
        assert method == "GET" and body is None
        bucket, name = self.split(url, "/storage/v1/b/")
        self.before("entry" if name else "list")
        self.seen.append(("entry" if name else "list", dict(query)))
        if name:
            generation, data, metadata = self.find(bucket, name)
            whole = {"name": name, "generation": str(generation), "size": str(len(data)), "md5Hash": md5(data), **({"metadata": metadata} if metadata else {})}
            return {k: v for k, v in whole.items() if k in query["fields"].split(",")}
        if bucket not in self.buckets:
            raise Missing
        assert query["fields"] == "items(name,size,md5Hash),nextPageToken"
        n = min(query["maxResults"], self.cap)
        found = sorted((x for x in self.all if x[0] == bucket and x[1].startswith(query["prefix"])), key=lambda x: x[1].encode())
        found = [x for x in found if x[1].encode() > base64.b64decode(query.get("pageToken", ""))]
        out: dict[str, Any] = {"items": [{"name": x[1], "size": str(len(self.all[x][1])), "md5Hash": md5(self.all[x][1])} for x in found[:n]]} if found else {}
        if len(found) > n:
            out["nextPageToken"] = base64.b64encode(found[n - 1][1].encode()).decode()
        return out

    def fetch(self, method, url, query={}, headers={}, data=None, token=True):
        assert token
        if method == "GET":
            bucket, name = self.split(url, "/download/storage/v1/b/")
            self.before("download")
            self.seen.append(("download", dict(query)))
            assert query["alt"] == "media" and headers["Accept-Encoding"] == "gzip"
            generation, stored, _ = self.find(bucket, name)
            if str(generation) != query.get("generation", str(generation)):
                raise Missing
            return 200, {}, stored
        assert method == "POST" and query["uploadType"] == "multipart"
        bucket, _ = self.split(url, "/upload/storage/v1/b/")
        self.before("create")
        m = email.message_from_bytes(b"Content-Type: " + headers["Content-Type"].encode() + b"\r\n\r\n" + data, policy=email.policy.HTTP)      # Python's own reader, not my writer
        parts: list[Any] = [x.get_payload(decode=True) for x in m.iter_parts()]
        assert len(parts) == 2
        entry = json.loads(parts[0])
        if md5(parts[1]) != entry["md5Hash"]:
            raise Refused("400")
        if query.get("ifGenerationMatch") == 0 and (bucket, entry["name"]) in self.all:
            raise Exists
        self.put(bucket, entry["name"], parts[1], entry["metadata"])
        if self.lost:
            self.lost = False
            raise Transient
        return 200, {}, json.dumps({"name": entry["name"], "md5Hash": md5(parts[1])}).encode()


def world(m):
    cloud = Cloud()
    return cloud, m.Bucket(cloud.ask, cloud.fetch)


def refused(act, *args, kind=Refused):
    with pytest.raises(kind) as e:
        act(*args)
    assert type(e.value) is kind
    assert not any(str(x) in str(e.value) for x in args[:2] if len(str(x)) > 4)     # no name of a bucket or an object
    return e.value


def some_name(r):
    return "results/" + "".join(r.choice("ab/ %?#é=&+\u4e2d.") for _ in range(r.randrange(1, 12))) + "x"


# ---------------------------------------------------------------- the tests; each takes the module, so that BREAKS can hand it a broken one

def what_was_created_is_read(m):
    r = random.Random(4)
    for i in range(150):
        cloud, bucket = world(m)
        for _ in range(3):
            name, codes = some_name(r), {} if i % 3 == 0 else {"registry-codes": json.dumps([f"partner_{r.randrange(99)}"]), "é": "ü\n"}
            data = r.choice([b"", b"\r\n", b"--strathe-0", b"\r\n--strathe-0--\r\n strathe-1", b"\x1f\x8b\x08", r.randbytes(r.randrange(3000)), b"\n" * r.randrange(9)])
            if (HERE, name) in cloud.all:
                continue
            bucket.create(HERE, name, data, codes)
            assert bucket.get(HERE, name) == data and bucket.metadata(HERE, name) == codes and cloud.all[HERE, name][1:] == (data, codes)
            assert Item(name, len(data), hashlib.md5(data).hexdigest()) in bucket.list(HERE, "results/")
            refused(bucket.get, THERE, name, kind=Missing)
    cloud, bucket = world(m)
    for bad in ({"a": 1}, {1: "a"}, {"a": None}):
        refused(bucket.create, HERE, "x", b"", bad)
    for name in ("", ".", ".."):
        refused(bucket.create, HERE, name, b"", {})
        refused(bucket.get, HERE, name)
        refused(bucket.metadata, HERE, name)
    for where in ("", "a/b", "A" * 9, "x/o/y?"):
        refused(bucket.create, where, "x", b"", {})
        refused(bucket.list, where, "x")
    assert not cloud.all and not cloud.seen


def never_overwrites(m):
    cloud, bucket = world(m)
    bucket.create(HERE, "a", b"first", {"k": "v"})
    before = dict(cloud.all)
    for data, metadata in ((b"second", {}), (b"first", {"k": "v"}), (b"", {})):
        refused(bucket.create, HERE, "a", data, metadata, kind=Exists)
    assert cloud.all == before


def a_lost_answer(m):
    """Nobody knows then whether the object was made, so it is Transient, and neither a success nor Refused."""
    cloud, bucket = world(m)
    cloud.lost = True
    refused(bucket.create, HERE, "a", b"x", {}, kind=Transient)
    refused(bucket.create, HERE, "a", b"x", {}, kind=Exists)
    good = {"name": "a", "md5Hash": md5(b"x")}
    for status, answer in ((200, b""), (200, b"[]"), (200, b"{}"), (200, b"[" * 100_000), (200, json.dumps({**good, "name": "b"}).encode()), (200, json.dumps({**good, "md5Hash": md5(b"y")}).encode()),
                           (200, json.dumps({**good, "md5Hash": 1}).encode()), (308, json.dumps(good).encode())):
        refused(m.Bucket(cloud.ask, lambda *_: (status, {}, answer)).create, HERE, "a", b"x", {}, kind=Transient)
    readable = m.Bucket(cloud.ask, lambda *_: (200, {}, json.dumps(good).encode()))
    readable.create(HERE, "a", b"x", {})
    with gives_up(m):
        refused(readable.create, HERE, "a", b"x", {}, kind=Transient)


def download_is_checked(m):
    cloud, bucket = world(m)
    cloud.put(HERE, "a", b"hello")

    def then(answer):
        return m.Bucket(cloud.ask, lambda *_: answer)
    assert then((200, {}, b"hello")).get(HERE, "a") == b"hello"
    for data in (b"hell", b"jello", b"hello ", b""):
        refused(then((200, {}, data)).get, HERE, "a", kind=Transient)
    refused(then((206, {}, b"hello")).get, HERE, "a")
    good = {"name": "a", "generation": "1", "md5Hash": md5(b"hello")}
    for bad in ({"name": "b"}, {"generation": "x"}, {"md5Hash": None}, {"md5Hash": "x"}, {"generation": None}, {"md5Hash": base64.b64encode(b"short").decode()}):
        refused(m.Bucket(lambda *_: {**good, **bad}, lambda *_: (200, {}, b"hello")).get, HERE, "a")
    refused(m.Bucket(lambda *_: [good], lambda *_: (200, {}, b"hello")).get, HERE, "a")
    refused(m.Bucket(lambda *_: {k: v for k, v in good.items() if k != "md5Hash"}, lambda *_: (200, {}, b"hello")).get, HERE, "a")


def changed_meanwhile(m):
    """An object that is replaced or deleted between the two requests is never given as a mix, and not as Missing either."""
    for new in (b"other", b"hello", None):
        cloud, bucket = world(m)
        cloud.put(HERE, "a", b"hello")

        def before(what):
            if what == "download":
                cloud.all.pop((HERE, "a"), None)
                if new is not None:
                    cloud.put(HERE, "a", new)
        cloud.before = before
        refused(bucket.get, HERE, "a", kind=Transient)


def lists_all(m):
    r = random.Random(5)
    for i in range(60):
        cloud, bucket = world(m)
        cloud.cap = r.choice([1, 2, 7, 1000])
        for _ in range(r.randrange(40)):
            cloud.put(r.choice([HERE, HERE, THERE]), r.choice(["results/a/", "results/a", "results/ab/", "ledger/"]) + str(r.randrange(50)) + r.choice(["", "é", "\u4e2d", "\U0001f600"]), r.randbytes(r.randrange(5)))
        for prefix in ("results/a/", "results/", "none/", "ledger/1"):
            got = bucket.list(HERE, prefix)
            assert {(x.name, x.size, x.md5) for x in got} == {(n, len(d), hashlib.md5(d).hexdigest()) for (w, n), (_, d, _) in cloud.all.items() if w == HERE and n.startswith(prefix)}
            assert len({x.name for x in got}) == len(got)
    cloud, bucket = world(m)
    for i in range(2001):
        cloud.put(HERE, f"a/{i}", b"")
    cloud.seen.clear()
    assert len(bucket.list(HERE, "a/")) == 2001 and [q["maxResults"] for _, q in cloud.seen] == [1000] * 3
    refused(bucket.list, "strathe-nothing", "a/")                           # not Missing, and not an empty list


def lists_whole_or_not(m):
    def item(name):
        return {"name": name, "size": "0", "md5Hash": md5(b"")}

    def pages(*all_pages):
        left = list(all_pages)
        return m.Bucket(lambda *_: left.pop(0), None)
    assert [x.name for x in pages({"items": [item("a/1")], "nextPageToken": "t"}, {"nextPageToken": "u"}, {"items": [item("a/2")]}).list(HERE, "a/")] == ["a/1", "a/2"]      # an empty page isn't the end
    assert pages({"items": [{"name": "a/1", "size": "3"}]}).list(HERE, "a/") == [Item("a/1", 3, "")]
    bad: Any
    for bad in (({"items": [item("a/1")], "nextPageToken": "t"}, {"items": [item("a/1")]}), ({"items": [item("a/2"), item("a/1")]},), ({"items": [item("b/1")]},),
                ({"items": [{"size": "1"}]},), ({"items": [{"name": 1, "size": "1"}]},), ({"items": [{"name": "a/1"}]},), ({"items": None},), ({"items": ["x"]},), ([],), (None,),
                ({"nextPageToken": 5},), ({"nextPageToken": ""},), ({"items": [{"name": "a/1", "size": "1", "md5Hash": "?"}]},)):
        refused(pages(*bad).list, HERE, "a/")
    refused(pages({"items": [item("other/secret-partner")]}).list, HERE, "job-inputs/secret-partner")
    n = [0]

    def ask(*_):
        n[0] += 1
        assert n[0] <= 100_000
        return {"nextPageToken": str(n[0])}
    refused(m.Bucket(ask, None).list, HERE, "a/")


def metadata_is_text(m):
    cloud, bucket = world(m)
    cloud.put(HERE, "a", b"")
    assert bucket.metadata(HERE, "a") == {}
    refused(bucket.metadata, HERE, "b", kind=Missing)
    bad: Any
    for bad in ({"name": "a", "metadata": []}, {"name": "a", "metadata": {"k": 1}}, {"name": "a", "metadata": None}, {"name": "b"}, {}, []):
        refused(m.Bucket(lambda *_: bad, None).metadata, HERE, "a")


def failures_pass(m):
    """Each failure comes out as it went in, wherever it happens, and nothing is asked twice."""
    for what, act in (("entry", "get"), ("download", "get"), ("entry", "metadata"), ("list", "list"), ("create", "create")):
        for kind in (Transient, Refused):
            cloud, bucket = world(m)
            cloud.cap = 1
            cloud.put(HERE, "a", b"1")
            cloud.put(HERE, "ab", b"1")
            asked: list = []

            def before(now):
                asked.append(now)
                if now == what and (what != "list" or asked.count("list") == 2):        # on the second page
                    raise kind("503")
            cloud.before = before
            refused(getattr(bucket, act), HERE, "c" if act == "create" else "a", *((b"", {}) if act == "create" else ()), kind=kind)
            assert asked.count(what) == (2 if what == "list" else 1)


TESTS = [what_was_created_is_read, never_overwrites, a_lost_answer, download_is_checked, changed_meanwhile, lists_all, lists_whole_or_not, metadata_is_text, failures_pass]


@pytest.mark.parametrize("test", TESTS, ids=lambda t: t.__name__)
def test_bucket(test):
    test(b)


BREAKS = [
    (what_was_created_is_read, "in data or mark in entry", "in entry"),
    (what_was_created_is_read, '"metadata": dict(metadata)', '"metadata": {}'),
    (what_was_created_is_read, '{"Accept-Encoding": "gzip"}', "{}"),
    (what_was_created_is_read, '_need(all(isinstance(x, str) for kv in metadata.items() for x in kv), "metadata are text")', "pass"),
    (what_was_created_is_read, "        _path(DOWNLOAD, bucket, name)  ", "        pass  "),
    (what_was_created_is_read, "base64.b64encode(md5.digest())", "base64.b64encode(md5.digest()[1:])"),
    (never_overwrites, '"ifGenerationMatch": 0, ', ""),
    (never_overwrites, '"ifGenerationMatch": 0, ', '"ifGenerationMatch": 1, '),
    (a_lost_answer, "if stored != (name, md5.hexdigest()):", "if stored is None:"),
    (a_lost_answer, "if stored != (name, md5.hexdigest()):", "if False:"),
    (a_lost_answer, "if status == 200 else {}", ""),
    (a_lost_answer, 'raise Transient("Cloud Storage: its answer', 'raise Refused("Cloud Storage: its answer'),
    (a_lost_answer, "TypeError, RecursionError)", "TypeError)"),
    (download_is_checked, "if hashlib.md5(data, usedforsecurity=False).hexdigest() != md5:", "if False:"),
    (download_is_checked, "_need(status == 200, str(status))", "pass"),
    (download_is_checked, 'and x.get("name") == name', ""),
    (changed_meanwhile, ', "generation": generation}', "}"),
    (changed_meanwhile, 'raise Transient("Cloud Storage: the object went', 'raise Missing("Cloud Storage: the object went'),
    (lists_all, '**({"pageToken": page} if page else {})', "**{}"),
    (lists_all, "if page is None:\n                return out", "return out"),
    (lists_all, "            out += items", "            out = items"),
    (lists_all, 'raise Refused("Cloud Storage: the bucket isn\'t there") from None', "return []"),
    (lists_whole_or_not, "if page is None:\n                return out", "if not items:\n                return out"),
    (lists_whole_or_not, "name > last and ", ""),
    (lists_whole_or_not, "name > last and ", "name >= last and "),
    (lists_whole_or_not, "and name.startswith(prefix.encode())", ""),
    (lists_whole_or_not, '"the list isn\'t in order, or not of this prefix"', 'prefix'),
    (lists_whole_or_not, '_need(page is None or isinstance(page, str) and page, "the list has another form")', "pass"),
    (lists_whole_or_not, 'raise Refused("Cloud Storage: the list doesn\'t end")', "return out"),
    (metadata_is_text, "_need(isinstance(found, dict) and all(isinstance(v, str) for v in found.values())", "_need(isinstance(found, dict)"),
    (metadata_is_text, "_need(isinstance(found, dict) and all(isinstance(v, str) for v in found.values())", "_need(True"),
    (failures_pass, "except Missing:                                 # it was", "except Exception:  # it was"),
    (failures_pass, "except Missing:\n                raise Refused(\"Cloud Storage: the bucket", "except Exception:\n                raise Refused(\"Cloud Storage: the bucket"),
]


@pytest.mark.parametrize("test, old, new", BREAKS, ids=range(len(BREAKS)))
def test_a_broken_rule_is_noticed(test, old, new):
    assert SOURCE.count(old) >= 1 and old != new
    test(b)
    try:
        test(module(SOURCE.replace(old, new)))
    except (Exception, pytest.fail.Exception):
        return
    pytest.fail(f"{test.__name__} doesn't notice {old!r} -> {new!r}")
