"""Random histories of an archive. Every SAFE, healthy, complete and "may be deleted" is compared with what is really there.

    python tests/archive_pull/histories.py SEED SECONDS          # prints what was said how often, and each wrong answer
    python tests/archive_pull/histories.py SEED SECONDS place    # where restricted jobs go

A history has an image, a job and 6 to 18 more steps on the open volume: jobs with and without a result, objects that come
later, weekly reports, exports (some cut off), damage and loss in either copy, lines that go with their file, deletion
requests, a health log cut short, time that passes, and a clock that is set wrong, ahead or back. The judge knows every byte
and the true time; the script only what it can read."""
import collections
import contextlib
import datetime as dt
import json
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

from conftest import World, ap, oci, sha

BUCKET, DAY = "strathe-results", dt.timedelta(days=1)
STEPS = ("job", "job", "ended", "late", "late", "ci", "ci", "image", "export", "export", "export", "crash",
         "folder", "folder", "check", "check", "damage", "lose", "unline", "cdamage", "clost", "delete", "torn", "wait", "clock",
         "status", "status", "status", "restore", "restore", "restore", "cleanup")
HARM = {"damage", "lose", "unline", "cdamage", "clost", "torn", "wait", "clock"}


class History:
    def __init__(self, tmp, seed):
        self.w, self.r, self.seed = World(tmp), random.Random(seed), seed
        self.root = self.w.roots["open"]
        self.steps, self.wrong = [], []
        self.said: collections.Counter = collections.Counter()
        self.jobs, self.images, self.dead, self.changed, self.harmed = [], {}, set(), {}, False
        self.wrong_by, self.proofs, self.begun = dt.timedelta(), [], (self.w.time, self.w.time)

    # ---- what is really there

    def disk(self, rel):
        p = self.root / rel
        return p.read_bytes() if p.is_file() else None

    def copy(self, rel):
        return self.w.copy.files.get(("open", rel))

    def cloud(self, prefix):
        return {n[len(prefix):]: d for (b, n), (d, _, _) in self.w.cloud.objects.items() if b == BUCKET and n.startswith(prefix)}

    def files(self):
        return sorted(r for r in self.w.on_drive() if r != "MANIFEST.sha256" and not r.startswith("incoming"))

    def fail(self, what, rel=""):
        self.wrong.append((self.seed, what, rel, list(self.steps)))

    def true(self):
        return self.w.time - self.wrong_by

    def when(self, since, what, state):
        """The latest true time at which a proof can have got this date. A date that can be seen to be wrong is a wrong
        answer: it is later than now, or than a line that was written after it."""
        spans = [*self.proofs, (*self.begun, self.w.time)]
        fits = [(true + (since - start), i) for i, (true, start, end) in enumerate(spans) if start <= since <= end]
        if not fits:
            self.fail(f"{what} says {state} with a proof of {since}, when none was made")
            return self.true()
        at, i = max(fits)
        if since > self.w.time or any(start < since for _, start, _ in spans[i + 1:]):
            self.fail(f"{what} says {state} with a proof of {since}, which a wrong clock dated")
        return at

    def judge(self, what, state, pairs, now):
        """`pairs`: {path: content} of what must be in both copies. `now`: the drive was read for this answer."""
        good = state in ("SAFE", "ENDED_WITHOUT_RESULT")
        self.said[f"{what}: {state}"] += 1
        if not good:
            if not self.harmed and pairs and set(pairs.values()) - self.dead and state != "NOT_FINAL":
                self.fail(f"{what} says {state} although nothing was harmed")
            return
        if self.w.time - state.since > 31 * DAY + dt.timedelta(minutes=5):
            self.fail(f"{what} says {state} with a proof of {state.since}")
        at = self.when(state.since, what, state)
        for rel, data in pairs.items():
            if data in self.dead:
                continue
            for place, found in (("drive", self.disk(rel)), ("copy", self.copy(rel))):
                if found == data or not (now and place == "drive") and self.changed.get((place, rel), at) > at:
                    continue                            # right, or changed only after the date that was given
                self.fail(f"{what} says {state}, but the {place} hasn't", rel)

    # ---- steps

    def step_job(self):
        j, r = f"j{len(self.jobs)}", self.r
        files = {f"out/{i}": r.randbytes(r.choice([0, 1, 1500, 3000])) + bytes([i]) for i in range(r.randint(1, 3))}
        files |= {"logs/l": r.randbytes(3)} if r.random() < .5 else {}
        self.w.cloud.add_job("open", j, files, listed_md5=r.random() < .7, manifest_md5=True,
                             image=r.choice([None, *[*self.images] * 3]), unlisted={"u": r.randbytes(5)} if r.random() < .3 else None,
                             created="2026-01-01T00:00:00Z")
        self.jobs.append(j)

    def step_ended(self):
        j = f"j{len(self.jobs)}"
        for n, b in {"NO_MANIFEST.json": self.r.randbytes(9), "tasks/0/out": self.r.randbytes(50)}.items():
            self.w.cloud.add(BUCKET, f"results/{j}/{n}", b, "2026-01-01T00:00:00Z", self.r.random() < .7)
        self.jobs.append(j)

    def step_late(self):
        name = self.r.choice([f"late{self.r.randint(0, 9)}", "NO_MANIFEST.json", "logs/fin"])
        key = f"results/{self.r.choice(self.jobs)}/{name}"
        if (BUCKET, key) not in self.w.cloud.objects:   # create-only (plan 2c)
            self.w.cloud.add(BUCKET, key, self.r.randbytes(9), "2026-01-01T00:00:00Z", self.r.random() < .7)

    def step_ci(self):
        self.w.cloud.add(BUCKET, f"results/ci/{self.r.randint(0, 4)}/b.json", self.r.randbytes(40), md5=self.r.random() < .7)

    def step_image(self):
        layer = self.r.choice([b"one", b"two"])
        ref, state = self.w.image(layer)
        digest, tar = oci(layer)
        self.images[ref] = tar
        self.judge("image", state, {f"06_images/sha256-{digest}/image.oci.tar": tar,
                                    f"06_images/sha256-{digest}/uv.lock": b"lock"}, True)

    def job_files(self, j):
        return {f"04_cloud/results/{j}/{r}": d for r, d in self.cloud(f"results/{j}/").items()}

    def step_export(self):
        j = self.r.choice(self.jobs)
        self.judge("export", self.w.new().export_job("open", j), self.job_files(j), True)

    def step_crash(self):
        """The drive or the network goes, in the middle of a download or of a later step."""
        j, step = self.r.choice(self.jobs), self.r.choice([None, "_commit", "_manifest_add", "_receipt", "_second_copy"])
        real = getattr(ap.Archive, step) if step else None
        if step:
            setattr(ap.Archive, step, lambda *a, **k: (_ for _ in ()).throw(OSError("unplugged")))
        else:
            self.w.cloud.break_after = self.r.randint(0, 8)
        try:
            with contextlib.suppress(OSError):
                self.judge("export", self.w.new().export_job("open", j), self.job_files(j), True)
        finally:
            self.w.cloud.break_after = None
            if step:
                setattr(ap.Archive, step, real)

    def step_folder(self):
        state = self.w.archive.export_folder("open", BUCKET, "results/ci/", "open", "04_cloud/ci")
        lines = self.w.archive.manifest(self.w.vol())
        pairs = {}
        for r, d in self.cloud("results/ci/").items():
            rel = f"04_cloud/ci/{r}"
            pairs[rel if lines.get(rel) == sha(d) else f"{rel}.{sha(d)[:12]}"] = d
        self.judge("weekly", state, pairs, True)

    def step_status(self):
        for j, state in self.w.archive.status("open").items():
            pairs = self.job_files(j)
            self.said[f"status: {state}"] += 1
            if state in ("SAFE", "ENDED_WITHOUT_RESULT"):
                self.judge("status", state, pairs, False)

    def step_check(self):
        lines = self.w.archive.manifest(self.w.vol())   # before: a repair never changes them, a recovery only adds
        rep = self.w.archive.check(self.w.vol(), sample=self.r.choice([0, 3]))
        lines = self.w.archive.manifest(self.w.vol()) or lines
        self.said[f"check: {'healthy' if rep.healthy() else 'attention'}"] += 1
        gone = {sha(d) for d in self.dead}
        bad = [r for r, s in lines.items() if s not in gone and not all(
            b is not None and sha(b) == s for b in (self.disk(r), self.copy(r)))]
        bad += [r for r, s in lines.items() if s in gone and (self.disk(r) is not None or self.copy(r) is not None)]
        for j in {r.split("/")[2] for r in lines if r.startswith("04_cloud/results/")}:
            own = self.disk(f"04_cloud/results/{j}/manifest.json")
            if own and lines.get(f"04_cloud/results/{j}/manifest.json") == sha(own):
                m = json.loads(own)
                bad += [f["path"] for f in m["outputs"] + m["logs"]
                        if f["sha256"] not in gone and f"04_cloud/results/{j}/{f['path']}" not in lines]
        text = (self.root / "MANIFEST.sha256").read_bytes() if lines else b""
        if not lines or self.copy(f"_manifests/MANIFEST.{sha(text)[:16]}.sha256") != text:
            bad.append("the manifest itself")
        if rep.healthy() and bad:
            self.fail("check says healthy", bad[0])
        if not rep.healthy() and lines and not self.harmed:
            self.fail(f"check isn't healthy although nothing was harmed: {vars(rep)}")

    def step_restore(self):
        j, dest = self.r.choice(self.jobs), Path(tempfile.mkdtemp(dir=self.w.tmp))
        ok = ap.restore(self.root, j, dest, self.w.archive.tombstones(), lambda *x: None)
        self.said[f"restore: {ok}"] += 1
        if not ok:
            return
        m = json.loads(self.cloud(f"results/{j}/")["manifest.json"])
        for f in m["outputs"] + m["logs"]:
            p = dest / j / f["path"]
            if not p.is_file() or sha(p.read_bytes()) != f["sha256"]:
                self.fail("restore says complete", f["path"])
        tar = dest / "image/image.oci.tar"
        if not tar.is_file() or tar.read_bytes() != self.images.get(m["image"]):
            self.fail("restore says complete without its image", j)

    def step_cleanup(self):
        j = self.r.choice(self.jobs)
        may, _ = self.w.archive.cleanup("open", j, 1)
        self.said["cleanup: objects"] += len(may)
        for u in may:
            r = u.split(f"/results/{j}/", 1)[1].split("#")[0]
            d, rel = self.cloud(f"results/{j}/")[r], f"04_cloud/results/{j}/{r}"
            if (self.disk(rel), self.copy(rel)) != (d, d):
                self.fail("cleanup allows deleting what isn't in both copies", rel)

    def one(self, files):
        rel = self.r.choice(sorted(files))
        return rel

    def step_damage(self):
        rel = self.one(self.files())
        self.w.damage(rel, b"rot!")
        self.changed["drive", rel] = self.true()

    def step_lose(self, line=False):
        rel = self.one(self.files())
        self.w.lose(rel, line=line)
        self.changed["drive", rel] = self.true()

    def step_unline(self):
        self.step_lose(line=True)

    def step_cdamage(self, lose=False):
        rel = self.one(r for _, r in self.w.copy.files)
        self.w.copy.files["open", rel] = b"rot!"
        if lose:
            del self.w.copy.files["open", rel]
        self.changed["copy", rel] = self.true()

    def step_clost(self):
        self.step_cdamage(lose=True)

    def step_delete(self):
        """As T0-15A: the request first, then every copy, then the lines. The cloud's object may still be there."""
        contents = {d for (b, n), (d, _, _) in self.w.cloud.objects.items()
                    if b == BUCKET and n.startswith("results/") and not n.endswith(("manifest.json", "NO_MANIFEST.json"))}
        data = self.r.choice(sorted(contents))
        by = {"by_place": [data]} if self.r.random() < .3 else {}
        self.w.tombstone(*([] if by else [data]), request=f"del_{len(self.dead):03}", **by)
        self.dead.add(data)
        lines = self.w.archive.manifest(self.w.vol())
        rels = [r for r in self.files() if self.disk(r) == data] + [r for r, s in lines.items() if s == sha(data)]
        for r in set(rels):
            if self.disk(r) is not None:
                self.w.lose(r)
        for k in [k for k, d in self.w.copy.files.items() if d == data]:
            del self.w.copy.files[k]
        if lines:
            self.w.drop_lines(*rels)
        if self.r.random() < .5:
            for k in [k for k, (d, _, _) in self.w.cloud.objects.items() if d == data]:
                del self.w.cloud.objects[k]

    def step_torn(self):
        """The drive is unplugged while the last line of the health log is written."""
        p = self.root / ap.RUNS / "health.jsonl"
        lines = p.read_bytes().rstrip(b"\n").split(b"\n")
        if len(lines[-1]) < 2:                          # cut there before
            return
        p.write_bytes(b"".join(x + b"\n" for x in lines[:-1]) + lines[-1][:self.r.randint(1, len(lines[-1]) - 1)])

    def step_clock(self):
        """Set wrong, or right again."""
        off = self.r.choice([dt.timedelta(), self.r.choice([-3650, -40, -1, 1, 40, 3650]) * DAY])
        self.w.time += off - self.wrong_by
        self.wrong_by = off

    def step_wait(self):
        self.w.time += self.r.choice([1, 20, 40]) * DAY

    def play(self):
        first = ["image", "job", *self.r.choice([[], ["export"], ["ended", "export"], ["ci", "folder", "export"]])]
        for i in range(len(first) + self.r.randint(6, 18)):
            step = first[i] if i < len(first) else self.r.choice(STEPS)
            self.steps.append(step)
            log = self.root / ap.RUNS / "health.jsonl"
            size, self.begun = log.stat().st_size if log.exists() else 0, (self.true(), self.w.time)
            before = {d for d in self.dead if d in self.w.copy.files.values() or any(
                p.read_bytes() == d for r, p in self.w.on_drive().items() if not r.startswith("incoming"))}
            try:
                getattr(self, f"step_{step}")()
            except ap.Refused as e:
                self.said[f"{step}: refused"] += 1
                self.steps[-1] = f"{step}: {str(e)[:70]}"
                fine = ("isn't in this volume", "hasn't ended", "aren't in the bucket", "there is nothing at")
                if not self.harmed and not any(x in str(e) for x in fine):
                    self.fail(f"{step} refused although nothing was harmed: {e}")
            except (IndexError, FileNotFoundError) as e:
                if not isinstance(e, IndexError) and step not in ("torn", "restore"):        # there is nothing yet
                    self.fail(f"{step} stopped: {e}")
            else:
                self.harmed |= step in HARM
            if log.exists() and log.stat().st_size > size:
                self.proofs.append((*self.begun, self.w.time))
            for d in self.dead - before:
                if d in self.w.copy.files.values() or any(
                        p.read_bytes() == d for r, p in self.w.on_drive().items() if not r.startswith("incoming")):
                    self.fail(f"{step} brought deleted data back")
        return self


