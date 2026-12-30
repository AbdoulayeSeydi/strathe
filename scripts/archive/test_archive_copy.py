"""Tests for archive_copy.py. Synthetic data only; no drive, no cloud.

The end-to-end tests run the real rclone with a local folder standing in for Cloud Storage, so encryption,
`check`, `cryptcheck` and the sample restore are exercised for real. Without rclone they are counted as skipped,
and the run exits non-zero.

Run from the repository root: python -m pytest scripts/archive -q  (or: python scripts/archive/test_archive_copy.py)
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import archive_copy as ac  # noqa: E402

PASS = {"partner_a": "correct horse battery staple A1", "partner_b": "another long passphrase B2 !!",
        "owner_private": "a third passphrase for the owner C3"}
HAVE_RCLONE = shutil.which("rclone") is not None


class Skipped(Exception):
    pass


def _need_rclone():
    if not HAVE_RCLONE:
        raise Skipped("rclone not installed")


def _yes(text):
    return ac.CONFIRM_OPEN


def _raises(fn, *a, match=""):
    try:
        fn(*a)
    except ac.Refused as e:
        assert match in str(e), (match, str(e))
        return str(e)
    raise AssertionError("expected Refused")


def _drive(tmp, extra=None):
    """A synthetic drive: open files, two partner groups, a manifest in shasum's format."""
    root = os.path.join(tmp, "Strathe_Data")
    files = {"README.md": b"readme\n", "01_raw_logs/public/a.csv": b"1,2,3\n",
             "01_raw_logs/public/b.bin": os.urandom(5000), "01_raw_logs/pa/flight 1.bin": os.urandom(3000),
             "01_raw_logs/pa/sub/x.txt": b"partner a\n", "01_raw_logs/pb/y.log": b"partner b\n" * 50,
             "01_raw_logs/public/#hash.txt": b"h\n", "01_raw_logs/public/trail ": b"t\n",
             **(extra or {})}
    for rel, data in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "wb") as f:
            f.write(data)
    _write_manifest(root, files)
    classes = os.path.join(tmp, "private", "classes.json")
    os.makedirs(os.path.dirname(classes))
    with open(classes, "w") as f:
        json.dump({"open": ["README.md", "01_raw_logs/public/"],
                   "restricted": {"partner_a": ["01_raw_logs/pa/"], "partner_b": ["01_raw_logs/pb/"],
                                  "owner_private": ["MANIFEST.sha256"]}}, f)
    return root, classes


def _write_manifest(root, files):
    with open(os.path.join(root, ac.MANIFEST_NAME), "w") as f:
        for rel, data in sorted(files.items()):
            f.write(f"{hashlib.sha256(data).hexdigest()}  ./{rel}\n")


