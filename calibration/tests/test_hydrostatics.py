"""Restoring forces (#100 Part 5): signs checked against hand-derived forces and moments, one formula in every copy,
and the exact righting moment (buoyancy, not weight, about the model's centre of gravity) opt-in."""
import math
from dataclasses import replace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from dynamics_model import (VehicleConstants, _restoring_forces, _restoring_forces_from_rotation_matrix,
                            compute_acceleration, compute_acceleration_from_rotation_matrix, righting_weight)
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
