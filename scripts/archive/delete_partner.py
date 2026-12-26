#!/usr/bin/env python3
"""T0-15A: delete one partner's data on request (plan section 2d, A-072, A-084).

    python scripts/archive/delete_partner.py REQUEST.json --approval APPROVAL.json --manifests DIR --folder mac=DIR [--folder pc=DIR]

This is a dry run: it finds and counts, and changes nothing. Nothing at all happens without an approved request. `--execute` is
refused here: the parts that reach the real buckets, drive, keys and coordinator are written and rehearsed in T0-15. What is complete
is the procedure itself, execute(), which works on any Place and Jobs; so far only on the fakes and folders in tests/delete_partner.

The procedure, in the plan's order:
  1. The request, and an approval that names the request file's SHA-256, so a request changed after approval is refused.
  2. Stop use: the registry must already say WITHDRAWN for every record of the partner; running jobs that use the data are cancelled.
  3. The tombstone, data_registry/deletions/<request_id>.yaml, before any deletion. An object whose SHA-256 is known is in the
     tombstone on disk before it is deleted. Then the claims in the ledger become EVIDENCE_WITHDRAWN.
  4. The cloud buckets.   5. The archive drive, then the cloud copy: the partner's key first, then what is left.
  6. The Mac, the PC, and the custodian if data were sealed.
  7. Every place is scanned again. Only if all are clean in that one pass is the request CLOSED; otherwise it is DELETION_PENDING.
The order is strict: a place that isn't cleared (an unplugged drive) holds up the ones after it. Running again carries on.

How things are found: from the dataset's hashes, forward through the job manifests (inputs to outputs) and the coordinator's list of
jobs that used it; then by a scan of every place for those hashes, for the partner's own volume or prefix, and for the folders of
those jobs, which also hold logs, checkpoints and unfinished attempts (and the job's own manifest, which names its inputs).

Classes (section 2d): A, the data, and B, outputs that contain or follow them, are always deleted. C, what was learned, is kept or
deleted as the agreement says. An object that is A or B anywhere is deleted, even if a manifest elsewhere calls it C. A job that used
only a kept C keeps its files, because no partner data went into it; its claims are still withdrawn.

REQUEST.json is private, because it says who asked. It is refused inside a Git tree. Its fields:
  request_id, partner (partner_a), source_ids (every registry record of that partner), requested_by, requested_on, reason_category,
  class_c (keep or delete, as in the agreement and the registry), hashes_may_be_kept, sealed_data (true or false),
  objects: [{sha256, md5 if known}], every raw, converted and sealed file of the partner
  optional: deadline_days (30 if the agreement names none); classes: {sha256: "A", "B" or "C"} for outputs whose manifest gives no class;
  not_partner_data: [sha256] for other inputs of jobs that used the partner's records
APPROVAL.json: request_id, request_sha256, approved_by, approved_on.

What it can't do:
  - One dataset out of several from a partner. The plan gives each partner one volume and one key, so this is all of them or a refusal.
  - See a copy that was changed, cut, compressed or packed in an archive and that no manifest mentions: its hash is different.
  - Tell a common file, such as a licence text, from the partner's own: every copy of anything in `objects`, or in the partner's own
    volume, is deleted wherever it is. Read the list first (--list).
  - Know that an approval is genuine: it is a file. The real gate is that only the owner can enable sa-deletion.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DEADLINE_DAYS = 30                      # plan section 2d, step 1
REASONS = {"partner_request", "agreement_ended", "rights_refused", "data_reappeared"}
# Every place the plan names (sections 2c and 2d). A request can't close until each one has been scanned and is clean.
REQUIRED_PLACES = {
    "strathe-data-open": "cloud", "strathe-data-partner": "cloud", "strathe-results": "cloud", "strathe-results-restricted": "cloud",
    "strathe-checkpoints": "cloud", "strathe-sealed": "cloud",
    "archive-drive": "drive", "strathe-archive-open": "cloud_copy", "strathe-archive-restricted": "cloud_copy",
    "mac": "machine", "pc": "machine"}
CUSTODIAN = {"custodian": "custodian"}          # also required when data were sealed
ORDER = ["cloud", "drive", "cloud_copy", "machine", "custodian"]

SHA = re.compile(r"[0-9a-f]{64}")
MD5 = re.compile(r"[0-9a-f]{32}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
REQUEST_ID = re.compile(r"del_[0-9]{8}_[0-9]{2}")    # a date and a number, so that it can't hold a name
PARTNER = re.compile(r"partner_[a-z]")
SOURCE_ID = re.compile(r"partner_[a-z]_[a-z0-9]+")
JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
CLAIM_ID = re.compile(r"[A-Z]+-[0-9]+(\.[0-9]+)?[a-z]?")
PLACE_NAME = re.compile(r"[a-z][a-z0-9-]*")
OBJECT_ID = re.compile(r"obj_[0-9]{6}")
# An empty file holds no data, and its hash is everyone's: matching on it would delete every empty file on the Mac
EMPTY = hashlib.sha256(b"").hexdigest()


class Refused(Exception):
    """A check failed. The message never holds a path or a name."""


class Unavailable(Exception):
    """A place, or the coordinator, can't be reached or fully read."""


