"""T0-11W: services/cloud/call.py against a server on this machine, which stands for Google, GitHub and the metadata server. No network.
BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import datetime as dt
import http.client
import http.server
import json
import ssl
import sys
import threading
import time
import traceback
import types
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SOURCE = (ROOT / "services" / "cloud" / "call.py").read_text(encoding="utf-8")


def module(source, name="call_under_test"):
    m = types.ModuleType(name)
    exec(compile(source, f"{name}.py", "exec"), m.__dict__)
    return m


c = module(SOURCE)
TOKEN = "ya29.THE-SECRET"
URL = "https://batch.googleapis.com/v1/projects/strathe-ci/locations/us-central1/jobs"
WHERE = "https://api.github.com/repos/o/r/commits/abc"


class Server:
    """Gives `answer` to every request but the one for the token, which gets `token`. Each is (status, headers, body), raw bytes, or a function
    of the handler. `seen` has what arrived."""

    def __init__(self):
        self.answer: Any = (200, {}, b"{}")
        self.token: Any = (200, {}, json.dumps({"access_token": TOKEN, "expires_in": 3599, "token_type": "Bearer"}).encode())
        self.seen: list = []
        me = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server: http.server.HTTPServer

            def do_GET(self):
                self.close_connection = True
                meta = self.path.startswith("/computeMetadata/")
                me.seen.append((self.command, self.path, dict(self.headers.items()), self.rfile.read(int(self.headers.get("Content-Length", 0))),
                                self.server.server_port))
                give = me.token if meta else me.answer
                if callable(give):
                    return give(self)
                if isinstance(give, bytes):
                    self.wfile.write(give)
                    return None
                status, headers, body = give
                self.send_response_only(status)
                for k, v in {"Content-Length": str(len(body)), **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
            do_POST = do_PUT = do_PATCH = do_DELETE = do_GET

            def log_message(self, *_):
                pass

        class Quiet(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *_):
                pass
        self.http = Quiet(("127.0.0.1", 0), Handler)
        self.hosts: list = []
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()

    def connection(self, host, timeout):
        self.hosts.append(host)
        return http.client.HTTPConnection("127.0.0.1", self.http.server_port, timeout=timeout)

    def close(self):
        self.http.shutdown()
        self.http.server_close()

    @property
    def asked(self):
        return [x for x in self.seen if not x[1].startswith("/computeMetadata/")]


@pytest.fixture
def server():
    s = Server()
    yield s
    s.close()


def asker(server, limit=20.0):
    c.__dict__["_connection"] = server.connection           # of whichever module is under test
    return c.caller(dt.timedelta(seconds=limit))


def outcome(ask, *args, **kw):
    """What it raises, checked to hold nothing that it shouldn't."""
    with pytest.raises(Exception) as caught:
        ask(*args, **kw)
    e = caught.value
    text = "".join(traceback.format_exception(e)) + repr(vars(e)) + repr(e.__context__) + repr(e.__cause__)
    text = "\n".join(x for x in text.splitlines() if x.startswith(("Traceback", type(e).__name__, "services.")) or "Error" in x or ":" in x and "File" not in x)
    for secret in (TOKEN, "strathe-ci", "somebody@example.org", "PRIVATE"):
        assert secret not in str(e) and secret not in repr(vars(e)) and secret not in repr(e.__context__), text
    return type(e).__name__, getattr(e, "status", "none"), getattr(e, "reason", "none")


def test_what_is_sent(server):
    ask = asker(server)
    server.answer = (200, {}, b'{"name": "x"}')
    assert ask("POST", URL, {"jobId": "rsv-1 &?=/\u00e9", "n": 3, "yes": True, "many": ["a", "b"]}, {"a": "\u00e9", "n": 1.5}) == {"name": "x"}
    assert server.hosts == ["metadata.google.internal", "batch.googleapis.com"]
    meta, sent = server.seen
    assert meta[:2] == ("GET", "/computeMetadata/v1/instance/service-accounts/default/token") and meta[2]["Metadata-Flavor"] == "Google"
    assert "Authorization" not in meta[2]
    assert sent[:2] == ("POST", "/v1/projects/strathe-ci/locations/us-central1/jobs?jobId=rsv-1%20%26%3F%3D%2F%C3%A9&n=3&yes=true&many=a&many=b")
    assert json.loads(sent[3]) == {"a": "\u00e9", "n": 1.5}
    assert sent[2]["Authorization"] == f"Bearer {TOKEN}" and sent[2]["Content-Type"] == "application/json" and "Metadata-Flavor" not in sent[2]
    ask("POST", URL + "/x:cancel")
    assert server.asked[1][2]["Content-Length"] == "0" and server.asked[1][1].endswith("/jobs/x:cancel")
    ask("GET", URL)
    assert "Content-Length" not in server.asked[2][2] and "?" not in server.asked[2][1]


def test_github_gets_no_token(server):
    asker(server)("GET", WHERE)
    assert server.hosts == ["api.github.com"]
    (_, _, headers, _, _), = server.seen
    assert "Authorization" not in headers and headers["User-Agent"] and headers["Accept"] == "application/vnd.github+json" and headers["X-GitHub-Api-Version"]