def _add_file(root, rel, data):
    """Add a file to the drive and to its manifest, as a later recording would."""
    full = os.path.join(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as f:
        f.write(data)
    with open(os.path.join(root, ac.MANIFEST_NAME), "a") as f:
        f.write(f"{hashlib.sha256(data).hexdigest()}  ./{rel}\n")


def _set_classes(classes, **change):
    with open(classes) as f:
        c = json.load(f)
    c.update(change)
    with open(classes, "w") as f:
        json.dump(c, f)


def _args(root, classes, tmp, **kw):
    a = dict(root=root, classes=classes, rclone="rclone", local_store=os.path.join(tmp, "gcs"),
             sample=40, seed=7, record_dir=os.path.join(tmp, "records"))
    a.update(kw)
    return types.SimpleNamespace(**a)


def _prompt():
    """Answers each passphrase prompt with that group's passphrase."""
    def p(text):
        return next(v for g, v in PASS.items() if g in text)
    return p


def _no_agents(fn):
    def wrapped(*a, **k):
        old = ac.agent_processes
        ac.agent_processes = lambda user=ac.AGENT_USER: 0
        try:
            return fn(*a, **k)
        finally:
            ac.agent_processes = old
    wrapped.__name__ = fn.__name__
    return wrapped


# ---------------------------------------------------------------- manifest and classes


def test_manifest_parses_shasum_output():
    h = "a" * 64
    m = ac.parse_manifest(f"{h}  ./x/y.txt\n{h.upper()} *z b.bin\n\n")
    assert m == {"x/y.txt": h, "z b.bin": h}


def test_manifest_refuses_unsafe_or_bad_lines():
    h = "b" * 64
    for bad in (f"{h}  /abs", f"{h}  a/../b", f"{h}  a//b", "nothex  a", f"{h}  a\n{h}  a", "", f"{h}  a\\b"):
        _raises(ac.parse_manifest, bad)


def test_classes_validated():
    for bad in ('{"open": []}', '{"open": [], "restricted": {}}', '{"open": [], "restricted": {"Partner A": ["x/"]}}',
                '{"open": [], "restricted": {"open": ["x/"]}}', '{"open": ["/abs"], "restricted": {"g": ["x/"]}}',
                '{"open": [], "restricted": {"g": ["../x/"]}}', '{"open": [], "restricted": {"g": []}}', "nope"):
        _raises(ac.load_classes, bad)


def test_classify_fails_closed_on_unmatched_and_overlap():
    c = ac.load_classes('{"open": ["a/"], "restricted": {"partner_a": ["a/p/"]}}')
    msg = _raises(ac.classify, ["a/x", "a/p/secret_name.bin"], c, match="more than one")
    assert "secret_name" not in msg                      # no path, so no partner name, in the message
    c = ac.load_classes('{"open": ["a/"], "restricted": {"partner_a": ["b/"]}}')
    _raises(ac.classify, ["a/x", "c/forgotten"], c, match="match no class")
    out = ac.classify(["a/x", "b/y"], c)
    assert out == {"open": ["a/x"], "partner_a": ["b/y"]}


def test_file_prefix_is_exact_and_folder_prefix_needs_slash():
    c = ac.load_classes('{"open": ["README.md", "docs/"], "restricted": {"g": ["docsx/"]}}')
    assert ac.classify(["README.md", "docs/a", "docsx/b"], c) == {"open": ["README.md", "docs/a"], "g": ["docsx/b"]}
    _raises(ac.classify, ["README.md.bak"], c, match="match no class")


def test_passphrase_must_repeat_and_be_long():
    answers = iter(["x" * 25, "y" * 25])
    _raises(ac.ask_passphrase, "g", lambda t: next(answers), match="differ")
    _raises(ac.ask_passphrase, "g", lambda t: "short", match="shorter")
    assert ac.ask_passphrase("g", lambda t: "z" * 25) == "z" * 25


# ---------------------------------------------------------------- guards


def test_run_refuses_while_agent_runs():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        old = ac.agent_processes
        ac.agent_processes = lambda user=ac.AGENT_USER: 3
        try:
            _raises(ac.cmd_run, _args(root, classes, tmp), match="running 3 processes")
        finally:
            ac.agent_processes = old
        assert not os.path.exists(os.path.join(tmp, "gcs"))
    finally:
        shutil.rmtree(tmp)


def test_classes_file_inside_git_is_refused():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        subprocess.run(["git", "init", "-q", os.path.dirname(classes)], check=True)
        _raises(ac.cmd_plan, _args(root, classes, tmp), match="inside a Git working tree")
    finally:
        shutil.rmtree(tmp)


def test_missing_manifest_is_refused():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        os.remove(os.path.join(root, ac.MANIFEST_NAME))
        _raises(ac.cmd_plan, _args(root, classes, tmp), match="is the drive mounted")
    finally:
        shutil.rmtree(tmp)


def test_secret_never_on_a_command_line():
    seen = []
    r = ac.Rclone("rclone")
    r.run = lambda args, stdin=None, check=True: (seen.append((args, stdin)),
                                                  types.SimpleNamespace(stdout="OBSCURED\n", returncode=0))[1]
    name = r.add_crypt("partner_a", PASS["partner_a"])
    assert seen == [(["obscure", "-"], PASS["partner_a"])]           # stdin only
    assert r.env[f"RCLONE_CONFIG_{name}_PASSWORD"] == "OBSCURED"
    assert all(PASS["partner_a"] not in v for v in r.env.values())


@_no_agents
def test_drive_damage_stops_before_any_upload():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        with open(os.path.join(root, "01_raw_logs/public/a.csv"), "ab") as f:
            f.write(b"bit rot")
        _need_rclone()
        _raises(ac.cmd_run, _args(root, classes, tmp), _no_log, _prompt(), _yes, match="don't match their SHA-256")
        assert not os.path.exists(os.path.join(tmp, "gcs"))           # nothing was uploaded
        rec = _only_record(tmp)
        assert rec["result"] == "REFUSED" and rec["local_verify"]["mismatched"] == 1
    finally:
        shutil.rmtree(tmp)


def _no_log(*a, **k):
    pass


def test_rclone_errors_keep_paths_out_of_the_record():
    e = ac.Refused("rclone copy failed (exit 1): ERROR : 01_raw_logs/pa/flight 1.bin: bad", short="rclone copy failed (exit 1)")
    assert "flight" not in e.short and "flight" in str(e)
    r = ac.Rclone("false")                                           # a command that always fails
    try:
        r.run(["copy", "x", "y"])
    except ac.Refused as err:
        assert err.short == "rclone copy failed (exit 1)"
    else:
        raise AssertionError("expected Refused")


def _only_record(tmp):
    d = os.path.join(tmp, "records")
    (name,) = os.listdir(d)
    with open(os.path.join(d, name)) as f:
        return json.load(f)


# ---------------------------------------------------------------- end to end, real rclone


@_no_agents
def test_end_to_end_copy_encrypts_checks_and_restores():
    _need_rclone()
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp, extra={"04_cloud/note.txt": b"n"})
        _set_classes(classes, open=["README.md", "01_raw_logs/public/", "04_cloud/"])
        lines = []
        assert ac.cmd_run(_args(root, classes, tmp), lines.append, _prompt(), _yes) == 0
        assert any("SHA-256" in x and "Run record" in x for x in lines)  # the hash the ledger cites
        rec = _only_record(tmp)
        assert rec["result"] == "VERIFIED"
        assert rec["groups"]["open"]["files"] == 6 and rec["groups"]["partner_a"]["files"] == 2
        assert all(g["cloud_not_identical"] == 0 for g in rec["groups"].values())
        assert rec["sample_restore"]["seed"] == 7 and all(v["wrong"] == 0 for v in rec["sample_restore"]["groups"].values())
        text = json.dumps(rec)
        assert "pa/" not in text and "flight" not in text             # the record holds no path
        gcs = os.path.join(tmp, "gcs")
        # open data are stored as they are, odd names included (--files-from-raw)
        opn = os.path.join(gcs, ac.OPEN_BUCKET, ac.OPEN_PREFIX)
        assert open(os.path.join(opn, "README.md"), "rb").read() == b"readme\n"
        assert os.path.isfile(os.path.join(opn, "01_raw_logs/public/#hash.txt"))
        assert os.path.isfile(os.path.join(opn, "01_raw_logs/public/trail "))
        # nothing in the open bucket names or hashes a partner file: its manifest lists open files only
        for d, _, fs in os.walk(os.path.join(gcs, ac.OPEN_BUCKET)):
            for name in fs:
                assert b"pa/" not in open(os.path.join(d, name), "rb").read(), name
        (om,) = os.listdir(os.path.join(opn, ac.MANIFESTS_DIR))
        assert om.startswith("MANIFEST.open.") and b"public/a.csv" in open(os.path.join(opn, ac.MANIFESTS_DIR, om), "rb").read()
        # restricted data: names and contents encrypted
        stored = []
        for d, _, fs in os.walk(os.path.join(gcs, ac.RESTRICTED_BUCKET)):
            for name in fs:
                stored.append(os.path.relpath(os.path.join(d, name), gcs))
                assert b"partner" not in open(os.path.join(d, name), "rb").read()
        assert len(stored) == 5 and not any("flight" in s or "pb" in s.split("/")[2:] or s.endswith(".log")
                                            or "MANIFEST" in s or "CLASSES" in s for s in stored)
        # 3 partner files, the manifest and the classes file
        # a second run with the same data changes nothing in the cloud (immutable) and verifies again
        assert ac.cmd_run(_args(root, classes, tmp, record_dir=os.path.join(tmp, "r2")), _no_log, _prompt(), _yes) == 0
        # the drive gains a file, so the manifest changes: a third run still works (hash-named manifests)
        _add_file(root, "01_raw_logs/public/new.csv", b"9\n")
        assert ac.cmd_run(_args(root, classes, tmp, record_dir=os.path.join(tmp, "r3")), _no_log, _prompt(), _yes) == 0
        assert len(os.listdir(os.path.join(opn, ac.MANIFESTS_DIR))) == 2
        # full restore of one partner group, with the right passphrase
        dest = os.path.join(tmp, "restored")
        _raises(ac.cmd_restore, types.SimpleNamespace(**{**vars(_args(root, classes, tmp)), "group": "partner_b",
                                                          "dest": os.path.join(root, "x")}), _no_log, _prompt(),
                match="inside the drive")
        assert ac.cmd_restore(types.SimpleNamespace(**{**vars(_args(root, classes, tmp)), "group": "partner_b",
                                                       "dest": dest}), _no_log, _prompt()) == 0
        assert open(os.path.join(dest, "01_raw_logs/pb/y.log"), "rb").read() == b"partner b\n" * 50
        assert os.stat(dest).st_mode & 0o777 == 0o700                    # readable by you only
        _raises(ac.cmd_restore, types.SimpleNamespace(**{**vars(_args(root, classes, tmp)), "group": "partner_b",
                                                          "dest": dest}), _no_log, _prompt(), match="isn't empty")
        # the wrong passphrase can't read it: the restore reports every file wrong
        wrong = {"partner_b": "a wrong but long passphrase !!!"}
        dest2 = os.path.join(tmp, "restored2")
        _raises(ac.cmd_restore, types.SimpleNamespace(**{**vars(_args(root, classes, tmp)), "group": "partner_b",
                                                          "dest": dest2}), _no_log, lambda t: wrong["partner_b"],
                match="isn't the passphrase")
        assert not os.path.exists(os.path.join(dest2, "01_raw_logs/pb/y.log"))
        # a run with another passphrase for a group already stored is refused, before any upload
        other = {**PASS, "partner_a": "not the original passphrase A9"}
        _raises(ac.cmd_run, _args(root, classes, tmp, record_dir=os.path.join(tmp, "r4")), _no_log,
                lambda t: next(v for g, v in other.items() if g in t), _yes, match="isn't the passphrase")
        stored_a = sum(len(fs) for _, _, fs in os.walk(os.path.join(gcs, ac.RESTRICTED_BUCKET, "partner_a")))
        assert stored_a == 2                                             # still 2 objects: no second copy
        # the drive is lost: restore from the cloud alone, manifest and classes file included
        m16 = hashlib.sha256(open(os.path.join(root, ac.MANIFEST_NAME), "rb").read()).hexdigest()[:16]
        shutil.rmtree(root)
        os.remove(classes)
        cloud = dict(rclone="rclone", local_store=gcs, group="partner_b", manifest_group="owner_private",
                     manifest=None, root=None, classes=None, classes_version=None)
        _raises(ac.cmd_restore, types.SimpleNamespace(**cloud, dest=os.path.join(tmp, "c0")), _no_log, _prompt(),
                match="2 manifests match")                              # two runs, two manifests: choose one
        dest3 = os.path.join(tmp, "c1")
        assert ac.cmd_restore(types.SimpleNamespace(**{**cloud, "manifest": m16[:6]}, dest=dest3), _no_log,
                              _prompt()) == 0
        assert open(os.path.join(dest3, "01_raw_logs/pb/y.log"), "rb").read() == b"partner b\n" * 50
        dest4 = os.path.join(tmp, "c2")                                  # the manifest's own group, without _manifests/
        assert ac.cmd_restore(types.SimpleNamespace(**{**cloud, "manifest": m16, "group": "owner_private"}, dest=dest4),
                              _no_log, _prompt()) == 0
        assert not os.path.exists(os.path.join(dest4, ac.MANIFESTS_DIR))
    finally:
        shutil.rmtree(tmp)


