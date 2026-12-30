"""Export: P-0.14 (a), (a2), (a3), (b), (d), (f) and the parts of plan 2d they rest on."""
import hashlib
import json
import os
import plistlib
import subprocess

import pytest
from conftest import FILES, JOB, OPEN_SA, RESTRICTED_SA, UUIDS, ap, sha


# ---------------------------------------------------------------- (a) every file, with its hash, by the right account

def test_every_file_of_a_job_is_on_the_drive_with_its_hash(job):
    man = ap.parse_manifest((job.roots["open"] / "MANIFEST.sha256").read_text())
    for rel, data in FILES.items():
        assert (job.roots["open"] / JOB / rel).read_bytes() == data
        assert man[f"{JOB}/{rel}"] == sha(data)
    assert set(job.on_drive()) == set(man) | {"MANIFEST.sha256"}
    assert f"{JOB}/manifest.json" in man


def test_files_are_read_only_and_incoming_is_empty(job):
    assert not os.access(job.roots["open"] / JOB / "out/a.csv", os.W_OK)
    assert [p.name for p in (job.roots["open"] / "incoming").iterdir()] == [".lock"]


def test_the_existing_manifest_is_kept(w):
    p = w.roots["open"] / "MANIFEST.sha256"
    line = f"{sha(b'old')}  ./01_raw_logs/old.bin"
    p.write_text(line)                                  # no newline at its end
    w.cloud.add_job("open", "job1", FILES)
    w.archive.export_job("open", "job1")
    assert p.read_text().split("\n")[0] == line
    assert len(ap.parse_manifest(p.read_text())) == 5


def test_a_job_without_a_manifest_isnt_exported(w):
    w.cloud.add("strathe-results", "results/job1/out/a.csv", b"x")
    assert w.archive.export_job("open", "job1") == "NOT_FINAL"
    assert w.on_drive() == {}


def test_an_object_that_doesnt_match_the_job_manifest_is_refused(w):
    w.cloud.add_job("open", "job1", FILES)
    w.cloud.add("strathe-results", "results/job1/out/b.csv", b"other")
    with pytest.raises(ap.Refused, match="expected SHA-256"):
        w.archive.export_job("open", "job1")
    assert not (w.roots["open"] / "04_cloud/results").exists()
    assert "MANIFEST.sha256" not in w.on_drive()


def test_the_comparison_reads_the_disk_not_what_was_sent(w, monkeypatch):
    """A disk that stores something else than it was given."""
    real = ap.flush_to_disk

    def bad_disk(f):
        real(f)
        if f.name.endswith("partial"):
            with open(f.name, "r+b") as g:
                g.write(b"?")
    monkeypatch.setattr(ap, "flush_to_disk", bad_disk)
    w.cloud.add_job("open", "job1", FILES)
    with pytest.raises(ap.Refused, match="on the disk"):
        w.archive.export_job("open", "job1")


def test_a_file_missing_from_the_bucket_is_refused(w):
    w.cloud.add_job("open", "job1", FILES)
    del w.cloud.objects["strathe-results", "results/job1/out/a.csv"]
    with pytest.raises(ap.Refused, match="aren't in the bucket"):
        w.archive.export_job("open", "job1")


def test_an_object_the_manifest_doesnt_list_is_archived_and_reported(w):
    w.cloud.add_job("open", "job1", FILES, unlisted={"tasks/0/COMPLETE.json": b"{}"})
    assert w.archive.export_job("open", "job1") == "SAFE"
    assert (w.roots["open"] / JOB / "tasks/0/COMPLETE.json").read_bytes() == b"{}"
    assert "1 objects aren't in its manifest" in w.text()
    assert [u for _, u in w.cloud.reads].count("gs://strathe-results/results/job1/tasks/0/COMPLETE.json") == 2


def test_each_tier_is_read_by_its_own_account_onto_its_own_volume(w):
    w.allow("partner_a_pool")
    w.cloud.add_job("open", "job1", FILES)
    w.cloud.add_job("restricted", "job2", {"r.csv": b"partner result"}, records=["partner_a_pool", "some_public_set"])
    w.cloud.add_job("restricted", "job3", {"s.csv": b"from sealed data"}, records=["own_sealed"])
    w.cloud.add("strathe-sealed", "set1.age", b"ciphertext")
    for tier, j in (("open", "job1"), ("restricted", "job2"), ("restricted", "job3")):
        assert w.archive.export_job(tier, j) == "SAFE"
    w.archive.export_folder("restricted", ap.SEALED_BUCKET, "", "owner_private", "07_sealed")
    assert "04_cloud/results/job2/r.csv" in w.on_drive("partner_a")
    assert "04_cloud/results/job3/s.csv" in w.on_drive("owner_private")
    assert "07_sealed/set1.age" in w.on_drive("owner_private")
    assert not any("job2" in r or "job3" in r for r in w.on_drive("open"))
    assert {a for a, u in w.cloud.reads if u.startswith("gs://strathe-results/")} == {OPEN_SA}
    assert {a for a, u in w.cloud.reads if not u.startswith("gs://strathe-results/")} == {RESTRICTED_SA}


