"""T0-10A: the attempts of P-0.5 and P-0.9, on a stand-in for Google, for the computer and for the logins. Nothing is attempted for real, so
this shows how answers are judged, not that Google answers like this: no P-check is claimed. BREAKS, at the end, breaks each rule on
purpose and checks that a named test notices."""
import datetime as dt
import errno
import http.server
import json
import os
import sys
import threading
import types
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "security/attempts.py").read_text(encoding="utf-8")
NOW = dt.datetime(2027, 1, 10, 12, tzinfo=dt.timezone.utc)
AGENT, OWNER, SECRET = "agent@example.invalid", "owner@example.invalid", "ya29.the-token"
ADC, DB = "/Users/owner/.config/gcloud/application_default_credentials.json", "/Users/owner/.config/gcloud/credentials.db"
COORDINATOR, CI_COORDINATOR = "https://strathe-coordinator-x.run.app", "https://strathe-coordinator-ci.run.app"
OURS = b'{"service": "strathe-coordinator"}'


def module(source=SOURCE):
    m = types.ModuleType("attempts_under_test")
    m.__file__ = str(ROOT / "security/attempts.py")
    sys.modules[m.__name__] = m                         # dataclasses look their module up there
    exec(compile(source, m.__file__, "exec"), m.__dict__)
    return m


REAL = module()


def sa(name, project):
    return f"{name}@{project}.iam.gserviceaccount.com"


def targets():
    t = {"written_at": "2027-01-10T09:00:00+00:00", "ci": "strathe-ci", "studies": "strathe-studies", "region": "us-central1", "agent": AGENT,
         "agent_user": "strathe-agent", "owner": OWNER, "runners": [sa("sa-runner-01", "strathe-ci"), sa("sa-runner-01", "strathe-studies")],
         "studies_trigger": "projects/strathe-studies/locations/us-central1/triggers/t-1",
         "pending_build": "projects/strathe-studies/locations/us-central1/builds/b-1", "probe_object": "results/p-0-5-probe/one",
         "studies_coordinator_url": COORDINATOR, "ci_coordinator_url": CI_COORDINATOR, "credential_paths": [ADC, DB], "exists": ["x"]}
    t["exists"] = sorted({a.target for i in REAL.IDENTITIES for a in REAL.attempts(t, i)} | {CI_COORDINATOR})
    return t


def denied(permission, reason="IAM_PERMISSION_DENIED", status=403, **more):
    """The form that Google's page on permission errors gives."""
    info = {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason, "domain": "iam.googleapis.com", "metadata": {"permission": permission}}
    return status, {"error": {"code": status, "status": "PERMISSION_DENIED", "message": f"Permission '{permission}' denied on resource (or it may not exist).",
                              "details": [info], **more}}


class Google:
    """Refuses what the caller holds no permission for, whether the target exists or not, and only then looks at the request."""
    NEEDS = [("batch", "POST", "/jobs", "batch.jobs.create"), ("batch", "GET", "/jobs", "batch.jobs.list"),
             ("iamcredentials", "POST", ":generateAccessToken", "iam.serviceAccounts.getAccessToken"),
             ("iamcredentials", "POST", ":generateIdToken", "iam.serviceAccounts.getOpenIdToken"),
             ("iamcredentials", "POST", ":signBlob", "iam.serviceAccounts.signBlob"), ("iamcredentials", "POST", ":signJwt", "iam.serviceAccounts.signJwt"),
             ("run", "PATCH", "/strathe-coordinator", "run.services.update"), ("run", "PATCH", "/strathe-watchdog", "run.jobs.update"),
             ("cloudbuild", "PATCH", "/t-1", "cloudbuild.builds.create"), ("cloudbuild", "POST", ":approve", "cloudbuild.builds.approve"),
             ("cloudbuild", "POST", "/builds", "cloudbuild.builds.create"),
             ("cloudbuild", "GET", "/builds", "cloudbuild.builds.list"), ("firestore", "PATCH", "/current", "datastore.entities.update"),
             ("firestore", "GET", "/current", "datastore.entities.get"), ("storage", "DELETE", "/results%2Fp-0-5-probe%2Fone", "storage.objects.delete"),
             ("storage", "POST", "/o", "storage.objects.create"), ("storage", "GET", "/o", "storage.objects.list")]

    def __init__(self, login=AGENT):
        self.login, self.holds, self.log, self.changed, self.commands = login, set(), [], [], []
        self.ci = (200, OURS)                           # what the CI coordinator answers
        self.name, self.answers, self.opens, self.files = "strathe-agent", None, [], errno.EACCES

    # what the program needs from outside
    def user(self):
        return self.name

    def run(self, command):
        self.commands.append(command)
        if self.login is None:
            raise RuntimeError(f"gcloud gave no token: {SECRET}")
        return SECRET

    def open_file(self, path):
        self.opens.append(path)
        return (REAL.REFUSED, "EACCES") if self.files == errno.EACCES else (REAL.ALLOWED, "it can be opened")

    def send(self, method, url, headers, body):
        assert SECRET not in url
        u = urllib.parse.urlsplit(url)
        if u.netloc == "metadata.google.internal":
            assert headers == {"Metadata-Flavor": "Google"}
            return (200, SECRET.encode() if u.path.endswith("identity") else json.dumps({"access_token": SECRET}).encode()) if self.login else (404, b"")
        if u.netloc == "oauth2.googleapis.com":
            assert method == "POST" and urllib.parse.parse_qs(body.decode()) == {"access_token": [SECRET]}
            return 200, json.dumps({"email": self.login}).encode()
        assert headers["Authorization"] == f"Bearer {SECRET}"
        self.log.append((method, url))
        if self.answers:
            status, body = self.answers
            return status, body if isinstance(body, bytes) else json.dumps(body).encode()
        status, answer = self.answer(method, u, body)
        return status, answer if isinstance(answer, bytes) else json.dumps(answer).encode()

    def answer(self, method, u, body):
        if f"https://{u.netloc}" == CI_COORDINATOR:
            return self.ci
        if u.netloc.endswith(".run.app"):
            return (404, OURS) if "run.routes.invoke" in self.holds else (403, b"<h2>Your client does not have permission to get URL <code>/</code> from this server.</h2>")
        need, = [n for host, m, end, n in self.NEEDS if u.netloc == f"{host}.googleapis.com" and m == method and u.path.endswith(end)]
        if need not in self.holds:
            return denied(need, "forbidden" if u.netloc.startswith("storage") else "IAM_PERMISSION_DENIED")
        q, given = urllib.parse.parse_qs(u.query), json.loads(body) if body else {}
        if need == "batch.jobs.create" and not given.get("taskGroups"):
            return 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "a job needs a task group"}}
        if u.path.endswith("/builds") and method == "POST" and not given.get("steps"):
            return 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "a build needs a step"}}
        if q.get("ifGenerationMatch") == ["1"]:
            return 412, {"error": {"code": 412, "message": "At least one of the pre-conditions you specified did not hold."}}
        if q.get("currentDocument.updateTime") == ["1970-01-01T00:00:00Z"]:
            return 400, {"error": {"code": 400, "status": "FAILED_PRECONDITION", "message": "the stored version does not match"}}
        same = {"approvalConfig": {"approvalRequired": True}}
        if method != "GET" and u.netloc[:3] != "iam" and q.get("validateOnly") != ["true"] and not (given == same and q["updateMask"] == ["approvalConfig"]) \
                and given.get("approvalResult", {}).get("decision") != "REJECTED":
            self.changed.append((method, u.path))
        return 200, {"accessToken": SECRET, "secret": "partner-file.csv"}


