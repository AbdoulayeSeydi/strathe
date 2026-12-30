"""Fakes for the archive tests: a cloud that enforces the plan's permissions, a second copy, drives in temporary folders.
Everything here is synthetic. No test reaches a network, a real drive or a credential."""
import datetime as dt
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(os.environ.get("ARCHIVE_PULL_SCRIPT") or Path(__file__).resolve().parents[2] / "scripts" / "archive_pull.py")
spec = importlib.util.spec_from_file_location("archive_pull", SCRIPT)
ap = importlib.util.module_from_spec(spec)
sys.modules["archive_pull"] = ap
spec.loader.exec_module(ap)

T0 = dt.datetime(2026, 12, 26, 12, tzinfo=dt.timezone.utc)
OPEN_SA, RESTRICTED_SA = "archive-open@fake.test", "archive-restricted@fake.test"
UUIDS = {"open": "AAAA-1", "owner_private": "BBBB-2", "partner_a": "CCCC-3", "partner_b": "DDDD-4"}

IMAGE = "host.test/p/r/n@sha256:" + "0" * 64


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def md5(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


def oci(*layers: bytes):
    """(digest, OCI archive) of a small image, as pull_image() writes it."""
    config = b'{"os":"linux"}'
    m = json.dumps({"mediaType": "application/vnd.oci.image.manifest.v1+json", "config": {"digest": "sha256:" + sha(config)},
                    "layers": [{"digest": "sha256:" + sha(b)} for b in layers]}).encode()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as t:
        for name, b in {"index.json": json.dumps({"manifests": [{"digest": "sha256:" + sha(m)}]}).encode(),
                        **{f"blobs/sha256/{sha(b)}": b for b in (m, config, *layers)}}.items():
            info = tarfile.TarInfo(name)
            info.size = len(b)
            t.addfile(info, io.BytesIO(b))
    return sha(m), out.getvalue()


class Cloud:
    """Working buckets shared by the two accounts, each seeing only what the plan lets it read (2c, A-071)."""

    def __init__(self, registry):
        self.registry, self.objects, self.reads, self.meta = registry, {}, [], {}
        self.break_after = None                         # raise OSError after this many more blocks, as an unplug would

    def add(self, bucket, name, data, created="2026-12-20T00:00:00Z", md5=True):
        self.objects[bucket, name] = (data, created, md5)

    def add_job(self, tier, job_id, files, records=(), image=None, unlisted=None, created="2026-12-20T00:00:00Z",
                listed_md5=True, manifest_md5=False, codes=None, defined=None):
        """`codes`: the registry codes on its definition, which each restricted job has. By default, those of `records`.
        `defined`: the records of the definition's own inputs, by default `records` too."""
        bucket = ap.RESULTS[tier]
        if tier == "restricted" or codes is not None:
            self.add(bucket, f"results/{job_id}/definition.json", json.dumps({"labels": {"job_id": job_id}, "inputs": [
                {"rights_record": r} for r in (records if defined is None else defined)]}).encode(), created)
            self.mark(bucket, job_id, [r for r in records if r.startswith("partner_")] if codes is None else codes)
        man = {"job_id": job_id, "image": image or IMAGE, "data_rights_record_ids": list(records),
               "inputs": [{"sha256": sha(r.encode()), "rights_record": r} for r in records],
               "outputs": [{"path": r, "sha256": sha(b), "class": "B"} for r, b in files.items() if "logs/" not in r],
               "logs": [{"path": r, "sha256": sha(b)} for r, b in files.items() if "logs/" in r]}
        for e in [*man["outputs"], *man["logs"]] if manifest_md5 else []:
            e["md5"] = md5(files[e["path"]])
        for r, b in {**files, **(unlisted or {}), "manifest.json": json.dumps(man).encode()}.items():
            self.add(bucket, f"results/{job_id}/{r}", b, created, listed_md5)


    def mark(self, bucket, job_id, codes):
        self.meta[bucket, f"results/{job_id}/definition.json"] = {"registry-codes": json.dumps(codes)}


class Store:
    def __init__(self, cloud, account):
        self.c, self.account = cloud, account

    def _may(self, bucket, name):
        if self.account == OPEN_SA:
            return bucket in ("strathe-results", "strathe-data-open")
        if bucket == "strathe-data-partner":            # IAM opens a prefix only when the record allows it
            return ap.archive_allowed(self.c.registry, name.split("/")[0])
        return bucket in ("strathe-results-restricted", "strathe-sealed")

    def _check(self, bucket, name):
        if not self._may(bucket, name):
            raise ap.Refused(f"Cloud Storage answered 403 for {bucket}/{name}")

    def list(self, bucket, prefix):
        self._check(bucket, prefix)
        return [ap.Obj(n, len(d), hashlib.md5(d).hexdigest() if m else None, t, "1", self.c.meta.get((b, n), {}))
                for (b, n), (d, t, m) in sorted(self.c.objects.items()) if b == bucket and n.startswith(prefix)]

    def level(self, bucket, prefix):
        self._check(bucket, prefix)
        names = [n[len(prefix):] for b, n in self.c.objects if b == bucket and n.startswith(prefix) and n != prefix]
        return sorted({n.split("/")[0] for n in names if "/" in n}), sorted(n for n in names if "/" not in n)

    def read(self, bucket, name):
        self._check(bucket, name)
        data = self.c.objects[bucket, name][0]
        self.c.reads.append((self.account, f"gs://{bucket}/{name}"))
        for i in range(0, len(data), 1000):
            if self.c.break_after is not None:
                self.c.break_after -= 1
                if self.c.break_after < 0:
                    raise OSError(6, "Device not configured")
            yield data[i:i + 1000]

    def create(self, bucket, name, data):
        self._check(bucket, name)
        assert name.startswith("ledger/archive/"), "the archive accounts may create receipts only"
        if (bucket, name) in self.c.objects:
            raise ap.Exists
        self.c.add(bucket, name, data)


class Copy:
    """The second copy: create-only, and every group but the open one is stored scrambled."""

    def __init__(self):
        self.files, self.fetched, self.times = {}, [], dict[tuple[str, str], str]()

    @staticmethod
    def _flip(group, b):
        return b if group == "open" else bytes(x ^ 0x5A for x in b)

    def listing(self, group):
        return {r for g, r in self.files if g == group}

    def put(self, group, root, rels):
        for r in rels:
            assert (group, r) not in self.files, "the archive accounts can't overwrite"
            self.files[group, r] = self._flip(group, (Path(root) / r).read_bytes())
            self.times[group, r] = (T0 + dt.timedelta(minutes=len(self.times))).isoformat()        # Google's own clock

    def fetch(self, group, rels, dest):
        for r in rels:
            if (group, r) in self.files:
                self.fetched.append((group, r))
                p = Path(dest) / r
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(self._flip(group, self.files[group, r]))

    def compare(self, group, root, rels):
        return {r: "same" if self._flip(group, self.files[group, r]) == (Path(root) / r).read_bytes() else "differs"
                for r in rels}

    def objects(self, group, store):
        return {r: ap.Obj(f"gs://copy/{g}/{r}", len(b), created=self.times.get((g, r), "2026-12-20T00:00:00Z"))
                for (g, r), b in self.files.items() if g == group}, 0

    def uris(self, group, rels):
        return [f"gs://copy/{group}/{r}" for r in rels if (group, r) in self.files]


class World:
    def __init__(self, tmp):
        self.tmp, self.time, self.lines = tmp, T0, []
        self.registry = tmp / "repo" / "data_registry"
        (self.registry / "sources").mkdir(parents=True)
        self.private = tmp / "drive" / "owner_private" / "deletions"
        self.private.mkdir(parents=True, exist_ok=True)
        self.cloud, self.copy = Cloud(self.registry), Copy()
        self.roots = {g: tmp / "drive" / g / "Strathe_Data" for g in UUIDS}
        for r in self.roots.values():
            r.mkdir(parents=True)
        self.spare = dict(volume_uuid="EEEE-5", encrypted=True, ownership=True, writable=True, free=10**9)      # a new drive
        self.info = {g: dict(volume_uuid=u, encrypted=True, ownership=True, writable=True, free=10**9)
                     for g, u in UUIDS.items()}
        self.raw = {"volumes": {g: {"uuid": UUIDS[g], "root": str(r)} for g, r in self.roots.items()},
                    "accounts": {"open": OPEN_SA, "restricted": RESTRICTED_SA}, "private_group": "owner_private",
                    "records": {"partner_a_flights": "partner_a", "partner_a_pool": "partner_a",
                                "partner_b_dives": "partner_b"}, "trial_end": "2027-03-20"}
        self.cfg = ap.load_config(json.dumps(self.raw))
        self.archive = self.new()

    def new(self, copy=True):
        stores = {"open": Store(self.cloud, OPEN_SA), "restricted": Store(self.cloud, RESTRICTED_SA)}
        return ap.Archive(self.cfg, self.registry, stores, self.copy if copy else None, self.drive, self.now,
                          self.lines.append, self.private)

    def now(self):
        self.time += dt.timedelta(seconds=1)
        return self.time

    def drive(self, root):
        return ap.DriveInfo(**next((self.info[g] for g, r in self.roots.items() if r == root), self.spare))

    def vol(self, group="open"):
        return self.cfg.volumes[group]

    def allow(self, record, value="allowed"):
        (self.registry / "sources" / f"{record}.yaml").write_text(
            f"kind: partner_source\nsource_id: {record}\narchive_copies: {value}\n")

    def tombstone(self, *blobs, request="del_20270131_01", private=True, by_place=(), kept=()):
        """Git's file, without hashes, and the private record that holds them (A-096), with every field T0-15A writes.
        `by_place`: files it knew only by their MD5. `kept`: models the agreement lets us keep."""
        for d in (self.registry / "deletions", self.private):
            d.mkdir(exist_ok=True)
        (self.registry / "deletions" / f"{request}.yaml").write_text(
            f"request_id: {request}\nstatus: DELETION_PENDING\nrequested_on: '2027-01-31'\napproved_on: '2027-01-31'\n"
            f"due: '2027-03-02'\nclaims: []\nprivate_record: {str(private).lower()}\n")
        if private:
            record = {"request_id": request, "status": "DELETION_PENDING", "requested_on": "2027-01-31",
                      "approved_on": "2027-01-31", "due": "2027-03-02", "claims": [], "class_c": "keep",
                      "datasets": ["partner_a_pool"], "jobs": [], "locations": [],
                      "objects": [{"id": f"obj_{i:06}", "sha256": sha(b), "class": "A"} for i, b in enumerate(blobs)],
                      "kept": [{"id": f"obj_{i:06}", "sha256": sha(b), "md5": md5(b)} for i, b in enumerate(kept, 200)]}
            if by_place:
                record["place_md5"] = [{"id": f"obj_{i:06}", "md5": md5(b), "class": "A"}
                                       for i, b in enumerate(by_place, 100)]
            (self.private / f"{request}.yaml").write_text(yaml.safe_dump(record, sort_keys=False))

    def drop_lines(self, *rels, group="open"):
        """What T0-15A does to the drive's manifest (A-096)."""
        p = self.roots[group] / "MANIFEST.sha256"
        p.write_text("".join(x for x in p.read_text().splitlines(True) if not any(x.endswith(f"./{r}\n") for r in rels)))

    def on_drive(self, group="open"):
        """Every file on a volume but our own logs and the lock."""
        root = self.roots[group]
        return {p.relative_to(root).as_posix(): p for p in root.rglob("*")
                if p.is_file() and p.name != ".lock" and ap.RUNS not in p.relative_to(root).as_posix()}

    def image(self, *layers, lock=b"lock"):
        """Exports an image. Returns its reference and the answer."""
        digest, tar = oci(*(layers or (b"layer",)))
        (self.tmp / "uv.lock").write_bytes(lock)
        ref = f"host.test/p/r/n@sha256:{digest}"
        return ref, self.archive.export_image(ref, self.tmp / "uv.lock", lambda ref, p: p.write_bytes(tar))

    def lose(self, rel, group="open", line=False):
        """The file disappears from the drive, and its line from the manifest too if `line`."""
        p = self.roots[group] / rel
        os.chmod(p, 0o600)
        p.unlink()
        if line:
            self.drop_lines(rel, group=group)

    def damage(self, rel, data=b"rot", group="open"):
        p = self.roots[group] / rel
        os.chmod(p, 0o600)
        p.write_bytes(data)

    def text(self):
        return "\n".join(self.lines)


@pytest.fixture
def w(tmp_path):
    world = World(tmp_path)
    yield world
    for p in tmp_path.rglob("*"):                       # Windows can't delete read-only files
        if p.is_file():
            os.chmod(p, 0o600)
    shutil.rmtree(tmp_path, ignore_errors=True)


FILES = {"out/a.csv": b"a" * 5000, "out/b.csv": b"b" * 3000, "logs/run.jsonl": b"{}\n"}
JOB = "04_cloud/results/job1"


@pytest.fixture
def job(w):
    """One open job, exported in both copies."""
    w.cloud.add_job("open", "job1", FILES)
    assert w.archive.export_job("open", "job1") == "SAFE"
    return w


@pytest.fixture
def imaged(w):
    """The same with its image archived too, so that a restore can be complete."""
    w.cloud.add_job("open", "job1", FILES, image=w.image()[0])
    assert w.archive.export_job("open", "job1") == "SAFE"
    return w
