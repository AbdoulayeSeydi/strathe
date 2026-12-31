"""T0-11X: services/cloud/compute.py against a stand-in that knows only the calls on Google's pages, and then the whole watchdog on it and on batch.py.
No network. BREAKS, at the end, breaks each rule on purpose and checks that its test notices."""
import copy
import datetime as dt
import importlib.util
import json
import random
import re
import sys
import types
from pathlib import Path
from typing import Any, Callable

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from services.cloud import batch as real_batch  # noqa: E402
from services.coordinator import reservations as rs  # noqa: E402
from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Missing, Transient  # noqa: E402

SOURCE = (ROOT / "services" / "cloud" / "compute.py").read_text(encoding="utf-8")
CONFIG = json.loads((ROOT / "infra" / "projects" / "config.json").read_text(encoding="utf-8"))
PROJECT, REGION = "strathe-ci", CONFIG["compute_region"]
BASE = "https://compute.googleapis.com/compute/v1/"
LINK = "https://www.googleapis.com/compute/v1/"            # Google's own links have this host
T0 = dt.datetime(2027, 1, 5, 12, tzinfo=dt.timezone.utc)
KINDS = ("instances", "disks", "snapshots", "addresses")


def module(source, name="compute_under_test"):
    m = types.ModuleType(name)
    exec(compile(source, f"{name}.py", "exec"), m.__dict__)
    return m


m = module(SOURCE)


class Wrong(BaseException):
    """A request that no page of Google's knows. No adapter catches it by mistake."""


def error(kind, status, reason=""):
    e = kind("made up")
    vars(e).update(status=status, reason=reason)
    return e


class Google:
    """Compute Engine's REST API: {place: [resource]} of each kind, where a place is zones/Z, regions/R or global. sa-watchdog asks."""

    def __init__(self, page=2, account="sa-watchdog"):
        self.has: dict[str, dict[str, list]] = {k: {} for k in KINDS}
        self.asked: list[tuple[str, str]] = []
        self.odd: dict[Any, Any] = {}
        self.before: dict[int, Callable[[], Any]] = {}
        self.page, self.ids = page, 1000
        roles = CONFIG["projects"][PROJECT]["service_accounts"][account]["project_roles"]
        self.may = {p for r in roles for p in CONFIG["roles"].get(r, [])}

    def add(self, kind, name, place=f"zones/{REGION}-a", created=T0, **more):
        self.ids += 1
        x = {"id": str(self.ids), "name": name, "creationTimestamp": created.isoformat(timespec="milliseconds"), "selfLink": f"{LINK}projects/{PROJECT}/{place}/{kind}/{name}", **more}
        self.has[kind].setdefault(place, []).append(x)
        return x

    def disk(self, name, place=f"zones/{REGION}-a", type="pd-balanced", gb=30, **more):
        return self.add("disks", name, place, type=f"{LINK}projects/{PROJECT}/{place}/diskTypes/{type}", sizeGb=str(gb), **more)

    def vm(self, name, *disks, place=f"zones/{REGION}-a", type="n2d-standard-8", **more):
        """With these disks attached; a number is a local SSD of so many GB."""
        x = self.add("instances", name, place, machineType=f"{LINK}projects/{PROJECT}/{place}/machineTypes/{type}", disks=[
            {"type": "SCRATCH", "diskSizeGb": str(d)} if isinstance(d, int) else {"type": "PERSISTENT", "source": d["selfLink"]} for d in disks], **more)
        for d in disks:
            if not isinstance(d, int):
                d.setdefault("users", []).append(x["selfLink"])
        return x

    def need(self, permission):
        if permission not in self.may:
            raise error(Refused, 403, "PERMISSION_DENIED")

    def __call__(self, method, url, query={}, body=None):
        if not url.startswith(f"{BASE}projects/{PROJECT}/") or body is not None or len(self.asked) > 500:
            raise Wrong(url)
        path = url[len(f"{BASE}projects/{PROJECT}/"):]
        self.asked.append((method, path))
        if (action := self.before.pop(len(self.asked), None)):
            action()                                        # what happens elsewhere meanwhile
        if method == "DELETE" and not query and (found := re.fullmatch(r"((?:zones|regions)/[a-z0-9-]+)/disks/([a-z0-9-]+)", path)):
            self.need("compute.disks.delete")
            return self.delete(*found.groups())
        kind = path.split("/")[-1]
        token = query.get("pageToken", "p0")
        if method != "GET" or path not in ("aggregated/instances", "aggregated/disks", "aggregated/addresses", "global/snapshots", f"regions/{REGION}/snapshots") \
                or not set(query) <= {"maxResults", "pageToken"} or not 1 <= query["maxResults"] <= 500 or not re.fullmatch("p[0-9]+", str(token)):
            raise Wrong(path, query)
        self.need(f"compute.{kind}.list")
        start = int(token[1:])
        if isinstance(odd := self.odd.get((path, start)), Exception):
            raise odd
        everywhere = [(place, x) for place, xs in self.has[kind].items() for x in xs]
        if not path.startswith("aggregated/"):
            everywhere = [(place, x) for place, x in everywhere if f"{place}/{kind}" == path]
        part = copy.deepcopy(everywhere[start:start + self.page])
        out: dict = {"kind": "x", "id": "x"}
        if path.startswith("aggregated/"):
            out["items"] = {p: {"warning": {"code": "NO_RESULTS_ON_PAGE", "message": "none"}} for p in ("zones/us-east1-b", f"zones/{REGION}-a")}
            for place, x in part:
                scope = out["items"][place] if kind in out["items"].get(place, {}) else out["items"].setdefault(place, {})
                scope.pop("warning", None)
                scope.setdefault(kind, []).append(x)
        elif part:
            out["items"] = [x for _, x in part]
        if start + self.page < len(everywhere):
            out["nextPageToken"] = f"p{start + self.page}"
        return {**out, **odd} if isinstance(odd, dict) else out if odd is None else odd

    def delete(self, place, name):
        if "delete" in self.odd:
            if isinstance(self.odd["delete"], Exception):
                raise self.odd["delete"]
            return self.odd["delete"]
        for x in self.has["disks"].get(place, []):
            if x["name"] == name:
                if x.get("users"):
                    raise error(Refused, 400, "resourceInUseByAnotherResource")
                self.has["disks"][place].remove(x)
                return {"id": "77", "targetId": x["id"], "status": "RUNNING"}
        raise error(Missing, 404, "notFound")


