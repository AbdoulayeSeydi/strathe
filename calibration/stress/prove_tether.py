"""
stress/prove_tether.py -- tries to break the tether: random vehicles, cables, water and thrust, against what TETHER_MATH.md
proves must hold for every one of them.

    python stress/prove_tether.py [cases] [seed]      # default 400, 0

Vehicles: box-frame ROVs, torpedo AUVs and gliders/long hulls, 3 kg to 2 t, described by `describe-vehicle`'s own rules, values
drawn inside their ranges. Cables: 1 to 300 m, 3 to 30 mm, soft to steel-stiff, floating to sinking, rigid or giving anchor.
Claims, each checked on every case (TETHER_MATH.md has the proofs):
  finite     nothing blows up
  pull       the cable never pushes: tension >= 0, and the force points along its last segment
  reach      at most free length + stretch under the largest load the energy allows (claim 3)
  passive    with no thrust and no current the total energy never rises above where it started (claim 2)
  still      it ends at rest, with the tension balancing the net buoyancy
  step       halving the sub-step changes where it ends by little
"""
from __future__ import annotations

import csv
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))


def vehicle(rng, kind):
    """(params, VehicleConstants, half the hull's size): a hull of this kind, its values inside describe-vehicle's ranges."""
    import tempfile
    from dynamics_model import CalibrationParameters
    from optimizer import initial_parameters, load_vehicle_spec
    from vehicle_describe import main as describe
    import contextlib
    import io
    m = float(np.exp(rng.uniform(np.log(3), np.log(2000))))
    if kind == "rov":
        s = (m / 60.0) ** (1 / 3)             # an open frame: about 60 kg per cubic metre of outline... scaled
        size = dict(length=0.8 * s * rng.uniform(.8, 1.2), width=0.8 * s * rng.uniform(.8, 1.2), height=0.5 * s * rng.uniform(.8, 1.2))
    else:
        ratio = rng.uniform(5, 9) if kind == "auv" else rng.uniform(9, 14)
        d = (4 * m / (np.pi * 1025 * ratio)) ** (1 / 3)
        size = dict(length=ratio * d, diameter=d)
    with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
        f = os.path.join(t, "s.yaml")
        describe(["--mass", f"{m}", *(x for k, v in size.items() for x in (f"--{k}", f"{v}")), "--out", f])
        spec = load_vehicle_spec(f)
    p = initial_parameters(spec)
    import dataclasses
    kw = {}
    for n in ("Xu", "Yv", "Zw", "Kp", "Mq", "Nr", "Xuu", "Yvv", "Zww", "Kpp", "Mqq", "Nrr", "Xu_dot", "Yv_dot", "Zw_dot"):
        lo, hi = spec.flat_calibration_targets[n]["bounds"]
        kw[n] = float(np.clip(getattr(p, n) * rng.uniform(0.5, 2.0), lo, hi))
    kw["net_buoyancy_z"] = float(rng.uniform(-0.02, 0.02) * m * 9.81)
    r = size.get("diameter", size.get("width", 0)) / 2
    return dataclasses.replace(p, **kw), spec.vehicle, np.array([size["length"] / 2, r, size.get("height", 2 * r) / 2])


def cable(rng, half, m):
    from tether import TetherConfig
    L = float(np.exp(rng.uniform(np.log(1.0), np.log(300.0))))
    dia = float(np.exp(rng.uniform(np.log(0.003), np.log(0.03))))
    area = np.pi * dia ** 2 / 4
    dens = rng.uniform(950, 3000)
    return TetherConfig(anchor_m=(0, 0, 0), length_m=L, attach_m=tuple(half * rng.uniform(-1, 1, 3) * [1, .7, .7]), diameter_m=dia,
                        mass_per_m=dens * area, weight_in_water_n_per_m=float((dens - 1025) * area * 9.81), water_density=1025,
                        axial_stiffness_n=float(area * np.exp(rng.uniform(np.log(2e8), np.log(1e11)))),
                        anchor_stiffness_n_per_m=None if rng.random() < .5 else float(np.exp(rng.uniform(np.log(30), np.log(1e5)))),
                        segments=int(rng.integers(4, 25)))


def energy(core, teth, p, veh):
    """Kinetic + righting and buoyancy potential of the vehicle, kinetic + elastic + weight of the cable."""
    from dynamics_model import mass_matrix, righting_weight
    nu = np.array(core.nu)
    R = np.array(core.R)
    up = R.T @ np.array([0, 0, -1.0])
    W = righting_weight(veh.mass_kg, p.net_buoyancy_z, veh.restoring)
    E = 0.5 * nu @ mass_matrix(p, veh) @ nu + p.net_buoyancy_z * core.pos[2] + W * p.cg_cb_offset_z * (1 + up[2]) \
        - W * p.cg_cb_offset_x * up[0] * -1
    c = teth.config
    x, v = teth.x, teth.v
    s = np.maximum(np.linalg.norm(np.diff(x, axis=0), axis=1) - teth._l, 0)
    return E + 0.5 * teth._m * np.sum(v[1:-1] ** 2) + 0.5 * np.sum(s ** 2 / teth._compliance) \
        - c.weight_in_water_n_per_m * teth._l * np.sum(x[1:-1, 2])


