"""T0-11H, part 2: one submission (plan section 2c; the coordinator's half of P-0.3, offline). GitHub, the registry, Cloud Build, Cloud Storage,
Firestore and Batch are stand-ins, so this shows that the logic is right, not that the real services behave as assumed: no P-check is
claimed. The reservations, the renderer, the validator and the forecast are the real ones. BREAKS, at the end, breaks each rule on purpose."""
import copy
import dataclasses
import datetime as dt
import hashlib
import importlib.util
import itertools
import json
import random
import re
import sys
import tempfile
import types
from pathlib import Path
from types import SimpleNamespace as Bag
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "jobs"), str(ROOT / "tests" / "registry"), str(Path(__file__).parent)]
from jobs.schema import limits, validate  # noqa: E402
from scripts import cloud_batch_runner as runner  # noqa: E402
from services.coordinator import cost  # noqa: E402
from services.coordinator import reservations as rs  # noqa: E402
from services.task.storage import Exists, Item, Missing, Transient  # noqa: E402
from test_job_schema import definition as example  # noqa: E402

_spec = importlib.util.spec_from_file_location("submission_standins", ROOT / "tests" / "coordinator" / "test_reservations.py")
assert _spec and _spec.loader
standins = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = standins
_spec.loader.exec_module(standins)
vars(standins)["r"] = rs                                # the stand-ins raise the real module's exceptions

SOURCE = (ROOT / "services" / "coordinator" / "submission.py").read_text(encoding="utf-8")
PRICES = cost.load_prices((ROOT / "jobs" / "prices.yaml").read_text(encoding="utf-8"))
KEEP, GIB, MIN, L = cost.Storage(365, 0), 2**30, dt.timedelta(minutes=1), 1800
START = dt.datetime(2027, 1, 10, 12, tzinfo=dt.timezone.utc)
SHA, OTHER, FORK = "1" * 40, "2" * 40, "3" * 40
IMAGE, IMAGE2 = (f"us-central1-docker.pkg.dev/strathe-ci/strathe/strathe@sha256:{x * 64}" for x in "ab")
OWNER = "owner@example.org"
LIST, MERGED = "job-inputs/pilot-1.json", "results/pilot-1/definition.json"
A, B = "partner_a_flights", "partner_b_pool"


def module(source):
    m = types.ModuleType("submission_under_test")
    sys.modules[m.__name__] = m                 # dataclasses look their module up
    exec(compile(source, "submission.py", "exec"), m.__dict__)
    return m


s = module(SOURCE)


# ---------------------------------------------------------------- the stand-ins

class GitHub:
    """A commit's branches are those in `on`; `compare` answers as GitHub does, seen from the branch's tip."""
    def __init__(self, w):
        self.w, self.tips, self.on = w, {"main": OTHER, "agent/a": SHA}, {SHA: {"agent/a"}, OTHER: {"main", "agent/a"}}
        self.checks = {x: {"total_count": 1, "check_runs": [{"name": runner.CHECK, "app": {"id": runner.APP}, "head_sha": x, "status": "completed",
                                                             "conclusion": "success"}]} for x in (SHA, FORK)}
        self.files = {(SHA, "jobs/prices.yaml"): b"a: 1\n", (SHA, "jobs/README.md"): b"\xff", (SHA, "uv.lock"): b"the lock"}
        for record, more in (("ntnu_ariel", {"kind": "source", "permissions": {"cloud_storage": "allowed"}, "gate": "G2", "licence_scope": "declared_on_dataset"}), (A, {"kind": "partner_source", "held": True}),
                             (B, {"kind": "partner_source", "held": True})):
            self.record(record, **more)

    def record(self, name, **more):
        path = ("main", f"data_registry/sources/{name}.yaml")
        old = yaml.safe_load(self.files[path]) if path in self.files else {"source_id": name, "state": "ACTIVE", "rights_status": "UNRESOLVED", "held": False, "held_since": "2026-12-22", "licence_scope": "none",
                                                                                    "internal_testing": {"permitted": True}}
        self.files[path] = yaml.safe_dump({**old, **more}).encode()

    def branches(self):
        self.w.asked("branches")
        return dict(self.tips)

    def compare(self, base, head):
        self.w.asked("compare")
        if base == head:
            return "identical"
        names = {n for n, tip in self.tips.items() if tip == base}
        return "behind" if names & self.on.get(head, set()) else "diverged"

    def check_runs(self, sha):
        self.w.asked("check_runs")
        return self.checks[sha]

    def folder(self, ref, path):
        self.w.asked("folder")
        return [p.rsplit("/", 1)[1] for r, p in self.files if r == ref and p.rsplit("/", 1)[0] == path]

    def file(self, ref, path):
        self.w.asked("file")
        if (ref, path) not in self.files:
            raise Missing
        return self.files[ref, path]


# What the coordinators may do in the buckets: infra/projects/config.json as T0-32 has it (f2af8e2). {bucket: folders}; list is for the whole bucket
MAY_LIST = {"strathe-results", "strathe-results-restricted"}
MAY_GET = {"strathe-results": ("results/", "ledger/actual/"), "strathe-results-restricted": ("results/",), "strathe-data-partner": ("job-inputs/",)}
MAY_CREATE = {"strathe-results": ("results/", "ledger/actual/", "ledger/spend/"), "strathe-results-restricted": ("results/",)}


class Forbidden(Exception):
    """403. Google's pages don't say whether a missing object is one too for who may not list. Here it is, so that nothing rests on it."""


class Bucket:
    """`fault`: what happens to the next create: refused (Transient, not made) or lost (made, and the answer is lost)."""
    def __init__(self, w):
        self.w, self.all, self.meta, self.fault = w, {}, {}, None

    def put(self, bucket, name, data, codes=None):
        self.all[bucket, name] = data
        self.meta[bucket, name] = {} if codes is None else {"registry-codes": json.dumps(codes)}

    def may(self, rights, bucket, name):
        if not name.startswith(rights.get(bucket, ())) or self.w.project == "strathe-ci" and bucket != "strathe-results":
            raise Forbidden(name)

    def get(self, bucket, name):
        self.w.asked("get")
        self.may(MAY_GET, bucket, name)
        self.look(bucket, name)
        if (bucket, name) not in self.all:
            raise Missing
        return self.all[bucket, name]

    def look(self, bucket, name):
        if (bucket, name) not in self.all and bucket not in MAY_LIST:
            raise Forbidden(name)

    def metadata(self, bucket, name):
        self.w.asked("metadata")
        self.may(MAY_GET, bucket, name)
        self.look(bucket, name)
        if (bucket, name) not in self.all:
            raise Missing
        return dict(self.meta[bucket, name])

    def list(self, bucket, prefix):
        self.w.asked("list")
        if bucket not in MAY_LIST:
            raise Forbidden(prefix)
        return [Item(n, len(x), hashlib.md5(x).hexdigest()) for (b, n), x in sorted(self.all.items()) if b == bucket and n.startswith(prefix)]

    def create(self, bucket, name, data, metadata):
        self.w.steps()
        self.may(MAY_CREATE, bucket, name)
        fault, self.fault = self.fault, None
        if fault == "refused":
            raise Transient
        if (bucket, name) in self.all:
            raise Exists
        self.all[bucket, name], self.meta[bucket, name] = data, dict(metadata)
        self.w.order.append(name)
        self.w.steps()
        if fault == "lost":
            raise Transient


FakeBatch: Any = standins.FakeBatch


class Batch(FakeBatch):
    def __init__(self, w):
        super().__init__(w.steps)
        self.w, self.specs = w, []

    def create(self, name, spec):
        self.w.order.append("batch")
        self.specs.append(copy.deepcopy(spec))
        assert (self.w.where(), MERGED) in self.w.bucket.all or name != spec["jobId"]    # the merged definition comes first
        return super().create(name, "spec")


