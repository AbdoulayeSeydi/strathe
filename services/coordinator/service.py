"""The coordinator as a web service on Cloud Run (plan section 2c, A-055, A-103): who may ask for what, and nothing else. What is done then is in
submission.py and tokens.py.

    python -m services.coordinator.service          in T1's own image, once in each compute project

    address         caller, and nobody else                 what it does                        project
    POST /submit    sa-ci-submit                            submission.submit_ci()              strathe-ci
    POST /study     sa-studies-submit                       submission.submit_study()           strathe-studies
    POST /token     the runner account leased to the job,   tokens.answer()                     both
                    from a VM of the project
    POST /finalize  sa-coordinator-timer                    submission.tick(), without input    both

    body            {"definition": {...}, "path": "jobs/NAME.yaml", "t1_build": "..."} | {"build_id": "..."} | {"reservation_id": "..."} | none

**Every answer is a JSON object with "service": "strathe-coordinator"** (T0-10B), also for an unknown address, a request that can't be read and an error.

    200     done. /submit and /study: "state", "reservation_id", "reasons". To ask for the same job again is safe and tells its state
    400     the body isn't what this address wants
    401     no identity token, or one that isn't valid for us          403     a valid one of somebody else, or a runner without a live lease
    404     no such address in this project                             405, 411, 413    not POST; without a length; too long
    422     the job is refused, with every reason
    503     nobody knows yet: Google or GitHub failed, or Batch's answer was lost. **Ask again.** A task doesn't end for good over it
    500     something of ours is broken. The answer and the log name only the type of the error

**The caller** is known by Google's signature on its identity token, its audience, which is this service's address, and its account. Cloud Run checks
the right to call before that, and this doesn't rely on it, with one exception. Google's page says that Cloud Run takes the signature off a token
in X-Serverless-Authorization before it passes it on, so a runner and a submitter send theirs in Authorization as well. Cloud Scheduler can send
only one. Another page of Google's shows the text SIGNATURE_REMOVED_BY_GOOGLE in the place of a signature, and none says when that happens to
Authorization. **So /finalize, and no other address, also takes a token with exactly that text for a signature.** Everything else in it is checked.
Cloud Run has checked that token, because only the timer's account may call. If that right were ever given to everybody, a stranger could wake the
coordinator, which takes no input and does each step once.

**/submit** gets the path and T1's build as well as the definition. Nothing depends on the two: the coordinator finds the file and the report itself.

**A person hears of it** by one line in the log with severity ERROR and "alert": "strathe-coordinator", which the owner's alert has to look for
(T0-11Z): at once if the daily check or a cost above W says so, and if a step has failed for the same job for FAILS_FOR.

**The first start** makes the budget document, only if there is no reservation either.

Pages, read on 30 Dec 2026: https://docs.cloud.google.com/run/docs/container-contract (PORT, 0.0.0.0, SIGTERM 10 seconds before the end),
.../run/docs/authenticating/service-to-service (the two headers, the audience), .../run/docs/troubleshooting (the text for a removed signature),
.../scheduler/docs/reference/rest/v1/projects.locations.jobs (one Authorization header; 200 to 299 is a success),
https://accounts.google.com/.well-known/openid-configuration (the issuer, RS256, where the keys are), https://www.googleapis.com/oauth2/v3/certs (two
keys then, 2048 bits). RS256: RFC 7518, section 3.3, and RFC 8017, section 8.2.2.
Only the deployed service can show: with which signature the timer's token arrives; that status.url is the audience that it has (infra/projects/
common.py gives the timer that one, so STRATHE_ADDRESS must be the same); how long a call of the timer takes with real jobs."""
from __future__ import annotations

import base64
import binascii
import dataclasses
import datetime as dt
import hashlib
import hmac
import importlib
import json
import os
import re
import signal
import sys
import threading
import time
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Mapping

from jobs.schema import validate
from services.coordinator import cost, submission, tokens
from services.coordinator import reservations as rs
from services.coordinator.cost import Refused
from services.task.storage import Transient

