"""Tests for the kill switch's decisions. No Google Cloud: the two client libraries are stubbed.

Run from the repository root: python -m pytest infra/billing_stop -q  (or: python infra/billing_stop/test_main.py)
"""
import importlib
import math
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
GROSS, NET = "strathe hard cap 300 USD", "strathe net charge stop"


def _load(**env):
    ff = types.ModuleType("functions_framework")
    ff.cloud_event = lambda f: f
    gac = types.ModuleType("googleapiclient")
    gac.discovery = types.SimpleNamespace(build=None)
    sys.modules.update({"functions_framework": ff, "googleapiclient": gac})
    for k in ("GROSS_STOP_USD", "NET_STOP_USD"):
        os.environ.pop(k, None)
    os.environ["BILLING_ACCOUNT"] = "billingAccounts/TEST"
    os.environ.update(env)
    sys.path.insert(0, HERE)
    try:
        sys.modules.pop("main", None)
        return importlib.import_module("main")
    finally:
        sys.path.remove(HERE)


def test_defaults_are_the_plan_values():
    m = _load()
    assert (m.GROSS_STOP, m.NET_STOP) == (250.0, 0.01)


def test_bad_stop_values_refuse_to_start():
    for env in ({"GROSS_STOP_USD": "nan"}, {"GROSS_STOP_USD": "inf"}, {"GROSS_STOP_USD": "-inf"},
                {"GROSS_STOP_USD": "0"}, {"GROSS_STOP_USD": "-5"}, {"GROSS_STOP_USD": "300.01"},
                {"GROSS_STOP_USD": "abc"}, {"GROSS_STOP_USD": ""}, {"NET_STOP_USD": "nan"},
                {"NET_STOP_USD": "0"}, {"NET_STOP_USD": "1.5"}):
        try:
            _load(**env)
        except RuntimeError:
            continue
        raise AssertionError(f"{env} was accepted")


def test_limits_inclusive_and_in_range():
    m = _load(GROSS_STOP_USD="300", NET_STOP_USD="1")
    assert (m.GROSS_STOP, m.NET_STOP) == (300.0, 1.0)


def test_gross_and_net_thresholds():
    m = _load()
    stop = m._should_stop
    assert not stop({"budgetDisplayName": GROSS, "costAmount": 249.99})
    assert stop({"budgetDisplayName": GROSS, "costAmount": 250})
    assert stop({"budgetDisplayName": GROSS, "costAmount": "251.5"})
    assert not stop({"budgetDisplayName": NET, "costAmount": 0})
    assert not stop({"budgetDisplayName": NET, "costAmount": 0.009})
    assert stop({"budgetDisplayName": NET, "costAmount": 0.01})


def test_unreadable_cost_fails_closed():
    m = _load()
    for name in (GROSS, NET):
        for bad in (float("nan"), "nan", float("inf"), "-inf", -1, "", "1,234.50", None, True, [1], {}):
            msg = {"budgetDisplayName": name, "costAmount": bad}
            assert m._should_stop(msg), (name, bad)
        assert m._should_stop({"budgetDisplayName": name}), (name, "missing")


def test_unknown_budget_never_stops():
    m = _load()
    for cost in (10**6, float("nan"), None):
        assert not m._should_stop({"budgetDisplayName": "strathe-ci alerts", "costAmount": cost})
    assert not m._should_stop({"costAmount": 10**6})


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
