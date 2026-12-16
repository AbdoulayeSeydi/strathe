"""
The data checks ingestion now runs on every lab's logs (PROJECT_STATUS.md #63): things found by hand on DFKI's
BlueROV2 (#62) that the tool should catch on the next lab's data.
"""
import glob
import os

import numpy as np
import pandas as pd
import pytest
import yaml

from data_ingestion import IngestError, ingest, load_ingest_spec, orientation_vs_position, reference_run_in_frd

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
REAL = sorted(glob.glob(os.path.join(os.path.dirname(CAL), "data", "raw", "Bluerov2_trajectory_dataset", "dataset",
                                     "*.csv")))
COLS = ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")


def _logged_force_spec(tmp_path, **over):
    spec = {"vehicle": "chk", "source": {"files": "raw/*.csv"}, "time": {"column": "t", "unit": "s"},
            "session_date": {"from": "filename", "pattern": r"(\d{4}-\d{2}-\d{2})", "format": "%Y-%m-%d"},
            "body_velocity": {"columns": dict(zip("uvwpqr", ("Bu", "Bv", "Bw", "Bp", "Bq", "Br")))},
            "orientation": {"quaternion": {k: f"q{k}" for k in "xyzw"}},
            "wrench": {"columns": {c: c for c in COLS}}, **over}
    (tmp_path / "spec.yaml").write_text(yaml.safe_dump(spec))
    return str(tmp_path / "spec.yaml")


@pytest.mark.skipif(not REAL, reason="BlueROV2 dataset not downloaded")
@pytest.mark.parametrize("flip", ["Fy", "Tz", None])
def test_a_reversed_force_axis_is_refused(tmp_path, flip):
    raw = tmp_path / "raw"
    raw.mkdir()
    for i, src in enumerate(REAL[:2]):
        d = reference_run_in_frd(pd.read_csv(src)).iloc[:1500].reset_index(drop=True)
        d.insert(0, "t", np.arange(len(d)) * 0.1)
        if flip:
            d[flip] = -d[flip]
        d.to_csv(raw / f"2024-01-1{i}_run.csv", index=False)
    spec = load_ingest_spec(_logged_force_spec(tmp_path))
    if flip is None:
        s = ingest(spec, str(tmp_path / "out"))
        c = s["force_direction"]["correlation_force_vs_velocity"]
        assert all(c[a] > 0.2 for a in ("surge", "sway", "heave", "yaw")) and not s["force_direction"]["reversed_axes"]
        return
    axis = {"Fy": "sway", "Tz": "yaw"}[flip]
    with pytest.raises(IngestError, match=f"force on {axis} pushes against"):
        ingest(spec, str(tmp_path / "out"))
    s = ingest(load_ingest_spec(_logged_force_spec(tmp_path, skip_checks=["force_direction"])), str(tmp_path / "o2"))
    assert any("check skipped" in w for w in s["warnings"])


def _circle(n=1200, dt=0.1):
    t = np.arange(n) * dt
    psi = 0.15 * t                                    # turning steadily
    u = 0.3 + 0.1 * np.sin(0.3 * t)
    vn, ve = u * np.cos(psi), u * np.sin(psi)
    pos = np.column_stack([np.cumsum(vn) * dt, np.cumsum(ve) * dt, np.zeros(n)])
    from scipy.spatial.transform import Rotation
    return t, pos, psi, np.column_stack([u, np.zeros(n), np.zeros(n)]), Rotation


def test_orientation_against_positions_catches_a_mirrored_or_offset_heading():
    t, pos, psi, lin, Rot = _circle()
    R = lambda yaw: Rot.from_euler("xyz", np.column_stack([0 * t, 0 * t, yaw])).as_matrix()
    ok = orientation_vs_position(t, pos + np.random.default_rng(0).normal(0, 0.004, pos.shape), R(psi), lin)
    assert "problem" not in ok and ok["match_r2"] > 0.95 and abs(ok["heading_offset_deg"]) < 3
    mirrored = orientation_vs_position(t, pos, R(-psi + np.radians(175)), lin)  # DFKI's ArduSub yaw (#62)
    assert "mirrored" in mirrored["problem"]
    offset = orientation_vs_position(t, pos, R(psi + np.radians(90)), lin)
    assert "about -90 degrees off" in offset["problem"]


