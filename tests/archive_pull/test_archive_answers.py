"""T0-14B: SAFE, healthy and complete are never said too early. Domain: open and restricted jobs, weekly sources, images and
bundles, in the fakes of conftest.py; histories.py adds random sequences. rclone, Google and a real drive are for T0-14."""
import dataclasses
import datetime as dt
import json
import os
import subprocess

import histories
import pytest
from conftest import FILES, JOB, Store, ap, md5, sha

A, BUCKET, LATE, RECORD = f"{JOB}/out/a.csv", "strathe-results", "logs/finalization.jsonl", "NO_MANIFEST.json"
CI = "open", BUCKET, "results/ci/", "open", "04_cloud/ci"


def late(w, name=LATE, data=b"late\n", **kw):
    w.cloud.add(BUCKET, f"results/job1/{name}", data, **kw)


def receipts(w, job="job1", bucket=BUCKET):
    return {n.rsplit("/", 1)[1]: json.loads(d)["files"] for (b, n), (d, _, _) in w.cloud.objects.items()
            if b == bucket and n.startswith(f"ledger/archive/{job}/")}


# ---------------------------------------------------------------- objects that come after the first export

def test_what_comes_after_the_first_export_is_archived_in_both_copies_and_in_a_further_receipt(job):
    late(job)
    assert job.archive.job_state(job.vol(), "job1") == "SAFE"               # the drive alone can't know
    assert job.archive.status("open") == {"job1": "ARCHIVE_PENDING"} and LATE in job.text()
    assert job.archive.export_job("open", "job1") == "SAFE"
    rel = f"{JOB}/{LATE}"
    assert job.on_drive()[rel].read_bytes() == job.copy.files["open", rel] == b"late\n"
    assert not os.access(job.on_drive()[rel], os.W_OK)
    assert ap.parse_manifest((job.roots["open"] / "MANIFEST.sha256").read_text())[rel] == sha(b"late\n")
    assert set(receipts(job)) == {"AAAA-1.json", "AAAA-1.2.json"} and receipts(job)["AAAA-1.2.json"] == {LATE: sha(b"late\n")}
    assert job.archive.status("open") == {"job1": "SAFE"}
    late(job, RECORD, b"{}")                            # cancelled after its manifest (A-102)
    assert job.archive.export_job("open", "job1") == job.archive.export_job("open", "job1") == "SAFE"
    assert receipts(job)["AAAA-1.3.json"] == {RECORD: sha(b"{}")} and len(receipts(job)) == 3
    assert f"job1: it has a {RECORD}, so it is never citable" in job.lines


@pytest.mark.parametrize("step", ["_commit", "_verify", "_manifest_add", "_receipt", "_second_copy"])
def test_a_crash_while_a_late_file_is_archived_is_finished_by_the_next_run(job, monkeypatch, step):
    late(job)
    with monkeypatch.context() as m:
        m.setattr(ap.Archive, step, lambda *a, **k: (_ for _ in ()).throw(OSError("unplugged")))
        with pytest.raises(OSError):
            job.archive.export_job("open", "job1")
        assert job.archive.status("open")["job1"] != "SAFE"
    assert job.new().export_job("open", "job1") == "SAFE"
    assert f"{JOB}/{LATE}" in job.on_drive() and {**receipts(job)["AAAA-1.json"], **receipts(job)["AAAA-1.2.json"]} == \
        {r[len(JOB) + 1:]: s for r, s in job.archive.manifest(job.vol()).items()}


def test_a_late_file_is_waited_for_as_long_as_a_job(job):
    late(job, created="2026-12-26T00:00:00Z")
    job.time = ap._day("2027-01-01") + dt.timedelta(hours=23)
    job.archive.status("open")
    assert "REMINDER" not in job.text()
    job.time = ap._day("2027-01-02")
    job.archive.status("open")
    assert "REMINDER: 1 results" in job.text()


def test_without_the_drive_a_receipt_counts_only_for_what_was_there_before_it(job):
    os.rename(job.roots["open"], job.tmp / "unplugged")
    assert job.archive.status("open") == {"job1": "ONE_COPY"}
    late(job, created="2026-12-20T00:00:00.000001Z")
    assert job.archive.status("open") == {"job1": "ARCHIVE_PENDING"}


def test_a_late_file_after_a_deletion_doesnt_block_the_volume(w):
    """Everything of the job was deleted on request, and only its empty folder is left on the drive."""
    w.cloud.add_job("open", "job1", {"out/a.csv": b"gone"})
    w.archive.export_job("open", "job1")
    w.tombstone(*(p.read_bytes() for r, p in w.on_drive().items() if r.startswith(JOB)))
    for r in ("out/a.csv", "manifest.json"):
        w.lose(f"{JOB}/{r}", line=True)
        del w.copy.files["open", f"{JOB}/{r}"]
    late(w)
    assert w.archive.export_job("open", "job1") == "SAFE" and w.new().check(w.vol()).unlisted == []


@pytest.mark.parametrize("listed_md5", [True, False])   # then the job's manifest gives it
def test_a_deletion_by_md5_after_a_crash_doesnt_block_the_volume(w, monkeypatch, listed_md5):
    """Found by histories.py, seed 108/225: the file was moved into place, and is gone before the run is recovered."""
    w.cloud.add_job("open", "job1", FILES, listed_md5=listed_md5, manifest_md5=True)
    with monkeypatch.context() as m:
        m.setattr(ap.Archive, "_manifest_add", lambda *a: (_ for _ in ()).throw(OSError("unplugged")))
        with pytest.raises(OSError):
            w.archive.export_job("open", "job1")
    w.tombstone(by_place=[FILES["out/a.csv"]])
    w.lose(A)
    assert w.new().check(w.vol()).healthy()
    assert w.archive.export_job("open", "job1") == "SAFE" and A not in w.on_drive()


