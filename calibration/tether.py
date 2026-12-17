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

Numerics (TETHER_MATH.md has the proofs): each sub-step's cable shape minimises
    sum m |p - p_free|^2 / (2 dt^2)  +  sum stretch energy(|segment|)
which is strictly convex: one answer exists, and Newton's method with a line search reaches it from anywhere. The
vehicle's end is part of the same problem, with the mass it shows at the attachment point, so neither a stiff cable nor
a light vehicle can make the two fight, and the cable can only take energy out. No simulator is imported here.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields
from typing import Optional

import numpy as np
from scipy.linalg import solveh_banded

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
        self._g = np.array([0.0, 0.0, c.weight_in_water_n_per_m * self._l / self._m])
        self._cn = 0.5 * c.water_density * c.drag_normal * c.diameter_m * self._l / self._m
        self._ct = 0.5 * c.water_density * c.drag_tangential * math.pi * c.diameter_m * self._l / self._m
        # what holds the cable gives in series with the first segment
        self._compliance = np.full(n, self._l / c.axial_stiffness_n)
        if c.anchor_stiffness_n_per_m is not None:
            self._compliance[0] += 1.0 / c.anchor_stiffness_n_per_m
        self._anchor = np.array(c.anchor_m)
        self._attach = np.array(c.attach_m)
        self.worst_error_m = 0.0    # a proved bound on how far the solver stopped from the exact answer (claim 1)
        self.x = self.v = None
        self.tension_n = 0.0        # at the vehicle
        self.anchor_tension_n = 0.0

    def reset(self, position, R) -> None:
        """Lay the cable from the anchor to the vehicle at rest, without tension: straight if it just reaches, else hanging
        in an arc square to the line between them (downwards as far as that allows) that uses up the slack."""
        end = np.asarray(position, dtype=float) + np.asarray(R, dtype=float) @ self._attach
        s = np.linspace(0.0, 1.0, self.config.segments + 1)
        chord = end - self._anchor
        d = float(np.linalg.norm(chord))
        along = chord / d if d > 1e-9 else np.array([1.0, 0.0, 0.0])
        side = np.array([0.0, 0.0, 1.0]) - along[2] * along
        if np.linalg.norm(side) < 1e-3:                    # hanging straight up or down: any sideways direction will do
            side = np.array([1.0, 0.0, 0.0]) - along[0] * along
        side /= np.linalg.norm(side)
        line, bow = self._anchor + s[:, None] * chord, np.sin(np.pi * s)[:, None] * side
        longest = lambda a: float(np.linalg.norm(np.diff(line + a * bow, axis=0), axis=1).max())
        lo, hi = 0.0, self.config.length_m
        for _ in range(60):                                # the widest arc in which no segment is stretched
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if longest(mid) <= self._l else (lo, mid)
        self.x = line + lo * bow if d < self.config.length_m else line
        self.v = np.zeros_like(self.x)
        self.tension_n = self.anchor_tension_n = 0.0

    def step(self, end, dt: float, current=None, end_velocity=None, end_mass=None) -> np.ndarray:
        """Advance one sub-step. Returns the force on the vehicle (world frame).
        end: where the vehicle's attachment point is. With end_mass (3x3, world: the mass the vehicle shows there) it's
        free to be pulled from end + dt * end_velocity; without, it's placed at `end` (a logged track)."""
        x, v, m = self.x, self.v, self._m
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
        free = x + dt * ((rel if current is None else rel + current) + dt * self._g)
        free[0] = self._anchor
        loose = end_mass is not None
        free[-1] = end + dt * end_velocity if loose else end
        k, b = 1.0 / self._compliance, self.config.axial_damping_s / dt
        d = x[1:] - x[:-1]
        before = b * np.maximum(np.sqrt(np.einsum("ij,ij->i", d, d)) - self._l, 0.0)
        n = len(x) - 1
        N = n if loose else n - 1                  # nodes that move: 1 .. N
        M = np.zeros((N, 3, 3))
        M[:, (0, 1, 2), (0, 1, 2)] = m / dt ** 2
        if loose:
            M[-1] = end_mass / dt ** 2

        def look(p):
            d = p[1:] - p[:-1]
            L = np.sqrt(np.einsum("ij,ij->i", d, d))
            c = L - self._l
            y = (1 + b) * c - before
            on = (c > 0) & (y > 0)
            T = np.where(on, k * y, 0.0)
            # the stretch energy whose slope is T: zero until the cable's damped stretch turns positive
            c0 = before / (1 + b)
            U = np.where(on, 0.5 * k * (1 + b) * (c - c0) ** 2, 0.0)
            q = p[1:N + 1] - free[1:N + 1]
            Mq = np.einsum("nij,nj->ni", M, q)
            u = d / np.maximum(L, 1e-12)[:, None]
            f = T[:, None] * u
            g = Mq + f[:N]
            g[:n - 1] -= f[1:]
            return 0.5 * np.sum(q * Mq) + U.sum(), g, T, on, u, L, f

        p = free.copy()
        J, g, T, on, u, L, f = look(p)
        for _ in range(60):
            scale = np.abs(f).max() + m / dt ** 2 * 1e-9 + 1e-9
            if np.abs(g).max() <= 1e-7 * scale + 1e-9:
                break
            # Hessian: mass + each stretched segment's stiffness along itself and its tension across; block tridiagonal
            s1 = np.where(on, k * (1 + b), 0.0)
            s2 = np.where(on, T / np.maximum(L, 1e-12), 0.0)
            K = (s1 - s2)[:, None, None] * u[:, :, None] * u[:, None, :]
            K[:, (0, 1, 2), (0, 1, 2)] += s2[:, None]
            D = M + K[:N]
            D[:n - 1] += K[1:]
            ab = np.zeros((6, 3 * N))                               # lower band storage
            for a in range(3):
                for c in range(a + 1):
                    ab[a - c, c::3] = D[:, a, c]
                for c in range(3):                                 # below the diagonal: node i+1's row a, node i's column c
                    ab[3 + a - c, c:3 * (N - 1):3] = -K[1:N, a, c]
            dp = solveh_banded(ab, -g.ravel(), lower=True, check_finite=False).reshape(N, 3)
            slope = float(np.sum(g * dp))
            h = 1.0
            while True:
                q = p.copy()
                q[1:N + 1] += h * dp
                new = look(q)
                if new[0] <= J + 1e-4 * h * slope + 1e-12 * abs(J) or h < 1e-6:
                    break
                h *= 0.5
            p = q
            J, g, T, on, u, L, f = new
            if h * np.abs(dp).max() < 1e-12 * self.config.length_m + 1e-13:
                break                                               # as close as double precision gets
        # the problem is at least (lightest mass / dt^2)-strongly convex, so |p - exact| <= |g| dt^2 / that mass
        light = m if not loose else min(m, float(np.linalg.eigvalsh(end_mass)[0]))
        self.worst_error_m = max(self.worst_error_m, float(np.sqrt(np.sum(g * g))) * dt ** 2 / light)
        self.v = (p - x) / dt
        self.v[0] = 0.0
        self.x = p
        self.tension_n, self.anchor_tension_n = float(T[-1]), float(T[0])
        return -f[-1]

    def wrench(self, position, R, nu, dt: float, current=None, inverse_mass=None) -> np.ndarray:
        """step(), as the body-frame force and torque [Fx..Tz] the equations of motion add to the thrusters'.
        position, R (body to world) and nu: the vehicle's state at the start of the sub-step. inverse_mass: the inverse of
        its 6x6 mass matrix, added mass included."""
        R = np.asarray(R, dtype=float)
        if self.x is None:
            self.reset(position, R)
        nu, a = np.asarray(nu, dtype=float), self._attach
        S = np.array([[0.0, -a[2], a[1]], [a[2], 0.0, -a[0]], [-a[1], a[0], 0.0]])
        J = np.hstack([np.eye(3), -S])                                     # the attachment point's velocity = J nu
        ve = R @ (J @ nu)
        # the simulators move the vehicle with the velocity it starts the sub-step with, so this force acts on the next
        # one's motion: the cable's end is where that velocity takes it, and is solved together with the pull
        e = np.asarray(position, dtype=float) + R @ a + dt * ve
        W = J @ np.asarray(inverse_mass, dtype=float) @ J.T
        F = R.T @ self.step(e, dt, None if current is None else np.asarray(current, dtype=float), ve,
                            R @ np.linalg.inv(W) @ R.T)
        return np.concatenate([F, np.cross(a, F)])


