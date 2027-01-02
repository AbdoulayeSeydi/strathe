"""T0-11V: the two calls that make a job's storage token (A-105). Google is a stand-in: `ask` for the first call, a server of this machine for the
second. So this shows what we send and what we take, not that Google accepts it: no P-check is claimed. BREAKS, at the end, breaks each rule."""
import contextlib
import datetime as dt
import json
import sys
import threading
import time
import traceback
import types
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]
from services.coordinator import tokens  # noqa: E402
from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Transient  # noqa: E402

SOURCE = (ROOT / "services" / "cloud" / "sts.py").read_text(encoding="utf-8")
START = dt.datetime(2027, 1, 10, 12, tzinfo=dt.timezone.utc)
ACCOUNT, FIRST, SECOND = "sa-job-storage-ci@strathe-ci.iam.gserviceaccount.com", "ya29.the-first+/=%&", "ya29.dr.the-second"
BOUNDARY = {"accessBoundary": {"accessBoundaryRules": [{"availableResource": "//storage.googleapis.com/projects/_/buckets/b", "availablePermissions": ["inRole:roles/storage.objectViewer"],
                                                        "availabilityCondition": {"expression": "resource.name == 'projects/_/buckets/b/objects/a&b=c+d %41 \u00e9'"}}]}}
KIND = "urn:ietf:params:oauth:token-type:access_token"
GOOD = {"access_token": SECOND, "issued_token_type": KIND, "token_type": "Bearer", "expires_in": 830}


def module(source):
    m: Any = types.ModuleType("sts_under_test")
    exec(compile(source, "sts.py", "exec"), m.__dict__)
    return m


m = module(SOURCE)


class Quiet(ThreadingHTTPServer):
    def handle_error(self, *_): pass                # a caller that has gone


class World:
    """`second`: a status and a body, or a function that writes to the socket itself."""
    def __init__(self, second=(200, GOOD), first=None, limit=5.0):
        self.first = {"accessToken": FIRST, "expireTime": "2027-01-10T12:14:00Z"} if first is None else first
        self.second, self.limit, self.asked, self.seen, self.now = second, dt.timedelta(seconds=limit), [], [], START

    def ask(self, *request):
        self.asked.append(request)
        self.now += dt.timedelta(seconds=2)
        if isinstance(self.first, Exception):
            raise self.first
        return self.first

    def token(self, boundary=BOUNDARY, seconds=840):
        w = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                w.seen.append((self.path, {k.lower(): x for k, x in self.headers.items()}, body))
                w.now += dt.timedelta(seconds=3)
                if callable(w.second):
                    return w.second(self)
                status, answer = w.second
                data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Location", "/v1/token")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_): pass
        server = Quiet(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, args=(0.005,), daemon=True).start()
        kept, m._connection = m._connection, lambda seconds: HTTPConnection("127.0.0.1", server.server_address[1], timeout=seconds)
        try:
            return m.Google(self.ask, ACCOUNT, self.limit, lambda: self.now).token(boundary, seconds)
        finally:
            m._connection = kept
            server.shutdown()
            server.server_close()


@contextlib.contextmanager
def raises(kind):
    """And neither the error nor its traceback has a token or a boundary in it."""
    with pytest.raises(kind) as e:
        yield
    text = "".join(traceback.format_exception(e.value))
    assert type(e.value) is kind and not any(x in text for x in (FIRST, SECOND, "inRole:", "secret-name", "gserviceaccount"))


