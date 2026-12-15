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
    p = _params(net_buoyancy_z=0.0)
    it = {"name": "point", "mass_kg": 2.0, "position_m": [0.3, 0.0, 0.0], "buoyancy_n": 0.0}
    out, m, rg, _ = pl.apply_payload(p, 10.0, _items({"items": [it]})[0])
    assert rg == pytest.approx([0.05, 0, 0])                    # 2 kg at 0.3 m on 10 kg: 0.6 / 12
    d_pitch = 10.0 * 0.05 ** 2 + 2.0 * 0.25 ** 2               # the vehicle 5 cm away, the item 25 cm away
    assert out.Ieff_pitch - p.Ieff_pitch == pytest.approx(d_pitch)
    assert out.Ieff_yaw - p.Ieff_yaw == pytest.approx(d_pitch)
    assert out.Ieff_roll == pytest.approx(p.Ieff_roll)


def test_drag_and_added_mass_only_when_given():
    p = _params()
    out, *_ = pl.apply_payload(p, 11.2, *_items(GRIP))
    assert out.Xuu == pytest.approx(p.Xuu - 0.5 * 1000 * 1.0 * 0.0064)
    assert out.Zww == pytest.approx(p.Zww - 0.5 * 1000 * 1.0 * 0.02)
    assert out.Yv_dot == pytest.approx(p.Yv_dot + 0.3)
    bare = dict(GRIP, items=[{k: v for k, v in GRIP["items"][0].items() if k not in ("drag_area_m2", "added_mass_kg")}])
    out2, *_ = pl.apply_payload(p, 11.2, *_items(bare))
    for f in ("Xu", "Xuu", "Yvv", "Zww", "Kp", "Mq", "Nr", "Xu_dot", "Yv_dot", "Zw_dot"):
        assert getattr(out2, f) == getattr(p, f), f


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


def test_sideways_shifts_are_reported_then_refused():
    p = _params()
    small = {"name": "camera", "mass_kg": 0.05, "position_m": [0.0, 0.1, 0.0]}
    _, _, _, rep = pl.apply_payload(p, 11.2, _items({"items": [small]})[0])
    assert 0 < rep["heel_left_out_deg"] < pl.MAX_HEEL_DEG
    big = {"name": "arm", "mass_kg": 1.5, "position_m": [0.0, 0.2, 0.0]}
    with pytest.raises(ValueError, match="heel the vehicle"):
        pl.apply_payload(p, 11.2, _items({"items": [big]})[0])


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


def test_the_command_writes_files_every_command_reads(tmp_path):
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
