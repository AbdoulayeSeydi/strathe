"""The second copy, the monthly check, tombstones, status, clean-up and restore: P-0.14 (c), (g), (h) and our half of
P-0.15 (c), 'the monthly check and the next export don't bring it back'."""
import json
import os
import socket

import pytest
from conftest import FILES, JOB, ap, md5, sha

A = f"{JOB}/out/a.csv"


# ---------------------------------------------------------------- two copies

def test_safe_needs_both_copies(w):
    w.cloud.add_job("open", "job1", FILES)
    assert w.archive.job_state(w.vol(), "job1") == "ARCHIVE_PENDING"
    assert w.new(copy=False).export_job("open", "job1") == "ONE_COPY"
    assert w.archive.job_state(w.vol(), "job1") == "ONE_COPY"
    assert w.archive.export_job("open", "job1") == "SAFE"
    assert w.archive.job_state(w.vol(), "job1") == "SAFE"
    assert {("open", f"{JOB}/{r}") for r in FILES} < set(w.copy.files)


def test_a_bad_second_copy_is_not_safe(w, monkeypatch):
    w.cloud.add_job("open", "job1", FILES)
    real = w.copy.put

    def put(group, root, rels):
        real(group, root, rels)
        w.copy.files[group, A] = b"rot"
    monkeypatch.setattr(w.copy, "put", put)
    with pytest.raises(ap.Refused, match="second copy"):
        w.archive.export_job("open", "job1")
    assert w.archive.job_state(w.vol(), "job1") == "ONE_COPY"


def test_the_copy_is_made_from_verified_files_only(w):
    w.cloud.add_job("open", "job1", FILES)
    w.new(copy=False).export_job("open", "job1")
    w.damage(A)
    with pytest.raises(ap.Refused, match="run the check"):
        w.archive.export_job("open", "job1")
    w.cloud.add("strathe-results", "results/ci/x.json", b"report")
    w.new(copy=False).export_folder("open", "strathe-results", "results/ci/", "open", "04_cloud/ci")
    w.damage("04_cloud/ci/x.json")
    with pytest.raises(ap.Refused, match="run the check"):
        w.archive.export_folder("open", "strathe-results", "results/ci/", "open", "04_cloud/ci")
    assert w.copy.files == {}


def test_the_manifest_goes_to_the_second_copy_too(job):
    text = (job.roots["open"] / "MANIFEST.sha256").read_bytes()
    assert job.copy.files["open", f"_manifests/MANIFEST.{sha(text)[:16]}.sha256"] == text


def test_restricted_files_are_scrambled_in_the_copy_and_never_leave_their_volume(w, monkeypatch):
    w.allow("partner_a_pool")
    w.cloud.add_job("restricted", "job2", {"r.csv": b"partner result"}, records=["partner_a_pool"])
    seen = []
    real = w.copy.fetch
    monkeypatch.setattr(w.copy, "fetch", lambda g, r, d: (seen.append(d), real(g, r, d)))
    assert w.archive.export_job("restricted", "job2") == "SAFE"
    assert not any(b"partner result" in b for b in w.copy.files.values())
    assert {g for g, _ in w.copy.files} == {"partner_a"}
    assert seen and all(w.roots["partner_a"] in d.parents and not d.exists() for d in seen)


# ---------------------------------------------------------------- (c) the monthly check

def test_a_healthy_archive(job):
    rep = job.archive.check(job.vol(), sample=2)
    assert rep.healthy() and (rep.ok, rep.copy_same, rep.sample_ok) == (4, 4, 2)


@pytest.mark.parametrize("how", ["corrupt", "missing"])
def test_a_damaged_file_is_found_and_restored_from_the_second_copy(job, how):
    if how == "corrupt":
        job.damage(A)
    else:
        os.chmod(job.on_drive()[A], 0o600)
        job.on_drive()[A].unlink()
    rep = job.archive.check(job.vol())
    assert rep.repaired == [A] and rep.healthy() and rep.ok == 3
    p = job.on_drive()[A]
    assert p.read_bytes() == FILES["out/a.csv"] and not os.access(p, os.W_OK)
    aside = list((job.roots["open"] / ap.RUNS / "damaged").rglob("a.csv"))
    assert [x.read_bytes() for x in aside] == ([b"rot"] if how == "corrupt" else [])
    assert job.archive.job_state(job.vol(), "job1") == "SAFE"
    events = ap.read_lines(job.roots["open"] / ap.RUNS / "health.jsonl")
    assert [e["ok"] for e in events if e["where"] == "drive" and e["rel"] == A] == [False, True]