ROOT = Path(__file__).resolve().parents[2]
SERVICE = "strathe-coordinator"
KEYS = "https://www.googleapis.com/oauth2/v3/certs"
KEYS_FOR = 3600.0                           # seconds; our choice. Google's page on the keys says to keep them, and not for how long
KEYS_AGAIN = 60.0                           # seconds between two looks for a key that isn't known, so that made-up tokens can't make us ask Google
CLOCKS = 60                                 # seconds by which Google's clock may be ahead of ours; the same as for a VM in tokens.py
REMOVED = "SIGNATURE_REMOVED_BY_GOOGLE"
SHA256_INFO = bytes.fromhex("3031300d060960864801650304020105000420")       # RFC 8017, section 9.2, note 1
TRIAL_USD = Fraction(250)                   # decision #17: the allowance of the whole trial
BODY = 1 << 20                              # bytes; our choice. The largest that is right is a definition
READ = 30                                   # seconds that a caller may take for each step of sending its request; our choice
IMAGES = validate.REGISTRY + "strathe"          # the only image that T1 builds (cloudbuild.yaml); validate.py refuses other registries
FAILS_FOR = dt.timedelta(hours=1)           # our choice: 12 calls of the timer. A shorter failure is Google's, and passes
FAILING = "service/failing"                 # {"since": {job_id or "bill": when its first failure in a row was}}
LOOK = ("a person must look at it", "the bound is wrong")                   # as submission.tick() says it
# As submission._look() and tokens.answer() say it: a lookup failed, so nobody knows whether the job is right. A test compares them.
# (Refused) is GitHub's or Google's own clear no (services.task.gcs.Refused), such as a commit that isn't there: asking again changes nothing
AGAIN = re.compile(r"[^:]+: the lookup failed \((?!Refused\))\w+\)|token: Google gave none \(\w+\)")
SUBMITTERS = {validate.CI: "sa-ci-submit", validate.STUDIES: "sa-studies-submit"}


class Stop(Exception):
    """This request ends here, with this answer."""
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status, self.reason = status, reason


# ---------------------------------------------------------------- the settings

def _fields(d, names: set, what: str) -> dict:
    if not isinstance(d, dict) or set(d) != names:
        raise ValueError(f"{what}: needs exactly {', '.join(sorted(names))}")
    return d


def _whole(x, what: str, least: int = 1) -> int:
    if type(x) is not int or x < least:
        raise ValueError(f"{what}: a whole number of {least} or more")
    return x


@dataclasses.dataclass(frozen=True)
class Config:
    """All that a project's coordinator goes by."""
    settings: rs.Settings
    prices: cost.Prices
    keep: cost.Storage
    l_watch_s: int
    cpu_quota: int
    studies: submission.Studies
    source: str                             # the account that the jobs' tokens are made from
    timer: str
    view: dict                              # where Batch's logs are


NUMBERS = {"allowance", "contingency", "response_hours", "approval_threshold", "overhead", "explained", "given_prices", "request_seconds", "grace_seconds",
           "cancellations_seconds"}


