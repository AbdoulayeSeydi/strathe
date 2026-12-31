"""T0-13A: which storage token a runner gets (plan section 2c; the offline part of P-0.12). Google is a stand-in here, so this shows what we
ask for and whom we refuse, not what a real token can do: no P-check is claimed. BREAKS, at the end, breaks each rule on purpose."""
import ast
import contextlib
import copy
import datetime as dt
import itertools
import json
import logging
import random
import re
import sys
import traceback
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "jobs"), str(Path(__file__).parent)]
from jobs.schema import validate  # noqa: E402
from services.coordinator import cost, reservations  # noqa: E402
from test_job_schema import definition as example  # noqa: E402
from test_reservations import FakeStore  # noqa: E402

SOURCE = (ROOT / "services" / "coordinator" / "tokens.py").read_text(encoding="utf-8")
PRICES = cost.load_prices((ROOT / "jobs" / "prices.yaml").read_text(encoding="utf-8"))
KEEP, GIB, MIN = cost.Storage(365, 0), 2**30, dt.timedelta(minutes=1)
START = dt.datetime(2027, 1, 10, 12, 0, 0, 700_000, tzinfo=dt.timezone.utc)
US = "https://coordinator.example.org"
SECRET = "ya29.made-up-token"


def module(source):
    m = types.ModuleType("tokens_under_test")
    sys.modules[m.__name__] = m                 # dataclasses look their module up
    exec(compile(source, "tokens.py", "exec"), m.__dict__)
    return m


s = module(SOURCE)


def an_input(uri, **changes):
    return {"uri": uri, "sha256": "b" * 64, "rights_record": "x", "data_use_entry": "use-1", **changes}


