"""An uneven hull's steady loads, a DVL that filters its own output, DVL readings without bottom lock, and a current that
changes with depth: each off by default, and each recovered from a recording whose truth is known."""
import os
import sys
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from scipy.spatial.transform import Rotation

CAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CAL)

import measurements as ms                                                                       # noqa: E402
import state_smoother as sm                                                                     # noqa: E402
from dynamics_model import (HULL_ASYMMETRY, SimulationConfig, VehicleConstants, compute_acceleration,  # noqa: E402
                            compute_acceleration_from_rotation_matrix)
from fast_dynamics import FastCore, FastDynamics                                                # noqa: E402
from objective import DatasetConfig, current_at_depth, load_run, read_currents_file             # noqa: E402
from optimizer import initial_parameters, load_vehicle_spec, parameter_bounds                   # noqa: E402

SPEC = load_vehicle_spec(os.path.join(CAL, "vehicle_spec.yaml"))
P0 = initial_parameters(SPEC)
V = VehicleConstants(mass_kg=11.2)
# upright and damped enough not to tumble: the replay holds the logged attitude over each sample, so on a flight that rolls
# at 2 rad/s its own error (0.05 m/s after 10 s, with no lag at all) would hide what these tests look for
PS = replace(P0, cg_cb_offset_z=0.1, Mq=-15.0, Kp=-8.0)
UNEVEN = dict(Yuu=-3.0, Zuu=4.0, Kuu=0.4, Muu=1.5, Nuu=-1.2)


# ------------------------------------------------------------------ uneven hull

def test_off_by_default_and_held_without_the_section():
    lb, ub = parameter_bounds(SPEC)
    names = list(P0.param_names)
    for n in HULL_ASYMMETRY:
        assert getattr(P0, n) == 0.0 and lb[names.index(n)] == ub[names.index(n)] == 0.0


@pytest.mark.parametrize("u", [0.8, -0.8])
def test_the_loads_are_u_abs_u_on_the_axis_the_name_says(u):
    tau = np.zeros(6)
    v = np.array([u, 0, 0, 0, 0, 0.0])
    for i, n in enumerate(HULL_ASYMMETRY, 1):
        p = replace(P0, **{n: 2.0})
        M = np.array(FastDynamics(p, V).M)
        extra = M @ (np.array(compute_acceleration(p, V, v, tau, 0, 0)[0]) - np.array(compute_acceleration(P0, V, v, tau, 0, 0)[0]))
        want = np.zeros(6)
        want[i] = 2.0 * u * abs(u)
        assert extra == pytest.approx(want, abs=1e-9)


def test_every_physics_agrees_and_the_speed_is_through_the_water():
    rng = np.random.default_rng(1)
    p = replace(P0, **UNEVEN)
    for _ in range(20):
        v, tau, cb = rng.normal(size=6) * .4, rng.normal(size=6) * 8, rng.normal(size=3) * .2
        r, q = rng.normal(size=2) * .2
        a = compute_acceleration(p, V, v, tau, r, q, cb)[0]
        R = Rotation.from_euler("xyz", [r, q, .3]).as_matrix()
        assert FastDynamics(p, V).acceleration_current(list(v), list(tau), r, q, list(cb)) == pytest.approx(a, rel=1e-9)
        assert compute_acceleration_from_rotation_matrix(p, V, v, tau, R, current_world=R @ cb)[0] == pytest.approx(a, rel=1e-9)
    drift = np.array([.3, 0, 0, 0, 0, 0.])   # carried by the water: no speed through it, no load
    still = compute_acceleration(p, V, drift, np.zeros(6), 0, 0, drift[:3])[0]
    assert still == pytest.approx(compute_acceleration(P0, V, drift, np.zeros(6), 0, 0, drift[:3])[0], abs=1e-12)


# ------------------------------------------------------------------ a DVL that lags

def test_the_lag_is_the_exact_first_order_response():
    dt, tau = 0.1, 0.5
    v = np.ones((80, 3))
    y = ms.lagged(v, tau, dt, np.zeros(3))
    assert y[:, 0] == pytest.approx(1 - np.exp(-np.arange(80) * dt / tau), abs=1e-12)
    ramp = np.arange(200.)[:, None] * dt * np.ones(3)
    t = np.arange(200) * dt
    assert ms.lagged(ramp, tau, dt, np.zeros(3))[:, 1] == pytest.approx(t - tau * (1 - np.exp(-t / tau)), abs=1e-10)


