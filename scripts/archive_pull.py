#!/usr/bin/env python3
"""Archive export, monthly check and restore (plan section 2d; A-069, A-071, A-072, A-084, A-091; claim P-0.14).

Pulls finished work from Google Cloud onto the encrypted archive drive, proves each copy by SHA-256, makes the second
copy in `strathe-store`, and restores from the drive alone. The owner runs it, on the Mac. Nothing here deletes a cloud
object, and nothing is ever overwritten on the drive or in the cloud.

  python scripts/archive_pull.py --config PRIVATE.json COMMAND
    status                       what is ARCHIVE_PENDING, ONE_COPY, CHECK OVERDUE or SAFE; reminders, the export deadline
    export [--tier T] [--job J]  ended jobs: open results, or (--tier restricted) restricted ones
    weekly | sealed              T1 reports, ledger and billing | the sealed set's ciphertext
    repo --clone DIR             a full git bundle, the proof ledger and the plan
    image --ref R --lock F       one container image, by digest
    partner --record ID          confirm that a partner's cloud copy matches the archived original
    check [--sample N]           monthly: re-read every file, repair from the second copy, compare the second copy
    reads --gcs-log F --since D --until D    our read log against Cloud Storage's own (P-0.14 a3)
    cleanup --job J --retention-days N       which cloud objects may be deleted. It lists them; it deletes nothing
    scan                         look for keys, tokens and credentials (P-0.14 f)
    rebuild --group G --dest DIR a lost drive, or a trial of it: one volume from the second copy into an empty folder. Every
                                 file is named as good, damaged, missing or not listed; --manifest-only brings only that file
  python scripts/archive_pull.py restore --root DIR [--open-root DIR] --job J --dest DIR    from the drive alone: no
                                 config, no cloud. A restricted job's image is on the open volume: --open-root

Every command that copies, repairs or restores reads the deletion requests first. Once one has a private record (A-096),
give --private-deletions, the folder on the owner's private volume that holds those records.

An export, in the plan's order: check the drive (volume ID, encryption, ownership, room for the job plus 10%); copy into
incoming/; flush to the disk, read back and compare; move into place in one step, mark read-only, add to MANIFEST.sha256;
write a create-only receipt; make the second copy, read it back and compare. Any step can be interrupted and run again.

What SAFE means (T0-14B): every object that the job's or source's folder in the bucket holds now, and every file that the
job's own manifest names, is on the drive and in the second copy, unless it was deleted on request, and each was read and
compared no longer ago than MAX_AGE. The date of the oldest proof is given with it. After that it is CHECK OVERDUE, and also
if the computer's clock was wrong: the proof's date is later than now, or than a line that was written after it.
A bucket's objects are create-only (plan 2c), so an export notices an exchanged one only by its size, or by its MD5 if
the job's manifest and the bucket's listing both give one. The clean-up compares the content itself, because a deletion
can't be undone.

Whose volume a restricted job goes to (A-072): its definition.json carries the partners' registry codes in its metadata
(A-101), as CODES says. Without them the job is refused, because inputs of our own have no record that names a partner.
If the codes are corrected after an export, the next one brings the job to the right volume too. check, status and export
then say ON MORE THAN ONE VOLUME; check sees only attached volumes, the other two also the names of the job's receipts.

If every command refuses a volume because a file "doesn't have its SHA-256; run the check", and the check says so too, the
file was damaged between an export that was cut off and its recovery. The cloud still has it. On that volume:
  1. open incoming/<unit>/commit.json; its "entries" are the files that this export brought;
  2. move those that MANIFEST.sha256 doesn't list, and then the folder incoming/<unit>, to a place outside the volume;
  3. run the check. If it names a file as damaged that the second copy doesn't have either, move that file out too and
     take its line out of MANIFEST.sha256, but only if the file is still in its bucket;
  4. run the export again, and then the check. Delete what you moved only once they say SAFE and healthy.

Each volume has its own MANIFEST.sha256, because a manifest names every file and partner names stay off the open volume.
The private config (outside Git) is described at load_config(). The second copy uses the same buckets, folders and
rclone encryption as T0-01's scripts/archive/archive_copy.py, so either tool can read what the other wrote.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import dataclasses
import datetime as dt
import getpass
import hashlib
import io
import json
import os
import plistlib
import random
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import types
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

try:
    import fcntl
except ImportError:                                     # Windows: only the tests run there
    fcntl = None
    import msvcrt

OPEN, RESTRICTED = "open", "restricted"
RESULTS = {OPEN: "strathe-results", RESTRICTED: "strathe-results-restricted"}
PARTNER_BUCKET, SEALED_BUCKET = "strathe-data-partner", "strathe-sealed"
COPY_OPEN, COPY_RESTRICTED = "strathe-archive-open", "strathe-archive-restricted"   # in strathe-store; T0-01's names
COPY_OPEN_PREFIX = "Strathe_Data"
MANIFEST = "MANIFEST.sha256"
MANIFESTS_DIR = "_manifests"                            # in the second copy
INCOMING, RUNS = "incoming", "04_cloud/archive_runs"    # our working folder and our own logs: not in the manifest
# Inside a results bucket (plan 2c): results/<job_id>/, results/ci/ (T1 reports, open bucket only) and ledger/
JOBS, REPORTS, LEDGER = "results/", "results/ci/", "ledger/"
RECEIPTS = "ledger/archive"
NOT_JOBS = {"ci", "ledger", "results"}                  # never a job's ID: a folder of that name is something else
REMIND_DAYS, DEADLINE_DAYS = 7, 14                      # plan 2d
MAX_AGE = dt.timedelta(days=31)                         # a proof counts this long: 2d's check is monthly, a month has 31 days
RECORD, DEFINITION = "NO_MANIFEST.json", "definition.json"            # in a job's folder (A-101, A-103)
CODES = "registry-codes"          # the metadata field of definition.json (A-101): a JSON list, [] for none
GONE = "GONE"                                           # neither in the bucket nor on the volume that its receipt names
SAFE, ONE_COPY, PENDING, OVERDUE, ENDED = "SAFE", "ONE_COPY", "ARCHIVE_PENDING", "CHECK OVERDUE", "ENDED_WITHOUT_RESULT"
CHUNK = 1 << 20
READBACK_BATCH = 4 << 30                                # second copy: read back this much at a time
HEX64 = re.compile(r"[0-9a-f]{64}")
HEX32 = re.compile(r"[0-9a-f]{32}")
JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
PARTNER, PARTNER_RECORD = re.compile(r"partner_[a-z]"), re.compile(r"(partner_[a-z])_[a-z0-9]+")     # as in T0-15A
MIN_PASSPHRASE = 20                                     # as in T0-01
GROUP = re.compile(r"[a-z][a-z0-9_]{0,31}")
OS_FILES = re.compile(r"\.DS_Store|\._.*|\.Spotlight-V100|\.fseventsd|\.Trashes|\.TemporaryItems|"
                      r"\.DocumentRevisions-V100|\.apdisk|\.lock")


class Refused(Exception):
    """A check failed. Nothing more is done for this unit, and what was already archived stays as it is."""


class DriveGone(Refused):
    """The drive isn't the one we started with, or isn't there. Stops the whole run, not one job."""


# ---------------------------------------------------------------- files on the drive


def _uncached(f) -> None:
    """Ask the system not to serve this file from memory: a copy only checked in memory isn't checked (plan 2d)."""
    if fcntl and hasattr(fcntl, "F_NOCACHE"):
        fcntl.fcntl(f.fileno(), fcntl.F_NOCACHE, 1)
    elif hasattr(os, "posix_fadvise"):
        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)


def flush_to_disk(f) -> None:
    f.flush()
    if fcntl and hasattr(fcntl, "F_FULLFSYNC"):         # macOS: fsync alone leaves data in the drive's own cache
        fcntl.fcntl(f.fileno(), fcntl.F_FULLFSYNC)
    else:
        os.fsync(f.fileno())


def flush_folder(path: Path) -> None:
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def read_manifest(path: Path) -> dict[str, str]:
    try:
        return parse_manifest(path.read_text(encoding="utf-8"))
    except (Refused, UnicodeDecodeError) as e:
        why = e if isinstance(e, Refused) else f"{MANIFEST} is damaged: it isn't UTF-8"
        raise Refused(f"{why}. The second copy holds earlier states of this file: rebuild --manifest-only brings the "
                      "newest one") from None


def disk_hashes(path: Path, *algorithms: str) -> list[str]:
    hs = [hashlib.new(a) for a in algorithms]
    with open(path, "rb", buffering=0) as f:
        _uncached(f)
        while block := f.read(CHUNK):
            for h in hs:
                h.update(block)
    return [h.hexdigest() for h in hs]


def disk_hash(path: Path, algorithm: str = "sha256") -> str:
    return disk_hashes(path, algorithm)[0]


def write_whole(path: Path, data: bytes) -> None:
    """Replace a file in one step, so a crash leaves the old one or the new one, never half of one."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        flush_to_disk(f)
    os.replace(tmp, path)
    flush_folder(path.parent)


def append_lines(path: Path, records) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    torn = path.exists() and path.stat().st_size and not path.read_bytes().endswith(b"\n")
    with open(path, "ab") as f:
        f.write(b"\n" if torn else b"")                 # the drive was unplugged in the middle of the last line
        f.write("".join(json.dumps(r, sort_keys=True) + "\n" for r in records).encode())
        flush_to_disk(f)


def read_lines(path: Path) -> list[dict]:
    """One of our JSON-lines logs. A line cut short (the drive was unplugged while writing it) is skipped. In the read log
    that can only make a read look unlogged. In health.jsonl it can hide a failed proof: see Archive._health()."""
    out = []
    for line in path.read_bytes().split(b"\n") if path.exists() else []:
        with contextlib.suppress(ValueError):
            out.append(json.loads(line))
    return out


def safe_rel(name: str) -> str:
    """An object name as a path on the drive. Refuses one that could leave its folder or break the manifest."""
    parts = name.split("/")
    if (not name or "\\" in name or ":" in name or any(p in ("", ".", "..") for p in parts)
            or any(unicodedata.category(c) == "Cc" for c in name)):
        raise Refused(f"object name {name!r} can't be a file on the drive")
    return name


def is_manifest(name: str) -> bool:
    """A name that this script or T0-01's gives to a manifest or its classes in the second copy. Any other there is a file."""
    return re.fullmatch(MANIFESTS_DIR + r"/(MANIFEST\.(open\.)?[0-9a-f]{16}\.sha256|CLASSES\.[0-9a-f]{16}\.[0-9a-f]{16}\.json)", name) is not None


def is_safe(name: str) -> bool:
    try:
        return bool(safe_rel(name))
    except Refused:
        return False


def parse_manifest(text: str) -> dict[str, str]:
    """`shasum -a 256` output -> {relative path: sha256}."""
    out: dict[str, str] = {}
    for n, line in enumerate(text.split("\n"), 1):
        line = line.rstrip("\r")
        if not line.strip():
            continue
        m = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](?:\./)?(.+)", line)
        if not m:
            raise Refused(f"{MANIFEST} line {n} isn't '<sha256>  <path>'")
        rel = safe_rel(m.group(2))
        if rel in out:
            raise Refused(f"{MANIFEST} line {n}: path listed twice")
        out[rel] = m.group(1).lower()
    return out


# ---------------------------------------------------------------- the drive


@dataclass(frozen=True)
class DriveInfo:
    volume_uuid: str
    encrypted: bool
    ownership: bool
    writable: bool
    free: int


def drive_from_plist(data: bytes, free: int) -> DriveInfo:
    """`diskutil info -plist`. A missing key counts as "no": an unencrypted volume must never look encrypted."""
    d = plistlib.loads(data)
    encrypted = (d.get("Encryption") is True and d.get("EncryptionThisVolumeProper") is True
                 and d.get("CryptoMigrationOn") is not True)          # still converting: parts are in clear
    return DriveInfo(str(d.get("VolumeUUID", "")), encrypted, d.get("GlobalPermissionsEnabled") is True,
                     d.get("WritableVolume") is True, free)


def read_drive(root: Path) -> DriveInfo:
    mount = Path(os.path.realpath(root))
    while not os.path.ismount(mount):
        mount = mount.parent
    r = subprocess.run(["diskutil", "info", "-plist", str(mount)], capture_output=True)
    if r.returncode:
        raise DriveGone(f"diskutil can't describe {mount}")
    return drive_from_plist(r.stdout, shutil.disk_usage(root).free)


# ---------------------------------------------------------------- config, rights and tombstones


@dataclass(frozen=True)
class Volume:
    group: str                                          # "open", or a restricted group such as partner_a
    uuid: str
    root: Path

    @property
    def tier(self) -> str:
        return OPEN if self.group == OPEN else RESTRICTED


@dataclass
class Config:
    volumes: dict[str, Volume]
    accounts: dict[str, str]
    private_group: str
    records: dict[str, str]
    weekly: list[dict]
    trial_end: dt.date


def load_config(text: str) -> Config:
    """The private config, JSON, kept outside Git because it names partner groups:
      volumes        {group: {"uuid": volume ID, "root": folder}}; "open" is the open volume, the others are restricted
      accounts       {"open": sa-archive-open's address, "restricted": sa-archive-restricted's}
      private_group  the restricted volume for the owner's own data, the sealed ciphertext and the restricted read log
      records        {data-rights record ID: group}, every record of every partner, such as partner_a_pool: partner_a.
                     All of one partner's records go to that partner's one volume
      weekly         optional [{"bucket", "prefix", "dest"}], such as billing, besides T1 reports and the ledger, which are
                     always exported
      trial_end      the Free Trial's last day, YYYY-MM-DD
    """
    try:
        raw = json.loads(text)
        volumes = {g: Volume(g, v["uuid"], Path(v["root"])) for g, v in raw["volumes"].items()}
        weekly = [{"bucket": RESULTS[OPEN], "prefix": p, "dest": d}
                  for p, d in ((REPORTS, "04_cloud/ci"), (LEDGER, "04_cloud/ledger"))]
        weekly += [w for w in raw.get("weekly") or [] if w not in weekly]
        cfg = Config(volumes, dict(raw["accounts"]), raw["private_group"], dict(raw["records"]), weekly,
                     dt.date.fromisoformat(raw["trial_end"]))
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise Refused(f"config: {type(e).__name__}: {e}") from None
    if set(cfg.accounts) != {OPEN, RESTRICTED} or cfg.accounts[OPEN] == cfg.accounts[RESTRICTED]:
        raise Refused("config: two different accounts are needed, one open and one restricted (A-071)")
    if OPEN not in volumes or not all(GROUP.fullmatch(g) for g in volumes):
        raise Refused('config: volumes need "open", and group names of lowercase letters, digits and _')
    if not all(v.uuid for v in volumes.values()) or len({v.uuid.upper() for v in volumes.values()}) != len(volumes):
        raise Refused("config: each volume needs its own volume ID")
    if cfg.private_group == OPEN or cfg.private_group not in volumes:
        raise Refused("config: private_group must be a restricted volume")
    if any(g in (OPEN, cfg.private_group) or g not in volumes for g in cfg.records.values()):
        raise Refused("config: each partner record needs that partner's own restricted volume")
    for r, g in cfg.records.items():
        m = PARTNER_RECORD.fullmatch(r)
        if not PARTNER.fullmatch(g) or not m or m.group(1) != g:
            raise Refused(f"config: record {r} can't be on the volume of {g}: a volume holds one partner's records only, "
                          "so that it can be destroyed without touching another's (A-072)")
    for w in cfg.weekly:
        if w.get("bucket") in (RESULTS[RESTRICTED], PARTNER_BUCKET, SEALED_BUCKET) or \
                w.get("dest") not in ("04_cloud/ci", "04_cloud/ledger", "04_cloud/billing"):
            raise Refused("config: weekly exports are open data, into 04_cloud/ci, ledger or billing")
    return cfg


