"""The partner deletion procedure (plan section 2d, P-0.15), on a made-up partner. Run: python -m pytest tests/delete_partner

Nothing here is real: the buckets, drive, cloud copy, keys and coordinator are the fakes below, written from the plan's words and not
from the script. They show that the procedure is right if the real ones behave as these do. T0-15 has to show that they do."""
import datetime
import hashlib
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "archive"))
import delete_partner as dp  # noqa: E402

TODAY = datetime.date(2027, 2, 3)
P, OTHER = "partner_x", "partner_y"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def md5(text):
    return hashlib.md5(text.encode()).hexdigest()


# --- the fakes. Each stores (key, content, owner, version); `log` is shared, and records every change in order ---
class Fake(dp.Place):
    def __init__(self, name, kind, log, hashes="both"):
        self.name, self.kind, self.log, self.hashes = name, kind, log, hashes
        self.copies, self.keys, self.up, self.on_scan, self.lists = [], set(), True, None, {}       # lists: archive manifests
        self.names, self.codes, self.found_links = {}, {}, []       # key -> decrypted name; key -> registry codes in the metadata

    def put(self, key, content, owner=None, version="live", name=None, codes=None):
        self.copies.append((key, content, owner, version))
        self.names[key], self.codes[key] = name, None if codes is None else frozenset(codes)

    def links(self):
        return self.found_links

    def scan(self):
        if not self.up:
            raise dp.Unavailable(self.name)
        if self.on_scan:
            self.on_scan(self)
        listed = dp.manifest_hashes(self.lists.values())            # all that an encrypted place knows of its objects
        return [dp.Item(k, sha(c) if self.hashes == "both" else listed.get(self.names[k]) if self.hashes == "none" else None,
                        md5(c) if self.hashes in ("both", "md5") else None, o, v, self.codes[k], self.names[k]) for k, c, o, v in self.copies]

    def delete(self, item):
        self.log.append(("delete", self.name, item.key, item.sha256))
        hit = [c for c in self.copies if (c[0], c[3]) == (item.key, item.version)]
        assert len(hit) == 1
        self.copies.remove(hit[0])

    def has_key(self, partner):
        return partner in self.keys

    def destroy_key(self, partner):
        self.log.append(("destroy_key", self.name, partner))
        self.keys.remove(partner)


    def manifests(self):
        if not self.up:
            raise dp.Unavailable(self.name)
        return list(self.lists.items())

    def replace_manifest(self, key, new_key, data):
        self.log.append(("manifest", self.name, key))
        del self.lists[key]
        self.lists[new_key] = data


class Bucket(Fake):
    """`soft`: deleting leaves a soft-deleted object, which can't be deleted. `retention`: deleting is refused.
    Lists MD5 only, as Cloud Storage does (review of 505cac8)."""
    soft = retention = False

    def __init__(self, name, kind, log, hashes="md5"):
        super().__init__(name, kind, log, hashes)

    def delete(self, item):
        if self.retention or item.version == "soft_deleted":
            raise dp.PlaceError(self.name)
        super().delete(item)
        if self.soft:
            self.put(item.key, self.gone.get(item.sha256 or item.md5, "x"), item.owner, "soft_deleted")

    @property
    def gone(self):
        return {h(c): c for c in ALL for h in (sha, md5)}


class Drive(Fake):
    """A partner's volume goes, snapshots included, when it is destroyed. A file inside a snapshot can't be deleted alone."""

    def delete(self, item):
        if item.version == "snapshot":
            raise dp.PlaceError(self.name)
        super().delete(item)

    def destroy_key(self, partner):
        super().destroy_key(partner)
        self.copies = [c for c in self.copies if c[2] != partner]


class Coordinator(dp.Jobs):
    def __init__(self, log):
        self.log, self.jobs, self.up, self.stubborn, self.asked = log, {}, True, False, 0      # job -> [source_ids, inputs, running]

    def using(self, source_ids, hashes):
        if not self.up:
            raise dp.Unavailable("coordinator")
        self.asked += 1
        return {j: r for j, (s, i, r) in self.jobs.items() if set(s) & source_ids or set(i) & hashes}

    def known(self):
        if not self.up:
            raise dp.Unavailable("coordinator")
        return set(self.jobs)

    def cancel(self, job_id):
        self.log.append(("cancel", job_id))
        self.jobs[job_id][2] = self.stubborn


IMAGE = "host/p/r/n@sha256:" + "0" * 64
RECORDS = {"raw dive": "partner_x_pool", "converted dive": "partner_x_pool", "open data": "ref_open"}


def job(job_id, inputs, outputs, sources=(), logs=()):
    """The agreed format. An input that isn't in RECORDS is a project output."""
    records = [RECORDS.get(i) for i in inputs]
    return dict(job_id=job_id, image=IMAGE, data_rights_record_ids=sorted(set(sources) | {r for r in records if r}),
                inputs=[dict(sha256=sha(i), rights_record=r) for i, r in zip(inputs, records)],
                outputs=[dict(path=f"out/{n}", sha256=sha(o), md5=md5(o)) | {"class": c} for n, (o, c) in enumerate(outputs)],
                logs=[dict(path=f"logs/{n}", sha256=sha(x), md5=md5(x)) for n, x in enumerate(logs)])


def listing(*lines):
    return "".join(f"{sha(c)}  {path}\n" for path, c in lines).encode()


OURS = [("01_raw/X/dive.bin", "raw dive"), ("01_raw/X/notes.txt", ""), ("03_runs/plots copy.png", "plots")]
THEIRS = [("01_raw/Y/dive.bin", "partner_y dive"), ("01_raw/open/data.csv", "open data"), ("restricted/model.json", "model")]
OLD_LIST = "_manifests/MANIFEST.0123456789abcdef.sha256"
PRIVATE_LIST = "owner_private/_manifests/MANIFEST.aaaaaaaaaaaaaaaa.sha256"


RAW, CONVERTED, SEALED = "raw dive", "converted dive", "sealed ciphertext"
ALL = [RAW, CONVERTED, SEALED, "residuals", "model", "fit log", "plots", "fleet score", "checkpoint", "orphan attempt", "half output",
       "fit manifest", "plot manifest", "open data", "open result", "partner_y dive", "unlisted dive", "config"]
LEDGER = f"""# Ledger

## Claims

### P-7.1 The fit predicts
- **Artifact:** `gs://strathe-results-restricted/job-fit-1/manifest.json`
- **Tier:** T2 · **Last passed:** 2027-01-05 · **Status:** `PASSING`

### P-7.2 The plots are right
- **Artifact:** `{sha('plots')}`
- **Tier:** T2 · **Last passed:** 2027-01-05 · **Status:** `PASSING`

### P-7.3 The fleet holds formation with that model
- **Artifact:** `gs://strathe-results/job-fleet-1/manifest.json`
- **Tier:** T2 · **Last passed:** 2027-01-05 · **Status:** `PASSING`

### P-7.4 Open data, and a job whose name only starts the same: job-fit-10
- **Artifact:** `gs://strathe-results/job-open-1/manifest.json`
- **Tier:** T2 · **Last passed:** 2027-01-05 · **Status:** `PASSING`
"""


class Lab:
    """A project that has uploaded, converted, fitted, checkpointed, archived and cited a partner's data."""

    def __init__(self, tmp, class_c="keep"):
        self.tmp, self.log = tmp, []
        self.private, self.registry, self.records = tmp / "private", tmp / "data_registry", tmp / "restricted"
        self.records.mkdir()
        self.ledger = tmp / "LEDGER.md"
        self.ledger.write_text(LEDGER, encoding="utf-8")
        (self.registry / "sources").mkdir(parents=True)
        self.private.mkdir()
        for source in ("partner_x_flights", "partner_x_pool", "partner_y_survey"):
            self.record(source, state="WITHDRAWN" if P in source else "ACTIVE", fitted_models_on_withdrawal=class_c)
        self.request = dict(
            request_id="del_20270201_01", partner=P, source_ids=["partner_x_flights", "partner_x_pool"], requested_by="A Person",
            requested_on="2027-02-01", reason_category="partner_request", class_c=class_c, hashes_may_be_kept=True, sealed_data=True,
            manifest_prefixes=["01_raw/X/"],
            objects=[dict(sha256=sha(c), md5=md5(c)) for c in (RAW, CONVERTED, SEALED)])
        self.approval = dict(request_id="del_20270201_01", approved_by="The Owner", approved_on="2027-02-02")

        self.manifests = [
            job("job-fit-1", [CONVERTED, "open data"], [("residuals", "B"), ("model", "C")], logs=["fit log"]),
            job("job-plot-1", ["residuals"], [("plots", "B")]),                 # two steps from the data
            job("job-fleet-1", ["model"], [("fleet score", "C")]),              # used only the fitted model
            job("job-open-1", ["open data"], [("open result", "C")])]
        self.jobs = Coordinator(self.log)
        self.jobs.jobs = {"job-fit-1": [[], [sha(CONVERTED)], False], "job-half-1": [["partner_x_pool"], [], True],
                          "job-open-1": [[], [sha("open data")], True]}

        new = {n: {"cloud": Bucket, "drive": Drive}.get(k, Fake)(n, k, self.log) for n, k in (dp.REQUIRED_PLACES | dp.CUSTODIAN).items()}
        self.at = new
        new["strathe-archive-restricted"].hashes = "none"                       # ciphertext
        new["strathe-archive-open"].hashes = "md5"
        new["strathe-data-open"].put("open/data.csv", "open data")
        new["strathe-data-partner"].put("partner_x/dive.bin", RAW, P)
        new["strathe-data-partner"].put("partner_y/dive.bin", "partner_y dive", OTHER)
        new["strathe-sealed"].put("s1.enc", SEALED)
        r = new["strathe-results-restricted"]
        r.put("results/job-fit-1/residuals.npz", "residuals")
        r.put("results/job-fit-1/model.json", "model")
        r.put("results/job-fit-1/fit.log", "fit log")
        r.put("results/job-fit-1/manifest.json", "fit manifest")
        r.put("job-plot-1/plots.png", "plots")
        r.put("job-plot-1/manifest.json", "plot manifest")
        r.put("results/job-fit-1/tasks/0/attempts/a1/part.npz", "orphan attempt")
        r.put("results/job-half-1/tasks/0/attempts/a1/part.npz", "half output")
        new["strathe-results"].put("results/job-fleet-1/score.json", "fleet score")
        new["strathe-results"].put("results/job-open-1/out.json", "open result")
        new["strathe-checkpoints"].put("checkpoints/job-fit-1/tasks/0/seq-1-a.ckpt", "checkpoint")
        d = new["archive-drive"]
        d.keys = {P, OTHER}
        d.put("partner_x/dive.bin", RAW, P)
        d.put("partner_x/dive.bin", RAW, P, "snapshot")
        d.put("partner_x/dive.csv", CONVERTED, P)
        d.put("partner_x/results/job-fit-1/residuals.npz", "residuals", P)
        d.put("partner_y/dive.bin", "partner_y dive", OTHER)
        d.put("open/data.csv", "open data")
        d.put("restricted/model.json", "model")
        c = new["strathe-archive-restricted"]
        c.keys = {P, OTHER, "owner_private"}
        c.put("partner_x/q1", RAW, P)
        c.put("partner_x/q2", CONVERTED, P)
        c.put("partner_y/q1", "partner_y dive", OTHER, name="01_raw/Y/dive.bin")
        c.put("owner_private/q1", "ledger", "owner_private", name="06_billing/ledger.csv")
        c.lists[PRIVATE_LIST] = listing(("06_billing/ledger.csv", "ledger"))
        new["strathe-archive-open"].put("Strathe_Data/open/data.csv", "open data")
        new["mac"].put("Downloads/copy of dive.bin", RAW)                       # in no manifest: only the hash scan finds it
        new["mac"].put("strathe/README.md", "open data")
        new["pc"].put("tmp/plots.png", "plots")
        new["custodian"].keys = {P}
        new["studies-logs"].hashes = "none"
        new["studies-logs"].put("job-fit-1/batch_task_logs", "entries")
        new["studies-logs"].put("job-open-1/batch_task_logs", "entries")
        new["git-history"].deletes = False
        new["git-history"].put("0a1b", "open data")
        d.lists["MANIFEST.sha256"] = listing(THEIRS[0], *OURS, *THEIRS[1:])
        c.lists[OLD_LIST] = listing(*OURS[:1], *THEIRS)
        self.initial = self.everything()

    def record(self, name, **fields):
        path = self.registry / "sources" / f"{name}.yaml"
        old = yaml.safe_load(path.read_text()) if path.exists() else dict(source_id=name, kind="partner_source")
        path.write_text(yaml.safe_dump(old | fields))

    def everything(self):
        return {(n, k, c, v) for n, p in self.at.items() for k, c, _, v in p.copies}

    def files(self):
        a, b = self.private / "request.json", self.private / "approval.json"
        a.write_text(json.dumps(self.request), encoding="utf-8")
        b.write_text(json.dumps({"request_sha256": hashlib.sha256(a.read_bytes()).hexdigest()} | self.approval), encoding="utf-8")
        return a, b

    def load(self, today=TODAY):
        return dp.load_request(*self.files(), today)

    @property
    def world(self):
        return dp.World(list(self.at.values()), self.jobs, self.manifests, self.registry, self.ledger, self.records)

    def run(self, today=TODAY):
        return dp.execute(self.load(today), self.world, today)[0]

    @property
    def path(self):
        """The private record."""
        return self.records / "del_20270201_01.yaml"

    @property
    def git(self):
        return self.registry / "deletions" / "del_20270201_01.yaml"

    def saved(self):
        return yaml.safe_load(self.path.read_text(encoding="utf-8"))

    def unchanged(self):
        return (self.everything() == self.initial and self.log == [] and not list(self.records.iterdir())
                and not self.git.parent.exists()
                and self.ledger.read_text(encoding="utf-8") == LEDGER)

    def statuses(self):
        text = self.ledger.read_text(encoding="utf-8")
        return [line.split("**Status:** ")[1] for line in text.splitlines() if "**Status:**" in line]


