"""
payload_effects.py -- what a payload does to a vehicle, and the controller gains it needs (`strathe payload` runs it).

Prediction: the same numbers for the vehicle without and with the payload: rest attitude, thrust to hold depth, top
speeds, how long it takes to get going, how fast it rolls and pitches, and how far it pitches when driven.

Controller: position (x, y, z) and heading PID, the force and torque asked of the thrusters,

    command = Kp * error + Ki * integral(error) - Kd * body velocity + hold      (N, N*m; error in body axes; limited)

hold: the constant vertical force that carries the net buoyancy (z only),

on the four axes a position-hold loop drives; roll and pitch are left to the righting moment. Your own gains go in with
--gains; without them, gains tuned here the same way for the bare vehicle stand in for "the gains you have now". Then, on
the loaded vehicle in the simulator (FastCore, every axis at once): the gains you have now, and new ones. New gains
are recommended on an axis only if they beat the present ones there by MIN_GAIN on the loaded vehicle as described AND
with its payload's weight and drag wrong by WRONG either way, and don't overshoot by more than MAX_OVERSHOOT in any of
them; otherwise the report says to keep yours.

All of it is simulation from the calibration. It has not been flown with a payload on a real vehicle.
"""
from __future__ import annotations

import copy
import dataclasses
import math
from typing import Optional

import numpy as np

from dynamics_model import CalibrationParameters, SimulationConfig, VehicleConstants, mass_matrix, righting_weight
from fast_dynamics import FastCore

AXES = ("x", "y", "z", "yaw")
DOF = (0, 1, 2, 5)
STEP = (1.0, 1.0, 0.5, math.radians(30))     # the moves each axis is judged on: 1 m, 1 m, 0.5 m, 30 degrees
SECONDS, DT = 20.0, 0.1
ZETA = 1.0
WRONG = 0.25                                 # payload weight and drag this far off, both ways
MIN_GAIN = 0.05                              # new gains must cut the error-time cost by this much to be worth a change
MAX_OVERSHOOT = 0.10                         # of the move asked for
ASSUMED_LAG_S = 0.3                          # thruster lag for the controller's runs when the calibration has none: #66
                                             # measured 0.34 s on the reference BlueROV2
DEFAULT_LIMIT = np.array([30.0, 30, 30, 30, 30, 30])


@dataclasses.dataclass
class Vehicle:
    params: CalibrationParameters
    constants: VehicleConstants
    thrusters: Optional[object] = None       # a ThrusterConfig in simulation form, or None: +/-30 N, N*m per axis

    def limit(self, axis: int) -> tuple:
        """(most negative, most positive) command the thrusters can make on this axis alone."""
        if self.thrusters is None:
            return -DEFAULT_LIMIT[axis], DEFAULT_LIMIT[axis]
        e = np.zeros(6)
        e[axis] = 1e4
        return float(self.thrusters.achievable_wrench(-e)[axis]), float(self.thrusters.achievable_wrench(e)[axis])

    def deliver(self, tau):
        if self.thrusters is None:
            return np.clip(tau, -DEFAULT_LIMIT, DEFAULT_LIMIT)
        return self.thrusters.achievable_wrench(tau)

    def drag(self, axis: int, speed: float) -> float:
        """Force along a linear axis at this steady speed (opposing it)."""
        p = self.params
        lin, quad = ((p.Xu, p.Xuu), (p.Yv, p.Yvv), (p.Zw, p.Zww))[axis]
        k = sum(d[axis] for _, d in self.constants.loaded.drag) if self.constants.loaded else 0.0
        return (-lin + (-quad + k) * abs(speed)) * speed

    def top_speed(self, axis: int, force: float) -> float:
        lo, hi = 0.0, 20.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if self.drag(axis, mid) < abs(force) else (lo, mid)
        return lo

    def time_to_speed(self, axis: int, force: float) -> float:
        """Seconds to 63% of the steady speed at this force, from rest."""
        m, goal, v, t = float(mass_matrix(self.params, self.constants)[axis, axis]), 0.632 * self.top_speed(axis, force), 0.0, 0.0
        while v < goal and t < 120:
            v += 0.01 * (abs(force) - self.drag(axis, v)) / m
            t += 0.01
        return t

    def core(self) -> FastCore:
        return FastCore(self.params, self.constants, SimulationConfig(dt=DT, physics_dt=0.005))

    def rest(self) -> tuple:
        """(heel, trim) in degrees at rest: + right side down, + nose up."""
        p, y = self.params, self.constants.loaded.cg_cb_offset_y if self.constants.loaded else 0.0
        z = p.cg_cb_offset_z
        return (math.degrees(math.atan2(y, z)), math.degrees(math.atan2(-p.cg_cb_offset_x, math.hypot(y, z))))


