"""services/task/gcs.py against a server on this machine that answers as Google's pages say Cloud Storage does. No network.

    python tests/task/test_gcs.py [workers]        # breaks one rule at a time, as mutations.py does for the other modules"""
import base64
import gzip
import hashlib
import http.client
import http.server
import importlib.util
import json
import random
import ssl
import sys
import threading
import tracemalloc
import urllib.parse
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("task_conftest", Path(__file__).resolve().parent / "conftest.py")
assert _spec and _spec.loader                               # by its path: the type check can't tell the folders' conftest.py apart
conftest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conftest)                       # it puts the repository on sys.path
from services.task import gcs as g  # noqa: E402

FILES, RESULTS, s, study = conftest.FILES, conftest.RESULTS, conftest.s, conftest.study

TOKEN = "ya29.THE-SECRET"
B, N = "strathe-results", "results/pilot-1/a.bin"


def b64(data):
    return base64.b64encode(hashlib.md5(data).digest()).decode()


class Google:
    """Buckets with objects, and what each request looked like. `answer`, if set, is given instead: raw bytes, or a function of the handler."""

    def __init__(self, store=None):
        self.objects, self.answer, self.packed, self.store, self.early = {}, None, set(), store, False
        self.seen: list = []
        google = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                google.seen.append((self.command, self.path, self.headers.items()))
                if google.answer is None:
                    return google.serve(self)
                self.close_connection = True
                if not google.early:                                         # closing with something unread can lose the answer
                    self.body = 0
                    while left := int(self.headers.get("Content-Length", 0)) - self.body:
                        self.body += len(self.rfile.read(min(left, 1 << 16)))
                if callable(google.answer):
                    return google.answer(self)
                self.wfile.write(google.answer)
            do_POST = do_GET

            def log_message(self, *_):
                pass

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *_):
                pass
        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def send(self, h, status, body, headers=()):
        h.send_response(status)
        for k, v in {"Content-Length": str(len(body)), **dict(headers)}.items():
            if v is not None:
                h.send_header(k, v)
        h.end_headers()
        h.wfile.write(body)

    def error(self, h, status, reason):
        self.send(h, status, json.dumps({"error": {"code": status, "message": "of somebody@example.org", "errors": [{"reason": reason}]}}).encode())

    def serve(self, h):
        """Google's rules, written from its pages and not from gcs.py."""
        url = urllib.parse.urlsplit(h.path)
        q = dict(urllib.parse.parse_qsl(url.query, keep_blank_values=True, strict_parsing=True))
        parts = url.path.split("/")
        body = h.rfile.read(size := int(h.headers.get("Content-Length", 0)))
        if len(body) < size:                                                 # the sender gave up: nothing is stored
            h.close_connection = True
            return None
        if h.headers["Authorization"] != f"Bearer {TOKEN}":
            return self.error(h, 401, "authError")
        try:
            if h.command == "POST" and parts[:5] == ["", "upload", "storage", "v1", "b"] and parts[6:] == ["o"] and q["uploadType"] == "media":
                if self.store:
                    self.store.create(parts[5], q["name"], body)
                elif q.get("ifGenerationMatch") == "0" and (parts[5], q["name"]) in self.objects:
                    raise s.Exists
                self.objects[parts[5], q["name"]] = body
                return self.send(h, 200, json.dumps({"md5Hash": b64(body)}).encode())
            if parts[:5] == ["", "download", "storage", "v1", "b"] and parts[6] == "o" and len(parts) == 8 and q == {"alt": "media"}:
                at = (parts[5], urllib.parse.unquote(parts[7], errors="strict"))
                if self.store:
                    self.store.get(*at, type("Sink", (), {"write": lambda *_: None}))
                    return self.send(h, 200, self.store.objects[at], {"x-goog-hash": f"crc32c=AAAAAA==,md5={b64(self.store.objects[at])}"})
                if at not in self.objects:
                    raise s.Missing
                data = self.objects[at]
                facts = {"x-goog-hash": f"crc32c=AAAAAA==,md5={b64(data)}", "x-goog-stored-content-length": str(len(data))}
                if at in self.packed and h.headers["Accept-Encoding"] != "gzip":
                    return self.send(h, 200, gzip.decompress(data), {**facts, "Content-Length": None, "Connection": "close"})
                return self.send(h, 200, data, facts)
            if parts[:4] == ["", "storage", "v1", "b"] and parts[5:] == ["o"]:
                if self.store:
                    items, after = self.store.list(parts[4], q["prefix"], int(q.get("pageToken", 0)))
                    items = [{"name": x.name, "size": str(x.size), "md5Hash": base64.b64encode(bytes.fromhex(x.md5)).decode()} for x in items]
                    return self.send(h, 200, json.dumps({"items": items, **({"nextPageToken": str(after)} if after else {})}).encode())
                names = sorted(n for b, n in self.objects if b == parts[4] and n.startswith(q["prefix"]) and n > q.get("pageToken", ""))
                page = names[:int(q["maxResults"])]
                a = {"items": [{"name": n, "size": str(len(self.objects[B, n])), "md5Hash": b64(self.objects[B, n])} for n in page]} if page else {}
                return self.send(h, 200, json.dumps({**a, **({"nextPageToken": page[-1]} if len(page) < len(names) else {})}).encode())
        except s.Exists:
            return self.error(h, 412, "conditionNotMet")
        except s.Missing:
            return self.error(h, 404, "notFound")
        except s.Transient:
            return self.error(h, 503, "backendError")
        self.error(h, 400, "badRequest")


