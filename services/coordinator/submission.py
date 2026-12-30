"""One submission, from a definition in Git to one Batch job (plan section 2c, "Submission"; P-0.3; A-055, A-101, A-103). Offline: GitHub,
the registry, Cloud Build, Cloud Storage, Firestore and Batch are interfaces, and their adapters come with T0-11.

    the definition as the commit has it -> the commit, T1 and the image -> the private list, merged -> every rule of the definition
    -> data rights -> quota -> an empty folder -> reserve() -> a trial rendering -> definition.json -> submit() -> ledger/spend/<job_id>.json

Up to reserve() nothing is written anywhere. After it, whatever refuses the job gives the reservation back. A failure that isn't a refusal
leaves it RESERVED: the same call can be made again and goes on with the same reservation, and otherwise recover() settles it once the lease
is over. So a process that is killed anywhere loses no job and no money, and makes no second job.

A lookup that fails is a refusal. Reasons name no address, because an input's address can be a partner's (A-101); of an unexpected error they
give only its type. Who may call, and on which path, is checked where the call arrives (T0-11)."""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from jobs.schema import limits, validate
from scripts.cloud_batch_runner import check_errors, fill_in, image_errors
from services.coordinator import reservations as rs
from services.coordinator.cost import Prices, Refused, Storage
from services.coordinator.tokens import boundary, results_bucket
from services.task.storage import Exists, Item, Missing

LEDGER = "strathe-results"                              # of both projects: ledger/ and results/ci/ (plan section 2c, "The audit copy")
CODES = "registry-codes"                                # the metadata field that a deletion looks for (A-101, T0-15B)
TAG = re.compile(r"study-([a-z0-9][a-z0-9_-]{0,62})")
SHA = re.compile(r"[0-9a-f]{40}")
MAIN = "main"                                           # the registry counts as it is there now, never as a job's own commit has it


class GitHub(Protocol):
    """Of this repository. A commit is named by its full SHA."""
    def branches(self) -> dict: ...                     # {name: SHA of its tip}, all of them
    def compare(self, base: str, head: str) -> str: ...  # `status` of GET /repos/{owner}/{repo}/compare/{base}...{head}
    def check_runs(self, sha: str) -> dict: ...         # as in scripts/cloud_batch_runner.py
    def folder(self, ref: str, path: str) -> list: ...  # the names of the files in it
    def file(self, ref: str, path: str) -> bytes: ...   # raises Missing


class Registry(Protocol):
    def labels(self, image: str) -> dict: ...           # of exactly this image@digest


class Builds(Protocol):
    def get(self, build_id: str) -> dict: ...           # Google's Build resource, unchanged


class Bucket(Protocol):
    def get(self, bucket: str, name: str) -> bytes: ...                 # raises Missing
    def metadata(self, bucket: str, name: str) -> dict: ...             # the custom metadata; raises Missing
    def list(self, bucket: str, prefix: str) -> list[Item]: ...         # all pages
    def create(self, bucket: str, name: str, data: bytes, metadata: Mapping[str, str]) -> None: ...     # ifGenerationMatch=0; raises Exists


@dataclass(frozen=True)
class Studies:
    """What an approved build is checked against. `approver` is set at the deployment and is in no file in Git (A-103).
    Google doesn't document which fields of a build that a tag started hold the tag and the commit (A-101). Until the first studies build has
    shown it, both paths are empty, and every study is refused."""
    trigger_id: str = ""
    approver: str = ""
    tag: tuple = ()
    commit: tuple = ()


@dataclass(frozen=True)
class Coordinator:
    store: rs.Store
    batch: rs.Batch
    bucket: Bucket
    github: GitHub
    registry: Registry
    builds: Builds
    settings: rs.Settings
    prices: Prices
    keep: Storage
    l_watch_s: int
    cpu_quota: int                                      # vCPUs of the project in the jobs' region
    clock: object
    studies: Studies = Studies()


