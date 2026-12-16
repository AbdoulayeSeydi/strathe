"""PX4 (.ulg), MOOS-IvP (.alog), LCM and DDS (.mcap) logs read directly (PROJECT_STATUS.md #94, #102; LOG_FORMATS.md). Fast versions of
stress/run_94.py's round trips, on a synthetic recording: a log in each format and a CSV with the same content must
ingest to the same canonical recording. The real-data proof is in STRESS_TEST_93_95.md."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "stress"))

import data_ingestion as di  # noqa: E402
import moos_reader  # noqa: E402
import ulog_reader  # noqa: E402
from format_writers import Topic, write_alog, write_ulog  # noqa: E402

HAS_LCM = __import__("importlib").util.find_spec("lcm") is not None
needs_lcm = pytest.mark.skipif(not HAS_LCM, reason="lcm not installed (optional: pip install lcm)")


class _Rec:
    """A 120 s synthetic recording, shaped like run_94.Rec."""
    def __init__(self):
        n = 1200
        t = np.arange(n) * 0.1
        self.name, self.date, self.n = "odom-05-01-2030-run1.csv", "05-01-2030", n
        self.t = 1893834000.0 + t
        self.B = np.stack([0.3 * np.sin(0.1 * t), 0.1 * np.cos(0.13 * t), 0.05 * np.sin(0.2 * t),
                           0.02 * np.sin(0.3 * t), 0.03 * np.cos(0.25 * t), 0.1 * np.sin(0.05 * t)], 1)
        from scipy.spatial.transform import Rotation
        self.q = Rotation.from_euler("xyz", np.stack([0.05 * np.sin(0.3 * t), 0.04 * np.cos(0.2 * t), 0.1 * t], 1)).as_quat()
        self.F = np.stack([20 * np.sin(0.1 * t), 5 * np.cos(0.13 * t), 8 * np.sin(0.2 * t), np.sin(0.3 * t),
                           np.cos(0.25 * t), 2 * np.sin(0.05 * t)], 1)
        self.pwm = 1500 + 200 * np.sin(np.outer(t, np.linspace(0.05, 0.4, 8)))
        self.xyz = np.cumsum(Rotation.from_quat(self.q).apply(self.B[:, :3]) * 0.1, axis=0)


@pytest.fixture
def R94(monkeypatch, tmp_path):
    import run_94
    monkeypatch.setattr(run_94, "DATA", str(tmp_path))
    return run_94


@pytest.mark.parametrize("fmt", ["px4", "moos", "dds", pytest.param("lcm", marks=needs_lcm)])
@pytest.mark.parametrize("variant", [{}, {"actuation": "pwm_preset"}, {"orientation": "euler_deg", "frame": "flu"},
                                     {"velocity": "world", "lin_unit": "knots", "ang_unit": "deg/s"},
                                     {"actuation": "norm_t200", "date": "filename", "position": "cm"}])
def test_a_log_and_a_csv_with_the_same_content_ingest_the_same(R94, fmt, variant):
    # synthetic motion isn't driven by these forces: skip that one data check (the real-data harness keeps it)
    res = R94.round_trip(fmt, [_Rec()], {**R94.BASE, "checks": "skip_force", **variant}, f"t-{fmt}")
    assert R94._ok(res), res


@pytest.mark.parametrize("fmt,kind", [("px4", "multi_instance"), ("moos", "keyvalue"), ("moos", "source"),
                                      ("dds", "nested"), ("dds", "keyed"), ("dds", "own_idl"),
                                      pytest.param("lcm", "nested", marks=needs_lcm)])
def test_every_kind_of_column_reference(R94, fmt, kind):
    v = {**R94.BASE, "checks": "skip_force", **({"actuation": "pwm_preset"} if kind in ("multi_instance", "keyed") else {})}
    res = R94.round_trip(fmt, [_Rec()], v, f"k-{fmt}", kind)
    assert R94._ok(res), res


def test_px4_names_and_plain_errors(tmp_path):
    assert ulog_reader.split_reference("actuator_outputs[1].output[2]") == ("actuator_outputs", 1, "output[2]")
    with pytest.raises(ulog_reader.ULogError, match="<topic>.<field>"):
        ulog_reader.split_reference("no-dot")
    t = np.arange(0, 20, 0.1)
    p = str(tmp_path / "a.ulg")
    write_ulog(p, {"vehicle_attitude": Topic(t, {f"q[{i}]": np.full(len(t), [1.0, 0, 0, 0][i]) for i in range(4)}),
                   "actuator_outputs": Topic(t, {"output[0]": 1500 + t}),
                   "actuator_outputs#1": Topic(t, {"output[0]": 1600 + t}, instance=1)})
    with pytest.raises(ulog_reader.ULogError, match="isn't in the log.*vehicle_attitude"):
        ulog_reader.read_log(p, ["nope.x"], 10)
    with pytest.raises(ulog_reader.ULogError, match="has no field 'vx'"):
        ulog_reader.read_log(p, ["vehicle_attitude.vx"], 10)
    with pytest.raises(ulog_reader.ULogError, match=r"2 instances \[0, 1\]; pick one"):
        ulog_reader.read_log(p, ["actuator_outputs.output[0]"], 10)
    df, rep = ulog_reader.read_log(p, ["actuator_outputs[1].output[0]"], 10)
    assert df["actuator_outputs[1].output[0]"].iloc[0] == pytest.approx(1600) and rep["recording_start_unix_s"] is None
    open(tmp_path / "empty.ulg", "w").close()
    with pytest.raises(ulog_reader.ULogError, match="empty"):
        ulog_reader.read_log(str(tmp_path / "empty.ulg"), ["vehicle_attitude.q[0]"], 10)


def test_moos_names_strings_and_publishers(tmp_path):
    t = 1.7e9 + np.arange(0, 20, 0.1)
    p = str(tmp_path / "a.alog")
    write_alog(p, {"nav": Topic(t, {"NAV_X": np.arange(len(t), dtype=float)}, string_fields={
        "NODE_REPORT_LOCAL": [f"NAME=a,SPD={i * 0.01},HDG=90" for i in range(len(t))]}),
        "sim": Topic(t + 0.05, {"NAV_X": np.full(len(t), -9.0)})}, logstart=t[0] - 1, sources={"sim": "uSimMarine"})
    with open(p, "a") as f:
        f.write("25.0   NAV_X   pStratheTest   no_fix\n")
    df, rep = moos_reader.read_log(p, ["NODE_REPORT_LOCAL.SPD", "NAV_X@pStratheTest"], 10)
    assert df["NODE_REPORT_LOCAL.SPD"].iloc[10] == pytest.approx(0.1, abs=1e-9)
    assert df["NAV_X@pStratheTest"].min() >= 0 and any("not a number" in w for w in rep["warnings"])
    _, rep2 = moos_reader.read_log(p, ["NAV_X"], 10)
    assert any("posted by several apps" in w for w in rep2["warnings"])
    with pytest.raises(moos_reader.MoosLogError, match="isn't in the log"):
        moos_reader.read_log(p, ["NAV_NOPE"], 10)
    with pytest.raises(moos_reader.MoosLogError, match="no posting has the key 'NOPE'"):
        moos_reader.read_log(p, ["NODE_REPORT_LOCAL.NOPE"], 10)
    (tmp_path / "x.alog").write_text("0.1 NAV_X a 1\n")
    with pytest.raises(moos_reader.MoosLogError, match="LOGSTART"):
        moos_reader.read_log(str(tmp_path / "x.alog"), ["NAV_X"], 10)


@needs_lcm
def test_lcm_types_and_wrong_types(tmp_path):
    import lcm_reader
    from format_writers import write_lcm
    t = 1.7e9 + np.arange(0, 20, 0.1)
    p = str(tmp_path / "lcmlog-x.00")
    files = write_lcm(p, str(tmp_path / "types"), {"DVL": Topic(t, {"vel[0]": t - t[0], "vel[1]": 0 * t})})
    df, rep = lcm_reader.read_log(p, ["DVL.vel[0]"], 10, type_files=files)
    assert df["DVL.vel[0]"].iloc[5] == pytest.approx(0.5) and "utime" in rep["clock"]
    _, rep = lcm_reader.read_log(p, ["DVL.vel[0]"], 10, type_files=files, stamp="receive")
    assert "receive" in rep["clock"]
    wrong = tmp_path / "wrong.lcm"
    wrong.write_text("package x;\nstruct dvl { double other; }\n")
    with pytest.raises(lcm_reader.LcmLogError, match="no message on DVL matches your type files"):
        lcm_reader.read_log(p, ["DVL.vel[0]"], 10, type_files=[str(wrong)])
    with pytest.raises(lcm_reader.LcmLogError, match="doesn't start with a channel"):
        lcm_reader.read_log(p, ["NAV.x"], 10, type_files=files)


@pytest.mark.parametrize("fmt", ["px4", "moos", "lcm", "dds"])
def test_the_spec_says_what_doesnt_belong(fmt):
    base = {"vehicle": "x", "source": {"files": "x", "format": fmt, **({"lcm_types": ["t.lcm"]} if fmt == "lcm" else {})},
            "session_date": {"from": "recording"}, "resample_hz": 10,
            "body_velocity": {"columns": {c: c for c in "uvwpqr"}}, "orientation": {"quaternion": {c: c for c in "xyzw"}},
            "wrench": {"columns": {c: c for c in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")}}}
    di.IngestSpec.model_validate(base)
    for bad, word in (({"time": {"column": "t"}}, "time"), ({"resample_hz": None}, "resample_hz")):
        with pytest.raises(Exception, match=word):
            di.IngestSpec.model_validate({**base, **bad})
    if fmt != "dds":
        with pytest.raises(Exception, match="dds_types only applies"):
            di.IngestSpec.model_validate({**base, "source": {**base["source"], "dds_types": ["t.idl"]}})
        with pytest.raises(Exception, match="dds_writer only applies"):
            di.IngestSpec.model_validate({**base, "source": {**base["source"], "dds_writer": "fastdds"}})
    if fmt == "lcm":
        with pytest.raises(Exception, match="lcm_types"):
            di.IngestSpec.model_validate({**base, "source": {"files": "x", "format": "lcm"}})
    elif fmt == "dds":   # dds_types is optional: a recording usually carries its types
        for keys in ({"stamp": "receive"}, {"dds_types": ["t.idl"]}, {"dds_writer": "cyclonedds"}):
            di.IngestSpec.model_validate({**base, "source": {**base["source"], **keys}})
        with pytest.raises(Exception, match="lcm_types only applies"):
            di.IngestSpec.model_validate({**base, "source": {**base["source"], "lcm_types": ["t.lcm"]}})
    else:
        with pytest.raises(Exception, match="stamp only applies"):
            di.IngestSpec.model_validate({**base, "source": {**base["source"], "stamp": "receive"}})
        with pytest.raises(Exception, match="lcm_types only applies"):
            di.IngestSpec.model_validate({**base, "source": {**base["source"], "lcm_types": ["t.lcm"]}})


def test_the_templates_load():
    tdir = os.path.join(os.path.dirname(HERE), "templates")
    for name in ("ingest_px4_ulog.yaml", "ingest_moos_alog.yaml", "ingest_lcm.yaml", "ingest_dds_mcap.yaml"):
        spec = di.load_ingest_spec(os.path.join(tdir, name))
        assert spec.source.format in ("px4", "moos", "lcm", "dds") and len(spec.columns()) >= 12


@needs_lcm
def test_two_type_sets_with_the_same_names_dont_mix(tmp_path):
    """#94: generated types are imported by package name; a second set with the same names (another vehicle, an edited
    .lcm file) must not decode with the first set's classes."""
    import lcm_reader
    from format_writers import write_lcm
    t = 1.7e9 + np.arange(0, 20, 0.1)
    a, b = str(tmp_path / "lcmlog-a.00"), str(tmp_path / "lcmlog-b.00")
    fa = write_lcm(a, str(tmp_path / "ta"), {"DVL": Topic(t, {"vel[0]": t - t[0], "vel[1]": 0 * t})})
    fb = write_lcm(b, str(tmp_path / "tb"), {"DVL": Topic(t, {"speed": 2 * (t - t[0]), "vel[0]": 3 + 0 * t,
                                                              "vel[1]": 0 * t, "vel[2]": 0 * t})})
    assert lcm_reader.read_log(a, ["DVL.vel[0]"], 10, type_files=fa)[0]["DVL.vel[0]"].iloc[5] == pytest.approx(0.5)
    assert lcm_reader.read_log(b, ["DVL.speed"], 10, type_files=fb)[0]["DVL.speed"].iloc[5] == pytest.approx(1.0)
    assert lcm_reader.read_log(a, ["DVL.vel[0]"], 10, type_files=fa)[0]["DVL.vel[0]"].iloc[5] == pytest.approx(0.5)