def test_restricted_names_stay_off_the_open_volume(w):
    w.allow("partner_a_pool")
    w.cloud.add_job("restricted", "job2", {"r.csv": b"partner result"}, records=["partner_a_pool"])
    w.archive.export_job("restricted", "job2")
    assert not any(p.is_file() for p in w.roots["open"].rglob("*"))
    assert ("strathe-results-restricted", "ledger/archive/job2/CCCC-3.json") in w.cloud.objects
    assert not any(b == "strathe-results" for b, _ in w.cloud.objects)


# ---------------------------------------------------------------- permission and placement (a2, our side of it)

@pytest.mark.parametrize("value", [None, "not_allowed", "unknown", "'yes'"])
def test_partner_data_need_a_record_that_allows_archive_copies(w, value):
    if value:
        w.allow("partner_a_pool", value)
    w.cloud.add_job("restricted", "job2", {"r.csv": b"x"}, records=["partner_a_pool"])
    w.cloud.add("strathe-data-partner", "partner_a_pool/dive.bin", b"dive")
    with pytest.raises(ap.Refused, match="archive_copies"):
        w.archive.export_job("restricted", "job2")
    with pytest.raises(ap.Refused, match="archive_copies"):
        w.archive.confirm_partner("partner_a_pool")
    assert not any("dive" in u or "r.csv" in u for _, u in w.cloud.reads)


def test_rights_records_of_both_kinds(w):
    p = w.registry / "sources" / "src.yaml"
    p.write_text("kind: source\nsource_id: src\npermissions:\n  archive_copies: allowed\n")
    assert ap.archive_allowed(w.registry, "src")
    p.write_text("kind: source\nsource_id: other\npermissions:\n  archive_copies: allowed\n")
    assert not ap.archive_allowed(w.registry, "src")
    assert not ap.archive_allowed(w.registry, "../sources/src")


def test_two_partners_in_one_job_are_refused(w):
    w.allow("partner_a_pool")
    w.allow("partner_b_dives")
    w.cloud.add_job("restricted", "job2", {"r.csv": b"x"}, records=["partner_a_pool", "partner_b_dives"])
    with pytest.raises(ap.Refused, match="2 partners"):
        w.archive.export_job("restricted", "job2")


def test_all_records_of_one_partner_share_its_volume(w):
    for r in ("partner_a_pool", "partner_a_flights"):
        w.allow(r)
    w.cloud.add_job("restricted", "job2", {"r.csv": b"x"}, records=["partner_a_pool", "partner_a_flights"])
    assert w.archive.export_job("restricted", "job2") == "SAFE"
    assert "04_cloud/results/job2/r.csv" in w.on_drive("partner_a")
    w.allow("partner_a_flights", "not_allowed")         # each record needs its own permission
    w.cloud.add_job("restricted", "job3", {"r.csv": b"y"}, records=["partner_a_pool", "partner_a_flights"])
    with pytest.raises(ap.Refused, match="partner_a_flights doesn't say"):
        w.archive.export_job("restricted", "job3")


def test_a_partner_record_missing_from_the_config_is_refused(w):
    w.cloud.add_job("restricted", "job2", {"r.csv": b"x"}, records=["partner_c_lake"])
    with pytest.raises(ap.Refused, match="no volume in the config"):
        w.archive.export_job("restricted", "job2")
    w.cloud.add_job("open", "job1", FILES, records=["partner_c_lake"])
    with pytest.raises(ap.Refused, match="incident"):
        w.archive.export_job("open", "job1")


def test_partner_data_in_the_open_bucket_is_an_incident(w):
    w.allow("partner_a_pool")
    w.cloud.add_job("open", "job1", FILES, records=["partner_a_pool"])
    with pytest.raises(ap.Refused, match="incident"):
        w.archive.export_job("open", "job1")
    assert w.on_drive() == {}


def test_partner_originals_are_compared_not_copied(w):
    w.allow("partner_a_pool")
    original = w.roots["partner_a"] / "01_raw_logs/dive.bin"
    original.parent.mkdir()
    original.write_bytes(b"dive")
    (w.roots["partner_a"] / "MANIFEST.sha256").write_text(f"{sha(b'dive')}  ./01_raw_logs/dive.bin\n")
    w.cloud.add("strathe-data-partner", "partner_a_pool/renamed.bin", b"dive")
    assert w.archive.confirm_partner("partner_a_pool") == []
    w.cloud.add("strathe-data-partner", "partner_a_pool/changed.bin", b"divf")
    assert w.archive.confirm_partner("partner_a_pool") == ["partner_a_pool/changed.bin"]
    assert set(w.on_drive("partner_a")) == {"MANIFEST.sha256", "01_raw_logs/dive.bin"}