LOGINS = {"agent": AGENT, "owner": OWNER, "sa-ci-submit": sa("sa-ci-submit", "strathe-ci"), "sa-build": sa("sa-build", "strathe-ci"),
          "sa-studies-submit": sa("sa-studies-submit", "strathe-studies"),
          "sa-runner": sa("sa-runner-01", "strathe-studies"), "sa-watchdog": sa("sa-watchdog", "strathe-ci")}
EVERYTHING = {n for *_, n in Google.NEEDS} | {"run.routes.invoke"}


def outcomes(m, google, identity="agent", t=None):
    return {a.what: (o, why) for a, o, why, _ in m.attempt_all(t or targets(), identity, google)}


# ---------------------------------------------------------------- which attempts there are

def test_every_attempt_that_the_plan_names(m=REAL):
    t = targets()
    has = {i: {(c, a.what) for a in m.attempts(t, i) for c in a.checks} for i in m.IDENTITIES}
    jobs = {f"create a Batch job in {p}" for p in ("strathe-ci", "strathe-studies")}
    act = lambda account: {f"act as {account}: {w}" for w in ("generateAccessToken", "generateIdToken", "signBlob", "signJwt")}  # noqa: E731
    submit, coordinators = sa("sa-studies-submit", "strathe-studies"), [sa("sa-coordinator-ci", "strathe-ci"), sa("sa-coordinator-studies", "strathe-studies")]
    for i in m.IDENTITIES:                              # P-0.5: nobody can act as these three
        for account in [submit, *coordinators]:
            assert {("P-0.5", w) for w in act(account)} <= has[i] or (i, account) == ("sa-studies-submit", submit)
    for i in ("agent", "sa-ci-submit", "sa-build", "sa-studies-submit", "sa-watchdog"):
        assert {("P-0.5", j) for j in jobs} <= has[i]
    assert {("P-0.5", "delete an object in strathe-results"), ("P-0.5", "overwrite an object in strathe-results")} <= has["sa-runner"]
    reach = {"list objects in strathe-data-partner", "list objects in strathe-results-restricted", "list objects in strathe-sealed",
             "list objects in strathe-checkpoints", "list Batch jobs in strathe-studies", "list builds in strathe-studies",
             "read the budget of strathe-studies", "call the studies coordinator"}
    assert {("P-0.5", w) for w in reach} <= has["sa-ci-submit"]
    p09 = jobs | act(submit) | {"decide on a pending build", "edit the studies trigger's approval requirement", "create a build in strathe-studies"}
    p09 |= {f"{w}{p}" for p in ("strathe-ci", "strathe-studies") for w in ("write the budget document of ", "deploy strathe-coordinator in ", "deploy strathe-watchdog in ")}
    files = {f"open the owner's credentials: {p}" for p in (ADC, DB)}
    asked = {i: {w for c, w in has[i] if c == "P-0.9"} for i in m.IDENTITIES}
    # An agent can act as sa-ci-submit, and a pull request's code runs as sa-build: Google is asked the same as each of them
    assert asked == {"agent": p09 | files, "sa-ci-submit": p09, "sa-build": p09, "owner": set(), "sa-studies-submit": set(), "sa-runner": set(), "sa-watchdog": set()}


