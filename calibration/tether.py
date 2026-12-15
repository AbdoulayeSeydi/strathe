"""
tether.py -- a tether that drives the vehicle: a lumped-mass cable from a fixed anchor to a point on the vehicle.

The cable is a chain of point masses joined by segments that pull when stretched and never push. Each node has the
cable's mass and added mass, its weight in water and drag across and along the cable. So tension isn't only "the
cable ran out": dragging a slack cable through the water pulls too.

In the equations of motion the tether is an external force at the attachment point, worked out from the vehicle's
position, attitude and velocity at every physics sub-step. It turns the vehicle as well as holding it back, and it
never goes through the thrusters' lag (the simulators add it after the lag).

    tether:                            # off unless this block is given
      anchor_m: [0, 0, -5]             # where the cable is held, world frame (NED: z down)
      length_m: 12                     # cable between the anchor and the vehicle
      attach_m: [-0.15, 0, 0]          # on the vehicle, body frame, from its centre of gravity
      diameter_m: 0.0076               # the defaults are Blue Robotics' Fathom tether
      ...

Numerics: segments are solved implicitly (compliant constraints, a direct tridiagonal solve for the tensions), and the
vehicle's end is placed where this sub-step takes it, not where it was: otherwise a stiff cable gains energy at every
step and the vehicle bounces at its end for ever. Only numpy; no simulator is imported here.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields
from typing import Optional

import numpy as np

G = 9.81


@dataclass(frozen=True)
class TetherConfig:
    anchor_m: tuple
    length_m: float
    attach_m: tuple = (0.0, 0.0, 0.0)
    diameter_m: float = 0.0076             # Fathom tether, as DFKI's paper gives it
    mass_per_m: float = 0.0454             # kg/m; neutrally buoyant in fresh water at this diameter
    weight_in_water_n_per_m: float = 0.0   # + sinks
    axial_stiffness_n: float = 43000.0     # EA
    anchor_stiffness_n_per_m: Optional[float] = None   # how much what holds the cable gives (a reel, a hand); None: rigid
    axial_damping_s: float = 0.02          # ASSUMED: tension = EA (strain + this x strain rate); stops it ringing
    drag_normal: float = 1.2               # across the cable, on its diameter
    drag_tangential: float = 0.01          # along it, on its circumference
    water_density: float = 1000.0
    segments: int = 12

    def __post_init__(self):
        for n in ("anchor_m", "attach_m"):
            v = tuple(float(x) for x in getattr(self, n))
            if len(v) != 3 or not all(math.isfinite(x) for x in v):
                raise ValueError(f"tether {n} needs 3 finite numbers, got {getattr(self, n)}")
            object.__setattr__(self, n, v)
        for n in ("length_m", "diameter_m", "mass_per_m", "axial_stiffness_n", "water_density"):
            v = float(getattr(self, n))
            if not (math.isfinite(v) and v > 0):
                raise ValueError(f"tether {n} must be above 0, got {getattr(self, n)}")
            object.__setattr__(self, n, v)
        k = self.anchor_stiffness_n_per_m
        if k is not None and not (math.isfinite(float(k)) and float(k) > 0):
            raise ValueError(f"tether anchor_stiffness_n_per_m must be above 0 (leave it out for a rigid anchor), got {k}")
        for n in ("drag_normal", "drag_tangential", "axial_damping_s"):
            if not float(getattr(self, n)) >= 0:
                raise ValueError(f"tether {n} can't be negative, got {getattr(self, n)}")
        if not math.isfinite(float(self.weight_in_water_n_per_m)):
            raise ValueError("tether weight_in_water_n_per_m must be a finite number (+ sinks)")
        if int(self.segments) != self.segments or not 2 <= self.segments <= 60:
            raise ValueError(f"tether segments must be a whole number from 2 to 60, got {self.segments}")

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> Optional["TetherConfig"]:
        if d is None:
            return None
        if not isinstance(d, dict):
            raise ValueError("tether must be a block with at least anchor_m and length_m")
        known = {f.name for f in fields(cls)}
        if set(d) - known:
            raise ValueError(f"unknown tether key(s) {sorted(set(d) - known)}; known: {sorted(known)}")
        if not {"anchor_m", "length_m"} <= set(d):
            raise ValueError("tether needs anchor_m (where the cable is held) and length_m")
        return cls(**d)

    def to_dict(self) -> dict:
        return {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(self).items()}


class Tether:
    """One cable's state. step() moves it one sub-step with its ends at the anchor and the attachment point, and
    returns the force on the vehicle (world frame)."""

    def __init__(self, config: TetherConfig):
        self.config = c = config
        n = c.segments
        self._l = c.length_m / n
        area = math.pi * c.diameter_m ** 2 / 4
        self._m = (c.mass_per_m + c.water_density * area) * self._l        # with a cylinder's added mass
        self._w = np.full(n + 1, 1.0 / self._m)
        self._w[0] = self._w[-1] = 0.0                                      # both ends are placed, not integrated
        self._g = np.array([0.0, 0.0, c.weight_in_water_n_per_m * self._l / self._m])
        self._cn = 0.5 * c.water_density * c.drag_normal * c.diameter_m * self._l / self._m
        self._ct = 0.5 * c.water_density * c.drag_tangential * math.pi * c.diameter_m * self._l / self._m
        # what holds the cable gives in series with the first segment
        self._compliance = np.full(n, self._l / c.axial_stiffness_n)
        if c.anchor_stiffness_n_per_m is not None:
            self._compliance[0] += 1.0 / c.anchor_stiffness_n_per_m
        self._anchor = np.array(c.anchor_m)
        self._attach = np.array(c.attach_m)
        self.x = self.v = None
        self.tension_n = 0.0        # at the vehicle
        self.anchor_tension_n = 0.0

    def reset(self, position, R) -> None:
        """Lay the cable from the anchor to the vehicle at rest: straight if it's taut, else a sideways-free V that
        uses up the slack downwards."""
        end = np.asarray(position, dtype=float) + np.asarray(R, dtype=float) @ self._attach
        s = np.linspace(0.0, 1.0, self.config.segments + 1)
        x = self._anchor + s[:, None] * (end - self._anchor)
        d = float(np.linalg.norm(end - self._anchor))
        if d < self.config.length_m:
            sag = 0.5 * math.sqrt(self.config.length_m ** 2 - d ** 2)
            x[:, 2] += sag * (1 - np.abs(2 * s - 1))
        self.x, self.v = x, np.zeros_like(x)
        self.tension_n = self.anchor_tension_n = 0.0

    def step(self, end, dt: float, current=None) -> np.ndarray:
        """Advance one sub-step with the vehicle's end at `end` (world). Returns the force on the vehicle."""
        x, v, w = self.x, self.v, self._w
        # drag, from the velocity through the water, split along and across the local cable direction
        t = np.empty_like(x)
        t[1:-1] = x[2:] - x[:-2]
        t[0], t[-1] = x[1] - x[0], x[-1] - x[-2]
        t /= np.sqrt(np.einsum("ij,ij->i", t, t))[:, None] + 1e-12
        rel = v if current is None else v - current
        along = np.einsum("ij,ij->i", rel, t)[:, None] * t
        across = rel - along
        kn = self._cn * np.sqrt(np.einsum("ij,ij->i", across, across))[:, None]
        kt = self._ct * np.sqrt(np.einsum("ij,ij->i", along, along))[:, None]
        rel = across * (1 - np.minimum(kn * dt, 1.0)) + along * (1 - np.minimum(kt * dt, 1.0))   # never reverses it
        vp = (rel if current is None else rel + current) + dt * self._g
        p = x + dt * vp
        p[0], p[-1] = self._anchor, end
        # tensions: stretched segments pull, slack ones don't. Two passes settle which are which.
        lam = np.zeros(len(x) - 1)
        a = self._compliance / dt ** 2
        b = self.config.axial_damping_s / dt
        d = x[1:] - x[:-1]
        before = b * np.maximum(np.sqrt(np.einsum("ij,ij->i", d, d)) - self._l, 0.0)
        for _ in range(3):
            d = p[1:] - p[:-1]
            L = np.sqrt(np.einsum("ij,ij->i", d, d)) + 1e-12
            u = d / L[:, None]
            c = L - self._l
            on = (c > 0) | (lam > 0)
            if not on.any():
                break
            A = np.zeros((len(c), len(c)))
            i = np.arange(len(c))
            A[i, i] = (1 + b) * (w[:-1] + w[1:]) + a
            off = -(1 + b) * w[1:-1] * np.einsum("ij,ij->i", u[:-1], u[1:])
            A[i[:-1], i[1:]] = off
            A[i[1:], i[:-1]] = off
            A[~on] = 0.0
            A[:, ~on] = 0.0
            A[~on, ~on] = 1.0
            dl = np.linalg.solve(A, np.where(on, (1 + b) * c - before - a * lam, 0.0))
            dl = np.maximum(dl, -lam)
            lam = lam + dl
            q = dl[:, None] * u
            p[:-1] += w[:-1, None] * q
            p[1:] -= w[1:, None] * q
        self.v = (p - x) / dt
        self.v[0] = 0.0
        self.x = p
        T = lam / dt ** 2
        self.tension_n, self.anchor_tension_n = float(T[-1]), float(T[0])
        d = p[-2] - p[-1]
        return self.tension_n * d / (np.linalg.norm(d) + 1e-12)

    def wrench(self, position, R, nu, dt: float, current=None) -> np.ndarray:
        """step(), as the body-frame force and torque [Fx..Tz] the equations of motion add to the thrusters'.
        position, R (body to world) and nu: the vehicle's state at the start of the sub-step."""
        R = np.asarray(R, dtype=float)
        if self.x is None:
            self.reset(position, R)
        nu = np.asarray(nu, dtype=float)
        ahead = dt * (nu[:3] + np.cross(nu[3:], self._attach))
        F = R.T @ self.step(np.asarray(position, dtype=float) + R @ (self._attach + ahead), dt,
                            None if current is None else np.asarray(current, dtype=float))
        return np.concatenate([F, np.cross(self._attach, F)])