class _Yaml(yaml.SafeLoader):
    """Safe YAML that refuses a repeated key: the second would silently replace the first."""


def _mapping(loader, node):
    keys = [loader.construct_object(k) for k, _ in node.value]
    if len(set(map(str, keys))) != len(keys):
        raise yaml.YAMLError("a key is repeated")
    return dict(zip(keys, (loader.construct_object(v, deep=True) for _, v in node.value)))


_Yaml.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _deletion_files(folder: Path) -> dict[str, dict]:
    """{request ID: its content}. A file that can't be read stops the run."""
    out: dict[str, dict] = {}
    for p in sorted(folder.iterdir()) if folder.is_dir() else []:
        if p.name in ("README.md", ".gitkeep") or p.name.endswith(".yaml.tmp") or OS_FILES.fullmatch(p.name):
            continue                                    # .yaml.tmp: T0-15A was cut short before it took effect
        try:
            if p.suffix != ".yaml":
                raise ValueError("isn't a .yaml file")
            d = yaml.load(p.read_text(encoding="utf-8"), Loader=_Yaml)
            if not isinstance(d, dict) or str(d.get("request_id")) != p.stem:
                raise ValueError("request_id isn't the file's name")
            out[p.stem] = d
        except (OSError, ValueError, yaml.YAMLError) as e:
            raise Refused(f"tombstone {p.name} can't be read ({type(e).__name__}: {e}); nothing is copied or "
                          "repaired until it can") from None
    return out


class Deleted(dict):
    """{sha256: request ID} of everything deleted on request. A file that T0-15A knew only from a bucket's listing has
    no SHA-256 in the private record, only an MD5 (`place_md5`). Once a file is recognised by it, its SHA-256 counts too."""

    def __init__(self, shas=(), md5s=()):
        super().__init__(shas)
        self.md5s = dict(md5s)

    def meet(self, sha: str | None, md5: str | None) -> bool:
        """Is the file with these hashes deleted? Either may be unknown."""
        if md5 in self.md5s and sha:
            self.setdefault(sha, self.md5s[md5])
        return sha in self or md5 in self.md5s

    def holds(self, sha: str, path: Path) -> bool:
        """The same for a file on a disk, whose MD5 is read only if some request needs it."""
        return sha in self or bool(self.md5s) and path.is_file() and self.meet(sha, disk_hash(path, "md5"))


def load_tombstones(registry: Path, private: Path | None = None) -> Deleted:
    """The hashes of everything deleted on request (A-072, A-096). Git's data_registry/deletions/ says which
    requests exist; the hashes are in the private record of the same name, never in Git. If a private record that Git
    names is missing or unreadable, for example because its volume isn't attached, the run stops: going on could bring
    deleted data back. A private record that Git doesn't name yet counts too, because it is written first."""
    if not registry.is_dir():
        raise Refused(f"no data registry at {registry}, so deletion requests can't be read")
    if private is not None:
        if not private.is_dir():
            raise Refused("the folder of private tombstone records isn't there: attach the private volume. Nothing is "
                          "copied, repaired or restored without it")
        real = Path(os.path.realpath(private))
        if any((p / ".git").exists() for p in (real, *real.parents)):
            raise Refused("the private deletion records are inside a Git working tree; they must never be in Git (A-096)")
    known = _deletion_files(registry / "deletions")
    records = _deletion_files(private) if private is not None else {}
    for request, d in known.items():
        if not isinstance(d.get("private_record"), bool) or {"objects", "place_md5"} & set(d):
            raise Refused(f"tombstone {request} must say private_record: true or false, and hold no hashes (A-096)")
        if d["private_record"] and request not in records:
            raise Refused(f"the private record of tombstone {request} isn't there: attach the private volume and give "
                          "--private-deletions. Nothing is copied, repaired or restored without it")
    out = Deleted()
    for request, d in records.items():
        try:
            hashes = [o["sha256"].lower() for o in d["objects"]]
            if not isinstance(d["objects"], list) or not all(HEX64.fullmatch(h) for h in hashes):
                raise ValueError("a sha256 isn't 64 hex digits")
            by_place = d.get("place_md5", [])                       # not `kept`: the agreement lets us keep those
            md5s = [o["md5"].lower() for o in by_place]
            if not isinstance(by_place, list) or not all(HEX32.fullmatch(h) for h in md5s):
                raise ValueError("an md5 in place_md5 isn't 32 hex digits")
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            raise Refused(f"the private record of tombstone {request} can't be used ({type(e).__name__}: {e})") from None
        out.update(dict.fromkeys(hashes, request))
        out.md5s.update(dict.fromkeys(md5s, request))
    return out


def archive_allowed(registry: Path, record: str) -> bool:
    """Does the data-rights record allow archive copies? No record, or anything but "allowed", means no (A-071)."""
    p = registry / "sources" / f"{record}.yaml"
    if not re.fullmatch(r"[a-z][a-z0-9_]*", record) or not p.is_file():
        return False
    try:
        d = yaml.load(p.read_text(encoding="utf-8"), Loader=_Yaml)
    except (OSError, ValueError, yaml.YAMLError):
        return False
    if not isinstance(d, dict) or d.get("source_id") != record:
        return False
    permissions = d.get("permissions")
    return (permissions if isinstance(permissions, dict) else d).get("archive_copies") == "allowed"


# ---------------------------------------------------------------- Google Cloud Storage and the registry


@dataclass(frozen=True)
class Obj:
    name: str
    size: int
    md5: str | None = None                              # hex; Cloud Storage has none for composite objects
    created: str = ""
    generation: str = ""
    meta: dict[str, str] = field(default_factory=dict)  # custom metadata, which a listing brings along


class Exists(Exception):
    """A create-only write found an object already there."""


class Token:
    """A short-lived token for one archive account, by impersonation. Kept in memory only; never printed or stored."""

    def __init__(self, account: str, run=subprocess.run, clock=time.monotonic):
        self.account, self._run, self._clock, self._value, self._at = account, run, clock, None, 0.0

    def __call__(self) -> str:
        if self._value is None or self._clock() - self._at > 40 * 60:           # Google's tokens last an hour
            r = self._run(["gcloud", "auth", "print-access-token", f"--impersonate-service-account={self.account}"],
                          capture_output=True, text=True)
            if r.returncode or not r.stdout.strip():
                raise Refused(f"gcloud gave no token for {self.account}; sign in first")
            self._value, self._at = r.stdout.strip(), self._clock()
        return self._value


class _NoAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.remove_header("Authorization")          # never hand our token to another host
        return new


_HTTP = urllib.request.build_opener(_NoAuthOnRedirect)


class GcsStore:
    """The three calls we need from Cloud Storage's JSON API: list, read, create-only write. There is no delete."""

    def __init__(self, token: Callable[[], str], base: str = "https://storage.googleapis.com"):
        self.token, self.base = token, base

    def _open(self, url: str, data: bytes | None = None):
        req = urllib.request.Request(self.base + url, data=data, headers={
            "Authorization": f"Bearer {self.token()}", "Content-Type": "application/octet-stream"})
        try:
            return _HTTP.open(req, timeout=120)
        except urllib.error.HTTPError as e:
            if e.code == 412:
                raise Exists from None
            raise Refused(f"Cloud Storage answered {e.code} for {urllib.parse.urlsplit(url).path}") from None
        except OSError as e:
            raise Refused(f"Cloud Storage can't be reached: {e}") from None

    def _pages(self, bucket: str, **query):
        page = ""
        while page is not None:
            q = urllib.parse.urlencode({**query, **({"pageToken": page} if page else {})})
            with self._open(f"/storage/v1/b/{bucket}/o?{q}") as r:
                d = json.load(r)
            yield d
            page = d.get("nextPageToken")

    def list(self, bucket: str, prefix: str) -> list[Obj]:
        return [Obj(o["name"], int(o["size"]), base64.b64decode(o["md5Hash"]).hex() if "md5Hash" in o else None,
                    o["timeCreated"], str(o["generation"]), dict(o.get("metadata") or {}))
                for d in self._pages(bucket, prefix=prefix) for o in d.get("items", [])]

    def level(self, bucket: str, prefix: str) -> tuple[list[str], list[str]]:
        """What is directly under a prefix, by name: (folders, objects)."""
        pages = list(self._pages(bucket, prefix=prefix, delimiter="/"))
        return ([p[len(prefix):-1] for d in pages for p in d.get("prefixes", [])],
                [o["name"][len(prefix):] for d in pages for o in d.get("items", []) if o["name"] != prefix])

    def read(self, bucket: str, name: str):
        with self._open(f"/storage/v1/b/{bucket}/o/{urllib.parse.quote(name, safe='')}?alt=media") as r:
            left = int(r.headers["Content-Length"]) if r.headers["Content-Length"] else None
            while block := r.read(CHUNK):
                yield block
                left = left if left is None else left - len(block)
            if left:                                    # http.client doesn't complain about a body cut short
                raise Refused(f"gs://{bucket}/{name}: the download was cut short")

    def create(self, bucket: str, name: str, data: bytes) -> None:
        q = urllib.parse.urlencode({"uploadType": "media", "name": name, "ifGenerationMatch": 0})
        self._open(f"/upload/storage/v1/b/{bucket}/o?{q}", data).close()


class ReadLog:
    """Every read by an archive account, for the data-use ledger as `archived` (A-071). The start is on disk before the
    first byte is read, so a crash can't leave a read that only Google knows about."""

    def __init__(self, path: Path, account: str, now):
        self.path, self.account, self.now = path, account, now

    @contextlib.contextmanager
    def reading(self, uris):
        base = [{"use": "archived", "account": self.account, "uri": u, "start": self.now().isoformat()} for u in uris]
        append_lines(self.path, base)
        ok = False
        try:
            yield
            ok = True
        finally:
            append_lines(self.path, [{**r, "end": self.now().isoformat(), "ok": ok} for r in base])


class Reader:
    """Reads one tier's buckets as that tier's account, and logs each read."""

    def __init__(self, store, log: ReadLog):
        self.store, self.log = store, log
        self.list, self.level, self.create = store.list, store.level, store.create

    def fetch(self, bucket: str, name: str, out) -> str:
        h = hashlib.sha256()
        with self.log.reading([f"gs://{bucket}/{name}"]):
            for block in self.store.read(bucket, name):
                h.update(block)
                if out is not None:
                    out.write(block)
        return h.hexdigest()

    def bytes(self, bucket: str, name: str) -> bytes:
        b = io.BytesIO()
        self.fetch(bucket, name, b)
        return b.getvalue()


# ---------------------------------------------------------------- the second copy (strathe-store)


