#!/usr/bin/env python3
"""T0-01: the encrypted cloud copy of the archive drive (plan §2d, A-084, A-091; within the credit, A-090).

Copies every file listed in the drive's MANIFEST.sha256 to the two archive buckets in `strathe-store`:
  - open data, as they are, to gs://strathe-archive-open/Strathe_Data/;
  - restricted data, encrypted on this Mac first (rclone crypt, file names included), one passphrase per
    group, to gs://strathe-archive-restricted/<group>/. Google stores only ciphertext.
The manifest itself lists every file's name and hash, partner files included (A-082), so it must be in a
restricted group and is stored encrypted, under a name with its own hash; the open bucket gets a manifest of
the open files only. Then it proves the copy, in three steps:
  1. every local file matches its SHA-256 in the manifest (before anything is uploaded);
  2. every cloud object matches its local file (`rclone check` for open data, by MD5; `rclone cryptcheck` for
     restricted data, by re-encrypting with each object's nonce). With step 1 this means every manifest file
     verifies in the cloud copy;
  3. a seeded random sample is downloaded (decrypted), and each file's SHA-256 is compared with the manifest.

Which file belongs to which group comes from a private classes file that never goes into Git (A-082):
it may contain partner path names. Every manifest file must match exactly one entry, or nothing runs. That
catches a partner folder listed twice, but not one that sits, unlisted, inside a folder listed as open. So
before any passphrase is asked, `run` shows every folder that holds open files, at any depth, with its file
count, writes every open file's name to a private file next to the classes file, and uploads nothing until
you type the confirmation. The classes file is stored encrypted next to the manifest, so a restore needs
neither the drive nor a local classes file.

Usage (the runbook is README.md, next to this file):
  python3 scripts/archive/archive_copy.py plan --root /Volumes/Expansion/Strathe_Data --classes PRIVATE.json
  python3 scripts/archive/archive_copy.py run  --root ... --classes ... [--sample 40]
  python3 scripts/archive/archive_copy.py restore --group <id|open> --dest DIR --manifest-group owner_private
      (from the cloud alone; add --root and --classes to use the drive's manifest instead)

`plan` reads only file sizes and uploads nothing. `run` and `restore` ask for each needed passphrase twice;
it is never printed, never passed on a command line and never written to disk. Each group needs its own
passphrase, and one that can't read a group's existing objects is refused. Python standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

MANIFEST_NAME = "MANIFEST.sha256"
OPEN_BUCKET = "strathe-archive-open"
RESTRICTED_BUCKET = "strathe-archive-restricted"
OPEN_PREFIX = "Strathe_Data"           # the drive's folder name, kept as the top folder of the open bucket
GCS_REMOTE = "STRATHE_GCS"             # rclone remotes are configured by environment variables only
AGENT_USER = "strathe-agent"           # the drive must not be readable while this account runs (§2d, until T0-02)
GROUP_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
MIN_PASSPHRASE = 20
SAMPLE_BYTES_CAP = 500 * 2**20         # the Mac has little free space: restored samples stay under 500 MiB
MANIFESTS_DIR = "_manifests"           # where the hash-named manifests go, in each bucket or group
CONFIRM_OPEN = "UPLOAD OPEN"           # typed by the owner after reading the list of open folders
OS_FILES = re.compile(r"\.DS_Store|\._.*|\.Spotlight-V100|\.fseventsd|\.Trashes|\.TemporaryItems|"
                      r"\.DocumentRevisions-V100|\.apdisk|\.lock")                    # as in archive_pull.py
HASH16 = re.compile(r"^MANIFEST\.([0-9a-f]{16})\.sha256$")
CLASSES16 = re.compile(r"^CLASSES\.([0-9a-f]{16})\.([0-9a-f]{16})\.json$")
# Archive storage, one region, from Google's price page as read on 26 Dec 2026; refresh before a run (A-076).
USD_PER_1000_CLASS_A = 0.05            # writes (insert) and listings
USD_PER_1000_CLASS_B = 0.05            # reads (get), one per encrypted object in cryptcheck
USD_PER_GIB_RETRIEVAL = 0.05           # every byte read back from Archive storage


class Refused(Exception):
    """A check failed: nothing (more) is uploaded. `short` is safe for the run record: no path, so no name."""

    def __init__(self, message: str, short: str | None = None):
        super().__init__(message)
        self.short = short or message


# ---------------------------------------------------------------- manifest and classes

_LINE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")


def parse_manifest(text: str) -> dict[str, str]:
    """`shasum -a 256` output -> {relative path: lowercase hex}. Refuses anything it can't use safely."""
    out: dict[str, str] = {}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        m = _LINE.match(line)
        if not m:
            raise Refused(f"manifest line {n} isn't '<sha256>  <path>'")
        digest, path = m.group(1).lower(), m.group(2)
        if path.startswith("./"):
            path = path[2:]
        parts = path.split("/")
        if path.startswith("/") or any(p in ("", ".", "..") for p in parts) or "\\" in path:
            raise Refused(f"manifest line {n}: path isn't a plain relative path")
        if path in out:
            raise Refused(f"manifest line {n}: path listed twice")
        out[path] = digest
    if not out:
        raise Refused("the manifest is empty")
    return out


