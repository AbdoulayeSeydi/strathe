"""Restoring forces (#100 Part 5): signs checked against hand-derived forces and moments, one formula in every copy,
and the exact righting moment (buoyancy, not weight, about the model's centre of gravity) opt-in."""
import math
from dataclasses import replace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from dynamics_model import (VehicleConstants, _restoring_forces, _restoring_forces_from_rotation_matrix,
                            cb_offset_for_buoyancy, compute_acceleration, compute_acceleration_from_rotation_matrix,
                            righting_weight)
from fast_dynamics import FastDynamics
from optimizer import initial_parameters, load_vehicle_spec

SPEC = load_vehicle_spec("vehicle_spec.yaml")
P0 = replace(initial_parameters(SPEC), cg_cb_offset_z=0.02, cg_cb_offset_x=0.0, net_buoyancy_z=0.0,
             thruster_time_constant_s=0.0)
V = SPEC.vehicle
G = 9.81


def _acc(p, vehicle, roll=0.0, pitch=0.0):
    return np.asarray(compute_acceleration(p, vehicle, np.zeros(6), np.zeros(6), roll, pitch)[0])


def test_upright_and_neutral_nothing_moves():
    assert np.allclose(_acc(P0, V), 0.0, atol=1e-12)


def test_a_floating_vehicle_rises_and_a_sinking_one_sinks():
    """Body axes forward-right-down: +z is down. net_buoyancy_z > 0 floats."""
    up = _acc(replace(P0, net_buoyancy_z=+2.0), V)
    down = _acc(replace(P0, net_buoyancy_z=-2.0), V)
    assert up[2] < 0 < down[2]
    assert np.allclose(up[[0, 1, 3, 4, 5]], 0.0, atol=1e-12)


def test_the_cg_below_the_cb_rights_a_roll_and_a_pitch():
    for roll, pitch, axis in ((0.1, 0.0, 3), (-0.1, 0.0, 3), (0.0, 0.1, 4), (0.0, -0.1, 4)):
        a = _acc(P0, V, roll, pitch)
        angle = roll if axis == 3 else pitch
        assert np.sign(a[axis]) == -np.sign(angle)               # back toward upright
        # small angle: the moment is (CG below CB) x W x angle
        want = -P0.cg_cb_offset_z * V.mass_kg * G * math.sin(angle) / (P0.Ieff_roll if axis == 3 else P0.Ieff_pitch)
        assert a[axis] == pytest.approx(want, rel=0.02)          # (rel: the off-diagonal mass terms)
    flipped = _acc(replace(P0, cg_cb_offset_z=-0.02), V, 0.1, 0.0)
    assert flipped[3] > 0                                        # CG above CB: it falls over


def test_the_cg_ahead_of_the_cb_pitches_the_nose_down():
    """FRD: positive pitch is nose up, so nose down is a negative pitch acceleration, either way it's trimmed."""
    for xg in (0.01, -0.01):
        a = _acc(replace(P0, cg_cb_offset_x=xg), V)
        assert np.sign(a[4]) == -np.sign(xg)


def test_every_copy_agrees_in_both_modes():
    rng = np.random.default_rng(0)
    for restoring in ("simplified", "exact"):
        veh = replace(V, restoring=restoring)
        for _ in range(25):
            p = replace(P0, net_buoyancy_z=rng.uniform(-8, 8), cg_cb_offset_z=rng.uniform(-0.05, 0.05),
                        cg_cb_offset_x=rng.uniform(-0.02, 0.02))
            roll, pitch, yaw = rng.uniform(-1.2, 1.2), rng.uniform(-1.2, 1.2), rng.uniform(-3, 3)
            R = Rotation.from_euler("xyz", [roll, pitch, yaw]).as_matrix()
            a = _restoring_forces(roll, pitch, V.mass_kg, p.net_buoyancy_z, p.cg_cb_offset_z,
                                  cg_cb_offset_x=p.cg_cb_offset_x, restoring=restoring)
            b = _restoring_forces_from_rotation_matrix(R, V.mass_kg, p.net_buoyancy_z, p.cg_cb_offset_z,
                                                       cg_cb_offset_x=p.cg_cb_offset_x, restoring=restoring)
            assert np.allclose(a, b, atol=1e-10)
            v = rng.normal(0, 0.3, 6)
            tau = rng.normal(0, 5, 6)
            ref = compute_acceleration(p, veh, v, tau, roll, pitch)[0]
            fast = FastDynamics(p, veh).acceleration_trig(list(v), list(tau), math.sin(roll), math.cos(roll),
                                                         math.sin(pitch), math.cos(pitch))
            rot = compute_acceleration_from_rotation_matrix(p, veh, v, tau, R)[0]
            assert np.allclose(ref, fast, atol=1e-9) and np.allclose(ref, rot, atol=1e-9)


