#!/usr/bin/env python3
"""T0-01: the encrypted cloud copy of the archive drive (plan §2d, A-084, A-091; within the credit, A-090).

Copies every file listed in the drive's MANIFEST.sha256 to the two archive buckets in `strathe-store`:
  - open data, as they are, to gs://strathe-archive-open/Strathe_Data/;
  - restricted data, encrypted on this Mac first (rclone crypt, file names included), one passphrase per
    group, to gs://strathe-archive-restricted/<group>/. Google stores only ciphertext.
Then it proves the copy, in three steps:
  1. every local file matches its SHA-256 in the manifest (before anything is uploaded);
  2. every cloud object matches its local file (`rclone check` for open data, by MD5; `rclone cryptcheck` for
     restricted data, by re-encrypting with each object's nonce). With step 1 this means every manifest file
     verifies in the cloud copy;
  3. a seeded random sample is downloaded (decrypted), and each file's SHA-256 is compared with the manifest.

Which file belongs to which group comes from a private classes file that never goes into Git (A-082, A-093):
it may contain partner path names. Every manifest file must match exactly one entry, or nothing runs.

Usage (the runbook is README.md, next to this file):
  python3 scripts/archive/archive_copy.py plan --root /Volumes/Expansion/Strathe_Data --classes PRIVATE.json
  python3 scripts/archive/archive_copy.py run  --root ... --classes ... [--sample 40]
  python3 scripts/archive/archive_copy.py restore --root ... --classes ... --group <id|open> --dest DIR

`plan` reads only file sizes and uploads nothing. `run` and `restore` ask for each needed passphrase twice;
it is never printed, never passed on a command line and never written to disk. Python standard library only.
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
ARCHIVE_CLASS_A_USD_PER_10K = 0.50     # illustrative Archive-class write price; refresh it as A-076 says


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
    """{'open': [...], group: [...]}. Fails closed: each path must match exactly one class (not two, not none),
    so a missed partner folder can't fall into a broad open prefix."""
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


def remote_for(group: str, crypt_names: dict[str, str]) -> str:
    return f"{GCS_REMOTE}:{OPEN_BUCKET}/{OPEN_PREFIX}" if group == "open" else f"{crypt_names[group]}:"


COPY_FLAGS = ["--immutable", "--transfers", "8", "--checkers", "16", "--retries", "3",
              "--low-level-retries", "10", "--stats", "60s", "--stats-one-line"]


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
    r = ctx.rclone.run([cmd, ctx.root, remote_for(group, crypt_names), "--files-from", lst, "--one-way",
                        "--combined", report], check=False)
    identical = 0
    if os.path.exists(report):
        with open(report, encoding="utf-8") as f:
            identical = sum(1 for line in f if line.startswith("= "))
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
        ctx.rclone.run(["copy", ctx.root, remote_for(group, crypt_names), "--files-from", lst, *COPY_FLAGS])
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
        out[group] = sorted(chosen)
    return out


def sample_restore(ctx: Context, crypt_names: dict[str, str], per_group: int, seed: int, log=print) -> None:
    sample = choose_sample(ctx, per_group, seed)
    results = {}
    for group, paths in sample.items():
        if not paths:
            continue
        dest = tempfile.mkdtemp(prefix=f"restore_{group}_", dir=ctx.work)
        try:
            lst = _write_list(ctx, f"sample_{group}.txt", paths)
            try:
                ctx.rclone.run(["copy", remote_for(group, crypt_names), dest, "--files-from", lst])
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


def unlisted_files(root: str, manifest: dict[str, str]) -> int:
    """Files on the drive that the manifest doesn't list (they aren't copied: only counted)."""
    n = 0
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in files:
            rel = os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/")
            if rel != MANIFEST_NAME and not f.startswith(".") and rel not in manifest:
                n += 1
    return n


# ---------------------------------------------------------------- commands


