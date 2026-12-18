"""
The tether (tether.py): a cable that drives the vehicle. Its statics and drag against hand calculations, that all three
engines feel the same pull inside their sub-steps (position, attitude, outside the thrusters' lag), that arena and
fleet take it from a file, and that nothing changes without one.
"""
import math
import os

import numpy as np
import pytest
import yaml
from scipy.spatial.transform import Rotation

from arena_core import ArenaCore
from dynamics_model import CalibrationParameters, SimulationConfig, VehicleConstants
from fast_dynamics import FastCore
from tether import Tether, TetherConfig, load_tether

I3 = np.eye(3)


def params(**kw):
    d = dict(Ieff_roll=0.3, Ieff_pitch=0.35, Ieff_yaw=0.4, Xu=-10, Yv=-20, Zw=-25, Kp=-3, Mq=-3, Nr=-3, Xuu=-20, Yvv=-40,
             Zww=-50, Kpp=-1, Mqq=-1, Nrr=-1, Xu_dot=5, Yv_dot=10, Zw_dot=15, net_buoyancy_z=0.0, cg_cb_offset_z=0.03)
    d.update(kw)
    return CalibrationParameters(**d)


def core(cls, p=None, tether=None, **sim):
    c = cls(p or params(), VehicleConstants(mass_kg=11.2), SimulationConfig(**{"dt": 0.1, "physics_dt": 0.005, **sim}))
    if tether is not None:
        c.tether = Tether(tether)
    c.reset()
    return c


def engines():
    out = [FastCore, ArenaCore]
    try:
        from mujoco_backend import MuJoCoArenaCore
        out.append(MuJoCoArenaCore)
    except ImportError:
        pass
    return out


def state(c):
    return np.asarray(c.state.position), np.asarray(c.state.nu), c.state.orientation


# ---- the cable itself

def test_a_taut_cable_stretches_by_its_stiffness_and_carries_its_weight():
    t = Tether(TetherConfig((0, 0, 0), 5.0, weight_in_water_n_per_m=2.0, axial_stiffness_n=43000))
    end = np.array([0, 0, 5.01])
    t.reset(end, I3)
    for _ in range(4000):
        f = t.step(end, 0.005)
    assert (t.tension_n + t.anchor_tension_n) / 2 == pytest.approx(43000 * 0.01 / 5, rel=1e-3)
    assert t.anchor_tension_n - t.tension_n == pytest.approx(2.0 * 5 * 11 / 12, rel=1e-3)   # 11 of 12 spans hang free
    assert f[2] == pytest.approx(-t.tension_n) and abs(f[0]) < 1e-9


def test_a_slack_neutral_cable_at_rest_does_not_pull():
    t = Tether(TetherConfig((0, 0, -5), 9.0))
    for _ in range(400):
        f = t.wrench(np.zeros(3), I3, np.zeros(6), 0.005, None, np.eye(6) / 12)
    assert np.allclose(f, 0, atol=1e-9)


def test_a_current_bows_a_held_cable_to_the_tension_drag_gives():
    """A nearly straight cable across a steady flow is a parabola: T = q L^2 / (8 sag), sag from its spare length."""
    c = TetherConfig((0, 0, 0), 10.05, drag_normal=1.2, segments=40)
    t = Tether(c)
    end = np.array([10.0, 0, 0])
    t.reset(end, I3)
    U = 0.5
    for _ in range(12000):
        t.step(end, 0.005, np.array([0.0, U, 0.0]))
    q = 0.5 * c.water_density * c.drag_normal * c.diameter_m * U ** 2
    sag = math.sqrt(3 * 10.0 * (0.05 + 10.0 * t.tension_n / c.axial_stiffness_n) / 8)      # its stretch is spare length too
    assert t.x[:, 1].max() == pytest.approx(sag, rel=0.01)
    assert t.tension_n == pytest.approx(q * 10.0 ** 2 / (8 * sag), rel=0.02)


def test_the_answer_does_not_depend_on_the_step():
    out = []
    for dt in (0.01, 0.005, 0.0025):
        t = Tether(TetherConfig((0, 0, -4), 6.0))
        t.reset(np.array([2.0, 0, 0]), I3)
        pull = 0.0
        for k in range(int(round(12 / dt))):
            s = k * dt
            pull += dt * t.step(np.array([2 + 2.35 * math.sin(0.5 * s), 0, 0]), dt)[0]
        out.append(pull)
    assert out[0] == pytest.approx(out[2], rel=0.05) and out[1] == pytest.approx(out[2], rel=0.03)


