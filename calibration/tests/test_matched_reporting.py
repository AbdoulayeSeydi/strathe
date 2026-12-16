"""A skill compares two errors, so both have to cover the same recordings: when the calibrated simulation blows up on
some of them, the no-motion baseline and the default values' error leave the same ones out. And the ingest report's
counts: one per exclusion rule, and the rows that are really in each CSV."""
import json
import os

import numpy as np
import pandas as pd
import pytest

import finalize_checkpoint
import objective
import run_calibration
from data_ingestion import ingest, load_ingest_spec
from data_split import discover_csv_files
from objective import DatasetConfig, load_run, skill_vs_zero, stable_rmse_by_dof, zero_baseline_rmse
from optimizer import CalibrationConfig, initial_parameters, load_vehicle_spec

CAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = load_vehicle_spec(os.path.join(CAL, "vehicle_spec.yaml"))
DEFAULT = initial_parameters(SPEC)
HELD = "03-03-2024"
FREE = {"Xu", "Nr"}


def _blow_up(monkeypatch, horizons=(None,)):
    """Only the calibrated values diverge, only on held-out run 2, and only at these prediction windows."""
    real = objective._raw_residuals

    def fake(params, run, vehicle, simulate_fn=None, horizon_samples=None):
        calibrated = not np.array_equal(params.to_vector(), DEFAULT.to_vector())
        if blow["on"] and calibrated and run.filepath.endswith(f"{HELD}-run2.csv") and horizon_samples in horizons:
            raise FloatingPointError("blew up")
        return real(params, run, vehicle, simulate_fn, horizon_samples)
    blow = {"on": False, "horizons": horizons}
    monkeypatch.setattr(objective, "_raw_residuals", fake)
    return blow


_FIT = {}


def _pipeline(tmp_path, monkeypatch, blow):
    from run_calibration import PipelineConfig, run_pipeline
    fit = run_calibration.calibrate

    def then_blow(*a, **k):      # the fit itself is stable; what it returns isn't, off the training recordings
        if "fit" not in _FIT:    # one real fit for this file's tests
            _FIT["fit"] = fit(*a, **k)
        blow["on"] = "horizons" in blow
        return _FIT["fit"]
    monkeypatch.setattr(run_calibration, "calibrate", then_blow)
    cc = CalibrationConfig(max_nfev=60, horizon_samples=20,
                           fixed_params={n: float(getattr(DEFAULT, n)) for n in DEFAULT.param_names if n not in FREE})
    run_pipeline(PipelineConfig(data_dir=os.path.join(CAL, "synth_test_data"), workers=1, sampling_rate_hz=10.0,
                                spec_path=os.path.join(CAL, "vehicle_spec.yaml"), output_dir=str(tmp_path),
                                heldout_dates=[HELD], heldout_fraction=0.2, calibration_config=cc,
                                torque_reference_offset_m=(0.0, 0.0, -0.085)))
    return json.load(open(tmp_path / "metrics.json", encoding="utf-8"))


def _held():
    return [load_run(f, DatasetConfig(10.0, (0.0, 0.0, -0.085)))
            for f in sorted(discover_csv_files(os.path.join(CAL, "synth_test_data"))[0]) if HELD in f]


def test_skill_is_read_against_the_recordings_the_calibration_survived(tmp_path, monkeypatch):
    m = _pipeline(tmp_path, monkeypatch, _blow_up(monkeypatch))
    sk, kept = m["skill_vs_zero"], _held()[:1]
    assert sk["diverged_heldout"] == {"full_replay": 1, "short_windows": 0, "runs": 2}
    assert np.allclose(sk["zero_heldout"], zero_baseline_rmse(kept))
    assert not np.allclose(sk["zero_heldout"], zero_baseline_rmse(_held()))
    assert np.allclose(sk["calibrated_heldout_full_replay"],
                       skill_vs_zero(m["per_dof"]["calibrated_heldout"], zero_baseline_rmse(kept)))
    # the short windows all survived: theirs still covers both recordings
    assert np.allclose(sk["zero_heldout_short_windows"], zero_baseline_rmse(_held()))
    # and so does what the report sets beside the calibrated error
    assert np.allclose(m["per_dof"]["default_heldout"], objective.rmse_by_dof(DEFAULT, kept[0], SPEC.vehicle))
    assert m["rmse"]["default_heldout"] == pytest.approx(objective.rmse_for_run(DEFAULT, kept[0], SPEC.vehicle))


def test_without_a_divergence_the_numbers_are_the_old_ones(tmp_path, monkeypatch):
    m = _pipeline(tmp_path, monkeypatch, {"on": False})
    sk, held = m["skill_vs_zero"], _held()
    assert sk["diverged_heldout"] == {"full_replay": 0, "short_windows": 0, "runs": 2}
    assert sk["zero_heldout"] == zero_baseline_rmse(held).tolist()
    assert "zero_heldout_short_windows" not in sk
    assert m["per_dof"]["default_heldout"] == run_calibration._average_rmse_by_dof(DEFAULT, held, SPEC.vehicle).tolist()
    assert m["rmse"]["default_heldout"] == objective.mean_run_rmse(DEFAULT, held, SPEC.vehicle)


