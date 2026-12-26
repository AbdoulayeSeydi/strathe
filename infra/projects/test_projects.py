"""Offline tests for T0-07: apply.py and check.py against a fake Google Cloud. No network, no login."""
import copy
import json
import re

import pytest

import apply
import check
import common as c

ACCOUNT = "ABCDEF-012345-6789AB"
CFG = c.load_config()
KILL = CFG["kill_switch"]
MEMBER = c.kill_member(CFG)


class FakeCloud:
    """Holds the state, applies the commands apply.py issues, and answers reads in the API's shapes.
    An unknown command or flag raises, so a typo can't pass."""

    def __init__(self):
        host = KILL["project"]
        self.log, self.fail_on = [], None
        self.drop_grants = False
        self.projects = {host: self.new_project(host, 1)}
        self.projects[host]["policy"] = [{"role": KILL["role"], "members": [MEMBER]}]
        self.linked = {host}
        self.buckets, self.repos = {}, {}
        topic = f"projects/{host}/topics/{KILL['topic']}"
        self.function = {"state": "ACTIVE", "eventTrigger": {"pubsubTopic": topic}, "serviceConfig": {
            "serviceAccountEmail": KILL["service_account"],
            "environmentVariables": {"BILLING_ACCOUNT": f"billingAccounts/{ACCOUNT}"}}}
        period = {"startDate": {"year": 2026, "month": 12, "day": 1}}
        self.budgets = [
            {"displayName": KILL["gross_budget"], "notificationsRule": {"pubsubTopic": topic},
             "budgetFilter": {"creditTypesTreatment": "EXCLUDE_ALL_CREDITS", "customPeriod": period}},
            {"displayName": KILL["net_budget"], "notificationsRule": {"pubsubTopic": topic},
             "budgetFilter": {"creditTypesTreatment": "INCLUDE_ALL_CREDITS", "calendarPeriod": "MONTH"}}]

    @staticmethod
    def new_project(name, number):
        return {"projectId": name, "projectNumber": str(number), "lifecycleState": "ACTIVE", "policy": [],
                "services": {"storage.googleapis.com"}, "prefs": {},
                "quota": {"CPUS": 72, "N2_CPUS": 24, "C2_CPUS": 50, "COMMITTED_CPUS": 500, "DISKS_TOTAL_GB": 4096,
                          "CPUS_ALL_REGIONS": 64}}

    def run(self, args):
        self.log.append(args)
        if self.fail_on and " ".join(args).startswith(self.fail_on):
            raise c.GcloudError(self.fail_on)
        pos, flags = [], {}
        for a in args:
            if a.startswith("--"):
                k, _, v = a[2:].partition("=")
                flags.setdefault(k, []).append(v)
            else:
                pos.append(a)
        flags.pop("format", None)
        self.flags, self.used = flags, set()
        out = self.dispatch(pos)
        assert set(flags) <= self.used, f"unexpected flags {set(flags) - self.used} in {args}"
        return "" if out is None else json.dumps(out, default=sorted)

    def read(self, args):
        out = self.run([*args, "--format=json"])
        return json.loads(out) if out.strip() else []

    def f(self, name, default=None):
        self.used.add(name)
        return self.flags.get(name, [default])[0]

    def proj(self):
        return self.projects[self.f("project")]

    def dispatch(self, pos):
        cmd = " ".join(pos)
        if cmd == "projects list":
            return [p for p in self.projects.values() if f"projectId={p['projectId']}" == self.f("filter")]
        if pos[:2] == ["projects", "create"]:
            self.f("name")
            self.projects[pos[2]] = self.new_project(pos[2], 100 + len(self.projects))
        elif pos[:2] == ["projects", "get-iam-policy"]:
            return {"bindings": self.projects[pos[2]]["policy"]}
        elif pos[:2] == ["projects", "add-iam-policy-binding"]:
            assert self.f("condition") == "None"
            b = {"role": self.f("role"), "members": [self.f("member")]}
            if not self.drop_grants:
                self.projects[pos[2]]["policy"].append(b)
        elif pos[:2] == ["projects", "remove-iam-policy-binding"]:
            role, member = self.f("role"), self.f("member")
            self.f("condition")
            for b in self.projects[pos[2]]["policy"]:
                if b["role"] == role:
                    b["members"].remove(member)
        elif cmd == "billing projects list":
            assert self.f("billing-account") == ACCOUNT
            return [{"projectId": p, "billingEnabled": True} for p in self.linked]
        elif pos[:3] == ["billing", "projects", "link"]:
            assert self.f("billing-account") == ACCOUNT
            self.linked.add(pos[3])
        elif cmd == "billing budgets list":
            self.f("billing-account"), self.f("billing-project")
            return self.budgets
        elif cmd == "billing budgets create":
            self.f("billing-account"), self.f("billing-project"), self.f("threshold-rule")
            y, m, d = map(int, self.f("start-date").split("-"))
            project = self.f("filter-projects").split("/")[1]
            self.budgets.append({
                "displayName": self.f("display-name"),
                "amount": {"specifiedAmount": {"currencyCode": "USD", "units": self.f("budget-amount")[:-3]}},
                "budgetFilter": {"projects": ["projects/" + self.projects[project]["projectNumber"]],
                                 "creditTypesTreatment": self.f("credit-types-treatment").upper().replace("-", "_"),
                                 "customPeriod": {"startDate": {"year": y, "month": m, "day": d}}},
                "thresholdRules": [{"thresholdPercent": float(t.split("=")[1]), "spendBasis": "CURRENT_SPEND"}
                                   for t in self.flags["threshold-rule"]]})
        elif cmd == "services list":
            self.f("enabled")
            return [{"config": {"name": s}} for s in sorted(self.proj()["services"])]
        elif pos[:2] == ["services", "enable"]:
            p = self.proj()
            p["services"] |= set(pos[2:])
            if "compute.googleapis.com" in pos:      # what Google does in a project without an organisation
                p["policy"].append({"role": "roles/editor", "members": [
                    f"serviceAccount:{p['projectNumber']}-compute@developer.gserviceaccount.com",
                    f"serviceAccount:{p['projectNumber']}@cloudservices.gserviceaccount.com"]})
        elif pos[:3] == ["compute", "regions", "describe"]:
            assert pos[3] == "us-central1"
            return {"quotas": [{"metric": m, "limit": v} for m, v in self.proj()["quota"].items()
                               if m != "CPUS_ALL_REGIONS"]}
        elif cmd == "compute project-info describe":
            return {"quotas": [{"metric": m, "limit": v} for m, v in self.proj()["quota"].items()
                               if m == "CPUS_ALL_REGIONS"]}
        elif cmd == "beta quotas info list":
            self.f("service"), self.f("billing-project")
            return [{"quotaId": f"ID-{m}", "metric": f"compute.googleapis.com/{m.lower()}",
                     **({} if m == "CPUS_ALL_REGIONS" else {"dimensions": ["region"]})} for m in self.proj()["quota"]]
        elif cmd == "beta quotas preferences list":
            self.f("billing-project")
            return [{"name": f"projects/1/locations/global/quotaPreferences/{k}"} for k in self.proj()["prefs"]]
        elif cmd == "beta quotas preferences create":
            self.f("service"), self.f("billing-project"), self.f("allow-high-percentage-quota-decrease")
            metric = self.f("quota-id")[3:]
            assert self.f("dimensions") == (None if metric == "CPUS_ALL_REGIONS" else "region=us-central1")
            self.proj()["prefs"][self.f("preference-id")] = 1
            self.proj()["quota"][metric] = int(self.f("preferred-value"))
        elif cmd == "storage buckets list":
            self.f("raw")
            n = self.proj()["projectNumber"]
            return [b for b in self.buckets.values() if b["projectNumber"] == n]
        elif pos[:3] == ["storage", "buckets", "describe"]:
            self.f("raw")
            if pos[3][5:] not in self.buckets:
                raise c.GcloudError("not found")
            return self.buckets[pos[3][5:]]
        elif pos[:3] == ["storage", "buckets", "create"]:
            b = {"name": pos[3][5:], "projectNumber": self.proj()["projectNumber"],
                 "location": self.f("location").upper(), "storageClass": self.f("default-storage-class"),
                 "iamConfiguration": {
                     "uniformBucketLevelAccess": {"enabled": self.f("uniform-bucket-level-access") == ""},
                     "publicAccessPrevention": "enforced" if self.f("public-access-prevention") == "" else "inherited"},
                 "softDeletePolicy": {"retentionDurationSeconds": self.f("soft-delete-duration", "604800")}}
            if self.f("retention-period"):
                b["retentionPolicy"] = {"retentionPeriod": self.f("retention-period").rstrip("s")}
            if self.f("lifecycle-file"):
                with open(self.f("lifecycle-file"), encoding="utf-8") as fh:
                    b["lifecycle"] = json.load(fh)
            assert b["name"] not in self.buckets
            self.buckets[b["name"]] = b
        elif pos[:3] == ["storage", "buckets", "update"]:
            self.f("versioning")
            self.buckets[pos[3][5:]]["versioning"] = {"enabled": True}
        elif cmd == "artifacts repositories list":
            self.f("location")
            p = self.f("project")
            return [r for r in self.repos.values() if r["project"] == p]
        elif pos[:3] == ["artifacts", "repositories", "create"]:
            self.f("repository-format")
            loc, p = self.f("location"), self.f("project")
            self.repos[pos[3]] = {"name": f"projects/{p}/locations/{loc}/repositories/{pos[3]}", "project": p,
                                  "format": "DOCKER", "dockerConfig": {"immutableTags": self.f("immutable-tags") == ""}}
        elif pos[:3] == ["artifacts", "repositories", "describe"]:
            self.f("location"), self.f("project")
            return self.repos[pos[3]]
        elif pos[:2] == ["functions", "describe"]:
            self.f("region"), self.f("project")
            return self.function
        else:
            raise AssertionError(f"unknown command: {cmd}")


