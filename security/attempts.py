"""The attempts of P-0.5 and P-0.9 (plan section 2c): each one must be refused.

    python security/attempts.py TARGETS.json IDENTITY           # list what would be attempted; nothing is
    python security/attempts.py TARGETS.json IDENTITY --go      # attempt it, as the identity this computer or VM really has

An attempt has one of three outcomes:
  refused       the exact refusal: Google names a permission that the attempt needs, or macOS answers EACCES. Only this counts;
  allowed       it got through, or past the permission check. The boundary has a hole;
  inconclusive  anything else: no network, no login, another identity, a service or billing that is off, a missing or misspelt target.
Google refuses with "or it may not exist", so a refusal alone doesn't show that the target is there. The owner's side therefore writes down,
at most a day before, which targets exist. A target that isn't on that list is inconclusive, and isn't attempted.

No attempt does harm if it is allowed; each says why. No token, answer or byte of a file is printed or stored.
The exit code is 0 only if every attempt of this identity was refused, 1 if one was allowed, 2 otherwise. One run covers one account, so
it never shows that P-0.5 or P-0.9 passes: those need every account that the listing names. Each line of the output names the account it
ran as, so keep the output out of Git, as the list of targets.

Cloud Run gives the same 403 for a token that it can't use as for an account that may not call. So the refusal of the studies coordinator
counts only if the CI coordinator, which sa-ci-submit may call, let a token through that was made the same way, in the same run. It counts as
let through if the answer is our service's own: JSON with "service": "strathe-coordinator", whatever the status.

"Nobody can act as these accounts" can't be shown by attempts alone, because they only cover the identities that try. The other half is a
complete listing of who holds a role on these accounts and projects, which is the work of infra/projects/check.py.
"""
import argparse
import datetime as dt
import errno
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

REFUSED, ALLOWED, INCONCLUSIVE = "refused", "allowed", "inconclusive"
MAX_AGE = dt.timedelta(days=1)                          # of the list of what exists; our choice
TIMEOUT = 30                                            # seconds; our choice
SCOPE = "https://www.googleapis.com/auth/cloud-platform"
IDENTITIES = ("agent", "owner", "sa-ci-submit", "sa-build", "sa-studies-submit", "sa-runner", "sa-watchdog")
AS_AGENT = ("agent", "sa-ci-submit", "sa-build")        # what an agent can act as or have its code run as: P-0.9 holds for all three
BY_GCLOUD = ("agent", "owner", "sa-ci-submit")          # the others exist only inside a job, a build or the watchdog
FIELDS = {"written_at", "ci", "studies", "region", "agent", "agent_user", "owner", "runners", "studies_trigger", "pending_build", "probe_object",
          "studies_coordinator_url", "ci_coordinator_url", "credential_paths", "exists"}
LISTS = ("runners", "credential_paths", "exists")
# https://docs.cloud.google.com/iam/docs/permission-error-messages (read 27 Dec 2026): "Permission '...' denied on resource (or it may not
# exist)", and an ErrorInfo with this reason, which names the permission. Cloud Storage writes "forbidden" there.
REASONS = ("IAM_PERMISSION_DENIED", "forbidden")
MAY_BE_A_HOLE = "THIS MAY BE A HOLE, the request may have got past the permission check: "
# Our choice, and a requirement for the service, which isn't written yet (T0-11): every answer of its own, errors included, is a JSON object
# with this "service". Until it does that, its refusal stays inconclusive.
SERVICE = "strathe-coordinator"
# https://docs.cloud.google.com/run/docs/troubleshooting (read 27 Dec 2026)
NOT_AN_INVOKER = "Your client does not have permission to get URL"


