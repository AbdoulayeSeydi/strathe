"""Shared by apply.py and check.py: the config, the gcloud wrapper, and the kill-switch checks."""
import datetime
import ipaddress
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
SEALED = "strathe-sealed"               # only sa-unseal ever reads it, and it isn't set up here (plan 2c)
# None of our own roles may hold these: they change access, act as an account directly, or remove or replace an object.
NEVER = re.compile(r"setIamPolicy|getAccessToken|getOpenIdToken|implicitDelegation|sign(Blob|Jwt)|serviceAccountKeys|^iam\.roles\."
                   r"|^storage\.(buckets|hmacKeys)\.|^storage\.objects\.(?!create$|get$|list$)|^cloudbuild\.builds\.(?!get$)|^resourcemanager\.")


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
    for roles in (k["other_roles"], k["topic_roles"], k["billing_account_roles"], *cfg["google_agents"].values()):
        for role, members in roles.items():
            if type(members) is not list or not members or len(set(map(str, members))) < len(members) or not all(
                    type(m) is str and ":" in m for m in members):         # ":" also keeps allUsers out
                bad.append(f"{role} needs a list of different members, like serviceAccount:...")
    if not (type(k["accounts"]) is list and all(type(a) is str for a in k["accounts"]) and len(set(k["accounts"])) == len(k["accounts"])
            and k["service_account"] in [account_email(k["project"], a) for a in k["accounts"]]):
        bad.append("kill_switch accounts needs a list of different account IDs, the function's own among them")
    on = [k["needed_services"], k["other_services"]]
    if not all(type(x) is list and all(type(s) is str and s.endswith(".googleapis.com") for s in x) for x in on) or not on[0] or \
            len({*on[0], *on[1], *cfg["default_services"]}) < len(on[0] + on[1] + cfg["default_services"]):
        bad.append("kill_switch needs two lists of different *.googleapis.com names, without the default services")
    for where in ("topic_roles", "billing_account_roles"):
        bad += [f"{where} {role} has no entry in sources" for role in k[where] if f"{where} {role}" not in cfg.get("sources", {})]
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
    bad += role_problems(cfg) + network_problems(cfg["jobs_network"])
    for name, spec in cfg["projects"].items():
        slots = spec.get("max_concurrent_jobs")
        if spec["compute"] and not (type(slots) is int and 1 <= slots <= 49):       # two digits in sa-runner-NN
            bad.append(f"{name}: max_concurrent_jobs isn't a whole number from 1 to 49")
        for sa, access in spec.get("service_accounts", {}).items():
            bad += [f"{name}: {sa} {p}" for p in account_problems(sa, access, spec, cfg)]
        for role_id, r in spec.get("custom_roles", {}).items():
            bad += [f"{name}: {role_id} {p}" for p in custom_role_problems(role_id, r)]
            if f"custom_roles {name} {role_id}" not in cfg.get("sources", {}):
                bad.append(f"custom_roles {name} {role_id} has no entry in sources")
    if bad:
        raise SystemExit("config.json is refused:\n- " + "\n- ".join(bad))
    return cfg


def role_problems(cfg):
    """What is wrong with our own roles in config.json. Each permission needs a source."""
    bad = []
    for role_id, permissions in cfg["roles"].items():
        if not re.fullmatch(r"strathe[A-Za-z]{3,40}", role_id):
            bad.append(f"roles: {role_id} isn't a name like stratheJobCreator")
        if type(permissions) is not list or not permissions or len(set(map(str, permissions))) < len(permissions) or not all(
                type(p) is str and re.fullmatch(r"[a-z]+\.[A-Za-z]+\.[A-Za-z]+", p) for p in permissions):
            bad.append(f"roles: {role_id} needs a list of different permissions, like batch.jobs.get")
            continue
        bad += [f"roles: {role_id} may not have {p}" for p in permissions if NEVER.search(p)]
        bad += [f"permission {p} has no entry in sources" for p in permissions if f"permission {p}" not in cfg.get("sources", {})]
    return bad


def network_problems(n):
    try:
        ok = set(n) == {"name", "subnet", "range"} and all(re.fullmatch(r"[a-z]([-a-z0-9]{0,61}[a-z0-9])?", n[k]) for k in ("name", "subnet"))
        block = ipaddress.IPv4Network(n["range"])
        ok = ok and n["name"] != "default" and block.is_private and block.prefixlen <= 26
    except (TypeError, ValueError, KeyError):
        ok = False
    return [] if ok else ["jobs_network needs a name (not default), a subnet and a private range of at least 64 addresses"]


