"""
`strathe payload` (payload.py): a calibrated vehicle with a fixed payload added or removed, without recalibrating.
It writes new description files and changes no physics engine, so the checks are on the transform itself: an empty
payload changes nothing, adding then removing an item gives the vehicle back, two items at once equal one after the
other, the simulator settles at the trim the righting moment predicts, and the thrusters pull the same way about the
new centre of gravity.
"""
import dataclasses
import math
import os

import numpy as np
import pytest
import yaml

import payload as pl
from build_two_agent_cores import load_calibrated_parameters
from dynamics_model import CalibrationParameters, SimulationConfig, VehicleConstants
from fast_dynamics import FastCore
from optimizer import load_vehicle_spec
from thruster_model import thruster_block

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
SPEC = os.path.join(CAL, "vehicle_spec.yaml")


def _params(**kw):
    base = dict(Ieff_roll=0.3, Ieff_pitch=0.35, Ieff_yaw=0.4, Xu=-10, Yv=-20, Zw=-25, Kp=-2, Mq=-2, Nr=-1.5,
                Xuu=-20, Yvv=-40, Zww=-50, Kpp=-1, Mqq=-1, Nrr=-1, Xu_dot=5, Yv_dot=10, Zw_dot=15,
                net_buoyancy_z=1.5, cg_cb_offset_z=0.02)
    base.update(kw)
    return CalibrationParameters(**base)


def _items(d):
    return pl.load_payload(d)


GRIP = {"water_density_kg_m3": 1000, "items": [
    {"name": "gripper", "mass_kg": 0.6, "position_m": [0.22, 0.0, 0.10], "volume_m3": 0.00025,
     "size_m": [0.25, 0.08, 0.08], "drag_area_m2": [0.0064, 0.02, 0.02], "added_mass_kg": [0.1, 0.3, 0.3]}]}
FIELDS = [f.name for f in dataclasses.fields(CalibrationParameters)]


def test_an_empty_payload_changes_nothing():
    p = _params(cg_cb_offset_x=0.004)
    items, rho = _items({"items": [{"name": "nothing", "mass_kg": 0.0, "position_m": [0.3, 0.0, 0.1]}]})
    out, m, rg, _ = pl.apply_payload(p, 11.2, items, rho)
    assert m == 11.2 and np.all(rg == 0)
    for f in FIELDS:
        assert getattr(out, f) == pytest.approx(getattr(p, f), abs=1e-15), f


@pytest.mark.parametrize("restoring", ["simplified", "exact"])
def test_adding_then_removing_an_item_gives_the_vehicle_back(restoring):
    p = _params(cg_cb_offset_x=-0.003)
    items, rho = _items(GRIP)
    loaded, m1, rg, _ = pl.apply_payload(p, 11.2, items, rho, restoring)
    # the removal is described in the loaded vehicle's frame: its centre of gravity moved by rg
    back = dict(GRIP, items=[dict(GRIP["items"][0], remove=True,
                                  position_m=(np.array(GRIP["items"][0]["position_m"]) - rg).tolist())])
    items_b, _ = _items(back)
    out, m2, rg2, _ = pl.apply_payload(loaded, m1, items_b, rho, restoring)
    assert m2 == pytest.approx(11.2)
    assert np.allclose(rg + rg2, 0, atol=1e-12)
    for f in FIELDS:
        assert getattr(out, f) == pytest.approx(getattr(p, f), abs=1e-9), f


def test_two_items_at_once_equal_one_after_the_other():
    p = _params()
    a = {"name": "a", "mass_kg": 0.8, "position_m": [0.15, 0.0, 0.12], "buoyancy_n": 3.0, "size_m": [0.1, 0.1, 0.1]}
    b = {"name": "b", "mass_kg": 0.5, "position_m": [-0.2, 0.0, -0.05], "buoyancy_n": 6.0,
         "inertia_kg_m2": [0.001, 0.002, 0.003]}
    both, m_both, rg_both, _ = pl.apply_payload(p, 11.2, _items({"items": [a, b]})[0])
    one, m1, rg1, _ = pl.apply_payload(p, 11.2, _items({"items": [a]})[0])
    b1 = dict(b, position_m=(np.array(b["position_m"]) - rg1).tolist())
    two, m2, rg2, _ = pl.apply_payload(one, m1, _items({"items": [b1]})[0])
    assert m2 == pytest.approx(m_both) and np.allclose(rg1 + rg2, rg_both)
    for f in FIELDS:
        assert getattr(two, f) == pytest.approx(getattr(both, f), abs=1e-9), f