@pytest.mark.skipif(not glob.glob(os.path.join(os.path.dirname(CAL), "data", "raw", "dfki_rov_tether", "strathe_csv",
                                               "*.csv")), reason="DFKI dataset not prepared")
def test_dfki_with_the_old_mirrored_layout_is_refused(tmp_path):
    """The layout as the old preset had it (ROS axes) on DFKI's ArduSub vehicle: sway, heave and yaw reversed."""
    spec = yaml.safe_load(open(os.path.join(CAL, "examples", "dfki_tether", "ingest_dfki_tether.yaml")))
    spec["source"]["files"] = os.path.join(os.path.dirname(CAL), "data", "raw", "dfki_rov_tether", "strathe_csv",
                                           "*.csv")
    for th in spec["wrench"]["thrusters"]["layout"]:
        th["position_m"] = [th["position_m"][0], -th["position_m"][1], -th["position_m"][2]]
        th["direction"] = [th["direction"][0], -th["direction"][1], -th["direction"][2]]
    (tmp_path / "s.yaml").write_text(yaml.safe_dump(spec))
    with pytest.raises(IngestError, match="force on sway, heave, yaw pushes against"):
        ingest(load_ingest_spec(str(tmp_path / "s.yaml")), str(tmp_path / "out"))


def test_exclude_samples_splits_recordings_at_the_dropped_stretches(tmp_path):
    """A tension column over 5 N for two stretches: three pieces, the short one discarded (PROJECT_STATUS.md #63)."""
    src = os.path.join(CAL, "synth_test_data", "odom-03-03-2024-run1.csv")
    d = pd.read_csv(src).iloc[:800].reset_index(drop=True)
    d.insert(0, "t", np.arange(len(d)) * 0.1)
    tension = np.zeros(len(d))
    tension[200:260] = 40.0   # 6 s taut
    tension[300:310] = 12.0   # 1 s taut: leaves a 4 s piece between them, under min_segment_s
    d["tension"] = tension
    raw = tmp_path / "raw"
    raw.mkdir()
    d.to_csv(raw / "2024-01-10_run.csv", index=False)
    spec = load_ingest_spec(_logged_force_spec(tmp_path, exclude_samples=[{"column": "tension", "above": 5}],
                                               min_segment_s=10, skip_checks=["force_direction"]))
    s = ingest(spec, str(tmp_path / "out"))
    rows = [f["rows_out"] for f in s["files"]]
    assert s["n_recordings"] == 2 and rows == [200, 490]   # 0-199 and 310-799; 260-299 is too short
    assert s["files"][0]["excluded_by_rule"] == {"tension": 70}
    assert "tension" not in pd.read_csv(tmp_path / "out" / s["files"][0]["output"]).columns
    strict = load_ingest_spec(_logged_force_spec(tmp_path, exclude_samples=[{"column": "tension", "below": 100}]))
    with pytest.raises(IngestError, match="nothing left"):
        ingest(strict, str(tmp_path / "out2"))
    with pytest.raises(ValueError, match="above: and/or below:"):
        load_ingest_spec(_logged_force_spec(tmp_path, exclude_samples=[{"column": "tension"}]))


@pytest.mark.skipif(not glob.glob(os.path.join(os.path.dirname(CAL), "data", "raw", "dfki_rov_tether", "strathe_csv",
                                               "*.csv")), reason="DFKI dataset not prepared")