class RcloneCopy:
    """The second copy, through rclone, laid out as T0-01 made it: the open group in clear, and every other group
    encrypted on this Mac first (names too), each with its own passphrase. Passphrases and tokens reach rclone only on
    stdin and in its environment, never on a command line or on disk."""

    REMOTE = "STRATHE_GCS"

    def __init__(self, tokens: dict[str, Callable[[], str]], run=subprocess.run):
        self.tokens, self._exec, self.crypt = tokens, run, {}

    def _run(self, group: str, args: list[str], stdin: str | None = None, ok=(0,)):
        r = f"RCLONE_CONFIG_{self.REMOTE}_"
        env = {**os.environ, "RCLONE_CONFIG": os.devnull, r + "TYPE": "google cloud storage", r + "ENV_AUTH": "false",
               r + "BUCKET_POLICY_ONLY": "true", r + "STORAGE_CLASS": "ARCHIVE",
               r + "ACCESS_TOKEN": self.tokens[OPEN if group == OPEN else RESTRICTED]()}
        if group in self.crypt:
            c = f"RCLONE_CONFIG_ARCH_{group.upper()}_"
            env |= {c + "TYPE": "crypt", c + "REMOTE": self._raw(group), c + "FILENAME_ENCRYPTION": "standard",
                    c + "DIRECTORY_NAME_ENCRYPTION": "true", c + "PASSWORD": self.crypt[group]}
        p = self._exec(["rclone", *args], input=stdin, capture_output=True, text=True, encoding="utf-8", env=env)
        if p.returncode not in ok:
            raise Refused(f"rclone {args[0]} failed for {group} (exit {p.returncode}): {p.stderr.strip()[-300:]}")
        return p

    def _raw(self, group: str) -> str:
        return f"{self.REMOTE}:{COPY_RESTRICTED}/{group}"

    def _remote(self, group: str) -> str:
        if group == OPEN:
            return f"{self.REMOTE}:{COPY_OPEN}/{COPY_OPEN_PREFIX}"
        if group not in self.crypt:
            raise Refused(f"no passphrase was given for {group}: restricted data are never sent unencrypted (A-084)")
        return f"ARCH_{group.upper()}:"

    def _files(self, group: str, remote: str) -> set[str]:
        r = self._run(group, ["lsf", "-R", "--files-only", remote], ok=(0, 3))         # 3: the folder isn't there yet
        return {x for x in r.stdout.split("\n") if x} if r.returncode == 0 else set()

    def is_empty(self, group: str) -> bool:
        return not self._files(group, self._raw(group))

    def unlock(self, group: str, passphrase: str) -> None:
        """Refuses a passphrase that can't read what is stored: with a wrong one the copy would look empty, and
        everything would be uploaded a second time."""
        obscured = self._run(group, ["obscure", "-"], stdin=passphrase).stdout.strip()
        self.crypt[group] = obscured
        stored, readable = self._files(group, self._raw(group)), self._files(group, self._remote(group))
        if len(stored) != len(readable):
            del self.crypt[group]
            raise Refused(f"this passphrase reads {len(readable)} of the {len(stored)} objects stored for {group}")

    def listing(self, group: str) -> set[str]:
        return self._files(group, self._remote(group))

    @contextlib.contextmanager
    def _list_file(self, rels):
        with tempfile.TemporaryDirectory(prefix="strathe_archive_") as d:              # mode 700
            p = Path(d) / "files.txt"
            p.write_text("".join(f"{r}\n" for r in rels), encoding="utf-8", newline="\n")
            yield str(p)

    def put(self, group: str, root: Path, rels) -> None:
        with self._list_file(rels) as f:
            self._run(group, ["copy", str(root), self._remote(group), "--files-from-raw", f, "--immutable"])

    def fetch(self, group: str, rels, dest: Path) -> None:
        """A file that can't be fetched is simply absent afterwards, and the caller sees that."""
        with self._list_file(rels) as f:
            self._run(group, ["copy", self._remote(group), str(dest), "--files-from-raw", f], ok=range(256))

    def compare(self, group: str, root: Path, rels) -> dict[str, str]:
        """{path: "same" | "missing" | "differs"}, against files on the drive that were just verified. Open data are
        compared by MD5 from the listing; encrypted data with cryptcheck, because Google only knows the ciphertext.
        rclone reports a file whose object has no hash as the same if only the sizes agree, and says how many it did so
        for; -vv names them. They count as different, and so does every file if the names don't add up to that number."""
        with self._list_file(rels) as f:
            args = ["check" if group == OPEN else "cryptcheck", str(root), self._remote(group),
                    "--files-from-raw", f, "--one-way", "--combined", "-"]
            r, unproven = self._run(group, args, ok=(0, 1)), set[str]()
            if m := re.search(r"(\d+) hashes could not be checked", r.stderr):
                again = self._run(group, [*args, "-vv"], ok=(0, 1)).stderr
                unproven = {x for x in re.findall(r"DEBUG *: (.+): OK - could not check hash", again) if x in set(rels)}
                if len(unproven) != int(m[1]):
                    unproven = set(rels)
        states = {line[2:]: {"=": "same", "+": "missing"}.get(line[0], "differs")
                  for line in r.stdout.split("\n") if len(line) > 2}
        states |= {rel: "differs" for rel in unproven if states.get(rel) == "same"}
        return {rel: states.get(rel, "differs") for rel in rels}         # not reported at all: not proven, so not same

    def uris(self, group: str, rels) -> list[str]:
        """The objects' real names, for the read log. Those not stored are left out: they can't be read."""
        if group == OPEN:
            there = self.listing(group)
            return [f"gs://{COPY_OPEN}/{COPY_OPEN_PREFIX}/{r}" for r in rels if r in there]
        r = self._run(group, ["lsjson", "-R", "--files-only", "--encrypted", self._remote(group)], ok=(0, 3))
        names = {o["Path"]: o["EncryptedPath"] for o in json.loads(r.stdout or "[]")} if r.returncode == 0 else {}
        return [f"gs://{COPY_RESTRICTED}/{group}/{names[x]}" for x in rels if x in names]

    def objects(self, group: str, store) -> tuple[dict[str, Obj], int]:
        """({path: its object, with its full address as the name}, how many objects nobody can put a path to). The time and
        the size are Google's own: rclone gives the time of the uploading computer."""
        bucket, prefix = (COPY_OPEN, f"{COPY_OPEN_PREFIX}/") if group == OPEN else (COPY_RESTRICTED, f"{group}/")
        there = {(u := f"gs://{bucket}/{o.name}"): dataclasses.replace(o, name=u)
                 for o in store.list(bucket, prefix) if not o.name.endswith("/")}
        rels = sorted(self.listing(group))
        uris = self.uris(group, rels)
        if len(uris) != len(rels) or not set(uris) <= set(there):
            raise Refused("the second copy changed while it was listed; run this again")
        return {r: there[u] for r, u in zip(rels, uris)}, len(there) - len(rels)


# ---------------------------------------------------------------- the job manifest


@dataclass
class Job:
    files: dict[str, str]                               # path under the job's folder -> sha256
    records: list[str]                                  # data-rights record IDs of its inputs
    image: str
    md5: dict[str, str] = field(default_factory=dict)   # for the files whose entry gives one


def parse_job_manifest(data: bytes, job_id: str) -> Job:
    """What the export needs from a job's manifest.json, in the format the review log fixed on 26 Dec 2026 for this
    script, T0-15A and T0-11: `job_id`; `image`, by digest; `data_rights_record_ids`; `inputs`, a list of {sha256,
    rights_record}, null for the project's own outputs; `outputs`, a list of {path, sha256, class, md5}, and `logs`, of
    {path, sha256, md5}: together every file under the job's folder but manifest.json. `md5` is optional. Other fields
    are ignored."""
    try:
        d = json.loads(data)
        if d["job_id"] != job_id:
            raise ValueError("it is another job's manifest")
        files, md5 = {}, {}
        for kind in ("outputs", "logs"):
            for f in d[kind]:
                rel, sha = safe_rel(f["path"]), f["sha256"]
                if rel in files or rel == "manifest.json" or not HEX64.fullmatch(sha):
                    raise ValueError(f"bad entry for {rel}")
                if kind == "outputs" and f["class"] not in ("A", "B", "C"):
                    raise ValueError(f"{rel} has no class A, B or C")
                if f.get("md5") is not None:
                    if not HEX32.fullmatch(f["md5"]):
                        raise ValueError(f"{rel} has a bad md5")
                    md5[rel] = f["md5"]
                files[rel] = sha
        records = d["data_rights_record_ids"]
        if not isinstance(records, list) or not all(isinstance(r, str) and r for r in records):
            raise ValueError("data_rights_record_ids isn't a list of record IDs")
        for i in d["inputs"]:
            if not HEX64.fullmatch(i["sha256"]):
                raise ValueError("an input has a bad sha256")
            if i["rights_record"] is not None and i["rights_record"] not in records:
                raise ValueError(f"input record {i['rights_record']} isn't in data_rights_record_ids")
        if not re.fullmatch(r"[^@\s]+@sha256:[0-9a-f]{64}", d["image"]):
            raise ValueError("image isn't named by digest")
        return Job(files, records, d["image"], md5)
    except (ValueError, KeyError, TypeError) as e:
        raise Refused(f"{job_id}: manifest.json isn't usable ({type(e).__name__}: {e})") from None


def parse_definition(data: bytes, job_id: str) -> Job:
    """Which rights records the inputs of a job's definition have: for a job without a manifest, that is all we know."""
    try:
        d = json.loads(data)
        if d["labels"]["job_id"] != job_id:
            raise ValueError("it is another job's definition")
        records = [i["rights_record"] for i in d["inputs"]]
        if not all(r is None or isinstance(r, str) and r for r in records):
            raise ValueError("an input has a bad rights_record")
        return Job({}, sorted({r for r in records if r}), "")
    except (ValueError, KeyError, TypeError) as e:
        raise Refused(f"{job_id}: {DEFINITION} isn't usable ({type(e).__name__}: {e})") from None


def registry_codes(job_id: str, definition: Obj) -> set[str]:
    """The partners whose data a job used, directly or through our own results. An empty list says "none"; no list says
    nothing, so it is refused."""
    try:
        codes = json.loads(definition.meta[CODES])
        if not isinstance(codes, list) or not all(isinstance(c, str) and c for c in codes) or len(set(codes)) < len(codes):
            raise ValueError("not a list of different codes")
        return set(codes)
    except (KeyError, ValueError) as e:
        raise Refused(f"{job_id}: the metadata of {DEFINITION} doesn't say whose data the job used: no usable {CODES} "
                      f"({type(e).__name__})") from None


# ---------------------------------------------------------------- secrets (P-0.14 f)

SECRETS = {
    "private key": rb"-----BEGIN (?:[A-Z]+ ){0,3}PRIVATE KEY(?: BLOCK)?-----",
    "service-account key": rb"\"private_key_id\"\s*:\s*\"[0-9a-f]{20,}",
    "Google access token": rb"ya29\.[A-Za-z0-9_-]{30,}",
    "Google refresh token": rb"\"refresh_token\"\s*:\s*\"1//[A-Za-z0-9_-]{20,}",
    "Google API key": rb"AIza[A-Za-z0-9_-]{35}",
    "GitHub token": rb"(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{60,})",
    "AWS key": rb"(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])",
    "age key": rb"AGE-SECRET-KEY-1[A-Z0-9]{50,}",
    "Slack token": rb"xox[abprs]-[A-Za-z0-9-]{20,}",
}
_SECRETS = [(k, re.compile(v)) for k, v in SECRETS.items()]
SECRET_NAMES = re.compile(r"(?i)(id_(rsa|dsa|ecdsa|ed25519)|.*\.(pem|p12|pfx|key|ppk|kdbx)|\.netrc|\.env|\.git-credentials|"
                          r"application_default_credentials\.json|credentials\.db|access_tokens\.db|rclone\.conf)")


def find_secret(path: Path) -> str | None:
    """What kind of secret the file seems to hold, or None. Never returns the secret. It can't see inside compressed
    files, such as a git bundle or an image's layers."""
    if SECRET_NAMES.fullmatch(path.name):
        return "a file named like a credential"
    tail = b""
    with open(path, "rb") as f:
        while block := f.read(CHUNK):
            data = tail + block
            for kind, rx in _SECRETS:
                if rx.search(data):
                    return kind
            tail = data[-512:]
    return None


# ---------------------------------------------------------------- the archive


@dataclass
class Item:
    rel: str                                            # path under the unit's folder on the drive
    size: int
    fetch: Callable                                     # (file) -> None: writes the content
    want: Callable[[], str]                             # the SHA-256 it must have, from somewhere other than this copy
    md5: str | None = None                              # from the cloud's listing, if it has one


@dataclass
class Report:
    ok: int = 0
    repaired: list[str] = field(default_factory=list)
    unrepaired: list[str] = field(default_factory=list)
    read_errors: list[str] = field(default_factory=list)
    unlisted: list[str] = field(default_factory=list)
    deleted: int = 0                                    # gone on request, as they should be
    still_present: list[str] = field(default_factory=list)        # deleted on request, yet still here
    elsewhere: list[str] = field(default_factory=list)            # jobs that lie on another restricted volume too
    copy_same: int = 0
    copy_uploaded: list[str] = field(default_factory=list)
    copy_differs: list[str] = field(default_factory=list)
    copy_unlisted: list[str] = field(default_factory=list)
    sample_ok: int = 0
    sample_bad: list[str] = field(default_factory=list)
    gone: list[str] = field(default_factory=list)       # in a job's own manifest, but no longer in the drive's

    def healthy(self) -> bool:
        """A volume on which nothing is listed isn't healthy: more likely, its MANIFEST.sha256 is gone."""
        return bool(self.ok or self.repaired or self.deleted) and not (
            self.unrepaired or self.read_errors or self.unlisted or self.still_present or self.copy_differs
            or self.copy_unlisted or self.sample_bad or self.gone or self.elsewhere)