@pytest.mark.parametrize("url", [
    "http://batch.googleapis.com/v1/x", "https://example.org/v1/x", "https://batch.googleapis.com.example.org/x", "https://evilgoogleapis.com/x",
    "https://googleapis.com/x", "https://batch.googleapis.com@example.org/x", "https://batch.googleapis.com:8443/x", "https://batch.googleapis.com",
    "https://batch.googleapis.com/x?a=b", "https://batch.googleapis.com/x#a", "https://batch.googleapis.com/a b", "https://batch.googleapis.com/x\r\nX: y",
    "https://batch.googleapis.com/x\n", "https://batch.googleapis.com/v1/../x", "https://batch.googleapis.com/v1/%2e%2E/x", "https://batch.googleapis.com/\u00e9",
    "https://api.github.com.example.org/x", "https://x.api.github.com/x", "https://github.com/x", "https://metadata.google.internal/x", ""])
def test_nobody_else_is_asked(server, url):
    assert outcome(asker(server), "GET", url) == ("Refused", None, "") and not server.seen


def test_what_cant_be_sent_is_an_error_before_anything_is(server):
    ask = asker(server)
    assert outcome(ask, "TRACE", URL) == ("Refused", None, "")
    query: Any
    for query in ({"a": None}, {"a": 1.5}, {"a": [None]}, {"a": {}}):
        assert outcome(ask, "GET", URL, query)[0] == "TypeError"
    for body in ({"a": float("nan")}, {"a": b"x"}):
        assert outcome(ask, "POST", URL, {}, body)[0] in ("ValueError", "TypeError")
    assert not server.seen
    for limit in (0, -1):
        with pytest.raises(ValueError):
            c.caller(dt.timedelta(seconds=limit))


def error(status, reason="", old=False, stream=False):
    e = {"code": status, "message": "PRIVATE of somebody@example.org", **({"errors": [{"reason": reason}]} if old else {"status": reason})}
    return status, {}, json.dumps([{"error": e}] if stream else {"error": e}).encode()


T, M, X, R = "Transient", "Missing", "Exists", "Refused"
STATUSES = [
    ("GET", 400, "INVALID_ARGUMENT", R), ("GET", 401, "UNAUTHENTICATED", R), ("GET", 403, "PERMISSION_DENIED", R), ("GET", 404, "NOT_FOUND", M), ("DELETE", 404, "notFound", M),
    ("GET", 408, "", T), ("POST", 409, "ALREADY_EXISTS", X), ("POST", 409, "ABORTED", T), ("POST", 412, "conditionNotMet", X), ("GET", 412, "conditionNotMet", R),
    ("DELETE", 412, "x", R), ("GET", 429, "RESOURCE_EXHAUSTED", T), ("GET", 499, "CANCELLED", T), ("GET", 500, "INTERNAL", T), ("POST", 503, "UNAVAILABLE", T),
    ("GET", 504, "DEADLINE_EXCEEDED", T), ("GET", 410, "gone", R), ("GET", 501, "UNIMPLEMENTED", T)]


@pytest.mark.parametrize("method, status, reason, kind", STATUSES)
def test_each_answer_becomes_what_it_means(server, method, status, reason, kind):
    ask = asker(server)
    for form in ({}, {"old": True}, {"stream": True}):
        server.answer = error(status, reason, **form)
        assert outcome(ask, method, URL) == (kind, status, reason)
    assert len(server.asked) == 3                           # each was asked once
    server.answer = (status, {}, json.dumps({"error": {"code": status}}).encode())          # Google's form without a name
    assert outcome(ask, method, URL) == (X if status == 409 else kind, status, "")
    for body in NOT_ITS_OWN:                                # somebody else may have answered: no proof that there is none, or one already
        server.answer = (status, {}, body)
        assert outcome(ask, method, URL) == ({404: R, 409: T, 412: T}.get(status, kind), status, "")


NOT_ITS_OWN = (b"", b"PRIVATE", b"<html>404 NOT_FOUND</html>", b"null", b"[]", b"[1]", b'{"error": "PRIVATE"}', b'{"error": {"status": "NOT_FOUND"}}', b'{"error": {"errors": []}}',
               b'{"message": "PRIVATE", "status": "404"}', b'{"code": 404, "status": "NOT_FOUND"}', b'{"error": {"code": "404", "status": "NOT_FOUND"}}', b'{"error": {"code": 404.0}}',
               b'{"error": {"code": 5, "status": "NOT_FOUND"}}', b'{"errors": [{"code": "NAME_UNKNOWN"}]}', b"[" * 100000)


@pytest.mark.parametrize("status, kind", [(404, M), (409, X), (400, R), (403, R)])
def test_a_reason_is_one_word_or_none(server, status, kind):
    e: Any
    for e in ({"status": "PRIVATE of x"}, {"status": 5}, {"status": "x" * 64}, {"errors": []}, {"errors": [{"reason": "PRIVATE of x"}]}, {"errors": {}}):
        server.answer = (status, {}, json.dumps({"error": {"code": status, **e}}).encode())
        assert outcome(asker(server), "POST", URL) == (kind, status, "")


def test_githubs_own_word(server):
    ask = asker(server)
    for body, own in ((b'{"message": "PRIVATE", "documentation_url": "x", "status": "404"}', True), (b'{"message": "PRIVATE"}', True), (b'{"message": "PRIVATE", "status": "500"}', False),
                      (b'{"message": 5}', False), (b"<html>", False), (b"", False), (b"[]", False), (b'{"error": {"code": 404, "status": "NOT_FOUND"}}', False)):
        server.answer = (404, {}, body)
        assert outcome(ask, "GET", WHERE) == (M if own else R, 404, "")


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308, 304])
def test_no_answer_sends_it_elsewhere(server, status):
    server.answer = (status, {"Location": f"http://127.0.0.1:{server.http.server_port}/elsewhere"}, b"")
    assert outcome(asker(server), "GET", URL) == ("Refused", status, "") and len(server.asked) == 1