def test_an_exchanged_object_is_an_incident(w):
    w.cloud.add_job("open", "job1", FILES, manifest_md5=True, unlisted={"extra": b"one"})
    w.archive.export_job("open", "job1")
    good = dict(w.cloud.objects)
    for name, data in (("extra", b"other"), ("out/a.csv", b"b" * 5000)):    # another size; the same size, another MD5
        late(w, name, data)
        with pytest.raises(ap.Refused, match="an incident"):
            w.archive.export_job("open", "job1")
        w.cloud.objects = dict(good)
    assert w.archive.export_job("open", "job1") == "SAFE"


def test_a_file_on_the_drive_without_its_line_is_never_replaced(job):
    job.drop_lines(A)
    with pytest.raises(ap.Refused, match="not in its MANIFEST"):
        job.archive.export_job("open", "job1")
    assert not list((job.roots["open"] / "incoming").glob("*/commit.json"))         # and the volume isn't blocked
    job.cloud.add_job("open", "job2", FILES)
    assert job.archive.export_job("open", "job2") == "SAFE"


def test_a_receipt_that_cant_be_read_stops_the_job(job):
    job.cloud.add(BUCKET, "ledger/archive/job1/AAAA-1.2.json", b"{")
    with pytest.raises(ap.Refused, match="can't be read"):
        job.archive.export_job("open", "job1")


# ---------------------------------------------------------------- files gone together with their line

def test_a_file_gone_with_its_line_is_noticed_and_fetched_again(job):
    job.lose(A, line=True)
    del job.copy.files["open", A]                       # so nothing else shows that it was ever there
    rep = job.archive.check(job.vol())
    assert rep.gone == [A] and not rep.healthy() and vars(rep) == {**vars(ap.Report(ok=3, copy_same=3)), "gone": [A]}
    assert job.archive.job_state(job.vol(), "job1") == "ARCHIVE_PENDING"
    assert job.archive.status("open") == {"job1": "ARCHIVE_PENDING"}
    assert job.archive.export_job("open", "job1") == "SAFE"
    assert job.on_drive()[A].read_bytes() == FILES["out/a.csv"] and job.archive.check(job.vol()).healthy()


def test_a_job_whose_manifest_is_gone_with_its_line_is_noticed(job):
    job.lose(f"{JOB}/manifest.json", line=True)
    del job.copy.files["open", f"{JOB}/manifest.json"]
    assert job.archive.check(job.vol()).gone == [f"{JOB}/manifest.json"]
    assert job.archive.job_state(job.vol(), "job1") == "ARCHIVE_PENDING"


@pytest.mark.parametrize("by", ["sha256", "md5"])
def test_a_deletion_on_request_explains_a_file_that_is_gone(w, by):
    w.cloud.add_job("open", "job1", FILES, manifest_md5=True)
    w.archive.export_job("open", "job1")
    w.lose(A, line=True)
    del w.copy.files["open", A]
    w.tombstone(*[FILES["out/a.csv"]] * (by == "sha256"), by_place=[FILES["out/a.csv"]] * (by == "md5"))
    rep = w.archive.check(w.vol())
    assert rep.gone == [] and rep.healthy()
    assert w.archive.status("open") == {"job1": "SAFE"}                     # the bucket still has it
    os.rename(w.private, w.tmp / "detached")
    assert w.archive.status("open") == {"job1": "ARCHIVE_PENDING"} and "can't be read" in w.text()


def test_status_sees_a_file_that_isnt_there_and_a_damaged_job_manifest(job):
    job.lose(A)
    assert job.archive.status("open") == {"job1": "ONE_COPY"}
    job.archive.check(job.vol())
    assert job.archive.status("open") == {"job1": "SAFE"}
    job.damage(f"{JOB}/manifest.json")
    assert job.archive.status("open") == {"job1": "ONE_COPY"} and "run the check" in job.text()


# ---------------------------------------------------------------- the drive is read before every answer

@pytest.mark.parametrize("unit", ["job", "weekly", "sealed", "image"])
@pytest.mark.parametrize("how", ["damaged", "missing"])
def test_every_export_reads_the_drive_again(w, unit, how):
    group = "owner_private" if unit == "sealed" else "open"
    w.cloud.add_job("open", "job1", FILES)
    w.cloud.add(BUCKET, "results/ci/x", b"report")
    w.cloud.add("strathe-sealed", "x", b"cipher")
    run, rel = {
        "job": (lambda: w.archive.export_job("open", "job1"), A),
        "weekly": (lambda: w.archive.export_folder(*CI), "04_cloud/ci/x"),
        "sealed": (lambda: w.archive.export_folder("restricted", ap.SEALED_BUCKET, "", group, "07_sealed"), "07_sealed/x"),
        "image": (lambda: w.image()[1], None)}[unit]
    assert run() == "SAFE"
    rel = rel or next(r for r in w.on_drive() if r.endswith("image.oci.tar"))
    w.damage(rel, group=group) if how == "damaged" else w.lose(rel, group=group)
    with pytest.raises(ap.Refused, match="run the check"):
        run()
    if unit == "job":                                   # and status knows it from then on
        assert w.archive.status("open") == {"job1": "ONE_COPY"}
    assert w.archive.check(w.vol(group)).repaired == [rel]
    assert run() == "SAFE"