def test_the_two_requests():
    """Written by hand from Google's pages."""
    w = World()
    assert w.token() == (SECOND, START + dt.timedelta(minutes=13, seconds=52))       # 830 seconds from before the exchange, 2 after the start
    assert w.asked == [("POST", f"https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{ACCOUNT}:generateAccessToken", {},
                        {"scope": ["https://www.googleapis.com/auth/cloud-platform"], "lifetime": "840s"})]
    ((path, headers, body),) = w.seen
    assert path == "/v1/token" and headers["content-type"] == "application/x-www-form-urlencoded" and "authorization" not in headers
    form = {k: x[0] for k, x in parse_qs(body.decode("ascii"), strict_parsing=True).items() if len(x) == 1}
    assert json.loads(form.pop("options")) == BOUNDARY
    assert form == {"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "requested_token_type": KIND, "subject_token_type": KIND, "subject_token": FIRST}


def test_the_length_that_was_checked_is_the_length_that_is_sent():
    """tokens.boundary() counts options() before a job may reserve anything. This is the same text, letters outside ASCII included."""
    w = World()
    w.token()
    assert parse_qs(w.seen[0][2].decode("ascii"))["options"] == [tokens.options(BOUNDARY)] and "\\u00e9" in tokens.options(BOUNDARY)


def test_the_address_of_the_exchange():
    c = m._connection(7.0)
    context: Any = vars(c)["_context"]
    assert (c.host, c.port, c.timeout) == ("sts.googleapis.com", 443, 7.0) and context.check_hostname and context.verify_mode.name == "CERT_REQUIRED"


def test_the_earlier_end_counts():
    for left, first, end in ((3600, "2027-01-10T12:14:00Z", 840), (60, "2027-01-10T12:14:00Z", 62), (None, "2027-01-10T12:14:00.5Z", 840.5), (43200, "2027-01-10T12:13:59.123456789Z", 839.123456)):
        w = World((200, {k: x for k, x in {**GOOD, "expires_in": left}.items() if x is not None}), {"accessToken": FIRST, "expireTime": first})
        assert w.token() == (SECOND, START + dt.timedelta(seconds=end))


def test_what_is_never_asked():
    for seconds in (0, -1, 901, 3600, 1.5, "840", True, None):
        w = World()
        with raises(Refused):
            w.token(seconds=seconds)
        assert w.asked == w.seen == []
    boundary: Any
    for boundary in ({}, None, [], {"accessBoundary": {}, "x": 1}, {"x": {}}):
        w = World()
        with raises(Refused):
            w.token(boundary)
        assert w.asked == w.seen == []
    assert World().token(seconds=900) and World().token(seconds=1)
    for account in ("sa-coordinator-ci@strathe-ci.iam.gserviceaccount.com", "sa-job-storage-ci@example.org", ACCOUNT + "/x", ""):
        with pytest.raises(ValueError):
            m.Google(None, account, dt.timedelta(1), None)
    with pytest.raises(ValueError):
        m.Google(None, ACCOUNT, dt.timedelta(0), None)


def test_wrong_first_answers():
    good = {"accessToken": FIRST, "expireTime": "2027-01-10T12:14:00Z"}
    a: Any
    for a in ([], None, {}, {**good, "accessToken": ""}, {**good, "accessToken": 1}, {**good, "accessToken": "a b"}, {**good, "accessToken": "a\nb"}, {"accessToken": FIRST}, {**good, "expireTime": 1},
              {**good, "expireTime": "2027-01-10T12:14:00"}, {**good, "expireTime": "2027-01-10T12:14:00+01:00"}, {**good, "expireTime": "2027-01-32T12:14:00Z"}, {**good, "expireTime": "2027-01-10"}):
        w = World(first=[] if a is None else a)
        with raises(Refused):
            w.token()
        assert w.seen == []
    for error in (Transient("x"), Refused("x")):
        w = World(first=error)
        with pytest.raises(type(error)) as e:
            w.token()
        assert e.value is error and w.seen == []        # as ask says it, and nothing is exchanged


@pytest.mark.parametrize("status, kind", [*((x, Transient) for x in (408, 429, 500, 502, 503, 504)), *((x, Refused) for x in (201, 204, 302, 307, 308, 400, 401, 403, 404, 409, 413))])
def test_every_other_status(status, kind):
    w = World((status, b"" if status == 204 else {**GOOD, "error": "secret-name", "error_description": FIRST}))
    with raises(kind):
        w.token()
    assert len(w.asked) == len(w.seen) == 1             # never repeated, never sent on


def test_wrong_second_answers():
    a: Any
    for a in (b"", b"{", b"\xff", b"[" * 60_000, [], 1, {}, {**GOOD, "access_token": ""}, {**GOOD, "access_token": None}, {**GOOD, "access_token": "a b"}, {**GOOD, "issued_token_type": KIND + "x"},
              {k: x for k, x in GOOD.items() if k != "issued_token_type"}, {**GOOD, "token_type": "MAC"}, {**GOOD, "expires_in": 0}, {**GOOD, "expires_in": -1}, {**GOOD, "expires_in": "830"}, {**GOOD, "expires_in": None},
              {**GOOD, "expires_in": True}, {**GOOD, "expires_in": 43201}, {**GOOD, "access_token": FIRST}):
        with raises(Refused):
            World((200, a)).token()


def cut(h):
    h.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n" + json.dumps(GOOD).encode())


def silent(h):
    time.sleep(3)


def dripping(h):
    """A byte now and then, so that no single step is slow."""
    h.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n")
    for _ in range(60):
        h.wfile.write(b" ")
        h.wfile.flush()
        time.sleep(0.05)


def long(h):
    data = json.dumps({**GOOD, "x": "x" * 70_000}).encode()
    h.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(data) + data)