# ---- it drives the vehicle, the same in every engine

@pytest.mark.parametrize("cls", engines())
def test_the_vehicle_is_stopped_where_the_cable_runs_out(cls):
    cfg = TetherConfig((0, 0, 0), 3.0)
    free, held = core(cls), core(cls, tether=cfg)
    for _ in range(300):
        free.step([20, 0, 0, 0, 0, 0])
        held.step([20, 0, 0, 0, 0, 0])
    assert state(free)[0][0] > 10
    assert state(held)[0][0] == pytest.approx(3.0, abs=0.03)
    assert held.tether.tension_n == pytest.approx(20, abs=0.5)      # it balances the thrust
    assert np.linalg.norm(state(held)[1][:3]) < 0.02


@pytest.mark.parametrize("cls", engines())
def test_the_pull_turns_the_vehicle_until_its_attachment_faces_the_anchor(cls):
    """Attached at the stern and pulled sideways, it weathervanes: the stern ends up towards the anchor."""
    cfg = TetherConfig((0, -2.0, 0), 1.9, attach_m=(-0.2, 0, 0))
    c = core(cls, tether=cfg)
    for _ in range(600):
        c.step([0.0] * 6)
        c.tether._anchor = c.tether._anchor + np.array([0, -0.01, 0])   # drawn in steadily
    pos, _, R = state(c)
    stern = R.apply([-1, 0, 0])
    to_anchor = c.tether._anchor - pos
    assert stern @ to_anchor / np.linalg.norm(to_anchor) > 0.98


def test_every_engine_gives_the_same_tethered_motion():
    cfg = TetherConfig((0, 0, -2), 3.0, attach_m=(-0.15, 0.05, 0))
    rng = np.random.default_rng(0)
    cs = [core(k, tether=cfg) for k in engines()]
    for _ in range(120):
        tau = np.array([18, 4, 2, 0, 0, 0.4]) * rng.uniform(0.3, 1.0, 6)
        for c in cs:
            c.step(tau)
    p0, v0, R0 = state(cs[0])
    for c in cs[1:]:
        p, v, R = state(c)
        assert np.allclose(p, p0, atol=0.02) and np.allclose(v, v0, atol=0.03)
        assert (R.inv() * R0).magnitude() < math.radians(1.5)


@pytest.mark.parametrize("cls", engines())
def test_the_pull_is_not_lagged_with_the_thrusters(cls):
    """A long thruster lag delays commands, not the cable: from rest with no thrust, a stretched cable accelerates the
    vehicle the same with and without it."""
    cfg = TetherConfig((-2.0, 0, 0), 1.99, axial_stiffness_n=2000)
    a, b = core(cls, tether=cfg), core(cls, params(thruster_time_constant_s=5.0), tether=cfg)
    for _ in range(5):
        a.step([0.0] * 6)
        b.step([0.0] * 6)
    assert state(a)[0][0] < -1e-4
    assert np.allclose(state(a)[0], state(b)[0], atol=1e-12)


@pytest.mark.parametrize("cls", engines())
def test_a_very_stiff_cable_stays_stable(cls):
    c = core(cls, tether=TetherConfig((0, 0, 0), 2.0, axial_stiffness_n=5e5))
    for k in range(400):
        c.step([60 if k % 40 < 25 else -40, 10, 0, 0, 0, 0])
        assert np.linalg.norm(state(c)[0]) < 2.1


@pytest.mark.parametrize("cls", engines())
def test_reset_lays_the_cable_out_again(cls):
    c = core(cls, tether=TetherConfig((0, 0, 0), 3.0))
    runs = []
    for _ in range(2):
        c.reset()
        for _ in range(80):
            c.step([20, 3, 0, 0, 0, 0])
        runs.append(np.concatenate(state(c)[:2]))
    assert np.array_equal(runs[0], runs[1])


# ---- arena and fleet

