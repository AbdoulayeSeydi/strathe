"""
stress/run_94.py -- stress test of the PX4, MOOS-IvP and LCM readers (PROJECT_STATUS.md #94) and the DDS reader (#102)
on the real datasets.

    python stress/run_94.py fast         # round trips, every variant, pairs, field kinds, damage, size (tens of minutes)
    python stress/run_94.py mutants      # each deliberate fault must be caught
    python stress/run_94.py e2e [ROW]    # calibrations on each format against the CSV route (hours)
    python stress/run_94.py vehicles     # DDS: every real and simulated vehicle we have recordings of (#102), or the ones named
    python stress/run_94.py peers        # DDS: messages made by CycloneDDS and eProsima, and a live DDS network (#102)
    python stress/run_94.py list
    STRATHE_FORMATS=dds python stress/run_94.py fast     # one format's rows only (comma-separated)

The proof is a round trip on real recordings: each one (oceansystemslab's BlueROV2 Heavy: its logged forces and its
real ESC PWM; URI's ALPHA RISE) is written as a lab's log in each format (tests/format_writers.py: topics at their
own rates, commands held between updates, attitude at 50 Hz, velocity at 10 Hz) and, with the same content, as a
plain CSV. Ingesting both must give the same canonical recordings, and calibrating both the same model.
"""
from __future__ import annotations

import itertools
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time

import numpy as np
import pandas as pd
import yaml
from scipy.spatial.transform import Rotation

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
sys.path.insert(0, CAL)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(CAL, "tests"))
from common import PY, record, strathe  # noqa: E402

import data_ingestion as di  # noqa: E402
import thruster_model as tm  # noqa: E402
from format_writers import DDS_STYLES, Topic, write_alog, write_dds, write_lcm, write_mcap, write_ulog  # noqa: E402

F = "94"
ALL_FORMATS = ("px4", "moos", "lcm", "dds")
_ASKED = [f.strip() for f in os.environ.get("STRATHE_FORMATS", ",".join(ALL_FORMATS)).split(",")]
if not set(_ASKED) <= set(ALL_FORMATS):      # a typo would test nothing and fail nothing
    raise SystemExit(f"STRATHE_FORMATS: {', '.join(_ASKED)}: use any of {', '.join(ALL_FORMATS)}")
FORMATS = tuple(f for f in ALL_FORMATS if f in _ASKED)
PATTERN = {"px4": "*.ulg", "moos": "*.alog", "lcm": "lcmlog-*", "dds": "*.mcap"}
TYPED = ("lcm", "dds")                      # a choice of stamp, and type files
DATA = os.path.expanduser("~/strathe_formats_data")
BLUEROV = os.path.expanduser("~/marine_sim_mvp/data/raw/Bluerov2_trajectory_dataset/dataset")
URI = os.path.expanduser("~/strathe_uri_lab_v2/runs/ingest_I0")
URI_SPEC = os.path.expanduser("~/strathe_uri_lab_v2/data/alpha_rise_spec.yaml")
KNOTS = 0.514444
T_FLU = np.array([[0, 1, 0], [1, 0, 0], [0, 0, -1]], float)     # ENU <-> NED (its own inverse)
TB = np.diag([1.0, -1.0, -1.0])                                  # FLU <-> FRD
BASE = {"actuation": "forces", "velocity": "body", "orientation": "quat", "frame": "frd", "lin_unit": "m/s",
        "ang_unit": "rad/s", "resample": 10, "date": "recording", "position": "none", "exclude": "none",
        "checks": "none", "stamp": "default"}
OPTIONS = {"actuation": ("forces", "pwm_preset", "pwm_layout", "pwm_allocation", "norm_t200", "norm_custom",
                         "pwm_voltage", "pwm_t200_layout", "pwm_nominal_voltage", "pwm_curve_voltage", "norm_range01"),
           "velocity": ("body", "world", "mount"), "orientation": ("quat", "euler_deg", "euler_rad"),
           "frame": ("frd", "flu"), "lin_unit": ("m/s", "cm/s", "mm/s", "knots"), "ang_unit": ("rad/s", "deg/s"),
           "resample": (5, 10, 20), "date": ("recording", "filename", "constant"), "position": ("none", "m", "cm", "mm"),
           "exclude": ("none", "rule", "rule_below", "rule_minseg30"), "checks": ("none", "skip_force", "skip_orient"),
           "stamp": ("default", "header", "receive")}


# --- the recordings -------------------------------------------------------------------------------------------------
class Rec:
    """One real recording at its own 10 Hz: what the vehicle logged, in Strathe's frames."""

    def __init__(self, path: str, k: int):
        df = pd.read_csv(path)
        import data_split as ds
        self.name, self.date = os.path.basename(path), ds.extract_date(path)
        self.n = len(df)
        d = pd.to_datetime(self.date, format="%d-%m-%Y")
        self.t = (d.value / 1e9 + 9 * 3600 + 900 * k) + np.arange(self.n) * 0.1   # Unix s, a 15-min slot per run
        self.F = df[["Fx", "Fy", "Fz", "Tx", "Ty", "Tz"]].to_numpy(float)
        self.B = df[["Bu", "Bv", "Bw", "Bp", "Bq", "Br"]].to_numpy(float)
        self.q = df[["qx", "qy", "qz", "qw"]].to_numpy(float)
        self.pwm = df[[f"pwm{i}" for i in range(1, 9)]].to_numpy(float) if "pwm1" in df else None
        self.xyz = df[["x", "y", "z"]].to_numpy(float) if "x" in df else np.cumsum(
            Rotation.from_quat(self.q).apply(self.B[:, :3]) * 0.1, axis=0)


class NotHere(Exception):
    """The recordings a step needs aren't on this machine, or not all of them (an unplugged drive). Nothing is recorded:
    it's neither a pass nor a failure, and a pass on fewer recordings would look like the whole set's."""


def recording_files(folder: str, expected: int) -> list:
    import data_split as ds
    files = ds.discover_csv_files(folder)[0] if os.path.isdir(folder) else []
    if len(files) != expected:
        raise NotHere(f"{folder}: {len(files)} recordings, expected {expected}. Is the drive plugged in?")
    return files


def recordings(which: str = "all") -> list:
    blue = recording_files(BLUEROV, 39)
    uri = recording_files(URI, 2)
    if which == "sample":   # one recording per BlueROV2 day, and URI's bay
        blue = [next(f for f in blue if d in f) for d in ("12-01-2024", "14-02-2024", "16-02-2024", "19-02-2024")]
        uri = uri[:1]
    elif which == "pwm":
        uri = []
    return [Rec(p, k) for k, p in enumerate(blue + uri)]


# --- one variant's values, the same for both routes ----------------------------------------------------------------
def values(r: Rec, v: dict) -> dict:
    """{column: values at the recording's 10 Hz} in the variant's frames and units; 'kind' says how each is logged."""
    R = Rotation.from_quat(r.q)
    B, xyz = r.B, r.xyz
    if v["actuation"] != "forces":
        # the dataset's motion is ROS FLU / ENU; its ESC PWM, through the bluerov2_heavy preset, gives FRD forces: put
        # the motion in FRD / NED so commands and motion agree (ingestion checks that they do)
        R = Rotation.from_matrix(T_FLU @ R.as_matrix() @ TB)
        B, xyz = np.hstack([r.B[:, :3] @ TB, r.B[:, 3:] @ TB]), r.xyz @ T_FLU.T
    out = {}
    if v["frame"] == "flu":   # what a ROS vehicle logs: FLU body, ENU world
        Rf = Rotation.from_matrix(T_FLU @ R.as_matrix() @ TB)
        lin, ang, F, T = B[:, :3] @ TB, B[:, 3:] @ TB, r.F[:, :3] @ TB, r.F[:, 3:] @ TB
        Rw = T_FLU
    else:
        Rf, lin, ang, F, T, Rw = R, B[:, :3], B[:, 3:], r.F[:, :3], r.F[:, 3:], np.eye(3)
    if v["orientation"] == "quat":
        out.update({f"q{c}": x for c, x in zip("xyzw", Rf.as_quat().T)})
    else:
        e = np.unwrap(Rf.as_euler("xyz"), axis=0)   # roll, pitch, yaw
        e = np.degrees(e) if v["orientation"] == "euler_deg" else e
        out.update({"roll": e[:, 0], "pitch": e[:, 1], "yaw": e[:, 2]})
    if v["velocity"] == "world":
        lin = (Rw @ (R.apply(B[:, :3])).T).T
    elif v["velocity"] == "mount":   # a DVL rolled 180 deg, a gyro yawed 90 deg: the readings in their own axes
        lin = Rotation.from_euler("xyz", [180, 0, 0], degrees=True).inv().apply(lin)
        ang = Rotation.from_euler("xyz", [0, 0, 90], degrees=True).inv().apply(ang)
    scale = {"m/s": 1, "cm/s": 100, "mm/s": 1000, "knots": 1 / KNOTS}[v["lin_unit"]]
    out.update({c: x * scale for c, x in zip("uvw", lin.T)})
    ang = np.degrees(ang) if v["ang_unit"] == "deg/s" else ang
    out.update({c: x for c, x in zip("pqr", ang.T)})
    a = v["actuation"]
    if a == "forces":
        out.update({c: x for c, x in zip(("Fx", "Fy", "Fz", "Tx", "Ty", "Tz"), np.hstack([F, T]).T)})
    else:
        cmd = ((r.pwm - 1100) / 800 if a == "norm_range01" else (r.pwm - 1500) / 400 if a.startswith("norm")
               else r.pwm)
        out.update({f"m{i}": cmd[:, i] for i in range(8)})
        if a in ("pwm_voltage", "pwm_curve_voltage", "pwm_max_by_voltage"):
            out["volt"] = 15.6 - 1.4 * np.arange(r.n) / r.n   # a battery sagging over the run
    if v["position"] != "none":
        s = {"m": 1, "cm": 100, "mm": 1000}[v["position"]]
        out.update({c: x * s for c, x in zip(("px", "py", "pz"), (Rw @ xyz.T))})
    if v.get("sensors", "none") != "none":
        out.update(sensor_values(r, v, R, B, xyz, Rw))
    return out


# --- the sensor suite (#96): a vehicle's own sensors, as each format logs them ----------------------------------------
# Each sensor is its own topic, with a message only where it read (a 1 Hz fix, a 5 Hz pressure, GPS only while
# surfaced, a DVL with dropouts); the CSV route has the same readings in the same rows and empty cells elsewhere.
# Every case also keeps the gyro and the force direction check honest, so it round-trips with the variant's DVL.
SENSOR_COLS = {"ux": "usbl", "uy": "usbl", "uz": "usbl", "glat": "gps", "glon": "gps", "gstat": "gps",
               "dep": "depth", "pres": "press", "ax": "acc", "ay": "acc", "az": "acc", "du": "dvlg", "dv": "dvlg",
               "dw": "dvlg", "dvar": "dvlg", "dconf": "dvlg", "surf": "flag"}
SENSOR_CASES = {   # case: (sensor groups written, spec blocks) -- spec built in sensor_spec()
    "usbl": "a USBL fix at 1 Hz, delayed 0.3 s, use: calibrate, source usbl, its own tolerance (noise_m)",
    "mocap_cm": "motion capture in cm at 2 Hz (use: calibrate, source mocap, max_speed_mps)",
    "lbl_xy": "an LBL fix with no vertical (x, y), source lbl",
    "other_check": "position use: check from a source 'other' (the original orientation check)",
    "odometry_check": "an odometry position for use: check (allowed; use: calibrate is refused)",
    "gps_deg": "GPS lat/lon in degrees, a fix only while surfaced (drop_when on the fix status, below)",
    "gps_rad": "GPS lat/lon in radians, dropped by a surfaced flag (drop_when above)",
    "depth_m": "a depth sensor in m, positive down, named, delay_s, drop_when",
    "depth_cm_up": "depth in cm, positive up",
    "depth_mm": "depth in mm",
    "press_Pa": "pressure in Pa, fresh water, surface given",
    "press_hPa": "pressure in hPa, salt water, surface auto",
    "press_kPa": "pressure in kPa",
    "press_mbar": "pressure in mbar",
    "press_bar": "pressure in bar",
    "press_psi": "pressure in psi, salt water",
    "acc": "an accelerometer in m/s^2, delay_s, drop_when",
    "acc_g_mount": "an accelerometer in g, mounted yawed 90 degrees",
    "dvl_keep": "a DVL with dropouts, linear_gaps: keep",
    "dvl_interpolate": "the DVL, linear_gaps: interpolate (the default) stated",
    "dvl_zeros": "a DVL that writes 0 without bottom lock, dropped by its variance (above) and confidence (below); linear_scale",
    "skips": "every sensor check listed in skip_checks",
    "attitude_delay": "the gyro's latency (body_velocity.angular_delay_s 0.2) and the orientation's (delay_s 0.1) (#98)",
}
SENSOR_RATE_EVERY = {"usbl": 10, "gps": 10, "depth": 2, "press": 2, "acc": 1, "dvlg": 1, "flag": 1}
G0, LAT0, LON0 = 9.80665, 41.4436494, -71.42388341