# ---------------------------------------------------------------- (b) interruptions

def test_unplugging_in_the_middle_leaves_nothing_that_looks_complete_and_resumes(w):
    w.cloud.add_job("open", "job1", FILES)
    w.cloud.break_after = 9                             # in out/b.csv, after manifest.json, the log and out/a.csv
    with pytest.raises(OSError):
        w.archive.export_job("open", "job1")
    assert not (w.roots["open"] / "04_cloud/results").exists()
    assert not (w.roots["open"] / "MANIFEST.sha256").exists()
    assert not any(b == "strathe-results" and n.startswith("ledger/") for b, n in w.cloud.objects)
    left = {r.split("/ready/")[1]: p.read_bytes() for r, p in w.on_drive().items() if "/ready/" in r}
    del left["manifest.json"]
    assert left == {r: FILES[r] for r in ("logs/run.jsonl", "out/a.csv")}                  # finished ones are whole
    assert "incoming/job-job1/partial" in w.on_drive()

    w.cloud.break_after, w.cloud.reads = None, []
    assert w.new().export_job("open", "job1") == "SAFE"
    assert "gs://strathe-results/results/job1/out/a.csv" not in [u for _, u in w.cloud.reads]       # not downloaded again
    assert {r: (w.roots["open"] / JOB / r).read_bytes() for r in FILES} == FILES


def test_a_file_damaged_while_waiting_in_incoming_is_fetched_again(w):
    w.cloud.add_job("open", "job1", FILES)
    w.cloud.break_after = 9
    with pytest.raises(OSError):
        w.archive.export_job("open", "job1")
    w.damage("incoming/job-job1/ready/out/a.csv", b"rot")
    w.cloud.break_after = None
    assert w.new().export_job("open", "job1") == "SAFE"
    assert (w.roots["open"] / JOB / "out/a.csv").read_bytes() == FILES["out/a.csv"]


@pytest.mark.parametrize("step", ["_verify", "_manifest_add", "_receipt", "_second_copy"])
def test_a_crash_at_any_later_step_is_finished_by_the_next_run(w, monkeypatch, step):
    w.cloud.add_job("open", "job1", FILES)
    with monkeypatch.context() as m:
        m.setattr(ap.Archive, step, lambda *a, **k: (_ for _ in ()).throw(OSError("unplugged")))
        with pytest.raises(OSError):
            w.archive.export_job("open", "job1")
    assert w.new().export_job("open", "job1") == "SAFE"
    man = ap.parse_manifest((w.roots["open"] / "MANIFEST.sha256").read_text())
    assert len(man) == 4 and not (w.roots["open"] / "incoming/job-job1").exists()


def test_a_crash_in_the_middle_of_moving_loose_files_is_finished(w, monkeypatch):
    for i in range(3):
        w.cloud.add("strathe-results", f"results/ci/{i}.json", b"%d" % i)
    real, n = os.rename, []

    def rename(a, b):
        n.append(1)
        if len(n) == 2:
            raise OSError("unplugged")
        real(a, b)
    with monkeypatch.context() as m:
        m.setattr(ap.os, "rename", rename)
        with pytest.raises(OSError):
            w.archive.export_folder("open", "strathe-results", "results/ci/", "open", "04_cloud/ci")
    w.new().export_folder("open", "strathe-results", "results/ci/", "open", "04_cloud/ci")
    assert {f"04_cloud/ci/{i}.json" for i in range(3)} | {"MANIFEST.sha256"} == set(w.on_drive())


def test_exporting_twice_changes_nothing(job):
    before = {r: p.read_bytes() for r, p in job.on_drive().items()}
    job.cloud.reads.clear()
    assert job.archive.export_job("open", "job1") == "SAFE"
    assert {r: p.read_bytes() for r, p in job.on_drive().items()} == before
    assert {u for _, u in job.cloud.reads} == {"gs://strathe-results/results/job1/manifest.json",
                                               "gs://strathe-results/ledger/archive/job1/AAAA-1.json"}


def test_two_runs_cant_use_one_volume(w):
    with w.archive.lock(w.vol()):
        with pytest.raises(ap.Refused, match="another run"):
            with w.new().lock(w.vol()):
                pass
    with w.archive.lock(w.vol()):
        pass


def test_one_bad_job_doesnt_stop_the_others_but_a_missing_drive_does(w, monkeypatch):
    w.cloud.add_job("open", "bad", FILES)
    w.cloud.add("strathe-results", "results/bad/out/a.csv", b"other")
    w.cloud.add_job("open", "good", FILES)
    w.cloud.add("strathe-results", "results/ci/abc/report.json", b"{}")
    assert w.archive.export_all("open") == 1
    assert "good: SAFE, proven 2026-12-26" in w.lines and "bad: ARCHIVE_PENDING" in w.text()
    tried = []

    def gone(self, tier, j, reader):                    # the drive goes while the first job is copied
        tried.append(j)
        raise ap.DriveGone("not attached")
    monkeypatch.setattr(ap.Archive, "export_job", gone)
    with pytest.raises(ap.DriveGone):
        w.archive.export_all("open")
    assert tried == ["bad"]