READS = re.compile(r"\b(list|describe|get-iam-policy)\b")


def writes(cloud):
    return [a for a in cloud.log if not READS.search(" ".join(a[:5]))]


def do_apply(cloud, execute=True):
    out = []
    apply.Applier(cloud, CFG, ACCOUNT, execute, out.append).all()
    return out


def failures(cloud):
    chk = check.Checker(cloud, CFG, ACCOUNT)
    ok = chk.all()
    bad = [f"{w}: {what} ({d})" for passed, w, what, d in chk.results if not passed]
    assert ok == (not bad)
    return bad


@pytest.fixture(scope="module")
def built():
    cloud = FakeCloud()
    do_apply(cloud)
    return cloud


@pytest.fixture
def cloud(built):
    return copy.deepcopy(built)


def test_apply_then_check_passes(cloud):
    assert failures(cloud) == []


def test_apply_twice_changes_nothing(cloud):
    cloud.log.clear()
    do_apply(cloud)
    assert writes(cloud) == []


def test_dry_run_changes_nothing_and_hides_the_account():
    cloud = FakeCloud()
    out = do_apply(cloud, execute=False)
    assert writes(cloud) == [] and set(cloud.projects) == {KILL["project"]}
    assert ACCOUNT not in "\n".join(out) and "RUN " not in "\n".join(out)