@pytest.fixture
def google(monkeypatch):
    x = Google()
    monkeypatch.setattr(g, "_connection", lambda: http.client.HTTPConnection("127.0.0.1", x.port, timeout=g.TIMEOUT))
    yield x
    x.close()


class Sink:
    def __init__(self):
        self.data = b""

    def write(self, data):
        self.data += data


@pytest.fixture
def store():
    return g.Storage(lambda: TOKEN)


def read(store, name=N):
    sink = Sink()
    store.get(B, name, sink)
    return sink.data


CALLS = {"create": lambda store: store.create(B, N, b"1"), "get": read, "list": lambda store: store.list(B, "results/", None)}


# ---------------------------------------------------------------- what is asked

def test_the_three_calls(google, store, tmp_path):
    f = tmp_path / "f"
    f.write_bytes(bytes(range(256)) * 9000)                                  # more than two blocks
    assert store.create(B, N, b"1,2") == hashlib.md5(b"1,2").hexdigest()
    assert store.create(B, N + "2", f) == hashlib.md5(f.read_bytes()).hexdigest() and store.create(B, N + "0", b"") == hashlib.md5(b"").hexdigest()
    assert (read(store), read(store, N + "2"), read(store, N + "0")) == (b"1,2", f.read_bytes(), b"")
    assert store.list(B, "results/", None) == ([s.Item(N + e, n, hashlib.md5(google.objects[B, N + e]).hexdigest()) for e, n in (("", 3), ("0", 0), ("2", 2304000))], None)
    assert store.list(B, "other/", None) == ([], None)
    assert len(google.seen) == 8 and [x for x in vars(g.Storage) if not x.startswith("_")] == ["create", "get", "list"]


def test_an_object_is_never_overwritten(google, store):
    store.create(B, N, b"first")
    with pytest.raises(s.Exists):
        store.create(B, N, b"second")
    assert google.objects[B, N] == b"first" and all("ifGenerationMatch=0" in p for m, p, _ in google.seen if m == "POST")


@pytest.mark.parametrize("call", CALLS)
def test_one_request_with_the_token_of_the_moment(google, call):
    tokens = iter((TOKEN, "another"))
    store = g.Storage(lambda: next(tokens))
    google.objects[B, N] = b"1"
    try:
        CALLS[call](store)
    except s.Exists:
        pass
    (_, path, headers), = google.seen
    assert dict(headers)["Authorization"] == f"Bearer {TOKEN}" and TOKEN not in path
    with pytest.raises(g.Refused, match="401 authError"):                    # asked again for each request
        CALLS[call](store)


def names():
    """Every character that a name may have (all but surrogates, a line feed and a carriage return), each at least once."""
    text = [chr(c) for c in range(1, 0x110000) if not 0xD800 <= c < 0xE000 and c not in (10, 13)]
    return ["n" + "".join(text[i:i + 250]) for i in range(0, len(text), 250)]


def test_every_name_can_be_undone():
    """By Python's own reading of a URL, for all 1,112,061 characters."""
    for name in names():
        path = g._path(g.DOWNLOAD, B, name)
        assert path.isascii() and path.count("/") == g.DOWNLOAD.count("/") and not set(path) & set(" ?#%\r\n") - {"%"}
        assert urllib.parse.unquote(path.rsplit("/", 1)[1], errors="strict") == name