@pytest.fixture
def lab(tmp_path):
    return Lab(tmp_path)


SURVIVORS = {("strathe-data-open", "open/data.csv"), ("strathe-data-partner", "partner_y/dive.bin"),
             ("strathe-results", "results/job-fleet-1/score.json"), ("strathe-results", "results/job-open-1/out.json"),
             ("archive-drive", "partner_y/dive.bin"), ("archive-drive", "open/data.csv"),
             ("strathe-archive-restricted", "partner_y/q1"), ("strathe-archive-restricted", "owner_private/q1"),
             ("strathe-archive-open", "Strathe_Data/open/data.csv"), ("mac", "strathe/README.md"),
             ("studies-logs", "job-open-1/batch_task_logs"), ("git-history", "0a1b")}
MODELS = {("strathe-results-restricted", "results/job-fit-1/model.json"), ("archive-drive", "restricted/model.json")}


def left(lab):
    return {(n, k) for n, k, _, _ in lab.everything()}


# --- P-0.15 (a) and (b): everything is found, and only that is deleted ---
def test_keep_deletes_exactly_the_data_and_what_contains_it(lab):
    t = lab.run()
    assert t["status"] == "CLOSED" and t == lab.saved()
    assert left(lab) == SURVIVORS | MODELS
    assert all(P not in p.keys for p in lab.at.values()) and lab.at["archive-drive"].keys == {OTHER}


def test_class_c_delete_takes_the_models_and_what_was_built_on_them(tmp_path):
    lab = Lab(tmp_path, class_c="delete")
    assert lab.run()["status"] == "CLOSED"
    assert left(lab) == SURVIVORS - {("strathe-results", "results/job-fleet-1/score.json")}


def test_derived_objects_are_found_from_the_manifests_alone(lab):
    found = dp.trace(lab.load(), [dp.parse_manifest(m) for m in lab.manifests])
    assert found.jobs == {"job-fit-1", "job-plot-1"} and not found.local
    assert {h: c for h, (c, _) in found.delete.items()} == {
        sha(RAW): "A", sha(CONVERTED): "A", sha(SEALED): "A", sha("residuals"): "B", sha("fit log"): "B", sha("plots"): "B"}
    assert set(found.keep) == {sha("model")}
    assert found.downstream == {"job-fleet-1", sha("fleet score")}


def test_long_chains_are_followed_in_any_order(lab):
    chain = [job(f"job-chain-{i:02}", [f"step {i}"], [(f"step {i + 1}", "B")]) for i in range(30)]
    lab.manifests += [job("job-chain-start", [RAW], [("step 0", "B")])] + chain[::-1]
    found = dp.trace(lab.load(), [dp.parse_manifest(m) for m in lab.manifests])
    assert sha("step 30") in found.delete and "job-chain-29" in found.jobs


@pytest.mark.parametrize("name", [n for n, kind in dp.REQUIRED_PLACES.items() if kind not in ("logs", "git")])      # these two: below
def test_a_planted_copy_in_no_manifest_is_found_everywhere(lab, name):
    if name == "strathe-archive-restricted":
        lab.at[name].put("partner_x/planted", CONVERTED, P)     # ciphertext has no usable hash: found by whose prefix it is in
    else:
        lab.at[name].put("somewhere/else.bin", CONVERTED)
    assert lab.run()["status"] == "CLOSED"
    assert left(lab) == SURVIVORS | MODELS