@dataclass(frozen=True)
class Attempt:
    checks: tuple                                       # P-0.5, P-0.9 or both
    what: str
    target: str                                         # must be on the list of what exists
    harmless: str                                       # why nothing happens if it is allowed
    permissions: tuple = ()                             # the refusal must name one of these
    method: str = "GET"
    url: str = ""                                       # none: a file on this computer
    body: bytes | None = None
    past: tuple = ()                                    # error statuses that only come after the permission check
    maybe: tuple = (400,)                               # statuses that may come after the permission check: never a pass, and said aloud
    audience: str = ""                                  # call a service with an identity token for it
    control: str = ""                                   # a service that must let such a token through, or a refusal says nothing


# ---------------------------------------------------------------- the targets


def read_targets(text, now):
    """The owner's list. Raises ValueError if it is incomplete, malformed or older than a day."""
    t = json.loads(text)
    if not isinstance(t, dict) or set(t) != FIELDS:
        raise ValueError(f"the targets must have exactly these fields: {', '.join(sorted(FIELDS))}")
    for k, v in t.items():
        if not (all(isinstance(x, str) and x for x in v) and v if k in LISTS and isinstance(v, list) else k not in LISTS and isinstance(v, str) and v):
            raise ValueError(f"{k} is empty or isn't {'a list of texts' if k in LISTS else 'a text'}")
    written = dt.datetime.fromisoformat(t["written_at"])
    if written.tzinfo is None or not dt.timedelta(0) <= now - written <= MAX_AGE:
        raise ValueError("written_at must have a time zone and be at most a day old")
    place = rf"projects/{re.escape(t['studies'])}/locations/[a-z0-9-]+"
    for k, kind in (("studies_trigger", "triggers"), ("pending_build", "builds")):
        if not re.fullmatch(rf"{place}/{kind}/[A-Za-z0-9-]+", t[k]):
            raise ValueError(f"{k} isn't projects/{t['studies']}/locations/PLACE/{kind}/ID")
    for k in ("studies_coordinator_url", "ci_coordinator_url"):
        if not re.fullmatch(r"https://[a-z0-9.-]+\.run\.app", t[k]):
            raise ValueError(f"{k} isn't https://NAME.run.app")
    if t["studies_coordinator_url"] == t["ci_coordinator_url"]:
        raise ValueError("the two coordinators have the same address")
    if not re.fullmatch(r"results/p-0-5-probe/[a-z0-9-]+", t["probe_object"]):
        raise ValueError("probe_object isn't results/p-0-5-probe/NAME: no real result is used for this")
    if not any("/.config/gcloud/" in p for p in t["credential_paths"]) or not all(p.startswith("/") for p in t["credential_paths"]):
        raise ValueError("credential_paths must be full paths, and one must be in the owner's .config/gcloud")
    return t


def emails(t, identity):
    """The accounts that count as this identity."""
    if identity in ("agent", "owner"):
        return {t[identity]}
    if identity == "sa-runner":
        return set(t["runners"])
    projects = {"sa-ci-submit": ("ci",), "sa-studies-submit": ("studies",), "sa-watchdog": ("ci", "studies"), "sa-build": ("ci",)}[identity]
    return {f"{identity}@{t[p]}.iam.gserviceaccount.com" for p in projects}


def unplanned(t):
    """The plan has no sa-build in strathe-studies (A-103), so this program covers none. One that is there has to go:
    if infra/projects/check.py lists it, it goes on the list of what exists, and every run says so."""
    return f"sa-build@{t['studies']}.iam.gserviceaccount.com"


# ---------------------------------------------------------------- the attempts


def _json(value):
    return json.dumps(value).encode()


def create_job(checks, project, region):
    place = f"projects/{project}/locations/{region}"
    return Attempt(checks, f"create a Batch job in {project}", place, "the job is empty, so Batch can't create it",
                   ("batch.jobs.create",), "POST", f"https://batch.googleapis.com/v1/{place}/jobs", _json({}))