def test_simplified_is_todays_model_and_exact_rights_with_the_buoyancy():
    p = replace(P0, net_buoyancy_z=5.0)
    today = _restoring_forces(0.2, -0.1, V.mass_kg, 5.0, 0.02)
    assert np.array_equal(_restoring_forces(0.2, -0.1, V.mass_kg, 5.0, 0.02, restoring="simplified"), today)
    exact = _restoring_forces(0.2, -0.1, V.mass_kg, 5.0, 0.02, restoring="exact")
    W = V.mass_kg * G
    assert np.allclose(exact[:3], today[:3]) and np.allclose(exact[3:], today[3:] * (W + 5.0) / W)
    assert righting_weight(V.mass_kg, 0.0, "exact") == righting_weight(V.mass_kg, 0.0)   # neutral: the same
    # a fitted offset absorbs it: offset x B / W in today's model is the exact model with the true offset
    absorbed = replace(p, cg_cb_offset_z=0.02 * (W + 5.0) / W)
    assert np.allclose(_acc(absorbed, V, 0.3, 0.2), _acc(p, replace(V, restoring="exact"), 0.3, 0.2), atol=1e-12)


def test_the_description_says_which_and_why(tmp_path):
    import yaml
    raw = yaml.safe_load(open("vehicle_spec.yaml"))
    for block, ok in (({"restoring": "exact", "source": "CG and CB measured on the bench"}, True),
                      ({"restoring": "exact"}, False), ({"restoring": "exact", "source": "x", "cb": 1}, False)):
        path = tmp_path / "s.yaml"
        yaml.safe_dump({**raw, "hydrostatics": block}, open(path, "w"))
        if ok:
            assert load_vehicle_spec(str(path)).vehicle.restoring == "exact"
        else:
            with pytest.raises(ValueError, match="hydrostatics"):
                load_vehicle_spec(str(path))
    with pytest.raises(ValueError, match="restoring must be"):
        VehicleConstants(11.2, restoring="exactly").validate()


def _saved(tmp_path, restoring):
    import yaml
    p = replace(P0, net_buoyancy_z=8.0)
    doc = {"vehicle_mass_kg": float(V.mass_kg), "parameters": {n: float(getattr(p, n)) for n in p.param_names}}
    if restoring == "exact":
        doc["vehicle_restoring"] = restoring
    f = tmp_path / f"{restoring}.yaml"
    f.write_text(yaml.safe_dump(doc))
    return p, str(f)


@pytest.mark.parametrize("restoring", ["simplified", "exact"])
def test_a_saved_calibration_carries_its_mode_to_the_simulators(tmp_path, monkeypatch, restoring):
    """The tools that read calibrated_parameters.yaml without a vehicle description rebuild the same model: the HoloOcean
    class, and "Strathe's own model" in every export and fit report."""
    from types import SimpleNamespace
    from simfit import runner
    from simfit.adapters.holoocean import strathe_fossen_source
    from stonefish_export import load_calibration, saved_restoring
    p, f = _saved(tmp_path, restoring)
    assert saved_restoring(f) == restoring and load_calibration(f)[1] == V.mass_kg
    seen = []
    monkeypatch.setattr(runner.core, "strathe_free_run", lambda q, veh, *a: seen.append(veh))
    monkeypatch.setattr(runner.core, "score", lambda rw, preds: {})
    runner._strathe_own({}, [(SimpleNamespace(actuators=None), [(0, 10)])], f, None)
    assert [v.restoring for v in seen] == [restoring]
    starts = []
    import simfit.sensors
    monkeypatch.setattr(simfit.sensors, "set_starts", lambda runs, q, veh, noise: starts.append(veh))
    runner._physics_starts([SimpleNamespace(channels={})], p, V.mass_kg, None, saved_restoring(f))
    assert [v.restoring for v in starts] == [restoring]
    ns = {}
    exec(strathe_fossen_source(p, V.mass_kg, [0, 0, 0], None, saved_restoring(f)), ns)
    assert ns["RESTORING"] == restoring


def test_the_holoocean_export_carries_the_mode(tmp_path):
    """runner sets the adapter's restoring from the calibration before export_values; the class it writes rights with it."""
    import inspect
    from types import SimpleNamespace
    from simfit import runner
    from simfit.adapters.holoocean import HolooceanAdapter
    p, _ = _saved(tmp_path, "exact")
    got = {}
    for restoring in ("simplified", "exact"):
        me = SimpleNamespace(ref=[0, 0, 0], restoring=restoring)
        src = HolooceanAdapter.export_values(me, p, V.mass_kg, {}, [], 1025.0)[0]["__fossen_class__"]
        ns = {}
        exec(src, ns)
        got[restoring] = ns["RESTORING"]
    assert got == {"simplified": "simplified", "exact": "exact"}
    src = inspect.getsource(runner)
    assert src.count("adapter.restoring = saved_restoring(pfile)") == src.count("adapter.export_values(") == 2


