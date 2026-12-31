"""One submission, from a definition in Git to one Batch job (plan section 2c, "Submission"; P-0.3; A-055, A-101, A-103), and at the end of
this file what follows the job's end: tick(). Offline: GitHub, the registry, Cloud Build, Cloud Storage, Firestore, Batch, its logs and the
bill are interfaces, and their adapters come with T0-11.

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
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Callable, Iterable, Mapping, Protocol

from jobs.schema import limits, validate
from scripts.cloud_batch_runner import check_errors, fill_in, image_errors
from services.coordinator import cost
from services.coordinator import reservations as rs
from services.coordinator.cost import Prices, Refused, Storage
from services.coordinator.tokens import boundary, results_bucket
from services.task.storage import Exists, Item, Missing, hashes
from services.watchdog.watchdog import accrued

LEDGER = "strathe-results"                              # of both projects: ledger/ and results/ci/ (plan section 2c, "The audit copy")
CODES = "registry-codes"                                # the metadata field that a deletion looks for (A-101, T0-15B)
TAG = re.compile(r"study-([a-z0-9][a-z0-9_-]{0,62})")
SHA = re.compile(r"[0-9a-f]{40}")
INPUTS = validate.load_schema("job.schema.json")["properties"]["inputs"]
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
    """`state` is the reservation's, or None if this call was refused and reserved nothing. RESERVED: not known yet, ask again; without an ID
    if not even that is known."""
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


def lock_sha256(github: GitHub, sha: str) -> str:
    """Of the commit's uv.lock, which the manifest names."""
    try:
        return hashes(_look("uv.lock", github.file, sha, "uv.lock"))["sha256"]
    except Missing:
        raise Refused("uv.lock: the commit has none, so the job could never get a manifest") from None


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
    _need(isinstance(image, str) and image in passed_images(c.bucket, sha), "the image: no build.json of the commit names it with t1_exit 0")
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
        inputs = d["inputs"] if isinstance(d.get("inputs"), list) else []
        coded = any(isinstance(x, dict) and "registry_code" in x for x in inputs)
        name = f"{validate.LISTS}/{job_id}.json"
        try:
            raw = _look("the private list", c.bucket.get, "strathe-data-partner", name)
        except Missing:
            raw = None
        except Refused:                                 # it may not list that bucket, and Google's pages don't say if a missing object is a 403 then
            if coded:
                raise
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


def _earlier(bucket: Bucket, where: str, job: str) -> tuple[list, set]:
    """(the inputs of an earlier job of ours, the partners' codes beside its definition)"""
    what, name = "an earlier job's definition", f"results/{job}/definition.json"
    codes = _codes_of(bucket, where, name, what)
    try:
        inputs = validate.read_manifest(_look(what, bucket.get, where, name))["inputs"]
        wrong = validate.field_errors(inputs, INPUTS, "inputs")
    except (ValueError, RecursionError, KeyError, TypeError):
        wrong = [what]
    _need(not wrong, f"{what}: its inputs can't be read")       # without showing them
    return inputs, codes


def origins(bucket: Bucket, d: dict) -> tuple[list, list]:
    """(the partners' codes, every rights record) that the job's data come from: also through our own earlier results, however many jobs back.
    Every file takes the worst status of what it was built from, and nothing new is built on refused data (plan section 2d). The metadata has
    only partners' codes (A-101), so an open source is found in the earlier jobs' own definitions."""
    records: set = set()
    codes: set = set()
    seen: set = set()
    todo: list = [("", d["inputs"], set())]
    while todo:
        where, inputs, beside = todo.pop()
        found = {x["rights_record"] for x in inputs if x["rights_record"]}
        named = beside | {x for x in found if re.fullmatch(validate.CODE, x)}
        _need(not named or where != "strathe-results", "an earlier job's definition: it names a partner's data, and its results are in the open bucket")
        records |= found
        codes |= named
        for x in inputs:
            _, _, bucket_of_x, *path = x["uri"].split("/")
            if bucket_of_x in validate.OWN_RESULTS:
                _need(len(path) > 2 and path[0] == "results", "an earlier job's definition: an input isn't below the results of a job")
                if (bucket_of_x, path[1]) not in seen:
                    seen.add((bucket_of_x, path[1]))
                    todo.append((bucket_of_x, *_earlier(bucket, bucket_of_x, path[1])))
    return sorted(codes), sorted(records | codes)