def effects(v: Vehicle) -> dict:
    M = mass_matrix(v.params, v.constants)
    W = righting_weight(v.constants.mass_kg, v.params.net_buoyancy_z, v.constants.restoring)
    stiff = W * v.params.cg_cb_offset_z
    heel, trim = v.rest()
    hold = v.params.net_buoyancy_z                                  # + floats: the thrusters push down (z is down)
    up, down = v.limit(2)
    used = abs(hold) / max(abs(down if hold > 0 else up), 1e-9)
    fwd = v.limit(0)[1]
    core = v.core()                                                 # how far it pitches and rolls at half thrust ahead
    for _ in range(300):
        t = np.zeros(6)
        t[0], t[2] = 0.5 * fwd, hold
        core.step(v.deliver(t))
    roll, pitch = core.roll_pitch()
    return {"mass_kg": v.constants.mass_kg, "net_buoyancy_n": v.params.net_buoyancy_z,
            "heel_at_rest_deg": heel, "trim_at_rest_deg": trim, "hold_depth_n": hold, "hold_depth_share": used,
            "top_speed_forward_mps": v.top_speed(0, fwd), "top_speed_sideways_mps": v.top_speed(1, v.limit(1)[1]),
            "top_speed_up_mps": v.top_speed(2, max(abs(up) + hold, 0.0)),
            "top_speed_down_mps": v.top_speed(2, max(abs(down) - hold, 0.0)),
            "time_to_speed_forward_s": v.time_to_speed(0, 0.5 * fwd),
            "roll_period_s": 2 * math.pi * math.sqrt(M[3, 3] / stiff) if stiff > 0 else math.inf,
            "pitch_period_s": 2 * math.pi * math.sqrt(M[4, 4] / stiff) if stiff > 0 else math.inf,
            "turning_accel_dps2": math.degrees(v.limit(5)[1] / M[5, 5]),
            "pitch_driving_deg": math.degrees(pitch) - trim, "roll_driving_deg": math.degrees(roll) - heel}


# ------------------------------------------------------------------ the controller

def placed_gains(v: Vehicle, speed_up: float = 1.0) -> dict:
    """PID gains for a critically damped loop as quick as the thrusters allow: half the authority at the test step, and no
    faster than a third of the thruster lag's corner."""
    M = mass_matrix(v.params, v.constants)
    lin = (v.params.Xu, v.params.Yv, v.params.Zw, v.params.Kp, v.params.Mq, v.params.Nr)
    T = v.params.thruster_time_constant_s
    out = {}
    for name, a, step in zip(AXES, DOF, STEP):
        m, authority = float(M[a, a]), min(abs(x) for x in v.limit(a))
        w = min(math.sqrt(0.5 * authority / (m * step)), 1.2)
        w = min(w, 1 / (3 * T)) if T > 0 else w
        w *= speed_up
        out[name] = {"kp": m * w * w, "ki": m * w ** 3 / 20, "kd": max(2 * ZETA * w * m + lin[a], 0.0)}
    return out


def check_gains(g: dict) -> dict:
    out = {}
    if not isinstance(g, dict) or set(g) != set(AXES):
        raise ValueError(f"gains needs one block per axis: {', '.join(AXES)}, each with kp, ki and kd")
    for a in AXES:
        if not isinstance(g[a], dict) or set(g[a]) != {"kp", "ki", "kd"}:
            raise ValueError(f"gains: {a} needs kp, ki and kd")
        out[a] = {k: float(x) for k, x in g[a].items()}
        if not all(math.isfinite(x) and x >= 0 for x in out[a].values()):
            raise ValueError(f"gains: {a}'s kp, ki and kd must be 0 or more")
    return out