def sensor_values(r: Rec, v: dict, R, B, xyz, Rw) -> dict:
    """The sensors' readings at the recording's 10 Hz instants, NaN where the sensor didn't read; in the variant's
    world frame (Rw) and body frame for the accelerometer. Depth is the position's down (NED) whatever the frame."""
    case = v["sensors"]
    n = r.n
    k = np.arange(n)
    pos_w = (Rw @ xyz.T).T                              # the variant's world frame
    down = xyz[:, 2] if v["frame"] == "frd" else -pos_w[:, 2]
    out = {}

    def every(m, offset=0):
        x = np.full(n, False)
        x[offset::m] = True
        return x
    if case in ("usbl", "mocap_cm", "lbl_xy", "other_check", "odometry_check"):
        # use: check positions are a track (motion capture at the recording's rate), the others fixes
        m = every(1 if case.endswith("_check") else 5 if case == "mocap_cm" else 10)
        scale = 100.0 if case == "mocap_cm" else 1.0
        lag = 3 if case == "usbl" else 0                  # 0.3 s late: the reading is where the vehicle was 3 rows back
        src = np.clip(k - lag, 0, n - 1)
        for c, j in (("ux", 0), ("uy", 1), ("uz", 2)):
            if case == "lbl_xy" and c == "uz":
                continue
            out[c] = np.where(m, pos_w[src, j] * scale, np.nan)
    if case in ("gps_deg", "gps_rad"):
        m = every(10, 3)
        lat = LAT0 + np.degrees(xyz[:, 0] / 6378137.0)
        lon = LON0 + np.degrees(xyz[:, 1] / (6378137.0 * np.cos(np.radians(LAT0))))
        f = (np.radians if case == "gps_rad" else (lambda x: x))
        out["glat"], out["glon"] = np.where(m, f(lat), np.nan), np.where(m, f(lon), np.nan)
        surfaced = k < n // 2
        if case == "gps_deg":
            out["gstat"] = np.where(m, np.where(surfaced, 0.0, -1.0), np.nan)
        else:
            out["surf"] = np.where(surfaced, 0.0, 1.0)     # a dense flag: 1 = underwater
    if case.startswith("depth") or case == "skips":
        m = every(2)
        s = {"depth_m": 1.0, "depth_cm_up": -100.0, "depth_mm": 1000.0, "skips": 1.0}[case]
        out["dep"] = np.where(m, down * s, np.nan)
    if case.startswith("press"):
        m = every(2)
        unit = case.split("_")[1]
        rho = 1025.0 if unit in ("hPa", "psi") else 997.0
        pa = 101325.0 + rho * G0 * (down - down.min())
        out["pres"] = np.where(m, pa / {"Pa": 1, "hPa": 100, "kPa": 1000, "mbar": 100, "bar": 1e5, "psi": 6894.757}[unit],
                               np.nan)
    if case.startswith("acc") or case == "skips":
        Rb = R.as_matrix()
        lin, ang = B[:, :3], B[:, 3:]
        if v["frame"] == "flu":                            # the variant's body frame
            Rb = T_FLU @ Rb @ TB
            lin, ang = lin @ TB, ang @ TB
        g = np.array([0.0, 0.0, -G0]) if v["frame"] == "frd" else np.array([0.0, 0.0, G0])
        f = np.gradient(lin, 0.1, axis=0) + np.cross(ang, lin) + np.einsum("nji,j->ni", Rb, g)
        if case == "acc_g_mount":   # mounted yawed 90 deg: the readings in the sensor's own axes, in g
            f = Rotation.from_euler("xyz", [0, 0, 90], degrees=True).inv().apply(f) / G0
        out["ax"], out["ay"], out["az"] = f[:, 0], f[:, 1], f[:, 2]
    if case == "dvl_keep":
        m = (k // 37) % 4 != 0                               # bottom lock lost a quarter of the time
        lin = B[:, :3] if v["frame"] == "frd" else B[:, :3] @ TB
        for c, j in (("du", 0), ("dv", 1), ("dw", 2)):
            out[c] = np.where(m, lin[:, j], np.nan)
    if case == "dvl_zeros":
        lost, unsure = (k // 37) % 4 == 0, (k // 37) % 4 == 2   # written as 0 with variance 1; or read, with no confidence
        lin = B[:, :3] if v["frame"] == "frd" else B[:, :3] @ TB
        for c, j in (("du", 0), ("dv", 1), ("dw", 2)):
            out[c] = np.where(lost, 0.0, lin[:, j])
        out["dvar"], out["dconf"] = np.where(lost, 1.0, 0.0), np.where(unsure, 0.0, 100.0)
    return out


def sensor_spec(case: str, col) -> dict:
    """The spec blocks for a sensor case (col: a column's name in the route's own naming)."""
    s = {}
    if case in ("usbl", "mocap_cm", "lbl_xy", "other_check", "odometry_check"):
        pos = {"x": col("ux"), "y": col("uy")}
        if case != "lbl_xy":
            pos["z"] = col("uz")
        pos.update({"usbl": {"use": "calibrate", "source": "usbl", "name": "usbl", "delay_s": 0.3, "noise_m": 0.5},
                    "mocap_cm": {"use": "calibrate", "source": "mocap", "unit": "cm", "max_speed_mps": 4.0},
                    "lbl_xy": {"use": "calibrate", "source": "lbl"},
                    "other_check": {"use": "check", "source": "other"},
                    "odometry_check": {"use": "check", "source": "odometry"}}[case])
        s["position"] = pos
    if case == "gps_deg":
        s["position"] = {"use": "calibrate", "source": "gps", "latlon": {"lat": col("glat"), "lon": col("glon")},
                         "drop_when": [{"column": col("gstat"), "below": 0}]}
    if case == "gps_rad":
        s["position"] = {"use": "calibrate", "source": "gps",
                         "latlon": {"lat": col("glat"), "lon": col("glon"), "unit": "rad"},
                         "drop_when": [{"column": col("surf"), "above": 0.5}]}
    if case == "depth_m":
        s["depth"] = {"column": col("dep"), "unit": "m", "positive": "down", "name": "baro", "delay_s": 0.1,
                      "drop_when": [{"column": col("dep"), "above": 1e6}]}
    if case == "depth_cm_up":
        s["depth"] = {"column": col("dep"), "unit": "cm", "positive": "up"}
    if case == "depth_mm":
        s["depth"] = {"column": col("dep"), "unit": "mm"}
    if case.startswith("press"):
        unit = case.split("_")[1]
        pr = {"column": col("pres"), "unit": unit, "water": "salt" if unit in ("hPa", "psi") else "fresh"}
        if unit == "Pa":
            pr["surface"] = 101325.0
        s["depth"] = {"pressure": pr}
    if case == "acc":
        s["accelerometer"] = {"x": col("ax"), "y": col("ay"), "z": col("az"), "unit": "m/s^2", "delay_s": 0.0,
                              "drop_when": [{"column": col("az"), "above": 1e6}]}
    if case == "acc_g_mount":
        s["accelerometer"] = {"x": col("ax"), "y": col("ay"), "z": col("az"), "unit": "g", "mount_rpy_deg": [0, 0, 90]}
    if case == "skips":
        s["depth"] = {"column": col("dep")}
        s["accelerometer"] = {"x": col("ax"), "y": col("ay"), "z": col("az")}
        s["skip_checks"] = ["gyro_vs_orientation", "accelerometer", "depth_vs_position", "depth_vs_thrust", "dvl_vs_depth", "heading_vs_position"]
    return s


HOLD = {"m0", "m1", "m2", "m3", "m4", "m5", "m6", "m7"}
TOPIC_OF = {**{f"q{c}": "att" for c in "xyzw"}, "roll": "att", "pitch": "att", "yaw": "att",
            **{c: "gyro" for c in "pqr"}, **{c: "vel" for c in "uvw"},
            **{c: "act" for c in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz", "m0", "m1", "m2", "m3", "m4", "m5", "m6", "m7")},
            "volt": "batt", "px": "pos", "py": "pos", "pz": "pos"}
RATE = {"att": 50, "gyro": 50, "vel": 10, "act": 20, "batt": 10, "pos": 10}
TOPIC_OF.update(SENSOR_COLS)
NATIVE_GROUPS = {"usbl", "gps", "depth", "press", "acc", "dvlg", "flag"}   # messages only where the sensor read


def upsample(t: np.ndarray, cols: dict, rate: int) -> tuple:
    """A topic at its own rate from the 10 Hz recording: linear for continuous values (quaternions slerped), the last
    command held for thruster commands, as the vehicle logged them. The 10 Hz instants are kept exactly."""
    k = rate // 10
    tt = t[0] + np.arange((len(t) - 1) * k + 1) / rate
    out = {}
    qs = [c for c in ("qx", "qy", "qz", "qw") if c in cols]
    if qs:
        from rosbag_reader import slerp
        qi = slerp(t, np.stack([cols[c] for c in ("qx", "qy", "qz", "qw")], 1), tt)
        out.update({c: qi[:, i] for i, c in enumerate(("qx", "qy", "qz", "qw"))})
    for c, x in cols.items():
        if c in qs:
            continue
        out[c] = x[np.minimum(np.arange(len(tt)) // k, len(t) - 1)] if c in HOLD else np.interp(tt, t, x)
    return tt, out


def topics_of(r: Rec, vals: dict) -> dict:
    groups = {}
    for c, x in vals.items():
        groups.setdefault(TOPIC_OF[c], {})[c] = x
    out = {}
    for g, cols in groups.items():
        if g in NATIVE_GROUPS:   # a sensor: a message where it read, at the recording's own instants
            ok = np.all([np.isfinite(x) for x in cols.values()], axis=0)
            out[g] = (r.t[ok], {c: x[ok] for c, x in cols.items()})
        else:
            out[g] = upsample(r.t, cols, RATE[g])
    return out


# --- each format's names --------------------------------------------------------------------------------------------
PX4_NAMES = {"att": "vehicle_attitude", "gyro": "vehicle_angular_velocity", "vel": "dvl_velocity",
             "act": "actuator_outputs", "batt": "battery_status", "pos": "vehicle_local_position",
             "usbl": "usbl_fix", "gps": "vehicle_gps_position", "depth": "depth_sensor", "press": "sensor_baro",
             "acc": "sensor_accel", "dvlg": "dvl_bottom_lock", "flag": "vehicle_status"}
PX4_FIELD = {"qw": "q[0]", "qx": "q[1]", "qy": "q[2]", "qz": "q[3]", "p": "xyz[0]", "q": "xyz[1]", "r": "xyz[2]",
             "u": "vx", "v": "vy", "w": "vz", "volt": "voltage_v", "px": "x", "py": "y", "pz": "z",
             **{f"m{i}": f"output[{i}]" for i in range(8)},
             "ux": "x", "uy": "y", "uz": "z", "glat": "lat", "glon": "lon", "gstat": "fix_type", "dep": "depth",
             "pres": "pressure", "ax": "x", "ay": "y", "az": "z", "du": "vx", "dv": "vy", "dw": "vz", "dvar": "variance", "dconf": "confidence",
             "surf": "underwater"}
MOOS_VAR = {"qx": "NAV_QX", "qy": "NAV_QY", "qz": "NAV_QZ", "qw": "NAV_QW", "roll": "NAV_ROLL", "pitch": "NAV_PITCH",
            "yaw": "NAV_YAW", "p": "IMU_P", "q": "IMU_Q", "r": "IMU_R", "u": "DVL_U", "v": "DVL_V", "w": "DVL_W",
            "volt": "BATT_VOLTAGE", "px": "NAV_X", "py": "NAV_Y", "pz": "NAV_DEPTH",
            **{f"m{i}": f"THRUSTER_{i + 1}" for i in range(8)},
            **{c: f"WRENCH_{c.upper()}" for c in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")},
            "ux": "USBL_X", "uy": "USBL_Y", "uz": "USBL_Z", "glat": "GPS_LAT", "glon": "GPS_LON",
            "gstat": "GPS_STATUS", "dep": "DEPTH", "pres": "PRESSURE", "ax": "ACC_X", "ay": "ACC_Y", "az": "ACC_Z",
            "du": "DVL_BL_U", "dv": "DVL_BL_V", "dw": "DVL_BL_W", "dvar": "DVL_BL_VAR",
            "dconf": "DVL_BL_CONF", "surf": "UNDERWATER"}
LCM_CH = {"att": "ATTITUDE", "gyro": "GYRO", "vel": "DVL", "act": "THRUSTERS", "batt": "BATTERY", "pos": "POSE",
          "usbl": "USBL", "gps": "GPS", "depth": "DEPTH", "press": "PRESSURE", "acc": "ACCEL", "dvlg": "BOTTOMLOCK",
          "flag": "STATUS"}
LCM_FIELD = {"qx": "q[0]", "qy": "q[1]", "qz": "q[2]", "qw": "q[3]", "p": "rate[0]", "q": "rate[1]", "r": "rate[2]",
             "u": "vel[0]", "v": "vel[1]", "w": "vel[2]", "volt": "volts", "px": "xyz[0]", "py": "xyz[1]",
             "pz": "xyz[2]", **{f"m{i}": f"cmd[{i}]" for i in range(8)},
             # each channel's fields its own: LCM types with the same fields have the same fingerprint
             "ux": "fix[0]", "uy": "fix[1]", "uz": "fix[2]", "glat": "lat", "glon": "lon", "gstat": "status",
             "dep": "depth", "pres": "pressure", "ax": "acc[0]", "ay": "acc[1]", "az": "acc[2]", "du": "bl[0]",
             "dv": "bl[1]", "dw": "bl[2]", "dvar": "variance", "dconf": "confidence", "surf": "underwater"}


# DDS: long names with :: and a / as UMAA and ROS 2 have them; fields as LCM's
DDS_TOPIC = {"att": "UMAA::EO::OrientationStatus::OrientationReportType", "gyro": "rt/imu/rates", "vel": "Dvl",
             "act": "ThrusterCmd", "batt": "Battery", "pos": "Pose", "usbl": "Usbl", "gps": "Gps", "depth": "Depth",
             "press": "Pressure", "acc": "rt/imu/accel", "dvlg": "Dvl.BottomLock", "flag": "Status"}


# types whose messages can be read two ways, and where the program that wrote them put the velocity
TWO_WAYS_IDL = {w: "@mutable struct M { long a; };\n@final struct TwoWays { M m; double d; " + rest for w, rest in (
    ("fastdds", "M n; long e; double f[3]; };"), ("cyclonedds", "double f[3]; sequence<octet> rest; };"))}
TWO_WAYS = {"fastdds": {"u": "d", "v": "f[1]", "w": "f[2]"}, "cyclonedds": {"u": "d", "v": "f[0]", "w": "f[1]"}}


def two_ways_message(writer: str, i: int, u: float, v: float, w: float) -> bytes:
    """A message of TwoWays (XCDR1) as `writer` lays it out: the double after a @mutable part is 4 bytes earlier in
    Fast DDS's than in CycloneDDS's, and what follows is such that the message fits the other's layout too."""
    head, end = b"\0\1\0\0" + struct.pack("<HHi", 0, 4, 7), struct.pack("<HH", 0x3f02, 0)
    if writer == "fastdds":     # m, d right after it, n, e, 4 bytes of padding it didn't clear, f
        return (head + end + struct.pack("<d", u) + struct.pack("<HHi", 0, 4, 0x40000) + end +
                struct.pack("<iI", 0x3f02, i + 1) + struct.pack("<ddd", 0.0, v, w))
    # m, 4 bytes of padding, d, f, an empty list: or d, f, and a list of 4 bytes
    return head + end + bytes(4) + struct.pack("<dddII", u, v, w, i + 1, 4) + struct.pack("<I", 0)


def ref_of(fmt: str, c: str, kind=None) -> str:
    g = TOPIC_OF[c]
    if fmt == "px4":
        inst = "[1]" if g == "act" and kind == "multi_instance" else ""
        return f"{PX4_NAMES[g]}{inst}.{PX4_FIELD.get(c, c)}"
    if fmt == "moos":
        if kind == "keyvalue" and g == "vel":
            return f"DVL_REPORT.{c.upper()}"
        return MOOS_VAR[c] + ("@pDVL" if kind == "source" and g == "vel" else "")
    if kind == "nested" and g == "att":
        return f"NAV.orientation.{c[1]}"
    if kind in TWO_WAYS and g == "vel":
        return f"{DDS_TOPIC[g]}.{TWO_WAYS[kind][c]}"
    if fmt == "dds":
        return f"{DDS_TOPIC[g]}{'[unit=1]' if kind == 'keyed' and g in ('vel', 'act') else ''}.{LCM_FIELD.get(c, c)}"
    return f"{LCM_CH[g]}.{LCM_FIELD.get(c, c)}"


def write_format(fmt: str, r: Rec, vals: dict, folder: str, v: dict, kind=None) -> str:
    os.makedirs(folder, exist_ok=True)
    tops = topics_of(r, vals)
    day = pd.to_datetime(r.date, format="%d-%m-%Y").strftime("%Y-%m-%d")
    stem = f"{day}_{os.path.splitext(r.name)[0]}"
    if fmt == "px4":
        gps = v["date"] == "recording"
        boot0 = r.t[0] - 100.0                 # the autopilot booted 100 s before the recording
        topics = {}
        for g, (tt, cols) in tops.items():
            topics[PX4_NAMES[g]] = Topic(tt - boot0, {PX4_FIELD.get(c, c): x for c, x in cols.items()},
                                         instance=1 if (g == "act" and kind == "multi_instance") else 0)
        if kind == "multi_instance":   # instance 0 of actuator_outputs carries other numbers; ours is instance 1
            tt, cols = tops["act"]
            topics["actuator_outputs#0"] = Topic(tt - boot0, {PX4_FIELD.get(c, c): x * 0 + 1500 for c, x in cols.items()})
        p = os.path.join(folder, f"{stem}.ulg")
        write_ulog(p, topics, boot0 if gps else None)
        return p
    if fmt == "moos":
        topics = {}
        for g, (tt, cols) in tops.items():
            if kind == "keyvalue" and g == "vel":
                txt = [",".join(f"{c.upper()}={float(cols[c][i])!r}" for c in cols) + ",QUALITY=good"
                       for i in range(len(tt))]
                topics[g] = Topic(tt, {}, string_fields={"DVL_REPORT": txt})
            else:
                topics[g] = Topic(tt, {MOOS_VAR[c]: x for c, x in cols.items()})
        srcs = {"vel": "pDVL"}
        if kind == "source":   # another app posts the same DVL variables (a simulator left running)
            tt, cols = tops["vel"]
            topics["vel_sim"] = Topic(tt + 0.05, {MOOS_VAR[c]: x * 0 + 9.0 for c, x in cols.items()})
            srcs["vel_sim"] = "uSimMarine"
        p = os.path.join(folder, f"{stem}.alog")
        write_alog(p, topics, logstart=r.t[0] - 2.0, sources=srcs)
        return p
    topics = {}
    for g, (tt, cols) in tops.items():
        ch = (DDS_TOPIC if fmt == "dds" else LCM_CH)[g]
        if kind == "nested" and g == "att":
            topics["NAV"] = Topic(tt, {f"orientation.{c[1]}": x for c, x in cols.items()})
        else:
            topics[ch] = Topic(tt, {LCM_FIELD.get(c, c): x for c, x in cols.items()})
    raw = {}
    if kind in TWO_WAYS:
        topics.pop(DDS_TOPIC["vel"])
        tt, cols = tops["vel"]
        raw[DDS_TOPIC["vel"]] = ("TwoWays", TWO_WAYS_IDL[kind], [
            (t, two_ways_message(kind, i, *(float(cols[c][i]) for c in "uvw"))) for i, t in enumerate(tt)])
    if fmt == "dds":   # each topic in its own CDR encoding; own_idl: the types in .idl files, not in the log
        extra = {}
        if kind == "keyed":   # a second DVL and a second set of thrusters on the same topics, with other numbers
            for g in ("vel", "act"):
                tt, cols = tops[g]
                extra[DDS_TOPIC[g]] = {2: Topic(tt + 0.01, {LCM_FIELD.get(c, c): x * 0 + 9.0 for c, x in cols.items()})}
        p = os.path.join(folder, f"{stem}.mcap")
        k = sum(map(ord, stem)) % len(DDS_STYLES)          # so every topic meets every encoding over the recordings
        write_dds(p, topics, styles=DDS_STYLES[k:] + DDS_STYLES[:k], compression=("zstd", "lz4", "none")[k % 3],
                  idl_dir=os.path.join(folder, "types") if kind == "own_idl" else None, extra=extra, raw=raw)
        return p
    p = os.path.join(folder, f"lcmlog-{stem}.00")
    write_lcm(p, os.path.join(folder, "types"), topics, with_utime=True, receive_delay_s=0.0)
    return p


def write_csv(r: Rec, vals: dict, folder: str) -> str:
    os.makedirs(folder, exist_ok=True)
    day = pd.to_datetime(r.date, format="%d-%m-%Y").strftime("%Y-%m-%d")
    p = os.path.join(folder, f"{day}_{os.path.splitext(r.name)[0]}.csv")
    pd.DataFrame({"t": r.t, **vals}).to_csv(p, index=False, float_format="%.17g")
    return p


# --- specs ----------------------------------------------------------------------------------------------------------
def spec_for(fmt: str, v: dict, files_glob: str, _unused, folder: str, kind=None) -> dict:
    col = (lambda c: c) if fmt == "csv" else (lambda c: ref_of(fmt, c, kind))
    s = {"vehicle": "stress94", "source": {"files": files_glob}, "frame": v["frame"]}
    if fmt == "csv":
        s["time"] = {"column": "t", "unit": "s"}
        if v["resample"] != 10:
            s["resample_hz"] = v["resample"]
    else:
        s["source"]["format"] = fmt
        s["resample_hz"] = v["resample"]
        if fmt == "lcm":
            s["source"]["lcm_types"] = [os.path.join(folder, "types", "*.lcm")]
        if fmt == "dds" and kind == "own_idl":
            s["source"]["dds_types"] = [os.path.join(folder, "types", "*.idl")]
        if kind in TWO_WAYS:
            s["source"]["dds_writer"] = kind
    s["session_date"] = ({"from": "recording"} if v["date"] == "recording" else
                         {"from": "constant", "value": "2024-02-16"} if v["date"] == "constant" else
                         {"from": "filename", "pattern": r"(\d{4}-\d{2}-\d{2})", "format": "%Y-%m-%d"})
    s["body_velocity"] = {"columns": {c: col(c) for c in "uvwpqr"}, "linear_unit": v["lin_unit"],
                          "angular_unit": v["ang_unit"]}
    if v["velocity"] == "world":
        s["body_velocity"]["linear_frame"] = "world"
    if v["velocity"] == "mount":
        s["body_velocity"].update({"linear_mount_rpy_deg": [180, 0, 0], "angular_mount_rpy_deg": [0, 0, 90]})
    s["orientation"] = ({"quaternion": {c: col(f"q{c}") for c in "xyzw"}} if v["orientation"] == "quat" else
                        {"euler": {k: col(k) for k in ("roll", "pitch", "yaw")},
                         "unit": "deg" if v["orientation"] == "euler_deg" else "rad"})
    if v["orientation"] != "quat":
        s["orientation"]["euler"]["unit"] = s["orientation"].pop("unit")
    a = v["actuation"]
    if a == "forces":
        s["wrench"] = {"columns": {c: col(c) for c in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")}}
    else:
        th = {"pwm_columns": [col(f"m{i}") for i in range(8)]}
        cfg = tm.bluerov2_heavy()
        if a in ("pwm_preset", "pwm_voltage", "pwm_nominal_voltage"):
            th["preset"] = "bluerov2_heavy"
            if a == "pwm_voltage":
                th["voltage_column"] = col("volt")
            if a == "pwm_nominal_voltage":
                th["voltage"] = 14.8
        elif a == "pwm_curve_voltage":   # a lab's own T200 table, measured at 16 V, scaled to each logged voltage
            c = tm.ThrustCurve.t200_bluerov2_dataset()
            p = os.path.join(os.path.dirname(folder), "curve_pwm.csv")   # next to the logs, not among them
            pd.DataFrame({"pwm_us": c.pwm_us, "thrust_n": c.thrust_n}).to_csv(p, index=False)
            th.update({"layout": _layout(cfg), "curve_csv": p, "curve_voltage": 16.0, "voltage_column": col("volt")})
        elif a == "pwm_max_by_voltage":   # a lab's own table at 16 V, rescaled by its own maxima table (not an OPTION:
            # adding one would reshuffle the seeded pairwise rows; it has its own X rows instead)
            c = tm.ThrustCurve.t200_bluerov2_dataset()
            p = os.path.join(os.path.dirname(folder), "curve_pwm_max.csv")
            pd.DataFrame({"pwm_us": c.pwm_us, "thrust_n": c.thrust_n}).to_csv(p, index=False)
            mx = {v: [f * tm.KGF, r * tm.KGF] for v, (f, r) in tm.T200_PUBLISHED_MAX_KGF.items()}
            th.update({"layout": _layout(cfg), "curve_csv": p, "curve_voltage": 16.0, "max_thrust_by_voltage": mx,
                       "voltage_column": col("volt")})
        elif a in ("pwm_layout", "pwm_t200_layout"):
            th["layout"] = _layout(cfg)
            if a == "pwm_t200_layout":
                th["curve"] = "t200"
        elif a == "pwm_allocation":
            p = os.path.join(os.path.dirname(folder), "allocation.csv")
            np.savetxt(p, cfg.allocation, delimiter=",", fmt="%.17g")
            th.update({"allocation_csv": p, "directions": cfg.directions.astype(int).tolist()})
        else:
            th.update({"preset": "bluerov2_heavy", "command": "normalized",
                       "command_range": [0, 1] if a == "norm_range01" else [-1, 1]})
            if a == "norm_custom":   # your own command-to-thrust table: with a layout (a preset fixes its curve)
                c = tm.ThrustCurve.t200_bluerov2_dataset()
                p = os.path.join(os.path.dirname(folder), "curve.csv")
                pd.DataFrame({"command": (c.pwm_us - 1500) / 400, "thrust_n": c.thrust_n}).to_csv(p, index=False)
                del th["preset"]
                th.update({"layout": _layout(cfg), "curve_csv": p})
        s["wrench"] = {"thrusters": th}
    kind = v.get("tether")   # the velocity columns stand in for the pull and the tension: numbers every format carries
    if kind in ("pull_world", "pull_body"):
        s["tether"] = {"pull": {"x": col("u"), "y": col("v"), "z": col("w"), "frame": kind[5:]},
                       "attach_m": [-0.2, 0.0, 0.05]}
    elif kind:
        s["tether"] = {"position": {"x": col("px"), "y": col("py"), "z": col("pz"), "unit": v["position"]},
                       "anchor_m": [0.0, 0.0, -2.0], "attach_m": [-0.2, 0.0, 0.05],
                       **({"tension_column": col("u"), "tension_delay_s": 0.3} if kind.startswith("tension") else
                          {"files": ".", "cable": {"length_m": 3.0, "anchor_stiffness_n_per_m": 100}})}
        if kind == "tension_cut":
            s["tether"].update(drop_above_n=0.25, drop_margin_s=0.2)
            s["min_segment_s"] = 2.0
        if kind == "cable_leave_out":   # the setting is read the same in every format; this recording's cable is readable
            s["tether"]["unreadable"] = "leave_out"
    if v["position"] != "none":
        s["position"] = {"x": col("px"), "y": col("py"), "z": col("pz"), "unit": v["position"]}
    if v["exclude"] != "none":   # a speed glitch rule; with min_segment_s, shorter pieces are discarded
        lim = 0.25 * {"m/s": 1, "cm/s": 100, "mm/s": 1000, "knots": 1 / KNOTS}[v["lin_unit"]]
        s["exclude_samples"] = [{"column": col("u"), **({"below": -lim} if v["exclude"] == "rule_below"
                                                         else {"above": lim})}]
        if v["exclude"] == "rule_minseg30":
            s["min_segment_s"] = 30.0
    if v["checks"] != "none":
        s["skip_checks"] = ["force_direction" if v["checks"] == "skip_force" else "orientation_vs_position"]
    if v["stamp"] != "default" and fmt in TYPED:
        s["source"]["stamp"] = v["stamp"]
    case = v.get("sensors", "none")
    if case != "none":
        extra = sensor_spec(case, col)
        if "skip_checks" in extra:
            s["skip_checks"] = list(dict.fromkeys(s.get("skip_checks", []) + extra.pop("skip_checks")))
        s.update(extra)
        if case == "dvl_keep":
            s["body_velocity"]["columns"].update({c: col(d) for c, d in zip("uvw", ("du", "dv", "dw"))})
            s["body_velocity"]["linear_gaps"] = "keep"
        if case == "dvl_zeros":
            s["body_velocity"]["columns"].update({c: col(d) for c, d in zip("uvw", ("du", "dv", "dw"))})
            s["body_velocity"].update(linear_gaps="keep", linear_scale=1.05, linear_drop_when=[
                {"column": col("dvar"), "above": 0.99}, {"column": col("dconf"), "below": 50.0}])
        if case == "dvl_interpolate":
            s["body_velocity"]["linear_gaps"] = "interpolate"
        if case == "attitude_delay":
            s["body_velocity"]["angular_delay_s"] = 0.2
            s["orientation"]["delay_s"] = 0.1
    return s


def _layout(cfg) -> list:
    """The preset's thrusters as a layout: positions (least-norm, giving the same torques) and directions."""
    B = cfg.allocation
    return [{"position_m": (np.cross(B[:3, i], B[3:, i]) / np.dot(B[:3, i], B[:3, i])).round(12).tolist(),
             "direction": B[:3, i].round(12).tolist(), "reversed": bool(cfg.directions[i] < 0)} for i in range(8)]


# --- one round trip -------------------------------------------------------------------------------------------------
def round_trip(fmt: str, recs: list, v: dict, tag: str, kind=None) -> dict:
    """Ingest the variant through `fmt` and through a CSV with the same content; compare the canonical outputs."""
    root = os.path.join(DATA, tag)
    shutil.rmtree(root, ignore_errors=True)
    fdir, cdir = os.path.join(root, fmt, "logs"), os.path.join(root, "csv", "logs")
    for r in recs:
        vals = values(r, v)
        write_format(fmt, r, vals, fdir, v, kind)
        write_csv(r, vals, cdir)
    pat = PATTERN[fmt]
    outs = {}
    t0 = time.time()
    for route, folder, glob_ in ((fmt, fdir, os.path.join(fdir, pat)), ("csv", cdir, os.path.join(cdir, "*.csv"))):
        spec = spec_for(route, v, glob_, None, folder, kind)
        sp = os.path.join(root, f"{route}.yaml")
        yaml.safe_dump(spec, open(sp, "w"), sort_keys=False)
        out = os.path.join(root, route, "ingested")
        try:
            outs[route] = (out, di.ingest(di.load_ingest_spec(sp), out))
        except Exception as e:
            return {"error": f"{route}: {type(e).__name__}: {e}"[:400], "seconds": time.time() - t0}
    summ = outs[fmt][1]
    warned = summ.get("warnings", []) + [w for f in summ.get("files", []) for w in f.get("warnings", [])]
    return compare(outs[fmt][0], outs["csv"][0], v) | {"seconds": round(time.time() - t0, 1),
                                                        "warnings_fmt": list(dict.fromkeys(warned))[:8]}


def _largest(a, b) -> float:
    """The largest difference. A number against a NaN is infinitely different: max(0.0, nan) is 0.0, which would pass."""
    differ = ~((a == b) | (np.isnan(a) & np.isnan(b)))
    d = np.abs(a[differ] - b[differ])
    return 0.0 if not d.size else float("inf") if not np.isfinite(d).all() else float(d.max())


def compare(a: str, b: str, v: dict) -> dict:
    fa = sorted(f for f in os.listdir(a) if f.endswith(".csv"))
    fb = sorted(f for f in os.listdir(b) if f.endswith(".csv"))
    if fa != fb:
        return {"same_files": False, "fmt_files": fa[:5], "csv_files": fb[:5]}
    if not fa:
        return {"error": "neither route wrote a recording"}
    worst, rows = {}, 0
    for f in fa:
        x, y = pd.read_csv(os.path.join(a, f)), pd.read_csv(os.path.join(b, f))
        n = min(len(x), len(y))
        rows += n
        if abs(len(x) - len(y)) > (1 if v["resample"] != 10 else 0):
            return {"same_files": True, "rows_differ": [f, len(x), len(y)]}
        if list(x.columns) != list(y.columns):
            return {"same_files": True, "columns_differ": [f, list(x.columns), list(y.columns)]}
        for c in x.columns:
            if c in ("qx", "qy", "qz", "qw"):
                continue
            a_, b_ = x[c].to_numpy(dtype=float)[:n], y[c].to_numpy(dtype=float)[:n]
            if not np.array_equal(np.isnan(a_), np.isnan(b_)):   # a reading on one route and none on the other
                return {"same_files": True, "readings_differ": [f, c, int(np.isnan(a_).sum()), int(np.isnan(b_).sum())]}
            worst[c] = max(worst.get(c, 0.0), _largest(a_, b_))
        # orientation: q and -q are the same rotation (the model uses it sign-free), so compare the rotations
        qa, qb = x[["qx", "qy", "qz", "qw"]].to_numpy()[:n], y[["qx", "qy", "qz", "qw"]].to_numpy()[:n]
        sign = np.where((qa * qb).sum(1) < 0, -1.0, 1.0)[:, None]
        worst["orientation"] = max(worst.get("orientation", 0.0), _largest(qa, sign * qb))
    return {"same_files": True, "recordings": len(fa), "rows": rows, "max_abs_diff": max(worst.values()),
            "worst_column": max(worst, key=worst.get)}


TOL = 1e-6   # well under any sensor's resolution; the routes differ only by float rounding in interpolation


def _ok(res: dict) -> bool:
    return ("error" not in res and res.get("same_files") and "rows_differ" not in res and "columns_differ" not in res
            and "readings_differ" not in res and res["max_abs_diff"] < TOL)


def s_sensors() -> None:
    """The sensor suite (#96): each sensor case through each format against the CSV route: the same readings, in the
    same samples, converted the same, and the same sensor columns, NaN in the same places."""
    recs = recordings("sample")[:2]
    for fmt in FORMATS:
        for case, what in SENSOR_CASES.items():
            v = {**BASE, "sensors": case}
            res = round_trip(fmt, recs, v, f"SN-{fmt}-{case}")
            sens = None
            if "error" not in res:
                root = os.path.join(DATA, f"SN-{fmt}-{case}", fmt, "ingested")
                try:
                    rep = json.load(open(os.path.join(root, "ingest_report.json")))
                    sens = {k: {"readings": c["readings"], "rate_hz": c["rate_hz"]}
                            for k, c in (rep.get("sensors") or {}).get("sensors", {}).items()}
                    res["axes_not_seen"] = (rep.get("sensors") or {}).get("axes_not_seen")
                except (OSError, ValueError):
                    pass
            res["sensors"] = sens
            ok = _ok(res) and (case in ("other_check", "odometry_check", "dvl_interpolate", "attitude_delay") or bool(sens))
            record(F, f"SN-{fmt}-{case}", "sensor", case, f"{fmt}: {what}", "bluerov sample", res,
                   f"same as the CSV route (< {TOL:g}), sensor readings in the same samples", ok,
                   res.get("seconds", 0))


# --- fast rows ------------------------------------------------------------------------------------------------------
def r_full() -> None:
    """Every real recording, through each format, the baseline variant."""
    recs = recordings("all")
    for fmt in FORMATS:
        res = round_trip(fmt, recs, BASE, f"R-{fmt}")
        record(F, f"R-{fmt}", "format", fmt, f"all {len(recs)} real recordings through {fmt} vs CSV", "bluerov+uri",
               res, f"same canonical recordings (max |diff| < {TOL:g})", _ok(res), res.get("seconds", 0))


def v_one_at_a_time() -> None:
    for fmt in FORMATS:
        for var, opts in OPTIONS.items():
            for o in opts:
                if o == BASE[var] and var != "actuation" or var == "stamp" and fmt not in TYPED:
                    continue
                v = {**BASE, var: o}
                recs = recordings("pwm" if str(v["actuation"]).startswith(("pwm", "norm")) else "sample")
                if v["actuation"] != "forces":
                    recs = recs[:2]
                res = round_trip(fmt, recs, v, f"V-{fmt}-{var}-{o}".replace("/", "_"))
                record(F, f"V-{fmt}-{var}-{o}", var, o, f"{fmt}: {var} = {o}", "bluerov sample", res,
                       f"same as the CSV route (< {TOL:g})", _ok(res), res.get("seconds", 0))


def pairwise_cases(names: list) -> list:
    """All-pairs combinations of OPTIONS (a greedy cover: every pair of values of any two variables appears)."""
    need = {(a, x, b, y) for a, b in itertools.combinations(names, 2) for x in OPTIONS[a] for y in OPTIONS[b]}
    cases = []
    rng = np.random.default_rng(94)
    while need:
        best, gain = None, -1
        for _ in range(60):
            c = {n: OPTIONS[n][rng.integers(len(OPTIONS[n]))] for n in names}
            g = sum((a, c[a], b, c[b]) in need for a, b in itertools.combinations(names, 2))
            if g > gain:
                best, gain = c, g
        cases.append(best)
        need -= {(a, best[a], b, best[b]) for a, b in itertools.combinations(names, 2)}
    return cases


PAIR_NAMES = ["actuation", "velocity", "orientation", "frame", "lin_unit", "ang_unit", "date", "position"]


def p_pairwise() -> None:
    cases = pairwise_cases(PAIR_NAMES)
    for fmt in FORMATS:
        for i, c in enumerate(cases):
            v = {**BASE, **c}
            recs = recordings("pwm")[:1] if v["actuation"] != "forces" else recordings("sample")[:2]
            res = round_trip(fmt, recs, v, f"P-{fmt}-{i}")
            record(F, f"P-{fmt}-{i}", "pairwise", json.dumps(c), f"{fmt}: all-pairs case {i + 1} of {len(cases)}",
                   "bluerov sample", res, f"same as the CSV route (< {TOL:g})", _ok(res), res.get("seconds", 0))


def k_field_kinds() -> None:
    recs = recordings("sample")[:1]
    cases = [("px4", "multi_instance", {**BASE, "actuation": "pwm_preset"}),
             ("moos", "keyvalue", BASE), ("moos", "source", BASE), ("lcm", "nested", BASE),
             ("dds", "nested", BASE), ("dds", "keyed", {**BASE, "actuation": "pwm_preset"}), ("dds", "own_idl", BASE)]
    for fmt, kind, v in cases:
        if fmt not in FORMATS:
            continue
        rr = recordings("pwm")[:1] if v["actuation"] != "forces" else recs
        res = round_trip(fmt, rr, v, f"K-{fmt}-{kind}", kind)
        record(F, f"K-{fmt}-{kind}", "field kind", kind, f"{fmt}: {kind} fields", "bluerov", res,
               f"same as the CSV route (< {TOL:g})", _ok(res), res.get("seconds", 0))


def k_dds_writer() -> None:
    """A DVL topic whose messages can be read two ways. With dds_writer, right; without it, refused, saying so; and with
    the other program named, not the same numbers, so the setting is what decides."""
    if "dds" not in FORMATS:
        return
    for writer, other in (("fastdds", "cyclonedds"), ("cyclonedds", "fastdds")):
        tag = f"K-dds-writer_{writer}"
        res = round_trip("dds", recordings("sample")[:1], BASE, tag, writer)
        root = os.path.join(DATA, tag)
        says = {}
        for label, name in (("unsaid", None), ("other", other)):
            spec = yaml.safe_load(open(os.path.join(root, "dds.yaml")))
            spec["source"].pop("dds_writer")
            if name:
                spec["source"]["dds_writer"] = name
            folder = os.path.join(root, label)
            os.makedirs(folder, exist_ok=True)
            try:
                _ingest_one(spec, folder)
                a, b = (pd.read_csv(_glob(os.path.join(root, d, "*.csv"))[0]) for d in (f"{label}/out", "dds/ingested"))
                says[label] = "same numbers" if len(a) == len(b) and np.allclose(a["Bu"], b["Bu"]) else "other numbers"
            except di.IngestError as e:
                says[label] = str(e).replace(root + os.sep, "")
        res.update(says)
        ok = _ok(res) and all(x in says["unsaid"] for x in ("two ways", "dds_writer")) and says["other"] != "same numbers"
        record(F, tag, "field kind", f"dds_writer: {writer}", f"dds: messages readable two ways, settled by dds_writer: {writer}",
               "bluerov", res, f"with it, same as the CSV route (< {TOL:g}); without it, refused as readable two ways", ok,
               res.get("seconds", 0))


# --- damage ---------------------------------------------------------------------------------------------------------
def _one_log(fmt: str, v=BASE, kind=None) -> tuple:
    r = recordings("sample")[0]
    folder = tempfile.mkdtemp(prefix=f"d94_{fmt}_", dir=DATA)
    vals = values(r, v)
    p = write_format(fmt, r, vals, folder, v, kind)
    spec = spec_for(fmt, v, p, None, folder, kind)
    return r, vals, p, spec, folder


def _ingest_one(spec: dict, folder: str):
    sp = os.path.join(folder, "spec.yaml")
    yaml.safe_dump(spec, open(sp, "w"))
    return di.ingest(di.load_ingest_spec(sp), os.path.join(folder, "out"))


def d_damage() -> None:
    os.makedirs(DATA, exist_ok=True)
    for fmt in FORMATS:
        r, vals, p, spec, folder = _one_log(fmt)
        _ingest_one(spec, folder)
        clean = pd.read_csv(sorted(_glob(os.path.join(folder, "out", "*.csv")))[0])
        raw = open(p, "rb").read()
        cases = {
            "truncated_50pct": raw[: len(raw) // 2],
            "truncated_99pct": raw[: int(len(raw) * 0.99)],
            "corrupt_middle": raw[: len(raw) // 2] + bytes(np.random.default_rng(1).integers(0, 256, 400, dtype=np.uint8)) + raw[len(raw) // 2 + 400:],
            "empty": b"",
        }
        for label, data in cases.items():
            q = p.replace(os.path.basename(p), f"dmg_{label}_{os.path.basename(p)}")
            open(q, "wb").write(data)
            res = _damage_check(fmt, spec, q, folder, clean, label, p)
            record(F, f"D-{fmt}-{label}", "damage", label, f"{fmt}: {label.replace('_', ' ')}", r.name, res,
                   "a counted warning and correct values where the log is intact, or a plain refusal", res["ok"])
            os.remove(q)
        for label in ("gap", "nan", "out_of_order", "duplicates", "missing_variable", "string_value", "wrong_types"):
            if label == "string_value" and fmt != "moos" or label == "wrong_types" and fmt not in TYPED:
                continue
            res = _structural(fmt, label, r, vals, folder, spec, clean)
            record(F, f"D-{fmt}-{label}", "damage", label, f"{fmt}: {label.replace('_', ' ')}", r.name, res,
                   "a counted warning and correct values, or a plain refusal", res["ok"])
        shutil.rmtree(folder, ignore_errors=True)


def d_fuzz(n: int = 40) -> None:
    """Random damage, n logs per format: cut anywhere, bytes flipped, garbage inserted or a block wiped. Each must
    ingest or be refused with a plain IngestError: never another exception."""
    os.makedirs(DATA, exist_ok=True)
    rng = np.random.default_rng(94)
    for fmt in FORMATS:
        r, vals, p, spec, folder = _one_log(fmt)
        raw = open(p, "rb").read()
        crashes, refused, read = [], 0, 0
        for i in range(n):
            b = bytearray(raw)
            kind = ("cut", "flip", "insert", "wipe")[i % 4]
            at = int(rng.integers(0, len(b)))
            if kind == "cut":
                b = b[:at]
            elif kind == "flip":
                for j in rng.integers(0, len(b), int(rng.integers(1, 50))):
                    b[j] = int(rng.integers(0, 256))
            elif kind == "insert":
                b[at:at] = bytes(rng.integers(0, 256, int(rng.integers(1, 2000)), dtype=np.uint8))
            else:
                b[at:at + 2000] = bytes(min(2000, len(b) - at))
            q = p.replace(os.path.basename(p), f"fuzz{i}_{os.path.basename(p)}")
            open(q, "wb").write(bytes(b))
            res = _damage_check(fmt, spec, q, folder, None, f"fuzz{i}")
            os.remove(q)
            if "crash" in res:
                crashes.append({"damage": kind, "at": at, "error": res["crash"]})
            elif "refused" in res:
                refused += 1
            else:
                read += 1
        record(F, f"DF-{fmt}", "damage", "random", f"{fmt}: {n} randomly damaged logs (cut, flipped, inserted, wiped)",
               r.name, {"read": read, "refused_plainly": refused, "crashed": len(crashes), "first": crashes[:3]},
               "each read or refused with a plain error; none crash", not crashes)
        shutil.rmtree(folder, ignore_errors=True)


def _glob(p):
    import glob
    return glob.glob(p)


def _lost_span(good: str, damaged: str) -> tuple:
    """((first, last) time of the messages the damaged recording no longer has, or None, the good one's start, its end)."""
    import dds_reader
    times = [{m[0] / 10 ** 9 for ms in dds_reader._read_mcap(f, lambda t: True)[2].values() for m in ms} for f in (good, damaged)]
    gone = times[0] - times[1]
    return (min(gone), max(gone)) if gone else None, min(times[0]), max(times[0])


def _damage_check(fmt, spec, q, folder, clean, label, clean_log=None) -> dict:
    s = {**spec, "source": {**spec["source"], "files": q}}
    out = os.path.join(folder, f"out_{label}")
    shutil.rmtree(out, ignore_errors=True)
    sp = os.path.join(folder, f"{label}.yaml")
    yaml.safe_dump(s, open(sp, "w"))
    try:
        summ = di.ingest(di.load_ingest_spec(sp), out)
    except di.IngestError as e:
        return {"ok": len(str(e)) > 20 and "Traceback" not in str(e), "refused": str(e)[:240]}
    except Exception as e:
        return {"ok": False, "crash": f"{type(e).__name__}: {e}"[:240]}
    got = pd.read_csv(_glob(os.path.join(out, "*.csv"))[0])
    if clean is None:   # random damage: reading it without a crash is the check
        return {"ok": True, "rows": len(got)}
    warned = summ.get("warnings", []) + [w for f in summ.get("files", []) for w in f.get("warnings", [])]
    if fmt == "dds" and label == "corrupt_middle":
        # a damaged block takes all its messages with it, so the first half isn't all there: instead every row outside
        # the lost block, before it and after it, must be right, and no more than that one block may be lost
        lost, first, last = _lost_span(clean_log, q)
        t = first + np.arange(len(clean)) / 10.0
        kept = (t < lost[0] - 0.1) | (t > lost[1] + 0.1) if lost else np.ones(len(clean), bool)
        same = len(got) == len(clean)
        worst = float(np.max(np.abs(got[di.CANONICAL_COLUMNS].to_numpy()[kept] -
                                    clean[di.CANONICAL_COLUMNS].to_numpy()[kept]))) if same else None
        share = (lost[1] - lost[0]) / (last - first) if lost else 0.0
        said = any("damaged block" in w for w in warned) and any("gap(s)" in w for w in warned)
        return {"ok": same and worst < TOL and bool(lost) and share < 0.1 and said, "rows": len(got),
                "clean_rows": len(clean), "rows_outside_the_lost_block": int(kept.sum()), "max_abs_diff_outside": worst,
                "lost_s": round(lost[1] - lost[0], 1) if lost else 0, "warnings": warned[:8]}
    n = min(len(got), len(clean))
    head = float(np.max(np.abs(got[di.CANONICAL_COLUMNS].to_numpy()[: n // 2] -
                               clean[di.CANONICAL_COLUMNS].to_numpy()[: n // 2])))
    return {"ok": head < TOL and (bool(warned) or len(got) == len(clean)), "rows": len(got), "clean_rows": len(clean),
            "max_abs_diff_first_half": head, "warnings": warned[:3]}


def _structural(fmt, label, r, vals, folder, spec, clean) -> dict:
    """Damage made in the content, then written: gaps, NaN, order, duplicates, a missing variable, wrong types."""
    v = dict(vals)
    sub = os.path.join(folder, label)
    os.makedirs(sub, exist_ok=True)
    s = json.loads(json.dumps(spec))
    if label == "gap":   # 3 s of DVL lost
        tops = topics_of(r, v)
        tt, cols = tops["vel"]
        keep = (tt < tt[0] + 100) | (tt > tt[0] + 103)
        tops["vel"] = (tt[keep], {c: x[keep] for c, x in cols.items()})
        p = _write_tops(fmt, r, tops, sub)
    elif label == "nan":
        tops = topics_of(r, v)
        tt, cols = tops["vel"]
        cols = {c: x.copy() for c, x in cols.items()}
        cols["u"][50:55] = np.nan
        tops["vel"] = (tt, cols)
        p = _write_tops(fmt, r, tops, sub)
    elif label in ("out_of_order", "duplicates"):
        tops = topics_of(r, v)
        tt, cols = tops["vel"]
        idx = np.arange(len(tt))
        if label == "out_of_order":
            idx[100:110] = idx[100:110][::-1]
        else:
            idx = np.sort(np.r_[idx, idx[200:210]])
        tops["vel"] = (tt[idx], {c: x[idx] for c, x in cols.items()})
        p = _write_tops(fmt, r, tops, sub)
    elif label == "missing_variable":
        p = _write_tops(fmt, r, topics_of(r, v), sub)
        s["body_velocity"]["columns"]["u"] = {"px4": "dvl_velocity.vnope", "moos": "DVL_NOPE",
                                              "lcm": "DVL.nope[0]", "dds": "Dvl.nope[0]"}[fmt]
    elif label == "string_value":   # MOOS: a string posted under a numeric variable
        p = _write_tops(fmt, r, topics_of(r, v), sub)
        with open(p, "a") as f:
            f.write(f"{r.t[200] - (r.t[0] - 2.0):.6f}   DVL_U   pDVL   no_lock\n")
    elif fmt == "dds":   # your own .idl files, which take the place of the recording's types, and don't match it
        p = _write_tops(fmt, r, topics_of(r, v), sub)
        with open(os.path.join(sub, "dvl.idl"), "w") as f:
            f.write("module strathe_test { @final struct DvlMsg { @key unsigned long unit; float vel[3]; }; };\n")
        s["source"]["dds_types"] = [os.path.join(sub, "*.idl")]
    else:   # LCM: type files that don't match the log
        p = _write_tops(fmt, r, topics_of(r, v), sub)
        tdir = os.path.join(sub, "types")
        for f in _glob(os.path.join(tdir, "*.lcm")):
            open(f, "w").write(open(f).read().replace("double", "float", 1))
        s["source"]["lcm_types"] = [os.path.join(tdir, "*.lcm")]
    s["source"]["files"] = p
    if fmt == "lcm" and label != "wrong_types":
        s["source"]["lcm_types"] = [os.path.join(sub, "types", "*.lcm")]
    sp = os.path.join(sub, "spec.yaml")
    yaml.safe_dump(s, open(sp, "w"))
    try:
        summ = di.ingest(di.load_ingest_spec(sp), os.path.join(sub, "out"))
    except di.IngestError as e:
        want_refusal = label in ("missing_variable", "wrong_types")
        msg = str(e)
        named = ("nope" in msg or "NOPE" in msg) if label == "missing_variable" else ("type" in msg)
        return {"ok": want_refusal and named, "refused": msg[:260]}
    except Exception as e:
        return {"ok": False, "crash": f"{type(e).__name__}: {e}"[:260]}
    if label in ("missing_variable", "wrong_types"):
        return {"ok": False, "accepted": True}
    got = pd.read_csv(_glob(os.path.join(sub, "out", "*.csv"))[0])
    n = min(len(got), len(clean))
    diff = np.abs(got[di.CANONICAL_COLUMNS].to_numpy()[:n] - clean[di.CANONICAL_COLUMNS].to_numpy()[:n])
    bad_rows = int(np.sum(diff.max(axis=1) > TOL))
    warned = summ.get("warnings", []) + [w for f in summ.get("files", []) for w in f.get("warnings", [])]
    allowed = {"gap": 40, "nan": 12, "out_of_order": 0, "duplicates": 0, "string_value": 0}[label]
    return {"ok": bad_rows <= allowed and (bool(warned) or label == "out_of_order"), "rows_changed": bad_rows,
            "allowed": allowed, "warnings": warned[:3]}


def _write_tops(fmt, r, tops, folder) -> str:
    """write_format, from already-made topics (for damage)."""
    v = BASE
    vals_like = {c: None for g in tops.values() for c in g[1]}
    saved = topics_of
    globals()["topics_of"] = lambda r_, vals_: tops
    try:
        return write_format(fmt, r, vals_like, folder, v)
    finally:
        globals()["topics_of"] = saved


# --- size -----------------------------------------------------------------------------------------------------------
def s_size() -> None:
    """One hour at 50 Hz through each format: wall time and peak memory of `strathe ingest` (a fresh process)."""
    r0 = recordings("sample")[0]
    n = 36000   # 1 h at 10 Hz, made from the real recording repeated
    reps = int(np.ceil(n / r0.n))
    big = Rec.__new__(Rec)
    big.name, big.date, big.n = "odom-12-01-2024-run99.csv", r0.date, n
    big.t = r0.t[0] + np.arange(n) * 0.1
    big.F, big.B = np.tile(r0.F, (reps, 1))[:n], np.tile(r0.B, (reps, 1))[:n]
    big.q, big.pwm, big.xyz = np.tile(r0.q, (reps, 1))[:n], None, np.tile(r0.xyz, (reps, 1))[:n]
    for fmt in FORMATS:
        folder = os.path.join(DATA, f"S-{fmt}")
        shutil.rmtree(folder, ignore_errors=True)
        saved = dict(RATE)
        RATE.update({"att": 50, "gyro": 50, "vel": 50, "act": 50})
        try:
            p = write_format(fmt, big, values(big, BASE), folder, BASE)
        finally:
            RATE.clear()
            RATE.update(saved)
        spec = spec_for(fmt, BASE, p, None, folder)
        sp = os.path.join(folder, "spec.yaml")
        yaml.safe_dump(spec, open(sp, "w"))
        t0 = time.time()
        code = ("import resource,sys;sys.path.insert(0,%r);import data_ingestion as di;"
                "di.ingest(di.load_ingest_spec(%r),%r);"
                "print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)") % (CAL, sp, os.path.join(folder, "out"))
        pr = subprocess.run([PY, "-c", code], capture_output=True, text=True)
        secs = time.time() - t0
        rss = int(pr.stdout.strip().splitlines()[-1]) if pr.returncode == 0 else -1
        gb = rss / (1024 ** 3 if sys.platform == "darwin" else 1024 ** 2)
        record(F, f"S-{fmt}", "size", "1 h at 50 Hz", f"{fmt}: a one-hour log ({os.path.getsize(p) / 1e6:.0f} MB)",
               "bluerov repeated", {"seconds": round(secs, 1), "peak_gb": round(gb, 2), "exit": pr.returncode,
                                    "stderr": pr.stderr[-200:]},
               "under 2 minutes and 2 GB", pr.returncode == 0 and secs < 120 and gb < 2, secs)


# --- entry points and the inventory's spec rows ---------------------------------------------------------------------
def e_entry_points() -> None:
    """`strathe ingest`, `strathe calibrate --ingest-spec` (short budget) and the web Convert logs card, per format."""
    import strathe_web as web
    for fmt in FORMATS:
        r, vals, p, spec, folder = _one_log(fmt)
        spec["source"]["files"] = os.path.join(folder, "*" + os.path.splitext(p)[1]) if fmt != "lcm" else \
            os.path.join(folder, PATTERN[fmt])
        sp = os.path.join(folder, "spec.yaml")
        yaml.safe_dump(spec, open(sp, "w"))
        rc, s1 = strathe(["ingest", "--spec", sp, "--out", os.path.join(folder, "cli_out")],
                         os.path.join(folder, "ingest.log"))
        record(F, f"EP-{fmt}-ingest", "entry", "strathe ingest", f"{fmt}: strathe ingest --spec", r.name,
               {"exit": rc, "files": len(_glob(os.path.join(folder, "cli_out", "*.csv")))}, "converts", rc == 0, s1)
        m = web.JobManager(os.path.join(folder, "web"))
        h = web.StratheHandler.__new__(web.StratheHandler)
        h.manager = m
        job = h._start("/jobs/ingest", {"spec": sp, "out": os.path.join(folder, "web_out")})
        job.proc.wait()
        record(F, f"EP-{fmt}-web", "entry", "web Convert logs", f"{fmt}: the web page's Convert logs card", r.name,
               {"exit": job.proc.returncode}, "the job converts", job.proc.returncode == 0)
    r, vals, p, spec, folder = _one_log("px4")
    recs = recordings("sample")
    for fmt in FORMATS:   # calibrate straight from the logs, two days so it holds one out
        folder = os.path.join(DATA, f"EP-{fmt}-cal")
        shutil.rmtree(folder, ignore_errors=True)
        for rr in recs[:3]:
            write_format(fmt, rr, values(rr, BASE), folder, BASE)
        pat = PATTERN[fmt]
        spec = spec_for(fmt, BASE, os.path.join(folder, pat), None, folder)
        sp = os.path.join(folder, "spec.yaml")
        yaml.safe_dump(spec, open(sp, "w"))
        rc, secs = strathe(["calibrate", "--ingest-spec", sp, "--name", f"stress94_{fmt}", "--out",
                            os.path.join(folder, "cal"), "--max-nfev", "3", "--skip-identifiability"],
                           os.path.join(folder, "calibrate.log"))
        ok = rc == 0 and os.path.exists(os.path.join(folder, "cal", "calibration_report.md"))
        record(F, f"EP-{fmt}-calibrate", "entry", "calibrate --ingest-spec", f"{fmt}: calibrate straight from the logs",
               "bluerov 3 days", {"exit": rc}, "converts, calibrates, reports", ok, secs)


def i_independent() -> None:
    """Independent decoders on the same files: pyulog's own CSV export, a plain-text read of the .alog, lcm's own
    EventLog decode, rosbags' CDR decoder for DDS."""
    r = recordings("sample")[0]
    for fmt in FORMATS:
        folder = tempfile.mkdtemp(prefix=f"i94_{fmt}_", dir=DATA)
        vals = values(r, BASE)
        p = write_format(fmt, r, vals, folder, BASE)
        if fmt == "px4":
            import ulog_reader
            pr = subprocess.run([os.path.join(os.path.dirname(PY), "ulog2csv"), "-o", folder, p],
                                capture_output=True, text=True)
            csvs = {os.path.basename(f): pd.read_csv(f) for f in _glob(os.path.join(folder, "*.csv"))}
            ref = next(d for n, d in csvs.items() if "dvl_velocity" in n)
            ours = ulog_reader.read_log(p, ["dvl_velocity.vx"], 10)[0]
            # ulog2csv's raw messages at the 10 Hz instants against ours on the grid
            t_ref = (ref["timestamp"].to_numpy() / 1e6)
            got = np.interp(t_ref[:200], ours["__bag_time_s__"].to_numpy() - ours["__bag_time_s__"].to_numpy()[0]
                            + t_ref[0], ours["dvl_velocity.vx"].to_numpy())
            d = float(np.max(np.abs(got - ref["vx"].to_numpy()[:200])))
            record(F, f"I-{fmt}", "independent", "pyulog ulog2csv", "px4: values against pyulog's own ulog2csv export",
                   r.name, {"exit": pr.returncode, "max_abs_diff": d}, f"< {TOL:g}", pr.returncode == 0 and d < TOL)
        elif fmt == "moos":
            import moos_reader
            lines = [ln.split() for ln in open(p) if ln and not ln.startswith("%%")]
            plain = np.array([float(x[3]) for x in lines if x[1] == "DVL_U"])
            ours = moos_reader.read_log(p, ["DVL_U"], 10)[0]["DVL_U"].to_numpy()
            d = float(np.max(np.abs(plain[:len(ours)] - ours)))
            record(F, f"I-{fmt}", "independent", "plain text", "moos: values against a plain-text read of the .alog",
                   r.name, {"max_abs_diff": d}, f"< {TOL:g}", d < TOL)
        elif fmt == "dds":
            _dds_against_rosbags(r, vals, folder)
        else:
            import lcm
            import lcm_reader
            types = lcm_reader.load_types([os.path.join(folder, "types", "*.lcm")])
            log = lcm.EventLog(p, "r")
            own = []
            while True:
                ev = log.read_next_event()
                if ev is None:
                    break
                if ev.channel == "DVL":
                    own.append(types[ev.data[:8]].decode(ev.data).vel[0])
            ours = lcm_reader.read_log(p, ["DVL.vel[0]"], 10, type_files=[os.path.join(folder, "types", "*.lcm")])[0]
            d = float(np.max(np.abs(np.array(own[:len(ours)]) - ours["DVL.vel[0]"].to_numpy())))
            record(F, f"I-{fmt}", "independent", "lcm EventLog", "lcm: values against lcm's own decode", r.name,
                   {"max_abs_diff": d}, f"< {TOL:g}", d < TOL)
        shutil.rmtree(folder, ignore_errors=True)


def _dds_against_rosbags(r: Rec, vals: dict, folder: str) -> None:
    """The recording as a ROS 2 .mcap bag written by the rosbags library (its CDR encoder, its file writer), then the
    lone .mcap read by dds_reader: the decoder and the file layout against an implementation that isn't ours. rosbags
    has no XCDR2, so that encoding is checked against bytes worked out by hand (tests/test_dds_reader.py)."""
    import dds_reader
    from rosbags.rosbag2 import StoragePlugin, Writer
    from rosbags.typesys import Stores, get_typestore
    ts = get_typestore(Stores.ROS2_HUMBLE)
    ty = lambda n: ts.types[n]   # noqa: E731
    tt = r.t
    bag = os.path.join(folder, "bag")
    with Writer(bag, version=9, storage_plugin=StoragePlugin.MCAP) as w:
        c = w.add_connection("/imu", "sensor_msgs/msg/Imu", typestore=ts)
        for i, t in enumerate(tt):
            ns = int(round(t * 1e9))
            V3, cov = ty("geometry_msgs/msg/Vector3"), np.zeros(9)
            m = ty("sensor_msgs/msg/Imu")(
                ty("std_msgs/msg/Header")(ty("builtin_interfaces/msg/Time")(ns // 10 ** 9, ns % 10 ** 9), "base_link"),
                ty("geometry_msgs/msg/Quaternion")(*(float(vals[f"q{k}"][i]) for k in "xyzw")), cov,
                V3(*(float(vals[k][i]) for k in "pqr")), cov, V3(*(float(vals[k][i]) for k in "uvw")), cov)
            w.write(c, ns, ts.serialize_cdr(m, "sensor_msgs/msg/Imu"))
    cols = {f"/imu.angular_velocity.{a}": k for a, k in zip("xyz", "pqr")} | {
        f"/imu.linear_acceleration.{a}": k for a, k in zip("xyz", "uvw")}
    lone = os.path.join(folder, "lone.mcap")
    shutil.copy(_glob(os.path.join(bag, "*.mcap"))[0], lone)
    df, _ = dds_reader.read_log(lone, list(cols), 10)
    d = max(float(np.max(np.abs(df[c].to_numpy() - vals[k][:len(df)]))) for c, k in cols.items())
    record(F, "I-dds", "independent", "rosbags", "dds: a recording written by the rosbags library, read back", r.name,
           {"rows": len(df), "max_abs_diff": d}, f"< {TOL:g}", d < TOL and len(df) == len(tt))


def x_spec_rules() -> None:
    """The spec's rules for log formats: a time block, message_types or lcm_types where they don't belong, a missing
    resample_hz, lcm without lcm_types: each refused with a sentence."""
    base = {"vehicle": "x", "source": {"files": "x"}, "session_date": {"from": "recording"},
            "body_velocity": {"columns": {c: c for c in "uvwpqr"}},
            "orientation": {"quaternion": {c: c for c in "xyzw"}},
            "wrench": {"columns": {c: c for c in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")}}}
    for fmt in FORMATS:
        cases = {"time_block": {"time": {"column": "t"}, "resample_hz": 10},
                 "no_resample": {},
                 "message_types": {"resample_hz": 10, "source": {"files": "x", "format": fmt, "message_types": ["a.msg"]}},
                 **({"stamp": {"resample_hz": 10, "source": {"files": "x", "format": fmt, "stamp": "receive"}}}
                    if fmt not in TYPED else {}),
                 **({"dds_types_elsewhere": {"resample_hz": 10, "source": {"files": "x", "format": fmt, **(
                     {"lcm_types": ["t.lcm"]} if fmt == "lcm" else {}), "dds_types": ["t.idl"]}},
                     "dds_writer_elsewhere": {"resample_hz": 10, "source": {"files": "x", "format": fmt, **(
                         {"lcm_types": ["t.lcm"]} if fmt == "lcm" else {}), "dds_writer": "fastdds"}}} if fmt != "dds" else {}),
                 "lcm_types_elsewhere" if fmt != "lcm" else "lcm_without_types":
                     {"resample_hz": 10, "source": {"files": "x", "format": fmt,
                                                    **({"lcm_types": ["t.lcm"]} if fmt != "lcm" else {})}}}
        for label, extra in cases.items():
            s = json.loads(json.dumps(base))
            s["source"]["format"] = fmt
            s.update({k: v for k, v in extra.items() if k != "source"})
            if "source" in extra:
                s["source"] = extra["source"]
            try:
                di.IngestSpec.model_validate(s)
                ok, msg = False, "accepted"
            except Exception as e:
                ok, msg = "Traceback" not in str(e), str(e).splitlines()[-1][:200] if str(e) else ""
                ok = ok and any(w in str(e) for w in ("time", "resample_hz", "message_types", "lcm_types", "dds_types",
                                             "dds_writer", "stamp"))
            record(F, f"X-{fmt}-{label}", "spec rule", label, f"{fmt}: {label.replace('_', ' ')} refused", "-",
                   {"message": msg}, "a plain refusal naming the key", ok)


def x_max_thrust_by_voltage() -> None:
    """max_thrust_by_voltage (a thruster's own maxima, for voltage rescaling) through each format vs the CSV route."""
    for fmt in FORMATS:
        v = {**BASE, "actuation": "pwm_max_by_voltage"}
        res = round_trip(fmt, recordings("pwm")[:2], v, f"X-{fmt}-max_thrust_by_voltage")
        record(F, f"X-{fmt}-max_thrust_by_voltage", "actuation", "pwm_max_by_voltage",
               f"{fmt}: a lab table rescaled by its own max_thrust_by_voltage", "bluerov sample", res,
               f"same as the CSV route (< {TOL:g})", _ok(res), res.get("seconds", 0))


TETHER_ROWS = {"pull_world": "none", "pull_body": "none", "tension": "cm", "cable": "mm", "tension_m": "m", "tension_cut": "m",
               "cable_leave_out": "mm"}


def x_tether() -> None:
    """The tether: block (a logged pull, a logged tension, or the cable model) through each format vs the CSV route."""
    for fmt in FORMATS:
        for kind, pos in TETHER_ROWS.items():
            v = {**BASE, "tether": kind.replace("_m", "") if kind == "tension_m" else kind, "position": pos}
            res = round_trip(fmt, recordings("sample")[:1], v, f"X-{fmt}-tether_{kind}")
            cut = kind == "tension_cut"      # the sample has 2000 rows uncut: some must go, and some must stay
            record(F, f"X-{fmt}-tether_{kind}", "tether", kind, f"{fmt}: the tether's pull from {kind}", "bluerov sample",
                   res, f"same as the CSV route (< {TOL:g})" + (", with some samples cut" if cut else ""),
                   _ok(res) and (not cut or 0 < res["rows"] < 1990), res.get("seconds", 0))


def c_check() -> None:
    """`strathe check` lists pyulog and lcm: present, and (with an import that fails) missing, with the pip line."""
    rc, secs = strathe(["check"], os.path.join(DATA, "check.log"))
    text = open(os.path.join(DATA, "check.log")).read()
    present = "✅ pyulog" in text and "✅ lcm" in text
    fake = tempfile.mkdtemp(prefix="nolcm_", dir=DATA)
    for m in ("pyulog", "lcm"):
        open(os.path.join(fake, f"{m}.py"), "w").write("raise ImportError('not installed')\n")
    pr = subprocess.run([PY, os.path.join(CAL, "strathe_cli.py"), "check"], capture_output=True, text=True,
                        env={**os.environ, "PYTHONPATH": fake})
    missing = "➖ pyulog not installed" in pr.stdout and "➖ lcm not installed" in pr.stdout
    record(F, "C-check", "entry", "strathe check", "check lists the PX4 and LCM packages, installed and not", "-",
           {"present": present, "missing_shown": missing}, "✅ when installed, ➖ with the reason when not",
           present and missing, secs)


def all_rows() -> set:
    """Every row id this harness writes (the coverage test checks the matrix against it)."""
    rows = {f"R-{f}" for f in ALL_FORMATS} | {"C-check", "I-px4-real", "I-px4-real-ingest"}
    for f in ALL_FORMATS:
        rows |= {f"V-{f}-{var}-{o}" for var, opts in OPTIONS.items() for o in opts
                 if (o != BASE[var] or var == "actuation") and (var != "stamp" or f in TYPED)}
        rows |= {f"P-{f}-{i}" for i in range(len(pairwise_cases(PAIR_NAMES)))}
        rows |= {f"D-{f}-{d}" for d in ("truncated_50pct", "truncated_99pct", "corrupt_middle", "empty", "gap", "nan",
                                        "out_of_order", "duplicates", "missing_variable")}
        rows |= {f"S-{f}", f"I-{f}", f"EP-{f}-ingest", f"EP-{f}-web", f"EP-{f}-calibrate", f"DF-{f}"}
        rows |= {f"X-{f}-{x}" for x in ("time_block", "no_resample", "message_types",
                                       *(("stamp",) if f not in TYPED else ()),
                                       "lcm_types_elsewhere" if f != "lcm" else "lcm_without_types",
                                       *(("dds_types_elsewhere", "dds_writer_elsewhere") if f != "dds" else ()))}
        rows |= {f"E-bluerov-{f}", f"E-uri-{f}", f"X-{f}-max_thrust_by_voltage"}
        rows |= {f"X-{f}-tether_{k}" for k in TETHER_ROWS}
        rows |= {f"SN-{f}-{c}" for c in SENSOR_CASES}   # the sensor suite (#96)
    rows |= {"D-moos-string_value", "D-lcm-wrong_types", "K-px4-multi_instance", "K-moos-keyvalue", "K-moos-source",
             "K-lcm-nested", "K-dds-nested", "K-dds-keyed", "K-dds-own_idl", "K-dds-writer_fastdds",
             "K-dds-writer_cyclonedds", "D-dds-wrong_types", "M-frame_sign_flipped", "M-PX4_time_unit_wrong_by_1000", "M-array_index_dropped",
             "M-DDS_byte_order_ignored", "M-DDS_8-byte_numbers_misaligned",
             "I-lcm-logger", *(f"E-mujoco-{f}" for f in ("px4", "moos", "lcm")), *VH_ROWS, *PR_ROWS}
    return rows


# --- DDS on varying vehicles (#102) ---------------------------------------------------------------------------------
KTH_BAGS = os.path.expanduser("~/strathe_sensor_data/marinarium/raw")         # KTH's Marinarium, public (examples/marinarium)
SOLAQUA = os.path.expanduser("~/marine_sim_mvp/data/raw/solaqua")             # SINTEF's SOLAQUA, public
_PLATFORM = os.path.expanduser("~/strathe_fin_data/proof/P-platform-{}/data")
_OOI = os.path.expanduser("~/strathe_fin_data/ooi_prepared/{}")
VEHICLES = {   # name: (what it is, folder of its recordings, how many, their rate in Hz)
    "dfki": ("real: DFKI's BlueROV2, tether slack", os.path.expanduser("~/strathe_sensor_data/dfki/v"), 57, 10.0),
    "kth": ("real: KTH's Marinarium BlueROV2 on PX4", os.path.expanduser("~/strathe_sensor_data/marinarium/k96/v"), 3, 10.0),
    "uri": ("real: URI's ALPHA RISE AUV at sea", URI, 2, 10.0),
    "ooi-a6263": ("real: OOI's REMUS 600 A6263, fins and rpm", _OOI.format("CP05MOAS-A6263_R00009"), 33, 1.0),
    "ooi-a6264": ("real: OOI's REMUS 600 A6264, fins and rpm", _OOI.format("CP05MOAS-A6264_R00006"), 18, 1.0),
    **{k: (f"simulated: {w}", _PLATFORM.format(k), 4, 10.0) for k, w in (
        ("remus100", "a REMUS 100"), ("lauv", "a LAUV"), ("iver", "an Iver"), ("hugin", "a HUGIN"),
        ("autosub", "an Autosub"), ("xtail", "an X-tail AUV"), ("tethys", "a Tethys (moving mass, buoyancy engine)"))}}
VH_ROWS = ("VH-dds-kth-raw", "VH-dds-solaqua-raw", *(f"VH-dds-{k}" for k in VEHICLES))


def _vehicle_round_trip(name: str, root: str, write=None) -> dict:
    """A vehicle's recordings, every channel they have, as DDS topics and as a CSV of the same: the same ingests.
    write: how the DDS side is made (path, topics, which recording); by default Strathe's own test writer."""
    import data_split as ds
    _, folder, expected, rate = VEHICLES[name]
    files = recording_files(folder, expected)
    said = {ds._rate_hz(f, rate) for f in files}        # the ingest report's, where there is one
    if said != {rate}:
        return {"error": f"the recordings' ingest report says {sorted(said)} Hz, and the harness {rate:g}"}
    groups = {"Wrench": ["Fx", "Fy", "Fz", "Tx", "Ty", "Tz"], "Velocity": ["Bu", "Bv", "Bw"], "rt/imu": ["Bp", "Bq", "Br"],
              "UMAA::EO::Attitude": ["qx", "qy", "qz", "qw"]}
    seen = set()
    for k, f in enumerate(files):
        df = pd.read_csv(f)
        day = pd.to_datetime(ds.extract_date(f), format="%d-%m-%Y")
        t = day.value / 1e9 + 600 + 60 * k + np.arange(len(df)) / rate
        own = dict(groups)
        extra = [c for c in df.columns if c not in sum(groups.values(), [])]
        own.update({f"Sensor.{c}": [c] for c in extra})
        seen |= set(extra)
        tops = {g: Topic(t[ok], {c: df[c].to_numpy(float)[ok] for c in cols}) for g, cols in own.items()
                for ok in [np.all(np.isfinite(df[cols].to_numpy(float)), axis=1)]}
        stem = f"{day:%Y-%m-%d}_{os.path.splitext(os.path.basename(f))[0]}"
        for route in ("dds", "csv"):
            os.makedirs(os.path.join(root, route, "logs"), exist_ok=True)
        path = os.path.join(root, "dds", "logs", stem + ".mcap")
        if write:
            write(path, tops, k)
        else:
            write_dds(path, tops, styles=DDS_STYLES[k % 6:] + DDS_STYLES[:k % 6],
                      compression=("zstd", "lz4", "none", "chunks")[k % 4])
        df.insert(0, "t", t)
        df.to_csv(os.path.join(root, "csv", "logs", stem + ".csv"), index=False, float_format="%.17g")
    where = {c: f"{g}.{c}" for g, cols in {**groups, **{f"Sensor.{c}": [c] for c in seen}}.items() for c in cols}
    outs = {}
    t0 = time.time()
    for route, ext in (("dds", "mcap"), ("csv", "csv")):
        col = where.get if route == "dds" else (lambda c: c)
        s = {"vehicle": name.replace("-", "_"), "source": {"files": os.path.join(root, route, "logs", f"*.{ext}")}, "frame": "frd",
             "session_date": {"from": "recording"}, "body_velocity": {"columns": {a: col("B" + a) for a in "uvwpqr"}},
             "orientation": {"quaternion": {a: col("q" + a) for a in "xyzw"}},
             "wrench": {"columns": {c: col(c) for c in groups["Wrench"]}}}
        if route == "dds":
            s["source"]["format"], s["resample_hz"] = "dds", rate
        else:
            s["time"] = {"column": "t", "unit": "s"}
        fins = {c[4:]: col(c) for c in sorted(seen) if c.startswith("fin_")}
        if fins:
            s["fins"] = {"source": "measured", "unit": "rad", "channels": fins}
        for c, block in (("rpm", "propeller"), ("moving_mass", "moving_mass"), ("buoyancy_change", "buoyancy_engine")):
            if c in seen:
                s[block] = {"column": col(c)}
        if "depth_pressure" in seen:
            s["depth"] = {"column": col("depth_pressure"), "name": "pressure"}
        if fins:   # the fins' forces aren't in the logs' wrench: the checks that compare it with the motion don't apply
            s["skip_checks"] = ["force_direction", "fin_direction", "dvl_vs_depth", "gyro_vs_orientation", "depth_vs_thrust"]
        sp = os.path.join(root, f"{route}.yaml")
        yaml.safe_dump(s, open(sp, "w"), sort_keys=False)
        out = os.path.join(root, route, "ingested")
        try:
            di.ingest(di.load_ingest_spec(sp), out)
            outs[route] = out
        except Exception as e:
            return {"error": f"{route}: {type(e).__name__}: {e}"[:400]}
    return compare(outs["dds"], outs["csv"], BASE) | {"logs": len(files), "extra_channels": sorted(seen), "rate_hz": rate,
                                                       "seconds": round(time.time() - t0, 1)}


def _repack(bag: str, out: str, topics, message_types=(), ros1: bool = False) -> dict:
    """A vehicle's own recorded messages as a lone .mcap. A ROS 2 bag holds the CDR bytes DDS delivered: they're copied
    as they are, not decoded or encoded again. A ROS 1 bag's are turned into CDR by rosbags. Returns {topic: count}."""
    import rosbag_reader as rb
    chans, msgs, counts = [], [], {}
    reader = rb._open(bag, message_types)
    reader.open()
    try:
        conns = [c for c in reader.connections if c.topic in topics]
        for i, c in enumerate(conns):
            text = reader.typestore.generate_msgdef(c.msgtype, ros_version=2)[0]
            chans.append((c.topic, c.msgtype, "ros2msg", text, "cdr"))
        index = {c.id: i for i, c in enumerate(conns)}
        for c, ns, raw in reader.messages(connections=conns):
            raw = bytes(reader.typestore.serialize_cdr(reader.deserialize(raw, c.msgtype), c.msgtype) if ros1 else raw)
            msgs.append((index[c.id], ns, ns, raw))
            counts[c.topic] = counts.get(c.topic, 0) + 1
    finally:
        reader.close()
    write_mcap(out, chans, msgs)
    return counts


class _ExactNs(int):
    """Nanoseconds that turn into seconds exactly. The ROS bag reader works out receive times as ns * 1e-9, which for some
    is the double next to the nearest one (0.24 us off); the DDS reader's are the nearest (tests/test_dds_proofs.py)."""

    def __mul__(self, k):
        return int(self) / 10 ** 9 if k == 1e-9 else int(self) * k


def vh_kth_raw(root: str) -> bool:
    """KTH's BlueROV2: the messages its PX4, motion capture and DDS really sent, byte for byte, ingested by the DDS
    reader from a plain recording and by the ROS bag reader from the bags, with the example's own spec. Both on the same
    exact clock, which is the check; then the ROS bag reader as it is, to show what its rounding of the time changes."""
    import rosbag_reader as rb
    t0, opened = time.time(), rb._open

    def exact(*a, **k):
        reader = opened(*a, **k)
        messages = reader.messages
        reader.messages = lambda *x, **y: ((c, _ExactNs(ns), raw) for c, ns, raw in messages(*x, **y))
        return reader
    bags = sorted(_glob(os.path.join(KTH_BAGS, "rosbag2_*", "metadata.yaml")))
    if len(bags) != 3:
        raise NotHere(f"{KTH_BAGS}: {len(bags)} bags, expected 3. Is the drive plugged in?")
    os.makedirs(os.path.join(root, "dds"))
    spec = yaml.safe_load(open(os.path.join(CAL, "examples", "marinarium", "ingest_marinarium.yaml"), encoding="utf-8"))
    spec["source"]["files"] = os.path.join(KTH_BAGS, "rosbag2_*")
    spec["source"]["message_types"] = [os.path.join(KTH_BAGS, "msg_types", m) for m in spec["source"]["message_types"]]
    parsed = di.IngestSpec.model_validate(spec)
    topics = {c.split(".")[0] for c in parsed.columns()} | {c.split(".")[0] for c in parsed.native_columns()}
    counts = {}
    for bag in map(os.path.dirname, bags):
        for t, n in _repack(bag, os.path.join(root, "dds", os.path.basename(bag) + ".mcap"), topics,
                            parsed.source.message_types).items():
            counts[t] = counts.get(t, 0) + n
    outs = {}
    for route in ("rosbag", "rosbag_exact", "dds"):
        s = json.loads(json.dumps(spec))
        if route == "dds":
            s["source"] = {"files": os.path.join(root, "dds", "*.mcap"), "format": "dds"}
        sp = os.path.join(root, f"{route}.yaml")
        yaml.safe_dump(s, open(sp, "w"))
        outs[route] = os.path.join(root, route + "_out")
        rb._open = exact if route == "rosbag_exact" else opened
        try:
            di.ingest(di.load_ingest_spec(sp), outs[route])
        finally:
            rb._open = opened
    res = compare(outs["dds"], outs["rosbag_exact"], BASE) | {"messages": counts}
    res["with_the_bag_readers_own_clock"] = compare(outs["dds"], outs["rosbag"], BASE).get("max_abs_diff")
    return record(F, "VH-dds-kth-raw", "vehicle", "kth, raw bytes", "dds: the bytes a real BlueROV2's DDS delivered, against the "
           "ROS bag reader", "KTH Marinarium, 3 recordings", res, f"the same ingest (< {TOL:g})", _ok(res), time.time() - t0)


def vh_solaqua_raw(root: str) -> bool:
    """SOLAQUA's BlueROV2: every number in every message of its sensor topics (its own message types: DVL, USBL,
    attitude, depth), by the DDS reader and by the rosbags library."""
    import dds_reader
    import rosbag_reader as rb
    t0 = time.time()
    bags = sorted(_glob(os.path.join(SOLAQUA, "*.bag")))[:4]
    if len(bags) != 4:
        raise NotHere(f"{SOLAQUA}: {len(bags)} bags, expected at least 4")
    n_values, worst, topics_seen, fails = 0, 0.0, set(), []

    def numbers(v, prefix=""):
        if isinstance(v, dict):
            return [x for k, w in v.items() for x in numbers(w, f"{prefix}.{k}")]
        return [(prefix, float(v))] if isinstance(v, (int, float)) else []

    for bag in bags:
        reader = rb._open(bag, ())
        reader.open()
        want = {c.topic for c in reader.connections if c.topic.startswith("/sensor/")}
        theirs = {}
        for c, _, raw in reader.messages(connections=[c for c in reader.connections if c.topic in want]):
            theirs.setdefault(c.topic, []).append(reader.deserialize(raw, c.msgtype))
        reader.close()
        out = os.path.join(root, "solaqua.mcap")
        _repack(bag, out, want, ros1=True)
        topics, channels, messages, schemas, _ = dds_reader._read_mcap(out, lambda t: True)
        for topic, ms in theirs.items():
            topics_seen.add(topic)
            got, _ = dds_reader._decode_topic(out, topic, topics[topic], channels, messages, schemas, {}, {"warnings": []})
            if len(got) != len(ms):
                fails.append([topic, len(got), len(ms)])
                continue
            for (_, _, a), b in zip(got, ms):
                for path, x in numbers(a):
                    y = b
                    for part in path[1:].split("."):
                        y = getattr(y, part, None)
                    if y is None:              # ROS 2's one byte for an empty message
                        continue
                    n_values += 1
                    worst = max(worst, _largest(np.array([x]), np.array([float(y)])))
        os.remove(out)
    return record(F, "VH-dds-solaqua-raw", "vehicle", "solaqua, real messages", "dds: a real BlueROV2's own sensor messages and "
           "types, against the rosbags library", f"SOLAQUA, {len(bags)} recordings",
           {"topics": sorted(topics_seen), "values": n_values, "max_abs_diff": worst, "failed": fails},
           "every value identical", not fails and n_values > 1000 and worst == 0.0, time.time() - t0)


def vehicles(only=()) -> int:
    """Every VH row, or the vehicles named. Each works in its own new folder, so two runs at once or one stopped halfway
    can't touch each other. 0: all passed. 1: something failed. 2: nothing failed, but recordings were missing."""
    import tempfile
    import traceback
    steps = {"kth-raw": (vh_kth_raw, KTH_BAGS), "solaqua-raw": (vh_solaqua_raw, SOLAQUA),
             **{n: (None, VEHICLES[n][1]) for n in VEHICLES}}
    if set(only) - set(steps):
        raise SystemExit(f"vehicles: no {', '.join(sorted(set(only) - set(steps)))}. There are {', '.join(steps)}")
    failed, missing = [], []
    for name, (fn, source) in steps.items():
        if only and name not in only:
            continue
        with tempfile.TemporaryDirectory(prefix=f"strathe_{name}_", ignore_cleanup_errors=True) as root:
            try:
                if fn:
                    ok = fn(root)
                else:
                    res = _vehicle_round_trip(name, root)
                    ok = record(F, f"VH-dds-{name}", "vehicle", name, f"dds: {VEHICLES[name][0]}",
                                f"{VEHICLES[name][2]} recordings", res, f"every channel the same as the CSV route (< {TOL:g})",
                                _ok(res), res.get("seconds", 0))
                if not ok:
                    failed.append(name)
            except Exception as e:
                if isinstance(e, NotHere) or (isinstance(e, OSError) and not os.path.isdir(source)):   # or unplugged halfway
                    print(f"[not here] VH-dds-{name}: {e}", flush=True)
                    missing.append(name)
                    continue
                traceback.print_exc()
                record(F, f"VH-dds-{name}", "vehicle", name, "the step crashed", "-",
                       {"error": f"{type(e).__name__}: {e}"[:300]}, "runs", False)
                failed.append(name)
    print(f"vehicles: {len(failed)} failed{': ' + ', '.join(failed) if failed else ''}; "
          f"{len(missing)} not run, recordings missing{': ' + ', '.join(missing) if missing else ''}", flush=True)
    return 1 if failed else 2 if missing else 0


# --- DDS messages Strathe had no part in making (#102) ---------------------------------------------------------------
PEERS = os.path.expanduser("~/strathe_public_logs/dds_peers")
# cyc/: python -m venv; pip install cyclonedds==11.1.1. fox/: npm install @foxglove/omgidl-parser@1.2.2
# @foxglove/omgidl-serialization@1.2.5. eprosima/: the .mcap files of github.com/eProsima/DDS-Record-Replay,
# ddsreplayer/test/resources/recordings
LIVE = ("uri", "ooi-a6264", "tethys", "lauv")      # sent over a real DDS network: an AUV at sea, fins and rpm, moving mass
CANAL = os.path.expanduser("~/strathe_public_logs/dave_canal/rosbag2_canal")
# TH Lübeck's DAVE measuring run on the Mittellandkanal, CC-BY 4.0, zenodo.org/records/13378669 (rosbag2_canal.zip, unpacked)
FAST_UNREAD = ("long double", "wchar", "a mutable union", "a wstring in XCDR1")   # what LOG_FORMATS.md says is refused
FAST_LIVE = ("uri", "ooi-a6264", "tethys")         # the same, through Fast DDS (stress/dds_fastdds_102.py)
PR_ROWS = ("PR-dds-lab-canal", "PR-dds-cyclone-types", "PR-dds-foxglove", "PR-dds-eprosima", "PR-dds-cyclone-live-bluerov",
           *(f"PR-dds-cyclone-live-{n}" for n in LIVE), "PR-dds-fastdds-types", "PR-dds-fastdds-generated",
           *(f"PR-dds-fastdds-live-{n}" for n in FAST_LIVE))


def _peer(*parts) -> str:
    p = os.path.join(PEERS, *parts)
    if not os.path.exists(p):
        raise NotHere(f"{p} isn't here (see PEERS in run_94.py)")
    return p


def _plain(v):
    """A decoded value as JSON would hold it."""
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return [_plain(x) for x in v] if isinstance(v, (tuple, list, bytes)) else v


def _cyclone(*args) -> str:
    import subprocess
    r = subprocess.run([_peer("cyc", "bin", "python"), os.path.join(HERE, "dds_cyclone_102.py"), *map(str, args)],
                       capture_output=True, text=True, timeout=1800)
    if r.returncode:
        raise RuntimeError(f"CycloneDDS: {(r.stderr or r.stdout)[-300:]}")
    return r.stdout.strip()


def pr_types(root: str, n: int = 3000) -> bool:
    """Random types and values encoded by CycloneDDS, every encoding: each value as it was given, to the last bit. Then
    Foxglove's decoder on the same bytes, where it reads the features used."""
    import re
    import subprocess
    import dds_cdr as cdr
    t0, f = time.time(), os.path.join(root, "types.json")
    _cyclone("types", f, n)
    d = json.load(open(f))
    by, wrong, first, unsaid = {}, 0, None, {"right": 0, "wrong": 0, "refused": 0}
    for r in d["rows"]:
        t = cdr.parse_idl([(r["idl"], "CycloneDDS")])[r["type"]]
        raw = [bytes.fromhex(h) for h, _ in r["messages"]]
        codec = None if isinstance(t, Exception) else cdr.Codec(t, raw, "cyclonedds")
        guess = None if isinstance(t, Exception) else cdr.Codec(t, raw)      # not told which program wrote them
        for b, (h, want) in zip(raw, r["messages"]):
            try:
                ok = codec is not None and repr(_plain(codec.decode(b))) == repr(want)
            except cdr.CdrError:
                ok = False
            try:
                unsaid["right" if repr(_plain(guess.decode(b))) == repr(want) else "wrong"] += 1
            except (cdr.CdrError, AttributeError) as e:
                unsaid["refused" if "two ways" in str(e) else "wrong"] += 1
            by[f"XCDR{r['xcdr']} {b[:2].hex()}"] = by.get(f"XCDR{r['xcdr']} {b[:2].hex()}", 0) + ok
            wrong += not ok
            first = first or (None if ok else [r["idl"][-300:], h[:200]])
    ok = record(F, "PR-dds-cyclone-types", "peer", "cyclonedds 11.1.1", "dds: random types and values encoded by CycloneDDS",
                f"{n} types", {"types": n, "messages_right": by, "wrong": wrong, "first_wrong": first,
                               "without_dds_writer": unsaid, "refused_by_cyclonedds": d["refused_by_cyclonedds"]},
                "every value of every message identical; without dds_writer, none wrong and under 1% refused as readable two ways",
                not wrong and len(by) == 10 and not d["refused_by_cyclonedds"] and not unsaid["wrong"]
                and unsaid["refused"] < unsaid["right"] / 100,
                time.time() - t0)
    t0, g = time.time(), os.path.join(root, "fox.json")
    subprocess.run(["node", os.path.join(HERE, "dds_foxglove_102.mjs"), _peer("fox"), f, g], check=True, capture_output=True)

    def same(a, b):
        if a is None or b is None:
            return a is None and b is None
        k, v = b
        if isinstance(a, bool):
            return k == "b" and a == v
        if isinstance(a, int):
            return k == "n" and int(v) == a
        if isinstance(a, float):
            return k == "n" and repr(float(v)) == repr(a)
        if isinstance(a, str):      # Foxglove gives a char as its code
            return (k == "s" and a == v) or (k == "n" and len(a) == 1 and int(v) == ord(a))
        if isinstance(a, list):
            return k == "l" and len(a) == len(v) and all(map(same, a, v))
        return k == "d" and all(same(x, v.get("$discriminator" if m == "_d" else m)) for m, x in a.items())
    n_same = n_other = n_diff = 0
    for r, x in zip(d["rows"], json.load(open(g))):
        # what its decoder doesn't read as the standard and CycloneDDS write it: optional members, mutable types, unions,
        # the size before a list of enums or strings, and the size of an appendable type inside a final one (it gives the
        # size itself, 30, as that type's first number)
        i = r["idl"]
        plain = not (r["xcdr"] == 2 and "@final" in i and "@appendable" in i) and not re.search(r"@optional|@mutable|union|enum|bitmask|string(<\d+>)? \w+\[|sequence<string|typedef", i)
        for (_, want), y in zip(r["messages"], x.get("messages", [{"error": "type"}] * len(r["messages"]))):
            ok3 = "error" not in y and same(want, y["v"])
            n_same += plain and ok3
            n_diff += plain and not ok3
            n_other += not plain
    return record(F, "PR-dds-foxglove", "peer", "foxglove omgidl 1.2.5", "dds: a third decoder on the same messages",
                  "types made of numbers, strings, lists and nested types", {"agree": n_same, "differ": n_diff,
                  "not_compared_features_it_reads_otherwise": n_other}, "all three agree on every value",
                  not n_diff and n_same > 2000, time.time() - t0) and ok


def pr_eprosima(root: str) -> bool:
    """The recordings in eProsima's own repository, made by its DDS Recorder from Fast DDS and from ROS 2: every topic is
    read, the values are the ones its test programs send, and the ROS 2 topics match rosbags' decoder."""
    import dds_reader
    from rosbags.typesys import Stores, get_typestore
    t0, seen, wrong = time.time(), {}, []
    files = sorted(_glob(os.path.join(_peer("eprosima"), "*.mcap")))
    for f in files:
        topics, ch, ms, sc, notes = dds_reader._read_mcap(f, lambda t: True)
        if notes:                                      # a sound file mustn't be called damaged
            wrong.append([os.path.basename(f), notes])
        for topic, ids in topics.items():
            got = [m for _, _, m in dds_reader._decode_topic(f, topic, ids, ch, ms, sc, {}, {"warnings": []})[0]]
            seen[f"{os.path.basename(f)} {topic}"] = len(got)
            if topic == "HelloWorldTopic":
                want = [{"index": i, "message": "HelloWorld", "valor_x": 10 * i, "valor_y": 10 * i} for i in range(1, len(got) + 1)]
            elif topic == "configuration_topic":
                want = [{"index": i, "message": tuple("Configuration".ljust(20, "\0")), "data": b"\xaa" * 10} for i in range(1, 11)]
            elif topic == "/ddsrecorder/status":
                st = [m["current"] for m in got]
                want = got if st in (["RUNNING"], ["RUNNING", "CLOSED"]) and got[0]["previous"] == "CLOSED" else None
            else:
                name = sc[ch[ids[0]][1]][0]
                ts = get_typestore(Stores.EMPTY)           # the file's own definitions, which differ between ROS 2 releases
                ts.register(rb_types(sc[ch[ids[0]][1]]))
                ref = [ts.deserialize_cdr(b, name) for i in ids for _, _, b in ms[i]]
                want = got if len(ref) == len(got) and all(_same_as_ros(a, b) for a, b in zip(got, ref)) else None
            if got != want:
                wrong.append([os.path.basename(f), topic])
    return record(F, "PR-dds-eprosima", "peer", "eProsima DDS Recorder", "dds: recordings made by eProsima's own recorder",
                  f"{len(files)} recordings", {"topics": seen, "wrong": wrong}, "every topic read, every value right",
                  len(files) == 5 and not wrong and len(seen) == 12, time.time() - t0)


def rb_types(schema) -> dict:
    """A ros2msg schema's types for rosbags, whose parser doesn't expect eProsima's fastdds/ prefix."""
    from rosbags.typesys import get_types_from_msg
    name, _, text = schema
    out, cur, body = {}, name, []
    for line in [*text.decode().replace("fastdds/", "").splitlines(), None]:
        if line is None or line.startswith("MSG: "):
            out.update(get_types_from_msg("\n".join(body), cur))
            cur, body = line and line[5:].strip(), []
        elif not line.startswith("==="):
            body.append(line)
    return out


def _same_as_ros(a, b) -> bool:
    """Our decoded message against rosbags' object."""
    if isinstance(a, dict):
        return all(_same_as_ros(x, getattr(b, k)) for k, x in a.items() if hasattr(b, k)) and any(hasattr(b, k) for k in a)
    if isinstance(a, (tuple, list, bytes)):
        return len(a) == len(b) and all(_same_as_ros(x, y) for x, y in zip(a, b))
    return a == b


def pr_canal(root: str) -> bool:
    """A lab's own recording, untouched: a research vessel's GPS, wind, lidar and camera, recorded by the lab with ROS 2 to
    .mcap. Every message of every topic by the DDS reader and by the rosbags library, every field, and as many of each as
    the lab's own metadata.yaml says. Then GPS through the whole reader, as ingestion would call it."""
    import itertools as it
    import dds_cdr as cdr
    import dds_reader
    import rosbag_reader as rb
    t0 = time.time()
    f = os.path.join(CANAL, "rosbag2_canal.mcap")
    if not os.path.exists(f):
        raise NotHere(f"{f} isn't here (see CANAL in run_94.py)")
    said = {x["topic_metadata"]["name"]: x["message_count"] for x in
            yaml.safe_load(open(os.path.join(CANAL, "metadata.yaml")))["rosbag2_bagfile_information"]["topics_with_message_count"]}
    topics, ch, samples, sc, notes = dds_reader._read_mcap(f, lambda t: t not in ("/rslidar_points", "/ipcamera/image_raw"))
    codecs = {}
    for topic, ids in topics.items():
        for i in ids:
            t = dds_reader._topic_type(f, topic, sc.get(ch[i][1]), {})[1]
            codecs[i] = (topic, t, cdr.Codec(t, [m[2] for m in samples[i]]) if samples.get(i) else None)
    del samples

    def ours():
        with open(f, "rb") as h:
            h.read(8)
            for op, data in dds_reader._records(h, os.path.getsize(f), {}):
                if op == 5:
                    i = int.from_bytes(data[:2], "little")
                    topic, t, codec = codecs[i]
                    if codec is None:
                        codec = cdr.Codec(t, [data[22:]])
                        codecs[i] = (topic, t, codec)
                    yield topic, int.from_bytes(data[6:14], "little"), codec.decode(data[22:])
    reader = rb._open(CANAL, ())
    reader.open()
    counts, fields, wrong = {}, 0, []
    try:
        theirs = {}                                  # rosbags gives messages in time order, the file holds them as they came
        ref = ((c.topic, ns, reader.deserialize(raw, c.msgtype)) for c, ns, raw in reader.messages())
        for a, b in it.zip_longest(ours(), ref):
            for side, x in ((0, a), (1, b)):
                if x is None:
                    continue
                key = (x[0], x[1])
                q = theirs.setdefault(key, ([], []))
                q[side].append(x[2])
                if q[0] and q[1]:
                    m, r = q[0].pop(0), q[1].pop(0)
                    n = _fields(m, r)
                    counts[x[0]] = counts.get(x[0], 0) + 1
                    fields += max(n, 0)
                    if n < 0 and len(wrong) < 5:
                        wrong.append([x[0], x[1]])
                    if not q[0] and not q[1]:
                        del theirs[key]
    finally:
        reader.close()
    cols = [f"/ugps/navsatfix.{c}" for c in ("latitude", "longitude", "altitude")]
    x, _ = dds_reader.read_log(f, cols, 5)
    y, _ = rb.read_bag(CANAL, cols, 5, "header")
    gps = bool(np.array_equal(x.to_numpy(), y.to_numpy()))
    n = {"messages": counts, "total": sum(counts.values()), "fields_compared": fields, "wrong": wrong, "unmatched": len(theirs),
         "counts_match_the_labs_metadata": counts == {k: v for k, v in said.items() if v}, "gps_grid_rows": len(x),
         "gps_identical_to_the_rosbag_reader": gps, "notes": notes}
    return record(F, "PR-dds-lab-canal", "peer", "TH Lübeck, DAVE", "dds: a lab's own .mcap, untouched: a research vessel on a canal",
                  "6.6 GB, GPS, wind, lidar, camera", n, "every field of every message equal, and none missing",
                  not wrong and not theirs and n["counts_match_the_labs_metadata"] and gps and not notes, time.time() - t0)


def _fields(a, b) -> int:
    """How many values of our decoded message were compared with rosbags' object, or -1 if one differs."""
    if isinstance(a, dict):
        if set(a) == {"structure_needs_at_least_one_member"}:
            return 0
        ns = [_fields(x, getattr(b, k, None)) for k, x in a.items()]
        return -1 if min(ns, default=0) < 0 else sum(ns)
    if isinstance(a, (bytes, tuple)) and isinstance(b, np.ndarray):
        x = np.frombuffer(a, np.uint8) if isinstance(a, bytes) else np.asarray(a, b.dtype)
        return len(a) if len(a) == len(b) and np.array_equal(x, b.view(np.uint8) if isinstance(a, bytes) else b,
                                                             equal_nan=b.dtype.kind == "f") else -1
    if isinstance(a, (tuple, list)):
        ns = [_fields(x, y) for x, y in zip(a, b)]
        return -1 if len(a) != len(b) or min(ns, default=0) < 0 else sum(ns)
    return 1 if b is not None and (a == b or a != a and b != b) else -1


def _cyclone_live(path: str, tops: dict, k: int) -> None:
    """tops published by one CycloneDDS process and taken by another, as its C core received the bytes: written to an
    .mcap untouched. Every topic in XCDR2, its extensibility changing from topic to topic and recording to recording."""
    from format_writers import whole_ns
    inp, out = path + ".in.json", path + ".out.json"
    json.dump({t: {"ext": ("final", "appendable", "mutable")[(k + i) % 3], "xcdr": 2, "fields": list(tp.fields),
                   "rows": [[whole_ns(float(x)), *(float(v[j]) for v in tp.fields.values())] for j, x in enumerate(tp.times_s)]}
               for i, (t, tp) in enumerate(tops.items())}, open(inp, "w"))
    _cyclone("live", inp, out)
    d = json.load(open(out))
    for t, tp in tops.items():
        if len(d["messages"][t]) != len(tp.times_s):
            raise RuntimeError(f"{t}: {len(tp.times_s)} messages sent over DDS, {len(d['messages'][t])} received")
    chans = [(t, d["types"][t][0], "omgidl", d["types"][t][1], "cdr") for t in tops]
    write_mcap(path, chans, sorted(((i, ns, ns, bytes.fromhex(h)) for i, t in enumerate(tops) for ns, h in d["messages"][t]),
                                   key=lambda m: m[1]), ("zstd", "lz4", "chunks")[k % 3])
    os.remove(inp)
    os.remove(out)


def pr_live_bluerov(root: str) -> bool:
    """Four days of the BlueROV2's recordings and ALPHA RISE's bay, over a live DDS network with the harness's own topic
    rates: the ingest is the CSV's."""
    t0, recs = time.time(), recordings("sample")
    for d in ("dds", "csv"):
        os.makedirs(os.path.join(root, d, "logs"))
    n = 0
    for k, r in enumerate(recs):
        vals = values(r, BASE)
        tops = {DDS_TOPIC[g]: Topic(tt, {LCM_FIELD.get(c, c): x for c, x in cols.items()}) for g, (tt, cols) in topics_of(r, vals).items()}
        n += sum(len(t.times_s) for t in tops.values())
        p = write_csv(r, vals, os.path.join(root, "csv", "logs"))
        _cyclone_live(os.path.join(root, "dds", "logs", os.path.basename(p)[:-4] + ".mcap"), tops, k)
    for route, ext in (("dds", "mcap"), ("csv", "csv")):
        folder = os.path.join(root, route, "logs")
        sp = os.path.join(root, f"{route}.yaml")
        yaml.safe_dump(spec_for(route, BASE, os.path.join(folder, f"*.{ext}"), None, folder), open(sp, "w"), sort_keys=False)
        di.ingest(di.load_ingest_spec(sp), os.path.join(root, route, "ingested"))
    res = compare(os.path.join(root, "dds", "ingested"), os.path.join(root, "csv", "ingested"), BASE) | {"messages": n}
    return record(F, "PR-dds-cyclone-live-bluerov", "peer", "cyclonedds live", "dds: real recordings sent over a live DDS network "
                  "in XCDR2", "BlueROV2, 4 days, and ALPHA RISE's bay", res, f"same as the CSV route (< {TOL:g})", _ok(res),
                  time.time() - t0)


def pr_live(name: str, root: str) -> bool:
    t0 = time.time()
    res = _vehicle_round_trip(name, root, _cyclone_live)
    return record(F, f"PR-dds-cyclone-live-{name}", "peer", "cyclonedds live", f"dds over a live network, {VEHICLES[name][0]}",
                  f"{VEHICLES[name][2]} recordings", res, f"every channel the same as the CSV route (< {TOL:g})", _ok(res),
                  time.time() - t0)


def _as_set(got, want) -> bool:
    """Is a decoded value the one dds_fastdds_102.cpp set, to the last bit? It writes a map as its pairs."""
    if isinstance(want, dict) and "$map" in want:
        return isinstance(got, dict) and len(got) == len(want["$map"]) and all(
            k in got and _as_set(got[k], x) for k, x in want["$map"])
    if isinstance(want, dict):
        return isinstance(got, dict) and list(got) == list(want) and all(_as_set(got[k], x) for k, x in want.items())
    if isinstance(want, list):
        return isinstance(got, (tuple, list, bytes)) and len(got) == len(want) and all(map(_as_set, got, want))
    return repr(got) == repr(want)


def _fastdds_rows(path: str, idl) -> dict:
    """Every message in a file dds_fastdds_102 wrote, read by Strathe from the IDL alone, against the values that were set."""
    import dds_cdr as cdr
    right, refused, wrong, theirs, parsed = {}, {}, [], {}, {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        if "refused" in r:
            theirs.setdefault(r["refused"], []).append(r["type"])
            continue
        if r["file"] not in parsed:
            parsed[r["file"]] = cdr.parse_idl([(idl(r["file"]), r["file"])])
        t, raw = parsed[r["file"]].get(r["type"]), [bytes.fromhex(h) for h, _ in r["messages"]]
        key = f"{r['made']}, XCDR{r['xcdr']}"
        codec = None if t is None or isinstance(t, Exception) else cdr.Codec(t, raw)
        for b, (_, want) in zip(raw, r["messages"]):
            try:
                if codec is None:
                    raise cdr.CdrError(str(t))
                got = codec.decode(b)
            except cdr.CdrError as e:
                refused.setdefault(f"XCDR{r['xcdr']}: {str(e)[:110]}", {}).setdefault(r["type"], 0)
                refused[f"XCDR{r['xcdr']}: {str(e)[:110]}"][r["type"]] += 1
                continue
            if _as_set(got, want):
                right[key] = right.get(key, 0) + 1
            else:
                wrong.append([key, r["type"], b.hex()[:300], repr(got)[:300], repr(want)[:300]])
    return {"right": right, "wrong": wrong, "refused": refused, "refused_by_fastdds": theirs}


def _fastdds():
    """Its wrapper, or NotHere if Fast DDS isn't built on this machine."""
    import dds_fastdds_102 as fd
    if not os.path.exists(fd.TOOL):
        raise NotHere(f"{fd.TOOL} isn't built (see stress/dds_fastdds_102.py)")
    return fd


def pr_fastdds_types(root: str, n: int = 3000) -> bool:
    """Random types, built by hand in Fast DDS and read from IDL by ours, with values Fast DDS's runtime encoder wrote. A
    type whose messages fit two programs' ways of writing it, with different values, is refused by design: under 1% may be.
    (Written before the first run as "none refused"; changed when 7 of 3,000 types, all XCDR1, turned out to be such.)"""
    t0, fd, f = time.time(), _fastdds(), os.path.join(root, "types.jsonl")
    fd.types(f, n)
    res = _fastdds_rows(f, lambda p: open(p).read())
    right = sum(res["right"].values())
    n_ref = sum(len(v) for v in res["refused_by_fastdds"].values())
    two = {t for k, v in res["refused"].items() if "two ways" in k for t in v}
    odd = [k for k in res["refused"] if "two ways" not in k]
    unread = sum(sum(v.values()) for v in res["refused"].values())
    out = {"types": n, "messages_right": res["right"], "wrong": len(res["wrong"]), "first_wrong": res["wrong"][:1],
           "refused_by_strathe": {k: [len(v), sum(v.values())] for k, v in res["refused"].items()},
           "types_refused_by_fastdds": {k: len(v) for k, v in res["refused_by_fastdds"].items()}}
    return record(F, "PR-dds-fastdds-types", "peer", fd.MADE_BY, "dds: random types and values encoded by Fast DDS",
                  f"{n} types", out, "every value identical; under 1% of types refused, only as readable two ways",
                  not res["wrong"] and not odd and len(two) < n / 100 and right + unread == 8 * (n - n_ref) and n_ref < n / 10,
                  time.time() - t0)


def pr_fastdds_generated(root: str) -> bool:
    """Every type in eProsima's own test set, encoded by the C++ its generator wrote, in both byte orders."""
    t0, fd, f = time.time(), _fastdds(), os.path.join(root, "generated.jsonl")
    fd.generated(f)
    res = _fastdds_rows(f, fd.idl_text)
    odd = {k: v for k, v in res["refused"].items() if not any(w in k for w in FAST_UNREAD)}
    out = {"messages_right": res["right"], "wrong": len(res["wrong"]), "first_wrong": res["wrong"][:1],
           "refused_by_strathe": {k: [len(v), sum(v.values())] for k, v in res["refused"].items()},
           "types_refused_by_fastdds": {k: len(v) for k, v in res["refused_by_fastdds"].items()}}
    return record(F, "PR-dds-fastdds-generated", "peer", fd.MADE_BY, "dds: eProsima's own test types, encoded by its generated code",
                  "eProsima/dds-types-test", out, "every value identical; only features LOG_FORMATS.md lists are refused",
                  not res["wrong"] and not odd and sum(res["right"].values()) > 10000, time.time() - t0)


def _fastdds_live(path: str, tops: dict, k: int) -> None:
    """tops published by one Fast DDS process and taken by another, as they arrived: written to an .mcap untouched. Every
    topic in XCDR2, its extensibility changing from topic to topic and recording to recording."""
    import struct
    from format_writers import whole_ns
    fd, idl, inp = _fastdds(), {}, path + ".in"
    with open(inp, "w") as f:
        for i, (t, tp) in enumerate(tops.items()):
            nm, arrays = "".join(c for c in t if c.isalnum()), {}
            for x in tp.fields:
                base, _, j = x.rstrip("]").partition("[")
                arrays.setdefault(base, []).append(x)
            body = " ".join(f"double {b};" if "[" not in xs[0] else f"double {b}[{len(xs)}];" for b, xs in arrays.items())
            idl[t] = (f"peer::{nm}", f"module peer {{ @final struct Stamp {{ long sec; unsigned long nanosec; }}; "
                      f"@{('final', 'appendable', 'mutable')[(k + i) % 3]} struct {nm} {{ @key unsigned long unit; boolean valid; "
                      f"Stamp stamp; string note; {body} }}; }};")
            p = f"{path}.{i}.idl"
            open(p, "w").write(idl[t][1] + "\n")
            cols = [tp.fields[x] for xs in arrays.values() for x in xs]
            f.write(f"topic {t} {idl[t][0]} {p} 2 {len(cols)} {len(tp.times_s)}\n")
            for j, x in enumerate(tp.times_s):
                f.write(f"{whole_ns(float(x))} {' '.join(str(struct.unpack('<Q', struct.pack('<d', float(v[j])))[0]) for v in cols)}\n")
    got = fd.live(inp, sum(len(tp.times_s) for tp in tops.values()))
    for t, tp in tops.items():
        if len(got.get(t, [])) != len(tp.times_s):
            raise RuntimeError(f"{t}: {len(tp.times_s)} messages sent over DDS, {len(got.get(t, []))} received")
    chans = [(t, idl[t][0], "omgidl", idl[t][1], "cdr") for t in tops]
    write_mcap(path, chans, sorted(((i, ns, ns, b) for i, t in enumerate(tops) for ns, b in got[t]), key=lambda m: m[1]),
               ("zstd", "lz4", "chunks")[k % 3])
    for p in [inp, *(f"{path}.{i}.idl" for i in range(len(tops)))]:
        os.remove(p)


def pr_fastdds_live(name: str, root: str) -> bool:
    t0 = time.time()
    res = _vehicle_round_trip(name, root, _fastdds_live)
    return record(F, f"PR-dds-fastdds-live-{name}", "peer", "Fast DDS live", f"dds over a live Fast DDS network, {VEHICLES[name][0]}",
                  f"{VEHICLES[name][2]} recordings", res, f"every channel the same as the CSV route (< {TOL:g})", _ok(res),
                  time.time() - t0)


def peers(only=()) -> int:
    """The PR rows, or the ones named. The exit codes are vehicles()'s."""
    import tempfile
    import traceback
    steps = {"lab-canal": pr_canal, "types": pr_types, "eprosima": pr_eprosima, "live-bluerov": pr_live_bluerov,
             **{f"live-{n}": (lambda root, n=n: pr_live(n, root)) for n in LIVE},
             "fastdds-types": pr_fastdds_types, "fastdds-generated": pr_fastdds_generated,
             **{f"fastdds-live-{n}": (lambda root, n=n: pr_fastdds_live(n, root)) for n in FAST_LIVE}}
    if set(only) - set(steps):
        raise SystemExit(f"peers: no {', '.join(sorted(set(only) - set(steps)))}. There are {', '.join(steps)}")
    failed, missing = [], []
    for name, fn in steps.items():
        if only and name not in only:
            continue
        with tempfile.TemporaryDirectory(prefix="strathe_peer_", ignore_cleanup_errors=True) as root:
            try:
                if not fn(root):
                    failed.append(name)
            except Exception as e:
                if isinstance(e, NotHere) or (isinstance(e, OSError) and not os.path.isdir(PEERS)):
                    print(f"[not here] {name}: {e}", flush=True)
                    missing.append(name)
                    continue
                traceback.print_exc()
                record(F, f"PR-dds-{name}", "peer", name, "the step crashed", "-", {"error": f"{type(e).__name__}: {e}"[:300]},
                       "runs", False)
                failed.append(name)
    print(f"peers: {len(failed)} failed{': ' + ', '.join(failed) if failed else ''}; {len(missing)} not run", flush=True)
    return 1 if failed else 2 if missing else 0


PUBLIC_PX4 = os.path.expanduser("~/strathe_public_logs/px4/bluerov2_heavy_2024-07-11.ulg")   # logs.px4.io, CC-BY


def i_real_px4() -> None:
    """A real underwater PX4 log (a BlueROV2 Heavy, PX4's public archive): our reader against pyulog's own ulog2csv
    export, and the log through ingestion as a lab would read it."""
    import glob
    from pyulog import ULog
    from rosbag_reader import slerp
    import ulog_reader as ur
    if not os.path.exists(PUBLIC_PX4):
        return record(F, "I-px4-real", "independent", "public PX4 log", "the public log isn't downloaded", "-", {},
                      "present", False)
    csvd = os.path.join(os.path.dirname(PUBLIC_PX4), "ulog2csv")
    if not glob.glob(os.path.join(csvd, "*.csv")):
        os.makedirs(csvd, exist_ok=True)
        subprocess.run([os.path.join(os.path.dirname(PY), "ulog2csv"), "-o", csvd, PUBLIC_PX4], capture_output=True)
    cols = ["vehicle_attitude.q[0]", "vehicle_attitude.q[1]", "vehicle_attitude.q[2]", "vehicle_attitude.q[3]",
            "vehicle_angular_velocity.xyz[0]", "vehicle_angular_velocity.xyz[1]", "vehicle_angular_velocity.xyz[2]",
            "vehicle_local_position.vx", "vehicle_local_position.vy", "vehicle_local_position.vz",
            *[f"actuator_outputs.output[{i}]" for i in range(8)], "battery_status.voltage_v"]
    pwm = [c for c in cols if "actuator" in c]
    qg = [["vehicle_attitude.q[1]", "vehicle_attitude.q[2]", "vehicle_attitude.q[3]", "vehicle_attitude.q[0]"]]
    df, rep = ur.read_log(PUBLIC_PX4, cols, 10, hold_columns=pwm, quaternion_groups=qg)
    off = ur._utc_offset_us(ULog(PUBLIC_PX4, list(ur.GPS_TOPICS))) or 0.0
    tb = df["__bag_time_s__"].to_numpy() - off / 1e6
    worst = {}
    for c in cols:
        topic, field = c.split(".", 1)
        r = pd.read_csv(glob.glob(os.path.join(csvd, f"*_{topic}_0.csv"))[0])
        t = r["timestamp"].to_numpy() / 1e6
        if topic == "vehicle_attitude":
            q = slerp(t, r[["q[1]", "q[2]", "q[3]", "q[0]"]].to_numpy(), tb)[:, ["q[1]", "q[2]", "q[3]", "q[0]"].index(field)]
            d = np.minimum(np.abs(q - df[c]), np.abs(q + df[c])).max()
        elif c in pwm:
            d = np.abs(r[field].to_numpy()[np.clip(np.searchsorted(t, tb + 1e-6, side="right") - 1, 0, len(t) - 1)]
                       - df[c]).max()
        else:
            d = np.abs(np.interp(tb, t, r[field].to_numpy()) - df[c]).max()
        worst[c] = float(d)
    # ulog2csv prints about 8 significant digits: agreement to that is agreement
    ok = max(worst.values()) < 1e-5 and all(worst[c] == 0 for c in pwm)
    record(F, "I-px4-real", "independent", "pyulog ulog2csv, real log",
           "px4: a real BlueROV2 Heavy log (PX4 public archive) against pyulog's ulog2csv", os.path.basename(PUBLIC_PX4),
           {"max_abs_diff": max(worst.values()), "pwm_max_abs_diff": max(worst[c] for c in pwm), "clock": rep["clock"],
            "span_s": rep["span_s"], "warnings": rep["warnings"]}, "PWM identical; the rest to ulog2csv's printed precision", ok)
    folder = os.path.join(DATA, "I-px4-real")
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    spec = {"vehicle": "px4_bluerov2", "source": {"files": PUBLIC_PX4, "format": "px4"}, "resample_hz": 10,
            "session_date": {"from": "recording"}, "frame": "frd",
            "body_velocity": {"columns": {"u": "vehicle_local_position.vx", "v": "vehicle_local_position.vy",
                                          "w": "vehicle_local_position.vz", "p": "vehicle_angular_velocity.xyz[0]",
                                          "q": "vehicle_angular_velocity.xyz[1]", "r": "vehicle_angular_velocity.xyz[2]"},
                              "linear_frame": "world"},
            "orientation": {"quaternion": {"w": "vehicle_attitude.q[0]", "x": "vehicle_attitude.q[1]",
                                           "y": "vehicle_attitude.q[2]", "z": "vehicle_attitude.q[3]"}},
            "wrench": {"thrusters": {"pwm_columns": pwm, "preset": "bluerov2_heavy", "voltage_column": "battery_status.voltage_v"}}}
    sp = os.path.join(folder, "spec.yaml")
    yaml.safe_dump(spec, open(sp, "w"), sort_keys=False)
    try:
        summ = di.ingest(di.load_ingest_spec(sp), os.path.join(folder, "out"))
        got = {"recordings": summ.get("n_recordings"), "sessions": summ.get("sessions"),
               "warnings": summ.get("warnings", [])[:4]}
        ok = bool(summ.get("n_recordings"))
    except di.IngestError as e:   # a plain refusal from the data checks is an answer too: recorded as it is
        got, ok = {"refused": str(e)[:400]}, "Traceback" not in str(e)
    record(F, "I-px4-real-ingest", "entry", "strathe ingest, real log", "px4: the real BlueROV2 log through ingestion",
           os.path.basename(PUBLIC_PX4), got, "converts, or refuses with a plain sentence naming the problem", ok)


def i_lcm_logger() -> None:
    """A log recorded by lcm's own lcm-logger from messages published on the network (loopback multicast), read
    against lcm's own decode of the same file."""
    import signal
    import lcm
    import lcm_reader
    from format_writers import lcm_type_text
    folder = tempfile.mkdtemp(prefix="i94_lcmlogger_", dir=DATA)
    os.makedirs(os.path.join(folder, "types"))
    open(os.path.join(folder, "types", "dvl.lcm"), "w").write(
        lcm_type_text("strathe_test", "dvl", {"vel[0]": 0, "vel[1]": 0, "vel[2]": 0}))
    tfiles = [os.path.join(folder, "types", "*.lcm")]
    cls = next(iter(lcm_reader.load_types(tfiles).values()))
    url, path = "udpm://239.255.76.67:7667?ttl=0", os.path.join(folder, "real.lcmlog")
    logger = subprocess.Popen([os.path.join(os.path.dirname(PY), "lcm-logger"), "-f", f"--lcm-url={url}", path],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    t_end = time.time() + 10
    while time.time() < t_end and not os.path.exists(path):   # it opens the file once it's subscribed
        time.sleep(0.1)
    time.sleep(0.5)
    lc, sent = lcm.LCM(url), []
    for k in range(100):
        m = cls()
        m.utime, m.vel = int(time.time() * 1e6), [0.01 * k, -0.02 * k, 0.5]
        lc.publish("DVL", m.encode())
        sent.append(m.vel[0])
        time.sleep(0.05)
    time.sleep(0.5)
    logger.send_signal(signal.SIGINT)
    logger.wait(timeout=10)
    log, t, v = lcm.EventLog(path, "r"), [], []
    while (ev := log.read_next_event()) is not None:
        if ev.channel == "DVL":
            m = cls.decode(ev.data)
            t.append(m.utime / 1e6)
            v.append(m.vel[0])
    try:
        ours = lcm_reader.read_log(path, ["DVL.vel[0]"], 10, type_files=tfiles)[0]
        d = float(np.max(np.abs(np.interp(ours["__bag_time_s__"].to_numpy(), t, v) - ours["DVL.vel[0]"].to_numpy())))
        got = {"published": len(sent), "logged": len(v), "grid_rows": len(ours), "max_abs_diff": d}
        ok = len(v) >= 0.9 * len(sent) and set(v) <= set(sent) and d < TOL
    except Exception as e:
        got, ok = {"published": len(sent), "logged": len(v), "error": str(e)[:300]}, False
    record(F, "I-lcm-logger", "independent", "lcm-logger", "lcm: a log recorded by lcm-logger off the network, "
           "against lcm's own decode", "100 published DVL messages", got, f"read; values < {TOL:g} from lcm's decode",
           ok)
    shutil.rmtree(folder, ignore_errors=True)


def e_mujoco_routes() -> None:
    """fit-sim --sim mujoco on each format's ingest and on the CSV route's (BlueROV2, 16 and 19 Feb held out, a
    short drag fit): the same fitted values."""
    mj = _glob(os.path.join(CAL, "simulators", "mujoco", "example", "*.xml"))[0]
    folders = _route_folders("bluerov", recordings("pwm"))
    fits = {}
    for route in ("csv", *FORMATS):
        folder = folders[FORMATS[0]]["csv"] if route == "csv" else folders[route][route]
        out = os.path.join(DATA, "E-mujoco", route)
        if not os.path.exists(os.path.join(out, "mujoco_fit.yaml")):
            shutil.rmtree(out, ignore_errors=True)
            strathe(["fit-sim", "--sim", "mujoco", "--model", mj, "--reference-point", "0", "0", "0", "--data", folder,
                     "--heldout-dates", "16-02-2024", "19-02-2024", "--fit", "drag", "--max-iterations", "3",
                     "--workers", "3", "--out", out], out + ".log")
        p = os.path.join(out, "mujoco_fit.yaml")
        fits[route] = yaml.safe_load(open(p))["after"] if os.path.exists(p) else None
    for fmt in FORMATS:
        a, b = fits["csv"], fits[fmt]
        rel = max(abs(a[k] - b[k]) / max(abs(a[k]), 1e-12) for k in a) if a and b else None
        record(F, f"E-mujoco-{fmt}", "calibration", fmt, f"bluerov: fit-sim --sim mujoco from {fmt} vs from the CSV "
               "route", "bluerov", {"csv": a, fmt: b, "max_rel_diff": rel}, "the same fitted values (relative < 1e-6)",
               rel is not None and rel < 1e-6)


def fast() -> int:
    os.makedirs(DATA, exist_ok=True)
    missing = []
    for step in (r_full, v_one_at_a_time, p_pairwise, k_field_kinds, k_dds_writer, d_damage, d_fuzz, s_size, x_spec_rules, i_independent,
                 e_entry_points, c_check, s_sensors, x_max_thrust_by_voltage, x_tether):
        print(f"--- {step.__name__} ({time.strftime('%H:%M')})", flush=True)
        try:
            step()
        except NotHere as e:
            print(f"[not here] {step.__name__}: {e}", flush=True)
            missing.append(step.__name__)
        except Exception as e:
            import traceback
            traceback.print_exc()
            record(F, f"crash-{step.__name__}", "harness", step.__name__, "the step crashed", "-",
                   {"error": f"{type(e).__name__}: {e}"[:300]}, "runs", False)
    if missing:
        print(f"NOT RUN, recordings missing: {', '.join(missing)}", flush=True)
    return 2 if missing else 0


# --- mutants --------------------------------------------------------------------------------------------------------
def mutants() -> int:
    """Faults in the readers; a quick set of round trips must fail under each."""
    import common
    import moos_reader
    import rosbag_reader
    import ulog_reader
    real_record = common.record
    real = {"grid": rosbag_reader.series_to_grid, "ulog": ulog_reader.read_log, "moos": moos_reader.read_log}

    def sign_flip(path, series, *a, **k):   # a frame sign flipped on one axis
        series = {n: (t, {c: (-np.asarray(x) if c.endswith(("vy", "DVL_V", "vel[1]")) else x) for c, x in v.items()})
                  for n, (t, v) in series.items()}
        return real["grid"](path, series, *a, **k)

    import ulog_reader as ur

    def time_unit(path, columns, resample_hz, *a, **k):
        from pyulog import ULog
        orig = ULog.__init__

        def init(self, *aa, **kk):
            orig(self, *aa, **kk)
            for d in self.data_list:
                d.data["timestamp"] = d.data["timestamp"] * 1000
        ULog.__init__ = init
        try:
            return real["ulog"](path, columns, resample_hz, *a, **k)
        finally:
            ULog.__init__ = orig

    def dropped_index(path, columns, *a, **k):   # q[1] read as q[0]
        cols = [c.replace("q[1]", "q[0]") if "attitude" in c else c for c in columns]
        df, rep = real["ulog"](path, cols, *a, **k)
        for c, c2 in zip(columns, cols):
            if c != c2:
                df[c] = df[c2]
        return df, rep

    # Each reader binds series_to_grid when it's imported, so the fault goes into every module that holds it; all are
    # imported first, or one imported mid-fault would keep the faulty copy for the rest of the run. Each fault must
    # fail the formats it touches and leave the others passing (a format that fails regardless proves nothing).
    import dds_cdr
    import dds_reader
    import lcm_reader
    real_init = dds_cdr._Reader.__init__

    def little_always(self, b, version, little, *a, **k):
        real_init(self, b, version, True, *a, **k)

    def aligned_wrong(self, *a, **k):            # XCDR1's rule for XCDR2's 8-byte numbers, and the other way round
        real_init(self, *a, **k)
        self.max_align = 12 - self.max_align

    grid_holders = (rosbag_reader, ulog_reader, moos_reader, lcm_reader, dds_reader)
    faults = {"frame sign flipped": ([(m, "series_to_grid") for m in grid_holders], sign_flip, {"px4", "moos", "lcm", "dds"}),
              "PX4 time unit wrong by 1000": ([(ur, "read_log")], time_unit, {"px4"}),
              "array index dropped": ([(ur, "read_log")], dropped_index, {"px4"}),
              "DDS byte order ignored": ([(dds_cdr._Reader, "__init__")], little_always, {"dds"}),
              "DDS 8-byte numbers misaligned": ([(dds_cdr._Reader, "__init__")], aligned_wrong, {"dds"})}
    for label, (targets, fn, hit) in faults.items():
        fails = []
        globals()["record"] = lambda *a, **k: fails.append(a[1][2:]) if not a[8] else None
        saved = [(m, n, getattr(m, n)) for m, n in targets]
        for m, n in targets:
            setattr(m, n, fn)
        try:
            recs = recordings("sample")[:1]
            for fmt in FORMATS:
                res = round_trip(fmt, recs, BASE, f"M-{fmt}")
                record(F, f"M-{fmt}", "mutant", label, "", "", res, "", _ok(res))
        except NotHere:
            raise
        except Exception as e:
            fails.append(f"crash: {e}")
        finally:
            for m, n, f in saved:
                setattr(m, n, f)
            globals()["record"] = real_record
        record(F, f"M-{label.replace(' ', '_')}", "mutant", label, f"deliberate fault: {label}", "round trips",
               {"formats_failed": fails, "formats_it_touches": sorted(hit)},
               "the round trips through the formats it touches fail, and only those", set(fails) == hit)
    return 0


# --- end to end: calibrations ---------------------------------------------------------------------------------------
def _cal(folder_ingested: str, out: str, extra: list, spec=None) -> tuple:
    shutil.rmtree(out, ignore_errors=True)
    rc, secs = strathe(["calibrate", "--data", folder_ingested, "--name", os.path.basename(out), "--out", out,
                        "--seed", "94", "--skip-identifiability", *(["--spec", spec] if spec else []), *extra],
                       out + ".log")
    return rc, secs


def _params(out: str) -> dict:
    return yaml.safe_load(open(os.path.join(out, "calibrated_parameters.yaml")))["parameters"]


def e2e(only=None) -> int:
    """Calibrate the BlueROV2 (all four days, 16 and 19 Feb held out) and URI (pond held out) from each format's
    ingest and from the CSV route's, with the same seed: each completes. The routes aren't expected to land on the same
    parameters: on this data the fit's path is chaotic (#93: recordings that differ by 3e-14 took the optimizer to
    different places). That the routes give the same calibration problem is objective_same()'s proof."""
    cases = [("bluerov", recordings("pwm"), ["--heldout-dates", "16-02-2024", "19-02-2024"], None),
             ("uri", [Rec(p, k) for k, p in enumerate(recording_files(URI, 2))],
              ["--heldout-dates", "27-03-2026", "--estimate-current", "--workers", "2"], URI_SPEC)]
    for name, recs, extra, spec in cases:
        root = os.path.join(DATA, f"E-{name}")
        ingested = {}
        for fmt in FORMATS:
            if only and f"E-{name}-{fmt}" not in only:
                continue
            res = round_trip(fmt, recs, BASE, f"E-{name}-{fmt}")
            if not _ok(res):   # no calibration from a conversion that didn't match
                record(F, f"E-{name}-{fmt}", "calibration", fmt, f"{name}: {fmt} round trip before calibrating", name,
                       res, "the same recordings", False)
                continue
            ingested[fmt] = os.path.join(DATA, f"E-{name}-{fmt}", fmt, "ingested")
            ingested["csv"] = os.path.join(DATA, f"E-{name}-{fmt}", "csv", "ingested")
        if not ingested:
            continue
        outs = {}
        for route, folder in ingested.items():
            outs[route] = os.path.join(root, f"cal_{route}")
            rc, secs = _cal(folder, outs[route], extra, spec)
            record(F, f"E-{name}-{route}-cal", "calibration", route, f"calibrate {name} from the {route} route", name,
                   {"exit": rc}, "completes", rc == 0, secs)
    return 0


def _route_folders(name: str, recs: list) -> dict:
    """{format: {route: ingested folder}} for each format and its CSV route, converting what isn't there yet."""
    out = {}
    for fmt in FORMATS:
        tag = f"E-{name}-{fmt}"
        folders = {r: os.path.join(DATA, tag, r, "ingested") for r in (fmt, "csv")}
        if not all(os.path.exists(os.path.join(f, "ingest_report.json")) for f in folders.values()):
            res = round_trip(fmt, recs, BASE, tag)
            if not _ok(res):
                record(F, tag, "calibration", fmt, f"{name}: {fmt} round trip", name, res, "the same recordings", False)
                continue
        out[fmt] = folders
    return out


def objective_same(only=None) -> int:
    """Each format's route gives the same calibration problem as the CSV route (#94): the training cost calibrate
    minimizes (the same split, axis scaling and torque convention) agrees to rounding at the starting description, a
    randomly perturbed start, and a calibrated point. Calibrating twice can't show this: on this data the fit's path is
    chaotic (#93), so two calibrations of recordings that differ by 3e-14 can end apart."""
    import data_split as ds
    from dynamics_model import CalibrationParameters
    from objective import DatasetConfig, ParallelJointResiduals, compute_zero_baseline_scales, load_run
    from optimizer import _initialize_x0, initial_parameters, load_vehicle_spec, parameter_bounds
    from run_calibration import spec_torque_reference_offset
    cases = [("bluerov", recordings("pwm"), ["16-02-2024", "19-02-2024"], os.path.join(CAL, "vehicle_spec.yaml")),
             ("uri", [Rec(p, k) for k, p in enumerate(recording_files(URI, 2))], ["27-03-2026"],
              URI_SPEC)]
    for name, recs, held, spec_path in cases:
        if only and not any(o.startswith(f"E-{name}") for o in only):
            continue
        t0 = time.time()
        spec = load_vehicle_spec(spec_path)
        p0 = initial_parameters(spec).to_vector()
        lb, ub = parameter_bounds(spec)
        points = {"start": p0, "perturbed start (seed 94)": _initialize_x0(p0, lb, ub, np.random.default_rng(94),
                                                                           "perturbed", 0.1)}
        cal = os.path.join(DATA, f"E-{name}", "cal_px4")
        if os.path.exists(os.path.join(cal, "calibrated_parameters.yaml")):
            points["calibrated (px4 route)"] = CalibrationParameters(**_params(cal)).to_vector()

        def costs(folder):
            sp = ds.split_by_date(ds.discover_csv_files(folder)[0], heldout_dates=held)
            runs = [load_run(f, DatasetConfig(ds._rate_hz(f), spec_torque_reference_offset(spec)))
                    for f in sp.train_files]
            sc = compute_zero_baseline_scales(runs)
            with ParallelJointResiduals(runs, spec.vehicle, 6) as fn:
                return len(runs), {k: float(np.sum(fn(x, runs, spec.vehicle, sc) ** 2)) for k, x in points.items()}
        for fmt, folders in _route_folders(name, recs).items():
            n_c, base = costs(folders["csv"])
            n_f, got = costs(folders[fmt])
            rel = max(abs(got[k] - base[k]) / base[k] for k in base)
            record(F, f"E-{name}-{fmt}", "calibration", fmt,
                   f"{name}: the calibration problem from {fmt} vs from the CSV route", name,
                   {"train_recordings": [n_c, n_f], "cost_csv": base, f"cost_{fmt}": got, "max_rel_cost_diff": rel},
                   "the same training recordings, and the same training cost at every point (relative diff < 1e-9)",
                   n_c == n_f and rel < 1e-9, time.time() - t0)
    return 0


def list_rows() -> None:
    print("fast: R V P K D S X I EP; mutants: M; objective: E-bluerov-<fmt> E-uri-<fmt>; e2e: E-<name>-<route>-cal")


ROWS_FAST = tuple(sorted(all_rows()))


def _e2e_rows() -> dict:
    return {f"E-{n}-{f}": None for n in ("bluerov", "uri") for f in FORMATS}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fast"
    if cmd == "list":
        list_rows()
        sys.exit(0)
    steps = {"fast": fast, "mutants": mutants, "objective": lambda: objective_same(sys.argv[2:]),
             "vehicles": lambda: vehicles(sys.argv[2:]), "peers": lambda: peers(sys.argv[2:]), "lcm-logger": i_lcm_logger, "mujoco": e_mujoco_routes,
             "e2e": lambda: e2e(sys.argv[2:])}
    if cmd not in steps:
        raise SystemExit(f"{cmd}: use one of list, {', '.join(steps)}")
    try:
        if cmd not in ("vehicles", "peers"):                # the other steps share one working folder: one run at a time
            import fcntl
            if not os.path.isdir(os.path.dirname(os.path.realpath(DATA))):
                raise NotHere(f"{DATA}: its drive isn't there")
            os.makedirs(os.path.realpath(DATA), exist_ok=True)
            lock = open(os.path.join(DATA, ".lock"), "w")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise SystemExit(f"another run is using {DATA}: let it finish first")
        sys.exit(steps[cmd]())
    except NotHere as e:
        print(f"[not here] {cmd}: {e}", flush=True)
        sys.exit(2)