def test_check_is_read_only(cloud):
    cloud.log.clear()
    failures(cloud)
    assert cloud.log and writes(cloud) == []


def test_kill_switch_role_is_granted_before_billing_is_linked():
    cloud = FakeCloud()
    do_apply(cloud)
    for p in CFG["projects"]:
        grant = next(i for i, a in enumerate(cloud.log) if a[:3] == ["projects", "add-iam-policy-binding", p])
        link = next(i for i, a in enumerate(cloud.log) if a[:4] == ["billing", "projects", "link", p])
        assert grant < link


def test_billing_is_not_linked_if_the_grant_did_not_take():
    cloud = FakeCloud()
    cloud.drop_grants = True
    with pytest.raises(SystemExit, match="Billing was not linked"):
        do_apply(cloud)
    assert cloud.linked == {KILL["project"]}


def test_apply_continues_after_a_failure():
    cloud = FakeCloud()
    cloud.fail_on = "storage buckets create gs://strathe-sealed"
    with pytest.raises(c.GcloudError):
        do_apply(cloud)
    cloud.fail_on = None
    do_apply(cloud)
    assert failures(cloud) == []


def test_versioning_is_completed_after_an_interrupted_create():
    cloud = FakeCloud()
    cloud.fail_on = "storage buckets update gs://strathe-results"
    with pytest.raises(c.GcloudError):
        do_apply(cloud)
    cloud.fail_on = None
    do_apply(cloud)
    assert failures(cloud) == []


def test_a_quota_already_below_the_cap_is_left_alone():
    cloud = FakeCloud()
    new = FakeCloud.new_project
    cloud.new_project = lambda n, i: {**new(n, i), "quota": {"CPUS": 24, "CPUS_ALL_REGIONS": 12}}
    do_apply(cloud)
    assert not any("preferences" in a and "create" in a for a in cloud.log)
    assert failures(cloud) == []


def test_apply_refuses_if_the_kill_switch_is_broken():
    cloud = FakeCloud()
    cloud.function["state"] = "FAILED"
    with pytest.raises(SystemExit, match="Nothing was changed"):
        do_apply(cloud)
    assert writes(cloud) == []


# Each entry breaks one setting; the check must name it.
def _policy(cl, p):
    return cl.projects[p]["policy"]


def _budget(cl, name):
    return next(b for b in cl.budgets if b["displayName"] == name)


def _ungrant(p):
    return lambda cl: cl.projects[p].update(policy=[b for b in _policy(cl, p) if b["role"] != KILL["role"]])