def test_a_neutral_item_anywhere_adds_no_righting_moment():
    """Weight and buoyancy at the same point move the CG and CB together: the trim doesn't change."""
    p = _params(net_buoyancy_z=0.0)
    it = {"name": "neutral", "mass_kg": 0.5, "position_m": [0.2, 0.0, 0.1], "buoyancy_n": 0.5 * 9.81}
    out, *_ = pl.apply_payload(p, 11.2, _items({"items": [it]})[0])
    assert out.cg_cb_offset_x == pytest.approx(0.0, abs=1e-15)
    assert out.cg_cb_offset_z * 11.7 == pytest.approx(p.cg_cb_offset_z * 11.2)


def test_a_neutral_item_at_the_centre_of_gravity_adds_only_mass_and_its_own_inertia():
    p = _params()
    it = {"name": "ballast", "mass_kg": 1.0, "position_m": [0, 0, 0], "buoyancy_n": 9.81, "inertia_kg_m2": [0.01, 0.02,
                                                                                                          0.03]}
    out, m, rg, _ = pl.apply_payload(p, 11.2, _items({"items": [it]})[0])
    assert m == pytest.approx(12.2) and np.allclose(rg, 0)
    assert out.net_buoyancy_z == pytest.approx(p.net_buoyancy_z)
    assert out.cg_cb_offset_z == pytest.approx(p.cg_cb_offset_z * 11.2 / 12.2)   # same moment, more weight
    assert (out.Ieff_roll - p.Ieff_roll, out.Ieff_pitch - p.Ieff_pitch, out.Ieff_yaw - p.Ieff_yaw) == pytest.approx(
        (0.01, 0.02, 0.03))


def test_parallel_axis_inertia_by_hand():
    p = _params(net_buoyancy_z=0.0, Xu_dot=0, Yv_dot=0, Zw_dot=0)   # rigid body only
    it = {"name": "point", "mass_kg": 2.0, "position_m": [0.3, 0.0, 0.0], "buoyancy_n": 0.0}
    out, m, rg, _ = pl.apply_payload(p, 10.0, _items({"items": [it]})[0])
    assert rg == pytest.approx([0.05, 0, 0])                    # 2 kg at 0.3 m on 10 kg: 0.6 / 12
    d_pitch = 10.0 * 0.05 ** 2 + 2.0 * 0.25 ** 2               # the vehicle 5 cm away, the item 25 cm away
    assert out.Ieff_pitch - p.Ieff_pitch == pytest.approx(d_pitch)
    assert out.Ieff_yaw - p.Ieff_yaw == pytest.approx(d_pitch)
    assert out.Ieff_roll == pytest.approx(p.Ieff_roll)


def test_the_payloads_drag_acts_at_the_payload_and_only_when_given():
    p = _params()
    out, _, rg, rep = pl.apply_payload(p, 11.2, *_items(GRIP))
    (at, k), = rep["loaded"].drag
    assert k == pytest.approx((0.5 * 1000 * 0.0064, 0.5 * 1000 * 0.02, 0.5 * 1000 * 0.02))
    assert at == pytest.approx(np.array(GRIP["items"][0]["position_m"]) - rg)
    assert (out.Xuu, out.Yvv, out.Zww) == (p.Xuu, p.Yvv, p.Zww)      # the hull's own drag isn't touched
    assert out.Yv_dot == pytest.approx(p.Yv_dot + 0.3)
    bare = dict(GRIP, items=[{k: v for k, v in GRIP["items"][0].items() if k not in ("drag_area_m2", "added_mass_kg")}])
    out2, _, _, rep2 = pl.apply_payload(p, 11.2, *_items(bare))
    assert rep2["loaded"].drag == ()
    for f in ("Xu", "Xuu", "Yvv", "Zww", "Kp", "Mq", "Nr", "Xu_dot", "Yv_dot", "Zw_dot"):
        assert getattr(out2, f) == pytest.approx(getattr(p, f)), f