def test_stable_recordings_are_the_ones_the_error_is_over(monkeypatch):
    blow = _blow_up(monkeypatch)
    blow["on"] = True
    held = _held()
    x = DEFAULT.to_vector()
    x[0] *= 1.1
    cal = type(DEFAULT).from_vector(x)
    err, kept = objective.rmse_by_dof_where_stable(cal, held, SPEC.vehicle)
    assert [r.filepath for r in kept] == [held[0].filepath]
    mean, diverged = stable_rmse_by_dof(cal, held, SPEC.vehicle)
    assert np.array_equal(err, mean) and diverged == 1
    err, kept = objective.rmse_by_dof_where_stable(cal, held[1:], SPEC.vehicle)
    assert np.isnan(err).all() and kept == []


def test_finishing_a_stopped_fit_matches_the_recordings_too(tmp_path, monkeypatch):
    blow = _blow_up(monkeypatch)
    blow["on"] = True
    x = DEFAULT.to_vector()
    x[0] *= 1.1
    ck = tmp_path / "checkpoint_best_so_far.json"
    ck.write_text(json.dumps({"best_parameters_so_far": dict(zip(DEFAULT.param_names, map(float, x))),
                              "best_cost_so_far": 1.0}))
    finalize_checkpoint.finalize(str(ck), os.path.join(CAL, "synth_test_data"), os.path.join(CAL, "vehicle_spec.yaml"),
                                 [HELD], str(tmp_path / "out"), 10.0, torque_offset=(0.0, 0.0, -0.085))
    m = json.load(open(tmp_path / "out" / "metrics.json", encoding="utf-8"))
    assert m["skill_vs_zero"]["diverged_heldout"]["full_replay"] == 1
    assert np.allclose(m["skill_vs_zero"]["zero_heldout"], zero_baseline_rmse(_held()[:1]))


def test_sensor_channel_skill_matches_the_recordings(monkeypatch):
    """The sensor suite's own table: still water, default and calibrated over the recordings the calibrated values
    survive; where the default values blow up too, their skill is read against what is left."""
    import measurements as ms
    from types import SimpleNamespace
    runs = [SimpleNamespace(i=i, _horizon=None) for i in range(3)]
    still, default, cal = [1.0, 2.0, 9.0], [0.5, None, 9.0], [0.2, 0.4, None]

    def channel(params, run, vehicle, horizon):
        v = {"default": default, "cal": cal}[params][run.i]
        if v is None:
            raise FloatingPointError("blew up")
        return {"depth.d": v}
    monkeypatch.setattr(ms, "channel_rmse", channel)
    monkeypatch.setattr(ms, "still_rmse", lambda run, horizon: {"depth.d": still[run.i]})
    fit = run_calibration.sensor_fit_summary("default", "cal", runs[:1], runs, None)
    assert fit["still_heldout"]["depth.d"] == pytest.approx(1.5)
    assert fit["skill_heldout"]["depth.d"] == pytest.approx(1 - 0.3 / 1.5)
    assert fit["default_heldout"]["depth.d"] == pytest.approx(0.5)
    assert fit["skill_heldout_default"]["depth.d"] == pytest.approx(1 - 0.5 / 1.0)


# ----------------------------------------------------------------- the ingest report

def _logged(tmp_path, extra, **exclude):
    from test_ingest_checks import _logged_force_spec
    d = pd.read_csv(os.path.join(CAL, "synth_test_data", f"odom-{HELD}-run1.csv")).iloc[:400].reset_index(drop=True)
    d.insert(0, "t", np.arange(len(d)) * 0.1)
    for k, v in extra.items():
        d[k] = v
    (tmp_path / "raw").mkdir(exist_ok=True)
    d.to_csv(tmp_path / "raw" / "2024-01-10_run.csv", index=False)
    return load_ingest_spec(_logged_force_spec(tmp_path, skip_checks=["force_direction"], **exclude))


def _alt():
    a = np.full(400, 0.5)
    a[:30], a[380:] = 0.01, 2.0
    return a


def test_each_exclusion_rule_keeps_its_own_count(tmp_path):
    spec = _logged(tmp_path, {"altitude": _alt(), "tension": np.r_[np.zeros(395), np.full(5, 9.0)]}, min_segment_s=5,
                   exclude_samples=[{"column": "altitude", "below": 0.065}, {"column": "altitude", "above": 1.0},
                                    {"column": "tension", "above": 5}])
    f = ingest(spec, str(tmp_path / "out"))["files"][0]
    assert f["excluded_by_rule"] == {"altitude below 0.065": 30, "altitude above 1": 20, "tension": 5}


@pytest.mark.parametrize("cut, rows", [(slice(0, 30), [370]), (slice(180, 200), [180, 200])])
def test_rows_out_is_what_was_written(tmp_path, cut, rows):
    a = np.full(400, 0.5)
    a[cut] = 0.0
    spec = _logged(tmp_path, {"altitude": a}, min_segment_s=5, exclude_samples=[{"column": "altitude", "below": 0.1}])
    files = ingest(spec, str(tmp_path / "out"))["files"]
    assert [f["rows_out"] for f in files] == rows
    assert [len(pd.read_csv(tmp_path / "out" / f["output"])) for f in files] == rows