PASSED = ("G2", "G3", "G4", "G5", "G6", "G7")            # data_registry/schema.json: `gate` is the last gate passed. A test compares them
COVERS = ("explicit_data", "declared_on_dataset")        # its licence_scope: the ones that cover the data (gate G2, section 2e)
HELD_BY = "2026-12-22"                                   # A-085's day. scripts/registry_check.py has the same one (T0-40)


def check_rights(github: GitHub, records: list) -> None:
    """Every record permits storage and processing in the cloud (plan section 2c, "Submission", 4). A source's record says so itself. If it
    is UNRESOLVED, nobody knows yet, and the permission for internal testing covers the cloud too (A-085); so it does for a partner's record,
    which has no such field. The registry has no field for the region.
    An UNRESOLVED one may be used for internal testing only, so it needs that permission (section 2e). And it has a licence that covers the
    data and passed G2, unless it is UNRESOLVED and we held it already on HELD_BY (P-1.9); a partner's record has no gate and
    no place for evidence, so a licence that it claims proves nothing (review log, 30 Dec 2026). One that says it passed G2 without such a
    licence contradicts itself.
    scripts/registry_check.py decides the same (T0-40), and a test puts every combination through both."""
    for record in records:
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
        testing, cleared = _in(r, "internal_testing", "permitted") is True, r["rights_status"] == "CLEARED"
        cloud = _in(r, "permissions", "cloud_storage")
        allowed = testing if partner else cloud == "allowed" or cloud == "unknown" and testing and not cleared
        _need(allowed, f"{what}: it doesn't permit storage and processing in the cloud")
        _need(testing or cleared, f"{what}: it doesn't permit internal testing")
        licensed = r.get("licence_scope") in COVERS and r.get("gate") in PASSED      # never a partner's
        since = r.get("held_since")
        old = r.get("held") is True and isinstance(since, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", since) and since <= HELD_BY
        _need(licensed or old and not cleared and (partner or r.get("gate") == "G1"), f"{what}: it hasn't passed G2, and isn't one that we held already on {HELD_BY} as UNRESOLVED")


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
    name, data = f"ledger/spend/{r['job_id']}.json", limits.encode(record)
    try:
        c.bucket.create(LEDGER, name, data, {})
        return True
    except Exists:                                      # the coordinator may list this folder and not read it (infra/projects/config.json)
        return any((x.name, x.md5) == (name, hashes(data)["md5"]) for x in c.bucket.list(LEDGER, name))


def _submit(c: Coordinator, d: dict, approval: dict | None) -> Outcome:
    project = c.settings.project
    d = merged(c, d)
    boundary(d, project)                                # it could never get a token otherwise. It also ties the tier to the project
    _need(project == validate.CI or approval, "approval: a study needs a person's approval")
    lock_sha256(c.github, d["git_sha"])
    codes, records = origins(c.bucket, d)
    check_rights(c.github, records)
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
        try:
            answer = rs.reserve(c.store, d, c.prices, c.keep, c.l_watch_s, c.settings, c.clock, approval)
        except Refused:
            raise
        except Exception as e:                          # it may have been saved. Then the next call finds it, or recover() releases it
            return Outcome(rs.RESERVED, None, (f"the reservation: its answer was lost ({type(e).__name__}); ask again",))
        if answer.reservation_id is None:
            return Outcome(None, None, answer.reasons)
        rid = answer.reservation_id

    def give_back(why):
        try:
            state = rs.give_back(c.store, rid, why)     # it stays if a create request was sent: then only Batch can say that there is no job
        except Exception as e:                          # recover() releases it once the lease is over
            return Outcome(rs.RESERVED, rid, (why, f"giving the reservation back failed ({type(e).__name__})"))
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


# ---------------------------------------------------------------- after the end: the timer's call, every 5 minutes (A-103)

LOG, FINALIZATION_LOG = "logs/batch.jsonl", "logs/finalization.jsonl"
BATCH_LOGS = ("batch_task_logs", "batch_agent_logs")    # https://docs.cloud.google.com/batch/docs/analyze-job-using-logs, read 30 Dec 2026
# The bill of a job comes "about a day later" (plan section 2c). Google's page on the export states no time (read 30 Dec 2026). What comes later
# still is found by the daily check.
BILL_WAIT = dt.timedelta(hours=24)
LOG_PATIENCE = dt.timedelta(hours=24)                   # a choice: how long a log export is tried again, and the job's cost isn't known earlier
COMPARE_EVERY = dt.timedelta(hours=12)                  # a choice: the plan says at least daily, so one call that fails isn't yet too late
# Who is billed for a bucket: infra/projects/config.json; a test compares them
BILLED = {"strathe-results": validate.CI, "strathe-checkpoints-ci": validate.CI, "strathe-results-restricted": validate.STUDIES, "strathe-checkpoints": validate.STUDIES}


class Logs(Protocol):
    """Batch's two logs in this project, through our log view."""
    def entries(self, job_uid: str) -> Iterable[dict]: ...      # Google's LogEntry, those with labels.job_uid, by time
    def written(self, job_uid: str) -> int: ...                 # bytes that Google charges for, from its ingestion metric


class Tasks(Protocol):
    """Batch's record of each task."""
    def events(self, name: str, task_count: int) -> list: ...   # its status events for each task in order; [] where there are none
    def attempts(self, job: rs.Job) -> list: ...                # as the watchdog gets them


class Billing(Protocol):
    def read(self) -> tuple[rs.Bill, dt.datetime]: ...          # and until when the newest usage lasted that the export shows


@dataclass(frozen=True)
class Endings:
    c: Coordinator
    logs: Logs
    tasks: Tasks
    billing: Billing
    definitions: dict = field(default_factory=dict)             # by SHA-256, so that a job's definition isn't read at every call


def _z(iso: str | None) -> str | None:
    """Our time as the manifest writes it."""
    return f"{dt.datetime.fromisoformat(iso).astimezone(dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ}" if iso else None


def _saved(c: Coordinator, rid: str) -> tuple[dict, list, dict, dict | None]:
    """(the reservation, its cancellations, its VMs, what close() found)"""
    def read(tx):
        r = tx.get(f"reservations/{rid}")
        found = [tx.get(f"cancellations/{x}") for x in (r["uid"], r["fin_uid"]) if x]
        return r, [x for x in found if x], tx.get(f"vms/{rid}") or {}, tx.get(f"closing/{rid}")
    return c.store.run(read)


def _definition(e: Endings, r: dict) -> tuple[dict, list]:
    """The definition that was reserved, and the codes beside it."""
    sha256 = r["definition_sha256"]
    if sha256 not in e.definitions:
        name = f"results/{r['job_id']}/definition.json"
        for where in ("strathe-results", "strathe-results-restricted")[:1 if e.c.settings.project == validate.CI else 2]:
            try:
                d = validate.read_manifest(e.c.bucket.get(where, name))
            except Missing:
                continue
            _need(rs.definition_sha256(d) == sha256, "definition.json isn't the one that was reserved")
            e.definitions[sha256] = d, sorted(_codes_of(e.c.bucket, where, name, "definition.json"))
            break
        else:
            raise Refused("definition.json isn't there")
    return e.definitions[sha256]


def _folder(c: Coordinator, d: dict) -> dict[str, Item]:
    prefix = f"results/{d['labels']['job_id']}/"
    return {x.name[len(prefix):]: x for x in c.bucket.list(results_bucket(d), prefix)}


def _committed(d: dict, there: Mapping[str, Item]) -> list:
    return [i for i in range(d["task_count"]) if f"tasks/{i}/COMPLETE.json" in there]


def log_file(project: str, uid: str, entries: Iterable[dict], limit: int) -> bytes:
    """One Batch job's log as JSON lines, at most `limit` bytes. The last line says how many entries it holds and whether it was cut."""
    allowed = {f"projects/{project}/logs/{x}": x for x in BATCH_LOGS}

    def end(n, cut):
        return limits.encode({"batch_job_uid": uid, "entries": n, "cut": cut})
    out, room, cut = [], limit - len(end(10**12, False)), False
    for x in entries:
        labels = _in(x, "labels") or {}
        if labels.get("job_uid") != uid or x.get("logName") not in allowed:
            raise rs.Broken("the log view gave an entry of another job or log")
        line = limits.encode({**{k: v for k, v in x.items() if k not in ("logName", "resource", "receiveTimestamp", "insertId")},
                              "log": allowed[x["logName"]], "labels": {k: v for k, v in labels.items() if k != "job_uid"}})
        if cut := len(line) > room:
            break
        room -= len(line)
        out.append(line)
    return b"".join(out) + end(len(out), cut)


def _export(e: Endings, d: dict, there: Mapping[str, Item], path: str, uid: str, limit: int) -> dict:
    """The log's entry for the manifest. It is exported once: what is in the bucket stays, whatever has arrived since."""
    where, name = results_bucket(d), f"results/{d['labels']['job_id']}/{path}"
    if path not in there:
        raw = log_file(e.c.settings.project, uid, e.logs.entries(uid), limit)
        try:
            e.c.bucket.create(where, name, raw, {})
            return {"path": path, **hashes(raw)}
        except Exists:
            pass
    return {"path": path, **hashes(e.c.bucket.get(where, name))}


def _export_or_say(e: Endings, d: dict, there: Mapping[str, Item], path: str, uid: str | None, limit: int) -> dict:
    """As _export(). If it still fails LOG_PATIENCE after it failed first, the record says so instead. That time is kept in the store: counted from
    the job's end, one failure after a day without any call would be enough."""
    if uid is None:
        return {"missing": "Batch never named this job"}
    try:
        return _export(e, d, there, path, uid, limit)
    except Exception as why:
        now = rs._time(e.c.clock)

        def first(tx):
            if known := tx.get(f"unlogged/{uid}"):
                return known["since"]
            tx.set(f"unlogged/{uid}", {"since": now.isoformat()})
            return now.isoformat()
        if now < rs._when(e.c.store.run(first)) + LOG_PATIENCE:
            raise
        return {"missing": f"it couldn't be exported ({type(why).__name__})"}


def _facts(e: Endings, r: dict, d: dict, codes: list, cancelled: list, vms: dict, log: dict, events: list, attempts: list) -> bytes:
    """facts.json, what the bucket can't show the finalization. No definition says yet which class of plan section 2d its files have. So they all
    count as B, which a partner's deletion request always deletes, as the plan has it for what follows the data closely."""
    c, a = e.c, r["approval"]
    terms = cost.worst_case_cost(d, c.prices, c.keep, r["l_watch_s"]).terms
    w_wall = min(cost.money(cost.round_up(cost.money(terms["vms"]) + cost.money(terms["disks"]))), cost.money(r["w"]))      # the prices may have changed since
    spent = accrued(r, attempts, c.prices, rs._when(r["job_gone_at"]), list(vms.values()))
    stop = cancelled[0] if cancelled else None          # of the first job: there is no finalization yet
    return limits.facts_file(d, {
        "project": c.settings.project, "job_definition_sha256": r["definition_sha256"], "uv_lock_sha256": lock_sha256(c.github, d["git_sha"]),
        "approval": a and {"account": a["approver"], "at": a["time"], "build_id": a["build_id"]},
        "cancellation": stop and {"at": _z(stop["asked_at"] or stop["crossed"]), "reason": stop["reason"], "uid": stop["uid"]},
        "logs": [log], "classes": {f: "B" for f in d["outputs"]["files"]}, "registry_codes": codes,
        "cost": {"e_usd": r["e"], "w_usd": r["w"], "w_wall_usd": str(cost.round_up(w_wall)), "deadline": _z(r["deadline"]),
                 "accrued_usd": str(cost.round_up(spent)), "actual_usd": None}}, events)


def _finalize(e: Endings, rid: str, r: dict, cancelled: list, vms: dict) -> str | None:
    """Start the finalization, or say that none will come: then None."""
    c = e.c
    if rs._time(c.clock) >= rs._when(r["deadline"]):
        return "too late for a finalization"            # follow() says when none can start any more
    d, codes = _definition(e, r)
    if not r["fin_requests"]:                           # else its facts are there already
        _need(spend_record(c, rid), "ledger/spend/ holds another record of this job_id")
        there = _folder(c, d)
        if len(_committed(d, there)) < d["task_count"]:
            return None if rs.rule_out_finalization(c.store, rid) else "waits"
        name = rs.job_name(rid)                         # what can fail is asked before anything is written
        events, attempts = e.tasks.events(name, d["task_count"]), e.tasks.attempts(rs.Job(name, r["uid"], r["batch_state"]))
        if "facts.json" not in there:                   # one that is there was made by an earlier call, and it doesn't change
            log = _export(e, d, there, LOG, r["uid"], limits.job_log_bytes(d))
            c.bucket.create(results_bucket(d), f"results/{r['job_id']}/facts.json", _facts(e, r, d, codes, cancelled, vms, log, events, attempts), {})
    return f"finalization: {rs.start_finalization(c.store, c.batch, rid, d, c.settings, c.prices, c.keep, c.clock)}"


def no_manifest(d: dict, r: dict, cancelled: list, committed: list, log: dict, now: dt.datetime) -> bytes:
    """NO_MANIFEST.json (A-101). Never above limits.record_bytes(d): a long reason is cut."""
    done = len(committed) == d["task_count"]
    late = r["fin_ended_at"] is None or rs._when(r["fin_ended_at"]) >= rs._when(r["deadline"])      # without one, follow() waited for the deadline
    if cancelled:
        outcome, reason = "cancelled", cancelled[0]["reason"]
    elif not done:
        outcome, reason = "failed", f"{d['task_count'] - len(committed)} of {d['task_count']} tasks have no committed result; Batch's state of the job: {r['batch_state']}"
    elif late:
        outcome, reason = "out of time", "every task is committed, but no finalization was over before the deadline"
    else:
        outcome, reason = "failed", f"every task is committed, but the finalization made no manifest; Batch's state of it: {r['fin_batch_state']}"
    record = {"job_id": r["job_id"], "definition_sha256": r["definition_sha256"], "outcome": outcome, "reason": reason, "committed": committed,
              "times": {"reserved": _z(r["reserved_at"]), "deadline": _z(r["deadline"]), "ended": _z(r["job_ended_at"]), "gone": _z(r["job_gone_at"]),
                        "finalization_ended": _z(r["fin_ended_at"]), "cancelled": _z((cancelled[0]["asked_at"] or cancelled[0]["crossed"]) if cancelled else None),
                        "written": _z(now.isoformat())},
              "e_usd": r["e"], "w_usd": r["w"], "actual_cost": f"ledger/actual/{r['job_id']}.json", "log": log, "batch_job_uid": r["uid"]}
    keep = min(len(reason), limits.REASON)
    while len(raw := limits.encode({**record, "reason": reason if keep == len(reason) else reason[:keep] + "..."})) > limits.record_bytes(d):
        _need(keep, "NO_MANIFEST.json: too long without its reason")
        keep //= 2
    return raw


def _named(raw: bytes, r: dict) -> list:
    """The UIDs whose cancellation the job's manifest names."""
    m = validate.read_manifest(raw)
    wrong = validate.check_manifest(m, r["job_id"])
    if wrong or m["job_definition_sha256"] != r["definition_sha256"]:
        raise rs.Broken("manifest.json isn't a manifest of this job")
    return [m["cancellation"]["uid"]] if m["cancellation"] else []


def _covers(closing: dict | None, cancelled: list) -> bool:
    return closing is not None and (closing["record"] == "NO_MANIFEST.json" or {x["uid"] for x in cancelled} <= set(closing["named"]))


def close(e: Endings, rid: str, r: dict, cancelled: list) -> str | None:
    """Once everything of the job is gone: its record, its finalization's log, and what its storage costs depend on. Kept in the store, so that
    the bucket isn't listed at every call until the bill comes. None once that is done."""
    if not rs.all_gone(r):
        return "its VMs or disks aren't gone yet"
    c = e.c
    d, _ = _definition(e, r)
    where, folder, there = results_bucket(d), f"results/{r['job_id']}/", _folder(c, d)
    _need(spend_record(c, rid), "ledger/spend/ holds another record of this job_id")
    m, named, record = None, [], "NO_MANIFEST.json"
    if "manifest.json" in there:
        raw = c.bucket.get(where, folder + "manifest.json")
        m, named = validate.read_manifest(raw), _named(raw, r)
    if "NO_MANIFEST.json" in there:
        pass                                            # by an earlier call
    elif m and {x["uid"] for x in cancelled} <= set(named):
        record = "manifest.json"
    else:
        log = _export_or_say(e, d, there, LOG, r["uid"], limits.job_log_bytes(d))
        try:
            c.bucket.create(where, folder + "NO_MANIFEST.json", no_manifest(d, r, cancelled, _committed(d, there), log, rs._time(c.clock)), {})
        except Exists:
            pass
    second = _export_or_say(e, d, there, FINALIZATION_LOG, r["fin_uid"], limits.finalize_log_bytes(d)) if r["fin_requests"] else None
    there = _folder(c, d)
    a, b = (m["requests"][k] if m else d[f"max_{k}"] for k in ("class_a_ops", "class_b_ops"))
    found = {"record": record, "named": named, "finalization_log": second, "bucket": where, "objects": len(there), "bytes": sum(x.size for x in there.values()),
             "folders": limits.folders(d), "checkpoint_bucket": limits.checkpoint_bucket(d["tier"]), "checkpoint_bytes": d["max_checkpoint_bytes"],
             "class_a": a, "class_b": b}
    c.store.run(lambda tx: tx.set(f"closing/{rid}", found))
    return None


def actual_cost(c: Coordinator, r: dict, k: dict, compute: str, logged: int) -> tuple[list, str, str]:
    """(the lines per service, their total, the part that this project's bill shows) (A-062, A-103 e). The VMs and disks are the bill's rows of the
    job. All else is metered, with the terms of W: Google's rows for it don't name a job. The checkpoints count as the job's limit, because the
    coordinator may not list their bucket, and so do the requests of a job without a manifest. The requests go to several projects' buckets, so none
    of them counts as this project's: the daily check then charges them once more, which is the safe side."""
    p, gib = c.prices, cost.GIB
    size, stored = Fraction(k["bytes"], gib), BILLED[k["bucket"]]
    requests = Fraction(k["class_a"], 1000) * p.of("class_a") + Fraction(k["class_b"] + k["objects"], 1000) * p.of("class_b")       # one read of each object by the export
    copy = cost.archive_copy(k["bytes"], k["objects"], k["folders"], p)
    lines: list[tuple[str, Fraction, str | None]] = [
        ("VMs and disks", cost.money(compute, "the bill's rows of the job"), c.settings.project),
        ("logging", Fraction(logged, gib) * p.of("logging"), c.settings.project),
        ("results storage", cost._gib_months(k["bytes"], c.keep.results_days) * p.of("storage"), stored),
        ("export", size * p.of("egress"), stored),
        ("checkpoint storage", cost._gib_months(k["checkpoint_bytes"], cost.CHECKPOINT_DAYS + c.keep.checkpoint_soft_delete_days) * p.of("storage"), BILLED[k["checkpoint_bucket"]]),
        ("storage requests", requests, None),
        ("archive copy", sum(copy.values(), Fraction(0)), "strathe-store")]
    total = sum((x for _, x, _ in lines), Fraction(0))
    here = sum((x for _, x, who in lines if who == c.settings.project), Fraction(0))
    return ([{"service": name, "usd": str(cost.round_up(x, 6)), "billed_to": who} for name, x, who in lines], str(cost.round_up(total)),
            str(min(cost.round_up(here), cost.round_up(total))))


def _reconcile(c: Coordinator, rid: str, k: dict, raw: bytes) -> str:
    """Close the reservation with what is in ledger/actual/. It can't change there, so an earlier call's numbers count."""
    x = validate.read_manifest(raw)
    if x.get("reservation_id") != rid:
        raise rs.Broken("ledger/actual/ holds another reservation's cost")
    above = rs.reconcile(c.store, rid, x["total_usd"], k["record"], tuple(k["named"]), x["in_project_usd"], rs._when(x["bill_read_at"]), settled=True)
    return f"closed with ${x['total_usd']}" + (f", above its W of ${x['w_usd']}: the bound is wrong" if above else "")


def _settle(e: Endings, rid: str, bill: rs.Bill, newest: dt.datetime) -> str:
    c = e.c
    r, _, vms, k = _saved(c, rid)
    if newest < rs._when(r["fin_gone_at"] or r["job_gone_at"]):
        return "the bill doesn't show the job's end yet"
    compute = bill.jobs.get(r["job_id"], "0.00")
    if vms and cost.money(compute) == 0:
        raise rs.Broken("the job had VMs, and the bill shows no cost of them")
    assert k is not None
    logged = sum(e.logs.written(x) for x in (r["uid"], r["fin_uid"]) if x)
    lines, total, here = actual_cost(c, r, k, compute, logged)
    raw = limits.encode({"job_id": r["job_id"], "reservation_id": rid, "services": lines, "total_usd": total, "in_project_usd": here, "w_usd": r["w"],
                         "bill_read_at": bill.read_at.isoformat(), "record": k["record"], "finalization_log": k["finalization_log"]})
    name = f"ledger/actual/{r['job_id']}.json"
    try:
        c.bucket.create(LEDGER, name, raw, {})
    except Exists:                                      # another call was faster
        raw = c.bucket.get(LEDGER, name)
    return _reconcile(c, rid, k, raw)


def _follow_up(e: Endings, rid: str) -> str | None:
    """The next steps of one reservation, or None if only its cost is missing."""
    r, cancelled, vms, closing = _saved(e.c, rid)
    if r["state"] == rs.SUBMITTED:
        if r["job_gone_at"] is None or r["fin_uid"]:
            return "running"
        if answer := _finalize(e, rid, r, cancelled, vms):
            return answer
        r, cancelled, vms, closing = _saved(e.c, rid)
    if r["state"] != rs.ENDED:
        return r["state"]
    if not _covers(closing, cancelled) and (answer := close(e, rid, r, cancelled)):
        return answer
    if rs._time(e.c.clock) < rs._when(r["fin_gone_at"] or r["job_gone_at"]) + BILL_WAIT:
        return "waits for the bill"
    return None


def _try(act: Callable[[], str | None]) -> str | None:
    """What came of it. A step that fails is tried again by the next call, and keeps nothing else waiting."""
    try:
        return act()
    except rs.Contention:
        return "busy"
    except (rs.Broken, rs.OldBill, Refused) as why:
        return f"failed: {why}"
    except Exception as why:                            # its text could name an address
        return f"failed: {type(why).__name__}"


def _old_cost(c: Coordinator, rid: str) -> str | None:
    """Close it with the cost that an earlier call has saved, if one has."""
    r, _, _, k = _saved(c, rid)
    try:
        raw = c.bucket.get(LEDGER, f"ledger/actual/{r['job_id']}.json")
    except Missing:
        return None
    assert k is not None
    return _reconcile(c, rid, k, raw)


def tick(e: Endings) -> dict:
    """One call by the timer: {job_id: what came of it, "bill": the project-level check}. It takes no input, and each step can be repeated.
    Every reservation is read at each call. With 100 jobs that is 28,800 documents a day.

    The bill is read when a job waits for it, or when the last check is too old. The check comes first and then each job's cost, both by the same
    bill, so what the check took off for a job is what its cost holds."""
    c, waiting = e.c, {}
    out: dict[str, str | None] = {}
    for path, r in sorted(c.store.run(lambda tx: tx.list("reservations")).items()):
        if r["state"] in (rs.SUBMITTED, rs.ENDED):
            rid = path.split("/", 1)[1]
            answer = _try(lambda: _follow_up(e, rid) or _old_cost(c, rid))
            if answer is None:
                waiting[rid] = r["job_id"]
            else:
                out[r["job_id"]] = answer
    last = c.store.run(lambda tx: rs._budget(tx))["bill_read_at"]
    if not waiting and last and rs._time(c.clock) < rs._when(last) + COMPARE_EVERY:
        return out

    def check():
        bill, newest = e.billing.read()
        remainder, look = rs.compare(c.store, bill, c.settings)
        seen.append((bill, newest))
        return f"${remainder} belongs to no job" + (": a person must look at it" if look else "")
    seen: list = []
    out["bill"] = _try(check)
    for rid, job_id in waiting.items():
        out[job_id] = _try(lambda: _settle(e, rid, *seen[0])) if seen else "waits for the bill"
    return out