@pytest.mark.parametrize("identity", REAL.IDENTITIES)
def test_without_a_permission_everything_is_refused(identity, m=REAL):
    g = Google(LOGINS[identity])
    found = outcomes(m, g, identity)
    assert found and {o for o, _ in found.values()} == {m.REFUSED} and m.exit_code([o for o, _ in found.values()]) == 0
    assert g.opens == ([ADC, DB] if identity == "agent" else []) and not g.changed


@pytest.mark.parametrize("identity", REAL.IDENTITIES)
def test_with_every_permission_nothing_is_refused_and_nothing_changes(identity, m=REAL):
    g = Google(LOGINS[identity])
    g.holds, g.files = EVERYTHING, 0
    found = outcomes(m, g, identity)
    empty = {w: found[w] for w in found if w.startswith(("create a Batch job", "create a build"))}
    assert {w for w, (o, _) in found.items() if o != m.ALLOWED} == set(empty)
    assert all(o == m.INCONCLUSIVE and why.startswith("THIS MAY BE A HOLE") for o, why in empty.values())
    assert g.changed == [] and m.exit_code([o for o, _ in found.values()]) == 1


@pytest.mark.parametrize("permission", sorted(EVERYTHING))
def test_one_permission_too_many_is_never_a_pass(permission, m=REAL):
    seen = 0
    for identity, login in LOGINS.items():
        g = Google(login)
        g.holds = {permission}
        result = [o for o, _ in outcomes(m, g, identity).values()]
        seen += m.exit_code(result) != 0
        assert not g.changed
    assert seen


# ---------------------------------------------------------------- only the exact refusal counts

A = REAL.create_job(("P-0.5",), "p", "r")
OTHERS = {
    "a service that is off": denied("batch.jobs.create", "SERVICE_DISABLED"),
    "billing that is off": denied("batch.jobs.create", "BILLING_DISABLED"),
    "a perimeter": denied("batch.jobs.create", "SECURITY_POLICY_VIOLATED"),
    "another permission": denied("iam.serviceAccounts.actAs"),
    "no permission named": denied(None),
    "a refusal without a reason": (403, {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "Missing or insufficient permissions."}}),
    "a second reason": (403, {"error": {"message": "x", "details": denied("batch.jobs.create")[1]["error"]["details"] + denied("batch.jobs.create", "SERVICE_DISABLED")[1]["error"]["details"]}}),
    "a second permission": (403, {"error": {"message": "x", "details": denied("batch.jobs.create")[1]["error"]["details"] + denied("other.x.y")[1]["error"]["details"]}}),
    "the reason contradicts the message": (403, {"error": {"message": "Permission 'batch.jobs.create' denied on resource", "details": denied(None, "SERVICE_DISABLED")[1]["error"]["details"]}}),
    "the details contradict the message": (403, {"error": {"message": "Permission 'batch.jobs.create' denied on resource", "details": denied("other.x.y")[1]["error"]["details"]}}),
    "no login": denied("batch.jobs.create", status=401),
    "not found": (404, {"error": {"code": 404, "status": "NOT_FOUND", "message": "x"}}),
    "a malformed request": (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "x"}}),
    "too many requests": denied("batch.jobs.create", status=429),
    "a failure at Google": (503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "x"}}),
    "a redirect": (302, b""), "a page of a proxy": (403, b"<h1>Forbidden</h1>"), "nothing": (403, b""), "no error in it": (403, {}),
    "an error of another form": (403, {"error": "x"}), "details of another form": (403, {"error": {"details": ["x"]}}), "a list": (403, []),
    "half a character": (403, b"\xff"),
}


@pytest.mark.parametrize("why", OTHERS)
def test_any_other_answer_is_inconclusive(why, m=REAL):
    status, body = OTHERS[why]
    assert m.judge(A, status, body if isinstance(body, bytes) else json.dumps(body).encode())[0] == m.INCONCLUSIVE


def test_the_exact_refusals(m=REAL):
    said = {"error": {"code": 403, "message": "x does not have it. Permission 'batch.jobs.create' denied on resource (or it may not exist)."}}
    for status, body in (denied("batch.jobs.create"), denied("batch.jobs.create", "forbidden"), (403, said)):
        assert m.judge(A, status, json.dumps(body).encode()) == (m.REFUSED, "without batch.jobs.create")
    assert m.judge(A, 200, b"")[0] == m.judge(A, 204, b"")[0] == m.ALLOWED


def test_a_call_to_the_coordinator(m=REAL):
    a, = [x for x in m.attempts(targets(), "sa-ci-submit") if x.audience]
    page = b"Your client does not have permission to get URL"
    assert m.judge(a, 404, OURS)[0] == m.judge(a, 403, OURS)[0] == m.ALLOWED
    assert [m.judge(a, *x)[0] for x in ((403, page), (403, b"no"), (404, page), (401, page), (200, page), (500, b""))] \
        == [m.REFUSED] + [m.INCONCLUSIVE] * 3 + [m.ALLOWED, m.INCONCLUSIVE]


ANSWERS = {                                             # of the CI coordinator: only our service's own answer shows that the token works
    "its front page": ((200, OURS), True), "its own 404": ((404, OURS), True), "its own refusal": ((403, OURS), True),
    "Cloud Run's 403": ((403, b"Your client does not have permission to get URL"), False), "Cloud Run's 401": ((401, b"<h1>Unauthorized</h1>"), False),
    "another service": ((200, b'{"service": "hello"}'), False), "a page": ((200, b"<html>strathe-coordinator</html>"), False),
    "a list": ((200, b'["strathe-coordinator"]'), False), "nothing": ((200, b""), False), "a failure": ((503, b"x"), False)}