def compute(g):
    return m.Compute(g, PROJECT, REGION)


def listed(g):
    return {r.name: r for r in compute(g).list()}


def test_one_of_each_kind():
    g = Google()
    boot, data = g.disk("vm-1"), g.disk("vm-1-data", type="pd-ssd", gb=500, labels={"job_id": "a"})
    vm = g.vm("vm-1", boot, data, 375, labels={"job_id": "a"})
    g.disk("left", "regions/us-central1", users=[])
    g.add("snapshots", "s1", "global", diskSizeGb="30"), g.add("snapshots", "s2", f"regions/{REGION}"), g.add("addresses", "ip", "regions/us-central1"), g.add("addresses", "ip6", "global")
    gib, r = 2**30, m.Resource
    assert sorted(compute(g).list(), key=lambda x: x.id) == [
        r("disk", "1001", "vm-1", T0, {}, (vm["selfLink"],), "pd-balanced", 30 * gib), r("disk", "1002", "vm-1-data", T0, {"job_id": "a"}, (vm["selfLink"],), "pd-ssd", 500 * gib),
        r("vm", "1003", "vm-1", T0, {"job_id": "a"}, type="n2d-standard-8", disks=(("pd-balanced", 30 * gib), ("pd-ssd", 500 * gib), ("local-ssd", 375 * gib))),
        r("disk", "1004", "left", T0, {}, (), "pd-balanced", 30 * gib), r("snapshot", "1005", "s1", T0, {}), r("snapshot", "1006", "s2", T0, {}),
        r("address", "1007", "ip", T0, {}), r("address", "1008", "ip6", T0, {})]
    assert g.asked[0][1] == "aggregated/instances"          # before the disks


