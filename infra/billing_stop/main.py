"""Billing kill switch (decision #22, A-090): stay inside the $300 Free Trial credit.

Two budgets on the whole billing account publish to one Pub/Sub topic:
- GROSS ("strathe hard cap 300 USD"): usage counted BEFORE credits. Stop at GROSS_STOP_USD
  (250 by default), leaving headroom for Google's billing-data delay.
- NET ("strathe net charge stop"): usage AFTER credits, i.e. what would reach your card.
  Stop at NET_STOP_USD (0.01): this fires if the credit runs out or expires.

Stopping = unlinking the billing account from EVERY project on it. That stops all paid
services at once. A message with {"selfTest": true} changes nothing: it only reports which
projects are linked and whether this function is allowed to unlink each one.

Fail closed (owner, 26 Dec 2026): a stop value that isn't a finite number in its range stops the
function from starting, so a bad deploy is refused and the last good revision keeps serving. A
message from one of the two budgets whose cost can't be read as a finite, non-negative number
stops billing, because the cost can't be shown to be below the limit.
"""
import base64
import json
import math
import os

import functions_framework
from googleapiclient import discovery

ACCOUNT = os.environ["BILLING_ACCOUNT"]                 # billingAccounts/XXXXXX-XXXXXX-XXXXXX
GROSS_NAME = os.environ.get("GROSS_BUDGET_NAME", "strathe hard cap 300 USD")
NET_NAME = os.environ.get("NET_BUDGET_NAME", "strathe net charge stop")
GROSS_MAX_USD = 300.0                                   # the Free Trial credit (A-090)
NET_MAX_USD = 1.0                                       # the net budget's own amount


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


GROSS_STOP = _stop_value("GROSS_STOP_USD", "250", GROSS_MAX_USD)
NET_STOP = _stop_value("NET_STOP_USD", "0.01", NET_MAX_USD)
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


def _can_unlink(crm, project):
    got = crm.projects().testIamPermissions(resource=project, body={"permissions": [NEEDED]}).execute()
    return NEEDED in got.get("permissions", [])


def _cost(msg):
    """costAmount as a finite, non-negative float, or None when it can't be read as one."""
    raw = msg.get("costAmount")
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        return None
    try:
        cost = float(raw)
    except ValueError:
        return None
    return cost if math.isfinite(cost) and cost >= 0.0 else None


def _should_stop(msg):
    name = msg.get("budgetDisplayName")
    if name == GROSS_NAME:
        limit = GROSS_STOP
    elif name == NET_NAME:
        limit = NET_STOP
    else:
        return False                                      # an unknown budget never stops anything
    cost = _cost(msg)
    return True if cost is None else cost >= limit         # unreadable cost: fail closed


@functions_framework.cloud_event
def stop_billing(event):
    msg = json.loads(base64.b64decode(event.data["message"]["data"]).decode())
    billing, crm = _svc("cloudbilling", "v1"), _svc("cloudresourcemanager", "v1")
    projects = _linked_projects(billing)
    if msg.get("selfTest"):
        print(json.dumps({"selfTest": True, "gross_stop": GROSS_STOP, "net_stop": NET_STOP,
                          "linked": {p: _can_unlink(crm, p) for p in projects}}))
        return
    stop = _should_stop(msg)
    print(json.dumps({"budget": msg.get("budgetDisplayName"), "costAmount": msg.get("costAmount"),
                      "budgetAmount": msg.get("budgetAmount"), "stop": stop}))
    if not stop:
        return
    for p in projects:
        try:
            billing.projects().updateBillingInfo(name=f"projects/{p}", body={"billingAccountName": ""}).execute()
            print(json.dumps({"action": "BILLING_DISABLED", "project": p}))
        except Exception as e:                            # keep going: stop every project it can
            print(json.dumps({"action": "FAILED", "project": p, "error": str(e)[:300]}))