def place(tmp, seed):
    """One restricted or open job with random inputs, records and codes. The judge's rule: it is archived only if the codes say
    whose data it is, name every partner that a record names, and fit one volume; and then it lies there and nowhere else."""
    w, r = World(tmp), random.Random(seed)
    volume = {"partner_a_pool": "partner_a", "partner_a_flights": "partner_a", "partner_b_dives": "partner_b"}
    allowed = {x: r.random() < .85 for x in volume}
    for x, ok in allowed.items():
        w.allow(x, "allowed" if ok else "not_allowed")
    pool = [*volume, "partner_c_lake"]
    codes = r.choice([[], [r.choice(pool)], r.sample(pool[:2], 2), r.sample(pool, 2), ["some_public_set"]])
    named = [x for x in codes if r.random() < .6] + ([r.choice(pool)] if r.random() < .15 else [])
    records = [*dict.fromkeys(named), *r.choice([[], ["some_public_set"]])]
    tier, final, silent = r.choice(["restricted"] * 4 + ["open"]), r.random() < .5, r.random() < .1
    bucket = ap.RESULTS[tier]
    if final:
        q = random.Random(f"{seed}/definition")                                 # the definition's own inputs may say more
        defined = [*records, *[q.choice(pool)] * (q.random() < .15)]
        w.cloud.add_job(tier, "job1", {"r": r.randbytes(9)}, records=records, codes=codes, defined=defined)
        records = [*records, *defined] if tier == "restricted" or codes is not None else records
    else:
        w.cloud.add(bucket, "results/job1/NO_MANIFEST.json", b"{}")
        w.cloud.add(bucket, "results/job1/definition.json", json.dumps(
            {"labels": {"job_id": "job1"}, "inputs": [{"rights_record": x} for x in [*records, None]]}).encode())
        w.cloud.mark(bucket, "job1", codes)
    if silent:
        w.cloud.meta.clear()
    homes = {volume.get(c) for c in codes}
    if silent or not {x for x in records if x.startswith("partner_")} <= set(codes) or None in homes or len(homes) > 1 or \
            not all(allowed[c] for c in codes) or tier == "open" and codes:
        want = None
    else:
        want = "open" if tier == "open" else homes.pop() if homes else "owner_private"
    try:
        said = w.archive.export_job(tier, "job1")
    except ap.Refused:
        said = "refused"
    found = {g for g in w.roots if any(x.startswith("04_cloud/results") for x in w.on_drive(g))}
    found |= {g for g, x in w.copy.files if x.startswith("04_cloud/results")}
    right = found == ({want} if want else set()) and (said == "refused") == (want is None)
    case = f"{tier}, codes {codes}, records {records}, silent {silent}, allowed {allowed}"
    return f"{said}: {want}", None if right else (seed, f"{case}: {said} in {found}, not {want}")