@dataclass(frozen=True)
class Outcome:
    """`state` is the reservation's, or None if the job was refused and nothing is held for it. RESERVED: not known yet, ask again."""
    state: str | None
    reservation_id: str | None = None
    reasons: tuple = ()


def _need(ok, why):
    if not ok:
        raise Refused(why)


def _look(what, act, *args):
    """A lookup whose failure is a refusal, whatever its adapter raises. Missing and Refused pass."""
    try:
        return act(*args)
    except (Missing, Refused):
        raise
    except Exception as e:
        raise Refused(f"{what}: the lookup failed ({type(e).__name__})") from None


# ---------------------------------------------------------------- the commit, T1 and the image

def check_commit(github: GitHub, sha: object) -> str:
    """On a branch of this repository now, and strathe-t1 passed on it. To ask GitHub for the commit alone isn't enough: it also serves the
    commits of forks under this repository's name. Returns the SHA."""
    if not (isinstance(sha, str) and SHA.fullmatch(sha)):
        raise Refused("the commit: it isn't a full SHA")
    tips = _look("the commit", github.branches)
    order = sorted(tips, key=lambda name: (tips[name] != sha, name != MAIN, name))       # most often it is a tip, or on main
    _need(any(_look("the commit", github.compare, tips[name], sha) in ("identical", "behind") for name in order),
          f"the commit {sha} isn't on a branch of the repository")
    wrong = _look("strathe-t1", lambda: check_errors(github.check_runs(sha), sha))
    _need(not wrong, "; ".join(wrong))
    return sha


def passed_images(bucket: Bucket, sha: str) -> set:
    """The images that T1 passed on this commit, by its reports (A-103). A build that failed can leave a report that isn't JSON: it passed nothing."""
    prefix, out = f"results/ci/{sha}/", set()
    for item in _look("T1's reports", bucket.list, LEDGER, prefix):
        if re.fullmatch(r"[^/]+/build\.json", item.name[len(prefix):]):
            raw = _look("T1's reports", bucket.get, LEDGER, item.name)
            try:
                report = validate.read_manifest(raw)
            except ValueError:
                continue
            if isinstance(report, dict) and type(report.get("t1_exit")) is int and report["t1_exit"] == 0 and report.get("commit") == sha and isinstance(report.get("image"), str):
                out.add(report["image"])
    return out


def check_image(registry: Registry, image: str, sha: str) -> None:
    wrong = _look("the image", lambda: image_errors(registry.labels(image), sha))
    _need(not wrong, "; ".join(wrong))


# ---------------------------------------------------------------- the two ways to ask for a job

def from_ci(c: Coordinator, sent: dict) -> dict:
    """The definition that the runner sent, if a file of its commit gives exactly this one."""
    _need(isinstance(sent, dict) and isinstance(sent.get("labels"), dict), "the definition: it isn't one")
    image: Any = sent.get("image")                      # it must be one of passed_images()
    sha, job_id = check_commit(c.github, sent.get("git_sha")), sent["labels"].get("job_id")
    for name in _look("the definition", c.github.folder, sha, "jobs"):
        if re.fullmatch(r"[A-Za-z0-9_-]+\.yaml", name):
            text = _look("the definition", c.github.file, sha, f"jobs/{name}")
            try:
                found = fill_in(validate.read_definition(text.decode("utf-8")), sha, image, job_id)
                if limits.encode(found) == limits.encode(sent):         # as text, because in Python 1, 1.0 and True are equal
                    break
            except (ValueError, TypeError, RecursionError):             # another file, such as the price table
                continue
    else:
        raise Refused("the definition: no jobs/NAME.yaml of its commit gives it")
    _need(image in passed_images(c.bucket, sha), "the image: no build.json of the commit names it with t1_exit 0")
    check_image(c.registry, image, sha)
    return found


def _in(document, *path):
    """What is in this field, or None. Nothing is taken for granted about somebody else's document."""
    for key in path:
        document = document.get(key) if isinstance(document, dict) else None
    return document


def _at(build, path) -> str | None:
    found = _in(build, *path) if path else None
    return found if isinstance(found, str) else None


