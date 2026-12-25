"""The IMU-only localization preview on simulated dives whose truth is known."""
import os
import sys
from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

CAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CAL)

import imu_localization as il                                                                   # noqa: E402
import measurements as ms                                                                       # noqa: E402
from dynamics_model import SimulationConfig, VehicleConstants                                   # noqa: E402
from fast_dynamics import FastCore                                                              # noqa: E402
from optimizer import initial_parameters, load_vehicle_spec                                     # noqa: E402

DT = 0.1
VEH = VehicleConstants(mass_kg=11.2)
PAR = replace(initial_parameters(load_vehicle_spec(os.path.join(CAL, "vehicle_spec.yaml"))), cg_cb_offset_z=0.1, Mq=-15.0,
              Kp=-8.0, net_buoyancy_z=0.0)
LAT = 35.0
BG, BA, CUR = np.radians([25, -60, 14]) / 3600, np.array([.02, -.015, .01]), np.array([-.15, .06, 0.0])


def dive(seconds=900, seed=0, noise=True, lag=0.5):
    """A vehicle flying legs with turns through a steady current: its true path and what its sensors log."""
    rng = np.random.default_rng(seed)
    n, sub = int(seconds / DT), 5
    core = FastCore(PAR, VEH, SimulationConfig(dt=DT / sub))
    core.reset(position=[0, 0, 5.0])
    core.current_world = CUR.tolist()
    earth, g = il.earth_rate_ned(LAT), np.array([0, 0, il.GRAVITY])
    P, Vw, Rs, gyro, acc, tau = (np.empty((n, *s)) for s in ((3,), (3,), (3, 3), (3,), (3,), (6,)))
    F, heading = np.zeros(6), 0.4
    for k in range(n):
        if k % 1200 == 0:
            heading = 0.4 + [0, 1.6, 3.1, -1.5][(k // 1200) % 4]
            thrust = rng.uniform(24, 34)
        R0, v0 = np.array(core.R), np.array(core.R) @ np.array(core.nu[:3])
        yaw = np.arctan2(R0[1, 0], R0[0, 0])
        err = (heading - yaw + np.pi) % (2 * np.pi) - np.pi
        F = np.array([thrust, 0, 4 * np.sin(k * DT / 40), 0, 0, 2.0 * np.clip(err, -1, 1) - 1.5 * core.nu[5]])
        tau[k] = F
        for _ in range(sub):
            core.step(F)
        R1 = np.array(core.R)
        v1 = R1 @ np.array(core.nu[:3])
        Rm = R0 @ Rotation.from_rotvec(Rotation.from_matrix(R0.T @ R1).as_rotvec() / 2).as_matrix()
        gyro[k] = Rotation.from_matrix(R0.T @ R1).as_rotvec() / DT + Rm.T @ earth
        acc[k] = Rm.T @ ((v1 - v0) / DT - g + 2 * np.cross(earth, v0))
        P[k], Vw[k], Rs[k] = core.pos, v1, R1
    w = gyro - np.einsum("nji,j->ni", Rs, earth)
    arm = np.array([.25, 0, .1])
    dvl = np.einsum("nji,nj->ni", Rs, Vw) + np.cross(w, arm)
    dvl = ms.lagged(dvl, lag, DT) if lag else dvl
    e = (lambda s, sh: s * rng.normal(size=sh)) if noise else (lambda s, sh: np.zeros(sh))
    dvl = dvl + e(.01, dvl.shape)
    dvl[1::2] = np.nan
    log = il.Log(np.arange(1, n + 1) * DT, gyro + BG + e(5e-4, gyro.shape), acc + BA + e(.03, acc.shape), tau,
                 P[:, 2] + e(.01, n), dvl)
    log.fix[:200:10] = P[:200:10, :2] + e(1.0, (20, 2))
    return log, P, Vw, Rs


def new_filter(log, heading, model=True, **over):
    s = il.FilterSettings(latitude_deg=LAT, dvl_lag_s=0.5, dvl_arm_m=(.25, 0, .1), depth_arm_m=(0, 0, 0),
                          model_sigma=(.02, .02, .02), dvl_sigma=.02, **over)
    return il.LocalizationFilter(s, DT, 0.0, 0.0, heading, position=(0, 0, 5.0), gyro_bias=BG + np.radians(3) / 3600,
                                 model=il.ModelVelocity(PAR, VEH, DT) if model else None)


@pytest.fixture(scope="module")
def flown():
    log, P, Vw, Rs = dive()
    f = new_filter(log, 0.0)   # the true heading starts at 0
    r = il.run(f, log, 0, 6000, checkpoints=[5999])
    return log, P, Vw, Rs, r


def test_with_the_dvl_it_follows_the_path_and_learns_the_current(flown):
    log, P, Vw, Rs, r = flown
    assert np.hypot(*(r["state"][-1, :2] - P[5999, :2])) < 6.0           # 600 s, ~400 m, one start fix
    assert r["state"][-1, 15:17] == pytest.approx(CUR[:2], abs=0.02)
    assert r["state"][-1, 12:15] == pytest.approx(BA, abs=0.02)
    assert np.sqrt(np.mean((r["state"][300:, 3:6] - Vw[300:6000]) ** 2)) < 0.03


def test_without_dvl_or_fixes_the_model_holds_the_drift(flown):
    log, P, Vw, Rs, r = flown
    truth = P[8999, :2] - P[5999, :2]
    ends = {}
    for name, use in (("model", True), ("imu", False)):
        f = deepcopy(r["checkpoints"][5999])
        p0 = f.p[:2].copy()
        out = il.run(f, log, 6000, 9000, dvl_until=0, fixes_until=0, use_model=use)
        ends[name] = np.hypot(*(out["state"][-1, :2] - p0 - truth))
        assert abs(out["state"][-1, 2] - P[8999, 2]) < 0.2               # depth still holds the vertical
    assert ends["model"] < 12.0 and ends["imu"] > 5 * ends["model"]       # 300 s, ~200 m


def test_it_uses_only_the_past(flown):
    log, *_ = flown
    cut = deepcopy(log)
    for a in (cut.gyro, cut.acc, cut.tau, cut.depth, cut.dvl, cut.fix):
        a[1000:] = 1e6
    a = il.run(new_filter(log, 0.0), log, 0, 1000)["state"]
    b = il.run(new_filter(cut, 0.0), cut, 0, 1000)["state"]
    assert np.array_equal(a, b)


def test_the_hidden_sensors_are_really_hidden(flown):
    log, P, Vw, Rs, r = flown
    bad = deepcopy(log)
    bad.dvl[6000:], bad.fix[6000:] = 5.0, 999.0
    runs = [il.run(deepcopy(r["checkpoints"][5999]), x, 6000, 6500, dvl_until=6000, fixes_until=6000)["state"] for x in (log, bad)]
    assert np.array_equal(*runs)


def test_a_wild_reading_is_not_used(flown):
    log, *_ = flown
    f = new_filter(log, 0.0)
    il.run(f, log, 0, 500)
    before = f.p.copy(), f.v.copy()
    f.step(log.gyro[500], log.acc[500], None, 900.0, [9.0, 9.0, 9.0], [5e4, 5e4])
    assert f.rejected == {"dvl": 1, "depth": 1, "fix": 1, "model": 0} and np.abs(f.p - before[0]).max() < 0.2


def test_a_wrong_start_heading_is_found_from_two_fixes_and_the_dvl():
    """The preview's own heading: 8 degrees off at the start, corrected once a second fix shows which way it really went."""
    log, P, Vw, Rs = dive(seconds=300, seed=2)
    log.fix[2900:3000:10] = P[2900:3000:10, :2]
    f = new_filter(log, np.radians(8.0))
    il.run(f, log, 0, 3000)
    true = np.arctan2(Rs[2999, 1, 0], Rs[2999, 0, 0])
    assert abs(np.degrees((f.heading - true + np.pi) % (2 * np.pi) - np.pi)) < 1.5


def test_a_heading_far_off_is_aligned_at_the_first_surfacing():
    """40 degrees off, as an autopilot's compass can be at a pier: the DVL's path against two fixes gives the heading."""
    log, P, Vw, Rs = dive(seconds=300, seed=2)
    f = new_filter(log, np.radians(40.0))
    log.fix[:] = np.nan
    il.run(f, log, 0, 3000)
    true = np.arctan2(Rs[2999, 1, 0], Rs[2999, 0, 0])
    off = np.degrees((f.heading - true + np.pi) % (2 * np.pi) - np.pi)   # held loosely until now: 40, give or take
    assert 30 < off < 50
    d = f.align_heading([0, 0], P[2999, :2])
    assert np.degrees(d) == pytest.approx(-off, abs=1)
    assert abs(np.degrees((f.heading - true + np.pi) % (2 * np.pi) - np.pi)) < 1.5
    assert f.v == pytest.approx(Vw[2999], abs=0.05) and f.c == pytest.approx(CUR[:2], abs=0.04)
    assert np.linalg.eigvalsh(f.cov).min() > 0
    with pytest.raises(ValueError, match="50 m"):
        f.align_heading(f.p, f.p + 1.0)


def test_levelling():
    R = il.euler_matrix(.1, -.2, 1.0)
    assert il.level_from_accelerometer(R.T @ [0, 0, -9.81]) == pytest.approx((.1, -.2))


def test_a_model_that_runs_away_or_is_at_the_surface_does_not_spoil_the_filter(flown):
    log, P, Vw, Rs = flown[:4]
    class Runaway(il.ModelVelocity):
        def step(self, tau, rates, R):
            v = super().step(tau, rates, R)
            if 500 < (n := getattr(self, "n", 0)) < 520:
                self.v = v = np.array([np.nan, 1e9, 0.0]) if n % 2 else np.array([0.0, 40.0, 0.0])
            self.n = n + 1
            return np.array(v)
    f = new_filter(log, 0.4)
    f.model = Runaway(PAR, VEH, DT)
    s = il.run(f, log, 0, 1500)["state"]
    assert f.model_restarts > 0 and np.all(np.isfinite(s))
    ok = il.run(new_filter(log, 0.4), log, 0, 1500)["state"]
    assert np.hypot(*(s[-1, :2] - ok[-1, :2])) < 1.0
    # shallower than the limit, the model changes nothing
    a = il.run(new_filter(log, 0.4, model_min_depth_m=1e3), log, 0, 1500)["state"]
    b = il.run(new_filter(log, 0.4, model=False), log, 0, 1500)["state"]
    np.testing.assert_array_equal(a, b)