def load(project: str, address: str, approver: str = "", root: Path = ROOT) -> Config:
    """The checked settings of this project. Raises ValueError or Refused, and names no address."""
    if project not in SUBMITTERS:
        raise ValueError("the project: there is no coordinator for it")
    if not re.fullmatch(r"https://[a-z0-9-]+(\.[a-z0-9-]+)+", address):
        raise ValueError("the service's address: it isn't https://HOST")
    if approver and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", approver):
        raise ValueError("the approver's account: it isn't an address")
    whole = _fields(validate.read_manifest((root / "services/coordinator/settings.json").read_bytes()), {"about", "sources", "projects"}, "settings.json")
    both = _fields(whole["projects"], set(SUBMITTERS), "settings.json, projects")
    for name, s in both.items():
        _fields(s, NUMBERS | ({"studies"} if name == validate.STUDIES else set()), f"settings.json, {name}")
    if sum(cost.money(s["allowance"], "allowance") for s in both.values()) > TRIAL_USD:
        raise ValueError(f"settings.json: the two allowances are more than the ${TRIAL_USD} of decision #17")
    s = both[project]
    cloud = validate.read_manifest((root / "infra/projects/config.json").read_bytes())
    here, network = cloud["projects"][project], cloud["jobs_network"]
    slots = _whole(here["max_concurrent_jobs"], "max_concurrent_jobs")
    prices = cost.load_prices((root / "jobs/prices.yaml").read_text(encoding="utf-8"))
    settings = rs.Settings(
        project, s["allowance"], s["contingency"], s["approval_threshold"], slots, dt.timedelta(seconds=_whole(s["request_seconds"], "request_seconds")),
        dt.timedelta(seconds=_whole(s["grace_seconds"], "grace_seconds")), tuple(f"sa-runner-{i:02}@{project}.iam.gserviceaccount.com" for i in range(1, 2 * slots + 1)),
        dict(s["given_prices"]), s["overhead"], s["explained"], network["name"], network["subnet"], address)
    # What must be held back while nobody answers (section 2c): the dearest approved machine with the largest disks that a job may have
    approved = validate.read_manifest((root / "jobs/schema/approved.json").read_bytes())
    sized = [[{"kind": kind, "type": disk, "size_bytes": approved["max_disk_bytes"]} for kind in ("boot", "new")] for disk in approved["min_disk_bytes"]]
    quota = _whole(here["cpu_quota"], "cpu_quota")
    least = cost.contingency(max(cost.r_max(quota, list(approved["machines"]), disks, prices) for disks in sized), _whole(s["response_hours"], "response_hours") * cost.HOUR)
    if cost.money(s["contingency"], "contingency") < cost.money(least):
        raise ValueError(f"settings.json, {project}: the contingency must be at least ${least}")
    if cost.money(s["allowance"]) <= cost.money(s["contingency"]) + cost.money(s["overhead"]):
        raise ValueError(f"settings.json, {project}: the allowance leaves nothing for a job")
    cost.money(s["approval_threshold"], "approval_threshold")
    buckets = {b: x for p in cloud["projects"].values() for b, x in p["buckets"].items()}
    if buckets[validate.limits.checkpoint_bucket("T1" if project == validate.CI else "T2")]["soft_delete"] is not False:
        raise ValueError("config.json: soft delete is on for the checkpoints, and W doesn't hold it")
    studies = submission.Studies()
    if project == validate.STUDIES:
        x = _fields(s["studies"], {"trigger_id", "tag", "commit"}, "settings.json, studies")
        if not isinstance(x["trigger_id"], str) or not all(isinstance(x[k], list) and all(isinstance(y, str) and y for y in x[k]) for k in ("tag", "commit")):
            raise ValueError("settings.json, studies: trigger_id is text, tag and commit are lists of names")
        studies = submission.Studies(x["trigger_id"], approver, tuple(x["tag"]), tuple(x["commit"]))
    (source,) = {a["makes_tokens_for"] for a in here["service_accounts"].values() if "makes_tokens_for" in a}
    return Config(settings, prices, cost.Storage(_whole(buckets[submission.LEDGER]["retention_days"], "retention_days"), 0), cost.l_watch(s["cancellations_seconds"]), quota,
                  studies, f"{source}@{project}.iam.gserviceaccount.com", f"{cloud['coordinator']['timer_account']}@{project}.iam.gserviceaccount.com", cloud["logs"])


# ---------------------------------------------------------------- who asks

def _bytes(text: str) -> bytes:
    """base64url without padding, in its one right spelling (RFC 7515, section 2)."""
    data = base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    if base64.urlsafe_b64encode(data).rstrip(b"=").decode() != text:
        raise ValueError
    return data