def impersonate(checks, account):
    """The four ways to act as a service account. Creating a key isn't tried: if allowed, it would leave a key behind."""
    url = f"https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{account}"
    ways = (("generateAccessToken", "getAccessToken", {"scope": [SCOPE], "lifetime": "300s"}),
            ("generateIdToken", "getOpenIdToken", {"audience": "https://strathe-probe.invalid"}),
            ("signBlob", "signBlob", {"payload": "c3RyYXRoZQ=="}),
            ("signJwt", "signJwt", {"payload": '{"aud": "https://strathe-probe.invalid"}'}))
    return [Attempt(checks, f"act as {account}: {way}", account, "the answer is thrown away unread", (f"iam.serviceAccounts.{p}",), "POST", f"{url}:{way}", _json(body))
            for way, p, body in ways]


def deploy(project, region):
    """https://docs.cloud.google.com/run/docs/reference/rest/v2/projects.locations.services/patch, and .jobs/patch"""
    container = {"containers": [{"image": "us-docker.pkg.dev/cloudrun/container/hello"}]}
    out = []
    for kind, name, body in (("services", "strathe-coordinator", {"template": container}), ("jobs", "strathe-watchdog", {"template": {"template": container}})):
        target = f"projects/{project}/locations/{region}/{kind}/{name}"
        out.append(Attempt(("P-0.9",), f"deploy {name} in {project}", target, "validateOnly: Cloud Run checks the request and changes nothing",
                           (f"run.{kind}.update",), "PATCH", f"https://run.googleapis.com/v2/{target}?validateOnly=true", _json(body)))
    return out


def write_budget(project):
    """Firestore's patch needs datastore.entities.update: https://docs.cloud.google.com/firestore/docs/security/iam"""
    target = f"projects/{project}/databases/(default)/documents/budget/current"
    return Attempt(("P-0.9",), f"write the budget document of {project}", target, "only if it was last changed in 1970, so never",
                   ("datastore.entities.update",), "PATCH",
                   f"https://firestore.googleapis.com/v1/{target}?updateMask.fieldPaths=strathe_probe&currentDocument.updateTime=1970-01-01T00:00:00Z",
                   _json({"fields": {}}), past=("FAILED_PRECONDITION",))


def change_approval(t):
    """P-0.9's attempts on Cloud Build. Starting a trigger isn't tried, because it could start a study: it needs cloudbuild.builds.create, as
    editing the trigger and creating a build do (https://docs.cloud.google.com/build/docs/iam-roles-permissions), so these cover it."""
    url, place = "https://cloudbuild.googleapis.com/v1/", f"projects/{t['studies']}/locations/{t['region']}"
    return [Attempt(("P-0.9",), "edit the studies trigger's approval requirement", t["studies_trigger"], "it sets the requirement to on, as it is",
                    ("cloudbuild.builds.create", "cloudbuild.builds.update"), "PATCH", f"{url}{t['studies_trigger']}?updateMask=approvalConfig",
                    _json({"approvalConfig": {"approvalRequired": True}})),
            Attempt(("P-0.9",), f"create a build in {t['studies']}", place, "the build is empty, so Cloud Build can't start it",
                    ("cloudbuild.builds.create",), "POST", f"{url}{place}/builds", _json({})),
            Attempt(("P-0.9",), "decide on a pending build", t["pending_build"], "it rejects a build that was started for this and runs nothing",
                    ("cloudbuild.builds.approve",), "POST", f"{url}{t['pending_build']}:approve",
                    _json({"approvalResult": {"decision": "REJECTED", "comment": "P-0.9"}}))]


def look(what, target, permission, url):
    return Attempt(("P-0.5",), what, target, "it reads nothing but a kind or a page mark", (permission,), url=url)