def test_pwm_0_is_no_signal(R94, tmp_path):
    """#94, from a real PX4 BlueROV2 log: PX4 writes PWM 0 for an output it doesn't drive and while disarmed. Those are
    stopped thrusters, not a sign the commands are normalized."""
    import data_ingestion as di
    r = _Rec()
    r.pwm[:, 6:] = 0            # two outputs never driven
    r.pwm[100:150, 0] = 0       # one switched off for 5 s
    v = {**R94.BASE, "actuation": "pwm_preset", "checks": "skip_force"}
    res = R94.round_trip("px4", [r], v, "pwm0")
    assert R94._ok(res), res
    warnings = " ".join(res["warnings_fmt"])
    assert "are 0 throughout" in warnings and "actuator_outputs.output[6]" in warnings
    assert "sample(s) have a command of 0" in warnings
    r.pwm[:] = 0
    res = R94.round_trip("px4", [r], v, "pwm0all")
    assert "every thruster command is 0 throughout" in res["error"]


def test_a_nan_command_is_a_stopped_motor_not_a_dropped_message(R94, tmp_path):
    """PX4's actuator_motors sends NaN for a stopped motor (found on KTH's Marinarium BlueROV2). The message was
    dropped for it and the last command held, so a stopped thruster kept pushing: now it's taken as stopped, the same
    as a CSV that logs it as 0."""
    import yaml
    r = _Rec()
    v = {**R94.BASE, "actuation": "norm_t200", "checks": "skip_force"}
    vals = R94.values(r, v)
    stopped = np.zeros(r.n, bool)
    stopped[200:260] = True                   # every motor stopped for 6 s
    one = np.zeros(r.n, bool)
    one[500:530] = True                       # one motor stopped while the others run
    log_vals, csv_vals = dict(vals), dict(vals)
    for i in range(8):
        m = stopped | (one if i == 2 else False)
        log_vals[f"m{i}"] = np.where(m, np.nan, vals[f"m{i}"])
        csv_vals[f"m{i}"] = np.where(m, 0.0, vals[f"m{i}"])
    outs = {}
    for route, vv in (("px4", log_vals), ("csv", csv_vals)):
        folder = os.path.join(tmp_path, route, "logs")
        (R94.write_format("px4", r, vv, folder, v) if route == "px4" else R94.write_csv(r, vv, folder))
        spec = R94.spec_for(route, v, os.path.join(folder, "*.ulg" if route == "px4" else "*.csv"), None, folder)
        sp = os.path.join(tmp_path, f"{route}.yaml")
        yaml.safe_dump(spec, open(sp, "w"), sort_keys=False)
        outs[route] = (os.path.join(tmp_path, route, "out"), di.ingest(di.load_ingest_spec(sp), os.path.join(tmp_path, route, "out")))
    res = R94.compare(outs["px4"][0], outs["csv"][0], v)
    assert R94._ok(res), res
    warned = " ".join(w for f in outs["px4"][1]["files"] for w in f.get("warnings", []))
    assert "isn't a number (PX4 actuator_motors: NaN is a stopped motor), taken as stopped" in warned
    assert "message(s) with NaN/inf values" not in warned     # no message dropped for it


