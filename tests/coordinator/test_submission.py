"""T0-11H, part 2: one submission (plan section 2c; the coordinator's half of P-0.3, offline). GitHub, the registry, Cloud Build, Cloud Storage,
Firestore and Batch are stand-ins, so this shows that the logic is right, not that the real services behave as assumed: no P-check is
claimed. The reservations, the renderer, the validator and the forecast are the real ones. BREAKS, at the end, breaks each rule on purpose."""
import copy
import dataclasses
import datetime as dt
import importlib.util
import json
import random
import sys
import types
from pathlib import Path
from types import SimpleNamespace as Bag
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "jobs"), str(Path(__file__).parent)]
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
        self.files = {(SHA, "jobs/prices.yaml"): b"a: 1\n", (SHA, "jobs/README.md"): b"\xff"}
        for record, more in (("ntnu_ariel", {"kind": "source", "permissions": {"cloud_storage": "allowed"}}), (A, {"kind": "partner_source", "internal_testing": {"permitted": True}}),
                             (B, {"kind": "partner_source", "internal_testing": {"permitted": True}})):
            self.record(record, **more)

    def record(self, name, **more):
        path = ("main", f"data_registry/sources/{name}.yaml")
        old = yaml.safe_load(self.files[path]) if path in self.files else {"source_id": name, "state": "ACTIVE", "rights_status": "UNRESOLVED"}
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


