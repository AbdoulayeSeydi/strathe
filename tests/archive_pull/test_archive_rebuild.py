"""A volume rebuilt from the second copy alone, and what the break hunt of 30 Dec 2026 found (data log, `7f0f5a4`; T0-43)."""
import importlib
import json
import os
import random
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from test_archive_transport import FakeRclone

conftest: Any = importlib.import_module("conftest")             # by name mypy would take calibration's
FILES, JOB, UUIDS, World = conftest.FILES, conftest.JOB, conftest.UUIDS, conftest.World
ap, sha = conftest.ap, conftest.sha


def manifest(files):
    return "".join(f"{sha(b)}  ./{r}\n" for r, b in sorted(files.items())).encode()


def store(w, files, group="open", name=None, at="2026-12-28T00:00:00Z", lines=None):
    """Puts files into the second copy, and a manifest of them (or `lines`) under its own name. Returns that name."""
    raw = manifest(files) if lines is None else lines
    name = name or f"_manifests/MANIFEST.{sha(raw)[:16]}.sha256"
    for r, b in {**files, name: raw}.items():
        w.copy.files[group, r], w.copy.times[group, r] = w.copy._flip(group, b), at
    return name


def tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in Path(folder).rglob("*") if p.is_file()}


def named(w):
    """{path: state} as the rebuild says it."""
    return {m[2]: m[1].lower() for x in w.lines if (m := re.fullmatch(r"  ([A-Z ,]+): (.+)", x))}


def unplug(w):
    for g, r in w.roots.items():
        os.rename(r, w.tmp / f"lost_{g}")


# ---------------------------------------------------------------- a lost drive

@pytest.mark.parametrize("group", ["open", "partner_a"])
def test_a_lost_volume_is_rebuilt_whole_and_is_an_archive_again(w, group):
    w.allow("partner_a_pool")
    tier, codes = ("open", None) if group == "open" else ("restricted", ["partner_a_pool"])
    w.cloud.add_job(tier, "job1", FILES, codes=codes)
    w.cloud.add_job(tier, "job2", {"r": b"later"}, codes=codes)
    assert w.archive.export_job(tier, "job1") == w.archive.export_job(tier, "job2") == "SAFE"
    old = {r: p.read_bytes() for r, p in w.on_drive(group).items()}
    unplug(w)
    new = w.tmp / "new" / "Strathe_Data"
    assert w.archive.rebuild(group, new) is True and named(w) == {}
    got = tree(new)
    logged = got.pop("04_cloud/archive_runs/reads.jsonl")
    assert got == old and len(logged.splitlines()) == 2 * (len(old) - 1 + 1)               # each file, and the manifest once
    assert not any(os.access(p, os.W_OK) for p in (new / JOB).rglob("*") if p.is_file()) or os.name != "nt" and os.getuid() == 0
    if group != "open":
        os.rename(w.tmp / "lost_owner_private", w.roots["owner_private"])
    os.rename(new, w.roots[group])                                          # the owner puts the new drive into the config
    assert w.archive.check(w.vol(group)).healthy() and w.archive.export_job(tier, "job1") == "SAFE"


STATES = ("good", "good", "damaged", "missing", "not listed", "deleted", "deleted but there", "deleted, damaged there", "by md5")