def test_githubs_limits_pass(server):
    ask = asker(server)
    for headers, kind in (({}, R), ({"Retry-After": "60"}, T), ({"X-RateLimit-Remaining": "0"}, T), ({"X-RateLimit-Remaining": "10"}, R)):
        server.answer = (403, headers, b'{"message": "PRIVATE"}')
        assert outcome(ask, "GET", WHERE) == (kind, 403, "")
        assert outcome(ask, "GET", URL) == (R, 403, "")     # Google's has another meaning


def chunks(*parts, end=b"0\r\n\r\n"):
    return b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + b"".join(b"%x\r\n%s\r\n" % (len(p), p) for p in parts) + end


UNREADABLE = {
    "nothing": b"", "no HTTP": b"PRIVATE\r\n\r\n", "cut in the headers": b"HTTP/1.1 200 OK\r\nContent-Le", "shorter than it says": b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\n{}",
    "cut between two parts": chunks(b"[{}]", end=b""), "cut in a part": b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n9\r\n{}",
    "cut without a length": b"HTTP/1.1 200 OK\r\n\r\n[{},", "empty": (200, {}, b""), "no JSON": (200, {}, b"<html>PRIVATE"), "a number": (200, {}, b"3"),
    "text": (201, {}, b'"PRIVATE"'), "null": (200, {}, b"null"), "too deep": (200, {}, b"[" * 200000), "not UTF-8": (200, {}, b'{"a": "\xff"}'),
}


@pytest.mark.parametrize("case", UNREADABLE)
def test_a_yes_that_cant_be_read_is_never_a_no(server, case):
    """A create may have been carried out. As Refused, it would be taken for one that wasn't."""
    server.answer = UNREADABLE[case]
    assert outcome(asker(server), "POST", URL, {}, {})[0] == "Transient" and len(server.asked) == 1


def test_an_answer_on_which_json_gives_up(server):
    """How deep json.loads goes before it raises RecursionError depends on the machine's C stack: with an unlimited one, "too deep" above gives a
    ValueError. Here it is certain, on answers that can be read otherwise."""
    deep = b'{"access_token": "ya29.deep"}'

    def loads(text):
        if text == deep:
            raise RecursionError("maximum recursion depth exceeded")
        return json.loads(text)
    ask = asker(server)
    server.answer = (200, {}, deep)
    assert ask("GET", URL) == json.loads(deep)
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(c.__dict__, "json", types.SimpleNamespace(dumps=json.dumps, loads=loads))
        assert outcome(ask, "GET", URL)[0] == "Transient" and len(server.asked) == 2
        server.token = (200, {}, deep)
        assert outcome(ask, "GET", URL)[0] == "Refused" and len(server.asked) == 2


def test_an_answer_that_is_too_long(server):
    ask = asker(server)
    c.__dict__["ANSWER"] = 100
    try:
        for size, good in ((100, True), (101, False)):
            text = b"[" + b" " * (size - 2) + b"]"
            for server.answer in ((200, {}, text), chunks(text[:50], text[50:])):
                if good:
                    assert ask("GET", URL) == []
                else:
                    assert outcome(ask, "GET", URL)[0] == "Transient"
    finally:
        c.__dict__["ANSWER"] = 1 << 26


def test_good_answers(server):
    ask = asker(server)
    for server.answer, want in ((chunks(b'[{"a"', b": 1}, {}]"), [{"a": 1}, {}]), ((204, {}, b""), {}), ((201, {}, b'{"a": 1}'), {"a": 1}), ((200, {}, b"[]"), []),
                                (b'HTTP/1.1 200 OK\r\n\r\n{"a": 2}', {"a": 2})):
        assert ask("GET", URL) == want


def test_an_error_in_the_middle_of_a_stream(server):
    ask = asker(server)
    for e, want in (({"code": 409, "status": "ABORTED"}, (T, 409, "ABORTED")), ({"code": 503, "status": "UNAVAILABLE"}, (T, 503, "UNAVAILABLE")),
                    ({"code": 403, "status": "PERMISSION_DENIED"}, (R, 403, "PERMISSION_DENIED")), ({}, (T, 500, "")), ("PRIVATE", (T, 500, "")), ({"code": 200}, (T, 500, ""))):
        server.answer = (200, {}, json.dumps([{"readTime": "x"}, {"error": e}]).encode())
        assert outcome(ask, "POST", URL) == want


# ---------------------------------------------------------------- the token

@pytest.mark.parametrize("answer, kind", [
    ((429, {}, b""), T), ((503, {}, b""), T), ((500, {}, b""), T), (b"", T), ((404, {}, b"PRIVATE"), R), ((403, {}, b""), R), ((401, {}, b""), R), ((301, {"Location": "/x"}, b""), R),
    ((200, {}, b"PRIVATE"), R), ((200, {}, b"[]"), R), ((200, {}, b"{}"), R), ((200, {}, b'{"access_token": ""}'), R), ((200, {}, b'{"access_token": 5}'), R),
    ((200, {}, b'{"access_token": "ya29.THE-SECRET\\r\\nX: y"}'), R), ((200, {}, '{"access_token": "ya29.THE-SECRET\u00e9"}'.encode()), R)])