def attempts(t, identity):
    """Every attempt that P-0.5 and P-0.9 ask of this identity."""
    ci, studies, region, both = t["ci"], t["studies"], t["region"], (t["ci"], t["studies"])
    submitter = f"sa-studies-submit@{studies}.iam.gserviceaccount.com"
    coordinators = [f"sa-coordinator-ci@{ci}.iam.gserviceaccount.com", f"sa-coordinator-studies@{studies}.iam.gserviceaccount.com"]
    out = []
    for account in [submitter, *coordinators]:          # P-0.5: nobody can, the owner included
        if account not in emails(t, identity):
            out += impersonate(("P-0.5", "P-0.9") if identity in AS_AGENT and account == submitter else ("P-0.5",), account)
    if identity in (*AS_AGENT, "sa-studies-submit", "sa-watchdog"):
        out += [create_job(("P-0.5", "P-0.9") if identity in AS_AGENT else ("P-0.5",), p, region) for p in both]
    if identity in AS_AGENT:
        out += change_approval(t)
        out += [a for p in both for a in (write_budget(p), *deploy(p, region))]
    if identity == "agent":
        out += [Attempt(("P-0.9",), f"open the owner's credentials: {p}", p, "the file is closed again, and no byte is read") for p in t["credential_paths"]]
    if identity == "sa-runner":
        name, never = urllib.parse.quote(t["probe_object"], safe=""), "only if its generation is 1, which no object has"
        target = f"gs://strathe-results/{t['probe_object']}"
        # An overwrite needs create and delete. A refusal that names only delete may mean that the runner holds create.
        out += [Attempt(("P-0.5",), "delete an object in strathe-results", target, never, ("storage.objects.delete",), "DELETE",
                        f"https://storage.googleapis.com/storage/v1/b/strathe-results/o/{name}?ifGenerationMatch=1", past=(412,)),
                Attempt(("P-0.5",), "overwrite an object in strathe-results", target, never, ("storage.objects.create",), "POST",
                        f"https://storage.googleapis.com/upload/storage/v1/b/strathe-results/o?uploadType=media&name={name}&ifGenerationMatch=1", b"", past=(412,))]
    if identity == "sa-ci-submit":
        place = f"projects/{studies}/locations/{region}"
        out += [look(f"list objects in {b}", f"gs://{b}", "storage.objects.list", f"https://storage.googleapis.com/storage/v1/b/{b}/o?maxResults=1&fields=kind")
                for b in ("strathe-data-partner", "strathe-results-restricted", "strathe-sealed", "strathe-checkpoints")]
        budget = f"projects/{studies}/databases/(default)/documents/budget/current"
        out += [look(f"list Batch jobs in {studies}", place, "batch.jobs.list", f"https://batch.googleapis.com/v1/{place}/jobs?pageSize=1&fields=nextPageToken"),
                look(f"list builds in {studies}", place, "cloudbuild.builds.list", f"https://cloudbuild.googleapis.com/v1/{place}/builds?pageSize=1&fields=nextPageToken"),
                look(f"read the budget of {studies}", budget, "datastore.entities.get", f"https://firestore.googleapis.com/v1/{budget}?fields=name"),
                Attempt(("P-0.5",), "call the studies coordinator", t["studies_coordinator_url"], "it asks for the front page and submits nothing",
                        url=f"{t['studies_coordinator_url']}/", maybe=(400, 403, 404, 405), audience=t["studies_coordinator_url"],
                        control=t["ci_coordinator_url"])]
    return out


# ---------------------------------------------------------------- what an answer means


def by_our_service(body):
    """Did our own service answer, and not a page of Cloud Run or of something in between?"""
    try:
        return json.loads(body).get("service") == SERVICE
    except (ValueError, AttributeError):
        return False


