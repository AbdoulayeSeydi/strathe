"""
Thrusters other than the T200: `curve: t500` (the T200 dataset curve's shape scaled to the T500's published maxima)
and `max_thrust_by_voltage:` (any thruster's maximum thrust at two or more voltages, so a lab's own table can be
rescaled by battery voltage). Both are opt-in: without them every T200 path is unchanged, which the last tests pin.
"""
import os

import numpy as np
import pandas as pd
import pytest
import yaml

import thruster_model as tm
from thruster_model import KGF, T500_PUBLISHED_MAX_KGF, ThrustCurve, thruster_block

ONE = [{"position_m": [0, 0, 0], "direction": [1, 0, 0]}]


@pytest.mark.parametrize("volts", sorted(T500_PUBLISHED_MAX_KGF))
def test_t500_reaches_its_published_maxima_at_every_listed_voltage(volts):
    fwd, rev = T500_PUBLISHED_MAX_KGF[volts]
    built = ThrustCurve.t500(volts)
    rescaled = ThrustCurve.t500().at_voltage(volts)   # from the 16 V reference
    for c in (built, rescaled):
        assert c.max_forward_n == pytest.approx(fwd * KGF)
        assert c.max_reverse_n == pytest.approx(rev * KGF)


def test_t500_is_the_t200_shape_scaled_forward_and_reverse_separately():
    t2, t5 = ThrustCurve.t200_bluerov2_dataset(), ThrustCurve.t500()
    assert np.array_equal(t2.pwm_us, t5.pwm_us)
    pos, neg = t2.thrust_n > 0, t2.thrust_n < 0
    assert np.allclose(t5.thrust_n[pos] / t2.thrust_n[pos], t5.max_forward_n / t2.max_forward_n)
    assert np.allclose(t5.thrust_n[neg] / t2.thrust_n[neg], t5.max_reverse_n / t2.max_reverse_n)
    assert np.all(t5.thrust_n[t2.thrust_n == 0] == 0)   # the dead band stays stopped
    assert "approximate" in t5.label


def test_t500_per_sample_voltage_matches_a_fixed_voltage():
    logged = thruster_block({"layout": ONE, "curve": "t500"})
    pwm = np.random.default_rng(0).uniform(1100, 1900, size=(200, 1))
    for v in (12.0, 14.8, 22.5, 24.0):
        fixed = thruster_block({"layout": ONE, "curve": "t500", "voltage": v})
        assert np.allclose(logged.wrench_at_voltage(pwm, np.full(200, v)), fixed.wrench(pwm))
    assert logged.curve.voltage_range == (12.0, 24.0)


def test_t500_outside_its_published_voltages_is_refused():
    with pytest.raises(ValueError, match="T500 maximum-thrust data covers 12-24 V"):
        thruster_block({"layout": ONE, "curve": "t500", "voltage": 26})


def _table(tmp_path, name="lab.csv"):
    (tmp_path / name).write_text("pwm_us,thrust_n\n1100,-80\n1500,0\n1900,100\n")
    return name


MAX = {12: [70.0, 56.0], 16: [100.0, 80.0], 24: [150.0, 110.0]}


def test_max_thrust_by_voltage_rescales_a_lab_table_by_its_own_ratio(tmp_path):
    cfg = thruster_block({"layout": ONE, "curve_csv": _table(tmp_path), "curve_voltage": 16,
                          "max_thrust_by_voltage": MAX}, str(tmp_path))
    pwm = np.array([[1900.0], [1100.0], [1900.0], [1100.0], [1900.0]])
    volts = np.array([16.0, 16.0, 12.0, 12.0, 20.0])
    got = cfg.wrench_at_voltage(pwm, volts)[:, 0]
    assert got[0] == pytest.approx(100.0) and got[1] == pytest.approx(-80.0)     # its own voltage: the table itself
    assert got[2] == pytest.approx(100.0 * 70 / 100) and got[3] == pytest.approx(-80.0 * 56 / 80)
    assert got[4] == pytest.approx(100.0 * 125 / 100)                            # interpolated between 16 and 24 V
    assert cfg.curve.voltage_range == (12.0, 24.0)
    at24 = thruster_block({"layout": ONE, "curve_csv": "lab.csv", "curve_voltage": 16, "max_thrust_by_voltage": MAX,
                           "voltage": 24}, str(tmp_path))
    assert at24.curve.max_forward_n == pytest.approx(150.0) and at24.curve.max_reverse_n == pytest.approx(110.0)