def test_a_damaged_second_copy_never_replaces_anything(job):
    job.damage(A)
    job.copy.files["open", A] = b"also rot"
    rep = job.archive.check(job.vol())
    assert rep.unrepaired == [A] and not rep.healthy()
    assert job.on_drive()[A].read_bytes() == b"rot"
    assert job.archive.job_state(job.vol(), "job1") == "ONE_COPY"


def test_damage_without_a_second_copy_is_reported(job):
    job.damage(A)
    rep = job.new(copy=False).check(job.vol())
    assert rep.unrepaired == [A] and not rep.healthy() and "ONE_COPY" in job.text()


def test_the_second_copy_is_compared_with_the_drive(job):
    b, log = f"{JOB}/out/b.csv", f"{JOB}/logs/run.jsonl"
    job.copy.files["open", A] = b"rot"
    del job.copy.files["open", b]
    job.copy.files["open", "stray.bin"] = b"?"
    rep = job.archive.check(job.vol())
    assert rep.copy_differs == [A] and rep.copy_uploaded == [b] and rep.copy_unlisted == ["stray.bin"]
    assert not rep.healthy() and rep.copy_same == 2 and job.copy.files["open", b] == FILES["out/b.csv"]
    assert job.copy.files["open", A] == b"rot" and ("open", log) in job.copy.files
    assert job.archive.job_state(job.vol(), "job1") == "ONE_COPY"


def test_the_sample_is_really_read(job, monkeypatch):
    monkeypatch.setattr(job.copy, "compare", lambda g, root, rels: dict.fromkeys(rels, "same"))
    job.copy.files["open", A] = b"rot"
    assert job.archive.check(job.vol(), sample=99).sample_bad == [A]


def test_an_unplugged_drive_isnt_damage(job, monkeypatch):
    """Every file looks missing. Nothing may be repaired, uploaded or recorded because of it."""
    real, moved = ap.disk_hashes, job.tmp / "moved"

    def unplug(p, *a):
        if not moved.exists():
            os.rename(job.roots["open"], moved)
        return real(p, *a)
    monkeypatch.setattr(ap, "disk_hashes", unplug)
    monkeypatch.setattr(job.archive, "lock", lambda v: ap.contextlib.nullcontext())        # Windows won't move an open file
    before = (dict(job.copy.files), len(job.copy.fetched), (job.roots["open"] / ap.RUNS / "health.jsonl").read_bytes())
    with pytest.raises(ap.DriveGone):
        job.archive.check(job.vol())
    assert not job.roots["open"].exists()
    assert before == (job.copy.files, len(job.copy.fetched), (moved / ap.RUNS / "health.jsonl").read_bytes())


def test_a_read_error_stops_all_writing_to_the_drive(job, monkeypatch):
    job.damage(f"{JOB}/out/b.csv")
    real = ap.disk_hashes

    def failing(p, *a):
        if p.name == "a.csv":
            raise OSError(5, "Input/output error")
        return real(p, *a)
    monkeypatch.setattr(ap, "disk_hashes", failing)
    rep = job.archive.check(job.vol())
    assert rep.read_errors == [A] and rep.unrepaired == [f"{JOB}/out/b.csv"] and rep.repaired == []
    assert not rep.healthy() and "replacement drive" in job.text()


def test_files_the_manifest_doesnt_list_are_reported(job):
    (job.roots["open"] / "stray.txt").write_text("x")
    (job.roots["open"] / ".DS_Store").write_text("x")
    rep = job.archive.check(job.vol())
    assert rep.unlisted == ["stray.txt"] and not rep.healthy()


# ---------------------------------------------------------------- deletion requests (A-072)

def test_an_export_skips_what_was_deleted_on_request(w):
    w.tombstone(FILES["out/a.csv"])
    w.cloud.add_job("open", "job1", FILES)
    assert w.archive.export_job("open", "job1") == "SAFE"
    assert A not in w.on_drive() and f"{JOB}/out/b.csv" in w.on_drive()
    assert not any("a.csv" in u for _, u in w.cloud.reads)
    assert ("open", A) not in w.copy.files