class State(str):
    """The answer of an export or of status, with the time of the oldest proof it rests on."""
    since: dt.datetime | None

    def __new__(cls, name: str, since: dt.datetime | None = None):
        s = super().__new__(cls, name)
        s.since = since
        return s

    def line(self) -> str:
        return self + ", never citable" * (self == ENDED) + (f", proven {self.since:%Y-%m-%d}" if self.since else "")


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Archive:
    def __init__(self, cfg: Config, registry: Path, stores: dict, copy=None, drive=read_drive, now=utcnow, out=print,
                 private_deletions: Path | None = None):
        self.cfg, self.registry, self.stores, self.copy = cfg, registry, stores, copy
        self.private_deletions = private_deletions
        self.drive, self.now, self.out = drive, now, out

    # ---- the drive

    def check_drive(self, vol: Volume, need: int = 0) -> None:
        """Step 1: the right drive by its volume ID, encrypted, ownership on, and room for the job plus 10%."""
        if not vol.root.is_dir():
            raise DriveGone(f"the {vol.group} volume isn't attached")
        d = self.drive(vol.root)
        if d.volume_uuid.upper() != vol.uuid.upper():
            raise DriveGone(f"{vol.root} is on another volume than the {vol.group} one: its volume ID differs")
        if not d.encrypted:
            raise DriveGone(f"the {vol.group} volume isn't (fully) encrypted")
        if not d.ownership:
            raise DriveGone(f"the {vol.group} volume ignores file ownership")
        if not d.writable:
            raise DriveGone(f"the {vol.group} volume is read-only")
        if need and d.free * 10 < need * 11:
            raise Refused(f"the {vol.group} volume has {d.free:,} bytes free; this needs {need:,} plus 10%")

    @contextlib.contextmanager
    def lock(self, vol: Volume):
        """One run at a time per volume. The system releases the lock if we crash or the drive goes."""
        folder = vol.root / INCOMING
        folder.mkdir(exist_ok=True)
        with open(folder / ".lock", "a+b") as f:
            f.seek(0)
            try:
                if fcntl:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                else:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise Refused(f"another run is using the {vol.group} volume") from None
            yield

    def tombstones(self) -> Deleted:
        return load_tombstones(self.registry, self.private_deletions)

    @staticmethod
    def manifest(vol: Volume) -> dict[str, str]:
        p = vol.root / MANIFEST
        return read_manifest(p) if p.exists() else {}

    def _manifest_add(self, vol: Volume, entries: dict[str, str]) -> None:
        have = self.manifest(vol)
        new = {r: s for r, s in entries.items() if r not in have}
        if any(have[r] != s for r, s in entries.items() if r in have):
            raise Refused(f"{MANIFEST} already lists one of these files with another hash")
        p = vol.root / MANIFEST
        old = p.read_bytes() if p.exists() else b""
        if old and not old.endswith(b"\n"):
            old += b"\n"
        write_whole(p, old + "".join(f"{s}  ./{r}\n" for r, s in sorted(new.items())).encode())

    def _events(self, vol: Volume, where: str, entries: dict[str, str], bad=()) -> None:
        """Records the last proof of each file, on the drive or in the second copy; those in `bad` failed it."""
        if entries:
            t = self.now().isoformat()
            append_lines(vol.root / RUNS / "health.jsonl", [
                {"time": t, "where": where, "rel": r, "sha256": s, "ok": r not in bad} for r, s in entries.items()])

    def _health(self, vol: Volume, now: dt.datetime | None = None) -> tuple[dict, dict, bool]:
        """({(where, path, sha256): was its last proof good?}, {the same: when}, is a line cut short?). A cut line may have
        been a failed proof, and an older good one would then count again. So it asks for a check, until one that read both
        copies is complete. The lines are in the order in which they were written, so a proof whose date is later than now,
        or than any line after it, was dated by a wrong clock: its `when` is None."""
        ok, when, torn, times = {}, {}, False, []
        p = vol.root / RUNS / "health.jsonl"
        for line in p.read_bytes().split(b"\n") if p.exists() else []:
            if not line.strip():
                continue
            try:
                e = json.loads(line)
                times.append(dt.datetime.fromisoformat(e["time"]))
                if e["where"] == "check":
                    torn = False
                else:
                    key = e["where"], e["rel"], e["sha256"]
                    ok[key], when[key] = e["ok"], len(times) - 1
            except (ValueError, KeyError, TypeError):
                torn = True
        first = [now or self.now()]                            # the earliest time from each line on, from the last one back
        for t in reversed(times):
            first.append(min(t, first[-1]))
        first.reverse()
        return ok, {k: times[i] if times[i] <= first[i + 1] else None for k, i in when.items()}, torn

    def _state(self, vol: Volume, entries: dict[str, str]) -> State:
        """What our own records show for these files. A good proof of the second copy is written only after the drive's file
        was read in the same run, so its time is the oldest one of the two."""
        now = self.now()
        ok, when, torn = self._health(vol, now)
        if not all(ok.get(("copy", r, s)) is True and ok.get(("drive", r, s)) is not False for r, s in entries.items()):
            return State(ONE_COPY)
        proven = [when["copy", r, s] for r, s in entries.items()]
        if None in proven:
            self.out(f"A proof on the {vol.group} volume has a date later than now, or than a line written after it: the "
                     "computer's clock was wrong. Set it right, then run the check")
            return State(OVERDUE)
        since = min(proven)
        if torn:
            self.out(f"A line of the {vol.group} volume's health.jsonl was cut short, and may have been a failed proof")
        return State(OVERDUE if torn or now - since > MAX_AGE else SAFE, since)

    # ---- steps 2 to 4: copy in, read back, move into place

    def _bring(self, vol: Volume, unit: str, base: str, items: list[Item], whole: bool) -> dict[str, str]:
        """Copies the items into incoming/<unit>/, proves them, and moves them to <base>/: the whole folder in one
        rename (`whole`), or file by file for folders that grow. Returns {path on the drive: sha256}."""
        folder = vol.root / INCOMING / unit
        partial, ready = folder / "partial", folder / "ready"
        self._recover(vol)
        if not (vol.root / MANIFEST).exists() and (found := self._unlisted(vol, {})):
            raise Refused(f"the {vol.group} volume holds files, such as {found[0]}, but no {MANIFEST}: put that back first. "
                          "A new one would list only what is exported now. rebuild --manifest-only brings the newest one")
        self._no_case_clash(vol, [f"{base}/{i.rel}" for i in items])
        ready.mkdir(parents=True, exist_ok=True)
        have = {i.rel for i in items if (ready / i.rel).is_file()}
        self.check_drive(vol, need=sum(i.size for i in items if i.rel not in have))
        dead = self.tombstones()
        entries: dict[str, str] = {}
        for i in items:
            if dead.meet(None, i.md5):                                          # before anything is read
                continue
            want, target = i.want(), ready / i.rel
            if want in dead:
                continue
            if not (target.is_file() and disk_hash(target) == want):            # else: kept from an interrupted run
                target.unlink(missing_ok=True)
                with open(partial, "wb") as f:                                  # one name, so nothing half-copied
                    _uncached(f)                                                # can be taken for a finished file
                    i.fetch(f)
                    flush_to_disk(f)
                if disk_hash(partial) != want:
                    partial.unlink()
                    raise Refused(f"{base}/{i.rel}: what is on the disk doesn't have the expected SHA-256")
                if kind := (SECRET_NAMES.fullmatch(target.name) and "a file named like a credential"
                            or find_secret(partial)):
                    partial.unlink()
                    raise Refused(f"{base}/{i.rel} looks like it holds a secret ({kind}); it isn't archived")
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(partial, target)
            entries[f"{base}/{i.rel}"] = want
        extra = [p for p in ready.rglob("*") if p.is_file() and f"{base}/{p.relative_to(ready).as_posix()}" not in entries]
        for p in extra:                                                         # left by an earlier, different run
            p.unlink()
        self.check_drive(vol)                                                   # still the same drive, before anything
        for rel, sha in entries.items():            # before commit.json: with it, every later run would stop here too
            if (vol.root / rel).exists() and not self._is(vol, rel, sha):
                raise Refused(f"{rel} is already on the drive with other content; nothing is overwritten")
        md5 = {f"{base}/{i.rel}": i.md5 for i in items if i.md5}
        write_whole(folder / "commit.json",
                    json.dumps({"base": base, "whole": whole, "entries": entries, "md5": md5}).encode())
        return self._commit(vol, folder)

    def _commit(self, vol: Volume, folder: Path) -> dict[str, str]:
        """Finishes the move described by commit.json. Every step can be repeated, so a crash is recovered by running
        this again. Tombstones are read afresh: a deletion may have been requested since the copy. This is also where a
        file is recognised by its MD5 if the cloud's listing had none. If it had one, commit.json keeps it: a file that was
        moved and then deleted on request before the recovery can't be read any more."""
        plan = json.loads((folder / "commit.json").read_bytes())
        base, entries, ready = plan["base"], plan["entries"], folder / "ready"
        dead = self.tombstones()

        def staged(rel):
            return ready / rel[len(base) + 1:]

        md5 = plan.get("md5", {})
        for rel in [r for r, s in entries.items()
                    if dead.meet(s, md5.get(r)) or dead.holds(s, staged(r)) or dead.holds(s, vol.root / r)]:
            for p in (staged(rel), vol.root / rel):
                if p.exists():
                    os.chmod(p, 0o600)
                    p.unlink()
            del entries[rel]
        dest = vol.root / base
        if entries and plan["whole"]:
            if ready.exists():
                if dest.exists():
                    raise Refused(f"{base} is already on the drive but isn't what this export expects; look at it")
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.rename(ready, dest)
                flush_folder(dest.parent)
        else:
            for rel in entries:
                if staged(rel).exists():
                    if (vol.root / rel).exists():
                        if not self._is(vol, rel, entries[rel]):
                            raise Refused(f"{rel} is already on the drive; nothing is overwritten")
                        staged(rel).unlink()
                        continue
                    (vol.root / rel).parent.mkdir(parents=True, exist_ok=True)
                    os.rename(staged(rel), vol.root / rel)
                    flush_folder((vol.root / rel).parent)
        self._verify(vol, entries)
        for rel in entries:
            os.chmod(vol.root / rel, 0o444)
        self._manifest_add(vol, entries)
        shutil.rmtree(folder)
        return entries

    @staticmethod
    def _is(vol: Volume, rel: str, sha: str) -> bool:
        return (vol.root / rel).is_file() and disk_hash(vol.root / rel) == sha

    def _recover(self, vol: Volume) -> None:
        for p in sorted((vol.root / INCOMING).glob("*/commit.json")):
            self._commit(vol, p.parent)

    def _verify(self, vol: Volume, entries: dict[str, str]) -> None:
        for rel, sha in entries.items():
            if not (vol.root / rel).is_file() or disk_hash(vol.root / rel) != sha:
                self.check_drive(vol)                   # unplugged: then nothing is known about the file
                self._events(vol, "drive", {rel: sha}, {rel})
                raise Refused(f"{rel} on the drive doesn't have its SHA-256; run the check")

    def _reread(self, vol: Volume, entries: dict[str, str]) -> None:
        """Every export reads all of a job's or source's files on the drive again before it answers."""
        self._verify(vol, entries)
        ok = self._health(vol)[0]
        self._events(vol, "drive", {r: s for r, s in entries.items() if ok.get(("drive", r, s)) is False})

    def _answer(self, vol: Volume, entries: dict[str, str]) -> State:
        """The end of every export: the second copy, made and proven, and then what our records show."""
        return self._state(vol, entries) if self._second_copy(vol, entries) else State(ONE_COPY)

    @staticmethod
    def _alive(vol: Volume, entries: dict[str, str], dead: Deleted) -> dict[str, str]:
        return {r: s for r, s in entries.items() if not dead.holds(s, vol.root / r)}

    @staticmethod
    def _under(manifest: dict[str, str], base: str) -> dict[str, str]:
        return {r: s for r, s in manifest.items() if r.startswith(base + "/")}

    def _no_case_clash(self, vol: Volume, rels: list[str]) -> None:
        """The drive ignores letter case and accent encoding, so two such names would be one file."""
        def key(r):
            return unicodedata.normalize("NFC", r).casefold()
        seen = {key(r): r for r in self.manifest(vol)}
        for r in rels:
            if seen.setdefault(key(r), r) != r:
                raise Refused(f"{r} differs from {seen[key(r)]} only by letter case or accents")

    # ---- step 6: the second copy

    def _reading_copy(self, vol: Volume, rels: list[str]):
        return self._read_log(vol.tier).reading(self.copy.uris(vol.group, rels))

    def _second_copy(self, vol: Volume, entries: dict[str, str]) -> bool:
        """Uploads what the copy lacks, reads everything not yet proven back, and compares. True if all is proven. The caller
        has just read these files on the drive."""
        if self.copy is None:
            return False
        health, dead = self._health(vol)[0], self.tombstones()
        todo = {r: s for r, s in entries.items()
                if health.get(("copy", r, s)) is not True and not dead.holds(s, vol.root / r)}
        if not todo:
            return True
        there = self.copy.listing(vol.group)
        if missing := [r for r in todo if r not in there]:
            self.copy.put(vol.group, vol.root, missing)
        bad = self._read_back(vol, todo)
        if bad:
            self._events(vol, "copy", {r: todo[r] for r in bad}, bad)
            raise Refused(f"{len(bad)} files in the second copy don't have their SHA-256, such as {bad[0]}")
        self._copy_manifest(vol, there)
        self._events(vol, "copy", todo)
        return True

    def _copy_manifest(self, vol: Volume, there: set[str]) -> tuple[str, str]:
        """The volume's current manifest, under a name with its hash, so a lost drive can be rebuilt from the copy. Returns
        the name and the SHA-256."""
        text = (vol.root / MANIFEST).read_bytes()
        sha = hashlib.sha256(text).hexdigest()
        name = f"{MANIFESTS_DIR}/MANIFEST.{sha[:16]}.sha256"
        if name not in there:
            with self._scratch(vol) as d:
                (d / MANIFESTS_DIR).mkdir()
                (d / name).write_bytes(text)
                self.copy.put(vol.group, d, [name])
        return name, sha

    @contextlib.contextmanager
    def _scratch(self, vol: Volume):
        """A temporary folder on the volume itself: decrypted restricted data never leave the restricted volume."""
        d = Path(tempfile.mkdtemp(prefix="tmp_", dir=vol.root / INCOMING))
        try:
            yield d
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def _read_back(self, vol: Volume, entries: dict[str, str]) -> list[str]:
        """Downloads these files from the second copy, in batches, and returns those without their SHA-256."""
        bad, batch, size = [], [], 0
        todo = list(entries)
        while todo:
            batch.append(todo.pop(0))
            p = vol.root / batch[-1]
            size += p.stat().st_size if p.exists() else 0
            if size >= READBACK_BATCH or len(batch) >= 1000 or not todo:
                self.check_drive(vol, need=size)
                with self._scratch(vol) as d, self._reading_copy(vol, batch):
                    self.copy.fetch(vol.group, batch, d)
                    bad += [r for r in batch if not (d / r).is_file() or disk_hash(d / r) != entries[r]]
                batch, size = [], 0
        return bad

    # ---- exports

    def _log_path(self, tier: str) -> Path:
        group = OPEN if tier == OPEN else self.cfg.private_group
        return self.cfg.volumes[group].root / RUNS / "reads.jsonl"

    def reader(self, tier: str) -> Reader:
        """The one account that may read this tier (A-071)."""
        return Reader(self.stores[tier], self._read_log(tier))

    def _read_log(self, tier: str) -> ReadLog:
        """On the open volume, or on the private one for restricted reads. No log, no read."""
        self.check_drive(self.cfg.volumes[OPEN if tier == OPEN else self.cfg.private_group])
        return ReadLog(self._log_path(tier), self.cfg.accounts[tier], self.now)

    def _volume_for(self, tier: str, job_id: str, job: Job, definition: Obj | None) -> Volume:
        """A job that used a partner's data goes to that partner's volume, so that destroying it destroys the results
        too (A-072). It needs that partner's permission for archive copies. The codes on its definition name the partner:
        a job that read our own earlier results has no record of theirs among its inputs, finalised or not."""
        named = {r for r in job.records if r in self.cfg.records or r.startswith("partner_")}
        if definition is None and tier == RESTRICTED:
            raise Refused(f"{job_id} has no {DEFINITION}, so nothing shows whose data it used")
        codes = registry_codes(job_id, definition) if definition else named
        if named - codes:
            raise Refused(f"{job_id}: an input names {min(named - codes)}, but the {CODES} of its {DEFINITION} don't")
        records = sorted(codes)
        if tier == OPEN:
            if records:
                raise Refused(f"{job_id} read partner data but is in the open results bucket: an incident")
            return self.cfg.volumes[OPEN]
        for r in records:
            if r not in self.cfg.records:
                raise Refused(f"{job_id}: partner record {r} has no volume in the config")
            if not archive_allowed(self.registry, r):
                raise Refused(f"{job_id}: record {r} doesn't say archive_copies: allowed")
        partners = sorted({self.cfg.records[r] for r in records})           # one partner may have several records
        if len(partners) > 1:
            raise Refused(f"{job_id} read the data of {len(partners)} partners, and the plan has no volume for that: "
                          "destroying one partner's volume must not touch another's")
        return self.cfg.volumes[partners[0] if partners else self.cfg.private_group]

    def _others(self, vol: Volume, job_id: str, receipts=()) -> list[str]:
        """The other restricted volumes that hold something of this job, for example because its codes were corrected after
        its first export. A volume that isn't attached is known only from the names of the job's receipts."""
        base, out, named = f"04_cloud/results/{job_id}", [], self._named(receipts)
        for v in self.cfg.volumes.values():
            if v.tier != RESTRICTED or v.group == vol.group:
                continue
            try:
                self.check_drive(v)
                there = bool(self._under(self.manifest(v), base)) or any(
                    p.is_file() and not OS_FILES.fullmatch(p.name) for p in (v.root / base).rglob("*"))
            except DriveGone:
                there = v.uuid.upper() in named
            if there:
                out.append(v.group)
        return out

    @staticmethod
    def _named(receipts) -> set[str]:
        """The IDs of the volumes that a job was exported to."""
        return {o.name.rpartition("/")[2].split(".")[0] for o in receipts}

    @staticmethod
    def _on_two(groups: list[str]) -> str:
        return (f"ON MORE THAN ONE VOLUME: {', '.join(sorted(groups))}. One of them may be another partner's. Nothing is "
                "moved or deleted here: a person decides")

    def _cloud_item(self, reader: Reader, bucket: str, obj: Obj, rel: str, sha: str | None, md5: str | None = None) -> Item:
        """Without a hash from a manifest, the object is read twice, separately, and the two must agree; and what was read
        must have the MD5 that the bucket lists (A-103 n). `md5` is the manifest's, in case the listing has none."""
        def read() -> str:
            h = hashlib.md5()
            found = reader.fetch(bucket, obj.name, types.SimpleNamespace(write=h.update))
            if obj.md5 and h.hexdigest() != obj.md5:
                raise Refused(f"gs://{bucket}/{obj.name}: what was read doesn't have the MD5 that the bucket lists")
            return found
        return Item(safe_rel(rel), obj.size, lambda f: reader.fetch(bucket, obj.name, f),
                    (lambda: sha) if sha else read, obj.md5 or md5)

    @staticmethod
    def _jobs(store, tier: str) -> list[str]:
        """The folders that are jobs, finalised or not."""
        return sorted(j for j in store.level(RESULTS[tier], JOBS)[0] if JOB_ID.fullmatch(j) and j not in NOT_JOBS)

    def misplaced(self, store, tier: str) -> int:
        """Reports whatever is in a results bucket at a place that no export reads, and returns how many places. Without
        this, a change of layout would look like a bucket with nothing to export."""
        bucket, found, look = RESULTS[tier], [], [""]
        read = [f"{JOBS}{j}/" for j in self._jobs(store, tier)] + [f"{RECEIPTS}/"] * (tier == RESTRICTED)
        read += [w["prefix"] for w in self.cfg.weekly if w["bucket"] == bucket]
        while look:
            prefix = look.pop()
            folders, objects = store.level(bucket, prefix)
            for x in [prefix + x for x in objects] + [f"{prefix}{x}/" for x in folders]:
                if any(x.startswith(p) for p in read):
                    continue
                if x == JOBS or x.endswith("/") and any(p.startswith(x) for p in read):
                    look.append(x)                                      # an export reads part of it
                else:
                    found.append(x)
        for x in found:
            self.out(f"NOT ARCHIVED: gs://{bucket}/{x} isn't at a place this script knows (plan 2c)")
        return len(found)

    def export_job(self, tier: str, job_id: str, reader: Reader | None = None) -> State:
        """One ended job, through all six steps, or on a later run whatever its folder has got since. Returns NOT_FINAL,
        DELETED, ONE_COPY, CHECK OVERDUE or SAFE, and ENDED_WITHOUT_RESULT instead of SAFE for a job without a manifest."""
        if not JOB_ID.fullmatch(job_id) or job_id in NOT_JOBS:
            raise Refused(f"{job_id!r} isn't a job ID")
        reader = reader or self.reader(tier)
        bucket, folder = RESULTS[tier], f"{JOBS}{job_id}/"
        objs = {o.name[len(folder):]: o for o in reader.list(bucket, folder) if o.name != folder}
        if not objs:
            raise Refused(f"there is nothing at gs://{bucket}/{folder}")
        if "manifest.json" not in objs and RECORD not in objs:
            return State("NOT_FINAL")
        job, want = self._read_job(reader, tier, job_id, set(objs))
        vol, base = self._volume_for(tier, job_id, job, objs.get(DEFINITION)), f"04_cloud/results/{job_id}"
        dead = self.tombstones()
        for r, s in want.items():
            dead.meet(s, job.md5.get(r))
            dead.meet(s, objs[r].md5 if r in objs else None)
        if lost := [r for r, s in want.items() if r not in objs and s not in dead]:
            raise Refused(f"{job_id}: {len(lost)} files in its manifest aren't in the bucket, such as {lost[0]}")
        if RECORD in objs:
            self.out(f"{job_id}: it has a {RECORD}, so it is never citable")
        if unlisted := sorted(set(objs) - set(want)) if job.files else []:
            self.out(f"{job_id}: {len(unlisted)} objects aren't in its manifest; they are archived too, read twice")
        self.check_drive(vol)
        if vol.tier == RESTRICTED and (others := self._others(vol, job_id, reader.list(bucket, f"{RECEIPTS}/{job_id}/"))):
            self.out(f"{job_id}: {self._on_two([vol.group, *others])}")
        with self.lock(vol):
            self._recover(vol)
            entries = self._under(self.manifest(vol), base)
            new = self._not_yet(vol, reader, bucket, base, objs, want, job.md5, entries, dead)
            if entries and new:
                self.out(f"{job_id}: {len(new)} objects weren't on the drive yet, such as {new[0]}")
            items = [self._cloud_item(reader, bucket, objs[r], r, want.get(r), job.md5.get(r)) for r in new]
            if items:
                self._bring(vol, f"job-{job_id}", base, items, whole=not (vol.root / base).exists())
            entries = self._alive(vol, self._under(self.manifest(vol), base), dead)
            if not entries:
                return State("DELETED")
            self._reread(vol, entries)
            self._receipt(reader, bucket, job_id, vol, base, entries)
            state = self._answer(vol, entries)
            return State(ENDED, state.since) if state == SAFE and "manifest.json" not in objs else state

    def _read_job(self, reader: Reader, tier: str, job_id: str, names: set[str]) -> tuple[Job, dict[str, str]]:
        """(the job, {file: the SHA-256 that its manifest gives}). A job without a manifest gives no hash."""
        bucket, folder = RESULTS[tier], f"{JOBS}{job_id}/"
        if "manifest.json" in names:
            raw = reader.bytes(bucket, f"{folder}manifest.json")
            job = parse_job_manifest(raw, job_id)
            if DEFINITION in names:                             # its inputs must agree with its codes too
                job.records = sorted({*job.records, *parse_definition(reader.bytes(bucket, folder + DEFINITION), job_id).records})
            return job, {**job.files, "manifest.json": hashlib.sha256(raw).hexdigest()}
        if DEFINITION in names:
            return parse_definition(reader.bytes(bucket, folder + DEFINITION), job_id), {}
        return Job({}, [], ""), {}

    def _not_yet(self, vol: Volume, reader: Reader, bucket: str, base: str, objs: dict[str, Obj], want: dict[str, str],
                 md5: dict[str, str], entries: dict[str, str], dead: Deleted) -> list[str]:
        """The objects of a job's folder that the drive's manifest doesn't list and that weren't deleted on request."""
        for r, s in want.items():
            if s not in dead and entries.get(f"{base}/{r}", s) != s:
                raise Refused(f"{base}/{r}: the drive's {MANIFEST} doesn't match the job's manifest")
        for r, o in objs.items():
            p, had = vol.root / base / safe_rel(r), entries.get(f"{base}/{r}")
            if not had or had in dead:
                continue
            if o.md5 and md5.get(r, o.md5) != o.md5 or \
                    p.is_file() and p.stat().st_size != o.size and disk_hash(p) == had:       # else the drive's is damaged
                raise Refused(f"{base}/{r}: the object isn't the one that was archived: an incident")
        out = []
        for r, o in sorted(objs.items()):
            if f"{base}/{r}" in entries or dead.meet(want.get(r), o.md5):
                continue
            if entries and dead.md5s and o.md5 is None:             # skipped before, but nothing lists its MD5: read it
                h = hashlib.md5()
                if dead.meet(reader.fetch(bucket, o.name, types.SimpleNamespace(write=h.update)), h.hexdigest()):
                    continue
            if (vol.root / base / r).exists():
                raise Refused(f"{base}/{r} is on the drive, but not in its {MANIFEST}; look at it")
            out.append(r)
        return out

    def _receipt(self, reader: Reader, bucket: str, job_id: str, vol: Volume, base: str, entries: dict) -> None:
        """Step 5, create-only, in the job's own bucket: a restricted job's file names stay out of the open one. Files that
        came after a receipt are named in a further one, so together a job's receipts name every file on the volume."""
        files = {r[len(base) + 1:]: s for r, s in sorted(entries.items())}
        name = f"{RECEIPTS}/{job_id}/{vol.uuid.upper()}"
        numbers, named = [0], dict[str, str]()
        for o in reader.list(bucket, name):
            if not (m := re.fullmatch(r"(?:\.([1-9]\d*))?\.json", o.name[len(name):], re.ASCII)):
                continue
            numbers.append(int(m[1] or 1))
            try:
                old = json.loads(reader.bytes(bucket, o.name))["files"]
                if any(files.get(r, s) != s or named.setdefault(r, s) != s for r, s in old.items()):
                    raise Refused(f"{job_id}: its receipt lists other hashes than the drive holds: an incident")
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                raise Refused(f"{job_id}: its receipt {o.name} can't be read ({type(e).__name__})") from None
        if new := {r: s for r, s in files.items() if r not in named}:       # they may name more: deleted since, on request
            n = max(numbers) + 1
            body = {"job_id": job_id, "volume_uuid": vol.uuid.upper(), "time": self.now().isoformat(), "files": new}
            try:
                reader.create(bucket, f"{name}.{n}.json" if n > 1 else f"{name}.json",
                              json.dumps(body, indent=1, sort_keys=True).encode())
            except Exists:
                raise Refused(f"{job_id}: another run wrote a receipt just now; run the export again") from None

    def export_all(self, tier: str, job: str | None = None) -> int:
        """Every ended job of a tier. One bad job doesn't stop the others; a missing drive stops them all. Returns
        how many jobs failed and places aren't known."""
        reader = self.reader(tier)
        failed, jobs = self.misplaced(reader, tier), [job] if job else self._jobs(reader, tier)
        if not jobs:
            self.out(f"no jobs at gs://{RESULTS[tier]}/{JOBS}")
        for j in jobs:
            try:
                self.out(f"{j}: {self.export_job(tier, j, reader).line()}")
            except DriveGone:
                raise
            except Refused as e:
                failed += 1
                self.out(f"{j}: ARCHIVE_PENDING. {e}")
        return failed

    def export_folder(self, tier: str, bucket: str, prefix: str, group: str, dest: str) -> State:
        """A folder that grows: T1 reports, ledger, billing, sealed ciphertext. Only what is new is fetched. An object
        whose content changed is kept beside the old one, under a name with its hash. Returns EMPTY, DELETED, ONE_COPY,
        CHECK OVERDUE or SAFE. EMPTY, when the cloud has nothing there, is never SAFE: more likely, it's the wrong place."""
        reader, vol = self.reader(tier), self.cfg.volumes[group]
        self.check_drive(vol)
        with self.lock(vol):
            self._recover(vol)
            have, dead, items = self.manifest(vol), self.tombstones(), []
            objs = [o for o in reader.list(bucket, prefix) if not o.name.endswith("/")]
            for o in objs:
                rel = safe_rel(o.name[len(prefix):])
                sha, p = None, vol.root / dest / rel
                if known := have.get(f"{dest}/{rel}"):
                    if dead.meet(None, o.md5) or o.md5 and p.is_file() and disk_hash(p, "md5") == o.md5:
                        continue
                    sha = reader.fetch(bucket, o.name, None)
                    if sha == known or sha in dead or have.get(f"{dest}/{rel}.{sha[:12]}") == sha:
                        continue
                    rel = f"{rel}.{sha[:12]}"
                items.append(self._cloud_item(reader, bucket, o, rel, sha))
            if items:
                self._bring(vol, "folder-" + dest.replace("/", "-"), dest, items, whole=False)
            entries = self._alive(vol, self._under(self.manifest(vol), dest), self.tombstones())
            self._reread(vol, entries)
            state = self._answer(vol, entries) if entries else State("DELETED")
            return state if objs else State("EMPTY")

    def weekly(self) -> int:
        """T1 reports, the ledger and billing. One bad source doesn't stop the others; a missing drive does. Returns how many
        sources failed or are empty, and places aren't known."""
        bad = self.misplaced(self.reader(OPEN), OPEN)
        for w in self.cfg.weekly:
            try:
                state = self.export_folder(OPEN, w["bucket"], w["prefix"], OPEN, w["dest"])
            except DriveGone:
                raise
            except Refused as e:
                bad += 1
                self.out(f"{w['dest']}: {PENDING}. {e}")
                continue
            bad += state == "EMPTY"
            self.out(f"{w['dest']}: {state.line()}" + f". Nothing is at gs://{w['bucket']}/{w['prefix']}" * (state == "EMPTY"))
        return bad

    def _export_local(self, unit: str, base: str, files: dict[str, Path]) -> State:
        """Files made on this Mac (a bundle, an image), into a folder on the open volume. One that is there already must be
        the same, if it was made again."""
        def item(rel, p):
            def fetch(out):
                with open(p, "rb") as f:
                    shutil.copyfileobj(f, out, CHUNK)
            return Item(rel, p.stat().st_size, fetch, lambda: disk_hash(p))
        vol = self.cfg.volumes[OPEN]
        self.check_drive(vol)
        with self.lock(vol):
            self._recover(vol)
            there = self._under(self.manifest(vol), base)
            for r, p in files.items():
                if f"{base}/{r}" in there and p.is_file() and disk_hash(p) != there[f"{base}/{r}"]:
                    raise Refused(f"{base}/{r} is already archived with another content; nothing is overwritten")
            if new := [item(r, p) for r, p in files.items() if f"{base}/{r}" not in there]:
                self._bring(vol, unit, base, new, whole=not (vol.root / base).exists())
            entries = self._alive(vol, self._under(self.manifest(vol), base), self.tombstones())
            self._reread(vol, entries)
            return self._answer(vol, entries) if entries else State("DELETED")

    def export_repo(self, clone: Path) -> State:
        """All branches and tags in one bundle, with the proof ledger and the plan as origin/main has them. Stashes
        aren't included. The bundle is cloned once, so it is known to open."""
        def git(*args, cwd=clone):
            r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True)
            if r.returncode:
                raise Refused(f"git {args[0]} failed: {r.stderr.decode(errors='replace').strip()[-300:]}")
            return r.stdout
        head, date = git("log", "-1", "--format=%H %cs", "origin/main").decode().split()
        self.out(f"origin/main in this clone ends at {head[:12]}, committed on {date}. If GitHub has a newer commit, fetch "
                 "and run this again")
        stamp = f"{self.now():%Y%m%dT%H%M%SZ}-{head[:12]}"
        with tempfile.TemporaryDirectory(prefix="strathe_archive_") as d:
            tmp = Path(d)
            git("bundle", "create", str(tmp / "strathe.bundle"), "--branches", "--tags", "--remotes")
            git("clone", "--quiet", "--mirror", str(tmp / "strathe.bundle"), str(tmp / "opened"), cwd=tmp)
            git("cat-file", "-e", f"{head}^{{commit}}", cwd=tmp / "opened")
            for name, path in (("LEDGER.md", "proofs/LEDGER.md"), ("REMEDIATION_PLAN.md", "REMEDIATION_PLAN.md")):
                (tmp / name).write_bytes(git("show", f"origin/main:{path}"))
            return self._export_local(f"repo-{stamp}", f"05_repo/{stamp}", {
                n: tmp / n for n in ("strathe.bundle", "LEDGER.md", "REMEDIATION_PLAN.md")})

    def export_image(self, ref: str, lock_file: Path, pull) -> State:
        """One image by digest, with the uv.lock it was built from. `pull(ref, path)` writes an OCI archive."""
        m = re.fullmatch(r"[^@\s]+@sha256:([0-9a-f]{64})", ref)
        if not m:
            raise Refused("an image is named by digest: HOST/PROJECT/REPO/NAME@sha256:<64 hex digits>")
        base = f"06_images/sha256-{m.group(1)}"
        with tempfile.TemporaryDirectory(prefix="strathe_archive_") as d:
            tar = Path(d) / "image.oci.tar"
            if f"{base}/image.oci.tar" not in self.manifest(self.cfg.volumes[OPEN]):
                pull(ref, tar)
                verify_image(tar, m.group(1))
            return self._export_local(f"image-{m.group(1)[:16]}", base, {"image.oci.tar": tar, "uv.lock": lock_file})

    def confirm_partner(self, record: str) -> list[str]:
        """Partner recordings start on the drive, so nothing is copied: each cloud object must have the SHA-256 of an
        archived original. Returns the objects that don't."""
        if record not in self.cfg.records:
            raise Refused(f"{record} has no volume in the config")
        if not archive_allowed(self.registry, record):               # before anything is read (A-071)
            raise Refused(f"record {record} doesn't say archive_copies: allowed, so its data aren't read")
        vol = self.cfg.volumes[self.cfg.records[record]]
        self.check_drive(vol)
        reader, places = self.reader(RESTRICTED), dict[str, list[Path]]()
        for r, s in self.manifest(vol).items():
            places.setdefault(s, []).append(vol.root / r)
        objs = [o for o in reader.list(PARTNER_BUCKET, f"{record}/") if not o.name.endswith("/")]
        if not objs:
            raise Refused(f"nothing is at gs://{PARTNER_BUCKET}/{record}/, so nothing was compared")

        def archived(sha):                                          # and still there, not only its line
            return any(p.is_file() and disk_hash(p) == sha for p in places.get(sha, []))
        return [o.name for o in objs if not archived(reader.fetch(PARTNER_BUCKET, o.name, None))]

    # ---- status

    def _own(self, vol: Volume, job_id: str, entries: dict[str, str], dead: Deleted) -> list[str] | None:
        """The files that this job's own manifest.json names and the drive's manifest doesn't, or with another hash. A file
        that is gone together with its line is found only here. Those deleted on request are left out. None if the job's
        manifest itself is damaged or missing, because then it shows nothing."""
        base = f"04_cloud/results/{job_id}"
        if f"{base}/manifest.json" not in entries:
            return [] if f"{base}/{RECORD}" in entries else [f"{base}/manifest.json"]
        p, sha = vol.root / base / "manifest.json", entries[f"{base}/manifest.json"]
        if sha in dead:
            return []
        if not p.is_file() or disk_hash(p) != sha:
            return None
        job = parse_job_manifest(p.read_bytes(), job_id)
        return [f"{base}/{r}" for r, s in job.files.items()
                if entries.get(f"{base}/{r}") != s and not dead.meet(s, job.md5.get(r))]

    def _requests(self) -> Deleted:
        """For status only, which copies nothing. Without the requests, a file that was deleted on request looks missing."""
        try:
            return self.tombstones()
        except Refused as e:
            self.out(f"The deletion requests can't be read, so files deleted on request count as missing here: {e}")
            return Deleted()

    def job_state(self, vol: Volume, job_id: str, objs=(), dead: Deleted | None = None) -> State:
        """ARCHIVE_PENDING, ONE_COPY, CHECK OVERDUE, SAFE or ENDED_WITHOUT_RESULT, from the drive's own records, the job's
        own manifest and the objects that the bucket lists for it."""
        base = f"04_cloud/results/{job_id}"
        entries = self._under(self.manifest(vol), base)
        if not entries:
            return State(PENDING)
        dead = self._requests() if dead is None else dead
        ended = f"{base}/{RECORD}" in entries and f"{base}/manifest.json" not in entries
        gone = self._own(vol, job_id, entries, dead)
        if gone is None:
            self.out(f"{job_id}: its manifest.json on the drive is damaged or missing; run the check")
            return State(ONE_COPY)
        gone += [r for o in objs if (r := f"{base}/{o.name.split('/', 2)[2]}") not in entries and r not in gone
                 and not dead.meet(None, o.md5) and not self._deleted_here(vol, job_id, o, dead)]
        if gone:
            self.out(f"{job_id}: {len(gone)} of its files aren't on the drive, such as {gone[0]}")
            return State(PENDING)
        entries = self._alive(vol, entries, dead)
        if not entries:
            return State("DELETED")
        if not all((vol.root / r).is_file() for r in entries):
            return State(ONE_COPY)
        state = self._state(vol, entries)
        return State(ENDED, state.since) if state == SAFE and ended else state

    @staticmethod
    def _deleted_here(vol: Volume, job_id: str, o: Obj, dead: Deleted) -> bool:
        """Does the job's own manifest give this object a SHA-256 that was deleted on request?"""
        p = vol.root / f"04_cloud/results/{job_id}/manifest.json"
        return bool(dead) and p.is_file() and parse_job_manifest(p.read_bytes(), job_id).files.get(
            o.name.split("/", 2)[2]) in dead

    def status(self, tier: str) -> dict[str, State]:
        """Works without the drive: then a receipt that is newer than all of a job's objects shows that it was exported, and
        it counts as ONE_COPY. If every volume that its receipts name is attached and has nothing of it, it is gone from
        there: ARCHIVE_PENDING if the bucket still has it, else GONE. The second copy isn't asked."""
        store, bucket, out, late, unfinished = self.stores[tier], RESULTS[tier], {}, 0, 0
        today, when = self.now(), dt.datetime.fromisoformat
        attached = [v for v in self.cfg.volumes.values() if v.tier == tier and v.root.is_dir()]
        for v in attached:
            self.check_drive(v)
        self.misplaced(store, tier)
        dead = self._requests()
        for j in self._jobs(store, tier):
            objs = {o.name[len(f"{JOBS}{j}/"):]: o for o in store.list(bucket, f"{JOBS}{j}/") if not o.name.endswith("/")}
            made = objs.get("manifest.json") or objs.get(RECORD)
            if made is None:
                unfinished += 1
                continue
            holders = [v for v in attached if self._under(self.manifest(v), f"04_cloud/results/{j}")]
            volume, listed = holders[0] if holders else None, store.list(bucket, f"{RECEIPTS}/{j}/")
            receipts = [when(o.created) for o in listed]
            newest = max(when(o.created) for o in objs.values())
            lost = not holders and self._lost(j, attached, listed)
            states = [self.job_state(v, j, objs.values(), dead) for v in holders] or \
                [State(ONE_COPY if receipts and max(receipts) >= newest and not lost else PENDING)]
            out[j] = next((s for s in states if s not in (SAFE, ENDED, "DELETED")), states[0])      # the least good one
            if volume and tier == RESTRICTED and (others := self._others(volume, j, listed)):
                self.out(f"{j}: {self._on_two([volume.group, *others])}")
            since = newest if volume or receipts else when(made.created)
            if out[j] == PENDING and (today - since).days >= REMIND_DAYS:
                late += 1
        finalised = len(out)
        for j in sorted(set(store.level(bucket, f"{RECEIPTS}/")[0]) - set(self._jobs(store, tier))):
            if not any(self._under(self.manifest(v), f"04_cloud/results/{j}") for v in attached) and \
                    self._lost(j, attached, store.list(bucket, f"{RECEIPTS}/{j}/")):
                out[j] = State(GONE)
        for j, s in out.items():
            self.out(f"{j}: {s.line()}")
        self.out(f"{finalised} finalised jobs at gs://{bucket}/{JOBS}, and {unfinished} without a manifest.json")
        if late:
            self.out(f"REMINDER: {late} results have waited {REMIND_DAYS} days or more. Attach the drive and export")
        left = (self.cfg.trial_end - dt.timedelta(days=DEADLINE_DAYS) - today.date()).days
        waiting = sum(s not in (SAFE, ENDED, "DELETED") for s in out.values())
        if waiting and left <= DEADLINE_DAYS:
            self.out(f"DEADLINE: {waiting} results aren't known to be in two copies, and the export deadline is "
                     + (f"in {left} days" if left >= 0 else f"{-left} days past: start no new jobs"))
        return out

    def _lost(self, job_id: str, attached: list[Volume], receipts) -> bool:
        """No attached volume lists anything of this job. Do its receipts say that one of them should, and no other one?"""
        here, named = {v.uuid.upper(): v.group for v in attached}, self._named(receipts)
        if not named or named - set(here):
            return False
        self.out(f"{job_id}: its receipt says that it was exported to the {', '.join(sorted(here[u] for u in named))} volume, "
                 "which is attached and lists nothing of it. The second copy may still have it: run the check")
        return True

    # ---- a lost drive

    def rebuild(self, group: str, dest: Path, pick: str | None = None, only_manifest: bool = False) -> bool:
        """One volume from the second copy alone, into a new or empty folder. Every file there is compared with the newest
        stored manifest, or the one whose hash begins with `pick`, and named: good, damaged, missing, not listed, or deleted
        on request. True only if all that the manifest lists is good, but for what was deleted on request and is gone, and
        the copy holds nothing else. Good files go to their places, and MANIFEST.sha256 is written last, so a rebuild that
        was cut off never looks like an archive. The others wait under 04_cloud/archive_runs/rebuild/, for a person."""
        if self.copy is None:
            raise Refused("there is no second copy to rebuild from")
        if group not in self.cfg.volumes:
            raise Refused(f"the config has no volume {group}")
        tier, dead = self.cfg.volumes[group].tier, self.tombstones()
        asked = dict(dead), dict(dead.md5s)
        real = free_folder(dest, [Path(os.path.realpath(v.root)) for v in self.cfg.volumes.values() if (v.root / MANIFEST).is_file()])
        stored, strange = self.copy.objects(group, self.stores[tier])
        name = self._newest(group, stored, pick)
        odd = [r for r in stored if not is_safe(r)]             # such as ../x: never fetched, as it could leave the folder
        files = {r: o for r, o in stored.items() if not is_manifest(r) and r not in odd}
        real.mkdir(mode=0o700, parents=True, exist_ok=True)
        d, need = self.drive(real), stored[name].size if only_manifest else sum(o.size for o in files.values())
        if tier == RESTRICTED and not (d.encrypted and d.ownership):
            raise Refused(f"{real} isn't on an encrypted volume with ownership on: restricted data don't go there")
        if not d.writable or d.free * 10 < need * 11:
            raise Refused(f"{real} is read-only, or has less than {need:,} bytes plus 10% free")
        new, aside = Volume(group, "", real), real / RUNS / "rebuild"
        (real / INCOMING).mkdir()
        log = self._rebuild_log(tier, new)
        with self._scratch(new) as tmp:
            with log.reading([stored[name].name]):
                self.copy.fetch(group, [name], tmp)
            raw = (tmp / name).read_bytes() if (tmp / name).is_file() else b""
        if hashlib.sha256(raw).hexdigest()[:16] != name[-23:-7]:
            raise Refused(f"{name} in the second copy is damaged: its content doesn't have the hash in its name. Choose an "
                          "earlier one with --manifest, and an empty folder")
        manifest = parse_manifest(raw.decode("utf-8"))
        self.out(f"{group}: {name}, stored {stored[name].created}, lists {len(manifest)} files")
        if only_manifest:
            write_whole(real / MANIFEST, raw)
            return True
        found, placed, there = dict.fromkeys(odd, "not listed"), dict[str, Path](), "deleted on request, but still in the second copy"
        for batch in self._batches(files):
            with self._scratch(new) as tmp, log.reading([files[r].name for r in batch]):
                self.copy.fetch(group, batch, tmp)
                for r in batch:
                    p, want = tmp / r, manifest.get(r)
                    sha = None
                    if p.is_file():
                        with open(p, "r+b") as f:
                            flush_to_disk(f)                    # so that the hash is of what is on the disk
                        sha = disk_hash(p)
                    if want in dead or sha and dead.holds(sha, p):
                        found[r] = there
                        continue
                    ours = r.startswith((RUNS + "/", INCOMING + "/"))               # never archived; it could replace our log
                    found[r] = "not listed" if want is None or ours else "good" if sha == want else "damaged"
                    if sha:
                        to = real / r if found[r] == "good" else aside / found[r].replace(" ", "_") / r
                        to.parent.mkdir(parents=True, exist_ok=True)
                        os.rename(p, to)
                        os.chmod(to, 0o444)
                        placed[r] = to
        dead = self.tombstones()                                # a request may have arrived during the download
        if (dict(dead), dead.md5s) != asked:
            for r, to in placed.items():
                if manifest.get(r) in dead or dead.holds(disk_hash(to), to):
                    os.chmod(to, 0o600)
                    to.unlink()
                    found[r] = there
        gone = [r for r in manifest if r not in found]
        found |= {r: "deleted on request" if manifest[r] in dead else "missing" for r in gone}
        shutil.rmtree(real / INCOMING)
        write_whole(real / MANIFEST, raw)
        for r, state in sorted(found.items()):
            if state != "good":
                self.out(f"  {state.upper()}: {r if r.isprintable() else ascii(r)}")
        for state in ("good", "damaged", "missing", "not listed", *sorted({s for s in found.values() if s.startswith("del")})):
            self.out(f"{group}: {sum(s == state for s in found.values())} {state}")
        if odd:
            self.out(f"{group}: {len(odd)} of the files not listed weren't downloaded, because their names can't be files here")
        if strange:
            self.out(f"{group}: {strange} objects of the second copy have a name that can't be read")
        if aside.is_dir():
            self.out(f"What was downloaded but isn't good is in {aside}")
        self.out("If this is the new drive: give its volume ID and folder in the config, run the check, and export again")
        return "good" in found.values() and set(found.values()) <= {"good", "deleted on request"} and not strange

    @staticmethod
    def _newest(group: str, stored: dict[str, Obj], pick: str | None) -> str:
        """The stored manifest to use. One of T0-01's that has a CLASSES file beside it lists the files of all groups, so it
        can't serve here."""
        def hashes(rx):
            return {m[1]: r for r in stored if (m := re.fullmatch(MANIFESTS_DIR + "/" + rx, r))}
        whole = hashes(r"CLASSES\.([0-9a-f]{16})\.[0-9a-f]{16}\.json")
        ours = {h: r for h, r in hashes(r"MANIFEST\.(?:open\.)?([0-9a-f]{16})\.sha256").items() if h not in whole}
        if not ours:
            raise Refused(f"the second copy holds no manifest of the {group} volume alone. If only T0-01 has written to it, use "
                          "scripts/archive/archive_copy.py restore")
        when = {h: dt.datetime.fromisoformat(stored[r].created) for h, r in ours.items()}
        if pick is not None:
            chosen = [h for h in ours if h.startswith(pick)]
        else:
            chosen = [h for h in ours if when[h] == max(when.values())]
        if len(chosen) != 1:
            raise Refused(f"{len(chosen)} stored manifests fit. Choose one with --manifest: "
                          + ", ".join(f"{h} ({when[h]:%Y-%m-%d %H:%M:%S})" for h in sorted(ours, key=when.__getitem__)))
        return ours[chosen[0]]

    def _rebuild_log(self, tier: str, new: Volume) -> ReadLog:
        """The usual read log if its volume is attached, else one in the rebuilt folder."""
        if self._log_path(tier).parent.parent.parent.is_dir():
            return self._read_log(tier)
        path = new.root / RUNS / "reads.jsonl"
        self.out(f"The volume with our read log isn't attached. These reads are logged in {path}: give it to reads with --log")
        return ReadLog(path, self.cfg.accounts[tier], self.now)

    @staticmethod
    def _batches(files: dict[str, Obj]):
        batch, size = list[str](), 0
        for r, o in files.items():
            if batch and (size + o.size > READBACK_BATCH or len(batch) >= 1000):
                yield batch
                batch, size = [], 0
            batch.append(r)
            size += o.size
        if batch:
            yield batch

    # ---- the monthly check

    def check(self, vol: Volume, sample: int = 0, seed: int = 0) -> Report:
        """Re-reads every file and compares it with the manifest; repairs from the second copy, except what was deleted
        on request; looks for files whose line is gone too; then compares the second copy with the drive, and restores a
        sample if asked."""
        self.check_drive(vol)
        with self.lock(vol):
            self._recover(vol)
            manifest, dead, rep = self.manifest(vol), self.tombstones(), Report()
            good, damaged = {}, []
            for rel, sha in sorted(manifest.items()):
                p = vol.root / rel
                if sha in dead:
                    if p.exists():
                        rep.still_present.append(rel)
                    rep.deleted += not p.exists()
                    continue
                try:
                    found = disk_hashes(p, "sha256", *["md5"] * bool(dead.md5s)) if p.is_file() else [None]
                    if dead.md5s and p.is_file() and dead.meet(sha, found[1]):
                        rep.still_present.append(rel)
                    elif found[0] == sha:
                        good[rel] = sha
                    else:
                        damaged.append(rel)
                except OSError:
                    rep.read_errors.append(rel)
            self.check_drive(vol)       # if the drive was unplugged, every file looks missing: that isn't damage
            rep.ok, rep.unlisted = len(good), self._unlisted(vol, manifest)
            health = self._health(vol)[0]
            failed = {r: manifest[r] for r in damaged + rep.read_errors}
            self._events(vol, "drive", failed, failed)
            self._events(vol, "drive", {r: s for r, s in good.items() if health.get(("drive", r, s)) is False})
            if rep.read_errors:
                self.out("READ ERRORS: this drive is probably failing. Nothing is written to it. Start a full copy "
                         "from the second copy onto a replacement drive (plan 2d)")
                rep.unrepaired += damaged
                return rep
            for rel in damaged:
                if self._repair(vol, rel, manifest[rel], dead):
                    rep.repaired.append(rel)
                    good[rel] = manifest[rel]
                elif manifest[rel] in dead:                         # the second copy's file showed that it was deleted
                    if (vol.root / rel).exists():
                        rep.still_present.append(rel)
                    else:
                        rep.deleted += 1
                else:
                    rep.unrepaired.append(rel)
            for j in sorted({r.split("/")[2] for r in manifest if re.match(r"04_cloud/results/[^/]+/", r)}):
                rep.gone += self._own(vol, j, self._under(manifest, f"04_cloud/results/{j}"), dead) or []
            if vol.tier == RESTRICTED:
                for j in sorted({r.split("/")[2] for r in [*manifest, *rep.unlisted] if re.match(r"04_cloud/results/[^/]+/", r)}):
                    if others := self._others(vol, j):
                        rep.elsewhere.append(f"{j}: {self._on_two([vol.group, *others])}")
            if rep.gone:
                self.out("Files are gone together with their lines. Export their jobs again while the bucket has them")
            if not manifest:
                self.out(f"The {vol.group} volume's {MANIFEST} lists nothing, so nothing was checked")
            if self.copy is not None:
                self._check_copy(vol, manifest, dead, good, rep, sample, seed)
                append_lines(vol.root / RUNS / "health.jsonl", [{"time": self.now().isoformat(), "where": "check"}])
            else:
                self.out("There is no second copy: everything here is ONE_COPY")
            return rep

    @staticmethod
    def _unlisted(vol: Volume, manifest: dict) -> list[str]:
        out = []
        for d, dirs, files in os.walk(vol.root):
            here = Path(d).relative_to(vol.root).as_posix()
            dirs[:] = [x for x in dirs if not OS_FILES.fullmatch(x)
                       and (x if here == "." else f"{here}/{x}") not in (INCOMING, RUNS)]
            for f in files:
                rel = f if here == "." else f"{here}/{f}"
                if rel != MANIFEST and rel not in manifest and not OS_FILES.fullmatch(f):
                    out.append(rel)
        return sorted(out)

    def _repair(self, vol: Volume, rel: str, sha: str, dead: Deleted) -> bool:
        """Puts the second copy's file in place, if it has the manifest's SHA-256. The damaged one is set aside. A file
        that was deleted on request stays away, and its SHA-256 is added to `dead`. If the copy's file is missing or
        wrong, that is recorded as a failed proof of the copy."""
        now_dead = self.tombstones()
        if sha in now_dead:
            dead[sha] = now_dead[sha]
        if self.copy is None or sha in dead:
            return False
        if rel not in self.copy.listing(vol.group):
            self._events(vol, "copy", {rel: sha}, {rel})        # or its last good proof would go on counting
            return False
        with self._scratch(vol) as d:
            with self._reading_copy(vol, [rel]):
                self.copy.fetch(vol.group, [rel], d)
            if not (d / rel).is_file() or disk_hash(d / rel) != sha:
                self.check_drive(vol)                           # unplugged: then nothing is known about the copy
                self._events(vol, "copy", {rel: sha}, {rel})
                return False
            if now_dead.holds(sha, d / rel):
                dead[sha] = now_dead[sha]
                return False
            with open(d / rel, "r+b") as f:
                flush_to_disk(f)
            target = vol.root / rel
            if target.exists():
                aside = vol.root / RUNS / "damaged" / f"{self.now():%Y%m%dT%H%M%SZ}" / rel
                aside.parent.mkdir(parents=True, exist_ok=True)
                os.rename(target, aside)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.rename(d / rel, target)
            flush_folder(target.parent)
        self._verify(vol, {rel: sha})
        os.chmod(target, 0o444)
        self._events(vol, "drive", {rel: sha})
        return True

    def _check_copy(self, vol, manifest, dead, good, rep: Report, sample: int, seed: int) -> None:
        stored = self.copy.listing(vol.group)
        if manifest:
            name, sha = self._copy_manifest(vol, stored)            # a deletion on request changes it (A-096)
            rep.copy_differs += self._read_back(vol, {name: sha})   # it is there to rebuild a lost drive
        there = {r for r in stored if not is_manifest(r)}
        rep.copy_unlisted = sorted(there - set(manifest))
        rep.still_present += [f"second copy: {r}" for r in sorted(there) if manifest.get(r) in dead]
        rels = sorted(set(good) & there)
        if rels:
            with self._reading_copy(vol, rels):
                states = self.copy.compare(vol.group, vol.root, rels)
            differs = [r for r in rels if states[r] != "same"]
            rep.copy_differs += differs
            rep.copy_same = len(rels) - len(differs)
            self._events(vol, "copy", {r: good[r] for r in rels}, differs)
        if missing := {r: s for r, s in good.items() if r not in there}:
            self._events(vol, "copy", missing, missing)
            try:
                self._second_copy(vol, missing)
                rep.copy_uploaded = sorted(missing)
            except DriveGone:
                raise
            except Refused as e:                                    # keep the report of everything else
                self.out(str(e))
                rep.copy_differs += sorted(missing)
        if sample:
            pool = sorted(set(good) - set(rep.copy_differs))
            chosen = random.Random(seed).sample(pool, min(sample, len(pool)))
            rep.sample_bad = self._read_back(vol, {r: good[r] for r in chosen})
            rep.sample_ok = len(chosen) - len(rep.sample_bad)

    # ---- cloud clean-up

    def cleanup(self, tier: str, job_id: str, retention_days: int) -> tuple[list[str], dict[str, str]]:
        """(objects you may delete, {object: why not}). Both copies are read again now, because a deletion can't be
        undone. This only lists: the archive accounts can't delete, and you run the clean-up yourself."""
        reader, bucket, folder = self.reader(tier), RESULTS[tier], f"{JOBS}{job_id}/"
        objs = [o for o in reader.list(bucket, folder) if o.name != folder]
        names = {o.name[len(folder):] for o in objs}
        if not names & {"manifest.json", RECORD}:
            raise Refused(f"{job_id} has no manifest.json and no {RECORD}: it hasn't ended")
        job, listed = self._read_job(reader, tier, job_id, names)
        vol = self._volume_for(tier, job_id, job, next((o for o in objs if o.name == folder + DEFINITION), None))
        self.check_drive(vol)
        with self.lock(vol):
            manifest, why, sound = self.manifest(vol), {}, {}
            for o in objs:
                short = o.name[len(folder):]
                rel, uri = f"04_cloud/results/{job_id}/{short}", f"gs://{bucket}/{o.name}#{o.generation}"
                sha, p = manifest.get(rel), vol.root / rel
                if self.now() < dt.datetime.fromisoformat(o.created) + dt.timedelta(days=retention_days):
                    why[uri] = "its retention period isn't over"
                elif sha is None or listed.get(short, sha) != sha:
                    why[uri] = f"it isn't in the drive's {MANIFEST} with its own hash"
                elif not p.is_file() or disk_hash(p) != sha:
                    why[uri] = "the drive's copy is missing or damaged"
                elif self.copy is None:
                    why[uri] = "there is no second copy"
                elif disk_hash(p, "md5") != o.md5 if o.md5 else reader.fetch(bucket, o.name, None) != sha:
                    why[uri] = "the object isn't the one that was archived"
                else:
                    sound[rel] = (sha, uri)
            bad = set(self._read_back(vol, {r: s for r, (s, _) in sound.items()})) if sound else set()
            for rel in bad:
                why[sound[rel][1]] = "the second copy is missing or damaged"
            return [u for r, (_, u) in sound.items() if r not in bad], why