def split(lin, quad, inverse_mass, nu, dt: float) -> int:
    """How many pieces a sub-step must be cut into for the simulators' explicit damping to stay stable at this speed: the
    damping's rate, |M^-1 (lin + 2 quad |nu|)|, times the step must be under 2; kept under 0.5. 1 for ordinary
    vehicles. A small slim hull twisted by a cable off its axis needs more (TETHER_MATH.md, claim 5)."""
    rate = max(sum(abs(inverse_mass[i][j]) * (abs(lin[j]) + 2 * abs(quad[j] * nu[j])) for j in range(6)) for i in range(6))
    return 1 if rate * dt <= 0.5 else int(min(math.ceil(rate * dt / 0.5), 400)) if math.isfinite(rate) else 1


def held_s(s, V, f, L: float, far: float, dt: float) -> float:
    """Seconds held at the cable's end: past half its stretch, pushing outwards with half the recording's hard thrust or
    more, and slower than 0.1 m/s, for 2 s or more at a time. Free water doesn't allow it: that push would move the
    vehicle (turning round, it's only still for a moment)."""
    still = (np.linalg.norm(V, axis=1) < 0.1) & (f > 0.5 * np.percentile(f, 95)) & (s > L + 0.5 * (far - L))
    edge = np.flatnonzero(np.diff(np.concatenate([[0], still.astype(int), [0]])))
    n = edge[1::2] - edge[::2]
    return float(n[n * dt >= 2.0].sum() * dt)