def test_a_damaged_timestamp_far_from_the_log_is_dropped_not_stretched_over():
    """A flipped byte can put a message 10^13 s away: the grid stretched over that span asked for 760 TiB (found by
    the random-damage rows, #94). Stray messages are dropped with a warning; a log spanning months is refused."""
    import rosbag_reader as rb
    t = np.arange(0, 200, 0.1)
    v = np.sin(t)
    for stray in ([870.0], [691.0, 870.0, 1.04e13], [-5e6]):
        tt = np.r_[t, stray]
        report = {"topics": {}, "warnings": []}
        df, _ = rb.series_to_grid("x.log", {"a": (tt, {"a.v": np.r_[v, [9.0] * len(stray)]})}, 10.0, (), (), report, {})
        assert len(df) == 2000 and any("far from the rest" in w for w in report["warnings"])
    half = np.r_[t, t + 3e7]   # two halves a year apart: not stray, and too long to grid
    with pytest.raises(rb.BagError, match="likely damaged"):
        rb.series_to_grid("x.log", {"a": (half, {"a.v": np.r_[v, v]})}, 10.0, (), (), {"topics": {}, "warnings": []}, {})
    report = {"topics": {}, "warnings": []}   # a real 2-minute pause mid-log is kept and interpolated, as before
    paused = np.r_[t, t + 320]
    df, _ = rb.series_to_grid("x.log", {"a": (paused, {"a.v": np.r_[v, v]})}, 10.0, (), (), report, {})
    assert len(df) == 5200 and not any("far from the rest" in w for w in report["warnings"])