def test_a_file_already_deleted_from_the_cloud_doesnt_block_the_rest(w):
    w.cloud.add_job("open", "job1", FILES)
    w.tombstone(FILES["out/a.csv"])
    del w.cloud.objects["strathe-results", "results/job1/out/a.csv"]
    assert w.archive.export_job("open", "job1") == "SAFE"


def test_unlisted_and_weekly_objects_are_skipped_too(w):
    w.tombstone(b"deleted")
    w.cloud.add_job("open", "job1", FILES, unlisted={"extra": b"deleted"})
    w.cloud.add("strathe-results", "results/ci/x.json", b"deleted")
    w.archive.export_job("open", "job1")
    w.archive.export_folder("open", "strathe-results", "results/ci/", "open", "04_cloud/ci")
    assert not any(p.read_bytes() == b"deleted" for p in w.on_drive().values())
    reads = [u for _, u in w.cloud.reads]               # read once, to learn its hash; never written, even to incoming/
    assert [reads.count(f"gs://strathe-results/results/{n}") for n in ("job1/extra", "ci/x.json")] == [1, 1]


def test_a_request_that_arrives_during_the_copy_is_honoured(w, monkeypatch):
    w.cloud.add_job("open", "job1", FILES)
    real = ap.find_secret

    def late(p):
        w.tombstone(FILES["out/a.csv"])
        return real(p)
    monkeypatch.setattr(ap, "find_secret", late)
    assert w.archive.export_job("open", "job1") == "SAFE"
    assert A not in w.on_drive() and ("open", A) not in w.copy.files
    assert A not in ap.parse_manifest((w.roots["open"] / "MANIFEST.sha256").read_text())


def test_a_request_that_arrives_after_a_crash_is_honoured_by_the_recovery(w, monkeypatch):
    w.cloud.add_job("open", "job1", FILES)
    with monkeypatch.context() as m:
        m.setattr(ap.Archive, "_manifest_add", lambda *a: (_ for _ in ()).throw(OSError("unplugged")))
        with pytest.raises(OSError):
            w.archive.export_job("open", "job1")
    assert A in w.on_drive()
    w.tombstone(FILES["out/a.csv"])
    assert w.new().export_job("open", "job1") == "SAFE"
    assert A not in w.on_drive() and f"{JOB}/out/b.csv" in w.on_drive()


def test_the_monthly_check_doesnt_bring_deleted_data_back(job):
    job.tombstone(FILES["out/a.csv"])
    os.chmod(job.on_drive()[A], 0o600)
    job.on_drive()[A].unlink()
    rep = job.archive.check(job.vol())
    assert rep.deleted == 1 and rep.repaired == [] and A not in job.on_drive()
    assert rep.still_present == [f"second copy: {A}"] and not rep.healthy()                # the copy still has it
    del job.copy.files["open", A]
    rep = job.archive.check(job.vol())
    assert rep.healthy() and ("open", A) not in job.copy.files
    assert job.archive.export_job("open", "job1") == "SAFE" and A not in job.on_drive()


def test_deleted_data_still_on_the_drive_are_reported(job):
    job.tombstone(FILES["out/a.csv"])
    rep = job.archive.check(job.vol())
    assert A in rep.still_present and rep.deleted == 0 and not rep.healthy()


def stops_everything(w):
    """Export, check and restore all refuse, and nothing changes."""
    w.damage(A)
    w.cloud.add_job("open", "job9", FILES)
    for act in (lambda: w.archive.export_job("open", "job9"), lambda: w.archive.check(w.vol())):
        with pytest.raises(ap.Refused, match="tombstone"):
            act()
    assert cli(w, w.tmp / "clean") == 2 and not (w.tmp / "clean").exists()
    assert w.on_drive()[A].read_bytes() == b"rot"
    return True


@pytest.mark.parametrize("name, text", [
    ("r.yaml", "request_id: other\nprivate_record: false"), ("r.yaml", "request_id: r"), ("r.yaml", "{"), ("r.yaml", ""),
    ("r.yaml", "request_id: r\nprivate_record: 'false'"), ("r.yml", "request_id: r\nprivate_record: false"),
    ("r.yaml", "request_id: r\nprivate_record: true\nprivate_record: false"),
    ("r.yaml", "request_id: r\nprivate_record: false\nobjects: []"), ("r.tmp", ""),
    ("r.yaml", "request_id: r\nprivate_record: false\nplace_md5: []")])