def test_names_arrive_unchanged(google, store):
    r = random.Random(3)
    some = [r"a/../b", "a//b/", "%2F%", "a+b c", "a?b#c&name=d", "\u00e9e\u0301", "..x", "\U0001f600"] + names()[:40] + r.sample(names(), 40)
    for name in some:
        store.create(B, name, name.encode())
    assert {n for _, n in google.objects} == set(some)
    for name in some:
        assert read(store, name) == name.encode()
        assert name in [x.name for x in store.list(B, name, None)[0]]


@pytest.mark.parametrize("bucket, name", [(B, ""), (B, "."), (B, ".."), (B, "\ud800"), ("", N), ("a/b", N), ("b?x", N), ("../v1", N), ("B" * 5, N), (B + "\n", N)])
def test_a_name_that_cant_be_is_refused(google, store, bucket, name):
    for call in (lambda: store.create(bucket, name, b"1"), lambda: store.get(bucket, name, Sink())):
        with pytest.raises((g.Refused, UnicodeEncodeError)):
            call()
    assert google.seen == []


def test_pages(google, store, monkeypatch):
    monkeypatch.setattr(g, "PAGE", 2)
    for i in range(5):
        google.objects[B, f"p/{i}"] = b"x" * i
    assert [x.size for x in s.Metered(store, s.Limits(3, 0, 0, 0, 0)).list(B, "p/")] == [0, 1, 2, 3, 4] and len(google.seen) == 3
    google.answer = b"HTTP/1.1 200 OK\r\n\r\n" + b'{"nextPageToken": "abc"}'
    assert store.list(B, "p/", None) == ([], "abc")                          # an empty page in between


def test_an_object_without_an_md5(google, store):
    google.answer = b"HTTP/1.1 200 OK\r\n\r\n" + b'{"items": [{"name": "a", "size": "7"}]}'
    assert store.list(B, "a", None) == ([s.Item("a", 7, "")], None)


# ---------------------------------------------------------------- what the answer means

@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("status", [201, 204, 206, 301, 302, 303, 304, 307, 308, 400, 401, 403, 404, 405, 408, 409, 410, 411, 412, 413, 416, 429, 499, 500, 501, 502, 503, 504, 599])
def test_every_status(google, store, call, status):
    google.answer = lambda h: google.send(h, status, b"" if status in (204, 304) else json.dumps(
        {"error": {"message": TOKEN, "errors": [{"reason": "someReason"}]}}).encode(), {"Location": f"http://127.0.0.1:{google.port}/elsewhere"})
    want = s.Transient if status in (408, 429) or status >= 500 else s.Exists if (call, status) == ("create", 412) else s.Missing if (call, status) == ("get", 404) else g.Refused
    with pytest.raises(want) as e:
        CALLS[call](store)
    assert type(e.value) is want and str(status) in str(e.value) and TOKEN not in repr(e.value) and len(google.seen) == 1


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("answer", [b"", b"nonsense\r\n\r\n", b"HTTP/1.1 200 OK\r\nContent-Le", b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{}",
                                    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\n{}", b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n"], ids=range(6))
def test_no_answer_or_one_that_is_cut_short(google, store, call, answer):
    google.answer = answer
    if call == "get" and answer.endswith(b"Content-Le"):                     # the header is cut, and so the length is unknown
        with pytest.raises(g.Refused, match="without a length"):
            CALLS[call](store)
        return
    with pytest.raises((s.Transient, g.Refused) if answer.endswith(b"Content-Le") else s.Transient):
        CALLS[call](store)
    assert len(google.seen) == 1


@pytest.mark.parametrize("call", CALLS)
def test_nobody_answers(google, store, call, monkeypatch):
    monkeypatch.setattr(g, "TIMEOUT", 0.3)
    wait = threading.Event()
    google.answer = lambda h: wait.wait(3)
    with pytest.raises(s.Transient, match="TimeoutError"):
        CALLS[call](store)
    wait.set()
    google.close()
    with pytest.raises(s.Transient):
        CALLS[call](store)


@pytest.mark.parametrize("text", ["", "x", "[]", "null", "{}", '{"md5Hash": null}', '{"md5Hash": 5}', '{"md5Hash": "AAAA"}', '{"md5Hash": "%%"}', '{"md5Hash": "%' + b64(b"1") + '"}', "[" * 100000,
                                  '{"items": [{"name": "a"}]}', '{"items": [{"name": "a", "size": "x"}]}', '{"items": 5}', '{"items": ["a"]}',
                                  '{"items": [{"name": "a", "size": "1", "md5Hash": "AA"}]}', '{"nextPageToken": 5}'], ids=range(17))