def test_an_unplugged_drive_isnt_recorded_as_a_failed_proof(job, monkeypatch):
    moved = job.tmp / "moved"
    real = ap.Archive._verify

    def unplug(self, vol, entries):
        if not moved.exists():
            os.rename(job.roots["open"], moved)
        return real(self, vol, entries)
    monkeypatch.setattr(ap.Archive, "_verify", unplug)
    monkeypatch.setattr(job.archive, "lock", lambda v: ap.contextlib.nullcontext())
    with pytest.raises(ap.DriveGone):
        job.archive.export_job("open", "job1")
    assert not job.roots["open"].exists()


def test_one_bad_weekly_source_doesnt_stop_the_others_but_a_missing_drive_does(w, monkeypatch):
    w.cloud.add(BUCKET, "results/ci/x", b"1")
    w.cloud.add(BUCKET, "ledger/spend/y", b"2")
    assert w.archive.weekly() == 0
    w.lose("04_cloud/ci/x")
    w.lines.clear()
    assert w.archive.weekly() == 1
    assert "04_cloud/ci: ARCHIVE_PENDING. 04_cloud/ci/x" in w.lines[0] and w.lines[1].startswith("04_cloud/ledger: SAFE")
    monkeypatch.setattr(ap.Archive, "export_folder", lambda *a: (_ for _ in ()).throw(ap.DriveGone("gone")))
    with pytest.raises(ap.DriveGone):
        w.archive.weekly()


def test_new_content_under_a_name_whose_old_content_was_deleted_is_archived(w):
    w.cloud.add(BUCKET, "results/ci/x", b"old")
    w.archive.export_folder(*CI)
    w.tombstone(b"old")
    w.cloud.add(BUCKET, "results/ci/x", b"new")
    w.archive.export_folder(*CI)
    assert w.on_drive()[f"04_cloud/ci/x.{sha(b'new')[:12]}"].read_bytes() == b"new"


def test_an_image_is_archived_whole_and_with_its_own_lock(w):
    assert w.image()[1] == "SAFE"
    with pytest.raises(ap.Refused, match="another content"):
        w.image(lock=b"other")
    tar = next(r for r in w.on_drive() if r.endswith("image.oci.tar"))
    w.lose(tar, line=True)
    assert w.image()[1] == "SAFE" and tar in w.on_drive() and tar in w.archive.manifest(w.vol())


def test_without_the_second_copy_nothing_is_safe_even_if_it_was_proven_before(job):
    assert job.new(copy=False).export_job("open", "job1") == "ONE_COPY"


@pytest.mark.parametrize("by", ["sha256", "md5"])
def test_a_request_that_arrives_just_before_the_second_copy_is_honoured(w, monkeypatch, by):
    w.cloud.add_job("open", "job1", FILES)
    real, a = ap.Archive._receipt, FILES["out/a.csv"]

    def request(*args):
        w.tombstone(*[a] * (by == "sha256"), by_place=[a] * (by == "md5"))
        real(*args)
    monkeypatch.setattr(ap.Archive, "_receipt", request)
    assert w.archive.export_job("open", "job1") != "SAFE" and ("open", A) not in w.copy.files
    assert ("open", f"{JOB}/out/b.csv") in w.copy.files


# ---------------------------------------------------------------- SAFE has a date

def test_a_proof_counts_for_31_days(job):
    proven = max(dt.datetime.fromisoformat(e["time"]) for e in ap.read_lines(job.roots["open"] / ap.RUNS / "health.jsonl"))
    for seconds, state in ((-1, "SAFE"), (0, "SAFE"), (1, "CHECK OVERDUE")):
        job.time = proven + dt.timedelta(days=31, seconds=seconds - 1)      # now() adds a second
        assert job.archive.job_state(job.vol(), "job1") == state, seconds
    assert job.archive.export_job("open", "job1") == "CHECK OVERDUE"        # it read the drive, but not the second copy
    job.archive.status("open")
    assert f"job1: CHECK OVERDUE, proven {proven:%Y-%m-%d}" in job.lines
    job.time = ap._day("2027-02-20")
    job.lines.clear()
    job.archive.status("open")
    assert "DEADLINE: 1 results" in job.text()
    assert job.archive.check(job.vol()).healthy()
    assert job.archive.status("open") == {"job1": "SAFE"} and "job1: SAFE, proven 2027-02-20" in job.lines


def test_a_proof_dated_by_a_wrong_clock_doesnt_count(w):
    """The review's case: the clock is ten years ahead during one export, and right again after it."""
    w.cloud.add_job("open", "job1", FILES)
    right = w.time
    w.time += dt.timedelta(days=3650)
    assert w.archive.export_job("open", "job1") == "SAFE"                   # by the only clock that it has
    for later in (0, 400):
        w.time = right + dt.timedelta(days=later)
        assert w.archive.status("open") == {"job1": "CHECK OVERDUE"} and "job1: CHECK OVERDUE" in w.lines
        assert "clock was wrong" in w.text()
    assert w.archive.export_job("open", "job1") == "CHECK OVERDUE"          # it proves the drive only
    assert w.archive.check(w.vol()).healthy() and w.archive.status("open") == {"job1": "SAFE"}
    w.time = right + dt.timedelta(days=425)
    assert w.archive.status("open") == {"job1": "SAFE"}


