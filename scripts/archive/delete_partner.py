#!/usr/bin/env python3
"""T0-15A, T0-15B: delete one partner's data on request (plan section 2d, A-072, A-084, A-101).

    python scripts/archive/delete_partner.py REQUEST.json --approval APPROVAL.json --private DIR --manifests DIR
        --folder mac=DIR [--folder pc=DIR] [--repo DIR]

This is a dry run: it finds and counts, and changes nothing. Nothing at all happens without an approved request. `--execute` is
refused here: the parts that reach the real buckets, drive, keys and coordinator are written and rehearsed in T0-15. What is complete
is the procedure itself, execute(), which works on any Place and Jobs; so far only on the fakes and folders in tests/delete_partner.

The procedure, in the plan's order:
  1. The request, and an approval that names the request file's SHA-256, so a request changed after approval is refused.
  2. Stop use: the registry must already say WITHDRAWN for every record of the partner; running jobs that use the data are cancelled.
  3. The record, before any deletion (A-096). In full, with hashes, it goes to <private>/<request_id>.yaml, on the owner's restricted
     volume and never in Git. Then data_registry/deletions/<request_id>.yaml, for Git: ID, status, dates, claims, and whether the
     private record exists. An object whose SHA-256 is known is in the private record on disk before it is deleted. Then the claims in
     the ledger become EVIDENCE_WITHDRAWN.
  4. The cloud buckets.   5. The archive drive, then the cloud copy: the partner's key first, then what is left.
  6. The Mac, the PC, and the custodian if data were sealed.
     In each place, the partner's lines also leave every MANIFEST.sha256, old copies in _manifests/ included, but only once
     nothing else is left there: in an encrypted place, a line is what tells whose object it is.
     Last, the logs of strathe-studies and Git's whole history. Nothing is deleted from Git here: a hit is the owner's to decide.
  7. Every place is scanned again. Only if all are clean in that one pass is the request CLOSED; otherwise it is DELETION_PENDING.
The order is strict: a place that isn't cleared (an unplugged drive) holds up the ones after it. Running again carries on.

How things are found: from the dataset's hashes, forward through the job manifests (inputs to outputs) and the coordinator's list of
jobs that used it; then by a scan of every place for those hashes, for the partner's own volume or prefix, and for the folders of
those jobs, which also hold logs, checkpoints and unfinished attempts (and the job's own manifest, which names its inputs).
Log entries, and folders in restricted storage, of a job that nobody knows block closing: no manifest, no codes and no coordinator names it.
Private input lists and merged definitions (A-101) are found by the registry codes in their metadata, and lead to their job.
A file known only by where it is, which neither the request nor a manifest names, is deleted there and not hunted. If the same bytes are
also somewhere else, nobody has said whose they are: it stops, until the request lists them in objects or in not_partner_data. It
stops in the same way if another job read such a file, or if any job read a file of unknown origin.

Classes (section 2d): A, the data, and B, outputs that contain or follow them, are always deleted. C, what was learned, is kept or
deleted as the agreement says. An object that is A or B anywhere is deleted, even if a manifest elsewhere calls it C. A job that used
only a kept C keeps its files, because no partner data went into it; its claims are still withdrawn.

REQUEST.json is private, because it says who asked. It is refused inside a Git tree. Its fields:
  request_id, partner (partner_a), source_ids (every registry record of that partner), requested_by, requested_on, reason_category,
  class_c (keep or delete, as in the agreement and the registry), hashes_may_be_kept, sealed_data (true or false),
  objects: [{sha256, md5 if known}], every raw, converted and sealed file of the partner
  manifest_prefixes: the partner's folders ("a/b/") and files, as MANIFEST.sha256 lists them, so that every line of theirs is removed
  optional: deadline_days (30 if the agreement names none); not_partner_data: [sha256, or md5 for a file only buckets hold], files that aren't the partner's although a job of
  theirs, or their own storage, holds a copy: these are never hunted or recorded
APPROVAL.json: request_id, request_sha256, approved_by, approved_on.

What it can't do:
  - One dataset out of several from a partner. The plan gives each partner one volume and one key, so this is all of them or a refusal.
  - See a copy that was changed, cut, compressed or packed in an archive and that no manifest mentions: its hash is different.
  - Tell a common file, such as a licence text, from the partner's own: every copy of anything in `objects`, or that a partner job's
    manifest calls its output, is deleted wherever it is. Read the list first (--list), and use not_partner_data.
  - Match a file that nothing names, neither the request nor a manifest nor its folder, between a place that gives only MD5 (a bucket) and
    one that gives only SHA-256 (the encrypted copy, a job's inputs), if no place gives both.
  - See what GitHub or a clone elsewhere keeps and this repository doesn't, or what a link points to outside a scanned folder. Such a
    link blocks closing.
  - Know that an approval is genuine: it is a file. The real gate is that only the owner can enable sa-deletion.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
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
    "mac": "machine", "pc": "machine", "studies-logs": "logs", "git-history": "git"}
CUSTODIAN = {"custodian": "custodian"}          # also required when data were sealed
# The logs may have to wait for their retention, and Git for the owner's decision, so neither holds up another place
ORDER = ["cloud", "drive", "cloud_copy", "machine", "custodian", "logs", "git"]

SHA = re.compile(r"[0-9a-f]{64}")
MD5 = re.compile(r"[0-9a-f]{32}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
REQUEST_ID = re.compile(r"del_[0-9]{8}_[0-9]{2}")    # a date and a number, so that it can't hold a name
PARTNER = re.compile(r"partner_[a-z]")
SOURCE_ID = re.compile(r"partner_[a-z]_[a-z0-9]+")
RECORD_ID = re.compile(r"[a-z][a-z0-9_]*")
JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
CLAIM_ID = re.compile(r"[A-Z]+-[0-9]+(\.[0-9]+)?[a-z]?")
PLACE_NAME = re.compile(r"[a-z][a-z0-9-]*")
IMAGE = re.compile(r"\S+@sha256:[0-9a-f]{64}")
OBJECT_ID = re.compile(r"obj_[0-9]{6}")
MANIFEST_NAME = re.compile(r"(?:.*/)?MANIFEST(?:\.open)?(?:\.[0-9a-f]{16})?\.sha256")      # the drive's, and T0-01's hash-named copies
MANIFEST_LINE = re.compile(r"\\?([0-9a-fA-F]{64}) [ *](.+)")                               # shasum starts an escaped name with a backslash
# An empty file holds no data, and its hash is everyone's: matching on it would delete every empty file on the Mac
EMPTY = hashlib.sha256(b"").hexdigest()
EMPTY_MD5 = hashlib.md5(b"").hexdigest()
# What A-101 marks with registry codes: a job's private input list, and its merged definition
RESTRICTED = {"strathe-results-restricted", "strathe-checkpoints"}      # buckets where a job's folder may hold partner data
CODED = re.compile(r"job-inputs/(?P<list>[^/]+)\.json|results/(?P<job>[^/]+)/definition\.json|job-inputs/.*")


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
    codes: frozenset | None = None              # the registry codes in its metadata: empty if they say "none", None if they aren't there
    name: str | None = None                     # in an encrypted place, the decrypted name, as the group's manifest has it

    @property
    def path(self):
        """What the rules about folders look at."""
        return self.name or self.key

    def __str__(self):
        return f"{self.key} ({self.name})" if self.name else self.key


class Place:
    """Somewhere copies can be. `name` and `kind` as in REQUIRED_PLACES."""
    name = kind = ""
    deletes = True                              # False: nothing can be deleted here by this program, only found

    def scan(self) -> list[Item]:
        """EVERY copy, hidden versions, soft-deleted objects and snapshots included. Raises Unavailable if it can't see them all:
        an empty list means 'nothing is here'.
        An encrypted copy has an owner, its decrypted name, and the SHA-256 that its group's own manifest gives for that name
        (manifest_hashes).
        A copy of a manifest itself has the hash of its decrypted bytes. No hash is given if the name can't be decrypted or isn't
        listed: outside the partner's own folder, that blocks closing. In the partner's, everything is deleted anyway.
        Kind 'logs': one item for each job's entries that Cloud Logging still holds, with the key '<job_id>/<log>'. A finalization is a
        Batch job of its own (A-101): its entries come under the ID of the job it finalizes, found by the reservation. Entries whose job
        the adapter can't tell keep Batch's name, and block closing.
        Kinds 'drive' and 'cloud_copy': what belongs to the project's restricted volume has a path that starts with 'restricted/'."""
        raise NotImplementedError

    def delete(self, item: Item) -> None:
        """Deletes exactly that copy."""
        raise NotImplementedError

    def links(self) -> list:
        """[(key, does it stay inside what scan() covers)] of every link, which scan() doesn't follow."""
        return []

    def has_key(self, partner: str) -> bool:
        """Does the partner's own encrypted volume, or its key, still exist?"""
        return False

    def destroy_key(self, partner: str) -> None:
        raise NotImplementedError

    def manifests(self) -> list:
        """[(key, bytes)] of EVERY archive manifest here, decrypted, old copies in _manifests/, hidden versions and snapshots included."""
        return []

    def replace_manifest(self, key: str, new_key: str, data: bytes) -> None:
        """Stores `data` as `new_key`, reads it back, then removes the old version for good."""
        raise NotImplementedError