@_no_agents
def test_cloud_tampering_is_caught():
    _need_rclone()
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        assert ac.cmd_run(_args(root, classes, tmp), _no_log, _prompt(), _yes) == 0
        gcs = os.path.join(tmp, "gcs")
        # damage one encrypted object and one open object in the "cloud"
        enc = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(gcs, ac.RESTRICTED_BUCKET, "partner_a"))
               for f in fs][0]
        data = bytearray(open(enc, "rb").read())
        data[-1] ^= 1
        open(enc, "wb").write(bytes(data))
        ctx = ac._prepare(_args(root, classes, tmp))
        try:
            names = {g: ctx.rclone.add_crypt(g, PASS[g]) for g in ("partner_a", "partner_b")}
            assert ac.cloud_check(ctx, "partner_b", names)["cloud_not_identical"] == 0
            e = ac.cloud_check(ctx, "partner_a", names)                  # same size, one byte changed
            assert e["cloud_not_identical"] == 1 and e["cloud_check_exit"] != 0
            opn = os.path.join(gcs, ac.OPEN_BUCKET, ac.OPEN_PREFIX, "01_raw_logs/public/a.csv")
            open(opn, "wb").write(b"1,2,4\n")                           # same size, different content
            e = ac.cloud_check(ctx, "open", names)
            assert e["cloud_not_identical"] == 1 and e["cloud_check_exit"] != 0
            # the sample restore also catches it, by SHA-256 against the manifest
            ctx.record = {}
            _raises(ac.sample_restore, ctx, names, 99, 1, _no_log, match="doesn't match the manifest")
            assert ctx.record["sample_restore"]["groups"]["open"]["wrong"] == 1
            assert ctx.record["sample_restore"]["groups"]["partner_a"]["wrong"] == 1   # fails authentication
            assert "flight" not in json.dumps(ctx.record) and "pa/" not in json.dumps(ctx.record)
            os.remove(opn)                                               # a missing object is caught too
            assert ac.cloud_check(ctx, "open", names)["cloud_not_identical"] == 1
        finally:
            shutil.rmtree(ctx.work, ignore_errors=True)
    finally:
        shutil.rmtree(tmp)