def test_a_line_with_an_earlier_date_unmasks_the_proofs_before_it(job):
    """Once the wrong date has passed, only a later line with an earlier date can show that it was wrong."""
    log = job.roots["open"] / ap.RUNS / "health.jsonl"
    whole = log.read_bytes()
    last = max(dt.datetime.fromisoformat(e["time"]) for e in ap.read_lines(log))
    for line in ({"where": "drive", "rel": "x", "sha256": "0", "ok": True}, {"where": "check"}):
        for seconds, state in ((-1, "CHECK OVERDUE"), (0, "SAFE"), (1, "SAFE")):
            log.write_bytes(whole)
            ap.append_lines(log, [{"time": (last + dt.timedelta(seconds=seconds)).isoformat(), **line}])
            job.time = last + dt.timedelta(days=20)
            assert job.archive.job_state(job.vol(), "job1") == state, (line, seconds)
    log.write_bytes(whole)
    for seconds, state in ((-1, "CHECK OVERDUE"), (0, "SAFE")):
        job.time = last + dt.timedelta(seconds=seconds - 1)                 # now() adds a second
        assert job.archive.job_state(job.vol(), "job1") == state, seconds


@pytest.mark.parametrize("step", ["_manifest_add", "_receipt"])             # before and after the lines are written
def test_the_help_for_a_volume_that_every_command_refuses(w, monkeypatch, step):
    """A file is damaged between a cut-off export and its recovery. The steps are those of the script's own text."""
    w.cloud.add_job("open", "job0", {"out/b.csv": b"sound"})
    w.archive.export_job("open", "job0")
    w.cloud.add_job("open", "job1", FILES)
    with monkeypatch.context() as m:
        m.setattr(ap.Archive, step, lambda *a: (_ for _ in ()).throw(OSError("unplugged")))
        if step == "_receipt":                          # the lines are there, and the folder in incoming/ still is too
            m.setattr(ap.shutil, "rmtree", lambda *a, **k: (_ for _ in ()).throw(OSError("unplugged")))
        with pytest.raises(OSError):
            w.archive.export_job("open", "job1")
    w.damage(A)
    for act in (lambda: w.new().check(w.vol()), lambda: w.new().export_job("open", "job0"), lambda: w.new().export_job("open", "job1")):
        with pytest.raises(ap.Refused, match="doesn't have its SHA-256; run the check"):
            act()
    text = " ".join(ap.__doc__.split())
    assert "If every command refuses a volume" in text and "move those that MANIFEST.sha256 doesn't list" in text
    [commit] = (w.vol().root / "incoming").glob("*/commit.json")                                            # 1
    names, aside, listed = json.loads(commit.read_bytes())["entries"], w.tmp / "aside", w.archive.manifest(w.vol())
    aside.mkdir()
    for i, r in enumerate(r for r in names if r not in listed):                                             # 2
        os.chmod(w.vol().root / r, 0o600)
        os.replace(w.vol().root / r, aside / str(i))
    os.replace(commit.parent, aside / "unit")
    rep = w.new().check(w.vol())                                                                            # 3
    assert rep.unrepaired == ([A] if A in listed else [])
    for r in rep.unrepaired:
        os.replace(w.vol().root / r, aside / "listed")
        w.drop_lines(r)
    assert w.new().export_job("open", "job1") == "SAFE" and w.new().check(w.vol()).healthy()


def test_the_date_is_the_oldest_proof(job):
    job.time = ap._day("2027-01-10")
    late(job)
    job.archive.export_all("open")
    assert "job1: SAFE, proven 2026-12-26" in job.lines


def test_a_torn_line_in_the_health_log_asks_for_a_check(job):
    """Cut at every place in its last line: the failed proof of the second copy, after an older good one."""
    p = job.roots["open"] / ap.RUNS / "health.jsonl"
    job.copy.files["open", A] = b"rot"
    job.archive.check(job.vol())
    lines = p.read_bytes().rstrip(b"\n").split(b"\n")
    bad = max(i for i, x in enumerate(lines) if b'"ok": false' in x)
    head = b"".join(x + b"\n" for x in lines[:bad])
    assert job.archive.job_state(job.vol(), "job1") == "ONE_COPY"
    for cut in range(1, len(lines[bad])):
        p.write_bytes(head + lines[bad][:cut])
        assert job.archive.job_state(job.vol(), "job1") == "CHECK OVERDUE", cut
    ap.append_lines(p, [json.loads(lines[bad - 1])])    # the next line doesn't hide it
    assert job.archive.job_state(job.vol(), "job1") == "CHECK OVERDUE"
    job.copy.files["open", A] = FILES["out/a.csv"]
    job.new(copy=False).check(job.vol())                # a check of the drive only doesn't settle it
    assert job.archive.job_state(job.vol(), "job1") == "CHECK OVERDUE"
    assert job.archive.check(job.vol()).healthy() and job.archive.job_state(job.vol(), "job1") == "SAFE"


# ---------------------------------------------------------------- a job that ended without a manifest

def ended(w, tier="open", records=None, job="job1", as_job=None, codes=None):
    """`codes`: by default those of the partners among `records`."""
    bucket = ap.RESULTS[tier]
    w.cloud.add(bucket, f"results/{job}/{RECORD}", b'{"outcome": "cancelled"}')
    w.cloud.add(bucket, f"results/{job}/tasks/0/attempts/x/start.json", b"started")
    if records is not None:
        w.cloud.add(bucket, f"results/{job}/definition.json", json.dumps(
            {"labels": {"job_id": as_job or job}, "inputs": [{"rights_record": r} for r in records]}).encode())
        w.cloud.mark(bucket, job, [r for r in records if str(r).startswith("partner_")] if codes is None else codes)


