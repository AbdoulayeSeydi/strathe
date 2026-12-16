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


if __name__ == "__main__":
    f, a = sys.argv[1], sys.argv[2:]
    if f in ("make", "score"):
        {"make": make, "score": score}[f](a[0])
    if f == "read":
        read(a[0], *(int(x) for x in a[1:]))