def account_problems(sa, access, spec, cfg):
    """What is wrong with one of our own service accounts in config.json. It gets named roles, never a broad one,
    and in a bucket only under one folder."""
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", sa):       # Google's rule for the ID, 6 to 30 characters
        return ["isn't a service account ID"]
    if sa.startswith("sa-runner"):
        return ["is made from max_concurrent_jobs, and a runner has no role of its own"]
    if type(access) is not dict or set(access) - {"grants", "acts_as_runners"} != {"project_roles", "registry_roles", "bucket_roles"}:
        return ["needs exactly project_roles, registry_roles and bucket_roles, and may have grants and acts_as_runners"]
    if access.get("acts_as_runners", True) is not True or "acts_as_runners" in access and not spec["compute"]:
        return ["acts_as_runners is true or left out, and only for a project with runners"]
    if type(access["bucket_roles"]) is not dict or not all(
            type(b) is dict and set(b) == {"role", "under"} for b in access["bucket_roles"].values()):
        return ["bucket_roles needs a role and a folder (under) for each bucket"]
    bad, listed = [], [access["project_roles"], access["registry_roles"]]
    if not all(type(x) is list and len(set(map(str, x))) == len(x) for x in listed):
        return ["needs lists of different roles"]
    ours = [r for r in listed[0] if type(r) is str and r in cfg["roles"]]
    bad += [f"may not have {r} on the whole project: it would reach every bucket" for r in ours if any(p.startswith("storage.") for p in cfg["roles"][r])]
    bad += [f"may not have {r} on the whole project: it would act as every account" for r in ours if "iam.serviceAccounts.actAs" in cfg["roles"][r]]
    bad += grant_problems(access.get("grants", []), cfg)
    bad += [f"may not have {r} on the whole project: Google's roles for storage and accounts reach every bucket or account there"
            for r in listed[0] if str(r).startswith(("roles/iam.", "roles/storage."))]
    bad += [f"may not have {b['role']} in a bucket: only Google's roles for creating or reading objects" for b in access["bucket_roles"].values()
            if b["role"] not in ("roles/storage.objectCreator", "roles/storage.objectViewer")]
    for role in [*[r for r in listed[0] if r not in ours], *listed[1], *[b["role"] for b in access["bucket_roles"].values()]]:
        if type(role) is not str or not re.fullmatch(r"roles/[a-z]+\.[A-Za-z.]+", role) or "admin" in role.lower():
            bad.append(f"may not have {role}")          # roles/owner, editor and viewer have no dot
    for bucket, b in access["bucket_roles"].items():
        if bucket not in spec["buckets"]:
            bad.append(f"names {bucket}, which isn't a bucket of this project")
        if type(b["under"]) is not str or not re.fullmatch(r"([a-z0-9][a-z0-9_-]*/)+", b["under"]):
            bad.append(f"needs a folder that ends with / in {bucket}")
    if access["registry_roles"] and not spec.get("registry"):
        bad.append("has a registry role, but the project has no registry")
    return bad


def grant_problems(grants, cfg):
    """What is wrong with an account's roles on buckets, which may be another project's. `under` is a list of folders. None means the
    whole bucket: never for creating, and always for listing, which Google can't limit to a folder this way (README)."""
    if type(grants) is not list or not all(type(g) is dict and set(g) == {"bucket", "role", "under"} and type(g["under"]) is list
                                           and type(g["role"]) is str for g in grants):
        return ["grants needs a list of bucket, role and under"]
    bad, buckets = [], {b for s in cfg["projects"].values() for b in s["buckets"]} - {SEALED}
    if len({(str(g["bucket"]), g["role"]) for g in grants}) < len(grants):
        bad.append("has the same role on a bucket twice")
    for g in grants:
        where, permissions = f"{g['role']} on {g['bucket']}", cfg["roles"].get(g["role"], [])
        if g["bucket"] not in buckets:
            bad.append(f"names {g['bucket']}, which isn't a bucket that a job may use")
        if not permissions or not all(str(p).startswith("storage.objects.") for p in permissions):
            bad.append(f"may not have {where}: it isn't one of our roles for objects")
        if not all(type(u) is str and re.fullmatch(r"([a-z0-9][a-z0-9_-]*/)+", u) for u in g["under"]):
            bad.append(f"{where} needs folders that end with /")
        if "storage.objects.list" in permissions and g["under"]:
            bad.append(f"{where}: a listing can't be limited to a folder")
        if "storage.objects.create" in permissions and not g["under"]:
            bad.append(f"{where}: creating needs a folder")
    return bad


