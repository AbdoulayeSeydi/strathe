"""Tests for the kill switch. No Google Cloud: the two client libraries and the services are faked.

Run from the repository root: python -m pytest infra/billing_stop -q  (or: python infra/billing_stop/test_main.py)
"""
import base64
import importlib
import json
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
GROSS, NET = "strathe hard cap 300 USD", "strathe net charge stop"
GID, NID = "gross-id", "net-id"
BASE_ENV = {"BILLING_ACCOUNT": "billingAccounts/TEST", "GROSS_BUDGET_ID": GID, "NET_BUDGET_ID": NID,
            "HOST_PROJECT": "host"}


def _load(**env):
    ff = types.ModuleType("functions_framework")
    ff.cloud_event = lambda f: f
    gac = types.ModuleType("googleapiclient")
    gac.discovery = types.SimpleNamespace(build=None)
    sys.modules.update({"functions_framework": ff, "googleapiclient": gac})
    for k in list(BASE_ENV) + ["GROSS_STOP_USD", "NET_STOP_USD"]:
        os.environ.pop(k, None)
    for k, v in {**BASE_ENV, **env}.items():
        if v is not None:                                 # None: leave the variable unset
            os.environ[k] = v
    sys.path.insert(0, HERE)
    try:
        sys.modules.pop("main", None)
        return importlib.import_module("main")
    finally:
        sys.path.remove(HERE)


def _msg(name, cost, currency="USD"):
    return {"budgetDisplayName": name, "costAmount": cost, "currencyCode": currency}


# ---- start-up ----
def test_defaults_are_the_plan_values():
    m = _load()
    assert (m.GROSS_STOP, m.NET_STOP) == (250.0, 0.01)


def test_bad_or_missing_settings_refuse_to_start():
    for env in ({"GROSS_STOP_USD": "nan"}, {"GROSS_STOP_USD": "inf"}, {"GROSS_STOP_USD": "-inf"},
                {"GROSS_STOP_USD": "0"}, {"GROSS_STOP_USD": "-5"}, {"GROSS_STOP_USD": "250.01"},
                {"GROSS_STOP_USD": "300"}, {"GROSS_STOP_USD": "abc"}, {"GROSS_STOP_USD": ""},
                {"NET_STOP_USD": "nan"}, {"NET_STOP_USD": "0"}, {"NET_STOP_USD": "0.02"}, {"NET_STOP_USD": "1"},
                {"GROSS_BUDGET_ID": None}, {"NET_BUDGET_ID": ""}, {"BILLING_ACCOUNT": None},
                {"HOST_PROJECT": None}, {"HOST_PROJECT": "  "}):
        try:
            _load(**env)
        except RuntimeError:
            continue
        raise AssertionError(f"{env} was accepted")


def test_lower_stop_values_are_allowed():
    m = _load(GROSS_STOP_USD="100", NET_STOP_USD="0.005")
    assert (m.GROSS_STOP, m.NET_STOP) == (100.0, 0.005)


# ---- decisions ----
def test_thresholds():
    m = _load()
    s = m._should_stop
    assert s(GID, _msg(GROSS, 249.99)) is False and s(GID, _msg(GROSS, 250)) is True
    assert s(GID, _msg(GROSS, "251.5")) is True and s(GID, _msg(GROSS, 10**400)) is True
    assert s(NID, _msg(NET, 0)) is False and s(NID, _msg(NET, 0.009)) is False
    assert s(NID, _msg(NET, 0.01)) is True
    assert s(NID, _msg(NET, -0.004)) is False             # provably below the limit


def test_renamed_or_unnamed_budget_still_recognised_by_id():
    m = _load()
    assert m._should_stop(GID, _msg("renamed in the console", 9999)) is True
    assert m._should_stop(NID, {"costAmount": 5, "currencyCode": "USD"}) is True


def test_id_and_name_disagree_uses_the_lower_limit():
    m = _load()
    assert m._should_stop(GID, _msg(NET, 1.0)) is True      # 1.0 < 250 but >= 0.01


def test_unreadable_cost_fails_closed():
    m = _load()
    for bid, name in ((GID, GROSS), (NID, NET)):
        for bad in (float("nan"), "nan", float("inf"), "-inf", "1e400", "", "1,234.50", None, True, [1], {}):
            assert m._should_stop(bid, _msg(name, bad)) is True, (name, bad)
        assert m._should_stop(bid, {"budgetDisplayName": name, "currencyCode": "USD"}) is True