def _truth_acceleration(p, m0, items, rho, v, tau, R):
    """The loaded vehicle's acceleration worked out independently of payload.py: the equations about the OLD centre of
    gravity, every weight, buoyancy, drag and added mass at its own point, the centre of gravity's offset in the mass
    matrix (Fossen 2011, eq. 3.44, 6.43)."""
    S = lambda r: np.array([[0, -r[2], r[1]], [r[2], 0, -r[0]], [-r[1], r[0], 0]], dtype=float)
    up = R.T @ np.array([0, 0, -1.0])
    g = 9.81
    M = np.diag([m0 + p.Xu_dot, m0 + p.Yv_dot, m0 + p.Zw_dot, p.Ieff_roll, p.Ieff_pitch, p.Ieff_yaw]).astype(float)
    M[0, 4] = M[4, 0] = p.Xq_dot
    f = np.array(tau, dtype=float)
    lin = np.array([p.Xu, p.Yv, p.Zw, p.Kp, p.Mq, p.Nr])
    quad = np.array([p.Xuu, p.Yvv, p.Zww, p.Kpp, p.Mqq, p.Nrr])
    f += (lin + quad * np.abs(v)) * v
    W, B = m0 * g, m0 * g + p.net_buoyancy_z
    f[:3] += (B - W) * up
    f[3:] += np.cross(-np.array([p.cg_cb_offset_x, 0, p.cg_cb_offset_z]) * W / B, B * up)   # its righting moment, as fitted
    for it in items:
        r, m = it.position_m, it.mass_kg
        H = np.eye(6)
        H[:3, 3:] = -S(r)
        M += H.T @ np.diag([*(m + it.added_mass_kg), 0, 0, 0]) @ H
        M[3:, 3:] += np.diag(it.inertia_kg_m2)
        h = v[:3] + np.cross(v[3:], r)
        F = -m * g * up - 0.5 * (rho or 0) * it.drag_coefficient * it.drag_area_m2 * np.abs(h) * h
        f[:3] += F
        f[3:] += np.cross(r, F)
        f[:3] += it.buoyancy_n * up
        f[3:] += np.cross(it.centre_of_buoyancy, it.buoyancy_n * up)
    P = M @ v
    C = np.concatenate([np.cross(v[3:], P[:3]), np.cross(v[3:], P[3:]) + np.cross(v[:3], P[:3])])
    return np.linalg.solve(M, f - C)


OFFSIDE = {"water_density_kg_m3": 1000, "items": [
    {"name": "arm", "mass_kg": 2.0, "position_m": [0.15, 0.18, 0.12], "volume_m3": 0.0009, "buoyancy_centre_m":
        [0.14, 0.17, 0.10], "size_m": [0.3, 0.1, 0.1], "drag_area_m2": [0.01, 0.03, 0.03], "added_mass_kg": [0.2, 0.8, 0.7]},
    {"name": "float", "mass_kg": 0.3, "position_m": [-0.1, 0.05, -0.15], "buoyancy_n": 9.0, "drag_area_m2": [0.01, 0.01, 0.01]}]}


@pytest.mark.parametrize("payload", [GRIP, OFFSIDE])
def test_the_loaded_model_matches_the_equations_written_about_the_old_centre(payload):
    """Three engines' equations, the thrusters re-taken about the new centre of gravity, against an independent
    derivation, at 50 random states."""
    from dynamics_model import compute_acceleration, compute_acceleration_from_rotation_matrix
    from fast_dynamics import FastDynamics
    from scipy.spatial.transform import Rotation
    p, m0 = _params(Xq_dot=-0.2, cg_cb_offset_x=0.004), 11.2
    items, rho = _items(payload)
    out, m, rg, rep = pl.apply_payload(p, m0, items, rho)
    veh = VehicleConstants(mass_kg=m, loaded=rep["loaded"])
    rng = np.random.default_rng(3)
    for _ in range(50):
        v = rng.normal(0, [0.8, 0.5, 0.4, 0.6, 0.6, 0.8])
        tau = rng.normal(0, [30, 20, 20, 3, 3, 4])
        roll, pitch, yaw = rng.uniform(-0.7, 0.7, 3)
        R = Rotation.from_euler("xyz", [roll, pitch, yaw]).as_matrix()
        a = _truth_acceleration(p, m0, items, rho, v, tau, R)
        want = np.concatenate([a[:3] + np.cross(a[3:], rg), a[3:]])          # at the new centre of gravity
        vg = np.concatenate([v[:3] + np.cross(v[3:], rg), v[3:]])
        tg = np.concatenate([tau[:3], tau[3:] - np.cross(rg, tau[:3])])
        got = compute_acceleration(out, veh, vg, tg, roll, pitch)[0]
        assert np.allclose(got, want, rtol=1e-6, atol=1e-6)
        assert np.allclose(compute_acceleration_from_rotation_matrix(out, veh, vg, tg, R)[0], got, atol=1e-9)
        assert np.allclose(FastDynamics(out, veh).acceleration(vg.tolist(), tg.tolist(), roll, pitch), got, atol=1e-9)