def test_no_whole_answer():
    for second, limit in ((cut, 5.0), (lambda h: None, 5.0), (long, 5.0), (lambda h: h.wfile.write(b"secret-name\r\n\r\n"), 5.0), (silent, 0.4), (dripping, 0.4)):
        w, began = World(second, limit=limit), time.monotonic()
        with raises(Transient):
            w.token()
        assert len(w.seen) == 1 and time.monotonic() - began < 2.5


def test_a_slow_connection(monkeypatch):
    """Nothing is sent once the time is over, although the connection comes in the end."""
    sent, over = [], threading.Event()

    class Slow:
        sock = None

        def connect(self): time.sleep(0.5)
        def request(self, *a): sent.append(a)
        def close(self): over.set()
    monkeypatch.setattr(m, "_connection", lambda seconds: Slow())
    w = World()
    with raises(Transient):
        m.Google(w.ask, ACCOUNT, dt.timedelta(seconds=0.1), lambda: w.now).token(BOUNDARY, 840)
    assert over.wait(5) and sent == []


def patched(test):
    def run():
        with pytest.MonkeyPatch.context() as p:
            test(p)
    return run


def S(*statuses): return [lambda s=s, k=k: test_every_other_status(s, k) for s, k in statuses]


BREAKS: list = [
    ("projects/-/serviceAccounts", "projects/strathe-ci/serviceAccounts", [test_the_two_requests]),
    ('"lifetime": f"{seconds}s"', '"lifetime": seconds', [test_the_two_requests]),
    ('"options": json.dumps(boundary, separators=(",", ":"))}', "}", [test_the_two_requests]),
    ('"options": json.dumps(boundary, separators=(",", ":"))}', '"options": json.dumps(boundary["accessBoundary"])}', [test_the_two_requests]),
    ('{"Content-Type": "application/x-www-form-urlencoded", "Connection": "close"}', '{"Content-Type": "application/x-www-form-urlencoded", "Authorization": f"Bearer {form[\'subject_token\']}"}', [test_the_two_requests]),
    ('json.dumps(boundary, separators=(",", ":"))', "json.dumps(boundary)", [test_the_length_that_was_checked_is_the_length_that_is_sent]),
    ('json.dumps(boundary, separators=(",", ":"))', 'json.dumps(boundary, separators=(",", ":"), ensure_ascii=False)', [test_the_length_that_was_checked_is_the_length_that_is_sent]),
    ("urlencode(form).encode", '"&".join(f"{k}={x}" for k, x in form.items()).encode', [test_the_two_requests]),
    ("context=ssl.create_default_context()", "context=ssl._create_unverified_context()", [test_the_address_of_the_exchange]),
    ('HOST, PATH = "sts.googleapis.com"', 'HOST, PATH = "sts.example.org"', [test_the_address_of_the_exchange]),
    ("if type(seconds) is not int or not 0 < seconds <= 900:", "if not 0 < seconds <= 900:", [test_what_is_never_asked]),
    ("not 0 < seconds <= 900", "not 0 < seconds <= 3600", [test_what_is_never_asked]),
    ("not 0 < seconds <= 900", "not 0 < seconds < 900", [test_what_is_never_asked]),
    ('or list(boundary) != ["accessBoundary"]', "", [test_what_is_never_asked]),
    ('or list(boundary) != ["accessBoundary"]', 'or "accessBoundary" not in boundary', [test_what_is_never_asked]),
    ("        if not re.fullmatch(ACCOUNT, account):", "        if not account:", [test_what_is_never_asked]),
    ("if limit <= dt.timedelta(0):", "if False:", [test_what_is_never_asked]),
    ("ends = min(ends, asked + ", "ends = (asked + ", [test_the_earlier_end_counts]),
    ("            ends = min(ends, asked + dt.timedelta(seconds=left))\n", "            pass\n", [test_the_earlier_end_counts]),
    ("what, asked = \"the exchange\", self._clock()", "what, asked = \"the exchange\", self._clock() + dt.timedelta(seconds=3)", [test_the_two_requests]),
    ("if not (isinstance(value, str) and re.fullmatch(VISIBLE, value)):", "if not value:", [test_wrong_first_answers]),
    ('r"\\d{4}-\\d\\d-\\d\\dT\\d\\d:\\d\\d:\\d\\d(\\.\\d{1,9})?Z"', 'r".*"', [test_wrong_first_answers]),
    ("        except ValueError:                                  # the 32nd, for example\n            raise _refuse(what) from None\n", "        except KeyError:\n            raise\n", [test_wrong_first_answers]),
    ("if status in (408, 429) or status >= 500:", "if status in (408, 429):", S((500, Transient), (503, Transient))),
    ("if status in (408, 429) or status >= 500:", "if status >= 500:", S((408, Transient), (429, Transient))),
    ("if status != 200:", "if status >= 400:", S((201, Refused), (302, Refused))),
    ('raise Refused(f"{what}: {status}")', 'raise Refused(f"{what}: {status} {body!r}")', S((403, Refused))),
    ("if not (isinstance(narrow, str) and re.fullmatch(VISIBLE, narrow))", "if not narrow", [test_wrong_second_answers]),
    ('or a.get("issued_token_type") != ACCESS_TOKEN', "", [test_wrong_second_answers]),
    (' or a.get("token_type") != "Bearer"', "", [test_wrong_second_answers]),
    ("if narrow == value:", "if False:", [test_wrong_second_answers]),
    ("if type(left) is not int or not 0 < left <= 43200:", "if not 0 < left <= 43200:", [test_wrong_second_answers]),
    ("not 0 < left <= 43200", "not 0 < left", [test_wrong_second_answers]),
    ("not 0 < left <= 43200", "not 0 <= left <= 43200", [test_wrong_second_answers]),
    ("if not r.length and len(body) <= ANSWER:", "if len(body) <= ANSWER:", [test_no_whole_answer]),
    ("if not r.length and len(body) <= ANSWER:", "if True:", [test_no_whole_answer]),
    ("    t.join(limit.total_seconds())\n", "    t.join()\n", [test_no_whole_answer]),
    ("            if time.monotonic() < end:                      # otherwise the caller has given up\n", "            if True:\n", [patched(test_a_slow_connection)]),
]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, tests = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in sts.py {SOURCE.count(old)} times"
    for t in tests:
        t()                                             # passes on the real code
    monkeypatch.setitem(globals(), "m", module(SOURCE.replace(old, new)))
    for t in tests:
        try:
            t()
        except NameError:                               # the break itself is wrong, so it shows nothing
            raise
        except (Exception, pytest.fail.Exception):
            return
    pytest.fail(f"nothing notices {new!r} for {old!r}")