def test_arena_takes_a_tether_and_reports_the_pull():
    from arena import Arena
    veh = VehicleConstants(mass_kg=11.2)
    env = Arena(params(), veh, task="waypoint", fixed_waypoint=(6, 0, 0), tether=TetherConfig((0, 0, 0), 2.0))
    env.reset(seed=0)
    for _ in range(200):
        _, _, _, _, info = env.step(np.array([0.6, 0, 0, 0, 0, 0]))
    assert info["position"][0] < 2.05 and info["tether_tension_n"] > 10
    free = Arena(params(), veh, task="waypoint", fixed_waypoint=(6, 0, 0))
    free.reset(seed=0)
    assert "tether_tension_n" not in free.step(np.zeros(6))[4]


@pytest.mark.parametrize("backend", ["stand_in", "mujoco"])
def test_fleet_tethers_only_the_vehicle_that_has_one(backend):
    if backend == "mujoco":
        pytest.importorskip("mujoco")
    from fleet_env import FleetConfig, FleetSim
    cfg = FleetConfig(dynamics_backend=backend, initial_separation_range=(4.0, 4.0),
                      initial_closing_speed_range=(0.0, 0.0), tethers=[TetherConfig((0, 0, 0), 1.0), None])
    sim = FleetSim(params(), VehicleConstants(mass_kg=11.2), cfg)
    sim.reset(1, initial_separation=4.0, closing_speed=0.0)
    for _ in range(60):
        sim.step([np.array([-0.6, 0, 0, 0, 0, 0]), np.array([0.6, 0, 0, 0, 0, 0])])
    assert np.linalg.norm(sim.cores[0].position_array()) < 1.05
    assert sim.cores[1].tether is None and sim.cores[1].position_array()[0] > 6


def test_files_and_mistakes(tmp_path):
    f = tmp_path / "t.yaml"
    f.write_text(yaml.safe_dump({"tether": [None, {"anchor_m": [0, 0, -5], "length_m": 12}]}))
    a, b = load_tether(str(f), 2)
    assert a is None and b.length_m == 12 and TetherConfig.from_dict(b.to_dict()) == b
    assert load_tether(None, 2) == [None, None]
    assert load_tether({"anchor_m": [0, 0, 0], "length_m": 3}, 2)[1].length_m == 3
    for bad, msg in (({"length_m": 3}, "needs anchor_m"), ({"anchor_m": [0, 0], "length_m": 3}, "3 finite numbers"),
                     ({"anchor_m": [0, 0, 0], "length_m": -1}, "above 0"),
                     ({"anchor_m": [0, 0, 0], "length_m": 3, "colour": 1}, "unknown tether key"),
                     ({"anchor_m": [0, 0, 0], "length_m": 3, "segments": 1}, "from 2 to 60")):
        with pytest.raises(ValueError, match=msg):
            TetherConfig.from_dict(bad)
    with pytest.raises(ValueError, match="one entry per vehicle"):
        load_tether([None], 2)


# ---- what TETHER_MATH.md proves, checked (stress/prove_tether.py does it on hundreds of random vehicles and cables)

@pytest.mark.parametrize("end", [(3.0, 0, 0), (0, 0, 4.0), (0, 0, -4.0), (1.0, 2.0, -3.0), (0, 0, 0)])
@pytest.mark.parametrize("segments", [4, 11, 12])
def test_a_cable_starts_slack_wherever_the_vehicle_is(end, segments):
    t = Tether(TetherConfig((0, 0, 0), 5.0, segments=segments))
    t.reset(np.array(end), I3)
    assert np.linalg.norm(np.diff(t.x, axis=0), axis=1).max() <= 5.0 / segments * (1 + 1e-9)
    assert np.allclose(t.x[0], 0) and np.allclose(t.x[-1], end)


def test_claim_1_the_solver_lands_on_the_exact_answer():
    rng = np.random.default_rng(1)
    t = Tether(TetherConfig((0, 0, 0), 6.0, axial_stiffness_n=1e6))
    c = core(FastCore, tether=t.config)
    for _ in range(100):
        c.step(rng.normal(0, 40, 6) * [1, 1, 1, .05, .05, .05])
    assert c.tether.worst_error_m < 1e-8


