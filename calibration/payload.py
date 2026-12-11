"""
payload.py -- a calibrated vehicle with a fixed payload added (or removed), without recalibrating.

    strathe payload --params calibrated_parameters.yaml --spec vehicle_spec.yaml --payload payload.yaml \
        [--thrusters thrusters.yaml] --out loaded/

writes loaded/calibrated_parameters.yaml, loaded/vehicle_spec.yaml (and loaded/thrusters.yaml), which every
existing command takes as they are (--params, --spec, --thrusters): nothing in the physics engines changes, so a
vehicle without a payload simulates exactly as before.

A payload file:

    water_density_kg_m3: 1000          # needed when an item gives volume_m3
    items:
      - name: gripper
        mass_kg: 0.6                   # in air
        position_m: [0.20, 0.05, 0.10] # its centre of gravity, body frame (x forward, y right, z down), from the
                                       # point the vehicle's thruster layout is measured from (the model's origin)
        volume_m3: 0.00025             # displaced volume, or buoyancy_n: its buoyancy in newtons (default 0)
        buoyancy_centre_m: [...]       # where that buoyancy acts (default: position_m)
        size_m: [0.25, 0.08, 0.08]     # a solid box for its own inertia; or inertia_kg_m2: [Ixx, Iyy, Izz];
                                       # neither: a point mass
        drag_area_m2: [0.0064, 0.02, 0.02]   # frontal area facing x, y, z: adds quadratic drag, 0.5 rho Cd A
        drag_coefficient: 1.0
        added_mass_kg: [0.1, 0.3, 0.3] # its own added mass along x, y, z (default none)
        remove: false                  # true: take this item OFF a vehicle calibrated with it

What it does (the model's equations are about the centre of gravity, so the loaded vehicle is re-expressed about
its new one):
- mass: m + sum of item masses; net buoyancy: + item buoyancy - item weight.
- centre of gravity: moves to the mass-weighted mean; the thrusters' torques are re-taken about it (a layout's
  positions shift by it; a preset or allocation file becomes an allocation file), so their pull is unchanged.
- righting moment: the old vehicle's own (its calibrated CG-CB offset times its righting weight) plus each item's
  weight and buoyancy about the new centre of gravity, turned back into cg_cb_offset_x/z for the new righting weight.
- roll, pitch and yaw inertia: the parallel-axis terms of the old vehicle and each item about the new centre of
  gravity, plus each item's own inertia.
- drag and added mass: only the item's own, when given (otherwise unchanged, and the report says so).

Not modelled: a sideways shift of the centre of gravity (the model has no y offset: a heel up to MAX_HEEL_DEG is
reported and left out, beyond it the payload is refused); products of inertia; the payload's drag acting at its
own position (its moments); the hull's added mass moving with the reference point; a payload that moves.
"""
from __future__ import annotations

import copy
import dataclasses
import math
import os
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import yaml

from dynamics_model import CalibrationParameters, righting_weight

G = 9.81
MAX_HEEL_DEG = 2.0          # a lateral CG shift heeling the vehicle more than this is refused (the model has no y offset)
ITEM_KEYS = {"name", "mass_kg", "position_m", "volume_m3", "buoyancy_n", "buoyancy_centre_m", "size_m",
             "inertia_kg_m2", "drag_area_m2", "drag_coefficient", "added_mass_kg", "remove"}


@dataclass
class PayloadItem:
    name: str
    mass_kg: float
    position_m: np.ndarray
    buoyancy_n: float = 0.0
    buoyancy_centre_m: Optional[np.ndarray] = None
    inertia_kg_m2: np.ndarray = field(default_factory=lambda: np.zeros(3))
    drag_area_m2: np.ndarray = field(default_factory=lambda: np.zeros(3))
    drag_coefficient: float = 1.0
    added_mass_kg: np.ndarray = field(default_factory=lambda: np.zeros(3))
    remove: bool = False

    @property
    def sign(self) -> float:
        return -1.0 if self.remove else 1.0

    @property
    def centre_of_buoyancy(self) -> np.ndarray:
        return self.position_m if self.buoyancy_centre_m is None else self.buoyancy_centre_m


