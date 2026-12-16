"""The DDS vehicle harness (stress/run_94.py vehicles, PROJECT_STATUS.md #102) itself: it passes on good recordings every
time, catches a fault in the reader, and never passes because recordings were missing, a name was mistyped or a value was
NaN. It runs on a small made-up vehicle, so it needs none of the real recordings and runs everywhere."""
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

CAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(CAL, "stress"), CAL]
import run_94 as r  # noqa: E402

N = 400


def _recording(path, seed, hz):
    rng = np.random.default_rng(seed)
    t = np.arange(N) / hz
    wave = lambda a, p: a * np.sin(2 * np.pi * t * hz / 10 / p + rng.uniform(0, 6))
    yaw = wave(1.0, 12)
    d = {c: wave(5, 7 + k) for k, c in enumerate(("Fx", "Fy", "Fz", "Tx", "Ty", "Tz"))}
    d |= {c: wave(.3, 9 + k) for k, c in enumerate(("Bu", "Bv", "Bw", "Bp", "Bq"))} | {"Br": np.gradient(yaw, t)}
    d |= {"qx": 0 * t, "qy": 0 * t, "qz": np.sin(yaw / 2), "qw": np.cos(yaw / 2), "fin_rudder": wave(.2, 8),
          "fin_elevator": wave(.1, 11), "rpm": 900 + wave(50, 13), "depth_pressure": 5 + wave(.2, 30)}
    pd.DataFrame(d).to_csv(path, index=False)


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """Two made-up vehicles, at 10 Hz and 1 Hz, and the rows the harness records."""
    table = {}
    for name, hz in (("a-fast", 10.0), ("b-slow", 1.0)):
        d = tmp_path / name
        d.mkdir()
        for k in range(3):
            _recording(d / f"x-{10 + k}-01-2026-run1.csv", k, hz)
        table[name] = (f"made up: {name}", str(d), 3, hz)
    rows = []
    monkeypatch.setattr(r, "VEHICLES", table)
    monkeypatch.setattr(r, "record", lambda *a, **k: rows.append((a[1], a[6], a[8])) or a[8])
    monkeypatch.setattr(r, "KTH_BAGS", str(tmp_path / "unplugged"))
    monkeypatch.setattr(r, "SOLAQUA", str(tmp_path / "unplugged"))
    return rows, tmp_path


BOTH = ["a-fast", "b-slow"]


def test_good_recordings_pass_the_same_way_every_time(harness):
    rows, _ = harness
    assert [r.vehicles(BOTH) for _ in range(3)] == [0, 0, 0]
    assert all(ok for _, _, ok in rows) and len(rows) == 6
    assert [x["logs"] for _, x, _ in rows] == [3] * 6 and [x["rate_hz"] for _, x, _ in rows[:2]] == [10.0, 1.0]
    first, *again = [[{k: v for k, v in x.items() if k != "seconds"} for _, x, _ in rows[i:i + 2]] for i in (0, 2, 4)]
    assert all(a == first for a in again)
    assert first[0]["extra_channels"] == ["depth_pressure", "fin_elevator", "fin_rudder", "rpm"]


@pytest.mark.parametrize("column", ["Bv", "qz", "rpm", "fin_rudder"])
def test_a_fault_in_the_reader_fails(harness, monkeypatch, column):
    import dds_reader
    rows, _ = harness
    real = dds_reader.read_log

    def faulty(*a, **k):
        df, rep = real(*a, **k)
        for c in df.columns:
            if c.endswith("." + column):
                df[c] = df[c] + 1e-4
        return df, rep
    monkeypatch.setattr(dds_reader, "read_log", faulty)
    assert r.vehicles(["a-fast"]) == 1 and not rows[-1][2]


def test_missing_recordings_are_neither_a_pass_nor_a_failure(harness, capsys):
    rows, tmp = harness
    os.remove(tmp / "a-fast" / "x-11-01-2026-run1.csv")           # one of three gone
    assert r.vehicles() == 2
    out = capsys.readouterr().out
    assert [n for n, _, _ in rows] == ["VH-dds-b-slow"]            # nothing recorded for what wasn't there
    assert "2 recordings, expected 3" in out and "3 not run, recordings missing: kth-raw, solaqua-raw, a-fast" in out