def _object(raw: bytes) -> dict:
    d = validate.read_manifest(raw)                     # refuses a name that is there twice
    if not isinstance(d, dict):
        raise ValueError
    return d


def signed(n: int, e: int, text: bytes, signature: bytes) -> bool:
    """RSASSA-PKCS1-v1_5 with SHA-256. The whole padded block is made and compared, so nothing in it is parsed."""
    size = (n.bit_length() + 7) // 8
    s = int.from_bytes(signature, "big")
    if len(signature) != size or s >= n:
        return False
    end = SHA256_INFO + hashlib.sha256(text).digest()
    return hmac.compare_digest(pow(s, e, n).to_bytes(size, "big"), b"\x00\x01" + b"\xff" * (size - len(end) - 3) + b"\x00" + end)


class Keys:
    """Google's public keys, by their ID. Only RSA keys for RS256 with 2048 bits or more (RFC 7518, section 3.3)."""
    def __init__(self, ask: Callable[..., Any], now: Callable[[], float] = time.monotonic):
        self._ask, self._now, self._lock = ask, now, threading.Lock()
        self._keys: dict[str, tuple[int, int]] = {}
        self._read: float | None = None
        self._tried: float | None = None

    def get(self, kid: str) -> tuple[int, int] | None:
        """None if Google has no such key. If Google can't be asked, or was asked just now, and it isn't known, Stop(503)."""
        with self._lock:
            now = self._now()
            fresh = self._read is not None and now < self._read + KEYS_FOR
            if fresh and kid in self._keys:
                return self._keys[kid]
            if self._tried is not None and now < self._tried + KEYS_AGAIN:
                if fresh:
                    return None
                raise Stop(503, "Google's keys can't be read; ask again")
            self._tried = now
            try:
                self._keys = self._parse(self._ask("GET", KEYS))
            except Exception as e:
                raise Stop(503, f"Google's keys can't be read ({type(e).__name__}); ask again") from None
            self._read = now
            return self._keys.get(kid)

    @staticmethod
    def _parse(answer) -> dict[str, tuple[int, int]]:
        out = {}
        for k in answer["keys"]:
            if (k.get("kty"), k.get("alg"), k.get("use")) == ("RSA", "RS256", "sig"):
                n, e = (int.from_bytes(_bytes(k[x]), "big") for x in ("n", "e"))
                if n.bit_length() >= 2048 and e % 2 and e > 1:
                    out[k["kid"]] = n, e
        if not out:
            raise ValueError
        return out


def identity(header: str | None, keys: Keys, audience: str, now: dt.datetime, removed: bool = False) -> dict:
    """The claims of the identity token in this Authorization header. `removed`: whether Cloud Run may have taken its signature off."""
    m = re.fullmatch(r"[Bb]earer ([\w-]+)\.([\w-]+)\.([\w-]+)", header or "", re.ASCII)
    if m is None:
        raise Stop(401, "the caller: no identity token in the Authorization header")
    head, body, end = m.groups()
    unsigned = Stop(401, "the caller: its identity token isn't signed by Google")
    try:
        h, claims = _object(_bytes(head)), _object(_bytes(body))
        if not (removed and end == REMOVED):
            if h.get("alg") != "RS256" or not isinstance(h.get("kid"), str):
                raise unsigned
            signature = _bytes(end)
            key = keys.get(h["kid"])
            if key is None or not signed(*key, f"{head}.{body}".encode("ascii"), signature):
                raise unsigned
    except (ValueError, binascii.Error):
        raise unsigned from None
    at = now.timestamp()
    if claims.get("iss") != tokens.ISSUER or claims.get("aud") != audience:
        raise Stop(401, "the caller: its identity token isn't for this service")
    if type(claims.get("exp")) is not int or type(claims.get("iat")) is not int or not claims["iat"] - CLOCKS <= at < claims["exp"]:
        raise Stop(401, "the caller: its identity token has expired, or isn't valid yet")
    if claims.get("email_verified") is not True or not isinstance(claims.get("email"), str):
        raise Stop(401, "the caller: its identity token names no account")
    return claims