class PlaceError(Exception):
    """A place refused an operation, for example because of a retention policy."""


# ---------------------------------------------------------------- what the real adapters must provide (T0-15)


@dataclass(frozen=True)
class Item:
    """One stored copy: a live object, a hidden version, a soft-deleted object, a file, or a file inside a snapshot."""
    key: str
    sha256: str | None = None
    md5: str | None = None                      # hex. Cloud Storage lists MD5, never SHA-256
    owner: str | None = None                    # whose volume or prefix it sits in: 'partner_a', or another archive group
    version: str = "live"


class Place:
    """Somewhere copies can be. `name` and `kind` as in REQUIRED_PLACES."""
    name = kind = ""

    def scan(self) -> list[Item]:
        """EVERY copy, hidden versions, soft-deleted objects and snapshots included. Raises Unavailable if it can't see them all:
        an empty list means 'nothing is here'. Encrypted copies have an owner and no hash."""
        raise NotImplementedError

    def delete(self, item: Item) -> None:
        """Deletes exactly that copy."""
        raise NotImplementedError

    def has_key(self, partner: str) -> bool:
        """Does the partner's own encrypted volume, or its key, still exist?"""
        return False

    def destroy_key(self, partner: str) -> None:
        raise NotImplementedError


class Jobs:
    """The coordinator's records."""

    def using(self, source_ids: set, hashes: set) -> dict:
        """{job_id: is it running} for every job, finished or not, that ever named one of these records or inputs."""
        raise NotImplementedError

    def cancel(self, job_id: str) -> None:
        raise NotImplementedError


class FolderPlace(Place):
    """A folder on the Mac or the PC. Links aren't followed; a file that can't be read makes the whole place Unavailable."""

    def __init__(self, name, root):
        self.name, self.kind, self.root = name, "machine", Path(root)

    def scan(self):
        def fail(error):
            raise Unavailable(self.name) from error
        if not self.root.is_dir():
            raise Unavailable(self.name)
        out = []
        for folder, _, files in os.walk(self.root, onerror=fail):
            for f in sorted(files):
                path = Path(folder, f)
                if path.is_symlink():
                    continue
                try:
                    out.append(Item(path.relative_to(self.root).as_posix(), sha256=sha256_file(path)))
                except OSError as e:
                    fail(e)
        return out

    def delete(self, item):
        path = self.root / item.key
        if path.is_symlink() or sha256_file(path) != item.sha256:
            raise PlaceError(self.name)         # changed since the scan: not the copy we were told to delete
        path.unlink()


