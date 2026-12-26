"""Shared by apply.py and check.py: the config, the gcloud wrapper, and the kill-switch checks."""
import datetime
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ACCOUNT_RE = re.compile(r"[0-9A-F]{6}-[0-9A-F]{6}-[0-9A-F]{6}")
PUBLIC = {"allUsers", "allAuthenticatedUsers"}
# Plan A-090 (25 Dec 2026): the switch stops at $250 gross or $0.01 net, and the trial was already in use.
MAX_GROSS_STOP_USD, MAX_NET_STOP_USD = 250, 0.01
LATEST_TRIAL_START = datetime.date(2026, 12, 25)


class GcloudError(RuntimeError):
    pass


def no_repeats(pairs):
    """json.loads keeps the last of two equal keys and drops the first in silence, so refuse them."""
    keys = [k for k, _ in pairs]
    twice = sorted({k for k in keys if keys.count(k) > 1})
    if twice:
        raise SystemExit(f"config.json is refused: {', '.join(twice)} is there twice")
    return dict(pairs)


def load_config():
    return validate(json.loads((HERE / "config.json").read_text(encoding="utf-8"), object_pairs_hook=no_repeats))


def is_number_in(value, top):
    """True only for a real number in (0, top]. nan, infinities, booleans and text aren't."""
    return type(value) in (int, float) and math.isfinite(value) and 0 < value <= top


def validate(cfg):
    """Refuse a config whose values would switch a protection off."""
    bad, k = [], cfg["kill_switch"]
    try:
        if datetime.date.fromisoformat(cfg["trial_start_date"]) > LATEST_TRIAL_START:
            bad.append(f"trial_start_date is after {LATEST_TRIAL_START}")
    except (TypeError, ValueError):
        bad.append("trial_start_date isn't a date like 2026-12-25")
    for key, top in (("gross_stop_usd", MAX_GROSS_STOP_USD), ("net_stop_usd", MAX_NET_STOP_USD)):
        if not is_number_in(k[key], top):
            bad.append(f"{key} isn't a number above 0 and at most {top}")
    for name, spec in cfg["projects"].items():
        for key in ("alert_budget_usd", *(["cpu_quota"] if spec["compute"] else [])):
            if type(spec[key]) is not int or spec[key] <= 0:
                bad.append(f"{name}: {key} isn't a whole number above 0")
    for roles in (k["other_roles"], *cfg["google_agents"].values()):
        for role, members in roles.items():
            if type(members) is not list or not members or len(set(map(str, members))) < len(members) or not all(
                    type(m) is str and ":" in m for m in members):         # ":" also keeps allUsers out
                bad.append(f"{role} needs a list of different members, like serviceAccount:...")
    defaults = set(cfg["default_services"])
    for service, extra in cfg.get("services_enabled_with", {}).items():
        if type(extra) is not list or not extra or len(set(extra)) < len(extra) or not all(
                type(s) is str and s.endswith(".googleapis.com") for s in extra):
            bad.append(f"services_enabled_with {service} needs a list of different *.googleapis.com names")
        elif defaults & set(extra):
            bad.append(f"services_enabled_with {service} repeats a default service; these apply only with {service}")
        if f"services_enabled_with {service}" not in cfg.get("sources", {}):
            bad.append(f"services_enabled_with {service} has no entry in sources")
    for service, roles in cfg["google_agents"].items():
        for role in roles:
            if f"google_agents {service} {role}" not in cfg.get("sources", {}):
                bad.append(f"google_agents {service} {role} has no entry in sources")
    if bad:
        raise SystemExit("config.json is refused:\n- " + "\n- ".join(bad))
    return cfg


def billing_account(value):
    """The billing account ID is given at run time and never committed."""
    value = (value or os.environ.get("STRATHE_BILLING_ACCOUNT", "")).replace("billingAccounts/", "")
    if not ACCOUNT_RE.fullmatch(value):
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


def over_cap(limits, cap):
    """The limits that aren't a number from 0 to cap. A negative limit can mean 'unlimited'."""
    return {m: v for m, v in limits.items() if not 0 <= v <= cap}


