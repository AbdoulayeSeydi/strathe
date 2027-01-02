"""T0-11V: the coordinator as a web service (plan section 2c, A-103). Google and GitHub are stand-ins, so this shows who gets what from us and not
how Cloud Run behaves: no P-check is claimed. The requests go through a real socket, the signatures are real RSA with a key made here, and the
coordinator behind them is the real one, in the world of test_submission.py. BREAKS, at the end, breaks each rule on purpose."""
import base64
import contextlib
import datetime as dt
import hashlib
import http.client
import importlib.util
import io
import json
import random
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import types
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace as Bag
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]
from scripts import cloud_batch_runner as runner  # noqa: E402
from services.coordinator import cost, submission, tokens  # noqa: E402
from services.coordinator import reservations as rs  # noqa: E402
from services.task.gcs import Refused as GoogleRefused  # noqa: E402
from services.task.storage import Missing, Transient  # noqa: E402

_spec = importlib.util.spec_from_file_location("service_standins", ROOT / "tests" / "coordinator" / "test_submission.py")
assert _spec and _spec.loader
standins: Any = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = standins
_spec.loader.exec_module(standins)
vars(standins)["s"] = submission                        # the world is built from the real module

SOURCE = (ROOT / "services" / "coordinator" / "service.py").read_text(encoding="utf-8")
US, CI, STUDIES = "https://c.example.org", "strathe-ci", "strathe-studies"
MIN, START, OWNER = dt.timedelta(minutes=1), standins.START, standins.OWNER
SECRET = "ya29.made-up-token"


def module(source):
    m: Any = types.ModuleType("service_under_test")
    sys.modules[m.__name__] = m                 # dataclasses look their module up
    m.__file__ = str(ROOT / "services" / "coordinator" / "service.py")
    exec(compile(source, "service.py", "exec"), m.__dict__)
    return m


v = module(SOURCE)


# ---------------------------------------------------------------- Google's keys and tokens, made here

def prime(bits, rng):
    """Miller and Rabin's test with 20 random bases. gcd(p - 1, 65537) is 1."""
    while True:
        p = rng.getrandbits(bits) | 3 << bits - 2 | 1
        if any(p % q == 0 for q in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)) or p % 65537 == 1:
            continue
        d, twos = p - 1, 0
        while d % 2 == 0:
            d, twos = d // 2, twos + 1

        def passes(a):
            x = pow(a, d, p)
            return x in (1, p - 1) or any((x := x * x % p) == p - 1 for _ in range(twos - 1))
        if all(passes(rng.randrange(2, p - 1)) for _ in range(20)):
            return p