def test_without_a_token_nothing_is_sent(server, answer, kind):
    server.token = answer
    assert outcome(asker(server), "POST", URL) == (kind, None, "") and not server.asked and len(server.seen) == 1


def test_the_token_is_asked_for_each_time(server):
    ask = asker(server)
    ask("GET", URL)
    server.token = (200, {}, b'{"access_token": "another"}')
    ask("GET", URL)
    assert [x[2]["Authorization"] for x in server.asked] == [f"Bearer {TOKEN}", "Bearer another"]


# ---------------------------------------------------------------- the time limit

def drip(first, then=b" "):
    def give(h):
        h.wfile.write(first)
        for _ in range(100):
            time.sleep(0.05)
            h.wfile.write(then)
            h.wfile.flush()
    return give


SLOW = {
    "no answer": lambda h: time.sleep(3), "slow headers": drip(b"HTTP/1.1 200 OK\r\n", b"X: y\r\n"), "a slow body": drip(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n"),
    "a slow body in parts": drip(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n", b"1\r\n \r\n"), "a slow error": drip(b"HTTP/1.1 404 No\r\nContent-Length: 1000\r\n\r\n"),
}


@pytest.mark.parametrize("which", ["answer", "token"])
@pytest.mark.parametrize("case", SLOW)
def test_the_limit_ends_all_of_it(server, case, which):
    ask = asker(server, 0.4)
    setattr(server, which, SLOW[case])
    start = time.monotonic()
    assert outcome(ask, "POST", URL) == ("Transient", None, "")
    assert 0.3 < time.monotonic() - start < 1.5
    assert len(server.asked) == (which == "answer")


def test_the_token_and_the_request_share_one_limit(server):
    def late(answer, wait):
        def give(h):
            time.sleep(wait)
            h.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(answer), answer))
        return give
    server.token, server.answer = late(b'{"access_token": "a"}', 0.6), late(b"{}", 0.6)
    start = time.monotonic()
    assert outcome(asker(server, 0.9), "GET", URL)[0] == "Transient"
    assert time.monotonic() - start < 1.15
    assert asker(server, 8)("GET", URL) == {}


@pytest.mark.parametrize("step", ["connection", "connect"])
def test_nothing_is_sent_after_the_limit(server, step):
    """The name's lookup, which has no limit of its own, or the connection takes longer than the caller waits."""
    ask, real = asker(server, 0.3), server.connection
    done = threading.Event()

    def slow(host, timeout):
        if step == "connection":
            time.sleep(0.6)
        k = real(host, timeout)
        connect, close = k.connect, k.close

        def connecting():
            time.sleep(0.6 if step == "connect" else 0)
            return connect()

        def closing():
            close()
            done.set()
        k.connect, k.close = connecting, closing
        return k
    c.__dict__["_connection"] = slow
    start = time.monotonic()
    assert outcome(ask, "POST", WHERE.replace("commits", "x")) == ("Transient", None, "")
    assert time.monotonic() - start < 0.55
    assert done.wait(5)
    time.sleep(0.1)
    assert not server.seen


def test_a_request_that_is_still_being_sent_ends_with_the_limit(server):
    """The server takes nothing more, so the rest of a long body waits."""
    lines: list = []
    ask, real = asker(server, 0.4), server.connection

    def keep(host, timeout):
        lines.append(real(host, timeout))
        return lines[-1]
    c.__dict__["_connection"] = keep
    server.http.RequestHandlerClass.do_POST = lambda h: time.sleep(3)
    before = threading.active_count()
    assert outcome(ask, "POST", WHERE, {}, {"a": "x" * 30_000_000})[0] == "Transient"
    time.sleep(0.3)
    assert lines[0].sock is None and threading.active_count() <= before + 1      # the sender is gone; the server's thread sleeps


def test_nobody_goes_on_reading_after_the_limit(server):
    """Each byte of a slow answer comes in time, so the socket's own limit never ends it."""
    lines: list = []
    ask, real = asker(server, 0.4), server.connection

    def keep(host, timeout):
        lines.append(real(host, timeout))
        return lines[-1]
    c.__dict__["_connection"] = keep
    server.answer = SLOW["a slow body"]
    assert outcome(ask, "POST", WHERE)[0] == "Transient"
    time.sleep(0.3)
    assert lines[0].sock is None


# ---------------------------------------------------------------- fetch

IMAGE = "https://us-central1-docker.pkg.dev/v2/p/r/task/manifests/sha256:ab"
FILE = "https://storage.googleapis.com/storage/v1/b/b/o/a%2Fb"
OTHER = "https://Artifacts.example.org/a/b%2Fc?X-Signature=a%2Bb+c&y={z}|"


def fetcher(server, limit=20.0):
    c.__dict__["_connection"] = server.connection
    return c.fetcher(dt.timedelta(seconds=limit))