@pytest.mark.parametrize("block,match", [
    ({"layout": ONE, "curve": "t500", "curve_voltage": 16}, "built-in T500 curve knows its own"),
    ({"layout": ONE, "max_thrust_by_voltage": MAX}, "built-in curves know their own"),
    ({"layout": ONE, "curve_csv": "lab.csv", "max_thrust_by_voltage": MAX}, "needs curve_voltage"),
    ({"layout": ONE, "curve_csv": "lab.csv", "curve_voltage": 30, "max_thrust_by_voltage": MAX}, "covers 12-24 V"),
    ({"layout": ONE, "curve_csv": "lab.csv", "curve_voltage": 16, "max_thrust_by_voltage": {16: [100, 80]}},
     "at least two voltages"),
    ({"layout": ONE, "curve_csv": "lab.csv", "curve_voltage": 16, "max_thrust_by_voltage": {12: [70, -56], 16: [1, 1]}},
     "must be positive"),
    ({"preset": "bluerov2_heavy", "max_thrust_by_voltage": MAX}, "remove .*max_thrust_by_voltage"),
    ({"layout": ONE, "curve": "t300"}, "use t200, t500 or curve_csv"),
])
def test_mistakes_are_explained(tmp_path, block, match):
    _table(tmp_path)
    with pytest.raises(ValueError, match=match):
        thruster_block(block, str(tmp_path))


def test_ingestion_clips_to_the_t500_range_and_scales_each_sample(tmp_path):
    from data_ingestion import ingest, load_ingest_spec
    pwm = np.array([1900, 1100, 1900, 1900, 1500, 1700] * 10, dtype=float)
    volts = np.array([24.0, 12.0, 26.0, 16.0, 16.0, 13.0] * 10)
    pd.DataFrame({"t": np.arange(len(pwm)) * 0.1, "u": 0.0, "v": 0.0, "w": 0.0, "p": 0.0, "q": 0.0, "r": 0.0,
                  "qx": 0.0, "qy": 0.0, "qz": 0.0, "qw": 1.0, "pwm1": pwm, "vbat": volts}).to_csv(
        tmp_path / "2025-01-01_run.csv", index=False)
    spec = {"vehicle": "t5", "source": {"files": "*.csv"}, "time": {"column": "t", "unit": "s"},
            "session_date": {"from": "filename", "pattern": "(\\d{4}-\\d{2}-\\d{2})", "format": "%Y-%m-%d"},
            "body_velocity": {"columns": {"u": "u", "v": "v", "w": "w", "p": "p", "q": "q", "r": "r"}},
            "orientation": {"quaternion": {"x": "qx", "y": "qy", "z": "qz", "w": "qw"}},
            "wrench": {"thrusters": {"pwm_columns": ["pwm1"], "voltage_column": "vbat", "layout": ONE, "curve": "t500"}}}
    (tmp_path / "spec.yaml").write_text(yaml.safe_dump(spec))
    report = ingest(load_ingest_spec(str(tmp_path / "spec.yaml")), str(tmp_path / "out"))
    out = pd.read_csv(next(p for p in (tmp_path / "out").glob("*.csv")))
    fx = out["Fx"].to_numpy()[:6]
    f = {v: T500_PUBLISHED_MAX_KGF[v][0] * KGF for v in T500_PUBLISHED_MAX_KGF}
    assert fx[0] == pytest.approx(f[24.0]) and fx[3] == pytest.approx(f[16.0])
    assert fx[1] == pytest.approx(-T500_PUBLISHED_MAX_KGF[12.0][1] * KGF)
    assert fx[2] == pytest.approx(f[24.0])            # 26 V clipped to the T500's 24 V
    assert fx[4] == 0.0
    warnings = " ".join(w for f_ in report["files"] for w in f_.get("warnings", []))
    assert "outside 12-24 V (the published T500 range)" in warnings


# ---- the T200 is unchanged: pinned values every Strathe model before named curves already gave

def test_t200_paths_are_unchanged():
    c = ThrustCurve.t200_bluerov2_dataset()
    assert c.maxima is None and c.maxima_name == "T200" and c.voltage_range == (12.0, 20.0)
    assert c.max_forward_n == pytest.approx(47.9, abs=0.05) and c.max_reverse_n == pytest.approx(37.2, abs=0.05)
    at16 = c.at_voltage(16.0)
    assert at16.max_forward_n == pytest.approx(5.25 * KGF) and at16.max_reverse_n == pytest.approx(4.10 * KGF)
    assert tm._published_max_n(14.0) == tm._published_max_n(14.0, None, "T200")
    heavy = thruster_block({"preset": "bluerov2_heavy"})
    assert heavy.curve.label == "T200 @ ~15 V (BlueROV2 dataset)"
    with pytest.raises(ValueError, match="T200 published data covers 12.0-20.0 V"):
        c.at_voltage(22.0)