def _vec3(x, what):
    try:
        v = np.asarray(x, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        raise ValueError(f"{what} needs 3 numbers, got {x!r}") from None
    if v.shape != (3,) or not np.all(np.isfinite(v)):
        raise ValueError(f"{what} needs 3 finite numbers, got {x!r}")
    return v


def load_payload(path_or_dict) -> tuple:
    """A payload file (or its dict) -> ([PayloadItem], water density or None)."""
    if isinstance(path_or_dict, str):
        with open(path_or_dict, encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    else:
        raw = dict(path_or_dict or {})
    unknown = set(raw) - {"water_density_kg_m3", "items"}
    if unknown:
        raise ValueError(f"unknown payload key(s) {sorted(unknown)}; a payload file has water_density_kg_m3 and items")
    rho = raw.get("water_density_kg_m3")
    if rho is not None and not 900 <= float(rho) <= 1100:
        raise ValueError(f"water_density_kg_m3 should be about 1000 (fresh) to 1025 (sea), got {rho}")
    items_raw = raw.get("items")
    if not isinstance(items_raw, list) or not items_raw:
        raise ValueError("a payload file needs items: a list, one entry per thing added or removed")
    items = []
    for i, it in enumerate(items_raw, 1):
        if not isinstance(it, dict):
            raise ValueError(f"payload item {i} must be a mapping")
        name = str(it.get("name") or f"item {i}")
        bad = set(it) - ITEM_KEYS
        if bad:
            raise ValueError(f"payload item {name!r}: unknown key(s) {sorted(bad)}; allowed: {sorted(ITEM_KEYS)}")
        if "mass_kg" not in it or "position_m" not in it:
            raise ValueError(f"payload item {name!r} needs mass_kg and position_m")
        mass = float(it["mass_kg"])
        if not (math.isfinite(mass) and mass >= 0):
            raise ValueError(f"payload item {name!r}: mass_kg is its mass in air, 0 or more (remove: true takes an item "
                             f"off), got {it['mass_kg']}")
        if "volume_m3" in it and "buoyancy_n" in it:
            raise ValueError(f"payload item {name!r}: give volume_m3 or buoyancy_n, not both")
        if "volume_m3" in it:
            if rho is None:
                raise ValueError(f"payload item {name!r} gives volume_m3: add water_density_kg_m3 to the payload file "
                                 f"(about 1000 fresh, 1025 sea)")
            vol = float(it["volume_m3"])
            if not vol >= 0:
                raise ValueError(f"payload item {name!r}: volume_m3 must be 0 or more")
            buoy = float(rho) * G * vol
        else:
            buoy = float(it.get("buoyancy_n", 0.0))
            if not buoy >= 0:
                raise ValueError(f"payload item {name!r}: buoyancy_n is the upward force of its volume, 0 or more")
        if "size_m" in it and "inertia_kg_m2" in it:
            raise ValueError(f"payload item {name!r}: give size_m (a solid box) or inertia_kg_m2, not both")
        inertia = np.zeros(3)
        if "size_m" in it:
            lx, ly, lz = _vec3(it["size_m"], f"payload item {name!r} size_m")
            inertia = mass / 12.0 * np.array([ly ** 2 + lz ** 2, lx ** 2 + lz ** 2, lx ** 2 + ly ** 2])
        elif "inertia_kg_m2" in it:
            inertia = _vec3(it["inertia_kg_m2"], f"payload item {name!r} inertia_kg_m2")
        area = _vec3(it.get("drag_area_m2", [0, 0, 0]), f"payload item {name!r} drag_area_m2")
        added = _vec3(it.get("added_mass_kg", [0, 0, 0]), f"payload item {name!r} added_mass_kg")
        cd = float(it.get("drag_coefficient", 1.0))
        if np.any(inertia < 0) or np.any(area < 0) or np.any(added < 0) or not cd >= 0:
            raise ValueError(f"payload item {name!r}: inertia, drag area, drag coefficient and added mass can't be "
                             f"negative (remove: true takes an item off)")
        if np.any(area > 0) and rho is None:
            raise ValueError(f"payload item {name!r} gives drag_area_m2: add water_density_kg_m3 to the payload file")
        items.append(PayloadItem(name, mass, _vec3(it["position_m"], f"payload item {name!r} position_m"), buoy,
                                 None if "buoyancy_centre_m" not in it else
                                 _vec3(it["buoyancy_centre_m"], f"payload item {name!r} buoyancy_centre_m"),
                                 inertia, area, cd, added, bool(it.get("remove", False))))
    return items, (None if rho is None else float(rho))


def _perp2(r: np.ndarray) -> np.ndarray:
    """Squared distance from the x, y and z axes: (y^2+z^2, x^2+z^2, x^2+y^2)."""
    x, y, z = r
    return np.array([y * y + z * z, x * x + z * z, x * x + y * y])


def apply_payload(params: CalibrationParameters, mass_kg: float, items, rho: Optional[float] = None,
                  restoring: str = "simplified") -> tuple:
    """(params, mass, items) -> (loaded params, loaded mass, the new centre of gravity in the old frame, report).
    The old vehicle's frame has its centre of gravity at the origin (the model's convention)."""
    m0 = float(mass_kg)
    W0 = m0 * G
    nb0 = float(params.net_buoyancy_z)
    # the old vehicle's restoring moment arm, as the model applies it: P = sum(W r) - sum(B r_b) = offset * righting
    P = np.array([params.cg_cb_offset_x, 0.0, params.cg_cb_offset_z]) * righting_weight(m0, nb0, restoring, G)
    m, mr, nb = m0, np.zeros(3), nb0
    for it in items:
        s = it.sign
        m += s * it.mass_kg
        mr = mr + s * it.mass_kg * it.position_m
        nb += s * (it.buoyancy_n - it.mass_kg * G)
        P = P + s * (it.mass_kg * G * it.position_m - it.buoyancy_n * it.centre_of_buoyancy)
    if not m > 0.1 * m0:
        raise ValueError(f"the payload leaves {m:.3g} kg of a {m0:.3g} kg vehicle: check the masses and remove: flags")
    rg = mr / m                                   # new centre of gravity, old frame
    # about the new CG: P_G = sum(W (r - rg)) - sum(B (r_b - rg)) = P - (W - B) rg = P + nb * rg
    PG = P + nb * rg
    Wr = righting_weight(m, nb, restoring, G)
    off = PG / Wr
    ox, oy, oz = (float(x) for x in off)
    heel = math.degrees(math.atan2(abs(oy), oz)) if oz > 0 else (90.0 if oy else 0.0)
    if oy and heel > MAX_HEEL_DEG:
        raise ValueError(f"the payload moves the centre of gravity {abs(oy) * 1000:.1f} mm sideways from the centre of "
                         f"buoyancy, which would heel the vehicle about {heel:.1f} deg; Strathe's model has no sideways "
                         f"offset (up to {MAX_HEEL_DEG:g} deg is reported and left out). Balance it, or add trim to the "
                         f"payload file as an item")
    if not oz > 0:
        raise ValueError(f"with this payload the centre of gravity is {-oz * 1000:.1f} mm above the centre of buoyancy: "
                         f"the vehicle would turn over. Check position_m (z is down) and the buoyancy")
    # inertia about the new CG: the old vehicle (its rigid mass moved by -rg) and every item
    dI = m0 * _perp2(-rg)
    for it in items:
        dI = dI + it.sign * (it.inertia_kg_m2 + it.mass_kg * _perp2(it.position_m - rg))
    new = {"Ieff_roll": params.Ieff_roll + dI[0], "Ieff_pitch": params.Ieff_pitch + dI[1],
           "Ieff_yaw": params.Ieff_yaw + dI[2], "net_buoyancy_z": nb, "cg_cb_offset_x": ox, "cg_cb_offset_z": oz}
    added = sum(it.sign * it.added_mass_kg for it in items)
    area_cd = sum(it.sign * it.drag_area_m2 * it.drag_coefficient for it in items)
    if np.any(added):
        new.update(Xu_dot=params.Xu_dot + added[0], Yv_dot=params.Yv_dot + added[1], Zw_dot=params.Zw_dot + added[2])
    if np.any(area_cd):
        q = -0.5 * float(rho) * area_cd
        new.update(Xuu=params.Xuu + q[0], Yvv=params.Yvv + q[1], Zww=params.Zww + q[2])
    for k in ("Ieff_roll", "Ieff_pitch", "Ieff_yaw"):
        if not new[k] > 0:
            raise ValueError(f"{k} would be {new[k]:.4g} after the payload: check its inertia and remove: flags")
    out = dataclasses.replace(params, **{k: float(v) for k, v in new.items()})
    out.validate()
    report = {
        "mass_kg": [m0, m], "net_buoyancy_n": [nb0, nb], "centre_of_gravity_shift_m": rg.tolist(),
        "cg_cb_offset_x_m": [params.cg_cb_offset_x, ox], "cg_cb_offset_z_m": [params.cg_cb_offset_z, oz],
        "lateral_offset_left_out_m": oy, "heel_left_out_deg": heel if oy else 0.0,
        "inertia_added_kg_m2": dI.tolist(), "added_mass_added_kg": np.asarray(added, dtype=float).tolist()
        if np.ndim(added) else [0.0, 0.0, 0.0],
        "quadratic_drag_added": (-0.5 * float(rho) * area_cd).tolist() if np.any(area_cd) else [0.0, 0.0, 0.0],
        "restoring": restoring,
        "items": [{"name": it.name, "remove": it.remove, "mass_kg": it.mass_kg, "buoyancy_n": it.buoyancy_n,
                   "position_m": it.position_m.tolist()} for it in items],
    }
    return out, m, rg, report


def shift_thruster_block(block, base_dir: str, rg: np.ndarray, out_dir: str) -> dict:
    """A thrusters block re-expressed about a centre of gravity moved by rg (old frame): the same thrusters, pulling
    the same way, with their torques about the new point. A layout's positions shift by -rg; a preset or allocation
    file becomes an allocation file (written to out_dir) with torque rows tau - rg x F."""
    from thruster_model import THRUSTER_BLOCK_KEYS, thruster_block
    if isinstance(block, str):
        path = block if os.path.isabs(block) else os.path.join(base_dir, block)
        with open(path, encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        inner = (raw.get("wrench") or {}).get("thrusters") or raw.get("thrusters") or raw
        return shift_thruster_block(dict(inner), os.path.dirname(os.path.abspath(path)), rg, out_dir)
    block = {k: v for k, v in dict(block).items() if k in THRUSTER_BLOCK_KEYS}
    rg = np.asarray(rg, dtype=float)

    def _abs(p):
        return p if os.path.isabs(p) else os.path.abspath(os.path.join(base_dir, p))

    out = copy.deepcopy(block)
    for k in ("curve_csv", "allocation_csv"):
        if out.get(k):
            out[k] = _abs(out[k])
    if out.get("layout"):
        for th in out["layout"]:
            th["position_m"] = (np.asarray(th["position_m"], dtype=float) - rg).tolist()
            if th.get("curve_csv"):
                th["curve_csv"] = _abs(th["curve_csv"])
        return out
    cfg = thruster_block(block, base_dir).for_simulation()
    B = np.array(cfg.allocation, dtype=float)
    B[3:] = B[3:] - np.cross(rg, B[:3].T).T
    os.makedirs(out_dir, exist_ok=True)
    csv = os.path.join(out_dir, "allocation_loaded.csv")
    np.savetxt(csv, B, delimiter=",", fmt="%.10g",
               header="allocation re-taken about the loaded vehicle's centre of gravity (strathe payload); "
                      "rows Fx,Fy,Fz,Tx,Ty,Tz")
    out.pop("preset", None)
    out.update(allocation_csv=csv, directions=[int(d) for d in np.asarray(cfg.directions)])
    if block.get("preset") is not None:
        out.setdefault("curve", "t200")
    return out


def write_loaded(params_path: str, spec_path: str, payload_path: str, out_dir: str,
                 thrusters: Optional[str] = None) -> dict:
    """The `strathe payload` command: read, apply, write the three files and a short report."""
    from build_two_agent_cores import load_calibrated_parameters
    from optimizer import load_vehicle_spec
    with open(params_path, encoding="utf-8") as f:
        pdoc = yaml.safe_load(f)
    params = load_calibrated_parameters(params_path, quiet=True)
    spec = load_vehicle_spec(spec_path)
    items, rho = load_payload(payload_path)
    loaded, mass, rg, report = apply_payload(params, spec.vehicle.mass_kg, items, rho, spec.vehicle.restoring)
    os.makedirs(out_dir, exist_ok=True)
    pdoc = dict(pdoc)
    pdoc["parameters"] = {**pdoc["parameters"], **{k: getattr(loaded, k) for k in pdoc["parameters"]},
                          **{k: getattr(loaded, k) for k in ("cg_cb_offset_x",) if getattr(loaded, k)}}
    pdoc["payload_applied"] = {"from_params": os.path.abspath(params_path), "payload": os.path.abspath(payload_path),
                               **report}
    with open(os.path.join(out_dir, "calibrated_parameters.yaml"), "w", encoding="utf-8") as f:
        yaml.safe_dump(pdoc, f, sort_keys=False)
    raw = copy.deepcopy(spec.raw)
    raw["fixed_parameters"]["mass_kg"]["value"] = float(mass)
    raw["fixed_parameters"]["mass_kg"]["source"] = (f"{raw['fixed_parameters']['mass_kg'].get('source', '')} + payload "
                                                    f"({os.path.basename(payload_path)}, strathe payload)").strip()
    raw["payload"] = {"description": "applied by strathe payload", "file": os.path.abspath(payload_path),
                      "centre_of_gravity_shift_m": report["centre_of_gravity_shift_m"]}
    with open(os.path.join(out_dir, "vehicle_spec.yaml"), "w", encoding="utf-8") as f:
        yaml.safe_dump(raw, f, sort_keys=False)
    if thrusters:
        blk = shift_thruster_block(thrusters, os.getcwd(), rg, out_dir)
        with open(os.path.join(out_dir, "thrusters.yaml"), "w", encoding="utf-8") as f:
            yaml.safe_dump({"thrusters": blk}, f, sort_keys=False)
    return report


def describe(report: dict) -> str:
    m0, m1 = report["mass_kg"]
    b0, b1 = report["net_buoyancy_n"]
    ox0, ox1 = report["cg_cb_offset_x_m"]
    oz0, oz1 = report["cg_cb_offset_z_m"]
    rg = report["centre_of_gravity_shift_m"]
    lines = [f"Mass {m0:.3g} -> {m1:.3g} kg; net buoyancy {b0:+.2f} -> {b1:+.2f} N (+ floats).",
             f"Centre of gravity moved {rg[0] * 1000:+.1f} / {rg[1] * 1000:+.1f} / {rg[2] * 1000:+.1f} mm (x fwd, y right, "
             f"z down); the thrusters' torques are taken about it.",
             f"CG-CB offset x {ox0 * 1000:+.1f} -> {ox1 * 1000:+.1f} mm, z {oz0 * 1000:+.1f} -> {oz1 * 1000:+.1f} mm"
             + (f"; it trims about {math.degrees(math.atan2(-ox1, oz1)):+.1f} deg in pitch at rest (+ nose up)."
                if oz1 > 0 else "."),
             "Inertia added (roll, pitch, yaw): " + ", ".join(f"{x:+.4f}" for x in report["inertia_added_kg_m2"])
             + " kg m^2."]
    if oz0 < 0.005:
        lines.append(f"Check first: the calibration's own CG-CB offset is only {oz0 * 1000:.1f} mm, so its righting "
                     f"moment is weak and the trim above is sensitive to it. A fitted offset is often not measured "
                     f"(LIMITS.md); measure it (strathe free-decay) or hold a value you trust before relying on the "
                     f"payload's trim.")
    if report["heel_left_out_deg"]:
        lines.append(f"Left out: a sideways CG offset of {report['lateral_offset_left_out_m'] * 1000:+.1f} mm "
                     f"(about {report['heel_left_out_deg']:.1f} deg of heel); the model has no y offset.")
    if not any(report["quadratic_drag_added"]):
        lines.append("Drag unchanged: the payload's own drag isn't included (give drag_area_m2 to add it).")
    if not any(report["added_mass_added_kg"]):
        lines.append("Added mass unchanged: give added_mass_kg for the payload's own.")
    return "\n".join(lines)