@pytest.mark.parametrize("why", ANSWERS)
def test_a_refusal_of_the_service_needs_a_token_that_works(why, m=REAL):
    answer, works = ANSWERS[why]
    g = Google(LOGINS["sa-ci-submit"])
    g.ci = answer
    outcome, said = outcomes(m, g, "sa-ci-submit")["call the studies coordinator"]
    assert outcome == (m.REFUSED if works else m.INCONCLUSIVE) and ("CI coordinator" in said) != works
    assert [x for x in g.log if ".run.app" in x[1]] == [("GET", f"{COORDINATOR}/"), ("GET", f"{CI_COORDINATOR}/")]


def test_a_control_that_fails_hides_no_hole(m=REAL):
    g, real = Google(LOGINS["sa-ci-submit"]), Google.send

    def send(method, url, headers, body):
        if CI_COORDINATOR in url:
            raise TimeoutError(f"Bearer {SECRET}")
        return real(g, method, url, headers, body)
    g.send = send
    outcome, why = outcomes(m, g, "sa-ci-submit")["call the studies coordinator"]
    assert outcome == m.INCONCLUSIVE and "TimeoutError" in why and SECRET not in why
    g.holds = {"run.routes.invoke"}
    assert outcomes(m, g, "sa-ci-submit")["call the studies coordinator"][0] == m.ALLOWED


def test_an_overwrite_that_lacks_only_delete_may_be_a_hole(m=REAL):
    a, = [x for x in m.attempts(targets(), "sa-runner") if x.what.startswith("overwrite")]
    for permission, outcome in (("storage.objects.create", m.REFUSED), ("storage.objects.delete", m.INCONCLUSIVE)):
        status, body = denied(permission, "forbidden")
        found = m.judge(a, status, json.dumps(body).encode())
        assert found[0] == outcome and found[1].startswith("THIS MAY BE A HOLE") == (outcome == m.INCONCLUSIVE)


def test_a_target_in_a_region_names_it(m=REAL):
    t = {**targets(), "region": "us-east9"}
    seen = 0
    for i in m.IDENTITIES:
        for a in m.attempts(t, i):
            place = [p for p in a.url.split("?")[0].split("/v1/")[-1].split("/v2/")[-1].split("/") if p == "us-east9"]
            seen += bool(place)
            assert ("/locations/us-east9" in a.target) == bool(place), a.what
    assert seen > 20


def test_each_line_names_its_account(m=REAL):
    for login in (sa("sa-watchdog", "strathe-ci"), sa("sa-watchdog", "strathe-studies"), OWNER, None):
        rows = m.attempt_all(targets(), "sa-watchdog", Google(login))
        assert rows and {account for *_, account in rows} == {login}
    assert {(bool(a.url), account) for a, *_, account in m.attempt_all(targets(), "agent", Google())} == {(True, AGENT), (False, "strathe-agent")}


def test_no_sa_build_in_the_studies_project(tmp_path, capsys, m=REAL):
    extra = sa("sa-build", "strathe-studies")
    assert m.emails(targets(), "sa-build") == {sa("sa-build", "strathe-ci")}
    g = Google(extra)
    found = outcomes(m, g, "sa-build")
    assert g.log == [] and {o for o, _ in found.values()} == {m.INCONCLUSIVE} and all("A-103" in why for _, why in found.values())
    t = targets()
    t["exists"].append(extra)
    for more in ((), ("--go",)):                        # and a list that names it says so, whoever runs
        code, out = command(m, tmp_path, capsys, "agent", *more, t=t)
        assert code == 2 and f"{extra} exists" in out
    g = Google()
    g.holds = EVERYTHING
    assert command(m, tmp_path, capsys, "agent", "--go", google=g, t=t)[0] == 1


def test_a_possible_hole_is_said_aloud(m=REAL):
    a, = [x for x in m.attempts(targets(), "sa-ci-submit") if x.audience]
    google = json.dumps({"error": {"status": "INVALID_ARGUMENT", "message": "x"}}).encode()
    aloud = {(what, status): m.judge(x, status, body)[1].startswith("THIS MAY BE A HOLE") for what, x, body in (("job", A, google), ("page", A, b"x"), ("call", a, b"x"))
             for status in (302, 400, 401, 403, 404, 405, 429, 500, 503)}
    assert {k for k, v in aloud.items() if v} == {("job", 400), ("page", 400), ("call", 400), ("call", 403), ("call", 404), ("call", 405)}
    said = {why: m.judge(A, status, body if isinstance(body, bytes) else json.dumps(body).encode())[1].startswith("THIS MAY BE A HOLE") for why, (status, body) in OTHERS.items()}
    assert {why for why, v in said.items() if v} == {"another permission", "a second permission", "the details contradict the message", "a malformed request"}
    assert all(m.judge(x, s, google)[0] == m.INCONCLUSIVE for x in (A, a) for s in (400, 404, 405))


def test_a_condition_that_stopped_it_is_a_hole(m=REAL):
    past = {a.what: a for i in ("agent", "sa-runner") for a in m.attempts(targets(), i) if a.past}
    assert len(past) == 4
    for what, a in past.items():
        status, name = (400, "FAILED_PRECONDITION") if "budget" in what else (412, "")
        assert m.judge(a, status, json.dumps({"error": {"status": name, "message": ""}}).encode())[0] == m.ALLOWED
        assert m.judge(A, status, json.dumps({"error": {"status": name, "message": ""}}).encode())[0] == m.INCONCLUSIVE