def custom_role_problems(role_id, r):
    """What is wrong with one of our own roles in config.json: named permissions, for one Google account of this
    project, in place of one of Google's roles."""
    if not re.fullmatch(r"[A-Za-z0-9_.]{3,64}", role_id):       # Google's rule for the ID
        return ["isn't a custom role ID"]
    if type(r) is not dict or set(r) != {"permissions", "member", "replaces"}:
        return ["needs exactly permissions, member and replaces"]
    p, bad = r["permissions"], []
    if type(p) is not list or not p or len(set(map(str, p))) < len(p) or not all(
            type(x) is str and re.fullmatch(r"[a-z]+\.[A-Za-z]+\.[A-Za-z]+", x) for x in p):
        bad.append("needs a list of different permissions, like cloudbuild.builds.create")
    if type(r["member"]) is not str or not re.fullmatch(r"serviceAccount:\{number\}@[a-z-]+\.gserviceaccount\.com", r["member"]):
        bad.append("needs one Google account of this project as its member, like serviceAccount:{number}@...")
    if type(r["replaces"]) is not str or not re.fullmatch(r"roles/[a-z]+\.[A-Za-z.]+", r["replaces"]):
        bad.append("needs the Google role that it replaces")
    return bad


def custom_role(project, role_id):
    return f"projects/{project}/roles/{role_id}"


def live_role_problems(g, project, role_id, permissions):
    """What keeps our live role from giving exactly these permissions. A deleted or disabled role gives none
    (IAM API, projects.roles)."""
    live, bad = g.read(["iam", "roles", "describe", role_id, f"--project={project}"]), []
    have, want = set(live.get("includedPermissions", [])), set(permissions)
    if live["name"] != custom_role(project, role_id):
        bad.append(f"is {live['name']}")
    if live.get("deleted"):
        bad.append("is deleted")
    if live.get("stage") != "GA":
        bad.append(f"has the stage {live.get('stage')}, not GA")
    if have - want:
        bad.append("also allows " + ", ".join(sorted(have - want)))
    if want - have:
        bad.append("doesn't allow " + ", ".join(sorted(want - have)))
    return bad


def account_email(project, sa):
    return f"{sa}@{project}.iam.gserviceaccount.com"


def folder_condition(bucket, *under):
    return " || ".join(f'resource.name.startsWith("projects/_/buckets/{bucket}/objects/{u}")' for u in under) or None


def accounts_of(spec):
    """The service accounts of a project: the listed ones, and twice as many runners as jobs at once (plan 2c), without any role."""
    runners = [f"sa-runner-{i:02}" for i in range(1, 2 * spec.get("max_concurrent_jobs", 0) + 1)]
    return {**spec.get("service_accounts", {}), **{r: {"project_roles": [], "registry_roles": [], "bucket_roles": {}} for r in runners}}


def full_role(project, role):
    """Google's role as it is; ours as the project that holds the resource names it."""
    return role if role.startswith("roles/") else custom_role(project, role)


def our_roles(cfg, project):
    """The roles of ours that something in this project is granted with."""
    prefix = custom_role(project, "")
    return sorted({role[len(prefix):] for rows in our_access(cfg, project).values() for role, _, _ in rows if role.startswith(prefix)})


def our_access(cfg, project):
    """What our own service accounts must have in this project, exactly: {where: {(role, member, condition or None)}}, where
    `where` is "project", "registry", a bucket's name or the email of one of the project's accounts. The members may be
    another project's: the studies coordinator uses the open buckets of strathe-ci."""
    spec = cfg["projects"][project]
    runners = [account_email(project, sa) for sa in accounts_of(spec) if sa.startswith("sa-runner-")]
    want = {"project": set(), "registry": set(), **{b: set() for b in spec["buckets"]},
            **{account_email(project, sa): set() for sa in accounts_of(spec)}}
    for home, other in cfg["projects"].items():
        for sa, access in accounts_of(other).items():
            member = "serviceAccount:" + account_email(home, sa)
            for g in access.get("grants", []):
                if g["bucket"] in spec["buckets"]:
                    want[g["bucket"]].add((full_role(project, g["role"]), member, folder_condition(g["bucket"], *g["under"])))
            if home != project:
                continue
            want["project"] |= {(full_role(project, role), member, None) for role in access["project_roles"]}
            want["registry"] |= {(role, member, None) for role in access["registry_roles"]}
            for bucket, b in access["bucket_roles"].items():
                want[bucket].add((b["role"], member, folder_condition(bucket, b["under"])))
            for runner in runners if access.get("acts_as_runners") else []:
                want[runner].add((full_role(project, "stratheRunnerUser"), member, None))
    return want


def bindings(policy):
    """Every (role, member, condition or None) in a policy. A condition that can't be read is never None."""
    return {(b["role"], m, b["condition"].get("expression", "unreadable") if b.get("condition") else None)
            for b in policy.get("bindings", []) for m in b.get("members", [])}


def differences(have, allowed, needed, extra="access granted to "):
    """What is there and not allowed, then what is needed and not there."""
    def show(x):
        return f"{x[0]}: {x[1]}" + (f" if {x[2]}" if x[2] else "")
    return [extra + "; ".join(map(show, sorted(have - allowed, key=str)))] * bool(have - allowed) + \
           ["missing " + "; ".join(map(show, sorted(needed - have, key=str)))] * bool(needed - have)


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
        self.said = ""                          # what the last command wrote besides its answer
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
        self.said = p.stderr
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
