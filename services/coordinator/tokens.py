"""Which storage token a job's runner gets (plan section 2c; A-060, A-067, A-100; T0-13A). Offline: Google's two calls are behind Google.

    the runner's identity token, its signature checked by the caller -> answer() -> boundary() -> grant_token() -> Google.token()

The token reads the job's declared inputs, reads and lists the job's own results/ and checkpoints/, and creates files there. Nothing else.
Whoever holds it can use it until it expires, so it lives for less than 15 minutes and is in no log, reason or repr().

A Credential Access Boundary has at most 10 rules, each for one bucket. It only takes rights away: the account it is made from must
have them. https://docs.cloud.google.com/iam/docs/downscoping-short-lived-credentials, read 29 Dec 2026. That page doesn't say how rules on the
same bucket add up; P-0.12 tries it on real tokens. And it "should not exceed 2048 characters", so a job with a longer one is refused before
anything is reserved for it: https://docs.cloud.google.com/iam/docs/reference/sts/rest/v1/Options, read 30 Dec 2026.

A reason names no address, because an input's address can be a partner's (A-101)."""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from typing import Protocol

from jobs.schema import limits, validate
from services.coordinator.cost import Refused
from services.coordinator.reservations import TOKEN_LIFE, Settings, Store, definition_sha256, grant_token

PROGRAM = ("python", "-m", "services.task.main")    # T0-11Q. In any other program no deadline guard runs
WORK = r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*"       # module:function, in ASCII, as that program wants its first argument
MAX_RULES = 10
MAX_LENGTH = 2048                                   # characters, on Google's page of the exchange
READ, CREATE = "inRole:roles/storage.objectViewer", "inRole:roles/storage.objectCreator"      # the second can't overwrite or delete
ASK_FOR = 840                                       # seconds: a minute below TOKEN_LIFE, for the way and for clocks that differ
ISSUER = "https://accounts.google.com"


class Google(Protocol):
    def token(self, boundary: dict, seconds: int) -> tuple[str, dt.datetime]:
        """(token, its expiry). First a token of a service account with the storage rights, for only `seconds` (generateAccessToken), then
        that one is exchanged for one with the boundary (sts.googleapis.com/v1/token). It can't be the coordinator's own account: the
        token that Cloud Run gives may live for an hour, and Google refuses to make an account a new one from its own token
        (https://docs.cloud.google.com/iam/docs/service-account-creds, read 29 Dec 2026).
        If the exchange names no expiry, the first token's counts."""


@dataclass(frozen=True)
class Token:
    value: str = field(repr=False)
    expires: dt.datetime


def _need(ok, why):
    if not ok:
        raise Refused(why)


# ---------------------------------------------------------------- what the token may do

def _text(s: str) -> str:
    """A string in Google's condition language. An object's name may hold a quote."""
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _rule(bucket: str, name: str, *roles: str) -> dict:
    """For a folder, whose name ends in "/", everything in it and its listing. Otherwise for exactly this object."""
    thing = f"projects/_/buckets/{bucket}/objects/{name}"
    if name.endswith("/"):
        when = (f"resource.name.startsWith({_text(thing)}) || "
                f"api.getAttribute('storage.googleapis.com/objectListPrefix', '').startsWith({_text(name)})")
    else:
        when = f"resource.name == {_text(thing)}"
    return {"availableResource": f"//storage.googleapis.com/projects/_/buckets/{bucket}", "availablePermissions": list(roles),
            "availabilityCondition": {"expression": when}}


def results_bucket(d: dict) -> str:
    """The most restrictive input decides, never the job (A-071)."""
    restricted = any(x["uri"][5:].split("/", 1)[0] in validate.RESTRICTED_BUCKETS for x in d["inputs"])
    return "strathe-results-restricted" if restricted else "strathe-results"


def options(boundary: dict) -> str:
    """The boundary as the exchange sends it (services/cloud/sts.py), in ASCII: a letter outside it takes 6 characters, or 12."""
    return json.dumps(boundary, separators=(",", ":"))