class Jobs:
    """The coordinator's records."""

    def using(self, source_ids: set, hashes: set) -> dict:
        """{job_id: is it running} for every job, finished or not, that ever named one of these records or inputs."""
        raise NotImplementedError

    def known(self) -> set:
        """Every job_id it has a record of, whosever data it used, refused and cancelled jobs included."""
        raise NotImplementedError

    def cancel(self, job_id: str) -> None:
        raise NotImplementedError


class FolderPlace(Place):
    """A folder on the Mac or the PC. Links aren't followed; a file that can't be read makes the whole place Unavailable."""

    def __init__(self, name, root):
        self.name, self.kind, self.root = name, "machine", Path(root)

    def _walk(self):
        """(files, links)"""
        def fail(error):
            raise Unavailable(self.name) from error
        if not self.root.is_dir():
            raise Unavailable(self.name)
        files, links = [], []
        for folder, inside, names in os.walk(self.root, onerror=fail):
            for d in list(inside):
                if is_link(Path(folder, d)):
                    links.append(Path(folder, d))
                    inside.remove(d)            # os.walk enters a Windows junction, though not a symbolic link
            for path in (Path(folder, f) for f in sorted(names)):
                (links if is_link(path) else files).append(path)
        return files, links

    def scan(self):
        try:
            return [Item(path.relative_to(self.root).as_posix(), *hash_file(path)) for path in self._walk()[0]]
        except OSError as e:
            raise Unavailable(self.name) from e

    def links(self):
        def stays(path):
            try:
                return path.resolve(strict=True).is_relative_to(self.root.resolve())
            except (OSError, RuntimeError):     # it leads nowhere today: perhaps to a drive that isn't attached
                return False
        return [(p.relative_to(self.root).as_posix(), stays(p)) for p in self._walk()[1]]

    def delete(self, item):
        path = self.root / item.key
        if path.is_symlink() or sha256_file(path) != item.sha256:
            raise PlaceError(self.name)         # changed since the scan: not the copy we were told to delete
        path.unlink()

    def manifests(self):
        return [(i.key, (self.root / i.key).read_bytes()) for i in self.scan() if MANIFEST_NAME.fullmatch(i.key)]

    def replace_manifest(self, key, new_key, data):
        write_atomic(self.root / new_key, data)
        if new_key != key:
            (self.root / key).unlink()