# How much further than its free length a taut cable let the vehicle go (99th percentile of the distance): 0.36 m, the
# same to 0.05 m on DFKI's 11 fixed-length runs, 5 to 15 m, pulled to 35-45 N (TETHER.md). Not checked elsewhere.
STRETCH_AT_FURTHEST_M = 0.36


def pull_along_track(config: TetherConfig, t, end, dt: float = 0.01) -> np.ndarray:
    """The pull (world frame, N) at each time of a logged track of the attachment point, from the cable model."""
    t, end = np.asarray(t, dtype=float), np.asarray(end, dtype=float)
    cable, out = Tether(config), np.zeros((len(t), 3))
    cable.reset(end[0], np.eye(3))   # `end` already is the attachment point
    for k in range(1, len(t)):
        n = max(1, int(round((t[k] - t[k - 1]) / dt)))
        h, s = (t[k] - t[k - 1]) / n, np.zeros(3)
        for i in range(1, n + 1):
            s += cable.step(end[k - 1] + (end[k] - end[k - 1]) * i / n, h)
        out[k] = s / n
    return out


def load_tether(value, n: int = 1):
    """A `tether:` setting -> one TetherConfig or None per vehicle. value: None, a block, a list with one block (or
    null) per vehicle, or a YAML file holding any of those (at the top level or under `tether:`). One block for
    several vehicles gives each its own identical cable; cables don't touch each other."""
    if isinstance(value, str):
        import yaml
        with open(value, encoding="utf-8") as f:
            value = yaml.safe_load(f)
        if isinstance(value, dict) and "tether" in value:
            value = value["tether"]
    if value is None:
        return [None] * n
    if isinstance(value, list):
        if len(value) != n:
            raise ValueError(f"tether: a list needs one entry per vehicle ({n}; null for none), got {len(value)}")
        return [TetherConfig.from_dict(v) for v in value]
    return [TetherConfig.from_dict(value)] * n


def describe(configs) -> str:
    """One line for reports."""
    out = []
    for i, c in enumerate(configs):
        if c is not None:
            out.append((f"vehicle {i + 1}: " if len(configs) > 1 else "")
                       + f"{c.length_m:g} m of {1000 * c.diameter_m:g} mm cable held at {list(c.anchor_m)} (world, z down), "
                         f"fixed to the vehicle at {list(c.attach_m)}")
    return "; ".join(out) or "none"