class World:
    """One project with one job, ready to be submitted."""
    def __init__(self, project="strathe-ci", **changes):
        self.project, self.now, self.steps, self.order, self.calls, self.down = project, START, standins.Steps(), [], [], None
        self.store = standins.FakeStore(self.steps)
        self.store.clock = lambda: self.now
        rs.open_budget(self.store)
        self.github, self.bucket, self.batch = GitHub(self), Bucket(self), Batch(self)
        self.labels = {"org.opencontainers.image.revision": SHA}
        self.images = {IMAGE: self.labels, IMAGE2: self.labels}
        runners = tuple(f"sa-runner-{i:02}@{project}.iam.gserviceaccount.com" for i in range(1, 9))
        settings = rs.Settings(project, "300.00", "20.00", "100.00", 4, MIN, 2 * MIN, runners, network="strathe-jobs", subnetwork="strathe-jobs", address="https://c.example.org")
        self.build = {"id": "b-1", "buildTriggerId": "t-1", "status": "WORKING", "substitutions": {"TAG_NAME": "study-pilot-1", "COMMIT_SHA": SHA},
                      "approval": {"state": "APPROVED", "result": {"decision": "APPROVED", "approverAccount": OWNER, "approvalTime": "2027-01-10T11:58:00.123456789Z"}}}
        self.c = s.Coordinator(self.store, self.batch, self.bucket, self.github, Bag(labels=self.look("labels", self.images)), Bag(get=self.look("build", {"b-1": self.build, "b-2": self.build})),
                               settings, PRICES, KEEP, L, 32, lambda: self.now, s.Studies("t-1", OWNER, ("substitutions", "TAG_NAME"), ("substitutions", "COMMIT_SHA")))
        self.report("one", IMAGE)
        self.define(**changes)

    def look(self, what, answers):
        def get(key):
            self.asked(what)
            return answers[key]
        return get

    def asked(self, what):
        self.steps()
        self.calls.append(what)
        if self.down == what or self.down == len(self.calls):
            raise ConnectionError("secret-name")

    def change(self, **changes):
        self.c = dataclasses.replace(self.c, **changes)

    def report(self, build, image, **changes):
        self.bucket.put("strathe-results", f"results/ci/{SHA}/{build}/build.json", json.dumps({"commit": SHA, "build_id": build, "image": image, "t1_exit": 0, **changes}).encode())

    def define(self, name="pilot-1", **changes):
        """jobs/NAME.yaml of the commit, without what is filled in, and self.sent as the runner sends it."""
        ci = self.project == "strathe-ci"
        d = {**example(), "machine": {"type": "n2-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "Intel Ice Lake"}, "args": ["-m", "services.task.main", "calibration.fit:run"],
             "tier": "T1" if ci else "T2", "approval": "none", "max_estimated_cost_usd": "9.00", "max_cost_usd_hard": "20.00",
             "labels": {"tier": "t1" if ci else "t2", "ledger_claim": "p-2_12"}, "outputs": {"files": example()["outputs"]["files"]},
             "checkpoint": {"interval": 300, "fingerprint_fields": ["inputs"]}}
        if ci:                          # scripts/cloud_batch_runner.py fills in the studies' checkpoint bucket for every tier, so none has one here
            d |= {"checkpoint": None, "max_checkpoint_bytes": 0, "provisioning": "STANDARD", "resource_gate": {**d["resource_gate"], "checkpoint_bytes": 0}}
        d |= changes
        for k in ("git_sha", "image"):
            d.pop(k, None)
        self.github.files[SHA, f"jobs/{name}.yaml"] = yaml.safe_dump(d).encode()
        self.sent = runner.fill_in(copy.deepcopy(d), SHA, IMAGE, "pilot-1")
        return d

    def private(self, *codes, job="pilot-1", meta=None, checkpoint=False, **changes):
        """The definition names these partners' records, and the private list has two files for each. With two partners it has no checkpoint,
        because Google takes no access boundary for all of it: test_a_study_that_could_never_get_its_token."""
        none = {} if checkpoint or len(codes) < 2 else {"checkpoint": None, "max_checkpoint_bytes": 0, "provisioning": "STANDARD", "resource_gate": {**example()["resource_gate"], "checkpoint_bytes": 0}}
        self.define(inputs=[*example()["inputs"], *({"registry_code": c} for c in codes)], approval="human", **none)
        entries = [{"registry_code": c, "uri": f"gs://strathe-data-partner/secret-name/{c}/{i}", "sha256": "c" * 64, "data_use_entry": "use-2", **changes} for c in codes for i in range(2)]
        self.bucket.put("strathe-data-partner", LIST, json.dumps({"job_id": job, "inputs": entries}).encode(), sorted(codes) if meta is None else meta)

    def where(self):
        return "strathe-results-restricted" if ("strathe-results-restricted", MERGED) in self.bucket.all else "strathe-results"

    def submit(self):
        return s.submit_ci(self.c, self.sent) if self.project == "strathe-ci" else s.submit_study(self.c, "b-1")

    def state(self):
        """All that a refusal must leave as it was."""
        return copy.deepcopy((self.store.docs, self.bucket.all, self.bucket.meta, self.batch.all, self.batch.made))

    def budget(self):
        b = self.store.docs["budget/current"]
        return b["committed"], b["holders"], b["runners"]


def put_in(standin, **methods):
    """Other methods for this one object."""
    vars(standin).update(methods)


def study(**changes):
    return World("strathe-studies", **changes)


def refused(world, *reasons):
    """Nothing is held, created or written, and no reason repeats what a partner's data are called."""
    before = world.state()
    got = world.submit()
    assert got.state is None and got.reservation_id is None and got.reasons, got
    text = "; ".join(got.reasons)
    assert all(x in text for x in reasons), text
    assert "secret-name" not in text and OWNER not in text
    assert world.state() == before and world.order == []


def accepted(world):
    got = world.submit()
    assert got.state == "SUBMITTED" and got.reasons == (), got
    return world.store.docs[f"reservations/{got.reservation_id}"], got.reservation_id


# ---------------------------------------------------------------- a job that is right

def test_a_job_in_ci():
    """Every document and object that it leaves, and their order."""
    w = World()
    r, rid = accepted(w)
    assert w.order == [MERGED, "batch", "ledger/spend/pilot-1.json"]
    assert w.bucket.all["strathe-results", MERGED] == limits.encode(w.sent) and w.bucket.meta["strathe-results", MERGED] == {"registry-codes": "[]"}
    assert json.loads(w.bucket.all["strathe-results", "ledger/spend/pilot-1.json"]) == {
        "job_id": "pilot-1", "reservation_id": rid, "e": r["e"], "w": r["w"], "deadline": "2027-01-10T13:30:00+00:00", "l_watch_s": 1800, "approval": None, "batch_job_uid": "uid-0"}
    assert r["state"] == "SUBMITTED" and r["definition_sha256"] == rs.definition_sha256(w.sent) and w.budget() == (r["w"], [rid], {r["runner"]: rid})
    (spec,) = w.batch.specs
    assert spec["jobId"] == f"rsv-{rid}" and spec["parent"] == "projects/strathe-ci/locations/us-central1"
    assert spec["job"]["taskGroups"][0]["taskSpec"]["runnables"][-1]["container"]["imageUri"] == IMAGE


def test_a_study():
    w = study()
    r, rid = accepted(w)
    assert r["approval"] == {"approver": OWNER, "time": "2027-01-10T11:58:00Z", "build_id": "b-1"}
    assert w.store.docs["approvals/b-1"] == {"reservation_id": rid}
    d = json.loads(w.bucket.all["strathe-results", MERGED])
    assert (d["image"], d["git_sha"], d["labels"]["job_id"], d["tier"]) == (IMAGE, SHA, "pilot-1", "T2")
    assert w.batch.specs[0]["parent"].startswith("projects/strathe-studies/")
    assert json.loads(w.bucket.all["strathe-results", "ledger/spend/pilot-1.json"])["approval"]["build_id"] == "b-1"


def test_a_study_on_partner_data():
    """The merged definition and its codes go into the restricted bucket, and nowhere else is an address of the partner's."""
    w = study()
    w.private(B, A)
    r, rid = accepted(w)
    raw = w.bucket.all["strathe-results-restricted", MERGED]
    assert w.bucket.meta["strathe-results-restricted", MERGED] == {"registry-codes": json.dumps([A, B])}
    assert [x["rights_record"] for x in json.loads(raw)["inputs"]] == ["ntnu_ariel", B, B, A, A] and rs.definition_sha256(json.loads(raw)) == r["definition_sha256"]
    assert ("strathe-results", MERGED) not in w.bucket.all
    assert "secret-name" not in json.dumps([w.store.docs, w.batch.specs]) + w.bucket.all["strathe-results", "ledger/spend/pilot-1.json"].decode()


def test_a_study_that_could_never_get_its_token():
    """The same study with a checkpoint. Its VMs would run and be refused at every request, so nothing is reserved for it. refused() looks at that."""
    w = study()
    w.private(B, A, checkpoint=True)
    refused(w, "its access rules take ", " characters, and Google takes 2048; fewer inputs, or shorter names, help")


# ---------------------------------------------------------------- the commit, T1 and the image

def one_run(w, **changes): w.github.checks[SHA]["check_runs"][0].update(changes)
def of_a_fork(w): w.sent["git_sha"] = w.build["substitutions"]["COMMIT_SHA"] = FORK
def gone(w): w.github.tips = {"main": OTHER}


COMMIT = {
    "no SHA": (lambda w: (w.sent.update(git_sha="main"), w.build["substitutions"].update(COMMIT_SHA="main")), "isn't a full SHA"),
    "a short SHA": (lambda w: (w.sent.update(git_sha=SHA[:12]), w.build["substitutions"].update(COMMIT_SHA=SHA[:12])), "isn't a full SHA"),
    "a fork's commit": (of_a_fork, "isn't on a branch of the repository"),
    "its branch is gone": (gone, "isn't on a branch of the repository"),
    "no branches": (lambda w: w.github.tips.clear(), "isn't on a branch"),
    "T1 failed": (lambda w: one_run(w, conclusion="failure"), "strathe-t1: completed, failure"),
    "T1 is running": (lambda w: one_run(w, status="in_progress", conclusion=None), "strathe-t1: in_progress"),
    "another app": (lambda w: one_run(w, app={"id": 1}), "no complete answer"),
    "T1 never ran": (lambda w: w.github.checks.update({SHA: {"total_count": 0, "check_runs": []}}), "no complete answer"),
    "an answer without its fields": (lambda w: w.github.checks.update({SHA: {}}), "strathe-t1: the lookup failed (KeyError)"),
    "another label": (lambda w: w.labels.update({"org.opencontainers.image.revision": OTHER}), "the image: its label"),
    "no label": (lambda w: w.labels.clear(), "the image: its label"),
    "no such image": (lambda w: w.images.clear(), "the image: the lookup failed (KeyError)"),
    "T1 failed in this image": (lambda w: w.report("one", IMAGE, t1_exit=1), "image"),
    "an exit code that is false": (lambda w: w.report("one", IMAGE, t1_exit=False), "image"),
    "no exit code": (lambda w: w.report("one", IMAGE, t1_exit=None), "image"),
    "a report of another commit": (lambda w: w.report("one", IMAGE, commit=OTHER), "image"),
    "no report": (lambda w: w.bucket.all.clear(), "image"),
    "a report that isn't JSON": (lambda w: w.bucket.put("strathe-results", f"results/ci/{SHA}/one/build.json", b'{"t1_exit": ,'), "image"),
    "a report that is a list": (lambda w: w.bucket.put("strathe-results", f"results/ci/{SHA}/one/build.json", b"[]"), "image"),
    "a report without an image": (lambda w: w.report("one", None), "image"),
    "a report in a deeper folder only": (lambda w: (w.report("a/b", IMAGE), w.bucket.all.pop(("strathe-results", f"results/ci/{SHA}/one/build.json"))), "image"),
}


@pytest.mark.parametrize("project", ["strathe-ci", "strathe-studies"])
@pytest.mark.parametrize("name", COMMIT)
def test_the_commit_t1_and_the_image(name, project):
    change, why = COMMIT[name]
    w = World(project)
    change(w)
    refused(w, why)


def test_the_commit_may_be_on_any_branch_and_below_its_tip():
    w = World()
    w.github.tips = {"main": OTHER, "b": "4" * 40, "a": "5" * 40}
    w.github.on[SHA] = {"b"}
    accepted(w)
    assert w.calls.count("compare") == 3


def test_a_failed_build_beside_a_good_one():
    """Two images can carry the commit's label. T1 passed one of them."""
    for other in ({"t1_exit": 1}, {"t1_exit": 99}, {"image": None}):
        w = World()
        w.report("two", **{"image": IMAGE2, **other})
        accepted(w)
        w = study()
        w.report("two", **{"image": IMAGE2, **other})
        accepted(w)
    w = World()                                         # the runner says which, and T1 failed in it
    w.report("one", IMAGE, t1_exit=1)
    w.report("two", IMAGE2)
    refused(w, "no build.json of the commit names it")


def test_an_image_that_isnt_text():
    """A reason, not a crash (validation log, 30 Dec 2026, low)."""
    odd: tuple = ([], [IMAGE], {}, {"a": IMAGE}, None, 1, True, 1.5, "")
    for image in odd:
        w = World()
        w.sent["image"] = image
        refused(w, "the image: no build.json of the commit names it")


def test_two_good_images():
    """In strathe-ci the definition names one. A study can't, so it is refused."""
    w = World()
    w.report("two", IMAGE2)
    accepted(w)
    w = study()
    w.report("two", IMAGE2)
    refused(w, "T1 passed 2 images")
    w = study()
    w.report("two", IMAGE)                              # built twice, the same
    accepted(w)


# ---------------------------------------------------------------- the definition

def test_what_the_runner_sends_must_be_the_commits():
    for change in (lambda d: d.update(purpose="something else"), lambda d: d.update(task_count=9), lambda d: d["machine"].update(vcpu=4.0),
                   lambda d: d["network"].update(external_ip=0), lambda d: d.update(more=1), lambda d: d.pop("purpose"), lambda d: d["outputs"].update(prefix="results/x/")):
        w = World()
        change(w.sent)
        refused(w, "no jobs/NAME.yaml of its commit gives it")
    wrong: tuple = (None, [], "x", {}, {"labels": []}, {"labels": {"job_id": "pilot-1"}})
    for sent in wrong:
        w = World()
        w.sent = sent
        refused(w, "the ")


def test_the_file_may_have_any_name_in_ci_only():
    w = World()
    w.github.files[SHA, "jobs/other_1.yaml"] = w.github.files.pop((SHA, "jobs/pilot-1.yaml"))
    accepted(w)
    w = World()                                         # files before it that are no definitions
    w.github.files = {**{(SHA, f"jobs/{i}.yaml"): raw for i, raw in enumerate((b"\xff", b"a: [", b"- 1", b"", b"labels: 1", b"image: x", b"git_sha: x"))}, **w.github.files}
    accepted(w)
    for name in ("jobs/a.b.yaml", "jobs/pilot-1.yml", "jobs/x/pilot-1.yaml"):
        w = World()
        w.github.files[SHA, name] = w.github.files.pop((SHA, "jobs/pilot-1.yaml"))
        refused(w, "no jobs/NAME.yaml")
    w = study()
    w.github.files[SHA, "jobs/other.yaml"] = w.github.files.pop((SHA, "jobs/pilot-1.yaml"))
    refused(w, "the commit has no jobs/pilot-1.yaml")


@pytest.mark.parametrize("project", ["strathe-ci", "strathe-studies"])
def test_the_file_leaves_out_what_is_filled_in(project):
    for field in ({"image": IMAGE}, {"git_sha": SHA}):
        w = World(project)
        raw = yaml.safe_load(w.github.files[SHA, "jobs/pilot-1.yaml"])
        w.github.files[SHA, "jobs/pilot-1.yaml"] = yaml.safe_dump({**raw, **field}).encode()
        refused(w, "the definition: ")
    for raw in (b"\xff", b"a: [", b"a: 1\na: 2\n", b"- 1\n", b""):
        w = World(project)
        w.github.files[SHA, "jobs/pilot-1.yaml"] = raw
        refused(w, "the definition: ")


@pytest.mark.parametrize("project", ["strathe-ci", "strathe-studies"])
@pytest.mark.parametrize("changes,why", [
    ({"task_count": 0}, "task_count"), ({"provisioning": "FLEX"}, "provisioning"), ({"args": ["-m", "study"]}, "isn't our task program"),
    ({"args": ["-m", "services.task.main", "--finalize"]}, "module:function"),
    ({"max_estimated_cost_usd": "0.01"}, "max_estimated_cost_usd"), ({"max_cost_usd_hard": "0.01"}, "max_cost_usd_hard"), ({"labels": {"tier": "t3", "ledger_claim": "p-2_12"}}, "tier")])
def test_every_rule_of_the_definition_is_asked(project, changes, why):
    refused(World(project, **changes), why)


def test_the_tier_decides_the_project():
    refused(World(tier="T2", labels={"tier": "t2", "ledger_claim": "p-2_12"}), "its tier doesn't run in this project")
    none = {k: World().sent[k] for k in ("checkpoint", "max_checkpoint_bytes", "provisioning", "resource_gate")}
    refused(study(tier="T1", labels={"tier": "t1", "ledger_claim": "p-2_12"}, **none), "its tier doesn't run in this project")
    w = World()
    assert s.submit_study(w.c, "b-1").reasons == ("the project: this way is strathe-studies's only",)
    w = study()
    assert s.submit_ci(w.c, w.sent).reasons == ("the project: this way is strathe-ci's only",)


def test_the_quota():
    """10 tasks, 4 at a time, on 4 vCPUs."""
    for quota, fits in ((16, True), (15, False)):
        w = World()
        w.change(cpu_quota=quota)
        accepted(w) if fits else refused(w, "16 vCPUs at once, and the project may use 15")
    refused(World(task_count=2, parallelism=4), "more than task_count")


# ---------------------------------------------------------------- a study's build

BUILD = {
    "another build": (lambda b: b.update(id="b-9"), "gave another one"), "another trigger": (lambda b: b.update(buildTriggerId="t-2"), "studies trigger didn't start it"),
    "no trigger": (lambda b: b.pop("buildTriggerId"), "studies trigger"),
    **{f"status {x}": (lambda b, x=x: b.update(status=x), "isn't running") for x in ("PENDING", "QUEUED", "SUCCESS", "FAILURE", "CANCELLED", None)},
    **{f"state {x}": (lambda b, x=x: b["approval"].update(state=x), "isn't approved") for x in ("PENDING", "REJECTED", "CANCELLED", None)},
    "rejected": (lambda b: b["approval"]["result"].update(decision="REJECTED"), "isn't approved"), "no decision": (lambda b: b["approval"]["result"].pop("decision"), "isn't approved"),
    "no approval": (lambda b: b.pop("approval"), "isn't approved"), "no result": (lambda b: b["approval"].pop("result"), "isn't approved"), "a list": (lambda b: b.update(approval=[1]), "isn't approved"),
    "somebody else": (lambda b: b["approval"]["result"].update(approverAccount="other@example.org"), "another account approved it"),
    "nobody": (lambda b: b["approval"]["result"].pop("approverAccount"), "another account approved it"),
    **{f"time {x}": (lambda b, x=x: b["approval"]["result"].update(approvalTime=x), "has no time") for x in (None, "", "yesterday", "2027-01-10T11:58:00", "2027-01-10T11:58:00+01:00", "2027-01-10T11:58:00Z\n")},
    **{f"tag {x}": (lambda b, x=x: b["substitutions"].update(TAG_NAME=x), "isn't study-<job_id>") for x in (None, "", "pilot-1", "study-", "study-Pilot", "study-a/b", "xstudy-pilot-1", "study-pilot-1\n", "study-" + "a" * 64)},
    "another job's tag": (lambda b: b["substitutions"].update(TAG_NAME="study-pilot-2"), "no jobs/pilot-2.yaml"),
}


@pytest.mark.parametrize("name", BUILD)
def test_the_build(name):
    change, why = BUILD[name]
    w = study()
    change(w.build)
    refused(w, why)


def test_what_isnt_set_or_known_refuses_every_study():
    """The approver's account comes with the deployment (A-103), and where a build names its tag is unknown until the first one (A-101)."""
    for change in ({"approver": ""}, {"trigger_id": ""}, {"approver": None}, {"tag": ()}, {"commit": ()}):
        w = study()
        w.change(studies=dataclasses.replace(w.c.studies, **change))
        refused(w, "studies: ")
    w = study()
    w.change(studies=s.Studies())
    refused(w, "studies: ")
    w.build["approval"]["result"].pop("approverAccount")            # nobody approved, and nobody is set: still no match
    refused(w, "studies: ")


def test_a_malformed_build_id_isnt_looked_up():
    w = study()
    for bad in ("", "a/b", "../b-1", "b-1\n", None, 1, "b" * 65):
        assert s.submit_study(w.c, bad).reasons == ("the build: its ID is malformed",)
    assert "build" not in w.calls


def test_an_approval_counts_for_one_job():
    """The same build can't be used for a second job, not even if its tag has been moved meanwhile."""
    w = study()
    accepted(w)
    w.github.files[SHA, "jobs/pilot-2.yaml"] = w.github.files[SHA, "jobs/pilot-1.yaml"]
    w.build["substitutions"]["TAG_NAME"] = "study-pilot-2"
    w.order.clear()
    refused(w, "the approval of build b-1 was used already")


# ---------------------------------------------------------------- the private list, the codes and the rights

def test_the_private_list():
    def meta(w, value): w.bucket.meta["strathe-data-partner", LIST] = value
    def none(bucket, name):
        if bucket == "strathe-data-partner":
            raise Missing
    for change, why in ((lambda w: w.bucket.all.pop(("strathe-data-partner", LIST)), "the private list: the lookup failed (Forbidden)"),
                        (lambda w: (w.bucket.all.pop(("strathe-data-partner", LIST)), put_in(w.bucket, look=none)), "there is none, but the definition names partner data"),
                        (lambda w: w.bucket.all.update({("strathe-data-partner", LIST): b'{"secret-name'}), "it isn't JSON"),
                        (lambda w: w.bucket.all.update({("strathe-data-partner", LIST): b"\xffsecret-name"}), "it isn't JSON"), (lambda w: w.bucket.all.update({("strathe-data-partner", LIST): b"null"}), "it is empty"),
                        (lambda w: w.private(A, job="pilot-2"), "it is another job's"), (lambda w: w.private(A, uri="gs://strathe-data-open/secret-name"), "the private list: "),
                        (lambda w: w.private(A, meta=[A, B]), "its metadata names other"), (lambda w: w.private(A, meta=[]), "its metadata names other"), (lambda w: meta(w, {}), "doesn't say whose data"),
                        (lambda w: meta(w, {"registry-codes": A}), "doesn't say whose data"), (lambda w: meta(w, {"registry-codes": "{}"}), "doesn't say whose data"),
                        (lambda w: meta(w, {"registry-codes": '["secret-name"]'}), "doesn't say whose data"), (lambda w: meta(w, {"registry-codes": "[1]"}), "doesn't say whose data")):
        w = study()
        w.private(A)
        change(w)
        refused(w, why)
    w = study()                                         # a list, and the definition names no partner
    w.private(A)
    w.define()
    refused(w, "names 1 codes that the definition doesn't")


def test_partner_data_never_in_ci():
    w = World()
    w.private(A)
    w.sent = runner.fill_in(yaml.safe_load(w.github.files[SHA, "jobs/pilot-1.yaml"]), SHA, IMAGE, "pilot-1")
    real = w.bucket.get

    def get(bucket, name):
        assert "partner" not in bucket                  # it isn't even read
        return real(bucket, name)
    put_in(w.bucket, get=get)
    refused(w, "strathe-ci runs no job on partner data")
    assert "metadata" not in w.calls


def earlier(where="strathe-results", **more):
    return {"inputs": [{"uri": f"gs://{where}/results/old/a.json", "sha256": "d" * 64, "rights_record": None, "data_use_entry": None, **more}]}


def made_from(*records, jobs=(), place=None):
    """An earlier job's definition.json, as far as it is read: its own data and the earlier jobs that it read."""
    own = [{"uri": f"gs://strathe-data-{'partner' if x in (A, B) else 'open'}/secret-name/{x}", "sha256": "d" * 64, "rights_record": x, "data_use_entry": "x"} for x in records]
    ours = [{"uri": f"gs://{(place or {}).get(j, 'strathe-results')}/results/{j}/a.json", "sha256": "d" * 64, "rights_record": None, "data_use_entry": None} for j in jobs]
    return json.dumps({"inputs": own + ours}).encode()


def again(w):
    """The same world for another job_id's sake: what the last call left is taken away."""
    fresh = study()
    fresh.github, fresh.bucket.all, fresh.bucket.meta = w.github, {k: v for k, v in w.bucket.all.items() if k[1] != MERGED and "ledger/" not in k[1]}, dict(w.bucket.meta)
    fresh.github.w = fresh
    fresh.change(github=w.github)
    return fresh


def fail_at(w, n, late):
    """The store's n-th transaction of the next call fails, before or after its commit. False if a call has fewer."""
    probe = World(w.project)
    count, real = [0], probe.store.run
    put_in(probe.store, run=lambda change: (count.__setitem__(0, count[0] + 1), real(change))[1])
    probe.submit()
    run = w.store.run

    def broken(change, at=[0]):
        at[0] += 1
        if at[0] == n and not late:
            raise ConnectionError("secret-name")
        result = run(change)
        if at[0] == n:
            raise ConnectionError("secret-name")
        return result
    put_in(w.store, run=broken)
    return n <= count[0]


def fail_in(w, name, late):
    """The store fails once, in this function of reservations.py."""
    real, run = getattr(rs, name), w.store.run

    def act(store, *args):
        def broken(change):
            put_in(w.store, run=run)
            if late:
                run(change)
            raise ConnectionError("secret-name")
        setattr(rs, name, real)
        put_in(w.store, run=broken)
        return real(store, *args)
    setattr(rs, name, act)


def test_our_own_earlier_results_bring_their_codes():
    w = World(**earlier())
    w.bucket.put("strathe-results", "results/old/definition.json", made_from(), [])
    accepted(w)
    assert w.bucket.meta["strathe-results", MERGED] == {"registry-codes": "[]"}
    for change, why in ((lambda w: None, "an earlier job's definition: it isn't there"), (lambda w: w.bucket.put("strathe-results", "results/old/definition.json", made_from()), "doesn't say whose data"),
                        (lambda w: w.bucket.put("strathe-results", "results/old/definition.json", made_from(), [A]), "its results are in the open bucket")):
        w = World(**earlier())
        change(w)
        refused(w, why)
    w = study()                                         # a restricted one: named by code, and it was made from two partners' data
    w.private(A, uri="gs://strathe-results-restricted/results/old/secret-name")
    entries = json.loads(w.bucket.all["strathe-data-partner", LIST])
    entries["inputs"].pop()
    w.bucket.all["strathe-data-partner", LIST] = json.dumps(entries).encode()
    refused(w, "an earlier job's definition: it isn't there")
    w.bucket.put("strathe-results-restricted", "results/old/definition.json", made_from(), [A, B])
    w.github.record(B, state="WITHDRAWN")               # a partner's withdrawal reaches what was made from its data
    refused(w, f"the data-rights record {B}: it is 'WITHDRAWN'")
    w.github.record(B, state="ACTIVE")
    accepted(w)
    assert w.bucket.meta["strathe-results-restricted", MERGED] == {"registry-codes": json.dumps([A, B])}
    w.bucket.put("strathe-results-restricted", "results/old/definition.json", made_from(B), [])     # its metadata forgot a partner that it names
    accepted(w := again(w))
    assert w.bucket.meta["strathe-results-restricted", MERGED] == {"registry-codes": json.dumps([A, B])}
    w = World(**earlier())
    w.bucket.put("strathe-results", "results/old/definition.json", made_from(A), [])
    refused(w, "its results are in the open bucket")


def test_nothing_new_from_refused_data():
    """An open source's record is found however many jobs back (physics log, 7b865cf, medium)."""
    for back in (1, 2, 3, 40):
        for change, why in (({}, None), ({"rights_status": "REFUSED"}, "REFUSED"), ({"state": "WITHDRAWN"}, "WITHDRAWN"), ({"permissions": {"cloud_storage": "not_allowed"}}, "doesn't permit")):
            w = World(**earlier())
            jobs = ["old", *(f"old-{i}" for i in range(1, back))]
            for job, before in zip(jobs, [*jobs[1:], None]):
                w.bucket.put("strathe-results", f"results/{job}/definition.json", made_from(jobs=[before]) if before else made_from("ntnu_ariel"), [])
            w.github.record("ntnu_ariel", **change)
            if why:
                refused(w, "the data-rights record ntnu_ariel", why)
            else:
                accepted(w)
                assert w.bucket.meta["strathe-results", MERGED] == {"registry-codes": "[]"}         # a deletion reads it as partners' codes
    w = World(**earlier())                              # the last one of the chain is gone
    w.bucket.put("strathe-results", "results/old/definition.json", made_from(jobs=["older"]), [])
    refused(w, "an earlier job's definition: it isn't there")


BAD_INPUTS: dict = {
    "a record that is a path": {"rights_record": "../secret-name"}, "a record that is a number": {"rights_record": 1}, "an unknown field": {"secret-name": 1}, "no address": {"uri": "secret-name"},
    "a file of ours outside results/": {"uri": "gs://strathe-results/ledger/secret-name/x"}, "a file beside the jobs": {"uri": "gs://strathe-results/results/secret-name"}}
BAD_DEFINITIONS = {
    "not JSON": b"secret-name", "a key twice": b'{"inputs": [], "inputs": []}', "nested too deeply": b"[" * 100000, "a list": b"[]", "null": b"null", "no inputs": b"{}",
    "inputs that are no list": b'{"inputs": "secret-name"}', "an input that is no object": b'{"inputs": ["secret-name"]}',
    **{k: json.dumps({"inputs": [{"uri": "gs://strathe-data-open/a", "sha256": "d" * 64, "rights_record": "ntnu_ariel", "data_use_entry": "x", **v}]}).encode() for k, v in BAD_INPUTS.items()}}


@pytest.mark.parametrize("kind", BAD_DEFINITIONS)
def test_an_earlier_definition_that_cant_be_read(kind):
    w = World(**earlier())
    w.bucket.put("strathe-results", "results/old/definition.json", BAD_DEFINITIONS[kind], [])
    refused(w, "an earlier job's definition: ", "isn't below" if kind.startswith("a file") else "its inputs can't be read")


def test_random_families_of_jobs():
    """Up to 8 jobs, each made from open sources, partners' data and any earlier jobs. The answer is worked out a second time, by going through all
    pairs until nothing changes any more: the codes, the records, and whether the job may run."""
    ends: dict = {}
    for seed in range(1500):
        rng = random.Random(f"1234/{seed}")
        w = study()
        for record in ("ntnu_ariel", "ooi", A, B):
            partner = record in (A, B)
            w.github.record(record, kind="partner_source" if partner else "source", held=True, **({} if partner else {"gate": "G1"}), permissions={"cloud_storage": "allowed"},
                            rights_status="REFUSED" if rng.random() < 0.15 else "UNRESOLVED")
        inputs: dict = {}
        truth: dict = {}
        for i in range(rng.randint(1, 8)):
            before = rng.sample(sorted(truth), rng.randint(0, min(3, len(truth))))
            own = set(rng.sample(["ntnu_ariel", "ooi", A, B], rng.choice([0, 1, 1, 2])))
            truth[f"j{i}"] = own | {x for j in before for x in truth[j]}
            inputs[f"j{i}"] = (sorted(own), before)
        forgot = rng.random() < 0.1
        place = {j: "strathe-results-restricted" if x & {A, B} else "strathe-results" for j, x in truth.items()}
        last = f"j{len(truth) - 1}"
        for j, (names, before) in inputs.items():
            codes = sorted(truth[j] & {A, B})
            if forgot and j == last and place[j] != "strathe-results":
                place[j] = "strathe-results"            # a mistake that must be noticed
            w.bucket.put(place[j], f"results/{j}/definition.json", made_from(*names, jobs=before, place=place), codes)
        d = {"inputs": json.loads(made_from(jobs=[last], place=place))["inputs"]}
        want = "open" if place[last] == "strathe-results" and truth[last] & {A, B} else "refused" if any(b"REFUSED" in w.github.files["main", f"data_registry/sources/{x}.yaml"] for x in truth[last]) else "fine"
        try:
            codes, records = s.origins(w.bucket, d)
            assert (codes, records) == (sorted(truth[last] & {A, B}), sorted(truth[last]))
            s.check_rights(w.github, records)
            got = "fine"
        except cost.Refused as why:
            got = "open" if "open bucket" in str(why) else "refused" if "'REFUSED'" in str(why) else str(why)
        assert got == want, seed
        assert w.calls.count("get") <= len(truth)       # each job once
        ends[got] = ends.get(got, 0) + 1
    assert set(ends) == {"open", "refused", "fine"} and min(ends.values()) > 25, ends


def test_the_store_fails_once():
    """Each transaction of a submission, before and after its commit. The caller gets an answer without the error's text, and the same call again gives
    one job (physics log, 7b865cf, low)."""
    seen = set()
    for project in ("strathe-ci", "strathe-studies"):
        for late in (False, True):
            for n in range(1, 50):
                w = World(project)
                if not fail_at(w, n, late):
                    break
                got = w.submit()
                assert "secret-name" not in "".join(got.reasons) and "ConnectionError" in "".join(got.reasons), (n, late, got)
                seen.add((got.state, got.reservation_id is None))
                if got.state is None:                   # refused before anything was reserved
                    assert not [p for p in w.store.docs if p.startswith("reservations/")]
                again = w.submit()
                assert again.state == "SUBMITTED" and again.reasons == () and len(w.batch.made) == 1 and len(w.budget()[1]) == 1
            assert n > 5
    assert seen == {(None, True), ("RESERVED", True), ("RESERVED", False), ("SUBMITTED", False)}


def test_the_store_fails_while_giving_back():
    """The reason stays, and so does the reservation, until the next call or recover() gives it back."""
    for late in (False, True):
        for again in (True, False):
            w = World()
            w.change(settings=dataclasses.replace(w.c.settings, network=""))
            real = rs.give_back
            fail_in(w, "give_back", late)
            got = w.submit()
            assert got.state == "RESERVED" and got.reservation_id and "network" in got.reasons[0] and got.reasons[1] == "giving the reservation back failed (ConnectionError)"
            assert rs.give_back is real
            if again:
                assert w.submit().state is None
            else:
                for _ in range(3):
                    w.now += 11 * MIN
                    rs.recover(w.store, w.batch, w.c.settings, w.c.clock)
            assert cost.money(w.budget()[0]) == 0 and w.budget()[1] == [] and not w.batch.made


@pytest.mark.parametrize("record", ["ntnu_ariel", A])
def test_the_rights(record):
    path, partner = ("main", f"data_registry/sources/{record}.yaml"), record == A
    wrong: tuple = (({"state": "WITHDRAWN"}, "WITHDRAWN"), ({"state": "BLOCKED_RIGHTS"}, "BLOCKED_RIGHTS"), ({"state": None}, "it is"), ({"rights_status": "REFUSED"}, "REFUSED"), ({"rights_status": None}, "it is"),
                        ({"source_id": "other"}, "it is another one"), ({"kind": "source" if partner else "partner_source"}, "of another kind"),
                        *(({"permissions": {"cloud_storage": x}, "internal_testing": {"permitted": not partner}}, "doesn't permit storage and processing in the cloud") for x in ("not_allowed", "Unknown", None, ["allowed"])),
                        ({"permissions": "x", "internal_testing": "x"}, "doesn't permit"), ({"permissions": {}, "internal_testing": {}}, "doesn't permit"), ({"internal_testing": {"permitted": "yes"}, "permissions": {}}, "doesn't permit"))
    for change, why in wrong:
        w = study()
        w.private(A)
        w.github.record(record, **change)
        refused(w, f"the data-rights record {record}", why)
    for raw, why in ((None, "there is none"), (b"\xff", "can't be read"), (b"a: [", "can't be read"), (b"[]", "it is another one")):
        w = study()
        w.private(A)
        del w.github.files[path]
        w.github.files[SHA, path[1]] = b"the job's own commit doesn't count"
        if raw is not None:
            w.github.files[path] = raw
        refused(w, why)
    w = study()
    w.private(A)
    w.github.record(record, rights_status="CLEARED", licence_scope="explicit_data")
    if partner:                                         # its record can't hold the evidence for that yet, and the registry refuses it too
        refused(w, "it hasn't passed G2")
        w.github.record(record, rights_status="UNRESOLVED", held_since="2026-12-23")
        refused(w, "it hasn't passed G2")               # new data, whatever licence it claims
        w.github.record(record, held_since="2026-12-22")
    accepted(w)


HELD = [(True, "2026-12-21"), (True, "2026-12-22"), (True, "2026-12-23"), (True, None), (False, None)]


def may_use(partner, state, status, permitted, scope, held, since, gate, cloud):
    """The plan's rules, one by one: P-1.9, section 2e's table of statuses and gate G2, A-085 and its day, and section 2c's storage in the cloud."""
    licensed = scope in {"explicit_data", "declared_on_dataset"} and gate not in (None, "G1")          # a partner's has no gate
    unresolved = status == "UNRESOLVED"
    return not any([state != "ACTIVE", status == "REFUSED", unresolved and not permitted, partner and not permitted, cloud == "not_allowed",
                    not licensed and gate not in (None, "G1"),              # it says that it passed G2, and nothing covers its data
                    cloud == "unknown" and not unresolved, not licensed and not unresolved, not licensed and not (held and since and since <= "2026-12-22")])


def registry_says(r):
    """None until T0-40's rules are here. Otherwise whether the registry's checker finds this record right, with a copy of its files in the cloud and
    all else in order: a saved text, a confirmation, an attribution, and the other permissions."""
    from scripts import registry_check as rc
    if not hasattr(rc, "HELD_BY"):
        return None
    from test_registry_check import PARTNER as THEIRS
    from test_registry_check import SOURCE as OPEN
    from test_registry_check import TODAY as DAY
    assert rc.HELD_BY == s.HELD_BY
    full = {**{k: x for k, x in (THEIRS if "gate" not in r else OPEN).items() if k != "held_since"}, "use_history": [], **r}
    full["internal_testing"] = {**r["internal_testing"], "basis": "x"}
    if "gate" not in r:
        return not rc.partner_errors(full, DAY)
    full |= {"permissions": {**OPEN["permissions"], **r["permissions"]}, "licence": {**OPEN["licence"], "owner_confirmation": {"date": "2026-12-25", "sha256": "d" * 64}},
             "files": [{**f, "places": ["drive", "cloud"]} for f in OPEN["files"]] if r["held"] else [], "sessions": [{**x, "uses": []} for x in OPEN["sessions"]] if r["held"] else []}
    return not rc.source_errors(full, DAY)


def test_every_kind_of_record():
    """All values of the eight fields that count, for both kinds, against the plan's rules (physics log, aaee498, medium) and against the registry's own
    checker, so that the two can't drift apart (review log, 30 Dec 2026, medium). JSON stands in for YAML here, for speed."""
    kinds = validate.read_manifest((ROOT / "data_registry" / "schema.json").read_text(encoding="utf-8"))["$defs"]
    of = {k: v["properties"] for k, v in kinds.items()}
    gates = of["source"]["gate"]["enum"]
    assert gates == ["G1", *s.PASSED] and "gate" not in of["partner_source"] and "permissions" not in of["partner_source"]
    clouds, tried, compared = of["source"]["permissions"]["properties"]["cloud_storage"]["enum"], 0, 0
    good: dict = {}
    github = GitHub(World())
    with pytest.MonkeyPatch.context() as m:
        m.setattr(validate, "read_definition", json.loads)
        for partner in (False, True):
            fields = of["partner_source" if partner else "source"]
            name = A if partner else "ooi"
            for state, status, permitted, scope, (held, since), gate, cloud in itertools.product(
                    fields["state"]["enum"], fields["rights_status"]["enum"], (False, True), fields["licence_scope"]["enum"], HELD, [None] if partner else gates, [None] if partner else clouds):
                r = {"source_id": name, "kind": "partner_source" if partner else "source", "state": state, "rights_status": status,
                     "internal_testing": {"permitted": permitted}, "held": held, "licence_scope": scope}
                r |= {} if partner else {"gate": gate, "permissions": {"cloud_storage": cloud}}
                r |= {"held_since": since} if since else {}
                github.files["main", f"data_registry/sources/{name}.yaml"] = json.dumps(r).encode()
                try:
                    s.check_rights(github, [name])
                    got = True
                except cost.Refused:
                    got = False
                assert got == may_use(partner, state, status, permitted, scope, held, since, gate, cloud), r
                tried += 1
                good[partner] = good.get(partner, 0) + got
                # The checker has nothing to say about a job on a record that is itself wrong for another reason: held, but it doesn't say since when; past
                # G2 without files. One that isn't in use, or is REFUSED, is no job's
                if state != "ACTIVE" or status == "REFUSED" or held and not since or not held and gate in s.PASSED[1:]:
                    continue
                right = registry_says(r)
                if right is not None:           # It asks for the permission of any test, and allows CLEARED at G1. A job doesn't (P-1.9)
                    assert got == (right and (permitted or status == "CLEARED") and not (status == "CLEARED" and gate == "G1")), r
                    compared += 1
    # 6 states, 3 statuses, 2, 4 scopes, 5 holdings, 7 gates, 3 clouds. Good, UNRESOLVED and permitted: 2 clouds x (2 scopes x 6 gates x 5 holdings, and at G1
    # 4 scopes x 2 days). CLEARED: 2 x 60. A partner's: UNRESOLVED, 4 scopes x 2 days
    assert tried == 6 * 3 * 2 * 4 * 5 * 7 * 3 + 6 * 3 * 2 * 4 * 5 and good == {False: 2 * (60 + 8) + 120, True: 8}
    # Sources: 2 statuses, 2, 4 scopes, 3 clouds x (3 days x 7 gates, and not held x 2 gates). Partners': 2 statuses, 2, 4 scopes, 4 holdings
    assert compared in (0, 2 * 2 * 4 * 3 * (21 + 2) + 2 * 2 * 4 * 4)


def test_a_gate_or_a_holding_that_is_malformed():
    wrong: tuple = ({"gate": None}, {"gate": "G0"}, {"gate": "G8"}, {"gate": "g2"}, {"gate": 2}, {"gate": ["G2"]}, {"gate": {}}, {"gate": "G1", "held": "yes"}, {"gate": "G1", "held": 1}, {"gate": "G1", "held": None},
                    {"licence_scope": None}, {"licence_scope": ["explicit_data"]}, {"licence_scope": {}}, {"licence_scope": "explicit"},
                    *({"gate": "G1", "held": True, "held_since": x} for x in (None, "", "unknown", "2026-12-23", "2026-12-2", "2026-12", "22-12-2026", "2026-12-22T00:00Z", " 2026-12-22", "2025-12-31\n",
                                                                              20261222, 2025.5, ["2025-12-31"], "1\u066199-12-22")))
    for change in wrong:
        w = World(inputs=[{"uri": "gs://strathe-data-open/a.csv", "sha256": "d" * 64, "rights_record": "ntnu_ariel", "data_use_entry": "x"}])
        accepted(w)
        w = World(inputs=[{"uri": "gs://strathe-data-open/a.csv", "sha256": "d" * 64, "rights_record": "ntnu_ariel", "data_use_entry": "x"}])
        w.github.record("ntnu_ariel", **change)
        refused(w, "the data-rights record ntnu_ariel: it hasn't passed G2")
    w.github.record("ntnu_ariel", gate="G1", licence_scope="none", held=True, held_since="2026-12-22", permissions={"cloud_storage": "unknown"})
    accepted(w)                                         # data without a licence, held on the day: the first study's own case


# ---------------------------------------------------------------- the folder, the budget, and asking again

def test_a_folder_that_isnt_empty():
    for name in ("results/pilot-1/manifest.json", "results/pilot-1/tasks/0/COMPLETE.json"):
        w = World()
        w.bucket.put("strathe-results", name, b"x")
        refused(w, "the job's folder isn't empty")
    w = World()
    w.bucket.put("strathe-results", MERGED, b"{}")
    refused(w, "holds another definition")
    w = World()
    w.bucket.put("strathe-results", "results/pilot-10/x", b"x")     # another job's
    accepted(w)


def test_what_the_reservation_refuses():
    w = World()
    w.store.beat = lambda now: {"at": (now - 16 * MIN).isoformat()}
    refused(w, "heartbeat")
    w = World()
    w.change(settings=dataclasses.replace(w.c.settings, allowance="21.00"))
    refused(w, "allowance")


def test_a_request_that_cant_be_rendered_gives_everything_back():
    """It is rendered before definition.json is written, so that not even this is left."""
    w = World()
    w.change(settings=dataclasses.replace(w.c.settings, network=""))
    got = w.submit()
    assert got.state is None and "network: malformed" in got.reasons[0] and w.order == [] and w.budget() == ("0.00", [], {})
    w.change(settings=dataclasses.replace(w.c.settings, network="strathe-jobs"))
    accepted(w)                                         # and the job_id is free again


def test_batch_refuses():
    w = World()
    w.batch.fault = "refused"
    got = w.submit()
    assert got == s.Outcome(None, None, ("Batch refused the job, or the lease was over and there is no job",)) and w.budget() == ("0.00", [], {})
    assert w.order == [MERGED, "batch"] and w.batch.all == {}


def test_another_definition_appears_meanwhile():
    w = World()
    real = w.bucket.create

    def create(bucket, name, data, metadata):
        w.bucket.put(bucket, name, b"another one", [])
        return real(bucket, name, data, metadata)
    put_in(w.bucket, create=create)
    got = w.submit()
    assert got.state is None and "holds another definition" in got.reasons[0] and w.budget() == ("0.00", [], {}) and w.batch.specs == []
    w = World()                                         # the same definition, but its metadata hide whose data it names
    real = w.bucket.create

    def create_hidden(bucket, name, data, metadata):
        w.bucket.put(bucket, name, data, [A])
        return real(bucket, name, data, metadata)
    put_in(w.bucket, create=create_hidden)
    assert w.submit().state is None and w.batch.specs == []


@pytest.mark.parametrize("project", ["strathe-ci", "strathe-studies"])
def test_asked_again_after_every_kind_of_lost_answer(project):
    """The same call goes on with the same reservation, and there is one job."""
    for which, fault in (("batch", "lost"), ("batch", "never"), ("bucket", "refused"), ("bucket", "lost")):
        w = World(project)
        getattr(w, which).fault = fault
        got = w.submit()
        assert got.state == "RESERVED" and got.reservation_id
        assert got.reasons == (("Transient: ask again within the lease",) if which == "bucket" else ("it isn't known yet whether Batch has the job",))
        again = w.submit()
        assert again.state == "SUBMITTED" and again.reservation_id == got.reservation_id and again.reasons == ()
        assert w.submit() == again and len(w.batch.made) == 1 and len(w.budget()[1]) == 1
        assert ("strathe-results", "ledger/spend/pilot-1.json") in w.bucket.all


def test_the_spend_record_is_made_up_for():
    w = World()
    real = w.bucket.create

    def create(bucket, name, *rest):
        if name.startswith("ledger/"):
            raise Transient
        return real(bucket, name, *rest)
    put_in(w.bucket, create=create)
    got = w.submit()
    assert got.state == "SUBMITTED" and "the spend record isn't written yet (Transient)" in got.reasons[0]
    put_in(w.bucket, create=real)
    accepted(w)
    assert w.order[-1] == "ledger/spend/pilot-1.json"
    w.bucket.all["strathe-results", "ledger/spend/pilot-1.json"] = b"{}"
    assert "holds another record" in w.submit().reasons[0]


def test_a_job_id_is_used_once():
    w = World()
    accepted(w)
    w.order.clear()
    w.define(purpose="Something else")
    refused(w, "job_id pilot-1 was used already")
    w = study()
    accepted(w)
    w.order.clear()
    before = w.state()
    w.build["id"] = "b-2"
    got = s.submit_study(w.c, "b-2")                    # another approval of the same job
    assert got.state is None and "was used already" in got.reasons[0] and w.state() == before


def test_every_lookup_that_fails_is_a_refusal():
    """Each call up to the reservation, one after the other, in both projects. No error's own text is repeated."""
    kinds = set()
    for project in ("strathe-ci", "strathe-studies"):
        def fresh():
            w = World(project) if project == "strathe-ci" else study()
            if project != "strathe-ci":
                w.private(A)
            return w
        w = fresh()
        accepted(w)
        for n in range(1, len(w.calls) + 1):
            w = fresh()
            w.down = n
            refused(w, "the lookup failed (ConnectionError)")
            kinds.add(w.calls[-1])
    assert kinds == {"branches", "compare", "check_runs", "folder", "file", "labels", "build", "get", "metadata", "list"}


@pytest.mark.parametrize("project", ["strathe-ci", "strathe-studies"])
def test_killed_at_every_step(project):
    """The process is killed before and after each outside call. Then either the call is made again, or recovery runs once the lease is over. There
    is never a second job, no money is lost or held twice, and a job that exists has its definition."""
    ends = set()
    for again in (True, False):
        at = 0
        while True:
            at += 1
            w = World(project)
            if project == "strathe-studies":
                w.private(A)
            if not standins.killed(w, w.submit, at):
                break
            if again:
                w.order.clear()
                got = w.submit()
                assert got.state == "SUBMITTED" and got.reasons == () and ("strathe-results", "ledger/spend/pilot-1.json") in w.bucket.all
            else:
                for _ in range(3):
                    w.now += 11 * MIN
                    rs.recover(w.store, w.batch, w.c.settings, w.c.clock)
            states = [d["state"] for p, d in w.store.docs.items() if p.startswith("reservations/")]
            ends.add((again, *states))
            assert len(w.batch.made) == states.count("SUBMITTED") <= 1 and len(states) <= 1
            held = sum(cost.money(d["w"]) for p, d in w.store.docs.items() if p.startswith("reservations/") and d["state"] != "RELEASED")
            assert cost.money(w.budget()[0]) == held and len(w.budget()[1]) == states.count("SUBMITTED")
            if w.batch.made:
                assert any(n == MERGED for _, n in w.bucket.all)
        assert at > 20
    assert ends == {(True, "SUBMITTED"), (False,), (False, "RELEASED"), (False, "SUBMITTED")}


def test_two_calls_at_once():
    """The second one starts at each step of the first. One job comes of it."""
    results = set()
    for at in range(1, 60):
        w = World()
        inner: list = []

        def step():
            w.steps.seen += 1
            if w.steps.seen == at and not inner:
                inner.append(None)
                inner[0] = w.submit()
        w.steps = Bag(seen=0)
        w.store.steps = w.batch.steps = step
        put_in(w, asked=lambda what: step())
        w.bucket.w = w.github.w = Bag(asked=lambda what: step(), steps=step, order=w.order, project=w.project)
        outer = w.submit()
        if not inner:
            break
        assert len(w.batch.made) == 1 and len(w.budget()[1]) == 1
        assert "SUBMITTED" in (outer.state, inner[0].state)
        results.add((outer.state, inner[0].state))
    assert at > 20 and len(results) > 1


def test_random_definitions_and_worlds():
    """400 worlds with none to three things wrong. It is submitted exactly if nothing is wrong, and otherwise nothing is left."""
    rng, good, bad = random.Random(1230), 0, 0
    faults = {**COMMIT, **{k: (lambda w, f=f: f(w.build), y) for k, (f, y) in BUILD.items()}}
    for _ in range(400):
        project = rng.choice(["strathe-ci", "strathe-studies"])
        w = World(project)
        if project == "strathe-studies" and rng.random() < 0.5:
            w.private(*rng.sample([A, B], rng.randint(1, 2)))
        names = rng.sample(sorted(COMMIT if project == "strathe-ci" else faults), rng.choice([0, 0, 1, 2, 3]))
        for n in names:
            try:
                faults[n][0](w)
            except (KeyError, AttributeError, TypeError):           # one fault has taken away what the next one changes
                pass
        if names:
            refused(w)
            bad += 1
        else:
            accepted(w)
            good += 1
    assert good > 100 and bad > 200


# ---------------------------------------------------------------- small cases that the breaks asked for

def build_of(tag):
    w = study()
    w.build["substitutions"]["TAG_NAME"] = tag
    refused(w, "isn't study-<job_id>")


def released_with_its_definition():
    """An earlier try was killed after definition.json, and the recovery released it. No create request was sent, so the job may be submitted again.
    A study needs a new approval for it, because one approval counts for one reservation."""
    for w in (World(), study()):
        w.bucket.fault = "lost"
        assert w.submit().state == "RESERVED" and (*w.bucket.all,)[-1] == ("strathe-results", MERGED)
        for _ in range(3):
            w.now += 11 * MIN
            rs.recover(w.store, w.batch, w.c.settings, w.c.clock)
        assert w.budget() == ("0.00", [], {})
        if w.project == "strathe-studies":
            w.order.clear()
            refused(w, "the approval of build b-1 was used already")
            w.build["id"] = "b-2"
            assert s.submit_study(w.c, "b-2").state == "SUBMITTED"
        else:
            accepted(w)


def no_error_text():
    w = World()

    def create(*_):
        raise ConnectionError("secret-name")
    put_in(w.bucket, create=create)
    got = w.submit()
    assert got.state == "RESERVED" and got.reasons == ("ConnectionError: ask again within the lease",)


def no_record_without_a_job():
    w = World()
    w.batch.fault = "never"
    got = w.submit()
    with pytest.raises(cost.Refused, match="Batch has no job"):
        s.spend_record(w.c, got.reservation_id)
    assert ("strathe-results", "ledger/spend/pilot-1.json") not in w.bucket.all


def a_report_is_deleted_meanwhile():
    w = World()
    items = w.bucket.list("strathe-results", "results/ci/")
    w.bucket.all.clear()
    put_in(w.bucket, list=lambda *_: items)
    refused(w, "what was just listed isn't there")


def test_small_cases():
    for case in (lambda: build_of(["study-pilot-1"]), released_with_its_definition, no_error_text, no_record_without_a_job, a_report_is_deleted_meanwhile):
        case()


# ---------------------------------------------------------------- each rule broken on purpose

def C(*names): return [lambda n=n, p=p: test_the_commit_t1_and_the_image(n, p) for n in names for p in ("strathe-ci", "strathe-studies")]
def B_(*names): return [lambda n=n: test_the_build(n) for n in names]
def R(record): return [lambda: test_the_rights(record)]


def D(*kinds): return [lambda k=k: test_an_earlier_definition_that_cant_be_read(k) for k in kinds]


SENT, SET, LISTED, OLD = [test_what_the_runner_sends_must_be_the_commits], [test_what_isnt_set_or_known_refuses_every_study], [test_the_private_list], [test_our_own_earlier_results_bring_their_codes]
CI, STUDY, PARTNER, LOOKUPS = [test_a_job_in_ci], [test_a_study], [test_a_study_on_partner_data], [test_every_lookup_that_fails_is_a_refusal]
AGAIN = [lambda: test_asked_again_after_every_kind_of_lost_answer("strathe-ci"), lambda: test_asked_again_after_every_kind_of_lost_answer("strathe-studies")]
KILLED = [lambda: test_killed_at_every_step("strathe-studies")]
FILLED = [lambda: test_the_file_leaves_out_what_is_filled_in("strathe-ci"), lambda: test_the_file_leaves_out_what_is_filled_in("strathe-studies")]
NAMES, TWO, GOOD = [test_the_file_may_have_any_name_in_ci_only], [test_two_good_images], [test_a_failed_build_beside_a_good_one]
FOLDER, ONCE, MEANWHILE, SPEND = [test_a_folder_that_isnt_empty], [test_a_job_id_is_used_once], [test_another_definition_appears_meanwhile], [test_the_spend_record_is_made_up_for]
RENDER, TIERS, ANY = [test_a_request_that_cant_be_rendered_gives_everything_back], [test_the_tier_decides_the_project], [test_the_commit_may_be_on_any_branch_and_below_its_tip]

RIGHTS, GATE = [test_every_kind_of_record], [test_a_gate_or_a_holding_that_is_malformed]
REFUSED, FAMILIES, STORE, GIVING = [test_nothing_new_from_refused_data], [test_random_families_of_jobs], [test_the_store_fails_once], [test_the_store_fails_while_giving_back]

BREAKS = [
    # the lookups and the commit
    ("    except Exception as e:\n        raise Refused(f\"{what}: the lookup", "    except ZeroDivisionError as e:\n        raise Refused(f\"{what}: the lookup", LOOKUPS),
    ("({type(e).__name__})\") from None", "({e})\") from None", LOOKUPS), ("isinstance(sha, str) and SHA.fullmatch(sha)", "isinstance(sha, str)", C("no SHA", "a short SHA")),
    ('in ("identical", "behind")', 'in ("identical", "behind", "diverged")', C("a fork's commit")), ('in ("identical", "behind")', 'in ("identical",)', ANY), ('in ("identical", "behind")', 'in ("behind",)', CI),
    ("    _need(any(_look(", "    _need(True or any(_look(", C("its branch is gone", "no branches")), ("for name in order)", "for name in order[:1])", ANY),
    ("check_errors(github.check_runs(sha), sha))\n    _need(not wrong,", "check_errors(github.check_runs(sha), sha))\n    _need(True,", C("T1 failed", "another app")),
    # T1's reports and the image
    (r'r"[^/]+/build\.json"', r'r".+/build\.json"', C("a report in a deeper folder only")), ('type(report.get("t1_exit")) is int and ', "", C("an exit code that is false")),
    ('report["t1_exit"] == 0 and ', "", C("T1 failed in this image") + GOOD), (' and report.get("commit") == sha', "", C("a report of another commit")), (' and isinstance(report.get("image"), str)', "", GOOD + C("a report without an image")),
    ("isinstance(report, dict) and", "", C("a report that is a list")), ("            except ValueError:\n                continue", "            except ZeroDivisionError:\n                continue", C("a report that isn't JSON")),
    ("image_errors(registry.labels(image), sha))\n    _need(not wrong,", "image_errors(registry.labels(image), sha))\n    _need(True,", C("another label", "no label")),
    ('_need(isinstance(image, str) and image in passed_images(c.bucket, sha),', "_need(True,", C("no report")), ('isinstance(image, str) and image in', 'image in', [test_an_image_that_isnt_text]), ("    check_image(c.registry, image, sha)\n    return found", "    return found", C("another label")),
    ("    check_image(c.registry, image, sha)\n    try:", "    try:", C("another label")), ("_need(len(images) == 1,", "_need(images,", TWO), ("_need(len(images) == 1,", "_need(True,", C("no report")),
    ('check_commit(c.github, sent.get("git_sha"))', 'sent.get("git_sha")', C("T1 failed")), ("check_commit(c.github, _at(b, s.commit))", "_at(b, s.commit)", C("T1 failed")),
    # what the runner sends
    ('isinstance(sent, dict) and isinstance(sent.get("labels"), dict)', "True", SENT), ("if limits.encode(found) == limits.encode(sent):", "if True:", SENT), ("if limits.encode(found) == limits.encode(sent):", "if found == sent:", SENT),
    (r'r"[A-Za-z0-9_-]+\.yaml"', r'r".+\.yaml"', NAMES), (r'r"[A-Za-z0-9_-]+\.yaml"', r'r".+"', NAMES), ("except (ValueError, TypeError, RecursionError):             #", "except ZeroDivisionError:             #", NAMES),
    ('    else:\n        raise Refused("the definition: no jobs', '    if not found:\n        raise Refused("the definition: no jobs', SENT + NAMES),
    # the build
    ("document.get(key) if isinstance(document, dict) else None", "document.get(key)", B_("a list", "no approval")), ("return found if isinstance(found, str) else None", "return found", SENT[:0] + B_("tag None") + C("no SHA") + [lambda: build_of(tag=["x"])]),
    ("for x in (s.trigger_id, s.approver)", "for x in (s.trigger_id,)", SET), ("for x in (s.trigger_id, s.approver)", "for x in (s.approver,)", SET), ("_need(s.tag and s.commit,", "_need(s.tag,", SET), ("_need(s.tag and s.commit,", "_need(s.commit,", SET),
    ('isinstance(build_id, str) and re.fullmatch(r"[A-Za-z0-9-]{1,64}", build_id)', "True", [test_a_malformed_build_id_isnt_looked_up]), ('_need(_at(b, ("id",)) == build_id,', "_need(True,", B_("another build")),
    ('_need(_at(b, ("buildTriggerId",)) == s.trigger_id,', "_need(True,", B_("another trigger", "no trigger")), ('_need(_at(b, ("status",)) == "WORKING",', "_need(True,", B_("status SUCCESS")),
    ('== "WORKING"', 'in ("WORKING", "QUEUED")', B_("status QUEUED")), ('_at(b, ("approval", "state")) == "APPROVED" == ', '"APPROVED" == ', B_("state PENDING")),
    ('"APPROVED" == _at(b, ("approval", "result", "decision"))', '"APPROVED"', B_("rejected", "no decision")), ('_need(_at(b, ("approval", "result", "approverAccount")) == s.approver,', "_need(True,", B_("somebody else", "nobody")),
    ("    if not when:", "    when = when or ['', '2027-01-10T11:58:00']\n    if not when:", B_("time yesterday", "time 2027-01-10T11:58:00")), ("TAG.fullmatch(", "TAG.match(", B_("tag study-pilot-1\n")), ("TAG.fullmatch(", "TAG.search(", B_("tag xstudy-pilot-1")),
    ('    if not tag:', '    tag = tag or ["", "pilot-1"]\n    if not tag:', B_("tag pilot-1", "tag None")), ("{0,62})\")\nSHA", "{0,63})\")\nSHA", B_("tag study-" + "a" * 64)),
    ("    except Missing:\n        raise Refused(f\"the definition: the commit", "    except ZeroDivisionError:\n        raise Refused(f\"the definition: the commit", NAMES),
    ("    except (ValueError, RecursionError) as e:", "    except ZeroDivisionError as e:", FILLED), ('"build_id": build_id}', '"build_id": tag[1]}', STUDY), ('"time": when[1] + "Z"', '"time": when[0]', STUDY),
    # the private list, the codes and the rights
    ("{validate.LISTS}/{job_id}.json", "{validate.LISTS}/pilot-2.json", PARTNER), ("    if project == validate.STUDIES:\n        inputs", "    if True:\n        inputs", [test_partner_data_never_in_ci]),
    ("            if coded:\n                raise\n", "            raise\n", STUDY), ("            if coded:\n                raise\n", "            pass\n", LOOKUPS),
    ('raise Refused("the private list: it isn\'t JSON") from None', "raise", LISTED), ('_need(private is not None, "the private', '_need(True, "the private', LISTED),
    ("private, project)\n    _need(not wrong,", "private, project)\n    _need(True,", LISTED + [lambda: test_every_rule_of_the_definition_is_asked("strathe-ci", {"args": ["-m", "study"]}, "task program")]),
    ("private, project)\n    _need(not wrong,", "None, project)\n    _need(not wrong,", PARTNER), ('"the private list") == named,', '"the private list") >= named,', LISTED), ('"the private list") == named,', '"the private list") <= named,', LISTED),
    ("isinstance(codes, list) and", "", LISTED), ("isinstance(x, str) and re.fullmatch(validate.CODE, x) for x in codes)", "isinstance(x, str) for x in codes)", LISTED), ("all(isinstance(x, str) and re", "all(re", LISTED),
    ("    except ValueError:\n        codes = None", "    except ZeroDivisionError:\n        codes = None", LISTED), ("        raise Refused(f\"{what}: it isn't there\") from None", "        codes = []", OLD),
    ('not named or where != "strathe-results"', "True", OLD), ("        codes |= named", "        pass", OLD), ("return sorted(codes), ", "return sorted(codes)[:1], ", PARTNER + OLD), ("        records |= found", "        pass", REFUSED),
    ("sorted(records | codes)", "sorted(records)", OLD), ("    named = beside | {x", "    named = {x", OLD), ("named = beside | {x for x in found if re.fullmatch(validate.CODE, x)}", "named = beside", OLD),
    ("                    todo.append((bucket_of_x, *_earlier(", "                    ((bucket_of_x, *_earlier(", OLD + REFUSED), ("    while todo:", "    for _ in range(2):", REFUSED), ("    while todo:", "    for _ in todo[:39]:", REFUSED),
    ("todo.append((bucket_of_x, *_e", "todo[:] = [] ; todo.append((bucket_of_x, *_e", FAMILIES), ("                if (bucket_of_x, path[1]) not in seen:", "                if True:", FAMILIES), ("seen.add((bucket_of_x, path[1]))", "seen.add(path[1])", FAMILIES),
    ('_need(len(path) > 2 and path[0] == "results",', "_need(len(path) > 2,", D("a file of ours outside results/")), ('_need(len(path) > 2 and path[0] == "results",', '_need(path[0] == "results",', D("a file beside the jobs")),
    ('validate.field_errors(inputs, INPUTS, "inputs")', "[]", D("a record that is a path", "a record that is a number", "an unknown field", "no address", "inputs that are no list")), ("_need(not wrong, f\"{what}: its", "_need(True, f\"{what}: its", D("a record that is a path", "an unknown field")),
    ("(ValueError, RecursionError, KeyError, TypeError)", "(ValueError, RecursionError, KeyError)", D("a list", "null")), ("(ValueError, RecursionError, KeyError, TypeError)", "(ValueError, RecursionError, TypeError)", D("no inputs")),
    ("(ValueError, RecursionError, KeyError, TypeError)", "(KeyError, TypeError)", D("not JSON")), ("            answer = rs.reserve(c.store, d, c.prices, c.keep, c.l_watch_s, c.settings, c.clock, approval)\n        except Refused:\n            raise\n        except Exception", "            answer = rs.reserve(c.store, d, c.prices, c.keep, c.l_watch_s, c.settings, c.clock, approval)\n        except ZeroDivisionError", STORE),
    ("its answer was lost ({type(e).__name__})", "its answer was lost ({e})", STORE), ("Outcome(rs.RESERVED, None, (f\"the res", "Outcome(None, None, (f\"the res", STORE), ("        except Exception as e:                          # recover()", "        except ZeroDivisionError as e:                          # recover()", GIVING),
    ("(rs.RESERVED, rid, (why, f", "(None, None, (why, f", GIVING), ("back failed ({type(e).__name__})", "back failed ({e})", GIVING),
    ("    check_rights(c.github, records)\n", "", R("ntnu_ariel") + R(A) + REFUSED), ("    for record in records:", "    for record in records[:1]:", OLD), ("github.file, MAIN,", f'github.file, "{SHA}",', R("ntnu_ariel")),
    ("    except (ValueError, RecursionError):\n            raise Refused(f\"{what}: it can't", "    except ZeroDivisionError:\n            raise Refused(f\"{what}: it can't", R(A)), ('isinstance(r, dict) and r.get("source_id")', 'r.get("source_id")', R(A)),
    ('r.get("source_id") == record', "True", R(A)), ('_need(r.get("kind") == ("partner_source" if partner else "source"),', "_need(True,", R(A)), ('r.get("state") == "ACTIVE" and ', "", R(A)), ('r.get("state") == "ACTIVE"', 'r.get("state") != "WITHDRAWN"', R(A)),
    ('r.get("rights_status") in ("CLEARED", "UNRESOLVED")', "True", R(A)), ('("CLEARED", "UNRESOLVED")', '("CLEARED",)', CI), ('("CLEARED", "UNRESOLVED")', '("UNRESOLVED",)', R(A)),
    ("    _need(allowed,", "    _need(True,", RIGHTS), ("    _need(allowed,", "    _need(True,", R("ntnu_ariel")), ('"permitted") is True, r[', '"permitted"), r[', R(A)),
    ("_need(testing or cleared,", "_need(True,", RIGHTS), ("_need(testing or cleared,", "_need(testing,", RIGHTS), ('allowed = testing if partner', "allowed = True if partner", R(A)), ("COVERS and r.get(\"gate\") in PASSED ", "COVERS and (partner or r.get(\"gate\") in PASSED) ", RIGHTS), ("COVERS and r.get(\"gate\") in PASSED ", "COVERS ", RIGHTS),
    ('r.get("licence_scope") in COVERS and ', "", RIGHTS), ('"explicit_data", "declared_on_dataset")  ', '"explicit_data", "declared_on_dataset", "code_only")  ', RIGHTS), ('COVERS = ("explicit_data", "declared_on_dataset")', 'COVERS = ("explicit_data",)', RIGHTS),
    ('HELD_BY = "2026-12-22"', 'HELD_BY = "2026-12-23"', RIGHTS), ('HELD_BY = "2026-12-22"', 'HELD_BY = "2026-12-21"', RIGHTS), (" and since <= HELD_BY", "", RIGHTS), ("since <= HELD_BY", "since < HELD_BY", RIGHTS),
    (' and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", since)', "", GATE), ("isinstance(since, str) and ", "", GATE), ('re.fullmatch(r"[0-9]{4}', 're.fullmatch(r"\\d{4}', GATE),
    (' or cloud == "unknown" and testing and not cleared', "", RIGHTS), ('"unknown" and testing and not cleared', '"unknown" and testing', RIGHTS), ('cloud == "unknown" and', 'cloud != "allowed" and', RIGHTS),
    ('"gate") in PASSED', '"gate") != "G1"', GATE), ("_need(licensed or ", "_need(True or ", RIGHTS), ('r.get("held") is True and', 'r.get("held") and', GATE), ("old and not cleared and", "old and", RIGHTS), ("_need(licensed or old and not cleared and (partner or r.get(\"gate\") == \"G1\"),", "_need(licensed,", RIGHTS), (" and (partner or r.get(\"gate\") == \"G1\")", "", RIGHTS),
    ('PASSED = ("G2", ', 'PASSED = ("G1", "G2", ', RIGHTS), ('"G6", "G7")', '"G6")', RIGHTS), ('else cloud == "allowed" or', 'else cloud != "not_allowed" or', R("ntnu_ariel")),
    # the submission itself
    ("    boundary(d, project)     ", "    pass     ", TIERS), ('d["parallelism"] * d["machine"]', 'd["task_count"] * d["machine"]', [test_the_quota]), ('d["parallelism"] * d["machine"]', '1 * d["machine"]', [test_the_quota]),
    ("vcpus <= c.cpu_quota", "vcpus < c.cpu_quota", [test_the_quota]), ("vcpus <= c.cpu_quota", "True", [test_the_quota]), ("{CODES: json.dumps(codes)}", "{}", CI + PARTNER), ("    if known:   ", "    if False:   ", AGAIN),
    ('r["definition_sha256"] == rs.definition_sha256(d) and ', "", ONCE), (' and r["approval"] == approval', "", ONCE), ('and r["state"] != rs.RELEASED else None', "else None", RENDER),
    ('_need(there <= {folder + "definition.json"},', "_need(True,", FOLDER), ('_need(there <= {folder + "definition.json"},', "_need(not there,", [released_with_its_definition]), ("_need(not there or _look(", "_need(True or _look(", FOLDER),
    ('f"results/{job_id}/", {CODES', 'f"results/{job_id}", {CODES', FOLDER), ("c.settings, c.clock, approval)\n", "c.settings, c.clock, None)\n", STUDY), ("        if answer.reservation_id is None:\n", "        if False:\n", [test_what_the_reservation_refuses]),
    ("            rs._request(d, rid, r, c.settings, c.prices, c.keep)\n", "            pass\n", RENDER), ("        state = rs.give_back(c.store, rid, why)", "        state = rs.RELEASED", RENDER + MEANWHILE),
    ("        if not _create(c.bucket, where, folder", "        if _create(c.bucket, where, folder", CI), ("        if not _create(c.bucket, where, folder + \"definition.json\", data, metadata):", "        _create(c.bucket, where, folder + \"definition.json\", data, metadata)\n        if False:", MEANWHILE),
    ("bucket.get(where, name) == data and bucket.metadata(where, name) == dict(metadata)", "bucket.metadata(where, name) == dict(metadata)", MEANWHILE), ("bucket.get(where, name) == data and bucket.metadata(where, name) == dict(metadata)", "bucket.get(where, name) == data", MEANWHILE),
    ("    except Exists:\n        return bucket", "    except ZeroDivisionError:\n        return bucket", AGAIN), ("(rs.RESERVED, rid, (f\"{type(e).__name__}: ask", "(rs.RESERVED, rid, (f\"{e}: ask", [no_error_text]),
    ("        return Outcome(rs.RESERVED, rid, (f", "        return give_back(\"\") if True else Outcome(rs.RESERVED, rid, (f", AGAIN), ("    if state == rs.RELEASED:\n        return Outcome(None, None, (\"Batch", "    if False:\n        return Outcome(None, None, (\"Batch", [test_batch_refuses]),
    ("    if state in (rs.RESERVED, rs.RECOVERING):", "    if False:", AGAIN), ("() if spend_record(c, rid) else", "() if spend_record(c, rid) or True else", SPEND), ("() if spend_record(c, rid) else", "() if True else", CI),
    ("    except Exception as e:                              # the job runs.", "    except ZeroDivisionError as e:                              # the job runs.", SPEND), ('_need(r and r["uid"],', "_need(True,", [no_record_without_a_job]),
    ('"approval": r["approval"], "batch', '"approval": None, "batch', STUDY), ('"w": r["w"]', '"w": r["e"]', CI), ('"deadline": r["deadline"]', '"deadline": r["job_id"]', CI),
    ("_need(c.settings.project == project,", "_need(True,", TIERS), ("lambda: (from_ci(c, sent), None))", "lambda: (sent, None))", SENT), ("    except Missing:                                     #", "    except ZeroDivisionError:                                     #", [a_report_is_deleted_meanwhile]),
]


def test_nothing_is_submitted_without_an_approval_in_studies():
    """No way leads there today: from_build() always gives one. The rule stands in _submit() for a way that somebody adds."""
    w = study()
    d, _ = s.from_build(w.c, "b-1")
    with pytest.raises(cost.Refused, match="needs a person's approval"):
        s._submit(w.c, d, None)
    assert not w.bucket.all.keys() & {("strathe-results", MERGED)} and w.budget() == ("0.00", [], {})


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, tests = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in submission.py {SOURCE.count(old)} times"
    assert tests
    for t in tests:
        t()                                             # passes on the real code
    monkeypatch.setitem(globals(), "s", module(SOURCE.replace(old, new)))
    for t in tests:
        try:
            t()
        except NameError:                               # the break itself is wrong, so it shows nothing
            raise
        except (Exception, pytest.fail.Exception):
            return
    pytest.fail(f"nothing notices {new!r} for {old!r}")


# ---------------------------------------------------------------- part 3: after the job's end (tick)
# The tasks and the finalization are the real ones (services/task), on the same made-up bucket. The logs, Batch's records and the bill are made up.

_task = importlib.util.spec_from_file_location("task_standins", ROOT / "tests" / "task" / "conftest.py")
assert _task and _task.loader
task = importlib.util.module_from_spec(_task)
_task.loader.exec_module(task)
FACTS, MANIFEST, RECORD, JOBLOG, FINLOG = (f"results/pilot-1/{x}" for x in ("facts.json", "manifest.json", "NO_MANIFEST.json", "logs/batch.jsonl", "logs/finalization.jsonl"))
ACTUAL = "ledger/actual/pilot-1.json"
HOUR = dt.timedelta(hours=1)


class Paged:
    """The task's view of the same bucket."""
    def __init__(self, bucket):
        self.b = bucket

    def create(self, bucket, name, data):
        data = data if isinstance(data, bytes) else Path(data).read_bytes()
        if (bucket, name) in self.b.all:
            raise Exists(name)
        self.b.put(bucket, name, data)
        return task.hashlib.md5(data).hexdigest()

    def get(self, bucket, name, sink):
        if (bucket, name) not in self.b.all:
            raise Missing(name)
        sink.write(self.b.all[bucket, name])

    def list(self, bucket, prefix, page):
        return [Item(n, len(x), task.hashlib.md5(x).hexdigest()) for (b, n), x in sorted(self.b.all.items()) if b == bucket and n.startswith(prefix)], None


class Ending(World):
    """The job was submitted. `at` moves the clock; the watchdog's part is rs.follow()."""
    def __init__(self, project="strathe-ci", partner=False, **changes):
        data = [{**x, "sha256": task.sha(b"5,6")} for x in example()["inputs"]]
        super().__init__(project, **{"task_count": 2, "parallelism": 2, "inputs": data, **changes})
        if partner:
            self.private(A, sha256=task.sha(b"7"))
            self.sent["inputs"][0]["sha256"] = task.sha(b"5,6")
            text = yaml.safe_load(self.github.files[SHA, "jobs/pilot-1.yaml"])
            text.update(task_count=2, parallelism=2)
            text["inputs"][0]["sha256"] = task.sha(b"5,6")
            self.github.files[SHA, "jobs/pilot-1.yaml"] = yaml.safe_dump(text).encode()
            for i in range(2):
                self.bucket.put("strathe-data-partner", f"secret-name/{A}/{i}", b"7")
        self.bucket.put("strathe-data-open", "ntnu/run1.csv", b"5,6")
        r, self.rid = accepted(self)
        self.d = json.loads(self.bucket.all[self.where(), MERGED])
        self.left: set = {"pilot-1"}
        self.log = {"uid-0": [self.entry("uid-0", "one"), self.entry("uid-0", "two", "batch_agent_logs")], "uid-1": [self.entry("uid-1", "three")]}
        self.bytes, self.total, self.cost, self.newest, self.reads = {"uid-0": 2**20, "uid-1": 2**19}, "3.00", "1.25", None, 0
        self.events: list = [[], []]
        self.vm()
        self.order.clear()
        self.calls.clear()
        self.e = s.Endings(self.c, Bag(entries=self.entries, written=self.written), Bag(events=self.task_events, attempts=self.task_attempts), Bag(read=self.read_bill))

    # the four new stand-ins

    def entry(self, uid, text, log="batch_task_logs", **more):
        return {"logName": f"projects/{self.project}/logs/{log}", "resource": {"type": "batch.googleapis.com/Job"}, "insertId": "i", "receiveTimestamp": "2027-01-10T12:05:01Z",
                "timestamp": "2027-01-10T12:05:00Z", "severity": "INFO", "labels": {"job_uid": uid, "task_id": "t-0"}, "textPayload": text, **more}

    def entries(self, uid):
        self.asked("entries")
        return iter(self.log[uid])

    def written(self, uid):
        self.asked("written")
        return self.bytes[uid]

    def task_events(self, name, task_count):
        self.asked("events")
        assert name == f"rsv-{self.rid}" and task_count == 2
        return self.events

    def task_attempts(self, job):
        self.asked("attempts")
        assert job == rs.Job(f"rsv-{self.rid}", "uid-0", self.r["batch_state"])
        return [Bag(started=START + 2 * MIN, ended=START + 12 * MIN), Bag(started=START + 2 * MIN, ended=None)]

    def read_bill(self):
        self.asked("bill")
        self.reads += 1
        return rs.Bill(self.total, {"pilot-1": self.cost} if self.cost else {}, self.now), self.newest or self.now

    # what happens

    def vm(self):
        rs.record_vms(self.store, self.rid, {"77": {"type": "n2-standard-4", "disks": None, "created": (START + MIN).isoformat(), "usd_per_hour": "0.200000000"}}, START + 15 * MIN)

    @property
    def r(self):
        return self.store.docs[f"reservations/{self.rid}"]

    def work(self, *indices, folder=None):
        """The real task wrapper, once for each of these tasks."""
        kept = WORKED.setdefault((self.project, self.where(), indices), {})
        if not kept:
            before, PLACE[0] = set(self.bucket.all), self.d["checkpoint"] is not None
            with tempfile.TemporaryDirectory() as disk:
                for i in indices:
                    now = START + 3 * MIN
                    code = task.a.run_task(self.d, i, reservation=self.rid, store=Paged(self.bucket), bucket=self.where(), deadline=task.s.Deadline(START + 70 * MIN, lambda: now, kill=lambda code: None),
                                           folder=Path(disk), work=results, seed_rules=task.RULES, cpu=lambda: "Test CPU", new_id=lambda now, i=i: f"20270110T120300Z-01234567-89ab-4cde-8f01-{i:012x}",
                                           sleep=lambda s: None, say=lambda text: None, environ={"BATCH_TASK_RETRY_ATTEMPT": "0"})
                    assert code == 0
            kept.update({k: v.replace(self.rid.encode(), b"RESERVATION") for k, v in self.bucket.all.items() if k not in before})
        for (bucket, name), data in kept.items():       # the same work for each world, under its own reservation
            self.bucket.put(bucket, name, data.replace(b"RESERVATION", self.rid.encode()))
        return self

    def follow(self, minutes=0):
        self.now += minutes * MIN
        rs.follow(self.store, self.batch, self.c.settings, lambda: self.left, lambda: self.now)

    def over(self, state="SUCCEEDED", first=True, minutes=20):
        """The Batch job has ended, and its VMs and disks are gone."""
        self.batch.turn(rs.job_name(self.rid) if first else rs.finalization_name(self.rid), state)
        self.follow(minutes)
        self.left = set()
        self.follow()
        self.left = {"pilot-1"}
        return self

    def finalize(self):
        return task.f.finalize("pilot-1", reservation=self.rid, store=Paged(self.bucket), bucket=self.where(), seed_rules=task.RULES, now=lambda: self.now, sleep=lambda s: None)

    def finalized(self):
        """The finalization ran and has ended."""
        self.tick("finalization: STARTED")
        self.finalize()
        return self.over(first=False, minutes=5)

    def stop(self, uid="uid-0", why="past its deadline", asked=True):
        name = rs.job_name(self.rid) if uid == "uid-0" else rs.finalization_name(self.rid)
        self.store.run(lambda tx: rs.record_cancellation(tx, self.rid, name, uid, why, START + 9 * MIN, START + 10 * MIN if asked else None))

    def tick(self, says=None):
        out = s.tick(self.e)
        if says is not None:
            assert says in out["pilot-1"], out
        return out

    def has(self, name):
        return (LEDGER if name.startswith("ledger/") else self.where(), name) in self.bucket.all

    def json(self, name):
        return json.loads(self.bucket.all[LEDGER if name.startswith("ledger/") else self.where(), name])

    def closed(self, record):
        """The bill has come, and the reservation holds the actual cost and nothing else."""
        self.tick("waits for the bill")
        self.now += 25 * HOUR
        self.tick("closed with $")
        assert self.r["state"] == "RECONCILED" and self.r["record"] == record and self.budget()[:2] == (self.r["actual"], [])
        assert self.json(ACTUAL)["total_usd"] == self.r["actual"]
        assert self.tick() == {}
        return self.json(ACTUAL)


LEDGER = "strathe-results"
WORKED: dict = {}
PLACE = [False]                                         # whether this job has checkpoints


def results(t):
    if PLACE[0]:
        t.checkpoint(b"half of it")
    (t.out / "tables").mkdir()
    for name in example()["outputs"]["files"]:
        (t.out / name).write_bytes(name.encode())


def ended(project="strathe-ci", tasks=(0, 1), state="SUCCEEDED", **more):
    return Ending(project, **more).work(*tasks).over(state)


# ------------------------------------------------ a job that ends well

def test_the_whole_way(project="strathe-ci", partner=False):
    """From the submission to the closed reservation, with the real tasks and the real finalization."""
    w = ended(project, partner=partner)
    w.tick("finalization: STARTED")
    assert w.order == [JOBLOG, FACTS, "batch"] and not w.has(RECORD) and w.r["fin_uid"] == "uid-1"
    w.tick("running")
    m = w.finalize()
    assert m["tasks"][0]["attempts"][0]["outcome"] == "committed" and validate.check_manifest(m, "pilot-1") == []
    assert m["project"] == project and m["job_definition_sha256"] == w.r["definition_sha256"] and m["uv_lock_sha256"] == task.sha(b"the lock")
    assert m["approval"] == (None if project == "strathe-ci" else {"account": OWNER, "at": "2027-01-10T11:58:00Z", "build_id": "b-1"}) and m["cancellation"] is None
    assert [x["path"] for x in m["logs"]] == ["logs/batch.jsonl"] and {x["class"] for x in m["outputs"]} == {"B"}
    # 1 h 30 min + 30 min for 2 VMs at the price table's rate; the accrued cost: VM 77 from 12:01 to 12:15, then one attempt until 12:20, and before it
    # the second of the two attempts from 12:02 to 12:12
    hour = cost.machine_per_hour("n2-standard-4", PRICES) + cost.disks_per_hour(w.d["disks"], PRICES)
    assert m["cost"]["w_wall_usd"] == str(cost.round_up(2 * hour * cost.Fraction(120, 60))) and (m["cost"]["e_usd"], m["cost"]["w_usd"]) == (w.r["e"], w.r["w"])
    assert m["cost"]["accrued_usd"] == str(cost.round_up(cost.Fraction(11, 10) * (cost.Fraction(14 * 2, 600) + hour * cost.Fraction(10 + 5, 60))))
    assert m["cost"]["deadline"] == "2027-01-10T13:30:00Z" and m["cost"]["actual_usd"] is None
    assert m["data_rights_record_ids"] == sorted([A, "ntnu_ariel"] if partner else ["ntnu_ariel"]) and w.json(FACTS)["registry_codes"] == ([A] if partner else [])
    w.over(first=False, minutes=5)
    actual = w.closed("manifest.json")
    assert w.has(FINLOG) and not w.has(RECORD) and actual["finalization_log"]["path"] == "logs/finalization.jsonl"
    assert sum(name == "batch" for name in w.order) == 1
    assert "secret-name" not in json.dumps([actual, w.store.docs]) + "".join(x.decode() for (b, n), x in w.bucket.all.items() if n.startswith("ledger/"))


def test_the_whole_way_of_a_study(): test_the_whole_way("strathe-studies")
def test_the_whole_way_with_partner_data(): test_the_whole_way("strathe-studies", True)


def test_the_actual_cost():
    """Each line, worked out here in another way: plain numbers with the prices of the table."""
    for project, partner in (("strathe-ci", False), ("strathe-studies", False), ("strathe-studies", True)):
        w = ended(project, partner=partner).finalized()
        x = w.closed("manifest.json")
        m, p = w.json(MANIFEST), {k: float(v) for k, v in PRICES.price.items()}
        files = {n: len(b) for (where, n), b in w.bucket.all.items() if where == w.where() and n.startswith("results/pilot-1/")}
        points = w.d["max_checkpoint_bytes"]
        assert points == (0 if project == "strathe-ci" else GIB)
        size, n = sum(files.values()), len(files)
        months = 365 * 24 / float(cost.HOURS_PER_MONTH)
        want = {"VMs and disks": 1.25, "logging": 1.5 * 2**20 / GIB * p["logging"], "results storage": size / GIB * months * p["storage"], "export": size / GIB * p["egress"],
                "checkpoint storage": points / GIB * (30 * 24 / float(cost.HOURS_PER_MONTH)) * p["storage"],
                "storage requests": m["requests"]["class_a_ops"] / 1000 * p["class_a"] + (m["requests"]["class_b_ops"] + n) / 1000 * p["class_b"],
                "archive copy": float(sum(cost.archive_copy(size, n, limits.folders(w.d), PRICES).values()))}
        got = {line["service"]: float(line["usd"]) for line in x["services"]}
        assert got.keys() == want.keys() and all(want[k] - 1e-9 <= got[k] <= want[k] + 2e-6 for k in want), (got, want)
        home = "strathe-studies" if partner else "strathe-ci"
        points_at = project
        assert {line["service"]: line["billed_to"] for line in x["services"]} == {
            "VMs and disks": project, "logging": project, "results storage": home, "export": home, "checkpoint storage": points_at, "storage requests": None, "archive copy": "strathe-store"}
        here = sum(want[k] for k in want if {"results storage": home, "export": home, "storage requests": None, "archive copy": None}.get(k, project) == project)
        assert 0 <= float(x["total_usd"]) - sum(want.values()) < 0.0101 and 0 <= float(x["in_project_usd"]) - here < 0.0101
        assert x["w_usd"] == w.r["w"] and w.r["in_project_usd"] == x["in_project_usd"] and x["bill_read_at"] == w.now.isoformat() and x["reservation_id"] == w.rid


def test_big_results_are_billed_to_their_buckets_project():
    """With 100 GiB: a study's results on open data lie in strathe-ci's bucket, so its own bill never shows them, and they aren't taken off there."""
    d = Ending().d
    k = {"bucket": "strathe-results", "bytes": 100 * GIB, "objects": 10, "folders": limits.folders(d), "checkpoint_bucket": "strathe-checkpoints", "checkpoint_bytes": 0, "class_a": 0, "class_b": 0}
    for project, bucket, inside in (("strathe-ci", "strathe-results", True), ("strathe-studies", "strathe-results", False), ("strathe-studies", "strathe-results-restricted", True)):
        _, total, here = s.actual_cost(World(project).c, {}, {**k, "bucket": bucket}, "1.00", 0)
        assert float(total) > 40 and (float(here) > 25) == inside and (here == "1.00") != inside
    k["checkpoint_bytes"] = 100 * GIB
    assert float(s.actual_cost(World("strathe-studies").c, {}, k, "1.00", 0)[2]) == pytest.approx(1 + 100 * float(PRICES.of("storage")) * 720 / float(cost.HOURS_PER_MONTH), abs=0.011)


def test_the_stand_ins_rights():
    """infra/projects/config.json gives at least these, once T0-32 is in it. Until then the reading of ledger/actual/ is missing there."""
    projects = json.loads((ROOT / "infra" / "projects" / "config.json").read_text(encoding="utf-8"))["projects"]
    for project, account in (("strathe-ci", "sa-coordinator-ci"), ("strathe-studies", "sa-coordinator-studies")):
        grants = [g for g in next(x[account] for x in projects[project].values() if isinstance(x, dict) and account in x)["grants"] if "checkpoints" not in g["bucket"]]
        for role, mine in (("stratheObjectGetter", MAY_GET), ("stratheObjectCreator", MAY_CREATE), ("stratheObjectLister", dict.fromkeys(MAY_LIST, ()))):
            theirs = {g["bucket"]: tuple(g["under"]) for g in grants if g["role"] == role}
            for bucket, under in mine.items():
                if project == "strathe-studies" or bucket == "strathe-results":
                    assert theirs[bucket] in (under, ()) or (role, theirs[bucket], under) == ("stratheObjectGetter", ("results/",), ("results/", "ledger/actual/")), (project, role, theirs)


def test_who_is_billed_for_a_bucket():
    config = json.loads((ROOT / "infra" / "projects" / "config.json").read_text(encoding="utf-8"))["projects"]
    where = {b: p for p, x in config.items() for b in x.get("buckets", {})}
    ours = {b: p for b, p in where.items() if re.match("strathe-(results|checkpoints)", b)}
    assert len(ours) >= 3 and s.BILLED == {"strathe-checkpoints-ci": "strathe-ci", **ours}         # that one comes with T0-32


# ------------------------------------------------ a job without a manifest

def record_of(w, outcome, reason):
    x = w.json(RECORD)
    assert (x["outcome"], x["job_id"], x["definition_sha256"], x["e_usd"], x["w_usd"], x["actual_cost"], x["batch_job_uid"]) == (
        outcome, "pilot-1", w.r["definition_sha256"], w.r["e"], w.r["w"], ACTUAL, "uid-0")
    assert reason in x["reason"] and x["times"]["reserved"] == "2027-01-10T12:00:00Z" and x["times"]["deadline"] == "2027-01-10T13:30:00Z" and x["times"]["ended"] == "2027-01-10T12:20:00Z" == x["times"]["gone"]
    return x


def test_a_task_that_failed():
    w = ended(tasks=(1,), state="FAILED")
    w.tick("waits for the bill")
    assert w.order == [JOBLOG, RECORD] and w.budget()[1] == [] and w.r["no_finalization"] and len(w.batch.made) == 1
    x = record_of(w, "failed", "1 of 2 tasks have no committed result; Batch's state of the job: FAILED")
    assert x["committed"] == [1] and x["log"] == {"path": "logs/batch.jsonl", **task.s.hashes(w.bucket.all[LEDGER, JOBLOG])}
    assert x["times"]["cancelled"] is None is x["times"]["finalization_ended"] and x["times"]["written"] == "2027-01-10T12:20:00Z"
    actual = w.closed("NO_MANIFEST.json")
    assert actual["finalization_log"] is None and actual["record"] == "NO_MANIFEST.json" and w.order == [JOBLOG, RECORD, ACTUAL]
    # without a manifest nobody has counted its requests, so the definition's limits stand for them
    a, b = (float(PRICES.of(k)) for k in ("class_a", "class_b"))
    n = sum(name.startswith("results/pilot-1/") for _, name in w.bucket.all)
    assert float(next(line["usd"] for line in actual["services"] if line["service"] == "storage requests")) == pytest.approx(w.d["max_class_a_ops"] / 1000 * a + (w.d["max_class_b_ops"] + n) / 1000 * b, abs=2e-6)


def test_no_task_at_all():
    w = ended(tasks=(), state="FAILED")
    w.tick("waits for the bill")
    assert record_of(w, "failed", "2 of 2 tasks")["committed"] == []


def test_cancelled_with_a_task_missing():
    w = Ending().work(0)
    w.stop()
    w.over("CANCELLED")
    w.tick("waits for the bill")
    assert record_of(w, "cancelled", "past its deadline")["times"]["cancelled"] == "2027-01-10T12:10:00Z"
    w.closed("NO_MANIFEST.json")


def test_cancelled_when_all_was_done(asked=True):
    """It gets its finalization all the same, and the manifest names the cancellation."""
    w = Ending().work(0, 1)
    w.stop(asked=asked)
    w.over("CANCELLED").finalized()
    assert w.json(MANIFEST)["cancellation"] == {"at": f"2027-01-10T12:{10 if asked else '09'}:00Z", "reason": "past its deadline", "uid": "uid-0"}
    w.closed("manifest.json")
    assert not w.has(RECORD)


def test_cancelled_by_somebody_else(): test_cancelled_when_all_was_done(False)


def test_cancelled_after_the_manifest(again=False):
    """The manifest can't name it any more, so the record stands beside it (A-102 d), also if the job was as good as closed."""
    w = ended().finalized()
    if again:
        w.tick("waits for the bill")
        assert not w.has(RECORD)
    w.stop("uid-1", "its finalization was cancelled")
    w.tick("waits for the bill")
    x = record_of(w, "cancelled", "its finalization was cancelled")
    assert x["committed"] == [0, 1] and x["times"]["finalization_ended"] == "2027-01-10T12:25:00Z" and w.has(MANIFEST)
    w.closed("NO_MANIFEST.json")


def test_cancelled_while_it_waits_for_the_bill(): test_cancelled_after_the_manifest(True)


def test_the_finalization_failed():
    w = ended()
    w.tick()
    w.over("FAILED", first=False, minutes=5)
    w.tick("waits for the bill")
    record_of(w, "failed", "the finalization made no manifest; Batch's state of it: FAILED")
    w.closed("NO_MANIFEST.json")


def test_the_finalization_was_too_late():
    w = ended()
    w.tick()
    w.over("FAILED", first=False, minutes=70)           # 13:30, the deadline
    w.tick("waits for the bill")
    record_of(w, "out of time", "no finalization was over before the deadline")


def test_no_finalization_in_time():
    """Batch never answers. From the deadline on, nothing is started any more, and follow() says when none can come."""
    w = ended()
    w.batch.fault = "never"
    w.tick("finalization: UNKNOWN")
    w.now = START + 90 * MIN
    made = len(w.batch.made)
    w.tick("too late for a finalization")
    assert len(w.batch.made) == made == 1
    w.follow(2)
    w.tick("waits for the bill")
    record_of(w, "out of time", "no finalization was over before the deadline")
    assert w.store.docs[f"closing/{w.rid}"]["finalization_log"] == {"missing": "Batch never named this job"}
    w.closed("NO_MANIFEST.json")


def test_the_finalizations_answer_was_lost():
    w = ended()
    w.batch.fault = "never"
    w.tick("finalization: UNKNOWN")
    before = dict(w.bucket.all)
    w.tick("finalization: STARTED")                     # the facts are there already
    assert w.bucket.all == before and w.order.count(FACTS) == 1
    w.finalize()
    w.over(first=False, minutes=5).closed("manifest.json")


def test_nothing_happens_too_early():
    w = Ending().work(0)
    before = w.state()
    assert w.tick()["pilot-1"] == "running" and w.state()[1:] == before[1:]
    w.batch.turn(rs.job_name(w.rid), "FAILED")
    w.follow(20)                                        # over, but a disk is left
    w.tick("running")
    assert w.order == []
    w = ended()
    w.tick("STARTED")
    w.finalize()
    w.batch.turn(rs.finalization_name(w.rid), "SUCCEEDED")
    w.follow(5)
    w.tick("its VMs or disks aren't gone yet")
    assert not w.has(FINLOG) and f"closing/{w.rid}" not in w.store.docs


def test_a_reservation_without_a_job():
    """Released or still open: nothing is written for it."""
    w = World()
    w.batch.fault = "refused"
    w.submit()
    e = s.Endings(w.c, Bag(), Bag(), Bag(read=lambda: (rs.Bill("0.00", {}, w.now), w.now)))
    before = w.state()[1:]
    assert s.tick(e) == {"bill": "$0.00 belongs to no job"} and w.state()[1:] == before
    w = World()
    w.batch.fault = "never"
    w.submit()
    e, before = s.Endings(w.c, Bag(), Bag(), Bag(read=lambda: (rs.Bill("0.00", {}, w.now), w.now))), w.state()[1:]
    assert s.tick(e) == {"bill": "$0.00 belongs to no job"} and w.state()[1:] == before


def test_a_long_reason_is_cut():
    """At most limits.record_bytes(), for any characters, and the JSON stays whole."""
    for text, whole in (("x" * 1000, True), ("x" * 1001, False), ("\U0001f600" * 3000, False), ("\x00" * 5000, False), ("\U0001f600" * 999, False)):
        w = Ending().work(0)
        w.stop(why=text)
        w.over("CANCELLED").tick("waits for the bill")
        raw = w.bucket.all[LEDGER, RECORD]
        got = json.loads(raw)["reason"]
        assert len(raw) <= limits.record_bytes(w.d) and (got == text) == whole and (whole or got.endswith("...") and text.startswith(got[:-3]) and len(got) > 400)


# ------------------------------------------------ the logs

def test_the_exported_log():
    w = ended()
    w.log["uid-0"].append(w.entry("uid-0", None, textPayload=None, jsonPayload={"a": "é"}, severity="ERROR"))
    w.tick()
    lines = [json.loads(x) for x in w.bucket.all[LEDGER, JOBLOG].decode("ascii").splitlines()]
    assert lines[0] == {"timestamp": "2027-01-10T12:05:00Z", "severity": "INFO", "labels": {"task_id": "t-0"}, "textPayload": "one", "log": "batch_task_logs"}
    assert lines[1]["log"] == "batch_agent_logs" and lines[2]["jsonPayload"] == {"a": "é"}
    assert lines[3] == {"batch_job_uid": "uid-0", "entries": 3, "cut": False}


def test_the_log_stays_within_its_limit():
    """1,000 random logs: whole lines from the start, never above the limit, and cut exactly if something is missing. A cut log couldn't have held one more."""
    rng, cuts = random.Random(1231), 0
    w = Ending()
    for _ in range(1000):
        entries = [w.entry("uid-0", "x" * rng.randrange(200)) for _ in range(rng.randrange(12))]
        limit = rng.randrange(200, 3000)
        raw = s.log_file("strathe-ci", "uid-0", entries, limit)
        whole = s.log_file("strathe-ci", "uid-0", entries, 10**9)
        *lines, last = raw.splitlines(keepends=True)
        every = whole.splitlines(keepends=True)[:-1]
        assert len(raw) <= limit and lines == every[:len(lines)]
        assert json.loads(last) == {"batch_job_uid": "uid-0", "entries": len(lines), "cut": len(lines) < len(entries)}
        if len(lines) < len(entries):
            cuts += 1
            assert len(raw) + len(every[len(lines)]) + 13 > limit       # 13: the room kept for a count of 13 digits
    assert 300 < cuts < 900
    big = ended()
    big.log["uid-0"] = [big.entry("uid-0", "y" * 2**20) for _ in range(70)]
    big.tick("STARTED")
    assert limits.job_log_bytes(big.d) - 2**20 - 400 < len(big.bucket.all[LEDGER, JOBLOG]) <= limits.job_log_bytes(big.d)
    big.log["uid-1"] = [big.entry("uid-1", "y" * 2**14) for _ in range(70)]
    big.finalize()
    big.over(first=False, minutes=5).tick()
    assert limits.finalize_log_bytes(big.d) - 2**14 - 400 < len(big.bucket.all[LEDGER, FINLOG]) <= limits.finalize_log_bytes(big.d)


FOREIGN: list = [{"labels": {"job_uid": "uid-9"}}, {"labels": {}}, {"labels": None}, {"logName": "projects/strathe-ci/logs/cloudaudit"}, {"logName": "projects/strathe-studies/logs/batch_task_logs"}]


@pytest.mark.parametrize("wrong", FOREIGN)
def test_another_jobs_entry(wrong):
    """Then nothing of the log is written, wherever in it that entry stands."""
    w = ended()
    w.log["uid-0"].append(w.entry("uid-0", "secret-name", **wrong))
    assert w.tick()["pilot-1"] == "failed: the log view gave an entry of another job or log" and w.order == []


def test_a_log_is_exported_once():
    """What arrives later isn't added, and nothing is overwritten. The manifest's hash is that of the file."""
    w = ended()
    real = w.bucket.create

    def lost(bucket, name, *rest):                      # the first export's answer
        real(bucket, name, *rest)
        if name == JOBLOG:
            raise Transient
    put_in(w.bucket, create=lost)
    w.tick("failed: Transient")
    put_in(w.bucket, create=real)
    first = w.bucket.all[LEDGER, JOBLOG]
    w.log["uid-0"].append(w.entry("uid-0", "late"))
    w.finalized()
    assert w.bucket.all[LEDGER, JOBLOG] == first and w.order.count(JOBLOG) == 1 and w.json(MANIFEST)["logs"][0]["sha256"] == task.sha(first)


def test_a_log_that_cannot_be_exported():
    """Tried again for a day after the Batch job's end. Then the record says so, and the money isn't held for good. No finalization starts without it."""
    w = ended()
    w.log.clear()
    w.tick("failed: KeyError")
    assert w.order == [] and len(w.batch.made) == 1
    w = ended(tasks=(0,), state="FAILED")
    w.log.clear()
    w.tick("failed: KeyError")
    w.now += 24 * HOUR - MIN
    w.tick("failed: KeyError")
    assert not w.has(RECORD)
    w.now += MIN
    w.tick()
    assert w.json(RECORD)["log"] == {"missing": "it couldn't be exported (KeyError)"} and not w.has(JOBLOG)
    w = ended().finalized()
    del w.log["uid-1"]
    w.now += 48 * HOUR                                  # nobody called for two days, and one failure isn't a day of them
    w.tick("failed: KeyError")
    w.now += 24 * HOUR
    w.tick("closed with")
    assert w.json(ACTUAL)["finalization_log"] == {"missing": "it couldn't be exported (KeyError)"} and w.r["record"] == "manifest.json"


# ------------------------------------------------ the bill

def test_when_the_bill_counts():
    w = ended().finalized()                             # gone at 12:25
    w.newest = w.now - MIN
    w.now += 24 * HOUR - MIN
    w.tick("waits for the bill")
    w.now += MIN
    w.tick("the bill doesn't show the job's end yet")
    assert not w.has(ACTUAL)
    w.newest += MIN
    w.tick("closed with")


def test_a_bill_without_the_jobs_vms():
    w = ended().finalized()
    w.now += 25 * HOUR
    w.cost = None
    w.tick("failed: the job had VMs, and the bill shows no cost of them")
    assert not w.has(ACTUAL) and w.r["state"] == "ENDED"
    del w.store.docs[f"vms/{w.rid}"]                    # nobody ever saw one
    w.tick("closed with")


def test_above_w():
    w = ended().finalized()
    w.now += 25 * HOUR
    w.cost = w.total = "99.00"
    w.tick(f"above its W of ${w.r['w']}: the bound is wrong")
    assert w.r["above_w"] and w.budget()[0] == w.r["actual"]


def test_the_daily_check():
    """Read at the first call, then every 12 hours, whether or not a job runs."""
    w = Ending()
    assert w.tick()["bill"] == "$1.75 belongs to no job: a person must look at it" and w.reads == 1
    w.now += 12 * HOUR - MIN
    assert "bill" not in w.tick() and w.reads == 1
    w.now += MIN
    w.total = "1.30"
    assert w.tick()["bill"] == "$0.05 belongs to no job" and w.reads == 2 and w.store.docs["budget/current"]["remainder"] == "0.05"


def test_the_check_and_the_cost_use_one_bill():
    """The check takes off the job's rows, and then the job is closed with the same ones. So what is held is at least the bill, before and after."""
    w = ended().finalized()
    w.now += 25 * HOUR
    w.reads = 0
    w.tick("closed with")
    b = w.store.docs["budget/current"]
    assert w.reads == 1 and b["bill_read_at"] == w.now.isoformat() and b["remainder"] == "1.75" and float(b["committed"]) + float(b["remainder"]) >= float(w.total)


def test_no_bill():
    w = ended().finalized()
    w.now += 25 * HOUR
    w.down = "bill"
    out = w.tick("waits for the bill")
    assert out["bill"] == "failed: ConnectionError" and w.r["state"] == "ENDED" and not w.has(ACTUAL)


def test_a_cost_that_was_saved_but_not_settled():
    """The call was killed between the two. The file counts, whatever the bill shows by now, and until the next check the remainder holds W more."""
    for newer in (False, True):
        w = ended().finalized()
        w.now += 25 * HOUR
        w.tick("closed with")
        saved, open_, w2 = w.bucket.all[LEDGER, ACTUAL], w.r["actual"], ended().finalized()
        w2.now += 25 * HOUR
        real = rs.reconcile
        try:
            setattr(rs, "reconcile", lambda *a, **kw: 1 / 0)
            w2.tick("failed: ZeroDivisionError")
        finally:
            setattr(rs, "reconcile", real)
        w2.now += MIN
        w2.cost, w2.total = "2.00", "4.00"
        if newer:
            rs.compare(w2.store, w2.read_bill()[0], w2.c.settings)
        w2.tick(f"closed with ${open_}")
        assert json.loads(w2.bucket.all[LEDGER, ACTUAL])["total_usd"] == json.loads(saved)["total_usd"] == w2.r["actual"]
        # The first bill: 3.00 - 1.25. The newer one: 4.00 less the 2.00 of the job, but no more than its W, and then W on top
        b, off = w2.store.docs["budget/current"], min(cost.Fraction(2), cost.Fraction(w2.r["w"]))
        assert b["remainder"] == ("1.75" if not newer else str(cost.round_up(4 - off + cost.Fraction(w2.r["w"]))))


def test_another_reservations_cost():
    w = ended().finalized()
    w.now += 25 * HOUR
    w.bucket.put(LEDGER, ACTUAL, limits.encode({"reservation_id": "f" * 32, "total_usd": "0.01"}))
    w.tick("failed: ledger/actual/ holds another reservation's cost")
    assert w.r["state"] == "ENDED"


# ------------------------------------------------ what isn't what it should be

def test_another_manifest():
    for change in ({"job_definition_sha256": "9" * 64}, {"job_id": "other"}):
        w = ended().finalized()
        w.bucket.put(LEDGER, MANIFEST, limits.encode({**w.json(MANIFEST), **change}))
        w.tick("failed: manifest.json isn't a manifest of this job")


def test_another_definition():
    w = ended()
    w.bucket.put(LEDGER, MERGED, limits.encode({**w.d, "purpose": "other"}), [])
    w.tick("failed: definition.json isn't the one that was reserved")
    del w.bucket.all[LEDGER, MERGED]
    w.tick("failed: definition.json isn't there")
    assert w.order == []


def test_a_missing_spend_record_is_made_up_for():
    name = "ledger/spend/pilot-1.json"
    for w in (ended(), ended(tasks=(0,)), ):
        kept = w.bucket.all.pop((LEDGER, name))
        w.tick()
        assert w.bucket.all[LEDGER, name] == kept
        w = ended()
        w.bucket.put(LEDGER, name, b"{}")
        w.tick("failed: ledger/spend/ holds another record")
    w = ended().finalized()
    kept = w.bucket.all.pop((LEDGER, name))
    w.tick()
    assert w.bucket.all[LEDGER, name] == kept


def test_one_that_fails_keeps_nothing_else_waiting():
    w = ended(tasks=(0,))
    w.store.docs["reservations/" + "0" * 32] = {**w.r, "job_id": "broken", "definition_sha256": "0" * 64}
    w.store.docs["jobs/broken"] = {"reservation_id": "0" * 32}
    out = w.tick("waits for the bill")
    assert out["broken"] == "failed: definition.json isn't there" and "bill" in out


def test_how_often_the_bucket_is_asked():
    """The definition is read once, and while the job waits for its bill nothing in the bucket is read or listed."""
    w = ended().finalized()
    w.tick("waits for the bill")
    w.calls.clear()
    for _ in range(20):
        w.now += 5 * MIN
        w.tick("waits for the bill")
    assert not {"get", "list", "metadata"} & set(w.calls)
    w = ended()
    w.batch.fault = "never"
    w.tick("UNKNOWN")
    w.calls.clear()
    w.tick("STARTED")
    assert w.calls == []


def test_no_commit_without_its_lock():
    for project in ("strathe-ci", "strathe-studies"):
        w = World(project)
        del w.github.files[SHA, "uv.lock"]
        refused(w, "uv.lock: the commit has none")


# ------------------------------------------------ what the breaks asked for

def test_the_facts_are_there_already():
    """The call that wrote them was killed before the finalization's request, or it lost the answer. They stay as they are."""
    w = ended()
    real = w.bucket.create

    def lost(bucket, name, *rest):
        real(bucket, name, *rest)
        if name == FACTS:
            raise Transient
    put_in(w.bucket, create=lost)
    w.tick("failed: Transient")
    assert w.r["fin_requests"] == 0
    w.stop()                                            # nor does a later cancellation change them
    kept = w.bucket.all[LEDGER, FACTS]
    w.finalized()
    assert w.bucket.all[LEDGER, FACTS] == kept and w.json(MANIFEST)["cancellation"] is None
    w.closed("NO_MANIFEST.json")


def test_a_record_beside_a_manifest():
    """However it came there: the job is closed as one that isn't citable, and the record stays as it is."""
    w = ended().finalized()
    w.bucket.put(LEDGER, RECORD, b'{"outcome":"cancelled"}\n')
    w.closed("NO_MANIFEST.json")
    assert w.bucket.all[LEDGER, RECORD] == b'{"outcome":"cancelled"}\n'


def test_the_price_changed():
    """W is what was reserved. The table is newer now and dearer: W_wall stays a part of W, or the manifest would be refused."""
    w = ended()
    dear = {k: (cost.Fraction(v) * 3 if k not in ("storage",) else v) for k, v in PRICES.price.items()}
    w.change(prices=dataclasses.replace(PRICES, price=dear))
    w.e = dataclasses.replace(w.e, c=w.c)
    w.finalized()
    assert w.json(MANIFEST)["cost"]["w_wall_usd"] == w.r["w"] == w.json(MANIFEST)["cost"]["w_usd"]


def test_the_accrued_cost_of_a_vm():
    """A VM that ran longer than any attempt counts until it was last seen."""
    w = ended()
    w.store.docs[f"vms/{w.rid}"]["77"].update(usd_per_hour="60.000000000", seen=(START + 18 * MIN).isoformat())
    w.finalized()
    assert 18.7 <= float(w.json(MANIFEST)["cost"]["accrued_usd"]) < 18.8        # 17 min x $1.10, and an attempt for some minutes beside it


def test_a_closing_race():
    """Another call has written the same file between this one's look and its write. That one counts."""
    w = ended(tasks=(0,), state="FAILED")
    real = w.bucket.create

    def second(bucket, name, data, metadata):
        if name in (RECORD, ACTUAL, JOBLOG):
            other = {RECORD: b'{"outcome":"failed"}\n', JOBLOG: b"other\n"}.get(name) or limits.encode({**json.loads(data), "total_usd": "1.99"})
            w.bucket.put(bucket, name, other)
        return real(bucket, name, data, metadata)
    put_in(w.bucket, create=second)
    w.tick("waits for the bill")
    assert w.bucket.all[LEDGER, RECORD] == b'{"outcome":"failed"}\n' and w.order == []
    w.now += 25 * HOUR
    w.tick("closed with $1.99")
    assert w.r["actual"] == "1.99"


# ------------------------------------------------ failures, kills and two calls at once

HISTORIES = {"finished": lambda: ended("strathe-studies", partner=True), "failed": lambda: ended(tasks=(0,), state="FAILED")}


def go_on(w):
    """The next hours and days, with nothing going wrong any more, up to the closed reservation."""
    for _ in range(12):
        w.tick()
        if w.r["state"] == "SUBMITTED" and w.r["fin_uid"] and not w.r["fin_ended_at"]:
            w.finalize()
            w.over(first=False, minutes=5)
        elif w.r["state"] == "ENDED":
            w.now += 13 * HOUR
        elif w.r["state"] == "RECONCILED":
            return
    pytest.fail(f"not closed: {w.r}, {w.tick()}")


def consistent(w):
    """One finalization at most, one record, every file once, and the money: the actual cost and no more, with the file that says it."""
    assert w.r["state"] == "RECONCILED" and w.budget()[:2] == (w.r["actual"], []) and w.json(ACTUAL)["total_usd"] == w.r["actual"]
    assert w.has(w.r["record"].join(["results/pilot-1/", ""])) and w.has(JOBLOG) and len(w.batch.made) <= 2
    files = [x for x in w.order if x != "batch"]        # a create request may be sent again, and Batch refuses a second job of the name
    assert len(files) == len(set(files))
    assert w.has(MANIFEST) or w.has(RECORD)
    b = w.store.docs["budget/current"]
    assert float(b["committed"]) + float(b["remainder"]) >= float(w.total)


@pytest.mark.parametrize("history", HISTORIES)
def test_every_lookup_that_fails_after_the_end(history):
    """Each outside call of each phase fails once. The step says so without the error's own text, and the next calls finish the job."""
    failed = set()
    for days in (0, 25):
        n = 0
        while True:
            n += 1
            w = HISTORIES[history]()
            if days:
                w.tick()
                if history == "finished":
                    w.finalize()
                    w.over(first=False, minutes=5)
                w.now += days * HOUR
            w.calls.clear()
            w.down = n
            out = w.tick()
            if len(w.calls) < n:
                break
            assert "ConnectionError" in json.dumps(out) and "secret-name" not in json.dumps(out), (w.calls, out)
            failed.add(w.calls[n - 1])
            w.down = None
            go_on(w)
            consistent(w)
        assert n > 3
    assert failed >= {"get", "metadata", "list", "entries", "bill", "written"} and (history != "finished" or failed >= {"events", "attempts", "file"})


@pytest.mark.parametrize("history", HISTORIES)
def test_killed_at_every_step_after_the_end(history):
    for days in (0, 25):
        at = 0
        while True:
            at += 1
            w = HISTORIES[history]()
            if days:
                w.tick()
                if history == "finished":
                    w.finalize()
                    w.over(first=False, minutes=5)
                w.now += days * HOUR
            if not standins.killed(w, w.tick, at):
                break
            w.e = dataclasses.replace(w.e, definitions={})      # another process
            go_on(w)
            consistent(w)
        assert at > 15


@pytest.mark.parametrize("history", HISTORIES)
def test_two_ticks_at_once(history):
    """The second call starts at each step of the first."""
    for days in (0, 25):
        for at in range(1, 200):
            w = HISTORIES[history]()
            if days:
                w.tick()
                if history == "finished":
                    w.finalize()
                    w.over(first=False, minutes=5)
                w.now += days * HOUR
            inner: list = []
            count = Bag(n=0)

            def step():
                count.n += 1
                if count.n == at and not inner:
                    inner.append(None)
                    w.now += MIN
                    w.cost, w.total = "1.30", "3.10"            # its bill is newer
                    w.tick()
            w.store.steps = w.batch.steps = step
            put_in(w, steps=step)
            w.tick()
            w.store.steps = w.batch.steps = lambda: None
            put_in(w, steps=lambda: None)
            if not inner:
                break
            go_on(w)
            w.now += 13 * HOUR
            w.tick()
            consistent(w)
        assert at > 15


def test_random_histories():
    """600 jobs with random endings and random failures of every service at each call. Each is closed in the end, with a manifest or a record of
    why not, and at each moment the slot or the money of an open job is held."""
    rng = random.Random(1232)
    records: dict = {}
    for _ in range(600):
        project = rng.choice(["strathe-ci", "strathe-studies"])
        w = Ending(project, partner=project == "strathe-studies" and rng.random() < 0.3).work(*rng.choice([(), (0,), (0, 1), (0, 1), (0, 1)]))
        stopped = rng.random() < 0.3
        if stopped:
            w.stop()
        w.over("CANCELLED" if stopped else rng.choice(["SUCCEEDED", "FAILED"]))
        late = False
        for _ in range(60):
            w.down = rng.choice([None, None, None, "get", "list", "metadata", "entries", "events", "attempts", "file", "bill", "written"])
            w.bucket.fault, w.batch.fault = rng.choice([None, None, "refused", "lost"]), rng.choice([None, None, "refused", "never", "lost"])
            out = w.tick()
            w.down = w.bucket.fault = w.batch.fault = None
            assert "secret-name" not in json.dumps(out)
            if w.r["state"] == "RECONCILED":
                break
            assert w.budget()[0] == w.r["w"]
            if w.r["state"] == "SUBMITTED":
                if w.r["fin_uid"] and w.r["fin_ended_at"] is None:
                    good = rng.random() < 0.7
                    if good:
                        w.finalize()
                    w.over("SUCCEEDED" if good else "FAILED", first=False, minutes=5)
                    if not late and rng.random() < 0.3:
                        late = True
                        w.stop("uid-1", "late")
                else:
                    w.follow(rng.choice([5, 5, 30]))
            else:
                w.now += rng.choice([5 * MIN, 5 * HOUR])
        consistent(w)
        assert not stopped or w.r["record"] == "NO_MANIFEST.json" or w.json(MANIFEST)["cancellation"]["uid"] == "uid-0"
        assert not late or w.r["record"] == "NO_MANIFEST.json" and w.json(RECORD)["outcome"] == "cancelled"
        key = (w.r["record"], w.json(RECORD)["outcome"] if w.has(RECORD) else None)
        records[key] = records.get(key, 0) + 1
    assert set(records) == {("manifest.json", None), *(("NO_MANIFEST.json", x) for x in ("failed", "cancelled", "out of time"))}, records


# ---------------------------------------------------------------- each rule of part 3 broken on purpose

ENDS = [test_the_whole_way, test_the_whole_way_of_a_study, test_the_whole_way_with_partner_data, test_a_task_that_failed, test_no_task_at_all, test_cancelled_with_a_task_missing,
        test_cancelled_when_all_was_done, test_cancelled_by_somebody_else, test_cancelled_after_the_manifest, test_cancelled_while_it_waits_for_the_bill, test_the_finalization_failed,
        test_the_finalization_was_too_late, test_no_finalization_in_time, test_the_finalizations_answer_was_lost, test_nothing_happens_too_early, test_a_reservation_without_a_job,
        test_a_long_reason_is_cut, test_the_exported_log, test_a_log_is_exported_once, test_a_log_that_cannot_be_exported, test_when_the_bill_counts, test_a_bill_without_the_jobs_vms,
        test_above_w, test_the_daily_check, test_the_check_and_the_cost_use_one_bill, test_no_bill, test_a_cost_that_was_saved_but_not_settled, test_another_reservations_cost,
        test_another_manifest, test_another_definition, test_a_missing_spend_record_is_made_up_for, test_one_that_fails_keeps_nothing_else_waiting, test_how_often_the_bucket_is_asked,
        test_no_commit_without_its_lock, test_the_actual_cost, test_big_results_are_billed_to_their_buckets_project, test_who_is_billed_for_a_bucket, test_the_log_stays_within_its_limit,
        test_the_facts_are_there_already, test_a_record_beside_a_manifest, test_the_price_changed, test_the_accrued_cost_of_a_vm, test_a_closing_race, *(lambda x=x: test_another_jobs_entry(x) for x in FOREIGN)]
PASSED: set = set()
END_BREAKS = [
    ('return hashes(_look("uv.lock", github.file, sha, "uv.lock"))["sha256"]', 'return hashes(_look("uv.lock", github.file, sha, "jobs/prices.yaml"))["sha256"]'),
    ('    lock_sha256(c.github, d["git_sha"])\n    codes', "    codes"),
    ("BILL_WAIT = dt.timedelta(hours=24)", "BILL_WAIT = dt.timedelta(hours=23)"), ("LOG_PATIENCE = dt.timedelta(hours=24)", "LOG_PATIENCE = dt.timedelta(hours=23)"),
    ("LOG_PATIENCE = dt.timedelta(hours=24)", "LOG_PATIENCE = dt.timedelta(hours=25)"), ("COMPARE_EVERY = dt.timedelta(hours=12)", "COMPARE_EVERY = dt.timedelta(hours=11)"),
    ("COMPARE_EVERY = dt.timedelta(hours=12)", "COMPARE_EVERY = dt.timedelta(hours=13)"), ('BILLED = {"strathe-results": validate.CI', 'BILLED = {"strathe-results": validate.STUDIES'),
    ('"batch_agent_logs")    #', '"cloudaudit")    #'), ('for x in (r["uid"], r["fin_uid"]) if x]\n        return', 'for x in (r["uid"],) if x]\n        return'),
    # the definition
    ("    if sha256 not in e.definitions:", "    if True:"), ('[:1 if e.c.settings.project == validate.CI else 2]', "[:1]"), ("_need(rs.definition_sha256(d) == sha256,", "_need(True,"),
    # the tasks and the log
    ('if f"tasks/{i}/COMPLETE.json" in there]', "if True]"), ('labels.get("job_uid") != uid or ', ""), (' or x.get("logName") not in allowed:', ":"),
    ("        if cut := len(line) > room:", "        if cut := False:"), ("        if cut := len(line) > room:", "        if cut := len(line) >= room:"), ("        room -= len(line)\n", ""),
    ("limit - len(end(10**12, False)), False", "limit, False"), ("end(len(out), cut)", "end(len(out), False)"), ("end(len(out), cut)", "end(0, cut)"),
    ('("logName", "resource", "receiveTimestamp", "insertId")', '("logName", "resource", "receiveTimestamp")'), ('{k: v for k, v in labels.items() if k != "job_uid"}', "labels"),
    ("    if path not in there:\n", "    if True:\n        there = {**there}\n        e.c.bucket.all.pop((where, name), None)\n"), ("        except Exists:\n            pass\n    return {\"path\": path", "        except ZeroDivisionError:\n            pass\n    return {\"path\": path"),
    ("    if uid is None:\n        return {\"missing\"", "    if False:\n        return {\"missing\""), ('                return known["since"]\n', "                pass\n"), ('            tx.set(f"unlogged/{uid}", {"since": now.isoformat()})\n', ""),
    ("        if now < rs._when(e.c.store.run(first)) + LOG_PATIENCE:\n            raise\n", ""), ("        if now < rs._when(e.c.store.run(first)) + LOG_PATIENCE:\n", "        if True:\n"),
    # the facts
    ('cost.money(terms["vms"]) + cost.money(terms["disks"])', 'cost.money(terms["vms"])'), ('w_wall = min(cost.money(cost.round_up(cost.money(terms["vms"]) + cost.money(terms["disks"]))), cost.money(r["w"]))', 'w_wall = cost.money(terms["vms"]) + cost.money(terms["disks"])'),
    ('rs._when(r["job_gone_at"]), list(vms.values()))', 'rs._when(r["deadline"]), list(vms.values()))'), ('rs._when(r["job_gone_at"]), list(vms.values()))', 'rs._when(r["job_gone_at"]), [])'),
    ("stop = cancelled[0] if cancelled else None", "stop = None"), ('"account": a["approver"], "at": a["time"]', '"account": a["time"], "at": a["approver"]'), ('"approval": a and {', '"approval": None and {'),
    ('stop and {"at": _z(stop["asked_at"] or stop["crossed"])', 'stop and {"at": _z(stop["crossed"])'), ('stop and {"at": _z(stop["asked_at"] or stop["crossed"])', 'stop and {"at": _z(stop["asked_at"])'),
    ('"cancellation": stop and', '"cancellation": None and'), ('{f: "B" for f', '{f: "C" for f'), ('"registry_codes": codes,', '"registry_codes": [],'), ('"e_usd": r["e"], "w_usd": r["w"], "w_wall_usd"', '"e_usd": r["w"], "w_usd": r["w"], "w_wall_usd"'),
    ('"accrued_usd": str(cost.round_up(spent))', '"accrued_usd": "0.00"'), ('"project": c.settings.project, "job_definition', '"project": "strathe-ci", "job_definition'),
    # the finalization
    ('    if rs._time(c.clock) >= rs._when(r["deadline"]):\n        return "too late', '    if False:\n        return "too late'), ('    if rs._time(c.clock) >= rs._when(r["deadline"]):\n        return "too late', '    if rs._time(c.clock) >= rs._when(r["deadline"]) - dt.timedelta(minutes=71):\n        return "too late'),
    ('    if not r["fin_requests"]:   ', "    if True:   "), ('        _need(spend_record(c, rid), "ledger/spend/ holds another record of this job_id")\n        there', "        there"),
    ('if len(_committed(d, there)) < d["task_count"]:', "if False:"), ("return None if rs.rule_out_finalization(c.store, rid) else \"waits\"", 'return "waits"'), ('        if "facts.json" not in there:', "        if True:"),
    ('return f"finalization: {rs.start_finalization(c.store, c.batch, rid, d, c.settings, c.prices, c.keep, c.clock)}"', 'return "finalization: STARTED"'),
    ("LOG, r[\"uid\"], limits.job_log_bytes(d))\n            c.bucket", "LOG, r[\"uid\"], limits.job_log_bytes(d) + 2**21)\n            c.bucket"),
    # NO_MANIFEST.json
    ('    done = len(committed) == d["task_count"]', "    done = False"), ('    late = r["fin_ended_at"] is None or ', "    late = "), ('rs._when(r["fin_ended_at"]) >= rs._when(r["deadline"])      #', 'rs._when(r["fin_ended_at"]) > rs._when(r["deadline"])      #'),
    ('rs._when(r["fin_ended_at"]) >= rs._when(r["deadline"])      #', 'True      #'), ("    if cancelled:\n        outcome", "    if False:\n        outcome"), ('"committed": committed,', '"committed": [],'),
    ('"finalization_ended": _z(r["fin_ended_at"])', '"finalization_ended": None'), ('_z((cancelled[0]["asked_at"] or cancelled[0]["crossed"]) if cancelled else None)', "None"), ('"ended": _z(r["job_ended_at"]), "gone"', '"ended": _z(r["reserved_at"]), "gone"'),
    ("    keep = min(len(reason), limits.REASON)", "    keep = len(reason)"), ('reason if keep == len(reason) else reason[:keep] + "..."', "reason[:keep]"), ('reason if keep == len(reason) else reason[:keep] + "..."', "reason"),
    ("        keep //= 2\n", "        keep = 0\n"), (" > limits.record_bytes(d):", " > 10**9:"),
    # close()
    ('    if wrong or m["job', '    if m["job'), ('    if wrong or m["job_definition_sha256"] != r["definition_sha256"]:', "    if wrong:"), ('return [m["cancellation"]["uid"]] if m["cancellation"] else []', "return []"), ('return [m["cancellation"]["uid"]] if m["cancellation"] else []', 'return ["uid-0", "uid-1"]'),
    ('{x["uid"] for x in cancelled} <= set(closing["named"]))', "True)"), ("    if not rs.all_gone(r):\n", "    if False:\n"), ('    _need(spend_record(c, rid), "ledger/spend/ holds another record of this job_id")\n    m, named', "    m, named"),
    ('    if "NO_MANIFEST.json" in there:\n        pass', '    if False:\n        pass'), ('    elif m and {x["uid"] for x in cancelled} <= set(named):', "    elif m:"), ('    elif m and {x["uid"] for x in cancelled} <= set(named):', "    elif False:"),
    ("        log = _export_or_say(e, d, there, LOG, r[\"uid\"], limits.job_log_bytes(d))\n", "        log = {\"missing\": \"\"}\n"), ("        except Exists:\n            pass\n    second", "        except ZeroDivisionError:\n            pass\n    second"),
    ('limits.finalize_log_bytes(d)) if r["fin_requests"] else None', 'limits.finalize_log_bytes(d)) if False else None'), ('limits.finalize_log_bytes(d)) if r["fin_requests"] else None', 'limits.finalize_log_bytes(d))'),
    ('FINALIZATION_LOG, r["fin_uid"], limits.finalize_log_bytes(d))', 'FINALIZATION_LOG, r["uid"], limits.finalize_log_bytes(d))'), ('FINALIZATION_LOG, r["fin_uid"], limits.finalize_log_bytes(d))', 'FINALIZATION_LOG, r["fin_uid"], limits.job_log_bytes(d))'),
    ("    there = _folder(c, d)\n    a, b", "    a, b"), ('"checkpoint_bytes": d["max_checkpoint_bytes"]', '"checkpoint_bytes": 0'),
    ('any((x.name, x.md5) == (name, hashes(data)["md5"])', "any(True"), ('any((x.name, x.md5) == (name, hashes(data)["md5"])', 'any(False'), ('m["requests"][k] if m else d[f"max_{k}"]', 'd[f"max_{k}"]'), ('m["requests"][k] if m else d[f"max_{k}"]', 'm["requests"][k] if m else 0'),
    ('sum(x.size for x in there.values()),\n', "0,\n"), ('"objects": len(there)', '"objects": 0'), ('    c.store.run(lambda tx: tx.set(f"closing/{rid}", found))\n', "    pass\n"),
    # the actual cost
    ('k["class_b"] + k["objects"], 1000)', 'k["class_b"], 1000)'), ('Fraction(k["class_a"], 1000) * p.of("class_a") + ', ""), ('("logging", Fraction(logged, gib)', '("logging", Fraction(0, gib)'), ("cost._gib_months(k[\"bytes\"], c.keep.results_days)", "cost._gib_months(k[\"bytes\"], 30)"),
    ('("export", size * p.of("egress"), stored)', '("export", size * 0, stored)'), ("cost.CHECKPOINT_DAYS + c.keep", "0 * c.keep"), ('BILLED[k["checkpoint_bucket"]]),', "stored),"), ('("storage requests", requests, None)', '("storage requests", requests, c.settings.project)'),
    ("sum(copy.values(), Fraction(0)), \"strathe-store\")", "Fraction(0), \"strathe-store\")"), ("sum(copy.values(), Fraction(0)), \"strathe-store\")", "sum(copy.values(), Fraction(0)), c.settings.project)"), ("if who == c.settings.project), Fraction(0))", "if True), Fraction(0))"),
    ('size, stored = Fraction(k["bytes"], gib), BILLED[k["bucket"]]', 'size, stored = Fraction(k["bytes"], gib), c.settings.project'), ("cost.money(compute, \"the bill's rows of the job\"), c.settings.project)", "cost.money(compute, \"the bill's rows of the job\"), None)"),
    # the end of the money
    ('    if x.get("reservation_id") != rid:', "    if False:"), ('rs._when(x["bill_read_at"]), settled=True)', 'rs._when(x["bill_read_at"]))'), ('k["record"], tuple(k["named"])', 'k["record"], ()'), ('x["total_usd"], k["record"]', 'x["in_project_usd"], k["record"]'),
    ('x["in_project_usd"], rs._when(', '"0.00", rs._when('), ("the bound is wrong\" if above else \"\")", "the bound is wrong\" if False else \"\")"), ('    if newest < rs._when(r["fin_gone_at"] or r["job_gone_at"]):', "    if False:"),
    ('    if newest < rs._when(r["fin_gone_at"] or r["job_gone_at"]):', '    if newest <= rs._when(r["fin_gone_at"] or r["job_gone_at"]):'), ("    if vms and cost.money(compute) == 0:", "    if False:"), ("    if vms and cost.money(compute) == 0:", "    if cost.money(compute) == 0:"),
    ('for x in (r["uid"], r["fin_uid"]) if x)\n    lines', 'for x in (r["uid"],) if x)\n    lines'), ('"finalization_log": k["finalization_log"]})', '"finalization_log": None})'), ("    except Exists:                                      # another call was faster\n        raw", "    except ZeroDivisionError:                                      # another call was faster\n        raw"),
    ("        raw = c.bucket.get(LEDGER, name)\n    return", "        pass\n    return"),
    # tick()
    ('        if r["job_gone_at"] is None or r["fin_uid"]:', '        if r["fin_uid"]:'), ('        if r["job_gone_at"] is None or r["fin_uid"]:', '        if r["job_gone_at"] is None:'), ("        r, cancelled, vms, closing = _saved(e.c, rid)\n    if r", "    if r"),
    ("    if not _covers(closing, cancelled) and ", "    if closing is None and "), ("    if not _covers(closing, cancelled) and ", "    if "), ('+ BILL_WAIT:\n        return "waits', '+ BILL_WAIT:\n        return None and "waits'),
    ('rs._when(r["fin_gone_at"] or r["job_gone_at"]) + BILL_WAIT', 'rs._when(r["job_gone_at"]) + BILL_WAIT'), ("        return f\"failed: {type(why).__name__}\"", "        return f\"failed: {why}\""), ("    except Exception as why:                            # its", "    except ZeroDivisionError as why:                            # its"),
    ('    except (rs.Broken, rs.OldBill, Refused) as why:\n        return f"failed: {why}"\n', ""), ("_follow_up(e, rid) or _old_cost(c, rid))", "_follow_up(e, rid))"), ("        if r[\"state\"] in (rs.SUBMITTED, rs.ENDED):", "        if True:"),
    ("    if not waiting and last and", "    if last and"), ("    if not waiting and last and", "    if not waiting or last and"), ("        remainder, look = rs.compare(c.store, bill, c.settings)\n", "        remainder, look = \"1.75\", True\n"), ('": a person must look at it" if look else ""', '""'),
    ('if seen else "waits for the bill"', 'if True else ""'),
]


@pytest.mark.parametrize("n", range(len(END_BREAKS)))
def test_a_broken_rule_after_the_end_is_noticed(n, monkeypatch):
    old, new = END_BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in submission.py {SOURCE.count(old)} times"
    for t in ENDS:
        if t not in PASSED:                             # each passes on the real code, once in this process
            t()
            PASSED.add(t)
    monkeypatch.setitem(globals(), "s", module(SOURCE.replace(old, new)))
    for t in ENDS:
        try:
            t()
        except (NameError, SyntaxError):                # the break itself is wrong, so it shows nothing
            raise
        except (Exception, pytest.fail.Exception):
            return
    pytest.fail(f"nothing notices {new!r} for {old!r}")
