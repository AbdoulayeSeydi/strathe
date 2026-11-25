"""identifiability.py (#100 Part 1): the block sandwich gets the right width when residuals are correlated in time,
and the labels follow their rules."""
import numpy as np
import pytest

import identifiability as ID


def _ar1(n, phi, rng):
    e = np.empty(n)
    e[0] = rng.normal()
    for k in range(1, n):
        e[k] = phi * e[k - 1] + np.sqrt(1 - phi ** 2) * rng.normal()
    return e


def test_the_block_sandwich_covers_with_ar1_residuals_and_the_naive_one_does_not():
    """A straight line fitted to a slowly varying input with AR(1) noise (phi 0.9): independent-residual intervals are
    far too narrow; the block sandwich's cover the truth about 95% of the time."""
    rng = np.random.default_rng(0)
    n, rows_per_run, block = 1200, 600, 60
    hits = {"naive": 0, "block": 0}
    trials = 300
    for _ in range(trials):
        t = np.linspace(0, 1, n)
        X = np.c_[np.ones(n), np.sin(6 * t)]          # rows in time order, like a recording's residuals
        y = X @ np.array([1.0, 2.0]) + 0.3 * _ar1(n, 0.9, rng)
        b = np.linalg.lstsq(X, y, rcond=None)[0]
        e = y - X @ b
        J = -X                                         # d(residual)/d(beta)
        se_n = np.sqrt(np.diag(ID.naive_cov(J, e)))
        cov_b, _ = ID.block_sandwich_cov(J, e, [rows_per_run, rows_per_run], block)
        se_b = np.sqrt(np.diag(cov_b))
        hits["naive"] += abs(b[1] - 2.0) <= ID.Z95 * se_n[1]
        hits["block"] += abs(b[1] - 2.0) <= ID.Z95 * se_b[1]
    assert hits["naive"] / trials < 0.75
    assert 0.88 <= hits["block"] / trials <= 0.99


def test_blocks_must_add_up_to_the_residuals():
    with pytest.raises(ValueError, match="add up"):
        ID.block_sandwich_cov(np.ones((10, 1)), np.ones(10), [4, 4], 2)


def _fake(n_rows=600, p=4, seed=1):
    rng = np.random.default_rng(seed)
    J = rng.normal(size=(n_rows, p))
    J[:, 3] *= 1e-6                                    # a parameter the data barely moves with
    return J, 0.1 * rng.normal(size=n_rows)


def test_labels_follow_their_rules():
    J, e = _fake()
    names = ["a", "b", "c", "d"]
    x = np.array([0.5, 0.0, 0.5, 0.5])                 # b sits on its lower limit
    lb, ub = np.zeros(4), np.ones(4)
    r = ID.per_parameter(names, x, lb, ub, J, e, [300, 300], 10.0, weak_members=["c"])["parameters"]
    assert r["a"]["label"] == "identified" and "ci95" in r["a"]
    assert r["b"]["label"] == "at a limit" and "ci95" not in r["b"]
    assert r["c"]["label"] == "weak"
    assert r["d"]["label"] == "not seen" and "ci95" not in r["d"]


def test_a_prior_tighter_than_the_data_holds_the_value():
    J, e = _fake()
    r = ID.per_parameter(["a", "b", "c", "d"], np.full(4, 0.5), np.zeros(4), np.ones(4), J, e, [300, 300], 10.0,
                         priors={"a": {"value": 0.5, "sigma": 1e-9, "source": "bench"}})["parameters"]
    assert r["a"]["label"] == "held by a prior"


def _ar1_line(rng, n=1200, phi=0.9):
    t = np.linspace(0, 1, n)
    X = np.c_[np.ones(n), np.sin(6 * t)]
    return X, X @ np.array([1.0, 2.0]) + 0.3 * _ar1(n, phi, rng)