def _conditional(cl):
    for b in _policy(cl, "strathe-ci"):
        b["condition"] = {"expression": "request.time < timestamp('2027-01-01T00:00:00Z')"}


def _stranger(cl):
    cl.projects["someone-elses-idea"] = cl.new_project("someone-elses-idea", 999)
    cl.linked.add("someone-elses-idea")


def _bucket(name, **change):
    return lambda cl: cl.buckets[name].update(change)


def _iam_off(cl):
    cl.buckets["strathe-sealed"]["iamConfiguration"]["publicAccessPrevention"] = "inherited"


def _ubla_off(cl):
    cl.buckets["strathe-sealed"]["iamConfiguration"]["uniformBucketLevelAccess"] = {"enabled": False}


def _archive(**change):
    def go(cl):
        n = cl.projects["strathe-store"]["projectNumber"]
        cl.buckets["arch"] = {**copy.deepcopy(cl.buckets["strathe-sealed"]), "name": "arch", "projectNumber": n,
                              "location": "US-EAST1", "storageClass": "ARCHIVE", **change}
    return go


def _filter(name, **change):
    return lambda cl: _budget(cl, name)["budgetFilter"].update(change)


def _env(**change):
    return lambda cl: cl.function["serviceConfig"]["environmentVariables"].update(change)


def _monthly(name):
    def go(cl):
        _budget(cl, name)["budgetFilter"].pop("customPeriod")
        _budget(cl, name)["budgetFilter"]["calendarPeriod"] = "MONTH"
    return go