def test_fetch_sends_and_gives_back_bytes_as_they_are(server):
    fetch = fetcher(server)
    server.answer = (200, {"Content-Encoding": "gzip", "X-Goog-Hash": "a"}, b"\x1f\x8b\xff")
    status, headers, body = fetch("GET", FILE, {"alt": "media", "generation": 5}, {"accept-encoding": "gzip"})
    assert (status, body, headers.get("x-goog-hash")) == (200, b"\x1f\x8b\xff", "a")
    fetch("POST", FILE, {"ifGenerationMatch": 0}, {"Content-Type": "multipart/related; boundary=x"}, b"\x00\xff")
    fetch("GET", IMAGE, headers={"Accept": "a, b"})
    got, sent, image = server.asked
    assert got[1] == "/storage/v1/b/b/o/a%2Fb?alt=media&generation=5" and got[2]["Accept-Encoding"] == "gzip" and "Content-Length" not in got[2]
    assert sent[1].endswith("?ifGenerationMatch=0") and sent[3] == b"\x00\xff" and sent[2]["Content-Type"] == "multipart/related; boundary=x"
    assert image[2]["Accept"] == "a, b" and image[2]["Accept-Encoding"] == "identity" and all(x[2]["Authorization"] == f"Bearer {TOKEN}" for x in server.asked)
    assert [h for h in server.hosts if "metadata" not in h] == ["storage.googleapis.com"] * 2 + ["us-central1-docker.pkg.dev"]


def test_only_one_header_says_which_encoding(server):
    """Python adds "identity" by itself; with both, Cloud Storage may unpack a file, and its MD5 is wrong."""
    raw: list = []

    def answer(h):
        raw.append(h.headers.get_all("Accept-Encoding"))
        h.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")
    server.answer = answer
    fetcher(server)("GET", FILE, headers={"Accept-Encoding": "gzip"})
    asker(server)("GET", URL)
    assert raw == [["gzip"], ["identity"]]


@pytest.mark.parametrize("status", [301, 302, 303, 304, 307, 308])
def test_the_token_never_reaches_the_second_address(server, status):
    fetch = fetcher(server)
    server.answer = (status, {"Location": OTHER}, b"moved")
    got = fetch("GET", IMAGE)
    assert got[0] == status and got[1].get("LOCATION") == OTHER and len(server.asked) == 1                 # it isn't followed
    server.answer = (200, {}, b"x")
    assert fetch("GET", got[1].get("Location"), token=False)[2] == b"x"
    assert server.hosts == ["metadata.google.internal", "us-central1-docker.pkg.dev", "artifacts.example.org"]                # nor asked for again
    last = server.seen[-1]
    assert last[1] == "/a/b%2Fc?X-Signature=a%2Bb+c&y={z}|" and TOKEN not in repr(last) and "Authorization" not in last[2]


@pytest.mark.parametrize("name", ["Authorization", "authorization", "AUTHORIZATION", "Proxy-Authorization", "Host", "Metadata-Flavor", "Content-Length", "Transfer-Encoding", "Cookie",
                                  "X\r\nAuthorization", "Authorization ", ""])
@pytest.mark.parametrize("where", [IMAGE, OTHER])
def test_no_other_header_comes_in(server, name, where):
    assert outcome(fetcher(server), "GET", where, headers={name: TOKEN}, token=where == IMAGE) == (R, None, "") and not server.seen


def test_nor_a_second_line_or_the_same_twice(server):
    fetch = fetcher(server)
    for headers in ({"Accept": "a\r\nAuthorization: x"}, {"Accept": "a\n"}, {"Accept": "\u00e9"}, {"Accept": "a", "accept": "b"}):
        assert outcome(fetch, "GET", IMAGE, headers=headers) == (R, None, "")
    assert not server.seen


@pytest.mark.parametrize("url", [
    OTHER, WHERE, "https://pkg.dev/x", "https://europe-docker.pkg.dev/x", "https://x.us-central1-docker.pkg.dev/x", "https://us-central1-docker.pkg.dev.example.org/x",
    "http://us-central1-docker.pkg.dev/x", "https://us-central1-docker.pkg.dev:443/x", "https://a@us-central1-docker.pkg.dev/x", IMAGE + "?a=b", IMAGE + "/../x", "https://evilgoogleapis.com/x"])
def test_with_the_token_fetch_asks_nobody_else(server, url):
    assert outcome(fetcher(server), "GET", url) == (R, None, "") and not server.seen


def test_ask_doesnt_know_the_registry(server):
    assert outcome(asker(server), "GET", IMAGE) == (R, None, "") and not server.seen


@pytest.mark.parametrize("url", [
    "http://example.org/x", "https://a@example.org/x", "https://a:b@example.org/x", "https://example.org:8443/x", "https://example.org", "https://example.org/x#a", "https://example.org/a b",
    "https://example.org/x\r\nAuthorization: y", "https://example.org/x\n", "https://example.org/\u00e9", "https://metadata.google.internal/computeMetadata/v1/x",
    "https://METADATA.google.internal/x", "https://metadata.google.internal./x", "https://169.254.169.254/x", "https://[::1]/x", "https://localhost/x", "//example.org/x", "/x", ""])
def test_which_addresses_are_asked_without_the_token(server, url):
    assert outcome(fetcher(server), "GET", url, token=False) == (R, None, "") and not server.seen


def test_without_the_token_it_only_reads(server):
    fetch = fetcher(server)
    for method, more in (("POST", {}), ("DELETE", {}), ("PUT", {"data": b""}), ("GET", {"data": b""}), ("GET", {"query": {"a": "b"}})):
        assert outcome(fetch, method, OTHER, token=False, **more) == (R, None, "")
    assert outcome(fetch, "TRACE", IMAGE) == (R, None, "")
    assert outcome(fetch, "POST", FILE, data="text")[0] == "TypeError" and not server.seen
    with pytest.raises(ValueError):
        c.fetcher(dt.timedelta(0))