def test_claim_2_a_tether_never_adds_energy():
    """Wound up by thrust, then let go: kinetic + elastic energy only falls, to the solver's precision."""
    for ea in (500.0, 5e4, 5e6):
        c = core(FastCore, params(cg_cb_offset_z=0.0), tether=TetherConfig((0, 0, 0), 3.0, axial_stiffness_n=ea))
        for _ in range(60):
            c.step([40, 10, 0, 0, 0, 0])
        E = []
        for _ in range(200):
            c.step([0.0] * 6)
            t, nu = c.tether, np.array(c.nu)
            s = np.maximum(np.linalg.norm(np.diff(t.x, axis=0), axis=1) - t._l, 0)
            E.append(0.5 * nu @ np.array(c.dyn.M) @ nu + 0.5 * t._m * np.sum(t.v[1:-1] ** 2) + 0.5 * np.sum(s ** 2 / t._compliance))
        assert np.max(np.diff(E)) < 1e-3 * max(E)
        assert E[-1] < 0.2 * E[0]


def test_claim_5_a_tiny_slim_vehicle_on_an_off_axis_cable_stays_stable():
    """3 kg with almost no roll inertia: the fixed sub-step alone blew up here."""
    p = params(Ieff_roll=0.004, Kp=-1.0, Kpp=-1.8, Xu_dot=0.3, Yv_dot=3, Zw_dot=3, cg_cb_offset_z=0.008)
    for cls in engines():
        c = cls(p, VehicleConstants(mass_kg=3.0), SimulationConfig(dt=0.1, physics_dt=0.005))
        c.tether = Tether(TetherConfig((0, 0, 0), 2.0, attach_m=(0.2, 0.04, 0.04), axial_stiffness_n=1e5))
        c.reset()
        for k in range(200):
            c.step([8, -6 if k % 30 < 15 else 6, 3, 0, 0, 0])
        assert np.linalg.norm(state(c)[0]) < 2.5


def test_a_loaded_vehicle_on_a_tether_moves_the_same_in_every_engine():
    import payload as pl
    from test_payload import OFFSIDE, _params
    out, m, rg, rep = pl.apply_payload(_params(), 11.2, *pl.load_payload(OFFSIDE))
    cfg = TetherConfig((0, 0, 0), 3.0, attach_m=tuple(np.array([-0.2, 0, 0]) - rg))
    ends = []
    for cls in engines():
        c = cls(out, VehicleConstants(mass_kg=m, loaded=rep["loaded"]), SimulationConfig(dt=0.1, physics_dt=0.005))
        c.tether = Tether(cfg)
        c.reset()
        for k in range(100):
            c.step([25, 5 * np.sin(k / 9), 8, 0, 0, 0.5])
            assert np.linalg.norm(c.tether.x[-1]) < 3.01
        ends.append(state(c)[0])
    assert all(np.allclose(e, ends[0], atol=0.02) for e in ends)


def _held_log(mass, hold, push, length=6.0, dt=0.1, seed=3, tethered=True):
    """A vehicle pushing out along x and back on a give-y cable, 1 cm of position noise: (t, end, thrust)."""
    rng, h = np.random.default_rng(seed), 0.005
    x, v, f, rows, drag = 4.0, 0.0, 0.0, [], push / 0.8 ** 2
    for k in range(int(120 / h)):
        if k % int(8 / h) == 0:
            f = push * rng.uniform(0.4, 1.0) * (1 if rng.random() < 0.75 else -0.5)
        pull = hold * max(x - length, 0.0) if tethered else 0.0
        go = f if tethered else push * (0.5 - 0.25 * (x - 4.0))   # free: it hovers about a point
        v += h * (go - drag * abs(v) * v - pull) / mass
        x += h * v
        if k % int(dt / h) == 0:
            rows.append([k * h, x, go])
    a = np.array(rows)
    end = np.zeros((len(a), 3))
    end[:, 0] = a[:, 1]
    thrust = np.zeros_like(end)
    thrust[:, 0] = a[:, 2]
    return a[:, 0], end + rng.normal(0, 0.01, end.shape), thrust


@pytest.mark.parametrize("mass, hold, push", [(20, 100, 40), (60, 160, 70), (400, 800, 350)])
def test_claim_6_the_length_and_the_give_are_read_from_the_thrust(mass, hold, push):
    from tether import read_cable
    t, end, thrust = _held_log(mass, hold, push)
    free = read_cable(t, end, np.zeros(3), thrust, axial_stiffness_n=1e9)
    assert abs(free["length_m"] - 6.0) < 0.08
    assert 0.75 < free["anchor_stiffness_n_per_m"] / hold < 1.3
    told = read_cable(t, end, np.zeros(3), thrust, hold_n_per_m=hold, axial_stiffness_n=1e9)
    assert abs(told["length_m"] - 6.0) < 0.06 and told["anchor_stiffness_n_per_m"] == hold
    sized = read_cable(t, end, np.zeros(3), thrust, length_m=6.0, axial_stiffness_n=1e9)
    assert sized["length_m"] == 6.0 and 0.8 < sized["anchor_stiffness_n_per_m"] / hold < 1.25
    # the furthest point less a constant, which this replaced, isn't good enough on a vehicle that pulls harder
    assert free["furthest_m"] - 6.0 > 0.25