class GitPlace(Place):
    """Every file that a Git repository has ever stored and still holds, packed or not, on any branch or on none. The key is Git's own ID.
    It covers what this repository holds: T0-15 has to fetch every ref of GitHub first, pull requests included."""
    name, kind, deletes = "git-history", "git", False

    def __init__(self, root):
        self.root = Path(root)

    def _git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {"GIT_NO_LAZY_FETCH": "1"}
        return subprocess.Popen(["git", "-C", str(self.root), *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)

    def _ask(self, *args):
        with self._git(*args) as p:
            return p.stdout.read().decode(errors="replace").strip()

    def scan(self):
        try:
            if self._ask("rev-parse", "--is-shallow-repository") != "false" or self._ask("config", "--get-regexp", r"^remote\..*\.promisor$"):
                raise Unavailable(self.name)    # not a repository, or one that doesn't hold all of its history
            out = []
            with self._git("cat-file", "--batch", "--batch-all-objects", "--unordered") as p:
                while header := p.stdout.readline():
                    oid, kind, size = header.split()
                    sha, md5, left = hashlib.sha256(), hashlib.md5(), int(size)
                    while left:
                        chunk = p.stdout.read(min(left, 1 << 20))
                        if not chunk:
                            raise Unavailable(self.name)
                        sha.update(chunk)
                        md5.update(chunk)
                        left -= len(chunk)
                    p.stdout.read(1)
                    if kind == b"blob":
                        out.append(Item(oid.decode(), sha.hexdigest(), md5.hexdigest()))
            if p.returncode:
                raise Unavailable(self.name)
            return out
        except (OSError, ValueError) as e:
            raise Unavailable(self.name) from e

    def delete(self, item):
        raise PlaceError(self.name)


# ---------------------------------------------------------------- small helpers


def is_link(path):
    """A symbolic link, or a junction on Windows."""
    return path.is_symlink() or path.is_junction()


def manifest_hashes(manifests):
    """{path: SHA-256} from every version of one archive group's manifest, for the names in its encrypted folder. A path that two versions
    give different hashes has none."""
    out = {}
    for data in manifests:
        for line in data.decode("utf-8", "surrogateescape").splitlines():
            m = MANIFEST_LINE.fullmatch(line)
            if m:
                h, path = m.group(1).lower(), m.group(2).removeprefix("./")
                out[path] = h if out.get(path, h) == h else None
    return {path: h for path, h in out.items() if h}


def hash_file(path):
    """(SHA-256, MD5) in one read. A folder gives both, so a file here matches a bucket's copy, which has only MD5."""
    a, b = hashlib.sha256(), hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            a.update(chunk)
            b.update(chunk)
    return a.hexdigest(), b.hexdigest()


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


def _plain(path):
    """A relative path that stays inside its folder."""
    return isinstance(path, str) and "\\" not in path and not {"", ".", ".."} & set(path.split("/"))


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
    not_partner_data: set
    manifest_prefixes: list


def in_git(path):
    path = Path(path).resolve()
    return any((p / ".git").exists() for p in (path, *path.parents))


def check_private(folder):
    """It is never created here: a missing folder means the restricted volume isn't attached."""
    _need(Path(folder).is_dir(), "the private records' folder isn't there: attach the restricted volume")
    _need(not in_git(folder), "the private records hold a partner's hashes: keep them outside any Git tree")


def load_request(request_path, approval_path, today):
    for path in (request_path, approval_path):
        _need(Path(path).is_file(), "no approved request: the request and its approval must both exist")
        _need(not in_git(path), "the request and its approval are private: keep them outside any Git tree")
    raw = Path(request_path).read_bytes()
    r = _json(raw, "the request")
    _fields(r, {"request_id", "partner", "source_ids", "requested_by", "requested_on", "reason_category", "class_c",
                "hashes_may_be_kept", "sealed_data", "objects", "manifest_prefixes"}, {"deadline_days", "not_partner_data"}, "the request")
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
    other, prefixes = r.get("not_partner_data", []), r["manifest_prefixes"]
    _need(isinstance(other, list) and all(_is(SHA, h) or _is(MD5, h) for h in other),
          "not_partner_data must list SHA-256 values, or MD5 values for files that only a bucket holds")
    _need(not {m for m in objects.values() if m} & set(other), "not_partner_data names by MD5 a file that objects lists")
    _need(not set(objects) & set(other), "a file of the partner is also listed as something else")
    _need(isinstance(prefixes, list) and prefixes and all(isinstance(x, str) and _plain(x.removesuffix("/")) for x in prefixes),
          "manifest_prefixes must list relative paths; a folder ends in /")

    a = _json(Path(approval_path).read_bytes(), "the approval")
    _fields(a, {"request_id", "request_sha256", "approved_by", "approved_on"}, set(), "the approval")
    digest = hashlib.sha256(raw).hexdigest()
    _need(a["request_id"] == r["request_id"] and a["request_sha256"] == digest,
          f"the approval isn't for this request (whose SHA-256 is {digest})")
    _need(isinstance(a["approved_by"], str) and a["approved_by"].strip(), "approved_by is blank")
    asked, approved = _date(r["requested_on"], "requested_on"), _date(a["approved_on"], "approved_on")
    _need(asked <= approved <= today, "the dates must be in order: requested, approved, today")
    return Request(r["request_id"], r["partner"], set(ids), r["requested_by"], asked, approved, asked + datetime.timedelta(days=days),
                   r["reason_category"], r["class_c"], r["hashes_may_be_kept"], r["sealed_data"], objects, set(other), list(prefixes))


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
    inputs: dict                                # sha256 -> the rights records it came under; None for the project's own outputs
    outputs: dict                               # sha256 -> (class, md5 or None)


def parse_manifest(m):
    """A job manifest, in the format agreed in the review log of 26 Dec 2026 for this script, archive_pull.py and the job schema:
    job_id, image, data_rights_record_ids, inputs [{sha256, rights_record}], outputs [{path, sha256, class, md5}] and
    logs [{path, sha256, md5}], where md5 is optional. Other fields are ignored."""
    _need(isinstance(m, dict) and _is(JOB_ID, m.get("job_id")), "a job manifest has no usable job_id")
    _need(_is(IMAGE, m.get("image")), "a job manifest names no image by digest")
    for k in ("data_rights_record_ids", "inputs", "outputs", "logs"):
        _need(isinstance(m.get(k), list), f"a job manifest has no list of {k}")
    ids = m["data_rights_record_ids"]
    _need(all(_is(RECORD_ID, s) for s in ids), "a job manifest has a bad data-rights record ID")
    for x in m["inputs"] + m["outputs"] + m["logs"]:
        _need(isinstance(x, dict) and _is(SHA, x.get("sha256")), "a job manifest has a file without a SHA-256")
    inputs, outputs = {}, {}
    for x in m["inputs"]:
        _need("rights_record" in x and (x["rights_record"] is None or x["rights_record"] in ids),
              "a job manifest has an input whose rights record is missing or not among data_rights_record_ids")
        inputs.setdefault(x["sha256"], set()).add(x["rights_record"])
    for x in m["outputs"] + [x | {"class": "B"} for x in m["logs"]]:                # logs hold values: class B (plan section 2d)
        _need(_plain(x.get("path")) and x.get("class") in ("A", "B", "C") and ("md5" not in x or _is(MD5, x["md5"])),
              "a job manifest has an output or log with a bad path, class or md5")
        cls, md5 = outputs.get(x["sha256"], ("C", None))
        outputs[x["sha256"]] = (min(cls, x["class"]), md5 or x.get("md5"))
    inputs.pop(EMPTY, None)
    outputs.pop(EMPTY, None)
    return Manifest(m["job_id"], set(ids), inputs, outputs)


@dataclass
class Found:
    delete: dict = field(default_factory=dict)  # sha256 -> [class, md5 or None]: named by the request or a manifest, hunted everywhere
    keep: dict = field(default_factory=dict)    # sha256 -> md5 or None
    local: dict = field(default_factory=dict)   # sha256 -> [class, md5 or None]: known only by its place, and deleted only there
    local_md5: dict = field(default_factory=dict)   # md5 -> class: the same, for a copy whose place lists only MD5 (Cloud Storage)
    not_theirs_md5: set = field(default_factory=set)    # MD5s of files that not_partner_data names, seen with both hashes
    jobs: set = field(default_factory=set)      # jobs that partner data went into
    unexplained: set = field(default_factory=set)
    downstream: set = field(default_factory=set)    # jobs and files that rest on a kept C only: their claims are withdrawn too
    spared: set = field(default_factory=set)    # jobs that name the partner's records, and whose manifests show that they used at most a kept C
    readers: dict = field(default_factory=dict)     # sha256 -> the jobs that read it
    known: set = field(default_factory=set)     # jobs that a manifest, a codes metadata or the coordinator names, whosever data they used

    def read_elsewhere(self):
        """Files known only by their place, which nobody has named, that another job read: it may have made something from them."""
        return {h for h in self.local if self.readers.get(h, set()) - self.jobs}


def _sort(request, manifests, jobs):
    """Every file made by these jobs, by what happens to it."""
    found = Found(jobs=set(jobs), delete={h: ["A", md5] for h, md5 in request.objects.items()})
    made = {}
    for m in manifests:
        if m.job_id in jobs:
            for h, (cls, md5) in m.outputs.items():
                old_cls, old_md5 = made.get(h, ("C", None))
                made[h] = (min(cls, old_cls), md5 or old_md5)
    for h, (cls, md5) in made.items():
        if h in found.delete:
            found.delete[h][1] = found.delete[h][1] or md5
        elif h in request.not_partner_data:
            if md5:                                 # so the file's copies that a bucket lists by MD5 alone aren't hunted either
                found.not_theirs_md5.add(md5)
            continue
        elif cls != "C" or request.class_c == "delete":
            found.delete[h] = [cls, md5]
        else:
            found.keep[h] = md5
    return found


def trace(request, manifests, named=(), known=(), explained=()):
    """Everything built from the partner's data, through any number of jobs. `named`: jobs the coordinator lists. `known`: jobs an
    earlier run of this request found. `explained`: files that a private record names, although the manifest they came from may be gone."""
    by_id = {m.job_id: m for m in manifests}
    _need(len(by_id) == len(manifests), "two job manifests have the same job_id")
    produced = {h for m in manifests for h in m.outputs}

    def names_partner(m):
        return bool(m.source_ids & request.source_ids)

    def unexplained(m, data, explained=frozenset()):
        """Inputs that may be the partner's although the request doesn't list them: under their record, or of unknown origin."""
        return {h for h, records in m.inputs.items() if h not in data | request.not_partner_data
                and (records & request.source_ids or None in records and h not in produced and h not in explained)}
    # A manifest that names the partner's records decides for itself below. Any other job the coordinator lists used the data.
    jobs = set(known) | {j for j in named if j not in by_id or not names_partner(by_id[j])}
    while True:
        found = _sort(request, manifests, jobs)
        data = set(found.delete)
        # A job that names the partner's records but read only other jobs' outputs, none of them partner data, used at most a kept C
        new = {m.job_id for m in manifests if set(m.inputs) & data or names_partner(m) and (
            unexplained(m, data) or not set(m.inputs) & produced)} - jobs
        if not new:
            break
        jobs |= new
    for m in manifests:                         # of every job, whoever it names: nobody can say that a file of unknown origin isn't the partner's
        found.unexplained |= unexplained(m, data, set(explained))
        for h in m.inputs:
            found.readers.setdefault(h, set()).add(m.job_id)
    found.spared = {m.job_id for m in manifests if names_partner(m)} - jobs
    reached = data | set(found.keep)
    while True:
        new = [m for m in manifests if set(m.inputs) & reached and m.job_id not in jobs | found.downstream]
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
    shared: list = field(default_factory=list)          # the same bytes as a file known only by its place: whose is it?
    lines: int = 0                                      # the partner's lines in archive manifests
    not_theirs_md5: set = field(default_factory=set)    # MD5s of local_md5 that a file in not_partner_data has
    links: int = 0
    outside: list = field(default_factory=list)         # links that lead outside what was scanned
    clash: list = field(default_factory=list)           # named by SHA-256 as the partner's, while not_partner_data has its MD5


def _holds_jobs(parts, i):
    """Is parts[i] a folder that has one folder for each job? The archive's receipts give a job's file names and hashes."""
    return parts[i] in ("results", "checkpoints") or i > 0 and parts[i - 1:i + 1] == ["ledger", "archive"]


def _in_job_folder(key, jobs, cloud):
    parts = key.split("/")
    return any(p in jobs and (_holds_jobs(parts, i - 1) if i else cloud) for i, p in enumerate(parts[:-1]))


def _is_receipt(path, jobs):
    """An archive receipt of one of these jobs. It holds nothing that was learned from the data, so class C never keeps it."""
    parts = path.split("/")
    return any(p in jobs and i > 1 and parts[i - 2:i] == ["ledger", "archive"] for i, p in enumerate(parts[:-1]))


def of_partner(item, request):
    """Do its codes name this partner? A code of theirs that the request doesn't list counts too."""
    return any(c in request.source_ids or c.startswith(request.partner + "_") for c in item.codes or ())


def coded_job(item):
    """The job whose private list or merged definition this is, or None."""
    m = CODED.fullmatch(item.path)
    job = m and (m["list"] or m["job"])
    return job if _is(JOB_ID, job) else None


def _of_unknown_job(path, known, bucket):
    """Is it below results/, checkpoints/ or ledger/archive/, but not in the folder of a job that somebody knows? In a restricted bucket
    nothing else belongs, so there the same is asked of whatever lies beside those three."""
    parts = path.split("/")
    at = next((i for i, p in enumerate(parts[:-1]) if _holds_jobs(parts, i)), -1 if bucket else None)
    return at is not None and (at + 2 >= len(parts) or parts[at + 1] not in known)


def fold(path):
    return unicodedata.normalize("NFC", path).casefold()            # as macOS compares names


def _listed_as_theirs(path, request):
    """Is this one of the partner's folders or files, as the archive's manifests name them?"""
    path = fold(path.removeprefix("./"))
    return any(path.startswith(fold(x)) if x.endswith("/") else path == fold(x) for x in request.manifest_prefixes)


def select_logs(items, found):
    """Log entries have no hash: they are the partner's if their job used the data. If nobody knows the job, nobody can say."""
    out = Selection()
    for it in items:
        job = it.key.split("/")[0]
        if job in found.jobs:
            out.targets.append(it)
        elif job not in found.known:
            out.unidentified.append(it)
    return out


def select(items, request, found, kind, bucket=False):
    """`bucket`: is it a restricted one, where nothing but the folders of jobs belongs?"""
    out, partner = Selection(), request.partner
    jobs_known = found.known | found.jobs | {coded_job(i) for i in items if i.codes is not None}
    known = found.local | found.delete
    by_md5 = {md5: h for h, md5 in [(h, m) for h, (_, m) in known.items()] + list(found.keep.items()) if md5}
    keep_blind = any(md5 is None for md5 in found.keep.values())
    known_blind = any(md5 is None for _, md5 in known.values())
    cloud = kind == "cloud"
    for it in items:
        settled = {it.sha256, it.md5} & request.not_partner_data
        restricted = bucket or kind in ("drive", "cloud_copy") and it.path.startswith("restricted/")
        h = it.sha256 or by_md5.get(it.md5)
        if it.md5 and (it.sha256 in request.not_partner_data or it.md5 in request.not_partner_data):
            out.not_theirs_md5.add(it.md5)
        if of_partner(it, request):
            out.targets.append(it)              # class A, whatever else it holds
        elif h in found.delete and it.md5 in request.not_partner_data:
            out.clash.append(it)                    # a folder can supply the MD5 of a file known only by SHA-256
        elif h in found.delete:
            out.targets.append(it)
        elif it.owner == partner:
            maybe_kept = h in found.keep or (h is None and it.md5 and keep_blind)
            (out.kept_inside if maybe_kept else out.targets).append(it)
        elif cloud and it.codes is None and CODED.fullmatch(it.path):
            (out.targets if coded_job(it) in found.jobs else out.unidentified).append(it)
        elif h in found.keep:
            continue
        elif _is_receipt(it.path, found.jobs):
            out.targets.append(it)
        elif _in_job_folder(it.path, found.jobs, cloud):
            maybe_kept = h is None and found.keep and (it.md5 is None or keep_blind)
            (out.unidentified if maybe_kept else out.targets).append(it)
        elif h in found.local:
            out.shared.append(it)
        elif it.md5 in found.local_md5 and it.md5 not in found.not_theirs_md5 | out.not_theirs_md5:
            out.shared.append(it)
        elif restricted and _of_unknown_job(it.path, jobs_known, bucket) and not settled and not (it.codes is not None and coded_job(it)):
            out.unidentified.append(it)
        elif (request.partner in fold(it.path).split("/")[:-1] or _listed_as_theirs(it.path, request)) and not settled:
            out.unidentified.append(it)             # in a folder that is called the partner's, but nothing names it
        elif h is None and (it.md5 is None or known_blind):      # whoever's folder it is in
            out.unidentified.append(it)
    return out


def learn(selection, request, found):
    """Files that are being deleted because of where they are, and that nothing names."""
    found.not_theirs_md5 |= selection.not_theirs_md5
    for m in found.not_theirs_md5:
        found.local_md5.pop(m, None)
    for it in selection.targets:
        coded = of_partner(it, request)
        if coded and coded_job(it) and coded_job(it) not in found.spared:
            found.jobs.add(coded_job(it))       # seen only now because the place couldn't be read when the run started
        cls = "A" if coded or it.owner == request.partner else "B"
        if it.sha256:
            if it.sha256 != EMPTY and it.sha256 not in found.delete and it.sha256 not in request.not_partner_data:
                found.local.setdefault(it.sha256, [cls, it.md5])
        elif it.md5 and it.md5 != EMPTY_MD5 and it.md5 not in known_md5s(found) | found.not_theirs_md5 | request.not_partner_data:
            found.local_md5.setdefault(it.md5, cls)     # under the only hash it has (review of 505cac8)


def known_md5s(found):
    """The MD5s of everything found by SHA-256 (deleted, known by place, or kept)."""
    return {m for _, m in (found.delete | found.local).values() if m} | {m for m in found.keep.values() if m}


def strip_manifest(data, request, found):
    """(the archive manifest without the partner's lines, how many those were) (A-096). A line is theirs by its path, or by the hash of
    something deleted. Every other byte stays."""
    out, removed = [], 0
    for line in re.findall(rb"[^\n]*\n|[^\n]+", data):
        text = line.decode("utf-8", "surrogateescape").rstrip("\r\n")
        m = MANIFEST_LINE.fullmatch(text)
        if not m and text.strip():
            raise PlaceError("an archive manifest has a line that can't be read")
        if m:
            if m.group(1).lower() in found.delete.keys() | found.local.keys() or _listed_as_theirs(m.group(2), request):
                removed += 1
                continue
        out.append(line)
    return b"".join(out), removed


def manifest_key(key, data):
    """T0-01 and archive_pull.py put a manifest's own hash in the name of its copies."""
    return re.sub(r"\.[0-9a-f]{16}\.sha256$", f".{hashlib.sha256(data).hexdigest()[:16]}.sha256", key)


# ---------------------------------------------------------------- the tombstone


_TOMBSTONE = {
    "request_id": REQUEST_ID, "status": re.compile("DELETION_PENDING|CLOSED"), "requested_on": DATE, "approved_on": DATE, "due": DATE,
    "closed_on": DATE, "reason_category": re.compile("|".join(sorted(REASONS))), "class_c": re.compile("keep|delete"),
    "datasets": [SOURCE_ID], "jobs": [JOB_ID], "claims": [CLAIM_ID], "reappeared_on": [DATE],
    "objects": [{"id": OBJECT_ID, "sha256": SHA, "md5": MD5, "class": re.compile("[ABC]"), "known_by": re.compile("place")}],
    "kept": [{"id": OBJECT_ID, "sha256": SHA, "md5": MD5}],
    "place_md5": [{"id": OBJECT_ID, "md5": MD5, "class": re.compile("[AB]")}],      # known only by place, and only by MD5
    "locations": [{"place": PLACE_NAME, "status": re.compile("cleared|pending"), "cleared_on": DATE,
                   "reason": re.compile("waiting|unavailable|error|remains|key_remains|unidentified|kept_class_c_inside|"
                                        "shared|manifest_lines|link_outside")}]}
_ALWAYS = {"request_id", "status", "requested_on", "approved_on", "due", "claims"}
_PRIVATE = _ALWAYS | {"objects", "kept", "datasets", "class_c", "jobs", "locations"}
_GIT = _ALWAYS | {"closed_on", "private_record"}


def _bad(value, rule):
    if isinstance(rule, list):
        return not isinstance(value, list) or any(_bad(v, rule[0]) for v in value)
    if isinstance(rule, dict):
        return not isinstance(value, dict) or not set(value) <= set(rule) or any(_bad(v, rule[k]) for k, v in value.items())
    return not _is(rule, value)


def check_tombstone(t):
    """The private record. Only IDs, hashes, dates and fixed words fit, so no data value, name or free text can get in."""
    _need(isinstance(t, dict) and _PRIVATE <= set(t) and not _bad(t, _TOMBSTONE)
          and all({"id", "sha256"} <= set(o) for o in t["objects"] + t["kept"])
          and all({"id", "md5", "class"} <= set(o) for o in t.get("place_md5", [])), "a private record is malformed")
    return t


def check_git_file(g):
    """What Git may hold (A-096): no hash, job, place or count. closed_on is null until the request is closed."""
    _need(isinstance(g, dict) and set(g) == _GIT and isinstance(g["private_record"], bool) and (g["closed_on"] is None) == (
        g["status"] != "CLOSED") and not _bad({k: v for k, v in g.items() if k != "private_record" and v is not None}, _TOMBSTONE)
        and not any(g[k] is None for k in _ALWAYS), "a tombstone in Git is malformed")
    return g


def _read(folder, pattern, check):
    out = {}
    for p in sorted(Path(folder).glob(pattern)) if Path(folder).is_dir() else []:
        if p.name in (".gitkeep", "README.md") or p.name.endswith(".yaml.tmp"):     # .tmp: a write cut short before it took effect
            continue
        _need(p.suffix == ".yaml", "the deletions folder holds something that isn't a tombstone")
        try:
            t = check(yaml.safe_load(p.read_text(encoding="utf-8")))
        except (yaml.YAMLError, ValueError, OSError):
            raise Refused("a tombstone can't be read") from None
        _need(t["request_id"] == p.stem, "a tombstone isn't named after its request")
        out[p.stem] = t
    return out


def read_tombstones(git_folder, private_folder):
    """({request_id: Git file}, {request_id: private record}). One that is missing or can't be read is an error, never skipped."""
    check_private(private_folder)
    git, private = _read(git_folder, "*", check_git_file), _read(private_folder, "del_*", check_tombstone)
    _need(all(i in private for i, g in git.items() if g["private_record"]), "a tombstone's private record is missing")
    return git, private


def merge_objects(t, request, found):
    """Adds what was found; an entry keeps its ID. Deleting wins over keeping. Only what the request now says isn't the partner's goes."""
    entries = {o["sha256"]: o for o in t["kept"] + t["objects"]}
    by_md5 = {o["md5"]: o for o in t.get("place_md5", [])}
    n = max([int(o["id"][4:]) for o in [*entries.values(), *by_md5.values()]], default=0)
    gone = found.local | found.delete
    for h in sorted((set(gone) | set(found.keep)) - set(entries)):
        n += 1
        entries[h] = {"id": f"obj_{n:06d}", "sha256": h}
    for h, (cls, md5) in gone.items():
        entries[h] |= {"class": cls} | ({"md5": md5} if md5 else {}) | ({} if h in found.delete else {"known_by": "place"})
        if h in found.delete:
            entries[h].pop("known_by", None)
    for h, md5 in found.keep.items():
        entries[h] |= {"md5": md5} if md5 else {}
    t["objects"] = [e for h, e in entries.items() if h in gone]
    t["kept"] = [e for h, e in entries.items() if h not in gone and h not in request.not_partner_data]
    for m in sorted(set(found.local_md5) - set(by_md5)):
        n += 1
        by_md5[m] = {"id": f"obj_{n:06d}", "md5": m}
    t["place_md5"] = [by_md5[m] | {"class": cls} for m, cls in found.local_md5.items()]


# ---------------------------------------------------------------- section 5: claims and bundles


_CLAIM = re.compile(r"^### +(\S+).*?(?=^#{1,3} |\Z)", re.M | re.S)
_STATUS = re.compile(r"(\*\*Status:\*\* +)`[A-Z_]+`(?: \(tombstone `[^`]*`\))?")


def dependent_claims(ledger, found):
    """The claims that cite one of these jobs or files, by job ID or full SHA-256."""
    cites = re.compile(r"(?<![A-Za-z0-9_-])(?:%s)(?![A-Za-z0-9_-])" % "|".join(
        re.escape(x) for x in sorted(found.jobs | found.downstream | set(found.delete) | set(found.keep))), re.I)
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
    private: Path                               # the full records, on the owner's restricted volume

    @property
    def deletions(self):
        return Path(self.registry, "deletions")


def coded_jobs(request, world):
    """(the jobs whose private lists or merged definitions carry one of the partner's codes (A-101), also if they were refused or never
    ended; every job that has such a list or definition with its codes)"""
    out, every = set(), set()
    for p in world.places:
        items = attempt(p.scan) if p.kind == "cloud" else []
        if isinstance(items, list):
            out |= {coded_job(i) for i in items if of_partner(i, request)}
            every |= {coded_job(i) for i in items if i.codes is not None}
    return out - {None}, every - {None}


def find(request, world):
    """Follows the manifests and the coordinator's records until nothing new turns up. Returns (Found, {job: is it running})."""
    manifests = [parse_manifest(m) for m in world.manifests]
    _, tombstones = read_tombstones(world.deletions, world.private)
    old = tombstones.get(request.request_id)
    known = old.get("jobs", []) if old else []
    (coded, every), explained = coded_jobs(request, world), {o["sha256"] for t in tombstones.values() for o in t["objects"] + t["kept"]}
    found, named = trace(request, manifests, coded, known, explained), set()
    while True:
        running = world.jobs.using(set(request.source_ids), set(found.delete))
        _need(all(_is(JOB_ID, j) for j in running), "the coordinator gave an unusable job ID")
        if set(running) <= named:
            break
        named |= set(running)
        found = trace(request, manifests, named | coded, known, explained)
    running = {j: on for j, on in running.items() if j in found.jobs}
    found.known = {m.job_id for m in manifests} | every | set(world.jobs.known())
    # What an earlier run recorded still counts: the manifests it came from may be gone by now
    for o in old.get("place_md5", []) if old else []:
        found.local_md5.setdefault(o["md5"], o["class"])
    for o in old["objects"] if old else []:
        if o["sha256"] not in request.not_partner_data:
            where = found.local if o.get("known_by") == "place" else found.delete
            where.setdefault(o["sha256"], [o.get("class", "B"), o.get("md5")])
    if request.class_c == "keep":
        for t in tombstones.values():           # kept by an earlier request of the same partner, if there was one
            for o in t["kept"] if set(t["datasets"]) & request.source_ids else []:
                found.keep.setdefault(o["sha256"], o.get("md5"))
    clash = sorted({m for _, m in found.delete.values() if m} & request.not_partner_data)
    _need(not clash, f"not_partner_data names by MD5 {len(clash)} files that the request or a job manifest names by SHA-256 as the "
          "partner's. List their SHA-256 instead, after checking whose they are. Nothing was changed")
    found.local = {h: v for h, v in found.local.items() if h not in found.delete}
    found.local_md5 = {m: c for m, c in found.local_md5.items() if m not in known_md5s(found) and m not in request.not_partner_data}
    found.keep = {h: m for h, m in found.keep.items() if h not in found.delete and h not in request.not_partner_data}
    return found, running


def look(place, request, found):
    """Everything execute() would act on in one place."""
    items = place.scan()
    if place.kind == "logs":
        s = select_logs(items, found)
    else:
        s = select(items, request, found, place.kind, place.name in RESTRICTED)
    links = place.links()
    s.links, s.outside = len(links), [key for key, stays in links if not stays]
    before = [data for _, data in place.manifests()]
    after = [strip_manifest(data, request, found) for data in before]
    s.lines = sum(n for _, n in after)
    # A manifest has it in the partner's folder, but neither the request nor a job names it: whose is it? Without this the line would go and
    # the object stay
    forgotten = set(manifest_hashes(before).values()) - set(manifest_hashes([data for data, _ in after]).values()) - {EMPTY}
    forgotten -= found.delete.keys() | found.keep.keys() | request.not_partner_data
    s.shared += [i for i in items if i.sha256 in forgotten and i not in s.targets + s.shared + s.kept_inside]
    return s


def survey(request, world, found):
    """{place name: Selection, or None if it can't be read}. Twice, because a file known only by its place may have a twin in a place
    that was read before it. The dry run and execute() both start from this, so they can't differ."""
    for final in (False, True):
        out = {p.name: attempt(look, p, request, found) for p in world.places}
        out = {name: s if isinstance(s, Selection) else None for name, s in out.items()}
        for s in out.values() if not final else []:
            if s:
                learn(s, request, found)
    return out


def state_of(place, request, found):
    """None if the place is clean, or why it isn't."""
    s = look(place, request, found)
    if s.kept_inside:
        return "kept_class_c_inside"
    if place.has_key(request.partner):
        return "key_remains"
    return ("remains" if s.targets else "shared" if s.shared or s.clash else "unidentified" if s.unidentified else
            "manifest_lines" if s.lines else "link_outside" if s.outside else None)


def clear(place, request, found, record):
    """Deletes the partner's copies in one place, then looks again. None if it is clean, or why it isn't."""
    learn(look(place, request, found), request, found)
    s = look(place, request, found)
    if s.kept_inside:                           # destroying the volume would take these too: the owner has to move them first
        return "kept_class_c_inside"
    if s.shared or s.clash:                     # possible only if a place couldn't be read when the run started
        return "shared"
    record()                                    # the record first, then the deletion
    if place.has_key(request.partner):
        place.destroy_key(request.partner)
        s = look(place, request, found)
    for it in s.targets if place.deletes else []:
        place.delete(it)
    why = state_of(place, request, found)
    if why != "manifest_lines":                 # something is still here, or can't be identified: the lines stay, they may be its only trace
        return why
    for key, data in place.manifests():
        new, removed = strip_manifest(data, request, found)
        if removed:
            place.replace_manifest(key, manifest_key(key, new), new)
    return state_of(place, request, found)


def attempt(step, *args):
    try:
        return step(*args)
    except Unavailable:
        return "unavailable"
    except (PlaceError, OSError):
        return "error"


def execute(request, world, today):
    """Runs the procedure as far as it can get. Returns the private record, and the text for the partner once its status is CLOSED (None
    until then, and None if it was closed before and is still clean)."""
    # 1. Everything that can refuse does so before anything changes
    needed = REQUIRED_PLACES | (CUSTODIAN if request.sealed_data else {})
    names = [p.name for p in world.places]
    _need(len(set(names)) == len(names) and all(_is(PLACE_NAME, n) for n in names), "two places have the same name, or one is unusable")
    _need({p.name: p.kind for p in world.places}.items() >= needed.items(), "a place the plan names is missing or of the wrong kind")
    _need(all(p.kind in ORDER for p in world.places), "a place has an unknown kind")
    check_registry(request, world.registry, withdrawn=True)
    git, private = read_tombstones(world.deletions, world.private)
    git_path = world.deletions / f"{request.request_id}.yaml"
    path = Path(world.private, f"{request.request_id}.yaml")
    old = private.get(request.request_id)
    if not git.get(request.request_id, {"private_record": True})["private_record"]:
        path.unlink(missing_ok=True)            # left if the last run was cut short after closing
        raise Refused("this request is closed and its hashes were not kept: use a new request")
    if old:
        _need(old["datasets"] == sorted(request.source_ids) and old["class_c"] == request.class_c, "another request has used this ID")

    # 2. Stop use
    try:
        found, running = find(request, world)
        traced = set(found.jobs)
        _need(not found.unexplained, f"{len(found.unexplained)} inputs of jobs, under the partner's records or of unknown origin, are neither "
              "in objects nor in not_partner_data; the dry run with --list shows them")
        surveyed = [s for s in survey(request, world, found).values() if s]
        c = sum(len(s.clash) for s in surveyed)
        _need(not c, f"not_partner_data names by MD5 {c} files that the request or a job manifest names by SHA-256 as the partner's. "
              "List their SHA-256 instead, after checking whose they are. Nothing was changed")
        n = sum(len(s.shared) for s in surveyed)
        _need(not n, f"{n} files elsewhere are the same as files in the partner's storage, job folders or manifest lines that nothing names. List each hash in "
              "objects if it is the partner's, or in not_partner_data; the dry run with --list shows them. Nothing was changed")
        n = len(found.read_elsewhere())
        _need(not n, f"{n} files in the partner's storage or job folders, which nothing names, were read by other jobs. List each hash in "
              "objects if it is the partner's, or in not_partner_data; the dry run with --list shows them. Nothing was changed")
        ledger = Path(world.ledger).read_bytes().decode("utf-8")
        claims = dependent_claims(ledger, found)
        for job in sorted(j for j, on in running.items() if on):
            world.jobs.cancel(job)
        again, running = find(request, world)
        _need(not any(running.values()), "a job that uses the data is still running; nothing was deleted")
        found.known |= again.known
        _need(again.jobs == traced, "new jobs used the data meanwhile; nothing was deleted. Run it again")
    except Unavailable:
        raise Refused("the coordinator can't be reached, so use can't be stopped; nothing was deleted") from None

    # 3. The tombstone, then the claims
    places = sorted(world.places, key=lambda p: ORDER.index(p.kind))
    t = old or {"request_id": request.request_id, "status": "DELETION_PENDING", "reason_category": request.reason_category,
                "datasets": sorted(request.source_ids), "class_c": request.class_c, "reappeared_on": [], "claims": [], "objects": [],
                "kept": [], "locations": []}
    was_closed = t["status"] == "CLOSED"
    t |= {"requested_on": str(request.requested_on), "approved_on": str(request.approved_on), "due": str(request.due),
          "jobs": sorted(found.jobs), "claims": sorted(set(t["claims"]) | set(claims))}

    def record():
        """The private record first, then the Git file."""
        merge_objects(t, request, found)
        t["jobs"] = sorted(found.jobs)
        write_atomic(path, yaml.safe_dump(check_tombstone(t), sort_keys=False).encode("utf-8"))
        write_git(True)

    def write_git(private_record):
        g = {k: t.get(k) for k in ("request_id", "status", "requested_on", "approved_on", "due", "closed_on", "claims")}
        write_atomic(git_path, yaml.safe_dump(check_git_file(g | {"private_record": private_record}), sort_keys=False).encode("utf-8"))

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
        _need(why & {"remains", "key_remains", "kept_class_c_inside", "manifest_lines"},
              "this request is closed, and today not every place could be checked")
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
    if found.jobs != traced or found.read_elsewhere():      # learned on the way: the next run follows it from the start
        return t, None
    t |= {"status": "CLOSED", "closed_on": str(today)}
    message = confirmation(request, t)
    if request.hashes_may_be_kept:
        record()
    else:                                       # A-096: no private record. The Git file goes first, so that it never points at nothing
        write_git(False)
        path.unlink()
    return t, message


def confirmation(request, t):
    """The text of step 7's message to the partner, for the owner to check and send."""
    n = Counter(o["class"] for o in t["objects"] + t.get("place_md5", []))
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

    def known(self):
        return set()


def dry_run(request, world, out=print, names=False):
    """Reads and counts. Changes nothing. With `names`, also lists every copy it would delete: private, so for the owner's screen only."""
    check_registry(request, world.registry, withdrawn=False)
    found, running = find(request, world)
    n = Counter(cls for cls, _ in found.delete.values())
    out(f"DRY RUN of {request.request_id}: nothing is changed. Due {request.due}.")
    out(f"different files to delete: A {n['A']}, B {n['B']}, C {n['C']}; class C to keep: {len(found.keep)}; jobs: {len(found.jobs)}, "
        f"running: {sum(running.values())}")
    out(f"claims to withdraw: {', '.join(dependent_claims(Path(world.ledger).read_text(encoding='utf-8'), found)) or 'none'}")
    if found.unexplained:
        out(f"to settle: {len(found.unexplained)} inputs of jobs, under the partner's records or of unknown origin")
    seen = survey(request, world, found)
    if found.read_elsewhere():
        out(f"to settle: {len(found.read_elsewhere())} files in the partner's storage or job folders that nothing names and other jobs read")
    for h in sorted(found.unexplained | found.read_elsewhere()) if names else []:
        out(f"    settle an input {h} of {', '.join(sorted(found.readers[h]))}")
    for name, s in seen.items():
        if s is None:
            out(f"{name}: can't be read in full")
            continue
        out(f"{name}: {len(s.targets)} copies to delete, {len(s.unidentified)} that can't be identified, {len(s.kept_inside)} kept files inside "
            f"the partner's own storage, {len(s.shared)} to settle (objects or not_partner_data), {s.lines} manifest lines to remove, "
            f"{s.links} links, {len(s.outside)} of them to outside what was scanned, "
            f"{len(s.clash)} named as the partner's by SHA-256 while not_partner_data has their MD5 (the run refuses)")
        for it in s.targets if names else []:
            out(f"    delete {it}")
        for it in s.shared if names else []:
            out(f"    settle {it} {it.sha256 or it.md5}")
        for it in s.unidentified if names else []:
            out(f"    unidentified {it}")
        for key in s.outside if names else []:
            out(f"    link {key}")
        for it in s.clash if names else []:
            out(f"    clash {it} {it.sha256 or it.md5} (list its SHA-256 instead of the MD5, after checking whose it is)")
    missing = set(REQUIRED_PLACES | (CUSTODIAN if request.sealed_data else {})) - {p.name for p in world.places}
    out(f"NOT looked at: {', '.join(sorted(missing)) or 'none'}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Dry run of a partner's deletion request (plan section 2d).")
    p.add_argument("request")
    p.add_argument("--approval", required=True)
    p.add_argument("--private", required=True, help="folder of the private records, on the restricted volume, outside Git")
    p.add_argument("--manifests", required=True, help="folder with the job manifests, searched for manifest.json")
    p.add_argument("--folder", action="append", default=[], metavar="mac=DIR", help="a folder to scan on the Mac or the PC")
    p.add_argument("--repo", help="a Git repository, whose whole history is searched")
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
        if a.repo:
            places.append(GitPlace(a.repo))
        dry_run(request, World(places, _NoCoordinator(), manifests, Path(a.registry), Path(a.ledger), Path(a.private)), names=a.list)
        print("The coordinator wasn't asked, so unfinished jobs that used the data aren't counted.")
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