def test_fetchs_errors_are_those_of_ask(server):
    fetch = fetcher(server)
    own = {FILE: b'{"error": {"code": %d, "status": "A_B"}}', IMAGE: b'{"errors": [{"code": "A_B", "message": "PRIVATE"}]}'}
    for where, form in own.items():
        for status, kind, other in ((400, R, R), (401, R, R), (403, R, R), (404, M, R), (409, X, T), (412, X, T), (429, T, T), (500, T, T), (503, T, T)):
            server.answer = (status, {}, form % status if b"%d" in form else form)
            assert outcome(fetch, "POST", where) == (kind, status, "A_B")
            for body in (b"No such object: PRIVATE", b"", b"{}", b'{"errors": []}', b'{"errors": [{"code": 5}]}', b'{"errors": [{"code": "PRIVATE of x"}]}', own[IMAGE if where == FILE else FILE].replace(b"%d", b"%d" % status)):
                server.answer = (status, {}, body)
                assert outcome(fetch, "POST", where) == (other, status, "")
    for body in (b"", own[IMAGE], own[FILE] % 404, b'{"message": "Not Found"}'):                # nobody knows the form of another address
        server.answer = (404, {}, body)
        assert outcome(fetch, "GET", OTHER, token=False) == (R, 404, "")
    for case in ("nothing", "shorter than it says", "cut between two parts"):
        server.answer = UNREADABLE[case]
        for args in ((IMAGE, True), (OTHER, False)):
            assert outcome(fetch, "GET", args[0], token=args[1]) == (T, None, "")
    server.token = (503, {}, b"")
    before = len(server.asked)
    assert outcome(fetch, "GET", IMAGE) == (T, None, "") and len(server.asked) == before


@pytest.mark.parametrize("token", [True, False])
@pytest.mark.parametrize("case", SLOW)
def test_the_limit_ends_all_of_fetch(server, case, token):
    server.answer = SLOW[case]
    start = time.monotonic()
    assert outcome(fetcher(server, 0.4), "GET", IMAGE if token else OTHER, token=token) == (T, None, "")
    assert 0.3 < time.monotonic() - start < 1.5 and len(server.asked) == 1


