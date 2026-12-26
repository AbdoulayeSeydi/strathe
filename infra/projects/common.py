"""Shared by apply.py and check.py: the config, the gcloud wrapper, and the kill-switch checks."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ACCOUNT_RE = re.compile(r"^[0-9A-F]{6}-[0-9A-F]{6}-[0-9A-F]{6}$")


class GcloudError(RuntimeError):
    pass


def load_config():
    return json.loads((HERE / "config.json").read_text(encoding="utf-8"))


def billing_account(value):
    """The billing account ID is given at run time and never committed."""
    value = (value or os.environ.get("STRATHE_BILLING_ACCOUNT", "")).replace("billingAccounts/", "")
    if not ACCOUNT_RE.match(value):
        raise SystemExit("Give the billing account as --billing-account XXXXXX-XXXXXX-XXXXXX "
                         "or in STRATHE_BILLING_ACCOUNT.")
    return value


class Gcloud:
    """Runs gcloud with the owner's login. Prompts are off: nothing is ever answered by default."""

    def __init__(self):
        self.exe = shutil.which("gcloud")
        if not self.exe:
            raise SystemExit("gcloud isn't installed here. The owner runs this on the Mac.")
        self.env = dict(os.environ, CLOUDSDK_CORE_DISABLE_PROMPTS="1",
                        CLOUDSDK_CORE_SHOULD_PROMPT_TO_ENABLE_API="false")

    def run(self, args):
        try:
            p = subprocess.run([self.exe, *args], env=self.env, capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired as e:
            raise GcloudError(f"gcloud {' '.join(args[:4])}: timed out") from e
        if p.returncode:
            raise GcloudError(f"gcloud {' '.join(args[:4])}: {p.stderr.strip()[-600:]}")
        return p.stdout

    def read(self, args):
        out = self.run([*args, "--format=json"])
        return json.loads(out) if out.strip() else []


# ---- reads -----------------------------------------------------------------------------------------

def find_project(g, project):
    """The project, or None. A list is used because `describe` can't tell 'missing' from 'forbidden'."""
    found = [p for p in g.read(["projects", "list", f"--filter=projectId={project}"])
             if p.get("projectId") == project and p.get("lifecycleState", "ACTIVE") == "ACTIVE"]
    return found[0] if found else None


def linked_projects(g, account):
    return {p["projectId"] for p in g.read(["billing", "projects", "list", f"--billing-account={account}"])
            if p.get("billingEnabled")}


def iam_policy(g, project):
    return g.read(["projects", "get-iam-policy", project])


def has_binding(policy, role, member):
    """True only for an unconditional binding: a conditional one might not hold when it is needed."""
    return any(b.get("role") == role and member in b.get("members", []) and not b.get("condition")
               for b in policy.get("bindings", []))


def kill_member(cfg):
    return "serviceAccount:" + cfg["kill_switch"]["service_account"]


def enabled_services(g, project):
    return {s["config"]["name"] for s in g.read(["services", "list", "--enabled", f"--project={project}"])}


def list_budgets(g, cfg, account):
    return g.read(["billing", "budgets", "list", f"--billing-account={account}",
                   f"--billing-project={cfg['kill_switch']['project']}"])


def cpu_quotas(g, project, region):
    """{metric: limit} for every vCPU quota of the region, plus the all-regions one."""
    regional = g.read(["compute", "regions", "describe", region, f"--project={project}"])
    whole = g.read(["compute", "project-info", "describe", f"--project={project}"])
    out = {q["metric"]: q["limit"] for q in regional.get("quotas", [])
           if q["metric"].endswith("CPUS") and not q["metric"].startswith("COMMITTED")}
    out.update({q["metric"]: q["limit"] for q in whole.get("quotas", []) if q["metric"] == "CPUS_ALL_REGIONS"})
    return out


def budget_usd(budget):
    a = budget.get("amount", {}).get("specifiedAmount", {})
    if a.get("currencyCode") != "USD":
        return None
    return int(a.get("units", 0)) + a.get("nanos", 0) / 1e9


def budget_is_cumulative(budget):
    """A calendar-period budget starts again at zero each month; a custom period without an end doesn't."""
    f = budget.get("budgetFilter", {})
    return bool(f.get("customPeriod", {}).get("startDate")) and not f["customPeriod"].get("endDate")


def only_budget(budgets, name):
    found = [b for b in budgets if b.get("displayName") == name]
    return found[0] if len(found) == 1 else None


# ---- the kill switch (decision #22, A-090) ----------------------------------------------------------

def kill_switch_problems(g, cfg, account, budgets):
    """What would stop the existing kill switch from working as the plan describes it."""
    k, bad = cfg["kill_switch"], []
    fn = g.read(["functions", "describe", k["function"], f"--region={k['function_region']}",
                 f"--project={k['project']}"])
    svc = fn.get("serviceConfig", {})
    env = svc.get("environmentVariables", {})
    if fn.get("state") != "ACTIVE":
        bad.append(f"function state is {fn.get('state')}, not ACTIVE")
    if svc.get("serviceAccountEmail") != k["service_account"]:
        bad.append(f"it runs as {svc.get('serviceAccountEmail')}, not {k['service_account']}")
    if not str(fn.get("eventTrigger", {}).get("pubsubTopic", "")).endswith("/topics/" + k["topic"]):
        bad.append(f"it isn't triggered by topic {k['topic']}")
    if env.get("BILLING_ACCOUNT") != f"billingAccounts/{account}":
        bad.append("it watches a different billing account")
    # Defaults are those of infra/billing_stop/main.py.
    if float(env.get("GROSS_STOP_USD", "250")) > k["gross_stop_usd"]:
        bad.append(f"gross stop is above ${k['gross_stop_usd']}")
    if float(env.get("NET_STOP_USD", "0.01")) > k["net_stop_usd"]:
        bad.append(f"net stop is above ${k['net_stop_usd']}")
    for var, key in (("GROSS_BUDGET_NAME", "gross_budget"), ("NET_BUDGET_NAME", "net_budget")):
        if env.get(var, k[key]) != k[key]:
            bad.append(f"it listens for budget '{env[var]}', not '{k[key]}'")

    for key, credits in (("gross_budget", "EXCLUDE_ALL_CREDITS"), ("net_budget", "INCLUDE_ALL_CREDITS")):
        b = only_budget(budgets, k[key])
        if b is None:
            bad.append(f"there isn't exactly one budget named '{k[key]}'")
            continue
        f = b.get("budgetFilter", {})
        if f.get("creditTypesTreatment", "INCLUDE_ALL_CREDITS") != credits:
            bad.append(f"budget '{k[key]}' must use {credits}")
        if any(f.get(x) for x in ("projects", "services", "labels", "subaccounts", "resourceAncestors")):
            bad.append(f"budget '{k[key]}' doesn't cover the whole billing account")
        if not str(b.get("notificationsRule", {}).get("pubsubTopic", "")).endswith("/topics/" + k["topic"]):
            bad.append(f"budget '{k[key]}' doesn't publish to {k['topic']}")
        if key == "gross_budget" and not budget_is_cumulative(b):
            bad.append(f"budget '{k[key]}' starts again at zero each period, so ${k['gross_stop_usd']} "
                       "isn't a limit on the whole trial")
    return bad
