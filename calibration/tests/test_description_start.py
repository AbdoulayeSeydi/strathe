"""--also-from-description (run_calibration.from_description_too, triage 28 Nov): one more fit from the description's
own values, unperturbed, and the lower training cost kept. Off by default: nothing changes."""
from dataclasses import dataclass, replace
from types import SimpleNamespace as NS

import run_calibration as rc
from optimizer import CalibrationConfig


@dataclass
class R:
    cost: float
    restarts: list


def _fake(monkeypatch, second_cost):
    seen = {}

    def calibrate(spec, runs, cc):
        seen["cc"] = cc
        return R(second_cost, [NS(cost=second_cost, tag="description")])
    monkeypatch.setattr(rc, "calibrate", calibrate)
    monkeypatch.setattr(rc, "result_from_restarts", lambda pooled, cc, runs, veh, t: R(min(p.cost for p in pooled), pooled))
    return seen


def test_off_by_default_nothing_runs(monkeypatch):
    seen = _fake(monkeypatch, 0.001)
    first = R(0.2, [NS(cost=0.2)])
    out, rec = rc.from_description_too(NS(vehicle=None), [], CalibrationConfig(), first)
    assert out is first and rec is None and "cc" not in seen


def test_the_description_start_is_kept_when_it_ends_lower(monkeypatch):
    seen = _fake(monkeypatch, 0.0086)
    first = R(0.186, [NS(cost=0.186, tag="first")])     # small-s3: a wrong minimum, reported converged
    out, rec = rc.from_description_too(NS(vehicle=None), [], replace(CalibrationConfig(), also_from_description=True, initialization_strategy="perturbed"), first)
    assert seen["cc"].initialization_strategy == "fixed" and seen["cc"].n_restarts == 1
    assert out.cost == 0.0086 and rec == {"first_cost": 0.186, "description_cost": 0.0086, "kept": "description"}


def test_the_first_fit_is_kept_when_it_is_already_lower(monkeypatch):
    _fake(monkeypatch, 0.05)
    first = R(0.01, [NS(cost=0.01)])
    out, rec = rc.from_description_too(NS(vehicle=None), [], replace(CalibrationConfig(), also_from_description=True, initialization_strategy="perturbed"), first)
    assert out is first and rec["kept"] == "first"


def test_a_warm_or_unperturbed_start_isnt_repeated(monkeypatch):
    seen = _fake(monkeypatch, 0.001)
    first = R(0.2, [NS(cost=0.2)])
    for cc in (replace(CalibrationConfig(), also_from_description=True, initialization_strategy="fixed"),
               replace(CalibrationConfig(), also_from_description=True, x0_override=[0.0])):
        assert rc.from_description_too(NS(vehicle=None), [], cc, first) == (first, None)
    assert "cc" not in seen


def test_the_cli_passes_it_through(tmp_path, monkeypatch):
    import strathe_cli
    monkeypatch.chdir(tmp_path)
    (tmp_path / "d").mkdir()
    calls = []
    strathe_cli.main(["calibrate", "--data", "d", "--out", "o", "--also-from-description", "--seed", "1"],
                     runner=lambda c: calls.append(c) or 0)
    fit = [c for c in calls if "run_calibration.py" in c]
    assert fit and "--also-from-description" in fit[0]
