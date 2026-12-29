"""Billing kill switch (decision #22, A-090): stay inside the $300 Free Trial credit.

Two budgets on the whole billing account publish to one Pub/Sub topic:
- GROSS ("strathe hard cap 300 USD"): usage counted BEFORE credits. Stop at GROSS_STOP_USD
  (250, the plan's value), leaving headroom for Google's billing-data delay.
- NET ("strathe net charge stop"): usage AFTER credits, i.e. what would reach your card.
  Stop at NET_STOP_USD (0.01): this fires if the credit runs out or expires.

Stopping = unlinking the billing account from EVERY project on it, this function's own project
(HOST_PROJECT) last. That stops all paid services at once. A message with {"selfTest": true}
changes nothing: it only reports which projects are linked and whether this function may unlink each.

Fail closed (owner, 26 Dec 2026):
- A stop value that isn't a finite number in (0, plan value] stops the function from starting.
- A message is one of our two budgets when its budgetId attribute matches GROSS_BUDGET_ID or
  NET_BUDGET_ID, or its budgetDisplayName matches a name; a renamed budget is still recognised by
  ID. If both match, the lower stop value applies.
- For our budgets, billing stops when the cost can't be shown to be below the stop value: the
  message can't be read, the cost isn't a finite number, or the currency isn't USD.
- A message from any other budget never stops anything; it is logged as an error.
- If any unlink fails, the function raises after trying every other project, so Pub/Sub retries it, and
  it leaves its own project (HOST_PROJECT) linked, so that the retry can still run.
- Before its own project goes, it lists the linked projects again. If another one is still there (linked meanwhile,
  missing from the first list, or answered without effect), that counts as a failed unlink too (T0-37).
"""
import base64
import json
import math
import numbers
import os

import functions_framework
from googleapiclient import discovery

GROSS_PLAN_USD = 250.0                                  # decision #22: the $50 below $300 is the margin
NET_PLAN_USD = 0.01                                     # decision #22: any real charge


def _stop_value(name, default, upper):
    """A stop value from the environment: a finite number with 0 < value <= upper, or a refusal."""
    raw = os.environ.get(name, default)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise RuntimeError(f"{name}={raw!r} is not a number") from None
    if not (math.isfinite(value) and 0.0 < value <= upper):
        raise RuntimeError(f"{name}={raw!r} must be finite and in (0, {upper}]")
    return value


def _required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} must be set")
    return value


ACCOUNT = _required("BILLING_ACCOUNT")                  # billingAccounts/XXXXXX-XXXXXX-XXXXXX
GROSS_ID = _required("GROSS_BUDGET_ID")
NET_ID = _required("NET_BUDGET_ID")
GROSS_NAME = os.environ.get("GROSS_BUDGET_NAME", "strathe hard cap 300 USD")
NET_NAME = os.environ.get("NET_BUDGET_NAME", "strathe net charge stop")
GROSS_STOP = _stop_value("GROSS_STOP_USD", "250", GROSS_PLAN_USD)
NET_STOP = _stop_value("NET_STOP_USD", "0.01", NET_PLAN_USD)
HOST_PROJECT = _required("HOST_PROJECT")                # this function's own project
NEEDED = "resourcemanager.projects.deleteBillingAssignment"


def _svc(name, version):
    return discovery.build(name, version, cache_discovery=False)


def _linked_projects(billing):
    out, req = [], billing.billingAccounts().projects().list(name=ACCOUNT)
    while req is not None:
        resp = req.execute()
        out += [p["projectId"] for p in resp.get("projectBillingInfo", []) if p.get("billingEnabled")]
        req = billing.billingAccounts().projects().list_next(req, resp)
    return out


def _unlink(billing, project):
    """True if Google accepted it. A failure is logged and not raised: every project it can stop has to be stopped."""
    try:
        billing.projects().updateBillingInfo(name=f"projects/{project}", body={"billingAccountName": ""}).execute()
    except Exception as e:
        print(json.dumps({"severity": "ERROR", "action": "FAILED", "project": project, "error": str(e)[:300]}))
        return False
    print(json.dumps({"action": "BILLING_DISABLED", "project": project}))
    return True