@pytest.mark.parametrize("block", range(4))
def test_each_file_of_a_random_copy_gets_its_right_name(tmp_path, block):
    """60 random copies each. The judge puts every file into its state itself, and knows every byte."""
    for seed in range(60):
        r, w = random.Random(f"{block}/{seed}"), World(tmp_path / f"{seed}")
        group = r.choice(["open", "owner_private", "partner_b"])
        pool = STATES[:2] if r.random() < .3 else (*STATES[:2], *STATES[5:6]) if r.random() < .3 else STATES
        truth = {f"d{i % 3}/f{i}": (r.choice(pool), r.randbytes(r.choice([8, 9, 1500]))) for i in range(r.randint(1, 12))}
        listed = {f: b for f, (s, b) in truth.items() if s != "not listed"}
        there = {f: (b[:-1] + bytes([b[-1] ^ 1 << r.randrange(8)]) if s in ("damaged", "deleted, damaged there") else b)
                 for f, (s, b) in truth.items() if s not in ("missing", "deleted")}
        store(w, there, group, lines=manifest(listed))
        for i in range(r.randint(0, 3)):                                    # older states of the manifest
            store(w, {}, group, lines=manifest(dict(list(listed.items())[:i])), at=f"2026-12-2{i}T00:00:00Z")
        dead = [b for s, b in truth.values() if s in STATES[5:8]]
        if dead or any(s == "by md5" for s, _ in truth.values()):
            w.tombstone(*dead, by_place=[b for s, b in truth.values() if s == "by md5"])
        unplug(w)
        done, new = w.archive.rebuild(group, w.tmp / "new"), w.tmp / "new"
        words = {"deleted": "deleted on request", "deleted but there": "deleted on request, but still in the second copy",
                 "deleted, damaged there": "deleted on request, but still in the second copy",
                 "by md5": "deleted on request, but still in the second copy"}
        assert named(w) == {f: words.get(s, s) for f, (s, _) in truth.items() if s != "good"}
        states = {s for s, _ in truth.values()}
        assert done is ("good" in states and states <= {"good", "deleted"})
        places = {"good": "", "damaged": "04_cloud/archive_runs/rebuild/damaged/", "not listed": "04_cloud/archive_runs/rebuild/not_listed/"}
        want = {places[s] + f: there[f] for f, (s, _) in truth.items() if s in places}
        got = tree(new)
        got.pop("04_cloud/archive_runs/reads.jsonl")
        assert got == {**want, "MANIFEST.sha256": manifest(listed)}


def test_no_flipped_bit_in_the_copy_is_called_good(tmp_path):
    """One bit of every byte of a small copy, its manifest included."""
    files, n = {"a/x.csv": b"1,2\n", "y": b"z"}, 0
    for f in [*files, None]:
        for i in range(len(manifest(files) if f is None else files[f])):
            w = World(tmp_path / f"{n}")
            n += 1
            name = store(w, files)
            b = bytearray(w.copy.files["open", f or name])
            b[i] ^= 1 << i % 8
            w.copy.files["open", f or name] = bytes(b)
            unplug(w)
            if f is None:
                with pytest.raises(ap.Refused, match="is damaged"):
                    w.archive.rebuild("open", w.tmp / "new")
                assert not (w.tmp / "new/MANIFEST.sha256").exists()
            else:
                assert w.archive.rebuild("open", w.tmp / "new") is False and named(w) == {f: "damaged"}
    assert n == 5 + len(manifest(files))


def test_a_file_that_cant_be_downloaded_is_damaged(w, monkeypatch):
    store(w, {"a": b"1", "b": b"2"})
    real = w.copy.fetch
    monkeypatch.setattr(w.copy, "fetch", lambda g, rels, d: real(g, [r for r in rels if r != "b"], d))
    assert w.archive.rebuild("open", w.tmp / "new") is False and named(w) == {"b": "damaged"}


def test_the_newest_manifest_counts_and_an_earlier_one_can_be_chosen(w):
    old = store(w, {"a": b"1"}, at="2026-12-27T00:00:00.5Z")
    new = store(w, {"a": b"1", "b": b"2"}, at="2026-12-27T00:00:00.6Z")
    first = store(w, {}, lines=b"", at="2026-12-26T00:00:00Z")
    assert w.archive.rebuild("open", w.tmp / "1") is True and new in w.text()
    w.lines.clear()
    assert w.archive.rebuild("open", w.tmp / "2", old[-23:-15]) is False and named(w) == {"b": "not listed"}
    assert (w.tmp / "2/04_cloud/archive_runs/rebuild/not_listed/b").read_bytes() == b"2"
    assert w.archive.rebuild("open", w.tmp / "3", first[-23:-7]) is False                 # it lists nothing
    for pick, why in (("zz", "0 stored"), ("", "3 stored")):
        with pytest.raises(ap.Refused, match=why):
            w.archive.rebuild("open", w.tmp / "4", pick)
    w.copy.times["open", old] = w.copy.times["open", new]
    with pytest.raises(ap.Refused, match="2 stored manifests fit"):
        w.archive.rebuild("open", w.tmp / "4")
    assert not (w.tmp / "4").exists()


