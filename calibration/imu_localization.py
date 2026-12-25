"""Where the vehicle is, from its IMU, depth sensor and thruster commands, with no DVL or GPS: a small preview (opt-in;
nothing else in Strathe uses it).

A causal filter: at every sample it has used only what was logged up to then. It holds position, velocity, attitude,
the gyro's and accelerometer's biases and a horizontal water current, moves them with the IMU, and corrects them with
whatever is there:
  depth       always.
  DVL, fixes  while they're available. This is when it learns its heading, biases and the current.
  the model   the calibrated vehicle model, driven by the thruster commands, says how fast the vehicle moves through the
              water. With the DVL gone, this is what stops the accelerometer's error growing without limit.

What it isn't (the full system's work): its heading needs one leg on the DVL between two GPS fixes (align_heading), it uses 10 Hz IMU averages, it treats
the model's error as one fixed size, it has one current everywhere, and it never uses the camera or a map. The model's
speed error and a current along the course look the same to it, so its drift grows with time.

World frame NED, body frame FRD, SI units. Attitude error is in the world frame: R_true = exp(phi) R.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

GRAVITY = 9.80665
EARTH_RATE = 7.292115e-5
P, V, A, BG, BA, C = slice(0, 3), slice(3, 6), slice(6, 9), slice(9, 12), slice(12, 15), slice(15, 17)
N_STATES = 17


def skew(a) -> np.ndarray:
    return np.array([[0.0, -a[2], a[1]], [a[2], 0.0, -a[0]], [-a[1], a[0], 0.0]])


def rotvec(a) -> np.ndarray:
    th = float(np.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]))
    K = skew(a)
    if th < 1e-8:
        return np.eye(3) + K
    return np.eye(3) + np.sin(th) / th * K + (1 - np.cos(th)) / th ** 2 * (K @ K)


def euler_matrix(roll: float, pitch: float, yaw: float) -> np.ndarray:
    cr, sr, cp, sp, cy, sy = np.cos(roll), np.sin(roll), np.cos(pitch), np.sin(pitch), np.cos(yaw), np.sin(yaw)
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]])


def level_from_accelerometer(acc_mean) -> tuple:
    """(roll, pitch) of a vehicle at rest."""
    f = -np.asarray(acc_mean, dtype=float)
    return float(np.arctan2(f[1], f[2])), float(np.arctan2(-f[0], np.hypot(f[1], f[2])))


def earth_rate_ned(latitude_deg: float) -> np.ndarray:
    la = np.radians(latitude_deg)
    return EARTH_RATE * np.array([np.cos(la), 0.0, -np.sin(la)])


@dataclass
class FilterSettings:
    """One-sigma sizes. Noise densities are per square root of a second."""
    gyro_noise: float = 2e-4            # rad/s/sqrt(Hz)
    accel_noise: float = 0.02           # m/s^2/sqrt(Hz), with the vibration 10 Hz averages leave
    gyro_bias_walk: float = 1e-7        # rad/s/sqrt(s)
    accel_bias_walk: float = 2e-5       # m/s^2/sqrt(s)
    current_walk: float = 1e-3          # m/s/sqrt(s)
    depth_sigma: float = 0.05           # m
    dvl_sigma: float = 0.04             # m/s
    dvl_lag_s: float = 0.0              # the DVL's own first-order filter (sensors.dvl.lag_s)
    fix_sigma: float = 1.5              # m
    model_sigma: tuple = (0.05, 0.05, 0.05)   # m/s, how wrong the model's velocity through the water is, per body axis
    model_correlation_s: float = 20.0   # for how long that error stays the same: closer updates aren't independent
    model_every_s: float = 1.0
    model_min_depth_m: float = -np.inf  # shallower than this the model isn't used: at the surface the thrusters suck air
    model_max_speed: float = 5.0        # m/s: a model past this has run away; it starts again from the filter's velocity
    start_position: float = 2.0         # m
    start_velocity: float = 0.3
    start_level_deg: float = 1.0
    start_heading_deg: float = 10.0
    start_gyro_bias: float = 2e-5       # rad/s (4 deg/h)
    start_accel_bias: float = 0.03
    start_current: float = 0.2
    gate: float = 25.0                  # a reading this many times (squared sigmas per axis) off is not used
    latitude_deg: float = 0.0
    dvl_arm_m: tuple = (0.0, 0.0, 0.0)
    depth_arm_m: tuple = (0.0, 0.0, 0.0)


class ModelVelocity:
    """The calibrated model's velocity through the water, from thruster forces and torques, with the turning rate and
    attitude taken from the IMU."""

    def __init__(self, params, vehicle, dt: float, v0=(0.0, 0.0, 0.0)):
        from fast_dynamics import FastDynamics
        self.dyn, self.dt = FastDynamics(params, vehicle), dt
        self.tau_c = float(params.thruster_time_constant_s)
        self.v = [float(x) for x in v0]
        self.force = None

    def restart(self, v) -> None:
        """Carry on from this velocity through the water (body axes)."""
        self.v = [float(x) for x in v]

    def step(self, tau, rates, R) -> np.ndarray:
        tau = np.asarray(tau, dtype=float)
        if self.force is None or self.tau_c <= 0:
            self.force = tau.copy()
        else:
            self.force = self.force + (1 - np.exp(-self.dt / self.tau_c)) * (tau - self.force)
        sp = -R[2, 0]
        cp = float(np.sqrt(max(1e-12, 1 - sp * sp)))
        sr, cr = R[2, 1] / cp, R[2, 2] / cp
        n = max(1, int(np.ceil(self.dt / 0.05)))
        f = self.force.tolist()
        for _ in range(n):
            a = self.dyn.acceleration_trig([*self.v, *rates], f, sr, cr, sp, cp, None, None)
            self.v = [self.v[i] + a[i] * self.dt / n for i in range(3)]
        return np.array(self.v)


class LocalizationFilter:
    def __init__(self, settings: FilterSettings, dt: float, roll: float, pitch: float, heading: float, position=(0, 0, 0),
                 velocity=(0, 0, 0), gyro_bias=(0, 0, 0), model: Optional[ModelVelocity] = None):
        s = self.s = settings
        self.dt, self.model = dt, model
        self.p, self.v = np.array(position, float), np.array(velocity, float)
        self.R = euler_matrix(roll, pitch, heading)
        self.bg, self.ba, self.c = np.array(gyro_bias, float), np.zeros(3), np.zeros(2)
        lv, hd = np.radians(s.start_level_deg), np.radians(s.start_heading_deg)
        self.cov = np.diag(np.r_[[s.start_position ** 2] * 3, [s.start_velocity ** 2] * 3, lv ** 2, lv ** 2, hd ** 2,
                                 [s.start_gyro_bias ** 2] * 3, [s.start_accel_bias ** 2] * 3, [s.start_current ** 2] * 2])
        self.earth = earth_rate_ned(s.latitude_deg)
        self.g = np.array([0.0, 0.0, GRAVITY])
        self.dvl_state = None
        self.rejected = {"dvl": 0, "depth": 0, "fix": 0, "model": 0}
        self.model_restarts = 0
        self._since_model = 0.0
        self._q = np.r_[np.zeros(3), [s.accel_noise ** 2] * 3, [s.gyro_noise ** 2] * 3, [s.gyro_bias_walk ** 2] * 3,
                        [s.accel_bias_walk ** 2] * 3, [s.current_walk ** 2] * 2] * dt
        self.rates = np.zeros(3)

    # ---------------------------------------------------------------- one sample

    def step(self, gyro, acc, tau=None, depth=None, dvl=None, fix=None):
        """The IMU's average over the sample just ended, then the readings taken at its end (None or NaN: none)."""
        s, dt = self.s, self.dt
        w = np.asarray(gyro, float) - self.bg
        self.rates = w
        body = w - self.R.T @ self.earth
        Rm = self.R @ rotvec(0.5 * dt * body)
        f = Rm @ (np.asarray(acc, float) - self.ba)
        a = f + self.g - 2 * np.cross(self.earth, self.v)
        self.p = self.p + self.v * dt + 0.5 * a * dt * dt
        self.v = self.v + a * dt
        self.R = self.R @ rotvec(dt * body)
        F = np.eye(N_STATES)
        F[P, V] = np.eye(3) * dt
        F[V, A] = -skew(f) * dt
        F[V, BA] = -Rm * dt
        F[A, BG] = -Rm * dt
        self.cov = F @ self.cov @ F.T
        self.cov[np.diag_indices(N_STATES)] += self._q

        vb = self.R.T @ self.v + np.cross(w, s.dvl_arm_m)
        if self.dvl_state is None or s.dvl_lag_s <= 0:
            self.dvl_state = vb
        else:
            self.dvl_state = self.dvl_state + (1 - np.exp(-dt / s.dvl_lag_s)) * (vb - self.dvl_state)

        if depth is not None and np.isfinite(depth):
            arm = self.R @ np.asarray(s.depth_arm_m)
            H = np.zeros((1, N_STATES))
            H[0, 2] = 1.0
            H[0, A] = -skew(arm)[2]
            self._update("depth", H, np.array([depth - self.p[2] - arm[2]]), np.array([s.depth_sigma ** 2]))
        if dvl is not None and np.all(np.isfinite(dvl)):
            H = np.zeros((3, N_STATES))
            H[:, V] = self.R.T
            H[:, A] = self.R.T @ skew(self.v)
            self._update("dvl", H, np.asarray(dvl, float) - self.dvl_state, np.full(3, s.dvl_sigma ** 2))
        if fix is not None and np.all(np.isfinite(fix)):
            H = np.zeros((2, N_STATES))
            H[0, 0] = H[1, 1] = 1.0
            self._update("fix", H, np.asarray(fix, float)[:2] - self.p[:2], np.full(2, s.fix_sigma ** 2))
        if self.model is not None and tau is not None:
            vm = self.model.step(tau, w, self.R)
            self._since_model += dt
            shallow = self.p[2] < s.model_min_depth_m
            if shallow or not np.all(np.abs(vm) < s.model_max_speed):   # not finite counts too
                self.model_restarts += not shallow
                self.model.restart(self.R.T @ (self.v - np.r_[self.c, 0.0]))
                self._since_model = 0.0
            if self._since_model >= s.model_every_s - 1e-9:
                self._since_model = 0.0
                rel = self.v - np.r_[self.c, 0.0]
                H = np.zeros((3, N_STATES))
                H[:, V] = self.R.T
                H[:, C] = -self.R.T[:, :2]
                H[:, A] = self.R.T @ skew(rel)
                # errors that last model_correlation_s: that many seconds of updates together count as about one
                grow = max(1.0, 2 * s.model_correlation_s / s.model_every_s)
                self._update("model", H, vm - self.R.T @ rel, np.asarray(s.model_sigma) ** 2 * grow)

    def _update(self, name, H, r, var):
        S = H @ self.cov @ H.T + np.diag(var)
        Si = np.linalg.inv(S)
        if float(r @ Si @ r) > self.s.gate * len(r):
            self.rejected[name] += 1
            return
        K = self.cov @ H.T @ Si
        d = K @ r
        IKH = np.eye(N_STATES) - K @ H
        self.cov = IKH @ self.cov @ IKH.T + (K * var) @ K.T
        self.p = self.p + d[P]
        dv_body = self.R.T @ d[V]
        self.v = self.v + d[V]
        self.R = rotvec(d[A]) @ self.R
        u, _, vt = np.linalg.svd(self.R)
        self.R = u @ vt
        self.bg, self.ba, self.c = self.bg + d[BG], self.ba + d[BA], self.c + d[C]
        if self.s.dvl_lag_s > 0:   # a corrected velocity was wrong a moment ago too
            self.dvl_state = self.dvl_state + dv_body
        else:
            self.dvl_state = self.R.T @ self.v + np.cross(self.rates, self.s.dvl_arm_m)

    def align_heading(self, start_position, fix, sigma_deg: float = 1.0) -> float:
        """At a surfacing after a leg flown on the DVL: the angle between the way it thinks it went since start_position
        and the way the fixes say it went is its heading's error (too large, at the first dive, for a filter's small
        steps). Turns the whole estimate by it, moves it to the fix, and returns it (rad)."""
        went, true = self.p[:2] - np.asarray(start_position, float)[:2], np.asarray(fix, float)[:2] - np.asarray(start_position, float)[:2]
        if min(np.hypot(*went), np.hypot(*true)) < 50.0:
            raise ValueError("align_heading: needs fixes at least 50 m apart to tell a direction")
        d = float(np.arctan2(true[1], true[0]) - np.arctan2(went[1], went[0]))
        d = (d + np.pi) % (2 * np.pi) - np.pi
        Rz = rotvec([0.0, 0.0, d])
        self.R, self.v, self.c = Rz @ self.R, Rz @ self.v, Rz[:2, :2] @ self.c
        self.p = np.r_[np.asarray(fix, float)[:2], self.p[2]]
        T = np.eye(N_STATES)
        for block in (V, A):
            T[block, block] = Rz
        T[C, C] = Rz[:2, :2]
        self.cov = T @ self.cov @ T.T
        for i, var in ((0, self.s.fix_sigma ** 2), (1, self.s.fix_sigma ** 2), (8, np.radians(sigma_deg) ** 2)):
            self.cov[i, :] = self.cov[:, i] = 0.0
            self.cov[i, i] = var
        return d

    # ---------------------------------------------------------------- what it says

    @property
    def heading(self) -> float:
        return float(np.arctan2(self.R[1, 0], self.R[0, 0]))

    def state(self) -> np.ndarray:
        """position 3, velocity 3, roll, pitch, heading, gyro bias 3, accelerometer bias 3, current 2."""
        roll, pitch = np.arctan2(self.R[2, 1], self.R[2, 2]), np.arcsin(np.clip(-self.R[2, 0], -1, 1))
        return np.r_[self.p, self.v, roll, pitch, self.heading, self.bg, self.ba, self.c]

    def position_sigma(self) -> float:
        """One-sigma horizontal position error it expects, m (root of both axes' variances summed)."""
        return float(np.sqrt(self.cov[0, 0] + self.cov[1, 1]))