# ---------------------------------------------------------------- container images


def pull_image(token: Callable[[], str], ref: str, out: Path, base: str | None = None) -> None:
    """Pulls one platform image by digest over the registry's HTTP API and writes an OCI archive."""
    host, _, path = ref.partition("/")
    name, digest = path.split("@")
    auth = base64.b64encode(f"oauth2accesstoken:{token()}".encode()).decode()
    root = base or f"https://{host}"

    def get(kind, d, accept="*/*"):
        req = urllib.request.Request(f"{root}/v2/{name}/{kind}/{d}",
                                     headers={"Authorization": f"Basic {auth}", "Accept": accept})
        try:
            return _HTTP.open(req, timeout=120)
        except urllib.error.HTTPError as e:
            raise Refused(f"the registry answered {e.code} for {kind}/{d}") from None

    def add(tar, name_, data: bytes):
        info = tarfile.TarInfo(name_)
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))

    with get("manifests", digest, "application/vnd.oci.image.manifest.v1+json, "
             "application/vnd.docker.distribution.manifest.v2+json") as r:
        manifest = r.read()
    m = json.loads(manifest)
    if "layers" not in m:
        raise Refused("this digest is an index, not a platform image (plan 2c records the platform image's digest)")
    with tarfile.open(out, "w") as tar:
        add(tar, "oci-layout", b'{"imageLayoutVersion":"1.0.0"}')
        add(tar, "index.json", json.dumps({"schemaVersion": 2, "manifests": [
            {"mediaType": m["mediaType"], "digest": digest, "size": len(manifest)}]}).encode())
        add(tar, f"blobs/{digest.replace(':', '/')}", manifest)
        for d, size in {b["digest"]: b["size"] for b in [m["config"], *m["layers"]]}.items():
            info = tarfile.TarInfo(f"blobs/{d.replace(':', '/')}")
            info.size = size
            with get("blobs", d) as r:
                tar.addfile(info, r)