def test_a_job_that_ended_without_a_manifest_is_exported_as_it_is(w):
    ended(w)
    assert w.archive.status("open") == {"job1": "ARCHIVE_PENDING"} and "REMINDER" not in w.text()
    w.time = ap._day("2026-12-28")
    w.archive.status("open")
    assert "REMINDER: 1 results" in w.text()
    assert w.new(copy=False).export_job("open", "job1") == "ONE_COPY"
    assert w.archive.export_all("open") == 0
    assert "job1: ENDED_WITHOUT_RESULT, never citable, proven 2026-12-28" in w.lines
    assert w.archive.status("open") == {"job1": "ENDED_WITHOUT_RESULT"}
    assert {f"{JOB}/{RECORD}", f"{JOB}/tasks/0/attempts/x/start.json"} < set(w.on_drive())
    assert w.archive.check(w.vol()).healthy()
    w.time = ap._day("2027-03-01")
    assert w.archive.status("open") == {"job1": "CHECK OVERDUE"}
    assert not ap.restore(w.roots["open"], "job1", w.tmp / "clean", ap.Deleted(), w.lines.append)
    assert "job1 has a NO_MANIFEST.json, so it is never citable" in w.lines


def test_an_ended_restricted_job_goes_to_the_volume_of_the_partner_it_read(w):
    w.allow("partner_a_pool")
    ended(w, "restricted", ["partner_a_pool", None])
    ended(w, "restricted", [None, "some_public_set"], job="job2")
    assert w.archive.export_job("restricted", "job1") == w.archive.export_job("restricted", "job2") == "ENDED_WITHOUT_RESULT"
    assert f"{JOB}/{RECORD}" in w.on_drive("partner_a") and f"04_cloud/results/job2/{RECORD}" in w.on_drive("owner_private")


@pytest.mark.parametrize("tier, records, as_job, why", [
    ("restricted", None, None, "nothing shows whose data"), ("open", [None], "job2", "another job"), ("restricted", [None], "job2", "another job"),
    ("restricted", [7], None, "bad rights_record"), ("restricted", [""], None, "bad rights_record"),
    ("restricted", ["partner_a_pool", "partner_b_dives"], None, "2 partners"),
    ("restricted", ["partner_c_lake"], None, "no volume"), ("open", ["partner_a_pool"], None, "an incident")])
def test_an_ended_job_that_cant_be_placed_is_refused(w, tier, records, as_job, why):
    w.allow("partner_a_pool")
    w.allow("partner_b_dives")
    ended(w, tier, records, as_job=as_job)
    with pytest.raises(ap.Refused, match=why):
        w.archive.export_job(tier, "job1")
    assert not any(w.on_drive(g) for g in w.roots)


def own_input(w, tier, how, codes):
    """A job whose inputs are all our own results, so no rights record names a partner (finalize.py, _existing)."""
    if how == "ended":
        ended(w, tier, [None], codes=codes)
    else:
        w.cloud.add_job(tier, "job1", {"r.csv": b"x"}, codes=codes)


@pytest.mark.parametrize("how", ["ended", "finalised"])
def test_the_codes_place_a_job_that_read_only_our_own_results(w, how):
    w.allow("partner_a_pool")
    own_input(w, "restricted", how, ["partner_a_pool"])
    assert w.archive.export_job("restricted", "job1") == ("SAFE" if how == "finalised" else "ENDED_WITHOUT_RESULT")
    assert any(r.startswith(JOB) for r in w.on_drive("partner_a")) and not w.on_drive("owner_private")
    assert not any(r.startswith(JOB) for g, r in w.copy.files if g != "partner_a")
    may, why = w.archive.cleanup("restricted", "job1", 1)
    assert why == {} and len(may) == 3


@pytest.mark.parametrize("how", ["ended", "finalised"])
@pytest.mark.parametrize("tier, codes, why", [
    ("restricted", ["partner_a_pool", "partner_b_dives"], "2 partners"), ("restricted", ["partner_c_lake"], "no volume"),
    ("restricted", ["some_public_set"], "no volume"), ("restricted", ["partner_b_dives"], "archive_copies"),
    ("open", ["partner_a_pool"], "an incident"), ("open", ["some_public_set"], "an incident")])
def test_codes_that_give_no_volume_are_refused(w, how, tier, codes, why):
    w.allow("partner_a_pool")
    w.allow("partner_b_dives", "allowed" if len(codes) == 2 else "not_allowed")
    own_input(w, tier, how, codes)
    with pytest.raises(ap.Refused, match=why):
        w.archive.export_job(tier, "job1")
    assert not any(w.on_drive(g) for g in w.roots)


BAD_CODES = [None, "", "[", "null", "{}", '"partner_a_pool"', "[1]", '[""]', "[null]", '["partner_a_pool", "partner_a_pool"]',
             "partner_a_pool"]


@pytest.mark.parametrize("how", ["ended", "finalised"])
@pytest.mark.parametrize("tier", ["open", "restricted"])
def test_a_definition_that_doesnt_say_whose_data_it_was_is_refused(w, how, tier):
    w.allow("partner_a_pool")
    own_input(w, tier, how, [])
    where = ap.RESULTS[tier], "results/job1/definition.json"
    for bad in BAD_CODES:
        w.cloud.meta[where] = {"other": "[]"} if bad is None else {"registry-codes": bad}
        with pytest.raises(ap.Refused, match="doesn't say whose data"):
            w.archive.export_job(tier, "job1")
        assert not any(w.on_drive(g) for g in w.roots), bad
    w.cloud.meta[where] = {"registry-codes": "[]"}                          # an empty list is an answer
    assert w.archive.export_job(tier, "job1") in ("SAFE", "ENDED_WITHOUT_RESULT")
    assert w.on_drive("open" if tier == "open" else "owner_private")