def respond(v: Vehicle, gains: dict, axis: int, hold: float = 0.0) -> dict:
    """The closed loop asked for one move, the other axes told to stay put. hold: the constant vertical force (N, + down)."""
    core, goal = v.core(), np.zeros(4)
    goal[axis] = STEP[axis]
    integral, n = np.zeros(4), int(SECONDS / DT)
    err = np.empty((n, 4))
    diverged = False
    lim = np.array([min(abs(x) for x in v.limit(a)) for a in DOF])
    for k in range(n):
        R = np.array(core.R)
        e = np.empty(4)
        e[:3] = R.T @ (goal[:3] - np.array(core.pos))
        yaw = math.atan2(R[1, 0], R[0, 0])
        e[3] = math.atan2(math.sin(goal[3] - yaw), math.cos(goal[3] - yaw))
        err[k, :3] = goal[:3] - np.array(core.pos)
        err[k, 3] = e[3]
        nu = np.array(core.nu)[list(DOF)]
        kp, ki, kd = (np.array([gains[a][g] for a in AXES]) for g in ("kp", "ki", "kd"))
        u = kp * e + ki * integral - kd * nu
        u[2] += hold
        ok = np.abs(u) < lim                                       # stop integrating on an axis that's out of thrust
        integral += np.where(ok | (np.sign(e) != np.sign(u)), e * DT, 0.0)
        tau = np.zeros(6)
        tau[list(DOF)] = np.clip(u, -lim, lim)
        try:
            core.step(v.deliver(tau))
        except FloatingPointError:
            diverged = True
        if diverged or not np.all(np.isfinite(err[k])) or np.abs(err[k]).max() > 50:
            diverged = True
            err[k:] = 50.0
            break
    s, t = STEP[axis], np.arange(n) * DT
    own = err[:, axis] / s
    drift = np.abs(np.delete(err, axis, 1) / np.delete(np.array(STEP), axis)).max(1)      # what the other axes do meanwhile
    out = np.where(np.abs(own) > 0.05)[0]
    return {"cost": float(np.sum(t * (np.abs(own) + drift)) * DT), "overshoot": float(max(0.0, -own.min())),
            "settle_s": float(t[out[-1]] + DT) if len(out) else 0.0, "final_error": float(np.abs(own[-20:]).mean()),
            "drift": float(drift.max()), "settled": bool(not diverged and np.abs(own[-20:]).max() < 0.05), "diverged": diverged}


def _score(x: dict) -> float:
    """The error-time cost, with overshoot past MAX_OVERSHOOT made expensive."""
    return x["cost"] * (1 + 20 * max(0.0, x["overshoot"] - MAX_OVERSHOOT)) + (0.0 if x["settled"] else 1e3)


def tune(loaded: list, present: dict, hold: float = 0.0) -> tuple:
    """(gains, notes) for loaded[0], judged on every vehicle in `loaded` (the rest are the same payload described wrong)."""
    def cost(g, i):
        return [_score(respond(v, g, i, hold)) for v in loaded]
    best, notes = copy.deepcopy(present), {}
    for i, a in enumerate(AXES):
        base = cost(best, i)
        options = []
        for speed_up in (0.7, 1.0, 1.4):
            for damp in (0.8, 1.1, 1.5):
                for integ in (0.3, 1.0):
                    g = copy.deepcopy(best)
                    p = placed_gains(loaded[0], speed_up)[a]
                    g[a] = {"kp": p["kp"], "ki": p["ki"] * integ, "kd": p["kd"] * damp}
                    options.append((cost({**g}, i)[0], g[a]))
        options.sort(key=lambda x: x[0])
        notes[a] = "kept: nothing tried did better"
        for c, g in options[:5]:
            trial = {**copy.deepcopy(best), a: g}
            new = cost(trial, i)
            if not all(n <= (1 - MIN_GAIN) * b for n, b in zip(new, base)):
                continue
            if any(respond(v, trial, i, hold)["overshoot"] > MAX_OVERSHOOT + 0.01 for v in loaded):
                continue
            others = all(_score(respond(loaded[0], trial, j, hold)) <= 1.05 * _score(respond(loaded[0], best, j, hold))
                         for j in range(4) if j != i)
            if all(n <= (1 - MIN_GAIN) * b for n, b in zip(new, base)) and others:
                best, notes[a] = trial, f"changed: error-time cost {base[0]:.1f} -> {new[0]:.1f}"
                break
    return best, notes