def test_an_unloaded_vehicle_computes_exactly_as_before():
    from fast_dynamics import FastDynamics
    v, tau = [0.5, 0.2, -0.1, 0.1, 0.2, -0.3], [10, 2, 1, 0.1, 0.2, 0.3]
    a = FastDynamics(_params(), VehicleConstants(mass_kg=11.2)).acceleration(v, tau, 0.1, -0.2)
    assert VehicleConstants(mass_kg=11.2).loaded is None
    assert a == FastDynamics(_params(), VehicleConstants(mass_kg=11.2, loaded=None)).acceleration(v, tau, 0.1, -0.2)


def test_the_simulator_settles_at_the_predicted_trim():
    """The loaded files in the ordinary engine (FastCore, unchanged): from level, with no thrust, the vehicle pitches
    to where the righting moment balances, atan(-offset_x / offset_z): nose down for a payload in front."""
    p = _params(net_buoyancy_z=0.3 * 9.81, Mq=-3.0, Kp=-3.0)   # neutral once loaded: it stays put
    it = {"name": "front", "mass_kg": 0.3, "position_m": [0.20, 0.0, 0.0]}   # all weight, no buoyancy
    out, m, rg, _ = pl.apply_payload(p, 11.2, _items({"items": [it]})[0])
    want = math.atan2(-out.cg_cb_offset_x, out.cg_cb_offset_z)
    assert want < 0
    core = FastCore(out, VehicleConstants(mass_kg=m), SimulationConfig(dt=0.1, physics_dt=0.005))
    for _ in range(1500):
        core.step([0.0] * 6)
    roll, pitch = core.roll_pitch()
    assert pitch == pytest.approx(want, abs=math.radians(0.3))
    assert abs(roll) < 1e-6


LAYOUT = [{"position_m": [0.15, 0.12, 0.0], "direction": [1, 1, 0], "reversed": True},
          {"position_m": [0.15, -0.12, 0.0], "direction": [1, -1, 0]},
          {"position_m": [-0.15, 0.12, 0.0], "direction": [-1, 1, 0]},
          {"position_m": [-0.15, -0.12, 0.0], "direction": [-1, -1, 0], "reversed": True},
          {"position_m": [0.0, 0.11, 0.0], "direction": [0, 0, 1]},
          {"position_m": [0.0, -0.11, 0.0], "direction": [0, 0, 1]}]


@pytest.mark.parametrize("block", [{"layout": LAYOUT, "curve": "t200", "voltage": 15},
                                   {"preset": "bluerov2_heavy", "voltage": 14}])
def test_thrusters_pull_the_same_way_about_the_new_centre_of_gravity(block, tmp_path):
    rg = np.array([0.03, 0.0, 0.012])
    old = thruster_block(block).for_simulation()
    new = thruster_block(pl.shift_thruster_block(block, ".", rg, str(tmp_path))).for_simulation()
    pwm = np.random.default_rng(0).uniform(1100, 1900, size=(200, old.n_thrusters))
    w0, w1 = old.wrench(pwm), new.wrench(pwm)
    assert np.allclose(w1[:, :3], w0[:, :3])
    assert np.allclose(w1[:, 3:], w0[:, 3:] - np.cross(rg, w0[:, :3]))


def test_a_sideways_payload_heels_the_simulated_vehicle_by_the_predicted_angle():
    p = _params(net_buoyancy_z=1.0 * 9.81, Kp=-3.0, Mq=-3.0)                  # neutral once loaded: it stays put
    out, m, _, rep = pl.apply_payload(p, 11.2, _items({"items": [{"name": "side", "mass_kg": 1.0,
                                                                  "position_m": [0.0, 0.10, 0.0]}]})[0])
    assert 10 < rep["heel_deg"] < 40
    core = FastCore(out, VehicleConstants(mass_kg=m, loaded=rep["loaded"]), SimulationConfig(dt=0.1, physics_dt=0.005))
    for _ in range(1500):
        core.step([0.0] * 6)
    assert math.degrees(core.roll_pitch()[0]) == pytest.approx(rep["heel_deg"], abs=0.3)


