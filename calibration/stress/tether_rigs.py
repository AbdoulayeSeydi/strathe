"""
stress/tether_rigs.py -- tether: cable with nothing known about the cable, on rigs it was not developed on.

    python stress/tether_rigs.py read <out> [N] [seed]   # N random rigs: how well the length, give and pull are read
    python stress/tether_rigs.py make <out>               # logs of three vehicles for `strathe calibrate`
    python stress/tether_rigs.py score <out>

The cable here is not Strathe's. It's MuJoCo's: a chain of rigid links on ball joints that resist bending, in MuJoCo's own
water (its density and viscosity drag), held by a spring. The vehicle is a MuJoCo rigid body too. And the log has the
errors a lab's has: thrust that is off by a scale, a late position clock, a misplaced anchor and attachment point, noise,
a vehicle that isn't neutral, a steady current. TETHER_PROTOCOL.md fixed the ranges and the pass marks before the first run.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
sys.path.insert(0, CAL)
WAYS = ("none", "positions", "positions_cut")


def rig(rng) -> dict:
    """One random vehicle, cable, hold and set of logging errors."""
    m = float(np.exp(rng.uniform(np.log(8), np.log(300))))
    push = m * rng.uniform(1.5, 4.5)                                     # N of thrust
    speed = rng.uniform(0.5, 1.2)                                        # m/s at full thrust
    share = rng.uniform(0.2, 0.8)                                        # of the drag there that's linear
    size = 0.45 * (m / 11.5) ** (1 / 3)
    L = float(rng.uniform(3, 12))
    return dict(mass=m, added=m * rng.uniform(0.3, 1.2), push=push, size=size,
                lin=(push * share / speed * np.array([1, 1.4, 1.6])).tolist(),
                quad=(push * (1 - share) / speed ** 2 * np.array([1, 1.4, 1.6])).tolist(),
                inertia=(m * size ** 2 * np.array([0.12, 0.15, 0.17]) * rng.uniform(0.8, 2.0)).tolist(),
                righting=m * 9.81 * 0.02, length=L, hold=float(push / rng.uniform(0.15, 0.6)),   # gives 15-60 cm at full thrust
                diameter=float(rng.uniform(0.004, 0.012)), bend=float(np.exp(rng.uniform(np.log(1e-3), np.log(0.3)))),
                attach=[-size * rng.uniform(0.3, 0.5), 0.0, size * rng.uniform(-0.2, 0.2)], anchor=[0.0, 0.0, -rng.uniform(0.5, 4.0)],
                err=dict(thrust=float(rng.normal(1, 0.08)), delay=float(rng.uniform(0, 0.15)), anchor=rng.normal(0, 0.05, 3).tolist(),
                         attach=rng.normal(0, 0.03, 3).tolist(), position=float(rng.uniform(0.005, 0.03)),
                         buoyancy=float(rng.normal(0, 0.005) * m * 9.81), current=(rng.normal(0, 0.03, 3) * [1, 1, 0]).tolist()))


def model(c: dict, tethered: bool, step: float = 0.002):
    import mujoco
    n = int(np.clip(round(c["length"] / 0.4), 8, 16))
    a, l, dia = np.array(c["anchor"]), c["length"] / n, c["diameter"]
    links, close = "", ""
    for i in range(n):
        links += f'<body name="l{i}" pos="{0 if i == 0 else l} 0 0"><joint type="ball" stiffness="{c["bend"] / l:.6g}" ' \
                 f'damping="{0.002 * (1 + c["bend"] / l):.6g}"/><geom type="capsule" fromto="0 0 0 {l} 0 0" size="{dia / 2}" density="2000"/>'
        close += "</body>"
    cable = f'<body name="hold" pos="{a[0]} {a[1]} {a[2]}">' + "".join(
        f'<joint type="slide" axis="{ax}" stiffness="{c["hold"]}" damping="{c["hold"] * 0.02}"/>' for ax in ("1 0 0", "0 1 0", "0 0 1")) \
        + f'<geom type="sphere" size="0.01" mass="0.2"/>{links}{close}</body>' if tethered else ""
    tie = f'<equality><connect body1="l{n - 1}" body2="rov" anchor="{l} 0 0" solref="0.02 1"/></equality>' if tethered else ""
    M, I, at = c["mass"] + c["added"], c["inertia"], c["attach"]
    start = a + np.array([0.6 * c["length"], 0, 0])
    xml = f'''<mujoco><option timestep="{step}" jacobian="sparse" gravity="0 0 0" density="1000" viscosity="0.001" integrator="implicitfast">
      <flag contact="disable"/></option><worldbody><body name="rov" pos="{start[0]} {start[1]} {start[2]}"><freejoint/>
      <inertial pos="0 0 0" mass="{M}" diaginertia="{I[0]} {I[1]} {I[2]}"/>
      <geom type="sphere" size="0.01" mass="0" fluidshape="ellipsoid" fluidcoef="0 0 0 0 0"/></body>{cable}</worldbody>{tie}</mujoco>'''
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    rov = m.body("rov").id
    # density 2000: the cable's own mass and the water it carries along (gravity is off, so neither weighs anything)
    if tethered:   # lay the chain out slack, ending at the vehicle: let it be pulled there gently before the log starts
        m.eq_data[0][3:6] = at
        m.eq_solref[0] = [0.5, 1]
        for _ in range(int(6 / step)):
            mujoco.mj_step(m, d)
            d.qvel[:6] = 0
            d.qpos[:3] = start
            d.qpos[3:7] = [1, 0, 0, 0]
        m.eq_solref[0] = [0.02, 1]
        for _ in range(int(2 / step)):
            mujoco.mj_step(m, d)
            d.qvel[:6] = 0
            d.qpos[:3] = start
            d.qpos[3:7] = [1, 0, 0, 0]
        d.time = 0
    return m, d, rov


def fly(c: dict, seed: int, tethered: bool = True, seconds: float = 300.0) -> pd.DataFrame:
    """A recording at 2 ms steps, or at 1 ms if that blows up (the two agree to within 1% where both run)."""
    try:
        return _fly(c, seed, tethered, seconds, 0.002)
    except FloatingPointError:
        return _fly(c, seed, tethered, seconds, 0.001)


def _fly(c: dict, seed: int, tethered: bool, seconds: float, step: float) -> pd.DataFrame:
    """A pilot sending it about, often further than the cable goes. The log, with the lab's errors, and the true pull."""
    import mujoco
    m, d, rov = model(c, tethered, step)
    rng, e = np.random.default_rng(seed), c["err"]
    lin, quad, I = np.array(c["lin"]), np.array(c["quad"]), np.array(c["inertia"])
    a, cur, push, M = np.array(c["anchor"]), np.array(e["current"]), c["push"], c["mass"] + c["added"]
    dampr = 3.0 * I
    leg = int(10 * (4.0 + 2.5 * c["length"]))          # samples per leg: long enough to reach the cable's end
    rows, goal, per = [], np.zeros(3), int(round(0.1 / step))
    pull = np.zeros(3)
    for k in range(int(seconds / m.opt.timestep)):
        R = d.xmat[rov].reshape(3, 3)
        if k % per == 0:
            if (k // per) % leg == 0:
                ang, far = rng.uniform(0, 2 * np.pi), c["length"] * rng.uniform(0.7, 2.2)
                goal = a + np.array([far * np.cos(ang), far * np.sin(ang), rng.uniform(0.2, 1.0) * min(4.0, c["length"] / 2)])
                level = rng.uniform(0.4, 1.0) * push
            x, v, w = d.qpos[:3].copy(), R.T @ d.qvel[:3], d.qvel[3:6].copy()
            F = np.clip(push * (0.6 * (R.T @ (goal - x)) - 0.6 * v), -level, level)
            b = R.T @ (goal - x)
            T = np.array([0, 0, np.clip(6 * I[2] * np.arctan2(b[1], b[0]) - 3 * I[2] * w[2], -8 * I[2], 8 * I[2])])
            q = d.qpos[3:7]
            rows.append([k * m.opt.timestep, *x, *v, *w, q[1], q[2], q[3], q[0], *F, *T, *pull])
        vw = R.T @ (d.qvel[:3] - cur)
        drag = -(lin + quad * np.abs(vw)) * vw
        up = R.T @ np.array([0, 0, -1.0])
        torque = T - dampr * d.qvel[3:6] + c["righting"] * np.cross([0, 0, -1.0], up)
        d.xfrc_applied[rov, :3] = R @ (F + drag) + [0, 0, e["buoyancy"]]
        d.xfrc_applied[rov, 3:] = R @ torque
        mujoco.mj_step(m, d)
        # what the cable did to the vehicle: the rest of Newton's second law (so nothing, with no cable)
        pull = (1 - 10 * step) * pull + 10 * step * (M * d.qacc[:3] - d.xfrc_applied[rov, :3])
        if not np.isfinite(d.qpos).all() or any(x.number for x in d.warning):   # MuJoCo resets itself after blowing up
            raise FloatingPointError("the simulator blew up")
    z = np.array(rows)
    t = z[:, 0]
    n = lambda s, k: rng.normal(0, s, (len(t), k))  # noqa: E731
    late = np.stack([np.interp(t - e["delay"], t, z[:, j]) for j in range(1, 4)], 1)
    cols = ["t", "x", "y", "z", "u", "v", "w", "p", "q", "r", "qx", "qy", "qz", "qw", "Fx", "Fy", "Fz", "Tx", "Ty", "Tz", "px", "py", "pz"]
    out = pd.DataFrame(np.column_stack([t, late + n(e["position"], 3), z[:, 4:7] + n(0.01, 3), z[:, 7:10] + n(0.005, 3), z[:, 10:14],
                                        z[:, 14:20] * e["thrust"], z[:, 20:23]]), columns=cols)
    return out


def read_one(args) -> dict:
    from scipy.spatial.transform import Rotation
    import tether as tm
    i, seed = args
    rng = np.random.default_rng([seed, i])
    c = rig(rng)
    row = dict(rig=i, mass=c["mass"], length=c["length"], hold=c["hold"], push=c["push"], bend=c["bend"], thrust_scale=c["err"]["thrust"],
               delay=c["err"]["delay"], position_noise=c["err"]["position"])
    try:
        d = fly(c, 1000 * seed + i)
    except FloatingPointError as e:
        return {**row, "status": f"simulator: {e}"}
    R = Rotation.from_quat(d[["qx", "qy", "qz", "qw"]].to_numpy()).as_matrix()
    a = np.array(c["anchor"]) + c["err"]["anchor"]
    end = d[["x", "y", "z"]].to_numpy() + R @ (np.array(c["attach"]) + c["err"]["attach"])
    true = np.linalg.norm(d[["px", "py", "pz"]].to_numpy(), axis=1)
    row.update(true_mean_pull=true.mean(), true_share_taut=float((true > 0.1 * c["push"]).mean()),
               ran_out_s=float(0.1 * (np.linalg.norm(end - a, axis=1) > c["length"] + 0.1).sum()))
    try:
        got = tm.read_cable(d.t.to_numpy(), end, a, np.einsum("nij,nj->ni", R, d[["Fx", "Fy", "Fz"]].to_numpy()))
    except ValueError as e:
        return {**row, "status": f"refused: {e}"}
    hold = got["anchor_stiffness_n_per_m"]
    F = tm.pull_along_track(tm.TetherConfig(anchor_m=tuple(a), length_m=got["length_m"], segments=8,
                                            anchor_stiffness_n_per_m=hold if np.isfinite(hold) else None), d.t.to_numpy(), end)
    size = np.linalg.norm(F, axis=1)
    k = c["err"]["thrust"]                     # the pull in the log's own (mis-scaled) newtons: what the calibration needs
    lim = 0.1 * c["push"]
    return {**row, "status": "read", "length_error": got["length_m"] - c["length"], "hold_ratio": hold / (k * c["hold"]),
            "pull_ratio": size.mean() / true.mean(), "pull_ratio_log_units": size.mean() / (k * true.mean()),
            "r2": 1 - ((size - k * true) ** 2).sum() / ((k * true - k * true.mean()) ** 2).sum(),
            "taut_right": float(((size > lim) == (k * true > lim)).mean())}


def read(out: str, n: int = 100, seed: int = 2027) -> None:
    from concurrent.futures import ProcessPoolExecutor
    os.makedirs(out, exist_ok=True)
    with ProcessPoolExecutor(3) as ex:
        rows = list(ex.map(read_one, [(i, seed) for i in range(n)]))
    d = pd.DataFrame(rows)
    d.to_csv(os.path.join(out, f"rigs_{seed}.csv"), index=False)
    print(d.status.str[:60].value_counts().to_string())
    g = d[d.status == "read"]
    for c in ("length_error", "hold_ratio", "pull_ratio", "pull_ratio_log_units", "r2", "taut_right"):
        print(f"{c:22s} median {g[c].median():.3f}, 10th to 90th percentile {g[c].quantile(.1):.3f} to {g[c].quantile(.9):.3f}, "
              f"worst {g[c].min():.3f} / {g[c].max():.3f}")
    print(f"pull within 25% (log units): {((g.pull_ratio_log_units - 1).abs() < .25).sum()} of {len(d)}")


VEHICLES = {"small": 12.0, "mid": 45.0, "large": 180.0}


def make(out: str) -> None:
    """Logs of three vehicles (9 tethered, 4 free recordings each) and their ingest specs."""
    from vehicle_describe import main as describe
    for j, (name, mass) in enumerate(VEHICLES.items()):
        c = rig(np.random.default_rng([78, j]))
        f = mass / c["mass"]
        for k in ("mass", "added", "push", "hold", "righting"):
            c[k] *= f
        for k in ("lin", "quad"):
            c[k] = [x * f for x in c[k]]
        s = f ** (1 / 3)
        c["inertia"], c["attach"], c["size"] = [x * f * s * s for x in c["inertia"]], [x * s for x in c["attach"]], c["size"] * s
        c["err"]["buoyancy"] *= f
        d = os.path.join(out, name)
        os.makedirs(os.path.join(d, "logs"), exist_ok=True)
        json.dump(c, open(os.path.join(d, "truth.json"), "w"), indent=1)
        z = c["size"]
        describe(["--mass", str(mass), "--length", str(z), "--width", str(z), "--height", str(0.6 * z), "--out",
                  os.path.join(d, "vehicle_spec.yaml")])
        for i in range(13):
            t = i < 9
            day = "2025-03-01_tethered" if t else "2025-03-02_free"
            fly(c, 700 + 20 * j + i, tethered=t, seconds=150).drop(columns=["px", "py", "pz"]).to_csv(
                os.path.join(d, "logs", f"{day}_{i:02d}.csv"), index=False)
        tie = {"files": "_tethered_", "position": {k: k for k in "xyz"}, "cable": {"length_m": "from_positions"},
               "anchor_m": (np.array(c["anchor"]) + c["err"]["anchor"]).tolist(),
               "attach_m": (np.array(c["attach"]) + c["err"]["attach"]).tolist()}
        cut = {**tie, "drop_above_n": round(0.1 * c["push"], 2)}
        for way, block in zip(WAYS, (None, tie, cut)):
            s = {"vehicle": f"{name}_{way}", "source": {"files": "logs/*.csv"}, "time": {"column": "t", "unit": "s"},
                 "resample_hz": 10, "session_date": {"from": "filename", "pattern": "(\\d{4}-\\d{2}-\\d{2})", "format": "%Y-%m-%d"},
                 "body_velocity": {"columns": {k: k for k in "uvwpqr"}},
                 "orientation": {"quaternion": {"x": "qx", "y": "qy", "z": "qz", "w": "qw"}},
                 "wrench": {"columns": {k: k for k in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")}}}
            if block:
                s["tether"] = block
            yaml.safe_dump(s, open(os.path.join(d, f"ingest_{way}.yaml"), "w"), sort_keys=False)


def score(out: str) -> None:
    print("| vehicle | tether | skill on free runs: surge | sway | heave | yaw | drag at 0.4 m/s against the truth: surge | sway | heave |")
    print("|---" * 9 + "|")
    for name in VEHICLES:
        c = json.load(open(os.path.join(out, name, "truth.json")))
        for way in WAYS:
            d = os.path.join(out, name, f"fit_{way}")
            if not os.path.exists(os.path.join(d, "metrics.json")):
                print(f"| {name} | {way} | not finished |")
                continue
            sk = json.load(open(os.path.join(d, "metrics.json")))["skill_vs_zero"]["calibrated_heldout_full_replay"]
            p = yaml.safe_load(open(os.path.join(d, "calibrated_parameters.yaml")))["parameters"]
            v, e = 0.4, []
            for i, (a, b) in enumerate((("Xu", "Xuu"), ("Yv", "Yvv"), ("Zw", "Zww"))):
                true = c["err"]["thrust"] * (c["lin"][i] + c["quad"][i] * v) * v     # in the log's own newtons
                e.append(-(p[a] + p[b] * v) * v / true - 1)
            print(f"| {name} | {way} | " + " | ".join(f"{sk[k]:+.3f}" for k in (0, 1, 2, 5)) + " | " + " | ".join(f"{x:+.0%}" for x in e) + " |")


# ---- one give for the rig, and whether the tethered recordings help (TETHER_PROTOCOL.md, E and F) ----

def _scaled(seed: list, mass: float) -> dict:
    """A random rig on a vehicle of this mass, everything scaled with it."""
    c = rig(np.random.default_rng(seed))
    f = mass / c["mass"]
    s = f ** (1 / 3)
    for k in ("mass", "added", "push", "hold", "righting"):
        c[k] *= f
    for k in ("lin", "quad"):
        c[k] = [x * f for x in c[k]]
    c["inertia"], c["attach"], c["size"] = [x * f * s * s for x in c["inertia"]], [x * s for x in c["attach"]], c["size"] * s
    c["err"]["buoyancy"] *= f
    return c


def _share_one(args) -> list:
    """One rig, 6 tethered recordings and 2 free: each read alone, then with the give they share."""
    from scipy.spatial.transform import Rotation
    import tether as tm
    i, seed = args
    c = rig(np.random.default_rng([seed, i]))
    a, logs = np.array(c["anchor"]) + c["err"]["anchor"], []
    for j in range(8):
        try:
            d = fly(c, 100000 * seed + 100 * i + j, tethered=j < 6, seconds=150)
        except FloatingPointError:
            continue
        R = Rotation.from_quat(d[["qx", "qy", "qz", "qw"]].to_numpy()).as_matrix()
        end = d[["x", "y", "z"]].to_numpy() + R @ (np.array(c["attach"]) + c["err"]["attach"])
        out_s = 0.1 * float((np.linalg.norm(end - a, axis=1) > c["length"] + 0.1).sum())
        true = c["err"]["thrust"] * np.linalg.norm(d[["px", "py", "pz"]].to_numpy(), axis=1).mean()
        logs.append((j, d.t.to_numpy(), end, np.einsum("nij,nj->ni", R, d[["Fx", "Fy", "Fz"]].to_numpy()), out_s, true))

    def get(t, end, F, hold):
        try:
            return tm.read_cable(t, end, a, F, hold_n_per_m=hold, shared=hold is not None)
        except ValueError:
            return None
    alone = {j: get(t, e, F, None) for j, t, e, F, _, _ in logs}
    gives = [g["anchor_stiffness_n_per_m"] for j, g in alone.items() if g and j < 6]
    give = float(np.median(gives)) if gives and np.isfinite(np.median(gives)) else None
    rows = []
    for j, t, e, F, out_s, true in logs:
        row = dict(rig=i, recording=j, tethered=j < 6, length=c["length"], ran_out_s=out_s, true_mean_pull=true,
                   hold=c["hold"] * c["err"]["thrust"], shared_hold=give)
        for way, g in (("alone", alone[j]), ("shared", get(t, e, F, give) if give else None)):
            row[f"{way}_read"] = g is not None
            if g and j < 6:
                k = g["anchor_stiffness_n_per_m"]
                P = tm.pull_along_track(tm.TetherConfig(anchor_m=tuple(a), length_m=g["length_m"], segments=8,
                                                        anchor_stiffness_n_per_m=k if np.isfinite(k) else None), t, e)
                row[f"{way}_length_error"] = g["length_m"] - c["length"]
                row[f"{way}_pull_ratio"] = np.linalg.norm(P, axis=1).mean() / true
        rows.append(row)
    return rows


def share(out: str, n: int = 15, seed: int = 3001) -> None:
    from concurrent.futures import ProcessPoolExecutor
    os.makedirs(out, exist_ok=True)
    with ProcessPoolExecutor(3) as ex:
        d = pd.DataFrame([r for rows in ex.map(_share_one, [(i, seed) for i in range(n)]) for r in rows])
    d.to_csv(os.path.join(out, f"share_{seed}.csv"), index=False)
    share_score(os.path.join(out, f"share_{seed}.csv"))


def share_score(path: str) -> None:
    d = pd.read_csv(path)
    t = d[d.tethered & (d.ran_out_s >= 10)]
    print(f"{len(d)} recordings, {len(t)} tethered ones that ran the cable out for 10 s or more")
    for w in ("alone", "shared"):
        e, q = t[f"{w}_length_error"].abs(), (t[f"{w}_pull_ratio"] - 1).abs()
        print(f"{w:7s} read {t[f'{w}_read'].sum()} of {len(t)}; length error: median {e.median():.3f} m, 90th percentile "
              f"{e.quantile(.9):.3f}; pull error: median {q.median():.3f}, within 25% {(q < .25).sum()} of {len(t)}")
    f = d[~d.tethered]
    print(f"with no cable, refused: alone {(~f.alone_read).sum()}, shared {(~f.shared_read).sum()} of {len(f)}")


CASES = {"small": 14.0, "mid": 60.0, "large": 140.0}


SCARCE = {"light": 20.0, "medium": 80.0, "heavy": 200.0}


def check_make(out: str, cases: dict = CASES, seed: int = 79, n_free: int = 4, free_s: float = 120.0, off_m: float = 1.0) -> None:
    """Three new vehicles, 6 tethered, 4 free to train on, 4 free held out. Each with the anchor where the lab would have
    surveyed it (good) and 1 m off (bad), so the tethered recordings should help in some and hurt in others.
    (Test I: other vehicles, and only n_free short free recordings to train on, as when a lab flew mostly on the cable.)"""
    from vehicle_describe import main as describe
    for j, (name, mass) in enumerate(cases.items()):
        c = _scaled([seed, j], mass)
        d = os.path.join(out, name)
        os.makedirs(os.path.join(d, "logs"), exist_ok=True)
        json.dump(c, open(os.path.join(d, "truth.json"), "w"), indent=1)
        z = c["size"]
        describe(["--mass", str(mass), "--length", str(z), "--width", str(z), "--height", str(0.6 * z), "--out",
                  os.path.join(d, "vehicle_spec.yaml")])
        for i in range(10 + n_free):
            t, held = i < 6, i >= 6 + n_free
            tag = "2025-03-01_tethered" if t else "2025-03-02_free" if held else "2025-03-01_free"
            fly(c, 900 + 20 * j + i, tethered=t, seconds=free_s if not (t or held) else 120).drop(
                columns=["px", "py", "pz"]).to_csv(os.path.join(d, "logs", f"{tag}_{i:02d}.csv"), index=False)
        for case, off in (("good", [0, 0, 0]), ("bad", [off_m, 0, 0])):
            s = {"vehicle": f"{name}_{case}", "source": {"files": "logs/*.csv"}, "time": {"column": "t", "unit": "s"},
                 "resample_hz": 10, "session_date": {"from": "filename", "pattern": "(\\d{4}-\\d{2}-\\d{2})", "format": "%Y-%m-%d"},
                 "body_velocity": {"columns": {k: k for k in "uvwpqr"}},
                 "orientation": {"quaternion": {"x": "qx", "y": "qy", "z": "qz", "w": "qw"}},
                 "wrench": {"columns": {k: k for k in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")}},
                 "tether": {"files": "_tethered_", "position": {k: k for k in "xyz"},
                            "cable": {"length_m": "from_positions", "anchor_stiffness_n_per_m": "shared"},
                            "unreadable": "leave_out",     # a wrong anchor can hide a recording's taut stretches
                            "anchor_m": (np.array(c["anchor"]) + c["err"]["anchor"] + off).tolist(),
                            "attach_m": (np.array(c["attach"]) + c["err"]["attach"]).tolist()}}
            yaml.safe_dump(s, open(os.path.join(d, f"ingest_{case}.yaml"), "w"), sort_keys=False)


def check_score(out: str, cases: dict = CASES) -> None:
    """<out>/<vehicle>/<case>/{checked,all,free}: the calibration --check-tethered gave, and both it chose between."""
    import tether_check as tc
    print("| vehicle | case | chose | average skill on the held-out runs: chosen | with the tethered | free alone | lost by the choice |")
    print("|---" * 7 + "|")
    for name in cases:
        for case in ("good", "bad"):
            d, sk = os.path.join(out, name, case), {}
            for w in ("checked", "all", "free"):
                p = os.path.join(d, w, "metrics.json")
                sk[w] = tc.score(json.load(open(p))) if os.path.exists(p) else float("nan")
            rec = os.path.join(d, "checked", tc.RECORD)
            chose = json.load(open(rec))["chosen"] if os.path.exists(rec) else "not finished"
            print(f"| {name} | {case} | {chose} | {sk['checked']:.3f} | {sk['all']:.3f} | {sk['free']:.3f} | "
                  f"{max(sk['all'], sk['free']) - sk['checked']:.3f} |")


if __name__ == "__main__":
    f, a = sys.argv[1], sys.argv[2:]
    if f == "scarce_make":      # TETHER_PROTOCOL.md, test I
        check_make(a[0], SCARCE, seed=97, n_free=2, free_s=60.0, off_m=2.0)
    if f == "scarce_score":
        check_score(a[0], SCARCE)
    if f in ("check_make", "check_score", "share_score"):
        {"check_make": check_make, "check_score": check_score, "share_score": share_score}[f](a[0])
    if f == "share":
        share(a[0], *(int(x) for x in a[1:]))
    if f in ("make", "score"):
        {"make": make, "score": score}[f](a[0])
    if f == "read":
        read(a[0], *(int(x) for x in a[1:]))