class Bucket:
    """`fault`: what happens to the next create: refused (Transient, not made) or lost (made, and the answer is lost)."""
    def __init__(self, w):
        self.w, self.all, self.meta, self.fault = w, {}, {}, None

    def put(self, bucket, name, data, codes=None):
        self.all[bucket, name] = data
        self.meta[bucket, name] = {} if codes is None else {"registry-codes": json.dumps(codes)}

    def get(self, bucket, name):
        self.w.asked("get")
        if (bucket, name) not in self.all:
            raise Missing
        return self.all[bucket, name]

    def metadata(self, bucket, name):
        self.w.asked("metadata")
        if (bucket, name) not in self.all:
            raise Missing
        return dict(self.meta[bucket, name])

    def list(self, bucket, prefix):
        self.w.asked("list")
        return [Item(n, len(x), "") for (b, n), x in sorted(self.all.items()) if b == bucket and n.startswith(prefix)]

    def create(self, bucket, name, data, metadata):
        self.w.steps()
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
        d = {**example(), "machine": {"type": "n2-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "Intel Ice Lake"}, "args": ["-m", "services.task.main"],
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

    def private(self, *codes, job="pilot-1", meta=None, **changes):
        """The definition names these partners' records, and the private list has two files for each."""
        self.define(inputs=[*example()["inputs"], *({"registry_code": c} for c in codes)], approval="human")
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
        "job_id": "pilot-1", "reservation_id": rid, "e": r["e"], "w": r["w"], "deadline": "2027-01-10T13:15:00+00:00", "l_watch_s": 1800, "approval": None, "batch_job_uid": "uid-0"}
    assert r["state"] == "SUBMITTED" and r["definition_sha256"] == rs.definition_sha256(w.sent) and w.budget() == (r["w"], [rid], {r["runner"]: rid})
    (spec,) = w.batch.specs
    assert spec["jobId"] == f"rsv-{rid}" and spec["parent"] == "projects/strathe-ci/locations/us-central1"
    assert spec["job"]["taskGroups"][0]["taskSpec"]["runnables"][0]["container"]["imageUri"] == IMAGE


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
    for change, why in ((lambda w: w.bucket.all.pop(("strathe-data-partner", LIST)), "there is none"), (lambda w: w.bucket.all.update({("strathe-data-partner", LIST): b'{"secret-name'}), "it isn't JSON"),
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


def test_our_own_earlier_results_bring_their_codes():
    w = World(**earlier())
    w.bucket.put("strathe-results", "results/old/definition.json", b"{}", [])
    accepted(w)
    assert w.bucket.meta["strathe-results", MERGED] == {"registry-codes": "[]"}
    for change, why in ((lambda w: None, "an earlier job's definition: it isn't there"), (lambda w: w.bucket.put("strathe-results", "results/old/definition.json", b"{}"), "doesn't say whose data"),
                        (lambda w: w.bucket.put("strathe-results", "results/old/definition.json", b"{}", [A]), "its results are in the open bucket")):
        w = World(**earlier())
        change(w)
        refused(w, why)
    w = study()                                         # a restricted one: named by code, and it was made from two partners' data
    w.private(A, uri="gs://strathe-results-restricted/results/old/secret-name")
    entries = json.loads(w.bucket.all["strathe-data-partner", LIST])
    entries["inputs"].pop()
    w.bucket.all["strathe-data-partner", LIST] = json.dumps(entries).encode()
    refused(w, "an earlier job's definition: it isn't there")
    w.bucket.put("strathe-results-restricted", "results/old/definition.json", b"{}", [A, B])
    w.github.record(B, state="WITHDRAWN")               # a partner's withdrawal reaches what was made from its data
    refused(w, f"the data-rights record {B}: it is 'WITHDRAWN'")
    w.github.record(B, state="ACTIVE")
    accepted(w)
    assert w.bucket.meta["strathe-results-restricted", MERGED] == {"registry-codes": json.dumps([A, B])}


@pytest.mark.parametrize("record", ["ntnu_ariel", A])
def test_the_rights(record):
    path, partner = ("main", f"data_registry/sources/{record}.yaml"), record == A
    wrong: tuple = (({"state": "WITHDRAWN"}, "WITHDRAWN"), ({"state": "BLOCKED_RIGHTS"}, "BLOCKED_RIGHTS"), ({"state": None}, "it is"), ({"rights_status": "REFUSED"}, "REFUSED"), ({"rights_status": None}, "it is"),
                        ({"source_id": "other"}, "it is another one"), ({"kind": "source" if partner else "partner_source"}, "of another kind"),
                        *(({"permissions": {"cloud_storage": x}, "internal_testing": {"permitted": not partner}}, "doesn't permit storage and processing in the cloud") for x in ("not_allowed", "unknown", None)),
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
    w.github.record(record, rights_status="CLEARED")
    accepted(w)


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
        w.bucket.w = w.github.w = Bag(asked=lambda what: step(), steps=step, order=w.order)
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


SENT, SET, LISTED, OLD = [test_what_the_runner_sends_must_be_the_commits], [test_what_isnt_set_or_known_refuses_every_study], [test_the_private_list], [test_our_own_earlier_results_bring_their_codes]
CI, STUDY, PARTNER, LOOKUPS = [test_a_job_in_ci], [test_a_study], [test_a_study_on_partner_data], [test_every_lookup_that_fails_is_a_refusal]
AGAIN = [lambda: test_asked_again_after_every_kind_of_lost_answer("strathe-ci"), lambda: test_asked_again_after_every_kind_of_lost_answer("strathe-studies")]
KILLED = [lambda: test_killed_at_every_step("strathe-studies")]
FILLED = [lambda: test_the_file_leaves_out_what_is_filled_in("strathe-ci"), lambda: test_the_file_leaves_out_what_is_filled_in("strathe-studies")]
NAMES, TWO, GOOD = [test_the_file_may_have_any_name_in_ci_only], [test_two_good_images], [test_a_failed_build_beside_a_good_one]
FOLDER, ONCE, MEANWHILE, SPEND = [test_a_folder_that_isnt_empty], [test_a_job_id_is_used_once], [test_another_definition_appears_meanwhile], [test_the_spend_record_is_made_up_for]
RENDER, TIERS, ANY = [test_a_request_that_cant_be_rendered_gives_everything_back], [test_the_tier_decides_the_project], [test_the_commit_may_be_on_any_branch_and_below_its_tip]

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
    ('_need(image in passed_images(c.bucket, sha),', "_need(True,", C("no report")), ("    check_image(c.registry, image, sha)\n    return found", "    return found", C("another label")),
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
    ("{validate.LISTS}/{job_id}.json", "{validate.LISTS}/pilot-2.json", PARTNER), ("    if project == validate.STUDIES:\n        name", "    if True:\n        name", [test_partner_data_never_in_ci]),
    ('raise Refused("the private list: it isn\'t JSON") from None', "raise", LISTED), ('_need(private is not None, "the private', '_need(True, "the private', LISTED),
    ("private, project)\n    _need(not wrong,", "private, project)\n    _need(True,", LISTED + [lambda: test_every_rule_of_the_definition_is_asked("strathe-ci", {"args": ["-m", "study"]}, "task program")]),
    ("private, project)\n    _need(not wrong,", "None, project)\n    _need(not wrong,", PARTNER), ('"the private list") == named,', '"the private list") >= named,', LISTED), ('"the private list") == named,', '"the private list") <= named,', LISTED),
    ("isinstance(codes, list) and", "", LISTED), ("isinstance(x, str) and re.fullmatch(validate.CODE, x) for x in codes)", "isinstance(x, str) for x in codes)", LISTED), ("all(isinstance(x, str) and re", "all(re", LISTED),
    ("    except ValueError:\n        codes = None", "    except ZeroDivisionError:\n        codes = None", LISTED), ("        raise Refused(f\"{what}: it isn't there\") from None", "        codes = []", OLD),
    ("{(p[2], p[4])", "{(validate.OWN_RESULTS[0], p[4])" , OLD), ("not earlier or where in validate.RESTRICTED_BUCKETS", "True", OLD), ("        codes |= earlier", "        pass", OLD), ("return sorted(codes)", "return sorted(codes)[:1]", PARTNER + OLD),
    ("check_rights(c.github, d, codes)", "check_rights(c.github, d, [])", OLD), ("    check_rights(c.github, d, codes)\n", "", R("ntnu_ariel") + R(A)), ("| set(codes)):\n", "):\n", OLD), ("github.file, MAIN,", 'github.file, d["git_sha"],', R("ntnu_ariel")),
    ("    except (ValueError, RecursionError):\n            raise Refused(f\"{what}: it can't", "    except ZeroDivisionError:\n            raise Refused(f\"{what}: it can't", R(A)), ('isinstance(r, dict) and r.get("source_id")', 'r.get("source_id")', R(A)),
    ('r.get("source_id") == record', "True", R(A)), ('_need(r.get("kind") == ("partner_source" if partner else "source"),', "_need(True,", R(A)), ('r.get("state") == "ACTIVE" and ', "", R(A)), ('r.get("state") == "ACTIVE"', 'r.get("state") != "WITHDRAWN"', R(A)),
    ('r.get("rights_status") in ("CLEARED", "UNRESOLVED")', "True", R(A)), ('("CLEARED", "UNRESOLVED")', '("CLEARED",)', CI), ('("CLEARED", "UNRESOLVED")', '("UNRESOLVED",)', R(A)),
    ("    _need(allowed,", "    _need(True,", R(A)), ("    _need(allowed,", "    _need(True,", R("ntnu_ariel")), ('"permitted") is True if partner', '"permitted") if partner', R(A)), ('"cloud_storage") == "allowed"', '"cloud_storage") != "not_allowed"', R("ntnu_ariel")),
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