def test_a_payload_that_would_lay_it_on_its_side_is_refused():
    with pytest.raises(ValueError, match="heel the vehicle"):
        pl.apply_payload(_params(), 11.2, _items({"items": [{"name": "arm", "mass_kg": 2.0,
                                                             "position_m": [0.0, 0.4, 0.0]}]})[0])


@pytest.mark.parametrize("d,match", [
    ({"items": [{"name": "x", "mass_kg": 1, "position_m": [0, 0, 0], "volume_m3": 0.001}]}, "water_density_kg_m3"),
    ({"items": [{"name": "x", "mass_kg": -1, "position_m": [0, 0, 0]}]}, "0 or more"),
    ({"items": [{"name": "x", "mass_kg": 1, "position_m": [0, 0]}]}, "3 finite numbers"),
    ({"items": [{"name": "x", "mass_kg": 1, "position_m": [0, 0, 0], "colour": "red"}]}, "unknown key"),
    ({"items": []}, "needs items"),
    ({"items": [{"name": "x", "mass_kg": 1, "position_m": [0, 0, 0], "size_m": [1, 1, 1],
                 "inertia_kg_m2": [1, 1, 1]}]}, "not both"),
])
def test_payload_file_mistakes_are_explained(d, match):
    with pytest.raises(ValueError, match=match):
        pl.load_payload(d)


def test_a_weight_on_top_that_capsizes_it_is_refused():
    p = _params(cg_cb_offset_z=0.005)
    it = {"name": "weight on a mast", "mass_kg": 2.0, "position_m": [0, 0, -0.4]}
    with pytest.raises(ValueError, match="turn over"):
        pl.apply_payload(p, 11.2, _items({"items": [it]})[0])


def test_the_command_writes_files_every_command_reads(tmp_path, capsys):
    from strathe_cli import main
    params = os.path.join(CAL, "calibrated_parameters_a1.yaml")
    (tmp_path / "p.yaml").write_text(yaml.safe_dump(GRIP))
    (tmp_path / "th.yaml").write_text(yaml.safe_dump({"thrusters": {"preset": "bluerov2_heavy"}}))
    rc = main(["payload", "--params", params, "--payload", str(tmp_path / "p.yaml"), "--thrusters",
               str(tmp_path / "th.yaml"), "--out", str(tmp_path / "out")])
    assert rc == 0
    loaded = load_calibrated_parameters(str(tmp_path / "out" / "calibrated_parameters.yaml"), quiet=True)
    spec = load_vehicle_spec(str(tmp_path / "out" / "vehicle_spec.yaml"))
    assert spec.vehicle.mass_kg == pytest.approx(load_vehicle_spec(SPEC).vehicle.mass_kg + 0.6)
    assert loaded.Ieff_pitch > load_calibrated_parameters(params, quiet=True).Ieff_pitch
    thruster_block(str(tmp_path / "out" / "thrusters.yaml"))
    from stonefish_export import load_calibration          # what every simulator export reads
    _, mass, _ = load_calibration(str(tmp_path / "out"))
    assert mass == pytest.approx(spec.vehicle.mass_kg)     # the loaded mass, not the bare vehicle's
    said = capsys.readouterr().out
    assert "can't hold all of it" in said and "the payload's own drag" in said
    text = (tmp_path / "out" / "payload_report.md").read_text(encoding="utf-8")
    assert "Before and after" in text and "Hold force" in text
    g = yaml.safe_load((tmp_path / "out" / "gains.yaml").read_text())
    assert set(g["gains"]) == {"x", "y", "z", "yaw"} and "hold_n" in g


# ---- what it changes, and the controller (payload_effects.py)

def _vehicle(p, m, loaded=None):
    import payload_effects as pe
    return pe.Vehicle(p, VehicleConstants(mass_kg=m, loaded=loaded))


SKID = {"water_density_kg_m3": 1000, "items": [{"name": "skid", "mass_kg": 2.0, "position_m": [0.0, 0.0, 0.15],
                                                "volume_m3": 0.0008, "drag_area_m2": [0.03, 0.04, 0.10]}]}


@pytest.fixture(scope="module")
def skid_study():
    import payload_effects as pe
    p = _params()
    items, rho = _items(SKID)
    out, m, _, rep = pl.apply_payload(p, 11.2, items, rho)
    hot = {a: {"kp": 5.0, "ki": 0.0, "kd": 0.0} for a in pe.AXES}       # badly tuned on purpose: loose and undamped
    return pe.study(_vehicle(p, 11.2), _vehicle(out, m, rep["loaded"]), [], hot)