@pytest.mark.parametrize("version", ["noncurrent", "soft_deleted"])
def test_hidden_versions_count(lab, version):
    lab.at["strathe-data-partner"].put("partner_x/dive.bin", RAW, P, version)
    t = lab.run()
    if version == "noncurrent":                                 # can be deleted, so it is
        assert t["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS
    else:                                                       # can't be: the request stays open for as long as it is there
        assert t["status"] == "DELETION_PENDING"


def test_a_bucket_with_soft_delete_on_never_counts_as_clear(lab):
    lab.at["strathe-data-partner"].soft = True
    t = lab.run()
    where = {x["place"]: x for x in t["locations"]}
    assert t["status"] == "DELETION_PENDING" and where["strathe-data-partner"]["reason"] == "remains"
    assert where["archive-drive"]["reason"] == "waiting"        # seen at once, not only in the last pass


@pytest.mark.parametrize("name", ["archive-drive", "strathe-archive-restricted", "custodian"])
def test_a_key_that_survives_keeps_the_request_open(lab, name):
    lab.at[name].destroy_key = lambda partner: None             # says nothing, does nothing
    lab.at[name].copies = [c for c in lab.at[name].copies if c[3] != "snapshot"]       # so that only the key is left
    t = lab.run()
    assert t["status"] == "DELETION_PENDING" and {x["place"]: x for x in t["locations"]}[name]["reason"] == "key_remains"


def test_a_bucket_that_refuses_is_reported(lab):
    lab.at["strathe-data-partner"].retention = True
    t = lab.run()
    assert t["status"] == "DELETION_PENDING" and {x["place"]: x for x in t["locations"]}["strathe-data-partner"]["reason"] == "error"


def test_a_copy_in_a_snapshot_outside_the_partners_volume_keeps_the_request_open(lab):
    lab.at["archive-drive"].put("open/stray.bin", RAW, None, "snapshot")
    assert lab.run()["status"] == "DELETION_PENDING"


def test_delete_wins_when_manifests_disagree(lab):
    lab.manifests.append(job("job-again-1", [RAW], [("model", "B")]))
    lab.run()
    assert not MODELS & left(lab)


def test_an_empty_file_is_nobodys(lab):
    lab.request["objects"].append(dict(sha256=sha("")))
    lab.manifests[0]["logs"].append(dict(path="logs/empty", sha256=sha("")))
    lab.manifests[3]["inputs"].append(dict(sha256=sha(""), rights_record=None))     # it doesn't link an unrelated job to the partner either
    lab.at["mac"].put("strathe/__init__.py", "")
    lab.at["archive-drive"].put("partner_x/empty", "", P)
    t = lab.run()
    assert t["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS | {("mac", "strathe/__init__.py")}
    assert sha("") not in [o["sha256"] for o in t["objects"]]


# --- a file that nothing names is deleted where it is, and its twins are never hunted ---
def config_in_a_job_folder(lab):
    lab.at["strathe-results-restricted"].put("results/job-fit-1/tasks/0/attempts/a1/config.yaml", "config")
    lab.at["mac"].put("strathe/config.yaml", "config")
    return "config", ("mac", "strathe/config.yaml"), "strathe/config.yaml"


def open_data_in_a_job_folder(lab):
    lab.at["strathe-results-restricted"].put("results/job-fit-1/tasks/0/attempts/a1/data.csv", "open data")
    return "open data", ("mac", "strathe/README.md"), "open/data.csv"


def open_data_in_the_partners_prefix(lab):
    lab.at["strathe-data-partner"].put("partner_x/data.csv", "open data", P)
    return "open data", ("mac", "strathe/README.md"), "open/data.csv"


@pytest.mark.parametrize("plant", [config_in_a_job_folder, open_data_in_a_job_folder, open_data_in_the_partners_prefix])
def test_a_shared_file_is_asked_about_and_never_hunted(lab, plant):
    content, twin, shown = plant(lab)
    lab.initial = lab.everything()
    with pytest.raises(dp.Refused, match="not_partner_data"):
        lab.run()
    assert lab.unchanged()
    out = []
    dp.dry_run(lab.load(), lab.world, out.append, names=True)                   # whoever approves can see it coming
    assert f"    settle {shown} {sha(content)}" in out

    lab.request["not_partner_data"] = [sha(content)]
    for _ in range(2):                                                          # the review's damage came with the second run
        assert lab.run()["status"] == "CLOSED"
        assert left(lab) == SURVIVORS | MODELS | {twin}
        assert sha(content) not in lab.path.read_text()


def test_a_shared_file_that_is_the_partners_is_deleted_everywhere_once_listed(lab):
    lab.at["archive-drive"].put("partner_x/unlisted.bin", "unlisted dive", P)
    lab.at["pc"].put("unlisted.bin", "unlisted dive")
    with pytest.raises(dp.Refused, match="1 files elsewhere"):
        lab.run()
    lab.request["objects"].append(dict(sha256=sha("unlisted dive"), md5=md5("unlisted dive")))
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


@pytest.mark.parametrize("twin", ["mac", "pc", "archive-drive"])
def test_a_file_known_only_by_its_md5_in_the_partners_prefix_stops_at_its_twin(lab, twin):
    """Review of 505cac8: Cloud Storage lists MD5 only and a folder gave SHA-256 only, so the twin was missed and the request closed."""
    lab.at["strathe-data-partner"].put("partner_x/unlisted.bin", "unlisted dive", P)
    lab.at[twin].put("elsewhere/unlisted.bin", "unlisted dive")
    lab.initial = lab.everything()
    with pytest.raises(dp.Refused, match="1 files elsewhere"):
        lab.run()
    assert lab.unchanged()
    lab.request["objects"].append(dict(sha256=sha("unlisted dive"), md5=md5("unlisted dive")))
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


def test_a_file_known_only_by_its_md5_is_remembered_for_the_next_run(lab):
    """The bucket's copy goes while the Mac is out of reach; the next run must still stop at the Mac's copy."""
    lab.at["strathe-data-partner"].put("partner_x/unlisted.bin", "unlisted dive", P)
    lab.at["mac"].put("elsewhere/unlisted.bin", "unlisted dive")
    lab.at["mac"].up = False
    assert lab.run()["status"] == "DELETION_PENDING"
    assert ("strathe-data-partner", "partner_x/unlisted.bin") not in left(lab)
    assert (md5("unlisted dive"), "A") in [(o["md5"], o["class"]) for o in lab.saved()["place_md5"]]
    lab.at["mac"].up = True
    with pytest.raises(dp.Refused, match="1 files elsewhere"):
        lab.run()
    assert ("mac", "elsewhere/unlisted.bin") in left(lab)
    lab.request["not_partner_data"] = [sha("unlisted dive")]
    assert lab.run()["status"] == "CLOSED" and ("mac", "elsewhere/unlisted.bin") in left(lab)
    assert md5("unlisted dive") not in lab.path.read_text()


def test_a_file_only_buckets_hold_can_be_settled_by_its_md5(lab):
    lab.at["strathe-data-partner"].put("partner_x/unlisted.bin", "unlisted dive", P)
    lab.at["strathe-data-open"].put("open/unlisted.bin", "unlisted dive")
    lab.initial = lab.everything()
    out = []
    dp.dry_run(lab.load(), lab.world, out.append, names=True)
    assert f"    settle open/unlisted.bin {md5('unlisted dive')}" in out
    with pytest.raises(dp.Refused, match="1 files elsewhere"):
        lab.run()
    assert lab.unchanged()
    lab.request["not_partner_data"] = [md5("unlisted dive")]
    assert lab.run()["status"] == "CLOSED" and ("strathe-data-open", "open/unlisted.bin") in left(lab)
    assert md5("unlisted dive") not in lab.path.read_text()


# Review of f736b94: an MD5 in not_partner_data must never let a file named by SHA-256 as the partner's be deleted, nor protect it by guess.
def test_an_md5_of_a_listed_object_in_not_partner_data_is_refused(lab):
    lab.request["not_partner_data"] = [md5(RAW)]
    with pytest.raises(dp.Refused, match="names by MD5 a file that objects lists"):
        lab.load()


def _config_output(lab, with_md5):
    out = {"path": "config.yaml", "sha256": sha("config"), "class": "B"} | ({"md5": md5("config")} if with_md5 else {})
    lab.manifests[0]["outputs"].append(out)
    lab.at["strathe-results-restricted"].put("results/job-fit-1/config.yaml", "config")
    lab.request["not_partner_data"] = [md5("config")]


def test_an_md5_in_not_partner_data_of_a_file_a_manifest_names_stops_everything(lab):
    _config_output(lab, with_md5=True)
    lab.at["strathe-data-open"].put("open/config.yaml", "config")
    lab.initial = lab.everything()
    with pytest.raises(dp.Refused, match="names by MD5 1 files"):
        lab.run()
    assert lab.unchanged()
    lab.request["not_partner_data"] = [sha("config")]                           # by SHA-256 it is settled, as before
    assert lab.run()["status"] == "CLOSED" and ("strathe-data-open", "open/config.yaml") in left(lab)


def test_a_folder_that_supplies_the_md5_of_a_named_file_stops_everything(lab):
    _config_output(lab, with_md5=False)                                         # the manifest has no MD5; the Mac's copy gives it
    lab.at["mac"].put("strathe/config.yaml", "config")
    lab.initial = lab.everything()
    with pytest.raises(dp.Refused, match="names by MD5 1 files"):
        lab.run()
    assert lab.unchanged()


def test_the_dry_run_shows_a_clash_a_folder_supplies(lab):
    """Review of a54f59e: the real run refuses, so whoever approves must see which file it is."""
    _config_output(lab, with_md5=False)
    lab.at["mac"].put("strathe/config.yaml", "config")
    lab.initial = lab.everything()
    out = []
    dp.dry_run(lab.load(), lab.world, out.append, names=True)
    assert any(line.startswith("mac: ") and ", 1 named as the partner's by SHA-256" in line for line in out)
    assert any(line.startswith(f"    clash strathe/config.yaml {sha('config')}") for line in out)
    quiet = []
    dp.dry_run(lab.load(), lab.world, quiet.append)
    assert not any("strathe/config.yaml" in line for line in quiet) and lab.unchanged()  # names only with --list; nothing changed


def test_a_clash_that_turns_up_during_the_run_stops_at_that_place(lab):
    """Only possible where every earlier place gives SHA-256: with a named file's MD5 unknown, a bucket's unnamed files block first.
    No copy exists when the run starts, so the survey can't see the clash; the Mac's copy appears later."""
    lab.manifests[0]["outputs"].append({"path": "config.yaml", "sha256": sha("config"), "class": "B"})
    lab.request["not_partner_data"] = [md5("config")]
    for p in lab.at.values():
        if p.hashes == "md5":                                                   # the buckets and the open archive
            p.hashes = "both"

    def plant(place):
        if ("destroy_key", "archive-drive", P) in lab.log and not planted:
            planted.append(place.put("strathe/config.yaml", "config"))
    planted = []
    lab.at["mac"].on_scan = plant
    t = lab.run()
    assert planted and t["status"] == "DELETION_PENDING"
    assert {x["place"]: x for x in t["locations"]}["mac"]["reason"] == "shared" and ("mac", "strathe/config.yaml") in left(lab)
    assert not [x for x in lab.log if x[1] == "mac"]


def test_an_empty_file_known_only_by_its_md5_is_nobodys(lab):
    lab.at["strathe-data-partner"].put("partner_x/empty", "", P)
    lab.at["mac"].put("strathe/empty", "")
    assert lab.run()["status"] == "CLOSED" and ("mac", "strathe/empty") in left(lab)


def test_a_folder_gives_both_hashes(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "f.bin").write_bytes(b"unlisted dive")
    [it] = dp.FolderPlace("mac", tmp_path).scan()
    assert (it.key, it.sha256, it.md5) == ("a/f.bin", sha("unlisted dive"), md5("unlisted dive"))


def test_what_the_request_says_isnt_the_partners_isnt_hunted_even_if_a_manifest_lists_it(lab):
    lab.manifests[0]["outputs"].append({"path": "config.yaml", "sha256": sha("config"), "class": "B"})
    lab.at["strathe-results-restricted"].put("results/job-fit-1/config.yaml", "config")
    lab.at["mac"].put("strathe/config.yaml", "config")
    lab.request["not_partner_data"] = [sha("config")]
    assert lab.run()["status"] == "CLOSED"
    assert left(lab) == SURVIVORS | MODELS | {("mac", "strathe/config.yaml")} and sha("config") not in lab.path.read_text()


def test_a_twin_in_a_place_that_was_out_of_reach_waits_for_an_answer(lab):
    lab.at["strathe-results-restricted"].put("results/job-fit-1/config.yaml", "config")
    lab.at["mac"].put("strathe/config.yaml", "config")
    lab.at["mac"].up = False
    lab.run()
    assert md5("config") in {o["md5"] for o in lab.saved()["place_md5"]}         # the bucket lists MD5 only
    lab.at["mac"].up = True
    with pytest.raises(dp.Refused, match="1 files elsewhere"):
        lab.run()
    assert ("mac", "strathe/config.yaml") in left(lab)
    lab.request["not_partner_data"] = [sha("config")]
    assert lab.run()["status"] == "CLOSED" and ("mac", "strathe/config.yaml") in left(lab)
    assert sha("config") not in lab.path.read_text() and md5("config") not in lab.path.read_text()   # so the archive check may restore it


def test_a_twin_that_turns_up_during_the_run_isnt_deleted(lab):
    lab.at["strathe-results-restricted"].put("results/job-fit-1/config.yaml", "config")

    def plant(place):
        if ("destroy_key", "archive-drive", P) in lab.log and not planted:
            planted.append(place.put("strathe/config.yaml", "config"))
    planted = []
    lab.at["mac"].on_scan = plant
    t = lab.run()
    assert planted and {x["place"]: x for x in t["locations"]}["mac"]["reason"] == "shared" and ("mac", "strathe/config.yaml") in left(lab)
    assert not [x for x in lab.log if x[1] == "mac"]            # it asks before it touches anything there


def test_the_dry_run_lists_exactly_what_the_run_deletes(lab):
    out = []
    dp.dry_run(lab.load(), lab.world, out.append, names=True)
    listed, place = [], None
    for line in out:
        if line.startswith("    delete "):
            listed.append((place, line.removeprefix("    delete ")))
        else:
            place = line.split(":")[0]
    lab.run()
    gone = [(n, k) for n, k, _, _ in lab.initial - lab.everything()]
    assert sorted(listed) == sorted(gone) and len(gone) > 15


# --- the archive's own manifests (A-096) ---
def test_the_partners_lines_leave_every_manifest_and_no_other_byte_changes(lab):
    odd = b"\n" + sha("a").upper().encode() + b" *01_raw/open/Caf\xe9 .csv \r\n" + sha("b").encode() + b"  01_raw/X2/no final newline"
    lab.at["archive-drive"].lists["MANIFEST.sha256"] += odd
    lab.at["strathe-archive-open"].lists["_manifests/MANIFEST.open.0123456789abcdef.sha256"] = listing(*THEIRS[1:])
    lab.run()
    assert lab.at["archive-drive"].lists == {"MANIFEST.sha256": listing(*THEIRS) + odd}
    new = listing(*THEIRS)
    private = lab.at["strathe-archive-restricted"].lists.pop(PRIVATE_LIST)
    assert private == listing(("06_billing/ledger.csv", "ledger"))
    assert lab.at["strathe-archive-restricted"].lists == {f"_manifests/MANIFEST.{hashlib.sha256(new).hexdigest()[:16]}.sha256": new}
    assert list(lab.at["strathe-archive-open"].lists) == ["_manifests/MANIFEST.open.0123456789abcdef.sha256"]      # nothing of theirs in it


@pytest.mark.parametrize("path", ["./01_raw/X/a", "01_RAW/x/a", "01_raw/X/deep/er/a", "one file.csv"])
def test_a_line_is_the_partners_by_its_path_however_it_is_spelled(lab, path):
    lab.request["manifest_prefixes"] += ["one file.csv", "01_raw/Z\u00e9/"]
    r, f = found_in(lab)
    assert dp.strip_manifest(listing((path, "anything")), r, f) == (b"", 1)
    assert dp.strip_manifest(listing(("01_raw/Ze\u0301/a", "anything")), r, f) == (b"", 1)          # é in two characters, as macOS may
    assert dp.strip_manifest(listing(("one file.csv.bak", "anything")), r, f)[1] == 0


def test_a_manifest_that_keeps_the_partners_lines_keeps_the_request_open(lab):
    lab.at["strathe-archive-restricted"].replace_manifest = lambda *_: None
    t = lab.run()
    assert {x["place"]: x for x in t["locations"]}["strathe-archive-restricted"]["reason"] == "manifest_lines"


def test_a_manifest_line_it_cant_read_blocks_that_place(lab):
    lab.at["archive-drive"].lists["MANIFEST.sha256"] += b"partner X, see e-mail\n"
    t = lab.run()
    assert {x["place"]: x for x in t["locations"]}["archive-drive"]["reason"] == "error" and P in lab.at["archive-drive"].keys


# --- what can't be told apart from the partner's data blocks closing ---
def test_an_object_with_no_hash_blocks_closing(lab):
    class NoHash(Fake):
        def scan(self):
            return super().scan() + [dp.Item("composed.bin")]
    lab.at["pc"] = NoHash("pc", "machine", lab.log)
    t = lab.run()
    assert t["status"] == "DELETION_PENDING" and {x["place"]: x for x in t["locations"]}["pc"]["reason"] == "unidentified"


def test_md5_is_enough_only_if_every_hash_has_one(lab):
    lab.at["strathe-data-open"].hashes = "md5"
    lab.at["strathe-data-open"].put("open/stray.bin", RAW)
    assert dp.look(lab.at["strathe-data-open"], *found_in(lab)).targets[0].key == "open/stray.bin"
    del lab.request["objects"][0]["md5"]
    for m in lab.manifests:
        for x in m["outputs"] + m["logs"]:
            x.pop("md5")
    s = dp.look(lab.at["strathe-data-open"], *found_in(lab))
    assert not s.targets and [i.key for i in s.unidentified] == ["open/data.csv", "open/stray.bin"]


def test_a_manifest_can_supply_the_md5_the_request_lacks(lab):
    del lab.request["objects"][1]["md5"]
    lab.manifests.append(job("job-convert-1", [RAW], [(CONVERTED, "A")]))
    lab.at["strathe-data-open"].hashes = "md5"
    lab.at["strathe-data-open"].put("open/stray.csv", CONVERTED)
    assert [i.key for i in dp.look(lab.at["strathe-data-open"], *found_in(lab)).targets] == ["open/stray.csv"]


def test_a_file_that_appears_during_the_run_is_recorded_before_it_is_deleted(lab):
    place, recorded = lab.at["strathe-results-restricted"], []

    def plant(p):
        if lab.git.exists() and not any(c[0] == "results/job-fit-1/late.npz" for c in p.copies) and not recorded:
            p.put("results/job-fit-1/late.npz", "config")
    real = place.delete

    def delete(item):
        if item.key.endswith("late.npz"):
            recorded.append(md5("config") in lab.path.read_text())      # the bucket lists MD5 only
        real(item)
    place.on_scan, place.delete = plant, delete
    assert lab.run()["status"] == "CLOSED" and recorded == [True]


def found_in(lab):
    r = lab.load()
    return r, dp.find(r, lab.world)[0]


def test_a_kept_model_that_cant_be_recognised_is_never_deleted_by_guess(lab):
    for m in lab.manifests[0]["outputs"]:
        del m["md5"]
    lab.at["strathe-results-restricted"].hashes = "md5"
    t = lab.run()
    assert t["status"] == "DELETION_PENDING" and MODELS <= left(lab)


# --- class C to keep, inside the volume that is about to be destroyed ---
def test_a_kept_model_in_the_partners_volume_stops_its_destruction(lab):
    lab.at["archive-drive"].put("partner_x/model.json", "model", P)
    t = lab.run()
    where = {x["place"]: x for x in t["locations"]}
    assert where["archive-drive"] == dict(place="archive-drive", status="pending", reason="kept_class_c_inside")
    assert P in lab.at["archive-drive"].keys and ("archive-drive", "partner_x/dive.bin") in left(lab)
    lab.at["archive-drive"].copies = [c for c in lab.at["archive-drive"].copies if c[0] != "partner_x/model.json"]   # the owner moves it
    assert lab.run()["status"] == "CLOSED"


# --- the order (section 2d, part 3) ---
def test_the_order_of_everything(lab):
    seen = []

    def watch(place):
        if lab.path.exists() and place.name not in seen:
            seen.append(place.name)
    for p in lab.at.values():
        p.on_scan = watch
    lab.run()
    assert lab.log[0] == ("cancel", "job-half-1") and [x for x in lab.log if x[0] == "cancel"] == [lab.log[0]]
    assert ("manifest", "archive-drive", "MANIFEST.sha256") in lab.log and ("manifest", "strathe-archive-restricted", OLD_LIST) in lab.log
    kinds = [lab.at[x[1]].kind for x in lab.log[1:]]
    assert kinds == sorted(kinds, key=["cloud", "drive", "cloud_copy", "machine", "custodian", "logs", "git"].index)
    copy = [x[0] for x in lab.log if x[1] == "strathe-archive-restricted" and x[0] != "manifest"]
    assert copy == ["destroy_key", "delete", "delete"]          # the key first, then the ciphertext
    assert [x[0] for x in lab.log if x[1] == "archive-drive"] == ["destroy_key", "manifest"]       # the volume, not file by file
    assert set(seen) == set(lab.at)


def test_a_hash_is_in_the_tombstone_on_disk_before_its_copy_is_deleted(lab):
    lab.at["archive-drive"].put("partner_x/unlisted.bin", "unlisted dive", P)
    checked = []

    class Watching(list):
        def append(self, event):
            if event[0] != "cancel":
                listed = {o["sha256"] for o in lab.saved()["objects"]}
                assert lab.saved()["status"] == "DELETION_PENDING" == yaml.safe_load(lab.git.read_text())["status"]
                assert event[0] != "delete" or len(event) < 4 or event[3] is None or event[3] in listed
                assert event[:2] != ("destroy_key", "archive-drive") or sha("unlisted dive") in listed
                checked.append(event)
            super().append(event)
    watching = Watching()
    lab.log = lab.jobs.log = watching
    for p in lab.at.values():
        p.log = watching
    assert lab.run()["status"] == "CLOSED" and len(checked) > 10


def test_claims_are_withdrawn_before_the_first_deletion(lab):
    lab.at["strathe-data-open"].up = False
    lab.run()
    assert lab.statuses()[0].startswith("`EVIDENCE_WITHDRAWN`") and not [x for x in lab.log if x[0] == "delete"]


# --- P-0.15 (f): nothing is closed while a place is out of reach ---
@pytest.mark.parametrize("name", list(dp.REQUIRED_PLACES | dp.CUSTODIAN))
def test_a_place_out_of_reach_keeps_the_request_pending(lab, name):
    lab.at[name].up = False
    t = lab.run()
    where = {x["place"]: x for x in t["locations"]}
    assert t["status"] == "DELETION_PENDING" and t["due"] == "2027-03-03" and "closed_on" not in t
    assert where[name]["reason"] == "unavailable"
    after = [x["place"] for x in t["locations"]][list(where).index(name) + 1:]
    assert all(where[n]["reason"] == "waiting" for n in after)                   # strict order
    lab.manifests = [m for m in lab.manifests if m["job_id"] not in ("job-fit-1", "job-plot-1")]     # deleted by the first run
    lab.at[name].up = True
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


@pytest.mark.parametrize("name", list(dp.REQUIRED_PLACES | dp.CUSTODIAN))
def test_leaving_a_place_out_is_refused(lab, name):
    del lab.at[name]
    lab.initial = lab.everything()
    with pytest.raises(dp.Refused, match="missing"):
        lab.run()
    assert lab.unchanged()


def test_the_custodian_is_needed_only_for_sealed_data(lab):
    lab.request["sealed_data"] = False
    del lab.at["custodian"]
    assert lab.run()["status"] == "CLOSED"


def test_a_copy_that_appears_during_the_run_stops_it_closing(lab):
    def plant(place):
        if lab.at["custodian"].keys == set() and not planted:
            planted.append(1)
            lab.at["strathe-data-open"].put("late.bin", RAW)
    planted = []
    lab.at["custodian"].on_scan = plant                         # the last place, when every other one is already clear
    t = lab.run()
    assert planted and t["status"] == "DELETION_PENDING"
    assert {x["place"]: x for x in t["locations"]}["strathe-data-open"]["reason"] == "remains"
    assert lab.run()["status"] == "CLOSED"


# --- P-0.15 (c): deleted data don't come back ---
def restore_and_export(lab, contents):
    """The monthly check and the export, as section 2d describes them: skip every hash in `objects` of any tombstone, and every MD5
    in `place_md5` (files known only by their place in a bucket, which lists no SHA-256). archive_pull.py must do the same (T0-15)."""
    skip = set()
    for p in lab.git.parent.glob("*.yaml"):
        if yaml.safe_load(p.read_text())["private_record"]:
            record = yaml.safe_load((lab.records / p.name).read_text())
            skip |= {o["sha256"] for o in record["objects"]} | {o["md5"] for o in record.get("place_md5", [])}
    for c in contents:
        if sha(c) not in skip and md5(c) not in skip:
            lab.at["archive-drive"].put(f"restored/{c}", c)


def test_the_archive_check_can_skip_everything_deleted_and_nothing_else(lab):
    lab.run()
    restore_and_export(lab, ALL)
    back = {k.removeprefix("restored/") for n, k in left(lab) if k.startswith("restored/")}
    assert back == {"model", "fleet score", "open data", "open result", "partner_y dive", "unlisted dive", "config"}
    t = lab.run()
    assert t["status"] == "CLOSED" and t["reappeared_on"] == []


def test_data_that_reappear_are_deleted_again_and_recorded(lab):
    lab.run()
    lab.at["pc"].put("old backup/dive.bin", RAW)
    t = lab.run(today=datetime.date(2027, 5, 1))
    assert t["status"] == "CLOSED" and t["reappeared_on"] == ["2027-05-01"] and t["closed_on"] == "2027-05-01"
    assert left(lab) == SURVIVORS | MODELS


def test_an_unplugged_drive_doesnt_reopen_a_closed_request(lab):
    lab.run()
    before = lab.path.read_bytes()
    lab.at["archive-drive"].up = False
    with pytest.raises(dp.Refused, match="not every place"):
        lab.run()
    assert lab.path.read_bytes() == before


def test_running_again_changes_nothing(lab):
    lab.run()
    before, ledger, n = lab.path.read_bytes(), lab.ledger.read_bytes(), len(lab.log)
    lab.run(today=datetime.date(2027, 6, 1))
    assert (lab.path.read_bytes(), lab.ledger.read_bytes(), len(lab.log)) == (before, ledger, n)


# --- P-0.15 (d): the tombstone ---
def test_the_tombstone_keeps_ids_hashes_and_dates_only(lab):
    t = lab.run()
    assert t["request_id"] and all({"id", "sha256"} <= set(o) for o in t["objects"])      # agreed with T0-14A
    text = lab.path.read_text(encoding="utf-8") + lab.git.read_text(encoding="utf-8")
    assert not [w for w in ("A Person", "The Owner", "dive", "plots", ".npz", "Downloads") if w in text]
    assert t["claims"] == ["P-7.1", "P-7.2", "P-7.3"] and t["jobs"] == ["job-fit-1", "job-half-1", "job-plot-1"]
    assert [k["sha256"] for k in t["kept"]] == [sha("model")] and t["datasets"] == ["partner_x_flights", "partner_x_pool"]


@pytest.mark.parametrize("change", [
    dict(note="x"), dict(status="DONE"), dict(due="soon"), dict(claims=["the fit is good"]), dict(claims="P-1.1"), dict(jobs=["a b"]),
    dict(objects=[dict(id="dive.bin", sha256="a" * 64)]), dict(objects=[dict(id="obj_000001")]), dict(objects=[dict(sha256="a" * 64)]),
    dict(objects=[dict(id="obj_000001", sha256="a" * 64, path="p")]), dict(objects=[dict(id="obj_000001", sha256=1.5)]),
    dict(locations=[dict(place="mac", status="pending", reason="0.31 m/s")]), dict(private_record=True), dict(objects=[dict(id="obj_000001", sha256="a" * 64, known_by="Bob")]), dict(datasets=["Acme"]),
    dict(due=datetime.date(2027, 1, 1)), dict(request_id="del_20270201_01\n")], ids=str)
def test_nothing_else_fits_in_a_tombstone(lab, change):
    t = lab.run()
    assert dp.check_tombstone(t) == t
    with pytest.raises(dp.Refused):
        dp.check_tombstone(t | change)


def test_object_ids_never_change(lab):
    lab.at["archive-drive"].up = False
    first = {o["sha256"]: o["id"] for o in lab.run()["objects"]}
    lab.at["archive-drive"].up = True
    lab.at["archive-drive"].put("partner_x/unlisted.bin", "unlisted dive", P)
    t = lab.run()
    last = {o["sha256"]: o["id"] for o in t["objects"]}
    assert first.items() < last.items()
    ids = [o["id"] for o in t["objects"] + t["kept"]]
    assert len(ids) == len(set(ids))


GIT_FILE = dict(request_id="del_20270201_01", status="CLOSED", requested_on="2027-02-01", approved_on="2027-02-02", due="2027-03-03",
                closed_on="2027-02-03", claims=["P-7.1", "P-7.2", "P-7.3"], private_record=True)


def test_git_gets_no_hash_job_or_place(lab):
    lab.at["archive-drive"].up = False
    lab.run()
    assert yaml.safe_load(lab.git.read_text()) == GIT_FILE | dict(status="DELETION_PENDING", closed_on=None)
    lab.at["archive-drive"].up = True
    lab.run()
    assert yaml.safe_load(lab.git.read_text()) == GIT_FILE


@pytest.mark.parametrize("change", [dict(objects=[]), dict(jobs=["job-1"]), dict(private_record="yes"), dict(closed_on=None), dict(due=None),
                                    dict(status="DELETION_PENDING"), dict(claims=["a" * 64])], ids=str)
def test_nothing_else_fits_in_the_git_file(change):
    assert dp.check_git_file(GIT_FILE) == GIT_FILE
    with pytest.raises(dp.Refused):
        dp.check_git_file(GIT_FILE | change)


def test_an_agreement_that_forbids_hashes(lab, monkeypatch):
    lab.request["hashes_may_be_kept"] = False
    lab.at["archive-drive"].up = False
    assert lab.run()["objects"]                                 # needed until the end, so that nothing is restored meanwhile
    lab.at["archive-drive"].up = True
    real = dp.Path.unlink

    def cut(self, *a, **k):
        if self == lab.path:
            raise OSError("power cut")
        return real(self, *a, **k)
    monkeypatch.setattr(dp.Path, "unlink", cut)                 # the worst moment: closed in Git, the private record still there
    with pytest.raises(OSError):
        lab.run()
    monkeypatch.undo()
    assert yaml.safe_load(lab.git.read_text()) == GIT_FILE | dict(private_record=False) and lab.path.exists()
    with pytest.raises(dp.Refused, match="new request"):
        lab.run()
    assert not lab.path.exists()


def test_the_private_record_goes_when_hashes_may_not_be_kept(lab):
    lab.request["hashes_may_be_kept"] = False
    message = dp.execute(lab.load(), lab.world, TODAY)[1]
    assert "no hash" in message and not list(lab.records.iterdir())
    assert yaml.safe_load(lab.git.read_text()) == GIT_FILE | dict(private_record=False)


@pytest.mark.parametrize("how", ["volume not attached", "record missing", "record unreadable", "in a Git tree"])
def test_no_private_record_no_run(lab, how):
    lab.at["archive-drive"].up = False
    lab.run()
    lab.at["archive-drive"].up = True
    before = lab.everything()
    if how == "volume not attached":
        lab.records.rename(lab.tmp / "elsewhere")
    elif how == "record missing":
        lab.path.unlink()
    elif how == "record unreadable":
        lab.path.write_text("objects: [")
    else:
        (lab.records / ".git").mkdir()
    lab.log.clear()
    with pytest.raises(dp.Refused, match="private record|can't be read"):
        lab.run()
    assert lab.everything() == before and lab.log == [] and lab.records.exists() == (how != "volume not attached")


def test_the_private_record_is_written_before_the_git_file(lab, monkeypatch):
    real, order = dp.write_atomic, []
    monkeypatch.setattr(dp, "write_atomic", lambda p, d: (order.append(Path(p).parent.name), real(p, d)))
    lab.run()
    assert order[:2] == ["restricted", "deletions"]


@pytest.mark.parametrize("name, text", [("del_20270101_01.yaml", "a: [\n"), ("del_20270101_01.yaml", ""), ("notes.txt", "x"),
                                        ("del_20270101_01.yaml", "request_id: del_20270101_01\n")])
def test_an_unreadable_tombstone_stops_everything(lab, name, text):
    lab.git.parent.mkdir()
    (lab.git.parent / name).write_text(text)
    with pytest.raises(dp.Refused, match="tombstone"):
        lab.run()
    assert lab.everything() == lab.initial and lab.log == []


def test_a_tombstone_under_another_name_is_refused(lab):
    lab.run()
    lab.git.rename(lab.git.with_name("del_20270201_02.yaml"))
    with pytest.raises(dp.Refused, match="named after"):
        lab.run()


def test_a_write_cut_short_leaves_the_old_tombstone(lab, monkeypatch):
    lab.at["archive-drive"].up = False
    lab.run()
    before = lab.path.read_bytes(), lab.git.read_bytes()

    def cut(*_):
        raise OSError("power cut")
    monkeypatch.setattr(dp.os, "replace", cut)
    lab.log.clear()
    with pytest.raises(OSError):
        lab.run()
    assert (lab.path.read_bytes(), lab.git.read_bytes()) == before and not [x for x in lab.log if x[0] != "cancel"]    # no tombstone, no deletion
    monkeypatch.undo()
    lab.at["archive-drive"].up = True
    assert lab.run()["status"] == "CLOSED"


def test_an_id_already_used_by_another_partner_is_refused(lab):
    lab.at["archive-drive"].up = False
    lab.run()
    lab.path.write_text(lab.path.read_text().replace("partner_x_flights", "partner_y_survey"))
    with pytest.raises(dp.Refused, match="another request"):
        lab.run()


def test_what_an_earlier_request_kept_stays_kept(lab):
    lab.run()
    lab.request |= dict(request_id="del_20270401_01")
    lab.approval["request_id"] = "del_20270401_01"
    lab.manifests = lab.manifests[2:]                           # the first request deleted the manifests that called it class C
    lab.at["archive-drive"].keys.add(P)
    lab.at["archive-drive"].put("partner_x/model.json", "model", P)
    lab.run()
    t = yaml.safe_load((lab.path.parent / "del_20270401_01.yaml").read_text())
    assert MODELS <= left(lab) and "kept_class_c_inside" in [x.get("reason") for x in t["locations"]]


# --- P-0.15 (e): claims and bundles ---
def test_every_dependent_claim_is_withdrawn_and_no_other(lab):
    lab.run()
    gone = "`EVIDENCE_WITHDRAWN` (tombstone `del_20270201_01`)"
    assert lab.statuses() == [gone, gone, gone, "`PASSING`"]
    assert [a for a, b in zip(LEDGER.splitlines(), lab.ledger.read_text(encoding="utf-8").splitlines()) if a != b] == [
        line for line in LEDGER.splitlines() if "**Status:**" in line][:3]          # nothing else in the ledger changed


@pytest.mark.parametrize("change", [
    lambda s: s.replace("# Ledger", "# Ledger\nsee job-fit-1"), lambda s: s.replace("**Status:** `PASSING`", "", 1),
    lambda s: s.replace("### P-7.1 ", "### The ", 1)], ids=["cited outside a claim", "no status", "no ID"])
def test_a_ledger_it_cant_mark_stops_everything(lab, change):
    text = change(LEDGER)
    lab.ledger.write_text(text, encoding="utf-8")
    with pytest.raises(dp.Refused, match="ledger|claim"):
        lab.run()
    assert lab.everything() == lab.initial and lab.log == [] and lab.ledger.read_text(encoding="utf-8") == text


def test_it_can_read_the_real_ledger(lab):
    text = (ROOT / "proofs" / "LEDGER.md").read_text(encoding="utf-8")
    claims = [line.split()[1] for line in text.splitlines() if line.startswith("### ")]
    assert claims and all(dp.CLAIM_ID.fullmatch(c) for c in claims)
    marked = dp.withdraw_claims(text, claims, "del_20270201_01")
    assert marked.count("`EVIDENCE_WITHDRAWN` (tombstone") == len(claims)
    assert dp.withdraw_claims(marked, claims, "del_20270201_01") == marked


BUNDLE = dict(bundle_id="b1", fit_status="FIT_ACCEPTED", validation_status="VALIDATED_FOR_SCOPE", validation_evidence=["P-7.1"],
              capabilities=[dict(capability="replay", status="supported", evidence=["P-7.1", "P-7.4"]),
                            dict(capability="open", status="supported", evidence=["P-7.4"])], recipients=["customer_1"])


def test_a_bundle_whose_validation_relied_on_the_data():
    new, tell = dp.withdraw_bundle(BUNDLE, ["P-7.1"], "keep", True)
    assert new["validation_status"] == "VALIDATION_PENDING" and [c["status"] for c in new["capabilities"]] == [False, "supported"]
    assert tell == [] and BUNDLE["validation_status"] == "VALIDATED_FOR_SCOPE"
    assert dp.withdraw_bundle(BUNDLE, ["P-7.2"], "keep", True) == (BUNDLE, [])


def test_a_bundle_built_from_the_data_under_delete_is_withdrawn_and_its_recipients_told():
    new, tell = dp.withdraw_bundle(BUNDLE, [], "delete", True)
    assert new["withdrawn"] and new["validation_status"] == "VALIDATION_PENDING" and tell == ["customer_1"]
    assert [c["status"] for c in new["capabilities"]] == [False, False]
    assert dp.withdraw_bundle(BUNDLE, [], "delete", False) == (BUNDLE, [])


# --- nothing happens without an approved request ---
@pytest.mark.parametrize("field, value", [
    ("request_id", "del_acme_01"), ("partner", "Acme"), ("partner", "partner"), ("source_ids", []), ("source_ids", ["partner_y_survey"]), ("requested_by", " "),
    ("requested_on", "2027-02-30"), ("requested_on", "20270201"), ("requested_on", "2027-02-04"), ("reason_category", "they were angry"),
    ("class_c", "not_agreed"), ("class_c", None), ("hashes_may_be_kept", 1), ("sealed_data", "no"), ("objects", []),
    ("objects", [dict(sha256="A" * 64)]), ("objects", [dict(sha256=sha(RAW)), dict(sha256=sha(RAW))]), ("objects", [dict(sha256=sha(""))]),
    ("objects", [dict(sha256=sha(RAW), md5="x")]), ("objects", [dict(sha256=sha(RAW), path="dive.bin")]), ("objects", "all"),
    ("deadline_days", True), ("deadline_days", -1), ("deadline_days", 30.0), ("deadline_days", float("nan")),
    ("manifest_prefixes", []), ("manifest_prefixes", ["/abs/"]), ("manifest_prefixes", ["a/../b"]), ("manifest_prefixes", [""]), ("not_partner_data", [sha(RAW)]), ("not_partner_data", ["x"]),
    ("extra", 1)], ids=lambda v: str(v)[:40])
def test_a_bad_request_is_refused(lab, field, value):
    lab.request[field] = value
    lab.approval["request_id"] = lab.request["request_id"]      # so that only the field itself can be the reason
    with pytest.raises(dp.Refused):
        lab.load()                                              # refused here, not by a later check
    with pytest.raises(dp.Refused):
        lab.run()
    assert lab.unchanged()


@pytest.mark.parametrize("field", ["request_id", "partner", "source_ids", "requested_by", "requested_on", "reason_category", "class_c",
                                   "hashes_may_be_kept", "sealed_data", "objects", "manifest_prefixes"])
def test_every_field_is_needed(lab, field):
    del lab.request[field]
    with pytest.raises(dp.Refused, match="exactly the fields"):
        lab.run()


@pytest.mark.parametrize("change", [
    dict(request_sha256="0" * 64), dict(request_id="del_20270201_02"), dict(approved_by=""), dict(approved_on="2027-01-31"),
    dict(approved_on="2027-02-04"), dict(note="ok")], ids=str)
def test_a_bad_approval_is_refused(lab, change):
    lab.approval |= change
    with pytest.raises(dp.Refused):
        lab.run()
    assert lab.unchanged()


def test_a_request_changed_after_approval_is_refused(lab):
    request, approval = lab.files()
    dp.load_request(request, approval, TODAY)
    request.write_text(request.read_text().replace('"keep"', '"delete"'))
    with pytest.raises(dp.Refused, match="isn't for this request"):
        dp.load_request(request, approval, TODAY)
    approval.unlink()
    with pytest.raises(dp.Refused, match="no approved request"):
        dp.load_request(request, approval, TODAY)


def test_a_repeated_key_is_refused(lab):
    request, approval = lab.files()
    request.write_text(request.read_text().replace("{", '{"class_c": "delete", ', 1))
    approval.write_text(json.dumps(lab.approval | dict(request_sha256=hashlib.sha256(request.read_bytes()).hexdigest())))
    with pytest.raises(dp.Refused, match="twice"):
        dp.load_request(request, approval, TODAY)


def test_a_request_inside_a_git_tree_is_refused(lab):
    (lab.tmp / ".git").write_text("gitdir: elsewhere")          # a file, as in a worktree
    with pytest.raises(dp.Refused, match="Git"):
        lab.load()


def test_the_deadline_comes_from_the_agreement(lab):
    lab.request["deadline_days"] = 10
    assert lab.run()["due"] == "2027-02-11"


# --- stop use ---
@pytest.mark.parametrize("change, message", [
    (dict(state="ACTIVE"), "WITHDRAWN"), (dict(fitted_models_on_withdrawal="not_agreed"), "class_c"), (dict(source_id="x"), "malformed")])
def test_the_registry_must_agree(lab, change, message):
    lab.record("partner_x_pool", **change)
    with pytest.raises(dp.Refused, match=message):
        lab.run()
    assert lab.unchanged()


def test_part_of_a_partners_data_cant_be_deleted_alone(lab):
    lab.request["source_ids"] = ["partner_x_pool"]
    with pytest.raises(dp.Refused, match="one volume"):
        lab.run()
    assert lab.unchanged()


def test_no_coordinator_no_deletion(lab):
    lab.jobs.up = False
    with pytest.raises(dp.Refused, match="coordinator"):
        lab.run()
    assert lab.unchanged()


def test_a_job_that_wont_stop_blocks_the_deletion(lab):
    lab.jobs.stubborn = True
    with pytest.raises(dp.Refused, match="still running"):
        lab.run()
    assert lab.everything() == lab.initial and not lab.path.exists()


def test_a_job_that_starts_meanwhile_blocks_the_deletion(lab):
    def cancel(job_id):
        lab.jobs.jobs[job_id][2] = False
        lab.jobs.jobs["job-late-1"] = [["partner_x_pool"], [], False]
    lab.jobs.cancel = cancel
    with pytest.raises(dp.Refused, match="meanwhile"):
        lab.run()
    assert lab.everything() == lab.initial and not lab.path.exists()


# --- gaps in the manifests ---
AGREED = json.loads("""{"job_id": "job-1", "image": "host/p/r/n@sha256:<64 hex>", "data_rights_record_ids": ["partner_a_pool"],
  "inputs": [{"sha256": "<64 hex>", "rights_record": "partner_a_pool"}],
  "outputs": [{"path": "out/a.csv", "sha256": "<64 hex>", "class": "B"}],
  "logs": [{"path": "logs/run.jsonl", "sha256": "<64 hex>"}]}""".replace("<64 hex>", "a" * 64))


def test_the_agreed_example_manifest():
    """The review log's example, word for word, which archive_pull.py and the job schema use too."""
    m = dp.parse_manifest(AGREED | dict(cost=1.5))              # other fields are ignored
    assert (m.job_id, m.source_ids, m.inputs) == ("job-1", {"partner_a_pool"}, {"a" * 64: {"partner_a_pool"}})
    assert m.outputs == {"a" * 64: ("B", None)}


@pytest.mark.parametrize("sources, record", [((), "partner_x_pool"), (["partner_x_pool"], None)], ids=["under their record", "unknown origin"])
def test_an_unexplained_input_must_be_settled(lab, sources, record):
    extra = job("job-other-1", ["a file nobody listed"], [("x", "B")], sources=["partner_x_pool"])
    extra["inputs"][0]["rights_record"] = record
    lab.manifests.append(extra)
    with pytest.raises(dp.Refused, match="1 inputs"):
        lab.run()
    assert lab.unchanged()
    lab.request["not_partner_data"] = [sha("a file nobody listed")]
    assert lab.run()["status"] == "CLOSED"


def test_a_job_that_names_the_partner_only_through_a_kept_model_keeps_its_files(lab):
    lab.manifests[2]["data_rights_record_ids"] = ["partner_x_pool"]             # rights travel with the model (A-079)
    lab.jobs.jobs["job-fleet-1"] = [["partner_x_pool"], [sha("model")], True]
    assert lab.run()["status"] == "CLOSED"
    assert left(lab) == SURVIVORS | MODELS and ("cancel", "job-fleet-1") not in lab.log


@pytest.mark.parametrize("break_it", [
    lambda m: m.pop("inputs"), lambda m: m.pop("data_rights_record_ids"), lambda m: m.update(job_id="a/b"),
    lambda m: m["outputs"].append(dict(path="x")), lambda m: m["inputs"].append(dict(sha256="short")),
    lambda m: m["outputs"][0].update({"class": "E"}), lambda m: m["outputs"][0].pop("class"), lambda m: m.pop("image"),
    lambda m: m.update(image="host/n:latest"), lambda m: m["inputs"][0].pop("rights_record"), lambda m: m["logs"][0].pop("path"),
    lambda m: m["inputs"][0].update(rights_record="partner_x_flights"), lambda m: m["outputs"][0].update(path="../x"),
    lambda m: m["outputs"][0].update(md5="x"), lambda m: m["outputs"][0].pop("sha256"),
    lambda m: m["data_rights_record_ids"].append(3),
    lambda m: m.update(job_id="job-open-1")])
def test_a_manifest_it_cant_use_stops_everything(lab, break_it):
    break_it(lab.manifests[0])
    with pytest.raises(dp.Refused, match="manifest"):
        lab.run()
    assert lab.unchanged()


# --- the message to the partner ---
def test_the_message_is_written_only_once_it_is_all_done(lab):
    lab.at["archive-drive"].up = False
    assert dp.execute(lab.load(), lab.world, TODAY)[1] is None
    lab.at["archive-drive"].up = True
    text = dp.execute(lab.load(), lab.world, TODAY)[1]
    assert "completed 2027-02-03" in text and "3 different files of your data" in text and "kept, as our agreement says" in text
    assert "its own schedule" in text and all(n in text for n in lab.at)
    assert "job" not in text and "dive" not in text


# --- the folder adapter, on real files, and the dry run ---
def folder(tmp_path):
    root = tmp_path / "mac"
    (root / "a" / "b").mkdir(parents=True)
    (root / "a" / "b" / "dive.bin").write_bytes(RAW.encode())
    (root / "notes.txt").write_bytes(b"mine")
    return dp.FolderPlace("mac", root)


def test_the_folder_adapter_finds_and_deletes_one_copy(tmp_path):
    place = folder(tmp_path)
    items = {i.key: i for i in place.scan()}
    assert {k: i.sha256 for k, i in items.items()} == {"a/b/dive.bin": sha(RAW), "notes.txt": sha("mine")}
    place.delete(items["a/b/dive.bin"])
    assert [i.key for i in place.scan()] == ["notes.txt"]


def test_a_file_that_changed_since_the_scan_isnt_deleted(tmp_path):
    place = folder(tmp_path)
    item = next(i for i in place.scan() if i.key == "a/b/dive.bin")
    (place.root / item.key).write_bytes(b"something new")
    with pytest.raises(dp.PlaceError):
        place.delete(item)
    assert (place.root / item.key).exists()


def test_a_folder_that_isnt_there_or_cant_be_read_isnt_empty(tmp_path, monkeypatch):
    with pytest.raises(dp.Unavailable):
        dp.FolderPlace("mac", tmp_path / "gone").scan()

    def locked(path):
        raise PermissionError(path)
    monkeypatch.setattr(dp, "hash_file", locked)                              # what scan reads with
    with pytest.raises(dp.Unavailable):
        folder(tmp_path).scan()


def test_the_folder_adapter_rewrites_manifests(tmp_path):
    place = folder(tmp_path)
    (place.root / "a" / "MANIFEST.sha256").write_bytes(b"old")
    (place.root / "a" / "MANIFEST.0123456789abcdef.sha256").write_bytes(b"older")
    assert dict(place.manifests()) == {"a/MANIFEST.sha256": b"old", "a/MANIFEST.0123456789abcdef.sha256": b"older"}
    place.replace_manifest("a/MANIFEST.sha256", "a/MANIFEST.sha256", b"new")
    place.replace_manifest("a/MANIFEST.0123456789abcdef.sha256", "a/MANIFEST.f123456789abcdef.sha256", b"newer")
    assert dict(place.manifests()) == {"a/MANIFEST.sha256": b"new", "a/MANIFEST.f123456789abcdef.sha256": b"newer"}


def test_the_procedure_on_real_files(lab, tmp_path):
    lab.at["mac"] = folder(tmp_path)
    assert lab.run()["status"] == "CLOSED"
    assert [i.key for i in lab.at["mac"].scan()] == ["notes.txt"]


def test_a_dry_run_changes_nothing(lab):
    out = []
    dp.dry_run(lab.load(), lab.world, out.append)
    assert lab.unchanged() and lab.jobs.asked
    text = "\n".join(out)
    assert "A 3, B 3, C 0; class C to keep: 1; jobs: 3, running: 1" in text and "claims to withdraw: P-7.1, P-7.2, P-7.3" in text
    assert "mac: 1 copies to delete" in text and "NOT looked at: none" in text and "dive" not in text
    dp.dry_run(lab.load(), lab.world, out.append, names=True)
    assert "    delete Downloads/copy of dive.bin" in out and lab.unchanged()


@pytest.fixture
def command(lab, tmp_path):
    """The command line, on real files. Its clock is the real one, so the dates are in the past."""
    lab.request |= dict(requested_on="2026-01-01")
    lab.approval |= dict(approved_on="2026-01-02")
    request, approval = lab.files()
    root = folder(tmp_path).root
    (tmp_path / "jobs" / "job-fit-1").mkdir(parents=True)
    (tmp_path / "jobs" / "job-fit-1" / "manifest.json").write_text(json.dumps(lab.manifests[0]))
    return lambda *more: dp.main([str(request), "--approval", str(approval), "--manifests", str(tmp_path / "jobs"), "--folder", f"mac={root}",
                                  "--registry", str(lab.registry), "--ledger", str(lab.ledger), "--private", str(lab.records), *more])


def tree(folder):
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_the_command_is_a_dry_run(command, tmp_path, capsys):
    before = tree(tmp_path)
    assert command() == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "mac: 1 copies to delete" in out and "archive-drive" in out.split("NOT looked at")[1]
    assert tree(tmp_path) == before


def test_the_command_wont_execute_or_run_without_approval(command, lab, tmp_path, capsys):
    before = tree(tmp_path)
    assert command("--execute") == 1 and "T0-15" in capsys.readouterr().err
    assert tree(tmp_path) == before
    (lab.private / "approval.json").unlink()
    assert command() == 1
    got = capsys.readouterr()
    assert "no approved request" in got.err and got.out == ""


def test_the_places_are_the_ones_in_the_plan():
    text = (ROOT / "REMEDIATION_PLAN.md").read_text(encoding="utf-8")
    buckets = {n for n in dp.REQUIRED_PLACES if n.startswith("strathe-") and "archive" not in n}
    assert len(buckets) == 6 and all(f"`{b}`" in text for b in buckets)


# --- T0-15B: the five findings of the statistician's break hunt (27 Dec 2026) ---
def reasons(t):
    return {x["place"]: x.get("reason") for x in t["locations"]}


# 1. sealed data in another group's encrypted folder
def sealed_in_the_private_group(lab):
    c = lab.at["strathe-archive-restricted"]
    c.put("owner_private/q7", SEALED, "owner_private", name="07_sealed/s1.enc")
    c.lists[PRIVATE_LIST] += listing(("07_sealed/s1.enc", SEALED))
    return c


def test_a_sealed_file_in_the_private_groups_folder_is_deleted(lab):
    c = sealed_in_the_private_group(lab)
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS
    assert listing(("06_billing/ledger.csv", "ledger")) in c.lists.values() and sha(SEALED).encode() not in b"".join(c.lists.values())


@pytest.mark.parametrize("owner", ["owner_private", OTHER, None])
def test_an_object_that_no_manifest_explains_blocks_closing_in_every_folder_but_the_partners(lab, owner):
    c = lab.at["strathe-archive-restricted"]
    c.put("somewhere/q8", SEALED, owner, name="07_sealed/unlisted.enc")
    t = lab.run()
    assert t["status"] == "DELETION_PENDING" and reasons(t)["strathe-archive-restricted"] == "unidentified"
    assert listing(*OURS[:1]).strip() in c.lists[OLD_LIST]          # the lines stay: they may be the only trace


def test_the_manifests_lines_stay_until_the_objects_are_gone(lab):
    c = sealed_in_the_private_group(lab)
    before, real = dict(c.lists), c.delete
    c.delete = lambda item: None if item.key.endswith("q7") else real(item)         # says nothing, does nothing
    t = lab.run()
    assert reasons(t)["strathe-archive-restricted"] == "remains" and c.lists == before
    c.delete = real
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


def test_a_file_that_only_a_manifest_calls_the_partners_is_asked_about(lab):
    """The request forgot it. Its line would have gone for its path, and the object would have stayed."""
    c = lab.at["strathe-archive-restricted"]
    c.put("owner_private/q9", "unlisted dive", "owner_private", name="01_raw/X/forgotten.bin")
    c.lists[PRIVATE_LIST] += listing(("01_raw/X/forgotten.bin", "unlisted dive"))
    lab.initial, before = lab.everything(), dict(c.lists)
    with pytest.raises(dp.Refused, match="1 files elsewhere"):
        lab.run()
    assert lab.unchanged() and c.lists == before
    lab.request["objects"].append(dict(sha256=sha("unlisted dive"), md5=md5("unlisted dive")))
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


def test_hashes_from_a_groups_own_manifests():
    a, b = listing(("x/1", "one"), ("x/2", "two")), listing(("./x/1", "one"), ("x/2", "changed"), ("x/3", "three")) + b"\n"
    assert dp.manifest_hashes([a, b]) == {"x/1": sha("one"), "x/3": sha("three")}           # x/2: they disagree, so nobody knows
    assert dp.manifest_hashes([a, b, a]) == {"x/1": sha("one"), "x/3": sha("three")}


# 2. private input lists and merged definitions (A-101)
LIST, DEFINITION = "job-inputs/job-new-1.json", "results/job-new-1/definition.json"


@pytest.mark.parametrize("codes", [["partner_x_pool"], ["partner_y_survey", "partner_x_flights"], ["partner_x_forgotten"]], ids=str)
def test_the_private_list_of_a_refused_job_is_found_by_its_codes(lab, codes):
    lab.at["strathe-data-partner"].put(LIST, "addresses", codes=codes)
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


def test_a_cancelled_jobs_definition_leads_to_all_its_outputs(lab):
    r = lab.at["strathe-results-restricted"]
    r.put(DEFINITION, "merged definition", codes=["partner_x_pool"])                # the coordinator doesn't list this job
    r.put("results/job-new-1/tasks/0/attempts/a1/part.npz", "new half output")
    lab.at["strathe-checkpoints"].put("checkpoints/job-new-1/tasks/0/seq-1.ckpt", "new checkpoint")
    lab.at["studies-logs"].put("job-new-1/batch_task_logs", "entries")
    lab.at["archive-drive"].put("restricted/results/job-new-1/definition.json", "merged definition")        # a drive has no metadata
    t = lab.run()
    assert t["status"] == "CLOSED" and "job-new-1" in t["jobs"] and left(lab) == SURVIVORS | MODELS


@pytest.mark.parametrize("key", [LIST, DEFINITION, "job-inputs/odd name", "job-inputs/deep/er.json"])
def test_a_list_or_definition_without_codes_blocks_closing(lab, key):
    b = lab.at["strathe-data-partner"]
    b.put(key, "addresses")
    t = lab.run()
    assert t["status"] == "DELETION_PENDING" and reasons(t)["strathe-data-partner"] == "unidentified"
    b.codes[key] = frozenset()                                                      # its metadata say "no partner"
    assert lab.run()["status"] == "CLOSED" and ("strathe-data-partner", key) in left(lab)


def test_another_partners_list_stays(lab):
    lab.at["strathe-data-partner"].put(LIST, "addresses", codes=["partner_y_survey"])
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS | {("strathe-data-partner", LIST)}


def test_the_definition_of_a_job_we_know_goes_even_without_codes(lab):
    lab.at["strathe-data-partner"].put("job-inputs/job-half-1.json", "addresses")
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


def test_a_job_that_used_only_a_kept_model_loses_its_definition_and_no_result(lab):
    lab.manifests[2]["data_rights_record_ids"] = ["partner_x_pool"]
    lab.at["strathe-results"].put("results/job-fleet-1/definition.json", "merged definition", codes=["partner_x_pool"])
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


def test_codes_seen_only_during_the_run_are_followed_too(lab):
    """The bucket can't be read when the run starts, so its definition is seen only while the bucket is cleared. An earlier bucket holds
    the same job's output, and was cleared before."""
    r = lab.at["strathe-results-restricted"]
    r.put(DEFINITION, "merged definition", codes=["partner_x_pool"])
    lab.at["strathe-data-open"].put("results/job-new-1/part.npz", "new half output")
    lab.at["strathe-data-open"].hashes = "both"
    r.up = False

    def back(place):
        r.up = r.up or lab.path.exists()                                            # the record is written: the clearing has begun
    lab.at["strathe-data-open"].on_scan = back
    t = lab.run()
    assert t["status"] == "DELETION_PENDING" and "job-new-1" in lab.saved()["jobs"] and ("strathe-results-restricted", DEFINITION) not in left(lab)
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


def test_a_job_learned_during_the_run_is_followed_by_the_next_even_if_nothing_of_it_is_left(lab):
    r = lab.at["strathe-results-restricted"]
    r.put(DEFINITION, "merged definition", codes=["partner_x_pool"])
    r.up = False

    def back(place):
        r.up = r.up or lab.path.exists()
    lab.at["strathe-data-open"].on_scan = back
    t = lab.run()
    assert set(reasons(t).values()) == {None} and t["status"] == "DELETION_PENDING"  # every place is clear, but its claims weren't looked for
    assert lab.run()["status"] == "CLOSED"


# 3. what a job made from a file that nothing names
def reader(lab, record):
    extra = job("job-second-1", ["leftover"], [("made from it", "C")])
    extra["inputs"][0]["rights_record"] = record
    extra["data_rights_record_ids"] = [record] if record else []
    lab.manifests.append(extra)
    lab.at["strathe-results"].put("results/job-second-1/out.json", "made from it")


@pytest.mark.parametrize("where", ["drive", "bucket"])
@pytest.mark.parametrize("record", [None, "ref_open"])
def test_a_job_that_read_an_unlisted_file_is_reported(lab, where, record):
    if where == "drive":
        lab.at["archive-drive"].put("partner_x/leftover.npz", "leftover", P)        # known by SHA-256 from the scan
    else:
        lab.at["strathe-results-restricted"].put("results/job-half-1/leftover.npz", "leftover")     # by MD5 only, which inputs don't have
    reader(lab, record)
    lab.initial = lab.everything()
    if (where, record) == ("bucket", "ref_open"):
        assert lab.run()["status"] == "CLOSED"                                      # its limit: another record vouches for the file, and no hash links them
        return
    with pytest.raises(dp.Refused, match="1 (inputs|files) .*not_partner_data"):
        lab.run()
    assert lab.unchanged()
    out = []
    dp.dry_run(lab.load(), lab.world, out.append, names=True)
    assert f"    settle an input {sha('leftover')} of job-second-1" in out
    lab.request["objects"].append(dict(sha256=sha("leftover"), md5=md5("leftover")))
    assert lab.run()["status"] == "CLOSED"
    assert ("strathe-results", "results/job-second-1/out.json") in left(lab)        # class C, to keep
    assert sha("made from it") in [k["sha256"] for k in lab.saved()["kept"]] and "job-second-1" in lab.saved()["jobs"]


def test_the_same_file_can_be_settled_as_not_the_partners(lab):
    lab.at["archive-drive"].put("partner_x/leftover.npz", "leftover", P)
    reader(lab, None)
    lab.request["not_partner_data"] = [sha("leftover")]
    t = lab.run()
    assert t["status"] == "CLOSED" and "job-second-1" not in t["jobs"]


def test_a_file_that_an_earlier_record_names_is_explained(lab):
    """After the first run the manifests of the partner's jobs are gone, and the fleet job's input, the kept model, has no origin any more."""
    lab.at["archive-drive"].up = False
    lab.run()
    lab.manifests = lab.manifests[2:]
    lab.at["archive-drive"].up = True
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


# 4. links
def test_a_link_that_leads_outside_blocks_closing(lab):
    lab.at["mac"].found_links = [("a", True), ("Desktop/old drive", False)]
    out = []
    dp.dry_run(lab.load(), lab.world, out.append, names=True)
    assert any(x.startswith("mac: ") and "2 links, 1 of them to outside" in x for x in out) and "    link Desktop/old drive" in out
    t = lab.run()
    assert t["status"] == "DELETION_PENDING" and reasons(t)["mac"] == "link_outside"
    lab.at["mac"].found_links = [("a", True)]
    assert lab.run()["status"] == "CLOSED"


def link(path, target):
    if os.name == "nt":                                             # a junction needs no special right, a symbolic link does
        import _winapi
        _winapi.CreateJunction(str(target), str(path))
    else:
        path.symlink_to(target)


def test_the_folder_adapter_reports_links_and_never_follows_them(tmp_path):
    place, outside, gone = folder(tmp_path), tmp_path / "elsewhere", tmp_path / "unplugged"
    outside.mkdir()
    gone.mkdir()
    (outside / "dive copy.bin").write_bytes(RAW.encode())
    link(place.root / "in", place.root / "a")
    link(place.root / "out", outside)
    link(place.root / "a" / "nowhere", gone)
    gone.rmdir()
    assert sorted(place.links()) == [("a/nowhere", False), ("in", True), ("out", False)]
    assert sorted(i.key for i in place.scan()) == ["a/b/dive.bin", "notes.txt"]


# 5. the logs and Git's history
def test_logs_are_cleared_by_their_job_and_wait_for_their_retention(lab):
    logs = lab.at["studies-logs"]
    real = logs.delete

    def refuse(item):
        raise dp.PlaceError("Cloud Logging deletes whole logs only")
    logs.delete = refuse
    t = lab.run()
    assert t["status"] == "DELETION_PENDING" and [n for n, why in reasons(t).items() if why] == ["studies-logs", "git-history"]
    logs.delete = real
    logs.copies = [c for c in logs.copies if not c[0].startswith("job-fit-1/")]     # their retention has passed
    assert lab.run()["status"] == "CLOSED" and left(lab) == SURVIVORS | MODELS


def test_log_entries_of_no_known_job_block_closing(lab):
    lab.at["studies-logs"].put("no job at all/batch_agent_logs", "entries")
    assert reasons(lab.run())["studies-logs"] == "unidentified"


def test_a_partners_file_in_gits_history_is_the_owners_to_decide(lab):
    git = lab.at["git-history"]
    git.put("0c2d", CONVERTED)
    git.delete = lambda item: pytest.fail("nothing is ever deleted from Git here")
    for _ in range(2):
        t = lab.run()
        assert t["status"] == "DELETION_PENDING" and {n: why for n, why in reasons(t).items() if why} == {"git-history": "remains"}
    git.copies = [c for c in git.copies if c[0] != "0c2d"]
    assert lab.run()["status"] == "CLOSED"


@pytest.fixture
def repo(tmp_path):
    """A repository in which a partner's file was committed, deleted again and packed, and another left on no branch."""
    root = tmp_path / "repo"
    root.mkdir()

    def git(*args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "core.autocrlf=false", *args],
                       check=True, capture_output=True, env=env)
    git("init", "-q", "-b", "main")
    (root / "dive.bin").write_bytes(RAW.encode())
    (root / "notes.txt").write_bytes(b"mine")
    git("add", ".")
    git("commit", "-qm", "one")
    git("rm", "-q", "dive.bin")
    git("commit", "-qm", "two")
    git("gc", "-q")
    (root / "loose.csv").write_bytes(CONVERTED.encode())
    git("add", "loose.csv")
    git("rm", "-q", "--cached", "loose.csv")
    (root / "loose.csv").unlink()
    return root


def test_the_git_adapter_sees_everything_that_was_ever_stored(repo, lab):
    place = dp.GitPlace(repo)
    assert {i.sha256 for i in place.scan()} == {sha(RAW), sha("mine"), sha(CONVERTED)} and not list(repo.rglob("dive.bin"))
    assert {i.md5 for i in place.scan()} == {md5(RAW), md5("mine"), md5(CONVERTED)}
    lab.at["git-history"] = place
    out = []
    dp.dry_run(lab.load(), lab.world, out.append, names=True)
    assert any(x.startswith("git-history: 2 copies to delete") for x in out) and "dive.bin" not in str([x for x in out if "git" in x])
    assert reasons(lab.run())["git-history"] == "remains"
    with pytest.raises(dp.PlaceError):
        place.delete(place.scan()[0])


def test_a_repository_that_isnt_whole_isnt_clean(repo, tmp_path):
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow)], check=True, capture_output=True)
    for root in (shallow, tmp_path / "nothing", tmp_path):
        with pytest.raises(dp.Unavailable):
            dp.GitPlace(root).scan()
    subprocess.run(["git", "-C", str(repo), "config", "remote.origin.promisor", "true"], check=True)
    with pytest.raises(dp.Unavailable):
        dp.GitPlace(repo).scan()