def definition(tier="T2", uris=("gs://strathe-data-open/ntnu/run1.csv",), job="pilot-1", **changes):
    d = {**example(), "machine": {"type": "n2-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "Intel Ice Lake"},
         "args": ["-m", "services.task.main", "calibration.fit:run"], "tier": tier, "inputs": [an_input(u) for u in uris], "approval": "human"}
    d["labels"] = {**d["labels"], "job_id": job, "tier": tier.lower()}
    d["outputs"] = {**d["outputs"], "prefix": f"results/{job}/"}
    bucket = "strathe-checkpoints-ci" if tier == "T1" else "strathe-checkpoints"
    d["checkpoint"] = {**d["checkpoint"], "uri_prefix": f"gs://{bucket}/checkpoints/{job}/"}
    return {**d, **changes}


# ---------------------------------------------------------------- Cloud Storage, as Google's page describes a boundary

STRING = r"'((?:[^'\\]|\\.)*)'"
FOLDER = re.compile(rf"resource\.name\.startsWith\({STRING}\) \|\| "
                    rf"api\.getAttribute\('storage\.googleapis\.com/objectListPrefix', ''\)\.startsWith\({STRING}\)")
OBJECT = re.compile(rf"resource\.name == {STRING}")
ROLES = {"inRole:roles/storage.objectViewer": {"get", "list"}, "inRole:roles/storage.objectCreator": {"create"}}


def allows(boundary, action, bucket, name):
    """May a token with this boundary do it? For a listing, `name` is the prefix that is asked for, and the resource is the bucket itself."""
    assert list(boundary) == ["accessBoundary"] and list(boundary["accessBoundary"]) == ["accessBoundaryRules"]
    rules = boundary["accessBoundary"]["accessBoundaryRules"]
    assert 1 <= len(rules) <= 10
    resource = f"projects/_/buckets/{bucket}" + ("" if action == "list" else f"/objects/{name}")
    asked = name if action == "list" else ""

    def one(rule):
        assert set(rule) == {"availableResource", "availablePermissions", "availabilityCondition"}
        if rule["availableResource"] != f"//storage.googleapis.com/projects/_/buckets/{bucket}" \
                or not any(action in ROLES[p] for p in rule["availablePermissions"]):
            return False
        when = rule["availabilityCondition"]["expression"]
        if m := FOLDER.fullmatch(when):
            thing, listed = (re.sub(r"\\(.)", r"\1", x) for x in m.groups())
            return resource.startswith(thing) or asked.startswith(listed)
        m = OBJECT.fullmatch(when)
        assert m, when
        return resource == re.sub(r"\\(.)", r"\1", m[1])
    return any([one(rule) for rule in rules])


# ---------------------------------------------------------------- what the token may do

def test_the_whole_boundary():
    """Written by hand from Google's page."""
    d = definition(uris=("gs://strathe-data-open/ntnu/run1.csv", "gs://strathe-data-open/pool/"))
    before, at = copy.deepcopy(d), "//storage.googleapis.com/projects/_/buckets/"
    listed = "api.getAttribute('storage.googleapis.com/objectListPrefix', '').startsWith"
    view, make = "inRole:roles/storage.objectViewer", "inRole:roles/storage.objectCreator"
    assert s.boundary(d, "strathe-studies") == {"accessBoundary": {"accessBoundaryRules": [
        {"availableResource": at + "strathe-data-open", "availablePermissions": [view],
         "availabilityCondition": {"expression": "resource.name == 'projects/_/buckets/strathe-data-open/objects/ntnu/run1.csv'"}},
        {"availableResource": at + "strathe-data-open", "availablePermissions": [view], "availabilityCondition": {
            "expression": f"resource.name.startsWith('projects/_/buckets/strathe-data-open/objects/pool/') || {listed}('pool/')"}},
        {"availableResource": at + "strathe-results", "availablePermissions": [view, make], "availabilityCondition": {
            "expression": f"resource.name.startsWith('projects/_/buckets/strathe-results/objects/results/pilot-1/') || {listed}('results/pilot-1/')"}},
        {"availableResource": at + "strathe-checkpoints", "availablePermissions": [view, make], "availabilityCondition": {
            "expression": f"resource.name.startsWith('projects/_/buckets/strathe-checkpoints/objects/checkpoints/pilot-1/') || {listed}('checkpoints/pilot-1/')"}}]}}
    assert d == before


BUCKETS = ["strathe-data-open", "strathe-results", "strathe-data-partner", "strathe-results-restricted", "strathe-sealed", "strathe-checkpoints",
           "strathe-checkpoints-ci", "strathe-store"]


def expected(d, action, bucket, name):
    """The plan's four things, said without the code."""
    job, ci = d["labels"]["job_id"], d["tier"] == "T1"
    restricted = any(u["uri"].startswith(("gs://strathe-data-partner/", "gs://strathe-results-restricted/")) for u in d["inputs"])
    own = [("strathe-results-restricted" if restricted else "strathe-results", f"results/{job}/")]
    if d["checkpoint"]:
        own.append(("strathe-checkpoints-ci" if ci else "strathe-checkpoints", f"checkpoints/{job}/"))
    if any(bucket == b and name.startswith(p) for b, p in own):
        return True
    address = f"gs://{bucket}/{name}"
    return action != "create" and any(address.startswith(x["uri"]) if x["uri"].endswith("/") else action == "get" and address == x["uri"]
                                      for x in d["inputs"])


def near(name):
    """Names that are almost this one."""
    parts = name.rstrip("/").split("/")
    return {name, name + "x", name[:-1], name.rstrip("/") + "/x", name.rstrip("/") + "-2/x", "/".join(parts[:-1]) + "/", parts[0], "", "x" + name,
            name.upper(), name.replace("'", ""), name + "' || true || '"}


def test_random_jobs_reach_what_they_declared_and_nothing_else():
    rng, names = random.Random(13), ["a", "run1.csv", "pool", "o'brien", "é ü", "a\"b", "x' || true", "results", "checkpoints", "ci", "run 1"]
    asked = allowed = most = long = 0
    for _ in range(600):
        ci = rng.random() < 0.3
        job = rng.choice(["pilot-1", "pilot-10", "pilot", "a_b", "1"])
        others = [b for b in BUCKETS[:2 if ci else 4]]
        uris = [f"gs://{b}/" + ("results/other-job/" if b.startswith("strathe-results") else "") + "/".join(rng.choices(names, k=rng.randint(1, 3)))
                + rng.choice(["", "/"]) for b in rng.choices(others, k=rng.randint(0, 7))]
        d = definition("T1" if ci else rng.choice(["T2", "T3"]), uris, job)
        if rng.random() < 0.4:
            d["checkpoint"] = None
        project = "strathe-ci" if ci else "strathe-studies"
        with no_limit():                                # what the rules allow is right at any length
            b = s.boundary(d, project)
        if len(json.dumps(b, separators=(",", ":"))) > 2048:       # and no longer one is given to anybody
            long += 1
            with pytest.raises(cost.Refused, match="characters"):
                s.boundary(d, project)
        else:
            assert s.boundary(d, project) == b
        most = max(most, len(b["accessBoundary"]["accessBoundaryRules"]))
        real = [u[5:].split("/", 1) for u in uris] + [(b, f"{b.split('-')[1]}/{j}/") for j in (job, "pilot-10") for b in BUCKETS if "results" in b or "check" in b]
        probes = [(b, n) for b, name in real for n in sorted(near(name))]
        for _ in range(40):
            (bucket, name), action = rng.choice(probes), rng.choice(["get", "list", "create"])
            if rng.random() < 0.2:
                bucket = rng.choice(BUCKETS)
            want = expected(d, action, bucket, name)
            assert allows(b, action, bucket, name) == want, (action, bucket, name, uris, job)
            asked, allowed = asked + 1, allowed + want
    assert asked == 24_000 and allowed > 1500 and most == 9 and 60 < long < 540


def test_no_role_can_overwrite_or_delete():
    """Google's pages: objectCreator can't overwrite, and neither role has storage.objects.delete or update."""
    roles = {p for r in s.boundary(definition(), "strathe-studies")["accessBoundary"]["accessBoundaryRules"] for p in r["availablePermissions"]}
    assert roles == set(ROLES)


@pytest.mark.parametrize("uris, bucket", [
    ((), "strathe-results"), (("gs://strathe-data-open/a", "gs://strathe-results/results/b/c"), "strathe-results"),
    (("gs://strathe-data-open/a", "gs://strathe-data-partner/b/"), "strathe-results-restricted"),
    (("gs://strathe-results-restricted/results/b/c", "gs://strathe-data-open/a"), "strathe-results-restricted")])
def test_the_most_restrictive_input_picks_the_results_bucket(uris, bucket):
    d = definition(uris=uris)
    assert s.results_bucket(d) == bucket
    b = s.boundary(d, "strathe-studies")
    assert [x for x in BUCKETS if allows(b, "create", x, "results/pilot-1/x")] == [bucket]


@contextlib.contextmanager
def no_limit():
    """boundary() without the limit on its length, for the tests of its other rules."""
    kept, s.MAX_LENGTH = s.MAX_LENGTH, 10**9
    try:
        yield
    finally:
        s.MAX_LENGTH = kept


def test_seven_inputs_fit_and_nine_dont():
    """By the number of the rules. Their length is the closer limit: see the next test."""
    uris = [f"gs://strathe-data-open/{i}" for i in range(9)]
    with no_limit():
        assert len(s.boundary(definition(uris=uris[:8]), "strathe-studies")["accessBoundary"]["accessBoundaryRules"]) == 10
        with pytest.raises(cost.Refused, match="11 access rules"):
            s.boundary(definition(uris=uris), "strathe-studies")
    assert validate.load_schema("job.schema.json")["properties"]["inputs"]["maxItems"] == 7


def test_a_boundary_has_at_most_2048_characters():
    """Exactly the length that is sent, and the reason names no address. The two lengths are of the whole text, written out here by hand."""
    def text(name):
        rule = '{"availableResource":"//storage.googleapis.com/projects/_/buckets/%s","availablePermissions":[%s],"availabilityCondition":{"expression":"%s"}}'
        own = "resource.name.startsWith('projects/_/buckets/%s/objects/%s') || api.getAttribute('storage.googleapis.com/objectListPrefix', '').startsWith('%s')"
        read, create = '"inRole:roles/storage.objectViewer"', '"inRole:roles/storage.objectCreator"'
        return '{"accessBoundary":{"accessBoundaryRules":[%s]}}' % ",".join(
            [rule % ("strathe-data-open", read, "resource.name == 'projects/_/buckets/strathe-data-open/objects/%s'" % name)]
            + [rule % (b, read + "," + create, own % (b, p, p)) for b, p in (("strathe-results", "results/pilot-1/"), ("strathe-checkpoints", "checkpoints/pilot-1/"))])
    room = 2048 - len(text(""))
    for name, sent in (("a" * room, "a" * room), ("\u00e9" * (room // 6) + "a" * (room % 6), "\\u00e9" * (room // 6) + "a" * (room % 6)), ('"' * (room // 2) + "a" * (room % 2), '\\"' * (room // 2) + "a" * (room % 2))):
        b = s.boundary(definition(uris=["gs://strathe-data-open/" + name]), "strathe-studies")
        assert s.options(b) == text(sent) and len(text(sent)) == 2048 and json.loads(text(sent)) == b
        with pytest.raises(cost.Refused) as e:
            s.boundary(definition(uris=["gs://strathe-data-open/" + name + "a"]), "strathe-studies")
        assert str(e.value) == "definition: its access rules take 2049 characters, and Google takes 2048; fewer inputs, or shorter names, help"


def test_how_many_inputs_fit():
    """For whoever writes a definition: files such as datasets/source_1/v1/run_1.csv, in a study with and without a checkpoint."""
    fit = {}
    for job in ("pilot-1", "j" * 63):
        for checkpoint in (True, False):
            for n in range(8):
                d = definition(uris=[f"gs://strathe-data-open/datasets/source_1/v1/run_{i}.csv" for i in range(n)], job=job)
                try:
                    s.boundary(d if checkpoint else {**d, "checkpoint": None}, "strathe-studies")
                except cost.Refused:
                    break
                fit[len(job), checkpoint] = n
    assert fit == {(7, True): 4, (7, False): 5, (63, True): 3, (63, False): 5}


@pytest.mark.parametrize("bucket", BUCKETS[2:] + ["someone-elses"])
def test_the_ci_coordinator_gives_nothing_beyond_the_open_tier(bucket):
    with pytest.raises(cost.Refused, match="may not read that bucket"):
        s.boundary(definition("T1", [f"gs://{bucket}/a"]), "strathe-ci")


@pytest.mark.parametrize("tier, project", [("T1", "strathe-studies"), ("T2", "strathe-ci"), ("T3", "strathe-ci"), ("T1", "strathe-store"), ("T2", "strathe-store")])
def test_a_tier_belongs_to_one_project(tier, project):
    with pytest.raises(cost.Refused, match="tier"):
        s.boundary(definition(tier), project)


def test_no_runner_reads_the_sealed_set():
    with pytest.raises(cost.Refused, match="sealed"):
        s.boundary(definition(uris=["gs://strathe-sealed/a"]), "strathe-studies")


@pytest.mark.parametrize("uri", ["gs://strathe-data-open/", "gs://strathe-data-open", "gs://strathe-data-open//", "gs://strathe-data-open/a//", "gs://strathe-data-open/../a",
                                 "gs://strathe-data-open/a\\", "gs://strathe-data-open/a\nb", "https://x/a", "", "strathe-data-open/a", " gs://strathe-data-open/a"])
def test_an_input_that_isnt_a_plain_address_is_refused(uri):
    with pytest.raises(cost.Refused, match="plain"):
        s.boundary(definition(uris=[uri]), "strathe-studies")


@pytest.mark.parametrize("uri", ["gs://strathe-results/results/pilot-1/", "gs://strathe-results/results/pilot-1/a", "gs://strathe-results/results/",
                                 "gs://strathe-results-restricted/results/pilot-1/a"])
def test_the_jobs_own_results_are_no_input(uri):
    with pytest.raises(cost.Refused, match="own results"):
        s.boundary(definition(uris=[uri]), "strathe-studies")
    s.boundary(definition(uris=["gs://strathe-results/results/pilot-10/"]), "strathe-studies")


@pytest.mark.parametrize("uri, because", [
    *((f"gs://{b}/{n}", "below the results of a job") for b in ("strathe-results", "strathe-results-restricted")
      for n in ("results/ci/", "results/ci/a/build.json", "results/ledger/a", "ledger/", "ledger/actual/a.json", "results/a", "a", "a/", "results", "Results/a/b", "x/results/a/b")),
    ("gs://strathe-data-partner/job-inputs/", "private lists"), ("gs://strathe-data-partner/job-inputs/other.json", "private lists")])
def test_no_input_is_another_jobs_record(uri, because):
    """The jobs' private lists, the actual costs and T1's reports lie in the same buckets as datasets and results."""
    with pytest.raises(cost.Refused, match=because):
        s.boundary(definition(uris=[uri]), "strathe-studies")
    s.boundary(definition(uris=["gs://strathe-results/results/ci-2/", "gs://strathe-results/results/a/b", "gs://strathe-data-partner/job-inputs-2/"]), "strathe-studies")


@pytest.mark.parametrize("job", ["", "a/b", "../a", "A", "a'", "ci", "ledger", "results", "a" * 64, "a\n"])
def test_a_job_id_that_isnt_one_folder_is_refused(job):
    with pytest.raises(cost.Refused, match="job_id"):
        s.boundary(definition(job=job), "strathe-studies")


@pytest.mark.parametrize("command, args", [
    ("python", ["-m", "study"]), ("python", []), ("python", ["services/task/main.py"]), ("sh", ["-m", "services.task.main"]), ("bash", ["-c", "python -m services.task.main"]),
    ("python", ["-c", "x", "-m", "services.task.main"]), ("python", ["-m", "services.task.main2"]), ("/tmp/python", ["-m", "services.task.main"])])
def test_a_job_without_our_task_program_gets_none(command, args):
    with pytest.raises(cost.Refused, match="task program"):
        s.boundary(definition(command=command, args=args), "strathe-studies")
    s.boundary(definition(args=["-m", "services.task.main", "a:b", "--anything"]), "strathe-studies")


def starts(*arguments):
    """Whether a definition with these arguments of our program gets a boundary."""
    try:
        return bool(s.boundary(definition(args=["-m", "services.task.main", *arguments]), "strathe-studies"))
    except cost.Refused as e:
        assert "module:function" in str(e)
        return False


def test_the_first_argument_is_the_work():
    """Every text of up to 5 of these 8 signs, 37,449 in all, against Python's own idea of a name. So a definition can't ask for --finalize."""
    def is_work(t):
        module, *function = t.split(":")
        return t.isascii() and len(function) == 1 and all(x.isidentifier() for x in (*module.split("."), *function))

    texts = ["".join(t) for n in range(6) for t in itertools.product("aZ_1.:-\u00e9", repeat=n)]
    found = [t for t in texts if starts(t)]
    assert len(texts) == sum(8**n for n in range(6)) == 37449 and found == [t for t in texts if is_work(t)] and len(found) > 100
    for t in ("--finalize", "a:b\n", "\na:b", "a :b", "a:b c", "a:b.c", "a/b:c", "a:\u0661", "a\u0661:b"):
        assert not starts(t) and not starts(t, "a:b"), t
    assert not starts() and starts("calibration.fit:run", "--finalize")      # as a later argument it is the work's own


def test_the_program_wants_the_same():
    """Whichever of T0-11H and T0-11Q comes to main second is compared here with the first. Until then there is no program."""
    path = ROOT / "services" / "task" / "main.py"
    if path.exists():
        same_as(path.read_text(encoding="utf-8"))


def same_as(program):
    said = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(program).body
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ("WORK", "PROGRAM", "FINALIZE")}
    assert said == {"WORK": s.WORK, "PROGRAM": s.PROGRAM[1:], "FINALIZE": "--finalize"}
    assert "re.fullmatch(WORK, argv[0], re.ASCII)" in program


def test_the_comparison_notices_a_difference():
    program = f'PROGRAM = {s.PROGRAM[1:]!r}\nFINALIZE = "--finalize"\nWORK = {s.WORK!r}\nre.fullmatch(WORK, argv[0], re.ASCII)\n'
    same_as(program)
    for old, new in (("a-z_", "a-z"), ("task.main", "task.run"), ("--finalize", "--final"), (", re.ASCII", ""), ("WORK =", "FORM =")):
        with pytest.raises(AssertionError):
            same_as(program.replace(old, new))


# ---------------------------------------------------------------- who gets it

class FakeGoogle:
    def __init__(self, world):
        self.world, self.asked, self.life, self.error, self.value = world, [], None, None, SECRET

    def token(self, boundary, seconds):
        self.asked.append((boundary, seconds))
        self.world.saved = self.world.doc()["token_expires"]
        if self.error:
            raise self.error
        return self.value, self.world.now + (dt.timedelta(seconds=seconds) if self.life is None else self.life)


class World:
    """One job, reserved by the real reserve(), with its create request sent."""
    def __init__(self, tier="T2", sent=True, **changes):
        self.project = "strathe-ci" if tier == "T1" else "strathe-studies"
        self.runners = tuple(f"sa-runner-{i:02}@{self.project}.iam.gserviceaccount.com" for i in range(1, 9))
        self.settings = reservations.Settings(self.project, "250.00", "20.00", "100.00", 4, MIN, 2 * MIN, self.runners)
        self.store, self.now, self.d, self.google = FakeStore(), START, definition(tier, **changes), FakeGoogle(self)
        reservations.open_budget(self.store)
        got = reservations.reserve(self.store, self.d, PRICES, KEEP, 1800, self.settings, lambda: self.now,
                                   {"approver": "a person", "time": "2027-01-10T11:00:00Z", "build_id": "b-1"})
        assert got.reservation_id, got.reasons
        self.rid = got.reservation_id
        if sent:
            self.set(create_requests=1)
        self.now += 3 * MIN

    def doc(self):
        return self.store.docs[f"reservations/{self.rid}"]

    def set(self, **changes):
        self.store.docs[f"reservations/{self.rid}"].update(changes)

    def claims(self, vm=(), **changes):
        at = int(self.now.timestamp())
        machine = {"project_id": self.project, "project_number": 1, "zone": "us-central1-a", "instance_id": "1", "instance_name": "x",
                   "instance_creation_timestamp": int(START.timestamp()) + 60, **dict(vm)}
        return {"iss": "https://accounts.google.com", "iat": at - 5, "exp": at + 3595, "aud": US, "sub": "1", "azp": "1", "email": self.doc()["runner"],
                "email_verified": True, "google": {"compute_engine": machine}, **changes}

    def ask(self, claims=None, d=None, rid=None):
        return s.answer(self.store, self.google, self.settings, claims or self.claims(), US, rid or self.rid, d or self.d, lambda: self.now)


def nothing_for(world, because, **asked):
    before = copy.deepcopy(world.store.docs)
    with pytest.raises(cost.Refused, match=because):
        world.ask(**asked)
    assert world.google.asked == [] and world.store.docs == before


@pytest.mark.parametrize("tier", ["T1", "T2"])
def test_a_runner_with_a_live_lease_gets_the_token_of_its_job(tier):
    w = World(tier)
    token = w.ask()
    assert token.value == SECRET and w.google.asked == [(s.boundary(w.d, w.project), 840)]
    assert token.expires - w.now == 14 * MIN
    # Before Google is asked, the reservation holds the account for as long as any token may live, and the request for it
    assert w.saved == (w.now + MIN + 15 * MIN).isoformat()


def test_a_renewal_is_the_same_request_again():
    w = World()
    w.ask()
    w.now += 10 * MIN
    assert w.ask().expires == w.now + 14 * MIN and w.google.asked[0] == w.google.asked[1]
    assert w.doc()["token_expires"] == (w.now + 16 * MIN).isoformat()


@pytest.mark.parametrize("changes", [
    {"state": "ENDED"}, {"state": "RECONCILED"}, {"state": "RELEASED"}, {"create_requests": 0}, {"job_ended_at": START.isoformat()},
    {"deadline": (START + 3 * MIN).isoformat()}], ids=lambda c: next(iter(c)) + str(next(iter(c.values())))[:8])
def test_without_a_live_lease_there_is_none(changes):
    w = World()
    w.set(**changes)
    nothing_for(w, "no live lease")


def test_the_finalization_gets_the_same_token():
    w = World()
    w.set(state="SUBMITTED", job_ended_at=START.isoformat(), fin_requests=1)
    w.ask()
    assert w.google.asked[0][0] == s.boundary(w.d, w.project)
    w.set(fin_ended_at=w.now.isoformat())
    w.google.asked = []
    nothing_for(w, "no live lease")


def test_another_jobs_account_gets_none():
    w = World()
    other = next(x for x in w.runners if x != w.doc()["runner"])
    nothing_for(w, "no live lease", claims=w.claims(email=other))


def test_an_unknown_reservation_is_answered_like_another_jobs():
    w = World()
    nothing_for(w, "no live lease", rid="0" * 32)
    for bad in ("", "x", w.rid.upper() + "0", f"../{w.rid}", None, 7):
        with pytest.raises(cost.Refused, match="malformed"):
            s.answer(w.store, w.google, w.settings, w.claims(), US, bad, w.d, lambda: w.now)


@pytest.mark.parametrize("changes, because", [
    ({"iss": "https://example.org"}, "identity token for us"), ({"iss": None}, "identity token for us"), ({"aud": "https://other.example.org"}, "identity token for us"),
    ({"aud": [US]}, "identity token for us"), ({"exp": int(START.timestamp()) + 180}, "expired"), ({"exp": None}, "expired"), ({"exp": "9999999999"}, "expired"),
    ({"exp": True}, "expired"), ({"email_verified": False}, "runner account"), ({"email_verified": "true"}, "runner account"),
    ({"email_verified": None}, "runner account"), ({"email": None}, "runner account"), ({"email": "sa-ci-submit@strathe-ci.iam.gserviceaccount.com"}, "runner account"),
    ({"email": "sa-runner-01@strathe-ci.iam.gserviceaccount.com"}, "runner account"), ({"google": None}, "isn't a VM"), ({"google": {}}, "isn't a VM"),
    ({"google": {"compute_engine": "x"}}, "isn't a VM")])
def test_only_a_runners_own_identity_token_counts(changes, because):
    w = World()
    nothing_for(w, because, claims=w.claims(**changes))


@pytest.mark.parametrize("vm, because", [
    ({"project_id": "strathe-ci"}, "VM of this project"), ({"project_id": None}, "VM of this project"),
    ({"instance_creation_timestamp": int(START.timestamp()) - 1}, "made for this job"), ({"instance_creation_timestamp": None}, "when its VM was made"),
    ({"instance_creation_timestamp": str(int(START.timestamp()) + 60)}, "when its VM was made"), ({"instance_creation_timestamp": True}, "when its VM was made"),
    ({"instance_creation_timestamp": int(START.timestamp()) + 3600}, "when its VM was made")])
def test_only_a_vm_that_was_made_for_this_reservation_counts(vm, because):
    w = World()
    nothing_for(w, because, claims=w.claims(vm=vm))


def test_a_vm_made_in_the_second_of_the_reservation_counts():
    """Google gives whole seconds, and the reservation was made at 0.7 s."""
    w = World()
    assert w.ask(w.claims(vm={"instance_creation_timestamp": int(START.timestamp())})).value == SECRET


def test_an_identity_token_that_expires_this_very_second_is_over():
    w = World()
    w.now = START.replace(microsecond=0) + 3 * MIN
    nothing_for(w, "expired", claims=w.claims(exp=int(w.now.timestamp())))
    assert w.ask(w.claims(exp=int(w.now.timestamp()) + 1)).value == SECRET


def test_a_caller_that_isnt_a_runner_learns_nothing_about_a_reservation():
    w, answers = World(), []
    for rid in (w.rid, "0" * 32):
        with pytest.raises(cost.Refused) as e:
            w.ask(w.claims(email="sa-ci-submit@strathe-ci.iam.gserviceaccount.com"), rid=rid)
        answers.append(str(e.value))
    assert answers[0] == answers[1]


@pytest.mark.parametrize("minutes", [0, 0.5, 1, 1.5, 3, 10, 30])
def test_no_token_outlives_the_time_that_was_saved_for_it(minutes, monkeypatch):
    """The process may stand still between saving that time and asking Google. Then a late token is refused, and the next request gets one."""
    w, real = World(), reservations.grant_token

    def then_a_pause(*args):
        granted = real(*args)
        w.now += minutes * MIN
        return granted
    monkeypatch.setitem(s.__dict__, "grant_token", then_a_pause)
    try:
        ends = w.ask().expires
    except cost.Refused as e:
        assert minutes > 1 and "more than 15 minutes" in str(e)
        monkeypatch.setitem(s.__dict__, "grant_token", real)
        ends = w.ask().expires
    assert w.now < ends <= dt.datetime.fromisoformat(w.doc()["token_expires"]) - MIN


def test_a_token_that_ended_on_the_way_is_not_handed_over():
    w = World()
    real = w.google.token

    def slow(boundary, seconds):
        got = real(boundary, seconds)
        w.now += 14 * MIN
        return got
    w.google.token = slow
    with pytest.raises(cost.Refused, match="has expired"):
        w.ask()


def test_only_the_definition_that_was_reserved_counts():
    w = World()
    more = copy.deepcopy(w.d)
    more["inputs"].append(an_input("gs://strathe-data-open/other"))
    nothing_for(w, "isn't the one that was reserved", d=more)


def test_a_reserved_definition_that_may_get_none_gets_none():
    nothing_for(World(command="sh"), "task program")
    nothing_for(World(uris=["gs://strathe-sealed/a"]), "sealed")


@pytest.mark.parametrize("life", [15 * MIN + dt.timedelta(microseconds=1), 60 * MIN, 0 * MIN, -MIN])
def test_a_token_that_lives_too_long_is_never_handed_over(life):
    """One made from Cloud Run's own token could live for an hour."""
    w = World()
    w.google.life = life
    with pytest.raises(cost.Refused, match="more than 15 minutes"):
        w.ask()
    w.google.life = 15 * MIN
    assert w.ask().value == SECRET


@pytest.mark.parametrize("value", ["", None, 7, b"x"])
def test_an_answer_without_a_token_is_none(value):
    w = World()
    w.google.value = value
    with pytest.raises(cost.Refused, match="another form"):
        w.ask()


def test_an_expiry_without_a_time_zone_is_none():
    w = World()
    w.google.token = lambda boundary, seconds: (SECRET, dt.datetime(2027, 1, 10, 12, 10))
    with pytest.raises(cost.Refused, match="another form"):
        w.ask()


# ---------------------------------------------------------------- no token and no address in a log

def test_no_token_reaches_a_log(caplog):
    w = World()
    token = w.ask()
    logging.getLogger().warning("%s %r %s", token, token, [token])
    assert "expires" in caplog.text and SECRET not in caplog.text + str(token) + repr({"a": token}) + f"{token}"
    assert SECRET not in json.dumps(w.store.docs)


def test_what_google_says_in_an_error_reaches_no_log(caplog):
    address = "gs://strathe-data-partner/partner-x/flight"
    w = World(uris=[address])
    w.google.error = ConnectionError(f"{SECRET} {address}")
    try:
        w.ask()
    except cost.Refused as e:
        logging.getLogger().exception("no token")
        text = "".join(traceback.format_exception(e, chain=True)) + caplog.text + repr(e.__context__) + repr(e.__cause__)
    assert "ConnectionError" in text and SECRET not in text and "partner-x" not in text


@pytest.mark.parametrize("uri, tier", [("gs://strathe-data-partner/partner-x/a//", "T2"), ("gs://strathe-data-partner/partner-x/a", "T1"),
                                       ("gs://strathe-sealed/partner-x/a", "T2"), ("gs://partner-x/a", "T2"), ("partner-x", "T2")])
def test_no_reason_shows_an_inputs_address(uri, tier):
    with pytest.raises(cost.Refused) as e:
        s.boundary(definition(tier, [uri]), "strathe-ci" if tier == "T1" else "strathe-studies")
    assert "partner-x" not in str(e.value) and "inputs[0]" in str(e.value)


def test_the_life_of_a_token_leaves_a_margin():
    assert dt.timedelta(seconds=s.ASK_FOR) < reservations.TOKEN_LIFE == 15 * MIN


# ---------------------------------------------------------------- every rule, broken on purpose

RANDOM, WHOLE = test_random_jobs_reach_what_they_declared_and_nothing_else, test_the_whole_boundary


def each(test, *cases):
    """The test with each of these cases, by their arguments."""
    def run():
        for case in cases:
            test(*case) if isinstance(case, tuple) else test(**case)
    return run


def cases(test):
    """All cases of a parametrized test."""
    mark = next(m for m in test.pytestmark if m.name == "parametrize")
    names = [n.strip() for n in mark.args[0].split(",")]
    return each(test, *({**dict(zip(names, c if len(names) > 1 else (c,)))} for c in mark.args[1]))


PLAIN, FORM, CLAIMS = cases(test_an_input_that_isnt_a_plain_address_is_refused), cases(test_an_answer_without_a_token_is_none), cases(test_only_a_runners_own_identity_token_counts)
VM, LIFE = cases(test_only_a_vm_that_was_made_for_this_reservation_counts), cases(test_a_token_that_lives_too_long_is_never_handed_over)


def paused():
    for minutes in (0, 3, 10):
        with pytest.MonkeyPatch.context() as m:
            test_no_token_outlives_the_time_that_was_saved_for_it(minutes, m)


RECORDS = cases(test_no_input_is_another_jobs_record)
OWN, JOB, PROGRAM = cases(test_the_jobs_own_results_are_no_input), cases(test_a_job_id_that_isnt_one_folder_is_refused), cases(test_a_job_without_our_task_program_gets_none)
RUNNER = each(test_a_runner_with_a_live_lease_gets_the_token_of_its_job, ("T2",))
ERROR = "test_what_google_says_in_an_error_reaches_no_log"
BREAKS = [
    ("""    return "'" + s.replace("\\\\", "\\\\\\\\").replace("'", "\\\\'") + "'\"""", """    return "'" + s + "'\"""", RANDOM),
    ('.replace("\\\\", "\\\\\\\\")', "", lambda: test_text_is_escaped()),
    ('if name.endswith("/"):', "if True:", RANDOM), ('if name.endswith("/"):', "if False:", RANDOM),
    ('f"resource.name == {_text(thing)}"', 'f"resource.name.startsWith({_text(thing)})"', WHOLE),
    ("').startsWith({_text(name)})", "').startsWith({_text(name[:-1])})", RANDOM), ("startsWith({_text(thing)}) || ", "startsWith({_text(thing[:-1])}) || ", RANDOM),
    ("rules.append(_rule(bucket, name, READ))", "rules.append(_rule(bucket, name, READ, CREATE))", RANDOM),
    ("rules.append(_rule(bucket, name, READ))", "pass", RANDOM),
    ("rules.append(_rule(results_bucket(d), own, READ, CREATE))", "rules.append(_rule(results_bucket(d), own, CREATE))", RANDOM),
    ("rules.append(_rule(results_bucket(d), own, READ, CREATE))", "rules.append(_rule(results_bucket(d), own, READ))", RANDOM),
    ("rules.append(_rule(results_bucket(d), own, READ, CREATE))", 'rules.append(_rule("strathe-results", own, READ, CREATE))', RANDOM),
    ('f"checkpoints/{job}/", READ, CREATE', 'f"checkpoints/{job}/", CREATE', RANDOM), ('f"checkpoints/{job}/"', 'f"checkpoints/{job}"', RANDOM),
    ('f"checkpoints/{job}/"', '"checkpoints/"', RANDOM), ('own = f"results/{job}/"', 'own = "results/"', RANDOM),
    ('    if d["checkpoint"] is not None:', "    if True:", RANDOM), ('limits.checkpoint_bucket(d["tier"])', '"strathe-checkpoints"', RANDOM),
    ("roles/storage.objectCreator", "roles/storage.objectAdmin", test_no_role_can_overwrite_or_delete),
    ("roles/storage.objectCreator", "roles/storage.objectUser", test_no_role_can_overwrite_or_delete),
    ("restricted = any(", "restricted = all(", cases(test_the_most_restrictive_input_picks_the_results_bucket)),
    ("MAX_RULES = 10", "MAX_RULES = 11", test_seven_inputs_fit_and_nine_dont), ("MAX_RULES = 10", "MAX_RULES = 9", test_seven_inputs_fit_and_nine_dont),
    ("MAX_LENGTH = 2048 ", "MAX_LENGTH = 2049 ", test_a_boundary_has_at_most_2048_characters), ("MAX_LENGTH = 2048 ", "MAX_LENGTH = 2047 ", test_a_boundary_has_at_most_2048_characters),
    ("_need(n <= MAX_LENGTH,", "_need(True,", RANDOM), ('json.dumps(boundary, separators=(",", ":"))', "json.dumps(boundary)", test_a_boundary_has_at_most_2048_characters),
    ('separators=(",", ":"))', 'separators=(",", ":"), ensure_ascii=False)', test_a_boundary_has_at_most_2048_characters),
    ("n = len(options(out))", "n = len(str(out))", test_a_boundary_has_at_most_2048_characters),
    ('[:len(PROGRAM)] == PROGRAM', '[1:3] == PROGRAM[1:]', PROGRAM), ('[:len(PROGRAM)] == PROGRAM', '[:2] == PROGRAM[:2]', PROGRAM),
    ('(d["command"], *d["args"])[:len(PROGRAM)] == PROGRAM', "True", PROGRAM), ('(d["command"], *d["args"])[:len(PROGRAM)] ==', '(d["command"], *d["args"]) ==', PROGRAM),
    ('re.fullmatch(WORK, work[0], re.ASCII)', 'True', test_the_first_argument_is_the_work), ('work[0], re.ASCII)', 'work[0])', test_the_first_argument_is_the_work),
    ('re.fullmatch(WORK,', 're.match(WORK,', test_the_first_argument_is_the_work), ('_need(work and ', '_need(not work or ', test_the_first_argument_is_the_work),
    ('[len(PROGRAM) - 1:][:1]', '[-1:]', test_the_first_argument_is_the_work), ('*)*:[A-Za-z_]', '*)*:[A-Za-z_.]', test_the_first_argument_is_the_work),
    ('project == (validate.CI if d["tier"] == "T1" else validate.STUDIES)', "True", cases(test_a_tier_belongs_to_one_project)),
    ('re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", job)', "job", JOB), (" and job not in validate.NOT_JOBS", "", JOB),
    ('validate.plain(m[2].removesuffix("/"))', "True", PLAIN), ('m[2].removesuffix("/")', 'm[2].rstrip("/")', PLAIN), ("_need(m and ", "_need(not m or ", PLAIN),
    ("validate.OPEN_BUCKETS if project == validate.CI else ", "", cases(test_the_ci_coordinator_gives_nothing_beyond_the_open_tier)),
    ("_need(bucket in allowed,", "_need(True,", cases(test_the_ci_coordinator_gives_nothing_beyond_the_open_tier)),
    ('_need(bucket != "strathe-sealed",', "_need(True,", test_no_runner_reads_the_sealed_set),
    ("name.startswith(own) or ", "", OWN), (' or name.endswith("/") and own.startswith(name)', "", OWN), ("bucket not in validate.OWN_RESULTS or not", "not", RANDOM),
    ('claims.get("iss") == ISSUER and ', "", CLAIMS), (' and claims.get("aud") == audience', "", CLAIMS), ('now.timestamp() < claims["exp"]', "True", CLAIMS),
    ("now.timestamp() < claims", "now.timestamp() <= claims", test_an_identity_token_that_expires_this_very_second_is_over), ('type(claims.get("exp")) is int and now.timestamp() < claims["exp"]', 'now.timestamp() < float(claims["exp"] or 0)', CLAIMS),
    ('claims.get("email_verified") is True', 'claims.get("email_verified")', CLAIMS), ('claims.get("email_verified") is True and ', "", CLAIMS),
    (' and claims.get("email") in settings.runners', "", CLAIMS), ("isinstance(vm, dict) and ", "vm is None or ", CLAIMS),
    ('vm.get("project_id") == settings.project', "True", VM), ("int(dt.datetime.fromisoformat(r[\"reserved_at\"]).timestamp()) <= made", "True", VM), ("type(made) is int and ", "made is None or ", VM),
    ("int(dt.datetime.fromisoformat(r[\"reserved_at\"]).timestamp())", "dt.datetime.fromisoformat(r[\"reserved_at\"]).timestamp()", test_a_vm_made_in_the_second_of_the_reservation_counts), (" and made <= now.timestamp() + 60", "", VM),
    ("bucket not in validate.OWN_RESULTS or in_job and in_job[1] not in validate.NOT_JOBS", "True", RECORDS), (" and in_job[1] not in validate.NOT_JOBS", "", RECORDS),
    ('re.match(r"results/', 're.search(r"results/', RECORDS), ('not name.startswith("job-inputs/")', "True", RECORDS), ('startswith("job-inputs/")', 'startswith("job-inputs")', RECORDS),
    ("settings, clock), nothing)", "settings, clock), nothing)\n    asked = clock()", paused),
    ('re.fullmatch(r"[0-9a-f]{32}", reservation_id)', "True", test_an_unknown_reservation_is_answered_like_another_jobs),
    ("_need(r is not None, nothing)", '_need(r is not None, "there is no such reservation")', test_an_unknown_reservation_is_answered_like_another_jobs),
    ('definition_sha256(d) == r["definition_sha256"]', "True", test_only_the_definition_that_was_reserved_counts),
    ("_need(grant_token(store, reservation_id, runner, settings, clock), nothing)", "grant_token(store, reservation_id, runner, settings, clock)",
     each(test_without_a_live_lease_there_is_none, ({"state": "ENDED"},))),
    ("_need(grant_token(store, reservation_id, runner, settings, clock), nothing)", "pass", RUNNER),
    ("ASK_FOR = 840", "ASK_FOR = 3600", RUNNER), ("ASK_FOR = 840", "ASK_FOR = 900", test_the_life_of_a_token_leaves_a_margin),
    ("clock() < expires <= asked + TOKEN_LIFE", "expires <= asked + TOKEN_LIFE", LIFE), ("clock() < expires", "asked < expires", test_a_token_that_ended_on_the_way_is_not_handed_over), (" <= asked + TOKEN_LIFE", "", LIFE),
    ("isinstance(value, str) and value and ", "value and ", FORM), ("isinstance(value, str) and value and ", "isinstance(value, str) and ", FORM),
    (" and expires.tzinfo is not None", "", test_an_expiry_without_a_time_zone_is_none),
    ("field(repr=False)", "field()", ("test_no_token_reaches_a_log",)), ("type(e).__name__", "str(e)", (ERROR,)),
    ("        failed = type(e).__name__", "        raise Refused(f'token: Google gave none ({type(e).__name__})')", (ERROR,)),
    ("isn't a plain object or folder\"", "{x['uri']} isn't plain\"", cases(test_no_reason_shows_an_inputs_address)),
]


def test_text_is_escaped():
    assert s._text("a'b\\c") == "'a\\'b\\\\c'"


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch, caplog):
    old, new, test = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in tokens.py {SOURCE.count(old)} times"
    if isinstance(test, tuple):                 # needs the log
        named = globals()[test[0]]
        test = lambda: named(caplog)            # noqa: E731
    test()                                      # passes on the real code
    caplog.clear()
    monkeypatch.setitem(globals(), "s", module(SOURCE.replace(old, new)))
    try:
        test()
    except NameError:                           # the break itself is wrong, so it shows nothing
        raise
    except (Exception, pytest.fail.Exception):
        return
    pytest.fail(f"{test} doesn't notice {new!r}")