# ---------------------------------------------------------------- small helpers


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _unique(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise Refused("a key appears twice")
    return out


def _json(raw, what):
    try:
        value = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise Refused(f"{what} isn't readable JSON") from None
    if not isinstance(value, dict):
        raise Refused(f"{what} isn't a JSON object")
    return value


def _is(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _date(value, what):
    if _is(DATE, value):
        try:
            return datetime.date.fromisoformat(value)
        except ValueError:
            pass
    raise Refused(f"{what} isn't a date (YYYY-MM-DD)")


def _need(ok, message):
    if not ok:
        raise Refused(message)


def _fields(value, required, optional, what):
    _need(isinstance(value, dict) and required <= set(value) <= required | optional,
          f"{what} must have exactly the fields {', '.join(sorted(required))}"
          + (f", and may have {', '.join(sorted(optional))}" if optional else ""))


def write_atomic(path, data: bytes):
    """Written to the disk itself, then moved into place in one step, then read back."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    if path.read_bytes() != data:
        raise OSError(f"{path.name} didn't read back as written")


# ---------------------------------------------------------------- step 1: the request


@dataclass
class Request:
    request_id: str
    partner: str
    source_ids: set
    requested_by: str
    requested_on: datetime.date
    approved_on: datetime.date
    due: datetime.date
    reason_category: str
    class_c: str
    hashes_may_be_kept: bool
    sealed_data: bool
    objects: dict                               # sha256 -> md5 or None
    classes: dict
    not_partner_data: set


def in_git(path):
    return any((p / ".git").exists() for p in Path(path).resolve().parents)


def load_request(request_path, approval_path, today):
    for path in (request_path, approval_path):
        _need(Path(path).is_file(), "no approved request: the request and its approval must both exist")
        _need(not in_git(path), "the request and its approval are private: keep them outside any Git tree")
    raw = Path(request_path).read_bytes()
    r = _json(raw, "the request")
    _fields(r, {"request_id", "partner", "source_ids", "requested_by", "requested_on", "reason_category", "class_c",
                "hashes_may_be_kept", "sealed_data", "objects"}, {"deadline_days", "classes", "not_partner_data"}, "the request")
    _need(_is(REQUEST_ID, r["request_id"]), "request_id must look like del_20270131_01")
    _need(_is(PARTNER, r["partner"]), "partner must look like partner_a")
    ids = r["source_ids"]
    _need(isinstance(ids, list) and ids and all(_is(SOURCE_ID, s) and s.startswith(r["partner"] + "_") for s in ids),
          "source_ids must list the partner's registry records")
    _need(isinstance(r["requested_by"], str) and r["requested_by"].strip(), "requested_by is blank")
    _need(r["reason_category"] in sorted(REASONS), f"reason_category must be one of {', '.join(sorted(REASONS))}")
    _need(r["class_c"] in ["keep", "delete"], "class_c must be keep or delete, as the agreement says")
    for k in ("hashes_may_be_kept", "sealed_data"):
        _need(isinstance(r[k], bool), f"{k} must be true or false")
    days = r.get("deadline_days", DEFAULT_DEADLINE_DAYS)
    _need(type(days) is int and 0 <= days <= 3650, "deadline_days must be a whole number from 0 to 3650")

    objects = {}
    _need(isinstance(r["objects"], list) and r["objects"], "objects must list the partner's files")
    for o in r["objects"]:
        _fields(o, {"sha256"}, {"md5"}, "each object")
        _need(_is(SHA, o["sha256"]) and o["sha256"] not in objects, "each object needs its own lowercase SHA-256")
        _need("md5" not in o or _is(MD5, o["md5"]), "an md5 must be 32 lowercase hex digits")
        objects[o["sha256"]] = o.get("md5")
    objects.pop(EMPTY, None)
    _need(objects, "objects lists only empty files")
    classes, other = r.get("classes", {}), r.get("not_partner_data", [])
    _need(isinstance(classes, dict) and all(_is(SHA, k) and v in ["A", "B", "C"] for k, v in classes.items()),
          "classes must map a SHA-256 to A, B or C")
    _need(isinstance(other, list) and all(_is(SHA, h) for h in other), "not_partner_data must list SHA-256 values")
    _need(not set(objects) & (set(other) | set(classes)), "a file of the partner is also listed as something else")

    a = _json(Path(approval_path).read_bytes(), "the approval")
    _fields(a, {"request_id", "request_sha256", "approved_by", "approved_on"}, set(), "the approval")
    digest = hashlib.sha256(raw).hexdigest()
    _need(a["request_id"] == r["request_id"] and a["request_sha256"] == digest,
          f"the approval isn't for this request (whose SHA-256 is {digest})")
    _need(isinstance(a["approved_by"], str) and a["approved_by"].strip(), "approved_by is blank")
    asked, approved = _date(r["requested_on"], "requested_on"), _date(a["approved_on"], "approved_on")
    _need(asked <= approved <= today, "the dates must be in order: requested, approved, today")
    return Request(r["request_id"], r["partner"], set(ids), r["requested_by"], asked, approved, asked + datetime.timedelta(days=days),
                   r["reason_category"], r["class_c"], r["hashes_may_be_kept"], r["sealed_data"], objects, dict(classes), set(other))


def check_registry(request, folder, withdrawn):
    """The request covers every record of the partner, with the class C treatment they give; and, to execute, all are WITHDRAWN."""
    records = {}
    for p in sorted(Path(folder, "sources").glob(f"{request.partner}_*.yaml")):
        try:
            records[p.stem] = yaml.safe_load(p.read_text(encoding="utf-8"))
        except (yaml.YAMLError, ValueError, OSError):
            raise Refused("a registry record of this partner can't be read") from None
        _need(isinstance(records[p.stem], dict) and records[p.stem].get("source_id") == p.stem, "a registry record is malformed")
    _need(set(records) == request.source_ids, "source_ids must be exactly the partner's records in the registry: one volume and one "
          "key hold all of a partner's data, so part of them can't be deleted alone")
    for r in records.values():
        _need(r.get("fitted_models_on_withdrawal") == request.class_c, "class_c differs from fitted_models_on_withdrawal in the registry")
        _need(not withdrawn or r.get("state") == "WITHDRAWN", "mark every record of the partner WITHDRAWN first (step 2)")


# ---------------------------------------------------------------- finding: forward through the manifests


@dataclass
class Manifest:
    job_id: str
    source_ids: set
    inputs: set
    outputs: dict                               # sha256 -> (set of classes, None for one not given; md5 or None)


def parse_manifest(m):
    """The parts of a job manifest (plan section 2c) that deletion needs. Its schema isn't fixed yet; the names used here are
    job_id, data_rights_record_ids, inputs [{sha256}], outputs and logs [{sha256, optional class and md5}]."""
    _need(isinstance(m, dict) and _is(JOB_ID, m.get("job_id")), "a job manifest has no usable job_id")
    for k in ("data_rights_record_ids", "inputs", "outputs", "logs"):
        _need(isinstance(m.get(k), list), f"a job manifest has no list of {k}")
    _need(all(isinstance(s, str) for s in m["data_rights_record_ids"]), "a job manifest has a bad data-rights record ID")
    for x in m["inputs"] + m["outputs"] + m["logs"]:
        _need(isinstance(x, dict) and _is(SHA, x.get("sha256")) and x.get("class") in (None, "A", "B", "C")
              and (x.get("md5") is None or _is(MD5, x["md5"])), "a job manifest has a bad file entry")
    outputs = {}
    for x, default in [(x, None) for x in m["outputs"]] + [(x, "B") for x in m["logs"]]:
        classes, md5 = outputs.get(x["sha256"], (set(), None))
        outputs[x["sha256"]] = (classes | {x.get("class") or default}, md5 or x.get("md5"))
    outputs.pop(EMPTY, None)
    return Manifest(m["job_id"], set(m["data_rights_record_ids"]), {x["sha256"] for x in m["inputs"]} - {EMPTY}, outputs)


@dataclass
class Found:
    delete: dict = field(default_factory=dict)  # sha256 -> [class, md5 or None]
    keep: dict = field(default_factory=dict)    # sha256 -> md5 or None
    jobs: set = field(default_factory=set)      # jobs that partner data went into
    unclassified: set = field(default_factory=set)
    unexplained: set = field(default_factory=set)
    downstream: set = field(default_factory=set)    # jobs and files that rest on a kept C only: their claims are withdrawn too

    def data(self):
        return set(self.delete) | self.unclassified


def _sort(request, manifests, jobs):
    """Every file made by these jobs, by what happens to it."""
    found = Found(jobs=set(jobs), delete={h: ["A", md5] for h, md5 in request.objects.items()})
    classes, md5s = {}, {}
    for m in manifests:
        if m.job_id in jobs:
            for h, (cls, md5) in m.outputs.items():
                classes[h] = classes.get(h, set()) | cls
                md5s[h] = md5 or md5s.get(h)
    for h, cls in request.classes.items():
        classes[h] = classes.get(h, set()) - {None} | {cls}
    for h, cls in classes.items():
        md5 = md5s.get(h)
        if h in found.delete:
            found.delete[h][1] = found.delete[h][1] or md5
        elif cls & {"A", "B"}:
            found.delete[h] = [min(cls & {"A", "B"}), md5]
        elif None in cls:
            found.unclassified.add(h)
        elif request.class_c == "delete":
            found.delete[h] = ["C", md5]
        else:
            found.keep[h] = md5
    return found


def trace(request, manifests, named=(), known=()):
    """Everything built from the partner's data, through any number of jobs. `named`: jobs the coordinator lists. `known`: jobs an
    earlier run of this request found."""
    by_id = {m.job_id: m for m in manifests}
    _need(len(by_id) == len(manifests), "two job manifests have the same job_id")
    produced = {h for m in manifests for h in m.outputs}

    def names_partner(m):
        return bool(m.source_ids & request.source_ids)
    # A manifest that names the partner's records decides for itself below. Any other job the coordinator lists used the data.
    jobs = set(known) | {j for j in named if j not in by_id or not names_partner(by_id[j])}
    while True:
        found = _sort(request, manifests, jobs)
        data = found.data()
        # A job that names the partner but read only other jobs' outputs, none of them partner data, used at most a kept C
        new = {m.job_id for m in manifests if m.inputs & data or names_partner(m) and not (
            m.inputs & produced and m.inputs <= produced | request.not_partner_data)} - jobs
        if not new:
            break
        jobs |= new
    # An input nobody has explained: perhaps a partner file missing from the request
    for m in manifests:
        if m.job_id in jobs and names_partner(m):
            found.unexplained |= m.inputs - data - produced - request.not_partner_data
    reached = data | set(found.keep)
    while True:
        new = [m for m in manifests if m.inputs & reached and m.job_id not in jobs | found.downstream]
        if not new:
            return found
        for m in new:
            found.downstream |= {m.job_id} | set(m.outputs)
            reached |= set(m.outputs)


# ---------------------------------------------------------------- finding: the scan of one place


@dataclass
class Selection:
    targets: list = field(default_factory=list)
    kept_inside: list = field(default_factory=list)     # class C to keep, or what may be, inside the partner's own volume or prefix
    unidentified: list = field(default_factory=list)    # can't be told apart from the partner's data


def _in_job_folder(key, jobs, cloud):
    parts = key.split("/")
    return any(p in jobs and (parts[i - 1] in ("results", "checkpoints") if i else cloud) for i, p in enumerate(parts[:-1]))


def select(items, partner, found, cloud):
    out = Selection()
    by_md5 = {md5: h for h, md5 in [(h, m) for h, (_, m) in found.delete.items()] + list(found.keep.items()) if md5}
    keep_blind = any(md5 is None for md5 in found.keep.values())
    delete_blind = any(md5 is None for _, md5 in found.delete.values())
    for it in items:
        h = it.sha256 or by_md5.get(it.md5)
        if h in found.delete:
            out.targets.append(it)
        elif it.owner == partner:
            maybe_kept = h in found.keep or (h is None and it.md5 and keep_blind)
            (out.kept_inside if maybe_kept else out.targets).append(it)
        elif h in found.keep:
            continue
        elif _in_job_folder(it.key, found.jobs, cloud):
            maybe_kept = h is None and found.keep and (it.md5 is None or keep_blind)
            (out.unidentified if maybe_kept else out.targets).append(it)
        elif h is None and it.owner is None and (it.md5 is None or delete_blind):
            out.unidentified.append(it)
    return out


# ---------------------------------------------------------------- the tombstone


_TOMBSTONE = {
    "request_id": REQUEST_ID, "status": re.compile("DELETION_PENDING|CLOSED"), "requested_on": DATE, "approved_on": DATE, "due": DATE,
    "closed_on": DATE, "reason_category": re.compile("|".join(sorted(REASONS))), "class_c": re.compile("keep|delete"),
    "datasets": [SOURCE_ID], "jobs": [JOB_ID], "claims": [CLAIM_ID], "reappeared_on": [DATE],
    "objects": [{"id": OBJECT_ID, "sha256": SHA, "md5": MD5, "class": re.compile("[ABC]")}],
    "kept": [{"id": OBJECT_ID, "sha256": SHA, "md5": MD5}],
    "locations": [{"place": PLACE_NAME, "status": re.compile("cleared|pending"), "cleared_on": DATE,
                   "reason": re.compile("waiting|unavailable|error|remains|key_remains|unidentified|kept_class_c_inside")}]}
_ALWAYS = {"request_id", "status", "requested_on", "approved_on", "due", "claims", "objects", "hashes_withheld"}


def check_tombstone(t):
    """Only IDs, hashes, dates and fixed words fit, so no data value, name or free text can get in."""
    def bad(value, rule):
        if isinstance(rule, list):
            return not isinstance(value, list) or any(bad(v, rule[0]) for v in value)
        if isinstance(rule, dict):
            return not isinstance(value, dict) or not set(value) <= set(rule) or any(bad(v, rule[k]) for k, v in value.items())
        return not _is(rule, value)
    _need(isinstance(t, dict) and _ALWAYS <= set(t) <= set(_TOMBSTONE) | {"hashes_withheld"}
          and isinstance(t["hashes_withheld"], bool)
          and not any(bad(v, _TOMBSTONE[k]) for k, v in t.items() if k != "hashes_withheld")
          and all({"id", "sha256"} <= set(o) for o in t["objects"] + t.get("kept", [])), "a tombstone is malformed")
    return t


def read_tombstones(folder):
    """{request_id: tombstone}. One that can't be read is an error, never skipped."""
    out = {}
    for p in sorted(Path(folder).glob("*")) if Path(folder).is_dir() else []:
        if p.name == ".gitkeep" or p.name.endswith(".yaml.tmp"):    # .tmp: a write cut short before it took effect
            continue
        _need(p.suffix == ".yaml", "the deletions folder holds something that isn't a tombstone")
        try:
            t = check_tombstone(yaml.safe_load(p.read_text(encoding="utf-8")))
        except (yaml.YAMLError, ValueError, OSError):
            raise Refused("a tombstone can't be read") from None
        _need(t["request_id"] == p.stem, "a tombstone isn't named after its request")
        out[p.stem] = t
    return out


def merge_objects(t, found):
    """Adds what was found; an entry keeps its ID, and nothing is ever taken out. Deleting wins over keeping."""
    entries = {o["sha256"]: o for o in t["kept"] + t["objects"]}
    for h in sorted((set(found.delete) | set(found.keep)) - set(entries)):
        entries[h] = {"id": f"obj_{len(entries) + 1:06d}", "sha256": h}
    for h, (cls, md5) in found.delete.items():
        entries[h] |= {"class": cls} | ({"md5": md5} if md5 else {})
    for h, md5 in found.keep.items():
        entries[h] |= {"md5": md5} if md5 else {}
    t["objects"] = [e for h, e in entries.items() if h in found.delete]
    t["kept"] = [e for h, e in entries.items() if h not in found.delete]


# ---------------------------------------------------------------- section 5: claims and bundles


_CLAIM = re.compile(r"^### +(\S+).*?(?=^#{1,3} |\Z)", re.M | re.S)
_STATUS = re.compile(r"(\*\*Status:\*\* +)`[A-Z_]+`(?: \(tombstone `[^`]*`\))?")


def dependent_claims(ledger, found):
    """The claims that cite one of these jobs or files, by job ID or full SHA-256."""
    cites = re.compile(r"(?<![A-Za-z0-9_-])(?:%s)(?![A-Za-z0-9_-])" % "|".join(
        re.escape(x) for x in sorted(found.jobs | found.downstream | found.data() | set(found.keep))), re.I)
    out, rest = [], ledger
    for m in _CLAIM.finditer(ledger):
        rest = rest.replace(m.group(0), "", 1)
        if cites.search(m.group(0)):
            _need(CLAIM_ID.fullmatch(m.group(1)) and len(_STATUS.findall(m.group(0))) == 1, "a dependent claim has no single ID and status")
            out.append(m.group(1))
    _need(not cites.search(rest), "the ledger cites the partner's evidence outside a claim")
    return out


def withdraw_claims(ledger, claims, request_id):
    def mark(m):
        if m.group(1) not in claims:
            return m.group(0)
        return _STATUS.sub(lambda s: f"{s.group(1)}`EVIDENCE_WITHDRAWN` (tombstone `{request_id}`)", m.group(0))
    return _CLAIM.sub(mark, ledger)


def withdraw_bundle(bundle, claims, class_c, built_from_partner):
    """(the bundle's new record, who must be told). The bundle schema isn't fixed yet; the names used here are validation_status,
    validation_evidence [claims], capabilities [{status, evidence [claims], limitations}] (plan section 3) and recipients."""
    out, claims = json.loads(json.dumps(bundle)), set(claims)
    if built_from_partner and class_c == "delete":
        return out | {"withdrawn": True, "validation_status": "VALIDATION_PENDING",
                      "capabilities": [c | {"status": False} for c in out["capabilities"]]}, list(bundle["recipients"])
    if claims & set(out["validation_evidence"]):
        out["validation_status"] = "VALIDATION_PENDING"
    for c in out["capabilities"]:
        if claims & set(c["evidence"]):
            c["status"] = False
            c["limitations"] = c.get("limitations", []) + ["evidence_withdrawn"]
    return out, []


# ---------------------------------------------------------------- the procedure


@dataclass
class World:
    places: list
    jobs: Jobs
    manifests: list                             # raw job manifests
    registry: Path                              # data_registry/
    ledger: Path

    @property
    def deletions(self):
        return Path(self.registry, "deletions")


def find(request, world):
    """Follows the manifests and the coordinator's records until nothing new turns up. Returns (Found, {job: is it running})."""
    manifests = [parse_manifest(m) for m in world.manifests]
    tombstones = read_tombstones(world.deletions)
    old = tombstones.get(request.request_id)
    known = old.get("jobs", []) if old else []
    found, named = trace(request, manifests, known=known), set()
    while True:
        running = world.jobs.using(set(request.source_ids), found.data())
        _need(all(_is(JOB_ID, j) for j in running), "the coordinator gave an unusable job ID")
        if set(running) <= named:
            break
        named |= set(running)
        found = trace(request, manifests, named, known)
    running = {j: on for j, on in running.items() if j in found.jobs}
    # What an earlier run recorded still counts: the manifests it came from may be gone by now
    for o in old["objects"] if old else []:
        found.delete.setdefault(o["sha256"], [o.get("class", "B"), o.get("md5")])
    if request.class_c == "keep":
        for t in tombstones.values():           # kept by an earlier request of the same partner, if there was one
            for o in t.get("kept", []) if set(t.get("datasets", [])) & request.source_ids else []:
                found.keep.setdefault(o["sha256"], o.get("md5"))
    found.keep = {h: m for h, m in found.keep.items() if h not in found.delete}
    found.unclassified -= set(found.delete) | set(found.keep)
    return found, running


def look(place, request, found):
    return select(place.scan(), request.partner, found, place.kind == "cloud")


def state_of(place, request, found):
    """None if the place is clean, or why it isn't."""
    s = look(place, request, found)
    if s.kept_inside:
        return "kept_class_c_inside"
    if place.has_key(request.partner):
        return "key_remains"
    return "remains" if s.targets else "unidentified" if s.unidentified else None


def clear(place, request, found, record):
    """Deletes the partner's copies in one place, then looks again. None if it is clean, or why it isn't."""
    s = look(place, request, found)
    if s.kept_inside:                           # destroying the volume would take these too: the owner has to move them first
        return "kept_class_c_inside"
    for it in s.targets:
        if it.sha256 not in (None, EMPTY):
            found.delete.setdefault(it.sha256, ["A" if it.owner == request.partner else "B", it.md5])
    record()                                    # the tombstone first, then the deletion
    if place.has_key(request.partner):
        place.destroy_key(request.partner)
        s = look(place, request, found)
    for it in s.targets:
        place.delete(it)
    return state_of(place, request, found)


def attempt(step, *args):
    try:
        return step(*args)
    except Unavailable:
        return "unavailable"
    except (PlaceError, OSError):
        return "error"


def execute(request, world, today):
    """Runs the procedure as far as it can get. Returns the tombstone, and the text for the partner once its status is CLOSED (None
    until then, and None if it was closed before and is still clean)."""
    # 1. Everything that can refuse does so before anything changes
    needed = REQUIRED_PLACES | (CUSTODIAN if request.sealed_data else {})
    names = [p.name for p in world.places]
    _need(len(set(names)) == len(names) and all(_is(PLACE_NAME, n) for n in names), "two places have the same name, or one is unusable")
    _need({p.name: p.kind for p in world.places}.items() >= needed.items(), "a place the plan names is missing or of the wrong kind")
    _need(all(p.kind in ORDER for p in world.places), "a place has an unknown kind")
    check_registry(request, world.registry, withdrawn=True)
    old = read_tombstones(world.deletions).get(request.request_id)
    if old:
        _need(not (old["status"] == "CLOSED" and old["hashes_withheld"]),
              "this request is closed and its hashes were not kept: use a new request")
        _need(old["datasets"] == sorted(request.source_ids) and old["class_c"] == request.class_c, "another request has used this ID")

    # 2. Stop use
    try:
        found, running = find(request, world)
        _need(not found.unclassified, f"{len(found.unclassified)} outputs have no class: add them to classes in the request")
        _need(not found.unexplained, f"{len(found.unexplained)} inputs of jobs that used the partner's records are neither in objects nor "
              "in not_partner_data")
        ledger = Path(world.ledger).read_bytes().decode("utf-8")
        claims = dependent_claims(ledger, found)
        for job in sorted(j for j, on in running.items() if on):
            world.jobs.cancel(job)
        again, running = find(request, world)
        _need(not any(running.values()), "a job that uses the data is still running; nothing was deleted")
        _need(again.jobs == found.jobs, "new jobs used the data meanwhile; nothing was deleted. Run it again")
    except Unavailable:
        raise Refused("the coordinator can't be reached, so use can't be stopped; nothing was deleted") from None

    # 3. The tombstone, then the claims
    places = sorted(world.places, key=lambda p: ORDER.index(p.kind))
    t = old or {"request_id": request.request_id, "status": "DELETION_PENDING", "reason_category": request.reason_category,
                "datasets": sorted(request.source_ids), "class_c": request.class_c, "reappeared_on": [], "claims": [], "objects": [],
                "kept": [], "hashes_withheld": False}
    was_closed = t["status"] == "CLOSED"
    t |= {"requested_on": str(request.requested_on), "approved_on": str(request.approved_on), "due": str(request.due),
          "jobs": sorted(found.jobs), "claims": sorted(set(t["claims"]) | set(claims))}
    path = world.deletions / f"{request.request_id}.yaml"

    def record():
        merge_objects(t, found)
        write_atomic(path, yaml.safe_dump(check_tombstone(t), sort_keys=False).encode("utf-8"))

    def mark():
        marked = withdraw_claims(ledger, claims, request.request_id)
        if marked != ledger:
            write_atomic(world.ledger, marked.encode("utf-8"))

    if was_closed:
        why = {attempt(state_of, p, request, found) for p in places}
        if why == {None}:
            record()
            mark()
            return t, None
        _need(why & {"remains", "key_remains", "kept_class_c_inside"}, "this request is closed, and today not every place could be checked")
        t["reappeared_on"] = t["reappeared_on"] + [str(today)]      # an incident (plan section 12): delete again, tell the partner
        t.pop("closed_on")
    t["status"] = "DELETION_PENDING"
    t["locations"] = [{"place": p.name, "status": "pending", "reason": "waiting"} for p in places]
    record()
    mark()

    # 4 to 6. Place by place
    def note(i, why):
        t["locations"][i] = {"place": places[i].name} | (
            {"status": "pending", "reason": why} if why else {"status": "cleared", "cleared_on": str(today)})
        record()
        return why
    if any(note(i, attempt(clear, p, request, found, record)) for i, p in enumerate(places)):
        return t, None                          # any() stops at the first place that isn't clear

    # 7. All of it again, in one pass
    if any([note(i, attempt(state_of, p, request, found)) for i, p in enumerate(places)]):
        return t, None
    t |= {"status": "CLOSED", "closed_on": str(today)}
    message = confirmation(request, t)
    if not request.hashes_may_be_kept:          # plan section 2d, part 4: only the ID, the dates and the claims stay
        t = {k: v for k, v in t.items() if k in _ALWAYS | {"closed_on"}} | {"objects": [], "hashes_withheld": True}
        write_atomic(path, yaml.safe_dump(check_tombstone(t), sort_keys=False).encode("utf-8"))
    else:
        record()
    return t, message


def confirmation(request, t):
    """The text of step 7's message to the partner, for the owner to check and send."""
    n = Counter(o["class"] for o in t["objects"])
    where = "\n".join(f"  - {x['place']}: {x['cleared_on']}" for x in t["locations"])
    models = {"keep": "kept, as our agreement says", "delete": f"deleted, as our agreement says ({n['C']} files)"}[request.class_c]
    return (f"Request {request.request_id}, received {request.requested_on}, completed {t['closed_on']}.\n\n"
            f"Deleted: {n['A']} different files of your data, and {n['B']} different files that contained or closely followed them.\n"
            f"Fitted parameters and summary results: {models}.\n\nPlaces checked and clear, with the date:\n{where}\n\n"
            "Google removes deleted data from its own internal systems on its own schedule.\n"
            + ("We keep a record with IDs, dates and file hashes, and no data, so that nothing is restored by mistake.\n"
               if request.hashes_may_be_kept else "We keep no hash of your files.\n"))


# ---------------------------------------------------------------- the command line: a dry run


class _NoCoordinator(Jobs):
    def using(self, source_ids, hashes):
        return {}


def dry_run(request, world, out=print, names=False):
    """Reads and counts. Changes nothing. With `names`, also lists every copy it would delete: private, so for the owner's screen only."""
    check_registry(request, world.registry, withdrawn=False)
    found, running = find(request, world)
    n = Counter(cls for cls, _ in found.delete.values())
    out(f"DRY RUN of {request.request_id}: nothing is changed. Due {request.due}.")
    out(f"different files to delete: A {n['A']}, B {n['B']}, C {n['C']}; class C to keep: {len(found.keep)}; jobs: {len(found.jobs)}, "
        f"running: {sum(running.values())}")
    out(f"claims to withdraw: {', '.join(dependent_claims(Path(world.ledger).read_text(encoding='utf-8'), found)) or 'none'}")
    if found.unclassified:
        out(f"to settle: {len(found.unclassified)} outputs have no class")
    if found.unexplained:
        out(f"to settle: {len(found.unexplained)} unexplained inputs of jobs that used the partner's records")
    for p in world.places:
        try:
            s = look(p, request, found)
            out(f"{p.name}: {len(s.targets)} copies to delete, {len(s.unidentified)} that can't be identified, "
                f"{len(s.kept_inside)} kept files inside the partner's own storage")
            for it in s.targets if names else []:
                out(f"    {it.key}")
        except Unavailable:
            out(f"{p.name}: can't be read in full")
    missing = set(REQUIRED_PLACES | (CUSTODIAN if request.sealed_data else {})) - {p.name for p in world.places}
    out(f"NOT looked at: {', '.join(sorted(missing)) or 'none'}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Dry run of a partner's deletion request (plan section 2d).")
    p.add_argument("request")
    p.add_argument("--approval", required=True)
    p.add_argument("--manifests", required=True, help="folder with the job manifests, searched for manifest.json")
    p.add_argument("--folder", action="append", default=[], metavar="mac=DIR", help="a folder to scan on the Mac or the PC")
    p.add_argument("--list", action="store_true", help="also print every copy found (private: it shows file names)")
    p.add_argument("--registry", default=ROOT / "data_registry")
    p.add_argument("--ledger", default=ROOT / "proofs" / "LEDGER.md")
    p.add_argument("--execute", action="store_true", help="refused until T0-15")
    a = p.parse_args(argv)
    try:
        request = load_request(a.request, a.approval, datetime.date.today())
        _need(not a.execute, "--execute isn't available: the bucket, drive, key and coordinator adapters come with T0-15")
        _need(Path(a.manifests).is_dir(), "the manifests folder doesn't exist")
        manifests = [_json(f.read_bytes(), "a job manifest") for f in sorted(Path(a.manifests).rglob("manifest.json"))]
        places = []
        for f in a.folder:
            name, _, root = f.partition("=")
            _need(name in ("mac", "pc") and root, "--folder takes mac=DIR or pc=DIR")
            places.append(FolderPlace(name, root))
        dry_run(request, World(places, _NoCoordinator(), manifests, Path(a.registry), Path(a.ledger)), names=a.list)
        print("The coordinator wasn't asked, so unfinished jobs that used the data aren't counted.")
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