def test_lag_s_is_checked():
    ok = ms.sensor_mounts({"sensors": {"dvl": {"lag_s": 0.5}}})
    assert ok["dvl"]["lag_s"] == 0.5 and "lag_s" not in ms.sensor_mounts({"sensors": {"dvl": {}}})["dvl"]
    for bad in ({"dvl": {"lag_s": -1}}, {"dvl": {"lag_s": "x"}}, {"main": {"lag_s": 0.5}},
                {"dvl": {"lag_s": 0.5, "rates": "logged"}}):
        with pytest.raises(ValueError, match="lag"):
            ms.sensor_mounts({"sensors": bad})


def _flight(path, params, lag=0.5, arm=(0.25, 0.0, 0.1), profile=None, seconds=120, seed=0, noise=0.0):
    """A simulated dive with turns and speed changes, its DVL filtered with `lag` and read at 5 Hz, as Strathe's CSV."""
    rng = np.random.default_rng(seed)
    dt, n = 0.1, int(seconds / 0.1)
    core = FastCore(params, V, SimulationConfig(dt=dt))
    core.reset(position=[0, 0, 2.0])
    rows, true = [], []
    F = np.zeros(6)
    for k in range(n):
        if k % 40 == 0:
            F = np.r_[rng.uniform(5, 40), rng.uniform(-10, 10), rng.uniform(-8, 12), 0, 0, rng.uniform(-3, 3)]
        if profile is not None:
            core.current_world = current_at_depth(profile, np.array([core.pos[2]]))[0].tolist()
        q = Rotation.from_matrix(np.array(core.R)).as_quat()
        rows.append([*F, *core.nu, *q, core.pos[2]])
        true.append(core.nu[:3])
        core.step(F)
    a = np.array(rows)
    true = np.array(true)
    read = true + np.cross(a[:, 9:12], arm)
    read = ms.lagged(read, lag, dt) if lag else read
    read = read + noise * rng.normal(size=read.shape)
    read[1::2] = np.nan
    a[:, 6:9] = read
    df = pd.DataFrame(a, columns=["Fx", "Fy", "Fz", "Tx", "Ty", "Tz", "Bu", "Bv", "Bw", "Bp", "Bq", "Br",
                                  "qx", "qy", "qz", "qw", "depth_main"])
    df.to_csv(path, index=False)
    return true


def test_the_smoother_undoes_the_lag_and_predictions_match_the_readings(tmp_path):
    f = str(tmp_path / "veh-01-01-2026-run1.csv")
    true = _flight(f, PS)
    mounts = {"dvl": {"position_m": np.array([.25, 0, .1]), "track": "bottom", "lag_s": 0.5}}
    run = load_run(f, DatasetConfig(10.0, lever_arms=mounts))
    late = load_run(f, DatasetConfig(10.0, lever_arms={"dvl": {"position_m": np.array([.25, 0, .1]), "track": "bottom"}}))
    for r in (run, late):
        sm.set_anchors([r], PS, V, 0.03, {"dvl": 0.01})
    err = lambda r: float(np.sqrt(np.mean((r.anchor_lin[50:] - true[50:]) ** 2)))   # noqa: E731
    assert err(run) < 0.01 and err(late) > 4 * err(run)
    # the truth's own physics then reproduces the lagged readings, and doesn't if the lag is ignored
    good, bad = ms.channel_rmse(PS, run, V, 100), ms.channel_rmse(PS, late, V, 100)
    assert good["dvl.u"] < 0.005 and good["dvl.v"] < 0.005 and bad["dvl.u"] > 5 * good["dvl.u"]


def test_no_lag_is_the_same_as_before(tmp_path):
    f = str(tmp_path / "veh-01-01-2026-run1.csv")
    _flight(f, PS, lag=0.0, seconds=40)
    arm = np.array([.25, 0, .1])
    a, b = (load_run(f, DatasetConfig(10.0, lever_arms={"dvl": {"position_m": arm, "track": "bottom", **x}}))
            for x in ({}, {"lag_s": 0.0}))
    for r in (a, b):
        sm.set_anchors([r], PS, V, 0.03)
        assert next(c for c in r.channels if c.kind == "dvl").lag_start is None
    assert np.array_equal(a.anchor_lin, b.anchor_lin)
    assert ms.channel_rmse(PS, a, V, 50) == ms.channel_rmse(PS, b, V, 50)


# ------------------------------------------------------------------ a current that changes with depth