def test_a_measured_prior_narrows_the_interval_as_it_should_and_it_still_covers():
    """A straight line with AR(1) noise and a measurement of the slope with the data's own uncertainty: weighed with
    prior_scales, the estimate lands between the two, the interval narrows to about 1/sqrt(2) and covers no worse."""
    rng = np.random.default_rng(3)
    runs, rate = [600, 600], 1.0                      # 10 s blocks at 1 Hz x 6 axes = 60 rows
    widths, hits, data_hits, shares = [], 0, 0, []
    for _ in range(300):
        X, y = _ar1_line(rng)
        b = np.linalg.lstsq(X, y, rcond=None)[0]
        J, e = -X, y - X @ b
        se = np.sqrt(np.diag(ID.block_sandwich_cov(J, e, runs, 60)[0]))
        sigma = 0.045                                 # about the slope's own standard error
        v = 2.0 + sigma * rng.normal()
        s = ID.prior_scales(J, e, runs, rate)
        w = s[1] ** 2 / sigma ** 2
        post = np.linalg.solve(X.T @ X + np.diag([0, w]), X.T @ y + np.array([0, w * v]))
        r = y - X @ post
        sep = np.sqrt(np.diag(ID.block_sandwich_cov(J, r, runs, 60, np.array([np.inf, sigma]), np.array([0.0, s[1]]))[0]))
        expected = 1 / np.sqrt(1 + (se[1] / sigma) ** 2)
        widths.append(sep[1] / se[1] / expected)
        shares.append(((post[1] - v) / (b[1] - v)) / (sigma ** 2 / (sigma ** 2 + se[1] ** 2)))
        hits += abs(post[1] - 2.0) <= ID.Z95 * sep[1]
        data_hits += abs(b[1] - 2.0) <= ID.Z95 * se[1]
    assert np.median(widths) == pytest.approx(1.0, abs=0.05)      # narrows by what the two uncertainties say
    assert np.median(shares) == pytest.approx(1.0, abs=0.02)      # and moves that far toward the measurement
    assert data_hits <= hits <= 0.99 * 300                        # covers no worse than the data's own interval


def test_without_priors_nothing_changes_and_a_very_tight_one_does_not_swamp_the_rest():
    J, e = _fake()
    names, x, lb, ub = ["a", "b", "c", "d"], np.full(4, 0.5), np.zeros(4), np.ones(4)
    plain = ID.per_parameter(names, x, lb, ub, J, e, [300, 300], 10.0)["parameters"]
    empty = ID.per_parameter(names, x, lb, ub, J, e, [300, 300], 10.0, priors={}, prior_weights={})["parameters"]
    assert plain == empty and "se_data" not in plain["a"]
    tight = ID.per_parameter(names, x, lb, ub, J, e, [300, 300], 10.0, prior_weights={"a": 0.1},
                             priors={"a": {"value": 0.5, "sigma": 1e-12, "source": "bench"}})["parameters"]
    assert tight["a"]["se"] == pytest.approx(1e-12, rel=0.01) and tight["a"]["se_data"] == plain["a"]["se"]
    assert tight["b"]["se"] == pytest.approx(plain["b"]["se"], rel=0.2)


def test_a_prior_the_fit_did_not_use_is_not_in_the_interval():
    from automated_identifiability_report import obj_priors
    assert obj_priors({"objective": {"priors": None}}) == ({}, {})
    old = {"objective": {"priors": {"priors": {"Nr": {"sigma": 1.0}}, "noise": {"scale": 0.3}}}}
    assert obj_priors(old)[1] == {"Nr": 0.3}          # a calibration from before the weights were per value


def test_a_fit_that_did_not_converge_gets_no_intervals():
    J, e = _fake()
    r = ID.per_parameter(["a", "b", "c", "d"], np.full(4, 0.5), np.zeros(4), np.ones(4), J, e, [300, 300], 10.0,
                         converged=False)
    assert not any("ci95" in v for v in r["parameters"].values())
    assert r["method"]["converged"] is False


def _spec_with(tmp_path, priors):
    import yaml
    raw = yaml.safe_load(open("vehicle_spec.yaml"))
    raw["priors"] = priors
    p = tmp_path / "spec.yaml"
    yaml.safe_dump(raw, open(p, "w"))
    return str(p)


def test_a_prior_needs_a_source_and_a_known_parameter(tmp_path):
    from optimizer import load_vehicle_spec, spec_priors
    ok = load_vehicle_spec(_spec_with(tmp_path, {"Ieff_yaw": {"value": 0.3, "sigma": 0.02, "source": "CAD, 2026"}}))
    assert spec_priors(ok)["Ieff_yaw"]["source"] == "CAD, 2026"
    for bad, msg in (({"Ieff_yaw": {"value": 0.3, "sigma": 0.02}}, "no source"),
                     ({"Ieff_yaw": {"value": 0.3, "sigma": 0.0, "source": "x"}}, "above 0"),
                     ({"wingspan": {"value": 1, "sigma": 1, "source": "x"}}, "isn't a calibrated parameter"),
                     ({"Ieff_yaw": {"value": 99.0, "sigma": 1, "source": "x"}}, "outside its limits")):
        with pytest.raises(ValueError, match=msg):
            load_vehicle_spec(_spec_with(tmp_path, bad))


def test_the_residual_noise_is_inflated_for_correlation_in_time():
    from run_calibration import residual_noise
    rng = np.random.default_rng(3)
    e = np.stack([_ar1(4000, 0.8, rng) for _ in range(6)], axis=1).ravel()   # time samples x 6 axes
    n = residual_noise([e])
    assert n["lag1_autocorrelation"] == pytest.approx(0.8, abs=0.05)
    assert n["inflation"] == pytest.approx(9.0, rel=0.25)                     # (1 + 0.8) / (1 - 0.8)
    assert n["scale"] == pytest.approx(n["rms"] * np.sqrt(n["inflation"]))