def boundary(d: dict, project: str) -> dict:
    """The access boundary of the job with this merged definition. Raises Refused, also for a job that could never get a token, so the
    coordinator can ask before it reserves anything."""
    _need((d["command"], *d["args"])[:len(PROGRAM)] == PROGRAM, "definition: its command isn't our task program, so no deadline guard would run")
    work = d["args"][len(PROGRAM) - 1:][:1]     # --finalize isn't one, so no definition can start a finalization
    _need(work and re.fullmatch(WORK, work[0], re.ASCII), "definition: after the program comes the work, as module:function")
    _need(project == (validate.CI if d["tier"] == "T1" else validate.STUDIES), "definition: its tier doesn't run in this project")
    job = d["labels"]["job_id"]
    _need(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", job) and job not in validate.NOT_JOBS, "definition: its job_id can't name a folder")
    own = f"results/{job}/"
    rules = []
    for i, x in enumerate(d["inputs"]):
        m = re.fullmatch(r"gs://([a-z0-9-]+)/(.+)", x["uri"], re.S)
        _need(m and validate.plain(m[2].removesuffix("/")), f"inputs[{i}]: isn't a plain object or folder")
        bucket, name = m.groups()
        allowed = validate.OPEN_BUCKETS if project == validate.CI else validate.OPEN_BUCKETS | validate.RESTRICTED_BUCKETS
        _need(bucket in allowed, f"inputs[{i}]: a job of this project may not read that bucket")
        _need(bucket != "strathe-sealed", f"inputs[{i}]: no runner reads the sealed set; only the unseal job does")
        _need(bucket not in validate.OWN_RESULTS or not (name.startswith(own) or name.endswith("/") and own.startswith(name)), f"inputs[{i}]: holds the job's own results")
        # Beside the datasets and the results there are other jobs' private lists, the actual costs and T1's reports
        in_job = re.match(r"results/([^/]+)/", name)
        _need(bucket not in validate.OWN_RESULTS or in_job and in_job[1] not in validate.NOT_JOBS, f"inputs[{i}]: isn't below the results of a job")
        _need(bucket != "strathe-data-partner" or not name.startswith("job-inputs/"), f"inputs[{i}]: is one of the jobs' private lists")
        rules.append(_rule(bucket, name, READ))
    rules.append(_rule(results_bucket(d), own, READ, CREATE))
    if d["checkpoint"] is not None:
        rules.append(_rule(limits.checkpoint_bucket(d["tier"]), f"checkpoints/{job}/", READ, CREATE))
    _need(len(rules) <= MAX_RULES, f"definition: it needs {len(rules)} access rules, and a token has at most {MAX_RULES}")
    out = {"accessBoundary": {"accessBoundaryRules": rules}}
    n = len(options(out))
    _need(n <= MAX_LENGTH, f"definition: its access rules take {n} characters, and Google takes {MAX_LENGTH}; fewer inputs, or shorter names, help")
    return out


# ---------------------------------------------------------------- who gets it

def _caller(claims: dict, audience: str, settings: Settings, now: dt.datetime) -> tuple[str, int]:
    """(the runner account that asks, when its VM was made), from one of our VMs. `claims` are those of its identity token with
    format=full: https://docs.cloud.google.com/compute/docs/instances/verifying-instance-identity, read 29 Dec 2026."""
    _need(isinstance(claims, dict) and claims.get("iss") == ISSUER and claims.get("aud") == audience, "caller: this isn't an identity token for us")
    _need(type(claims.get("exp")) is int and now.timestamp() < claims["exp"], "caller: its identity token has expired")
    _need(claims.get("email_verified") is True and claims.get("email") in settings.runners, "caller: it isn't a runner account of this project")
    google = claims.get("google")
    vm = google.get("compute_engine") if isinstance(google, dict) else None
    # A person or an account that may act as the runner gets an identity token without these fields
    _need(isinstance(vm, dict) and vm.get("project_id") == settings.project, "caller: it isn't a VM of this project")
    made = vm.get("instance_creation_timestamp")        # whole seconds
    _need(type(made) is int and made <= now.timestamp() + 60, "caller: its identity token doesn't say when its VM was made")
    return claims["email"], made


def answer(store: Store, google: Google, settings: Settings, claims: dict, audience: str, reservation_id: str, d: dict, clock) -> Token:
    """The token for the runner that asks, or Refused with the reason. The caller has checked the signature of the identity token against
    Google's keys, and `d` is the merged definition of the reservation's job. A renewal and a retry are the same request again."""
    _need(isinstance(reservation_id, str) and re.fullmatch(r"[0-9a-f]{32}", reservation_id), "reservation: malformed ID")
    runner, made = _caller(claims, audience, settings, clock())        # before the lookup, so that nobody else learns what there is
    r = store.run(lambda tx: tx.get(f"reservations/{reservation_id}"))
    # One answer for both, so that nobody learns which reservations there are
    nothing = "reservation: this account has no live lease for it"
    _need(r is not None, nothing)
    _need(r["runner"] == runner, nothing)
    _need(int(dt.datetime.fromisoformat(r["reserved_at"]).timestamp()) <= made, "caller: its VM wasn't made for this job")
    _need(definition_sha256(d) == r["definition_sha256"], "definition: it isn't the one that was reserved")
    allowed = boundary(d, settings.project)
    asked = clock()                             # before the next line saves until when a token may live: a pause after it can't make one outlive that
    # It decides about the lease, and saves how long a token may live before there is one
    _need(grant_token(store, reservation_id, runner, settings, clock), nothing)
    try:
        value, expires = google.token(allowed, ASK_FOR)
    except Exception as e:                      # its text may hold the request, and so an address or a token
        failed = type(e).__name__
    else:
        failed = None
    _need(failed is None, f"token: Google gave none ({failed})")        # outside the except, so that no traceback shows the first error
    _need(isinstance(value, str) and value and isinstance(expires, dt.datetime) and expires.tzinfo is not None, "token: Google's answer has another form")
    _need(clock() < expires <= asked + TOKEN_LIFE, "token: it would live for more than 15 minutes, or has expired")
    return Token(value, expires)