class Key:
    """An RSA key. It is made anew from a fixed seed, so none is in the repository, and nothing real uses it."""
    def __init__(self, seed, bits=2048, kid="k1"):
        rng = random.Random(seed)
        p, q = prime(bits // 2, rng), prime(bits // 2, rng)
        self.n, self.e, self.d, self.kid = p * q, 65537, pow(65537, -1, (p - 1) * (q - 1)), kid

    def sign(self, text: bytes, info=bytes.fromhex("3031300d060960864801650304020105000420"), digest=None, fill=b"\xff", start=b"\x00\x01") -> bytes:
        size = (self.n.bit_length() + 7) // 8
        end = info + (hashlib.sha256(text).digest() if digest is None else digest)
        block = start + fill * (size - len(end) - 3) + b"\x00" + end
        return pow(int.from_bytes(block, "big"), self.d, self.n).to_bytes(size, "big")

    def public(self, **changes):
        return {"kty": "RSA", "alg": "RS256", "use": "sig", "kid": self.kid, "n": b64(number(self.n)), "e": b64(number(self.e)), **changes}


def number(x):
    return x.to_bytes((x.bit_length() + 7) // 8, "big")


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


GOOGLE, STRANGER = Key(1), Key(2)
ACCOUNT = "{}@{}.iam.gserviceaccount.com"


def written(head, claims, key=GOOGLE, end=None):
    text = f"{b64(json.dumps(head).encode())}.{b64(json.dumps(claims).encode())}"
    return f"{text}.{b64(key.sign(text.encode())) if end is None else end}"


class Site:
    """The service of one project, with a world behind it. `world`: World (nothing submitted yet) or Ending (its job runs)."""
    def __init__(self, project=CI, ending=False, **changes):
        self.project, self.w = project, (standins.Ending if ending else standins.World)(project, **changes)
        self.lines, self.asked, self.keys, self.ticks, self.minted = [], [], [GOOGLE.public()], 0.0, []
        self.key_error = self.token_error = None
        e = self.w.e if ending else submission.Endings(self.w.c, *(Bag(),) * 3)
        self.service = v.Service(e, Bag(token=self.mint), v.Keys(self.ask, lambda: self.ticks), ACCOUNT.format("sa-coordinator-timer", project), lambda: self.w.now, self.log)

    def log(self, severity, message, **more):
        self.lines.append({"severity": severity, "message": message, **more})

    def ask(self, method, url, query={}, body=None):
        self.asked.append((method, url))
        if self.key_error:
            raise self.key_error
        return {"keys": self.keys}

    def mint(self, boundary, seconds):
        self.minted.append((boundary, seconds))
        if self.token_error:
            raise self.token_error
        return SECRET, self.w.now + dt.timedelta(seconds=seconds)

    def claims(self, account, **changes):
        at = int(self.w.now.timestamp())
        email = account if "@" in account else ACCOUNT.format(account, self.project)
        return {"iss": "https://accounts.google.com", "aud": US, "iat": at - 5, "exp": at + 3595, "sub": "1", "azp": "1", "email": email, "email_verified": True, **changes}

    def vm(self, **changes):
        """The claims of the VM that runs the job."""
        return self.claims(self.w.r["runner"], google={"compute_engine": {"project_id": self.project, "instance_creation_timestamp": int(START.timestamp()) + 60}}, **changes)

    def call(self, path, claims, body=None, method="POST"):
        header = f"Bearer {written({'alg': 'RS256', 'kid': 'k1', 'typ': 'JWT'}, claims)}"
        return self.send(method, path, header, b"" if body is None else json.dumps(body).encode())

    def send(self, method, path, header, body=b""):
        with web(self.service) as port:
            status, answer = over_http(port, method, path, {} if header is None else {"Authorization": header}, body)
        assert SECRET not in json.dumps(self.lines) and "secret-name" not in json.dumps([self.lines, answer]) and OWNER not in json.dumps([self.lines, answer])
        for part in (header or "").split(".")[1:]:      # neither the caller's token nor any part of it
            assert part not in json.dumps([self.lines, answer]) or len(part) < 20
        return status, answer

    def submit(self, sent=None):
        if self.project == CI:
            return self.call("/submit", self.claims("sa-ci-submit"), {"definition": self.w.sent if sent is None else sent, "path": "jobs/pilot-1.yaml", "t1_build": "one"})
        return self.call("/study", self.claims("sa-studies-submit"), {"build_id": "b-1"})

    def token(self, claims=None, rid=None):
        return self.call("/token", claims or self.vm(), {"reservation_id": rid or self.w.rid})

    def finalize(self):
        return self.call("/finalize", self.claims("sa-coordinator-timer"))

    def state(self):
        return self.w.state()


@contextlib.contextmanager
def web(service):
    """Google's side is Cloud Run; here it is a socket of this machine."""
    s = v.server(service, 0, "127.0.0.1")
    t = threading.Thread(target=s.serve_forever, args=(0.005,))
    t.start()
    try:
        yield s.server_address[1]
    finally:
        s.shutdown()
        s.server_close()
        t.join()


def over_http(port, method, path, headers, body=b""):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        c.request(method, path, body, headers)
        r = c.getresponse()
        raw = r.read()
        assert r.headers["Content-Type"] == "application/json" and r.headers["Connection"] == "close" and "Server" not in r.headers
        answer = json.loads(raw) if method != "HEAD" else {"service": "strathe-coordinator"}
    finally:
        c.close()
    assert answer["service"] == "strathe-coordinator"      # T0-10B: every answer, whatever happened
    return r.status, answer


def nothing_done(site, status, *request, **more):
    """This request is refused with this status, and changes and asks nothing."""
    before = site.state()
    site.w.calls.clear()
    got, answer = site.send(*request, **more)
    assert got == status, (got, answer)
    assert answer["reasons"] and set(answer) == {"service", "reasons"}
    assert site.state() == before and site.minted == [] and site.w.calls == []
    return answer["reasons"][0]


# ---------------------------------------------------------------- each address does its own thing

def test_a_job_in_ci():
    site = Site()
    status, a = site.submit()
    r = site.w.store.docs[f"reservations/{a['reservation_id']}"]
    assert (status, a) == (200, {"service": "strathe-coordinator", "state": "SUBMITTED", "reservation_id": a["reservation_id"], "reasons": []}) and r["state"] == "SUBMITTED"
    assert site.submit() == (200, a) and len(site.w.batch.made) == 1          # the same job again tells its state
    assert site.lines[0] == {"severity": "INFO", "message": "/submit: 200", "state": "SUBMITTED", "reservation_id": a["reservation_id"], "reasons": []}


def test_a_study():
    site = Site(STUDIES)
    status, a = site.submit()
    assert (status, a["state"]) == (200, "SUBMITTED")
    assert site.w.store.docs[f"reservations/{a['reservation_id']}"]["approval"]["approver"] == OWNER       # and send() has looked for it in the answer and the log


def test_the_runner_and_the_address_fit_together():
    """cloud_batch_runner.submit() and submit_study() with a client that sends exactly what they give it."""
    site = Site()

    class Client:
        def submit(self, definition, path, t1_build):
            return site.call("/submit", site.claims("sa-ci-submit"), {"definition": definition, "path": path, "t1_build": t1_build})

        def submit_study(self, build_id):
            return other.call("/study", other.claims("sa-studies-submit"), {"build_id": build_id})
    kept, vars(runner)["check"] = runner.check, lambda *a, **k: ([], site.w.sent)          # its own checks need a clone of the repository
    try:
        errors, (status, a) = runner.submit("jobs/pilot-1.yaml", standins.IMAGE, "pilot-1", "one", None, None, None, Client())
    finally:
        vars(runner)["check"] = kept
    assert (errors, status, a["state"]) == ([], 200, "SUBMITTED")
    other = Site(STUDIES)
    errors, (status, a) = runner.submit_study("b-1", Client())
    assert (errors, status, a["state"]) == ([], 200, "SUBMITTED")


@pytest.mark.parametrize("project", [CI, STUDIES])
def test_a_token(project):
    site = Site(project, ending=True)
    status, a = site.token()
    assert (status, a) == (200, {"service": "strathe-coordinator", "token": SECRET, "expires": (START + 14 * MIN).isoformat()})
    assert site.minted == [(tokens.boundary(site.w.d, project), 840)]
    assert site.lines[-1] == {"severity": "INFO", "message": "/token: 200"}
    assert site.token()[0] == 200                       # a renewal is the same request again


def test_the_task_takes_our_answer(monkeypatch):
    """services/task/main.py's own ask(), against our socket."""
    from services.task import main as task
    site = Site(ending=True)
    me = written({"alg": "RS256", "kid": "k1"}, site.vm())
    seen = {}

    def send(request, timeout):
        if request.full_url.startswith(task.METADATA):
            return Answer(me.encode())
        assert request.full_url == f"{US}/token" and request.get_method() == "POST"
        with web(site.service) as port:
            seen["status"], a = over_http(port, "POST", "/token", dict(request.header_items()), request.data)
        return Answer(json.dumps(a).encode())

    class Answer:
        status, length = 200, 0

        def __init__(self, data): self.data = data
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def read(self, n): return self.data
    monkeypatch.setattr(task, "_open", send)
    t = task.ask(US, site.w.rid)
    assert (t.value, t.expires, seen) == (SECRET, START + 14 * MIN, {"status": 200})


def test_the_timer():
    """tick() and nothing else: the same state as after submission.tick() itself, whatever is sent along."""
    site, twin = Site(ending=True), standins.Ending()
    site.w.work(0, 1).over(), twin.work(0, 1).over()
    status, a = site.call("/finalize", site.claims("sa-coordinator-timer"), {"definition": site.w.sent, "reservation_id": site.w.rid})
    assert (status, a) == (200, {"service": "strathe-coordinator", "jobs": submission.tick(twin.e)}) and a["jobs"]["pilot-1"] == "finalization: STARTED"
    assert site.w.r["state"] == twin.r["state"] and site.w.batch.made == [x.replace(twin.rid, site.w.rid) for x in twin.batch.made] and len(site.w.batch.made) == 2
    assert site.minted == []


# ---------------------------------------------------------------- who may call

PATHS = ("/submit", "/study", "/token", "/finalize")
BODIES: dict = {"/submit": {"definition": {}, "path": "jobs/a.yaml", "t1_build": "one"}, "/study": {"build_id": "b-1"}, "/token": {"reservation_id": "0" * 32}, "/finalize": None}
PEOPLE = ("sa-ci-submit", "sa-studies-submit", "sa-runner-01", "sa-runner-08", "sa-runner-09", "sa-coordinator-timer", "sa-coordinator-ci", "sa-coordinator-studies", "sa-watchdog",
          "sa-build", "sa-job-storage-ci", OWNER, "sa-ci-submit@example.org")
MAY = {("/submit", CI, "sa-ci-submit"), ("/study", STUDIES, "sa-studies-submit"), ("/finalize", CI, "sa-coordinator-timer"), ("/finalize", STUDIES, "sa-coordinator-timer"),
       *(("/token", p, f"sa-runner-0{i}") for p in (CI, STUDIES) for i in (1, 8))}


@pytest.mark.parametrize("project", [CI, STUDIES])
def test_who_may_call_what(project):
    """Every account of ours and two others, of both projects, at every address. Written from plan section 2c's table, not from the code."""
    site = Site(project)
    let_through = set()
    for path in PATHS:
        there = path not in ("/submit", "/study") or (path == "/submit") == (project == CI)
        for who in PEOPLE:
            for home in {CI, STUDIES} if "@" not in who else {project}:
                account = who if "@" in who else ACCOUNT.format(who, home)
                header = f"Bearer {written({'alg': 'RS256', 'kid': 'k1'}, site.claims(account))}"
                if home == project and (path, project, who) in MAY:
                    status, _ = site.send("POST", path, header, json.dumps(BODIES[path]).encode())
                    assert status in (200, 403, 422, 503), (path, account, status)
                    let_through.add((path, who))
                else:
                    why = nothing_done(site, 403 if there else 404, "POST", path, header, json.dumps(BODIES[path]).encode())
                    assert ("may not call" in why) == there
    assert len(let_through) == 4


def test_no_other_address():
    site = Site()
    for path in ("/", "/token/", "/Token", "/token?x=1", "//token", "/finalize/x", "/study", "/healthz", "/submit%00", "/%74oken", "http://c.example.org/token", "/token#x", "*"):
        for who in ("sa-ci-submit", "sa-runner-01", "sa-coordinator-timer"):
            nothing_done(site, 404, "POST", path, f"Bearer {written({'alg': 'RS256', 'kid': 'k1'}, site.claims(who))}", b"{}")
    assert site.asked == []                             # Google isn't even asked for its keys
    assert {x["message"] for x in site.lines} == {"another address: 404"}        # what was asked for isn't repeated


def test_only_post():
    site = Site()
    for method in ("GET", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"):
        header = f"Bearer {written({'alg': 'RS256', 'kid': 'k1'}, site.claims('sa-ci-submit'))}"
        with web(site.service) as port:
            assert over_http(port, method, "/submit", {"Authorization": header})[0] == 405
            assert over_http(port, method, "/", {"Authorization": header})[0] == 404


def changed(site, **changes):
    return {k: x for k, x in {**site.claims("sa-ci-submit"), **changes}.items() if x is not None}


WRONG_CLAIMS: dict = {
    "another issuer": {"iss": "https://accounts.example.org"}, "no issuer": {"iss": None}, "another audience": {"aud": "https://strathe-coordinator-strathe-studies.a.run.app"},
    "this address with a path": {"aud": US + "/submit"}, "a list of audiences": {"aud": [US]}, "no audience": {"aud": None}, "expired": {"exp": int(START.timestamp())},
    "no expiry": {"exp": None}, "an expiry as text": {"exp": "99999999999"}, "an expiry as a truth value": {"exp": True}, "from the future": {"iat": int(START.timestamp()) + 61},
    "no time of issue": {"iat": None}, "an unverified address": {"email_verified": False}, "verified as text": {"email_verified": "true"}, "no word on that": {"email_verified": None},
    "no account": {"email": None}, "a list of accounts": {"email": [ACCOUNT.format("sa-ci-submit", CI)]}}


@pytest.mark.parametrize("name", WRONG_CLAIMS)
def test_a_token_that_isnt_for_us(name):
    site = Site()
    for path in ("/submit", "/finalize"):
        nothing_done(site, 401, "POST", path, f"Bearer {written({'alg': 'RS256', 'kid': 'k1'}, changed(site, **WRONG_CLAIMS[name]))}", b"{}")


def test_the_last_second_of_a_token():
    site, at = Site(), int(START.timestamp())
    assert site.call("/submit", site.claims("sa-ci-submit", exp=at + 1), {})[0] == 400        # past the caller's check
    assert site.call("/submit", site.claims("sa-ci-submit", iat=at + 60), {})[0] == 400


def forged(site):
    """{what: an Authorization header}, all with the claims of the right account."""
    head, claims = {"alg": "RS256", "kid": "k1"}, site.claims("sa-ci-submit")
    good = written(head, claims)
    h, b, end = good.split(".")
    text = f"{h}.{b}".encode()
    other = b64(json.dumps({**claims, "email": ACCOUNT.format("sa-coordinator-timer", CI)}).encode())
    turned = bytearray(GOOGLE.sign(text))
    turned[100] ^= 1
    twice = b64(json.dumps(claims).encode()[:-1] + b', "aud": "' + US.encode() + b'"}')
    secret = b64(__import__("hmac").new(number(GOOGLE.n), f"{b64(json.dumps({'alg': 'HS256', 'kid': 'k1'}).encode())}.{b}".encode(), "sha256").digest())
    return {
        "nothing": None, "empty": "", "another scheme": f"Basic {good}", "no token": "Bearer ", "two parts": f"Bearer {h}.{b}", "four parts": f"Bearer {good}.x", "a space": f"Bearer  {good}",
        "somebody else's key": f"Bearer {written(head, claims, STRANGER)}", "an unknown key": f"Bearer {written({**head, 'kid': 'k2'}, claims)}", "no key's name": f"Bearer {written({'alg': 'RS256'}, claims)}",
        "the key's name isn't text": f"Bearer {written({**head, 'kid': ['k1']}, claims)}", "alg none": f"Bearer {written({**head, 'alg': 'none'}, claims)}",
        "alg none, no signature": f"Bearer {written({**head, 'alg': 'none'}, claims, end='')}", "alg HS256 with the public key as its secret":
        f"Bearer {b64(json.dumps({'alg': 'HS256', 'kid': 'k1'}).encode())}.{b}.{secret}", "alg RS512": f"Bearer {written({**head, 'alg': 'RS512'}, claims)}",
        "other claims under a good signature": f"Bearer {h}.{other}.{end}", "one bit of the signature": f"Bearer {h}.{b}.{b64(bytes(turned))}", "removed by Google": f"Bearer {h}.{b}.{v.REMOVED}",
        "a short signature": f"Bearer {h}.{b}.{b64(GOOGLE.sign(text)[1:])}", "a zero before it": f"Bearer {h}.{b}.{b64(bytes(1) + GOOGLE.sign(text))}",
        "the signature plus n": f"Bearer {h}.{b}.{b64((int.from_bytes(GOOGLE.sign(text), 'big') + GOOGLE.n).to_bytes(257, 'big'))}",
        "a signature of 0": f"Bearer {h}.{b}.{b64(bytes(256))}", "a signature of 1": f"Bearer {h}.{b}.{b64(bytes(255) + bytes([1]))}",
        "the digest of another kind": f"Bearer {h}.{b}.{b64(GOOGLE.sign(text, info=bytes.fromhex('3051300d060960864801650304020305000440'), digest=hashlib.sha512(text).digest()))}",
        "no name of the digest": f"Bearer {h}.{b}.{b64(GOOGLE.sign(text, info=b''))}", "filled with zeros": f"Bearer {h}.{b}.{b64(GOOGLE.sign(text, fill=bytes(1)))}",
        "block type 2": f"Bearer {h}.{b}.{b64(GOOGLE.sign(text, start=bytes([0, 2])))}", "the token isn't JSON": f"Bearer {b64(b'{')}.{b}.{end}", "the claims are a list": f"Bearer {h}.{b64(b'[]')}.{end}",
        "a claim twice": f"Bearer {h}.{twice}.{b64(GOOGLE.sign(f'{h}.{twice}'.encode()))}", "padding": f"Bearer {good}==", "a new line": f"Bearer {good}\t",
        # The last character of 256 bytes holds 4 bits that count and 2 that don't
        "another spelling of the signature": f"Bearer {h}.{b}.{end[:-1]}{chr(ord(end[-1]) + 1)}"}


def test_a_signature_that_isnt_googles():
    site = Site()
    cases = forged(site)
    assert len(cases) == 33
    for name, header in cases.items():
        why = nothing_done(site, 401, "POST", "/submit", header, b"{}")
        assert "signed by Google" in why or "no identity token" in why, name
    assert site.submit()[0] == 200                      # the same account with the right one


def test_the_signature_that_cloud_run_takes_off():
    """Only at the timer's address, only with exactly Google's text, and only with the right claims."""
    site = Site(ending=True)
    head = {"alg": "RS256", "kid": "k1"}
    timer = site.claims("sa-coordinator-timer")
    assert site.send("POST", "/finalize", f"Bearer {written(head, timer, end=v.REMOVED)}")[0] == 200
    for path, claims, end, status in (
            ("/finalize", timer, v.REMOVED + "x", 401), ("/finalize", timer, v.REMOVED.lower(), 401), ("/finalize", timer, "x", 401), ("/token", site.vm(), v.REMOVED, 401), ("/submit", site.claims("sa-ci-submit"), v.REMOVED, 401),
            ("/finalize", {**timer, "aud": "https://other.example.org"}, v.REMOVED, 401), ("/finalize", {**timer, "exp": 1}, v.REMOVED, 401),
            ("/finalize", site.claims("sa-ci-submit"), v.REMOVED, 403), ("/finalize", site.claims(ACCOUNT.format("sa-coordinator-timer", STUDIES)), v.REMOVED, 403)):
        nothing_done(site, status, "POST", path, f"Bearer {written(head, claims, end=end)}", json.dumps({"reservation_id": site.w.rid}).encode())


def test_two_headers():
    """Which of two counts isn't for us to say. X-Serverless-Authorization is Cloud Run's and never looked at."""
    site = Site()
    good = f"Bearer {written({'alg': 'RS256', 'kid': 'k1'}, site.claims('sa-ci-submit'))}"
    with web(site.service) as port:
        for lines, status in ((f"Authorization: {good}\r\nAuthorization: {good}\r\n", b"401"), (f"X-Serverless-Authorization: {good}\r\n", b"401"),
                              (f"Authorization: {good}\r\nX-Serverless-Authorization: Bearer x\r\n", b"400")):
            assert raw(port, f"POST /submit HTTP/1.1\r\nHost: x\r\n{lines}Content-Length: 2\r\n\r\n{{}}".encode())[:12] == b"HTTP/1.1 " + status


# ---------------------------------------------------------------- the signature by itself, and the keys

def test_signatures_against_another_library():
    """The same answer as the library cryptography, which T1's image has: for its own signatures, with one byte changed, and by another key."""
    pytest.importorskip("cryptography")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    rng, right = random.Random(3), 0
    for size in (2048, 2050, 3072, 4096):
        key = rsa.generate_private_key(65537, size)
        n = key.public_key().public_numbers().n
        for i in range(40):
            text = rng.randbytes(rng.randrange(200))
            s = bytearray(key.sign(text, padding.PKCS1v15(), hashes.SHA256()))
            if i % 2:
                s[rng.randrange(len(s))] ^= 1 << rng.randrange(8)
            if i % 8 == 2:
                text += b"x"
            try:
                key.public_key().verify(bytes(s), text, padding.PKCS1v15(), hashes.SHA256())
                theirs = True
            except InvalidSignature:
                theirs = False
            assert v.signed(n, 65537, text, bytes(s)) is theirs
            right += theirs
    assert right == 4 * 15


def test_how_often_google_is_asked_for_its_keys():
    site = Site()
    unknown = f"Bearer {written({'alg': 'RS256', 'kid': 'new'}, site.claims('sa-ci-submit'))}"

    def ask(header=None):
        return site.send("POST", "/submit", header, b"{}")[0] if header else site.call("/submit", site.claims("sa-ci-submit"), {})[0]
    assert ask() == ask() == 400 and site.asked == [("GET", "https://www.googleapis.com/oauth2/v3/certs")]
    site.ticks = 45.0
    assert ask() == 400 and len(site.asked) == 1        # not at each call
    site.ticks = 0.0
    assert [ask(unknown) for _ in range(5)] == [401] * 5 and len(site.asked) == 1      # not once for each made-up name
    site.ticks = 61.0
    site.keys = [GOOGLE.public(kid="new")]              # Google has changed its key
    assert ask(unknown) == 400 and len(site.asked) == 2 and ask() == 401              # and the old one is gone
    site.ticks = 61.0 + 3600
    assert ask(unknown) == 400 and len(site.asked) == 3
    site.ticks += 3600                                  # the keys are old now, and Google doesn't answer
    site.key_error = Transient("secret-name")
    assert ask(unknown) == ask(unknown) == 503 and len(site.asked) == 4
    assert [x["reasons"] for x in site.lines[-2:]] == [["Google's keys can't be read (Transient); ask again"], ["Google's keys can't be read; ask again"]]
    site.ticks, site.key_error = site.ticks + 61, None
    assert ask(unknown) == 400 and len(site.asked) == 5


def test_keys_that_arent_right():
    weak = Key(4, 1024)
    e1 = GOOGLE.public(e=b64(b"\x01"))
    keys: Any
    for keys in ([], None, [GOOGLE.public(kty="EC")], [GOOGLE.public(alg="RS512")], [GOOGLE.public(use="enc")], [weak.public()], [e1], [GOOGLE.public(e=b64(b"\x02"))], [GOOGLE.public(n="!")], ["x"],
                 [{k: x for k, x in GOOGLE.public().items() if k != "kid"}]):
        site = Site()
        site.keys = keys
        assert "keys can't be read" in nothing_done(site, 503, "POST", "/submit", f"Bearer {written({'alg': 'RS256', 'kid': 'k1'}, site.claims('sa-ci-submit'))}", b"{}")
    site = Site()
    site.keys = [weak.public(kid="weak"), GOOGLE.public()]                 # the weak one is left out, and the other works
    nothing_done(site, 401, "POST", "/submit", f"Bearer {written({'alg': 'RS256', 'kid': 'weak'}, site.claims('sa-ci-submit'), weak)}", b"{}")
    assert site.submit()[0] == 200


# ---------------------------------------------------------------- the body

@pytest.mark.parametrize("path", ["/submit", "/study", "/token"])
def test_a_body_of_another_form(path):
    site = Site(STUDIES if path == "/study" else CI)
    who = site.claims({"/submit": "sa-ci-submit", "/study": "sa-studies-submit", "/token": "sa-runner-01"}[path])
    header, good = f"Bearer {written({'alg': 'RS256', 'kid': 'k1'}, who)}", BODIES[path]
    for body in (b"", b"{", b"[]", b"null", b"\xff", b"[" * 100_000, b'{"a": NaN}'):
        assert "isn't a JSON object" in nothing_done(site, 400, "POST", path, header, body)
    for body in (json.dumps({**good, "approver": "x"}).encode(), json.dumps(dict(list(good.items())[1:])).encode(),
                 json.dumps(good).encode()[:-1] + b", " + json.dumps(good).encode()[1:]):
        nothing_done(site, 400, "POST", path, header, body)


def test_the_path_and_the_build_are_well_formed():
    """They decide nothing: the coordinator finds the file and T1's report itself."""
    site = Site()
    for path, build in (("jobs/../a.yaml", "one"), ("jobs/a.yml", "one"), ("jobs/a.yaml\n", "one"), (1, "one"), ("jobs/a.yaml", ""), ("jobs/a.yaml", "a/b"), ("jobs/a.yaml", None), ("jobs/a.yaml", "x" * 65)):
        assert site.call("/submit", site.claims("sa-ci-submit"), {"definition": site.w.sent, "path": path, "t1_build": build})[0] == 400
    assert site.call("/submit", site.claims("sa-ci-submit"), {"definition": site.w.sent, "path": "jobs/another.yaml", "t1_build": "another"})[0] == 200


def test_what_isnt_a_value_of_the_right_kind():
    site, study = Site(ending=True), Site(STUDIES)
    x: Any
    for x in (None, 1, "a/b", [], {}, {"labels": 1}, {"labels": {"job_id": {}}, "git_sha": standins.SHA, "image": []}):
        assert site.submit(x if x is not None else [None])[0] == 422
        assert study.call("/study", study.claims("sa-studies-submit"), {"build_id": x})[0] == 422
        assert site.call("/token", site.vm(), {"reservation_id": x})[0] == 403
    assert site.minted == []


def raw(port, data, end=True):
    with socket.create_connection(("127.0.0.1", port), 20) as c:
        c.sendall(data)
        if end:
            c.shutdown(socket.SHUT_WR)
        out = b""
        while part := c.recv(65536):
            out += part
    return out


def test_requests_that_cant_be_read():
    """Also here the answer is ours: JSON with our name, and nothing of the request."""
    site = Site()
    good = f"Authorization: Bearer {written({'alg': 'RS256', 'kid': 'k1'}, site.claims('sa-ci-submit'))}\r\n"
    with web(site.service) as port:
        for data, status in ((b"secret-name\r\n\r\n", 400), (b"SECRET /submit HTTP/1.1\r\n\r\n", 501), (b"POST /submit HTTP/9.9\r\n\r\n", 505), (b"POST /" + b"x" * 70_000 + b" HTTP/1.1\r\n\r\n", 414),
                             (b"POST /submit HTTP/1.1\r\n" + b"".join(b"X-%d: secret-name\r\n" % i for i in range(200)) + b"\r\n", 431),
                             (f"POST /submit HTTP/1.1\r\n{good}\r\n".encode(), 411), (f"POST /submit HTTP/1.1\r\n{good}Transfer-Encoding: chunked\r\n\r\n0\r\n\r\n".encode(), 411),
                             (f"POST /submit HTTP/1.1\r\n{good}Transfer-Encoding: chunked\r\nContent-Length: 2\r\n\r\n{{}}".encode(), 411),
                             (f"POST /submit HTTP/1.1\r\n{good}Content-Length: 2\r\nContent-Length: 2\r\n\r\n{{}}".encode(), 411), (f"POST /submit HTTP/1.1\r\n{good}Content-Length: -1\r\n\r\n".encode(), 411),
                             (f"POST /submit HTTP/1.1\r\n{good}Content-Length: {2**20 + 1}\r\n\r\n".encode(), 413), (f"POST /submit HTTP/1.1\r\n{good}Content-Length: 3\r\n\r\n{{}}".encode(), 400)):
            out = raw(port, data)
            head, body = out.split(b"\r\n\r\n", 1)
            assert head.startswith(f"HTTP/1.1 {status}".encode()), (data[:60], out[:80])
            assert json.loads(body)["service"] == "strathe-coordinator" and b"secret-name" not in out
            assert (b"shorter" in body) == (b"Length: 3" in data)
    assert site.w.batch.made == [] and site.w.calls == []


def test_a_large_body_doesnt_lose_the_answer():
    """A caller that sends everything before it reads gets its 401, and not a broken connection: the answer comes after the body, not before."""
    site = Site()
    with web(site.service) as port, socket.create_connection(("127.0.0.1", port), 20) as c:
        c.sendall(b"POST /submit HTTP/1.1\r\nContent-Length: 900000\r\n\r\n" + b"x" * 899_999)
        c.settimeout(0.5)
        with pytest.raises(TimeoutError):
            c.recv(1)
        c.settimeout(20)
        c.sendall(b"x")
        assert c.recv(12) == b"HTTP/1.1 401"
    assert site.send("POST", "/submit", None, b"x" * 900_000)[0] == 401


def test_an_error_before_the_first_line_is_read():
    """The library calls the request HTTP/0.9 until then, and would send no status line for it."""
    h: Any = v.Handler.__new__(v.Handler)
    h.request_version, h.requestline, h.wfile = "HTTP/0.9", "", io.BytesIO()
    h.send_error(400, "secret-name", "secret-name")
    assert h.wfile.getvalue().startswith(b"HTTP/1.1 400 Bad Request\r\n") and b"secret-name" not in h.wfile.getvalue()


def test_a_caller_that_stops_sending(monkeypatch):
    assert v.Handler.timeout == 30
    site = Site()
    monkeypatch.setattr(v.Handler, "timeout", 10)
    began = time.monotonic()
    site.submit()                                       # a caller that keeps its side open gets its answer at once, not after the time limit
    assert time.monotonic() - began < 8
    monkeypatch.setattr(v.Handler, "timeout", 0.2)
    good = written({"alg": "RS256", "kid": "k1"}, site.claims("sa-ci-submit"))
    with web(site.service) as port:
        assert raw(port, f"POST /submit HTTP/1.1\r\nAuthorization: Bearer {good}\r\nContent-Length: 5\r\n\r\n{{".encode(), end=False).startswith(b"HTTP/1.1 400")
        assert raw(port, b"POST /sub", end=False) == b""


# ---------------------------------------------------------------- refused, unknown and broken

def test_a_refused_job():
    site = Site()
    site.w.github.checks[standins.SHA]["check_runs"][0].update(conclusion="failure")
    before = site.state()
    status, a = site.submit()
    assert status == 422 and a["state"] is None and a["reservation_id"] is None and "strathe-t1: completed, failure" in a["reasons"][0] and site.state() == before


@pytest.mark.parametrize("project", [CI, STUDIES])
def test_a_lookup_that_fails_is_no_refusal(project):
    """Each lookup of a submission fails once. The answer says to ask again, and asking again works."""
    good = Site(project)
    assert good.submit()[0] == 200
    lookups = len(good.w.calls)
    assert lookups > 10
    for n in range(1, lookups + 1):
        site = Site(project)
        site.w.down = n
        status, a = site.submit()
        if project == STUDIES and status == 200:        # only the look for a private list that needn't be there
            assert good.w.calls[n - 1] == "get"
            continue
        # After the reservation a lost answer leaves it as it is, and the audit copy waits for the next call
        assert status == 503 or status == 200 and "the spend record isn't written yet" in a["reasons"][0], (n, good.w.calls[n - 1], status, a)
        site.w.down = None
        assert site.submit()[0] == 200 and len(site.w.batch.made) == 1


@pytest.mark.parametrize("project", [CI, STUDIES])
@pytest.mark.parametrize("clear", [GoogleRefused, Missing])
def test_a_clear_no_isnt_a_failed_lookup(project, clear):
    """The same lookups, up to the reservation, answered with a clear no: the job is refused, and nobody is told to ask again."""
    for n in range(1, 13):
        site = Site(project)
        kept, vars(standins)["ConnectionError"], site.w.down = standins.__dict__.get("ConnectionError", ConnectionError), clear, n
        try:
            status, a = site.submit()
        finally:
            vars(standins)["ConnectionError"] = kept
        private = project == STUDIES and n == 9 and status == 200       # the look for a private list, which this job needn't have
        assert private or status == 422 and not site.w.batch.made, (n, site.w.calls[n - 1], a)


def test_batchs_answer_is_lost():
    site = Site()
    site.w.batch.fault = "never"
    status, a = site.submit()
    assert (status, a["state"]) == (503, "RESERVED") and a["reservation_id"] and site.lines[-1]["severity"] == "WARNING"
    assert site.submit()[1]["state"] == "SUBMITTED"


def test_google_gives_no_token():
    """A 4xx would end the task for good (validation log, 30 Dec 2026)."""
    for error in (Transient("secret-name"), GoogleRefused("secret-name"), OSError(SECRET)):
        site = Site(ending=True)
        site.token_error = error
        status, a = site.token()
        assert status == 503 and a["reasons"] == [f"token: Google gave none ({type(error).__name__})"] and "token" not in a
        site.token_error = None
        assert site.token()[0] == 200


def test_a_runner_without_the_lease():
    site = Site(ending=True)
    own = site.vm()
    for name, claims, rid in (
            ("another runner of the project", {**own, "email": ACCOUNT.format("sa-runner-08", CI)}, None), ("another reservation", own, "0" * 32), ("a malformed ID", own, "../budget/current"),
            ("not a VM", {k: x for k, x in own.items() if k != "google"}, None), ("another project's VM", {**own, "google": {"compute_engine": {"project_id": STUDIES, "instance_creation_timestamp": int(START.timestamp())}}}, None),
            ("a VM from before", {**own, "google": {"compute_engine": {"project_id": CI, "instance_creation_timestamp": int(START.timestamp()) - 60}}}, None)):
        site.w.calls.clear()
        status, a = site.token(claims, rid)
        assert status == 403 and "token" not in a and site.minted == [], name
        if name in ("another runner of the project", "another reservation", "a malformed ID"):
            assert site.w.calls == [], name             # nothing of the job is read for somebody else
    site.w.now = START + 24 * 60 * MIN
    assert site.token()[0] == 403 and site.minted == []         # the job is over


@pytest.mark.parametrize("error, status", [(rs.Contention, 503), (Transient, 503), (rs.Unavailable, 503), (KeyError, 500), (rs.Broken, 500), (RecursionError, 500)])
def test_an_error_that_nobody_expected(error, status):
    site = Site(ending=True)

    def fails(change):
        raise error("secret-name")
    site.w.store.run = fails
    for answer in (site.token(), site.finalize()):
        assert answer[0] == status and set(answer[1]) == {"service", "reasons"} and error.__name__ in answer[1]["reasons"][0]
    assert {x["severity"] for x in site.lines} == {"WARNING"}


# ---------------------------------------------------------------- the timer: when a person hears of it

def alerts(site):
    return [x for x in site.lines if x["severity"] == "ERROR"]


def failing(site, every=5, calls=13):
    """The timer calls every 5 minutes. Returns after how many minutes the first alert came, or None."""
    for i in range(calls):
        site.finalize()
        if alerts(site):
            return i * every
        site.w.now += every * MIN
    return None


def test_a_step_that_keeps_failing():
    site = Site(ending=True)
    site.w.work(0, 1).over()
    site.w.total = site.w.cost                          # the bill has nothing else in it
    site.w.down = "events"
    assert failing(site) == 60
    assert alerts(site) == [{"severity": "ERROR", "message": "a step keeps failing", "alert": "strathe-coordinator", "what": {"pilot-1": "failed: ConnectionError"}}]
    site.finalize()
    assert len(alerts(site)) == 2                       # as long as it lasts
    site.w.down = None
    assert "finalization" in site.finalize()[1]["jobs"]["pilot-1"] and len(alerts(site)) == 2
    assert "pilot-1" not in site.w.store.docs["service/failing"]["since"]


def test_a_failure_that_passes(monkeypatch):
    """The count starts again after a call that worked, and "busy" neither starts nor ends it."""
    site = Site(ending=True)
    said: Any = iter(())
    monkeypatch.setattr(submission, "tick", lambda e: next(said))
    fails, works, busy = {"a": "failed: Transient"}, {"a": "running"}, {"a": "busy"}
    said = iter([fails] * 12 + [works] + [fails] * 12 + [{}] + [busy] * 13)
    assert failing(site, calls=39) is None
    said = iter([fails] + [busy] * 11 + [fails])
    assert failing(site) == 60
    site.lines.clear()
    said = iter([{"bill": "failed: Transient", "b": "waits for the bill"}] * 13)
    assert failing(site) == 60 and alerts(site)[0]["what"] == {"bill": "failed: Transient"}


def test_what_a_person_must_see_at_once():
    """Said by the real tick(): the remainder of the bill, and a cost above W."""
    site = Site(ending=True)
    site.w.total, site.w.cost = "99.00", None
    site.finalize()
    (line,) = alerts(site)
    assert line["alert"] == "strathe-coordinator" and "a person must look at it" in line["what"]["bill"]
    site = Site(ending=True)
    site.w.work(0, 1).over().finalized()
    site.finalize()
    site.w.now += dt.timedelta(hours=25)
    site.w.cost = site.w.total = "900.00"
    site.finalize()
    assert any("the bound is wrong" in x["what"].get("pilot-1", "") for x in alerts(site)), site.lines


def test_the_alert_comes_before_what_can_fail(monkeypatch):
    site = Site(ending=True)
    monkeypatch.setattr(submission, "tick", lambda e: {"bill": "$9.00 belongs to no job: a person must look at it"})
    site.w.store.run = lambda change: exec("raise error", {"error": Transient("x")})
    assert site.finalize()[0] == 503 and len(alerts(site)) == 1


# ---------------------------------------------------------------- the settings

def settings(tmp_path, change=None, cloud=None, project=CI, **more):
    """load() on a copy of the files, with a change."""
    for name in ("services/coordinator/settings.json", "infra/projects/config.json", "jobs/prices.yaml", "jobs/schema/approved.json"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        data = (ROOT / name).read_text(encoding="utf-8")
        for file, edit in (("settings.json", change), ("config.json", cloud)):
            if name.endswith(file) and edit:
                d = json.loads(data)
                edit(d)
                data = json.dumps(d)
        (tmp_path / name).write_text(data, encoding="utf-8")
    return v.load(project, US, more.pop("approver", ""), tmp_path)


def test_the_settings_as_they_are(tmp_path):
    """Each number again, from the plan and from Google's price of the machine and the disks, by hand."""
    ci, studies = (v.load(p, US, OWNER) for p in (CI, STUDIES))
    assert Fraction(ci.settings.allowance) + Fraction(studies.settings.allowance) == 250          # decision #17
    assert ci.settings.approval_threshold == studies.settings.approval_threshold == "25.00" and (ci.settings.overhead, studies.settings.overhead) == ("25.00", "0.00")
    assert (ci.settings.max_concurrent_jobs, studies.settings.max_concurrent_jobs, ci.cpu_quota, studies.cpu_quota) == (4, 2, 32, 32)
    assert (len(ci.settings.runners), len(studies.settings.runners)) == (8, 4)
    # 4 machines of 8 vCPUs and 32 GiB, or 8 of 4 and 16: the same but for the disks, of which the second has twice as many. 200 GiB of pd-ssd on each
    r = 32 * Fraction("0.031611") + 128 * Fraction("0.004237") + 8 * 200 * Fraction("0.17") / 730
    assert round(float(r), 6) == 1.926491 and Fraction("46.23") < 24 * r < Fraction("46.24") <= Fraction(ci.settings.contingency) == Fraction(studies.settings.contingency) == 47
    assert ci.keep == studies.keep == cost.Storage(90, 0) and ci.l_watch_s == studies.l_watch_s == 1800
    assert ci.studies == submission.Studies() and studies.studies == submission.Studies("", OWNER)
    assert (ci.source, studies.timer) == ("sa-job-storage-ci@strathe-ci.iam.gserviceaccount.com", "sa-coordinator-timer@strathe-studies.iam.gserviceaccount.com")
    assert (ci.settings.network, ci.settings.subnetwork, ci.settings.address) == ("strathe-jobs", "strathe-jobs", US)
    assert settings(tmp_path) == v.load(CI, US)


def one(name, x, project=CI):
    return lambda d: d["projects"][project].update({name: x})


WRONG_SETTINGS: dict = {
    "above the trial's allowance": one("allowance", "90.01"), "the other project's too": one("allowance", "160.01", STUDIES), "an amount that is a number": one("allowance", 90), "a negative amount": one("contingency", "-1"),
    "too little held back": one("contingency", "46.23"), "a longer response than is held back": one("response_hours", 25), "no response time": one("response_hours", 0), "nothing left for a job": one("overhead", "43.00"),
    "a threshold that isn't one": one("approval_threshold", ""), "an overhead that isn't one": one("overhead", None), "explained isn't an amount": one("explained", "all"), "grace isn't longer": one("grace_seconds", 60),
    "no time limit": one("request_seconds", 0), "a time limit as text": one("request_seconds", "60"), "a truth value": one("request_seconds", True), "a price under a name": one("given_prices", {"disk-1": "0.10"}),
    "a cancellation of 0 seconds": one("cancellations_seconds", [0]), "one field more": one("quota", 32), "one field less": lambda d: d["projects"][CI].pop("explained"),
    "one field less in the other project": lambda d: d["projects"][STUDIES].pop("explained"), "studies in strathe-ci": one("studies", {"trigger_id": "", "tag": [], "commit": []}), "a third project": lambda d: d["projects"].update(x={}),
    "only one project": lambda d: d["projects"].pop(STUDIES), "something beside the projects": lambda d: d.update(x=1)}


@pytest.mark.parametrize("name", WRONG_SETTINGS)
def test_settings_that_arent_right(tmp_path, name):
    with pytest.raises((ValueError, cost.Refused)):
        settings(tmp_path, WRONG_SETTINGS[name])


def test_the_settings_name_their_decision():
    """The numbers are decided, so no text calls one proposed, and the two that the plan doesn't have say where they were decided."""
    found = json.loads((ROOT / "services/coordinator/settings.json").read_text(encoding="utf-8"))
    assert "propos" not in json.dumps(found).lower()
    for name in ("allowance", "contingency"):
        assert "decided on 1 Jan 2027 (owner inbox #90)" in found["sources"][name]
    assert [(p["allowance"], p["response_hours"]) for p in found["projects"].values()] == [("90.00", 24), ("160.00", 24)]


def test_the_studies_settings(tmp_path):
    for x in ({}, {"trigger_id": 1, "tag": [], "commit": []}, {"trigger_id": "", "tag": "TAG_NAME", "commit": []}, {"trigger_id": "", "tag": [""], "commit": []}, {"trigger_id": "", "tag": [], "commit": [1]}):
        with pytest.raises(ValueError):
            settings(tmp_path, one("studies", x, STUDIES), project=STUDIES)
    known = {"trigger_id": "t-1", "tag": ["substitutions", "TAG_NAME"], "commit": ["substitutions", "COMMIT_SHA"]}
    got = settings(tmp_path, one("studies", known, STUDIES), project=STUDIES, approver=OWNER)
    assert got.studies == submission.Studies("t-1", OWNER, ("substitutions", "TAG_NAME"), ("substitutions", "COMMIT_SHA"))


def test_the_cloud_projects_settings_count(tmp_path):
    """They are taken from infra/projects/config.json, which check.py compares with the live projects."""
    def half(d):
        d["projects"][CI].update(cpu_quota=16, max_concurrent_jobs=1)
    got = settings(tmp_path, cloud=half)
    assert (got.cpu_quota, got.settings.max_concurrent_jobs, len(got.settings.runners)) == (16, 1, 2)
    with pytest.raises((ValueError, cost.Refused)):
        settings(tmp_path, cloud=lambda d: d["projects"][CI].update(cpu_quota=64))          # twice the rate, and not twice the contingency
    with pytest.raises(ValueError, match="soft delete"):
        settings(tmp_path, cloud=lambda d: d["projects"][CI]["buckets"]["strathe-checkpoints-ci"].update(soft_delete=True))


def test_what_the_deployment_gives():
    for project, address, approver in (("strathe-store", US, ""), ("", US, ""), (CI, "", ""), (CI, "http://c.example.org", ""), (CI, US + "/", ""), (CI, US + "/x", ""), (STUDIES, US, "owner"), (STUDIES, US, f"{OWNER} x")):
        with pytest.raises(ValueError) as e:
            v.load(project, address, approver)
        assert "owner" not in str(e.value) and "example" not in str(e.value)


def test_without_an_approver_every_study_is_refused():
    site = Site(STUDIES)
    site.w.change(studies=submission.Studies("t-1", v.load(STUDIES, US).studies.approver, ("substitutions", "TAG_NAME"), ("substitutions", "COMMIT_SHA")))
    site.service = v.Service(submission.Endings(site.w.c, *(Bag(),) * 3), Bag(token=site.mint), site.service.keys, site.service.timer, lambda: site.w.now, site.log)
    status, a = site.submit()
    assert status == 422 and "the approver's account isn't set" in a["reasons"][0] and site.w.batch.made == []


# ---------------------------------------------------------------- the start

def environment(**changes):
    return {"PORT": "0", "STRATHE_PROJECT": CI, "STRATHE_ADDRESS": US, "STRATHE_BILLING_TABLE": "x", **changes}


def test_it_doesnt_start_with_a_wrong_setting(capsys):
    def never(*_):
        raise AssertionError("connected")
    for changes in ({"STRATHE_PROJECT": "x"}, {"STRATHE_ADDRESS": ""}, {"PORT": ""}, {"PORT": "a"}, {"STRATHE_PROJECT": STUDIES, "STRATHE_APPROVER": "secret-name"}):
        assert v.main(environment(**changes), never) == 1
        line = json.loads(capsys.readouterr().out)
        assert line["severity"] == "ERROR" and "secret-name" not in line["message"]
    assert v.main(environment(), lambda *_: exec("raise error", {"error": KeyError("secret-name")})) == 1
    assert "secret-name" not in capsys.readouterr().out


def test_the_first_start():
    site = Site()
    store = site.w.store
    kept = dict(store.docs)
    store.docs.clear()
    site.service.open_budget()
    assert store.docs == kept                           # the same documents as rs.open_budget() makes
    site.service.open_budget()
    assert store.docs == kept
    store.docs["budget/current"]["committed"] = "7.00"
    site.service.open_budget()
    assert store.docs["budget/current"]["committed"] == "7.00"
    del store.docs["budget/current"]
    store.docs["reservations/x"] = {}
    with pytest.raises(rs.Broken):                      # else what is committed would be forgotten
        site.service.open_budget()
    assert "budget/current" not in store.docs


def test_two_first_starts_at_once(monkeypatch):
    site = Site()
    site.w.store.docs.clear()
    opened = rs.open_budget

    def after_another(store):
        opened(store)
        opened(store)
    monkeypatch.setattr(rs, "open_budget", after_another)
    site.service.open_budget()
    assert site.w.store.docs["budget/current"]["committed"] == "0.00"


PROGRAM = """
import signal, sys, threading, types
sys.path[:0] = [{root!r}]
from services.coordinator import service as v
slow, begun = threading.Event(), threading.Event()
class S(v.Service):
    def open_budget(self): print("opened", flush=True)
    def _answer(self, *_):
        begun.set(); slow.wait(10); return 200, {{}}
def connect(config, table, clock):
    assert table == "x" and clock().tzinfo
    return S(types.SimpleNamespace(c=types.SimpleNamespace(settings=config.settings)), None, None, config.timer, clock)
serve = v.server
def server(service, port):
    web = serve(service, port)
    print(web.server_address[0], web.server_address[1], flush=True)
    def stop():
        begun.wait(10); signal.raise_signal(signal.SIGTERM) if sys.platform != "win32" else web.shutdown(); slow.set()
    threading.Thread(target=stop, daemon=True).start()
    return web
v.server = server
sys.exit(v.main({environ!r}, connect))
"""


def test_it_starts_and_stops_as_a_program():
    """In a process of its own: it listens on every address of the machine, and a request under way at SIGTERM still gets its answer. On
    Windows, which has no such signal, the same is started directly."""
    p = subprocess.Popen([sys.executable, "-c", PROGRAM.format(root=str(ROOT), environ=environment())], stdout=subprocess.PIPE, text=True, cwd=ROOT)
    assert p.stdout
    try:
        assert p.stdout.readline() == "opened\n"
        host, port = p.stdout.readline().split()
        assert host == "0.0.0.0"
        assert over_http(int(port), "POST", "/finalize", {})[0] == 200
        out, _ = p.communicate(timeout=20)
        assert p.returncode == 0
        lines = [json.loads(x) for x in out.splitlines()]
        assert lines == [{"severity": "INFO", "message": "the coordinator answers", "project": CI, "studies": None}, {"severity": "INFO", "message": "/finalize: 200"}]
    finally:
        p.kill()


def test_the_signal(monkeypatch):
    """main() sets a handler for SIGTERM that ends the service."""
    done = threading.Event()
    set_: dict = {}
    monkeypatch.setattr(signal, "signal", lambda n, f: set_.update({n: f}))
    monkeypatch.setattr(v, "server", lambda service, port: Bag(shutdown=done.set, serve_forever=lambda: set_[signal.SIGTERM](15, None), server_close=lambda: None))
    assert v.main(environment(), lambda *_: Bag(open_budget=lambda: None)) == 0 and done.wait(5)


def test_the_real_services_are_connected(monkeypatch):
    """What connect() gives to each client. Their modules come with T0-11W to T0-11Y; sts.py and billing.py are here."""
    made: dict = {}

    def fake(module, *names):
        m: Any = types.ModuleType(f"services.cloud.{module}")
        for name in names:
            setattr(m, name, lambda *a, name=name: made.setdefault(name, a) and Bag(name=name, asks=a[0]))
        monkeypatch.setitem(sys.modules, m.__name__, m)
    for module, *names in (("call", "caller", "fetcher"), ("firestore", "Store"), ("batch", "Batch", "Tasks"), ("bucket", "Bucket"), ("github", "GitHub"), ("registry", "Registry"), ("builds", "Builds"), ("logs", "Logs", "reserved_at")):
        fake(module, *names)
    config, clock = v.load(CI, US), lambda: START
    s = v.connect(config, "strathe-ci.billing.gcp_billing_export_v1_000000_AAAAAA_FFFFFF", clock)
    assert made["fetcher"] == (MIN,) and made["Bucket"][1].name == made["Registry"][0].name == "fetcher"
    assert standins.IMAGE.startswith(made["Registry"][1] + "@")
    assert made["caller"] == (MIN,)                     # each request ends within Settings.request_timeout
    c = s.c
    assert [x.name for x in (c.store, c.batch, c.bucket, c.github, c.registry, c.builds, s.e.logs, s.e.tasks)] == ["Store", "Batch", "Bucket", "GitHub", "Registry", "Builds", "Logs", "Tasks"]
    assert (c.settings, c.prices, c.keep, c.l_watch_s, c.cpu_quota, c.clock, c.studies) == (config.settings, config.prices, config.keep, 1800, 32, clock, submission.Studies())
    assert made["Batch"][1:] == made["Tasks"][1:] == (CI, "us-central1") and made["Logs"][1:5] == (CI, "global", "_Default", "strathe-batch") and made["Logs"][5].name == "reserved_at" and made["reserved_at"] == (c.store,) and made["Store"][1:] == (CI,) and made["Builds"][1:] == (CI, "us-central1")
    assert type(s.e.billing).__module__ == "services.cloud.billing" and type(s.google).__module__ == "services.cloud.sts" and s.timer == config.timer


# ---------------------------------------------------------------- what the modules say

def test_the_texts_that_mean_ask_again():
    """As submission.py and tokens.py write them. If either changes its words, a failed lookup would become a refusal."""
    with pytest.raises(cost.Refused) as e:
        submission._look("the data-rights record x", lambda: exec("raise error", {"error": Transient("x")}))
    assert v.AGAIN.fullmatch(str(e.value))
    with pytest.raises(cost.Refused) as e:
        submission._look("the build", lambda: exec("raise error", {"error": GoogleRefused("x")}))
    assert str(e.value) == "the build: the lookup failed (Refused)" and not v.AGAIN.fullmatch(str(e.value))
    assert v.AGAIN.fullmatch("token: Google gave none (Refused)")               # there it is our right that is missing, and the job goes on
    for no in ("the build: it isn't approved", "x: y: the lookup failed (A)", "the lookup failed (A)", "the job: the lookup failed (A) and more", "token: Google gave none"):
        assert not v.AGAIN.fullmatch(no), no


def test_the_source_names_no_secret():
    text = SOURCE + (ROOT / "services/coordinator/settings.json").read_text(encoding="utf-8")
    assert not re.search(r"[\w.+-]+@(gmail|googlemail|outlook|icloud|proton)", text) and not re.search(r"[0-9A-F]{6}-[0-9A-F]{6}-[0-9A-F]{6}", text)


# ---------------------------------------------------------------- each rule broken on purpose

def tmp(test, *args):
    import tempfile

    def run():
        with tempfile.TemporaryDirectory() as d:
            test(Path(d), *args)
    return run


def patched(test):
    def run():
        with pytest.MonkeyPatch.context() as m:
            test(m)
    return run


def W(*names): return [lambda n=n: test_a_token_that_isnt_for_us(n) for n in names]
def X(*names): return [tmp(test_settings_that_arent_right, n) for n in names]
def E(error, status): return [lambda: test_an_error_that_nobody_expected(error, status)]


forgeries, who_ci, who_studies = test_a_signature_that_isnt_googles, (lambda: test_who_may_call_what(CI)), (lambda: test_who_may_call_what(STUDIES))
unread, removed, keys = test_requests_that_cant_be_read, test_the_signature_that_cloud_run_takes_off, test_how_often_google_is_asked_for_its_keys
passes, slow = patched(test_a_failure_that_passes), patched(test_a_caller_that_stops_sending)
no_start, as_it_is = (lambda: [Site(), None][1]), tmp(test_the_settings_as_they_are)

BREAKS: list = [
    # who calls
    ('if h.get("alg") != "RS256" or not isinstance(h.get("kid"), str):', 'if not isinstance(h.get("kid"), str):', [forgeries]),
    ('or not isinstance(h.get("kid"), str):', 'or h.get("kid") is None:', [forgeries]),
    ("if key is None or not signed(", "if key is None or signed(", [forgeries]),
    ('if key is None or not signed(*key, f"{head}.{body}".encode("ascii"), signature):', "if key is None:", [forgeries]),
    ('f"{head}.{body}".encode("ascii"), signature)', 'f"{head}".encode("ascii"), signature)', [test_a_job_in_ci]),
    ("if len(signature) != size or s >= n:", "if s >= n:", [forgeries]),
    ("if len(signature) != size or s >= n:", "if len(signature) not in (size, size + 1):", [forgeries]),
    ('b"\\x00\\x01" + b"\\xff" *', 'b"\\x00\\x02" + b"\\xff" *', [forgeries]),
    ('if base64.urlsafe_b64encode(data).rstrip(b"=").decode() != text:', "if False:", [forgeries]),
    ("if not (removed and end == REMOVED):", "if not end == REMOVED:", [removed]),
    ("if not (removed and end == REMOVED):", "if not removed:", [removed]),
    ("if not (removed and end == REMOVED):", "if True:", [removed]),
    ("removed=names is None)", "removed=True)", [removed]),
    ('if claims.get("iss") != tokens.ISSUER or claims.get("aud") != audience:', 'if claims.get("aud") != audience:', W("another issuer", "no issuer")),
    (' or claims.get("aud") != audience:', ":", W("another audience", "no audience")),
    ('claims.get("aud") != audience:', 'audience not in (claims.get("aud") or ()):', W("a list of audiences", "this address with a path")),
    ("<= at < claims[\"exp\"]:", "<= at <= claims[\"exp\"]:", W("expired")),
    ("<= at < claims[\"exp\"]:", "<= at < claims[\"exp\"] - 1:", [test_the_last_second_of_a_token]),
    ('not claims["iat"] - CLOCKS <= at < claims["exp"]:', 'not at < claims["exp"]:', W("from the future")),
    ("CLOCKS = 60 ", "CLOCKS = 59 ", [test_the_last_second_of_a_token]),
    ('type(claims.get("exp")) is not int or ', "", W("an expiry as text", "no expiry")),
    ('type(claims.get("iat")) is not int or ', "", W("no time of issue")),
    ('if claims.get("email_verified") is not True or ', "if ", W("an unverified address", "no word on that")),
    ('claims.get("email_verified") is not True', 'not claims.get("email_verified")', W("verified as text")),
    (' or not isinstance(claims.get("email"), str):', ":", W("no account", "a list of accounts")),
    ('if claims["email"] not in accounts:', "if False:", [who_ci, who_studies]),
    ("frozenset({f\"{SUBMITTERS[project]}@{project}.iam.gserviceaccount.com\"})", "frozenset({f\"{SUBMITTERS[project]}@{project}.iam.gserviceaccount.com\", self.timer})", [who_ci]),
    ("(frozenset(self.c.settings.runners), self.token,", "(frozenset(self.c.settings.runners) | submitter, self.token,", [who_ci]),
    ("(frozenset({self.timer}), self.finalize, None)", "(submitter | {self.timer}, self.finalize, None)", [who_studies]),
    ("if project == validate.CI else {\"/study\"", "if project else {\"/study\"", [who_studies]),
    ("if (found := self.addresses().get(path)) is None:", "if (found := self.addresses().get(path.split('?')[0].rstrip('/'))) is None:", [test_no_other_address]),
    ('known = path if path in self.addresses() else "another address"', "known = path", [test_no_other_address]),
    ('        if method != "POST":\n            raise Stop(405, "this address takes POST only")\n', "", [test_only_post]),
    ("self.requestline.split()[1]", "self.path", [test_no_other_address]),
    ("headers[0] if len(headers) == 1 else None", "headers[0] if headers else None", [test_two_headers]),
    ('self.headers.get_all("Authorization", [])', 'self.headers.get_all("X-Serverless-Authorization", []) or self.headers.get_all("Authorization", [])', [test_two_headers]),
    # the keys
    ("if fresh and kid in self._keys:", "if kid in self._keys:", [keys]),
    ("KEYS_FOR = 3600.0", "KEYS_FOR = 30.0", [keys]),
    ("now < self._tried + KEYS_AGAIN:", "False:", [keys]),
    ("                if fresh:\n                    return None\n", "                return None\n", [keys]),
    ("            self._tried = now\n", "", [keys]),
    ("            except Exception as e:\n                raise Stop(503, f\"Google's keys", "            except ValueError as e:\n                raise Stop(503, f\"Google's keys", [keys]),
    ('if (k.get("kty"), k.get("alg"), k.get("use")) == ("RSA", "RS256", "sig"):', "if True:", [test_keys_that_arent_right]),
    ("if n.bit_length() >= 2048 and e % 2 and e > 1:", "if e % 2 and e > 1:", [test_keys_that_arent_right]),
    ("if n.bit_length() >= 2048 and e % 2 and e > 1:", "if n.bit_length() >= 2048 and e > 1:", [test_keys_that_arent_right]),
    ("if n.bit_length() >= 2048 and e % 2 and e > 1:", "if n.bit_length() >= 2048 and e % 2:", [test_keys_that_arent_right]),
    ("        if not out:\n            raise ValueError\n", "", [test_keys_that_arent_right]),
    # the body
    ("        if set(asked) != names:\n            raise Stop(400, f\"the body needs exactly {', '.join(sorted(names))}\")\n", "        asked = {x: asked.get(x) for x in names}\n", [lambda: test_a_body_of_another_form("/submit")]),
    ('raise Stop(400, "the body isn\'t a JSON object") from None', "asked = {}", [lambda: test_a_body_of_another_form("/token"), unread]),
    ('re.fullmatch(r"jobs/[A-Za-z0-9_-]+\\.yaml", path)', 're.match(r"jobs/", path)', [test_the_path_and_the_build_are_well_formed]),
    ('re.fullmatch(r"[A-Za-z0-9-]{1,64}", t1_build)', "True", [test_the_path_and_the_build_are_well_formed]),
    ('if isinstance(reservation_id, str) and re.fullmatch(r"[0-9a-f]{32}", reservation_id):', "if True:", [test_a_runner_without_the_lease, test_what_isnt_a_value_of_the_right_kind]),
    ("if len(lengths) != 1 or ", "if not lengths or ", [unread]),
    (' or self.headers.get("Transfer-Encoding") is not None', "", [unread]),
    ('not re.fullmatch(r"[0-9]{1,18}", lengths[0]):', "False:", [unread]),
    ("if (n := int(lengths[0])) > BODY:", "if (n := int(lengths[0])) > 2 * BODY:", [unread]),
    ("        if len(data) < n:\n            raise Stop(400, \"the body is shorter than its Content-Length\")\n", "        if len(data) < n:\n            data = b'{}'\n", [unread]),
    ("self.rfile.read(min(self.left, BODY))", "pass", [test_a_large_body_doesnt_lose_the_answer]),
    ("            self.left = 0\n", "", [slow]),
    ("    timeout = READ\n", "    @property\n    def timeout(self): return None\n", [slow]),
    ("    def send_error(self,", "    def another(self,", [unread]),
    ("self.request_version = self.protocol_version", "pass", [test_an_error_before_the_first_line_is_read]),
    ('return status, {"service": SERVICE, **body}', "return status, body", [test_a_job_in_ci]),
    # what is answered
    ("status = 503 if any(AGAIN.fullmatch(x) for x in o.reasons) else 422", "status = 422", [lambda: test_a_lookup_that_fails_is_no_refusal(CI)]),
    ("status = 503 if any(AGAIN.fullmatch(x) for x in o.reasons) else 422", "status = 503", [test_a_refused_job]),
    ("status = 503 if o.state in (rs.RESERVED, rs.RECOVERING) else 200", "status = 200", [test_batchs_answer_is_lost]),
    ("raise Stop(503 if AGAIN.fullmatch(str(why)) else 403, str(why)) from None", "raise Stop(403, str(why)) from None", [test_google_gives_no_token]),
    ("raise Stop(503 if AGAIN.fullmatch(str(why)) else 403, str(why)) from None", "raise Stop(503, str(why)) from None", [test_a_runner_without_the_lease]),
    ('if r is not None and r["runner"] == claims["email"]:', "if r is not None:", [test_a_runner_without_the_lease]),
    ("except (Transient, rs.Contention, rs.Unavailable) as e:", "except (rs.Contention, rs.Unavailable) as e:", E(Transient, 503)),
    ("except (Transient, rs.Contention, rs.Unavailable) as e:", "except (Transient, rs.Unavailable) as e:", E(rs.Contention, 503)),
    ("except (Transient, rs.Contention, rs.Unavailable) as e:", "except (Transient, rs.Contention) as e:", E(rs.Unavailable, 503)),
    ('[f"the coordinator failed ({type(e).__name__})"]', '[f"the coordinator failed ({type(e).__name__}: {e})"]', E(KeyError, 500)),
    ('[f"Google doesn\'t answer ({type(e).__name__}); ask again"]', '[f"Google doesn\'t answer ({type(e).__name__}: {e}); ask again"]', E(Transient, 503)),
    ('k in ("state", "reservation_id", "reasons", "jobs")', "True", [lambda: test_a_token(CI)]),
    ('"token": t.value, "expires": t.expires.isoformat()', '"token": t.value, "expires": t.expires.timestamp()', [patched(test_the_task_takes_our_answer)]),
    ('validate.REGISTRY + "strathe"', 'validate.REGISTRY + "strathe-t1"', [patched(test_the_real_services_are_connected)]),
    (r"(?!Refused\))", "", [test_the_texts_that_mean_ask_again, lambda: test_a_clear_no_isnt_a_failed_lookup(CI, GoogleRefused)]),
    # the timer
    ("        if names is None:                               # whatever else came with it isn't looked at\n            return act()\n", "        if names is None:\n            _object(read())\n            return act()\n",
     [removed]),
    ('look = {x: v for x, v in out.items() if any(sign in v for sign in LOOK)}', "look: dict = {}", [test_what_a_person_must_see_at_once]),
    ('LOOK = ("a person must look at it", "the bound is wrong")', 'LOOK = ("a person must look at it",)', [test_what_a_person_must_see_at_once]),
    ('LOOK = ("a person must look at it", "the bound is wrong")', 'LOOK = ("the bound is wrong",)', [test_what_a_person_must_see_at_once]),
    ("        if late := self._failing(out):", "        if late := {}:", [test_a_step_that_keeps_failing]),
    ("FAILS_FOR = dt.timedelta(hours=1)", "FAILS_FOR = dt.timedelta(hours=2)", [test_a_step_that_keeps_failing]),
    ("FAILS_FOR = dt.timedelta(hours=1)", "FAILS_FOR = dt.timedelta(minutes=55)", [test_a_step_that_keeps_failing]),
    ("before.get(x, now.isoformat())", "now.isoformat()", [test_a_step_that_keeps_failing]),
    ("            if since != before:\n                tx.set(FAILING, {\"since\": since})\n", "            if set(since) - set(before):\n                tx.set(FAILING, {\"since\": since})\n", [test_a_step_that_keeps_failing, passes]),
    (' or v == "busy" and x in before}', "}", [passes]),
    (' or v == "busy" and x in before}', ' or v == "busy"}', [passes]),
    ('        if late := self._failing(out):\n', '        self._failing(out)\n        if look:\n            self.log("ERROR", "x", what=look)\n        if late := self._failing(out):\n', [test_what_a_person_must_see_at_once]),
    ('        if look:                                        # before anything else can fail\n', "        self._failing(out)\n        if look:\n", [patched(test_the_alert_comes_before_what_can_fail)]),
    # the settings
    ("> TRIAL_USD:", "> 2 * TRIAL_USD:", X("above the trial's allowance", "the other project's too")),
    ("if set(d) != names", "if not set(d) >= names", []),
    ("    if cost.money(s[\"contingency\"], \"contingency\") < cost.money(least):\n", "    if False:\n", X("too little held back", "a longer response than is held back")),
    ("    if cost.money(s[\"allowance\"]) <= cost.money(s[\"contingency\"]) + cost.money(s[\"overhead\"]):\n", "    if False:\n", X("nothing left for a job")),
    ("    if type(x) is not int or x < least:\n", "    if x < least:\n", X("a truth value")),
    ('    cost.money(s["approval_threshold"], "approval_threshold")\n', "", X("a threshold that isn't one")),
    ('NUMBERS | ({"studies"} if name == validate.STUDIES else set())', '{*s}', X("one field more", "one field less in the other project")),
    ('["soft_delete"] is not False:', '["soft_delete"] is None:', [tmp(test_the_cloud_projects_settings_count)]),
    ('for kind in ("boot", "new")]', 'for kind in ("boot",)]', X("too little held back")),
    ("max(cost.r_max(", "min(cost.r_max(", X("too little held back")),
    ("range(1, 2 * slots + 1)", "range(1, 2 * slots + 2)", [as_it_is]),
    ('cost.l_watch(s["cancellations_seconds"])', "cost.l_watch([])", X("a cancellation of 0 seconds")),
    ("all(isinstance(y, str) and y for y in x[k])", "True", [tmp(test_the_studies_settings)]),
    ('    if approver and not re.fullmatch(', "    if False and not re.fullmatch(", [test_what_the_deployment_gives]),
    ('    if not re.fullmatch(r"https://[a-z0-9-]+(\\.[a-z0-9-]+)+", address):', "    if not address:", [test_what_the_deployment_gives]),
    ("    if project not in SUBMITTERS:", "    if not project:", []),
    ('submission.Studies(x["trigger_id"], approver,', 'submission.Studies(x["trigger_id"], approver or "nobody@example.org",', [test_without_an_approver_every_study_is_refused]),
    # the start
    ("        if budget is None and any_reservation:\n", "        if False:\n", [test_the_first_start]),
    ("        if budget is None:\n", "        if True:\n", []),
    ("            except rs.Broken:                           # another instance was faster\n", "            except KeyError:\n", [patched(test_two_first_starts_at_once)]),
    ('host: str = "0.0.0.0"', 'host: str = "127.0.0.1"', []),
    ("    daemon_threads = False ", "    daemon_threads = True ", []),
    ("signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=web.shutdown).start())", "pass", [patched(test_the_signal)]),
    ("threading.Thread(target=web.shutdown).start()", "None", [patched(test_the_signal)]),
    ("(s.request_timeout) for x in", "(2 * s.request_timeout) for x in", [patched(test_the_real_services_are_connected)]),
]
BREAKS = [b for b in BREAKS if b[2]]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, tests = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in service.py {SOURCE.count(old)} times"
    for t in tests:
        t()                                             # passes on the real code
    monkeypatch.setitem(globals(), "v", module(SOURCE.replace(old, new)))
    for t in tests:
        try:
            t()
        except NameError:                               # the break itself is wrong, so it shows nothing
            raise
        except (Exception, pytest.fail.Exception):
            return
    pytest.fail(f"nothing notices {new!r} for {old!r}")