def test_a_tight_prior_pulls_its_parameter_to_the_measurement(tmp_path):
    """End to end on the synthetic logs (as test_objective_skill's pipeline test), Xu and Nr free, a tight prior on
    Nr away from where the data puts it: the fit ends at the measurement, and metrics.json says so."""
    import json
    import os
    from dynamics_model import CalibrationParameters
    from optimizer import CalibrationConfig, initial_parameters, load_vehicle_spec
    from run_calibration import PipelineConfig, run_pipeline
    spec = load_vehicle_spec("vehicle_spec.yaml")
    generic = initial_parameters(spec)
    lo, hi = spec.flat_calibration_targets["Nr"]["bounds"]
    target = lo + 0.3 * (hi - lo)
    path = _spec_with(tmp_path, {"Nr": {"value": target, "sigma": 1e-4 * (hi - lo), "source": "bench test"}})
    names = generic.param_names
    cc = CalibrationConfig(max_nfev=60, eval_workers=2, horizon_samples=20,
                           fixed_params={n: float(getattr(generic, n)) for n in names if n not in {"Xu", "Nr"}})
    out = tmp_path / "out"
    report = run_pipeline(PipelineConfig(data_dir="synth_test_data", spec_path=path, output_dir=str(out),
                                         sampling_rate_hz=10.0, heldout_dates=["03-03-2024"], heldout_fraction=0.2,
                                         calibration_config=cc, workers=1))
    assert report.calibrated_parameters.Nr == pytest.approx(target, abs=0.01 * (hi - lo))
    pri = json.load(open(os.path.join(out, "metrics.json")))["objective"]["priors"]
    assert pri["priors"]["Nr"]["source"] == "bench test" and abs(pri["moved"]["Nr"]["sigmas_from_prior"]) < 100
    assert set(pri["weights"]) == {"Nr"} and pri["weights"]["Nr"] > 0


def test_the_prior_stage_uses_the_path_that_applies_priors_even_with_parallel_restarts(monkeypatch):
    """calibrate_parallel's workers have no priors: with --parallel the stage used to ignore them."""
    import run_calibration as rc
    from types import SimpleNamespace as NS
    from optimizer import CalibrationConfig, initial_parameters, load_vehicle_spec
    spec = load_vehicle_spec("vehicle_spec.yaml")
    first = NS(parameters=initial_parameters(spec))
    monkeypatch.setattr("optimizer.spec_priors", lambda s: {"Nr": {"value": -1.0, "sigma": 0.1, "source": "x"}})
    monkeypatch.setattr(rc, "_prior_weights", lambda *a: {"Nr": 0.5})
    monkeypatch.setattr(rc, "residual_noise", lambda e: {"scale": 0.1})   # no recordings here
    monkeypatch.setattr(rc, "calibrate_parallel", lambda *a, **k: pytest.fail("ignores priors"))
    seen = {}

    def fake(loaded, runs, cc):
        seen["scale"] = cc.gaussian_prior_scale
        return first
    monkeypatch.setattr(rc, "calibrate", fake)
    cfg = NS(calibration_config=CalibrationConfig(), parallel=True, max_workers=2, checkpoint_path=None)
    _, info = rc.prior_stage(cfg, spec, [], first)
    assert seen["scale"] == {"Nr": 0.5} and info["weights"] == {"Nr": 0.5}


def test_the_report_lists_every_value_with_its_label_and_interval():
    from calibration_report import identifiability_table, priors_note
    ident = {"method": {"uncertainty": "block sandwich, 10 s blocks", "converged": True},
             "parameters": {"Nr": {"value": 1.2, "label": "identified", "sensitivity": 0.4, "se": 0.1, "ci95": [1.0, 1.4]},
                            "Xu": {"value": 0.0, "label": "at a limit", "sensitivity": 0.2, "se": 0.0}}}
    text = "\n".join(identifiability_table(ident))
    assert "1 to 1.4" in text and "pinned down by your data" in text and "at its limit: no interval" in text
    ident["method"]["converged"] = False
    assert "didn't converge" in "\n".join(identifiability_table(ident))
    m = {"objective": {"priors": {"priors": {"Nr": {"value": 1.0, "sigma": 0.1, "source": "bench"}},
                                  "noise": {"scale": 0.05}, "moved": {"Nr": {"after": 1.05, "sigmas_from_prior": 0.5}}}}}
    assert "bench" in priors_note(m) and "+0.5 sigma" in priors_note(m)
    assert priors_note({"objective": {"priors": None}}) is None