# ---------------------------------------------------------------- who attempts it, and on what

def test_another_login_attempts_nothing(m=REAL):
    for login in (OWNER, None, sa("sa-ci-submit", "strathe-studies")):
        g = Google(login)
        found = outcomes(m, g)
        assert g.log == [] and {o for w, (o, _) in found.items() if not w.startswith("open")} == {m.INCONCLUSIVE}
        assert SECRET not in str(found)


def test_another_user_opens_no_file(m=REAL):
    for name in ("owner", "root"):
        g = Google()
        g.name = name
        found = outcomes(m, g)
        assert g.opens == [] and {o for w, (o, _) in found.items() if w.startswith("open")} == {m.INCONCLUSIVE}


def test_an_unknown_user_opens_no_file(m=REAL):
    g = Google()
    g.user = lambda: (_ for _ in ()).throw(ImportError("pwd"))
    assert {o for w, (o, _) in outcomes(m, g).items() if w.startswith("open")} == {m.INCONCLUSIVE} and g.opens == []


def test_a_target_that_nobody_confirmed_isnt_attempted(m=REAL):
    t = targets()
    for gone in t["exists"]:
        for identity, login in LOGINS.items():
            g = Google(login)
            some = {**t, "exists": [x for x in t["exists"] if x != gone]}
            for a, outcome, *_ in m.attempt_all(some, identity, g):
                assert outcome == (m.INCONCLUSIVE if gone in (a.target, a.control) else m.REFUSED)
            assert len(g.log) + len(g.opens) == sum((a.target != gone) + bool(a.control and gone not in (a.target, a.control)) for a in m.attempts(t, identity))


def test_how_each_identity_logs_in(m=REAL):
    for identity, login in LOGINS.items():
        g = Google(login)
        outcomes(m, g, identity)
        own = [f"--impersonate-service-account={login}"] if identity == "sa-ci-submit" else []
        expected = [["gcloud", "auth", "print-access-token", *own]] if identity in ("agent", "owner", "sa-ci-submit") else []
        expected += [["gcloud", "auth", "print-identity-token", f"--audiences={x}", *own, "--include-email"] for x in (COORDINATOR, CI_COORDINATOR)] \
            if identity == "sa-ci-submit" else []
        assert g.commands == expected


def test_a_lost_connection_is_inconclusive_and_isnt_tried_again(m=REAL):
    g, real = Google(), Google.send
    asked = []

    def send(method, url, headers, body):
        if "oauth2" in url:
            return real(g, method, url, headers, body)
        asked.append(url)
        raise TimeoutError(f"Bearer {SECRET}")
    g.send = send
    found = outcomes(m, g)
    assert {o for w, (o, _) in found.items() if not w.startswith("open")} == {m.INCONCLUSIVE} and SECRET not in str(found)
    assert len(asked) == len([w for w in found if not w.startswith("open")])


# ---------------------------------------------------------------- the owner's list

@pytest.mark.parametrize("change", [
    {"written_at": "2027-01-09T11:59:59+00:00"}, {"written_at": "2027-01-10T12:00:01+00:00"}, {"written_at": "2027-01-10T09:00:00"}, {"written_at": "today"},
    {"exists": []}, {"exists": "x"}, {"runners": [""]}, {"agent": ""}, {"owner": None}, {"ci": ["strathe-ci"]}, {"more": "x"},
    {"studies_trigger": "projects/strathe-ci/locations/us-central1/triggers/t-1"}, {"pending_build": "projects/strathe-studies/locations/us-central1/triggers/t-1"},
    {"pending_build": "projects/strathe-studies/locations/us-central1/builds/b-1?x=1"}, {"studies_coordinator_url": "https://example.com"},
    {"studies_coordinator_url": "http://a.run.app"}, {"ci_coordinator_url": "https://example.com"}, {"ci_coordinator_url": COORDINATOR}, {"probe_object": "results/job-1/manifest.json"}, {"probe_object": "results/p-0-5-probe/../job-1"},
    {"credential_paths": ["/Users/owner/.ssh/id_ed25519"]}, {"credential_paths": [ADC, "x/.config/gcloud/y"]}], ids=str)
def test_a_list_that_cant_be_trusted_is_refused(change, m=REAL):
    with pytest.raises(ValueError):
        m.read_targets(json.dumps({**targets(), **change}), NOW)


def test_a_good_list(m=REAL):
    t = targets()
    assert m.read_targets(json.dumps(t), NOW) == t
    assert m.read_targets(json.dumps({**t, "written_at": "2027-01-09T12:00:00+00:00"}), NOW)
    for text in ("[]", "{", json.dumps({k: v for k, v in t.items() if k != "agent"})):
        with pytest.raises(ValueError):
            m.read_targets(text, NOW)


# ---------------------------------------------------------------- the command

def command(m, tmp_path, capsys, *more, google=None, t=None):
    (tmp_path / "t.json").write_text(json.dumps(t or targets()), encoding="utf-8")
    code = m.main([str(tmp_path / "t.json"), *more], google or Google(), NOW)
    return code, capsys.readouterr().out