def test_a_cable_that_never_went_taut_is_refused_not_guessed():
    from tether import read_cable
    t, end, thrust = _held_log(60, 160, 70, tethered=False)
    with pytest.raises(ValueError):
        read_cable(t, end, np.zeros(3), thrust)
    with pytest.raises(ValueError, match="too short"):
        read_cable(t[:50], end[:50], np.zeros(3), thrust[:50])


def test_ingest_reads_the_cable_from_the_log_or_says_why_it_cannot(tmp_path):
    import pandas as pd
    from data_ingestion import IngestError, IngestSpec, convert_file
    zero = {c: "zero" for c in ("Fy", "Fz", "Tx", "Ty", "Tz")}
    spec = IngestSpec(**{
        "vehicle": "x", "source": {"files": "*.csv"}, "time": {"column": "t", "unit": "s"}, "resample_hz": 10,
        "session_date": {"from": "filename", "pattern": "(\\d{4}-\\d{2}-\\d{2})", "format": "%Y-%m-%d"},
        "body_velocity": {"columns": {"u": "u", **{c: "zero" for c in "vwpqr"}}},
        "orientation": {"quaternion": {"x": "zero", "y": "zero", "z": "zero", "w": "one"}},
        "wrench": {"columns": {"Fx": "fx", **zero}}, "skip_checks": ["force_direction", "orientation_vs_position"],
        "tether": {"cable": {"length_m": "from_positions"}, "position": {"x": "x", "y": "y", "z": "z"},
                   "anchor_m": [0, 0, 0], "attach_m": [-0.2, 0, 0]}})
    for tethered in (True, False):
        t, end, thrust = _held_log(60, 160, 70, tethered=tethered)
        path = str(tmp_path / f"2025-01-0{1 + tethered}.csv")
        pd.DataFrame({"t": t, "x": end[:, 0] + 0.2, "y": end[:, 1], "z": end[:, 2], "u": np.gradient(end[:, 0], t),
                      "fx": thrust[:, 0], "zero": 0.0, "one": 1.0}).to_csv(path, index=False)
        known = spec.model_copy(deep=True)
        known.tether.cable = {"length_m": 6.0}
        told = convert_file(known, path)[1]
        if tethered:
            assert 110 < told["tether"]["hold_n_per_m"] < 220
        else:
            assert any("taken as rigid" in w for w in told["warnings"])
        if tethered:
            report = convert_file(spec, path)[1]
            got = report["tether"]
            assert abs(got["length_from_positions_m"] - 6.0) < 0.08 and 110 < got["hold_n_per_m"] < 220
            pull = 160 * np.maximum(end[:, 0] - 6.0, 0)
            assert abs(got["mean_pull_n"] / pull.mean() - 1) < 0.25
            assert any("what holds it as giving" in w for w in report["warnings"])
        else:
            with pytest.raises(IngestError, match="can't be read from this recording"):
                convert_file(spec, path)


def test_claim_7_a_scale_error_in_the_thrust_leaves_the_length_and_scales_the_pull():
    from tether import read_cable
    t, end, thrust = _held_log(60, 160, 70)
    one = read_cable(t, end, np.zeros(3), thrust, axial_stiffness_n=1e12)
    for s in (0.7, 1.5):
        got = read_cable(t, end, np.zeros(3), s * thrust, axial_stiffness_n=1e12)
        assert abs(got["length_m"] - one["length_m"]) < 1e-3
        assert abs(got["anchor_stiffness_n_per_m"] / one["anchor_stiffness_n_per_m"] / s - 1) < 5e-3