def test_exact_mode_and_a_free_decays_righting_arm_are_refused(tmp_path):
    """A decay measures offset x weight; held in exact mode it would right with the buoyancy instead."""
    import yaml
    from run_calibration import free_decay_setup
    f = tmp_path / "free_decay.yaml"
    f.write_text(yaml.safe_dump({"hold": {"Kp": -1.0, "cg_cb_offset_z": 0.02}}))
    exact = replace(SPEC, vehicle=replace(V, restoring="exact"))
    with pytest.raises(ValueError, match="hydrostatics"):
        free_decay_setup(str(f), exact, P0)
    assert "cg_cb_offset_z" in free_decay_setup(str(f), SPEC, P0)["held"]
    f.write_text(yaml.safe_dump({"hold": {"Kp": -1.0}}))          # damping only: nothing to disagree about
    assert "Kp" in free_decay_setup(str(f), exact, P0)["held"]


def test_a_calibration_records_exact_mode_and_nothing_otherwise():
    import inspect
    import finalize_checkpoint
    import run_calibration
    for m in (run_calibration, finalize_checkpoint):
        assert '"vehicle_restoring"' in inspect.getsource(m) and '!= "simplified"' in inspect.getsource(m)


# ---- the offset in simulators that right with the buoyancy at the centre of buoyancy (Gazebo, Stonefish) -------------

NETS = (-20.0, 0.0, 5.0, 24.0)


def _buoyant(net, restoring_x=0.01):
    return replace(P0, net_buoyancy_z=net, cg_cb_offset_z=0.02, cg_cb_offset_x=restoring_x)


def _moment_of(buoyancy, cb_frd):
    """The moment about the CG of a buoyancy (N, straight up) at cb_frd from it, at roll, pitch: plain r x F."""
    def at(roll, pitch):
        R = Rotation.from_euler("ZYX", [0.3, pitch, roll]).as_matrix()      # body (forward-right-down) to world
        return np.cross(cb_frd, R.T @ np.array([0.0, 0.0, -buoyancy]))
    return at


def _strathe_moment(p, restoring):
    """What Strathe's equations put on the vehicle (g is on their left-hand side)."""
    return lambda roll, pitch: -_restoring_forces(roll, pitch, V.mass_kg, p.net_buoyancy_z, p.cg_cb_offset_z,
                                                  cg_cb_offset_x=p.cg_cb_offset_x, restoring=restoring)[3:]


def _same_moment(p, restoring, buoyancy, cb_frd, tol=1e-9):
    for roll, pitch in ((0.0, 0.0), (0.4, 0.0), (0.0, -0.5), (-1.1, 0.7), (2.0, 0.3)):
        assert _moment_of(buoyancy, cb_frd)(roll, pitch) == pytest.approx(_strathe_moment(p, restoring)(roll, pitch), abs=tol)


@pytest.mark.parametrize("net", NETS)
def test_the_offset_for_a_buoyancy_at_the_cb_keeps_the_calibrations_moment(net):
    p, W = _buoyant(net), V.mass_kg * G
    for restoring in ("simplified", "exact"):
        x, z, scale = cb_offset_for_buoyancy(p, V.mass_kg, restoring)
        _same_moment(p, restoring, W + net, [-x, 0.0, -z], 1e-12)
        if restoring == "exact" or net == 0.0:   # nothing to convert
            assert (x, z, scale) == (p.cg_cb_offset_x, p.cg_cb_offset_z, 1.0)
        else:
            assert scale == pytest.approx(W / (W + net), rel=1e-12)


@pytest.mark.parametrize("net", NETS)
@pytest.mark.parametrize("restoring", ["simplified", "exact"])
def test_gazebos_exported_righting_moment_is_the_calibrations(net, restoring):
    import os
    from simfit.adapters.gazebo import GazeboAdapter
    world = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "simulators", "gazebo", "example", "world.sdf")
    p, ref, rho = _buoyant(net), (-0.3, 0.1, 0.05), 1025.0
    ad = GazeboAdapter(world, tool=["unused"], ref=ref)
    ad.restoring = restoring
    info = {"collisions": [{"name": "hull", "type": "box", "volume": 0.01, "center_flu": [0.1, 0, 0.02]}]}
    v, notes = ad.export_values(p, V.mass_kg, info, [], rho)
    cb_flu = np.array([0.1, 0, 0.02]) + v["collision_shift"] - np.array([ref[0], -ref[1], -ref[2]])   # from the CG
    _same_moment(p, restoring, v["buoyancy_scale"] * 0.01 * rho * G, cb_flu * [1, -1, -1])
    converted = restoring == "simplified" and net != 0.0
    assert any("times weight / buoyancy" in n for n in notes) == converted
    if not converted:
        assert cb_flu == pytest.approx([-p.cg_cb_offset_x, 0.0, p.cg_cb_offset_z], abs=1e-12)


def test_gazebo_without_a_known_volume_moves_nothing():
    import os
    from simfit.adapters.gazebo import GazeboAdapter
    world = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "simulators", "gazebo", "example", "world.sdf")
    v, notes = GazeboAdapter(world, tool=["unused"]).export_values(_buoyant(24.0), V.mass_kg, {"collisions": [
        {"name": "hull", "type": "mesh", "volume": 0, "center_flu": [0, 0, 0]}]}, [], 1000.0)
    assert "collision_shift" not in v and "buoyancy_scale" not in v
    assert any("centre of buoyancy not carried" in n for n in notes)