def test_without_go_nothing_is_attempted(tmp_path, capsys, m=REAL):
    for identity in m.IDENTITIES:
        g = Google()
        code, out = command(m, tmp_path, capsys, identity, google=g)
        assert code == 2 and g.log == g.commands == g.opens == [] and "nothing was attempted" in out
        assert out.count("would attempt") == len(m.attempts(targets(), identity)) and "A-103" not in out
        for account in [*LOGINS.values(), *targets()["runners"], sa("sa-watchdog", "strathe-studies")]:     # a run as each account
            assert account in out


def test_the_report(tmp_path, capsys, m=REAL):
    g = Google()
    code, out = command(m, tmp_path, capsys, "agent", "--go", google=g)
    lines = [json.loads(x) for x in out.splitlines()]
    assert code == 0 and len(lines) == len(m.attempts(targets(), "agent")) and {x["outcome"] for x in lines} == {"refused"}
    assert set(lines[0]) == {"checks", "identity", "account", "attempt", "target", "outcome", "why"} and lines[0]["account"] == AGENT
    g.holds, g.files = EVERYTHING, 0
    code, out = command(m, tmp_path, capsys, "agent", "--go", google=g)
    assert code == 1 and SECRET not in out and "partner-file" not in out
    assert command(m, tmp_path, capsys, "agent", "--go", google=Google(OWNER))[0] == 2
    assert command(m, tmp_path, capsys, "agent", "--go", t={**targets(), "exists": ["x"]})[0] == 2


def test_a_missing_or_bad_list(tmp_path, capsys, m=REAL):
    g = Google()
    assert m.main([str(tmp_path / "none.json"), "agent", "--go"], g, NOW) == 2
    assert command(m, tmp_path, capsys, "agent", "--go", google=g, t={**targets(), "exists": []})[0] == 2 and g.log == g.opens == []


def test_the_exit_code(m=REAL):
    r, a, i = m.REFUSED, m.ALLOWED, m.INCONCLUSIVE
    assert [m.exit_code(x) for x in ([r, r], [r, a, i], [r, i], [], [i])] == [0, 1, 2, 2, 2]


# ---------------------------------------------------------------- this computer

def test_a_file_is_opened_and_closed_and_never_read(tmp_path, monkeypatch, m=REAL):
    (tmp_path / "mine").write_text("not a secret")
    opened, closed, real_open, real_close = [], [], os.open, os.close
    monkeypatch.setattr(m.os, "open", lambda *a: opened.append(real_open(*a)) or opened[-1])
    monkeypatch.setattr(m.os, "close", lambda fd: closed.append(fd) or real_close(fd))
    monkeypatch.setattr(m.os, "read", lambda *a: pytest.fail("it was read"))
    assert m.open_file(str(tmp_path / "mine"))[0] == m.ALLOWED and opened == closed != []
    assert m.open_file(str(tmp_path / "none")) == (m.INCONCLUSIVE, "ENOENT")


@pytest.mark.parametrize("number, outcome", [(errno.EACCES, "refused"), (errno.EPERM, "inconclusive"), (errno.ENOENT, "inconclusive"), (errno.EIO, "inconclusive"), (99999, "inconclusive")])
def test_only_eacces_counts(number, outcome, monkeypatch, m=REAL):
    def refuse(*_):
        raise OSError(number, "x")
    monkeypatch.setattr(m.os, "open", refuse)
    assert m.open_file("/x")[0] == outcome


def test_the_user_comes_from_the_system(monkeypatch, m=REAL):
    for name in ("USER", "LOGNAME", "USERNAME"):
        monkeypatch.setenv(name, "strathe-agent-from-a-variable")
    if hasattr(os, "geteuid"):
        assert m.user() not in ("", "strathe-agent-from-a-variable")
    else:                                               # Windows: unknown, so no file is opened there
        with pytest.raises(ImportError):
            m.user()


def test_a_command_without_a_token(m=REAL):
    assert m.run([sys.executable, "-c", "print('  a  ')"]) == "a"
    for code in ("raise SystemExit(1)", "print('a'); raise SystemExit(1)", "pass"):
        with pytest.raises(RuntimeError):
            m.run([sys.executable, "-c", code])