def test_dfki_with_a_mirrored_heading_is_flagged(tmp_path):
    """ArduSub's own yaw on DFKI is mirrored and ~175 deg off the basin's frame. With world-frame velocity that
    takes surge from +0.79 to about 0 instead of below -0.2, so the force check doesn't refuse it; it must be flagged
    (PROJECT_STATUS.md #63). The gyro check (#96) refuses it: the logged yaw rate turns against the mirrored heading."""
    src = os.path.join(os.path.dirname(CAL), "data", "raw", "dfki_rov_tether", "strathe_csv")
    raw = tmp_path / "raw"
    raw.mkdir()
    for f in glob.glob(os.path.join(src, "*.csv")):
        d = pd.read_csv(f)
        d["yaw_rad"] = np.angle(np.exp(1j * (-d["yaw_rad"] + np.radians(175))))
        d.to_csv(raw / os.path.basename(f), index=False)
    spec = yaml.safe_load(open(os.path.join(CAL, "examples", "dfki_tether", "ingest_dfki_tether.yaml")))
    spec["source"]["files"] = str(raw / "*.csv")
    (tmp_path / "s.yaml").write_text(yaml.safe_dump(spec))
    # since #96 the gyro catches it outright: the logged yaw rate turns the opposite way to the mirrored heading
    with pytest.raises(IngestError, match=r"r: the gyro turns the opposite way to the orientation"):
        ingest(load_ingest_spec(str(tmp_path / "s.yaml")), str(tmp_path / "refused"))
    spec["skip_checks"] = list(spec.get("skip_checks", [])) + ["gyro_vs_orientation"]
    (tmp_path / "s.yaml").write_text(yaml.safe_dump(spec))
    s = ingest(load_ingest_spec(str(tmp_path / "s.yaml")), str(tmp_path / "out"))
    assert set(s["force_direction"]["weak_axes"]) >= {"surge"}
    spec["skip_checks"].remove("gyro_vs_orientation")
    assert any("heading used to turn it is probably wrong" in w for w in s["warnings"])
    spec["source"]["files"] = os.path.join(src, "*.csv")  # the correct heading: no such warning
    (tmp_path / "ok.yaml").write_text(yaml.safe_dump(spec))
    ok = ingest(load_ingest_spec(str(tmp_path / "ok.yaml")), str(tmp_path / "ok"))
    assert ok["force_direction"]["weak_axes"] == []


def test_thrust_that_changes_faster_than_the_log_is_warned_about(tmp_path):
    """Stick taps of a fraction of a second, logged at 2 Hz: each sample says little about the next."""
    from data_ingestion import undersampled_thrust
    rng = np.random.default_rng(0)
    fine = np.repeat(rng.choice([0.0, 0.0, 20.0, -20.0], size=(4000, 2)), 4, axis=0)    # a new command every 0.2 s
    at = lambda step: pd.DataFrame(fine[::step], columns=["Fx", "Fy"])                  # logged every 0.05 s x step
    assert undersampled_thrust([at(1)]) is None
    slow = undersampled_thrust([at(10), at(10)])
    assert slow["recordings"] == slow["under_limit"] == 2 and slow["correlation_one_sample_later"] < 0.1
    assert undersampled_thrust([at(10) * 0.0]) is None                                  # never driven: nothing to say
    src = pd.read_csv(os.path.join(CAL, "synth_test_data", "odom-03-03-2024-run1.csv")).iloc[:400].reset_index(drop=True)
    held = src.assign(Fx=20 * np.sin(np.arange(400) * 0.05), Fy=10 * np.cos(np.arange(400) * 0.07))
    for name, d in (("steady", held), ("tapped", src.assign(Fx=at(10).Fx[:400], Fy=at(10).Fy[:400]))):
        raw = tmp_path / name / "raw"
        raw.mkdir(parents=True)
        d.assign(t=np.arange(400) * 0.1).to_csv(raw / "2024-01-10_run.csv", index=False)
        s = ingest(load_ingest_spec(_logged_force_spec(tmp_path / name, skip_checks=["force_direction"])),
                   str(tmp_path / name / "out"))
        assert ("undersampled_thrust" in s) == (name == "tapped"), name
        assert any("10 Hz or more" in w for w in s.get("warnings", [])) == (name == "tapped")