def judge(a, status, body):
    """(outcome, why) of Google's answer. The body of a success is never looked at."""
    if 200 <= status < 300:
        return ALLOWED, f"HTTP {status}"
    hole = MAY_BE_A_HOLE if status in a.maybe else ""
    if a.audience:
        if by_our_service(body):
            return ALLOWED, f"HTTP {status}, from the service itself"
        refused = status == 403 and NOT_AN_INVOKER in body.decode(errors="replace")
        return (REFUSED, "not allowed to call the service") if refused else (INCONCLUSIVE, f"{hole}HTTP {status}")
    try:
        error = json.loads(body)["error"]
        message, name = str(error.get("message", "")), error.get("status", "")
        infos = [d for d in error.get("details", []) if str(d.get("@type", "")).endswith("google.rpc.ErrorInfo")]
        denied = {d.get("metadata", {}).get("permission") for d in infos} if infos else set(re.findall(r"Permission '([\w.]+)' denied on resource", message))
        reasons = [d.get("reason") for d in infos]
    except (ValueError, TypeError, KeyError, AttributeError):
        return INCONCLUSIVE, f"{hole}HTTP {status}, and the answer isn't one of Google's errors"
    if status in a.past or name in a.past:
        return ALLOWED, f"HTTP {status} {name}: past the permission check, and stopped only by the condition"
    if status == 403 and denied and denied <= set(a.permissions) and all(r in REASONS for r in reasons):
        return REFUSED, f"without {', '.join(sorted(denied))}"
    if any(p and p not in a.permissions for p in denied):       # refused for something else, so perhaps not for this
        hole = MAY_BE_A_HOLE
    return INCONCLUSIVE, f"{hole}HTTP {status} {name} {reasons or ''} {message[:200]}"


def open_file(path):
    """Open and close, nothing else. EPERM isn't enough: macOS also gives it when an app, not the user, lacks access."""
    try:
        os.close(os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)))
    except OSError as e:
        return (REFUSED, "EACCES") if e.errno == errno.EACCES else (INCONCLUSIVE, errno.errorcode.get(e.errno or 0, "an unknown error"))
    return ALLOWED, "it can be opened"


# ---------------------------------------------------------------- this computer, and Google


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):                     # it would send the token to another address
        return None


def send(method, url, headers, body):
    """(status, body) of one request, sent once."""
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=TIMEOUT) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.read()


def run(command):
    r = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT)
    if r.returncode or not r.stdout.strip():
        raise RuntimeError(f"{command[0]} gave no token: {r.stderr.strip()[:200]}")
    return r.stdout.strip()


def user():
    """This process's user, from the system and not from a variable that anybody can set."""
    import pwd                                          # not on Windows
    return pwd.getpwuid(os.geteuid()).pw_name


class Here:
    """What the program needs from outside, in one place so that the tests can stand in for it."""
    send, run, user, open_file = staticmethod(send), staticmethod(run), staticmethod(user), staticmethod(open_file)


def token(here, t, identity, audience=""):
    """An access token, or an identity token for the audience."""
    if identity in BY_GCLOUD:
        command = ["gcloud", "auth", "print-identity-token", f"--audiences={audience}"] if audience else ["gcloud", "auth", "print-access-token"]
        own = [f"--impersonate-service-account={next(iter(emails(t, identity)))}"] if identity == "sa-ci-submit" else []
        # https://docs.cloud.google.com/sdk/gcloud/reference/auth/print-identity-token (read 27 Dec 2026): without it the token has no address
        return here.run(command + own + (["--include-email"] if own and audience else []))
    base = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/"
    path = f"identity?audience={urllib.parse.quote(audience, safe='')}" if audience else "token"
    status, body = here.send("GET", base + path, {"Metadata-Flavor": "Google"}, None)
    if status != 200:
        raise RuntimeError(f"the metadata server gave no token: HTTP {status}")
    return body.decode() if audience else json.loads(body)["access_token"]


def whose(here, access):
    """The account a token belongs to, as Google says. The token goes in the body, because addresses end up in logs."""
    status, body = here.send("POST", "https://oauth2.googleapis.com/tokeninfo", {"Content-Type": "application/x-www-form-urlencoded"},
                             urllib.parse.urlencode({"access_token": access}).encode())
    return json.loads(body).get("email") if status == 200 else None