def test_claim_8_the_drag_error_stays_under_its_bound_and_falls_when_the_taut_stretches_are_cut():
    rng = np.random.default_rng(0)
    for _ in range(200):
        n = 400
        v, a = rng.normal(0, 0.4, n), rng.normal(0, 0.3, n)
        Phi, T = np.stack([a, v], 1), np.where(rng.random(n) < 0.4, rng.uniform(10, 60, n), rng.uniform(0, 2, n)) * np.sign(v)
        e = 0.3 * T * np.sign(rng.normal(0.5, 1, n))                       # the modelled pull is up to 30% wrong, with a bias
        err = np.linalg.lstsq(Phi, e, rcond=None)[0]
        assert np.linalg.norm(err) <= np.linalg.norm(e) / np.linalg.svd(Phi, compute_uv=False)[-1] * (1 + 1e-9)
        keep = np.abs(T + e) <= 5
        cut = np.linalg.lstsq(Phi[keep], e[keep], rcond=None)[0]
        bound = np.sqrt(keep.sum()) * 0.3 * 5 / 0.7 / np.linalg.svd(Phi[keep], compute_uv=False)[-1]
        assert np.linalg.norm(cut) <= bound * (1 + 1e-9)


def test_claim_9_roll_driven_only_by_its_autopilot_fits_a_whole_line_of_vehicles():
    rng = np.random.default_rng(0)
    phi, p = rng.normal(0, 0.05, 500), rng.normal(0, 0.1, 500)
    loop = np.stack([-30 * phi - 3 * p, -phi, -p], 1)                     # columns of g, c, d
    s = np.linalg.svd(loop / np.linalg.norm(loop, axis=0), compute_uv=False)
    assert s[-1] < 1e-12 * s[0]                                            # one direction can't be seen at all
    stick = loop + np.outer(rng.normal(0, 1.0, 500), [1, 0, 0])            # a pilot who moves the stick breaks the tie
    assert np.linalg.svd(stick / np.linalg.norm(stick, axis=0), compute_uv=False)[-1] > 0.05


def test_the_taut_stretches_can_be_cut_and_the_rest_is_still_corrected(tmp_path):
    import pandas as pd
    from data_ingestion import IngestSpec, convert_file, split_excluded
    t, end, thrust = _held_log(60, 160, 70)
    pull = 160 * np.maximum(end[:, 0] - 6.0, 0)
    path = str(tmp_path / "2025-01-01.csv")
    pd.DataFrame({"t": t, "x": end[:, 0], "y": end[:, 1], "z": end[:, 2], "u": np.gradient(end[:, 0], t), "fx": thrust[:, 0], "T": pull,
                  "zero": 0.0, "one": 1.0}).to_csv(path, index=False)
    base = {"vehicle": "x", "source": {"files": "*.csv"}, "time": {"column": "t", "unit": "s"}, "resample_hz": 10,
            "session_date": {"from": "filename", "pattern": "(\\d{4}-\\d{2}-\\d{2})", "format": "%Y-%m-%d"},
            "body_velocity": {"columns": {"u": "u", **{c: "zero" for c in "vwpqr"}}},
            "orientation": {"quaternion": {"x": "zero", "y": "zero", "z": "zero", "w": "one"}},
            "wrench": {"columns": {"Fx": "fx", **{c: "zero" for c in ("Fy", "Fz", "Tx", "Ty", "Tz")}}},
            "skip_checks": ["force_direction", "orientation_vs_position"]}
    tie = {"tension_column": "T", "position": {"x": "x", "y": "y", "z": "z"}, "anchor_m": [0, 0, 0]}
    whole = convert_file(IngestSpec(**base, tether=tie), path)[0]
    out, report = convert_file(IngestSpec(**base, tether={**tie, "drop_above_n": 5.0}), path)
    kept = split_excluded(out, 10.0, 2.0)
    assert 0.1 < report["tether"]["share_dropped"] < 0.9 and report["excluded_by_rule"]["tether drop_above_n"] > 0
    assert sum(len(k) for k in kept) < len(whole)
    assert list(whole.columns) == [c for c in out.columns if c in whole.columns] and len(whole) == len(out)   # nothing else changed
    assert np.allclose(whole["Fx"], out["Fx"])                                                                   # still corrected
    near = np.array([pull[max(0, i - 4):i + 5].max() > 5 for i in range(len(pull))])
    dropped = out[[c for c in out.columns if c not in whole.columns][0]].to_numpy(dtype=bool)
    assert dropped[near[:len(dropped)]].all()