# ---------------------------------------------------------------- the layout of the results buckets (plan 2c)

def test_the_plans_layout_end_to_end(job):
    """Jobs at results/<job_id>/, T1 reports at results/ci/, the ledger at ledger/. The drive's own layout is another."""
    job.cloud.add("strathe-results", "results/ci/abc/build1/junit.xml", b"<x/>")
    job.cloud.add("strathe-results", "ledger/spend/job1.json", b"{}")
    assert job.archive.export_all("open") == 0 and job.archive.weekly() == 0
    assert job.archive.status("open") == {"job1": "SAFE"} and "NOT ARCHIVED" not in job.text()
    assert {"04_cloud/ci: SAFE, proven 2026-12-26", "04_cloud/ledger: SAFE, proven 2026-12-26"} <= set(job.lines)
    assert set(job.on_drive()) == {"MANIFEST.sha256", "04_cloud/ci/abc/build1/junit.xml", "04_cloud/ledger/spend/job1.json",
                                   "04_cloud/ledger/archive/job1/AAAA-1.json", "04_cloud/results/job1/manifest.json",
                                   *(f"04_cloud/results/job1/{r}" for r in FILES)}


@pytest.mark.parametrize("name, shown", [
    ("job2/manifest.json", "job2/"), ("ci/abc/junit.xml", "ci/"), ("loose.json", "loose.json"),
    ("results/loose.json", "results/loose.json"), ("results/a b/manifest.json", "results/a b/"),
    ("results/ledger/archive/x.json", "results/ledger/"), ("results/results/job2/manifest.json", "results/results/")])
def test_whatever_is_at_an_unknown_place_is_reported(job, name, shown):
    job.cloud.add("strathe-results", "results/ci/x", b"1")
    assert job.archive.weekly() == job.archive.export_all("open") == job.archive.export_all("open", "job1") == 0
    job.cloud.add("strathe-results", name, b"{}")
    for run in (lambda: job.archive.export_all("open"), job.archive.weekly, lambda: job.archive.export_all("open", "job1")):
        job.lines.clear()
        assert run() == 1 and f"NOT ARCHIVED: gs://strathe-results/{shown} isn't at a place" in job.text()
    job.lines.clear()
    assert job.archive.status("open") == {"job1": "SAFE"} and f"gs://strathe-results/{shown} " in job.text()


def test_the_restricted_bucket_holds_only_jobs_and_receipts(w):
    w.cloud.add("strathe-results-restricted", "results/", b"")
    assert w.archive.export_all("restricted") == 0                              # no job yet: nothing is wrong
    w.cloud.add_job("restricted", "job2", FILES)
    assert w.archive.export_all("restricted") == 0                              # its receipt is at ledger/archive/
    for n, name in enumerate(("results/ci/x.xml", "ledger/spend/job2.json"), 1):  # no weekly export reads this bucket
        w.cloud.add("strathe-results-restricted", name, b"{}")
        assert w.archive.export_all("restricted") == n
    assert "strathe-results-restricted/results/ci/ " in w.text() and "strathe-results-restricted/ledger/spend/ " in w.text()


def test_an_empty_weekly_source_is_never_safe(w):
    assert w.archive.weekly() == 2
    assert "SAFE" not in w.text() and "04_cloud/ci: EMPTY. Nothing is at gs://strathe-results/results/ci/" in w.lines
    w.cloud.add("strathe-results", "results/ci/", b"")                          # a folder's placeholder isn't a report
    w.cloud.add("strathe-results", "ledger/spend/job1.json", b"{}")
    assert w.archive.weekly() == 1 and "04_cloud/ledger: SAFE, proven 2026-12-26" in w.lines
    w.cloud.add("strathe-results", "results/ci/a.xml", b"1")
    assert w.archive.weekly() == 0
    del w.cloud.objects["strathe-results", "results/ci/a.xml"]
    w.lines.clear()
    assert w.archive.weekly() == 1 and "ci: SAFE" not in w.text()       # even with last week's on the drive
    assert w.archive.export_folder("restricted", ap.SEALED_BUCKET, "", "owner_private", "07_sealed") == "EMPTY"