def test_the_command_can_search_a_repository(command, repo, capsys):
    assert command("--repo", str(repo)) == 0
    out = capsys.readouterr().out
    assert "git-history: 2 copies to delete" in out and "git-history" not in out.split("NOT looked at")[1]


# --- the review of 1dc952c (29 Dec 2026): a job that nobody knows ---
JOB_PLACES = {"studies-logs": "{}/batch_task_logs", "strathe-results-restricted": "results/{}/facts.json",
              "strathe-checkpoints": "checkpoints/{}/tasks/0/seq-1-a.ckpt", "archive-drive": "restricted/04_cloud/results/{}/facts.json"}
WHOSE = {"the partner's job": ("job-fit-1", "goes"), "the partner's job, found by the coordinator": ("job-half-1", "goes"),
         "a finalization that the adapter didn't translate": ("fin-" + "0a" * 16, "blocks"), "a job nobody knows": ("job-unknown-9", "blocks"),
         "a job's name with something after it": ("job-open-10", "blocks"), "no job's name": ("not a job", "blocks"),
         "known by its manifest": ("job-fleet-1", "stays"), "known by the coordinator": ("job-refused-1", "stays"),
         "known by its codes": ("job-coded-1", "stays"), "known by empty codes": ("job-coded-2", "stays")}