def test_profile_file_and_interpolation(tmp_path):
    f = tmp_path / "currents.csv"
    f.write_text("file,depth_m,vx_mps,vy_mps,vz_mps\nr1.csv,30,-0.2,0.1,0\nr1.csv,0,0.0,0.0,0\nr2.csv,5,0.1,0,0\n")
    by = dict(read_currents_file(str(f)))
    assert current_at_depth(by["r1.csv"], np.array([-1., 0, 15, 30, 99])) == pytest.approx(
        np.array([[0, 0, 0], [0, 0, 0], [-.1, .05, 0], [-.2, .1, 0], [-.2, .1, 0]]))
    f.write_text("file,depth_m,vx_mps,vy_mps,vz_mps\nr1.csv,30,-0.2,0.1,0\nr1.csv,30,0.0,0.0,0\n")
    with pytest.raises(ValueError, match="each depth once"):
        read_currents_file(str(f))


def test_the_current_at_each_depth_is_recovered(tmp_path):
    from estimate_current import estimate_profile, write_profiles
    truth = np.array([[2.0, 0.0, 0.0, 0], [14.0, -0.2, 0.1, 0]])
    f = str(tmp_path / "veh-01-01-2026-run1.csv")
    p = replace(PS, net_buoyancy_z=0.0)
    _flight(f, p, lag=0.5, profile=truth, seconds=240, seed=3, noise=0.005)
    mounts = {"dvl": {"position_m": np.array([.25, 0, .1]), "track": "bottom", "lag_s": 0.5}}
    dc = DatasetConfig(10.0, lever_arms=mounts, sensor_noise={"dvl": 0.01})
    r = estimate_profile([f], p, V, dc, 6.0)
    want = current_at_depth(truth, r["nodes"])[:, :2]
    seen = np.max(r["se"], axis=1) < 0.03
    assert seen.sum() >= 2 and np.abs(r["current"] - want)[seen].max() < 0.03
    assert r["error_with_current"] < 0.5 * r["error_still_water"]
    write_profiles([r], str(tmp_path / "currents.csv"), "the truth")
    by = read_currents_file(str(tmp_path / "currents.csv"))
    run = load_run(f, DatasetConfig(10.0, current_by_file=by, lever_arms=mounts))
    assert run.current_body.shape == (run.n_samples, 3) and np.ptp(run.current_body[:, 0]) > 0


def test_a_profile_needs_a_depth_sensor(tmp_path):
    f = str(tmp_path / "veh-01-01-2026-run1.csv")
    _flight(f, PS, seconds=5)
    pd.read_csv(f).drop(columns="depth_main").to_csv(f, index=False)
    with pytest.raises(ValueError, match="needs a depth sensor"):
        load_run(f, DatasetConfig(10.0, current_by_file=(("veh-01-01-2026-run1.csv", ((0, 0, 0, 0), (9, .1, 0, 0))),)))


# ------------------------------------------------------------------ ingesting a DVL that writes 0 without bottom lock