@dataclass
class Log:
    """What the filter reads, one row per sample (NaN: no reading). gyro, acc: the average over the sample ending at t."""
    t: np.ndarray
    gyro: np.ndarray
    acc: np.ndarray
    tau: np.ndarray
    depth: np.ndarray
    dvl: np.ndarray
    fix: np.ndarray = field(default=None)

    def __post_init__(self):
        if self.fix is None:
            self.fix = np.full((len(self.t), 2), np.nan)


def run(flt: LocalizationFilter, log: Log, start: int, stop: int, dvl_until: Optional[int] = None,
        fixes_until: Optional[int] = None, use_model: bool = True, checkpoints=()) -> dict:
    """Steps the filter over samples start..stop. From dvl_until / fixes_until on, it isn't shown the DVL / the fixes.
    checkpoints: samples to keep a copy of the filter at (as it was after that sample)."""
    keep, out, sig = {}, np.empty((stop - start, 17)), np.empty(stop - start)
    want = set(checkpoints)
    for k in range(start, stop):
        flt.step(log.gyro[k], log.acc[k], log.tau[k] if use_model else None, log.depth[k],
                 log.dvl[k] if dvl_until is None or k < dvl_until else None,
                 log.fix[k] if fixes_until is None or k < fixes_until else None)
        out[k - start], sig[k - start] = flt.state(), flt.position_sigma()
        if k in want:
            keep[k] = deepcopy(flt)
    return {"t": log.t[start:stop], "state": out, "position_sigma": sig, "checkpoints": keep}


def hold_speed(log: Log, start: int, stop: int, velocity_body, flt: LocalizationFilter) -> np.ndarray:
    """The simplest thing to compare with: from `start`, keep the body velocity last seen, turned by the gyro's heading
    (biases as the filter had them). (n, 2) horizontal displacement."""
    R, p, out = flt.R.copy(), np.zeros(3), np.empty((stop - start, 2))
    for i, k in enumerate(range(start, stop)):
        R = R @ rotvec(flt.dt * (log.gyro[k] - flt.bg - R.T @ flt.earth))
        p = p + R @ velocity_body * flt.dt
        out[i] = p[:2]
    return out