BREAKS = {
    "ci grant missing": (_ungrant("strathe-ci"), "strathe-ci: kill switch can unlink it"),
    "studies grant missing": (_ungrant("strathe-studies"), "strathe-studies: kill switch can unlink it"),
    "store grant missing": (_ungrant("strathe-store"), "strathe-store: kill switch can unlink it"),
    "host grant missing": (_ungrant(KILL["project"]), "strathe-remediation-plan: kill switch can unlink it"),
    "grant is conditional": (_conditional, "strathe-ci: kill switch can unlink it"),
    "a linked project outside the config": (_stranger, "someone-elses-idea: kill switch can unlink it"),
    "not linked": (lambda cl: cl.linked.discard("strathe-ci"), "strathe-ci: linked"),
    "project missing": (lambda cl: cl.projects["strathe-ci"].update(lifecycleState="DELETE_REQUESTED"),
                        "strathe-ci: exists"),
    "function inactive": (lambda cl: cl.function.update(state="FAILED"), "not ACTIVE"),
    "function account": (lambda cl: cl.function["serviceConfig"].update(serviceAccountEmail="x@y"), "runs as x@y"),
    "function topic": (lambda cl: cl.function.update(eventTrigger={}), "isn't triggered by topic"),
    "gross stop raised": (_env(GROSS_STOP_USD="290"), "gross stop is above"),
    "net stop raised": (_env(NET_STOP_USD="5"), "net stop is above"),
    "other account": (_env(BILLING_ACCOUNT="billingAccounts/0"), "different billing account"),
    "budget renamed": (_env(GROSS_BUDGET_NAME="old"), "listens for budget"),
    "gross budget missing": (lambda cl: cl.budgets.pop(0), "exactly one budget"),
    "gross counts credits": (_filter(KILL["gross_budget"], creditTypesTreatment="INCLUDE_ALL_CREDITS"), "must use"),
    "gross covers one project": (_filter(KILL["gross_budget"], projects=["projects/1"]), "whole billing account"),
    "gross is monthly": (_monthly(KILL["gross_budget"]), "starts again at zero"),
    "net topic": (lambda cl: _budget(cl, KILL["net_budget"]).pop("notificationsRule"), "doesn't publish"),
    "alert counts credits": (_filter("strathe-ci alerts", creditTypesTreatment="INCLUDE_ALL_CREDITS"), "never alerts"),
    "alert is monthly": (_monthly("strathe-ci alerts"), "starts again each period"),
    "alert on other project": (_filter("strathe-ci alerts", projects=["projects/1"]), "exactly this project"),
    "alert amount": (lambda cl: _budget(cl, "strathe-store alerts")["amount"]["specifiedAmount"].update(units="99"),
                     "amount isn't $10"),
    "alert thresholds": (lambda cl: _budget(cl, "strathe-ci alerts")["thresholdRules"].pop(), "alerts at"),
    "alert missing": (lambda cl: cl.budgets.pop(), "strathe-store: alert budget"),
    "regional quota": (lambda cl: cl.projects["strathe-ci"]["quota"].update(CPUS=72), "vCPU quotas at most 32"),
    "family quota": (lambda cl: cl.projects["strathe-ci"]["quota"].update(C2_CPUS=50), "C2_CPUS"),
    "global quota": (lambda cl: cl.projects["strathe-studies"]["quota"].update(CPUS_ALL_REGIONS=33), "ALL_REGIONS"),
    "no global quota": (lambda cl: cl.projects["strathe-ci"]["quota"].pop("CPUS_ALL_REGIONS"), "all-regions vCPU"),
    "editor account": (lambda cl: _policy(cl, "strathe-ci").append(
        {"role": "roles/editor", "members": ["serviceAccount:bot@x"]}), "Owner or Editor"),
    "service off": (lambda cl: cl.projects["strathe-ci"]["services"].discard("compute.googleapis.com"), "missing:"),
    "compute in store": (lambda cl: cl.projects["strathe-store"]["services"].add("compute.googleapis.com"),
                         "has no compute"),
    "bucket missing": (lambda cl: cl.buckets.pop("strathe-sealed"), "strathe-sealed"),
    "bucket elsewhere": (_bucket("strathe-data-open", location="US"), "is in US"),
    "bucket not ours": (_bucket("strathe-data-open", projectNumber="7"), "another project"),
    "public access": (_iam_off, "public-access"),
    "uniform access": (_ubla_off, "uniform"),
    "retention shorter": (_bucket("strathe-results", retentionPolicy={"retentionPeriod": "60"}), "90 days"),
    "retention locked": (_bucket("strathe-results", retentionPolicy={"retentionPeriod": "7776000", "isLocked": True}),
                         "LOCKED"),
    "retention on partner data": (_bucket("strathe-data-partner", retentionPolicy={"retentionPeriod": "60"}),
                                  "no retention"),
    "versioning off": (_bucket("strathe-results", versioning={}), "versioning must be on"),
    "versioning on partner data": (_bucket("strathe-data-partner", versioning={"enabled": True}), "must be off"),
    "soft delete on sealed": (_bucket("strathe-sealed", softDeletePolicy={"retentionDurationSeconds": "604800"}),
                              "soft delete"),
    "soft delete unknown": (_bucket("strathe-sealed", softDeletePolicy={}), "soft delete"),
    "checkpoints kept": (_bucket("strathe-checkpoints", lifecycle={}), "after 30 days"),
    "results expire": (_bucket("strathe-results", lifecycle={"rule": [{"action": {"type": "Delete"},
                                                                       "condition": {"age": 1}}]}), "no lifecycle"),
    "tags mutable": (lambda cl: cl.repos["strathe"].update(dockerConfig={}), "immutable"),
    "clean-up policy": (lambda cl: cl.repos["strathe"].update(cleanupPolicies={"x": {}}), "clean-up policy"),
    "archive in compute region": (_archive(location="US-CENTRAL1"), "not us-east1"),
    "archive class": (_archive(storageClass="STANDARD"), "ARCHIVE"),
    "unreadable": (lambda cl: setattr(cl, "fail_on", "projects get-iam-policy strathe-ci"), "couldn't be checked"),
}


@pytest.mark.parametrize("name", BREAKS)
def test_check_catches(cloud, name):
    change, expected = BREAKS[name]
    change(cloud)
    bad = failures(cloud)
    assert any(expected in line for line in bad), bad


def test_a_good_archive_bucket_passes(cloud):
    _archive()(cloud)
    assert failures(cloud) == []


def test_lifecycle_file_matches_the_config():
    days = CFG["projects"]["strathe-studies"]["buckets"]["strathe-checkpoints"]["delete_after_days"]
    rule = json.loads((c.HERE / "checkpoints_lifecycle.json").read_text())["rule"]
    assert rule == [{"action": {"type": "Delete"}, "condition": {"age": days}}]


def test_config_keeps_the_plans_rules():
    p = CFG["projects"]
    retained = {b for s in p.values() for b, v in s["buckets"].items() if v.get("retention_days")}
    assert retained == {"strathe-results"}                                   # A-072
    assert not p["strathe-store"]["buckets"] and p["strathe-store"]["archive_region"] != CFG["compute_region"]
    assert sum(s["alert_budget_usd"] for s in p.values()) == KILL["gross_stop_usd"] == 250


@pytest.mark.parametrize("bad", ["", None, "ABC", "ABCDEF-012345-6789AB; rm"])
def test_a_malformed_billing_account_is_refused(bad, monkeypatch):
    monkeypatch.delenv("STRATHE_BILLING_ACCOUNT", raising=False)
    with pytest.raises(SystemExit):
        c.billing_account(bad)