@dataclass
class Classes:
    open: list[str]
    restricted: dict[str, list[str]]

    def groups(self) -> list[str]:
        return sorted(self.restricted)


def load_classes(text: str) -> Classes:
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as e:
        raise Refused(f"classes file isn't JSON: {e.msg}") from None
    if not isinstance(raw, dict) or set(raw) != {"open", "restricted"}:
        raise Refused('classes file must have exactly the keys "open" and "restricted"')
    op, rs = raw["open"], raw["restricted"]
    if not isinstance(op, list) or not isinstance(rs, dict) or not rs:
        raise Refused('"open" must be a list and "restricted" a non-empty object of groups')
    for g, prefixes in rs.items():
        if not GROUP_RE.match(g) or g == "open":
            raise Refused("group ids are lowercase letters, digits and _ (such as partner_a), never 'open'")
        if not isinstance(prefixes, list) or not prefixes:
            raise Refused(f"group {g} needs a non-empty list of prefixes")
    for p in op + [p for v in rs.values() for p in v]:
        if not isinstance(p, str) or not p or p.startswith(("/", "./")) or ".." in p.split("/"):
            raise Refused("every prefix is a non-empty relative path; a folder ends with '/'")
    return Classes(open=list(op), restricted={g: list(v) for g, v in rs.items()})


def _matches(path: str, prefix: str) -> bool:
    return path.startswith(prefix) if prefix.endswith("/") else path == prefix


def classify(paths, classes: Classes) -> dict[str, list[str]]:
    """{'open': [...], group: [...]}. Fails closed: each path must match exactly one class (not two, not none).
    It can't see a partner folder that sits, unlisted, inside an open prefix: confirm_open is for that."""
    out: dict[str, list[str]] = {"open": [], **{g: [] for g in classes.groups()}}
    unmatched = overlapping = 0
    for path in sorted(paths):
        hits = {"open"} if any(_matches(path, p) for p in classes.open) else set()
        hits |= {g for g, pre in classes.restricted.items() if any(_matches(path, p) for p in pre)}
        if not hits:
            unmatched += 1
        elif len(hits) > 1:
            overlapping += 1
        else:
            out[hits.pop()].append(path)
    if unmatched or overlapping:
        raise Refused(f"{unmatched} manifest files match no class and {overlapping} match more than one; "
                      "fix the classes file (paths aren't printed here, so no partner name is)")
    return out


def open_folders(paths) -> dict[str, int]:
    """{every folder that directly holds open files, at any depth: number of files directly in it}."""
    out: dict[str, int] = {}
    for p in paths:
        key = p.rsplit("/", 1)[0] + "/" if "/" in p else "(top level)"
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


# ---------------------------------------------------------------- environment checks


def agent_processes(user: str = AGENT_USER) -> int:
    """How many processes the agent account runs (0 if the account doesn't exist)."""
    if subprocess.run(["id", "-u", user], capture_output=True).returncode != 0:
        return 0
    r = subprocess.run(["ps", "-U", user, "-o", "pid="], capture_output=True, text=True)
    return len([x for x in r.stdout.split() if x.strip()])