def test_an_unreadable_tombstone_stops_everything(job, name, text):
    (job.registry / "deletions").mkdir()
    (job.registry / "deletions" / name).write_text(text)
    assert stops_everything(job)


@pytest.mark.parametrize("text", [
    "request_id: r\nobjects: [{id: a, sha256: 'abc'}]", "request_id: other\nobjects: []", "request_id: r", "{", "",
    "request_id: r\nobjects: [{id: a}]", f"request_id: r\nobjects: [{{id: a, sha256: {'1' * 64}}}]", None,
    *[f"request_id: r\nobjects: []\nplace_md5: {x}" for x in (
        "", "{}", "[{id: a}]", "[{id: a, md5: 'abc'}]", f"[{{id: a, md5: {'1' * 32}}}]", f"[{{id: a, md5: '{'a' * 64}'}}]",
        f"['{'a' * 32}']")]])
def test_a_private_record_that_is_missing_or_unreadable_stops_everything(job, text):
    job.tombstone(request="r")
    p = job.private / "r.yaml"
    p.unlink() if text is None else p.write_text(text)
    assert stops_everything(job)


def test_the_private_volume_must_be_attached_only_once_a_request_has_a_record(job):
    job.tombstone(private=False)                        # an agreement that forbids keeping hashes: no private record
    assert ap.load_tombstones(job.registry, job.private) == ap.load_tombstones(job.registry) == {}
    job.tombstone(b"x")
    assert ap.load_tombstones(job.registry, job.private) == {sha(b"x"): "del_20270131_01"}
    with pytest.raises(ap.Refused, match="--private-deletions"):
        ap.load_tombstones(job.registry)
    os.rename(job.private, job.tmp / "detached")
    assert stops_everything(job)


def test_a_private_folder_that_isnt_there_stops_everything_even_without_a_request(job):
    """The clone may be out of date, so no request in Git doesn't show that nothing was deleted."""
    job.private.rmdir()
    assert not (job.registry / "deletions").exists()
    assert stops_everything(job)
    job.private.write_text("not a folder")
    assert stops_everything(job)
    assert ap.load_tombstones(job.registry) == {}       # without the option nothing changes


def test_a_private_record_that_git_doesnt_name_yet_counts(w):
    w.tombstone(b"x")
    (w.registry / "deletions" / "del_20270131_01.yaml").unlink()
    assert ap.load_tombstones(w.registry, w.private) == {sha(b"x"): "del_20270131_01"}


def test_private_records_are_refused_inside_git(w):
    (w.tmp / "repo" / ".git").mkdir()
    (w.registry / "private").mkdir()
    with pytest.raises(ap.Refused, match="never be in Git"):
        ap.load_tombstones(w.registry, w.registry / "private")


def test_a_write_that_was_cut_short_is_ignored(job):
    job.tombstone(b"x")
    for d in (job.registry / "deletions", job.private):
        (d / "del_20270131_02.yaml.tmp").write_text("request_id: del_2027")
    assert ap.load_tombstones(job.registry, job.private) == {sha(b"x"): "del_20270131_01"}
    assert job.archive.check(job.vol()).healthy()


def test_a_missing_registry_isnt_the_same_as_no_requests(w):
    assert ap.load_tombstones(w.registry) == {}
    with pytest.raises(ap.Refused, match="no data registry"):
        ap.load_tombstones(w.registry / "nowhere")


def test_a_tombstone_hash_in_capitals_counts(w):
    w.tombstone(b"x", request="r")
    (w.private / "r.yaml").write_text(f"request_id: r\nobjects: [{{id: a, sha256: '{sha(b'x').upper()}'}}]")
    assert ap.load_tombstones(w.registry, w.private) == {sha(b"x"): "r"}


def test_nothing_comes_back_once_the_manifest_lines_are_gone(imaged):
    """A-096: the deletion also takes the file's line out of the drive's manifest. The bucket still holds the file."""
    imaged.tombstone(FILES["out/a.csv"])
    os.chmod(imaged.on_drive()[A], 0o600)
    imaged.on_drive()[A].unlink()
    del imaged.copy.files["open", A]
    imaged.drop_lines(A)
    text = (imaged.roots["open"] / "MANIFEST.sha256").read_bytes()
    assert imaged.archive.check(imaged.vol()).healthy()
    assert imaged.copy.files["open", f"_manifests/MANIFEST.{sha(text)[:16]}.sha256"] == text  # the new one is stored too
    assert imaged.archive.export_job("open", "job1") == "SAFE"
    assert A not in imaged.on_drive() and ("open", A) not in imaged.copy.files
    assert (imaged.roots["open"] / "MANIFEST.sha256").read_bytes() == text
    assert cli(imaged, imaged.tmp / "clean") == 1             # and a restore says that the job isn't whole