def test_a_manifest_of_t0_01_serves_only_if_it_is_of_one_group(w):
    """T0-01 stores one of the open files, and one of all groups with a CLASSES file beside it."""
    raw = manifest({"a": b"1"})
    store(w, {"a": b"1"}, name=f"_manifests/MANIFEST.open.{sha(raw)[:16]}.sha256")
    assert w.archive.rebuild("open", w.tmp / "1") is True
    every = store(w, {"k": b"1"}, "owner_private")
    beside = f"_manifests/CLASSES.{every[-23:-7]}.{'0' * 16}.json"
    w.copy.files["owner_private", beside] = b"{}"
    with pytest.raises(ap.Refused, match=r"archive_copy\.py restore"):
        w.archive.rebuild("owner_private", w.tmp / "2")
    store(w, {"k": b"1"}, "owner_private", lines=manifest({"k": b"1"}) + b"\n", at="2026-12-01T00:00:00Z")
    assert w.archive.rebuild("owner_private", w.tmp / "3") is True          # ours, although it is older


def test_a_rebuild_that_was_cut_off_doesnt_look_like_an_archive(w, monkeypatch):
    store(w, {"a": b"1", "b": b"2"})
    real, n = w.copy.fetch, list[int]()

    def fetch(*a):
        n.append(1)
        if len(n) > 1:
            raise OSError("unplugged")
        real(*a)
    monkeypatch.setattr(w.copy, "fetch", fetch)
    with pytest.raises(OSError):
        w.archive.rebuild("open", w.tmp / "new")
    assert not (w.tmp / "new/MANIFEST.sha256").exists()