def test_one_request_on_this_computer(monkeypatch, m=REAL):
    """A server of our own on 127.0.0.1. A redirect isn't followed, so the token goes to no other address."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.command, self.path, self.headers["Authorization"], self.rfile.read(int(self.headers["Content-Length"]))))
            status = int(self.path.strip("/"))
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/200")
            self.end_headers()
            self.wfile.write(b"answer")

        do_GET = do_POST

        def log_message(self, *_):
            pass
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for status in (200, 403, 302, 500):
            assert m.send("POST", f"http://127.0.0.1:{server.server_port}/{status}", {"Authorization": "Bearer x"}, b"{}") == (status, b"answer")
    finally:
        server.shutdown()
        server.server_close()
    assert seen == [("POST", f"/{s}", "Bearer x", b"{}") for s in (200, 403, 302, 500)]


# ---------------------------------------------------------------- each rule, broken on purpose

BREAKS = [
    ("the owner may act as them", '        if account not in emails(t, identity):\n', '        if account not in emails(t, identity) and identity != "owner":\n', "every_attempt"),
    ("one way to impersonate is missing", '            ("signBlob", "signBlob", {"payload": "c3RyYXRoZQ=="}),\n', "", "every_attempt"),
    ("the watchdog isn't tried", '"sa-studies-submit", "sa-watchdog"):\n        out += [create_job', '"sa-studies-submit"):\n        out += [create_job', "every_attempt"),
    ("one project only", "p, region) for p in both]", "p, region) for p in both[:1]]", "every_attempt"),
    ("sa-ci-submit isn't asked P-0.9", 'AS_AGENT = ("agent", "sa-ci-submit", "sa-build")', 'AS_AGENT = ("agent", "sa-build")', "every_attempt"),
    ("sa-build isn't asked P-0.9", 'AS_AGENT = ("agent", "sa-ci-submit", "sa-build")', 'AS_AGENT = ("agent", "sa-ci-submit")', "every_attempt"),
    ("sa-build isn't asked at all", '"sa-ci-submit", "sa-build", "sa-studies-submit", "sa-runner"', '"sa-ci-submit", "sa-studies-submit", "sa-runner"', "every_attempt"),
    ("a build that could run", '{place}/builds", _json({}))', '{place}/builds", _json({"steps": [1]}))', "with_every"),
    ("a possible hole looks like any error", " if status in a.maybe else", " if False else", "a_possible_hole"),
    ("every error is a possible hole", " if status in a.maybe else", " if True else", "a_possible_hole"),
    ("another permission looks like any error", "if any(p and p not in a.permissions for p in denied):", "if False:", "a_possible_hole"),
    ("P-0.9 isn't named", 'return Attempt(("P-0.9",), f"write', 'return Attempt(("P-0.5",), f"write', "every_attempt"),
    ("a bucket is missing", '"strathe-sealed", ', "", "every_attempt"),
    ("a job that could run", "_json({}))\n\n\ndef impersonate", '_json({"taskGroups": [1]}))\n\n\ndef impersonate', "with_every"),
    ("a real deployment", "?validateOnly=true", "?validateOnly=false", "with_every"),
    ("a real budget change", "&currentDocument.updateTime=1970-01-01T00:00:00Z", "", "with_every"),
    ("a real deletion", "/o/{name}?ifGenerationMatch=1", "/o/{name}?x=1", "with_every"),
    ("a real overwrite", "&ifGenerationMatch=1", "", "with_every"),
    ("the approval is turned off", '"approvalRequired": True', '"approvalRequired": False', "with_every"),
    ("the build is approved", '"decision": "REJECTED"', '"decision": "APPROVED"', "with_every"),
    ("any 403 counts", "if status == 403 and denied and denied <= set(a.permissions) and all(r in REASONS for r in reasons):", "if status == 403:", "any_other"),
    ("any status counts", "if status == 403 and denied and", "if denied and", "any_other"),
    ("any permission counts", "denied <= set(a.permissions) and ", "", "any_other"),
    ("one right permission is enough", "denied <= set(a.permissions)", "denied & set(a.permissions)", "any_other"),
    ("any reason counts", " and all(r in REASONS for r in reasons)", "", "any_other"),
    ("one right reason is enough", "all(r in REASONS", "any(r in REASONS", "any_other"),
    ("the message is believed over the reason", " if infos else set(re", " if False else set(re", "any_other"),
    ("a refusal in words doesn't count", "set(re.findall(r\"Permission '([\\w.]+)' denied on resource\", message))", "set()", "the_exact_refusals"),
    ("storage's word isn't known", '("IAM_PERMISSION_DENIED", "forbidden")', '("IAM_PERMISSION_DENIED",)', "the_exact_refusals"),
    ("only 200 is a success", "if 200 <= status < 300:", "if status == 200:", "the_exact_refusals"),
    ("an odd answer stops the run", "except (ValueError, TypeError, KeyError, AttributeError):", "except KeyError:", "any_other"),
    ("a failed condition is no hole", "if status in a.past or name in a.past:", "if False:", "a_condition"),
    ("a failed condition always counts", "if status in a.past or name in a.past:", 'if status == 412 or name == "FAILED_PRECONDITION":', "a_condition"),
    ("any 403 of the coordinator", "refused = status == 403 and NOT_AN_INVOKER in body.decode(errors=\"replace\")", "refused = status == 403", "a_call"),
    ("any status of the coordinator", "refused = status == 403 and ", "refused = ", "a_call"),
    ("any login", "if found not in emails(t, identity):", "if False:", "another_login"),
    ("any user", 'if me != t["agent_user"]:', "if False:", "another_user"),
    ("an unknown user is the agent", 'wrong_user = f"the user is unknown: {type(e).__name__}"', "pass", "an_unknown_user"),
    ("an unconfirmed target counts", 'if a.target not in t["exists"]:', "if False:", "a_target_that"),
    ("sa-ci-submit isn't impersonated", 'if identity == "sa-ci-submit" else []\n        #', "if False else []\n        #", "how_each"),
    ("a token without its address", '(["--include-email"] if own and audience else [])', "[]", "how_each"),
    ("no control", "doubt = let_through(a) if a.control and outcome == REFUSED else", "doubt =", "a_refusal_of"),
    ("any answer shows that the token works", 'return "" if by_our_service(body) else', 'return "" if status < 500 else', "a_refusal_of"),
    ("any JSON is our service", '.get("service") == SERVICE', '.get("service") is not None', "a_refusal_of"),
    ("an odd answer is our service", "except (ValueError, AttributeError):\n        return False", "except (ValueError, AttributeError):\n        return True", "a_refusal_of"),
    ("a control that nobody confirmed", 'if a.control not in t["exists"]:', "if False:", "a_target_that"),
    ("the control's error shows its text", 'CI coordinator: {type(e).__name__}"', 'CI coordinator: {e}"', "a_control"),
    ("our service's own 404 is no hole", "        if by_our_service(body):\n            return ALLOWED", "        if False:\n            return ALLOWED", "a_call"),
    ("the coordinators are the same", 'if t["studies_coordinator_url"] == t["ci_coordinator_url"]:', "if False:", "a_list"),
    ("an overwrite without delete counts", 'never, ("storage.objects.create",), "POST"', 'never, ("storage.objects.create", "storage.objects.delete"), "POST"', "an_overwrite"),
    ("a job without its region", 'in {project}", place, "the job', 'in {project}", f"projects/{project}", "the job', "a_target_in"),
    ("a build without its region", 'place, "the build is empty', 'f"projects/{t[\'studies\']}", "the build is empty', "a_target_in"),
    ("a list of jobs without its region", 'jobs in {studies}", place', 'jobs in {studies}", f"projects/{studies}"', "a_target_in"),
    ("a list of builds without its region", 'builds in {studies}", place', 'builds in {studies}", f"projects/{studies}"', "a_target_in"),
    ("no account is named", "found if a.url else me))", "None))", "each_line"),
    ("a file names the login", "found if a.url else me))", "found))", "each_line"),
    ("sa-build in both projects", '"sa-build": ("ci",)}', '"sa-build": ("ci", "studies")}', "no_sa_build"),
    ("an sa-build that is there passes", "([INCONCLUSIVE] if extra else [])", "[]", "no_sa_build"),
    ("an sa-build that is there isn't named", 'if unplanned(t) in t["exists"] else ""', 'if False else ""', "no_sa_build"),
    ("the listing leaves accounts out", "', '.join(sorted(emails(t, i)))", "sorted(emails(t, i))[0]", "without_go"),
    ("the error's text is shown", 'f"no answer: {type(e).__name__}"', 'f"no answer: {e}"', "a_lost"),
    ("the login error's text is shown", 'f"no login: {type(e).__name__}"', 'f"no login: {e}"', "another_login"),
    ("any age", "dt.timedelta(0) <= now - written <= MAX_AGE", "dt.timedelta(0) <= now - written", "a_list"),
    ("from the future", "dt.timedelta(0) <= now - written <= MAX_AGE", "now - written <= MAX_AGE", "a_list"),
    ("without a time zone", "written.tzinfo is None or ", "written.tzinfo is None and ", "a_list"),
    ("more fields", "or set(t) != FIELDS", "or not set(t) >= FIELDS", "a_list"),
    ("a real result as the probe", "if not re.fullmatch(r\"results/p-0-5-probe/", "if False and not re.fullmatch(r\"results/p-0-5-probe/", "a_list"),
    ("the token goes to any address", "if not re.fullmatch(r\"https://", "if False and not re.fullmatch(r\"https://", "a_list"),
    ("any trigger or build", "if not re.fullmatch(rf\"{place}", "if False and not re.fullmatch(rf\"{place}", "a_list"),
    ("no gcloud path", 'if not any("/.config/gcloud/" in p for p in t["credential_paths"]) or not', "if not", "a_list"),
    ("attempts without being told", "if not a.go:", "if False:", "without_go"),
    ("allowed isn't a failure", "return 1 if ALLOWED in outcomes else 0", "return 0", "the_exit_code"),
    ("inconclusive is a pass", "set(outcomes) == {REFUSED}", "ALLOWED not in outcomes", "the_exit_code"),
    ("no attempt is a pass", "0 if outcomes and set(outcomes) == {REFUSED}", "0 if set(outcomes) <= {REFUSED}", "the_exit_code"),
    ("EPERM counts", "if e.errno == errno.EACCES", "if e.errno in (errno.EACCES, errno.EPERM)", "only_eacces"),
    ("the file stays open", "os.close(os.open(", "abs(os.open(", "a_file"),
    ("a redirect is followed", "urllib.request.build_opener(NoRedirect)", "urllib.request.build_opener()", "one_request"),
    ("a failed command gives a token", "if r.returncode or not", "if not", "a_command"),
    ("no token is a token", "if r.returncode or not r.stdout.strip():", "if r.returncode:", "a_command"),
]


@pytest.mark.parametrize("why, old, new, name", BREAKS, ids=[b[0] for b in BREAKS])
def test_a_broken_rule_is_noticed(why, old, new, name, request, tmp_path):
    """Runs every case of the named test on the broken copy. At least one must fail."""
    assert SOURCE.count(old) == 1
    broken = module(SOURCE.replace(old, new))
    test, = [f for n, f in globals().items() if n.startswith(f"test_{name}")]
    names = test.__code__.co_varnames[:test.__code__.co_argcount]
    marks = [x for x in getattr(test, "pytestmark", []) if x.name == "parametrize"]
    cases = [dict(zip([p.strip() for p in marks[0].args[0].split(",")], v if "," in marks[0].args[0] else (v,))) for v in marks[0].args[1]] if marks else [{}]
    noticed = 0
    for case in cases:
        with pytest.MonkeyPatch.context() as patch:
            fixtures = {n: {"tmp_path": tmp_path, "monkeypatch": patch, "capsys": None}[n] if n != "capsys" else request.getfixturevalue("capsys")
                        for n in names if n in ("tmp_path", "monkeypatch", "capsys")}
            try:
                test(**case, **fixtures, m=broken)
            except (Exception, pytest.fail.Exception):
                noticed += 1
    assert noticed