def _dvl_csv(tmp_path):
    """60 s at 10 Hz, a DVL at 5 Hz (empty cells between), bottom lock lost from 20 to 25 s and written as zeros."""
    n = 600
    t = np.arange(n) * .1
    w = .4 * np.sin(t / 4)
    depth = 5 + np.cumsum(np.r_[0, w[:-1]]) * .1
    df = pd.DataFrame({"time": 1.7e9 + t, "u": .8 + .1 * np.sin(t / 5), "v": .05 * np.cos(t / 6), "w": w, "var": 0.0,
                       "p": 0.0, "q": 0.0, "r": 0.0, "qx": 0.0, "qy": 0.0, "qz": 0.0, "qw": 1.0, "depth": depth,
                       "Fx": 20 + 3 * np.sin(t / 5), "Fy": 0.0, "Fz": 60 * w, "Tx": 0.0, "Ty": 0.0, "Tz": 0.0})
    lost = (t >= 20) & (t < 25)
    df.loc[lost, ["u", "v", "w"]] = 0.0
    df.loc[lost, "var"] = 1.0
    df.loc[1::2, ["u", "v", "w"]] = np.nan
    raw = tmp_path / "raw"
    raw.mkdir(exist_ok=True)
    df.to_csv(raw / "veh_2026-01-01.csv", index=False)
    return df, {"vehicle": "veh", "source": {"files": str(raw / "*.csv")}, "time": {"column": "time", "unit": "s"},
                "resample_hz": 10, "session_date": {"from": "filename", "pattern": r"(\d{4}-\d{2}-\d{2})", "format": "%Y-%m-%d"},
                "frame": "frd",
                "body_velocity": {"columns": {k: k for k in "uvwpqr"}, "linear_unit": "m/s", "angular_unit": "rad/s",
                                  "linear_gaps": "keep"},
                "orientation": {"quaternion": {"x": "qx", "y": "qy", "z": "qz", "w": "qw"}},
                "depth": {"name": "main", "column": "depth"},
                "wrench": {"columns": {k: k for k in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")}}}


def _ingested(tmp_path, spec, name):
    import glob
    import json
    import yaml
    from data_ingestion import ingest, load_ingest_spec
    (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(spec))
    out = tmp_path / name
    ingest(load_ingest_spec(str(tmp_path / f"{name}.yaml")), str(out))
    frames = [pd.read_csv(f) for f in sorted(glob.glob(str(out / "*.csv")))]
    return frames, json.loads((out / "ingest_report.json").read_text())


def test_zeros_without_lock_are_dropped_and_the_scale_applied(tmp_path):
    df, spec = _dvl_csv(tmp_path)
    (plain,), _ = _ingested(tmp_path, spec, "plain")
    assert (plain.Bu[200:250].dropna() == 0).all() and plain.Bu[200:250].notna().sum() == 25   # read as standing still
    spec["body_velocity"].update(linear_drop_when=[{"column": "var", "above": 0.99}], linear_scale=1.05)
    (got,), rep = _ingested(tmp_path, spec, "fixed")
    assert got.Bu[200:250].isna().all()
    ok = plain.Bu.notna() & ~plain.index.isin(range(200, 250))
    assert got.Bu.notna().equals(ok) and np.allclose(got.Bu[ok], 1.05 * plain.Bu[ok])
    dvl = rep["files"][0]["sensors"]["dvl"]
    assert dvl["dropped"] == {"by_drop_when": 25} and dvl["scale"] == 1.05


def test_a_slower_dvl_is_compared_with_depth_fairly(tmp_path):
    """Its empty samples used to count as 0 m/s, so a perfect 5 Hz DVL on a 10 Hz grid read as half the depth's rate."""
    import sensor_ingest as si
    n, t = 600, np.arange(600) * .1
    v = np.zeros((n, 3))
    v[:, 2] = .4 * np.sin(t / 4)
    depth, R = np.cumsum(v[:, 2]) * .1, np.tile(np.eye(3), (n, 1, 1))
    full = si.dvl_vs_depth(t, depth, R, v)
    v[1::2] = np.nan
    half = si.dvl_vs_depth(t, depth, R, v)
    assert "warning" not in half and half["slope"] == pytest.approx(full["slope"], abs=0.01)


def test_excluding_by_the_depth_sensors_own_reading(tmp_path):
    df, spec = _dvl_csv(tmp_path)
    spec["exclude_samples"] = [{"column": "depth", "below": 5.5}]
    frames, _ = _ingested(tmp_path, spec, "deep")
    from data_ingestion import load_ingest_spec
    # in a ROS bag the depth is read off the grid; the rule needs it on the grid too
    assert "depth" in load_ingest_spec(str(tmp_path / "deep.yaml")).span_exempt_columns()
    assert frames and all(f.depth_main.min() >= 5.5 for f in frames)


@pytest.mark.parametrize("bad,why", [({"linear_drop_when": [{"column": "var", "above": 1}], "linear_gaps": "interpolate"}, "keep"),
                                     ({"linear_scale": 0}, "greater than 0")])
def test_bad_dvl_options_are_refused(tmp_path, bad, why):
    from data_ingestion import VelocitySpec
    with pytest.raises(ValueError, match=why):
        VelocitySpec(columns={k: k for k in "uvwpqr"}, linear_unit="m/s", angular_unit="rad/s", **bad)


def test_currents_file_beside_the_logs_is_not_read_as_a_recording(tmp_path):
    # estimate-current writes <logs>/currents.csv and calibrate uses it from there; the real data checks refused the folder
    import subprocess
    from data_split import discover_csv_files
    from objective import REQUIRED_COLUMNS
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    names = ["sea-01-12-2026-run1.csv", "sea-02-12-2026-run1.csv"]
    for n in names:
        pd.DataFrame({c: np.full(50, 1.0 if c == "qw" else 0.0) for c in REQUIRED_COLUMNS}).to_csv(tmp_path / n, index=False)
    checks = [[sys.executable, os.path.join(here, f), "--data-dir", str(tmp_path)] for f in ("check_schema.py", "check_data_integrity.py")]
    run = lambda: [(r.returncode, r.stdout) for r in (subprocess.run(c, cwd=here, capture_output=True, text=True) for c in checks)]
    before = run()
    assert [rc for rc, _ in before] == [0, 0]
    pd.DataFrame({"file": names, "vx_mps": .1, "vy_mps": 0., "vz_mps": 0.}).to_csv(tmp_path / "currents.csv", index=False)
    assert run() == before
    assert [os.path.basename(f) for f in discover_csv_files(str(tmp_path))[0]] == names