@pytest.mark.parametrize("how", ["ended", "finalised"])
def test_a_record_that_the_codes_dont_name_is_refused(w, how):
    w.allow("partner_a_pool")
    if how == "ended":
        ended(w, "restricted", ["partner_a_pool"], codes=[])
    else:
        w.cloud.add_job("restricted", "job1", {"r.csv": b"x"}, records=["partner_a_pool"], codes=[])
    with pytest.raises(ap.Refused, match="names partner_a_pool, but"):
        w.archive.export_job("restricted", "job1")


def test_a_finalised_restricted_job_without_a_definition_is_refused(w):
    own_input(w, "restricted", "finalised", [])
    del w.cloud.objects[ap.RESULTS["restricted"], "results/job1/definition.json"]
    with pytest.raises(ap.Refused, match="nothing shows whose data"):
        w.archive.export_job("restricted", "job1")


def test_an_object_that_doesnt_have_the_md5_of_the_listing_isnt_archived(w, monkeypatch):
    """A-103 n: without a manifest, the SHA-256 of what was read counts only if its MD5 is the bucket's."""
    ended(w)
    real = Store.list
    monkeypatch.setattr(Store, "list", lambda self, b, p: [
        dataclasses.replace(o, md5=md5(b"what was written")) if o.name.endswith("start.json") else o for o in real(self, b, p)])
    with pytest.raises(ap.Refused, match="doesn't have the MD5"):
        w.archive.export_job("open", "job1")
    assert not any(r.startswith(JOB) for r in w.on_drive())


def test_the_clean_up_of_an_ended_job(w):
    ended(w)
    w.archive.export_job("open", "job1")
    assert len(w.archive.cleanup("open", "job1", 1)[0]) == 2
    w.cloud.add(BUCKET, "results/running/x", b"")
    with pytest.raises(ap.Refused, match="hasn't ended"):
        w.archive.cleanup("open", "running", 1)


# ---------------------------------------------------------------- check, clean-up, partner, repository

def test_the_newest_manifest_in_the_second_copy_is_proven(job):
    name = next(r for g, r in job.copy.files if r.startswith("_manifests/"))
    assert job.archive.check(job.vol()).healthy()
    job.copy.files["open", name] = b"rot"
    rep = job.archive.check(job.vol())
    assert rep.copy_differs == [name] and not rep.healthy()


@pytest.mark.parametrize("copy", [True, False])
def test_a_volume_that_lists_nothing_isnt_healthy(w, copy):
    assert not w.new(copy).check(w.vol()).healthy() and "lists nothing, so nothing was checked" in w.text()


def test_an_object_without_an_md5_is_deletable_only_once_its_bytes_were_compared(w):
    w.cloud.add_job("open", "job1", FILES, unlisted={"extra": b"one"}, listed_md5=False)
    w.archive.export_job("open", "job1")
    w.cloud.reads.clear()
    may, why = w.archive.cleanup("open", "job1", 1)
    assert len(may) == 5 and why == {} and len({u for _, u in w.cloud.reads}) == 5
    late(w, "extra", b"two", md5=False)
    assert w.archive.cleanup("open", "job1", 1)[1] == {
        f"gs://{BUCKET}/results/job1/extra#1": "the object isn't the one that was archived"}


def test_partner_says_when_there_is_nothing_to_compare_or_the_original_is_gone(w):
    w.allow("partner_a_pool")
    with pytest.raises(ap.Refused, match="nothing was compared"):
        w.archive.confirm_partner("partner_a_pool")
    w.cloud.add(ap.PARTNER_BUCKET, "partner_a_pool/", b"")                  # a folder's placeholder
    with pytest.raises(ap.Refused, match="nothing was compared"):
        w.archive.confirm_partner("partner_a_pool")
    w.cloud.add(ap.PARTNER_BUCKET, "partner_a_pool/dive.bin", b"dive")
    root = w.roots["partner_a"]
    (root / "MANIFEST.sha256").write_text(f"{sha(b'dive')}  ./dive.bin\n{sha(b'dive')}  ./again.bin\n")
    assert w.archive.confirm_partner("partner_a_pool") == ["partner_a_pool/dive.bin"]
    (root / "dive.bin").write_bytes(b"rot!")
    assert w.archive.confirm_partner("partner_a_pool") == ["partner_a_pool/dive.bin"]
    (root / "again.bin").write_bytes(b"dive")
    assert w.archive.confirm_partner("partner_a_pool") == []