def verify_image(tar_path: Path, digest: str) -> None:
    """The archive holds exactly the image with this digest: its manifest, config and every layer have their hashes."""
    try:
        with tarfile.open(tar_path) as tar:
            def sha(d):
                h = hashlib.sha256()
                f = tar.extractfile(f"blobs/{d.replace(':', '/')}")
                while block := f.read(CHUNK):
                    h.update(block)
                return "sha256:" + h.hexdigest()
            top = f"sha256:{digest}"
            if [m["digest"] for m in json.load(tar.extractfile("index.json"))["manifests"]] != [top]:
                raise Refused("the image archive is for another digest")
            m = json.load(tar.extractfile(f"blobs/sha256/{digest}"))
            for d in [top, m["config"]["digest"], *(x["digest"] for x in m["layers"])]:
                if sha(d) != d:
                    raise Refused(f"the image archive's {d[:19]} doesn't have its hash")
    except (tarfile.TarError, KeyError, ValueError, TypeError, AttributeError) as e:
        raise Refused(f"the image archive isn't complete ({type(e).__name__})") from None


# ---------------------------------------------------------------- restore, from the drive alone


def free_folder(dest: Path, volumes: list[Path]) -> Path:
    """A folder that a restore may fill: new or empty, outside these archives and outside Git."""
    real = Path(os.path.realpath(dest))
    if real.exists() and (not real.is_dir() or any(real.iterdir())):
        raise Refused("the restore folder isn't empty")
    near = next(p for p in (real, *real.parents) if p.exists())
    if any(os.path.samefile(p, v) for p in (near, *near.parents) for v in volumes):
        raise Refused("the restore folder is inside the archive")
    if any((p / ".git").exists() for p in (near, *near.parents)):
        raise Refused("the restore folder is inside a Git working tree (A-082)")
    return real


