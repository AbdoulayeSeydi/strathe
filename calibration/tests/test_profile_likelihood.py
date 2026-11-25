"""The profile likelihood (#100 Part 1): a quadratic cost gives back the interval it was scaled to, a skewed cost
gives uneven sides, and a calibration that isn't at its minimum is flagged."""
import numpy as np
import pytest

import profile_likelihood as PL


def _ctx(x_hat):
    x_hat = np.asarray(x_hat, dtype=float)
    return {"names": ["a", "b"], "free": np.array([True, True]), "full": x_hat.copy(),
            "lb": np.array([-10.0, -10.0]), "ub": np.array([10.0, 10.0])}


def _linear(x):
    """Small residuals (well under soft_l1's f_scale of 1), so the cost is quadratic; a and b correlated."""
    A = np.array([[1.0, 0.5], [0.2, 1.0], [0.3, -0.4]]) * 0.01
    return A @ (np.asarray(x) - np.array([1.0, 2.0]))


def test_a_quadratic_cost_gives_back_the_interval():
    p = PL.profile_value(_ctx([1.0, 2.0]), _linear, "a", se=0.5, nfev=50, log=lambda *_: None)
    assert p["ends"]["low"] == pytest.approx(1.0, abs=0.02)
    assert p["ends"]["high"] == pytest.approx(1.0, abs=0.02)
    assert p["ci95"] == pytest.approx([1.0 - PL.Z95 * 0.5, 1.0 + PL.Z95 * 0.5], abs=0.02)
    assert not p["lower_found"]


def test_a_skewed_cost_gives_uneven_sides():
    """The cost rises faster above the value than below it: the high side ends nearer."""
    def skewed(x):
        d = np.asarray(x) - np.array([1.0, 2.0])
        return 0.01 * np.array([d[0] + 0.4 * d[0] ** 2, d[1]])
    p = PL.profile_value(_ctx([1.0, 2.0]), skewed, "a", se=0.5, nfev=50, log=lambda *_: None)
    assert p["ends"]["high"] < 0.97 and (p["ends"]["low"] == "beyond" or p["ends"]["low"] > 1.03)


def test_not_at_the_minimum_is_flagged():
    """The calibrated a is one half-width above the minimum (1.0): the grid point at k = -1 lands on it."""
    p = PL.profile_value(_ctx([1.0 + PL.Z95 * 0.5, 2.0]), _linear, "a", se=0.5, nfev=50, log=lambda *_: None)
    assert p["lower_found"] and p["lower_by_share"] > 0.5


def test_a_grid_point_past_a_limit_is_clipped():
    ctx = _ctx([1.0, 2.0])
    ctx["ub"] = np.array([2.0, 10.0])
    p = PL.profile_value(ctx, _linear, "a", se=0.5, nfev=50, log=lambda *_: None)
    assert 2 in p["clipped"] and p["points"]["2"]["value"] == 2.0


def test_a_flat_cost_has_no_interval():
    p = PL.profile_value(_ctx([1.0, 2.0]), lambda x: np.array([0.01 * (x[1] - 2.0)]), "a", se=0.5, nfev=50,
                         log=lambda *_: None)
    assert p["ends"] is None


def test_calibrations_with_more_than_the_data_are_refused(tmp_path, monkeypatch):
    import automated_identifiability_report as AIR
    monkeypatch.setattr(AIR, "fitted_objective", lambda *a: {"metrics": {"objective": {"priors": {"Nr": {}}}}})
    with pytest.raises(ValueError, match="priors"):
        PL.profile(str(tmp_path), str(tmp_path), "vehicle_spec.yaml")