def test_sample_respects_size_cap_and_seed():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        ctx = ac._prepare(_args(root, classes, tmp))
        try:
            a = ac.choose_sample(ctx, 2, seed=1)
            assert a == ac.choose_sample(ctx, 2, seed=1)              # same seed, same sample
            assert all(len(v) <= 2 for v in a.values())
            old = ac.SAMPLE_BYTES_CAP
            ac.SAMPLE_BYTES_CAP = 3 * 4000                            # 4,000 bytes per group of three
            try:
                assert "01_raw_logs/public/b.bin" not in ac.choose_sample(ctx, 9, seed=1)["open"]
            finally:
                ac.SAMPLE_BYTES_CAP = old
        finally:
            shutil.rmtree(ctx.work, ignore_errors=True)
    finally:
        shutil.rmtree(tmp)


def test_plan_uploads_nothing():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp, extra=None)
        open(os.path.join(root, "unlisted.txt"), "w").write("x")
        lines = []
        assert ac.cmd_plan(_args(root, classes, tmp), lines.append) == 0
        assert any("Not in the manifest, so not copied: 1 files" in x for x in lines)
        assert not os.path.exists(os.path.join(tmp, "gcs"))
        assert not any("pa/" in x for x in lines)
    finally:
        shutil.rmtree(tmp)