def _prepare(args, log=print) -> Context:
    root = os.path.abspath(args.root)
    man_path = os.path.join(root, MANIFEST_NAME)
    if not os.path.isfile(man_path):
        raise Refused(f"no {MANIFEST_NAME} in {root}: is the drive mounted?")
    if inside_git(args.classes):
        raise Refused("the classes file is inside a Git working tree; keep it outside Git (A-082, A-093)")
    with open(man_path, "rb") as f:
        raw = f.read()
    manifest = parse_manifest(raw.decode("utf-8"))
    manifest[MANIFEST_NAME] = hashlib.sha256(raw).hexdigest()      # the manifest itself is copied too
    with open(args.classes, encoding="utf-8") as f:
        classes = classify(manifest, load_classes(f.read()))
    work = tempfile.mkdtemp(prefix="strathe_archive_")
    os.chmod(work, 0o700)
    return Context(root=root, manifest=manifest, manifest_sha256=hashlib.sha256(raw).hexdigest(),
                   classes=classes, rclone=Rclone(args.rclone, getattr(args, "local_store", None)), work=work)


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
        log(f"Illustrative write cost: about ${total_objects / 1e4 * ARCHIVE_CLASS_A_USD_PER_10K:.2f} of credit "
            f"for {total_objects:,} objects in Archive storage (A-076: check today's price)")
        log("Agent processes now: " + str(agent_processes()) + " (must be 0 for run)")
        return 0
    finally:
        shutil.rmtree(ctx.work, ignore_errors=True)


def cmd_run(args, log=print, prompt=getpass.getpass) -> int:
    _guard_agents()
    ctx = _prepare(args, log)
    started = dt.datetime.now(dt.timezone.utc)
    ctx.record.update({"task": "T0-01", "started_utc": started.isoformat(timespec="seconds"),
                       "manifest_sha256": ctx.manifest_sha256, "manifest_files": len(ctx.manifest),
                       "buckets": [OPEN_BUCKET, RESTRICTED_BUCKET], "result": "REFUSED"})
    try:
        ctx.record["rclone"] = ctx.rclone.version()
        crypt_names = {g: ctx.rclone.add_crypt(g, ask_passphrase(g, prompt))
                       for g in ctx.classes if g != "open" and ctx.classes[g]}
        log(f"Checking all {len(ctx.manifest):,} files on the drive against the manifest")
        verify_local(ctx, log)
        ctx.record["unlisted_files"] = unlisted_files(ctx.root, ctx.manifest)
        upload_and_check(ctx, crypt_names, log)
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


def cmd_restore(args, log=print, prompt=getpass.getpass) -> int:
    ctx = _prepare(args, log)
    try:
        group = args.group
        if group not in ctx.classes:
            raise Refused(f"unknown group {group!r}; choose one of {sorted(ctx.classes)}")
        crypt_names = {} if group == "open" else {group: ctx.rclone.add_crypt(group, ask_passphrase(group, prompt))}
        os.makedirs(args.dest, exist_ok=True)
        ctx.rclone.run(["copy", remote_for(group, crypt_names), args.dest, *COPY_FLAGS[1:]])
        wrong = sum(1 for p in ctx.classes[group] if not os.path.isfile(os.path.join(args.dest, p))
                    or sha256_file(os.path.join(args.dest, p)) != ctx.manifest[p])
        log(f"Restored {group}: {len(ctx.classes[group]) - wrong} of {len(ctx.classes[group])} files match")
        return 1 if wrong else 0
    finally:
        shutil.rmtree(ctx.work, ignore_errors=True)


def _save_record(ctx: Context, record_dir: str | None, started: dt.datetime, log=print) -> None:
    """The run record holds counts, hashes and group ids only, never a path or a partner name."""
    d = record_dir or os.path.join(ctx.root, "04_cloud", "archive_runs")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"t0-01_{started.strftime('%Y%m%dT%H%M%SZ')}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(ctx.record, f, indent=2, sort_keys=True)
    log(f"Run record: {p}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run", "restore"):
        s = sub.add_parser(name)
        s.add_argument("--root", required=True, help="the drive's Strathe_Data folder")
        s.add_argument("--classes", required=True, help="the private classes file, outside Git")
        s.add_argument("--rclone", default="rclone")
        if name == "run":
            s.add_argument("--sample", type=int, default=40, help="files restored per group (default 40)")
            s.add_argument("--seed", type=int, default=None, help="sample seed (default: from the clock, recorded)")
            s.add_argument("--record-dir", default=None, help="default: <root>/04_cloud/archive_runs")
        if name == "restore":
            s.add_argument("--group", required=True, help="'open' or a restricted group id")
            s.add_argument("--dest", required=True)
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
