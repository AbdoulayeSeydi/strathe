"""Tests for the kill switch. No Google Cloud: the two client libraries and the services are faked.

Run from the repository root: python -m pytest infra/billing_stop -q  (or: python infra/billing_stop/test_main.py)
"""
import base64
import contextlib
import importlib
import io
import itertools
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
                    outer.linked.remove(p)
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


# ---- T0-37: its own project goes last, and only if no other is left ----
class _Order(_Billing):
    """`does` gives what happens at an unlink: ok; fails; lost (done, but the answer never came); nothing (an answer, no effect).
    `first`: the first list is right, or misses "b". `bad_list`: the number of a list that fails. `late`: a new project is linked during that project's first unlink."""

    def __init__(self, does, first="right", late=None, bad_list=0):
        super().__init__(["host", "a", "b"])
        self.does, self.first, self.late, self.bad_list, self.tries, self.lists = does, first, late, bad_list, {}, 0

    def billingAccounts(self):
        projects = types.SimpleNamespace(list=lambda name: _Req(self.page), list_next=lambda req, resp: None)
        return types.SimpleNamespace(projects=lambda: projects)

    def page(self):
        self.lists += 1
        if self.lists == self.bad_list:
            raise OSError("no list")
        return {"projectBillingInfo": [{"projectId": p, "billingEnabled": True} for p in self.linked
                                       if not (p == "b" and self.lists == 1 and self.first == "misses b")]}

    def projects(self):
        return types.SimpleNamespace(updateBillingInfo=lambda name, body: _Req(lambda: self.unlink(name.split("/")[1])))

    def unlink(self, p):
        self.tries[p] = n = self.tries.get(p, 0) + 1
        what = self.does.get((p, n), "ok")
        if p == self.late and n == 1:
            self.linked.append("new")
        if what in ("ok", "lost") and p in self.linked:
            self.linked.remove(p)
        if what in ("fails", "lost"):
            raise OSError(what)


def _deliver(m, b, times=6):
    """Pub/Sub delivers until the function ends well, or can't run any more."""
    for _ in range(times):
        if "host" not in b.linked:
            break
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                _run(m, _event(GID, _msg(GROSS, 260)), b)
            break
        except (OSError, RuntimeError):
            pass
    return b.linked


def test_whatever_is_still_linked_keeps_the_switch_alive():
    m = _load()
    for b, other in ((_Order({}, late="a"), "new"), (_Order({}, "misses b"), "b"), (_Order({("a", 1): "nothing"}), "a")):
        try:
            _run(m, _event(GID, _msg(GROSS, 260)), b)
        except RuntimeError as e:
            assert repr(other) in str(e)
        else:
            raise AssertionError(f"{other} is still linked, so it must raise")
        assert sorted(b.linked) == sorted(["host", other])
        assert _deliver(m, b) == []


def test_the_log_names_what_is_still_linked():
    m = _load()
    for b, want in ((_Order({}), None), (_Order({("a", 1): "fails"}), None), (_Order({("a", 1): "fails"}, late="b"), ["new"])):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.suppress(RuntimeError):
            _run(m, _event(GID, _msg(GROSS, 260)), b)
        lines = [json.loads(x) for x in out.getvalue().splitlines()]
        assert [x["projects"] for x in lines if x.get("action") == "STILL_LINKED"] == ([want] if want else [])
        assert any(x.get("action") == "KEPT_HOST_FOR_RETRY" for x in lines) == ("host" in b.linked)


def test_a_second_list_that_fails_keeps_the_switch_alive():
    m, b = _load(), _Order({}, bad_list=2)
    try:
        _run(m, _event(GID, _msg(GROSS, 260)), b)
    except OSError:
        assert b.linked == ["host"] and _deliver(m, b) == []
    else:
        raise AssertionError("it can't know what is left, so it must raise")


def test_other_projects_left_raise_even_if_host_is_misspelled():
    m, b = _load(HOST_PROJECT="misspelled-host"), _Order({}, late="b")
    try:
        _run(m, _event(GID, _msg(GROSS, 260)), b)
    except RuntimeError as e:
        assert "'new'" in str(e)
    else:
        raise AssertionError("new is still linked")


def test_every_order_of_failures():
    """Afterwards nothing may be linked without the switch, unless it was linked during the very last call."""
    m, does, n, off = _load(), ("ok", "fails", "lost", "nothing"), 0, 0
    for a, b, host, a2, first, bad_list, late in itertools.product(does, does, does, does, ("right", "misses b"), (0, 1, 2), (None, "a", "b", "host")):
        world = _Order({("a", 1): a, ("b", 1): b, ("host", 1): host, ("a", 2): a2}, first, late, bad_list)
        left, n = _deliver(m, world), n + 1
        if "host" not in left and left:
            off += 1
            assert left == ["new"] and late == "host", (a, b, host, a2, first, bad_list, late, left)
        assert left in ([], ["host"], ["new"], ["host", "new"]) and ("host" not in left or host == "nothing"), left
    assert n == 6144 and off


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