def from_build(c: Coordinator, build_id: str) -> tuple[dict, dict]:
    """(the definition, the approval) of a study. The build says only its ID, and all else comes from Cloud Build, GitHub and T1's reports."""
    s = c.studies
    _need(all(isinstance(x, str) and x for x in (s.trigger_id, s.approver)), "studies: the trigger or the approver's account isn't set")
    _need(s.tag and s.commit, "studies: it isn't known yet where a build names its tag and its commit")
    _need(isinstance(build_id, str) and re.fullmatch(r"[A-Za-z0-9-]{1,64}", build_id), "the build: its ID is malformed")
    b = _look("the build", c.builds.get, build_id)
    _need(_at(b, ("id",)) == build_id, "the build: Cloud Build gave another one")
    _need(_at(b, ("buildTriggerId",)) == s.trigger_id, "the build: the studies trigger didn't start it")
    _need(_at(b, ("status",)) == "WORKING", "the build: it isn't running")
    _need(_at(b, ("approval", "state")) == "APPROVED" == _at(b, ("approval", "result", "decision")), "the build: it isn't approved")
    _need(_at(b, ("approval", "result", "approverAccount")) == s.approver, "the build: another account approved it")
    when = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d{1,9})?Z", _at(b, ("approval", "result", "approvalTime")) or "", re.ASCII)
    if not when:
        raise Refused("the build: its approval has no time")
    tag = TAG.fullmatch(_at(b, s.tag) or "")
    if not tag:
        raise Refused("the build: its tag isn't study-<job_id>")
    sha = check_commit(c.github, _at(b, s.commit))
    images = passed_images(c.bucket, sha)
    _need(len(images) == 1, f"the image: T1 passed {len(images)} images of the commit, and a study needs exactly one")
    image = images.pop()
    check_image(c.registry, image, sha)
    try:
        d = fill_in(validate.read_definition(_look("the definition", c.github.file, sha, f"jobs/{tag[1]}.yaml").decode("utf-8")), sha, image, tag[1])
    except Missing:
        raise Refused(f"the definition: the commit has no jobs/{tag[1]}.yaml") from None
    except (ValueError, RecursionError) as e:
        raise Refused(f"the definition: {e}") from None
    return d, {"approver": s.approver, "time": when[1] + "Z", "build_id": build_id}


# ---------------------------------------------------------------- the definition, its data and its folder

def _codes_of(bucket: Bucket, where: str, name: str, what: str) -> set:
    """The partners' codes in the metadata of a private list or of a merged definition."""
    try:
        codes = json.loads(_look(what, bucket.metadata, where, name).get(CODES, ""))
    except Missing:
        raise Refused(f"{what}: it isn't there") from None
    except ValueError:
        codes = None
    _need(isinstance(codes, list) and all(isinstance(x, str) and re.fullmatch(validate.CODE, x) for x in codes), f"{what}: its metadata doesn't say whose data it names")
    return set(codes)