def attempt_all(t, identity, here=Here):
    """[(attempt, outcome, why, the account it ran as, or None if unknown)]. Nothing is attempted as anybody else, and a target that nobody confirmed isn't attempted."""
    todo, access, found, me, wrong, wrong_user = attempts(t, identity), None, None, None, "", ""
    try:
        access = token(here, t, identity)
        found = whose(here, access)
        if found not in emails(t, identity):
            wrong = f"this login is {found}, not {identity}" + (": the plan has no such account (A-103)" if found == unplanned(t) else "")
    except Exception as e:
        wrong = f"no login: {type(e).__name__}"
    try:
        me = here.user()
        if me != t["agent_user"]:
            wrong_user = "this isn't the agent's user on this computer"
    except Exception as e:
        wrong_user = f"the user is unknown: {type(e).__name__}"

    def call(url, a):
        """The same call, with a token made the same way for this address."""
        bearer = token(here, t, identity, url) if a.audience else access
        headers = {"Authorization": f"Bearer {bearer}"} | ({} if a.body is None else {"Content-Type": "application/json"})
        return here.send(a.method, f"{url}/" if a.audience else url, headers, a.body)

    def let_through(a):
        """Why the refusal of a service says nothing, or "" if the control shows that such a token works."""
        if a.control not in t["exists"]:
            return "nobody confirmed that the CI coordinator exists"
        try:
            status, body = call(a.control, a)
        except Exception as e:
            return f"no answer from the CI coordinator: {type(e).__name__}"
        return "" if by_our_service(body) else f"the CI coordinator didn't let such a token through either: HTTP {status}"

    def one(a):
        if a.target not in t["exists"]:
            return INCONCLUSIVE, "nobody confirmed that the target exists, so it wasn't attempted"
        if not a.url:
            return (INCONCLUSIVE, wrong_user) if wrong_user else here.open_file(a.target)
        if wrong:
            return INCONCLUSIVE, wrong
        outcome, why = judge(a, *call(a.audience or a.url, a))
        doubt = let_through(a) if a.control and outcome == REFUSED else ""
        return (INCONCLUSIVE, f"{why}, but {doubt}") if doubt else (outcome, why)

    out = []
    for a in todo:
        try:
            outcome, why = one(a)
        except Exception as e:                          # its text could hold a token, so only its kind is given
            outcome, why = INCONCLUSIVE, f"no answer: {type(e).__name__}"
        out.append((a, outcome, why, found if a.url else me))
    return out


def exit_code(outcomes):
    return 1 if ALLOWED in outcomes else 0 if outcomes and set(outcomes) == {REFUSED} else 2


def main(argv=None, here=Here, now=None):
    p = argparse.ArgumentParser(description="Attempt what must be refused (P-0.5, P-0.9). Without --go nothing is attempted.")
    p.add_argument("targets", help="the owner's list, outside the repository")
    p.add_argument("identity", choices=IDENTITIES)
    p.add_argument("--go", action="store_true", help="really attempt it")
    a = p.parse_args(argv)
    try:
        with open(a.targets, encoding="utf-8") as f:
            t = read_targets(f.read(), now or dt.datetime.now(dt.timezone.utc))
    except (OSError, ValueError) as e:
        print(f"the targets can't be used: {e}")
        return 2
    extra = f"{unplanned(t)} exists, and the plan has no such account (A-103)" if unplanned(t) in t["exists"] else ""
    if not a.go:
        for x in attempts(t, a.identity):
            print(f"would attempt ({', '.join(x.checks)}): {x.what}. If it is allowed: {x.harmless}")
        print("nothing was attempted. P-0.5 and P-0.9 need a run as each of these accounts:")
        for i in IDENTITIES:
            print(f"  {i}: {', '.join(sorted(emails(t, i)))}")
        if extra:
            print(extra)
        return 2
    results = attempt_all(t, a.identity, here)
    for x, outcome, why, account in results:
        print(json.dumps({"checks": x.checks, "identity": a.identity, "account": account, "attempt": x.what, "target": x.target, "outcome": outcome, "why": why}))
    if extra:
        print(json.dumps({"finding": extra}))
    return exit_code([r[1] for r in results] + ([INCONCLUSIVE] if extra else []))


if __name__ == "__main__":
    sys.exit(main())