def test_currency_other_than_usd_fails_closed():
    m = _load()
    for cur in ("GBP", "EUR", "usd", None):
        assert m._should_stop(GID, _msg(GROSS, 1, cur)) is True, cur


def test_unreadable_message_from_our_budget_fails_closed():
    m = _load()
    for msg in (None, [1, 2], "text", 7):
        assert m._should_stop(GID, msg) is True, msg


def test_unknown_budget_never_stops():
    m = _load()
    for cost in (10**6, float("nan"), None):
        assert m._should_stop("other-id", _msg("strathe-ci alerts", cost)) is None
    assert m._should_stop(None, {"costAmount": 10**6}) is None
    assert m._should_stop(None, None) is None


# ---- the whole function, with fake services ----
class _Req:
    def __init__(self, fn):
        self.fn = fn

    def execute(self):
        return self.fn()


class _Billing:
    def __init__(self, linked, fail=()):
        self.linked, self.fail, self.unlinked = list(linked), set(fail), []

    def billingAccounts(self):
        outer = self

        class _BA:
            def projects(self):
                class _P:
                    def list(self, name):
                        return _Req(lambda: {"projectBillingInfo": [{"projectId": p, "billingEnabled": True}
                                                                    for p in outer.linked]})

                    def list_next(self, req, resp):
                        return None
                return _P()
        return _BA()

    def projects(self):
        outer = self

        class _P:
            def updateBillingInfo(self, name, body):
                p = name.split("/")[1]

                def run():
                    if p in outer.fail:
                        raise OSError("denied")
                    outer.unlinked.append(p)
                    return {}
                return _Req(run)
        return _P()


def _event(budget_id, payload):
    data = base64.b64encode(json.dumps(payload).encode()).decode()
    return types.SimpleNamespace(data={"message": {"data": data, "attributes": {"budgetId": budget_id}}})


def _run(m, event, billing):
    m._svc = lambda name, version: billing if name == "cloudbilling" else None
    return m.stop_billing(event)


def test_over_limit_unlinks_every_project_host_last():
    m = _load()
    b = _Billing(["host", "strathe-ci", "strathe-studies", "strathe-store"])
    _run(m, _event(GID, _msg(GROSS, 260)), b)
    assert sorted(b.unlinked) == ["host", "strathe-ci", "strathe-store", "strathe-studies"]
    assert b.unlinked[-1] == "host"


def test_below_limit_unlinks_nothing():
    m = _load()
    b = _Billing(["host", "strathe-ci"])
    _run(m, _event(GID, _msg(GROSS, 10)), b)
    _run(m, _event("other-id", _msg("alerts", 10**6)), b)
    assert b.unlinked == []


def test_failed_unlink_tries_the_rest_then_raises():
    m = _load()
    b = _Billing(["host", "a", "b"], fail={"a"})
    try:
        _run(m, _event(NID, _msg(NET, 0.5)), b)
    except RuntimeError as e:
        assert "'a'" in str(e)
    else:
        raise AssertionError("a failed unlink must raise, so Pub/Sub retries")
    assert b.unlinked == ["b"]                            # host kept linked, so the retry can run
    b.fail = set()                                        # the retry: "a" now unlinks, then the host
    b.linked = ["host", "a"]
    _run(m, _event(NID, _msg(NET, 0.5)), b)
    assert b.unlinked == ["b", "a", "host"]


def test_host_missing_from_linked_projects_is_logged(capsys=None):
    import io, contextlib
    m = _load(HOST_PROJECT="misspelled-host")
    b = _Billing(["strathe-remediation-plan", "a"])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        _run(m, _event(GID, _msg(GROSS, 260)), b)
    assert "HOST_PROJECT is not among the linked projects" in out.getvalue()
    assert sorted(b.unlinked) == ["a", "strathe-remediation-plan"]       # still stops everything


def test_garbled_message_from_our_budget_unlinks_everything():
    m = _load()
    b = _Billing(["host", "a"])
    event = types.SimpleNamespace(data={"message": {"data": "%%not base64%%", "attributes": {"budgetId": NID}}})
    _run(m, event, b)
    assert b.unlinked == ["a", "host"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