def test_the_config_can_add_a_weekly_source_but_not_drop_one(w):
    billing = {"bucket": "strathe-results", "prefix": "exports/billing/", "dest": "04_cloud/billing"}
    for name in ("results/ci/a.xml", "ledger/spend/a.json", "exports/billing/dec.csv"):
        w.cloud.add("strathe-results", name, b"1")
    assert w.archive.weekly() == 1 and "NOT ARCHIVED: gs://strathe-results/exports/ " in w.text()       # nothing reads it yet
    default = w.cfg.weekly
    w.cfg = ap.load_config(json.dumps({**w.raw, "weekly": [billing, default[0]]}))
    assert w.cfg.weekly == [*default, billing]                                  # and one given twice is exported once
    w.lines.clear()
    assert w.new().weekly() == 0
    assert w.lines == [f"04_cloud/{x}: SAFE, proven 2026-12-26" for x in ("ci", "ledger", "billing")]
    w.cloud.add("strathe-results", "exports/other/x", b"1")                     # beside it, and read by nothing
    w.cloud.add("strathe-results", "exports/loose", b"1")
    w.lines.clear()
    assert w.new().weekly() == 2
    assert "strathe-results/exports/other/ " in w.text() and "strathe-results/exports/loose " in w.text()


def test_a_source_in_another_bucket_doesnt_make_a_place_known(w):
    w.cfg = ap.load_config(json.dumps({**w.raw, "weekly": [
        {"bucket": "strathe-data-open", "prefix": "billing/", "dest": "04_cloud/billing"}]}))
    w.cloud.add("strathe-results", "billing/dec.csv", b"1")
    assert w.new().export_all("open") == 1 and "NOT ARCHIVED: gs://strathe-results/billing/ " in w.text()


def test_a_weekly_source_deleted_on_request_isnt_safe_either(w):
    w.cloud.add("strathe-results", "results/ci/a.xml", b"gone")
    w.tombstone(b"gone")
    assert w.archive.export_folder("open", "strathe-results", "results/ci/", "open", "04_cloud/ci") == "DELETED"


def test_no_jobs_is_said_aloud(w):
    assert w.archive.export_all("open") == 0 and w.lines == ["no jobs at gs://strathe-results/results/"]
    assert w.archive.export_all("open", "job9") == 1 and "there is nothing at gs://strathe-results/results/job9/" in w.text()
    w.cloud.add("strathe-results", "results/running/x", b"")
    assert w.archive.status("open") == {}
    assert w.lines[-1] == "0 finalised jobs at gs://strathe-results/results/, and 1 without a manifest.json"


@pytest.mark.parametrize("name", ["ci", "ledger", "results"])
def test_a_folder_of_the_plan_is_never_a_job(w, name):
    w.cloud.add_job("open", name, FILES)
    with pytest.raises(ap.Refused, match="isn't a job ID"):
        w.archive.export_job("open", name)


def test_the_commands_exit_codes(w, monkeypatch):
    p = w.tmp / "config.json"
    p.write_text(json.dumps(w.raw))
    monkeypatch.setattr(ap, "Archive", lambda *a, **k: w.archive)

    def code(*cmd):
        return ap.main(["--config", str(p), "--registry", str(w.registry), "--no-second-copy", *cmd])
    assert code("weekly") == code("sealed") == 1 and code("export") == 0
    w.cloud.add("strathe-results", "results/ci/a.xml", b"1")
    w.cloud.add("strathe-results", "ledger/spend/a.json", b"1")
    w.cloud.add("strathe-sealed", "set1.age", b"1")
    assert code("weekly") == code("sealed") == 0
    w.cloud.add("strathe-results", "job1/manifest.json", b"{}")
    assert code("weekly") == code("export") == 1


# ---------------------------------------------------------------- (d) the drive

@pytest.mark.parametrize("change, why", [
    ({"volume_uuid": "ZZZZ-9"}, "volume ID"), ({"encrypted": False}, "encrypted"), ({"ownership": False}, "ownership"),
    ({"writable": False}, "read-only"), ({"free": 100}, "free")])
def test_a_wrong_full_or_unencrypted_drive_is_refused(w, change, why):
    w.info["open"].update(change)
    w.cloud.add_job("open", "job1", FILES)
    with pytest.raises(ap.Refused, match=why):
        w.archive.export_job("open", "job1")
    assert not any("/ready/" in r or "results" in r for r in w.on_drive())


def test_room_for_the_job_plus_ten_percent(w):
    w.cloud.add_job("open", "job1", FILES)
    size = sum(len(d) for (_, n), (d, _, _) in w.cloud.objects.items())
    w.info["open"]["free"] = size * 11 // 10            # rounded down: a byte short
    assert size * 11 % 10
    with pytest.raises(ap.Refused, match="plus 10%"):
        w.archive.export_job("open", "job1")
    w.info["open"]["free"] += 1
    assert w.new(copy=False).export_job("open", "job1") == "ONE_COPY"


def test_a_drive_swapped_during_the_copy_is_noticed_before_anything_moves(w, monkeypatch):
    w.cloud.add_job("open", "job1", FILES)
    real = ap.find_secret

    def swap(p):
        w.info["open"]["volume_uuid"] = "ZZZZ-9"
        return real(p)
    monkeypatch.setattr(ap, "find_secret", swap)
    with pytest.raises(ap.DriveGone):
        w.archive.export_job("open", "job1")
    assert not (w.roots["open"] / "04_cloud/results").exists()