def test_twenty_at_once_dont_mix(server):
    ask, out = asker(server), {}
    server.answer = lambda h: h.wfile.write(b'HTTP/1.1 200 OK\r\n\r\n{"at": "%s"}' % h.path.encode())

    def one(i):
        out[i] = ask("GET", f"{URL}/{i}")["at"]
    threads = [threading.Thread(target=one, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert {i: x.rsplit("/", 1)[1] for i, x in out.items()} == {i: str(i) for i in range(20)}


def test_the_connection_checks_who_answers(monkeypatch):
    m = module(SOURCE)
    k: Any = m._connection("batch.googleapis.com", 7)
    tls = k._context
    assert type(k) is http.client.HTTPSConnection and (k.host, k.port, k.timeout) == ("batch.googleapis.com", 443, 7)
    assert tls.check_hostname and tls.verify_mode == ssl.CERT_REQUIRED
    k = m._connection("metadata.google.internal", 7)
    assert type(k) is http.client.HTTPConnection and (k.host, k.port, k.timeout) == ("metadata.google.internal", 80, 7)


def test_only_pythons_own_library_and_ours():
    import ast
    names = {str(n.module).split(".")[0] if isinstance(n, ast.ImportFrom) else a.name.split(".")[0] for f in ("call", "firestore")
             for n in ast.walk(ast.parse((ROOT / f"services/cloud/{f}.py").read_text(encoding="utf-8"))) if isinstance(n, (ast.Import, ast.ImportFrom))
             for a in n.names}
    assert names <= sys.stdlib_module_names | {"services"}


# ---------------------------------------------------------------- each rule is needed

def status(*case):
    return lambda s: test_each_answer_becomes_what_it_means(s, *next(x for x in STATUSES if x[:3] == case))


def unreadable(case):
    return lambda s: test_a_yes_that_cant_be_read_is_never_a_no(s, case)


def without(u):
    return lambda s: test_which_addresses_are_asked_without_the_token(s, u)


def slow(case, which="answer"):
    return lambda s: test_the_limit_ends_all_of_it(s, case, which)


def url(u):
    return lambda s: test_nobody_else_is_asked(s, u)


def token(n):
    cases = [m for m in test_without_a_token_nothing_is_sent.pytestmark if m.name == "parametrize"][0].args[1]
    return lambda s: test_without_a_token_nothing_is_sent(s, *cases[n])


LEFT = SOURCE[SOURCE.index("        left = end - time.monotonic()\n"):SOURCE.index("        c.putrequest(")]
BREAKS = [
    ("if status in (408, 429, 499)", "if status in (429, 499)", status("GET", 408, "")), ("if status in (408, 429, 499)", "if status in (408, 499)", status("GET", 429, "RESOURCE_EXHAUSTED")),
    ("if status in (408, 429, 499)", "if status in (408, 429)", status("GET", 499, "CANCELLED")), ("not 200 <= status < 500", "False", status("GET", 500, "INTERNAL")),
    (' or word == "ABORTED"', "", status("POST", 409, "ABORTED")), ("    elif status == 404 and word is not None:", "    elif False:", status("GET", 404, "NOT_FOUND")),
    ('elif status == 409 or (method, status) == ("POST", 412)', "elif status == 409", status("POST", 412, "conditionNotMet")),
    ('elif status == 409 or (method, status) == ("POST", 412)', 'elif status in (409, 412)', status("GET", 412, "conditionNotMet")),
    ('elif status == 409 or (method, status) == ("POST", 412)', 'elif status == 412', status("POST", 409, "ALREADY_EXISTS")),
    (" or limited or word is None", " or word is None", test_githubs_limits_pass), ("host == GITHUB and status == 403 and", "status == 403 and", test_githubs_limits_pass),
    ("limited = host == GITHUB and status == 403 and (headers.get(\"Retry-After\") or", "limited = host == GITHUB and status == 403 and (", test_githubs_limits_pass),
    ("answer[0] if isinstance(answer, list) else answer", "answer", status("GET", 403, "PERMISSION_DENIED")), ('e.get("status") or e["errors"][0]["reason"]', 'e["status"]', status("GET", 403, "PERMISSION_DENIED")),
    ('return reason if re.fullmatch(r"[A-Za-z0-9_]{1,63}", reason) else ""', "return reason", lambda s: test_a_reason_is_one_word_or_none(s, 403, R)),
    ("if r.length or len(body) > ANSWER:", "if len(body) > ANSWER:", unreadable("shorter than it says")), ("if r.length or len(body) > ANSWER:", "if r.length:", test_an_answer_that_is_too_long),
    ("raise failure(Transient, f\"{_service(host)}: {status}, but", "raise failure(Refused, f\"{_service(host)}: {status}, but", unreadable("no JSON")),
    ("if not isinstance(answer, (dict, list)):", "if answer is None:", unreadable("a number")), ("if text or status != 204 else {}", "", test_good_answers),
    ("if text or status != 204 else {}", "if text else {}", unreadable("empty")), ("except (ValueError, RecursionError):\n        return None", "except ValueError:\n        return None", test_an_answer_on_which_json_gives_up),
    ("(ValueError, KeyError, TypeError, RecursionError)", "(ValueError, KeyError, TypeError)", test_an_answer_on_which_json_gives_up),
    ("if isinstance(part, dict) and \"error\" in part:", "if False:", test_an_error_in_the_middle_of_a_stream), ("if type(code) is int and code >= 400 else 500", "if type(code) is int else 500", test_an_error_in_the_middle_of_a_stream),
    ("    t.join(max(end - time.monotonic(), 0))", "    t.join()", slow("a slow body")), ("    t.join(max(end - time.monotonic(), 0))", "    t.join()", slow("slow headers", "token")),
    (LEFT, "        c.sock.settimeout(5)\n", lambda s: test_nothing_is_sent_after_the_limit(s, "connect")), (LEFT, "        c.sock.settimeout(5)\n", lambda s: test_nothing_is_sent_after_the_limit(s, "connection")),
    ("got = _within(end, host,", "got = _within(time.monotonic() + 0.9, host,", test_the_token_and_the_request_share_one_limit),
    ("            socket.socket.shutdown(c.sock, socket.SHUT_RDWR)", "            pass", test_nobody_goes_on_reading_after_the_limit),
    ('m[1].endswith(".googleapis.com")', 'm[1].endswith("googleapis.com")', url("https://evilgoogleapis.com/x")), ('m[1].endswith(".googleapis.com")', '".googleapis.com" in m[1]', url("https://batch.googleapis.com.example.org/x")),
    ('or m[1] == also)', 'or m[1].endswith(also))', url("https://x.api.github.com/x")), ('(m[1].endswith(".googleapis.com") or m[1] == also)', "True", url("https://example.org/v1/x")),
    (' or {".", ".."} & {unquote(x) for x in m[2].split("/")}', "", url("https://batch.googleapis.com/v1/../x")), ("{unquote(x) for x in", "{x for x in", url("https://batch.googleapis.com/v1/%2e%2E/x")),
    ('\nURL = re.compile(r"https://', '\nURL = re.compile(r"https?://', url("http://batch.googleapis.com/v1/x")), ("URL.fullmatch(url)", "URL.match(url)", url("https://batch.googleapis.com/x\r\nX: y")),
    ('if method not in ("GET"', 'if False and method not in ("GET"', test_what_cant_be_sent_is_an_error_before_anything_is), ("if type(value) not in (str, int):", "if False:", test_what_cant_be_sent_is_an_error_before_anything_is),
    ("allow_nan=False", "allow_nan=True", test_what_cant_be_sent_is_an_error_before_anything_is), ("    if limit.total_seconds() <= 0:", "    if limit.total_seconds() < 0:", test_what_cant_be_sent_is_an_error_before_anything_is),
    ("    if type(value) is bool:", "    if False:", test_what_is_sent), ('quote_via=quote, safe=""', 'safe=""', test_what_is_sent), ('or method not in ("GET", "DELETE")', "", test_what_is_sent),
    ("            headers |= {", "            _ = {", test_github_gets_no_token), ("headers, data, host != GITHUB)", "headers, data, True)", test_github_gets_no_token), ('"User-Agent": "python-http.client", ', "", test_github_gets_no_token),
    ("answer is None or answer[0] == 429 or", "answer is None or", token(0)), (" or answer[0] >= 500:", ":", token(1)), ("if answer is None or", "if answer and", token(3)),
    ('["access_token"] if answer[0] == 200 else ""', '["access_token"]', None), (r'[\x21-\x7e]+", token', r'(?s).+", token', token(13)), (r'[\x21-\x7e]+", token', r'.*", token', token(11)),
    ("context=ssl.create_default_context()", "context=ssl._create_unverified_context()", lambda s: test_the_connection_checks_who_answers(None)),
    (" and word is not None:", ":", status("GET", 404, "NOT_FOUND")), (" or word is None and status in (409, 412):", ":", status("POST", 409, "ALREADY_EXISTS")),
    ("word is None and status in (409, 412)", "word is None and status == 409", status("POST", 412, "conditionNotMet")), (' and e["code"] == status', "", status("GET", 404, "NOT_FOUND")),
    ('type(e["code"]) is int and ', "", status("GET", 404, "NOT_FOUND")), (' and str(answer.get("status", status)) == str(status)', "", test_githubs_own_word), ('isinstance(answer["message"], str)', '"message" in answer', test_githubs_own_word),
    ("        if host == GITHUB:\n            return", "        if False:\n            return", test_githubs_own_word), ("        if host == REGISTRY:", "        if False:", test_fetchs_errors_are_those_of_ask),
    ('            return code if re.fullmatch(r"[A-Za-z0-9_]{1,63}", code) else None', "            return code", test_fetchs_errors_are_those_of_ask),
    ('if host.endswith(".googleapis.com") and type', "if type", test_fetchs_errors_are_those_of_ask), (", skip_accept_encoding=True", "", test_only_one_header_says_which_encoding),
    ('"Accept-Encoding": "identity", ', "", test_only_one_header_says_which_encoding), ("not set(given) <= set(HEADERS)", "False", lambda s: test_no_other_header_comes_in(s, "authorization", OTHER)),
    ("not set(given) <= set(HEADERS)", "'Authorization' in headers", lambda s: test_no_other_header_comes_in(s, "authorization", OTHER)), ("len(given) != len(headers) or ", "", test_nor_a_second_line_or_the_same_twice),
    ('not all(re.fullmatch(r"[ -~]*", v) for v in given.values())', "False", test_nor_a_second_line_or_the_same_twice), ("not isinstance(data, bytes)", "False", test_without_the_token_it_only_reads),
    ("_ours(url, REGISTRY)", "ANYWHERE.fullmatch(url).groups()", lambda s: test_with_the_token_fetch_asks_nobody_else(s, OTHER)), ("m[1].lower() == METADATA or ", "", without("https://METADATA.google.internal/x")),
    ("m[1].lower() == METADATA", "m[1] == METADATA", without("https://METADATA.google.internal/x")), ('method != "GET" or query', "query", test_without_the_token_it_only_reads), (" or query or data", " or data", test_without_the_token_it_only_reads),
    (" or data is not None:", ":", test_without_the_token_it_only_reads), ("query, given, data, token)", "query, given, data, True)", lambda s: test_the_token_never_reaches_the_second_address(s, 307)),
    ("    if token:\n        headers[", "    if True:\n        headers[", lambda s: test_the_token_never_reaches_the_second_address(s, 307)), ("not 200 <= status < 400", "not 200 <= status < 300", lambda s: test_the_token_never_reaches_the_second_address(s, 307)),
    ("not 200 <= status < 400", "False", test_fetchs_errors_are_those_of_ask), ('\nANYWHERE = re.compile(r"https://', '\nANYWHERE = re.compile(r"https?://', without("http://example.org/x")),
    ("ANYWHERE.fullmatch(url)", "ANYWHERE.match(url)", without("https://example.org/x#a")), (r"*\.[A-Za-z][A-Za-z0-9-]*)(", r"*\.[A-Za-z0-9-]+)(", without("https://169.254.169.254/x")),
    ('else "another address"', "else host", None),
    ("    if host == METADATA: ", "    if False: ", lambda s: test_the_connection_checks_who_answers(None)),
]


def test_a_token_comes_only_with_200(server):
    server.token = (403, {}, b'{"access_token": "ya29.THE-SECRET"}')
    assert outcome(asker(server), "GET", URL) == ("Refused", None, "") and not server.asked


def test_another_address_isnt_named(server):
    server.answer = (403, {}, b"")
    with pytest.raises(c.Refused) as e:
        fetcher(server)("GET", "https://a-bucket.example.org/x", token=False)
    assert "bucket" not in str(e.value) and "another address" in str(e.value)


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, server, monkeypatch):
    old, new, test = BREAKS[n]
    test = test or (test_another_address_isnt_named if "another" in old else test_a_token_comes_only_with_200)
    assert SOURCE.count(old) == 1, f"{old!r} is in call.py {SOURCE.count(old)} times"
    test(server)                                            # passes on the real code
    server.seen.clear()
    server.hosts.clear()
    fresh = Server()
    monkeypatch.setitem(globals(), "c", module(SOURCE.replace(old, new)))
    monkeypatch.setitem(globals(), "SOURCE", SOURCE.replace(old, new))
    try:
        test(fresh)
    except NameError:                                       # the break itself is wrong, so it shows nothing
        raise
    except (Exception, pytest.fail.Exception):
        return
    finally:
        fresh.close()
    pytest.fail(f"nobody notices {new!r}")
