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
        self.answer, self.token = (200, {}, b"{}"), (200, {}, json.dumps({"access_token": TOKEN, "expires_in": 3599, "token_type": "Bearer"}).encode())
        self.seen: list = []
        me = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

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
    for body in (b"", b"PRIVATE", b"[]", b"[1]", b'{"error": "PRIVATE"}', b'{"error": {"status": "PRIVATE of x"}}', b'{"error": {"errors": []}}', b'{"message": "PRIVATE"}'):
        server.answer = (status, {}, body)
        assert outcome(ask, method, URL) == (X if status == 409 else kind, status, "")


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
        k.connect = lambda: (time.sleep(0.6 if step == "connect" else 0), connect())[1]
        k.close = lambda: (close(), done.set())[0]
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


def test_twenty_at_once_dont_mix(server):
    ask, out = asker(server), {}
    server.answer = lambda h: h.wfile.write(b'HTTP/1.1 200 OK\r\n\r\n{"at": "%s"}' % h.path.encode())

    def one(i):
        out[i] = ask("GET", f"{URL}/{i}")["at"]
    threads = [threading.Thread(target=one, args=(i,)) for i in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert {i: x.rsplit("/", 1)[1] for i, x in out.items()} == {i: str(i) for i in range(20)}


def test_the_connection_checks_who_answers(monkeypatch):
    m = module(SOURCE)
    k = m._connection("batch.googleapis.com", 7)
    assert type(k) is http.client.HTTPSConnection and (k.host, k.port, k.timeout) == ("batch.googleapis.com", 443, 7)
    assert k._context.check_hostname and k._context.verify_mode == ssl.CERT_REQUIRED
    k = m._connection("metadata.google.internal", 7)
    assert type(k) is http.client.HTTPConnection and (k.host, k.port, k.timeout) == ("metadata.google.internal", 80, 7)


def test_only_pythons_own_library_and_ours():
    import ast
    names = {n.module.split(".")[0] if isinstance(n, ast.ImportFrom) else a.name.split(".")[0] for f in ("call", "firestore")
             for n in ast.walk(ast.parse((ROOT / f"services/cloud/{f}.py").read_text(encoding="utf-8"))) if isinstance(n, (ast.Import, ast.ImportFrom))
             for a in n.names}
    assert names <= sys.stdlib_module_names | {"services"}


# ---------------------------------------------------------------- each rule is needed

def status(*case):
    return lambda s: test_each_answer_becomes_what_it_means(s, *next(x for x in STATUSES if x[:3] == case))


def unreadable(case):
    return lambda s: test_a_yes_that_cant_be_read_is_never_a_no(s, case)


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
    (' or reason == "ABORTED"', "", status("POST", 409, "ABORTED")), ("    elif status == 404:", "    elif False:", status("GET", 404, "NOT_FOUND")),
    ('elif status == 409 or (method, status) == ("POST", 412)', "elif status == 409", status("POST", 412, "conditionNotMet")),
    ('elif status == 409 or (method, status) == ("POST", 412)', 'elif status in (409, 412)', status("GET", 412, "conditionNotMet")),
    ('elif status == 409 or (method, status) == ("POST", 412)', 'elif status == 412', status("POST", 409, "ALREADY_EXISTS")),
    (" or limited:", ":", test_githubs_limits_pass), ("host == GITHUB and status == 403 and", "status == 403 and", test_githubs_limits_pass),
    ("limited = host == GITHUB and status == 403 and (headers.get(\"Retry-After\") or", "limited = host == GITHUB and status == 403 and (", test_githubs_limits_pass),
    ("answer[0] if isinstance(answer, list) else answer", "answer", status("GET", 403, "PERMISSION_DENIED")), ('e.get("status") or e["errors"][0]["reason"]', 'e["status"]', status("GET", 403, "PERMISSION_DENIED")),
    ('return reason if re.fullmatch(r"[A-Za-z0-9_]{1,63}", reason) else ""', "return reason", status("GET", 403, "PERMISSION_DENIED")),
    ("if r.length or len(body) > ANSWER:", "if len(body) > ANSWER:", unreadable("shorter than it says")), ("if r.length or len(body) > ANSWER:", "if r.length:", test_an_answer_that_is_too_long),
    ("raise failure(Transient, f\"{'.'.join(host.split('.')[-3:])}: {status}, but", "raise failure(Refused, f\"{'.'.join(host.split('.')[-3:])}: {status}, but", unreadable("no JSON")),
    ("if not isinstance(answer, (dict, list)):", "if answer is None:", unreadable("a number")), ("if text or status != 204 else {}", "", test_good_answers),
    ("if text or status != 204 else {}", "if text else {}", unreadable("empty")), ("except (ValueError, RecursionError):\n            answer", "except ValueError:\n            answer", unreadable("too deep")),
    ("if isinstance(part, dict) and \"error\" in part:", "if False:", test_an_error_in_the_middle_of_a_stream), ("if type(code) is int and code >= 400 else 500", "if type(code) is int else 500", test_an_error_in_the_middle_of_a_stream),
    ("    t.join(max(end - time.monotonic(), 0))", "    t.join()", slow("a slow body")), ("    t.join(max(end - time.monotonic(), 0))", "    t.join()", slow("slow headers", "token")),
    (LEFT, "        c.sock.settimeout(5)\n", lambda s: test_nothing_is_sent_after_the_limit(s, "connect")), (LEFT, "        c.sock.settimeout(5)\n", lambda s: test_nothing_is_sent_after_the_limit(s, "connection")),
    ("got = _within(end, host,", "got = _within(time.monotonic() + seconds, host,", test_the_token_and_the_request_share_one_limit),
    ("            socket.socket.shutdown(c.sock, socket.SHUT_RDWR)", "            pass", test_nobody_goes_on_reading_after_the_limit),
    ('m[1].endswith(".googleapis.com")', 'm[1].endswith("googleapis.com")', url("https://evilgoogleapis.com/x")), ('m[1].endswith(".googleapis.com")', '".googleapis.com" in m[1]', url("https://batch.googleapis.com.example.org/x")),
    ('or m[1] == GITHUB)', 'or m[1].endswith(GITHUB))', url("https://x.api.github.com/x")), ('(m[1].endswith(".googleapis.com") or m[1] == GITHUB)', "True", url("https://example.org/v1/x")),
    (' or {".", ".."} & {unquote(x) for x in m[2].split("/")}', "", url("https://batch.googleapis.com/v1/../x")), ("{unquote(x) for x in", "{x for x in", url("https://batch.googleapis.com/v1/%2e%2E/x")),
    ('re.compile(r"https://', 're.compile(r"https?://', url("http://batch.googleapis.com/v1/x")), ("URL.fullmatch(url)", "URL.match(url)", url("https://batch.googleapis.com/x\r\nX: y")),
    ('if method not in ("GET"', 'if False and method not in ("GET"', test_what_cant_be_sent_is_an_error_before_anything_is), ("if type(value) not in (str, int):", "if False:", test_what_cant_be_sent_is_an_error_before_anything_is),
    ("allow_nan=False", "allow_nan=True", test_what_cant_be_sent_is_an_error_before_anything_is), ("    if seconds <= 0:", "    if seconds < 0:", test_what_cant_be_sent_is_an_error_before_anything_is),
    ("    if type(value) is bool:", "    if False:", test_what_is_sent), ('quote_via=quote, safe=""', 'safe=""', test_what_is_sent), ('or method not in ("GET", "DELETE")', "", test_what_is_sent),
    ("        if host == GITHUB:\n", "        if False:\n", test_github_gets_no_token), ('"User-Agent": "python-http.client", ', "", test_github_gets_no_token),
    ("answer is None or answer[0] == 429 or", "answer is None or", token(0)), (" or answer[0] >= 500:", ":", token(1)), ("if answer is None or", "if answer and", token(3)),
    ('["access_token"] if answer[0] == 200 else ""', '["access_token"]', None), (r'[\x21-\x7e]+", token', r'(?s).+", token', token(13)), (r'[\x21-\x7e]+", token', r'.*", token', token(11)),
    ("context=ssl.create_default_context()", "context=ssl._create_unverified_context()", lambda s: test_the_connection_checks_who_answers(None)),
    ("    if host == METADATA: ", "    if False: ", lambda s: test_the_connection_checks_who_answers(None)),
]


def test_a_token_comes_only_with_200(server):
    server.token = (403, {}, b'{"access_token": "ya29.THE-SECRET"}')
    assert outcome(asker(server), "GET", URL) == ("Refused", None, "") and not server.asked


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, server, monkeypatch):
    old, new, test = BREAKS[n]
    test = test or test_a_token_comes_only_with_200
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