# ---- files that the deletion knew only by their MD5 (place_md5, T0-27)

GONE = FILES["out/a.csv"]


@pytest.mark.parametrize("listed_md5", [True, False])   # Cloud Storage lists no MD5 for a composite object
def test_a_file_known_only_by_its_md5_is_never_exported(w, listed_md5):
    w.tombstone(by_place=[GONE])
    w.cloud.add_job("open", "job1", FILES, unlisted={"extra": GONE}, listed_md5=listed_md5)
    w.cloud.add("strathe-results", "results/ci/x.json", GONE, md5=listed_md5)
    assert w.archive.export_job("open", "job1") == "SAFE"
    assert w.archive.export_folder("open", "strathe-results", "results/ci/", "open", "04_cloud/ci") == "DELETED"
    assert f"{JOB}/out/b.csv" in w.on_drive() and GONE not in [p.read_bytes() for p in w.on_drive().values()]
    assert GONE not in w.copy.files.values()
    assert w.archive.export_job("open", "job1") == "SAFE" and A not in w.on_drive()     # and not the week after
    assert "weren't on the drive yet" not in w.text()                                   # it isn't tried again either
    assert not listed_md5 or not any(u.endswith(("a.csv", "extra", "x.json")) for _, u in w.cloud.reads)


def test_a_model_the_agreement_lets_us_keep_is_exported(w):
    w.tombstone(kept=[GONE])
    w.cloud.add_job("open", "job1", FILES)
    assert w.archive.export_job("open", "job1") == "SAFE" and A in w.on_drive()


def test_a_request_by_md5_after_a_crash_is_honoured_by_the_recovery(w, monkeypatch):
    w.cloud.add_job("open", "job1", FILES)
    with monkeypatch.context() as m:
        m.setattr(ap.Archive, "_manifest_add", lambda *a: (_ for _ in ()).throw(OSError("unplugged")))
        with pytest.raises(OSError):
            w.archive.export_job("open", "job1")
    w.tombstone(by_place=[GONE])
    w.new().check(w.vol())                              # any command that recovers
    assert A not in w.on_drive() and f"{JOB}/out/b.csv" in w.on_drive()
    assert A not in ap.parse_manifest((w.roots["open"] / "MANIFEST.sha256").read_text())


@pytest.mark.parametrize("act", ["export", "check"])
def test_a_file_on_the_drive_known_only_by_its_md5_isnt_sent_to_the_second_copy(w, act):
    w.cloud.add_job("open", "job1", FILES, listed_md5=False)
    assert w.new(copy=False).export_job("open", "job1") == "ONE_COPY"
    w.tombstone(by_place=[GONE])
    if act == "export":
        w.archive.export_job("open", "job1")
    else:
        rep = w.archive.check(w.vol())
        assert rep.still_present == [A] and not rep.healthy()
    assert ("open", A) not in w.copy.files and ("open", f"{JOB}/out/b.csv") in w.copy.files


def test_a_growing_folder_isnt_sent_to_the_second_copy_either(w):
    w.cloud.add("strathe-results", "results/ci/x.json", GONE)
    ci = "open", "strathe-results", "results/ci/", "open", "04_cloud/ci"
    assert w.new(copy=False).export_folder(*ci) == "ONE_COPY"
    w.tombstone(by_place=[GONE])
    w.archive.export_folder(*ci)
    assert ("open", "04_cloud/ci/x.json") not in w.copy.files


@pytest.mark.parametrize("damaged", [True, False])
def test_the_monthly_check_doesnt_repair_a_file_known_only_by_its_md5(job, damaged):
    job.tombstone(by_place=[GONE])
    job.damage(A)
    if not damaged:
        job.on_drive()[A].unlink()
    rep = job.archive.check(job.vol())
    assert rep.repaired == rep.unrepaired == [] and rep.deleted == (not damaged)
    assert rep.still_present == [A] * damaged + [f"second copy: {A}"] and not rep.healthy()
    assert A not in job.on_drive() or job.on_drive()[A].read_bytes() == b"rot"