def test_the_unseen_rigs_simulator_puts_nothing_but_the_cable_in_the_pull():
    pytest.importorskip("mujoco")
    import sys

    import mujoco
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stress"))
    import tether_rigs as rigs
    c = rigs.rig(np.random.default_rng([1, 0]))
    free = rigs.fly(c, 0, tethered=False, seconds=20)
    assert np.abs(free[["px", "py", "pz"]].to_numpy()).max() < 1e-4 * c["push"]   # its viscosity leaves 7 parts in a million
    m, d, rov = rigs.model(c, False)
    d.qvel[0] = 0.4
    mujoco.mj_forward(m, d)
    assert np.abs(d.qfrc_fluid[:6]).max() < 1e-3           # MuJoCo adds no drag of its own to the vehicle
    tied = rigs.fly(c, 0, seconds=40)
    assert np.linalg.norm(tied[["px", "py", "pz"]].to_numpy(), axis=1).max() > 0.3 * c["push"]


def _still_log(hold=160.0, length=6.0, push=70.0, seed=5):
    """A pilot who flies out and leans on the cable at full thrust: distance and thrust hardly change while it's taut."""
    rng, h = np.random.default_rng(seed), 0.005
    x, v, rows = 4.0, 0.0, []
    for k in range(int(120 / h)):
        t = k * h
        f = push if t % 40 < 30 else -0.4 * push
        v += h * (f - push / 0.64 * abs(v) * v - 20 * v * (x > length) - hold * max(x - length, 0.0)) / 60
        x = max(x + h * v, 3.0)
        if k % 20 == 0:
            rows.append([t, x + rng.normal(0, 0.01), f * (1 + rng.normal(0, 0.01))])
    a = np.array(rows)
    z = np.zeros(len(a))
    return a[:, 0], np.stack([a[:, 1], z, z], 1), np.stack([a[:, 2], z, z], 1)


def test_one_give_for_the_rig_reads_recordings_that_cannot_show_it_themselves(tmp_path):
    import pandas as pd
    from data_ingestion import IngestError, IngestSpec, ingest
    from tether import read_cable
    t, end, thrust = _still_log()
    got = read_cable(t, end, np.zeros(3), thrust, hold_n_per_m=160, axial_stiffness_n=1e9, shared=True)
    assert abs(got["length_m"] - 6.0) < 0.05 and got["anchor_stiffness_n_per_m"] == 160
    for seed in range(5):                                         # a give from elsewhere isn't a reason to see a cable
        with pytest.raises(ValueError):
            read_cable(*(lambda a: (a[0], a[1], np.zeros(3), a[2]))(_held_log(60, 160, 70, tethered=False, seed=seed)),
                       hold_n_per_m=160, shared=True)
    logs = tmp_path / "logs"
    logs.mkdir()

    def write(name, log):
        t, end, thrust = log
        pd.DataFrame({"t": t, "x": end[:, 0], "y": 0.0, "z": 0.0, "u": np.gradient(end[:, 0], t), "fx": thrust[:, 0], "zero": 0.0,
                      "one": 1.0}).to_csv(logs / name, index=False)
    write("2025-01-01_tied_a.csv", _held_log(60, 160, 70))
    write("2025-01-01_tied_b.csv", _held_log(60, 160, 70, seed=4))
    write("2025-01-01_tied_c.csv", _still_log())
    write("2025-01-02_free.csv", _held_log(60, 160, 70, tethered=False))
    base = {"vehicle": "x", "source": {"files": str(logs / "*.csv")}, "time": {"column": "t", "unit": "s"}, "resample_hz": 10,
            "session_date": {"from": "filename", "pattern": "(\\d{4}-\\d{2}-\\d{2})", "format": "%Y-%m-%d"},
            "body_velocity": {"columns": {"u": "u", **{c: "zero" for c in "vwpqr"}}},
            "orientation": {"quaternion": {"x": "zero", "y": "zero", "z": "zero", "w": "one"}},
            "wrench": {"columns": {"Fx": "fx", **{c: "zero" for c in ("Fy", "Fz", "Tx", "Ty", "Tz")}}},
            "skip_checks": ["force_direction", "orientation_vs_position"]}

    def tie(**k):
        return {"files": "_tied_", "position": {"x": "x", "y": "y", "z": "z"}, "anchor_m": [0, 0, 0],
                "cable": {"length_m": "from_positions", **k}}
    s = ingest(IngestSpec(**base, tether=tie(anchor_stiffness_n_per_m="shared")), str(tmp_path / "out"))
    give = s["tether_shared_give"]
    assert 110 < give["n_per_m"] < 220 and "2025-01-02_free.csv" not in str(give)
    read = [f["tether"] for f in s["files"] if "tether" in f]
    assert len(read) == 3 and all(r["hold_shared"] and r["hold_n_per_m"] == round(give["n_per_m"], 1) for r in read)
    assert all(abs(r["length_from_positions_m"] - 6.0) < 0.15 for r in read)
    with pytest.raises(ValueError, match="goes with length_m: from_positions"):
        IngestSpec(**base, tether={**tie(), "cable": {"length_m": 6.0, "anchor_stiffness_n_per_m": "shared"}})
    for f in ("2025-01-01_tied_a.csv", "2025-01-01_tied_b.csv", "2025-01-01_tied_c.csv"):
        write(f, _held_log(60, 160, 70, tethered=False))
    with pytest.raises(IngestError, match="no recording shows how much the rig gives"):
        ingest(IngestSpec(**base, tether=tie(anchor_stiffness_n_per_m="shared")), str(tmp_path / "out2"))