def test_a_drive_unplugged_halfway_is_not_a_failure(harness, monkeypatch):
    import shutil
    rows, tmp = harness

    def gone(*a, **k):
        shutil.rmtree(tmp / "a-fast", ignore_errors=True)
        raise FileNotFoundError("the drive went")
    monkeypatch.setattr(r, "write_dds", gone)
    assert r.vehicles(["a-fast"]) == 2 and not rows


def test_a_crash_is_a_failure_and_the_next_vehicle_still_runs(harness, monkeypatch):
    rows, _ = harness
    real = r._vehicle_round_trip
    monkeypatch.setattr(r, "_vehicle_round_trip", lambda n, root: real(n, root) if n == "b-slow" else 1 / 0)
    assert r.vehicles(BOTH) == 1 and [ok for _, _, ok in rows] == [False, True]


def test_a_wrong_rate_is_said(harness):
    rows, tmp = harness
    (tmp / "a-fast" / "ingest_report.json").write_text('{"sampling_rate_hz": 5}')
    assert r.vehicles(["a-fast"]) == 1 and "5.0" in rows[-1][1]["error"]


def test_nothing_is_left_behind(harness, monkeypatch, tmp_path):
    import tempfile
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(work))
    assert r.vehicles(BOTH) == 0 and not list(work.iterdir())


def test_two_runs_at_once_do_not_disturb_each_other(harness):
    """Two processes on the same vehicles, as two terminals would."""
    _, tmp = harness
    code = (f"import sys; sys.path[:0] = {[os.path.join(CAL, 'stress'), CAL]!r}\nimport run_94 as r\n"
            f"r.VEHICLES = {r.VEHICLES!r}\nr.record = lambda *a, **k: a[8]\nsys.exit(r.vehicles({BOTH!r}))")
    ps = [subprocess.Popen([sys.executable, "-c", code], cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
          for _ in range(3)]
    out = [p.communicate(timeout=300)[0].decode() for p in ps]
    assert [p.returncode for p in ps] == [0, 0, 0], out


def _compare(tmp_path, change):
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        d.mkdir()
        _recording(d / "x-10-01-2026-run1.csv", 0, 10.0)
    df = pd.read_csv(a / "x-10-01-2026-run1.csv")
    change(df)
    df.to_csv(a / "x-10-01-2026-run1.csv", index=False)
    return r.compare(str(a), str(b), r.BASE)


def test_the_comparison_passes_only_what_matches(tmp_path):
    for k, (change, ok) in enumerate((
            (lambda d: None, True),
            (lambda d: d.__setitem__(["qx", "qy", "qz", "qw"], -d[["qx", "qy", "qz", "qw"]]), True),   # the same rotation
            (lambda d: d.loc.__setitem__((5, "qz"), np.nan), False),           # max(0.0, nan) is 0.0: this used to pass
            (lambda d: d.loc.__setitem__((5, "Fx"), np.inf), False),
            (lambda d: d.loc.__setitem__((5, "Fx"), np.nan), False),
            (lambda d: d.loc.__setitem__((5, "Br"), 9.0), False))):
        p = tmp_path / str(k)
        p.mkdir()
        assert r._ok(_compare(p, change)) is ok, k


def test_empty_folders_do_not_pass(tmp_path):
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
    assert not r._ok(r.compare(str(tmp_path / "a"), str(tmp_path / "b"), r.BASE))


def test_the_whole_datasets_steps_refuse_a_missing_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(r, "BLUEROV", str(tmp_path / "unplugged"))
    with pytest.raises(r.NotHere, match="0 recordings, expected 39"):
        r.recordings("all")


@pytest.mark.parametrize("args, env, said", [
    (["vehicles", "no-such"], {}, "no no-such. There are kth-raw"),
    (["vehicle"], {}, "use one of list"),
    (["vehicles", "dfki"], {"STRATHE_FORMATS": "dsd"}, "use any of px4, moos, lcm, dds")])
def test_a_typo_is_refused_from_any_folder(tmp_path, args, env, said):
    p = subprocess.run([sys.executable, os.path.join(CAL, "stress", "run_94.py"), *args], cwd=tmp_path, text=True,
                       capture_output=True, env={**os.environ, **env})
    assert p.returncode == 1 and said in p.stderr