def test_upload_refuses_on_any_check_failure():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        ctx = ac._prepare(_args(root, classes, tmp))
        ctx.rclone.run = lambda args, stdin=None, check=True: types.SimpleNamespace(stdout="", returncode=0)
        old = ac.cloud_check
        try:
            for exit_code, bad in ((1, 0), (0, 1)):              # an error exit, or a file not identical
                ac.cloud_check = lambda c, g, n, e=exit_code, b=bad: {"files": 1, "cloud_check": "check",
                                                                       "cloud_check_exit": e, "cloud_not_identical": b}
                _raises(ac.upload_and_check, ctx, {"partner_a": "A", "partner_b": "B"}, _no_log,
                        match="not identical in the cloud")
        finally:
            ac.cloud_check = old
            shutil.rmtree(ctx.work, ignore_errors=True)
    finally:
        shutil.rmtree(tmp)


@_no_agents
def test_failed_run_record_names_no_path():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        stub = os.path.join(tmp, "rclone_stub")
        with open(stub, "w") as f:
            f.write('#!/bin/sh\necho "ERROR : 01_raw_logs/pa/flight 1.bin: failed" >&2\nexit 1\n')
        os.chmod(stub, 0o755)
        _raises(ac.cmd_run, _args(root, classes, tmp, rclone=stub), _no_log, _prompt(), _yes, match="flight")
        rec = _only_record(tmp)
        assert rec["result"] == "REFUSED" and "flight" not in json.dumps(rec)
    finally:
        shutil.rmtree(tmp)


# ---------------------------------------------------------------- the review's findings


def test_manifest_in_open_group_is_refused():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        _set_classes(classes, open=["README.md", "MANIFEST.sha256", "01_raw_logs/public/"],
                     restricted={"partner_a": ["01_raw_logs/pa/"], "partner_b": ["01_raw_logs/pb/"]})
        _raises(ac.cmd_plan, _args(root, classes, tmp), match="put it in a restricted group")
    finally:
        shutil.rmtree(tmp)


@_no_agents
def test_open_folders_must_be_confirmed_before_anything():
    _need_rclone()                                                    # the run records rclone's version first
    tmp = tempfile.mkdtemp()
    try:
        # a partner folder forgotten inside an open folder: classify can't see it, the folder list shows it
        root, classes = _drive(tmp, extra={"01_raw_logs/public/2025/PARTNERX/dive.bin": b"secret",
                                           "01_raw_logs/public/PARTNERY_dive.bin": b"loose"})
        lines, asked = [], []
        _raises(ac.cmd_run, _args(root, classes, tmp), lines.append, _prompt(),
                lambda t: (asked.append(t), "yes")[1], match="weren't confirmed")
        assert asked and any(x.endswith("  01_raw_logs/public/2025/PARTNERX/") for x in lines)   # below level 3
        (listing,) = [f for f in os.listdir(os.path.dirname(classes)) if f.startswith("open_files_")]
        listing = os.path.join(os.path.dirname(classes), listing)
        assert "01_raw_logs/public/PARTNERY_dive.bin\n" in open(listing).read()      # the loose file, by name
        assert os.stat(listing).st_mode & 0o777 == 0o600 and any(listing in x for x in lines)
        assert not os.path.exists(os.path.join(tmp, "gcs"))           # nothing uploaded, no passphrase asked
    finally:
        shutil.rmtree(tmp)


def test_open_folders_at_every_depth():
    paths = ["README.md", "a/b/c/d/e.txt", "a/b/c/f.txt", "a/x.txt", "a/b/c/d/g/h/i/j.bin"]
    assert ac.open_folders(paths) == {"(top level)": 1, "a/": 1, "a/b/c/": 1, "a/b/c/d/": 1, "a/b/c/d/g/h/i/": 1}


def test_each_group_needs_its_own_passphrase():
    same = iter(["s" * 25] * 4)
    _raises(ac.ask_passphrases, ["partner_a", "partner_b"], lambda t: next(same), match="same passphrase")
    assert ac.ask_passphrases(["partner_a", "partner_b"], _prompt()) == {g: PASS[g] for g in ("partner_a", "partner_b")}