def read_cable(t, end, anchor, thrust, length_m=None, hold_n_per_m=None, axial_stiffness_n: float = TetherConfig.axial_stiffness_n,
               shared: bool = False) -> dict:
    """The cable's free length and how much what holds it gives, from a log with no tension: the force balance along the
    cable while it's taut (TETHER_MATH.md, claim 6).

        thrust along the cable = k (distance - length) + m acceleration + d speed

    t, end: the attachment point's track (world, m); thrust: the thrusters' force (world, N). k, length, m and d are
    solved for by robust least squares; a length_m or hold_n_per_m that is given is kept. Raises ValueError where the
    log doesn't show the cable going taut: there's nothing to read the length from.

    shared: hold_n_per_m was read from other recordings of the same rig. The length is then read with it, and this
    recording doesn't have to show the thrust growing with the distance (a vehicle that only ever holds still at the
    cable's end can't), if it shows the vehicle held instead: pushing outwards, and not moving (held_s)."""
    from scipy.signal import savgol_filter
    t, end, thrust = np.asarray(t, float), np.asarray(end, float), np.asarray(thrust, float)
    dt = min(float(np.median(np.diff(t))), 0.25)
    g = np.arange(t[0], t[-1], dt)
    n = max(5, int(round(1.3 / dt)) | 1)          # 1.3 s: long enough to see acceleration through 1 cm of position noise
    if len(g) < max(4 * n, 100):
        raise ValueError("the recording is too short to read the cable's length from")
    P = np.stack([np.interp(g, t, end[:, j]) for j in range(3)], 1) - np.asarray(anchor, float)
    F = np.stack([np.interp(g, t, thrust[:, j]) for j in range(3)], 1)
    r = np.linalg.norm(P, axis=1)
    if r.min() < 1e-3:
        raise ValueError("the track passes through the anchor: check anchor_m and the position's frame")
    f = savgol_filter(np.einsum("ni,ni->n", F, P) / r, n, 2)
    s, v = savgol_filter(r, n, 2), savgol_filter(r, n, 2, deriv=1, delta=dt)
    V = np.stack([savgol_filter(P[:, j], n, 2, deriv=1, delta=dt) for j in range(3)], 1)
    a = savgol_filter(r, n, 2, deriv=2, delta=dt) - np.maximum((V ** 2).sum(1) - v ** 2, 0.0) / r
    far = float(np.percentile(s, 99))

    def solve(A, y):
        w = np.ones(len(y))
        for _ in range(8):                        # Huber weights: a knock or a snag doesn't decide the answer
            c = np.linalg.lstsq(A * w[:, None], y * w, rcond=None)[0]
            e = np.abs(y - A @ c)
            w = 1 / np.sqrt(np.maximum(1.0, e / (1.3 * 1.48 * np.median(e) + 1e-9)))
        return c

    def taut(L):
        i = s > L + 0.35 * (far - L)
        if i.sum() * dt < 5.0:
            raise ValueError("the cable is taut for less than 5 s in all")
        return i

    def balance(k, L):
        """Length and k by fixed-point: which samples are taut depends on the length. k or L given is held."""
        kk, LL = k, L
        if LL is None:
            i = (s > far - 0.3) & (np.abs(v) < 0.1) & (f > 0)
            if i.sum() < 5:
                raise ValueError("the vehicle never stays near its furthest point while pushing away from the anchor")
            if kk is None:                        # a first guess only: 0.3 m of stretch there
                LL = far - 0.3
            else:
                LL = float(np.median(s[i] - f[i] / kk))
        for _ in range(60):
            i = taut(LL)
            o = np.ones(i.sum())
            if k is not None:                     # s - f/k = L - m a/k - d v/k
                new = float(solve(np.stack([o, a[i], v[i]], 1), s[i] - f[i] / k)[0])
            elif L is not None:
                kk = float(solve(np.stack([s[i] - L, a[i], v[i]], 1), f[i])[0])
                return kk, L
            else:
                c = solve(np.stack([o, s[i], a[i], v[i]], 1), f[i])
                kk = float(c[1])
                if not kk > 0:
                    return kk, LL
                new = float(-c[0] / c[1])
            if abs(new - LL) < 1e-4:
                break
            LL = 0.5 * (LL + new)
            if not 0 < LL < far:
                raise ValueError("no length explains the thrust")
        return kk, LL

    def total(hold, L):
        return 1.0 / ((1.0 / hold if math.isfinite(hold) else 0.0) + L / axial_stiffness_n)

    given = None if hold_n_per_m is None else total(float(hold_n_per_m), length_m or far)
    if length_m is not None and not length_m < far:
        raise ValueError(f"the vehicle got {far:.2f} m from the anchor, not past the cable's {length_m:g} m")
    push = float(np.percentile(f, 95))

    def taut_shown():
        """The stiffness and length read from this recording alone, if it shows the thrust growing with the distance."""
        k, l = balance(None, length_m)
        if not k > 0 or not 0.4 * push < k * (far - l) < 2.5 * push or (given is not None and k < 0.2 * given):
            raise ValueError("the thrust doesn't grow with the distance at the furthest the vehicle got, so the cable "
                             "wasn't pulled taut")
        return k, l

    if shared and given is not None and length_m is None:
        try:
            taut_shown()
            shown = True
        except ValueError:
            shown = False
        seen, L = balance(given, None)
        if not shown and held_s(s, V, f, L, far, dt) < 5.0:
            raise ValueError("the thrust doesn't grow with the distance, and the vehicle is never held at the cable's end "
                             "(pushing outwards for seconds without moving), so nothing shows the cable was pulled taut")
    else:
        seen, L = taut_shown()
        if given is not None and length_m is None:
            L = balance(given, None)[1]
    give = 1.0 / seen - L / axial_stiffness_n
    hold = float(hold_n_per_m) if hold_n_per_m is not None else 1.0 / give if give > 0 else math.inf
    return {"length_m": float(L), "anchor_stiffness_n_per_m": hold, "seen_n_per_m": float(seen), "furthest_m": far,
            "taut_s": float(taut(L).sum() * dt)}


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