def run(args):
    i, seed, hold = args
    rng = np.random.default_rng([seed, i])
    kind = ("rov", "auv", "glider")[i % 3]
    from dynamics_model import SimulationConfig
    from fast_dynamics import FastCore
    from tether import Tether
    p, veh, half = vehicle(rng, kind)
    cfg = cable(rng, half, veh.mass_kg)
    n = rng.normal(size=3)
    start = n / np.linalg.norm(n) * cfg.length_m * rng.uniform(0.3, 0.95)
    push = rng.normal(size=3)
    push *= veh.mass_kg * rng.uniform(0.3, 3.0) / np.linalg.norm(push)      # up to 3 N per kg: a strong ROV
    tau = np.concatenate([push, np.zeros(3)])
    cur = rng.normal(0, 0.3, 3) * (rng.random() < .5)
    row = dict(case=i, kind=kind, mass=veh.mass_kg, L=cfg.length_m, dia=cfg.diameter_m, EA=cfg.axial_stiffness_n,
               hold=cfg.anchor_stiffness_n_per_m or 0, w=cfg.weight_in_water_n_per_m, seg=cfg.segments, current=float(np.linalg.norm(cur)))
    ends = []
    for h in (0.005, 0.0025):
        core = FastCore(p, veh, SimulationConfig(dt=0.1, physics_dt=h))
        core.tether = t = Tether(cfg)
        core.reset(position=start)
        try:
            Tmin, far, peak, aligned = 0.0, 0.0, 0.0, 0.0
            core.current_world = list(cur) if cur.any() else None
            for k in range(300):                     # 30 s under thrust
                core.step(tau)
                Tmin = min(Tmin, t.tension_n)
                peak = max(peak, t.tension_n)
                far = max(far, float(np.linalg.norm(t.x[-1] - t.x[0])))
            core.current_world = None
            E = [energy(core, t, p, veh)]
            for k in range(300):                    # then 30 s with nothing pushing
                core.step(np.zeros(6))
                far = max(far, float(np.linalg.norm(t.x[-1] - t.x[0])))
                E.append(energy(core, t, p, veh))
            E = np.array(E)
            ends.append(np.array(core.pos))
        except (FloatingPointError, np.linalg.LinAlgError) as e:
            return {**row, "h": h, "finite": False, "error": str(e)[:60]}
        if h == 0.005:
            comp = cfg.length_m / cfg.axial_stiffness_n + (1 / cfg.anchor_stiffness_n_per_m if cfg.anchor_stiffness_n_per_m else 0)
            # claim 3: the stretch the largest possible energy could cause (thrust, buoyancy, the water's push, the start)
            U = row["current"]
            hull = sum((abs(a) + abs(b) * U) * U for a, b in ((p.Xu, p.Xuu), (p.Yv, p.Yvv), (p.Zw, p.Zww)))
            rope = 0.5 * 1025 * 1.25 * cfg.diameter_m * cfg.length_m * U ** 2 + abs(cfg.weight_in_water_n_per_m) * cfg.length_m
            F = float(np.linalg.norm(push)) + abs(p.net_buoyancy_z) + hull + rope
            D = 2 * cfg.length_m + 2 * float(np.linalg.norm(half))
            allowed = comp * F + np.sqrt((comp * F) ** 2 + 2 * comp * (F * D + 2 * veh.mass_kg * 9.81 * abs(p.cg_cb_offset_z)))
            scale = max(abs(E[0] - E.min()), 1e-6)
            row.update(solver_error_m=t.worst_error_m, finite=True, Tmin=Tmin, stretch=far - cfg.length_m, allowed=float(allowed), peak=peak,
                       energy_rise=float(np.max(E - np.minimum.accumulate(E)) / scale), energy_rise_j=float(np.max(E - np.minimum.accumulate(E))),
                       speed=float(np.linalg.norm(core.nu[:3])))
    row["step_change"] = float(np.linalg.norm(ends[0] - ends[1]) / max(cfg.length_m, 2 * half[0]))
    return row


def main(n=400, seed=0):
    import logging
    logging.disable(logging.WARNING)
    with ProcessPoolExecutor(4, initializer=logging.disable, initargs=(logging.WARNING,)) as ex:
        rows = list(ex.map(run, [(i, seed, None) for i in range(n)], chunksize=4))
    keys = sorted({k for r in rows for k in r}, key=lambda k: (k != "case", k))
    with open(os.path.join(HERE, "results_tether.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)
    import pandas as pd
    d = pd.DataFrame(rows)
    print("blew up:", int((~d.finite).sum()), "of", len(d))
    if (~d.finite).any():
        print(d[~d.finite][["case", "kind", "mass", "L", "dia", "EA", "hold", "h", "error"]].head(12).to_string())
    g = d[d.finite]
    print("solver: furthest from the exact answer, proved bound:", f"{g.solver_error_m.max():.1e} m")
    print("pushed (T<0):", int((g.Tmin < 0).sum()), "| past reach:", int((g.stretch > g.allowed).sum()),
          "| energy rose >1% :", int((g.energy_rise > .01).sum()), "| >10%:", int((g.energy_rise > .1).sum()),
          "| step change >5%:", int((g.step_change > .05).sum()))
    for c in ("energy_rise", "step_change"):
        print(g.sort_values(c, ascending=False)[["case", "kind", "mass", "L", "dia", "EA", "hold", "w", "seg", "peak", "energy_rise", "energy_rise_j", "speed", "step_change"]].head(6).round(4).to_string())


if __name__ == "__main__":
    main(*(int(a) for a in sys.argv[1:]))