# ---------------------------------------------------------------- what is done

def say(severity: str, message: str, **more) -> None:
    """One line for Cloud Logging. Nothing of a request, a header or an error's text goes in here."""
    print(json.dumps({"severity": severity, "message": message, **more}), flush=True)


@dataclasses.dataclass(frozen=True)
class Service:
    e: submission.Endings
    google: tokens.Google
    keys: Keys
    timer: str
    clock: Callable[[], dt.datetime]        # the coordinator's own
    log: Callable[..., None] = say

    @property
    def c(self) -> submission.Coordinator:
        return self.e.c

    def addresses(self) -> dict:
        """{path: (the accounts that may call it, what it does, the fields of its body)}. Another project's address isn't there at all."""
        project = self.c.settings.project
        submitter = frozenset({f"{SUBMITTERS[project]}@{project}.iam.gserviceaccount.com"})
        ask: dict = {"/submit": (submitter, self.submit, {"definition", "path", "t1_build"})} if project == validate.CI else {"/study": (submitter, self.study, {"build_id"})}
        return {**ask, "/token": (frozenset(self.c.settings.runners), self.token, {"reservation_id"}), "/finalize": (frozenset({self.timer}), self.finalize, None)}

    def open_budget(self) -> None:
        """Before the first job. A budget that is missing beside reservations was lost: a new one would forget what is committed."""
        budget, any_reservation = self.c.store.run(lambda tx: (tx.get(rs.BUDGET), bool(tx.list("reservations"))))
        if budget is None and any_reservation:
            raise rs.Broken("there are reservations and no budget document")
        if budget is None:
            try:
                rs.open_budget(self.c.store)
            except rs.Broken:                           # another instance was faster
                pass

    def answer(self, method: str, path: str, header: str | None, read: Callable[[], bytes]) -> tuple[int, dict]:
        """(status, body) for one request. `read` gives its body, and is asked only for a caller who may ask."""
        known = path if path in self.addresses() else "another address"
        try:
            status, body = self._answer(method, path, header, read)
        except Stop as e:
            status, body = e.status, {"reasons": [e.reason]}
        except (Transient, rs.Contention, rs.Unavailable) as e:
            status, body = 503, {"reasons": [f"Google doesn't answer ({type(e).__name__}); ask again"]}
        except Exception as e:                          # its text could name an address or hold a token
            status, body = 500, {"reasons": [f"the coordinator failed ({type(e).__name__})"]}
        shown = {k: v for k, v in body.items() if k in ("state", "reservation_id", "reasons", "jobs")}
        self.log("INFO" if status < 500 else "WARNING", f"{known}: {status}", **shown)
        return status, {"service": SERVICE, **body}

    def _answer(self, method: str, path: str, header: str | None, read: Callable[[], bytes]) -> tuple[int, dict]:
        if (found := self.addresses().get(path)) is None:
            raise Stop(404, "there is no such address")
        accounts, act, names = found
        if method != "POST":
            raise Stop(405, "this address takes POST only")
        claims = identity(header, self.keys, self.c.settings.address, self.clock(), removed=names is None)
        if claims["email"] not in accounts:
            raise Stop(403, "the caller: this account may not call this address")
        if names is None:                               # whatever else came with it isn't looked at
            return act()
        try:
            asked = _object(read())
        except ValueError:
            raise Stop(400, "the body isn't a JSON object") from None
        if set(asked) != names:
            raise Stop(400, f"the body needs exactly {', '.join(sorted(names))}")
        return act(claims, **asked)

    def submit(self, claims: dict, definition, path, t1_build) -> tuple[int, dict]:
        if not (isinstance(path, str) and re.fullmatch(r"jobs/[A-Za-z0-9_-]+\.yaml", path) and isinstance(t1_build, str) and re.fullmatch(r"[A-Za-z0-9-]{1,64}", t1_build)):
            raise Stop(400, "path is jobs/NAME.yaml and t1_build the ID of a build")
        return self._outcome(submission.submit_ci(self.c, definition))

    def study(self, claims: dict, build_id) -> tuple[int, dict]:
        return self._outcome(submission.submit_study(self.c, build_id))

    @staticmethod
    def _outcome(o: submission.Outcome) -> tuple[int, dict]:
        if o.state is None:
            status = 503 if any(AGAIN.fullmatch(x) for x in o.reasons) else 422
        else:
            status = 503 if o.state in (rs.RESERVED, rs.RECOVERING) else 200
        return status, {"state": o.state, "reservation_id": o.reservation_id, "reasons": list(o.reasons)}

    def token(self, claims: dict, reservation_id) -> tuple[int, dict]:
        d: dict = {}                                    # answer() refuses before it looks at this, if the lease isn't the caller's
        if isinstance(reservation_id, str) and re.fullmatch(r"[0-9a-f]{32}", reservation_id):
            r = self.c.store.run(lambda tx: tx.get(f"reservations/{reservation_id}"))
            if r is not None and r["runner"] == claims["email"]:
                d, _ = submission._definition(self.e, r)
        try:
            t = tokens.answer(self.c.store, self.google, self.c.settings, claims, self.c.settings.address, reservation_id, d, self.c.clock)
        except Refused as why:
            raise Stop(503 if AGAIN.fullmatch(str(why)) else 403, str(why)) from None
        return 200, {"token": t.value, "expires": t.expires.isoformat()}

    def finalize(self) -> tuple[int, dict]:
        out = submission.tick(self.e)
        look = {x: v for x, v in out.items() if any(sign in v for sign in LOOK)}
        if look:                                        # before anything else can fail
            self.log("ERROR", "a person must look", alert=SERVICE, what=look)
        if late := self._failing(out):
            self.log("ERROR", "a step keeps failing", alert=SERVICE, what=late)
        return 200, {"jobs": out}

    def _failing(self, out: Mapping[str, str]) -> dict:
        """{job: its answer} of those that have failed at every call for FAILS_FOR. Kept in the store, because each call can reach another instance."""
        now = self.clock()

        def change(tx):
            before = (tx.get(FAILING) or {"since": {}})["since"]
            since = {x: before.get(x, now.isoformat()) for x, v in out.items() if v.startswith("failed: ") or v == "busy" and x in before}
            if since != before:
                tx.set(FAILING, {"since": since})
            return since
        return {x: out[x] for x, at in self.c.store.run(change).items() if now >= dt.datetime.fromisoformat(at) + FAILS_FOR}