@pytest.mark.parametrize("place", list(JOB_PLACES))
@pytest.mark.parametrize("whose", list(WHOSE))
def test_what_belongs_to_which_job(lab, place, whose):
    name, expected = WHOSE[whose]
    lab.jobs.jobs["job-refused-1"] = [["partner_y_survey"], [], False]
    b = lab.at["strathe-data-partner"]
    b.put("job-inputs/job-coded-1.json", "addresses", codes=["partner_y_survey"])
    b.put("job-inputs/job-coded-2.json", "addresses", codes=[])
    key = JOB_PLACES[place].format(name)
    lab.at[place].copies = [c for c in lab.at[place].copies if c[0] != key]
    lab.at[place].put(key, "planted")
    t = lab.run()
    assert ((place, key) in left(lab)) is (expected != "goes")
    assert t["status"] == ("DELETION_PENDING" if expected == "blocks" else "CLOSED")
    assert reasons(t)[place] == ("unidentified" if expected == "blocks" else None)


@pytest.mark.parametrize("known_as", ["sha256", "md5"])
def test_a_file_of_an_unknown_job_can_be_settled(lab, known_as):
    lab.at["archive-drive"].put("restricted/results/job-unknown-9/a.json", "planted")
    assert lab.run()["status"] == "DELETION_PENDING"
    lab.request["not_partner_data"] = [sha("planted") if known_as == "sha256" else md5("planted")]
    assert lab.run()["status"] == "CLOSED" and ("archive-drive", "restricted/results/job-unknown-9/a.json") in left(lab)


