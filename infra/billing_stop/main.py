"""Billing kill switch (decision #22, A-090): stay inside the $300 Free Trial credit.

Two budgets on the whole billing account publish to one Pub/Sub topic:
- GROSS ("strathe hard cap 300 USD"): usage counted BEFORE credits. Stop at GROSS_STOP_USD
  (250 by default), leaving headroom for Google's billing-data delay.
- NET ("strathe net charge stop"): usage AFTER credits, i.e. what would reach your card.
  Stop at NET_STOP_USD (0.01): this fires if the credit runs out or expires.

Stopping = unlinking the billing account from EVERY project on it. That stops all paid
services at once. A message with {"selfTest": true} changes nothing: it only reports which
projects are linked and whether this function is allowed to unlink each one.
"""
import base64
import json
import os

import functions_framework
from googleapiclient import discovery

ACCOUNT = os.environ["BILLING_ACCOUNT"]                 # billingAccounts/XXXXXX-XXXXXX-XXXXXX
GROSS_NAME = os.environ.get("GROSS_BUDGET_NAME", "strathe hard cap 300 USD")
NET_NAME = os.environ.get("NET_BUDGET_NAME", "strathe net charge stop")
GROSS_STOP = float(os.environ.get("GROSS_STOP_USD", "250"))
NET_STOP = float(os.environ.get("NET_STOP_USD", "0.01"))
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


def _should_stop(msg):
    name, cost = msg.get("budgetDisplayName"), float(msg.get("costAmount", 0.0))
    if name == GROSS_NAME:
        return cost >= GROSS_STOP
    if name == NET_NAME:
        return cost >= NET_STOP
    return False                                          # an unknown budget never stops anything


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