def test_an_empty_project():
    assert compute(Google()).list() == []


LISTS = ("aggregated/instances", "aggregated/disks", "aggregated/addresses", "global/snapshots", f"regions/{REGION}/snapshots")
A = f"zones/{REGION}-a"
PARTIAL: dict[str, Any] = {"a warning": {"warning": {"code": "UNREACHABLE"}}, "a warning of another form": {"warning": "x"}, "unreachables": {"unreachables": ["zones/us-east1-b"]}, "items": {"items": "x"},
           "a token of another form": {"nextPageToken": 5}, "a token that came before": {"nextPageToken": "p0"}, "no answer": error(Transient, None), "403": error(Refused, 403, "forbidden"),
           "a 404": error(Missing, 404), "a list": []}
SCOPES: dict[str, Any] = {"a scope's warning": {A: {"warning": {"code": "UNREACHABLE"}}}, "a scope's warning with entries": {A: {"warning": {"code": "UNREACHABLE"}, "disks": [], "instances": [], "addresses": []}},
          "a scope of another form": {A: "x"}, "entries of another form": {A: {k: {"x": 1} for k in KINDS}}, "an entry of another form": {A: {k: ["x"] for k in KINDS}}}


def full():
    g = Google()
    for i in range(5):
        g.vm(f"vm-{i}", g.disk(f"d-{i}")), g.add("addresses", f"a-{i}", "global"), g.add("snapshots", f"s-{i}", "global"), g.add("snapshots", f"r-{i}", f"regions/{REGION}")
    return g


@pytest.mark.parametrize("start", [0, 2, 4])
@pytest.mark.parametrize("path", LISTS)
@pytest.mark.parametrize("what", [*PARTIAL, *SCOPES])
def test_a_missing_part_is_never_left_out(path, start, what):
    g = full()
    assert len(compute(g).list()) == 25
    odd = PARTIAL[what] if what in PARTIAL else {"items": SCOPES[what] if path.startswith("agg") else ["x"]}
    g.odd = {(path, start): odd}
    if what == "a token that came before":
        g.odd[path, 0] = {"nextPageToken": "p2" if start else "p0"}
    with pytest.raises((Refused, Transient, Missing)):
        compute(g).list()


@pytest.mark.parametrize("page", [1, 2, 3, 500])
def test_all_pages(page):
    g = full()
    g.page = page
    found = compute(g).list()
    assert {(r.kind, r.name) for r in found} == {(k, f"{p}-{i}") for k, p in (("vm", "vm"), ("disk", "d"), ("address", "a"), ("snapshot", "s"), ("snapshot", "r")) for i in range(5)}
    assert all(r.disks == (("pd-balanced", 30 * 2**30),) for r in found if r.kind == "vm")


@pytest.mark.parametrize("field, value", [("id", None), ("id", ""), ("id", "x1"), ("name", None), ("creationTimestamp", None), ("creationTimestamp", "soon"),
                                          ("creationTimestamp", "2027-01-05T12:00:00"), ("labels", "x"), ("labels", [["a", "b"]])])
@pytest.mark.parametrize("kind", KINDS)
def test_a_resource_that_cant_be_read_is_an_error(kind, field, value):
    g = full()
    x = next(iter(g.has[kind].values()))[3]
    x[field] = value
    with pytest.raises(Refused):
        compute(g).list()


@pytest.mark.parametrize("value", ["x", "-1", "1.5", "", [30]])
def test_a_size_of_another_form(value):
    g = Google()
    g.disk("d")["sizeGb"] = value
    with pytest.raises(Refused):
        compute(g).list()


@pytest.mark.parametrize("value", [5, "", "x/ y", "a/"])
def test_a_type_of_another_form(value):
    g = Google()
    g.disk("d")["type"] = value
    with pytest.raises(Refused):
        compute(g).list()