# lcm-gen on Windows (found 26 Nov 2026 on a Windows 10 PC, Python 3.13, lcm 1.5.3 from PyPI, in a venv that wasn't on
# PATH): it's lcm-gen.exe, which a plain lcm-gen path missed, and it exits with 0xC0000135 and prints nothing unless
# the lcm wheel's DLL folders are on its PATH. CI doesn't install lcm, so these mock Windows and the subprocess.

def _windows(monkeypatch):
    import lcm_reader
    monkeypatch.setattr(lcm_reader, "_is_windows", lambda: True)
    return lcm_reader


def _fake_wheel(monkeypatch, tmp_path):
    """site-packages/lcm (glib etc.) and site-packages/bin (lcm.dll), as the PyPI wheel lays them out."""
    import importlib.util
    import types
    pkg, bin_ = tmp_path / "site-packages" / "lcm", tmp_path / "site-packages" / "bin"
    pkg.mkdir(parents=True, exist_ok=True)
    bin_.mkdir(exist_ok=True)
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: types.SimpleNamespace(
        submodule_search_locations=[str(pkg)]) if name == "lcm" else real(name, *a))
    return str(pkg), str(bin_)


def test_lcm_gen_exe_found_next_to_python_on_windows(monkeypatch, tmp_path):
    lr = _windows(monkeypatch)
    scripts = tmp_path / "venv" / "Scripts"
    scripts.mkdir(parents=True)
    (scripts / "lcm-gen.exe").write_bytes(b"MZ")
    monkeypatch.setattr(lr.shutil, "which", lambda *a, **k: None)   # the venv isn't on PATH
    monkeypatch.setattr(lr.sys, "executable", str(scripts / "python.exe"))
    assert lr._lcm_gen() == str(scripts / "lcm-gen.exe")
    (scripts / "lcm-gen.exe").unlink()
    monkeypatch.setattr(lr.sysconfig, "get_path", lambda *a, **k: str(scripts))
    with pytest.raises(lr.LcmLogError, match="pip install lcm"):
        lr._lcm_gen()