def multipliers(bare: Vehicle, loaded: Vehicle) -> dict:
    """For a controller Strathe can't run (an autopilot's own gains): scale each axis's by this to keep the same response.
    The loop gain goes as authority / mass, for gains that ask for a share of full thrust (ArduSub's do)."""
    A, B = mass_matrix(bare.params, bare.constants), mass_matrix(loaded.params, loaded.constants)
    cap = lambda v, a: min(abs(x) for x in v.limit(a))
    return {n: float(B[a, a] / A[a, a] * cap(bare, a) / cap(loaded, a)) for n, a in zip(AXES, DOF)}


def study(bare: Vehicle, loaded: Vehicle, wrong: list, gains: Optional[dict] = None) -> dict:
    """Everything `strathe payload` reports. wrong: the loaded vehicle with its payload described WRONG either way."""
    h0, h1 = bare.params.net_buoyancy_z, loaded.params.net_buoyancy_z
    # a calibration without a thruster lag answers commands at once: gains tuned on it would be too hot for real thrusters
    lagged = not bare.params.thruster_time_constant_s > 0
    if lagged:
        slow = lambda v: dataclasses.replace(v, params=dataclasses.replace(v.params, thruster_time_constant_s=ASSUMED_LAG_S))
        bare, loaded, wrong = slow(bare), slow(loaded), [slow(v) for v in wrong]
    present = check_gains(gains) if gains else tune([bare], placed_gains(bare), h0)[0]
    before, after = effects(bare), effects(loaded)
    problems = []
    if after["hold_depth_share"] >= 1.0:
        problems.append("it can't hold depth: the payload needs more vertical thrust than the thrusters have. Add buoyancy.")
    elif after["hold_depth_share"] > 0.5:
        problems.append(f"holding depth takes {after['hold_depth_share']:.0%} of the vertical thrust, leaving little to move or "
                        f"correct with. Add {abs(loaded.params.net_buoyancy_z):.0f} N of {'flotation' if loaded.params.net_buoyancy_z < 0 else 'ballast'}.")
    for k, what in (("heel_at_rest_deg", "heels"), ("trim_at_rest_deg", "trims")):
        if abs(after[k]) > 15 and abs(after[k]) > abs(before[k]) + 5:
            problems.append(f"it {what} {after[k]:+.0f} deg at rest. Balance it with a float or weight on the other side.")
    now_bare = {a: respond(bare, present, i, h0) for i, a in enumerate(AXES)}
    now = {a: respond(loaded, present, i, h0) for i, a in enumerate(AXES)}
    new, notes = tune([loaded, *wrong], present, h1)
    then = {a: respond(loaded, new, i, h1) for i, a in enumerate(AXES)}
    for a in AXES:
        if not then[a]["settled"]:
            problems.append(f"with the best gains found, the {a} move still doesn't settle within {SECONDS:.0f} s in the simulator. "
                            f"Don't fly a position hold on these gains.")
    return {"before": before, "after": after, "problems": problems, "present_gains": present, "given": gains is not None,
            "gains": new, "hold_n": [h0, h1], "notes": notes, "bare_response": now_bare, "present_response": now, "new_response": then,
            "assumed_lag": lagged, "multipliers": multipliers(bare, loaded)}