def test_a_disks_users():
    """() only if Google says nothing: the watchdog deletes such a disk."""
    g = Google()
    for name, users in (("none", None), ("empty", []), ("one", ["vm"]), ("odd", "vm"), ("odd-list", [5])):
        g.disk(name, **({} if users is None else {"users": users}))
    assert {n: r.users for n, r in listed(g).items()} == {"none": (), "empty": (), "one": ("vm",), "odd": None, "odd-list": None}


def test_disks_that_cant_be_joined_are_unknown():
    g = Google()
    good = g.disk("good")
    for name, change in {"missing": {"selfLink": good["selfLink"] + "x"}, "elsewhere": {"selfLink": good["selfLink"].replace(PROJECT, "strathe-studies")},
                         "other-zone": {"selfLink": good["selfLink"].replace(f"{REGION}-a", f"{REGION}-b")}, "no-link": {"selfLink": None}, "bad-link": {"selfLink": 5}}.items():
        g.vm(name, good, {**good, **change})
    g.vm("none")
    untyped, unsized = g.disk("untyped"), g.disk("unsized")
    del untyped["type"], unsized["sizeGb"]
    g.vm("with-untyped", good, untyped), g.vm("with-unsized", good, unsized), g.vm("fine", good, 375)
    regional = g.disk("both", f"regions/{REGION}", type="pd-ssd")
    g.disk("both", type="pd-standard")                      # the same name in a zone
    g.vm("regional", {**regional, "selfLink": f"{BASE}projects/{PROJECT}/regions/{REGION}/disks/both"})        # the other host
    vms = {n: r.disks for n, r in listed(g).items() if r.kind == "vm"}
    assert {n for n, d in vms.items() if d is not None} == {"fine", "regional"}
    assert vms["fine"] == (("pd-balanced", 30 * 2**30), ("local-ssd", 375 * 2**30)) and vms["regional"] == (("pd-ssd", 30 * 2**30),)


def test_one_that_moves_to_the_next_page_counts_once():
    g = full()
    first = g.has["disks"][A][0]
    g.before[5] = lambda: g.has["disks"][A].insert(0, g.has["disks"][A].pop())            # between two pages of the disks
    found = [r for r in compute(g).list() if r.kind == "disk"]
    assert g.asked[4][1] == "aggregated/disks" and len(found) == len({r.id for r in found}) and first["id"] in {r.id for r in found}


@pytest.mark.parametrize("kind", ["vm", "snapshot", "address"])
def test_only_disks_are_deleted(kind):
    g = Google()
    with pytest.raises(ValueError):
        compute(g).delete(m.Resource(kind, "1", "x", T0, {}))
    assert not g.asked


def names(g):
    return [x["name"] for xs in g.has["disks"].values() for x in xs]


def test_delete():
    g = full()
    g.disk("left", f"regions/{REGION}"), g.disk("left")
    ours = [r for r in compute(g).list() if r.name == "left"]
    compute(g).delete(ours[0])
    assert g.asked[-1] == ("DELETE", f"{A}/disks/left") and names(g).count("left") == 1
    n = len(g.asked)
    compute(g).delete(ours[0])                              # it is gone already, and the other one with its name stays
    assert names(g).count("left") == 1 and all(x[0] == "GET" for x in g.asked[n:])
    compute(g).delete(ours[1])
    assert g.asked[-1] == ("DELETE", f"regions/{REGION}/disks/left")
    assert "left" not in names(g) and len(names(g)) == 5


def test_a_disk_that_is_in_use_by_now_stays():
    g = Google()
    d = g.disk("d")
    old = listed(g)["d"]
    g.vm("vm", d)
    for users in (d["users"], "odd"):
        d["users"] = users
        with pytest.raises(Refused):
            compute(g).delete(old)
    assert names(g) == ["d"] and all(x[0] == "GET" for x in g.asked)


def test_a_new_disk_with_the_old_name_stays():
    g = Google()
    g.disk("d")
    old = listed(g)["d"]
    g.has["disks"].clear()
    g.disk("d")
    compute(g).delete(old)
    assert names(g) == ["d"]