def test_a_200_in_another_form(google, store, text):
    google.answer = b"HTTP/1.1 200 OK\r\n\r\n" + text.encode()
    with pytest.raises(g.Refused):
        store.create(B, N, b"1")
    if text != "{}" and "md5Hash\": n" not in text and not text.startswith('{"md5'):
        with pytest.raises(g.Refused):
            store.list(B, "", None)


def test_an_answer_that_is_too_long(google, store, monkeypatch):
    monkeypatch.setattr(g, "ANSWER", 1000)
    google.answer = b"HTTP/1.1 200 OK\r\n\r\n" + b" " * 2000
    with pytest.raises(g.Refused, match="too long"):
        store.list(B, "", None)


@pytest.mark.parametrize("body", [b"", b"x", b"[]", b'{"error": []}', b'{"error": {"errors": [{"reason": "a b\\nc"}]}}', b"[" * 100000], ids=range(6))
def test_an_error_whose_text_is_another(google, store, body):
    google.answer = lambda h: google.send(h, 403, body)
    with pytest.raises(g.Refused) as e:
        read(store)
    assert str(e.value) == "Cloud Storage: 403"


def test_an_answer_that_comes_before_the_file_is_sent(google, store, tmp_path):
    """Google may refuse from the headers alone, and close. What isn't Exists is Transient then, never a success."""
    big = tmp_path / "big"
    big.write_bytes(b"x" * 30_000_000)
    google.early, google.answer = True, lambda h: google.error(h, 412, "conditionNotMet")
    with pytest.raises((s.Exists, s.Transient)):
        store.create(B, N, big)
    google.answer = lambda h: google.send(h, 200, json.dumps({"md5Hash": b64(b"")}).encode())
    with pytest.raises(s.Transient):
        store.create(B, N, big)


def test_a_success_isnt_believed_if_the_file_wasnt_sent(monkeypatch, store):
    """On Windows a closed connection loses the answer, so here the connection is made up."""
    class Closed(http.client.HTTPConnection):
        def connect(self):
            self.sock = type("Socket", (), {"sendall": lambda *_: None, "close": lambda _: None})()

        def send(self, data):
            if data == b"1,2":
                raise BrokenPipeError
            super().send(data)

        def getresponse(self):
            return type("Answer", (), {"status": answer})()
    monkeypatch.setattr(g, "_connection", lambda: Closed("127.0.0.1"))
    for answer, want in ((200, s.Transient), (412, s.Exists), (503, s.Transient), (403, g.Refused)):
        monkeypatch.setattr(g, "_reason", lambda r: "")
        with pytest.raises(want):
            store.create(B, N, b"1,2")


# ---------------------------------------------------------------- what is stored

def test_a_gzip_object_comes_as_it_is_stored(google, store):
    google.objects[B, N] = gzip.compress(b"1,2" * 100)
    google.packed.add((B, N))
    assert read(store) == google.objects[B, N]


@pytest.mark.parametrize("facts, good", [
    ({}, True), ({"x-goog-hash": "md5=" + b64(b"1,2")}, True), ({"x-goog-hash": "md5=" + b64(b"1,3")}, False), ({"x-goog-hash": "crc32c=AAAAAA==, md5=" + b64(b"1,3")}, False),
    ({"x-goog-hash": "crc32c=AAAAAA=="}, True), ({"x-goog-stored-content-length": "3"}, True), ({"x-goog-stored-content-length": "4"}, False),
    ({"Content-Length": None}, None), ({"Content-Length": None, "x-goog-stored-content-length": "3"}, True), ({"Content-Length": None, "x-goog-hash": "md5=" + b64(b"1,2")}, True),
    ({"Content-Length": None, "x-goog-stored-content-length": "4"}, False), ({"Content-Length": None, "x-goog-hash": "crc32c=AAAAAA=="}, None)])
def test_a_download_is_compared_with_what_is_stored(google, store, facts, good):
    google.answer = lambda h: google.send(h, 200, b"1,2", facts)
    if good:
        assert read(store) == b"1,2"
    else:
        with pytest.raises(g.Refused if good is None else s.Transient):
            read(store)


def test_a_chunked_download(google, store):
    google.answer = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n1,\r\n1\r\n2\r\n0\r\n\r\n"
    assert read(store) == b"1,2"