def test_repo_names_the_date_of_the_last_commit(w):
    clone = w.tmp / "clone"
    (clone / "proofs").mkdir(parents=True)
    (clone / "proofs/LEDGER.md").write_text("x")
    (clone / "REMEDIATION_PLAN.md").write_text("x")
    env = {**os.environ, "GIT_COMMITTER_DATE": "2026-11-05T12:00:00Z", "GIT_AUTHOR_DATE": "2026-10-01T12:00:00Z"}
    for a in (["init", "-q", "-b", "main"], ["add", "."], ["commit", "-qm", "one"],
              ["update-ref", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run(["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@fake.test", *a], check=True, env=env)
    head = subprocess.run(["git", "-C", str(clone), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout
    assert w.archive.export_repo(clone) == "SAFE"
    assert f"origin/main in this clone ends at {head[:12]}, committed on 2026-11-05." in w.lines[0]


# ---------------------------------------------------------------- restore is complete only with the image

def restored(w, dest, root="open", open_root=None, job="job1"):
    return ap.main(["--registry", str(w.registry), "--private-deletions", str(w.private), "restore", "--job", job,
                    "--root", str(w.roots[root]), "--dest", str(w.tmp / dest),
                    *(["--open-root", str(open_root)] if open_root else [])])


def test_a_restore_without_its_image_isnt_complete(job, capsys):
    assert restored(job, "clean") == 1 and "isn't complete" in capsys.readouterr().out


@pytest.mark.parametrize("part", ["image.oci.tar", "uv.lock"])
@pytest.mark.parametrize("how", ["damaged", "missing", "gone with its line", "another image"])
def test_a_restore_needs_the_whole_image(w, part, how):
    ref, _ = w.image()
    w.cloud.add_job("open", "job1", FILES, image=ref)
    w.archive.export_job("open", "job1")
    assert restored(w, "good") == 0
    rel = f"06_images/sha256-{ref[-64:]}/{part}"
    if how == "damaged":
        w.damage(rel)
    elif how == "another image":                        # whose line agrees with it
        w.drop_lines(rel)
        w.damage(rel, b"other")
        with open(w.roots["open"] / "MANIFEST.sha256", "a") as f:
            f.write(f"{sha(b'other')}  ./{rel}\n")
    else:
        w.lose(rel, line=how != "missing")
    # A lock's hash is known only from its line, so a lock changed together with it can't be noticed.
    assert restored(w, "clean") == (0 if (part, how) == ("uv.lock", "another image") else 1)


def test_the_image_of_a_restricted_job_comes_from_the_open_volume(w):
    ref, _ = w.image()
    w.cloud.add_job("restricted", "job2", FILES, image=ref)
    w.archive.export_job("restricted", "job2")
    assert restored(w, "a", "owner_private", job="job2") == 1
    assert restored(w, "b", "owner_private", w.roots["open"], job="job2") == 0
    assert (w.tmp / "b/image/uv.lock").read_bytes() == b"lock"
    assert restored(w, "c", "owner_private", w.tmp / "nowhere", job="job2") == 2
    assert ap.main(["--registry", str(w.registry), "--private-deletions", str(w.private), "restore", "--job", "job2",
                    "--root", str(w.roots["owner_private"]), "--open-root", str(w.roots["open"]),
                    "--dest", str(w.roots["open"] / "new")]) == 2           # never into the other volume either


def test_a_job_whose_image_has_no_digest_isnt_restored_as_complete(job):
    p = job.on_drive()[f"{JOB}/manifest.json"]
    text = p.read_bytes().replace(b"@sha256:" + b"0" * 64, b":latest")
    m = job.roots["open"] / "MANIFEST.sha256"
    m.write_text(m.read_text().replace(sha(p.read_bytes()), sha(text)))
    job.damage(f"{JOB}/manifest.json", text)
    assert restored(job, "clean") == 2


# ---------------------------------------------------------------- the statistician's findings of 29 Dec 2026

def failed_copies(w, group="open"):
    return [e["rel"] for e in ap.read_lines(w.roots[group] / ap.RUNS / "health.jsonl") if e["where"] == "copy" and not e["ok"]]


@pytest.mark.parametrize("copy", ["missing", "wrong"])
@pytest.mark.parametrize("way", ["the help", "by hand"])
def test_a_repair_that_the_second_copy_cant_make_ends_its_proof(job, copy, way):
    job.damage(A)
    del job.copy.files["open", A]
    if copy == "wrong":
        job.copy.files["open", A] = b"rot too"
    assert job.archive.check(job.vol()).unrepaired == [A] and failed_copies(job) == [A]
    if way == "the help":
        job.lose(A, line=True)
    else:
        job.damage(A, FILES["out/a.csv"])
    if copy == "wrong":                                                     # nothing overwrites it: loud, and never SAFE
        with pytest.raises(ap.Refused, match="second copy don't have"):
            job.archive.export_job("open", "job1")
        assert job.archive.status("open") == {"job1": "ONE_COPY"}
    else:
        assert job.archive.export_job("open", "job1") == "SAFE"
        assert job.copy.files["open", A] == FILES["out/a.csv"] and job.archive.check(job.vol()).healthy()


def test_without_a_second_copy_a_repair_records_nothing_about_it(job):
    job.damage(A)
    assert job.new(copy=False).check(job.vol()).unrepaired == [A] and failed_copies(job) == []


@pytest.mark.parametrize("by", ["sha256", "md5"])
def test_a_repair_records_nothing_about_a_file_deleted_on_request(job, monkeypatch, by):
    """The request arrives after the check has read the requests, or names the file only by its MD5."""
    job.damage(A)
    if by == "md5":
        job.tombstone(by_place=[FILES["out/a.csv"]])
    else:
        real, calls = job.archive.tombstones, []

        def tombstones():
            if calls:
                job.tombstone(FILES["out/a.csv"])
                job.copy.files.pop(("open", A), None)
            calls.append(1)
            return real()
        monkeypatch.setattr(job.archive, "tombstones", tombstones)
    rep = job.archive.check(job.vol())
    assert rep.unrepaired == [] and A in rep.still_present and failed_copies(job) == []


def test_an_unplugged_drive_isnt_a_failed_proof_of_the_copy(job, monkeypatch):
    job.damage(A)
    real = job.copy.fetch
    monkeypatch.setattr(job.copy, "fetch", lambda g, r, d: job.info["open"].update(volume_uuid="other"))
    with pytest.raises(ap.DriveGone):
        job.archive.check(job.vol())
    monkeypatch.setattr(job.copy, "fetch", real)
    assert failed_copies(job) == []


@pytest.mark.parametrize("defined, why", [(["partner_a_pool"], "names partner_a_pool, but"), ([7], "bad rights_record"), ([None], None)])
def test_a_finished_jobs_definition_must_agree_with_its_codes(w, defined, why):
    w.allow("partner_a_pool")
    w.cloud.add_job("restricted", "job1", {"r.csv": b"x"}, codes=[], defined=defined)
    if why is None:
        assert w.archive.export_job("restricted", "job1") == "SAFE" and w.on_drive("owner_private")
        return
    with pytest.raises(ap.Refused, match=why):
        w.archive.export_job("restricted", "job1")
    with pytest.raises(ap.Refused, match=why):
        w.archive.cleanup("restricted", "job1", 1)
    assert not any(w.on_drive(g) for g in w.roots)


def corrected(w):
    """A job exported with codes that named nobody, which then get the partner."""
    w.allow("partner_a_pool")
    w.cloud.add_job("restricted", "job1", {"r.csv": b"x"}, codes=[])
    assert w.archive.export_job("restricted", "job1") == "SAFE" and "MORE THAN ONE" not in w.text()
    w.cloud.mark(ap.RESULTS["restricted"], "job1", ["partner_a_pool"])


TWO = "job1: ON MORE THAN ONE VOLUME: owner_private, partner_a."


def test_a_job_on_two_volumes_is_named_by_every_command(w):
    corrected(w)
    before = {g: sorted(w.on_drive(g)) for g in w.roots}
    assert w.archive.export_job("restricted", "job1") == "SAFE" and w.text().count(TWO) == 1
    assert sorted(w.on_drive("owner_private")) == before["owner_private"] and w.on_drive("partner_a")   # nothing is moved
    w.lines.clear()
    assert w.archive.status("restricted") == {"job1": "SAFE"} and w.text().count(TWO) == 1
    for g in ("owner_private", "partner_a"):
        rep = w.archive.check(w.vol(g))
        assert len(rep.elsewhere) == 1 and rep.elsewhere[0].startswith(TWO) and not rep.healthy()
        rep.elsewhere = []
        assert rep.healthy()
    w.lines.clear()
    w.cloud.add_job("open", "job1", FILES)                                  # the open volume isn't one of them
    assert w.archive.export_job("open", "job1") == "SAFE" and w.archive.check(w.vol()).healthy() and w.text() == ""
    w.archive.status("restricted")
    assert w.text().count(TWO) == 1                                         # a job of that name in the open tier is another job


def test_a_job_on_two_volumes_is_as_good_as_the_worse_one(w):
    corrected(w)
    w.archive.export_job("restricted", "job1")
    for g in ("owner_private", "partner_a"):
        w.lose(f"{JOB}/r.csv", g)
        assert w.archive.status("restricted") == {"job1": "ONE_COPY"}
        (w.roots[g] / JOB / "r.csv").write_bytes(b"x")


def test_a_volume_that_isnt_attached_is_named_from_the_receipt(w):
    w.allow("partner_a_pool")
    w.cloud.add_job("restricted", "job1", {"r.csv": b"x"}, codes=["partner_a_pool"])
    assert w.archive.export_job("restricted", "job1") == "SAFE"
    w.cloud.mark(ap.RESULTS["restricted"], "job1", [])
    os.rename(w.roots["partner_a"], w.tmp / "unplugged")
    w.info["partner_a"]["volume_uuid"] = "none"
    assert w.archive.export_job("restricted", "job1") == "SAFE" and w.text().count(TWO) == 1
    w.lines.clear()
    assert w.archive.status("restricted") == {"job1": "SAFE"} and w.text().count(TWO) == 1
    assert w.archive.check(w.vol("owner_private")).elsewhere == []          # the check reads no receipts: a known limit


def test_a_definition_doesnt_hide_the_manifests_records(w):
    w.allow("partner_a_pool")
    w.cloud.add_job("restricted", "job1", {"r.csv": b"x"}, records=["partner_a_pool"], codes=[], defined=[])
    with pytest.raises(ap.Refused, match="names partner_a_pool, but"):
        w.archive.export_job("restricted", "job1")


def test_a_line_on_the_other_volume_counts_without_its_file(w):
    corrected(w)
    for r in w.on_drive("owner_private"):
        if r.startswith(JOB):
            w.lose(r, "owner_private")
    w.archive.export_job("restricted", "job1")
    assert TWO in w.text()


def test_the_check_names_a_job_whose_lines_are_gone_here(w):
    corrected(w)
    w.archive.export_job("restricted", "job1")
    (w.roots["owner_private"] / "MANIFEST.sha256").write_text("")
    assert len(w.archive.check(w.vol("owner_private")).elsewhere) == 1


def test_files_without_a_line_on_the_other_volume_count_too(w):
    corrected(w)
    (w.roots["owner_private"] / "MANIFEST.sha256").write_text("")
    w.archive.export_job("restricted", "job1")
    assert TWO in w.text()
    for r, p in w.on_drive("owner_private").items():
        if r.startswith(JOB):
            os.chmod(p, 0o600)
            p.unlink()
    (w.roots["owner_private"] / JOB / ".DS_Store").write_bytes(b"")
    (w.roots["owner_private"] / JOB / "out").mkdir()
    w.lines.clear()
    w.archive.export_job("restricted", "job1")                              # a person took it away: only folders are left
    assert "MORE THAN ONE" not in w.text() and w.archive.check(w.vol("partner_a")).elsewhere == []


# ---------------------------------------------------------------- random histories

@pytest.mark.parametrize("seed", range(8))
def test_random_histories(tmp_path, seed):
    """Five histories each. The platform log says how many more were run on the PC, and with which seeds."""
    said, wrong = histories.run(tmp_path, seed, 5)
    assert not wrong, wrong[0]
    said, wrong = histories.run_places(tmp_path, seed, 25)
    assert wrong == [] and said