def _can_unlink(crm, project):
    got = crm.projects().testIamPermissions(resource=project, body={"permissions": [NEEDED]}).execute()
    return NEEDED in got.get("permissions", [])


def _limit(budget_id, msg):
    """The stop value for one of our budgets (the lower one if ID and name disagree), or None."""
    name = msg.get("budgetDisplayName") if isinstance(msg, dict) else None
    limits = [stop for bid, nm, stop in ((GROSS_ID, GROSS_NAME, GROSS_STOP), (NET_ID, NET_NAME, NET_STOP))
              if budget_id == bid or name == nm]
    return min(limits) if limits else None


def _cost(msg):
    """costAmount as an exact int or a finite float, or None when it can't be read as one."""
    raw = msg.get("costAmount")
    if isinstance(raw, bool):
        return None
    if isinstance(raw, numbers.Integral):
        return int(raw)                                   # compared exactly, any size
    if isinstance(raw, float):
        return raw if math.isfinite(raw) else None
    if isinstance(raw, str):
        try:
            value = float(raw)
        except ValueError:
            return None
        return value if math.isfinite(value) else None
    return None


def _should_stop(budget_id, msg):
    """True: stop billing. False: below the limit. None: not one of our budgets."""
    limit = _limit(budget_id, msg)
    if limit is None:
        return None
    if not isinstance(msg, dict) or msg.get("currencyCode") != "USD":
        return True                                       # can't be shown to be below a USD limit
    cost = _cost(msg)
    return True if cost is None else cost >= limit


def _decode(event):
    """(budgetId attribute, decoded message or None when unreadable)."""
    message = (event.data or {}).get("message", {}) if isinstance(event.data, dict) else {}
    budget_id = (message.get("attributes") or {}).get("budgetId")
    try:
        msg = json.loads(base64.b64decode(message["data"]).decode())
    except Exception:
        msg = None
    return budget_id, msg


@functions_framework.cloud_event
def stop_billing(event):
    budget_id, msg = _decode(event)
    billing, crm = _svc("cloudbilling", "v1"), _svc("cloudresourcemanager", "v1")
    if isinstance(msg, dict) and msg.get("selfTest"):
        projects = _linked_projects(billing)
        print(json.dumps({"selfTest": True, "gross_stop": GROSS_STOP, "net_stop": NET_STOP,
                          "gross_id": GROSS_ID, "net_id": NET_ID, "host": HOST_PROJECT,
                          "linked": {p: _can_unlink(crm, p) for p in projects}}))
        return
    stop = _should_stop(budget_id, msg)
    summary = {"budgetId": budget_id, "stop": stop}
    if isinstance(msg, dict):
        summary.update({k: msg.get(k) for k in ("budgetDisplayName", "costAmount", "budgetAmount", "currencyCode")})
    if stop is None:
        print(json.dumps({"severity": "ERROR", "message": "message from an unknown budget; nothing stopped", **summary}))
        return
    print(json.dumps(summary))
    if not stop:
        return
    projects = _linked_projects(billing)
    if HOST_PROJECT not in projects:
        print(json.dumps({"severity": "ERROR", "message": "HOST_PROJECT is not among the linked projects",
                          "host": HOST_PROJECT, "linked": projects}))
    failed = [p for p in projects if p != HOST_PROJECT and not _unlink(billing, p)]
    # Without its own project this function can't run again, so nothing else may be left by then
    left = [p for p in _linked_projects(billing) if p != HOST_PROJECT and p not in failed]
    if left:
        print(json.dumps({"severity": "ERROR", "action": "STILL_LINKED", "projects": left}))
    failed += left
    if failed:
        print(json.dumps({"severity": "ERROR", "action": "KEPT_HOST_FOR_RETRY", "project": HOST_PROJECT}))
    elif HOST_PROJECT in projects and not _unlink(billing, HOST_PROJECT):
        failed = [HOST_PROJECT]
    if failed:
        raise RuntimeError(f"could not unlink billing from {failed}; Pub/Sub retries this event")
