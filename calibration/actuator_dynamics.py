"""
Per-thruster actuator dynamics (PROJECT_STATUS.md #100 Part 4): each thruster's own time constant, slew limit, dead
zone and scale, applied to its own logged thrust before the thrusts are allocated to the body wrench. Without it,
one first-order lag (`thruster_time_constant_s`) acts on the whole logged wrench.

Only for logs that carry per-thruster thrust (N) next to the wrench, e.g. the reference BlueROV2 dataset's thrust1..8.
The values are lab-given (a bench step test per thruster), in the vehicle description:

    thruster_dynamics:
      thrusters: {preset: bluerov2_heavy, frame: reference}   # any `thrusters:` block: it gives the allocation
      columns: [thrust1, thrust2, thrust3, thrust4, thrust5, thrust6, thrust7, thrust8]
      time_constant_s: [0.08, 0.12, 0.16, 0.20, 0.10, 0.14, 0.18, 0.22]   # or one number for all
      slew_n_per_s: null      # the fastest the thrust can change, N/s (null: no limit)
      dead_zone_n: 0.0        # commands within +-this give no thrust
      scale: 1.0              # what each thruster really gives per unit of logged thrust (0.6: a worn one)
      source: "bench step test, 3 Mar 2026"

Per sample, per thruster (commands held over each sample, as the shared lag):
  command c -> 0 if |c| <= dead zone -> x scale -> first-order lag toward it (time constant tau) -> its rate of
  change limited to the slew limit. The wrench applied over the sample is the allocation times the thrusts' average
  over the sample. With every tau equal, no slew limit, no dead zone and scale 1, this is exactly the shared lag on
  the wrench (the allocation is linear): tests/test_actuator_dynamics.py.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional

import numpy as np

SLEW_SUBSTEPS = 20        # the slew-limited path is integrated in this many steps per sample
ALLOCATION_TOLERANCE = 0.02   # the allocated logged thrusts must match the logged wrench within this x its RMS


@dataclass(frozen=True)
class ThrusterDynamics:
    columns: tuple                 # the per-thruster thrust columns in the logs, N
    allocation: np.ndarray         # (6, n) body wrench per unit thrust
    tau: np.ndarray                # (n,) s; 0: no lag
    slew: Optional[np.ndarray]     # (n,) N/s, or None
    dead_zone: np.ndarray          # (n,) N
    scale: np.ndarray              # (n,)
    source: str = ""
    reference_offset_m: tuple = (0.0, 0.0, 0.0)   # the description's torque reference point (data_conventions)

    @property
    def n(self) -> int:
        return len(self.columns)

    def shifted(self, offset_m) -> "ThrusterDynamics":
        """The same dynamics with its torques re-expressed about a point offset_m away (objective.shift_torque_reference,
        which is linear: tau' = tau - r x F, applied to each thruster's column)."""
        r = np.asarray(offset_m, dtype=float)
        if not np.any(r):
            return self
        A = np.array(self.allocation, dtype=float, copy=True)
        A[3:6] = A[3:6] - np.cross(r, A[0:3].T).T
        return replace(self, allocation=A)

    def applied_thrust(self, commands: np.ndarray, dt: float) -> np.ndarray:
        """(N, n) each thruster's thrust averaged over each sample."""
        from dynamics_model import apply_thruster_lag
        c = np.asarray(commands, dtype=float)
        c = np.where(np.abs(c) <= self.dead_zone, 0.0, c) * self.scale
        if self.slew is None:
            out = np.empty_like(c)
            for j in range(self.n):
                out[:, j] = apply_thruster_lag(c[:, j:j + 1], float(self.tau[j]), dt)[:, 0]
            return out
        return _lag_and_slew(c, self.tau, self.slew, dt)

    def wrench(self, commands: np.ndarray, dt: float) -> np.ndarray:
        """(N, 6) the body wrench applied over each sample."""
        return self.applied_thrust(commands, dt) @ np.asarray(self.allocation, dtype=float).T


def _lag_and_slew(c: np.ndarray, tau: np.ndarray, slew: np.ndarray, dt: float) -> np.ndarray:
    """First-order lag toward each held command, its rate limited to slew, in SLEW_SUBSTEPS steps per sample; the
    average over each sample. Starts steady at the first command."""
    N, n = c.shape
    h = dt / SLEW_SUBSTEPS
    y = c[0].copy()
    out = np.empty_like(c)
    lim = np.where(np.isfinite(slew), slew * h, np.inf)
    for k in range(N):
        acc = np.zeros(n)
        for _ in range(SLEW_SUBSTEPS):
            target = np.where(tau > 0, y + (c[k] - y) * (1.0 - np.exp(-h / np.maximum(tau, 1e-12))), c[k])
            step = np.clip(target - y, -lim, lim)
            acc += y + 0.5 * step
            y = y + step
        out[k] = acc / SLEW_SUBSTEPS
    return out


def _per_thruster(value, n: int, name: str, default: float) -> np.ndarray:
    if value is None:
        return np.full(n, default)
    if np.isscalar(value):
        return np.full(n, float(value))
    v = np.asarray(value, dtype=float)
    if v.shape != (n,):
        raise ValueError(f"thruster_dynamics: {name} needs one number or {n} (one per thruster), got {len(v)}")
    return v