def test_sample_needs_one_file_from_every_group():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        ctx = ac._prepare(_args(root, classes, tmp))
        try:
            _raises(ac.sample_restore, ctx, {}, 0, 1, _no_log, match="at least 1")
            old = ac.SAMPLE_BYTES_CAP
            try:
                ac.SAMPLE_BYTES_CAP = 4 * 3500                       # 3,500 bytes per group: b.bin (5,000) never fits
                ctx.classes["open"] = ["01_raw_logs/public/b.bin"]
                assert ac.choose_sample(ctx, 5, 1)["open"] == ["01_raw_logs/public/b.bin"]   # the smallest anyway
                ac.SAMPLE_BYTES_CAP = 4000                           # but never a file above the whole cap
                _raises(ac.choose_sample, ctx, 5, 1, match="larger than")
            finally:
                ac.SAMPLE_BYTES_CAP = old
        finally:
            shutil.rmtree(ctx.work, ignore_errors=True)
    finally:
        shutil.rmtree(tmp)


def test_restore_refuses_while_agent_runs():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        old = ac.agent_processes
        ac.agent_processes = lambda user=ac.AGENT_USER: 2
        try:
            _raises(ac.cmd_restore, types.SimpleNamespace(**{**vars(_args(root, classes, tmp)), "group": "open",
                                                              "dest": os.path.join(tmp, "r")}), _no_log, _prompt(),
                    match="running 2 processes")
        finally:
            ac.agent_processes = old
    finally:
        shutil.rmtree(tmp)


def test_restore_destination_rules():
    tmp = tempfile.mkdtemp()
    try:
        root = os.path.join(tmp, "drive")
        os.makedirs(root)
        _raises(ac._check_dest, os.path.join(root, "inside"), root, match="inside the drive")
        full = os.path.join(tmp, "full")
        os.makedirs(full)
        open(os.path.join(full, "f"), "w").write("x")
        _raises(ac._check_dest, full, root, match="isn't empty")
        repo = os.path.join(tmp, "repo")
        subprocess.run(["git", "init", "-q", repo], check=True)
        _raises(ac._check_dest, os.path.join(repo, "out"), root, match="Git working tree")
        _raises(ac._check_dest, os.path.join(repo, "a", "b"), root, match="Git working tree")   # a doesn't exist yet
        assert not os.path.exists(os.path.join(repo, "a"))
        other_case = os.path.join(tmp, "DRIVE")
        if os.path.exists(other_case):                                  # a case-insensitive file system (macOS)
            _raises(ac._check_dest, os.path.join(other_case, "out"), root, match="inside the drive")
        _raises(ac._check_dest, os.path.join(root, "new", "deeper"), root, match="inside the drive")
        os.makedirs(os.path.join(root, "sub"))
        _raises(ac._check_dest, os.path.join(root, "sub", "new"), root, match="inside the drive")   # found going up
        d = ac._check_dest(os.path.join(tmp, "new"), root)
        assert os.stat(d).st_mode & 0o777 == 0o700
    finally:
        shutil.rmtree(tmp)


def test_plan_prices_reads_as_well_as_writes():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        lines = []
        ac.cmd_plan(_args(root, classes, tmp), lines.append)
        (cost,) = [x for x in lines if x.startswith("Cost from the credit")]
        assert "writes $" in cost and "cryptcheck reads $" in cost and "sample retrieval $" in cost
        assert "(11 objects)" in cost and "(5 objects)" in cost       # 8 files + 2 manifests + classes; 3 + 2
        ctx = ac._prepare(_args(root, classes, tmp))
        try:
            e = ac.cost_estimate(ctx)
        finally:
            shutil.rmtree(ctx.work, ignore_errors=True)
        assert abs(e["writes"] - 11 * 0.05 / 1000) < 1e-12 and abs(e["reads"] - 5 * 0.05 / 1000) < 1e-12
        assert abs(e["sample"] - 500 / 1024 * 0.05) < 1e-12 and abs(e["total"] - sum(e[k] for k in ("writes", "reads", "sample"))) < 1e-12
        # at the real drive's size (169,300 files), writes and reads each come to about $8.47 at most
        assert round(169_302 / 1000 * ac.USD_PER_1000_CLASS_A, 2) == 8.47
    finally:
        shutil.rmtree(tmp)


def test_reserved_names_refused():
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp, extra={"_manifests/x": b"x"})
        _raises(ac.cmd_plan, _args(root, classes, tmp), match="reserved")
    finally:
        shutil.rmtree(tmp)


