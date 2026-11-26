"""#100 Part 2: the model flying its own attitude. One integrator (fast_dynamics.simulate_own_attitude) for the fit's
flights, validation and fit-sim; the geodesic attitude error; a known truth whose rates and attitude agree."""
import os
import sys

import numpy as np
import pandas as pd
from scipy.spatial.transform import Rotation

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stress"))


def test_the_geodesic_error_is_the_angle_of_the_rotation_between_two_attitudes():
    from validation import geodesic_deg
    rng = np.random.default_rng(0)
    q = Rotation.random(50, random_state=1)
    for deg in (0.0, 0.5, 30.0, 90.0, 179.0):
        axis = rng.normal(size=(50, 3))
        axis /= np.linalg.norm(axis, axis=1, keepdims=True)
        p = q * Rotation.from_rotvec(np.radians(deg) * axis)
        assert np.allclose(geodesic_deg(p.as_quat(), q.as_quat()), deg, atol=1e-5)
    # the same attitude written as -q: no error
    assert np.allclose(geodesic_deg(-q.as_quat(), q.as_quat()), 0.0, atol=1e-5)


def test_validation_and_fit_sim_fly_the_one_integrator(tmp_path):
    """validation.free_run and simfit's strathe_free_run are fast_dynamics.simulate_own_attitude with their own start
    velocity: the same attitude and velocity, and NaN (fit-sim) or None (validation) once it diverges."""
    from dataclasses import replace
    import synthetic_96 as S
    import validation as V
    from fast_dynamics import simulate_own_attitude
    from objective import DatasetConfig, load_run
    from optimizer import load_vehicle_spec
    from simfit.core import strathe_free_run
    from test_measurements import truth_frame
    df, _, _ = truth_frame(n=300, seed=2)
    src = tmp_path / "synth-01-10-2026-run1.csv"
    df.to_csv(src, index=False)
    run = load_run(str(src), DatasetConfig(sampling_rate_hz=10))
    spec = load_vehicle_spec(S.SPEC_BLUEROV2)
    p = S.load_params(S.TRUTH_BLUEROV2)
    q, v, z, bad = simulate_own_attitude(p, spec.vehicle, run, 20, 100, run.real_nu[20])
    assert bad is None
    rpy, vel, sink = V.free_run(p, spec.vehicle, run, 20, 100, full=True)
    assert np.array_equal(rpy, Rotation.from_quat(q).as_euler("xyz")) and np.array_equal(vel, v)
    assert np.array_equal(sink, z)
    Vs, Qs = strathe_free_run(p, spec.vehicle, run, 20, 100)
    assert np.array_equal(Vs, v) and np.array_equal(Qs, q)
    wild = replace(p, Kp=400.0, Mq=200.0)   # damping the wrong way, and strong: it diverges
    assert V.free_run(wild, spec.vehicle, run, 20, 100) is None
    Vs, Qs = strathe_free_run(wild, spec.vehicle, run, 20, 100)
    _, _, _, bad = simulate_own_attitude(wild, spec.vehicle, run, 20, 100, run.real_nu[20])
    assert bad is not None and np.isnan(Vs[bad + 1:]).all() and np.isfinite(Vs[:bad + 1]).all()


def test_a_truth_flying_its_own_attitude_logs_an_attitude_its_rates_explain(tmp_path):
    """synthetic_96 attitude: own. The logged orientation is the one the truth's own rates turn it through (to the
    integration's sub-sample error); the default, teacher-forced truth's isn't. The upright truth tilts less than the
    description's values do."""
    import synthetic_96 as S
    import synthetic_100 as T
    from test_measurements import truth_frame
    df, _, _ = truth_frame(n=600, seed=5)
    src = tmp_path / "synth-01-10-2026-run1.csv"
    df.to_csv(src, index=False)
    upright = T.write_truth(0, str(tmp_path / "t"), upright=True)
    plain = T.write_truth(0, str(tmp_path / "t"))

    def mismatch(folder, truth=upright, **opt):
        S.truth_dataset(str(tmp_path / folder), [str(src)], truth_path=truth, sensors={"dvl": {}, "gyro": {}, **opt})
        d = pd.read_csv(tmp_path / folder / "data" / src.name)
        R = Rotation.from_quat(d[["qx", "qy", "qz", "qw"]].to_numpy())
        turned = (R[:-1].inv() * R[1:]).as_rotvec() * 10.0          # rad/s, from the logged attitude
        w = d[["Bp", "Bq", "Br"]].to_numpy()
        mid = 0.5 * (w[:-1] + w[1:])
        return np.abs(turned - mid).mean() / np.abs(mid).mean(), np.abs(R.as_euler("xyz", degrees=True)[:, :2]).max()

    own, worst = mismatch("own", attitude="own")
    forced, _ = mismatch("forced")
    assert own < 0.05 < forced
    _, worst_plain = mismatch("plain", truth=plain, attitude="own")
    assert worst < 0.6 * worst_plain