GOOD = {"VolumeUUID": "U", "Encryption": True, "EncryptionThisVolumeProper": True, "CryptoMigrationOn": False,
        "GlobalPermissionsEnabled": True, "WritableVolume": True}


def test_what_diskutil_says_is_read_strictly():
    def info(**kw):
        d = {k: v for k, v in {**GOOD, **kw}.items() if v is not None}
        return ap.drive_from_plist(plistlib.dumps(d), 5)
    assert info() == ap.DriveInfo("U", True, True, True, 5)
    for key in ("Encryption", "EncryptionThisVolumeProper"):
        assert not info(**{key: False}).encrypted and not info(**{key: None}).encrypted
    assert not info(CryptoMigrationOn=True).encrypted
    assert not info(GlobalPermissionsEnabled=None).ownership
    assert not info(WritableVolume=None).writable


# ---------------------------------------------------------------- names, secrets, receipts, folders

@pytest.mark.parametrize("name", ["../x", "a/../../x", "/x", "a//b", "a\\b", "C:x", "a\nb", ""])
def test_a_name_that_could_leave_its_folder_is_refused(name):
    with pytest.raises(ap.Refused):
        ap.safe_rel(name)


def test_an_escaping_object_name_stops_the_job(w):
    w.cloud.add_job("open", "job1", FILES, unlisted={"../../evil": b"x"})
    with pytest.raises(ap.Refused, match="can't be a file"):
        w.archive.export_job("open", "job1")


@pytest.mark.parametrize("a, b", [("Out.csv", "out.csv"), ("caf\u00e9", "cafe\u0301")])
def test_names_the_drive_cant_tell_apart_are_refused(w, a, b):
    w.cloud.add_job("open", "job1", {a: b"1", b: b"2"})
    with pytest.raises(ap.Refused, match="letter case"):
        w.archive.export_job("open", "job1")


SECRETS = ["-----BEGIN RSA PRIV" + "ATE KEY-----", "-----BEGIN PRIV" + "ATE KEY-----", "ya" + "29." + "a" * 40,
           "gh" + "p_" + "a" * 36, "github_" + "pat_" + "a" * 70, "AI" + "za" + "b" * 35, "AK" + "IA" + "B" * 16,
           "AGE-SECRET" + "-KEY-1" + "Q" * 58, "xox" + "b-" + "1" * 24, '"private_key_id": "' + "a" * 40,
           '"refresh_token": "1/' + "/" + "a" * 40]


@pytest.mark.parametrize("text", SECRETS)
def test_a_secret_never_reaches_the_drive(w, text):
    w.cloud.add_job("open", "job1", {"log.txt": b"x" * 100 + text.encode() + b"\n"})
    with pytest.raises(ap.Refused, match="holds a secret") as e:
        w.archive.export_job("open", "job1")
    assert text not in str(e.value)
    assert not any(text.encode() in p.read_bytes() for p in w.on_drive().values())


def test_a_secret_across_two_blocks_is_found(tmp_path):
    p = tmp_path / "f"
    p.write_bytes(b"x" * (ap.CHUNK - 10) + SECRETS[0].encode())
    assert ap.find_secret(p) == "private key"


def test_the_scan_lists_files_not_secrets(w):
    (w.roots["open"] / "notes.txt").write_text(SECRETS[2])
    (w.roots["open"] / "id_rsa").write_text("x")
    (w.roots["open"] / "fine.txt").write_text("monkey = 3; token count 12")
    assert ap.scan(w.vol()) == ["id_rsa: a file named like a credential", "notes.txt: Google access token"]


def test_the_receipt(job):
    r = json.loads(job.cloud.objects["strathe-results", "ledger/archive/job1/AAAA-1.json"][0])
    assert r["job_id"] == "job1" and r["volume_uuid"] == "AAAA-1" and r["time"].startswith("2026-12-26")
    assert {k: v for k, v in r["files"].items() if k != "manifest.json"} == {k: sha(v) for k, v in FILES.items()}


def test_a_receipt_with_other_hashes_is_an_incident(w):
    w.cloud.add_job("open", "job1", FILES)
    w.cloud.add("strathe-results", "ledger/archive/job1/AAAA-1.json", json.dumps(
        {"files": {"out/a.csv": sha(b"other")}}).encode())
    with pytest.raises(ap.Refused, match="incident"):
        w.archive.export_job("open", "job1")