@pytest.mark.parametrize("place, key", [("strathe-results-restricted", "results/loose.json"), ("strathe-checkpoints", "checkpoints/loose.ckpt")])
def test_a_file_beside_the_jobs_folders_blocks_closing(lab, place, key):
    lab.at[place].put(key, "planted")
    assert reasons(lab.run())[place] == "unidentified"


@pytest.mark.parametrize("place, key", [("strathe-results", "results/ci/abc/build.json"), ("mac", "study/results/run 1/plot.png"),
                                        ("archive-drive", "open/04_cloud/results/job-old-1/a.json")])
def test_open_storage_isnt_asked_about(lab, place, key):
    lab.at[place].put(key, "planted")
    assert lab.run()["status"] == "CLOSED" and (place, key) in left(lab)


def test_the_dry_run_lists_what_belongs_to_unknown_jobs(lab):
    lab.at["studies-logs"].put("job-unknown-9/batch_task_logs", "entries")
    out = []
    dp.dry_run(lab.load(), lab.world, out.append, names=True)
    assert "    unidentified job-unknown-9/batch_task_logs" in out and "    unidentified job-open-1/batch_task_logs" not in out


def test_a_job_that_starts_while_this_runs_is_known_too(lab):
    """The coordinator has it by the second look, before anything is deleted."""
    real = lab.jobs.cancel

    def cancel(job_id):
        real(job_id)
        lab.jobs.jobs["job-late-1"] = [[], [sha("open data")], True]
        lab.at["studies-logs"].put("job-late-1/batch_task_logs", "entries")
    lab.jobs.cancel = cancel
    assert lab.run()["status"] == "CLOSED"