def test_the_sideways_still_truth_keeps_sway_roll_and_yaw_at_exactly_zero(tmp_path):
    """stress/synthetic_96 lateral_still (#100 K-not-seen): no sway force, roll or yaw torque, level roll and no starting
    v, p, r, so the truth's v, p and r stay exactly 0 and the sway, roll and yaw values can't be seen. Its surge, heave
    and pitch still move. (turn_scale 0 alone doesn't do this: coupling drives r.)"""
    import os
    import sys
    import pandas as pd
    from scipy.spatial.transform import Rotation
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stress"))
    import synthetic_96 as S
    from test_measurements import truth_frame
    df, _, _ = truth_frame(n=400, seed=3)
    src = tmp_path / "synth-01-10-2026-run1.csv"
    df.to_csv(src, index=False)
    S.truth_dataset(str(tmp_path / "ds"), [str(src)], sensors={"dvl": {}, "lateral_still": True})
    out = pd.read_csv(tmp_path / "ds" / "data" / src.name)
    for c in ("Fy", "Tx", "Tz", "Bv", "Bp", "Br"):
        assert np.all(out[c].to_numpy() == 0.0), c
    for c in ("Bu", "Bw", "Bq"):
        assert np.std(out[c].to_numpy()) > 1e-3, c
    roll = Rotation.from_quat(out[["qx", "qy", "qz", "qw"]].to_numpy()).as_euler("ZYX")[:, 2]
    assert np.abs(roll).max() < 1e-12
    S.truth_dataset(str(tmp_path / "ds2"), [str(src)], sensors={"dvl": {}, "turn_scale": 0.0})
    assert np.std(pd.read_csv(tmp_path / "ds2" / "data" / src.name)["Br"]) > 1e-3


def test_residuals_that_dont_line_up_give_labels_and_no_intervals():
    """A Jacobian and residuals of different lengths (a stand-in Jacobian, a residual function that changed): labels
    from J alone, no interval, and the report says why, instead of a crash."""
    rng = np.random.default_rng(3)
    J = rng.normal(size=(200, 2))
    out = ID.per_parameter(["a", "b"], np.array([0.5, 0.5]), np.zeros(2), np.ones(2), J, rng.normal(size=600), [600],
                           10.0)
    assert all("ci95" not in p for p in out["parameters"].values())
    assert out["method"]["converged"] is False and "line up" in out["method"]["no_intervals"]


def test_the_prior_stage_keeps_a_flight_stages_flights_in_the_fit(monkeypatch):
    """It ran with the flights cleared, so a fin vehicle's second stage was undone by a refit without them. They're back
    for this fit only: the weights are measured without them, and they're cleared after, even when the fit stops short."""
    import fin_fit
    import run_calibration as rc
    from types import SimpleNamespace as NS
    from optimizer import CalibrationConfig, initial_parameters, load_vehicle_spec
    spec = load_vehicle_spec("vehicle_spec.yaml")
    first = NS(parameters=initial_parameters(spec))
    monkeypatch.setattr("optimizer.spec_priors", lambda s: {"Nr": {"value": -1.0, "sigma": 0.1, "source": "x"}})
    monkeypatch.setattr(rc, "residual_noise", lambda e: {"scale": 0.1})
    monkeypatch.setattr("objective.joint_residuals", lambda *a: np.zeros(6))
    planned = lambda runs: ["_flights" in r.__dict__ for r in runs]   # noqa: E731
    monkeypatch.setattr(fin_fit, "plan_flights", lambda runs: [r.__dict__.update(_flights=1) for r in runs] and 1)
    seen = {}

    def weights(*a):
        seen["weights"] = planned(a[2])
        return {"Nr": 0.5}
    monkeypatch.setattr(rc, "_prior_weights", weights)
    cfg = NS(calibration_config=CalibrationConfig(), parallel=False, max_workers=2, checkpoint_path=None)
    for flights in (True, False):
        runs = [NS(), NS()]

        def fit(loaded, train, cc):
            seen["fit"] = planned(train)
            return first
        monkeypatch.setattr(rc, "calibrate", fit)
        _, info = rc.prior_stage(cfg, spec, runs, first, flights=flights)
        assert seen == {"weights": [False] * 2, "fit": [flights] * 2}
        assert info["flights"] is flights and planned(runs) == [False] * 2

    def stops(loaded, train, cc):
        raise KeyboardInterrupt
    monkeypatch.setattr(rc, "calibrate", stops)
    runs = [NS()]
    with pytest.raises(KeyboardInterrupt):
        rc.prior_stage(cfg, spec, runs, first, flights=True)
    assert planned(runs) == [False]


def test_the_report_says_the_intervals_leave_the_flights_out():
    from calibration_report import identifiability_table
    ident = {"method": {"flights_left_out": True}, "parameters": {}}
    assert any("leave" in x or "replayed recordings alone" in x for x in identifiability_table(ident))
    assert not any("replayed recordings alone" in x for x in identifiability_table({"method": {}, "parameters": {}}))