@pytest.mark.parametrize("size, count", [(1, 1000), (ap.READBACK_BATCH // 2, 2), (ap.READBACK_BATCH + 1, 1)])
def test_large_copies_come_in_batches(size, count):
    files = {f"{i}": ap.Obj(f"{i}", size) for i in range(2 * count + 1)}
    batches = list(ap.Archive._batches(files))
    assert [len(b) for b in batches] == [count, count, 1] and [r for b in batches for r in b] == list(files)


def test_our_own_folders_are_never_taken_from_the_copy(w):
    mine = {"04_cloud/archive_runs/reads.jsonl": b"x", "incoming/y": b"y"}
    store(w, {"a": b"1", **mine})
    unplug(w)
    assert w.archive.rebuild("open", w.tmp / "new") is False and named(w) == dict.fromkeys(mine, "not listed")
    assert b'"archived"' in (w.tmp / "new/04_cloud/archive_runs/reads.jsonl").read_bytes()


@pytest.mark.parametrize("name", ["../x", "../../x", "a/../../../x", "_manifests/../../x", "/x", "a//x", "./x", "a/./x", "..", "a\\..\\x", "C:/x",
                                  "a\tb", "a\x7fb"])
def test_a_name_that_leads_out_of_the_folder_is_never_fetched(w, name):
    """Orchestrator's finding, 30 Dec 2026, 16:41. safe_rel() decides, as for each name in a manifest."""
    good = store(w, {"a": b"1", "..b": b"2", "..c/d..e": b"3"})
    w.copy.files["open", name] = b"out"
    unplug(w)
    before = tree(w.tmp)
    assert w.archive.rebuild("open", w.tmp / "deep/er/new") is False
    assert named(w) == {name if name.isprintable() else ascii(name): "not listed"} and "1 of the files not listed weren't" in w.text()
    assert ("open", name) not in w.copy.fetched and ("open", good) in w.copy.fetched
    assert {r for r in tree(w.tmp) if r not in before and not r.endswith("reads.jsonl")} == {
        f"deep/er/new/{r}" for r in ("a", "..b", "..c/d..e", "MANIFEST.sha256")}


def test_the_check_reports_such_a_name_and_doesnt_fetch_it(imaged):
    imaged.copy.files["open", "../../x"] = b"out"
    imaged.copy.fetched.clear()
    rep = imaged.archive.check(imaged.vol(), sample=50)
    assert rep.copy_unlisted == ["../../x"] and not rep.healthy() and imaged.copy.fetched and \
        ("open", "../../x") not in imaged.copy.fetched


@pytest.mark.parametrize("change, group, why", [
    ({"encrypted": False}, "partner_a", "encrypted"), ({"ownership": False}, "partner_a", "encrypted"), ({"encrypted": False}, "open", None),
    ({"writable": False}, "open", "read-only"), ({"free": 1099}, "open", "10%"), ({"free": 1100}, "open", None)])
def test_where_a_volume_may_be_rebuilt(w, change, group, why):
    store(w, {"a": b"x" * 1000}, group)
    w.spare.update(change)
    if why is None:
        assert w.archive.rebuild(group, w.tmp / "new") is True
        return
    with pytest.raises(ap.Refused, match=why):
        w.archive.rebuild(group, w.tmp / "new")
    assert w.copy.fetched == [] and tree(w.tmp / "new") == {}


def test_a_rebuild_refuses_what_it_cant_do(w):
    store(w, {"a": b"1"})
    with pytest.raises(ap.Refused, match="no second copy"):
        w.new(copy=False).rebuild("open", w.tmp / "new")
    with pytest.raises(ap.Refused, match="no volume"):
        w.archive.rebuild("partner_z", w.tmp / "new")
    with pytest.raises(ap.Refused, match="no manifest"):
        w.archive.rebuild("partner_b", w.tmp / "new")
    (w.tmp / "full").mkdir()
    (w.tmp / "full/x").write_bytes(b"")
    with pytest.raises(ap.Refused, match="isn't empty"):
        w.archive.rebuild("open", w.tmp / "full")
    (w.roots["open"] / "MANIFEST.sha256").write_bytes(b"")
    with pytest.raises(ap.Refused, match="inside the archive"):
        w.archive.rebuild("open", w.roots["open"] / "new")
    assert not (w.tmp / "new").exists() and w.copy.fetched == []


def test_a_rebuild_reads_the_deletion_requests_first(w):
    store(w, {"a": b"1"})
    w.tombstone(b"1")
    shutil.rmtree(w.private)
    with pytest.raises(ap.Refused, match="attach the private volume"):
        w.archive.rebuild("open", w.tmp / "new")
    assert w.copy.fetched == [] and not (w.tmp / "new").exists()


@pytest.mark.parametrize("by", ["sha256", "md5"])
def test_a_request_that_arrives_during_the_download_is_honoured(w, monkeypatch, by):
    store(w, {"a": b"1", "b": b"2"})
    real = w.copy.fetch

    def fetch(group, rels, d):
        real(group, rels, d)
        w.tombstone(*[b"2"] * (by == "sha256"), by_place=[b"2"] * (by == "md5"))
    monkeypatch.setattr(w.copy, "fetch", fetch)
    assert w.archive.rebuild("open", w.tmp / "new") is False
    assert not any(b == b"2" for b in tree(w.tmp / "new").values()) and list(named(w)) == ["b"]


def test_a_damaged_copy_of_a_deleted_file_goes_too_if_the_request_arrives_late(w, monkeypatch):
    """Statistician's finding, 30 Dec 2026, 17:15: its content isn't the deleted one, but its line in the manifest says what it was."""
    store(w, {"a": b"1", "b": b"3"}, lines=manifest({"a": b"1", "b": b"2"}))
    real = w.copy.fetch

    def fetch(group, rels, d):
        real(group, rels, d)
        w.tombstone(b"2")
    monkeypatch.setattr(w.copy, "fetch", fetch)
    assert w.archive.rebuild("open", w.tmp / "new") is False
    assert named(w) == {"b": "deleted on request, but still in the second copy"} and b"3" not in tree(w.tmp / "new").values()


NO_MANIFEST = ["_manifests/job.csv", "_manifests/MANIFEST.sha256", "_manifests/MANIFEST.0123.sha256", f"_manifests/x/MANIFEST.{'0' * 16}.sha256",
               f"_manifests/MANIFEST.{'0' * 16}.sha256.csv", f"_manifests/MANIFEST.{'G' * 16}.sha256", f"_manifests/CLASSES.{'0' * 16}.json"]


@pytest.mark.parametrize("name", NO_MANIFEST)
def test_a_file_among_the_manifests_that_is_none_is_named(w, name):
    store(w, {"a": b"1"})
    w.copy.files["open", name] = b"data"
    assert w.archive.rebuild("open", w.tmp / "new") is False and named(w) == {name: "not listed"}
    assert (w.tmp / "new/04_cloud/archive_runs/rebuild/not_listed" / name).read_bytes() == b"data"


def test_the_check_names_such_a_file_and_no_manifest(imaged):
    whole = [f"_manifests/{x}" for x in (f"MANIFEST.{'0' * 16}.sha256", f"MANIFEST.open.{'1' * 16}.sha256", f"CLASSES.{'0' * 16}.{'2' * 16}.json")]
    for name in [*NO_MANIFEST, *whole]:
        imaged.copy.files["open", name] = b"data"
    rep = imaged.archive.check(imaged.vol())
    assert rep.copy_unlisted == sorted(NO_MANIFEST) and not rep.healthy()
    for name in NO_MANIFEST:
        del imaged.copy.files["open", name]
    assert imaged.archive.check(imaged.vol()).healthy()


def test_only_the_manifest(w):
    name = store(w, {"a": b"1"})
    assert w.archive.rebuild("open", w.tmp / "new", only_manifest=True) is True
    got = tree(w.tmp / "new")
    assert got["MANIFEST.sha256"] == manifest({"a": b"1"}) and "a" not in got and w.copy.fetched == [("open", name)]


@pytest.mark.parametrize("group", ["open", "partner_a"])
def test_a_rebuild_through_rclone_and_its_exit_codes(w, tmp_path, monkeypatch, group):
    w.allow("partner_a_pool")
    fake = FakeRclone(tmp_path / "gcs")
    w.copy = ap.RcloneCopy({"open": lambda: "a", "restricted": lambda: "b"}, fake)
    if group != "open":
        w.copy.unlock(group, "right")
    tier = "open" if group == "open" else "restricted"
    w.cloud.add_job(tier, "job1", FILES, codes=None if group == "open" else ["partner_a_pool"])
    a = w.new()
    assert a.export_job(tier, "job1") == "SAFE"
    old = {r: p.read_bytes() for r, p in w.on_drive(group).items()}
    unplug(w)
    asked: list = []

    class Google:
        def list(self, bucket, prefix):
            asked.append((bucket, prefix))
            d = tmp_path / "gcs" / bucket
            return [ap.Obj(p.relative_to(d).as_posix(), p.stat().st_size, created=f"2026-12-2{'_manifests' in str(p):d}T00:00:00Z")
                    for p in d.rglob("*") if p.is_file() and p.relative_to(d).as_posix().startswith(prefix)] + [ap.Obj(prefix, 0)]
    a.stores = {"open": Google(), "restricted": Google()}
    alone = w.new(copy=False)
    monkeypatch.setattr(ap, "Archive", lambda *x, **k: a if x[3] else alone)
    monkeypatch.setattr(ap, "RcloneCopy", lambda tokens: w.copy)
    monkeypatch.setattr(ap, "unlock_groups", lambda copy, groups: copy.unlock(*groups, "right"))
    p = tmp_path / "config.json"
    p.write_text(json.dumps(w.raw))

    def code(dest, *more, group=group):
        return ap.main(["--config", str(p), "--registry", str(w.registry), *more, "rebuild", "--group", group, "--dest", str(dest)])
    assert code(tmp_path / "1") == 0 and code(tmp_path / "2", "--no-second-copy") == code(tmp_path / "2", group="partner_b") == 2
    got = tree(tmp_path / "1")
    got.pop("04_cloud/archive_runs/reads.jsonl")
    assert got == old
    assert set(asked) == {("strathe-archive-open", "Strathe_Data/") if group == "open" else ("strathe-archive-restricted", "partner_a/")}
    one = next(x for x in (tmp_path / "gcs").rglob("*") if x.is_file() and "_manifests" not in str(x) and "stsefinam" not in str(x))
    one.write_bytes(b"rot")
    assert code(tmp_path / "3") == 1
    (one.parent / "unreadable").write_bytes(b"?")                           # a name that this passphrase doesn't open
    if group == "open":
        assert code(tmp_path / "4") == 1 and "NOT LISTED: " in w.text()
    else:
        there, strange = w.copy.objects(group, Google())
        assert strange == 1 and len(there) == len(old)


def test_an_object_that_cant_be_named_makes_the_rebuild_fail(w, monkeypatch):
    store(w, {"a": b"1"})
    real = w.copy.objects
    monkeypatch.setattr(w.copy, "objects", lambda *a: (real(*a)[0], 1))
    assert w.archive.rebuild("open", w.tmp / "new") is False and "1 objects of the second copy have a name" in w.text()


def test_a_copy_that_changes_while_it_is_listed(tmp_path):
    copy = ap.RcloneCopy({"open": lambda: "t"}, FakeRclone(tmp_path))
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a").write_bytes(b"1")
    copy.put("open", tmp_path / "src", ["a"])

    class Empty:
        def list(self, *_):
            return []
    with pytest.raises(ap.Refused, match="changed while it was listed"):
        copy.objects("open", Empty())


def test_the_reads_of_a_rebuild_are_logged_and_can_be_compared(w, monkeypatch, capsys):
    store(w, {"a": b"1"}, "partner_a")
    assert w.archive.rebuild("partner_a", w.tmp / "1") is True               # the usual log is there: on the private volume
    usual = w.roots["owner_private"] / "04_cloud/archive_runs/reads.jsonl"
    assert len(ap.read_lines(usual)) == 4 and not (w.tmp / "1/04_cloud").exists()
    unplug(w)
    assert w.archive.rebuild("partner_a", w.tmp / "2") is True and "give it to reads with --log" in w.text()
    other = w.tmp / "2/04_cloud/archive_runs/reads.jsonl"
    ours = [e for e in ap.read_lines(other) if "end" in e]
    assert sorted(e["uri"].split("/")[-1][:8] for e in ours) == ["MANIFEST", "a"] and all(e["ok"] for e in ours)
    google = w.tmp / "google.json"
    google.write_text(json.dumps([{"timestamp": e["end"], "protoPayload": {
        "methodName": "storage.objects.get", "authenticationInfo": {"principalEmail": e["account"]},
        "resourceName": f"projects/_/buckets/copy/objects/{e['uri'].split('/', 3)[3]}"}} for e in ours]))
    p = w.tmp / "config.json"
    p.write_text(json.dumps(w.raw))

    def code(*more):
        return ap.main(["--config", str(p), "--registry", str(w.registry), "reads", "--tier", "restricted", "--gcs-log", str(google),
                        "--since", "2026-12-01", "--until", "2027-01-31", *more])
    assert code() == 1 and code("--log", str(other)) == 0


# ---------------------------------------------------------------- the low findings

def test_a_loose_file_stops_only_its_own_source(w):
    """It used to leave a commit.json behind, and then every command refused the volume, the check too."""
    w.cloud.add_job("open", "job1", FILES)
    assert w.archive.export_job("open", "job1") == "SAFE"
    w.cloud.add("strathe-results", "results/ci/1.json", b"one")
    w.cloud.add("strathe-results", "ledger/x.json", b"two")
    loose = w.roots["open"] / "04_cloud/ci/1.json"
    loose.parent.mkdir(parents=True)
    loose.write_bytes(b"loose")
    assert w.archive.weekly() == 1 and "04_cloud/ledger: SAFE" in w.text() and loose.read_bytes() == b"loose"
    assert w.archive.export_job("open", "job1") == "SAFE"
    rep = w.archive.check(w.vol())
    assert rep.unlisted == ["04_cloud/ci/1.json"] and not rep.unrepaired
    loose.write_bytes(b"one")                                               # the right content: then it only lacks its line
    assert w.archive.weekly() == 0 and w.archive.check(w.vol()).healthy()


@pytest.mark.parametrize("data", [b"one", b"loose"])
def test_a_loose_file_that_appears_before_a_recovery(w, monkeypatch, data):
    w.cloud.add("strathe-results", "results/ci/1.json", b"one")
    real = ap.Archive._commit
    monkeypatch.setattr(ap.Archive, "_commit", lambda *a: (_ for _ in ()).throw(OSError("unplugged")))
    with pytest.raises(OSError):
        w.archive.weekly()
    monkeypatch.setattr(ap.Archive, "_commit", real)
    loose = w.roots["open"] / "04_cloud/ci/1.json"
    loose.parent.mkdir(parents=True)
    loose.write_bytes(data)
    assert ("04_cloud/ci: SAFE" in (w.archive.weekly(), w.text())[1]) is (data == b"one") and loose.read_bytes() == data
    assert ("04_cloud/ci/1.json" in w.archive.manifest(w.vol())) is (data == b"one")
    kept = [p for p in (w.roots["open"] / "incoming").rglob("*") if p.is_file() and p.read_bytes() == b"one"]
    assert bool(kept) is (data != b"one")                                   # what was downloaded waits for a person


def test_a_volume_whose_manifest_is_gone_gets_no_new_one(w):
    w.cloud.add_job("open", "job1", FILES)
    w.cloud.add("strathe-results", "results/ci/1.json", b"one")
    assert w.archive.export_job("open", "job1") == "SAFE" and w.archive.weekly() == 0
    p = w.roots["open"] / "MANIFEST.sha256"
    before = p.read_bytes()
    p.unlink()
    w.cloud.add("strathe-results", "ledger/x.json", b"two")
    w.lines.clear()
    assert w.archive.weekly() == 2 and "put that back first" in w.text() and not p.exists()
    p.write_bytes(before)
    assert w.archive.weekly() == 0 and w.archive.check(w.vol()).healthy()


@pytest.mark.parametrize("damage", [b"\xff", b"not a line\n"])
def test_a_damaged_manifest_is_refused_with_the_way_out(imaged, capsys, damage):
    p = imaged.roots["open"] / "MANIFEST.sha256"
    p.write_bytes(p.read_bytes() + damage)
    for act in (lambda: imaged.archive.check(imaged.vol()), lambda: imaged.archive.export_job("open", "job1"),
                lambda: ap.restore(imaged.roots["open"], "job1", imaged.tmp / "r", ap.Deleted())):
        with pytest.raises(ap.Refused, match="rebuild --manifest-only"):
            act()


def test_the_check_names_the_volumes_it_didnt_see(job, monkeypatch, capsys):
    p = job.tmp / "config.json"
    p.write_text(json.dumps(job.raw))
    monkeypatch.setattr(ap, "Archive", lambda *a, **k: job.archive)

    def code(*more):
        return ap.main(["--config", str(p), "--registry", str(job.registry), "--no-second-copy", "check", *more])
    for g in ("owner_private", "partner_a", "partner_b"):
        os.rename(job.roots[g], job.tmp / f"unplugged_{g}")
    assert code("--group", "open") == 0 and "NOT CHECKED" not in capsys.readouterr().out
    assert code() == 1
    said = capsys.readouterr().out
    assert "open: healthy" in said and said.count("NOT CHECKED") == 3 and "partner_b: NOT CHECKED" in said


def test_a_job_that_is_gone_from_its_volume_is_named(w):
    w.cloud.add_job("open", "job1", FILES)
    w.cloud.add_job("open", "job2", {"r": b"2"})
    assert w.archive.export_job("open", "job1") == w.archive.export_job("open", "job2") == "SAFE"
    for r in [r for r in w.on_drive() if r.startswith(JOB)]:
        w.lose(r, line=True)
    w.lines.clear()
    assert w.archive.status("open") == {"job1": "ARCHIVE_PENDING", "job2": "SAFE"} and "lists nothing of it" in w.text()
    kept = dict(w.cloud.objects)
    for k in [k for k in w.cloud.objects if k[1].startswith("results/job")]:     # after the clean-up of the bucket
        del w.cloud.objects[k]
    assert w.archive.status("open") == {"job1": "GONE"} and "0 finalised jobs" in w.text()
    os.rename(w.roots["open"], w.tmp / "unplugged")
    assert w.archive.status("open") == {}                                    # without the drive nothing is known
    w.cloud.objects = kept
    assert w.archive.status("open") == {"job1": "ONE_COPY", "job2": "ONE_COPY"}


def test_a_job_on_a_volume_that_isnt_attached_isnt_gone(w):
    """Its receipts name two volumes, and only one of them can be asked."""
    w.allow("partner_a_pool")
    w.cloud.add_job("restricted", "job1", {"r": b"1"}, codes=["partner_a_pool"])
    assert w.archive.export_job("restricted", "job1") == "SAFE"
    os.rename(w.roots["partner_a"], w.tmp / "unplugged")
    assert w.archive.status("restricted") == {"job1": "ONE_COPY"}
    w.cloud.add("strathe-results-restricted", f"ledger/archive/job1/{UUIDS['partner_b']}.json", b"{}", "2026-12-27T00:00:00Z")
    assert w.archive.status("restricted") == {"job1": "ONE_COPY"} and "lists nothing" not in w.text()


@pytest.mark.parametrize("group", ["open", "partner_a"])
@pytest.mark.parametrize("told, wrong", [("b", {"b"}), ("", {"a", "b", "c"}), ("bx", {"b"}), ("y", {"a", "b", "c"})])
def test_a_file_without_a_hash_in_the_cloud_isnt_the_same(group, told, wrong):
    """rclone 1.74's fs/operations/check.go: such a file is reported with "=", and counted in a notice; -vv names it."""
    def rclone(cmd, **_):
        notes = "NOTICE: x: 1 hashes could not be checked\n" + "".join(
            f"2026/12/30 16:00:00 DEBUG : {r}: OK - could not check hash\n" for r in told if "-vv" in cmd)
        return subprocess.CompletedProcess(cmd, 0, "= a\n= b\n= c\n", notes if cmd[1] != "obscure" else "")
    copy = ap.RcloneCopy({"open": lambda: "t", "restricted": lambda: "t"}, rclone)
    copy.crypt = {"partner_a": "x"}
    got = copy.compare(group, Path("."), ["a", "b", "c"])
    assert {r for r, s in got.items() if s == "differs"} == wrong and {s for r, s in got.items() if r not in wrong} <= {"same"}