def test_attitude_flights_fits_on_with_the_model_flying_its_own_attitude(tmp_path, monkeypatch):
    """`--attitude flights` on a vehicle without fins: a second stage with 10 s flights scored, recorded in
    metrics.json (objective.attitude, attitude_flights); the default leaves the fit as it was. The stage for a lab's
    measured values, which fits on after it, is told to score the flights too."""
    import json
    import run_calibration as rc
    from optimizer import CalibrationConfig, initial_parameters, load_vehicle_spec
    from run_calibration import PipelineConfig, run_pipeline
    spec = load_vehicle_spec("vehicle_spec.yaml")
    generic = initial_parameters(spec)
    free = {"Kp"}
    out, told, stage = {}, [], rc.prior_stage
    monkeypatch.setattr(rc, "prior_stage", lambda *a, flights=False: (told.append(flights), stage(*a, flights=flights))[1])
    for mode in ("logged", "flights"):
        cc = CalibrationConfig(max_nfev=10, eval_workers=1, horizon_samples=20,
                               fixed_params={n: float(getattr(generic, n)) for n in generic.param_names if n not in free})
        run_pipeline(PipelineConfig(data_dir="synth_test_data", spec_path="vehicle_spec.yaml",
                                    output_dir=str(tmp_path / mode), sampling_rate_hz=10.0, heldout_dates=["03-03-2024"],
                                    heldout_fraction=0.2, calibration_config=cc, workers=1, attitude=mode))
        out[mode] = json.load(open(tmp_path / mode / "metrics.json"))
    assert told == [False, True]
    assert out["logged"]["objective"]["attitude"] == "logged" and "attitude_flights" not in out["logged"]
    a = out["flights"]["attitude_flights"]
    assert out["flights"]["objective"]["attitude"] == "flights"
    assert a["flights"] > 0 and a["flight_stage"]["nfev"] > 0 and "own attitude" in " ".join(a["plain"])


def test_the_report_says_what_the_attitude_stage_did():
    from calibration_report import attitude_section
    assert attitude_section({"objective": {}}) == []
    text = "".join(attitude_section({"attitude_flights": {"flights": 12, "plain": ["went on with 12 flights of 10 s"],
                                                          "flight_stage": {"converged": False, "nfev": 100}}}))
    assert "12 flights" in text and "whole budget (100" in text and "opt-in" in text
    # finished from its checkpoint after an interruption: its stage file only says the stage started
    text = "".join(attitude_section({"attitude_flights": {"flights": 12, "plain": [],
                                                          "flight_stage": {"converged": False, "started": True}}}))
    assert "started but didn't finish" in text and "None" not in text


def test_attitude_flights_goes_on_when_the_first_fit_runs_out_of_budget(tmp_path):
    """A first stage that doesn't converge goes on to the flight stage from its best start, as a fin vehicle's does
    (before, it stopped there and the fit was the logged-attitude one). If that runs out too, the checkpoint finisher
    records that the flight stage started."""
    import json
    import finalize_checkpoint
    from optimizer import CalibrationConfig, RestartsFailed, initial_parameters, load_vehicle_spec
    from run_calibration import ATTITUDE_STAGE_FILE, PipelineConfig, make_checkpoint_callback, run_pipeline
    spec = load_vehicle_spec("vehicle_spec.yaml")
    generic = initial_parameters(spec)
    free = {"Kp", "Mq", "Xu", "Nr"}
    out = tmp_path / "out"
    out.mkdir()
    ck = out / "checkpoint.yaml"
    cc = CalibrationConfig(max_nfev=2, eval_workers=1, horizon_samples=20, n_restarts=1,
                           on_iteration=make_checkpoint_callback(str(ck)),   # as strathe calibrate does
                           fixed_params={n: float(getattr(generic, n)) for n in generic.param_names if n not in free})
    try:
        run_pipeline(PipelineConfig(data_dir="synth_test_data", spec_path="vehicle_spec.yaml", output_dir=str(out),
                                    sampling_rate_hz=10.0, heldout_dates=["03-03-2024"], heldout_fraction=0.2,
                                    calibration_config=cc, workers=1, attitude="flights", checkpoint_path=str(ck)))
        finished = False
    except RestartsFailed:
        finished = True
    stage = json.load(open(out / ATTITUDE_STAGE_FILE))
    assert stage["flights"] > 0 and stage["flight_stage"]["started"]
    assert not finished or stage["flight_stage"]["nfev"] > 0   # "whole budget (N evaluations)" in the report
    if finished:   # the flight stage ran out too: finish from its checkpoint, as strathe calibrate does
        assert finalize_checkpoint.main(["--checkpoint", str(ck), "--data-dir", "synth_test_data", "--spec",
                                         "vehicle_spec.yaml", "--heldout-dates", "03-03-2024", "--output-dir",
                                         str(out)]) == 0
    m = json.load(open(out / "metrics.json"))
    assert m["objective"]["attitude"] == "flights" and m["attitude_flights"]["flights"] == stage["flights"]