def test_both_copies_of_a_file_known_only_by_its_md5_are_reported(job):
    job.tombstone(by_place=[GONE])
    rep = job.archive.check(job.vol())
    assert rep.still_present == [A, f"second copy: {A}"] and not rep.healthy()


def test_a_request_by_md5_doesnt_hide_ordinary_damage(job):
    b = f"{JOB}/out/b.csv"
    job.tombstone(by_place=[b"something else"])
    job.damage(b)
    rep = job.archive.check(job.vol())
    assert rep.repaired == [b] and rep.healthy()


def test_after_the_deletion_the_job_manifests_md5_explains_what_is_missing(w):
    """The bucket, the drive, its manifest and the copy have all been cleared."""
    w.cloud.add_job("open", "job1", FILES, manifest_md5=True)
    assert w.archive.export_job("open", "job1") == "SAFE"
    w.tombstone(by_place=[GONE])
    del w.cloud.objects["strathe-results", "results/job1/out/a.csv"], w.copy.files["open", A]
    os.chmod(w.on_drive()[A], 0o600)
    w.on_drive()[A].unlink()
    w.drop_lines(A)
    assert w.archive.export_job("open", "job1") == "SAFE" and w.archive.check(w.vol()).healthy()
    lines = []
    dead = ap.load_tombstones(w.registry, w.private)
    assert not ap.restore(w.roots["open"], "job1", w.tmp / "clean", dead, lines.append)
    assert "0 bad or missing, 1 deleted on request" in lines[0]


def test_restore_doesnt_bring_back_a_file_known_only_by_its_md5(imaged, offline):
    imaged.tombstone(by_place=[GONE])
    assert cli(imaged, imaged.tmp / "clean") == 1
    assert not (imaged.tmp / "clean/job1/out/a.csv").exists() and (imaged.tmp / "clean/job1/out/b.csv").exists()


def test_md5s_are_read_only_when_a_request_needs_them(job, monkeypatch):
    job.tombstone(b"x")                                 # a record from before place_md5
    asked, real = [], ap.disk_hashes
    monkeypatch.setattr(ap, "disk_hashes", lambda p, *a: asked.extend(a) or real(p, *a))
    assert job.archive.check(job.vol()).healthy() and job.archive.export_job("open", "job1") == "SAFE"
    assert set(asked) == {"sha256"}


def test_an_md5_in_capitals_counts(w):
    w.tombstone(request="r")
    (w.private / "r.yaml").write_text(f"request_id: r\nobjects: []\nplace_md5: [{{id: a, md5: '{md5(b'x').upper()}'}}]")
    assert ap.load_tombstones(w.registry, w.private).md5s == {md5(b"x"): "r"}


# ---------------------------------------------------------------- status

def test_status_with_and_without_the_drive(job):
    job.cloud.add_job("open", "old", FILES, created="2026-12-19T00:00:00Z")
    job.cloud.add_job("open", "new", FILES, created="2026-12-25T00:00:00Z")
    job.cloud.add("strathe-results", "results/unfinished/x", b"")
    assert job.archive.status("open") == {"job1": "SAFE", "new": "ARCHIVE_PENDING", "old": "ARCHIVE_PENDING"}
    assert "REMINDER: 1 results" in job.text() and "DEADLINE" not in job.text()
    os.rename(job.roots["open"], job.tmp / "unplugged")
    assert job.archive.status("open")["job1"] == "ONE_COPY"
    job.time = ap._day("2027-03-01")                    # the deadline is 6 March: 14 days before the trial's end
    job.archive.status("open")
    assert "in 5 days" in job.text()
    job.time = ap._day("2027-03-08")
    job.archive.status("open")
    assert "2 days past: start no new jobs" in job.text()


# ---------------------------------------------------------------- (g) cloud clean-up

def test_clean_up_lists_only_objects_with_two_verified_copies(job):
    may, why = job.archive.cleanup("open", "job1", 1)
    assert len(may) == 4 and why == {} and all(u.startswith("gs://strathe-results/results/job1/") for u in may)
    assert len([k for k in job.cloud.objects if k[1].startswith("results/job1/")]) == 4                          # nothing deleted


def keep(w, days=1, copy=True):
    may, why = w.new(copy=copy).cleanup("open", "job1", days)
    assert not set(may) & set(why) and len(may) + len(why) == 4
    return {u.split("job1/")[1].split("#")[0]: x for u, x in why.items()}


