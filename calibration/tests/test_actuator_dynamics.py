"""actuator_dynamics.py (#100 Part 4): per-thruster time constants, slew limits, dead zones and scales, applied to the
logged per-thruster thrust before it is allocated to the wrench."""
import os

import numpy as np
import pytest
import yaml

import actuator_dynamics as ad
from dynamics_model import apply_thruster_lag

REF = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "raw",
                   "Bluerov2_trajectory_dataset", "dataset", "odom-12-01-2024-run1.csv")
COLS = [f"thrust{i}" for i in range(1, 9)]


def _dyn(**kw):
    block = {"thrusters": {"preset": "bluerov2_heavy", "frame": "reference"}, "columns": COLS, "source": "test", **kw}
    return ad.from_spec({"thruster_dynamics": block})


def _commands(n=400, seed=0):
    rng = np.random.default_rng(seed)
    steps = np.repeat(rng.uniform(-30, 30, size=(n // 20, 8)), 20, axis=0)
    return steps + rng.normal(0, 1, size=steps.shape)


def test_equal_time_constants_are_the_shared_lag_on_the_wrench():
    d = _dyn(time_constant_s=0.15)
    c = _commands()
    shared = apply_thruster_lag(c @ d.allocation.T, 0.15, 0.1)
    assert np.allclose(d.wrench(c, 0.1), shared, atol=1e-9)
    assert np.allclose(_dyn().wrench(c, 0.1), c @ d.allocation.T)   # nothing given: the logged thrusts as they are


def test_each_thruster_follows_its_own_time_constant():
    tau = [0.05, 0.1, 0.2, 0.4, 0.05, 0.1, 0.2, 0.4]
    d = _dyn(time_constant_s=tau)
    c = np.zeros((60, 8))
    c[10:] = 10.0                       # a step at 1 s
    y = d.applied_thrust(c, 0.1)
    for j, t in enumerate(tau):
        want = apply_thruster_lag(c[:, j:j + 1], t, 0.1)[:, 0]
        assert np.allclose(y[:, j], want)
    assert y[11, 0] > y[11, 3]          # the fast one is ahead


def test_slew_dead_zone_and_scale():
    c = np.zeros((40, 8))
    c[5:] = 20.0
    big = _dyn(time_constant_s=0.1, slew_n_per_s=1e9)          # a slew limit nothing reaches: the lag alone
    assert np.allclose(big.applied_thrust(c, 0.1), _dyn(time_constant_s=0.1).applied_thrust(c, 0.1), atol=0.05)
    slow = _dyn(slew_n_per_s=50.0).applied_thrust(c, 0.1)    # 20 N at 50 N/s: 0.4 s, a straight ramp
    assert np.all(np.diff(slow[:, 0]) <= 50.0 * 0.1 + 1e-9) and slow[5 + 6, 0] == pytest.approx(20.0)
    dz = _dyn(dead_zone_n=2.0).applied_thrust(np.full((3, 8), 1.5), 0.1)
    assert np.all(dz == 0.0)
    worn = _dyn(scale=[1, 1, 1, 0.6, 1, 1, 1, 1]).applied_thrust(np.full((3, 8), 10.0), 0.1)
    assert worn[0, 3] == pytest.approx(6.0) and worn[0, 0] == pytest.approx(10.0)


def test_the_block_is_checked():
    for bad, words in (({"source": ""}, "no source"), ({"columns": COLS[:7]}, "7 columns for 8"),
                       ({"time_constant_s": [0.1] * 3}, "one per thruster"), ({"scale": 0.0}, "above 0"),
                       ({"bogus": 1}, "unknown key")):
        with pytest.raises(ValueError, match=words):
            _dyn(**bad)


@pytest.mark.skipif(not os.path.exists(REF), reason="needs the reference BlueROV2 dataset (data/download_dataset.sh)")
def test_the_reference_logs_load_their_thrusts_and_a_wrong_layout_is_refused(tmp_path):
    """On the tank's logs, thrust1..8 through the BlueROV2 Heavy's reference layout is the logged wrench; the run carries
    them and per-thruster dynamics drive it. Columns in the wrong order are refused."""
    from dataclasses import replace
    from objective import DatasetConfig, load_run, with_thruster_lag
    from optimizer import initial_parameters, load_vehicle_spec
    spec_raw = yaml.safe_load(open("vehicle_spec.yaml"))
    spec_raw["thruster_dynamics"] = {"thrusters": {"preset": "bluerov2_heavy", "frame": "reference"}, "columns": COLS,
                                     "time_constant_s": 0.2, "source": "test"}
    path = tmp_path / "spec.yaml"
    yaml.safe_dump(spec_raw, open(path, "w"))
    spec = load_vehicle_spec(str(path))
    off = tuple(spec_raw["data_conventions"]["torque_reference_offset_m"])
    dc = DatasetConfig(10.0, off, thruster_dynamics=spec.vehicle.thruster_dynamics)
    run = load_run(REF, dc)
    assert run.thrusts.shape == (run.n_samples, 8)
    p = replace(initial_parameters(spec), thruster_time_constant_s=0.0)
    lagged = with_thruster_lag(run, p).forces_torques
    shared = apply_thruster_lag(run.forces_torques, 0.2, run.dt)   # equal constants: the shared lag, same reference point
    assert np.allclose(lagged, shared, atol=2e-3)   # the logs match the layout to the 1 mN they were rounded to
    wrong = replace(spec.vehicle.thruster_dynamics, columns=tuple(COLS[::-1]))
    with pytest.raises(ValueError, match="doesn't turn"):
        load_run(REF, DatasetConfig(10.0, off, thruster_dynamics=wrong))


def test_a_simulator_stepping_wrenches_gets_the_same_dynamics():
    """ThrusterStepper (arena_core, so fleet and escort): equal time constants are dynamics_model.ThrusterLag; one slow
    thruster makes the wrench it is in lag behind; the stepped path is the logged-thrust path for the same thrusts."""
    from dynamics_model import ThrusterLag
    d = _dyn(time_constant_s=0.2)
    st, lag = ad.ThrusterStepper(d), ThrusterLag()
    rng = np.random.default_rng(1)
    for _ in range(50):
        tau = rng.normal(0, 20, 6)
        assert np.allclose(st.step(tau, 0.1), lag.step(tau, 0.2, 0.1), atol=1e-9)
    tau_s = [1.0] + [0.05] * 7          # a slow horizontal thruster: yaw comes from those
    slow = ad.ThrusterStepper(_dyn(time_constant_s=tau_s))
    st2 = ad.ThrusterStepper(_dyn(time_constant_s=0.05))
    yaw = np.array([0, 0, 0, 0, 0, 5.0])
    a = [slow.step(yaw, 0.1)[5] for _ in range(5)]
    b = [st2.step(yaw, 0.1)[5] for _ in range(5)]
    assert a[-1] < b[-1]
    d3 = _dyn(time_constant_s=tau_s, slew_n_per_s=40.0)
    st3 = ad.ThrusterStepper(d3)
    cmd = np.linalg.pinv(st3.A) @ yaw
    stepped = np.array([st3.step(yaw, 0.1) for _ in range(60)])
    logged = d3.applied_thrust(np.vstack([np.zeros(8), np.tile(cmd, (60, 1))]), 0.1)[1:] @ st3.A.T
    assert np.allclose(stepped, logged, atol=1e-6)
    assert stepped[0, 5] < 0.5 * yaw[5] and stepped[-1, 5] == pytest.approx(yaw[5], rel=1e-3)   # it ramps, then holds


@pytest.mark.skipif(not os.path.exists(REF), reason="needs the reference BlueROV2 dataset (data/download_dataset.sh)")
def test_the_simulator_reports_replay_strathes_model_with_the_descriptions_dynamics(tmp_path):
    """fit-sim, export-sim and the Stonefish commands score "Strathe's own model" too: with --spec it has the same
    per-thruster dynamics the calibration had; without, or with no block, the plain logged wrench."""
    import shutil
    from simfit import core
    data = tmp_path / "data"
    data.mkdir()
    src = os.path.dirname(REF)
    names = sorted(f for f in os.listdir(src) if f.startswith("odom-12-01-2024") or f.startswith("odom-19-02-2024"))
    for f in (names[0], names[-1]):
        shutil.copy(os.path.join(src, f), data / f)
    raw = yaml.safe_load(open("vehicle_spec.yaml"))
    plain, block = tmp_path / "plain.yaml", tmp_path / "block.yaml"
    yaml.safe_dump(raw, open(plain, "w"))
    raw["thruster_dynamics"] = {"thrusters": {"preset": "bluerov2_heavy", "frame": "reference"}, "columns": COLS,
                                "time_constant_s": 0.2, "source": "test"}
    yaml.safe_dump(raw, open(block, "w"))
    runs = {k: core.load_runs(str(data), ["19-02-2024"], None if k is None else str(k))[0][0] for k in (None, plain, block)}
    assert runs[None].thrusts is None and runs[plain].thrusts is None
    assert runs[block].thrusts.shape[1] == 8
    assert np.array_equal(runs[block].forces_torques, runs[None].forces_torques)   # what the simulators are driven by
    raw["thruster_dynamics"]["columns"] = COLS[::-1]
    yaml.safe_dump(raw, open(block, "w"))
    with pytest.raises(core.SimFitError, match="doesn't turn"):
        core.load_runs(str(data), ["19-02-2024"], str(block))