def from_spec(raw: dict, base_dir: str = ".") -> Optional[ThrusterDynamics]:
    """The vehicle description's `thruster_dynamics:` block, or None."""
    block = (raw or {}).get("thruster_dynamics")
    if not block:
        return None
    import thruster_model as tm
    known = {"thrusters", "columns", "time_constant_s", "slew_n_per_s", "dead_zone_n", "scale", "source"}
    unknown = set(block) - known
    if unknown:
        raise ValueError(f"thruster_dynamics: unknown key(s) {sorted(unknown)}; allowed: {sorted(known)}")
    src = str(block.get("source") or "").strip()
    if not src:
        raise ValueError("thruster_dynamics: has no source. Say where the values come from (a bench step test, a "
                         "datasheet); values that can't be checked aren't used")
    if "thrusters" not in block or "columns" not in block:
        raise ValueError("thruster_dynamics: needs thrusters: (the layout, for the allocation) and columns: (the "
                         "per-thruster thrust in the logs)")
    th = block["thrusters"]
    if isinstance(th, dict) and "frame" in th:   # the BlueROV2 preset in the reference dataset's own frame
        if th.get("preset") != "bluerov2_heavy" or set(th) - {"preset", "frame", "voltage"}:
            raise ValueError("thruster_dynamics: thrusters: frame: is only for {preset: bluerov2_heavy, frame: "
                             "reference | frd}")
        cfg = tm.bluerov2_heavy(voltage=th.get("voltage"), frame=th["frame"])
    else:
        cfg = tm.thruster_block(th, base_dir)
    A = np.asarray(cfg.allocation, dtype=float)
    cols = tuple(str(c) for c in block["columns"])
    n = A.shape[1]
    if len(cols) != n:
        raise ValueError(f"thruster_dynamics: {len(cols)} columns for {n} thrusters")
    tau = _per_thruster(block.get("time_constant_s"), n, "time_constant_s", 0.0)
    slew = block.get("slew_n_per_s")
    slew = None if slew is None else _per_thruster(slew, n, "slew_n_per_s", np.inf)
    dz = _per_thruster(block.get("dead_zone_n"), n, "dead_zone_n", 0.0)
    sc = _per_thruster(block.get("scale"), n, "scale", 1.0)
    if np.any(tau < 0) or np.any(dz < 0) or np.any(sc <= 0) or (slew is not None and np.any(slew <= 0)):
        raise ValueError("thruster_dynamics: time constants and dead zones can't be negative; scales and slew limits "
                         "must be above 0")
    off = tuple(float(x) for x in ((raw.get("data_conventions") or {}).get("torque_reference_offset_m") or (0, 0, 0)))
    return ThrusterDynamics(cols, A, tau, slew, dz, sc, src, off)


class ThrusterStepper:
    """For simulators stepped with one commanded wrench per dt (arena_core.ArenaCore, so the fleet and escort sims):
    the wrench is split into thruster commands (least-norm: the allocation's pseudo-inverse, about the description's
    torque reference point, where the calibrated model takes its torques), each thruster follows its own dynamics,
    and the thrusts are allocated back. Starts with the thrusters stopped, as dynamics_model.ThrusterLag does; with
    every time constant equal and nothing else given, it is ThrusterLag (tests/test_actuator_dynamics.py)."""

    def __init__(self, dyn: ThrusterDynamics):
        self.dyn = dyn.shifted(dyn.reference_offset_m)
        self.A = np.asarray(self.dyn.allocation, dtype=float)
        self.split = np.linalg.pinv(self.A)
        self.y = None

    def reset(self) -> None:
        self.y = None

    def step(self, tau, dt: float) -> np.ndarray:
        d = self.dyn
        c = self.split @ np.asarray(tau, dtype=float)
        c = np.where(np.abs(c) <= d.dead_zone, 0.0, c) * d.scale
        y = np.zeros(d.n) if self.y is None else self.y
        if d.slew is None:
            T = np.maximum(d.tau, 1e-12)
            a = np.where(d.tau > 0, np.exp(-dt / T), 0.0)
            k = np.where(d.tau > 0, T / dt * (1.0 - a), 0.0)
            applied = c + (y - c) * k
            self.y = c + (y - c) * a
        else:
            path = _lag_and_slew(np.vstack([y, c]), d.tau, d.slew, dt)   # row 0 holds the state; row 1 is this step
            applied = path[1]
            self.y = _end_state(y, c, d.tau, d.slew, dt)
        return self.A @ applied


def _end_state(y, c, tau, slew, dt):
    h = dt / SLEW_SUBSTEPS
    lim = np.where(np.isfinite(slew), slew * h, np.inf)
    y = y.copy()
    for _ in range(SLEW_SUBSTEPS):
        target = np.where(tau > 0, y + (c - y) * (1.0 - np.exp(-h / np.maximum(tau, 1e-12))), c)
        y = y + np.clip(target - y, -lim, lim)
    return y


def check_allocation(dyn: ThrusterDynamics, commands: np.ndarray, logged_wrench: np.ndarray, where: str) -> None:
    """The layout must turn the logged thrusts into the logged wrench; otherwise the columns, their order or the layout
    is wrong, and per-thruster dynamics would act on the wrong thrusters."""
    W = np.asarray(logged_wrench, dtype=float)
    P = np.asarray(commands, dtype=float) @ np.asarray(dyn.allocation, dtype=float).T
    rms = np.sqrt(np.mean(W ** 2, axis=0))
    bad = np.abs(P - W).max(axis=0) > ALLOCATION_TOLERANCE * np.maximum(rms, 1e-6)
    if bad.any():
        axes = [a for a, b in zip(("Fx", "Fy", "Fz", "Tx", "Ty", "Tz"), bad) if b]
        raise ValueError(f"{where}: thruster_dynamics' layout doesn't turn {', '.join(dyn.columns)} into the logged "
                         f"wrench ({', '.join(axes)} off by more than {ALLOCATION_TOLERANCE:.0%} of their RMS). Check "
                         f"the columns' order and the thrusters: layout")