def test_clean_up_refuses_everything_else(job):
    assert len(keep(job, days=30)) == 4
    assert len(keep(job, copy=False)) == 4
    good = job.copy.files["open", A]
    job.copy.files["open", A] = b"rot"
    assert set(keep(job)) == {"out/a.csv"}
    del job.copy.files["open", A]
    assert set(keep(job)) == {"out/a.csv"}
    job.copy.files["open", A] = good
    job.damage(A)
    assert "drive's copy" in keep(job)["out/a.csv"]
    job.damage(A, FILES["out/a.csv"])
    assert keep(job) == {}
    job.cloud.add("strathe-results", "results/job1/out/a.csv", b"replaced")
    assert "isn't the one" in keep(job)["out/a.csv"]


def test_clean_up_compares_the_drive_with_the_jobs_own_manifest(job):
    """Both copies agree, but on something else than the job's file, and the object has no MD5 to show it."""
    p = job.roots["open"] / "MANIFEST.sha256"
    p.write_text(p.read_text().replace(sha(FILES["out/a.csv"]), sha(b"other")))
    job.damage(A, b"other")
    job.copy.files["open", A] = b"other"
    job.cloud.add("strathe-results", "results/job1/out/a.csv", FILES["out/a.csv"], md5=False)
    assert "with its own hash" in keep(job)["out/a.csv"] and len(keep(job)) == 1


def test_clean_up_refuses_a_job_that_was_never_exported(w):
    w.cloud.add_job("open", "job1", FILES)
    assert len(keep(w)) == 4


# ---------------------------------------------------------------- (h) restore, from the drive alone

@pytest.fixture
def offline(monkeypatch):
    def no(*a, **k):
        raise AssertionError("the restore used the network or another program")
    monkeypatch.setattr(socket.socket, "connect", no)
    monkeypatch.setattr(ap.subprocess, "run", no)


def cli(w, dest, job="job1"):
    return ap.main(["--registry", str(w.registry), "--private-deletions", str(w.private), "restore",
                    "--root", str(w.roots["open"]), "--job", job, "--dest", str(dest)])


def test_restore_from_the_drive_alone(imaged, offline):
    dest = imaged.tmp / "clean" / "folder"
    assert cli(imaged, dest) == 0
    assert {r: (dest / "job1" / r).read_bytes() for r in FILES} == FILES
    assert (dest / "image/uv.lock").read_bytes() == b"lock"


def test_restore_notices_a_bad_file(imaged, offline, capsys):
    imaged.damage(A)
    assert cli(imaged, imaged.tmp / "clean") == 1
    assert f"BAD: {A}" in capsys.readouterr().out and not (imaged.tmp / "clean/job1/out/a.csv").exists()


def test_restore_checks_the_jobs_own_manifest(imaged, offline):
    p = imaged.roots["open"] / "MANIFEST.sha256"
    p.write_text("".join(x for x in p.read_text().splitlines(True) if "a.csv" not in x))
    assert cli(imaged, imaged.tmp / "clean") == 1


def test_restore_doesnt_bring_deleted_data_back(imaged, offline):
    imaged.tombstone(FILES["out/a.csv"])
    assert cli(imaged, imaged.tmp / "clean") == 1             # it isn't the complete job any more
    assert not (imaged.tmp / "clean/job1/out/a.csv").exists() and (imaged.tmp / "clean/job1/out/b.csv").exists()


def test_restore_without_the_jobs_own_manifest_isnt_complete(imaged, offline):
    imaged.drop_lines(f"{JOB}/manifest.json")
    assert cli(imaged, imaged.tmp / "clean") == 1


def test_restore_refuses_an_unsafe_folder(imaged, offline):
    (imaged.tmp / "full").mkdir()
    (imaged.tmp / "full/x").write_text("x")
    (imaged.tmp / "git/.git").mkdir(parents=True)
    for d in (imaged.tmp / "full", imaged.tmp / "git/a/b", imaged.roots["open"] / "new/deep"):
        assert cli(imaged, d) == 2
    assert cli(imaged, imaged.tmp / "clean", job="nope") == 2


def test_a_job_restores_with_its_manifest_intact(job, offline):
    cli(job, job.tmp / "clean")
    assert json.loads((job.tmp / "clean/job1/manifest.json").read_bytes())["job_id"] == "job1"