def late_start(budget, cfg):
    """'' if the budget has counted since the trial's first day, or what is wrong. Usage before the start
    date is never counted (Cloud Billing Budget API, CustomPeriod)."""
    try:
        d = budget["budgetFilter"]["customPeriod"]["startDate"]
        start = datetime.date(d["year"], d["month"], d["day"])
    except (KeyError, TypeError, ValueError):
        return "has no valid start date"
    if start > datetime.date.fromisoformat(cfg["trial_start_date"]):
        return f"starts counting on {start}, after the trial began ({cfg['trial_start_date']})"
    return ""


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
    retry = fn.get("eventTrigger", {}).get("retryPolicy")
    if retry != "RETRY_POLICY_RETRY":                      # unset means a failure is ignored
        bad.append(f"its retry policy is {retry!r}, so after one failed unlink a project could keep spending")
    if env.get("HOST_PROJECT") != k["project"]:
        bad.append(f"HOST_PROJECT is {env.get('HOST_PROJECT')!r}, not {k['project']}, so it may cut itself off first")
    for var, key in (("GROSS_BUDGET_ID", "gross_budget"), ("NET_BUDGET_ID", "net_budget")):
        live = (only_budget(budgets, k[key]) or {}).get("name", "")            # billingAccounts/<id>/budgets/<id>
        if not env.get(var) or live != f"billingAccounts/{account}/budgets/{env[var]}":
            bad.append(f"{var} is {env.get(var)!r}, which isn't the ID of the budget '{k[key]}'")
    # Defaults are those of infra/billing_stop/main.py.
    for label, var, default in (("gross", "GROSS_STOP_USD", "250"), ("net", "NET_STOP_USD", "0.01")):
        top = k[f"{label}_stop_usd"]
        try:
            stop = float(env.get(var, default))
        except (TypeError, ValueError):
            stop = math.nan
        if not math.isfinite(stop) or stop <= 0:       # `cost >= nan` is always false: it would never stop
            bad.append(f"{label} stop is {env.get(var)!r}, not an amount above $0")
        elif stop > top:
            bad.append(f"{label} stop is above ${top}")
    for var, key in (("GROSS_BUDGET_NAME", "gross_budget"), ("NET_BUDGET_NAME", "net_budget")):
        if env.get(var, k[key]) != k[key]:
            bad.append(f"it listens for budget '{env[var]}', not '{k[key]}'")

    for key, credits in (("gross_budget", "EXCLUDE_ALL_CREDITS"), ("net_budget", "INCLUDE_ALL_CREDITS")):
        b = only_budget(budgets, k[key])
        if b is None:
            bad.append(f"there isn't exactly one budget named '{k[key]}'")
            continue
        f = b.get("budgetFilter", {})
        if budget_usd(b) is None:
            bad.append(f"budget '{k[key]}' isn't in US dollars, but the stop amounts are")
        if f.get("creditTypesTreatment", "INCLUDE_ALL_CREDITS") != credits:
            bad.append(f"budget '{k[key]}' must use {credits}")
        if any(f.get(x) for x in ("projects", "services", "labels", "subaccounts", "resourceAncestors")):
            bad.append(f"budget '{k[key]}' doesn't cover the whole billing account")
        if not str(b.get("notificationsRule", {}).get("pubsubTopic", "")).endswith("/topics/" + k["topic"]):
            bad.append(f"budget '{k[key]}' doesn't publish to {k['topic']}")
        if key == "gross_budget" and not budget_is_cumulative(b):
            bad.append(f"budget '{k[key]}' starts again at zero each period, so ${k['gross_stop_usd']} "
                       "isn't a limit on the whole trial")
        elif f.get("customPeriod"):
            if f["customPeriod"].get("endDate"):
                bad.append(f"budget '{k[key]}' ends, and then stops nothing")
            if late_start(b, cfg):
                bad.append(f"budget '{k[key]}' {late_start(b, cfg)}")
    return bad