ROWS = (("mass_kg", "Mass, kg", "{:.2f}"), ("net_buoyancy_n", "Net buoyancy, N (+ floats)", "{:+.1f}"),
        ("heel_at_rest_deg", "Heel at rest, deg (+ right side down)", "{:+.1f}"),
        ("trim_at_rest_deg", "Trim at rest, deg (+ nose up)", "{:+.1f}"),
        ("hold_depth_share", "Vertical thrust used to hold depth", "{:.0%}"),
        ("top_speed_forward_mps", "Top speed forward, m/s", "{:.2f}"), ("top_speed_sideways_mps", "Top speed sideways, m/s", "{:.2f}"),
        ("top_speed_up_mps", "Top speed up, m/s", "{:.2f}"), ("top_speed_down_mps", "Top speed down, m/s", "{:.2f}"),
        ("time_to_speed_forward_s", "Time to 63% of speed at half thrust, s", "{:.2f}"),
        ("turning_accel_dps2", "Turning acceleration at full thrust, deg/s^2", "{:.0f}"),
        ("roll_period_s", "Roll period, s", "{:.2f}"), ("pitch_period_s", "Pitch period, s", "{:.2f}"),
        ("pitch_driving_deg", "Pitch change driving at half thrust, deg", "{:+.1f}"),
        ("roll_driving_deg", "Roll change driving at half thrust, deg", "{:+.1f}"))


def report(r: dict, notes: str, thrusters: bool) -> str:
    L = ["# What the payload changes\n"]
    if r["problems"]:
        L += ["**Fix before you fly:**\n"] + [f"- {p}" for p in r["problems"]] + [""]
    L += [notes + "\n", "## Before and after\n", "| | Without | With |", "|---|---|---|"]
    L += [f"| {t} | {f.format(r['before'][k])} | {f.format(r['after'][k])} |" for k, t, f in ROWS]
    if not thrusters:
        L.append("\nNo thrusters given (`--thrusters`): speeds and holding share assume 30 N on every axis, not your vehicle's.")
    L += ["\n## Controller\n", "Position and heading hold: 1 m ahead, 1 m sideways, 0.5 m down, 30 degrees of heading, each from rest, "
          "with the other axes told to stay put. " + ("\"Now\" is the gains you gave." if r["given"] else
          "You gave no gains (`--gains`), so \"now\" is gains tuned here for the vehicle without the payload."), "",
          f"Hold force (constant, vertical, + down): **{r['hold_n'][0]:+.1f} N now, {r['hold_n'][1]:+.1f} N new.** Change this first: "
          "it carries the payload's weight, so the gains don't have to.", "",
          "| Axis | Without payload, now | With payload, now | With payload, new | Gains |", "|---|---|---|---|---|"]
    say = lambda x: ("unstable" if x["diverged"] else f"{x['settle_s']:.1f} s, {x['overshoot']:.0%} over" if x["settled"] else
                     f"doesn't settle (off by {x['final_error']:.0%})")
    L += [f"| {a} | {say(r['bare_response'][a])} | {say(r['present_response'][a])} | {say(r['new_response'][a])} | {r['notes'][a]} |" for a in AXES]
    L += ["", "| Axis | kp now | kp new | ki now | ki new | kd now | kd new |", "|---|---|---|---|---|---|---|"]
    L += [f"| {a} | " + " | ".join(f"{r[w][a][k]:.2f}" for k in ("kp", "ki", "kd") for w in ("present_gains", "gains")) + " |" for a in AXES]
    L += ["\nForces in N and N·m, errors in m and rad, body axes: `kp * error + ki * integral - kd * velocity + hold`. New gains are kept only where "
          f"they cut the error-time cost by {MIN_GAIN:.0%} on the payload as described and with its weight and drag {WRONG:.0%} off both ways, with no more than {MAX_OVERSHOOT:.0%} overshoot.",
          "\n**For an autopilot's own gains** (ArduSub and others whose output is a share of full thrust), multiply by: "
          + ", ".join(f"{a} {m:.2f}" for a, m in r["multipliers"].items()) + ". That keeps the response you have now; it doesn't improve it.",
          *([f"\nThe calibration has no thruster lag, so the controller runs assume {ASSUMED_LAG_S} s. Measure yours "
             "(`thruster_dynamics` in the vehicle description) before trusting the gains."] if r["assumed_lag"] else []),
          "\nAll simulated from the calibration. None of it has been flown with a payload on a real vehicle: start with lower gains, "
          "tethered, with a hand on the disarm switch."]
    return "\n".join(L) + "\n"