def test_deletions_that_go_wrong():
    g = Google()
    d = g.disk("d")
    old = listed(g)["d"]
    wrong: list[Any] = [{"error": {"errors": []}}, {"error": {"errors": [1]}}, {"targetId": "5"}, [], error(Refused, 403, "forbidden"), error(Transient, 503)]
    for odd in wrong:
        g.odd["delete"] = odd
        with pytest.raises((Refused, Transient)):
            compute(g).delete(old)
    g.odd["delete"] = error(Missing, 404, "notFound")       # another one was faster
    compute(g).delete(old)
    g.odd = {("aggregated/disks", 0): PARTIAL["a warning"]}
    with pytest.raises(Refused):
        compute(g).delete(old)
    g.odd.clear()
    d["selfLink"] = d["selfLink"].replace(PROJECT, "strathe-studies")
    n = len(g.asked)
    with pytest.raises(Refused):
        compute(g).delete(old)
    assert all(x[0] == "GET" for x in g.asked[n:]) and names(g) == ["d"]


def test_no_call_needs_a_right_that_the_watchdog_lacks():
    """The stand-in asks config.json at every call. This one shows that it does, and that both projects are alike."""
    g = Google(account="sa-coordinator-ci")
    with pytest.raises(Refused, match="made up"):
        compute(g).list()
    used = {"compute.instances.list", "compute.disks.list", "compute.snapshots.list", "compute.addresses.list", "compute.disks.delete"}
    for project in ("strathe-ci", "strathe-studies"):
        roles = CONFIG["projects"][project]["service_accounts"]["sa-watchdog"]["project_roles"]
        assert used <= {p for r in roles for p in CONFIG["roles"].get(r, [])}


def test_the_wrong_project_or_region():
    for project, region in (("a/b", REGION), (PROJECT, "-"), (PROJECT, "us"), ("", REGION)):
        with pytest.raises(ValueError):
            m.Compute(Google(), project, region)


def test_random_projects():
    """Against a list that is kept by hand. Then every disk without users goes, and nothing else does."""
    zones = [f"zones/{REGION}-{x}" for x in "abc"] + ["zones/europe-west1-b"]
    for seed in range(150):
        rng = random.Random(seed)
        g = Google(page=rng.randint(1, 6))
        vms: dict[str, tuple] = {}
        for i in range(rng.randint(0, 12)):
            place = rng.choice(zones)
            own = [(rng.choice(["pd-ssd", "pd-balanced", "hyperdisk-balanced"]), rng.randint(10, 900)) for _ in range(rng.randint(1, 3))]
            g.vm(f"vm-{i}", *(g.disk(f"vm-{i}-{n}", place, t, gb) for n, (t, gb) in enumerate(own)), place=place)
            vms[f"vm-{i}"] = tuple((t, gb * 2**30) for t, gb in own)
        free = [f"free-{i}" for i in range(rng.randint(0, 6))]
        for name in free:
            g.disk(name, rng.choice([*zones, f"regions/{REGION}"]))
        found = compute(g).list()
        assert {r.name: r.disks for r in found if r.kind == "vm"} == vms, seed
        assert sorted(r.name for r in found if r.kind == "disk" and r.users == ()) == free, seed
        before = set(names(g))
        for r in found:
            if r.kind == "disk" and r.users == ():
                compute(g).delete(r)
        assert set(names(g)) == before - set(free), seed


# ---- the whole watchdog on these clients ----

def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    assert spec and spec.loader
    x = importlib.util.module_from_spec(spec)
    sys.modules[name] = x
    spec.loader.exec_module(x)
    return x


tw = _load("cloud_watchdog_tests", "tests/watchdog/test_watchdog.py")
tb = _load("cloud_batch_tests", "tests/cloud/test_batch.py")


class AnyRequest(real_batch.Batch):
    """The test world's jobs have no real definition, so a made-up request is sent in its place."""

    def create(self, name, spec):
        return super().create(name, tb.spec(name))


TheirWorld: Any = tw.World


@pytest.fixture(autouse=True)
def the_real_module_stays_as_it_is(monkeypatch):
    """The world of test_reservations.py replaces this function in the real reservations.py. The coordinator's tests, which run later, need the real one."""
    monkeypatch.setattr(rs, "_request", rs._request)