def test_a_recording_whose_cable_cannot_be_read_stops_ingest_unless_it_is_to_be_left_out(tmp_path):
    import pandas as pd
    from data_ingestion import IngestError, IngestSpec, ingest
    logs = tmp_path / "logs"
    logs.mkdir()

    def write(name, log):
        t, end, thrust = log
        pd.DataFrame({"t": t, "x": end[:, 0], "y": 0.0, "z": 0.0, "u": np.gradient(end[:, 0], t), "fx": thrust[:, 0], "zero": 0.0,
                      "one": 1.0}).to_csv(logs / name, index=False)
    write("2025-01-01_tied_a.csv", _held_log(60, 160, 70))
    write("2025-01-01_tied_b.csv", _held_log(60, 160, 70, tethered=False, seed=7))   # "tethered", but never taut
    write("2025-01-02_free.csv", _held_log(60, 160, 70, tethered=False))
    base = {"vehicle": "x", "source": {"files": str(logs / "*.csv")}, "time": {"column": "t", "unit": "s"}, "resample_hz": 10,
            "session_date": {"from": "filename", "pattern": "(\\d{4}-\\d{2}-\\d{2})", "format": "%Y-%m-%d"},
            "body_velocity": {"columns": {"u": "u", **{c: "zero" for c in "vwpqr"}}},
            "orientation": {"quaternion": {"x": "zero", "y": "zero", "z": "zero", "w": "one"}},
            "wrench": {"columns": {"Fx": "fx", **{c: "zero" for c in ("Fy", "Fz", "Tx", "Ty", "Tz")}}},
            "skip_checks": ["force_direction", "orientation_vs_position"]}
    for k in ({}, {"anchor_stiffness_n_per_m": "shared"}):
        tie = {"files": "_tied_", "position": {"x": "x", "y": "y", "z": "z"}, "anchor_m": [0, 0, 0],
               "cable": {"length_m": "from_positions", **k}}
        with pytest.raises(IngestError, match="unreadable: leave_out"):
            ingest(IngestSpec(**base, tether=tie), str(tmp_path / "stop"))
        out = tmp_path / ("left" + str(len(k)))
        s = ingest(IngestSpec(**base, tether={**tie, "unreadable": "leave_out"}), str(out))
        assert s["tether_left_out"] == ["2025-01-01_tied_b.csv"] and s["n_recordings"] == 2
        assert any("1 of 3 recordings left out" in w for w in s["warnings"])
        assert sorted(os.listdir(out)) == sorted([f["output"] for f in s["files"] if f["output"]] + ["ingest_report.json"])
        os.rename(logs / "2025-01-01_tied_b.csv", tmp_path / "aside.csv")     # the rest converts as if it weren't there
        same = tmp_path / ("same" + str(len(k)))
        ingest(IngestSpec(**base, tether=tie), str(same))
        for name in os.listdir(same):
            if name != "ingest_report.json":
                assert (out / name).read_bytes() == (same / name).read_bytes()
        os.rename(tmp_path / "aside.csv", logs / "2025-01-01_tied_b.csv")
    with pytest.raises(ValueError):
        IngestSpec(**base, tether={"files": "_tied_", "position": {"x": "x", "y": "y", "z": "z"}, "anchor_m": [0, 0, 0],
                                   "cable": {"length_m": "from_positions"}, "unreadable": "skip"})