def test_a_growing_folder_fetches_only_what_is_new_and_keeps_old_versions(w):
    def weekly():
        w.cloud.reads.clear()
        assert w.archive.export_folder("open", "strathe-results", "results/ci/", "open", "04_cloud/ci") == "SAFE"
        return {u.rsplit("/", 1)[1] for _, u in w.cloud.reads}
    w.cloud.add("strathe-results", "results/ci/a.json", b"1")
    assert weekly() == {"a.json"}
    w.cloud.add("strathe-results", "results/ci/b.json", b"2")
    assert weekly() == {"b.json"}
    w.cloud.add("strathe-results", "results/ci/a.json", b"changed")
    w.cloud.add("strathe-results", "results/ci/b.json", b"2", md5=False)        # no MD5 to compare: read, and found the same
    weekly()
    weekly()
    ci = {r: p.read_bytes() for r, p in w.on_drive().items() if "/ci/" in r}
    assert ci == {"04_cloud/ci/a.json": b"1", "04_cloud/ci/b.json": b"2",
                  f"04_cloud/ci/a.json.{sha(b'changed')[:12]}": b"changed"}


def test_the_repository_bundle(w, tmp_path):
    clone = tmp_path / "clone"

    def git(*a):
        subprocess.run(["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@fake.test", *a], check=True,
                       capture_output=True)
    (clone / "proofs").mkdir(parents=True)
    git("init", "-q", "-b", "main")
    (clone / "proofs/LEDGER.md").write_bytes(b"ledger\n")
    (clone / "REMEDIATION_PLAN.md").write_bytes(b"plan\n")
    git("add", ".")
    git("commit", "-qm", "one")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("tag", "v1")
    (clone / "proofs/LEDGER.md").write_bytes(b"local edit\n")
    git("stash")
    assert w.archive.export_repo(clone) == "SAFE"
    files = {r.rsplit("/", 1)[-1]: p for r, p in w.on_drive().items()}
    assert files["LEDGER.md"].read_bytes() == b"ledger\n" and files["REMEDIATION_PLAN.md"].read_bytes() == b"plan\n"
    heads = subprocess.run(["git", "bundle", "list-heads", str(files["strathe.bundle"])], cwd=clone, text=True,
                           capture_output=True, check=True).stdout
    assert all(x in heads for x in ("refs/heads/main", "refs/tags/v1", "refs/remotes/origin/main"))
    assert "stash" not in heads


# ---------------------------------------------------------------- (a3) the read log

def google(account, uri, when, method="storage.objects.get", code=0):
    bucket, name = uri[5:].split("/", 1)
    return {"timestamp": when, "protoPayload": {"methodName": method, "status": {"code": code},
            "authenticationInfo": {"principalEmail": account}, "resourceName": f"projects/_/buckets/{bucket}/objects/{name}"}}


def test_every_read_is_in_our_log_and_matches_googles(job):
    log = ap.read_lines(job.roots["open"] / ap.RUNS / "reads.jsonl")
    assert {(e["account"], e["uri"]) for e in log if not e["uri"].startswith("gs://copy")} == set(job.cloud.reads)
    assert all(e["use"] == "archived" for e in log)
    assert {e["uri"] for e in log if e["uri"].startswith("gs://copy")} == \
        {f"gs://copy/{g}/{r}" for g, r in job.copy.fetched}
    since, until = ap._day("2026-12-26"), ap._day("2026-12-27")
    theirs = [google(OPEN_SA, e["uri"], e["start"]) for e in log if "end" not in e]
    assert ap.compare_reads(log, theirs, OPEN_SA, since, until) == ([], [])

    assert len(ap.compare_reads(log, theirs[1:], OPEN_SA, since, until)[0]) == 1            # Google lacks one
    x = "gs://strathe-results/results/job1/out/a.csv"
    late = google(OPEN_SA, x, "2026-12-26T20:00:00.123456789Z")                             # hours after our read
    assert ap.compare_reads(log, [*theirs, late], OPEN_SA, since, until)[1] == [f"{x} at 2026-12-26T20:00:00.123456789Z"]
    quiet = [google("someone@fake.test", x, "2026-12-26T20:00:00Z"), google(OPEN_SA, x, "2026-12-26T20:00:00Z", code=7),
             google(OPEN_SA, x, "2026-12-26T20:00:00Z", method="storage.objects.list"),
             google(OPEN_SA, x, "2026-12-28T20:00:00Z")]
    assert ap.compare_reads(log, theirs + quiet, OPEN_SA, since, until) == ([], [])


def test_the_log_is_written_before_the_read(w):
    w.cloud.add_job("open", "job1", FILES)
    w.cloud.break_after = 0
    with pytest.raises(OSError):
        w.archive.export_job("open", "job1")
    log = ap.read_lines(w.roots["open"] / ap.RUNS / "reads.jsonl")
    assert [e["uri"] for e in log] == ["gs://strathe-results/results/job1/manifest.json"] * 2 and log[1]["ok"] is False
    since, until = ap._day("2026-12-26"), ap._day("2026-12-27")
    assert ap.compare_reads(log, [], OPEN_SA, since, until) == ([], [])                     # it may never have arrived
    assert ap.compare_reads(log[:1], [google(OPEN_SA, log[0]["uri"], log[0]["start"])], OPEN_SA, since, until) == ([], [])