def test_a_large_file_isnt_held_in_memory(google, store, tmp_path):
    size, f = 200_000_000, tmp_path / "large"
    with open(f, "wb") as out:
        out.truncate(size)
    got = [0]

    def answer(h):
        if h.command == "POST":
            assert h.body == size
            return google.send(h, 200, json.dumps({"md5Hash": b64(b"")}).encode())
        h.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % size)
        for _ in range(size // 100_000):
            h.wfile.write(bytes(100_000))
    google.answer = answer
    tracemalloc.start()
    try:
        store.create(B, N, f)
        store.get(B, N, type("Count", (), {"write": lambda _, b: got.__setitem__(0, got[0] + len(b))})())
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert got == [size] and peak < 16_000_000


def test_a_failure_of_our_own_disk_isnt_googles(google, store, tmp_path):
    google.objects[B, N] = b"1"
    with pytest.raises(OSError, match="disk full"):
        store.get(B, N, type("Full", (), {"write": lambda *_: (_ for _ in ()).throw(OSError("disk full"))})())
    n = len(google.seen)
    with pytest.raises(FileNotFoundError):
        store.create(B, N, tmp_path / "none")
    assert len(google.seen) == n


@pytest.mark.parametrize("change", [-5, 5])
def test_a_file_that_changes_while_it_is_sent(google, store, tmp_path, monkeypatch, change):
    f = tmp_path / "f"
    f.write_bytes(b"x" * 10)
    real = g.os.stat
    monkeypatch.setattr(g.os, "stat", lambda p, **k: type("Stat", (), {"st_size": 10 - change})() if p == f else real(p, **k))
    if change < 0:
        with pytest.raises(g.Refused, match="shorter"):
            store.create(B, N, f)
        assert not google.objects
    else:                                                                    # what is sent is as long as announced; Metered compares the MD5
        with pytest.raises(s.Stop, match="the stored object's MD5"):
            s.Metered(store, s.Limits(9, 9, 9, 99, 0)).create(B, N, f)


# ---------------------------------------------------------------- the token and the address

@pytest.mark.parametrize("token", ["", "a b", f"{TOKEN}\r\nX: y", f"{TOKEN}\n", "\u00e9"])
def test_a_token_of_another_form_goes_nowhere(google, token):
    for call in CALLS.values():
        with pytest.raises(g.Refused) as e:
            call(g.Storage(lambda: token))
        assert TOKEN not in str(e.value) and e.value.__context__ is None
    assert google.seen == []


def test_the_address_is_googles_over_tls(monkeypatch):
    for name in ("https_proxy", "HTTPS_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    c = g._connection()
    assert (c.host, c.port, c.timeout, vars(c)["_tunnel_host"]) == ("storage.googleapis.com", 443, 60, None)
    context = vars(c)["_context"]
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname


# ---------------------------------------------------------------- a whole task over HTTP

def test_a_job_over_http(job, monkeypatch):
    """Two tasks through Metered and this client, to a server that keeps conftest.py's rules. Each third request fails after it was carried out."""
    real = Google(job.store)
    monkeypatch.setattr(g, "_connection", lambda: http.client.HTTPConnection("127.0.0.1", real.port, timeout=30))
    n = [0]

    def hook(op, name, done):
        n[0] += done
        if done and n[0] % 3 == 0:
            raise s.Transient
    job.store.hook = hook
    bucket, job.store = job.store, g.Storage(lambda: TOKEN)
    try:
        assert [job.run(i, work=study) for i in (0, 1)] == [s.OK, s.OK], job.said
    finally:
        job.store = bucket
        real.close()
    assert len(job.store.names("COMPLETE.json")) == 2 and all(job.store.names(f) for f in FILES) and any(b == RESULTS for b, _ in bucket.objects)


# ---------------------------------------------------------------- one broken rule at a time

G = "gcs.py"
BREAKS = [
    (G, '"ifGenerationMatch": 0, ', "", "never_overwritten"),
    (G, '("POST", 412): Exists, ', "", "every_status"),
    (G, '("GET", 404): Missing', "", "every_status"),
    (G, '{("POST", 412): Exists', '{("POST", 404): Missing, ("POST", 412): Exists', "every_status"),
    (G, "r.status in (408, 429)", "r.status == 429", "every_status"),
    (G, "r.status in (408, 429)", "r.status == 408", "every_status"),
    (G, "r.status >= 500", "r.status > 500", "every_status"),
    (G, "if r.status != 200:", "if r.status >= 300:", "every_status"),
    (G, "        except Missing as e:\n            raise Refused(", "        except Missing as e:\n            raise Missing(", "every_status"),
    (G, " or r.status == 200 and not sent", "", "isnt_believed"),
    (G, "                except OSError:   ", "                except KeyError:   ", "before_the_file_is_sent"),
    (G, 'raise Transient(f"Cloud Storage can\'t be reached', 'raise Refused(f"Cloud Storage can\'t be reached', "nobody_answers"),
    (G, "                r = c.getresponse()\n            except (OSError, HTTPException) as e:", "                r = c.getresponse()\n            except HTTPException as e:", "nobody_answers"),
    (G, "                r = c.getresponse()\n            except (OSError, HTTPException) as e:", "                r = c.getresponse()\n            except OSError as e:", "cut_short"),
    (G, "        data = r.read(n)\n    except (OSError, HTTPException) as e:", "        data = r.read(n)\n    except OSError as e:", "cut_short"),
    (G, "    if not data and r.length: ", "    if False: ", "cut_short"),
    (G, 'quote(x, safe="")', "quote(x)", "names_arrive|can_be_undone"),
    (G, "quote_via=quote, safe=''", "quote_via=quote, safe='&'", "names_arrive"),
    (G, 'or name and name[0] in ("", ".", "..")', "", "cant_be_is_refused"),
    (G, "        _path(DOWNLOAD, bucket, name)  ", "        pass  ", "cant_be_is_refused"),
    (G, "if not re.fullmatch(r\"[a-z0-9][", "if not re.match(r\"[a-z0-9][", "cant_be_is_refused"),
    (G, "if len(data) != 16:", "if False:", "another_form"),
    (G, "validate=True", "validate=False", "another_form"),
    (G, "        except (ValueError, RecursionError):\n            raise Refused", "        except ValueError:\n            raise Refused", "another_form"),
    (G, "if following is not None and not isinstance(following, str):", "if False:", "another_form"),
    (G, "        if len(data) > ANSWER:", "        if False:", "is_too_long"),
    (G, 'if re.fullmatch(r"[A-Za-z]{1,40}", reason) else ""', "", "whose_text_is_another"),
    (G, "{_reason(r)}", "{_whole(r)}", "every_status"),
    (G, 'c.putheader("Accept-Encoding", "gzip") ', "pass ", "gzip_object"),
    (G, "stored != str(size)", "False", "compared_with_what_is_stored"),
    (G, "said[1] != base64.b64encode(md5.digest()).decode()", "False", "compared_with_what_is_stored"),
    (G, "            if not (r.chunked or", "            if False and not (r.chunked or", "compared_with_what_is_stored"),
    (G, "if not (r.chunked or ", "if not (", "chunked_download"),
    (G, "block := f.read(min(BLOCK, size))", "block := f.read()", "held_in_memory"),
    (G, "block := f.read(min(BLOCK, size))", "block := f.read(BLOCK)", "changes_while_it_is_sent"),
    (G, '                raise Refused("the file became shorter while it was sent")', "                return", "changes_while_it_is_sent"),
    (G, "            while block := _read(r, BLOCK):\n                size", "            while block := _read(r, None):\n                size", "held_in_memory"),
    (G, "                sink.write(block)\n", "                try:\n                    sink.write(block)\n                except OSError:\n                    raise Transient('') from None\n", "our_own_disk"),
    (G, r'if not re.fullmatch(r"[\x21-\x7e]+", token):', "if False:", "token_of_another_form"),
    (G, r'if not re.fullmatch(r"[\x21-\x7e]+", token):', r'if not re.match(r"[\x21-\x7e]+", token):', "token_of_another_form"),
    (G, "        self._token = token\n", "        t = token(); self._token = lambda: t\n", "token_of_the_moment"),
    (G, "context=ssl.create_default_context()", "context=ssl._create_unverified_context()", "over_tls"),
    (G, 'HOST = "storage.googleapis.com"', 'HOST = "www.googleapis.com"', "over_tls"),
    (G, 'DOWNLOAD = "/download/storage', 'DOWNLOAD = "/storage', "the_three_calls"),
    (G, '**({"pageToken": page} if page else {})', "", "test_pages"),
    (G, 'if x.get("md5Hash") else ""', "", "without_an_md5"),
    (G, 'a.get("nextPageToken") or None', "None", "test_pages"),
    (G, 'a.get("items", [])', 'a["items"]', "the_three_calls"),
]

if __name__ == "__main__":
    import mutations
    mutations.BREAKS, mutations.CONTROL = BREAKS, (G, "import", "import", "test_gcs")
    sys.exit(mutations.main())
