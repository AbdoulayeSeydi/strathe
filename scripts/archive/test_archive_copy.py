"""Tests for archive_copy.py. Synthetic data only; no drive, no cloud.

The end-to-end tests run the real rclone with a local folder standing in for Cloud Storage, so encryption,
`check`, `cryptcheck` and the sample restore are exercised for real. They are skipped if rclone isn't installed.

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

PASS = {"partner_a": "correct horse battery staple A1", "partner_b": "another long passphrase B2 !!"}
HAVE_RCLONE = shutil.which("rclone") is not None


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
             **(extra or {})}
    for rel, data in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "wb") as f:
            f.write(data)
    with open(os.path.join(root, ac.MANIFEST_NAME), "w") as f:
        for rel, data in sorted(files.items()):
            f.write(f"{hashlib.sha256(data).hexdigest()}  ./{rel}\n")
    classes = os.path.join(tmp, "private", "classes.json")
    os.makedirs(os.path.dirname(classes))
    with open(classes, "w") as f:
        json.dump({"open": ["README.md", "MANIFEST.sha256", "01_raw_logs/public/"],
                   "restricted": {"partner_a": ["01_raw_logs/pa/"], "partner_b": ["01_raw_logs/pb/"]}}, f)
    return root, classes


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
        if HAVE_RCLONE:
            _raises(ac.cmd_run, _args(root, classes, tmp), _no_log, _prompt(), match="don't match their SHA-256")
            assert not os.path.exists(os.path.join(tmp, "gcs"))       # nothing was uploaded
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
    if not HAVE_RCLONE:
        print("skipped: rclone not installed")
        return
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp, extra={"04_cloud/note.txt": b"n"})
        with open(classes) as f:
            c = json.load(f)
        c["open"].append("04_cloud/")
        with open(classes, "w") as f:
            json.dump(c, f)
        assert ac.cmd_run(_args(root, classes, tmp), _no_log, _prompt()) == 0
        rec = _only_record(tmp)
        assert rec["result"] == "VERIFIED"
        assert rec["groups"]["open"]["files"] == 5 and rec["groups"]["partner_a"]["files"] == 2
        assert all(g["cloud_not_identical"] == 0 for g in rec["groups"].values())
        assert rec["sample_restore"]["seed"] == 7 and all(v["wrong"] == 0 for v in rec["sample_restore"]["groups"].values())
        text = json.dumps(rec)
        assert "pa/" not in text and "flight" not in text             # the record holds no path
        gcs = os.path.join(tmp, "gcs")
        # open data are stored as they are
        assert open(os.path.join(gcs, ac.OPEN_BUCKET, ac.OPEN_PREFIX, "README.md"), "rb").read() == b"readme\n"
        # restricted data: names and contents encrypted
        stored = []
        for d, _, fs in os.walk(os.path.join(gcs, ac.RESTRICTED_BUCKET)):
            for name in fs:
                stored.append(os.path.relpath(os.path.join(d, name), gcs))
                assert b"partner" not in open(os.path.join(d, name), "rb").read()
        assert len(stored) == 3 and not any("flight" in s or "pb" in s.split("/")[2:] or s.endswith(".log")
                                            for s in stored)
        # a second run with the same data changes nothing in the cloud (immutable) and verifies again
        assert ac.cmd_run(_args(root, classes, tmp, record_dir=os.path.join(tmp, "r2")), _no_log, _prompt()) == 0
        # full restore of one partner group, with the right passphrase
        dest = os.path.join(tmp, "restored")
        assert ac.cmd_restore(types.SimpleNamespace(**{**vars(_args(root, classes, tmp)), "group": "partner_b",
                                                       "dest": dest}), _no_log, _prompt()) == 0
        assert open(os.path.join(dest, "01_raw_logs/pb/y.log"), "rb").read() == b"partner b\n" * 50
        # the wrong passphrase can't read it: the restore reports every file wrong
        wrong = {"partner_b": "a wrong but long passphrase !!!"}
        dest2 = os.path.join(tmp, "restored2")
        try:
            rc = ac.cmd_restore(types.SimpleNamespace(**{**vars(_args(root, classes, tmp)), "group": "partner_b",
                                                         "dest": dest2}), _no_log, lambda t: wrong["partner_b"])
            assert rc == 1
        except ac.Refused:
            pass                                                      # rclone itself refused: also fine
        assert not os.path.exists(os.path.join(dest2, "01_raw_logs/pb/y.log"))
    finally:
        shutil.rmtree(tmp)


@_no_agents
def test_cloud_tampering_is_caught():
    if not HAVE_RCLONE:
        print("skipped: rclone not installed")
        return
    tmp = tempfile.mkdtemp()
    try:
        root, classes = _drive(tmp)
        assert ac.cmd_run(_args(root, classes, tmp), _no_log, _prompt()) == 0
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
        _raises(ac.cmd_run, _args(root, classes, tmp, rclone=stub), _no_log, _prompt(), match="flight")
        rec = _only_record(tmp)
        assert rec["result"] == "REFUSED" and "flight" not in json.dumps(rec)
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            print("ok", name)
        except Exception as e:                                       # noqa: BLE001
            failed += 1
            print("FAIL", name, type(e).__name__, e)
    sys.exit(1 if failed else 0)