def run_places(tmp, seed, n):
    said: collections.Counter = collections.Counter()
    wrong: list = []
    for i in range(n):
        folder = Path(tempfile.mkdtemp(dir=tmp))
        what, bad = place(folder, f"{seed}/{i}")
        said[what] += 1
        wrong += [bad] if bad else []
        remove(folder)
    return said, wrong


def remove(folder):
    for p in folder.rglob("*"):
        if p.is_file():
            os.chmod(p, 0o600)
    shutil.rmtree(folder, ignore_errors=True)


def run(tmp, seed, n):
    """n histories. Returns (what was said how often, the wrong answers)."""
    said: collections.Counter = collections.Counter()
    wrong: list = []
    for i in range(n):
        folder = Path(tempfile.mkdtemp(dir=tmp))
        h = History(folder, f"{seed}/{i}").play()
        said += h.said
        wrong += h.wrong
        remove(folder)
    return said, wrong


if __name__ == "__main__":
    seed, end = int(sys.argv[1]), time.time() + float(sys.argv[2])
    total: collections.Counter = collections.Counter()
    bad: list = []
    count = 0
    with tempfile.TemporaryDirectory(prefix="strathe_hist_", ignore_cleanup_errors=True) as d:
        while time.time() < end:
            said, wrong = (run_places if sys.argv[3:] == ["place"] else run)(d, f"{seed}/{count}", 1)
            total, bad, count = total + said, bad + wrong, count + 1
    print(json.dumps({"seed": seed, "histories": count, "said": dict(sorted(total.items())), "wrong": len(bad)}))
    for w in bad[:5]:
        print(*w, sep=" | ")
    sys.exit(1 if bad else 0)