def inside_git(path: str) -> bool:
    d = os.path.dirname(os.path.abspath(path))
    r = subprocess.run(["git", "-C", d, "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == "true"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- rclone


class Rclone:
    """Runs rclone with remotes configured only by environment variables (no rclone.conf is read or written)."""

    def __init__(self, exe: str = "rclone", local_store: str | None = None):
        self.exe = exe
        self.env = {"RCLONE_CONFIG": os.devnull}
        if local_store:                       # tests only: a local folder stands in for Cloud Storage
            self.env.update({f"RCLONE_CONFIG_{GCS_REMOTE}_TYPE": "alias",
                             f"RCLONE_CONFIG_{GCS_REMOTE}_REMOTE": os.path.abspath(local_store)})
        else:
            self.env.update({f"RCLONE_CONFIG_{GCS_REMOTE}_TYPE": "google cloud storage",
                             f"RCLONE_CONFIG_{GCS_REMOTE}_ENV_AUTH": "true",   # your gcloud application-default login
                             f"RCLONE_CONFIG_{GCS_REMOTE}_BUCKET_POLICY_ONLY": "true",
                             f"RCLONE_CONFIG_{GCS_REMOTE}_STORAGE_CLASS": "ARCHIVE"})

    def run(self, args: list[str], stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
        r = subprocess.run([self.exe, *args], input=stdin, capture_output=True, text=True,
                           env={**os.environ, **self.env})
        if check and r.returncode != 0:
            raise Refused(f"rclone {args[0]} failed (exit {r.returncode}): {r.stderr.strip()[-600:]}",
                          short=f"rclone {args[0]} failed (exit {r.returncode})")   # stderr names paths
        return r

    def version(self) -> str:
        return self.run(["version"]).stdout.splitlines()[0].strip()

    def add_crypt(self, group: str, passphrase: str) -> str:
        """Configure the crypt remote for one group; returns its name. The passphrase goes in on stdin."""
        obscured = self.run(["obscure", "-"], stdin=passphrase).stdout.strip()
        name = "ARCH_" + group.upper()
        self.env.update({f"RCLONE_CONFIG_{name}_TYPE": "crypt",
                         f"RCLONE_CONFIG_{name}_REMOTE": f"{GCS_REMOTE}:{RESTRICTED_BUCKET}/{group}",
                         f"RCLONE_CONFIG_{name}_FILENAME_ENCRYPTION": "standard",
                         f"RCLONE_CONFIG_{name}_DIRECTORY_NAME_ENCRYPTION": "true",
                         f"RCLONE_CONFIG_{name}_PASSWORD": obscured})
        return name


def raw_remote(group: str) -> str:
    return f"{GCS_REMOTE}:{RESTRICTED_BUCKET}/{group}"


def count_files(rclone: Rclone, remote: str) -> tuple[int, int]:
    """(number of files rclone lists under `remote`, its exit code). A missing folder counts as empty."""
    r = rclone.run(["lsf", "-R", "--files-only", remote], check=False)
    if r.returncode != 0 and ("not found" in r.stderr.lower() or "doesn't exist" in r.stderr.lower()):
        return 0, 0
    return len([x for x in r.stdout.splitlines() if x]), r.returncode


def check_key(rclone: Rclone, group: str, crypt_name: str) -> int:
    """Refuses a passphrase that can't read every object already stored for the group (a wrong passphrase
    would otherwise start a second, separate copy). Returns how many objects are already there."""
    stored, rc = count_files(rclone, raw_remote(group))
    if rc != 0:
        raise Refused(f"can't list the objects already stored for {group} (rclone exit {rc})")
    if stored:
        readable, rc = count_files(rclone, f"{crypt_name}:")
        if rc != 0 or readable != stored:
            raise Refused(f"this passphrase reads {readable} of the {stored} objects already stored for {group}: "
                          "it isn't the passphrase the copy was made with")
    return stored


def remote_for(group: str, crypt_names: dict[str, str]) -> str:
    return f"{GCS_REMOTE}:{OPEN_BUCKET}/{OPEN_PREFIX}" if group == "open" else f"{crypt_names[group]}:"


COPY_FLAGS = ["--immutable", "--transfers", "8", "--checkers", "16", "--retries", "3",
              "--low-level-retries", "10", "--stats", "60s", "--stats-one-line"]


def ask_passphrases(groups, prompt=getpass.getpass) -> dict[str, str]:
    """One passphrase per group, each different (A-084: a key for each partner, so one can be destroyed)."""
    out = {g: ask_passphrase(g, prompt) for g in groups}
    if len(set(out.values())) != len(out):
        raise Refused("two groups were given the same passphrase; each group needs its own")
    return out


def ask_passphrase(group: str, prompt=getpass.getpass) -> str:
    a = prompt(f"Passphrase for {group} (paste it from your password manager): ")
    b = prompt(f"Again, for {group}: ")
    if a != b:
        raise Refused(f"the two passphrases for {group} differ; nothing was uploaded for it")
    if len(a) < MIN_PASSPHRASE:
        raise Refused(f"the passphrase for {group} is shorter than {MIN_PASSPHRASE} characters")
    return a


# ---------------------------------------------------------------- the steps


@dataclass
class Context:
    root: str
    manifest: dict[str, str]
    manifest_sha256: str
    manifest_raw: bytes
    manifest_group: str                          # the restricted group that holds the full manifest
    classes_raw: bytes                           # the classes file, stored encrypted next to the manifest
    classes_path: str | None                     # where it was read from (None: restored from the cloud)
    classes: dict[str, list[str]]
    rclone: Rclone
    work: str                                    # private temporary folder (mode 700)
    record: dict = field(default_factory=dict)


def _write_list(ctx: Context, name: str, paths: list[str]) -> str:
    p = os.path.join(ctx.work, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write("".join(x + "\n" for x in paths))
    return p


def verify_local(ctx: Context, log=print) -> None:
    missing = mismatched = 0
    for i, (path, want) in enumerate(sorted(ctx.manifest.items()), 1):
        full = os.path.join(ctx.root, path)
        if not os.path.isfile(full) or os.path.islink(full):
            missing += 1
        elif sha256_file(full) != want:
            mismatched += 1
        if i % 10000 == 0:
            log(f"  checked {i:,} of {len(ctx.manifest):,} local files")
    ctx.record["local_verify"] = {"files": len(ctx.manifest), "missing": missing, "mismatched": mismatched}
    if missing or mismatched:
        raise Refused(f"{missing} manifest files are missing and {mismatched} don't match their SHA-256 on the "
                      "drive; nothing was uploaded. Run `shasum -a 256 -c MANIFEST.sha256` to see which")


def cloud_check(ctx: Context, group: str, crypt_names: dict[str, str]) -> dict:
    """Compare every listed local file with its cloud object: `check` (MD5) for open data, `cryptcheck` for
    encrypted data (plain `check` would compare only sizes there). Returns the record entry."""
    paths = ctx.classes[group]
    lst = _write_list(ctx, f"files_{group}.txt", paths)
    report = os.path.join(ctx.work, f"check_{group}.txt")
    if os.path.exists(report):
        os.remove(report)
    cmd = "check" if group == "open" else "cryptcheck"
    r = ctx.rclone.run([cmd, ctx.root, remote_for(group, crypt_names), "--files-from-raw", lst, "--one-way",
                        "--combined", report], check=False)
    identical = 0
    if os.path.exists(report):
        with open(report, encoding="utf-8") as f:
            identical = sum(1 for line in f if line.startswith("= "))
    # rclone reports a file whose object has no hash as identical if only the sizes agree, and says for how many it did so
    unproven = re.search(r"(\d+) hashes could not be checked", r.stderr)
    identical = max(0, identical - int(unproven[1])) if unproven else identical
    not_identical = len(paths) - identical                 # anything not reported identical counts as bad
    return {"files": len(paths), "cloud_check": cmd, "cloud_check_exit": r.returncode,
            "cloud_not_identical": not_identical}


def upload_and_check(ctx: Context, crypt_names: dict[str, str], log=print) -> None:
    ctx.record["groups"] = {}
    for group, paths in ctx.classes.items():
        if not paths:
            continue
        lst = _write_list(ctx, f"upload_{group}.txt", paths)
        log(f"Uploading {group}: {len(paths):,} files")
        ctx.rclone.run(["copy", ctx.root, remote_for(group, crypt_names), "--files-from-raw", lst, *COPY_FLAGS])
        entry = cloud_check(ctx, group, crypt_names)
        entry["bytes"] = sum(os.path.getsize(os.path.join(ctx.root, p)) for p in paths)
        ctx.record["groups"][group] = entry
        if entry["cloud_check_exit"] != 0 or entry["cloud_not_identical"]:
            raise Refused(f"{entry['cloud_check']} for {group}: {entry['cloud_not_identical']} files not "
                          f"identical in the cloud (exit {entry['cloud_check_exit']})")


def choose_sample(ctx: Context, per_group: int, seed: int) -> dict[str, list[str]]:
    rng = random.Random(seed)
    out: dict[str, list[str]] = {}
    for group, paths in ctx.classes.items():
        pool = sorted(paths)
        rng.shuffle(pool)
        chosen, size = [], 0
        for p in pool:
            s = os.path.getsize(os.path.join(ctx.root, p))
            if len(chosen) >= per_group:
                break
            if size + s <= SAMPLE_BYTES_CAP // max(1, len(ctx.classes)):
                chosen.append(p)
                size += s
        if pool and not chosen:                        # every file is above the cap: take the smallest one
            smallest = min(pool, key=lambda p: (os.path.getsize(os.path.join(ctx.root, p)), p))
            if os.path.getsize(os.path.join(ctx.root, smallest)) > SAMPLE_BYTES_CAP:
                raise Refused(f"every file in {group} is larger than the {SAMPLE_BYTES_CAP >> 20} MiB sample cap, "
                              "so no sample of it can be restored on this Mac")
            chosen = [smallest]
        out[group] = sorted(chosen)
    return out


def sample_restore(ctx: Context, crypt_names: dict[str, str], per_group: int, seed: int, log=print) -> None:
    if per_group < 1:
        raise Refused("--sample must be at least 1: T0-01 needs a sample from every group to restore")
    sample = choose_sample(ctx, per_group, seed)
    results = {}
    for group, paths in sample.items():
        if not paths:
            continue
        dest = tempfile.mkdtemp(prefix=f"restore_{group}_", dir=ctx.work)
        try:
            lst = _write_list(ctx, f"sample_{group}.txt", paths)
            try:
                ctx.rclone.run(["copy", remote_for(group, crypt_names), dest, "--files-from-raw", lst])
            except Refused as e:                           # e.g. a damaged object fails authentication
                log(f"Sample restore {group}: {e}")        # the full error goes to your terminal only
            wrong = sum(1 for p in paths if not os.path.isfile(os.path.join(dest, p))
                        or sha256_file(os.path.join(dest, p)) != ctx.manifest[p])
        finally:
            shutil.rmtree(dest, ignore_errors=True)        # decrypted partner data never stay on the Mac
        results[group] = {"files": len(paths), "wrong": wrong}
        log(f"Sample restore {group}: {len(paths) - wrong} of {len(paths)} files match the manifest")
    ctx.record["sample_restore"] = {"seed": seed, "per_group": per_group, "groups": results}
    if any(v["wrong"] for v in results.values()):
        raise Refused("a restored sample file doesn't match the manifest")
    if any(paths and group not in results for group, paths in ctx.classes.items()):
        raise Refused("a group with files has no restored sample")


def upload_manifests(ctx: Context, crypt_names: dict[str, str], log=print) -> None:
    """The full manifest and the classes file, encrypted, in the manifest's restricted group; a manifest of the
    open files only in the open bucket. Each is named with its own hash, so a later run with a newer manifest adds a file instead of
    colliding with the old one (rclone's --immutable)."""
    open_lines = "".join(f"{ctx.manifest[p]}  ./{p}\n" for p in sorted(ctx.classes["open"])).encode()
    m16 = ctx.manifest_sha256[:16]
    staged = {ctx.manifest_group: [(f"MANIFEST.{m16}.sha256", ctx.manifest_raw),
                                   (f"CLASSES.{m16}.{hashlib.sha256(ctx.classes_raw).hexdigest()[:16]}.json",
                                    ctx.classes_raw)],
              "open": [(f"MANIFEST.open.{hashlib.sha256(open_lines).hexdigest()[:16]}.sha256", open_lines)]}
    ctx.record["manifests"] = {}
    for group, files in staged.items():
        d = os.path.join(ctx.work, f"stage_{group}")
        os.makedirs(d, mode=0o700)
        for name, data in files:
            with open(os.path.join(d, name), "wb") as f:
                f.write(data)
        name = files[0][0]
        dst = remote_for(group, crypt_names) + ("/" if group == "open" else "") + MANIFESTS_DIR
        # same name, same hash, same content: skip one already stored (a fresh encryption would differ, so
        # --immutable would refuse it); the check below proves the stored one matches
        ctx.rclone.run(["copy", d, dst, "--ignore-existing", *COPY_FLAGS[1:]])
        cmd = "check" if group == "open" else "cryptcheck"
        r = ctx.rclone.run([cmd, d, dst, "--one-way"], check=False)
        ctx.record["manifests"][group] = {"name": name, "check": cmd, "exit": r.returncode,
                                          **({"classes": files[1][0]} if len(files) > 1 else {})}
        if r.returncode != 0:
            raise Refused(f"{cmd} of the {group} manifest failed (exit {r.returncode})")
        log(f"Manifest for {group} stored and checked")


def unlisted_files(root: str, manifest: dict[str, str], skip=frozenset()) -> int:
    """Files on the drive that the manifest doesn't list (they aren't copied: only counted), but for macOS's own."""
    n = 0
    for d, dirs, files in os.walk(root):
        if d == root:
            dirs[:] = [x for x in dirs if x not in skip]
        dirs[:] = [x for x in dirs if not OS_FILES.fullmatch(x)]
        for f in files:
            rel = os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/")
            if rel != MANIFEST_NAME and not OS_FILES.fullmatch(f) and rel not in manifest:
                n += 1
    return n


# ---------------------------------------------------------------- commands


def _context(root, raw: bytes, classes_raw: bytes, classes_path, args, work=None) -> Context:
    manifest = parse_manifest(raw.decode("utf-8"))
    if MANIFEST_NAME in manifest or any(p.split("/")[0] == MANIFESTS_DIR for p in manifest):
        raise Refused(f"the manifest lists {MANIFEST_NAME} or a {MANIFESTS_DIR}/ folder; both names are reserved")
    classes = classify([*manifest, MANIFEST_NAME], load_classes(classes_raw.decode("utf-8")))
    group = next(g for g, ps in classes.items() if MANIFEST_NAME in ps)
    if group == "open":
        raise Refused(f"{MANIFEST_NAME} is in the open group, but it names and hashes every partner file "
                      "(A-082): put it in a restricted group, such as owner_private")
    classes[group].remove(MANIFEST_NAME)
    if work is None:
        work = tempfile.mkdtemp(prefix="strathe_archive_")
        os.chmod(work, 0o700)
    return Context(root=root, manifest=manifest, manifest_sha256=hashlib.sha256(raw).hexdigest(),
                   manifest_raw=raw, manifest_group=group, classes_raw=classes_raw, classes_path=classes_path,
                   classes=classes, rclone=Rclone(args.rclone, getattr(args, "local_store", None)), work=work)


def _prepare(args, log=print) -> Context:
    root = os.path.abspath(args.root)
    man_path = os.path.join(root, MANIFEST_NAME)
    if not os.path.isfile(man_path):
        raise Refused(f"no {MANIFEST_NAME} in {root}: is the drive mounted?")
    if inside_git(args.classes):
        raise Refused("the classes file is inside a Git working tree; keep it outside Git (A-082)")
    with open(man_path, "rb") as f:
        raw = f.read()
    with open(args.classes, "rb") as f:
        classes_raw = f.read()
    return _context(root, raw, classes_raw, os.path.abspath(args.classes), args)


def _prepare_from_cloud(args, log=print, prompt=getpass.getpass) -> tuple[Context, dict[str, str]]:
    """For a restore without the drive: the manifest and classes file come from the manifest group's encrypted
    _manifests/ folder. The manifest's SHA-256 must start with the 16 hex digits in its name."""
    group = args.manifest_group
    if not GROUP_RE.match(group or ""):
        raise Refused("--manifest-group must name the restricted group that holds the manifest, such as owner_private")
    work = tempfile.mkdtemp(prefix="strathe_archive_")
    os.chmod(work, 0o700)
    try:
        rclone = Rclone(args.rclone, getattr(args, "local_store", None))
        name = rclone.add_crypt(group, ask_passphrase(group, prompt))
        check_key(rclone, group, name)
        r = rclone.run(["lsf", "--files-only", f"{name}:{MANIFESTS_DIR}"])
        stored = sorted(x for x in r.stdout.splitlines() if HASH16.match(x))
        want = getattr(args, "manifest", None)
        pick = [x for x in stored if want and HASH16.match(x).group(1).startswith(want)] if want else stored
        if len(pick) != 1:
            raise Refused(f"{len(pick)} manifests match; stored: {', '.join(stored) or 'none'}. "
                          "Choose one with --manifest <its first hex digits>")
        m16 = HASH16.match(pick[0]).group(1)
        all_classes = sorted(x for x in r.stdout.splitlines() if CLASSES16.match(x) and CLASSES16.match(x).group(1) == m16)
        want_c = getattr(args, "classes_version", None)
        classes_names = [x for x in all_classes if CLASSES16.match(x).group(2).startswith(want_c)] if want_c else all_classes
        if len(classes_names) != 1:
            raise Refused(f"{len(classes_names)} classes files match for manifest {m16}; stored: "
                          f"{', '.join(all_classes) or 'none'}. Choose one with --classes-version <the first hex digits of the "
                          "second hash in its name>; the run record on the drive names the one each run used")
        lst = os.path.join(work, "fetch.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.write(f"{pick[0]}\n{classes_names[0]}\n")
        fetched = os.path.join(work, "fetched")
        rclone.run(["copy", f"{name}:{MANIFESTS_DIR}", fetched, "--files-from-raw", lst])
        with open(os.path.join(fetched, pick[0]), "rb") as f:
            raw = f.read()
        with open(os.path.join(fetched, classes_names[0]), "rb") as f:
            classes_raw = f.read()
        if not hashlib.sha256(raw).hexdigest().startswith(m16):
            raise Refused(f"the stored manifest {pick[0]} doesn't match the hash in its name")
        if not hashlib.sha256(classes_raw).hexdigest().startswith(CLASSES16.match(classes_names[0]).group(2)):
            raise Refused(f"the stored classes file {classes_names[0]} doesn't match the hash in its name")
        ctx = _context(None, raw, classes_raw, None, args, work=work)
        ctx.rclone = rclone
        if ctx.manifest_group != group:
            raise Refused(f"the stored classes file puts the manifest in {ctx.manifest_group}, not {group}")
        log(f"Manifest {m16} and its classes file restored from {group}")
        return ctx, {group: name}
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


def _guard_agents():
    n = agent_processes()
    if n:
        raise Refused(f"{AGENT_USER} is running {n} processes. The drive may be mounted only while no agent "
                      "runs (§2d, until T0-02): quit the orchestrator and exit that account's terminal first")


def cmd_plan(args, log=print) -> int:
    ctx = _prepare(args, log)
    try:
        total_objects = 0
        for group, paths in ctx.classes.items():
            size = sum(os.path.getsize(os.path.join(ctx.root, p)) for p in paths if os.path.isfile(
                os.path.join(ctx.root, p)))
            total_objects += len(paths)
            log(f"{group:>16}: {len(paths):>8,} files, {size / 1e9:8.2f} GB -> "
                f"{'gs://' + OPEN_BUCKET + '/' + OPEN_PREFIX if group == 'open' else 'gs://' + RESTRICTED_BUCKET + '/' + group + ' (encrypted)'}")
        log(f"Not in the manifest, so not copied: {unlisted_files(ctx.root, ctx.manifest):,} files")
        for line in cost_lines(ctx):
            log(line)
        log("Agent processes now: " + str(agent_processes()) + " (must be 0 for run)")
        return 0
    finally:
        shutil.rmtree(ctx.work, ignore_errors=True)


def cost_estimate(ctx: Context) -> dict:
    """What one run costs from the credit, in USD, at the prices above (A-076: refresh them before a run)."""
    objects = sum(len(v) for v in ctx.classes.values()) + 3                 # + two manifests and the classes file
    encrypted = sum(len(v) for g, v in ctx.classes.items() if g != "open") + 2
    est = {"objects": objects, "encrypted": encrypted,
           "writes": objects / 1000 * USD_PER_1000_CLASS_A,
           "reads": encrypted / 1000 * USD_PER_1000_CLASS_B,                  # cryptcheck reads each object
           "sample": SAMPLE_BYTES_CAP / 2**30 * USD_PER_GIB_RETRIEVAL}        # at most, for the sample restore
    est["total"] = est["writes"] + est["reads"] + est["sample"]
    return est


def cost_lines(ctx: Context) -> list[str]:
    e = cost_estimate(ctx)
    return [f"Cost from the credit, at most: writes ${e['writes']:.2f} ({e['objects']:,} objects), cryptcheck reads "
            f"${e['reads']:.2f} ({e['encrypted']:,} objects), sample retrieval ${e['sample']:.2f}; total "
            f"${e['total']:.2f}. Listings for the open check and storage (cents a month) come on top. "
            "Prices as read on 26 Dec 2026"]


def write_open_list(ctx: Context) -> str:
    """Every open file's name, one per line, in a private file (mode 600) next to the classes file, which is
    outside Git. The owner reads it before confirming: a loose partner file in an open folder shows only here."""
    d = os.path.dirname(ctx.classes_path)
    p = os.path.join(d, f"open_files_{ctx.manifest_sha256[:16]}.txt")
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("".join(x + "\n" for x in sorted(ctx.classes["open"])))
    os.chmod(p, 0o600)
    return p


def confirm_open(ctx: Context, log=print, ask=input) -> None:
    """Show every folder that holds open files, at any depth, write every open file's name to a private file,
    and require the typed confirmation before anything is uploaded unencrypted."""
    folders = open_folders(ctx.classes["open"])
    listing = write_open_list(ctx)
    log(f"These {len(folders):,} folders hold files for the OPEN bucket, which is NOT encrypted. Check that none "
        "holds partner data (file counts are for files directly in each folder):")
    for folder, n in folders.items():
        log(f"  {n:>8,}  {folder}")
    log(f"Every one of the {len(ctx.classes['open']):,} open files is named in {listing} (readable by you only). "
        "Read it too: a partner file sitting loose in an open folder shows only there.")
    answer = ask(f'Type "{CONFIRM_OPEN}" if none of these folders or files holds partner data: ')
    if answer.strip() != CONFIRM_OPEN:
        raise Refused("the open folders weren't confirmed; nothing was uploaded")
    ctx.record["open_confirmed"] = {"folders_shown": len(folders), "files_listed": len(ctx.classes["open"])}


def cmd_run(args, log=print, prompt=getpass.getpass, ask=input) -> int:
    _guard_agents()
    ctx = _prepare(args, log)
    started = dt.datetime.now(dt.timezone.utc)
    ctx.record.update({"task": "T0-01", "started_utc": started.isoformat(timespec="seconds"),
                       "manifest_sha256": ctx.manifest_sha256, "manifest_files": len(ctx.manifest),
                       "buckets": [OPEN_BUCKET, RESTRICTED_BUCKET], "result": "REFUSED"})
    try:
        ctx.record["rclone"] = ctx.rclone.version()
        confirm_open(ctx, log, ask)
        groups = [g for g in ctx.classes if g != "open" and (ctx.classes[g] or g == ctx.manifest_group)]
        crypt_names = {g: ctx.rclone.add_crypt(g, p) for g, p in ask_passphrases(groups, prompt).items()}
        ctx.record["already_stored"] = {g: check_key(ctx.rclone, g, n) > 0 for g, n in crypt_names.items()}
        log(f"Checking all {len(ctx.manifest):,} files on the drive against the manifest")
        verify_local(ctx, log)
        ctx.record["unlisted_files"] = unlisted_files(ctx.root, ctx.manifest)
        upload_and_check(ctx, crypt_names, log)
        upload_manifests(ctx, crypt_names, log)
        _guard_agents()
        sample_restore(ctx, crypt_names, args.sample, args.seed, log)
        ctx.record["result"] = "VERIFIED"
        log("VERIFIED: every manifest file is in the cloud copy and identical; the sample restored correctly")
        return 0
    except Refused as e:
        ctx.record["refused"] = e.short
        raise
    finally:
        ctx.record["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        _save_record(ctx, args.record_dir, started, log)
        shutil.rmtree(ctx.work, ignore_errors=True)


def _nearest_existing(path: str) -> str:
    while not os.path.exists(path):
        path = os.path.dirname(path)
    return path


def _check_dest(dest: str, root: str | None) -> str:
    """A restore goes only into a new or empty folder, outside the drive and outside Git, readable by you only.
    Both tests start from the nearest folder that exists, and the drive test compares folders, not spellings
    (macOS ignores letter case)."""
    dest = os.path.realpath(dest)
    near = _nearest_existing(dest)
    if root and os.path.exists(root):
        d = near
        while True:
            if os.path.samefile(d, root):
                raise Refused("the restore folder is inside the drive; choose a folder elsewhere")
            if os.path.dirname(d) == d:
                break
            d = os.path.dirname(d)
    if os.path.exists(dest) and (not os.path.isdir(dest) or os.listdir(dest)):
        raise Refused("the restore folder isn't empty; choose a new or empty folder")
    if inside_git(os.path.join(near, "x")):
        raise Refused("the restore folder is inside a Git working tree; choose a folder elsewhere")
    os.makedirs(dest, mode=0o700, exist_ok=True)
    os.chmod(dest, 0o700)
    return dest


def cmd_restore(args, log=print, prompt=getpass.getpass) -> int:
    _guard_agents()
    if getattr(args, "root", None):
        if not getattr(args, "classes", None):
            raise Refused("--root needs --classes; leave both out to restore from the cloud alone")
        ctx, crypt_names = _prepare(args, log), {}
    else:
        ctx, crypt_names = _prepare_from_cloud(args, log, prompt)
    try:
        group = args.group
        if group not in ctx.classes:
            raise Refused(f"unknown group {group!r}; choose one of {sorted(ctx.classes)}")
        if group != "open" and group not in crypt_names:
            crypt_names[group] = ctx.rclone.add_crypt(group, ask_passphrase(group, prompt))
            check_key(ctx.rclone, group, crypt_names[group])
        args.dest = _check_dest(args.dest, ctx.root)
        try:
            ctx.rclone.run(["copy", remote_for(group, crypt_names), args.dest, *COPY_FLAGS[1:],
                            *(["--exclude", f"/{MANIFESTS_DIR}/**"] if group == ctx.manifest_group else [])])
            whole = True
        except Refused as e:                               # e.g. one damaged object: the others are there, so compare them
            log(f"The download wasn't complete: {e}")
            whole = False
        wrong = sum(1 for p in ctx.classes[group] if not os.path.isfile(os.path.join(args.dest, p))
                    or sha256_file(os.path.join(args.dest, p)) != ctx.manifest[p])
        log(f"Restored {group}: {len(ctx.classes[group]) - wrong} of {len(ctx.classes[group])} files match")
        unknown = unlisted_files(args.dest, dict.fromkeys(ctx.classes[group], ""), {MANIFESTS_DIR})
        if unknown:
            log(f"NOT COMPARED: {unknown} more files came with it that this manifest doesn't list, so nothing shows whether they "
                "are damaged. archive_pull.py added them later: its rebuild command compares them")
        return 1 if wrong or unknown or not whole else 0
    finally:
        shutil.rmtree(ctx.work, ignore_errors=True)


def _save_record(ctx: Context, record_dir: str | None, started: dt.datetime, log=print) -> None:
    """The run record holds counts, hashes and group ids, never a path or a partner name. It stays on the drive:
    its per-group counts are private (A-082), so the ledger cites only its SHA-256 and result."""
    d = record_dir or os.path.join(ctx.root, "04_cloud", "archive_runs")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"t0-01_{started.strftime('%Y%m%dT%H%M%SZ')}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(ctx.record, f, indent=2, sort_keys=True)
    log(f"Run record: {p}  SHA-256 {sha256_file(p)}  (the ledger cites this hash and the result, not the record)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run", "restore"):
        s = sub.add_parser(name)
        s.add_argument("--root", required=name != "restore", help="the drive's Strathe_Data folder")
        s.add_argument("--classes", required=name != "restore", help="the private classes file, outside Git")
        s.add_argument("--rclone", default="rclone")
        if name == "run":
            s.add_argument("--sample", type=int, default=40, help="files restored per group, at least 1 (default 40)")
            s.add_argument("--seed", type=int, default=None, help="sample seed (default: from the clock, recorded)")
            s.add_argument("--record-dir", default=None, help="default: <root>/04_cloud/archive_runs")
        if name == "restore":
            s.add_argument("--group", required=True, help="'open' or a restricted group id")
            s.add_argument("--dest", required=True)
            s.add_argument("--manifest-group", default="owner_private",
                           help="without --root: the group whose _manifests/ holds the manifest (default owner_private)")
            s.add_argument("--manifest", default=None, help="without --root: the first hex digits of the manifest to use")
            s.add_argument("--classes-version", default=None,
                           help="without --root: the first hex digits of the classes file's own hash (the second one in "
                                "CLASSES.<manifest>.<classes>.json), when a run changed the classes file")
    args = ap.parse_args(argv)
    if getattr(args, "seed", 0) is None:
        args.seed = int(dt.datetime.now(dt.timezone.utc).timestamp())
    try:
        return {"plan": cmd_plan, "run": cmd_run, "restore": cmd_restore}[args.cmd](args)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