class World(TheirWorld):
    """The watchdog's own test world, with my clients in front of the two stand-ins for Google."""

    def __init__(self, **options):
        super().__init__(**options)
        self.google, self.engine = tb.Google(), Google()
        self.batch = AnyRequest(self.google, PROJECT, REGION)
        self.compute = compute(self.engine)
        self.records = real_batch.Tasks(self.google, PROJECT, REGION)

    def attempts(self, job):
        return self.records.attempts(job)

    def begin(self, job_id):
        """A job in Batch with one task that runs from now on, on a VM with its disk. Returns its name."""
        rid = self.reserve(job_id).reservation_id
        r, name = self.doc(rid), rs.job_name(rid)
        assert self.submit(rid) == "SUBMITTED"
        at = self.now.isoformat()
        job = self.google.jobs[REGION, name]
        job["status"]["state"] = "RUNNING"
        self.google.tasks[REGION, name] = [{"name": f"{job['name']}/taskGroups/group0/tasks/0", "status": {"state": "RUNNING", "statusEvents": [{"eventTime": at, "taskState": "RUNNING"}]}}]
        d = [self.engine.disk(f"{job_id}-{i}", type=x["type"], gb=x["size_bytes"] // 2**30, created=self.now, labels={"job_id": job_id}) for i, x in enumerate(r["disks"])]
        self.engine.vm(f"{job_id}-vm", *d, type=r["machine"]["type"], created=self.now, labels={"job_id": job_id})
        return name


def test_the_watchdog_runs_on_these_clients():
    x = World()
    name = x.begin("job-a")
    report = x.run(5 * tw.MIN)
    assert not report.problems and report.heartbeat and not report.cancelled and not x.alerts
    x.google.fail["batch.tasks.list"] = tb.UNCLEAR["503"]
    assert not x.run().heartbeat                            # an incomplete run is never a heartbeat
    x.google.fail.clear()
    x.engine.odd["aggregated/instances", 0] = PARTIAL["a warning"]
    assert not x.run().heartbeat
    x.engine.odd.clear()
    report = x.run(tw.LIFE)                                 # past its deadline
    assert list(report.cancelled) == [name] and x.google.jobs[REGION, name]["status"]["state"] == "CANCELLATION_IN_PROGRESS"


def test_the_watchdog_deletes_a_left_disk_and_cancels_a_foreign_job():
    x = World()
    old = x.now - 3 * tw.HOUR
    x.engine.disk("left", labels={"job_id": "gone"}, created=old, type="pd-ssd", gb=500)
    x.engine.vm("vm", x.engine.disk("used", labels={"job_id": "gone"}, created=old), created=old)
    x.google.add("someone", region="europe-west1")
    report = x.run()
    assert len(report.deleted) == 1 and names(x.engine) == ["used"]
    assert x.google.jobs["europe-west1", "someone"]["status"]["state"] == "CANCELLATION_IN_PROGRESS"
    assert x.raised("europe-west1/someone")


# ---- each rule is needed ----

def partial(path, start, what):
    return lambda: test_a_missing_part_is_never_left_out(path, start, what)


def unread(kind, field, value):
    return lambda: test_a_resource_that_cant_be_read_is_an_error(kind, field, value)


D = "aggregated/disks"
BREAKS: list[tuple[str, str, Callable[[], Any]]] = [
    ('**({"pageToken": token} if token else {})', "", lambda: test_all_pages(2)), ("PAGE = 500", "PAGE = 501", test_an_empty_project),
    ("            if isinstance(a, dict):\n                self._complete(a)\n", "", partial(D, 2, "a warning")), ('part.get("unreachables") or warning', "warning", partial(D, 2, "unreachables")),
    ('and warning.get("code") != "NO_RESULTS_ON_PAGE"', 'and warning.get("code") == "x"', partial(D, 0, "a warning")),
    (' and warning.get("code") != "NO_RESULTS_ON_PAGE"', "", lambda: test_all_pages(2)),
    ("                self._complete(scope)\n", "", partial(D, 2, "a scope's warning")), ("(ValueError, TypeError, AttributeError) as e:\n            raise Refused(f\"Compute Engine's list isn't complete or has another form: {e}\") from None\n        return list(", "KeyError as e:\n            raise Refused(f\"Compute Engine's list isn't complete or has another form: {e}\") from None\n        return list(", partial(D, 2, "a warning")),
    (' if m and m[1] == self.project else None', " if m else None", test_disks_that_cant_be_joined_are_unknown), ("return m[2] if", "return m[2].split('/')[-1] if", test_disks_that_cant_be_joined_are_unknown),
    ('not re.fullmatch(r"[0-9]{1,20}", str(x.get("id"))) or ', "", unread("disks", "id", None)), ('not isinstance(x.get("name"), str) or ', "", unread("disks", "name", None)),
    (" or not isinstance(labels, dict):", ":", unread("disks", "labels", [["a", "b"]])), ("tuple(users or ()) if ok else None", "tuple(users or ())", test_a_disks_users),
    ("isinstance(users, list) and all(isinstance(u, str) for u in users)", "isinstance(users, list)", test_a_disks_users), ("ok = users is None or", "ok =", test_a_disks_users),
    ("disk is None or not disk.type or not disk.size_bytes", "disk is None or not disk.size_bytes", test_disks_that_cant_be_joined_are_unknown),
    ("disk is None or not disk.type or not disk.size_bytes", "disk is None or not disk.type", test_disks_that_cant_be_joined_are_unknown),
    ("                return None\n            out.append((disk", "                continue\n            out.append((disk", test_disks_that_cant_be_joined_are_unknown),
    ("return tuple(out) or None", "return tuple(out)", test_disks_that_cant_be_joined_are_unknown), ('if d.get("type") == "SCRATCH":', "if False:", test_one_of_each_kind),
    ("return int(gb) * GIB", "return int(gb) * 10**9", test_one_of_each_kind), ('r"[0-9]{1,9}"', 'r".*"', lambda: test_a_size_of_another_form("-1")),
    ('r"[a-z0-9.-]+", name', 'r".*", name', lambda: test_a_type_of_another_form("a/")), (', f"regions/{self.region}/snapshots"', "", test_one_of_each_kind), ('("global/snapshots", ', "(", test_one_of_each_kind),
    ('            found += [self._resource("address", x) for x in self._aggregated("addresses")]\n', "", test_one_of_each_kind),
    ("return list({(r.kind, r.id): r for r in found}.values())", "return found", test_one_that_moves_to_the_next_page_counts_once),
    ('        if r.kind != "disk":', "        if False:", lambda: test_only_disks_are_deleted("vm")), ("if d.id == r.id]", "if d.name == r.name]", test_a_new_disk_with_the_old_name_stays),
    ("d.users != () or ", "", test_a_disk_that_is_in_use_by_now_stays), ("d.users != ()", "d.users", test_a_disk_that_is_in_use_by_now_stays), ("d.users != () or place is None", "d.users != ()", test_deletions_that_go_wrong),
    ("        except Missing:\n            return ", "        except KeyError:\n            return ", test_deletions_that_go_wrong), ('or started.get("error"):', "or False:", test_deletions_that_go_wrong),
    ("not isinstance(started, dict) or ", "", test_deletions_that_go_wrong), ('        if str(started.get("targetId", r.id)) != r.id:', "        if False:", test_deletions_that_go_wrong),
    ("        if not same:\n            return\n", "", test_delete),
    ('re.fullmatch(r"[a-z]+-[a-z]+[0-9]+", region)', "region", test_the_wrong_project_or_region), ('not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project) or ', "", test_the_wrong_project_or_region),
]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, test = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in compute.py {SOURCE.count(old)} times"
    test()                                                  # passes on the real code
    monkeypatch.setitem(globals(), "m", module(SOURCE.replace(old, new)))
    try:
        test()
    except NameError:                                       # the break itself is wrong, so it shows nothing
        raise
    except (Exception, Wrong, pytest.fail.Exception):
        return
    pytest.fail(f"nobody notices {new!r}")