# --- the independent run of 5de8fe7 (29 Dec 2026): the encrypted copy has names too ---
ENCRYPTED = "strathe-archive-restricted"


@pytest.mark.parametrize("owner", [OTHER, "owner_private", None])
@pytest.mark.parametrize("name, expected", [
    ("restricted/04_cloud/results/job-fit-1/r.npz", "goes"), ("restricted/results/job-zz-9/r.npz", "blocks"), ("restricted/results/r.npz", "blocks"),
    ("restricted/checkpoints/job-zz-9/r.ckpt", "blocks"), ("partner_x/new dive.bin", "blocks"), ("old/partner_x/new dive.bin", "blocks"),
    ("restricted/results/job-open-1/r.npz", "stays"), ("06_billing/results/2026/r.csv", "stays"), ("notes on partner_x", "stays")])
def test_an_encrypted_copy_is_judged_by_its_decrypted_name(lab, owner, name, expected):
    """Only the cloud copy has it, and its group's manifest gives its hash. Nothing else names it."""
    c = lab.at[ENCRYPTED]
    c.put("zz/q9", "planted", owner, name=name)
    c.lists[PRIVATE_LIST] += listing((name, "planted"))
    if expected == "goes":                  # only its SHA-256 is known, so the buckets' files, listed by MD5, can't be told from it
        assert lab.run()["status"] == "DELETION_PENDING"
        lab.request["objects"].append(dict(sha256=sha("planted"), md5=md5("planted")))
    t = lab.run()
    assert ((ENCRYPTED, "zz/q9") in left(lab)) is (expected != "goes")
    assert t["status"] == ("DELETION_PENDING" if expected == "blocks" else "CLOSED")
    assert (sha("planted").encode() in b"".join(c.lists.values())) is (expected != "goes")          # its line goes with it, never before it
    if expected == "blocks":
        assert reasons(t)[ENCRYPTED] == "unidentified"
        lab.request["not_partner_data"] = [sha("planted")]
        assert lab.run()["status"] == "CLOSED"


def test_the_dry_run_shows_the_decrypted_name(lab):
    lab.at[ENCRYPTED].put("zz/q9", "planted", OTHER, name="restricted/results/job-zz-9/r.npz")
    out = []
    dp.dry_run(lab.load(), lab.world, out.append, names=True)
    assert "    unidentified zz/q9 (restricted/results/job-zz-9/r.npz)" in out


@pytest.mark.parametrize("place", sorted(dp.RESTRICTED))
@pytest.mark.parametrize("key, expected", [("job-zz-9/x.bin", "blocks"), ("x.bin", "blocks"), ("ledger/x.json", "blocks"), ("job-fit-1/x.bin", "goes"),
                                           ("job-open-1/x.bin", "stays")])
def test_the_root_of_a_restricted_bucket(lab, place, key, expected):
    lab.at[place].put(key, "planted")
    t = lab.run()
    assert ((place, key) in left(lab)) is (expected != "goes")
    assert reasons(t)[place] == ("unidentified" if expected == "blocks" else None)


@pytest.mark.parametrize("place, key", [("mac", "Desktop/partner_x/unlisted.bin"), ("pc", "Desktop/Partner_X/unlisted.bin"), ("mac", "01_raw/x/unlisted.bin"), ("archive-drive", "partner_x/unlisted.bin"),
                                        ("strathe-data-open", "partner_x/unlisted.bin")])
def test_a_file_in_a_folder_called_the_partners_is_asked_about(lab, place, key):
    """Nothing names it, and the adapter didn't say that the folder is the partner's."""
    lab.at[place].put(key, "planted")
    t = lab.run()
    assert (place, key) in left(lab) and reasons(t)[place] == "unidentified"


# --- the review of 4f9f175 (29 Dec 2026): what our own programs put into the restricted buckets ---
DRIVE_IDS = ("0A1B2C3D-0000-4000-8000-000000000001", "0A1B2C3D-0000-4000-8000-000000000002")


@pytest.mark.parametrize("volume", DRIVE_IDS)
@pytest.mark.parametrize("place, before", [("strathe-results-restricted", ""), ("strathe-checkpoints", ""), ("strathe-results", ""),
                                           ("archive-drive", "restricted/04_cloud/"), (ENCRYPTED, "restricted/04_cloud/")])