@_no_agents
def test_damaged_stored_manifest_is_caught_on_the_next_run():
    _need_rclone()
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        assert ac.cmd_run(_args(root, classes, tmp), _no_log, _prompt(), _yes) == 0
        gcs = os.path.join(tmp, "gcs")
        for bucket_part in (os.path.join(ac.RESTRICTED_BUCKET, "owner_private"),
                            os.path.join(ac.OPEN_BUCKET, ac.OPEN_PREFIX, ac.MANIFESTS_DIR)):
            objs = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(gcs, bucket_part)) for f in fs]
            assert len(objs) == (2 if "owner_private" in bucket_part else 1)   # the manifest (+ the classes file)
            for i, obj in enumerate(objs):
                data = bytearray(open(obj, "rb").read())
                data[-2] ^= 1                                            # same size, one byte changed
                open(obj, "wb").write(bytes(data))
                _raises(ac.cmd_run, _args(root, classes, tmp, record_dir=os.path.join(tmp, f"r_{bucket_part[-3:]}{i}")),
                        _no_log, _prompt(), _yes, match="manifest failed")
                data[-2] ^= 1
                open(obj, "wb").write(bytes(data))                     # repaired before the next case
        # a validly encrypted manifest whose content doesn't match the hash in its name is refused by restore
        r = ac.Rclone("rclone", os.path.join(tmp, "gcs"))
        name = r.add_crypt("owner_private", PASS["owner_private"])
        fake = os.path.join(tmp, "fake")
        os.makedirs(fake)
        shutil.copy(os.path.join(root, ac.MANIFEST_NAME), os.path.join(fake, "MANIFEST." + "0" * 16 + ".sha256"))
        shutil.copy(classes, os.path.join(fake, "CLASSES." + "0" * 16 + "." + "0" * 16 + ".json"))
        r.run(["copy", fake, f"{name}:{ac.MANIFESTS_DIR}"])
        _raises(ac.cmd_restore, types.SimpleNamespace(rclone="rclone", local_store=os.path.join(tmp, "gcs"), group="open",
                                                      manifest_group="owner_private", manifest="0000", root=None,
                                                      classes=None, classes_version=None, dest=os.path.join(tmp, "x")),
                _no_log, _prompt(), match="doesn't match the hash in its name")
    finally:
        shutil.rmtree(tmp)


@_no_agents
def test_restore_with_root_needs_classes():
    _raises(ac.cmd_restore, types.SimpleNamespace(root="/x", classes=None, group="open", dest="/tmp/x"),
            _no_log, _prompt(), match="needs --classes")


@_no_agents
def test_changed_classes_file_can_still_be_restored_without_the_drive():
    _need_rclone()
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        assert ac.cmd_run(_args(root, classes, tmp), _no_log, _prompt(), _yes) == 0
        old = open(classes, "rb").read()
        json.dump(json.loads(old), open(classes, "w"), indent=2)               # same classes, new bytes
        new = open(classes, "rb").read()
        lines = []
        assert ac.cmd_run(_args(root, classes, tmp, record_dir=os.path.join(tmp, "r2")), lines.append, _prompt(), _yes) == 0
        assert json.load(open(os.path.join(tmp, "r2", os.listdir(os.path.join(tmp, "r2"))[0])))["manifests"]["owner_private"][
            "classes"].endswith(hashlib.sha256(new).hexdigest()[:16] + ".json")   # the record names the one it used
        gcs = os.path.join(tmp, "gcs")
        shutil.rmtree(root)
        os.remove(classes)
        cloud = dict(rclone="rclone", local_store=gcs, group="partner_b", manifest_group="owner_private",
                     manifest=None, root=None, classes=None, classes_version=None)
        _raises(ac.cmd_restore, types.SimpleNamespace(**cloud, dest=os.path.join(tmp, "a")), _no_log, _prompt(),
                match="2 classes files match")
        for version in (hashlib.sha256(old).hexdigest()[:5], hashlib.sha256(new).hexdigest()[:5]):
            dest = os.path.join(tmp, "d" + version)
            assert ac.cmd_restore(types.SimpleNamespace(**{**cloud, "classes_version": version}, dest=dest),
                                  _no_log, _prompt()) == 0
            assert open(os.path.join(dest, "01_raw_logs/pb/y.log"), "rb").read() == b"partner b\n" * 50
        # a validly encrypted classes file whose content doesn't match the hash in its name is refused
        r = ac.Rclone("rclone", gcs)
        name = r.add_crypt("owner_private", PASS["owner_private"])
        m16 = [x for x in r.run(["lsf", f"{name}:{ac.MANIFESTS_DIR}"]).stdout.split() if x.startswith("MANIFEST.")][0][9:25]
        fake = os.path.join(tmp, "fake")
        os.makedirs(fake)
        open(os.path.join(fake, f"CLASSES.{m16}.{'f' * 16}.json"), "wb").write(old)
        r.run(["copy", fake, f"{name}:{ac.MANIFESTS_DIR}"])
        _raises(ac.cmd_restore, types.SimpleNamespace(**{**cloud, "classes_version": "ffff"}, dest=os.path.join(tmp, "b")),
                _no_log, _prompt(), match="classes file")
    finally:
        shutil.rmtree(tmp)