def test_lcm_gen_runs_with_the_wheel_dll_folders_on_path(monkeypatch, tmp_path):
    lr = _windows(monkeypatch)
    pkg, bin_ = _fake_wheel(monkeypatch, tmp_path)
    monkeypatch.setenv("PATH", "elsewhere")
    assert lr._lcm_gen_env()["PATH"].split(os.pathsep) == [pkg, bin_, "elsewhere"]
    monkeypatch.setattr(lr, "_is_windows", lambda: False)
    assert lr._lcm_gen_env() is None   # elsewhere lcm-gen inherits this environment


def _run_lcm_gen(monkeypatch, tmp_path, returncode, stderr=""):
    import subprocess
    lr = _windows(monkeypatch)
    pkg, bin_ = _fake_wheel(monkeypatch, tmp_path)
    monkeypatch.setattr(lr, "CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(lr, "_lcm_gen", lambda: "C:/venv/Scripts/lcm-gen.exe")
    seen = {}

    def run(cmd, **kw):
        seen.update(cmd=cmd, env=kw.get("env"))
        return subprocess.CompletedProcess(cmd, returncode, "", stderr)
    monkeypatch.setattr(lr.subprocess, "run", run)
    (tmp_path / "t.lcm").write_text("package p; struct s { double x; }")
    with pytest.raises(lr.LcmLogError) as e:
        lr.load_types([str(tmp_path / "t.lcm")])
    assert seen["cmd"][0] == "C:/venv/Scripts/lcm-gen.exe"
    assert seen["env"]["PATH"].split(os.pathsep)[:2] == [pkg, bin_]
    assert not os.listdir(tmp_path / "cache")   # nothing half-generated is cached
    return str(e.value)


@pytest.mark.parametrize("rc", [3221225781, -1073741515])
def test_lcm_gen_missing_dll_says_so(monkeypatch, tmp_path, rc):
    msg = _run_lcm_gen(monkeypatch, tmp_path, rc)
    assert "0xC0000135" in msg and "couldn't find a DLL" in msg and "pip install --force-reinstall lcm" in msg
    assert "couldn't read your type files" not in msg


def test_lcm_gen_silent_failure_gives_its_exit_code(monkeypatch, tmp_path):
    assert "exited with code 1 and printed nothing" in _run_lcm_gen(monkeypatch, tmp_path, 1)
    assert _run_lcm_gen(monkeypatch, tmp_path, 1, "t.lcm:1 syntax error").endswith(
        "couldn't read your type files: t.lcm:1 syntax error")


def test_lcm_gen_next_to_this_python_beats_another_on_path(monkeypatch, tmp_path):
    """Its DLLs are the ones put on PATH, so another Python's lcm-gen (e.g. Python314\\Scripts on PATH) must not win."""
    lr = _windows(monkeypatch)
    scripts = tmp_path / "venv" / "Scripts"
    scripts.mkdir(parents=True)
    (scripts / "lcm-gen.exe").write_bytes(b"MZ")
    monkeypatch.setattr(lr.sys, "executable", str(scripts / "python.exe"))
    monkeypatch.setattr(lr.shutil, "which", lambda *a, **k: "C:/Python314/Scripts/lcm-gen.EXE")
    assert lr._lcm_gen() == str(scripts / "lcm-gen.exe")
    (scripts / "lcm-gen.exe").unlink()
    monkeypatch.setattr(lr.sysconfig, "get_path", lambda *a, **k: str(scripts))
    assert lr._lcm_gen() == "C:/Python314/Scripts/lcm-gen.EXE"   # PATH is still the fallback


def _one_type_file(monkeypatch, tmp_path):
    import lcm_reader as lr
    monkeypatch.setattr(lr, "CACHE", str(tmp_path / "cache"))
    (tmp_path / "t.lcm").write_text("package p; struct s { double x; }")
    return lr, str(tmp_path / "t.lcm")


def test_no_lcm_gen_leaves_nothing_in_the_cache(monkeypatch, tmp_path):
    lr, f = _one_type_file(monkeypatch, tmp_path)

    def missing():
        raise lr.LcmLogError("reading LCM logs needs lcm-gen, which comes with the lcm package: pip install lcm")
    monkeypatch.setattr(lr, "_lcm_gen", missing)
    with pytest.raises(lr.LcmLogError, match="pip install lcm"):
        lr.load_types([f])
    assert not os.path.exists(tmp_path / "cache") or not os.listdir(tmp_path / "cache")


def test_lcm_gen_that_cant_be_launched_is_a_plain_error(monkeypatch, tmp_path):
    lr, f = _one_type_file(monkeypatch, tmp_path)
    monkeypatch.setattr(lr, "_lcm_gen", lambda: "C:/venv/Scripts/lcm-gen.exe")

    def run(cmd, **kw):
        raise OSError(193, "%1 is not a valid Win32 application")
    monkeypatch.setattr(lr.subprocess, "run", run)
    with pytest.raises(lr.LcmLogError, match=r"couldn't start: .*not a valid Win32 application"):
        lr.load_types([f])
    assert not os.listdir(tmp_path / "cache")


def test_check_says_whether_lcm_gen_runs(monkeypatch, tmp_path):
    import subprocess
    lr = _windows(monkeypatch)
    _fake_wheel(monkeypatch, tmp_path)
    monkeypatch.setattr(lr, "_lcm_gen", lambda: "C:/venv/Scripts/lcm-gen.exe")
    rc = {"v": 0}
    monkeypatch.setattr(lr.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, rc["v"], "lcm-gen 1.5", ""))
    assert lr.lcm_gen_status() == (True, "C:/venv/Scripts/lcm-gen.exe")
    rc["v"] = 3221225781
    runs, why = lr.lcm_gen_status()
    assert not runs and "0xC0000135" in why
    monkeypatch.setattr(lr, "_lcm_gen", lambda: (_ for _ in ()).throw(lr.LcmLogError("needs lcm-gen")))
    assert lr.lcm_gen_status() == (False, "needs lcm-gen")