def merged(c: Coordinator, d: dict) -> dict:
    """With the private list, if the job may have one, and checked in full."""
    private, project = None, c.settings.project
    job_id = d["labels"].get("job_id") if isinstance(d.get("labels"), dict) else None
    _need(isinstance(job_id, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", job_id), "labels.job_id: malformed")     # it names objects
    if project == validate.STUDIES:
        name = f"{validate.LISTS}/{job_id}.json"
        try:
            raw = _look("the private list", c.bucket.get, "strathe-data-partner", name)
        except Missing:
            raw = None
        if raw is not None:
            try:
                private = validate.read_manifest(raw)
            except (ValueError, RecursionError):
                raise Refused("the private list: it isn't JSON") from None          # the error would quote it
            _need(private is not None, "the private list: it is empty")
    whole, wrong = validate.merge(d, private, project)
    _need(not wrong, "; ".join(wrong))
    if private is not None:
        named = {x["registry_code"] for x in private["inputs"]}
        _need(_codes_of(c.bucket, "strathe-data-partner", name, "the private list") == named, "the private list: its metadata names other partners' records than it does")
    return whole


def registry_codes(bucket: Bucket, d: dict) -> list:
    """The partners' records that the job's data come from, also through our own earlier results (A-101)."""
    codes = {x["rights_record"] for x in d["inputs"] if x["rights_record"] and re.fullmatch(validate.CODE, x["rights_record"])}
    for where, job in sorted({(p[2], p[4]) for p in (x["uri"].split("/") for x in d["inputs"]) if p[2] in validate.OWN_RESULTS}):
        earlier = _codes_of(bucket, where, f"results/{job}/definition.json", "an earlier job's definition")
        _need(not earlier or where in validate.RESTRICTED_BUCKETS, "an earlier job's definition: it names a partner's data, and its results are in the open bucket")
        codes |= earlier
    return sorted(codes)


def check_rights(github: GitHub, d: dict, codes: list) -> None:
    """Every record permits storage and processing in the cloud (plan section 2c, "Submission", 4). A source's record says so itself. A
    partner's has no such field: there it rests on the permission for internal testing (A-085). The registry has no field for the region."""
    for record in sorted({x["rights_record"] for x in d["inputs"] if x["rights_record"]} | set(codes)):
        what = f"the data-rights record {record}"
        try:
            r = validate.read_definition(_look(what, github.file, MAIN, f"data_registry/sources/{record}.yaml").decode("utf-8"))
        except Missing:
            raise Refused(f"{what}: there is none") from None
        except (ValueError, RecursionError):
            raise Refused(f"{what}: it can't be read") from None
        _need(isinstance(r, dict) and r.get("source_id") == record, f"{what}: it is another one")
        partner = re.fullmatch(validate.CODE, record) is not None
        _need(r.get("kind") == ("partner_source" if partner else "source"), f"{what}: it is of another kind")
        _need(r.get("state") == "ACTIVE" and r.get("rights_status") in ("CLEARED", "UNRESOLVED"), f"{what}: it is {validate.show(r.get('state'))}, {validate.show(r.get('rights_status'))}")
        allowed = _in(r, "internal_testing", "permitted") is True if partner else _in(r, "permissions", "cloud_storage") == "allowed"
        _need(allowed, f"{what}: it doesn't permit storage and processing in the cloud")


def _create(bucket: Bucket, where: str, name: str, data: bytes, metadata: Mapping[str, str]) -> bool:
    """Once. True if the object is now exactly this one, also if an earlier try made it, whose answer was lost."""
    try:
        bucket.create(where, name, data, metadata)
        return True
    except Exists:
        return bucket.get(where, name) == data and bucket.metadata(where, name) == dict(metadata)


# ---------------------------------------------------------------- one submission

def _known(store: rs.Store, job_id: str) -> tuple[str, dict] | None:
    """(ID, reservation) that this job has now."""
    def read(tx):
        j = tx.get(f"jobs/{job_id}")
        r = j and tx.get(f"reservations/{j['reservation_id']}")
        return (j["reservation_id"], r) if r and r["state"] != rs.RELEASED else None
    return store.run(read)


def spend_record(c: Coordinator, reservation_id: str) -> bool:
    """ledger/spend/<job_id>.json, once Batch has the job. Safe to repeat. False if another one is there."""
    r = c.store.run(lambda tx: tx.get(f"reservations/{reservation_id}"))
    _need(r and r["uid"], "the spend record: Batch has no job of this reservation")
    record = {"job_id": r["job_id"], "reservation_id": reservation_id, "e": r["e"], "w": r["w"], "deadline": r["deadline"], "l_watch_s": r["l_watch_s"],
              "approval": r["approval"], "batch_job_uid": r["uid"]}
    return _create(c.bucket, LEDGER, f"ledger/spend/{r['job_id']}.json", limits.encode(record), {})


def _submit(c: Coordinator, d: dict, approval: dict | None) -> Outcome:
    project = c.settings.project
    d = merged(c, d)
    boundary(d, project)                                # it could never get a token otherwise. It also ties the tier to the project
    _need(project == validate.CI or approval, "approval: a study needs a person's approval")
    codes = registry_codes(c.bucket, d)
    check_rights(c.github, d, codes)
    vcpus = d["parallelism"] * d["machine"]["vcpu"]        # never above task_count: validate.py refuses that
    _need(vcpus <= c.cpu_quota, f"parallelism: {vcpus} vCPUs at once, and the project may use {c.cpu_quota}")

    job_id, data = d["labels"]["job_id"], limits.encode(d)
    where, folder, metadata = results_bucket(d), f"results/{job_id}/", {CODES: json.dumps(codes)}
    known = _look("the reservation", _known, c.store, job_id)
    if known:                                           # this call was made before, or the job_id was used before
        rid, r = known
        _need(r["definition_sha256"] == rs.definition_sha256(d) and r["approval"] == approval, f"job_id {job_id} was used already, by another definition or approval")
        if r["state"] != rs.RESERVED:
            return _record(c, rid, r["state"])
    else:
        there = {x.name for x in _look("the job's folder", c.bucket.list, where, folder)}
        _need(there <= {folder + "definition.json"}, "the job's folder isn't empty")
        _need(not there or _look("the job's folder", c.bucket.get, where, folder + "definition.json") == data, "the job's folder holds another definition")
        answer = rs.reserve(c.store, d, c.prices, c.keep, c.l_watch_s, c.settings, c.clock, approval)
        if answer.reservation_id is None:
            return Outcome(None, None, answer.reasons)
        rid = answer.reservation_id

    def give_back(why):
        state = rs.give_back(c.store, rid, why)         # it stays if a create request was sent: then only Batch can say that there is no job
        return Outcome(None if state == rs.RELEASED else state, None if state == rs.RELEASED else rid, (why,))
    try:
        r = c.store.run(lambda tx: tx.get(f"reservations/{rid}"))
        if r["state"] == rs.RESERVED:                   # first, so that a request that can't be rendered leaves no definition.json behind
            rs._request(d, rid, r, c.settings, c.prices, c.keep)
        if not _create(c.bucket, where, folder + "definition.json", data, metadata):
            return give_back("the job's folder holds another definition")
        state = rs.submit(c.store, c.batch, rid, d, c.settings, c.prices, c.keep, c.clock)
    except Refused as why:
        return give_back(str(why))
    except Exception as e:                              # nothing was refused, so the reservation waits for the next call
        return Outcome(rs.RESERVED, rid, (f"{type(e).__name__}: ask again within the lease",))
    if state == rs.RELEASED:
        return Outcome(None, None, ("Batch refused the job, or the lease was over and there is no job",))
    return _record(c, rid, state)


def _record(c: Coordinator, rid: str, state: str) -> Outcome:
    if state in (rs.RESERVED, rs.RECOVERING):
        return Outcome(state, rid, ("it isn't known yet whether Batch has the job",))
    try:
        return Outcome(state, rid, () if spend_record(c, rid) else ("ledger/spend/ holds another record of this job_id",))
    except Exception as e:                              # the job runs. The timer writes the record later
        return Outcome(state, rid, (f"the spend record isn't written yet ({type(e).__name__})",))


def _asked(c: Coordinator, project: str, checked) -> Outcome:
    try:
        _need(c.settings.project == project, f"the project: this way is {project}'s only")
        return _submit(c, *checked())
    except Refused as why:
        return Outcome(None, None, (str(why),))
    except Missing:                                     # only from a lookup before the reservation
        return Outcome(None, None, ("a lookup: what was just listed isn't there",))


def submit_ci(c: Coordinator, sent: dict) -> Outcome:
    """A job in strathe-ci, asked for by the runner. Safe to repeat."""
    return _asked(c, validate.CI, lambda: (from_ci(c, sent), None))


def submit_study(c: Coordinator, build_id: str) -> Outcome:
    """A job in strathe-studies, asked for by an approved build. Safe to repeat while the build runs."""
    return _asked(c, validate.STUDIES, lambda: from_build(c, build_id))