def _restored(cloud, listed, fails=False):
    """What `restore --group open` says and returns, with a stand-in for rclone that brings `cloud` ({path: bytes})."""
    tmp = tempfile.mkdtemp()
    old, said = ac.Rclone.run, list[str]()
    try:
        root = os.path.join(tmp, "Strathe_Data")
        os.makedirs(root)
        _write_manifest(root, listed)
        classes = os.path.join(tmp, "classes.json")
        with open(classes, "w") as f:
            json.dump({"open": ["01/"], "restricted": {"owner_private": ["MANIFEST.sha256"]}}, f)

        def run(self, args, stdin=None, check=True):
            assert args[0] == "copy", args
            for rel, data in cloud.items():
                p = os.path.join(args[2], rel)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(data)
            if fails:
                raise ac.Refused("rclone copy failed (exit 1): 01/b can't be read")
        ac.Rclone.run = run
        return ac.cmd_restore(types.SimpleNamespace(root=root, classes=classes, group="open", rclone="rclone",
                                                    dest=os.path.join(tmp, "out")), said.append), "\n".join(said)
    finally:
        ac.Rclone.run = old
        shutil.rmtree(tmp)


@_no_agents
def test_restore_says_what_it_did_not_compare():
    """archive_pull.py adds files that T0-01's manifest doesn't list. A damaged one came back without a word."""
    both = {"01/a": b"a", "01/b": b"b"}
    manifests = {"_manifests/MANIFEST.open.0.sha256": b"x", "_manifests/MANIFEST.1.sha256": b"y"}
    code, said = _restored({**both, **manifests}, both)
    assert code == 0 and "2 of 2 files match" in said and "NOT COMPARED" not in said
    code, said = _restored({**both, **manifests, "04_cloud/later": b"rot", "01/.x": b"", "01/_manifests/y": b""}, both)
    assert code == 1 and "2 of 2 files match" in said and "NOT COMPARED: 3 more files" in said and "rebuild" in said
    code, said = _restored({"01/a": b"a", "01/b": b"c"}, both)
    assert code == 1 and "1 of 2 files match" in said


@_no_agents
def test_restore_compares_the_others_if_one_object_cant_be_read():
    both = {"01/a": b"a", "01/b": b"b"}
    code, said = _restored({"01/a": b"a"}, both, fails=True)
    assert code == 1 and "wasn't complete" in said and "1 of 2 files match" in said
    code, said = _restored(both, both, fails=True)                      # rclone failed: that alone isn't a success
    assert code == 1 and "2 of 2 files match" in said


def test_a_file_without_a_hash_in_the_cloud_is_not_identical():
    """rclone reports it with "=" and says in a notice how many there are (fs/operations/check.go)."""
    tmp = tempfile.mkdtemp()
    try:
        for notice, bad in (("", 0), ("NOTICE: x: 2 hashes could not be checked\n", 2), ("NOTICE: x: 12 hashes could not be checked\n", 3)):
            def run(args, check=True, notice=notice):
                with open(args[args.index("--combined") + 1], "w") as f:
                    f.write("= a\n= b\n= c\n")
                return subprocess.CompletedProcess(args, 0, "", notice)
            ctx = types.SimpleNamespace(root=tmp, work=tmp, classes={"open": ["a", "b", "c"]}, rclone=types.SimpleNamespace(run=run))
            assert ac.cloud_check(ctx, "open", {})["cloud_not_identical"] == bad
    finally:
        shutil.rmtree(tmp)


def test_files_that_are_not_copied_are_counted_whatever_their_name():
    tmp = tempfile.mkdtemp()
    try:
        for rel in ("MANIFEST.sha256", "a/listed", "a/plain", "a/.hidden", ".results/run.csv", ".results/deep/b",          # 4 of ours
                    ".DS_Store", "a/._x", ".Trashes/1", ".Spotlight-V100/y/z", "incoming/.lock"):                         # macOS's own, and a lock
            os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
            open(os.path.join(tmp, rel), "w").close()
        assert ac.unlisted_files(tmp, {"a/listed": ""}) == 4
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    failed = skipped = 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            print("ok", name)
        except Skipped as e:
            skipped += 1
            print("SKIPPED", name, e)
        except Exception as e:                                       # noqa: BLE001
            failed += 1
            print("FAIL", name, type(e).__name__, e)
    print(f"{failed} failed, {skipped} skipped")
    sys.exit(1 if failed or skipped else 0)