def test_predicted_speeds_and_times_match_the_simulator():
    import payload_effects as pe
    p = _params()
    items, rho = _items(SKID)
    out, m, _, rep = pl.apply_payload(p, 11.2, items, rho)
    v = _vehicle(out, m, rep["loaded"])
    still = dataclasses.replace(out, cg_cb_offset_z=5.0, net_buoyancy_z=0.0)   # held upright: straight-line motion only
    core = pe.Vehicle(still, v.constants).core()
    sped = []
    for _ in range(300):
        core.step([20.0, 0, 0, 0, 0, 0])
        sped.append(core.nu[0])
    assert v.top_speed(0, 20.0) == pytest.approx(sped[-1], rel=0.01)
    t63 = 0.1 * (1 + np.argmax(np.array(sped) > 0.632 * sped[-1]))
    assert v.time_to_speed(0, 20.0) == pytest.approx(t63, abs=0.11)


def test_a_payload_slows_it_and_costs_thrust_to_hold_depth(skid_study):
    b, a = skid_study["before"], skid_study["after"]
    assert a["top_speed_forward_mps"] < b["top_speed_forward_mps"] and a["top_speed_up_mps"] < b["top_speed_up_mps"]
    assert a["hold_depth_share"] == pytest.approx(abs(1.5 + 0.0008 * 1000 * 9.81 - 2 * 9.81) / 30, rel=1e-6)
    assert skid_study["hold_n"][1] == pytest.approx(1.5 + 0.0008 * 1000 * 9.81 - 2 * 9.81)


def test_bad_gains_are_replaced_and_the_new_ones_work(skid_study):
    import payload_effects as pe
    assert all(n.startswith("changed") for n in skid_study["notes"].values())
    for a in pe.AXES:
        r = skid_study["new_response"][a]
        assert r["settled"] and r["overshoot"] <= pe.MAX_OVERSHOOT + 0.01
    assert skid_study["assumed_lag"]


def test_good_gains_are_kept():
    import payload_effects as pe
    v = _vehicle(_params(thruster_time_constant_s=0.3), 11.2)
    good, _ = pe.tune([v], pe.placed_gains(v), 1.5)
    again, notes = pe.tune([v], good, 1.5)
    assert again == good and all(n.startswith("kept") for n in notes.values())


def test_a_payload_the_thrusters_cannot_lift_is_called_out():
    import payload_effects as pe
    p = _params(net_buoyancy_z=0.0)
    out, m, _, rep = pl.apply_payload(p, 11.2, _items({"items": [{"name": "anvil", "mass_kg": 4.0, "position_m": [0, 0, 0.1]}]})[0])
    g = pe.placed_gains(_vehicle(p, 11.2))
    said = " ".join(pe.study(_vehicle(p, 11.2), _vehicle(out, m, rep["loaded"]), [], g)["problems"])
    assert "can't hold depth" in said


@pytest.mark.parametrize("g,match", [({"x": {}}, "one block per axis"),
                                     ({a: {"kp": 1, "ki": 0} for a in ("x", "y", "z", "yaw")}, "needs kp, ki and kd"),
                                     ({a: {"kp": -1, "ki": 0, "kd": 0} for a in ("x", "y", "z", "yaw")}, "0 or more")])
def test_gain_file_mistakes_are_explained(g, match):
    import payload_effects as pe
    with pytest.raises(ValueError, match=match):
        pe.check_gains(g)


def test_the_transform_is_proved_symbolically():
    """stress/prove_payload.py: mass, Coriolis, forces, righting moment and energy, with every quantity a free symbol."""
    pytest.importorskip("sympy")
    import sys
    sys.path.insert(0, os.path.join(CAL, "stress"))
    import prove_payload
    prove_payload.main()


def test_the_templates_load():
    import payload_effects as pe
    t = os.path.join(CAL, "templates")
    items, rho = pl.load_payload(os.path.join(t, "payload_template.yaml"))
    assert items[0].name == "side gripper" and rho == 1000
    with open(os.path.join(t, "gains_template.yaml"), encoding="utf-8") as f:
        assert set(pe.check_gains(yaml.safe_load(f)["gains"])) == {"x", "y", "z", "yaw"}