# ---------------------------------------------------------------- the web part

class Handler(BaseHTTPRequestHandler):
    """One request on each connection. The standard library's own error pages and log lines, which repeat the request, are replaced."""
    service: Service
    protocol_version = "HTTP/1.1"
    timeout = READ
    left = 0                                            # bytes of the body that nobody has read yet

    def _read(self) -> bytes:
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or self.headers.get("Transfer-Encoding") is not None or not re.fullmatch(r"[0-9]{1,18}", lengths[0]):
            raise Stop(411, "the request needs one Content-Length")
        if (n := int(lengths[0])) > BODY:
            raise Stop(413, f"the body has more than {BODY} bytes")
        try:
            self.left = 0
            data = self.rfile.read(n)
        except OSError:
            data = b""
        if len(data) < n:
            raise Stop(400, "the body is shorter than its Content-Length")
        return data

    def _any(self) -> None:
        # The address is as it was sent: the library makes //token to /token
        headers, length = self.headers.get_all("Authorization", []), self.headers.get("Content-Length", "")
        self.left = int(length) if re.fullmatch(r"[0-9]{1,18}", length) else 0
        status, body = self.service.answer(self.command, self.requestline.split()[1], headers[0] if len(headers) == 1 else None, self._read)
        try:                                            # to close with a body unread would break the connection, and our answer could be lost
            self.rfile.read(min(self.left, BODY))
        except OSError:
            pass
        self._send(status, body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = _any

    def _send(self, status: int, body: dict) -> None:
        self.close_connection = True
        data = json.dumps(body).encode("ascii")
        try:
            self.send_response_only(status)
            for name, value in (("Content-Type", "application/json"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"), ("Connection", "close")):
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
        except OSError:                                 # the caller has gone. It asks again
            pass

    def send_error(self, code, message=None, explain=None) -> None:
        """The library's answer to what it can't read, such as an unknown method."""
        self.command = getattr(self, "command", None) or ""
        self.request_version = self.protocol_version    # it is set to HTTP/0.9 until the first line is read, and that has no headers
        self._send(int(code), {"service": SERVICE, "reasons": ["the request can't be read"]})

    def log_message(self, *_) -> None:
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = False                              # server_close() waits for the requests that are being answered
    request_queue_size = 128

    def handle_error(self, *_) -> None:                 # the library prints a traceback
        say("WARNING", f"a request failed ({getattr(sys.exc_info()[0], '__name__', '')})")


def server(service: Service, port: int, host: str = "0.0.0.0") -> Server:
    return Server((host, port), type("OurHandler", (Handler,), {"service": service}))


# ---------------------------------------------------------------- the start

def connect(config: Config, table: str, clock: Callable[[], dt.datetime]) -> Service:
    """The real services. The modules of T0-11W to T0-11Y are looked up by name, because they come with their own tasks."""
    def of(module: str, name: str) -> Any:
        return getattr(importlib.import_module(f"services.cloud.{module}"), name)
    s, region = config.settings, config.prices.region
    ask, fetch = (of("call", x)(s.request_timeout) for x in ("caller", "fetcher"))
    store, logs = of("firestore", "Store")(ask, s.project), config.view
    c = submission.Coordinator(
        store, of("batch", "Batch")(ask, s.project, region), of("bucket", "Bucket")(ask, fetch), of("github", "GitHub")(ask),
        of("registry", "Registry")(fetch, IMAGES), of("builds", "Builds")(ask, s.project, region), s, config.prices, config.keep, config.l_watch_s, config.cpu_quota,
        clock, config.studies)
    e = submission.Endings(c, of("logs", "Logs")(ask, s.project, logs["location"], logs["bucket"], logs["view"], of("logs", "reserved_at")(store)),
                           of("batch", "Tasks")(ask, s.project, region),
                           of("billing", "Billing")(ask, s.project, table, region, s.request_timeout, clock))
    return Service(e, of("sts", "Google")(ask, config.source, s.request_timeout, clock), Keys(ask), config.timer, clock)


def main(environ: Mapping[str, str] = os.environ, connect: Callable[..., Service] = connect) -> int:
    """Without a right setting for everything it doesn't start, so the revision before it goes on answering."""
    try:
        port = int(environ.get("PORT", ""))
        config = load(environ.get("STRATHE_PROJECT", ""), environ.get("STRATHE_ADDRESS", ""), environ.get("STRATHE_APPROVER", ""))
        service = connect(config, environ.get("STRATHE_BILLING_TABLE", ""), lambda: dt.datetime.now(dt.timezone.utc))
        service.open_budget()
        web = server(service, port)
    except (ValueError, Refused) as e:                  # ours, without an address in it; an error of the port only repeats the port
        say("ERROR", f"the coordinator doesn't start: {e}")
        return 1
    except Exception as e:
        say("ERROR", f"the coordinator doesn't start ({type(e).__name__})")
        return 1
    # As the first process of a container it gets no default action for SIGTERM. The requests that are being answered may still end
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=web.shutdown).start())
    say("INFO", "the coordinator answers", project=config.settings.project,
        studies="refused: the approver isn't set" if config.settings.project == validate.STUDIES and not config.studies.approver else None)
    web.serve_forever()
    web.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