def test_restricted_reads_are_logged_on_the_private_volume_or_not_made(w):
    w.cloud.add_job("restricted", "job3", {"s.csv": b"x"})
    w.info["owner_private"]["encrypted"] = False
    with pytest.raises(ap.DriveGone):
        w.archive.export_job("restricted", "job3")
    assert w.cloud.reads == []


def test_a_log_line_cut_short_is_skipped_and_the_next_one_is_kept(tmp_path):
    p = tmp_path / "log"
    ap.append_lines(p, [{"a": 1}, {"a": 2}])
    p.write_bytes(p.read_bytes()[:-4])
    ap.append_lines(p, [{"a": 3}])
    assert ap.read_lines(p) == [{"a": 1}, {"a": 3}]


# ---------------------------------------------------------------- config

@pytest.mark.parametrize("change", [
    lambda c: c["accounts"].update(restricted=c["accounts"]["open"]), lambda c: c["volumes"].pop("open"),
    lambda c: c["volumes"]["partner_a"].update(uuid=UUIDS["open"].lower()), lambda c: c.update(private_group="open"),
    lambda c: c["records"].update(partner_a_pool="open"),
    lambda c: c["records"].update(partner_a_pool="owner_private"),
    lambda c: c["records"].update(partner_b_dives="partner_a"), lambda c: c["records"].update(some_lab="partner_a"),
    lambda c: c.pop("trial_end"),
    lambda c: c.update(weekly=[{"bucket": "strathe-sealed", "prefix": "", "dest": "04_cloud/ci"}]),
    lambda c: c.update(weekly=[{"bucket": "strathe-results", "prefix": "", "dest": "01_raw_logs"}])])
def test_an_unsafe_config_is_refused(w, change):
    raw = json.loads(json.dumps(w.raw))
    change(raw)
    with pytest.raises(ap.Refused):
        ap.load_config(json.dumps(raw))


def test_the_config_stays_outside_git(w, tmp_path, capsys):
    (tmp_path / "repo" / ".git").mkdir()
    p = tmp_path / "repo" / "private.json"
    p.write_text(json.dumps(w.raw))
    assert ap.main(["--config", str(p), "--registry", str(w.registry), "status"]) == 2
    assert "inside a Git working tree" in capsys.readouterr().err


H64 = "ab" * 32
# The exact example of the review log, 26 Dec 2026. T0-15A and T0-11 test the same one.
SHARED = """{"job_id": "job-1", "image": "host/p/r/n@sha256:<64 hex>", "data_rights_record_ids": ["partner_a_pool"], "inputs": \
[{"sha256": "<64 hex>", "rights_record": "partner_a_pool"}], "outputs": [{"path": "out/a.csv", "sha256": "<64 hex>", \
"class": "B"}], "logs": [{"path": "logs/run.jsonl", "sha256": "<64 hex>"}]}""".replace("<64 hex>", H64)


def test_the_shared_job_manifest_example():
    assert ap.parse_job_manifest(SHARED.encode(), "job-1") == ap.Job(
        {"out/a.csv": H64, "logs/run.jsonl": H64}, ["partner_a_pool"], f"host/p/r/n@sha256:{H64}")


def test_what_else_a_job_manifest_may_hold():
    d = json.loads(SHARED)
    d["inputs"].append({"sha256": H64, "rights_record": None})                      # the project's own output
    d["logs"][0]["md5"] = d["outputs"][0]["md5"] = "0" * 32
    d["cost"] = 1.5
    assert ap.parse_job_manifest(json.dumps(d).encode(), "job-1").records == ["partner_a_pool"]


@pytest.mark.parametrize("change", [
    lambda d: d.update(job_id="other"), lambda d: d.update(image="host/p/r/n:latest"), lambda d: d.pop("image"),
    lambda d: d.pop("data_rights_record_ids"), lambda d: d.update(data_rights_record_ids="partner_a_pool"),
    lambda d: d.update(data_rights_record_ids=[]),      # the input's record isn't in the list
    lambda d: d.pop("inputs"), lambda d: d["inputs"][0].pop("rights_record"), lambda d: d["inputs"][0].update(sha256="ab"),
    lambda d: d.pop("logs"), lambda d: d["logs"][0].update(path="out/a.csv"), lambda d: d["logs"][0].update(path="../a"),
    lambda d: d["logs"][0].update(path="manifest.json"), lambda d: d["logs"][0].update(md5="x"),
    lambda d: d["outputs"][0].pop("class"), lambda d: d["outputs"][0].update({"class": "D"}),
    lambda d: d["outputs"][0].update(sha256="ab")])
def test_a_job_manifest_that_isnt_right_is_refused(change):
    d = json.loads(SHARED)
    change(d)
    with pytest.raises(ap.Refused):
        ap.parse_job_manifest(json.dumps(d).encode(), "job-1")


def test_md5_is_only_used_to_skip(job):
    assert ap.disk_hash(job.roots["open"] / JOB / "out/a.csv", "md5") == hashlib.md5(FILES["out/a.csv"]).hexdigest()