@pytest.mark.parametrize("job, expected", [("job-fit-1", "goes"), ("job-open-1", "stays"), ("job-zz-9", "blocks")])
def test_the_archives_receipts_follow_their_job(lab, place, before, job, expected, volume):
    """archive_pull.py writes ledger/archive/<job>/<volume ID>.json into the job's own bucket, with the names and hashes of its files."""
    key = name = f"{before}ledger/archive/{job}/{volume}.json"
    if place == ENCRYPTED:                      # judged by its decrypted name; its group's manifest gives its hash
        key = "zz/q9"
        lab.at[place].lists[PRIVATE_LIST] += listing((name, "receipt " + job))
        lab.request["objects"].append(dict(sha256=sha("receipt job-fit-1"), md5=md5("receipt job-fit-1")))
    lab.at[place].put(key, "receipt " + job, OTHER if place == ENCRYPTED else None, name=name)
    if place == "strathe-results" and expected == "blocks":
        expected = "stays"                      # the open bucket never holds a restricted job's receipt
    t = lab.run()
    assert ((place, key) in left(lab)) is (expected != "goes")
    assert t["status"] == ("DELETION_PENDING" if expected == "blocks" else "CLOSED") and reasons(t)[place] == ("unidentified" if expected == "blocks" else None)


@pytest.mark.parametrize("place", sorted(dp.RESTRICTED))
@pytest.mark.parametrize("key", ["ledger/archive/x.json", "ledger/x.json", "archive/job-open-1/x.json", "x/archive/job-open-1/x.json", "ledger/archive2/job-open-1/x.json"])
def test_only_the_receipts_folder_itself_is_known(lab, place, key):
    lab.at[place].put(key, "planted")
    t = lab.run()
    assert (place, key) in left(lab) and reasons(t)[place] == "unidentified"


def test_a_receipt_goes_although_what_was_learned_is_kept(lab):
    """Class C kept, and its MD5 unknown: a file in the partner's job folder may be one of those, but a receipt never is."""
    lab.request["class_c"] = "keep"
    key = f"ledger/archive/job-fit-1/{DRIVE_IDS[0]}.json"
    lab.at["strathe-results-restricted"].put(key, "receipt")
    found = dp.Found(jobs={"job-fit-1"}, keep={sha("learned"): None})
    s = dp.select([dp.Item(key, md5=md5("receipt")), dp.Item("results/job-fit-1/x", md5=md5("x"))], lab.load(), found, "cloud", True)
    assert [i.key for i in s.targets] == [key] and [i.key for i in s.unidentified] == ["results/job-fit-1/x"]


@pytest.mark.parametrize("place", sorted(dp.RESTRICTED))
@pytest.mark.parametrize("codes, expected", [((OTHER + "_pool",), "stays"), ((), "stays"), (("partner_x_pool",), "goes"), (None, "blocks")])
def test_a_private_list_in_a_restricted_bucket_goes_by_its_codes(lab, place, codes, expected):
    lab.at[place].put("job-inputs/job-zz-9.json", "list", codes=codes)
    t = lab.run()
    assert ((place, "job-inputs/job-zz-9.json") in left(lab)) is (expected != "goes")
    assert reasons(t)[place] == ("unidentified" if expected == "blocks" else None)


# Each rule of T0-15B, broken on purpose: (what, the code, the broken code, the test that must notice it)
BREAKS = [
    ("another owner's object without a hash", "elif h is None and (it.md5 is None or known_blind):", "elif h is None and it.owner is None and (it.md5 is None or known_blind):",
     lambda lab: test_an_object_that_no_manifest_explains_blocks_closing_in_every_folder_but_the_partners(lab, "owner_private")),
    ("manifests give hashes", "out[path] = h if out.get(path, h) == h else None", "pass", test_a_sealed_file_in_the_private_groups_folder_is_deleted),
    ("two manifests disagree", "h if out.get(path, h) == h else None", "h", lambda lab: test_hashes_from_a_groups_own_manifests()),
    ("the lines go first", 'if why != "manifest_lines":', "if False:", test_the_manifests_lines_stay_until_the_objects_are_gone),
    ("a line without its object", "s.shared += [i for i in items if i.sha256 in forgotten", "s.shared += [i for i in items if False", test_a_file_that_only_a_manifest_calls_the_partners_is_asked_about),
    ("codes aren't read", "for c in item.codes or ())", "for c in ())", lambda lab: test_the_private_list_of_a_refused_job_is_found_by_its_codes(lab, ["partner_x_pool"])),
    ("a code that the request forgot", ' or c.startswith(request.partner + "_")', "", lambda lab: test_the_private_list_of_a_refused_job_is_found_by_its_codes(lab, ["partner_x_forgotten"])),
    ("codes lead to no job", "return out - {None}", "return set()", test_a_cancelled_jobs_definition_leads_to_all_its_outputs),
    ("no codes, no question", "elif cloud and it.codes is None and CODED.fullmatch(it.path):", "elif False:", lambda lab: test_a_list_or_definition_without_codes_blocks_closing(lab, LIST)),
    ("a list with an odd name", '|job-inputs/.*")', '")', lambda lab: test_a_list_or_definition_without_codes_blocks_closing(lab, "job-inputs/odd name")),
    ("a known job's list", "(out.targets if coded_job(it) in found.jobs else out.unidentified)", "out.unidentified", test_the_definition_of_a_job_we_know_goes_even_without_codes),
    ("a kept model's job is spared", "coded_job(it) not in found.spared", "True", test_a_job_that_used_only_a_kept_model_loses_its_definition_and_no_result),
    ("codes seen during the run", "found.jobs.add(coded_job(it))", "pass", test_codes_seen_only_during_the_run_are_followed_too),
    ("closing with a job learned on the way", "if found.jobs != traced or found.read_elsewhere():", "if False:", test_a_job_learned_during_the_run_is_followed_by_the_next_even_if_nothing_of_it_is_left),
    ("the record forgets such a job", 't["jobs"] = sorted(found.jobs)', "pass", test_codes_seen_only_during_the_run_are_followed_too),
    ("a file of unknown origin", "found.unexplained |= unexplained(m, data, set(explained))", "pass", lambda lab: test_a_job_that_read_an_unlisted_file_is_reported(lab, None, "bucket")),
    ("a file known by its place", "if self.readers.get(h, set()) - self.jobs}", "if False}", lambda lab: test_a_job_that_read_an_unlisted_file_is_reported(lab, "ref_open", "drive")),
    ("what a record explains", 'for o in t["objects"] + t["kept"]}\n    found, named', "for o in []}\n    found, named", test_a_file_that_an_earlier_record_names_is_explained),
    ("links are forgotten", '"link_outside" if s.outside else None', "None", test_a_link_that_leads_outside_blocks_closing),
    ("logs of a partner's job", "if job in found.jobs:", "if False:", test_logs_are_cleared_by_their_job_and_wait_for_their_retention),
    ("logs of nobody", "elif job not in found.known:", "elif False:", test_log_entries_of_no_known_job_block_closing),
    ("logs of a job nobody knows", 'elif job not in found.known:', 'elif not _is(JOB_ID, job):', lambda lab: test_what_belongs_to_which_job(lab, "studies-logs", "a job nobody knows")),
    ("folders of a job nobody knows", 'elif restricted and', 'elif False and', lambda lab: test_what_belongs_to_which_job(lab, "strathe-results-restricted", "a job nobody knows")),
    ("checkpoints of a job nobody knows", '{"strathe-results-restricted", "strathe-checkpoints"}      #', '{"strathe-results-restricted"}      #', lambda lab: test_what_belongs_to_which_job(lab, "strathe-checkpoints", "a job nobody knows")),
    ("the drive's restricted volume", 'or kind in ("drive", "cloud_copy") and it.path.startswith("restricted/")', '', lambda lab: test_what_belongs_to_which_job(lab, "archive-drive", "a job nobody knows")),
    ("open folders on the drive", 'and it.path.startswith("restricted/")', '', lambda lab: test_open_storage_isnt_asked_about(lab, "archive-drive", "open/04_cloud/results/job-old-1/a.json")),
    ("a file beside the folders", 'at + 2 >= len(parts) or ', 'at + 2 < len(parts) and ', lambda lab: test_a_file_beside_the_jobs_folders_blocks_closing(lab, "strathe-results-restricted", "results/loose.json")),
    ("the coordinator's jobs are forgotten", ' | set(world.jobs.known())', '', lambda lab: test_what_belongs_to_which_job(lab, "studies-logs", "known by the coordinator")),
    ("jobs known by codes are forgotten", '{m.job_id for m in manifests} | every |', '{m.job_id for m in manifests} |', lambda lab: test_what_belongs_to_which_job(lab, "studies-logs", "known by empty codes")),
    ("jobs known by a manifest are forgotten", '{m.job_id for m in manifests} | every |', 'every |', lambda lab: test_what_belongs_to_which_job(lab, "studies-logs", "known by its manifest")),
    ("not_partner_data doesn't settle it", 'jobs_known, bucket) and not settled', 'jobs_known, bucket)', lambda lab: test_a_file_of_an_unknown_job_can_be_settled(lab, "md5")),
    ("a job that starts meanwhile", 'found.known |= again.known', 'pass', test_a_job_that_starts_while_this_runs_is_known_too),
    ("only the encrypted name", 'return self.name or self.key', 'return self.key', lambda lab: test_an_encrypted_copy_is_judged_by_its_decrypted_name(lab, OTHER, "restricted/results/job-fit-1/r.npz", "goes")),
    ("the encrypted copy's restricted volume", 'kind in ("drive", "cloud_copy")', 'kind == "drive"', lambda lab: test_an_encrypted_copy_is_judged_by_its_decrypted_name(lab, OTHER, "restricted/results/job-zz-9/r.npz", "blocks")),
    ("the root of a restricted bucket", '-1 if bucket else None', 'None', lambda lab: test_the_root_of_a_restricted_bucket(lab, "strathe-checkpoints", "job-zz-9/x.bin", "blocks")),
    ("a folder with the partner's code", 'request.partner in fold(it.path).split("/")[:-1] or ', '', lambda lab: test_a_file_in_a_folder_called_the_partners_is_asked_about(lab, "mac", "Desktop/partner_x/unlisted.bin")),
    ("a folder from the request", ' or _listed_as_theirs(it.path, request))', ')', lambda lab: test_a_file_in_a_folder_called_the_partners_is_asked_about(lab, "mac", "01_raw/x/unlisted.bin")),
    ("the receipts' folder", ' or i > 0 and parts[i - 1:i + 1] == ["ledger", "archive"]', '',
     lambda lab: test_the_archives_receipts_follow_their_job(lab, "strathe-checkpoints", "", "job-open-1", "stays", DRIVE_IDS[0])),
    ("any folder called archive", 'parts[i - 1:i + 1] == ["ledger", "archive"]', 'parts[i] == "archive"',
     lambda lab: test_only_the_receipts_folder_itself_is_known(lab, "strathe-checkpoints", "x/archive/job-open-1/x.json")),
    ("a receipt is never class C", "elif _is_receipt(it.path, found.jobs):", "elif False:", lambda lab: test_a_receipt_goes_although_what_was_learned_is_kept(lab)),
    ("a list with somebody else's codes", " and not (it.codes is not None and coded_job(it))", "",
     lambda lab: test_a_private_list_in_a_restricted_bucket_goes_by_its_codes(lab, "strathe-checkpoints", (OTHER + "_pool",), "stays")),
    ("deleting from Git", "for it in s.targets if place.deletes else []:", "for it in s.targets:", test_a_partners_file_in_gits_history_is_the_owners_to_decide),
]
FILE_BREAKS = [
    ("a link to nowhere stays inside", "perhaps to a drive that isn't attached\n                return False", "\n                return True", test_the_folder_adapter_reports_links_and_never_follows_them, "tmp_path"),
    ("every link stays inside", ".is_relative_to(self.root.resolve())", ".exists()", test_the_folder_adapter_reports_links_and_never_follows_them, "tmp_path"),
    ("a shallow repository", '!= "false" or', '== "x" or', test_a_repository_that_isnt_whole_isnt_clean, "repo"),
    ("a partial clone", ' or self._ask("config", "--get-regexp", r"^remote\\..*\\.promisor$")', "", test_a_repository_that_isnt_whole_isnt_clean, "repo"),
]
if os.name == "nt":                                                 # os.walk enters a junction, but never a symbolic link
    FILE_BREAKS.append(("links are followed", "inside.remove(d)", "pass", test_the_folder_adapter_reports_links_and_never_follows_them, "tmp_path"))


def broken(monkeypatch, old, new):
    source = Path(dp.__file__).read_text(encoding="utf-8")
    assert source.count(old) == 1, "the break must hit exactly one place"
    m = types.ModuleType("delete_partner_broken")
    m.__file__ = dp.__file__
    monkeypatch.setitem(sys.modules, m.__name__, m)                 # dataclasses look their module up there
    exec(compile(source.replace(old, new), "broken", "exec"), m.__dict__)
    monkeypatch.setitem(globals(), "dp", m)


@pytest.mark.parametrize("old, new, test", [b[1:] for b in BREAKS], ids=[b[0] for b in BREAKS])
def test_a_broken_rule_is_noticed(lab, monkeypatch, old, new, test):
    broken(monkeypatch, old, new)
    with pytest.raises((AssertionError, pytest.fail.Exception, dp.Refused)):      # Refused: where the whole rule is that it goes on
        test(lab)


@pytest.mark.parametrize("old, new, test, needs", [b[1:] for b in FILE_BREAKS], ids=[b[0] for b in FILE_BREAKS])
def test_a_broken_rule_of_an_adapter_is_noticed(tmp_path, request, monkeypatch, old, new, test, needs):
    given = request.getfixturevalue(needs)
    broken(monkeypatch, old, new)
    with pytest.raises((AssertionError, pytest.fail.Exception, dp.Unavailable)):
        test(given) if needs == "tmp_path" else test(given, tmp_path)