def restore(root: Path, job_id: str, dest: Path, dead: Deleted, out=print, open_root: Path | None = None) -> bool:
    """Copies a job and its image from the drive into a new folder, and proves every file against the drive's manifest and
    the job's own. `open_root` is the open volume, for the image of a restricted job. Uses no cloud and no config. True only
    if the job is complete, its image included. From the drive alone, nothing shows that a file which the job's manifest
    doesn't name was once there: the monthly check and status look for those."""
    if not JOB_ID.fullmatch(job_id):
        raise Refused(f"{job_id!r} isn't a job ID")
    drive = Path(os.path.realpath(root))
    if not drive.is_dir():
        raise DriveGone(f"no archive at {root}")
    volumes = [drive]
    if open_root is not None:
        volumes.append(Path(os.path.realpath(open_root)))
        if not (volumes[1] / MANIFEST).is_file():
            raise DriveGone(f"no archive at {open_root}")
    real = free_folder(dest, volumes)
    manifest = read_manifest(drive / MANIFEST)
    base = f"04_cloud/results/{job_id}/"
    todo = {r: s for r, s in manifest.items() if r.startswith(base)}
    if not todo:
        raise Refused(f"{job_id} isn't in this volume's {MANIFEST}")
    real.mkdir(mode=0o700, parents=True, exist_ok=True)
    bad, done, deleted = [], [], 0

    def bring(rels: dict[str, str], strip: str, to: Path, drive: Path = drive) -> None:
        nonlocal deleted
        for rel, sha in rels.items():
            if dead.holds(sha, drive / rel):
                deleted += 1
                continue
            p = to / rel[len(strip):]
            done.append(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            if (drive / rel).is_file():
                shutil.copyfile(drive / rel, p)
            if not p.is_file() or disk_hash(p) != sha:
                p.unlink(missing_ok=True)
                bad.append(rel)
                done.pop()

    bring(todo, base, real / job_id)
    image, whole = None, False
    if (own := real / job_id / "manifest.json").is_file():
        job, whole = parse_job_manifest(own.read_bytes(), job_id), True
        for r, s in job.files.items():
            dead.meet(s, job.md5.get(r))
        bad += [f"{base}{r}" for r, s in job.files.items() if s not in dead and todo.get(base + r) != s]
        # a deletion also takes the partner's lines out of the drive's manifest (A-096)
        deleted += sum(s in dead and base + r not in todo for r, s in job.files.items())
        image = job.image
    else:
        out(f"{job_id}: its manifest.json isn't there, so nothing shows that the job is complete")
    out(f"{job_id}: {len(done)} files restored and verified, {len(bad)} bad or missing, "
        f"{deleted} deleted on request")
    if base + RECORD in todo:
        out(f"{job_id} has a {RECORD}, so it is never citable")
    if image:
        digest = image.rpartition("@sha256:")[2]                    # parse_job_manifest() takes no image without one
        folder, before = f"06_images/sha256-{digest}/", len(bad)
        for volume in volumes:
            layers = {r: s for r, s in read_manifest(volume / MANIFEST).items()
                      if r.startswith(folder)}
            if layers:
                bring(layers, folder, real / "image", volume)
                break
        tar = real / "image" / "image.oci.tar"
        if not layers:
            out(f"Its image isn't here: {image}. Images are on the open volume: give --open-root")
        try:
            if tar.is_file() and (real / "image" / "uv.lock").is_file() and len(bad) == before:
                verify_image(tar, digest)
                out(f"Its image is verified. To load it: docker load -i {tar}")
            else:
                whole = False
                out(f"{job_id}: without its image it isn't complete")
        except Refused as e:
            whole = False
            out(f"Its image can't be used: {e}")
    for r in bad:
        out(f"  BAD: {r}")
    return whole and not bad and not deleted


# ---------------------------------------------------------------- our read log against Google's


def compare_reads(ours: list[dict], theirs: list[dict], account: str, since: dt.datetime, until: dt.datetime,
                  slack: dt.timedelta = dt.timedelta(minutes=5)) -> tuple[list[str], list[str]]:
    """(reads only we logged, reads only Google logged), for one account, from Cloud Storage's data-access log
    (`gcloud logging read --format=json`). Either is an incident (plan 2d)."""
    def when(s):
        return dt.datetime.fromisoformat(s)

    runs: dict[tuple, dict] = {}
    for e in ours:
        if e["account"] == account:
            runs.setdefault((e["uri"], e["start"]), {}).update(e)
    windows: dict[str, list] = {}
    for (uri, start), e in runs.items():
        # A read that never logged its end was cut off, within a token's hour. One that was cut off or failed may never
        # have reached Google, so it explains an entry there but isn't missed.
        a = when(start)
        b = when(e["end"]) if "end" in e else a + dt.timedelta(hours=1)
        windows.setdefault(uri, []).append([a - slack, b + slack, a, not e.get("ok")])
    unknown = []
    for e in sorted(theirs, key=lambda e: when(e["timestamp"])):
        p = e.get("protoPayload", {})
        if p.get("methodName") != "storage.objects.get" or \
                p.get("authenticationInfo", {}).get("principalEmail") != account or \
                p.get("status", {}).get("code"):                                        # refused or not found: no read
            continue
        t = when(e["timestamp"])
        m = re.fullmatch(r"projects/_/buckets/([^/]+)/objects/(.+)", p.get("resourceName", ""), re.S)
        uri = f"gs://{m.group(1)}/{m.group(2)}" if m else "?"
        hits = [w for w in windows.get(uri, []) if w[0] <= t <= w[1]]
        # One entry vouches for one read: the one whose window ends first, which leaves the most for later entries.
        for w in sorted((w for w in hits if not w[3]), key=lambda w: w[1])[:1]:
            w[3] = True
        if not hits and since <= t < until:
            unknown.append(f"{uri} at {e['timestamp']}")
    unseen = [f"{uri} at {w[2].isoformat()}" for uri, ws in windows.items() for w in ws
              if since <= w[2] < until and not w[3]]
    return sorted(unseen), sorted(unknown)


# ---------------------------------------------------------------- command line


def scan(vol: Volume) -> list[str]:
    return [f"{p.relative_to(vol.root).as_posix()}: {kind}" for p in sorted(vol.root.rglob("*"))
            if p.is_file() and (kind := find_secret(p))]


def _day(s: str) -> dt.datetime:
    return dt.datetime.combine(dt.date.fromisoformat(s), dt.time(), dt.timezone.utc)


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--config", type=Path, help="the private config, outside Git")
    ap.add_argument("--registry", type=Path, default=Path(__file__).resolve().parent.parent / "data_registry",
                    help="data_registry/ of an up-to-date clone: rights records and deletion requests")
    ap.add_argument("--private-deletions", type=Path, metavar="DIR",
                    help="the private deletion records, on the owner's private volume (A-096)")
    ap.add_argument("--no-second-copy", action="store_true", help="after the credit's end; everything is then ONE_COPY")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("status", "export", "cleanup"):
        s = sub.add_parser(name)
        s.add_argument("--tier", choices=(OPEN, RESTRICTED), default=OPEN)
        if name != "status":
            s.add_argument("--job", required=name == "cleanup")
        if name == "cleanup":
            s.add_argument("--retention-days", type=int, required=True)
    sub.add_parser("weekly")
    sub.add_parser("sealed")
    sub.add_parser("repo").add_argument("--clone", type=Path, required=True)
    s = sub.add_parser("image")
    s.add_argument("--ref", required=True)
    s.add_argument("--lock", type=Path, required=True)
    sub.add_parser("partner").add_argument("--record", required=True)
    s = sub.add_parser("check")
    s.add_argument("--group", help="one volume (default: every volume that is attached)")
    s.add_argument("--sample", type=int, default=0, help="also restore this many files per volume (quarterly)")
    s = sub.add_parser("reads")
    s.add_argument("--tier", choices=(OPEN, RESTRICTED), default=OPEN)
    s.add_argument("--gcs-log", type=Path, required=True)
    s.add_argument("--since", type=_day, required=True)
    s.add_argument("--until", type=_day, required=True)
    s.add_argument("--log", type=Path, action="append", default=[], help="another of our read logs, such as a rebuild's")
    sub.add_parser("scan").add_argument("--group", default=OPEN)
    s = sub.add_parser("rebuild")
    s.add_argument("--group", required=True, help="the volume to rebuild: open, or a restricted group")
    s.add_argument("--dest", type=Path, required=True, help="a new or empty folder; for restricted data on an encrypted volume")
    s.add_argument("--manifest", help="the first hex digits of the stored manifest to use (default: the newest)")
    s.add_argument("--manifest-only", action="store_true", help="bring only MANIFEST.sha256, if the drive's is damaged")
    s = sub.add_parser("restore")
    s.add_argument("--root", type=Path, required=True)
    s.add_argument("--open-root", type=Path, help="the open volume, which holds the image of a restricted job")
    s.add_argument("--job", required=True)
    s.add_argument("--dest", type=Path, required=True)
    return ap


def unlock_groups(copy: RcloneCopy, groups, prompt=getpass.getpass) -> None:
    """Each restricted group has its own passphrase (A-084), so that destroying one destroys only one. A group with
    nothing stored can't show that a passphrase is wrong, and a mistyped one would make a copy nobody can open: so the
    first time it is asked twice."""
    given = {}
    for g in groups:
        given[g] = prompt(f"Passphrase for {g} (from your password manager): ")
        if copy.is_empty(g):
            if len(given[g]) < MIN_PASSPHRASE:
                raise Refused(f"the passphrase for {g} is shorter than {MIN_PASSPHRASE} characters")
            if prompt(f"Nothing is stored for {g} yet. The same passphrase again: ") != given[g]:
                raise Refused(f"the two passphrases for {g} differ; nothing was uploaded")
    if len(set(given.values())) != len(given):
        raise Refused("two groups were given the same passphrase")
    for g, p in given.items():
        copy.unlock(g, p)


def run(args, out=print) -> int:
    if args.cmd == "restore":
        dead = load_tombstones(args.registry, args.private_deletions)
        return 0 if restore(args.root, args.job, args.dest, dead, out, args.open_root) else 1
    if not args.config:
        raise Refused("--config is needed")
    if any((p / ".git").exists() for p in args.config.resolve().parents):
        raise Refused("the config is inside a Git working tree; it names partner groups, so keep it outside (A-082)")
    cfg = load_config(args.config.read_text(encoding="utf-8"))
    if args.cmd == "scan":
        found = scan(cfg.volumes[args.group])
        for x in found:
            out(x)
        out(f"{len(found)} files look like they hold a secret")
        return 1 if found else 0
    if args.cmd == "reads":
        a = Archive(cfg, args.registry, {}, out=out)
        ours = [e for p in (a._log_path(args.tier), *args.log) for e in read_lines(p)]
        unseen, unknown = compare_reads(ours, json.loads(args.gcs_log.read_text("utf-8")),
                                        cfg.accounts[args.tier], args.since, args.until)
        for title, xs in (("only in our log", unseen), ("only in Google's log", unknown)):
            out(f"{len(xs)} reads {title}")
            for x in xs:
                out(f"  {x}")
        return 1 if unseen or unknown else 0

    tokens = {t: Token(a) for t, a in cfg.accounts.items()}
    copy = None if args.no_second_copy else RcloneCopy(tokens)
    archive = Archive(cfg, args.registry, {t: GcsStore(k) for t, k in tokens.items()}, copy, out=out,
                      private_deletions=args.private_deletions)
    attached = [g for g, v in cfg.volumes.items() if v.root.is_dir()]
    if args.cmd == "check" and args.group:
        attached = [g for g in attached if g == args.group]
    restricted = args.cmd in ("sealed", "check") or \
        args.cmd in ("export", "cleanup") and args.tier == RESTRICTED
    if args.cmd == "rebuild" and copy and args.group != OPEN:
        if args.group not in cfg.volumes or copy.is_empty(args.group):
            raise Refused(f"nothing is stored for {args.group}, or the config has no such volume")
        unlock_groups(copy, [args.group])
    if copy and restricted:
        unlock_groups(copy, [g for g in attached if g != OPEN])

    if args.cmd == "status":
        archive.status(args.tier)
        return 0
    if args.cmd == "rebuild":
        return 0 if archive.rebuild(args.group, args.dest, args.manifest, args.manifest_only) else 1
    if args.cmd == "export":
        return 1 if archive.export_all(args.tier, args.job) else 0
    if args.cmd == "weekly":
        return 1 if archive.weekly() else 0
    if args.cmd == "sealed":
        state = archive.export_folder(RESTRICTED, SEALED_BUCKET, "", cfg.private_group, "07_sealed")
        out(f"07_sealed: {state.line()}")
        return 1 if state == "EMPTY" else 0
    if args.cmd == "repo":
        out(f"05_repo: {archive.export_repo(args.clone).line()}")
        return 0
    if args.cmd == "image":
        out(archive.export_image(args.ref, args.lock, lambda ref, p: pull_image(tokens[OPEN], ref, p)).line())
        return 0
    if args.cmd == "partner":
        bad = archive.confirm_partner(args.record)
        out(f"{len(bad)} cloud objects don't match an archived original")
        for x in bad:
            out(f"  {x}")
        return 1 if bad else 0
    if args.cmd == "cleanup":
        may, why = archive.cleanup(args.tier, args.job, args.retention_days)
        for u in may:
            out(f"may be deleted: {u}")
        for u, w in why.items():
            out(f"KEEP {u}: {w}")
        return 1 if why else 0
    if not attached:
        raise DriveGone("no volume is attached")
    missing = [] if args.group else [g for g in cfg.volumes if g not in attached]
    for g in missing:
        out(f"{g}: NOT CHECKED, its volume isn't attached. --group checks one volume alone")
    healthy = not missing
    for g in attached:                                              # check
        seed = random.SystemRandom().randrange(2**32)
        rep = archive.check(cfg.volumes[g], args.sample, seed)
        healthy &= rep.healthy()
        out(f"{g}: {'healthy' if rep.healthy() else 'NEEDS ATTENTION'} (sample seed {seed})")
        for k, v in vars(rep).items():
            if v:
                out(f"  {k}: {v if isinstance(v, int) else len(v)}")
                for x in v if isinstance(v, list) else []:
                    out(f"    {x}")
    return 0 if healthy else 1


def main(argv=None) -> int:
    try:
        return run(parser().parse_args(argv))
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    except OSError as e:                                            # such as the drive being unplugged
        print(f"STOPPED: {e}. Nothing unfinished is in place; run the same command again", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
