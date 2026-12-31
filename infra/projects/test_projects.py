"""Offline tests for T0-07: apply.py and check.py against a fake Google Cloud. No network, no login."""
import copy
import json
import re
from typing import Any

import pytest

import apply
import check
import common as c

ACCOUNT = "ABCDEF-012345-6789AB"
CFG = c.load_config()
KILL = CFG["kill_switch"]
MEMBER = c.kill_member(CFG)
HOST = KILL["project"]
OWNER = "owner@example.com"


def default_bucket_policy(project):
    """What Cloud Storage grants on a new bucket with uniform access (its IAM roles page)."""
    return [{"role": f"roles/storage.legacy{r}", "members": [f"{m}:{project}" for m in who]} for r, who in (
        ("BucketOwner", ("projectEditor", "projectOwner")), ("ObjectOwner", ("projectEditor", "projectOwner")),
        ("BucketReader", ("projectViewer",)), ("ObjectReader", ("projectViewer",)))]


def default_sinks(p):
    """The two sinks of every project (Google's page on routing). _Default leaves out only what _Required holds."""
    held = [f"{a}.googleapis.com/{b}" for b in ("activity", "system_event", "access_transparency") for a in ("cloudaudit", "externalaudit")]
    return [{"name": n, "destination": f"logging.googleapis.com/projects/{p}/locations/global/buckets/{n}", "filter": how.join(f'{no}LOG_ID("{x}")' for x in held)}
            for n, how, no in (("_Default", " AND ", "NOT "), ("_Required", " OR ", ""))]


def soft_delete_seconds(text):
    """0, or whole days within Google's limits of 3 to 90 (its page on soft delete, 30 Dec 2026). The API answers in seconds."""
    assert re.fullmatch(r"0|[1-9][0-9]*d", text), text
    days = int(text.rstrip("d"))
    assert days == 0 or 3 <= days <= 90
    return str(days * 86400)


def usd(units, currency="USD"):
    return {"specifiedAmount": {"currencyCode": currency, "units": str(units)}}


class FakeCloud:
    """Holds the state, applies the commands apply.py issues, and answers reads in the API's shapes.
    An unknown command or flag raises, so a typo can't pass."""

    def __init__(self):
        host = KILL["project"]
        self.log, self.fail_on = [], None
        self.drop_grants = False
        self.drop_role = self.wrong_role = self.drop_role_grant = False      # what Google might do without an error
        self.roles = {}
        self.projects = {host: self.new_project(host, 1)}
        self.projects[host]["policy"].append({"role": KILL["role"], "members": [MEMBER]})
        self.bucket_policy, self.repo_policy = {}, {}
        self.accounts: dict[str, dict] = {}
        self.keys, self.account_policy = {}, {}
        self.linked = {host}
        self.buckets, self.repos = {}, {}
        self.networks, self.subnets, self.rules, self.policies, self.addresses, self.routers, self.databases = [], [], [], [], [], [], []
        self.vms, self.hmac = [], []
        self.views, self.view_policy, self.metrics, self.alerts, self.channels, self.timers = {}, {}, {}, {}, {}, []
        self.services, self.service_rights, self.jobs = {}, {}, []       # Cloud Run in the two compute projects
        self.log_buckets, self.sinks = {}, {}                            # what someone changed; otherwise as Google makes them
        self.unlisted_channel = False                                    # a new email channel that no list shows yet
        self.elsewhere, self.search_misses = [], set()                   # policies that only the search finds, and projects that it misses
        self.entries: list[dict] = [{"resource.type": "cloud_run_revision", "resource.labels.service_name": "billing-stop", "httpRequest.status": 204,
                         "logName": f"projects/{host}/logs/run.googleapis.com%2Frequests"}]
        self.said, self.logins, self.managed = "", [OWNER], []
        # The kill switch's project as Google's pages describe one with a function. Only the owner can see the real one.
        self.projects[host]["services"] |= {f"{s}.googleapis.com" for s in ("iam", "artifactregistry", "cloudfunctions", "run", "pubsub", "cloudbuild", "eventarc", "cloudbilling",
                                                                              "containerregistry")}
        for sa in ("sa-billing-stop", "sa-fn-build"):
            self.accounts[c.account_email(host, sa)] = {"email": c.account_email(host, sa), "uniqueId": f"9{len(self.accounts):05}"}
        for b in ("gcf-v2-sources-1-us-central1", "gcf-v2-uploads-1-us-central1.cloudfunctions.appspot.com"):
            self.buckets[b] = {"name": b, "projectNumber": "1", "location": "US-CENTRAL1", "iamConfiguration": {"uniformBucketLevelAccess": {"enabled": True}}}
            self.bucket_policy[b] = default_bucket_policy(host)
        self.repos["gcf-artifacts"] = {"name": f"projects/{host}/locations/us-central1/repositories/gcf-artifacts", "project": host}
        self.host_repo_policy, self.function_policy, self.service_policy = {}, {}, {}
        self.pubsub: dict[str, dict] = {"topics": {KILL["topic"]: [{"role": "roles/pubsub.publisher", "members": [
            "serviceAccount:billing-budget-alert@system.gserviceaccount.com"]}]}, "subscriptions": {"eventarc-us-central1-billing-stop-1-sub-2": []}}
        # The live one as the owner described it on 29 Dec 2026 (inbox #56)
        self.subs = {"eventarc-us-central1-billing-stop-1-sub-2": {
            "topic": f"projects/{host}/topics/{KILL['topic']}", "state": "ACTIVE", "expirationPolicy": {},
            "pushConfig": {"pushEndpoint": "https://billing-stop-abc-uc.a.run.app?__GCP_CloudEventsMode=X",
                           "oidcToken": {"serviceAccountEmail": KILL["service_account"], "audience": "https://billing-stop-abc-uc.a.run.app"}}}}
        self.topic = {}
        self.projects[host]["policy"].append({"role": "roles/run.invoker", "members": [MEMBER]})
        self.run_services, self.run_jobs = ["billing-stop"], []
        self.billing_policy = [{"role": "roles/billing.admin", "members": [f"user:{OWNER}"]}, {"role": "roles/billing.viewer", "members": [MEMBER]}]
        topic = f"projects/{host}/topics/{KILL['topic']}"
        self.function = {"state": "ACTIVE", "eventTrigger": {"pubsubTopic": topic, "retryPolicy": "RETRY_POLICY_RETRY"},
                         "serviceConfig": {
            "service": f"projects/{host}/locations/us-central1/services/billing-stop",
            "uri": "https://billing-stop-abc-uc.a.run.app",
            "serviceAccountEmail": KILL["service_account"],
            "environmentVariables": {"BILLING_ACCOUNT": f"billingAccounts/{ACCOUNT}", "GROSS_BUDGET_ID": "g-1",
                                     "NET_BUDGET_ID": "n-1", "HOST_PROJECT": host}}}
        period = {"startDate": {"year": 2026, "month": 12, "day": 1}}
        self.budgets = [
            {"name": f"billingAccounts/{ACCOUNT}/budgets/g-1", "displayName": KILL["gross_budget"], "amount": usd(300), "notificationsRule": {"pubsubTopic": topic},
             "budgetFilter": {"creditTypesTreatment": "EXCLUDE_ALL_CREDITS", "customPeriod": period}},
            {"name": f"billingAccounts/{ACCOUNT}/budgets/n-1", "displayName": KILL["net_budget"], "amount": usd(1), "notificationsRule": {"pubsubTopic": topic},
             "budgetFilter": {"creditTypesTreatment": "INCLUDE_ALL_CREDITS", "calendarPeriod": "MONTH"}}]

    @staticmethod
    def new_project(name, number):
        return {"projectId": name, "projectNumber": str(number), "lifecycleState": "ACTIVE",
                "policy": [{"role": "roles/owner", "members": [f"user:{OWNER}"]}],
                "services": set(CFG["default_services"]), "prefs": {},
                "quota": {"CPUS": 72, "N2_CPUS": 24, "C2_CPUS": 50, "COMMITTED_CPUS": 500, "DISKS_TOTAL_GB": 4096,
                          "CPUS_ALL_REGIONS": 64}}

    @staticmethod
    def net(name, project, auto=False):
        return {"name": name, "selfLink": f"https://x/projects/{project}/global/networks/{name}", "autoCreateSubnetworks": auto}

    def grant(self, project, role):
        """A role of ours exists only in the project that holds the resource, as Google has it."""
        role, member = role or self.f("role"), self.f("member")[15:]
        assert role.startswith("roles/") or (role in self.roles and role.split("/")[1] == project), role
        assert member in self.accounts, member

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
        if self.f("help") == "":
            assert cmd == "quotas preferences"
            return None
        if cmd == "auth list":
            assert self.f("filter") == "status:ACTIVE"
            return [{"account": a, "status": "ACTIVE"} for a in self.logins]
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
            assert not b["role"].startswith("projects/") or b["role"] in self.roles or self.drop_role
            if not self.drop_grants and not (self.drop_role_grant and b["role"].startswith("projects/")):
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
        elif pos[:3] == ["billing", "accounts", "get-iam-policy"]:
            assert pos[3] == ACCOUNT
            return {"etag": "ACAB", "bindings": self.billing_policy}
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
            if "compute.googleapis.com" in pos:         # a new project's default network, and the rules it comes with
                self.networks.append(self.net("default", self.f("project"), auto=True))
                self.rules.append({"name": "default-allow-ssh", "network": self.networks[-1]["selfLink"], "direction": "INGRESS"})
            for s, role, agent in (("cloudasset", "cloudasset", "gcp-sa-cloudasset"), ("cloudscheduler", "cloudscheduler", "gcp-sa-cloudscheduler"),
                                   ("run", "run", "serverless-robot-prod")):
                if f"{s}.googleapis.com" in pos:
                    p["policy"].append({"role": f"roles/{role}.serviceAgent", "members": [
                        f"serviceAccount:service-{p['projectNumber']}@{agent}.iam.gserviceaccount.com"]})
            if "firestore.googleapis.com" in pos:
                p["policy"].append({"role": "roles/firestore.serviceAgent", "members": [
                    f"serviceAccount:service-{p['projectNumber']}@gcp-sa-firestore.iam.gserviceaccount.com"]})
            if "artifactregistry.googleapis.com" in pos:
                p["policy"].append({"role": "roles/artifactregistry.serviceAgent", "members": [
                    f"serviceAccount:service-{p['projectNumber']}@gcp-sa-artifactregistry.iam.gserviceaccount.com"]})
            if "cloudbuild.googleapis.com" in pos:      # what Google did in strathe-ci, 26 Dec 2026
                p["policy"].append({"role": "roles/cloudbuild.builds.builder", "members": [
                    f"serviceAccount:{p['projectNumber']}@cloudbuild.gserviceaccount.com"]})
                p["services"] |= {"containerregistry.googleapis.com", "iamcredentials.googleapis.com", "pubsub.googleapis.com"}
                for role, agent in (("cloudbuild.serviceAgent", "gcp-sa-cloudbuild"), ("containerregistry.ServiceAgent", "containerregistry"),
                                    ("pubsub.serviceAgent", "gcp-sa-pubsub")):
                    p["policy"].append({"role": f"roles/{role}", "members": [
                        f"serviceAccount:service-{p['projectNumber']}@{agent}.iam.gserviceaccount.com"]})
            if "compute.googleapis.com" in pos:      # what Google did in strathe-ci and strathe-studies, 26 Dec 2026
                p["services"] |= {"backupdr.googleapis.com", "oslogin.googleapis.com", "servicenetworking.googleapis.com"}
                p["policy"].append({"role": "roles/compute.serviceAgent", "members": [
                    f"serviceAccount:service-{p['projectNumber']}@compute-system.iam.gserviceaccount.com"]})
                p["policy"].append({"role": "roles/compute.instanceGroupManagerServiceAgent", "members": [
                    f"serviceAccount:{p['projectNumber']}@cloudservices.gserviceaccount.com"]})
                p["policy"].append({"role": "roles/editor", "members": [
                    f"serviceAccount:{p['projectNumber']}-compute@developer.gserviceaccount.com"]})
        elif cmd in ("compute networks list", "compute networks subnets list", "compute firewall-rules list", "compute addresses list", "compute instances list",
                     "compute routers list", "compute network-firewall-policies list", "firestore databases list"):
            rows = {"networks": self.networks, "subnets": self.subnets, "firewall-rules": self.rules, "addresses": self.addresses, "instances": self.vms,
                    "routers": self.routers, "network-firewall-policies": self.policies, "databases": self.databases}[pos[-2]]
            if pos[-2] == "network-firewall-policies":
                region = "" if self.f("global") == "" else self.f("regions")
                rows = [r for r in rows if r.get("region", "") == region]
            needs = "firestore.googleapis.com" if pos[0] == "firestore" else "compute.googleapis.com"
            if needs not in self.proj()["services"]:
                raise c.GcloudError(f"API [{needs}] not enabled")
            return [r for r in rows if f"projects/{self.f('project')}/" in r.get("network", r.get("selfLink", r["name"]))]
        elif pos[:3] == ["storage", "managed-folders", "list"]:
            assert pos[3][5:] in self.buckets
            return [m for m in self.managed if m["bucket"] == pos[3][5:]]
        elif pos[0] == "pubsub" and self.f("project") == KILL["project"]:
            if pos[2] == "list":
                more = self.subs if pos[1] == "subscriptions" else {KILL["topic"]: self.topic}
                return [{"name": f"projects/{KILL['project']}/{pos[1]}/{x}", **more.get(x, {})} for x in self.pubsub[pos[1]]]
            assert pos[2] == "get-iam-policy"
            return {"etag": "ACAB", "bindings": self.pubsub[pos[1]][pos[3]]}
        elif cmd == "run services list" and self.f("project") == KILL["project"]:
            return [{"metadata": {"name": s}} for s in self.run_services]
        elif cmd == "run jobs list" and self.f("project") == KILL["project"]:
            return [{"metadata": {"name": s}} for s in self.run_jobs]
        elif cmd == "run services get-iam-policy billing-stop" and self.f("region") == "us-central1" and self.f("project") == KILL["project"]:
            return {"etag": "ACAB", **self.service_policy}
        elif cmd == "functions get-iam-policy billing-stop" and self.f("region") == "us-central1" and self.f("project") == KILL["project"]:
            return {"etag": "ACAB", **self.function_policy}
        elif cmd == "storage hmac list":
            project = self.f("project")
            return [k for k in self.hmac if k["projectId"] == project]
        elif pos[:3] == ["compute", "networks", "create"]:
            assert self.f("subnet-mode") == "custom" and "compute.googleapis.com" in self.proj()["services"]
            self.networks.append(self.net(pos[3], self.f("project")))
        elif pos[:4] == ["compute", "networks", "subnets", "create"]:
            link = self.net(self.f("network"), self.f("project"))["selfLink"]
            assert link in [n["selfLink"] for n in self.networks]
            self.subnets.append({"name": pos[4], "network": link, "region": f"https://x/projects/{self.f('project')}/regions/{self.f('region')}",
                                 "ipCidrRange": self.f("range"), "stackType": self.f("stack-type"), "purpose": "PRIVATE",
                                 "privateIpGoogleAccess": self.f("enable-private-ip-google-access") == ""})
        elif cmd == "firestore databases create":
            assert self.f("database") == "(default)" and "firestore.googleapis.com" in self.proj()["services"]
            self.databases.append({"name": f"projects/{self.f('project')}/databases/(default)", "locationId": self.f("location"),
                                   "type": self.f("type").upper().replace("-", "_"), "databaseEdition": "STANDARD", "freeTier": True,
                                   "deleteProtectionState": "DELETE_PROTECTION_" + ("ENABLED" if self.f("delete-protection") == "" else "DISABLED"),
                                   "pointInTimeRecoveryEnablement": "POINT_IN_TIME_RECOVERY_" + ("ENABLED" if self.f("enable-pitr") == "" else "DISABLED")})
        elif pos[:3] == ["compute", "regions", "describe"]:
            assert pos[3] == "us-central1"
            return {"quotas": [{"metric": m, "limit": v} for m, v in self.proj()["quota"].items()
                               if m != "CPUS_ALL_REGIONS"]}
        elif cmd == "compute project-info describe":
            return {"quotas": [{"metric": m, "limit": v} for m, v in self.proj()["quota"].items()
                               if m == "CPUS_ALL_REGIONS"]}
        elif cmd == "quotas info list":
            self.f("service"), self.f("billing-project")
            return [{"quotaId": f"ID-{m}", "metric": f"compute.googleapis.com/{m.lower()}",
                     **({} if m == "CPUS_ALL_REGIONS" else {"dimensions": ["region"]})} for m in self.proj()["quota"]]
        elif cmd == "quotas preferences list":
            self.f("billing-project")
            return [{"name": f"projects/1/locations/global/quotaPreferences/{k}"} for k in self.proj()["prefs"]]
        elif cmd == "quotas preferences create":
            self.f("service"), self.f("billing-project"), self.f("allow-high-percentage-quota-decrease")
            metric = self.f("quota-id")[3:]
            assert self.f("dimensions") == (None if metric == "CPUS_ALL_REGIONS" else "region=us-central1")
            self.proj()["prefs"][self.f("preference-id")] = 1
            self.proj()["quota"][metric] = int(self.f("preferred-value"))
        elif cmd == "storage buckets list":
            self.f("raw")
            n = self.proj()["projectNumber"]
            return [b for b in self.buckets.values() if b["projectNumber"] == n]
        elif pos[:3] == ["storage", "buckets", "get-iam-policy"]:
            return {"bindings": self.bucket_policy[pos[3][5:]]}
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
                 "softDeletePolicy": {"retentionDurationSeconds": soft_delete_seconds(self.f("soft-delete-duration", "7d"))}}
            if self.f("retention-period"):
                b["retentionPolicy"] = {"retentionPeriod": self.f("retention-period").rstrip("s")}
            if self.f("lifecycle-file"):
                with open(self.f("lifecycle-file"), encoding="utf-8") as fh:
                    b["lifecycle"] = json.load(fh)
            assert b["name"] not in self.buckets
            self.buckets[b["name"]] = b
            self.bucket_policy[b["name"]] = default_bucket_policy(self.f("project"))
        elif pos[:3] == ["storage", "buckets", "update"]:
            self.f("versioning")
            self.buckets[pos[3][5:]]["versioning"] = {"enabled": True}
        elif cmd == "artifacts repositories list":
            p, where = self.f("project"), self.f("location")
            if "artifactregistry.googleapis.com" not in self.projects[p]["services"]:
                raise c.GcloudError("API [artifactregistry.googleapis.com] not enabled")
            return [r for r in self.repos.values() if r["project"] == p and (where == "all" or f"/locations/{where}/" in r["name"])]
        elif pos[:3] == ["artifacts", "repositories", "create"]:
            self.f("repository-format")
            loc, p = self.f("location"), self.f("project")
            self.repos[pos[3]] = {"name": f"projects/{p}/locations/{loc}/repositories/{pos[3]}", "project": p,
                                  "format": "DOCKER", "dockerConfig": {"immutableTags": self.f("immutable-tags") == ""}}
        elif pos[:3] == ["artifacts", "repositories", "get-iam-policy"]:
            assert f"/locations/{self.f('location')}/" in self.repos[pos[3]]["name"]
            return {"etag": "ACAB", **(self.repo_policy if self.f("project") == "strathe-ci" else self.host_repo_policy)}
        elif pos[:3] == ["artifacts", "repositories", "describe"]:
            self.f("location"), self.f("project")
            return self.repos[pos[3]]
        elif pos[:3] == ["artifacts", "repositories", "add-iam-policy-binding"]:
            self.f("location"), self.f("project")
            assert pos[3] in self.repos and self.f("member")[15:] in self.accounts
            self.repo_policy.setdefault("bindings", []).append({"role": self.f("role"), "members": [self.f("member")]})
        elif pos[:3] == ["storage", "buckets", "add-iam-policy-binding"]:
            owner = next(p for p, v in self.projects.items() if v["projectNumber"] == self.buckets[pos[3][5:]]["projectNumber"])
            self.grant(owner, None)
            text = self.f("condition")
            if text == "None":
                self.bucket_policy[pos[3][5:]].append({"role": self.f("role"), "members": [self.f("member")]})
                return None
            assert text.startswith("expression=") and text.count(",title=") == 1 and text.count(",") == 1
            expression, title = text[11:].split(",title=")
            self.bucket_policy[pos[3][5:]].append({"role": self.f("role"), "members": [self.f("member")],
                                                  "condition": {"expression": expression, "title": title}})
        elif pos[:3] == ["iam", "roles", "list"]:
            assert self.f("show-deleted") == ""
            p = self.f("project")
            if "iam.googleapis.com" not in self.projects.get(p, {"services": ()})["services"]:
                raise c.GcloudError("API [iam.googleapis.com] not enabled")
            return [{k: v for k, v in r.items() if k != "includedPermissions"} for n, r in self.roles.items() if n.split("/")[1] == p]
        elif pos[:3] == ["iam", "roles", "describe"]:
            name = f"projects/{self.f('project')}/roles/{pos[3]}"
            if name not in self.roles:
                raise c.GcloudError("NOT_FOUND")
            return self.roles[name]
        elif pos[:3] == ["iam", "roles", "create"]:
            name = f"projects/{self.f('project')}/roles/{pos[3]}"
            assert name not in self.roles and "iam.googleapis.com" in self.proj()["services"]
            role = {"name": name, "title": self.f("title"), "stage": self.f("stage"), "etag": "x",
                    "includedPermissions": self.f("permissions").split(",")}
            if self.wrong_role:
                role["includedPermissions"].append("storage.objects.delete")
            if not self.drop_role:
                self.roles[name] = role
        elif pos[:3] == ["iam", "service-accounts", "list"]:
            p = self.f("project")
            if "iam.googleapis.com" not in self.projects[p]["services"]:
                raise c.GcloudError("API [iam.googleapis.com] not enabled")
            default = f"{self.projects[p]['projectNumber']}-compute@developer.gserviceaccount.com"
            return [a for a in self.accounts.values() if a["email"].split("@")[1].split(".")[0] == p or a["email"] in (default, f"{p}@appspot.gserviceaccount.com")]
        elif pos[:3] == ["iam", "service-accounts", "create"]:
            email = f"{pos[3]}@{self.f('project')}.iam.gserviceaccount.com"
            assert email not in self.accounts
            self.accounts[email] = {"email": email, "uniqueId": f"9{len(self.accounts):05}"}
        elif pos[:3] == ["iam", "service-accounts", "add-iam-policy-binding"]:
            assert self.f("condition") == "None" and pos[3] in self.accounts and pos[3].split("@")[1].split(".")[0] == self.f("project")
            self.grant(self.f("project"), None)
            self.account_policy.setdefault(pos[3], []).append({"role": self.f("role"), "members": [self.f("member")]})
        elif pos[:4] == ["iam", "service-accounts", "keys", "list"]:
            self.f("project")
            assert self.f("managed-by") == "user"
            return self.keys.get(self.f("iam-account"), [])
        elif pos[:3] == ["iam", "service-accounts", "get-iam-policy"]:
            self.f("project")
            return {"etag": "ACAB", "bindings": self.account_policy.get(pos[3], [])}
        elif pos[:2] == ["functions", "describe"]:
            self.f("region"), self.f("project")
            return self.function
        elif pos[0] in ("logging", "run", "scheduler", "monitoring", "asset") or pos[:2] == ["beta", "monitoring"]:
            return self.newer(pos, cmd)
        else:
            raise AssertionError(f"unknown command: {cmd}")

    def on(self, service):
        if f"{service}.googleapis.com" not in self.proj()["services"]:
            raise c.GcloudError(f"API [{service}.googleapis.com] not enabled")

    def bind(self, rows):
        text = self.f("condition")
        assert text == "None" or text.startswith("expression=") and text.count(",title=") == 1 and text.count(",") == 1
        rows.append({"role": self.f("role"), "members": [self.f("member")], **({} if text == "None" else {
            "condition": dict(zip(("expression", "title"), text[11:].split(",title=")))})})

    def newer(self, pos, cmd):
        """The commands of T0-32: Cloud Logging, Cloud Run, Cloud Scheduler, Cloud Monitoring and the search for policies."""
        if pos[0] == "asset":
            assert cmd == "asset search-all-iam-policies"
            assert "cloudasset.googleapis.com" in self.projects[self.f("billing-project")]["services"]
            return self.search(self.f("scope").removeprefix("projects/"))
        p = self.f("project")
        if pos[0] == "logging":
            self.on("logging")
        if cmd == "logging buckets list":
            return self.log_buckets.get(p) or [{"name": f"projects/{p}/locations/global/buckets/{b}", "retentionDays": days, "lifecycleState": "ACTIVE"}
                                               for b, days in (("_Default", 30), ("_Required", 400))]
        if cmd == "logging sinks list":
            return self.sinks.get(p, default_sinks(p))
        if pos[:2] == ["logging", "views"]:
            bucket = f"projects/{p}/locations/{self.f('location')}/buckets/{self.f('bucket')}"
            made = {f"{bucket}/views/{v}": {"name": f"{bucket}/views/{v}"} for v in ("_AllLogs", *["_Default"] * bucket.endswith("_Default"))}
            views = {**made, **{n: v for n, v in self.views.items() if n.startswith(bucket + "/")}}
            if pos[2] == "list":
                return list(views.values())
            name = f"{bucket}/views/{pos[3]}"
            if pos[2] == "create":
                assert name not in views
                self.views[name] = {"name": name, "filter": self.f("log-filter")}
                return None
            assert name in views
            if pos[2] == "get-iam-policy":
                return {"etag": "ACAB", "bindings": self.view_policy.get(name, [])}
            assert pos[2] == "add-iam-policy-binding" and self.f("member")[15:] in self.accounts
            return self.bind(self.view_policy.setdefault(name, []))
        if cmd == "logging metrics list":
            return self.metrics.get(p, [])
        if pos[:3] == ["logging", "metrics", "create"]:
            self.f("description")
            return self.metrics.setdefault(p, []).append({"name": pos[3], "filter": self.f("log-filter")})
        if pos[:2] == ["logging", "read"]:
            assert (self.f("freshness"), self.f("limit")) in (("1d", "1"), ("15m", "1"))
            return [e for e in self.entries if e["logName"].split("/")[1] == p and self.matches(e, pos[2])][:1]
        if pos[0] == "run":
            self.on("run")
            if cmd == "run services list":
                return self.services.get(p, [])
            if cmd == "run jobs list":
                return [{"metadata": {"name": j}} for q, j in self.jobs if q == p]
            assert pos[3] in [s["metadata"]["name"] for s in self.services[p]] and self.f("region") == "us-central1"
            if pos[2] == "get-iam-policy":
                return {"etag": "ACAB", "bindings": self.service_rights.get(p, [])}
            assert pos[2] == "add-iam-policy-binding" and self.f("member")[15:] in self.accounts
            return self.bind(self.service_rights.setdefault(p, []))
        if pos[0] == "scheduler":
            self.on("cloudscheduler")
            where = f"projects/{p}/locations/{self.f('location')}/jobs/"
            if cmd == "scheduler jobs list":
                return [j for j in self.timers if j["name"].startswith(where)]
            assert pos[:4] == ["scheduler", "jobs", "create", "http"] and self.f("oidc-service-account-email") in self.accounts
            assert where + pos[4] not in [j["name"] for j in self.timers]
            self.timers.append({"name": where + pos[4], "schedule": self.f("schedule"), "state": "ENABLED", "timeZone": "Etc/UTC", "httpTarget": {
                "uri": self.f("uri"), "httpMethod": self.f("http-method").upper(), "headers": {"User-Agent": "Google-Cloud-Scheduler"},
                "oidcToken": {"serviceAccountEmail": self.f("oidc-service-account-email"), "audience": self.f("oidc-token-audience")}}})
            return None
        if cmd == "monitoring policies list":
            return self.alerts.get(p, [])
        if cmd == "monitoring policies create":
            policy = json.loads(self.f("policy"))
            assert policy["notificationChannels"][0] in [x["name"] for x in self.channels.get(p, [])]
            return self.alerts.setdefault(p, []).append(policy)
        if cmd == "beta monitoring channels list":
            return [] if self.unlisted_channel else self.channels.get(p, [])
        assert cmd == "beta monitoring channels create" and self.f("display-name")
        key, _, address = self.f("channel-labels").partition("=")
        assert key == "email_address" and "@" in address
        rows = self.channels.setdefault(p, [])
        rows.append({"name": f"projects/{p}/notificationChannels/{len(rows) + 1}", "type": self.f("type"), "enabled": True, "labels": {key: address}})
        return None

    @staticmethod
    def matches(entry, text):
        """Cloud Logging's filter, as far as we use it: comparisons joined by AND."""
        for part in text.split(" AND "):
            found = re.fullmatch(r'([\w.]+)(>=|<|=)("[^"]*"|\d+)', part)
            assert found, part
            key, op, value = found.groups()
            value, have = json.loads(value), entry.get(key)
            if have is None or not {">=": lambda: have >= value, "<": lambda: have < value, "=": lambda: have == value}[op]():
                return False
        return True

    def search(self, p):
        """Google gives projects by ID or number and accounts by address or number, so this mixes them. Without a binding there is no row."""
        me, number = self.projects[p], self.projects[p]["projectNumber"]
        rows = {} if p in self.search_misses else {f"cloudresourcemanager.googleapis.com/projects/{p}": me["policy"]}
        rows |= {f"storage.googleapis.com/{b}": self.bucket_policy[b] for b, v in self.buckets.items() if v["projectNumber"] == number}
        rows |= {f"iam.googleapis.com/projects/{number}/serviceAccounts/{self.accounts[a]['uniqueId']}": v for a, v in self.account_policy.items()
                 if f"@{p}." in a and a in self.accounts}
        rows |= {f"logging.googleapis.com/{v}": x for v, x in self.view_policy.items() if v.split("/")[1] == p and (v in self.views or v.endswith("_AllLogs"))}
        rows |= {f"artifactregistry.googleapis.com/projects/{number}/locations/us-central1/repositories/{r}": (
            {"strathe": self.repo_policy, "gcf-artifacts": self.host_repo_policy}.get(r, {})).get("bindings", []) for r, v in self.repos.items() if v["project"] == p}
        rows |= {f"run.googleapis.com/projects/{p}/locations/us-central1/services/{s['metadata']['name']}": self.service_rights.get(p, []) for s in self.services.get(p, [])
                 if s["metadata"]["name"] == "strathe-coordinator"}
        if p == HOST:
            rows |= {f"pubsub.googleapis.com/projects/{p}/{kind}/{x}": v for kind, named in self.pubsub.items() for x, v in named.items()}
        return [{"resource": f"//{r}", "policy": {"bindings": b}} for r, b in [*rows.items(), *[(r, b) for q, r, b in self.elsewhere if q == p]] if b]


READS = re.compile(r"\b(list|describe|get-iam-policy|logging read|search-all-iam-policies)\b")


def writes(cloud):
    return [a for a in cloud.log if not READS.search(" ".join(a[:5])) and "--help" not in a]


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


NOT_YET = [f"{p}: coordinator and its timer" for p in ("strathe-ci", "strathe-studies")]


def deploy(cloud, run_apply=True):
    """What a later task does: the coordinator's service. Then apply.py again. Then the timer has called."""
    for p, sa in (("strathe-ci", "sa-coordinator-ci"), ("strathe-studies", "sa-coordinator-studies")):
        cloud.services[p] = [{"metadata": {"name": "strathe-coordinator", "labels": {"cloud.googleapis.com/location": "us-central1"}, "annotations": {}},
                              "spec": {"template": {"spec": {"serviceAccountName": f"{sa}@{p}.iam.gserviceaccount.com"}}},
                              "status": {"url": f"https://strathe-coordinator-{p}.a.run.app"}}]
        cloud.entries.append({"resource.type": "cloud_scheduler_job", "resource.labels.job_id": "strathe-coordinator-timer", "httpRequest.status": 200,
                              "logName": f"projects/{p}/logs/cloudscheduler.googleapis.com%2Fexecutions"})
    if run_apply:
        do_apply(cloud)
    return cloud


@pytest.fixture(scope="module")
def built_and_deployed(built):
    return deploy(copy.deepcopy(built))


@pytest.fixture
def deployed(built_and_deployed):
    return copy.deepcopy(built_and_deployed)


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


OPEN, RESTRICTED = "strathe-archive-open", "strathe-archive-restricted"


def _archive(which=RESTRICTED, **change):
    """T0-01's two archive buckets, set as §2d says, then one of them changed."""
    def go(cl):
        n = cl.projects["strathe-store"]["projectNumber"]
        for name, soft in ((OPEN, "2592000"), (RESTRICTED, "0")):          # 30 days x 86,400 s
            cl.buckets[name] = {**copy.deepcopy(cl.buckets["strathe-sealed"]), "name": name, "projectNumber": n,
                                "location": "US-EAST1", "storageClass": "ARCHIVE",
                                "softDeletePolicy": {"retentionDurationSeconds": soft}}
            cl.bucket_policy[name] = default_bucket_policy("strathe-store")
        cl.buckets[which].update(change)
    return go


def _grant(p, role, member):
    return lambda cl: _policy(cl, p).append({"role": role, "members": [member]})


def _grant_bucket(b, role, member):
    return lambda cl: cl.bucket_policy[b].append({"role": role, "members": [member]})


def _starts(name, y, m, d, **more):
    def go(cl):
        f = _budget(cl, name)["budgetFilter"]
        f.pop("calendarPeriod", None)
        f["customPeriod"] = {"startDate": {"year": y, "month": m, "day": d}, **more}
    return go


def _extra_bucket(project):
    def go(cl):
        cl.buckets["stray"] = {**copy.deepcopy(cl.buckets["strathe-sealed"]), "name": "stray",
                               "projectNumber": cl.projects[project]["projectNumber"]}
        cl.bucket_policy["stray"] = default_bucket_policy(project)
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
    # Second review, 26 Dec 2026, finding 2: a stop value that never stops.
    **{f"{var} = {v!r}": (_env(**{var: v}), msg) for var, msg in
       (("GROSS_STOP_USD", "gross stop"), ("NET_STOP_USD", "net stop"))
       for v in ("nan", "-nan", "inf", "-inf", "0", "-1", "", "250 USD", "1e999")},
    # Fifth review, 26 Dec 2026: the settings PR 128's function needs.
    **{f"{var} = {v!r}": (_env(**{var: v}), f"{var} is {v!r}") for var, other in
       (("GROSS_BUDGET_ID", "n-1"), ("NET_BUDGET_ID", "g-1"), ("HOST_PROJECT", "strathe-ci"))
       for v in ("", "wrong", other, None)},
    **{f"{var} unset": (lambda cl, var=var: cl.function["serviceConfig"]["environmentVariables"].pop(var), f"{var} is None")
       for var in ("GROSS_BUDGET_ID", "NET_BUDGET_ID", "HOST_PROJECT")},
    **{f"budget without a {what} name": (lambda cl, change=change: change(_budget(cl, KILL["gross_budget"])), "GROSS_BUDGET_ID is")
       for what, change in (("resource", lambda b: b.pop("name")), ("full", lambda b: b.update(name="g-1")),
                            ("matching", lambda b: b.update(name="billingAccounts/000000-000000-000000/budgets/g-1")))},
    **{f"retry policy {v}": (lambda cl, v=v: cl.function["eventTrigger"].update(retryPolicy=v), "retry")
       for v in ("RETRY_POLICY_DO_NOT_RETRY", "RETRY_POLICY_UNSPECIFIED", "", None)},
    "retry policy unset": (lambda cl: cl.function["eventTrigger"].pop("retryPolicy"), "retry"),
    # Finding 3: a budget that starts counting after the trial did, or stops counting.
    "gross starts in 2027": (_starts(KILL["gross_budget"], 2027, 6, 1), "starts counting on 2027-06-01"),
    "gross starts a day late": (_starts(KILL["gross_budget"], 2026, 12, 26), "starts counting on 2026-12-26"),
    "gross start has no day": (_starts(KILL["gross_budget"], 2026, 12, 0), "no valid start date"),
    "gross ends": (_starts(KILL["gross_budget"], 2026, 12, 1, endDate={"year": 2027, "month": 1, "day": 1}),
                   "starts again at zero"),
    "net starts in 2027": (_starts(KILL["net_budget"], 2027, 6, 1), "starts counting on 2027-06-01"),
    "net ends": (_starts(KILL["net_budget"], 2026, 12, 1, endDate={"year": 2027, "month": 1, "day": 1}), "ends"),
    "alert starts in 2027": (_starts("strathe-ci alerts", 2027, 6, 1), "starts counting on 2027-06-01"),
    "gross budget in pounds": (lambda cl: _budget(cl, KILL["gross_budget"]).update(amount=usd(300, "GBP")), "US dollars"),
    "net budget, no currency": (lambda cl: _budget(cl, KILL["net_budget"]).pop("amount"), "US dollars"),
    # Finding 4: archive buckets against §2d, by name.
    "restricted archive, default soft delete": (
        _archive(softDeletePolicy={"retentionDurationSeconds": "604800"}), "soft delete must be off"),
    "restricted archive, soft delete unknown": (_archive(softDeletePolicy={}), "soft delete must be off"),
    "restricted archive, versioning": (_archive(versioning={"enabled": True}), "versioning must be off"),
    "restricted archive, retention": (_archive(retentionPolicy={"retentionPeriod": "60"}), "no retention"),
    "restricted archive, object retention": (_archive(objectRetention={"mode": "Enabled"}), "object retention"),
    "restricted archive, held": (_archive(defaultEventBasedHold=True), "hold"),
    "open archive, default soft delete": (
        _archive(OPEN, softDeletePolicy={"retentionDurationSeconds": "604800"}), "soft delete must be 30 days"),
    "open archive, no soft delete": (
        _archive(OPEN, softDeletePolicy={"retentionDurationSeconds": "0"}), "soft delete must be 30 days"),
    "open archive, locked": (_archive(OPEN, retentionPolicy={"retentionPeriod": "60", "isLocked": True}), "LOCKED"),
    "archive expires": (_archive(OPEN, lifecycle={"rule": [{"action": {"type": "Delete"}, "condition": {"age": 1}}]}),
                        "no lifecycle"),
    "archive writable by a stranger": (lambda cl: (_archive()(cl), _grant_bucket(
        RESTRICTED, "roles/storage.objectAdmin", "serviceAccount:x@y")(cl)), "serviceAccount:x@y"),
    "unknown bucket in store": (_extra_bucket("strathe-store"), "not in config.json: stray"),
    "partner data held": (_bucket("strathe-data-partner", defaultEventBasedHold=True), "hold"),
    # Finding 5: least privilege, by allowlist.
    "unknown bucket": (_extra_bucket("strathe-studies"), "not in config.json: stray"),
    "public viewer": (_grant("strathe-ci", "roles/storage.objectViewer", "allUsers"), "storage.objectViewer: allUsers"),
    "any Google account": (_grant("strathe-studies", "roles/viewer", "allAuthenticatedUsers"), "allAuthenticatedUsers"),
    "public host project": (_grant(KILL["project"], "roles/viewer", "allUsers"),
                            "strathe-remediation-plan: not open to the public"),
    "storage admin account": (_grant("strathe-studies", "roles/storage.admin", "serviceAccount:bot@x"),
                              "roles/storage.admin: serviceAccount:bot@x"),
    "second person": (_grant("strathe-ci", "roles/owner", "user:other@example.com"), "user:other@example.com"),
    "owner with an odd role": (_grant("strathe-ci", "roles/storage.admin", f"user:{OWNER}"), "roles/storage.admin"),
    "a group": (_grant("strathe-ci", "roles/viewer", "group:g@example.com"), "group:g@example.com"),
    "another project's Google agent": (_grant("strathe-ci", "roles/editor",
                                              "serviceAccount:7@cloudservices.gserviceaccount.com"), "serviceAccount:7@"),
    "stranger on a bucket": (_grant_bucket("strathe-sealed", "roles/storage.objectViewer", "serviceAccount:x@y"),
                             "serviceAccount:x@y"),
    "another project on a bucket": (_grant_bucket("strathe-sealed", "roles/storage.legacyObjectReader",
                                                  "projectViewer:other"), "projectViewer:other"),
    "public registry": (lambda cl: cl.repo_policy.update(bindings=[
        {"role": "roles/artifactregistry.reader", "members": ["allUsers"]}]), "artifactregistry.reader: allUsers"),
    # Third review, 26 Dec 2026, finding 1: roles in the kill switch's own project.
    **{f"host: {m} has {r}": (_grant(KILL["project"], r, m), f"strathe-remediation-plan: only allowed roles ({r}: {m})")
       for r, m in (("roles/owner", "user:other@example.com"), ("roles/cloudfunctions.admin", "serviceAccount:x@y"),
                    ("roles/billing.projectManager", "user:other@example.com"),
                    ("roles/viewer", "group:g@example.com"),
                    # A Google agent nobody listed, and a listed one with another role.
                    ("roles/dataflow.serviceAgent", "serviceAccount:service-1@dataflow-service-producer-prod.iam.gserviceaccount.com"),
                    ("roles/run.admin", "serviceAccount:service-1@serverless-robot-prod.iam.gserviceaccount.com"))},
    "host project missing": (lambda cl: cl.projects[KILL["project"]].update(lifecycleState="DELETE_REQUESTED"),
                             "strathe-remediation-plan: only allowed roles"),
    # Finding 2: services, by allowlist.
    **{f"{s} in {p}": (lambda cl, p=p, s=s: cl.projects[p]["services"].add(s), f"{p}: only known services")
       for p, s in (("strathe-store", "sqladmin.googleapis.com"), ("strathe-studies", "container.googleapis.com"), ("strathe-store", "batch.googleapis.com"),
                    ("strathe-ci", "container.googleapis.com"), ("strathe-studies", "cloudasset.googleapis.com"), ("strathe-store", "run.googleapis.com"), ("strathe-store", "artifactregistry.googleapis.com"))},
    # Finding 3: bucket defaults, as exact pairs.
    **{f"bucket: {m} has {r}": (_grant_bucket("strathe-sealed", r, f"{m}:strathe-studies"), f"{r}: {m}:strathe-studies")
       for r, m in (("roles/storage.legacyBucketOwner", "projectViewer"), ("roles/storage.legacyObjectOwner", "projectViewer"),
                    ("roles/storage.legacyBucketWriter", "projectEditor"), ("roles/storage.objectAdmin", "projectOwner"))},
    # A limit outside 0..cap, e.g. -1 for "unlimited", isn't a cap.
    "unlimited quota": (lambda cl: cl.projects["strathe-ci"]["quota"].update(CPUS=-1), "vCPU quotas at most 32"),
    "quota nan": (lambda cl: cl.projects["strathe-ci"]["quota"].update(CPUS=float("nan")), "vCPU quotas at most 32"),
    "unreadable": (lambda cl: setattr(cl, "fail_on", "projects get-iam-policy strathe-ci"), "couldn't be checked"),
    # T0-22: what Google adds with Compute Engine is accepted only with Compute Engine, and only exactly.
    **{f"T0-22: {s} in strathe-store": (lambda cl, s=s: cl.projects["strathe-store"]["services"].add(s),
                                       "strathe-store: only known services")
       for s in ("backupdr.googleapis.com", "oslogin.googleapis.com", "servicenetworking.googleapis.com")},
    "T0-22: the instance-group role in strathe-store": (
        lambda cl: _grant("strathe-store", "roles/compute.instanceGroupManagerServiceAgent",
                          f"serviceAccount:{cl.projects['strathe-store']['projectNumber']}@cloudservices.gserviceaccount.com")(cl),
        "strathe-store: only allowed roles"),
    "T0-22: the instance-group role for a stranger": (
        _grant("strathe-ci", "roles/compute.instanceGroupManagerServiceAgent", "serviceAccount:x@y"),
        "roles/compute.instanceGroupManagerServiceAgent: serviceAccount:x@y"),
    "T0-22: the instance-group role for another project's Google agent": (
        _grant("strathe-studies", "roles/compute.instanceGroupManagerServiceAgent",
               "serviceAccount:7@cloudservices.gserviceaccount.com"), "serviceAccount:7@cloudservices"),
    "T0-22: a fourth service with Compute Engine": (lambda cl: cl.projects["strathe-ci"]["services"].add(
        "networkmanagement.googleapis.com"), "strathe-ci: only known services (not in config.json: networkmanagement"),
    "T0-22: Editor for this project's own Google agent": (
        lambda cl: _grant("strathe-ci", "roles/editor",
                          f"serviceAccount:{cl.projects['strathe-ci']['projectNumber']}@cloudservices.gserviceaccount.com")(cl),
        "strathe-ci: no broad roles for service accounts"),
}


@pytest.mark.parametrize("name", BREAKS)
def test_check_catches(cloud, name):
    change, expected = BREAKS[name]
    change(cloud)
    bad = failures(cloud)
    assert any(expected in line for line in bad), bad


def unchecked(cloud):
    chk = check.Checker(cloud, CFG, ACCOUNT)
    chk.all()
    return [f"{w}: {what}" for w, what, _ in chk.unchecked]


def test_good_archive_buckets_pass(cloud):
    _archive()(cloud)
    assert failures(cloud) == [] and unchecked(cloud) == NOT_YET


def _no_archive(cl):
    """The cloud as T0-07 left it: strathe-store without a bucket."""
    del cl.buckets[OPEN], cl.buckets[RESTRICTED]


def test_a_missing_archive_bucket_is_reported_as_not_checked(cloud):
    both = [f"strathe-store: bucket {OPEN}", f"strathe-store: bucket {RESTRICTED}"]
    assert unchecked(cloud) == NOT_YET
    _no_archive(cloud)
    assert unchecked(cloud) == NOT_YET + both
    _archive()(cloud)
    del cloud.buckets[OPEN]
    assert unchecked(cloud) == NOT_YET + both[:1]


@pytest.mark.parametrize("prepare, code, last", [
    (lambda cl: _archive()(deploy(cl)), 0, "0 failed, 0 not checked"),
    (deploy, 0, "0 failed, 0 not checked"),
    (_archive(), 2, "0 failed, 2 not checked"),
    (lambda cl: None, 2, "0 failed, 2 not checked"),
    (_no_archive, 2, "0 failed, 4 not checked"),
    (lambda cl: (_no_archive(cl), _env(GROSS_STOP_USD="nan")(cl)), 1, "1 failed, 4 not checked")])
def test_exit_code(cloud, monkeypatch, capsys, prepare, code, last):
    prepare(cloud)
    monkeypatch.setattr(c, "Gcloud", lambda: cloud)
    monkeypatch.setattr("sys.argv", ["check.py", "--billing-account", ACCOUNT])
    with pytest.raises(SystemExit) as e:
        check.main()
    out = capsys.readouterr().out
    assert e.value.code == code and out.strip().endswith(last) and ACCOUNT not in out


def test_the_net_budget_may_be_monthly_or_cumulative(cloud):
    assert failures(cloud) == []                                              # monthly, as the fake starts
    _starts(KILL["net_budget"], 2026, 12, 25)(cloud)
    assert failures(cloud) == []


def test_a_gross_budget_from_the_trials_first_day_passes(cloud):
    _starts(KILL["gross_budget"], 2026, 12, 25)(cloud)
    assert failures(cloud) == []


# ---- apply.py ----

def test_apply_uses_a_beta_command_only_for_the_email_channel():
    """gcloud has no other command for it (its reference, 30 Dec 2026)."""
    cloud = deploy(FakeCloud(), run_apply=False)
    do_apply(cloud)
    assert {tuple(a[:3]) for a in cloud.log if {"beta", "alpha"} & set(a)} == {("beta", "monitoring", "channels")}


def test_apply_changes_nothing_if_the_quota_command_is_missing():
    cloud = FakeCloud()
    cloud.fail_on = "quotas preferences --help"
    with pytest.raises(c.GcloudError):
        do_apply(cloud)
    assert writes(cloud) == []


def test_quotas_are_capped_before_anything_else_is_created():
    cloud = FakeCloud()
    do_apply(cloud)
    for p in ("strathe-ci", "strathe-studies"):
        log = [a[:3] for a in writes(cloud) if f"--project={p}" in a or p in a]
        assert log[:4] == [["projects", "create", p], ["projects", "add-iam-policy-binding", p],
                           ["billing", "projects", "link"], ["services", "enable", log[3][2]]]
        assert log[4] == ["quotas", "preferences", "create"]
        assert ["quotas", "preferences", "create"] not in log[log.index(["storage", "buckets", "create"]):]


@pytest.mark.parametrize("change", [
    _env(GROSS_STOP_USD="nan"), _env(NET_STOP_USD="nan"), _env(GROSS_STOP_USD="x"),
    _starts(KILL["gross_budget"], 2027, 6, 1), _starts(KILL["net_budget"], 2027, 6, 1),
    _env(GROSS_BUDGET_ID="n-1"), _env(NET_BUDGET_ID=""), _env(HOST_PROJECT="strathe-ci"),
    lambda cl: cl.function["eventTrigger"].pop("retryPolicy")])
def test_apply_refuses_a_kill_switch_that_would_not_stop(change):
    cloud = FakeCloud()
    change(cloud)
    with pytest.raises(SystemExit, match="Nothing was changed"):
        do_apply(cloud)
    assert writes(cloud) == []


def test_apply_refuses_if_the_host_does_not_grant_the_role():
    cloud = FakeCloud()
    _ungrant(KILL["project"])(cloud)
    with pytest.raises(SystemExit, match="Nothing was changed"):
        do_apply(cloud)
    assert writes(cloud) == []


def test_apply_lowers_an_unlimited_quota():
    cloud, new = FakeCloud(), FakeCloud.new_project
    cloud.new_project = lambda n, i: {**new(n, i), "quota": {"CPUS": -1, "CPUS_ALL_REGIONS": 12}}
    do_apply(cloud)
    assert cloud.projects["strathe-ci"]["quota"] == {"CPUS": 32, "CPUS_ALL_REGIONS": 12}


def test_default_compute_account_loses_editor():
    cloud = FakeCloud()
    do_apply(cloud)
    for p in ("strathe-ci", "strathe-studies"):
        assert not [m for b in _policy(cloud, p) for m in b["members"] if "-compute@developer" in m]


# ---- T0-45: the archive's buckets ----

def _archive_writes(cloud):
    return [a for a in writes(cloud) if "strathe-archive-" in " ".join(a)]


@pytest.mark.parametrize("name, seconds", [(OPEN, "2592000"), (RESTRICTED, "0")])         # 30 days x 86,400 s
def test_apply_makes_each_archive_bucket_as_the_plan_says(cloud, name, seconds):
    """Every setting, written out here from §2d, and not read from config.json or check.py."""
    assert cloud.buckets[name] == {
        "name": name, "projectNumber": cloud.projects["strathe-store"]["projectNumber"], "location": "US-EAST1", "storageClass": "ARCHIVE",
        "iamConfiguration": {"uniformBucketLevelAccess": {"enabled": True}, "publicAccessPrevention": "enforced"},
        "softDeletePolicy": {"retentionDurationSeconds": seconds}}
    assert cloud.bucket_policy[name] == default_bucket_policy("strathe-store")


def test_check_passes_the_archive_buckets_that_apply_makes(cloud):
    chk = check.Checker(cloud, CFG, ACCOUNT)
    chk.all()
    assert [(ok, what) for ok, where, what, _ in chk.results if where == "strathe-store" and "archive" in what] == [
        (True, f"bucket {OPEN}"), (True, f"bucket {RESTRICTED}")]


def test_apply_adds_only_the_archive_buckets_to_the_projects_of_today(cloud):
    _no_archive(cloud)
    before, cloud.log = copy.deepcopy(cloud.buckets), []
    do_apply(cloud)
    assert [a[:4] for a in writes(cloud)] == [["storage", "buckets", "create", f"gs://{b}"] for b in (OPEN, RESTRICTED)]
    assert {b: v for b, v in cloud.buckets.items() if b not in (OPEN, RESTRICTED)} == before
    assert failures(cloud) == [] and unchecked(cloud) == NOT_YET
    cloud.log = []
    do_apply(cloud)
    assert writes(cloud) == []


def test_a_dry_run_shows_the_archive_buckets_and_makes_none(cloud):
    _no_archive(cloud)
    cloud.log = []
    out = [x for x in do_apply(cloud, execute=False) if "strathe-archive-" in x]
    assert writes(cloud) == [] and OPEN not in cloud.buckets
    assert out == [f"WOULD gcloud storage buckets create gs://{b} --project=strathe-store --location=us-east1 --default-storage-class=ARCHIVE "
                   f"--uniform-bucket-level-access --public-access-prevention --soft-delete-duration={soft}" for b, soft in ((OPEN, "30d"), (RESTRICTED, "0"))]


def test_a_dry_run_on_an_empty_account_shows_them_too():
    out = do_apply(FakeCloud(), execute=False)
    assert len([x for x in out if x.startswith("WOULD") and "gs://strathe-archive-" in x]) == 2


@pytest.mark.parametrize("which", [OPEN, RESTRICTED])
def test_apply_continues_after_a_failure_at_an_archive_bucket(which):
    cloud = FakeCloud()
    cloud.fail_on = f"storage buckets create gs://{which}"
    with pytest.raises(c.GcloudError):
        do_apply(cloud)
    assert which not in cloud.buckets
    cloud.fail_on = None
    do_apply(cloud)
    assert failures(cloud) == [] and unchecked(cloud) == NOT_YET


WRONG = {"location": "US-CENTRAL1", "storageClass": "STANDARD", "iamConfiguration": {}, "softDeletePolicy": {"retentionDurationSeconds": "604800"},
         "versioning": {"enabled": True}, "retentionPolicy": {"retentionPeriod": "60"}, "lifecycle": {"rule": [{"action": {"type": "Delete"}}]},
         "defaultEventBasedHold": True}


@pytest.mark.parametrize("which", [OPEN, RESTRICTED])
@pytest.mark.parametrize("setting", WRONG)
def test_an_archive_bucket_that_is_there_is_never_changed(cloud, which, setting):
    cloud.buckets[which][setting] = WRONG[setting]
    before, cloud.log = copy.deepcopy(cloud.buckets), []
    do_apply(cloud)
    assert writes(cloud) == [] and cloud.buckets == before
    named = [x for x in failures(cloud) if which in x]
    # §2d says nothing of versioning, retention or holds for the open one, so check.py doesn't look at them (README).
    assert bool(named) == (which == RESTRICTED or setting not in ("versioning", "retentionPolicy", "defaultEventBasedHold"))


def test_no_account_of_ours_gets_a_right_on_the_archive(cloud):
    assert not [a for a in cloud.log if "add-iam-policy-binding" in a and "strathe-archive-" in " ".join(a)]
    assert not [b for want in (c.our_access(CFG, p) for p in CFG["projects"]) for b in want if "archive" in b]


def test_the_copy_script_uses_the_buckets_that_apply_makes():
    text = (c.HERE.parents[1] / "scripts" / "archive" / "archive_copy.py").read_text(encoding="utf-8")
    names = dict(re.findall(r'^(OPEN|RESTRICTED)_BUCKET = "([^"]+)"$', text, re.M))
    assert {names["OPEN"]: False, names["RESTRICTED"]: True} == {b: s["restricted"] for b, s in CFG["projects"]["strathe-store"]["archive_buckets"].items()}


def _store(**change):
    return lambda cfg: cfg["projects"]["strathe-store"].update(change)


def _open(**change):
    return lambda cfg: cfg["projects"]["strathe-store"]["archive_buckets"][OPEN].update(change)


def _restricted(**change):
    return lambda cfg: cfg["projects"]["strathe-store"]["archive_buckets"][RESTRICTED].update(change)


GOOD = {"soft_delete_days": 30, "restricted": False}
NO_BUCKETS: list[Any] = [{}, [], None, [OPEN]]
NO_BUCKET: list[Any] = [None, [], {}, {"restricted": False}, {"soft_delete_days": 30}, {**GOOD, "versioning": True}, {**GOOD, "restricted": 0},
                        {**GOOD, "restricted": "no"}, *({**GOOD, "soft_delete_days": x} for x in ("30", 30.0, True, None))]


@pytest.mark.parametrize("change, message", [
    *[(_store(archive_region=x), "archive_region isn't a single region") for x in
      (None, "", 1, "us", "US-EAST1", "nam4", "us-east1-b", "us-east1 ", "us-east1\n", "us-east1 --x", CFG["compute_region"])],
    (lambda cfg: cfg["projects"]["strathe-store"].pop("archive_region"), "archive_region isn't a single region"),
    (lambda cfg: cfg["projects"]["strathe-store"].pop("archive_buckets"), "needs at least one bucket"),
    *[(_store(archive_buckets=x), "needs at least one bucket") for x in NO_BUCKETS],
    *[(_store(archive_buckets={x: GOOD}), "isn't a name like") for x in
      ("", "strathe-archive-", "strathe-archive-Open", "strathe-archive-open ", "strathe-archive-open\n", "other-archive-open", "strathe-sealed")],
    (lambda cfg: cfg["projects"]["strathe-ci"]["buckets"].update({OPEN: {"versioning": False}}), "or is a working bucket"),
    *[(_store(archive_buckets={OPEN: x}), "needs exactly soft_delete_days") for x in NO_BUCKET],
    *[(_open(soft_delete_days=x), "needs soft_delete_days 30") for x in (0, 7, 29, 31, 90, -30)],
    *[(_restricted(soft_delete_days=x), "needs soft_delete_days 0") for x in (1, 7, 30, -1)],
    (_open(restricted=True), "needs soft_delete_days 0"), (_restricted(restricted=False), "needs soft_delete_days 30"),
    (lambda cfg: cfg["projects"]["strathe-ci"].update(archive_region="us-east1", archive_buckets={OPEN: dict(GOOD)}), "may not have compute")])
def test_an_archive_outside_its_domain_is_refused(change, message):
    cfg = copy.deepcopy(CFG)
    change(cfg)
    with pytest.raises(SystemExit, match=message):
        c.validate(cfg)


# ---- the config's domain ----

TWO = ["serviceAccount:{number}@cloudservices.gserviceaccount.com",
       "serviceAccount:{number}-compute@developer.gserviceaccount.com"]


def test_two_members_of_one_role_can_both_be_listed(cloud):
    """The kill switch's project, with both accounts Google can make Editor."""
    n = cloud.projects[KILL["project"]]["projectNumber"]
    _policy(cloud, KILL["project"]).append({"role": "roles/editor", "members": [m.format(number=n) for m in TWO]})
    cfg = copy.deepcopy(CFG)
    for listed, missing in ((TWO, []), (TWO[:1], TWO[1:]), (TWO[1:], TWO[:1])):
        cfg["kill_switch"]["other_roles"] = {"roles/editor": listed, "roles/run.invoker": [MEMBER]}
        chk = check.Checker(cloud, c.validate(cfg), ACCOUNT)
        chk.all()
        assert [d for ok, _, _, d in chk.results if not ok] == [f"roles/editor: {m.format(number=n)}" for m in missing]


HOST_LISTED = [(r, m) for r, ms in KILL["other_roles"].items() for m in ms]


def _host_problems(cloud, extra=()):
    """What the role check says about the kill switch's project when its policy also has every listed role, and extra."""
    n = cloud.projects[KILL["project"]]["projectNumber"]
    _policy(cloud, KILL["project"]).extend(
        {"role": r, "members": [m.format(number=n)]} for r, m in [*HOST_LISTED, *extra])
    chk = check.Checker(cloud, CFG, ACCOUNT)
    chk.all()
    return [d for ok, _, _, d in chk.results if not ok]


def test_the_kill_switch_projects_listed_roles_pass(cloud):
    """The 11 role holders the owner read from the live policy on 26 Dec 2026, Editor left out."""
    assert len(HOST_LISTED) == 11
    assert _host_problems(cloud) == []


@pytest.mark.parametrize("role", sorted(KILL["other_roles"]))
def test_a_listed_role_is_only_for_its_listed_members(cloud, role):
    stranger = "serviceAccount:stranger@elsewhere.iam.gserviceaccount.com"
    assert _host_problems(cloud, [(role, stranger)]) == [f"{role}: {stranger}"]


def test_listed_agents_of_another_project_fail(cloud):
    """{number} is this project's own number."""
    other = [(r, m.replace("{number}", "999")) for r, m in HOST_LISTED if "{number}" in m]
    assert len(other) == 8
    assert _host_problems(cloud, other) == ["; ".join(f"{r}: {m}" for r, m in sorted(other))]


@pytest.mark.parametrize("member", ["serviceAccount:{number}-compute@developer.gserviceaccount.com",
                                    "serviceAccount:strathe-remediation-plan@appspot.gserviceaccount.com"])
def test_editor_in_the_kill_switchs_project_fails(cloud, member):
    """Either default account could switch the kill switch off, so Editor isn't listed."""
    n = cloud.projects[KILL["project"]]["projectNumber"]
    assert _host_problems(cloud, [("roles/editor", member)]) == [f"roles/editor: {member.format(number=n)}"]


@pytest.mark.parametrize("text", [
    '{"roles/editor": ["a"], "roles/editor": ["b"]}', '{"x": {"y": 1, "y": 1}}', '{"x": [{"y": 1, "y": 2}]}'])
def test_a_repeated_key_is_refused(text, tmp_path, monkeypatch):
    (tmp_path / "config.json").write_text(text, encoding="utf-8")
    monkeypatch.setattr(c, "HERE", tmp_path)
    with pytest.raises(SystemExit, match="is there twice"):
        c.load_config()


@pytest.mark.parametrize("where", ["other_roles", "google_agents"])
@pytest.mark.parametrize("value", ["serviceAccount:x@y", [], [1], None, ["allUsers"], ["serviceAccount:x@y"] * 2, [""],
                                   {"serviceAccount:x@y": 1}, ":"])
def test_a_role_without_a_proper_list_of_members_is_refused(where, value):
    cfg = copy.deepcopy(CFG)
    (cfg["kill_switch"]["other_roles"] if where == "other_roles" else
     cfg["google_agents"]["compute.googleapis.com"])["roles/editor"] = value
    with pytest.raises(SystemExit, match="roles/editor"):
        c.validate(cfg)


@pytest.mark.parametrize("path, value", [
    (("trial_start_date",), v) for v in (None, "", "2026-13-01", "25 Dec 2026", "2027-01-01", "2026-12-26", 20261225)] + [
    (("kill_switch", k), v) for k in ("gross_stop_usd", "net_stop_usd")
    for v in (float("nan"), float("inf"), 0, -1, True, "250", None)] + [
    (("kill_switch", "gross_stop_usd"), 251), (("kill_switch", "net_stop_usd"), 0.02)] + [
    (("projects", "strathe-ci", k), v) for k in ("cpu_quota", "alert_budget_usd")
    for v in (float("nan"), float("inf"), 0, -1, True, "32", None, 1.5)])
def test_a_config_outside_its_domain_is_refused(path, value):
    cfg = copy.deepcopy(CFG)
    at = cfg
    for k in path[:-1]:
        at = at[k]
    at[path[-1]] = value
    with pytest.raises(SystemExit, match=path[-1]):
        c.validate(cfg)


def test_lifecycle_file_matches_the_config():
    days = CFG["projects"]["strathe-studies"]["buckets"]["strathe-checkpoints"]["delete_after_days"]
    rule = json.loads((c.HERE / "checkpoints_lifecycle.json").read_text())["rule"]
    assert rule == [{"action": {"type": "Delete"}, "condition": {"age": days}}]


def test_default_services_name_none_of_five_compute_services():
    """Google's list of 26 Dec 2026 has 23 names. None is one of the five compute services named below. Some do
    bill for use: BigQuery runs queries."""
    assert len(set(CFG["default_services"])) == len(CFG["default_services"]) == 23
    assert not {s.split(".")[0] for s in CFG["default_services"]} & {"compute", "batch", "run", "cloudbuild", "container"}


def test_config_keeps_the_plans_rules():
    p = CFG["projects"]
    retained = {b for s in p.values() for b, v in s["buckets"].items() if v.get("retention_days")}
    assert retained == {"strathe-results"}                                   # A-072
    assert not p["strathe-store"]["buckets"] and p["strathe-store"]["archive_region"] != CFG["compute_region"]
    assert sum(s["alert_budget_usd"] for s in p.values()) == KILL["gross_stop_usd"] == 250


@pytest.mark.parametrize("bad", ["", None, "ABC", "ABCDEF-012345-6789AB; rm", "ABCDEF-012345-6789AB\n"])
def test_a_malformed_billing_account_is_refused(bad, monkeypatch):
    monkeypatch.delenv("STRATHE_BILLING_ACCOUNT", raising=False)
    with pytest.raises(SystemExit):
        c.billing_account(bad)


# ---- T0-22: what Google adds with Compute Engine ----


def test_compute_projects_pass_with_what_google_added(cloud):
    """apply.py's Compute Engine projects get the three services and the role, as on 26 Dec 2026, and pass."""
    for p in ("strathe-ci", "strathe-studies"):
        assert {"backupdr.googleapis.com", "oslogin.googleapis.com", "servicenetworking.googleapis.com"} <= cloud.projects[p]["services"]
    assert failures(cloud) == []


@pytest.mark.parametrize("change, message", [
    (lambda cfg: cfg["sources"].pop("kill_switch can_be_turned_off"), "can_be_turned_off has no entry in sources"),
    (lambda cfg: cfg["services_enabled_with"]["compute.googleapis.com"].append("logging.googleapis.com"), "repeats a default service"),
    (lambda cfg: cfg["services_enabled_with"].update({"compute.googleapis.com": []}), "needs a list"),
    (lambda cfg: cfg["services_enabled_with"]["compute.googleapis.com"].append("backupdr.googleapis.com"), "needs a list"),
    (lambda cfg: cfg["services_enabled_with"]["compute.googleapis.com"].append("not-a-service"), "needs a list"),
    (lambda cfg: cfg["sources"].pop("services_enabled_with compute.googleapis.com"), "has no entry in sources"),
    (lambda cfg: cfg["sources"].pop("google_agents compute.googleapis.com roles/compute.instanceGroupManagerServiceAgent"),
     "has no entry in sources"),
])
def test_config_refuses_unsourced_or_overlapping_additions(change, message):
    cfg = copy.deepcopy(CFG)
    change(cfg)
    with pytest.raises(SystemExit, match=message):
        c.validate(cfg)


# ---- sa-build (T0-25, plan §2c): exactly three roles, one of them only under results/ci/ ----

BUILD = "serviceAccount:sa-build@strathe-ci.iam.gserviceaccount.com"
ONLY_CI = 'resource.name.startsWith("projects/_/buckets/strathe-results/objects/results/ci/")'


def _ours(bindings):
    return [b for b in bindings if BUILD in b["members"]]


def test_apply_gives_sa_build_exactly_its_three_roles(cloud):
    """The expected values are written out here, not taken from config.json."""
    assert "sa-build@strathe-ci.iam.gserviceaccount.com" in cloud.accounts and "sa-build@strathe-studies.iam.gserviceaccount.com" not in cloud.accounts
    assert _ours(_policy(cloud, "strathe-ci")) == [{"role": "roles/logging.logWriter", "members": [BUILD]}]
    assert _ours(cloud.repo_policy["bindings"]) == [{"role": "roles/artifactregistry.writer", "members": [BUILD]}]
    (result,), others = _ours(cloud.bucket_policy["strathe-results"]), [b for b in cloud.bucket_policy if b != "strathe-results"]
    assert result["role"] == "roles/storage.objectCreator" and result["condition"]["expression"] == ONLY_CI
    assert not any(_ours(cloud.bucket_policy[b]) for b in others)
    assert not any(_ours(_policy(cloud, p)) for p in cloud.projects if p != "strathe-ci")


def test_the_dry_run_names_sa_build_and_its_roles():
    text = "\n".join(do_apply(FakeCloud(), execute=False))
    for want in ("service-accounts create sa-build", "roles/logging.logWriter", "roles/artifactregistry.writer",
                 "roles/storage.objectCreator", "results/ci/", "cloudbuild.googleapis.com"):
        assert want in text


def test_a_dry_run_on_the_live_projects_of_today_shows_only_what_is_new(cloud):
    """Everything is there except what T0-25 adds."""
    _without_sa_build(cloud)
    cloud.log.clear()
    shown = [line for line in do_apply(cloud, execute=False) if line.startswith("WOULD ")]
    assert writes(cloud) == []
    assert any("services enable cloudbuild.googleapis.com --project=strathe-ci" in line for line in shown)


def _without_sa_build(cl):
    p = cl.projects["strathe-ci"]
    p["services"] -= {"cloudbuild.googleapis.com"}
    p["policy"] = [b for b in p["policy"] if "cloudbuild" not in b["role"] and BUILD not in b["members"]]
    cl.bucket_policy["strathe-results"] = [b for b in cl.bucket_policy["strathe-results"] if BUILD not in b["members"]]
    cl.repo_policy = {}
    del cl.accounts[BUILD[15:]]


def test_apply_adds_sa_build_to_the_live_projects_of_today(cloud):
    _without_sa_build(cloud)
    assert any("service account sa-build" in line for line in failures(cloud))
    do_apply(cloud)
    assert failures(cloud) == []


@pytest.mark.parametrize("stop", ["iam service-accounts create sa-build", "projects add-iam-policy-binding strathe-ci --member=" + BUILD,
                                  "artifacts repositories add-iam-policy-binding", "storage buckets add-iam-policy-binding"])
def test_apply_finishes_sa_build_after_a_failure_at_any_step(cloud, stop):
    _without_sa_build(cloud)
    cloud.fail_on = stop
    with pytest.raises(c.GcloudError):
        do_apply(cloud)
    cloud.fail_on = None
    do_apply(cloud)
    assert failures(cloud) == []
    assert len(_ours(cloud.bucket_policy["strathe-results"])) == len(_ours(_policy(cloud, "strathe-ci"))) == 1


def _add(where, role, member=BUILD, condition=None):
    b = {"role": role, "members": [member], **({"condition": {"expression": condition, "title": "t"}} if condition else {})}

    def change(cl):
        if where == "registry":
            cl.repo_policy["bindings"].append(b)
        else:
            (_policy(cl, where) if where in cl.projects else cl.bucket_policy[where]).append(b)
    return change


def _condition(expression):
    def change(cl):
        b, = _ours(cl.bucket_policy["strathe-results"])
        b.pop("condition") if expression is None else b.update(condition={"expression": expression, "title": "t"})
    return change


def _lose(where):
    def change(cl):
        rows = {"registry": lambda: cl.repo_policy["bindings"], "strathe-results": lambda: cl.bucket_policy["strathe-results"]}.get(
            where, lambda: _policy(cl, where))()
        rows[:] = [b for b in rows if BUILD not in b["members"]]
    return change


ACCOUNT_LINE, ROLES_LINE = "strathe-ci: service account sa-build", "strathe-ci: only allowed roles"
RESULTS_LINE, REGISTRY_LINE = "strathe-ci: bucket strathe-results", "strathe-ci: image registry"
SA_BREAKS = {
    "no account": (lambda cl: cl.accounts.pop(BUILD[15:]), ACCOUNT_LINE),
    "disabled": (lambda cl: cl.accounts[BUILD[15:]].update(disabled=True), ACCOUNT_LINE),
    "a key": (lambda cl: cl.keys.update({BUILD[15:]: [{"name": "k"}]}), ACCOUNT_LINE),
    "someone may act as it": (lambda cl: cl.account_policy.update({BUILD[15:]: [
        {"role": "roles/iam.serviceAccountTokenCreator", "members": ["user:x@example.com"]}]}), ACCOUNT_LINE),
    "no log role": (_lose("strathe-ci"), ROLES_LINE),
    "no registry role": (_lose("registry"), REGISTRY_LINE),
    "no bucket role": (_lose("strathe-results"), RESULTS_LINE),
    "log role with a condition": (lambda cl: _ours(_policy(cl, "strathe-ci"))[0].update(condition={"expression": "true"}), ROLES_LINE),
    "log role with an unreadable condition": (lambda cl: _ours(_policy(cl, "strathe-ci"))[0].update(condition={"title": "t"}), ROLES_LINE),
    "registry role with a condition": (lambda cl: cl.repo_policy["bindings"][0].update(condition={"expression": "true"}), REGISTRY_LINE),
    "another project role": (_add("strathe-ci", "roles/batch.jobsEditor"), ROLES_LINE),
    "a storage role on the project": (_add("strathe-ci", "roles/storage.objectCreator"), ROLES_LINE),
    "another registry role": (_add("registry", "roles/artifactregistry.repoAdmin"), REGISTRY_LINE),
    "another registry member": (_add("registry", "roles/artifactregistry.writer", "user:x@example.com"), REGISTRY_LINE),
    "the public reads the registry": (_add("registry", "roles/artifactregistry.reader", "allUsers"), REGISTRY_LINE),
    "another bucket role": (_add("strathe-results", "roles/storage.objectAdmin", condition=ONLY_CI), RESULTS_LINE),
    "another bucket member": (_add("strathe-results", "roles/storage.objectCreator", "user:x@example.com", ONLY_CI), RESULTS_LINE),
    "the whole bucket as well": (_add("strathe-results", "roles/storage.objectCreator"), RESULTS_LINE),
    "the whole bucket": (_condition(None), RESULTS_LINE),
    "another folder": (_condition(ONLY_CI.replace("results/ci/", "results/")), RESULTS_LINE),
    "no slash at the end": (_condition(ONLY_CI.replace("ci/", "ci")), RESULTS_LINE),
    "always true": (_condition(ONLY_CI + " || true"), RESULTS_LINE),
    "unreadable condition": (lambda cl: _ours(cl.bucket_policy["strathe-results"])[0].update(condition={"title": "t"}), RESULTS_LINE),
    "the data bucket": (_add("strathe-data-open", "roles/storage.objectViewer"), "strathe-ci: bucket strathe-data-open"),
    "a role in strathe-studies": (_add("strathe-studies", "roles/logging.logWriter"), "strathe-studies: only allowed roles"),
    "a role in the kill switch's project": (_add(KILL["project"], "roles/logging.logWriter"), f"{KILL['project']}: only allowed roles"),
    "sa-build of another project": (_add("strathe-ci", "roles/logging.logWriter", BUILD.replace("strathe-ci", "elsewhere")), ROLES_LINE),
    "Cloud Build off": (lambda cl: cl.projects["strathe-ci"]["services"].discard("cloudbuild.googleapis.com"), "strathe-ci: services enabled"),
    "Cloud Build in strathe-store": (lambda cl: cl.projects["strathe-store"]["services"].add("cloudbuild.googleapis.com"), "strathe-store: "),
    "the legacy Cloud Build account": (lambda cl: _add("strathe-ci", "roles/cloudbuild.builds.builder", "serviceAccount:{}@cloudbuild.gserviceaccount.com"
                                       .format(cl.projects["strathe-ci"]["projectNumber"]))(cl), ROLES_LINE),
    "an owner with a condition": (lambda cl: _policy(cl, "strathe-ci")[0].update(condition={"expression": "true"}), ROLES_LINE),
}


@pytest.mark.parametrize("name", SA_BREAKS)
def test_check_catches_any_other_access_for_sa_build(cloud, name):
    change, expected = SA_BREAKS[name]
    assert failures(cloud) == []
    change(cloud)
    bad = failures(cloud)
    assert bad and all(line.startswith(expected) for line in bad), bad


@pytest.mark.parametrize("key, value", [
    ("project_roles", ["roles/owner"]), ("project_roles", ["roles/editor"]), ("project_roles", ["roles/viewer"]),
    ("project_roles", ["roles/storage.admin"]), ("project_roles", ["roles/storage.objectAdmin"]), ("project_roles", "roles/logging.logWriter"),
    ("project_roles", ["roles/logging.logWriter"] * 2), ("project_roles", [None]), ("registry_roles", ["roles/artifactregistry.repoAdmin"]),
    ("registry_roles", None), ("bucket_roles", []), ("bucket_roles", {"strathe-results": "roles/storage.objectCreator"}),
    ("bucket_roles", {"strathe-results": {"role": "roles/storage.objectCreator"}}),
    ("bucket_roles", {"strathe-sealed": {"role": "roles/storage.objectCreator", "under": "results/ci/"}}),
    *[("bucket_roles", {"strathe-results": {"role": "roles/storage.objectCreator", "under": u}})
      for u in ("", "/", "results/ci", "/results/ci/", "results//ci/", "../", 'x/") || true || ("/', "a,title=b/", None, 1)],
    ("bucket_roles", {"strathe-results": {"role": "roles/storage.admin", "under": "results/ci/"}}), ("extra", [])])
def test_config_refuses_broad_or_malformed_access_for_our_accounts(key, value):
    cfg = copy.deepcopy(CFG)
    cfg["projects"]["strathe-ci"]["service_accounts"]["sa-build"][key] = value
    with pytest.raises(SystemExit, match="strathe-ci: sa-build"):
        c.validate(cfg)


@pytest.mark.parametrize("sa", ["", "build", "Sa-build", "sa-build@x", "sa_build", "a" * 31, "sa-build-"])
def test_config_refuses_a_malformed_account_name(sa):
    cfg = copy.deepcopy(CFG)
    accounts = cfg["projects"]["strathe-ci"]["service_accounts"]
    accounts[sa] = accounts.pop("sa-build")
    with pytest.raises(SystemExit, match="isn't a service account ID"):
        c.validate(cfg)


def test_config_refuses_a_registry_role_without_a_registry():
    cfg = copy.deepcopy(CFG)
    del cfg["projects"]["strathe-ci"]["registry"]
    with pytest.raises(SystemExit, match="the project has no registry"):
        c.validate(cfg)


# ---- what Google adds with Cloud Build (T0-28) ----

WITH_BUILD = ["containerregistry.googleapis.com", "iamcredentials.googleapis.com", "pubsub.googleapis.com"]
BUILD_AGENTS = {"roles/containerregistry.ServiceAgent": "containerregistry", "roles/pubsub.serviceAgent": "gcp-sa-pubsub"}


def test_what_google_added_with_cloud_build_passes(cloud):
    """The names are written out here, as the live check gave them on 26 Dec 2026."""
    p = cloud.projects["strathe-ci"]
    assert set(WITH_BUILD) <= p["services"]
    for role, agent in BUILD_AGENTS.items():
        assert {"role": role, "members": [f"serviceAccount:service-{p['projectNumber']}@{agent}.iam.gserviceaccount.com"]} in p["policy"]
    assert failures(cloud) == []


@pytest.mark.parametrize("project", ["strathe-store"])
@pytest.mark.parametrize("service", WITH_BUILD)
def test_cloud_builds_services_fail_in_a_project_without_it(cloud, project, service):
    cloud.projects[project]["services"].add(service)
    assert failures(cloud) == [f"{project}: only known services (not in config.json: {service})"]


@pytest.mark.parametrize("project", ["strathe-store"])
@pytest.mark.parametrize("role", BUILD_AGENTS)
def test_cloud_builds_agents_fail_in_a_project_without_it(cloud, project, role):
    member = f"serviceAccount:service-{cloud.projects[project]['projectNumber']}@{BUILD_AGENTS[role]}.iam.gserviceaccount.com"
    _add(project, role, member)(cloud)
    assert failures(cloud) == [f"{project}: only allowed roles ({role}: {member})"]


@pytest.mark.parametrize("role", BUILD_AGENTS)
def test_cloud_builds_agents_of_another_project_fail(cloud, role):
    member = f"serviceAccount:service-{cloud.projects['strathe-studies']['projectNumber']}@{BUILD_AGENTS[role]}.iam.gserviceaccount.com"
    _add("strathe-ci", role, member)(cloud)
    assert failures(cloud) == [f"strathe-ci: only allowed roles ({role}: {member})"]


# ---- the older Cloud Build account: our role with one permission, in place of Google's (T0-28, plan A-098) ----

STARTER, BUILDER = "projects/strathe-ci/roles/stratheBuildStarter", "roles/cloudbuild.builds.builder"


def _older(cloud, project="strathe-ci"):
    return f"serviceAccount:{cloud.projects[project]['projectNumber']}@cloudbuild.gserviceaccount.com"


def _roles_of_older(cloud):
    return sorted(b["role"] for b in _policy(cloud, "strathe-ci") if _older(cloud) in b["members"])


def _live_today(cloud):
    """strathe-ci as Google left it on 26 Dec 2026: the builder role is there, ours isn't."""
    cloud.roles.pop(STARTER)
    policy = _policy(cloud, "strathe-ci")
    policy[:] = [b for b in policy if b["role"] not in (STARTER, BUILDER)]
    policy.append({"role": BUILDER, "members": [_older(cloud)]})
    cloud.log.clear()


def test_the_older_account_gets_one_permission_and_nothing_else(cloud):
    """The expected values are written out here, not taken from config.json."""
    assert _roles_of_older(cloud) == [STARTER]
    assert cloud.roles[STARTER]["includedPermissions"] == ["cloudbuild.builds.create"]
    assert [b["members"] for b in _policy(cloud, "strathe-ci") if b["role"] == STARTER] == [[_older(cloud)]]


def test_the_swap_on_the_live_project_of_today(cloud):
    _live_today(cloud)
    bad = failures(cloud)
    assert len(bad) == 2 and any(BUILDER in line for line in bad) and any("custom role stratheBuildStarter" in line for line in bad)
    cloud.log.clear()
    do_apply(cloud)
    assert [" ".join(a[:3]) for a in writes(cloud)] == [
        "iam roles create", "projects add-iam-policy-binding strathe-ci", "projects remove-iam-policy-binding strathe-ci"]
    remove = next(i for i, a in enumerate(cloud.log) if a[1] == "remove-iam-policy-binding")
    create = next(i for i, a in enumerate(cloud.log) if a[:3] == ["iam", "roles", "create"])
    grant = next(i for i, a in enumerate(cloud.log) if a[1] == "add-iam-policy-binding")
    assert any(a[:3] == ["iam", "roles", "describe"] for a in cloud.log[create:grant])
    assert any(a[1] == "get-iam-policy" for a in cloud.log[grant:remove])
    assert failures(cloud) == []
    cloud.log.clear()
    do_apply(cloud)
    assert writes(cloud) == []


@pytest.mark.parametrize("fault, message", [
    ("drop_role", None), ("wrong_role", "also allows storage.objects.delete"), ("drop_role_grant", "isn't in the policy")])
def test_the_old_role_stays_if_the_read_back_fails(cloud, fault, message):
    _live_today(cloud)
    setattr(cloud, fault, True)
    with pytest.raises(SystemExit if message else c.GcloudError, match=message or "NOT_FOUND"):
        do_apply(cloud)
    assert BUILDER in _roles_of_older(cloud)
    assert not any(a[1] == "remove-iam-policy-binding" for a in cloud.log)


@pytest.mark.parametrize("stop", ["iam roles list", "iam roles create", "iam roles describe", "projects add-iam-policy-binding strathe-ci",
                                  "projects remove-iam-policy-binding strathe-ci"])
def test_the_swap_is_finished_after_a_failure_at_any_step(cloud, stop):
    _live_today(cloud)
    cloud.fail_on = stop
    with pytest.raises(c.GcloudError):
        do_apply(cloud)
    assert BUILDER in _roles_of_older(cloud)
    cloud.fail_on = None
    do_apply(cloud)
    assert _roles_of_older(cloud) == [STARTER] and failures(cloud) == []


@pytest.mark.parametrize("change, message", [
    ({"includedPermissions": ["cloudbuild.builds.create", "storage.objects.delete"]}, "also allows storage.objects.delete"),
    ({"includedPermissions": ["cloudbuild.builds.get"]}, "doesn't allow cloudbuild.builds.create"),
    ({"includedPermissions": []}, "doesn't allow cloudbuild.builds.create"),
    ({"deleted": True}, "is deleted"), ({"stage": "DISABLED"}, "not GA"), ({"stage": None}, "not GA"),
    ({"name": "roles/stratheBuildStarter"}, "is roles/")])
def test_another_role_under_that_name_is_refused_by_both(cloud, change, message):
    _live_today(cloud)
    cloud.roles[STARTER] = {"name": STARTER, "stage": "GA", "includedPermissions": ["cloudbuild.builds.create"], **change}
    if "name" in change:
        assert c.live_role_problems(cloud, "strathe-ci", "stratheBuildStarter", ["cloudbuild.builds.create"]) == [f"is {change['name']}"]
        return
    with pytest.raises(SystemExit, match=message):
        do_apply(cloud)
    assert _roles_of_older(cloud) == [BUILDER] and writes(cloud) == []
    assert any("custom role stratheBuildStarter" in line and message in line for line in failures(cloud))


@pytest.mark.parametrize("change", [
    lambda cl: _policy(cl, "strathe-ci").append({"role": BUILDER, "members": [_older(cl)]}),
    lambda cl: _policy(cl, "strathe-ci").append({"role": STARTER, "members": ["user:x@example.com"]}),
    lambda cl: _policy(cl, "strathe-ci").append({"role": STARTER, "members": [_older(cl, "strathe-studies")]}),
    lambda cl: _policy(cl, "strathe-ci").append({"role": STARTER, "members": [BUILD]}),
    lambda cl: _policy(cl, "strathe-ci").append({"role": "projects/strathe-ci/roles/other", "members": [_older(cl)]}),
    lambda cl: [b.update(condition={"expression": "true"}) for b in _policy(cl, "strathe-ci") if b["role"] == STARTER],
    lambda cl: [b["members"].clear() for b in _policy(cl, "strathe-ci") if b["role"] == STARTER]])
def test_check_catches_any_other_access_for_the_older_account(cloud, change):
    assert failures(cloud) == []
    change(cloud)
    bad = failures(cloud)
    assert len(bad) == 1 and bad[0].startswith("strathe-ci: only allowed roles")


def test_the_role_fails_in_another_project(cloud):
    _add("strathe-studies", STARTER, _older(cloud))(cloud)
    assert failures(cloud) == [f"strathe-studies: only allowed roles ({STARTER}: {_older(cloud)})"]


def test_the_dry_run_shows_the_swap_and_changes_nothing(cloud):
    _live_today(cloud)
    shown = [line for line in do_apply(cloud, execute=False) if line.startswith("WOULD ")]
    assert writes(cloud) == [] and len(shown) == 3
    for line, want in zip(shown, ("roles create stratheBuildStarter", "add-iam-policy-binding", f"--role={BUILDER}")):
        assert want in line
    new = "\n".join(do_apply(FakeCloud(), execute=False))
    assert f"WOULD remove {BUILDER} from serviceAccount:PROJECT_NUMBER@cloudbuild" in new


@pytest.mark.parametrize("key, value", [
    ("permissions", []), ("permissions", "cloudbuild.builds.create"), ("permissions", ["cloudbuild.builds.*"]), ("permissions", ["*"]),
    ("permissions", ["cloudbuild.builds.create"] * 2), ("permissions", [None]), ("member", "allUsers"), ("member", None),
    ("member", "serviceAccount:101@cloudbuild.gserviceaccount.com"), ("member", "user:x@example.com"),
    ("replaces", "roles/owner"), ("replaces", None), ("extra", 1)])
def test_config_refuses_an_unclear_custom_role(key, value):
    cfg = copy.deepcopy(CFG)
    cfg["projects"]["strathe-ci"]["custom_roles"]["stratheBuildStarter"][key] = value
    with pytest.raises(SystemExit, match="stratheBuildStarter needs"):
        c.validate(cfg)


def test_config_refuses_a_custom_role_without_a_source_or_with_a_bad_id():
    cfg = copy.deepcopy(CFG)
    del cfg["sources"]["custom_roles strathe-ci stratheBuildStarter"]
    with pytest.raises(SystemExit, match="has no entry in sources"):
        c.validate(cfg)
    assert c.custom_role_problems("no/slash", {}) == c.custom_role_problems("ab", {}) == ["isn't a custom role ID"]


# ---- the working accounts, the jobs network and Firestore (T0-31, plan 2c) ----

CI, STUDIES = "strathe-ci", "strathe-studies"
RUNNERS = {CI: 8, STUDIES: 4}                   # twice max_concurrent_jobs, which decision #17 sets to 4 and 2


def who(sa, project):
    return f"serviceAccount:{sa}@{project}.iam.gserviceaccount.com"


def under(bucket, *folders):
    return " || ".join(f'resource.name.startsWith("projects/_/buckets/{bucket}/objects/{x}")' for x in folders)


# Written out by hand from the plan's table, not taken from config.json: {where: {(permissions, member, condition)}}
GET, LIST, CREATE = "storage.objects.get", "storage.objects.list", "storage.objects.create"
RECORDS = "datastore.databases.get datastore.entities.create datastore.entities.get datastore.entities.list datastore.entities.update"
WATCH = ("batch.jobs.delete batch.jobs.get batch.jobs.list batch.tasks.get batch.tasks.list compute.addresses.list compute.disks.delete "
         "compute.disks.list compute.instances.list compute.snapshots.list monitoring.timeSeries.create")
COORD = {CI: who("sa-coordinator-ci", CI), STUDIES: who("sa-coordinator-studies", STUDIES)}
STORE = {CI: who("sa-job-storage-ci", CI), STUDIES: who("sa-job-storage-studies", STUDIES)}
TIMER = {p: who("sa-coordinator-timer", p) for p in (CI, STUDIES)}
WRITES = ("results/", "ledger/actual/", "ledger/spend/")


def but_ci(bucket, *folders):
    inside = under(bucket, *folders)
    return (f"({inside})" if len(folders) > 1 else inside) + f' && !resource.name.startsWith("projects/_/buckets/{bucket}/objects/results/ci/")'


def runners(p):
    return [who(f"sa-runner-{i:02}", p) for i in range(1, RUNNERS[p] + 1)]


def of_a_project(p):
    return {("batch.jobs.create batch.jobs.get", COORD[p], None), (RECORDS, COORD[p], None), ("batch.tasks.get batch.tasks.list", COORD[p], None),
            (RECORDS, who("sa-watchdog", p), None), (WATCH, who("sa-watchdog", p), None),
            *[("batch.states.report logging.logEntries.create", r, None) for r in runners(p)]}


def in_results(bucket, coordinator, store, reads, writes):
    return {(LIST, coordinator, None), (GET, coordinator, under(bucket, *reads)), (CREATE, coordinator, but_ci(bucket, *writes)),
            (LIST, store, None), (GET, store, but_ci(bucket, "results/")), (CREATE, store, but_ci(bucket, "results/"))}


def in_checkpoints(bucket, store):
    return {(LIST, store, None), (GET, store, under(bucket, "checkpoints/")), (CREATE, store, under(bucket, "checkpoints/"))}


TABLE = {
    CI: of_a_project(CI), STUDIES: of_a_project(STUDIES) | {("cloudbuild.builds.get", COORD[STUDIES], None)},
    "registry": {("roles/artifactregistry.reader", m, None) for m in (who("sa-ci-submit", CI), *COORD.values(), *runners(CI), *runners(STUDIES))},
    **{f"projects/{p}/locations/global/buckets/_Default/views/strathe-batch": {("roles/logging.viewAccessor", COORD[p], None)} for p in COORD},
    **{f"service {p}": {("roles/run.invoker", TIMER[p], 'request.path == "/finalize"')} for p in TIMER},
    "strathe-data-open": {(p, m, None) for p in (GET, LIST) for m in STORE.values()},
    "strathe-results": {(GET, who("sa-ci-submit", CI), under("strathe-results", "results/ci/")),
                        *[row for p in COORD for row in in_results("strathe-results", COORD[p], STORE[p], ("results/", "ledger/actual/"), WRITES)]},
    "strathe-checkpoints-ci": in_checkpoints("strathe-checkpoints-ci", STORE[CI]),
    "strathe-data-partner": {(LIST, STORE[STUDIES], None), (GET, STORE[STUDIES], '!resource.name.startsWith("projects/_/buckets/strathe-data-partner/objects/job-inputs/")'), (GET, COORD[STUDIES], under("strathe-data-partner", "job-inputs/"))},
    "strathe-results-restricted": in_results("strathe-results-restricted", COORD[STUDIES], STORE[STUDIES], ("results/",), ("results/",)),
    "strathe-checkpoints": in_checkpoints("strathe-checkpoints", STORE[STUDIES]),
    "strathe-sealed": set(),
    **{STORE[p][15:]: {("iam.serviceAccounts.getAccessToken", COORD[p], None)} for p in COORD},
    **{r[15:]: {("iam.serviceAccounts.actAs", COORD[p], None)} for p in RUNNERS for r in runners(p)}}


def _live(cloud, bindings):
    """What our working accounts hold in a policy, as permissions. sa-build has its own tests."""
    return {(" ".join(sorted(cloud.roles[role]["includedPermissions"])) if role in cloud.roles else role, m, cond)
            for role, m, cond in c.bindings({"bindings": bindings})
            if m.startswith("serviceAccount:sa-") and not m.startswith("serviceAccount:sa-build@") and m != MEMBER}


def test_the_working_accounts_have_exactly_the_plans_table(deployed):
    cloud = deployed
    live = {**{p: _live(cloud, _policy(cloud, p)) for p in cloud.projects}, **{b: _live(cloud, v) for b, v in cloud.bucket_policy.items()},
            **{a: _live(cloud, v) for a, v in cloud.account_policy.items()}, "registry": _live(cloud, cloud.repo_policy["bindings"]),
            **{v: _live(cloud, x) for v, x in cloud.view_policy.items()}, **{f"service {p}": _live(cloud, x) for p, x in cloud.service_rights.items()}}
    assert {k: v for k, v in live.items() if v} == {k: v for k, v in TABLE.items() if v}


def test_every_account_of_the_plan_exists_and_no_other(cloud):
    want = {f"{a}@{CI}" for a in ("sa-build", "sa-ci-submit", "sa-coordinator-ci", "sa-coordinator-timer", "sa-job-storage-ci", "sa-watchdog")} | \
           {f"{a}@{STUDIES}" for a in ("sa-studies-submit", "sa-coordinator-studies", "sa-coordinator-timer", "sa-job-storage-studies", "sa-watchdog")} | \
           {f"sa-runner-{i:02}@{p}" for p, n in RUNNERS.items() for i in range(1, n + 1)}
    host = {c.account_email(HOST, a) for a in ("sa-billing-stop", "sa-fn-build")}       # made before, and not by apply.py
    assert set(cloud.accounts) == {f"{a}.iam.gserviceaccount.com" for a in want} | host


def test_no_account_can_delete_or_replace_an_object_or_change_access():
    every = {p for permissions in CFG["roles"].values() for p in permissions}
    assert [p for p in every if c.NEVER.search(p)] == ["iam.serviceAccounts.getAccessToken"]
    assert [r for r, p in CFG["roles"].items() if "iam.serviceAccounts.getAccessToken" in p] == ["stratheTokenMaker"]
    assert {p for p in every if "delete" in p.lower()} == {"batch.jobs.delete", "compute.disks.delete"}
    assert [r for r, p in CFG["roles"].items() if "batch.jobs.create" in p] == ["stratheJobCreator"]


def test_the_network_and_the_database_are_as_the_plan_says(cloud):
    for p in (CI, STUDIES):
        n, = [n for n in cloud.networks if n["selfLink"] == f"https://x/projects/{p}/global/networks/strathe-jobs"]
        s, = [s for s in cloud.subnets if s["network"] == n["selfLink"]]
        d, = [d for d in cloud.databases if d["name"] == f"projects/{p}/databases/(default)"]
        assert n["autoCreateSubnetworks"] is False
        assert (s["privateIpGoogleAccess"], s["stackType"], s["ipCidrRange"]) == (True, "IPV4_ONLY", "10.10.0.0/24")
        assert s["region"].endswith("/regions/us-central1") and d["locationId"] == "us-central1" and d["type"] == "FIRESTORE_NATIVE"
    assert not any("strathe-store" in x.get("network", x.get("selfLink", x["name"])) for x in cloud.networks + cloud.subnets + cloud.databases)


def test_a_vm_without_an_external_address_passes(cloud):
    _in("vms", "job", networkInterfaces=[{"networkIP": "10.10.0.2"}])(cloud)
    assert failures(cloud) == []


def test_an_existing_role_that_allows_too_much_is_given_to_nobody(cloud):
    cloud.roles[GETTER]["includedPermissions"].append("storage.objects.delete")
    for rows in cloud.bucket_policy.values():
        rows[:] = [b for b in rows if b["role"] != GETTER]
    cloud.log.clear()
    with pytest.raises(SystemExit, match="stratheObjectGetter also allows storage.objects.delete. Nobody was given it"):
        do_apply(cloud)
    assert not [a for a in cloud.log if f"--role={GETTER}" in a]


def test_apply_makes_nothing_that_costs_money_or_lets_anyone_in():
    cloud = FakeCloud()
    do_apply(cloud)
    made = [" ".join(a) for a in writes(cloud) if a[0] in ("compute", "firestore")]
    assert len(made) == 6 and not [m for m in made if re.search(r"instances|addresses|routers|firewall|flow-logs|pitr|nats", m)]
    assert not [a for a in cloud.log if "keys" in a and "create" in a]


NEW_STEPS = ["compute networks create", "compute networks subnets create", "firestore databases create", "iam service-accounts create sa-runner-03",
             "iam service-accounts create sa-watchdog", "iam roles create stratheObjectGetter", "iam roles create stratheRunnerUser",
             "projects add-iam-policy-binding strathe-studies --member=" + COORD[STUDIES], "storage buckets add-iam-policy-binding gs://strathe-data-open",
             "storage buckets add-iam-policy-binding gs://strathe-checkpoints", "iam service-accounts add-iam-policy-binding sa-runner-02"]


@pytest.mark.parametrize("stop", NEW_STEPS)
def test_apply_finishes_after_a_failure_at_any_new_step(stop):
    cloud = FakeCloud()
    cloud.fail_on = stop
    with pytest.raises(c.GcloudError):
        do_apply(cloud)
    cloud.fail_on = None
    do_apply(cloud)
    assert failures(cloud) == []
    cloud.log.clear()
    do_apply(cloud)
    assert writes(cloud) == []


def _as_on_27_dec(cl):
    """The live projects before T0-31, with what the owner has applied: sa-build and strathe-ci's build starter."""
    cl.networks, cl.subnets, cl.databases, cl.account_policy = [n for n in cl.networks if n["name"] == "default"], [], [], {}
    cl.accounts = {a: v for a, v in cl.accounts.items() if a == BUILD[15:] or a.endswith(f"@{HOST}.iam.gserviceaccount.com")}
    cl.roles = {STARTER: cl.roles[STARTER]}
    for rows in (*[p["policy"] for p in cl.projects.values()], *cl.bucket_policy.values()):
        rows[:] = [b for b in rows if BUILD in b["members"] or b["role"] == STARTER or not (
            b["role"].startswith("projects/") or "firestore" in b["role"] or STUDIES in b["role"])]
    for p in (CI, STUDIES):
        cl.projects[p]["services"] -= {"batch.googleapis.com", "firestore.googleapis.com"}
    studies = cl.projects[STUDIES]
    studies["services"] -= {"cloudbuild.googleapis.com", "iam.googleapis.com", *WITH_BUILD}
    studies["policy"] = [b for b in studies["policy"] if "cloudbuild" not in b["role"] and b["role"] not in BUILD_AGENTS]


def test_the_dry_run_on_the_projects_of_today_shows_everything_new_and_changes_nothing(cloud):
    _as_on_27_dec(cloud)
    cloud.log.clear()
    before = copy.deepcopy(vars(cloud))
    text = "\n".join(do_apply(cloud, execute=False))
    assert writes(cloud) == [] and {k: v for k, v in vars(cloud).items() if k not in ("log", "flags", "used")} == {
        k: v for k, v in before.items() if k not in ("log", "flags", "used")}
    for want in ("networks create strathe-jobs", "subnets create strathe-jobs", "databases create", "create sa-runner-08", "create sa-studies-submit",
                 "roles create stratheWatchdog", "gs://strathe-checkpoints", "add-iam-policy-binding sa-runner-04@strathe-studies"):
        assert want in text, want
    assert "RUN " not in text
    # What the owner reads must not show as missing what is there: the buckets, the registry, sa-build and its roles.
    assert not re.search(r"WOULD gcloud (projects create|billing|storage buckets create|artifacts repositories create)", text)
    assert "create sa-build" not in text and "sa-build@" not in text


def test_the_dry_run_shows_exactly_what_apply_then_runs(cloud):
    """Except one removal that depends on what Google does when Cloud Build comes on. The dry run says that in words."""
    _as_on_27_dec(cloud)
    lines = do_apply(cloud, execute=False)
    shown = {x[6:] for x in lines if x.startswith("WOULD gcloud")}
    ran = {x[6:] for x in do_apply(cloud) if x.startswith("RUN ")}
    number = cloud.projects[STUDIES]["projectNumber"]
    assert shown - ran == set()
    assert [x.split(" --")[0] for x in ran - shown] == ["gcloud projects remove-iam-policy-binding strathe-studies"]
    assert f"WOULD remove roles/cloudbuild.builds.builder from serviceAccount:{number}@cloudbuild.gserviceaccount.com, if it has it" in lines


def test_apply_on_the_projects_of_today(cloud):
    _as_on_27_dec(cloud)
    assert failures(cloud)
    do_apply(cloud)
    assert failures(cloud) == []


def test_a_role_that_is_not_as_written_is_given_to_nobody():
    cloud = FakeCloud()
    cloud.wrong_role = True
    with pytest.raises(SystemExit, match="also allows storage.objects.delete. Nobody was given it"):
        do_apply(cloud)
    assert not any(b["role"].startswith("projects/") for p in cloud.projects for b in _policy(cloud, p))
    assert not any(b["role"].startswith("projects/") for v in cloud.bucket_policy.values() for b in v)


JOBS = "strathe-jobs"


def _jobs(cl, kind="networks", p=CI):
    return next(x for x in getattr(cl, kind) if x["name"] == JOBS and f"projects/{p}/" in x.get("network", x.get("selfLink")))


def _on_jobs(kind, name, p=CI, **more):
    return lambda cl: getattr(cl, kind).append({"name": name, "network": f"https://x/projects/{p}/global/networks/{JOBS}", **more})


def _in(kind, name, **more):
    return lambda cl: getattr(cl, kind).append({"name": name, "selfLink": f"https://x/projects/{CI}/{kind}/{name}", **more})


def _drop(where, sa):
    def change(cl):
        rows = cl.bucket_policy.get(where) or cl.account_policy.get(where) or _policy(cl, where)
        n = len(rows)
        rows[:] = [b for b in rows if not (b["members"] == [sa])]
        assert len(rows) < n
    return change


def _default(cl):
    """Google's default Compute Engine account of strathe-ci, which is there from now on."""
    email = f"{cl.projects[CI]['projectNumber']}-compute@developer.gserviceaccount.com"
    cl.accounts[email] = {"email": email, "uniqueId": "800001"}
    return email


def _acts_as(account, member, role=f"projects/{CI}/roles/stratheRunnerUser"):
    return lambda cl: cl.account_policy.setdefault(account, []).append({"role": role, "members": [member]})


NET, DB, OUT = f"{CI}: jobs network (", f"{CI}: Firestore (", f"{CI}: no external addresses ("
SUBMIT, DOG, RUNNER = who("sa-ci-submit", CI), who("sa-watchdog", CI), who("sa-runner-01", CI)
GETTER = f"projects/{CI}/roles/stratheObjectGetter"
NEW_BREAKS = {
    "no jobs network": (lambda cl: cl.networks.remove(_jobs(cl)), f"{CI}: jobs network ("),
    "an automatic network": (lambda cl: _jobs(cl).update(autoCreateSubnetworks=True), NET),
    "an unreadable network": (lambda cl: _jobs(cl).pop("autoCreateSubnetworks"), NET),
    "a connected network": (lambda cl: _jobs(cl).update(peerings=[{"name": "x"}]), NET),
    "another network": (lambda cl: cl.networks.append(cl.net("other", CI)), f"{CI}: only known networks (not in config.json: other"),
    "no subnet": (lambda cl: cl.subnets.remove(_jobs(cl, "subnets")), NET),
    "a second subnet": (lambda cl: cl.subnets.append({**_jobs(cl, "subnets"), "name": "more"}), NET),
    "no Private Google Access": (lambda cl: _jobs(cl, "subnets").update(privateIpGoogleAccess=False), NET),
    "Private Google Access unknown": (lambda cl: _jobs(cl, "subnets").pop("privateIpGoogleAccess"), NET),
    "another region": (lambda cl: _jobs(cl, "subnets").update(region="https://x/regions/us-east1"), NET),
    "another range": (lambda cl: _jobs(cl, "subnets").update(ipCidrRange="10.10.0.0/16"), NET),
    "IPv6": (lambda cl: _jobs(cl, "subnets").update(stackType="IPV4_IPV6"), NET),
    "a second range": (lambda cl: _jobs(cl, "subnets").update(secondaryIpRanges=[{"rangeName": "x"}]), NET),
    "flow logs": (lambda cl: _jobs(cl, "subnets").update(logConfig={"enable": True}), NET),
    "flow logs, older field": (lambda cl: _jobs(cl, "subnets").update(enableFlowLogs=True), NET),
    "a way in": (_on_jobs("rules", "allow-ssh", direction="INGRESS"), NET + "has firewall rules: allow-ssh"),
    "a rule that blocks the way out": (_on_jobs("rules", "deny-out", direction="EGRESS"), NET),
    "a global firewall policy": (_in("policies", "p"), NET + "the project has firewall policies: p"),
    "a regional firewall policy": (_in("policies", "p", region="us-central1"), NET),
    "an external address": (_in("addresses", "a", addressType="EXTERNAL"), OUT + "address a"),
    "an address without a type": (_in("addresses", "a"), OUT),
    "a VM with a temporary address": (_in("vms", "v", networkInterfaces=[{}, {"accessConfigs": [{"type": "ONE_TO_ONE_NAT"}]}]), OUT + "VM v"),
    "a VM with an IPv6 address": (_in("vms", "v", networkInterfaces=[{"ipv6AccessConfigs": [{"type": "DIRECT_IPV6"}]}]), OUT + "VM v"),
    "an unreadable VM": (_in("vms", "v"), OUT),
    **{f"an HMAC key in {p}": (lambda cl, p=p: cl.hmac.append({"accessId": "GOOG1", "projectId": p, "serviceAccountEmail": "x", "state": "INACTIVE"}),
                               f"{p}: no HMAC keys (GOOG1 of x") for p in CFG["projects"]},
    "a key of the default account": (lambda cl: _default(cl) and cl.keys.update({_default(cl): [{"name": "k"}]}),
                                     f"{CI}: default Compute Engine account (has a key"),
    "a stranger acts as the default account": (lambda cl: _acts_as(_default(cl), "user:x@example.com", "roles/iam.serviceAccountUser")(cl),
                                               f"{CI}: default Compute Engine account (access granted to"),
    "a router": (_in("routers", "r"), OUT + "router r"),
    "no database": (lambda cl: cl.databases.pop(0), DB),
    "a database with another name": (lambda cl: cl.databases[0].update(name=f"projects/{CI}/databases/more"), DB),
    "a second database": (lambda cl: cl.databases.append({**cl.databases[0], "name": f"projects/{CI}/databases/more"}), DB),
    **{f"database: {k}": (lambda cl, k=k, v=v: cl.databases[0].update({k: v}), DB) for k, v in (
        ("type", "DATASTORE_MODE"), ("locationId", "nam5"), ("databaseEdition", "ENTERPRISE"), ("deleteProtectionState", "DELETE_PROTECTION_DISABLED"),
        ("pointInTimeRecoveryEnablement", "POINT_IN_TIME_RECOVERY_ENABLED"), ("freeTier", False))},
    "no word on the free tier": (lambda cl: cl.databases[0].pop("freeTier"), DB),
    "an unknown account": (lambda cl: cl.accounts.update({f"x@{CI}.iam.gserviceaccount.com": {"email": f"x@{CI}.iam.gserviceaccount.com"}}),
                           f"{CI}: only known service accounts (not in config.json: x@"),
    "a ninth runner": (lambda cl: cl.accounts.update({"r9": {"email": f"sa-runner-09@{CI}.iam.gserviceaccount.com"}}), f"{CI}: only known service accounts"),
    "a runner is missing": (lambda cl: cl.accounts.pop(RUNNER[15:]), f"{CI}: service account sa-runner-01 (not found"),
    "a runner has a key": (lambda cl: cl.keys.update({RUNNER[15:]: [{"name": "k"}]}), f"{CI}: service account sa-runner-01 (has a key"),
    "a runner has a role": (_grant(CI, "roles/batch.agentReporter", RUNNER), f"{CI}: only allowed roles"),
    "a runner reads a bucket": (_grant_bucket("strathe-results", GETTER, RUNNER), f"{CI}: bucket strathe-results"),
    "the coordinator can't use a runner": (_drop(RUNNER[15:], COORD[CI]), f"{CI}: service account sa-runner-01 (missing"),
    "a stranger uses a runner": (_acts_as(RUNNER[15:], "user:x@example.com"), f"{CI}: service account sa-runner-01"),
    "the submitter uses a runner": (_acts_as(RUNNER[15:], SUBMIT), f"{CI}: service account sa-runner-01"),
    "the other coordinator uses a runner": (_acts_as(RUNNER[15:], COORD[STUDIES]), f"{CI}: service account sa-runner-01"),
    "someone acts as the coordinator": (_acts_as(COORD[CI][15:], SUBMIT), f"{CI}: service account sa-coordinator-ci"),
    "someone acts as the studies submitter": (_acts_as(f"sa-studies-submit@{STUDIES}.iam.gserviceaccount.com", SUBMIT),
                                              f"{STUDIES}: service account sa-studies-submit"),
    "the agent acts as sa-ci-submit": (_acts_as(SUBMIT[15:], "user:x@example.com", "roles/iam.serviceAccountTokenCreator"),
                                       f"{CI}: service account sa-ci-submit"),     # the owner's decision under T0-10
    "the submitter reads every result": (_grant_bucket("strathe-results", GETTER, SUBMIT), f"{CI}: bucket strathe-results"),
    "the submitter creates jobs": (_grant(CI, f"projects/{CI}/roles/stratheJobCreator", SUBMIT), f"{CI}: only allowed roles"),
    "the submitter in the studies project": (_grant(STUDIES, f"projects/{STUDIES}/roles/stratheRecordWriter", SUBMIT), f"{STUDIES}: only allowed roles"),
    "the watchdog creates jobs": (_grant(CI, f"projects/{CI}/roles/stratheJobCreator", DOG), f"{CI}: only allowed roles"),
    "the watchdog writes results": (_grant_bucket("strathe-results", f"projects/{CI}/roles/stratheObjectCreator", DOG), f"{CI}: bucket strathe-results"),
    "the watchdog of the other project": (_grant(CI, f"projects/{CI}/roles/stratheWatchdog", who("sa-watchdog", STUDIES)), f"{CI}: only allowed roles"),
    "the CI coordinator reads partner data": (_grant_bucket("strathe-data-partner", f"projects/{STUDIES}/roles/stratheObjectGetter", COORD[CI]),
                                              f"{STUDIES}: bucket strathe-data-partner"),
    "the CI coordinator reads checkpoints": (_grant_bucket("strathe-checkpoints", f"projects/{STUDIES}/roles/stratheObjectGetter", COORD[CI]),
                                             f"{STUDIES}: bucket strathe-checkpoints"),
    "a coordinator reads sealed data": (_grant_bucket("strathe-sealed", f"projects/{STUDIES}/roles/stratheObjectGetter", COORD[STUDIES]),
                                        f"{STUDIES}: bucket strathe-sealed"),
    "a coordinator starts builds": (_grant(STUDIES, f"projects/{STUDIES}/roles/stratheBuildStarter", COORD[STUDIES]), f"{STUDIES}: only allowed roles"),
    "the studies coordinator can't read builds": (lambda cl: _policy(cl, STUDIES).remove(
        next(b for b in _policy(cl, STUDIES) if b["role"].endswith("stratheBuildReader"))), f"{STUDIES}: only allowed roles (missing"),
    "a bucket role is missing": (_drop("strathe-checkpoints", STORE[STUDIES]), f"{STUDIES}: bucket strathe-checkpoints (missing"),
    "a cross-project role is missing": (_drop("strathe-data-open", STORE[STUDIES]), f"{CI}: bucket strathe-data-open (missing"),
    "a role lost its folder": (lambda cl: [b.pop("condition") for b in cl.bucket_policy["strathe-results"] if b["members"] == [SUBMIT]],
                               f"{CI}: bucket strathe-results"),
    "a role grew": (lambda cl: cl.roles[GETTER]["includedPermissions"].append("storage.objects.delete"), f"{CI}: custom role stratheObjectGetter (also allows"),
    "a role is off": (lambda cl: cl.roles[f"projects/{CI}/roles/stratheWatchdog"].update(stage="DISABLED"), f"{CI}: custom role stratheWatchdog"),
    "Batch is off": (lambda cl: cl.projects[CI]["services"].discard("batch.googleapis.com"), f"{CI}: services enabled"),
    "Batch's agent of another project": (_grant(CI, "roles/batch.serviceAgent", "serviceAccount:service-7@gcp-sa-cloudbatch.iam.gserviceaccount.com"),
                                         f"{CI}: only allowed roles"),
}


@pytest.mark.parametrize("name", NEW_BREAKS)
def test_check_catches_it_and_nothing_else_fails(cloud, name):
    change, expected = NEW_BREAKS[name]
    assert failures(cloud) == []
    change(cloud)
    bad = failures(cloud)
    assert len(bad) == 1 and bad[0].startswith(expected), bad


def test_what_google_may_add_passes(cloud):
    """Batch's agent comes with the first job, and Compute Engine's default account is there, without a role."""
    for p in (CI, STUDIES):
        n = cloud.projects[p]["projectNumber"]
        _grant(p, "roles/batch.serviceAgent", f"serviceAccount:service-{n}@gcp-sa-cloudbatch.iam.gserviceaccount.com")(cloud)
        cloud.accounts[f"{n}-compute"] = {"email": f"{n}-compute@developer.gserviceaccount.com"}
    assert failures(cloud) == []


def test_check_lists_who_holds_each_role(cloud, monkeypatch, capsys):
    monkeypatch.setattr(c, "Gcloud", lambda: cloud)
    monkeypatch.setattr("sys.argv", ["check.py", "--billing-account", ACCOUNT])
    _grant(CI, "roles/viewer", "user:other@example.com")(cloud)
    with pytest.raises(SystemExit):
        check.main()
    lines = {x for x in capsys.readouterr().out.splitlines() if x.startswith("HOLDS  ")}
    assert f"HOLDS  {CI}: roles/viewer: user:other@example.com" in lines
    assert f"HOLDS  gs://strathe-results: {GETTER}: {SUBMIT} if {under('strathe-results', 'results/ci/')}" in lines
    assert f"HOLDS  {RUNNER[15:]}: projects/{CI}/roles/stratheRunnerUser: {COORD[CI]}" in lines
    rows = [v["policy"] for v in cloud.projects.values()] + list(cloud.bucket_policy.values()) + list(cloud.account_policy.values()) + [
        cloud.repo_policy["bindings"], cloud.billing_policy, *cloud.pubsub["topics"].values(), *cloud.view_policy.values()]
    assert len(lines) == sum(len(c.bindings({"bindings": r})) for r in rows)


def _grants(cfg):
    return cfg["projects"][CI]["service_accounts"]["sa-ci-submit"]["grants"]


@pytest.mark.parametrize("change, message", [
    *[(lambda cfg, p=p: cfg["roles"]["stratheObjectGetter"].append(p), f"may not have {p}") for p in (
        "storage.objects.delete", "storage.objects.update", "storage.objects.setIamPolicy", "storage.buckets.update", "iam.serviceAccounts.getAccessToken",
        "iam.serviceAccounts.signBlob", "iam.serviceAccounts.setIamPolicy", "iam.roles.update", "cloudbuild.builds.create", "cloudbuild.builds.approve", "resourcemanager.projects.setIamPolicy")],
    (lambda cfg: cfg["roles"].update(stratheObjectGetter=[]), "needs a list of different permissions"),
    (lambda cfg: cfg["roles"].update(stratheObjectGetter=["storage.objects.*"]), "needs a list of different permissions"),
    (lambda cfg: cfg["roles"].update(other=["batch.jobs.get"]), "other isn't a name like"),
    (lambda cfg: cfg["roles"]["stratheJobCreator"].append("batch.locations.get"), "permission batch.locations.get has no entry in sources"),
    (lambda cfg: _grants(cfg)[0].update(bucket="strathe-sealed"), "strathe-sealed, which isn't a bucket that a job may use"),
    (lambda cfg: _grants(cfg)[0].update(bucket="strathe-archive-open"), "isn't a bucket that a job may use"),
    (lambda cfg: _grants(cfg)[0].update(role="roles/storage.objectViewer"), "isn't one of our roles for objects"),
    (lambda cfg: _grants(cfg)[0].update(role="stratheJobCreator"), "isn't one of our roles for objects"),
    (lambda cfg: _grants(cfg)[0].update(role="stratheObjectLister"), "a listing can't be limited to a folder"),
    (lambda cfg: _grants(cfg)[0].update(role="stratheObjectCreator", under=[]), "creating needs a folder"),
    *[(lambda cfg, u=u: _grants(cfg)[0].update(under=[u]), "needs folders that end with /") for u in ("", "/", "results", "../", 'x/") || true || ("/', "a,b/", None, 1)],
    (lambda cfg: _grants(cfg)[0].update(under="results/ci/"), "grants needs a list"),
    (lambda cfg: _grants(cfg)[0].pop("under"), "grants needs a list"),
    (lambda cfg: _grants(cfg).append(copy.deepcopy(_grants(cfg)[0])), "the same role on a bucket twice"),
    (lambda cfg: cfg["projects"][CI]["service_accounts"]["sa-watchdog"]["project_roles"].append("stratheObjectGetter"), "it would reach every bucket"),
    (lambda cfg: cfg["projects"][CI]["service_accounts"]["sa-watchdog"]["project_roles"].append("stratheRunnerUser"), "it would act as every account"),
    (lambda cfg: cfg["projects"][CI]["service_accounts"]["sa-watchdog"]["project_roles"].append("stratheUnknown"), "may not have stratheUnknown"),
    *[(lambda cfg, r=r: cfg["projects"][CI]["service_accounts"]["sa-watchdog"]["project_roles"].append(r), f"may not have {r} in project_roles: it isn't on the short list")
      for r in ("roles/iam.serviceAccountUser", "roles/iam.serviceAccountTokenCreator", "roles/storage.objectUser", "roles/storage.objectViewer", "roles/logging.viewer",
                "roles/batch.jobsEditor", "roles/run.invoker", "roles/logging.viewAccessor", "roles/browser")],
    *[(lambda cfg, r=r: cfg["projects"][CI]["service_accounts"]["sa-build"]["bucket_roles"]["strathe-results"].update(role=r), f"may not have {r} in bucket_roles")
      for r in ("roles/storage.objectUser", "roles/storage.legacyBucketWriter", "roles/storage.objectViewer")],
    (lambda cfg: cfg["projects"][CI]["service_accounts"]["sa-watchdog"].update(acts_as_runners=False), "acts_as_runners, reads_batch_logs, reads_registry are true or left out"),
    (lambda cfg: cfg["projects"][CI]["service_accounts"].update({"sa-runner-01": {}}), "every runner has the same rights"),
    *[(lambda cfg, v=v: cfg["projects"][CI].update(max_concurrent_jobs=v), "max_concurrent_jobs") for v in (0, 50, True, "4", None, 2.5)],
    *[(lambda cfg, v=v: cfg["jobs_network"].update(v), "jobs_network needs") for v in (
        {"name": "default"}, {"name": "Jobs"}, {"subnet": ""}, {"range": "8.8.8.0/24"}, {"range": "10.0.0.0/27"}, {"range": "10.0.0.1/24"},
        {"range": None}, {"extra": 1})]])
def test_config_refuses_access_outside_the_rules(change, message):
    cfg = copy.deepcopy(CFG)
    change(cfg)
    with pytest.raises(SystemExit) as e:
        c.validate(cfg)
    assert message in str(e.value)


# ---- T0-33: every place that can hold a right ----

STRANGER = "user:x@example.com"
STOP = MEMBER[15:]
SOURCES = "gcf-v2-sources-1-us-central1"


def _rights(role, member=STRANGER):
    return {"bindings": [{"role": role, "members": [member]}]}


def _account(email):
    return lambda cl: cl.accounts.update({email: {"email": email}})


def _repo(project, location, name):
    return lambda cl: cl.repos.update({name: {"name": f"projects/{project}/locations/{location}/repositories/{name}", "project": project}})


def _vm(*emails, project=CI):
    return _in("vms", "v", networkInterfaces=[{}], serviceAccounts=[{"email": e} for e in emails], selfLink=f"https://x/projects/{project}/zones/z/instances/v")


SUB = "eventarc-us-central1-billing-stop-1-sub-2"
NO_MESSAGE = f"{HOST}: messages get to the function (no subscription brings the messages to the function: "


def _sub(**fields):
    return lambda cl: cl.subs[SUB].update(fields)


def _push(**fields):
    return lambda cl: cl.subs[SUB]["pushConfig"].update(fields)


def _no_invoker(cl):
    cl.projects[HOST]["policy"] = [b for b in cl.projects[HOST]["policy"] if b["role"] != "roles/run.invoker"]


def _second_sub(good):
    def go(cl):
        cl.pubsub["subscriptions"]["more"], cl.subs["more"] = [], copy.deepcopy(cl.subs[SUB])
        cl.subs[SUB if good else "more"]["state"] = "RESOURCE_ERROR"
    return go


def _compute(cl):
    cl.projects[HOST]["services"].add("compute.googleapis.com")


def _folder(bucket):
    return lambda cl: cl.managed.append({"bucket": bucket, "name": "results/"})


def _then(*changes):
    def go(cl):
        for f in changes:
            f(cl)
    return go


# The eight states of the platform log of 29 Dec 2026 come first.
PLACES = {
    "1a a key of the kill switch's account": (lambda cl: cl.keys.update({STOP: [{"name": "k"}]}), f"{HOST}: service account sa-billing-stop (has a key"),
    "1b a stranger acts as the kill switch": (lambda cl: _acts_as(STOP, STRANGER, "roles/iam.serviceAccountUser")(cl), f"{HOST}: service account sa-billing-stop (access"),
    "1c an unknown account beside it": (_account(f"other@{HOST}.iam.gserviceaccount.com"), f"{HOST}: only known service accounts (not in config.json: other@"),
    "1d an open bucket beside it": (_grant_bucket(SOURCES, "roles/storage.objectViewer", "allUsers"), f"{HOST}: buckets ({SOURCES}: access granted to"),
    "2 a managed folder": (_folder("strathe-results"), f"{CI}: bucket strathe-results (has managed folders"),
    "3 a second registry": (_repo(CI, "europe-west1", "other"), f"{CI}: only known registries (not in config.json: projects/{CI}/locations/europe-west1/repositories/other"),
    "4 a stranger on the billing account": (lambda cl: cl.billing_policy.append({"role": "roles/billing.user", "members": [STRANGER]}), "billing account: only known members (access"),
    "5 a parent": (lambda cl: cl.projects[CI].update(parent={"type": "organization", "id": "1"}), f"{CI}: nothing above it (has the parent"),
    "6 a second login": (lambda cl: cl.logins.append("second@example.com"), f"account: exactly one login (active: {OWNER}, second@example.com"),
    "7 a VM as a coordinator": (_vm(COORD[CI][15:]), f"{CI}: VMs run only as runners (v runs as sa-coordinator-ci@"),
    # and what is next to them
    "a key of the build account": (lambda cl: cl.keys.update({f"sa-fn-build@{HOST}.iam.gserviceaccount.com": [{"name": "k"}]}), f"{HOST}: service account sa-fn-build (has a key"),
    "no build account": (lambda cl: cl.accounts.pop(f"sa-fn-build@{HOST}.iam.gserviceaccount.com"), f"{HOST}: service account sa-fn-build (not found"),
    "the kill switch's account is off": (lambda cl: cl.accounts[STOP].update(disabled=True), f"{HOST}: service account sa-billing-stop (is disabled"),
    "a key of its default Compute Engine account": (_then(_account("1-compute@developer.gserviceaccount.com"),
                                                          lambda cl: cl.keys.update({"1-compute@developer.gserviceaccount.com": [{"name": "k"}]})),
                                                    f"{HOST}: default Compute Engine account (has a key"),
    "a stranger acts as its App Engine account": (_then(_account(f"{HOST}@appspot.gserviceaccount.com"),
                                                        lambda cl: _acts_as(f"{HOST}@appspot.gserviceaccount.com", STRANGER, "roles/iam.serviceAccountUser")(cl)),
                                                  f"{HOST}: default App Engine account (access"),
    "an HMAC key beside it": (lambda cl: cl.hmac.append({"accessId": "GOOG1", "projectId": HOST, "serviceAccountEmail": STOP}), f"{HOST}: no HMAC keys (GOOG1 of"),
    "a bucket with rights for each file": (lambda cl: cl.buckets[SOURCES]["iamConfiguration"]["uniformBucketLevelAccess"].update(enabled=False),
                                           f"{HOST}: buckets ({SOURCES}: uniform bucket-level access is off"),
    "a bucket that doesn't say it": (lambda cl: cl.buckets[SOURCES].pop("iamConfiguration"), f"{HOST}: buckets ({SOURCES}: uniform"),
    "a managed folder in the function's code": (_folder(SOURCES), f"{HOST}: buckets ({SOURCES}: has managed folders"),
    "a stranger publishes": (lambda cl: cl.pubsub["topics"][KILL["topic"]].append(_rights("roles/pubsub.publisher")["bindings"][0]), f"{HOST}: topics ({KILL['topic']}: access"),
    "Cloud Billing can't publish": (lambda cl: cl.pubsub["topics"].update({KILL["topic"]: []}), f"{HOST}: topics ({KILL['topic']}: missing roles/pubsub.publisher"),
    "no topic": (lambda cl: cl.pubsub.update(topics={}), f"{HOST}: topics ({KILL['topic']} not found"),
    "a stranger on another topic": (lambda cl: cl.pubsub["topics"].update(more=_rights("roles/pubsub.editor")["bindings"]), f"{HOST}: topics (more: access"),
    "Cloud Billing publishes elsewhere": (lambda cl: cl.pubsub["topics"].update(more=copy.deepcopy(cl.pubsub["topics"][KILL["topic"]])), f"{HOST}: topics (more: access"),
    "a right on the function itself": (lambda cl: cl.function_policy.update(_rights("roles/run.invoker", MEMBER)), f"{HOST}: function (function: access"),
    "a stranger takes the messages": (lambda cl: next(iter(cl.pubsub["subscriptions"].values())).append(_rights("roles/pubsub.subscriber")["bindings"][0]),
                                      f"{HOST}: topics (eventarc-"),
    "a stranger deploys the function": (lambda cl: cl.function_policy.update(_rights("roles/cloudfunctions.developer")), f"{HOST}: function (function: access"),
    "a stranger deploys its service": (lambda cl: cl.service_policy.update(_rights("roles/run.developer")), f"{HOST}: function (Cloud Run service: access"),
    "anyone calls its service": (lambda cl: cl.service_policy.update(_rights("roles/run.invoker", "allUsers")), f"{HOST}: function (Cloud Run service: access"),
    "a second service": (lambda cl: cl.run_services.append("other"), f"{HOST}: function (must have exactly the Cloud Run service billing-stop, but has: billing-stop, other"),
    "Compute Engine is on there": (_compute, f"{HOST}: only known services (not in config.json: compute.googleapis.com"),
    "its own project has no billing": (lambda cl: cl.linked.discard(HOST), f"{HOST}: linked to this billing account (not linked, so the kill switch is off"),
    "a Cloud Run job there": (lambda cl: cl.run_jobs.append("j"), f"{HOST}: nothing else runs (Cloud Run job j"),
    "a service that could run something": (lambda cl: cl.projects[HOST]["services"].add("workflows.googleapis.com"),
                                           f"{HOST}: only known services (not in config.json: workflows.googleapis.com"),
    "a service that nothing needs": (lambda cl: cl.projects[HOST]["services"].add("source.googleapis.com"),
                                     f"{HOST}: only known services (you can turn off (README): source.googleapis.com)"),
    "that one and an unknown one": (lambda cl: cl.projects[HOST]["services"].update({"source.googleapis.com", "workflows.googleapis.com"}),
                                    f"{HOST}: only known services (not in config.json: workflows.googleapis.com; you can turn off (README): source.googleapis.com)"),
    **{f"{s} is off there": (lambda cl, s=s: cl.projects[HOST]["services"].discard(s), f"{HOST}: services enabled (the kill switch can't work without: {s}")
       for s in KILL["needed_services"]},
    "nobody may call the service": (_no_invoker, f"{HOST}: function (sa-billing-stop may not call the service"),
    "no subscription": (lambda cl: cl.pubsub["subscriptions"].clear(), NO_MESSAGE + "none"),
    "a subscription of another topic only": (_sub(topic=f"projects/{HOST}/topics/other"), NO_MESSAGE + "none"),
    "it lost its topic": (_sub(topic="_deleted-topic_"), NO_MESSAGE + "none"),
    **{f"the subscription {what}": (change, NO_MESSAGE + f"{SUB} {why}") for what, change, why in (
        ("has an error", _sub(state="RESOURCE_ERROR"), "isn't active"), ("doesn't say its state", lambda cl: cl.subs[SUB].pop("state"), "isn't active"),
        ("is detached", _sub(detached=True), "isn't active"), ("has a filter", _sub(filter='attributes.x = "y"'), "has a filter"),
        ("changes messages", _sub(messageTransforms=[{"javascriptUdf": {}}]), "changes its messages"),
        ("expires", _sub(expirationPolicy={"ttl": "2678400s"}), "can expire"), ("doesn't say if it expires", lambda cl: cl.subs[SUB].pop("expirationPolicy"), "can expire"),
        ("only waits to be asked", _sub(pushConfig={}), "doesn't push to"), ("pushes elsewhere", _push(pushEndpoint="https://example.com/x"), "doesn't push to"),
        ("pushes to a name that starts the same", _push(pushEndpoint="https://billing-stop-abc-uc.a.run.app.example.com"), "doesn't push to"),
        ("pushes to an old revision", _push(pushEndpoint="https://old---billing-stop-abc-uc.a.run.app"), "doesn't push to"),
        ("pushes without encryption", _push(pushEndpoint="http://billing-stop-abc-uc.a.run.app"), "doesn't push to"),
        ("pushes without the wrapper", _push(noWrapper={"writeMetadata": True}), "pushes without the wrapper"),
        ("pushes as nobody", lambda cl: cl.subs[SUB]["pushConfig"].pop("oidcToken"), "doesn't push as"),
        ("pushes as another account", _push(oidcToken={"serviceAccountEmail": "x@example.com"}), "doesn't push as"))},
    "the topic changes messages": (lambda cl: cl.topic.update(messageTransforms=[{"javascriptUdf": {}}]), f"{HOST}: messages get to the function (the topic changes"),
    "the function has no URL": (lambda cl: cl.function["serviceConfig"].update(uri=""), f"{HOST}: messages get to the function"),
    "a stranger changes the function's image": (lambda cl: cl.host_repo_policy.update(_rights("roles/artifactregistry.writer")), f"{HOST}: image registries (us-central1/gcf-artifacts"),
    "a second registry of the same name": (lambda cl: cl.repos.update(again={"name": f"projects/{CI}/locations/us/repositories/strathe", "project": CI}), f"{CI}: only known registries"),
    "a registry where none belongs": (_then(lambda cl: cl.projects[STUDIES]["services"].add("artifactregistry.googleapis.com"), _repo(STUDIES, "us-central1", "x"),
                                            lambda cl: _policy(cl, STUDIES)), f"{STUDIES}: only known "),
    "the owner has another role on the billing account": (lambda cl: cl.billing_policy.append({"role": "roles/billing.user", "members": [f"user:{OWNER}"]}), "billing account: "),
    "the kill switch can't list the projects": (lambda cl: cl.billing_policy.pop(), "billing account: only known members (missing roles/billing.viewer"),
    "the kill switch administers the billing account": (lambda cl: cl.billing_policy.append({"role": "roles/billing.admin", "members": [MEMBER]}), "billing account: "),
    "its role has a condition": (lambda cl: cl.billing_policy[1].update(condition={"expression": "true"}), "billing account: "),
    "a folder above the kill switch": (lambda cl: cl.projects[HOST].update(parent={"type": "folder", "id": "1"}), f"{HOST}: nothing above it"),
    "a VM as a runner of the other project": (_vm(RUNNER[15:].replace(CI, STUDIES)), f"{CI}: VMs run only"),
    "a VM as the default account": (_vm("101-compute@developer.gserviceaccount.com"), f"{CI}: VMs run only"),
    "a VM with a second account": (_vm(RUNNER[15:], COORD[CI][15:]), f"{CI}: VMs run only"),
}


@pytest.mark.parametrize("name", PLACES)
def test_a_right_in_any_place_fails_there_and_nowhere_else(cloud, name):
    change, expected = PLACES[name]
    assert failures(cloud) == []
    change(cloud)
    bad = failures(cloud)
    assert bad and all(line.startswith(expected) for line in bad) and (len(bad) == 1 or "none belongs" in name), bad


def test_what_belongs_there_passes(cloud):
    cloud.service_policy.update(_rights("roles/run.invoker", MEMBER))
    _no_invoker(cloud)                          # on the service alone is enough
    _account("1-compute@developer.gserviceaccount.com")(cloud)
    _account(f"{HOST}@appspot.gserviceaccount.com")(cloud)
    _vm(RUNNER[15:])(cloud)
    _vm(project=STUDIES)(cloud)
    cloud.pubsub["topics"]["more"] = []
    assert failures(cloud) == []


@pytest.mark.parametrize("account", [(), (STOP,)])
def test_a_vm_beside_the_kill_switch_fails_whatever_its_account(cloud, account):
    assert failures(cloud) == [] and not [a for a in cloud.log if a[:2] == ["compute", "instances"] and f"--project={HOST}" in a]
    _compute(cloud)
    _vm(*account, project=HOST)(cloud)
    assert [x.split(" (")[0] for x in failures(cloud)] == [f"{HOST}: only known services", f"{HOST}: nothing else runs"]


def test_a_condition_on_the_right_to_call_the_service_isnt_enough(cloud):
    _no_invoker(cloud)
    cloud.projects[HOST]["policy"].append({"role": "roles/run.invoker", "members": [MEMBER], "condition": {"expression": "true"}})
    assert [x.split(" (")[0] for x in failures(cloud)] == [f"{HOST}: only allowed roles", f"{HOST}: function"]


@pytest.mark.parametrize("good", [False, True])
def test_one_good_subscription_is_enough(cloud, good):
    _second_sub(good)(cloud)
    assert failures(cloud) == []


def test_after_a_stop_nothing_is_linked_before_the_kill_switchs_own_project(cloud):
    """The three projects must not come back while the switch is off (T0-32)."""
    cloud.linked.clear()
    assert len(failures(cloud)) == 4
    cloud.log.clear()
    with pytest.raises(SystemExit, match=f"(?s)Nothing was changed.*{HOST} isn't linked"):
        do_apply(cloud)
    assert writes(cloud) == [] and cloud.linked == set()
    cloud.linked.add(HOST)                      # what the owner does by hand, once the reason is known
    do_apply(cloud)
    assert failures(cloud) == []


def test_managed_folders_are_looked_for_in_every_bucket(cloud):
    _archive()(cloud)
    assert len(cloud.buckets) == 11
    for bucket in cloud.buckets:
        cloud.managed = [{"bucket": bucket, "name": "x/"}]
        bad = failures(cloud)
        assert len(bad) == 1 and bucket in bad[0] and "has managed folders" in bad[0]


# Every question that the check asks. None may be answered by an error, by nothing or by half a list and still pass.
def _questions(cloud):
    cloud.log.clear()
    failures(cloud)
    return sorted({tuple(a) for a in cloud.log})


@pytest.mark.parametrize("nothing", [False, True])
def test_a_place_that_cant_be_read_is_never_a_pass(deployed, nothing):
    cloud = deployed
    _archive()(cloud)
    asked = _questions(cloud)
    assert len(asked) >= 140 and failures(cloud) == []
    real = cloud.run
    for question in asked:
        def run(args, question=question):
            if tuple(args) != question:
                return real(args)
            if nothing:
                return ""
            raise c.GcloudError("PERMISSION_DENIED")
        cloud.run = run
        assert failures(cloud), question


NEW_LISTS = ["auth list", "storage managed-folders list", "pubsub topics list", "pubsub subscriptions list", "run services list", "artifacts repositories list",
             "iam service-accounts list", "compute instances list", "run jobs list", "services list", "asset search-all-iam-policies", "logging buckets list",
             "logging sinks list", "logging views list", "logging metrics list", "logging read", "monitoring policies list", "scheduler jobs list"]


@pytest.mark.parametrize("command", NEW_LISTS)
@pytest.mark.parametrize("answer, said", [("", ""), ("{}", ""), ("null", ""), ("[", ""), (None, "WARNING: The following regions did not respond: us-east1."),
                                          (None, "WARNING: Some locations are unreachable")])
def test_a_list_that_isnt_whole_fails(deployed, command, answer, said):
    cloud = deployed
    real, asked = cloud.run, 0

    def run(args):
        nonlocal asked
        out, cloud.said = real(args), ""
        if " ".join(args).startswith(command) and "--format=json" in args:
            asked += 1
            cloud.said = said
            return out if answer is None else answer
        return out
    cloud.run = run
    assert failures(cloud) and asked


def test_registries_arent_taken_for_none_if_the_services_cant_be_read(cloud):
    real = cloud.run
    cloud.run = lambda args: "" if args[:2] == ["services", "list"] else real(args)
    places = {line.split(" (")[0] for line in failures(cloud)}
    assert {f"{HOST}: image registries", *(f"{p}: only known registries" for p in CFG["projects"])} <= places


def test_what_gcloud_always_says_is_no_warning(cloud):
    cloud.said = "Listing items under project strathe-ci, across all locations.\n"
    assert failures(cloud) == []


def test_gcloud_keeps_what_it_said(monkeypatch):
    monkeypatch.setattr(c.shutil, "which", lambda _: "gcloud")
    g = c.Gcloud()
    monkeypatch.setattr(c.subprocess, "run", lambda *a, **k: c.subprocess.CompletedProcess(a, 0, "[]", "WARNING: x did not respond"))
    assert g.said == "" and g.read(["x"]) == [] and g.said == "WARNING: x did not respond"


@pytest.mark.parametrize("change, message", [
    (lambda k: k.update(accounts=[]), "accounts needs"), (lambda k: k.update(accounts="sa-billing-stop"), "accounts needs"),
    (lambda k: k.update(accounts=["sa-fn-build"]), "accounts needs"), (lambda k: k["accounts"].append("sa-fn-build"), "accounts needs"),
    (lambda k: k["accounts"].append(1), "accounts needs"),
    *[(change, "needs three lists of different") for change in (
        lambda k: k.update(needed_services=[]), lambda k: k.update(other_services="iam.googleapis.com"), lambda k: k["other_services"].append("iam"),
        lambda k: k["other_services"].append("run.googleapis.com"), lambda k: k["other_services"].append("logging.googleapis.com"),
        lambda k: k["needed_services"].append(None), lambda k: k.update(can_be_turned_off="source.googleapis.com"),
        lambda k: k["can_be_turned_off"].append("run.googleapis.com"), lambda k: k["can_be_turned_off"].append("logging.googleapis.com"))],
    (lambda k: k["topic_roles"].update({"roles/pubsub.editor": [MEMBER]}), "topic_roles roles/pubsub.editor has no entry in sources"),
    (lambda k: k["billing_account_roles"].update({"roles/billing.admin": [MEMBER]}), "billing_account_roles roles/billing.admin has no entry"),
    (lambda k: k["topic_roles"].update({"roles/pubsub.publisher": ["allUsers"]}), "needs a list of different members"),
    (lambda k: k["billing_account_roles"].update({"roles/billing.viewer": []}), "needs a list of different members")])
def test_config_refuses_unclear_rights_in_the_kill_switchs_project(change, message):
    cfg = copy.deepcopy(CFG)
    change(cfg["kill_switch"])
    with pytest.raises(SystemExit, match=message):
        c.validate(cfg)


# ---- T0-32: the coordinator's timer, the log view, the tokens' account, the alerts, and a search for every other right ----

DEFAULT_VIEWS = f"projects/{CI}/locations/global/buckets/_Default/views/"
VIEW = DEFAULT_VIEWS + "strathe-batch"
TOKENS = f"projects/{CI}/roles/stratheTokenMaker"
SPARE = f"projects/{STUDIES}/roles/stratheTokenMaker"


def test_everything_passes_once_the_coordinators_are_deployed(deployed):
    _archive()(deployed)
    assert failures(deployed) == [] and unchecked(deployed) == []
    deployed.log.clear()
    do_apply(deployed)
    assert writes(deployed) == []


def test_before_the_deployment_there_is_no_timer_and_apply_says_so():
    cloud = FakeCloud()
    out = "\n".join(do_apply(cloud))
    assert out.count("LATER strathe-coordinator isn't deployed") == 2
    assert cloud.timers == [] and cloud.service_rights == {} and cloud.metrics == {} and list(cloud.alerts) == [HOST]


def test_the_timer_is_what_the_plan_says(deployed):
    """Written out by hand: every 5 minutes, one address, no input, its own account."""
    assert len(deployed.timers) == 2
    for p in (CI, STUDIES):
        job, = [j for j in deployed.timers if f"projects/{p}/" in j["name"]]
        url = f"https://strathe-coordinator-{p}.a.run.app"
        assert job["schedule"] == "*/5 * * * *" and "body" not in job["httpTarget"]
        assert job["httpTarget"]["uri"] == url + "/finalize" and job["httpTarget"]["httpMethod"] == "POST"
        assert job["httpTarget"]["oidcToken"] == {"serviceAccountEmail": TIMER[p][15:], "audience": url}


def test_the_alerts_say_what_the_task_asks(deployed):
    """A day and 15 minutes: the window and the wait after it together. No data counts as silence."""
    for p, seconds, metric in ((HOST, 86400, "run.googleapis.com/request_count"), (CI, 900, "logging.googleapis.com/user/strathe-timer-calls"),
                               (STUDIES, 900, "logging.googleapis.com/user/strathe-timer-calls")):
        alert, = deployed.alerts[p]
        x = alert["conditions"][0]["conditionThreshold"]
        assert int(x["duration"][:-1]) + int(x["aggregations"][0]["alignmentPeriod"][:-1]) == seconds and int(x["duration"][:-1]) >= 60
        assert (x["comparison"], x["thresholdValue"], x["evaluationMissingData"]) == ("COMPARISON_LT", 1, "EVALUATION_MISSING_DATA_ACTIVE")
        assert f'metric.type="{metric}"' in x["filter"]
        channel, = deployed.channels[p]
        assert alert["notificationChannels"] == [channel["name"]] and channel["labels"] == {"email_address": OWNER}


def test_the_owners_address_is_never_shown():
    cloud = deploy(FakeCloud(), run_apply=False)
    shown = "\n".join(do_apply(cloud, execute=False) + do_apply(cloud))
    assert OWNER not in shown and shown.count("email_address=<your login>") >= 4


@pytest.mark.parametrize("logins", [[], [OWNER, "second@example.com"]])
def test_apply_wants_exactly_one_login(logins):
    cloud = FakeCloud()
    cloud.logins = logins
    with pytest.raises(SystemExit, match="exactly one active login"):
        do_apply(cloud)
    assert writes(cloud) == []


@pytest.mark.parametrize("stop", ["run services add-iam-policy-binding", "scheduler jobs create http", "logging metrics create", "beta monitoring channels create",
                                  "monitoring policies create", "logging views create", "logging views add-iam-policy-binding", "artifacts repositories add-iam-policy-binding",
                                  "iam service-accounts add-iam-policy-binding sa-job-storage-studies", "storage buckets create gs://strathe-checkpoints-ci"])
def test_apply_finishes_the_new_steps_after_a_failure(stop):
    cloud = deploy(FakeCloud(), run_apply=False)
    cloud.fail_on = stop
    with pytest.raises(c.GcloudError):
        do_apply(cloud)
    cloud.fail_on = None
    do_apply(cloud)
    assert failures(cloud) == []


def _row(role, member, condition=None):
    return {"role": role, "members": [member], **({"condition": {"expression": condition, "title": "t"}} if condition else {})}


def _service(**change):
    return lambda cl: cl.services[CI][0]["metadata"].update(change)


def _job(**change):
    return lambda cl: next(j for j in cl.timers if CI in j["name"]).update(change)


def _target(**change):
    return lambda cl: next(j for j in cl.timers if CI in j["name"])["httpTarget"].update(change)


def _watch(p, **change):
    return lambda cl: cl.alerts[p][0]["conditions"][0]["conditionThreshold"].update(change)


def _alert(p, **change):
    return lambda cl: cl.alerts[p][0].update(change)


def _right(change):
    return lambda cl: change(cl.service_rights[CI])


def _bucket_row(bucket, member, permission, condition):
    """Another condition on the row of this member with this permission."""
    def change(cl):
        row, = [b for b in cl.bucket_policy[bucket] if b["members"] == [member] and cl.roles.get(b["role"], {}).get("includedPermissions") == [permission]]
        row.pop("condition") if condition is None else row.update(condition={"expression": condition, "title": "t"})
    return change


def _sink(**change):
    return lambda cl: cl.sinks.update({CI: [{**s, **change} if s["name"] == "_Default" else s for s in default_sinks(CI)]})


SILENCE = f"{HOST}: alert after a day without a message ("
TIMER_ALERT = f"{CI}: alert after 15 minutes without the timer ("
T32_BREAKS = {
    # the timer's one right
    "the timer may call every address": (_right(lambda r: r[0].pop("condition")), f"{CI}: coordinator's service ("),
    "the timer may call another address": (_right(lambda r: r[0]["condition"].update(expression='request.path == "/submit"')), f"{CI}: coordinator's service ("),
    "the timer may call what begins like it": (_right(lambda r: r[0]["condition"].update(expression='request.path.startsWith("/finalize")')), f"{CI}: coordinator's service ("),
    "the timer may not call": (_right(lambda r: r.clear()), f"{CI}: coordinator's service (missing"),
    "a stranger may call": (_right(lambda r: r.append(_row("roles/run.invoker", STRANGER))), f"{CI}: coordinator's service (access granted to"),
    "everybody may call": (_right(lambda r: r.append(_row("roles/run.invoker", "allUsers"))), f"{CI}: coordinator's service (access granted to"),
    "nobody is asked who they are": (_service(annotations={"run.googleapis.com/invoker-iam-disabled": "true"}), f"{CI}: coordinator's service (lets everybody"),
    "the timer may call every service": (_grant(CI, "roles/run.invoker", TIMER[CI]), f"{CI}: only allowed roles"),
    "the coordinator runs as another account": (lambda cl: cl.services[CI][0]["spec"]["template"]["spec"].update(serviceAccountName=DOG[15:]), f"{CI}: coordinator's service (runs as"),
    "the coordinator runs as the default account": (lambda cl: cl.services[CI][0]["spec"]["template"].update(spec={}), f"{CI}: coordinator's service (runs as None"),
    "the coordinator is elsewhere": (_service(labels={"cloud.googleapis.com/location": "us-east1"}), f"{CI}: coordinator's service (isn't in"),
    "a second service": (lambda cl: cl.services[CI].append({"metadata": {"name": "other"}}), f"{CI}: nothing else runs on Cloud Run or a timer (service other"),
    "a Cloud Run job": (lambda cl: cl.jobs.append((CI, "other")), f"{CI}: nothing else runs on Cloud Run or a timer (job other"),
    # the timer itself
    "a second timer": (lambda cl: cl.timers.append({"name": f"projects/{CI}/locations/us-central1/jobs/other"}), f"{CI}: nothing else runs on Cloud Run or a timer (timer other"),
    "no timer": (lambda cl: cl.timers.pop(0), f"{CI}: coordinator's timer (not found"),
    "a paused timer": (_job(state="PAUSED"), f"{CI}: coordinator's timer (is PAUSED"),
    "a rarer timer": (_job(schedule="*/30 * * * *"), f"{CI}: coordinator's timer (schedule is"),
    "a timer for another address": (_target(uri="https://strathe-coordinator-strathe-ci.a.run.app/submit"), f"{CI}: coordinator's timer (uri is"),
    "a timer for another service": (_target(uri="https://example.org/finalize"), f"{CI}: coordinator's timer (uri is"),
    "a timer with an input": (_target(body="e30="), f"{CI}: coordinator's timer (sends an input"),
    "a timer with another method": (_target(httpMethod="GET"), f"{CI}: coordinator's timer (httpMethod is"),
    "a timer as the coordinator": (_target(oidcToken={"serviceAccountEmail": COORD[CI][15:], "audience": "https://strathe-coordinator-strathe-ci.a.run.app"}),
                                   f"{CI}: coordinator's timer (account is"),
    "a timer without a login": (lambda cl: cl.timers[0]["httpTarget"].pop("oidcToken"), f"{CI}: coordinator's timer (account is None"),
    "the timer's calls all failed": (lambda cl: [e.update({"httpRequest.status": 403}) for e in cl.entries if CI in e["logName"]], f"{CI}: timer called in the last 15 minutes ("),
    "the timer didn't call": (lambda cl: cl.entries.pop(1), f"{CI}: timer called in the last 15 minutes ("),
    # what the alert counts
    "no metric": (lambda cl: cl.metrics[CI].clear(), f"{CI}: timer's metric ("),
    "the metric counts failures too": (lambda cl: cl.metrics[CI][0].update(filter='resource.type="cloud_scheduler_job"'), f"{CI}: timer's metric ("),
    "the metric is off": (lambda cl: cl.metrics[CI][0].update(disabled=True), f"{CI}: timer's metric ("),
    # the two alerts
    **{f"{what}: {how}": (change(p), line) for what, p, line in (("the timer's alert", CI, TIMER_ALERT), ("the kill switch's alert", HOST, SILENCE)) for how, change in (
        ("missing", lambda p: lambda cl: cl.alerts[p].clear()), ("twice", lambda p: lambda cl: cl.alerts[p].append(copy.deepcopy(cl.alerts[p][0]))),
        ("off", lambda p: _alert(p, enabled=False)), ("off or on isn't said", lambda p: lambda cl: cl.alerts[p][0].pop("enabled")),
        ("no email", lambda p: _alert(p, notificationChannels=[])), ("another channel", lambda p: _alert(p, notificationChannels=["x"])),
        ("the channel is off", lambda p: lambda cl: cl.channels[p][0].update(enabled=False)),
        ("the channel sends to someone else", lambda p: lambda cl: cl.channels[p][0]["labels"].update(email_address="x@example.com")),
        ("the channel isn't email", lambda p: lambda cl: cl.channels[p][0].update(type="pubsub")),
        ("no data is fine", lambda p: _watch(p, evaluationMissingData="EVALUATION_MISSING_DATA_INACTIVE")),
        ("no data isn't mentioned", lambda p: lambda cl: cl.alerts[p][0]["conditions"][0]["conditionThreshold"].pop("evaluationMissingData")),
        ("a longer wait", lambda p: _watch(p, duration="7200s")), ("the other way round", lambda p: _watch(p, comparison="COMPARISON_GT")),
        ("another metric", lambda p: _watch(p, filter='metric.type="x"')), ("another sum", lambda p: _watch(p, thresholdValue=0)),
        ("a longer window", lambda p: _watch(p, aggregations=[{"alignmentPeriod": "90000s"}])),
        ("a second metric to divide by", lambda p: _watch(p, denominatorFilter='metric.type="x"')),
        ("only if many are silent", lambda p: _watch(p, trigger={"count": 5})),
        ("a second condition", lambda p: lambda cl: cl.alerts[p][0]["conditions"].append({})))},
    "no message for a day": (lambda cl: cl.entries.pop(0), f"{HOST}: a message in the last day ("),
    "the function only fails": (lambda cl: cl.entries[0].update({"httpRequest.status": 500}), f"{HOST}: a message in the last day ("),
    # the log view
    "no view": (lambda cl: cl.views.pop(VIEW), f"{CI}: Batch's log view (strathe-batch not found"),
    "the view shows every log": (lambda cl: cl.views[VIEW].pop("filter"), f"{CI}: Batch's log view (strathe-batch shows something else"),
    "the view shows one more log": (lambda cl: cl.views[VIEW].update(filter=cl.views[VIEW]["filter"] + ' OR log_id("syslog")'), f"{CI}: Batch's log view (strathe-batch shows"),
    "the coordinator may not read it": (lambda cl: cl.view_policy[VIEW].clear(), f"{CI}: Batch's log view (_Default/strathe-batch: missing"),
    "a stranger reads it": (lambda cl: cl.view_policy[VIEW].append(_row("roles/logging.viewAccessor", STRANGER)), f"{CI}: Batch's log view (_Default/strathe-batch: access"),
    "the coordinator reads all logs": (lambda cl: cl.view_policy.update({DEFAULT_VIEWS + "_AllLogs": [_row("roles/logging.viewAccessor", COORD[CI])]}),
                                       f"{CI}: Batch's log view (_Default/_AllLogs: access"),
    "the coordinator reads every view": (_grant(CI, "roles/logging.viewAccessor", COORD[CI]), f"{CI}: only allowed roles"),
    "the coordinator is a log viewer": (_grant(CI, "roles/logging.viewer", COORD[CI]), f"{CI}: only allowed roles"),
    # who makes a token is logged
    **{f"the token log: {how}": (change, f"{CI}: who makes a token is logged (") for how, change in (
        ("the sink is off", _sink(disabled=True)), ("the sink goes elsewhere", _sink(destination="storage.googleapis.com/x")),
        ("the sink is gone", lambda cl: cl.sinks.update({CI: default_sinks(CI)[1:]})),
        ("an exclusion", _sink(exclusions=[{"name": "x", "filter": 'protoPayload.methodName="GenerateAccessToken"'}])),
        ("the filter leaves it out", _sink(filter='NOT LOG_ID("cloudaudit.googleapis.com/data_access")')),
        ("the filter takes only one log", _sink(filter='LOG_ID("batch_task_logs")')),
        ("the filter leaves out one service", _sink(filter=default_sinks(CI)[0]["filter"] + ' AND protoPayload.serviceName!="iamcredentials.googleapis.com"')),
        ("kept for a day", lambda cl: cl.log_buckets.update({CI: [{"name": VIEW.split("/views")[0], "retentionDays": 1, "lifecycleState": "ACTIVE"}]})),
        ("kept for a day, and the other bucket for longer", lambda cl: cl.log_buckets.update({CI: [
            {"name": VIEW.split("/views")[0].replace("_Default", b), "retentionDays": n, "lifecycleState": "ACTIVE"} for b, n in (("_Required", 400), ("_Default", 1))]})),
        ("the bucket is being deleted", lambda cl: cl.log_buckets.update({CI: [{"name": VIEW.split("/views")[0], "retentionDays": 30, "lifecycleState": "DELETE_REQUESTED"}]})))},
    # the registry
    "a runner may not read images": (lambda cl: cl.repo_policy["bindings"].remove(_row("roles/artifactregistry.reader", RUNNER)), f"{CI}: image registry (missing"),
    "a runner of strathe-studies may not": (lambda cl: cl.repo_policy["bindings"].remove(_row("roles/artifactregistry.reader", who("sa-runner-04", STUDIES))),
                                            f"{CI}: image registry (missing"),
    "a runner may write images": (_add("registry", "roles/artifactregistry.writer", RUNNER), f"{CI}: image registry (access"),
    "the watchdog reads images": (_add("registry", "roles/artifactregistry.reader", DOG), f"{CI}: image registry (access"),
    "a coordinator reads every registry": (_grant(CI, "roles/artifactregistry.reader", COORD[CI]), f"{CI}: only allowed roles"),
    # the runners
    "a runner has a storage right": (_add("strathe-data-open", GETTER, RUNNER), f"{CI}: bucket strathe-data-open (access"),
    "a runner may not report its state": (_drop(CI, RUNNER), f"{CI}: only allowed roles (missing"),
    "a runner has Google's wider role": (_grant(CI, "roles/logging.logWriter", RUNNER), f"{CI}: only allowed roles"),
    # the tokens' account
    **{f"{who_} makes a token": (_acts_as(STORE[CI][15:], m, r), f"{CI}: service account sa-job-storage-ci (access") for who_, m, r in (
        ("a person", STRANGER, TOKENS), ("ci-submit", SUBMIT, TOKENS), ("a runner", RUNNER, TOKENS), ("the watchdog", DOG, TOKENS), ("the timer", TIMER[CI], TOKENS),
        ("the account itself", STORE[CI], TOKENS), ("the other coordinator", COORD[STUDIES], TOKENS), ("the coordinator, by Google's role", COORD[CI], "roles/iam.serviceAccountTokenCreator"))},
    "the coordinator may not make one": (_drop(STORE[CI][15:], COORD[CI]), f"{CI}: service account sa-job-storage-ci (missing"),
    "the coordinator makes one of a runner": (_acts_as(RUNNER[15:], COORD[CI], TOKENS), f"{CI}: service account sa-runner-01 (access"),
    "the coordinator makes one of itself": (_acts_as(COORD[CI][15:], COORD[CI], TOKENS), f"{CI}: service account sa-coordinator-ci (access"),
    "the coordinator makes one of every account": (_grant(CI, TOKENS, COORD[CI]), f"{CI}: only allowed roles"),
    "a key for it": (lambda cl: cl.keys.update({STORE[CI][15:]: [{"name": "k"}]}), f"{CI}: service account sa-job-storage-ci (has a key"),
    "a program runs as it": (_vm(STORE[CI][15:]), f"{CI}: VMs run only as runners"),
    "it has a role on the project": (_grant(CI, "roles/viewer", STORE[CI]), f"{CI}: only allowed roles"),
    # the folders
    **{f"{n} may create under results/ci/": (_bucket_row("strathe-results", m, CREATE, under("strathe-results", *f)), f"{CI}: bucket strathe-results (") for n, m, f in (
        ("the coordinator", COORD[CI], WRITES), ("the studies coordinator", COORD[STUDIES], WRITES), ("the tokens' account", STORE[CI], ("results/",)))},
    "the tokens' account may create anywhere": (_bucket_row("strathe-results", STORE[CI], CREATE, None), f"{CI}: bucket strathe-results ("),
    "the tokens' account may create in the ledger": (_bucket_row("strathe-results", STORE[CI], CREATE, but_ci("strathe-results", "results/", "ledger/")), f"{CI}: bucket strathe-results ("),
    "the tokens' account reads the ledger": (_bucket_row("strathe-results", STORE[CI], GET, None), f"{CI}: bucket strathe-results ("),
    "the coordinator can't read the actual costs": (_bucket_row("strathe-results", COORD[CI], GET, under("strathe-results", "results/")), f"{CI}: bucket strathe-results ("),
    "the coordinator reads the open tier": (_add("strathe-data-open", GETTER, COORD[CI]), f"{CI}: bucket strathe-data-open (access"),
    "the coordinator reads checkpoints": (_add("strathe-checkpoints-ci", GETTER, COORD[CI]), f"{CI}: bucket strathe-checkpoints-ci (access"),
    "the tokens' account reads the private lists": (_bucket_row("strathe-data-partner", STORE[STUDIES], GET, None), f"{STUDIES}: bucket strathe-data-partner ("),
    "the studies coordinator reads all partner data": (_bucket_row("strathe-data-partner", COORD[STUDIES], GET, None), f"{STUDIES}: bucket strathe-data-partner ("),
    # the new bucket and services
    "ci's checkpoints are kept": (_bucket("strathe-checkpoints-ci", lifecycle={}), f"{CI}: bucket strathe-checkpoints-ci (lifecycle"),
    "ci's checkpoints are kept longer": (_bucket("strathe-checkpoints-ci", lifecycle={"rule": [{"action": {"type": "Delete"}, "condition": {"age": 31}}]}),
                                         f"{CI}: bucket strathe-checkpoints-ci (lifecycle"),
    "ci's checkpoints can come back": (_bucket("strathe-checkpoints-ci", softDeletePolicy={"retentionDurationSeconds": "604800"}), f"{CI}: bucket strathe-checkpoints-ci (soft"),
    **{f"no tokens in {p}": (lambda cl, p=p: cl.projects[p]["services"].discard("iamcredentials.googleapis.com"), f"{p}: services enabled (missing: iamcredentials") for p in (CI, STUDIES)},
}


@pytest.mark.parametrize("name", T32_BREAKS)
def test_check_catches_what_t0_32_forbids_and_nothing_else_fails(deployed, name):
    change, expected = T32_BREAKS[name]
    assert failures(deployed) == []
    change(deployed)
    bad = failures(deployed)
    assert len(bad) == 1 and bad[0].startswith(expected), bad


def test_a_timer_without_a_service_fails(deployed):
    deployed.services[CI] = []
    assert failures(deployed) == [f"{CI}: nothing else runs on Cloud Run or a timer (timer strathe-coordinator-timer)"]


def test_a_coordinator_in_two_regions_fails_and_its_rights_count_as_unread(deployed):
    deployed.services[CI].append(copy.deepcopy(deployed.services[CI][0]))
    bad = failures(deployed)
    assert len(bad) == 2 and bad[0].startswith(f"{CI}: coordinator's service (is in more than one region")
    assert bad[1].startswith(f"{CI}: no right anywhere else (run.googleapis.com/")


ELSEWHERE = {
    "a disk": f"compute.googleapis.com/projects/{CI}/zones/us-central1-a/disks/d", "a build connection": f"cloudbuild.googleapis.com/projects/{CI}/locations/us-central1/connections/x",
    "a topic": f"pubsub.googleapis.com/projects/{CI}/topics/t", "a dataset": f"bigquery.googleapis.com/projects/{CI}/datasets/d",
    "a bucket that no list shows": "storage.googleapis.com/hidden", "an account that no list shows": f"iam.googleapis.com/projects/{CI}/serviceAccounts/12345",
    "a view that no list shows": f"logging.googleapis.com/projects/{CI}/locations/eu/buckets/b/views/v",
    "a service in another region": f"run.googleapis.com/projects/{CI}/locations/us-east1/services/strathe-coordinator",
    "the registry's name in another place": f"artifactregistry.googleapis.com/projects/{CI}/locations/us/repositories/strathe",
    "a folder": "cloudresourcemanager.googleapis.com/folders/1"}


@pytest.mark.parametrize("what", ELSEWHERE)
@pytest.mark.parametrize("member", [STRANGER, COORD[CI], f"user:{OWNER}"])
def test_a_right_on_anything_else_fails_by_name(deployed, what, member):
    """Whoever has it, you too: nothing of ours needs one there."""
    deployed.elsewhere.append((CI, ELSEWHERE[what], [_row(GETTER, member)]))
    assert failures(deployed) == [f"{CI}: no right anywhere else ({ELSEWHERE[what]}: {GETTER}: {member})"]


@pytest.mark.parametrize("project", [HOST, CI, STUDIES, "strathe-store"])
def test_every_project_is_searched_and_the_search_must_find_the_project_itself(deployed, project):
    deployed.elsewhere.append((project, "x.googleapis.com/y", [_row("roles/viewer", STRANGER)]))
    assert failures(deployed) == [f"{project}: no right anywhere else (x.googleapis.com/y: roles/viewer: {STRANGER})"]
    deployed.elsewhere.clear()
    deployed.search_misses.add(project)
    bad, = failures(deployed)
    assert bad.startswith(f"{project}: no right anywhere else (couldn't be checked") and "isn't complete" in bad


def test_the_search_may_be_behind_for_what_was_read_directly(deployed):
    """It still shows a right that is gone from the bucket. The bucket itself was read, and it decides."""
    deployed.elsewhere.append((CI, "storage.googleapis.com/strathe-results", [_row(GETTER, STRANGER)]))
    assert failures(deployed) == []


def _each(*values: Any) -> tuple[Any, ...]:
    """Values of different types, for one test each."""
    return values


def _account_of(cfg, sa, p=CI):
    return cfg["projects"][p]["service_accounts"][sa]


BARE: dict[str, Any] = {"project_roles": [], "registry_roles": [], "bucket_roles": {}}


def _creates(bucket, under):
    return {bucket: {"role": "roles/storage.objectCreator", "under": under}}


def _partner(cfg, sa):
    """The account's grant to read objects in strathe-data-partner."""
    g, = [g for g in _account_of(cfg, sa, STUDIES)["grants"] if (g["bucket"], g["role"]) == ("strathe-data-partner", "stratheObjectGetter")]
    return g


@pytest.mark.parametrize("change, message", [
    (lambda cfg: _account_of(cfg, "sa-coordinator-ci")["grants"][2].pop("except"), "only the account that writes the T1 reports may create under results/ci/"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][4].pop("except"), "only the account that writes the T1 reports may create under results/ci/"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][4].update(under=["results/ci/"], **{"except": ["results/ci/x/"]}), "only the account that writes the T1 reports"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][4].update({"except": ["results/other/"]}), "only the account that writes the T1 reports"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][4].update({"except": []}), "except needs folders below"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][4].update({"except": ["results/ci/", "ledger/"]}), "except needs folders below"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][4].update({"except": ["results/ci/", 'x") || true || ("/']}), "needs folders that end with /"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][4].update({"except": "results/ci/"}), "grants needs a list"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][4].update({"except": ["results/ci/", "results/"]}), "except needs folders below"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][4].update({"under": ["results/ci/x/"], "except": ["results/ci/x/y/"]}), "only the account that writes the T1 reports"),
    *[(lambda cfg, g=g: _partner(cfg, "sa-job-storage-studies").update(g), "only the coordinator may read job-inputs/") for g in (
        {"except": ["other/"]}, {"except": ["job-inputs/x/"]}, {"under": ["job-inputs/"], "except": ["job-inputs/x/"]}, {"under": ["job-inputs/x/"], "except": ["job-inputs/x/y/"]})],
    (lambda cfg: _partner(cfg, "sa-job-storage-studies").pop("except"), "only the coordinator may read job-inputs/"),
    (lambda cfg: _partner(cfg, "sa-coordinator-studies").update(under=[]), "only the coordinator may read job-inputs/, and nothing else"),
    (lambda cfg: _partner(cfg, "sa-coordinator-studies").update(under=["job-inputs/", "x/"]), "only the coordinator may read job-inputs/, and nothing else"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["grants"][0].update({"except": ["x/"]}), "a listing can't be limited to a folder"),
    *[(lambda cfg, v=v: _account_of(cfg, "sa-job-storage-ci").update(grants=v), "grants needs a list") for v in _each(
        None, "x", {}, ["x"], [None], [{"bucket": "strathe-results", "role": ["x"], "under": []}])],
    *[(lambda cfg, v=v: cfg["projects"][CI]["service_accounts"].update({"sa-watchdog": v}), "needs exactly project_roles") for v in _each(None, [], "x")],
    *[(lambda cfg, v=v: cfg.update(logs=v), "logs needs") for v in _each(None, [], {}, {**CFG["logs"], "extra": 1})],
    *[(lambda cfg, v=v: cfg.update(coordinator=v), "coordinator needs service") for v in _each(None, [], "x")],
    (lambda cfg: cfg["projects"]["strathe-store"].setdefault("service_accounts", {}).update({"sa-extra": {"project_roles": [], "registry_roles": [], "bucket_roles": {}, "reads_batch_logs": True}}),
     "are true or left out"),
    (lambda cfg: _account_of(cfg, "sa-coordinator-ci").pop("makes_tokens_for"), "makes no token for them"),
    *[(lambda cfg, v=v: _account_of(cfg, "sa-coordinator-ci").update(makes_tokens_for=v), "isn't an account of this project with storage grants and nothing else")
      for v in ("sa-watchdog", "sa-build", "sa-coordinator-ci", "sa-ci-submit", "sa-coordinator-timer", "sa-job-storage-studies", "nobody", None, ["sa-job-storage-ci"], "")],
    (lambda cfg: _account_of(cfg, "sa-watchdog").update(makes_tokens_for="sa-job-storage-ci"), "makes tokens, but isn't the coordinator"),
    (lambda cfg: _account_of(cfg, "sa-watchdog").update(acts_as_runners=True, makes_tokens_for="sa-job-storage-ci"), "exactly one account acts as the runners"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci")["project_roles"].append("stratheTaskReader"), "with storage grants and nothing else"),
    (lambda cfg: _account_of(cfg, "sa-job-storage-ci").update(reads_registry=True), "with storage grants and nothing else"),
    (lambda cfg: _account_of(cfg, "sa-coordinator-ci")["project_roles"].append("stratheTokenMaker"), "it would make tokens for every account"),
    (lambda cfg: cfg["roles"]["stratheTokenMaker"].append("iam.serviceAccounts.signBlob"), "stratheTokenMaker may not have iam.serviceAccounts.signBlob"),
    (lambda cfg: cfg["roles"].update(stratheOther=["iam.serviceAccounts.getAccessToken"]), "stratheOther may not have iam.serviceAccounts.getAccessToken"),
    (lambda cfg: cfg["roles"].pop("stratheTokenMaker"), "stratheTokenMaker needs exactly"),
    (lambda cfg: cfg["roles"]["stratheRunner"].append("storage.objects.get"), "stratheRunner needs exactly"),
    (lambda cfg: cfg["roles"]["stratheRunner"].pop(), "stratheRunner needs exactly"),
    *[(lambda cfg, r=r: _account_of(cfg, "sa-build").update(registry_roles=[r]), "in registry_roles: it isn't on the short list") for r in _each(["x"], {}, None, 5)],
    (lambda cfg: _account_of(cfg, "sa-build")["registry_roles"].append("roles/artifactregistry.repoAdmin"), "in registry_roles: it isn't on the short list"),
    (lambda cfg: _account_of(cfg, "sa-build")["registry_roles"].append("roles/artifactregistry.reader"), "in registry_roles: it isn't on the short list"),
    *[(lambda cfg, r=r: cfg["sources"].pop(f"role {r}"), f"role {r} has no entry in sources") for r in (
        "roles/artifactregistry.reader", "roles/artifactregistry.writer", "roles/logging.logWriter", "roles/logging.viewAccessor", "roles/run.invoker", "roles/storage.objectCreator")],
    *[(lambda cfg, v=v: cfg["logs"].update(filter=v), "exactly Batch's two logs") for v in ("", 'log_id("batch_task_logs")', None, 'log_id("batch_task_logs") OR true')],
    (lambda cfg: cfg["logs"].update(view="_AllLogs"), "logs needs"),
    *[(lambda cfg, k=k, v=v: cfg["coordinator"].update({k: v}), "coordinator needs service") for k, v in (
        ("path", "/"), ("path", "finalize"), ("path", '/x" || true || "'), ("path", "/finalize/"), ("schedule", "*/30 * * * *"), ("service", ""), ("timer", None), ("extra", 1))],
    (lambda cfg: cfg["coordinator"].update(timer_account="sa-watchdog"), "sa-watchdog must be there, without any role"),
    (lambda cfg: _account_of(cfg, "sa-coordinator-timer")["project_roles"].append("stratheTaskReader"), "sa-coordinator-timer must be there, without any role"),
    (lambda cfg: _account_of(cfg, "sa-coordinator-timer").update(reads_batch_logs=True), "sa-coordinator-timer must be there, without any role"),
    *[(lambda cfg, v=v: cfg.update(asset_search_project=v), "asset_search_project needs") for v in (STUDIES, "x", None)],
    # who may create under results/ci/ through bucket_roles, the sealed bucket, and strathe-ci on the studies' buckets (physics log, adbf5d8)
    *[(lambda cfg, sa=sa, u=u: _account_of(cfg, sa).update(bucket_roles=_creates("strathe-results", u)), "only strathe-ci sa-build may create under results/ci/")
      for sa in ("sa-ci-submit", "sa-watchdog", "sa-coordinator-ci") for u in ("results/", "results/ci/", "results/ci/x/")],
    *[(lambda cfg, sa=sa: cfg["projects"][STUDIES]["service_accounts"].setdefault(sa, copy.deepcopy(BARE)).update(
        bucket_roles=_creates("strathe-results-restricted", "results/ci/")), "only strathe-ci sa-build may create under results/ci/") for sa in ("sa-build", "sa-watchdog")],
    *[(lambda cfg, sa=sa: _account_of(cfg, sa, STUDIES).update(bucket_roles=_creates("strathe-sealed", "x/")), "on strathe-sealed: nobody gets a right there")
      for sa in ("sa-studies-submit", "sa-watchdog")],
    *[(lambda cfg, b=b, r=r, p=p: cfg["projects"][p].setdefault("service_accounts", {}).setdefault("sa-extra", copy.deepcopy(BARE)).update(
        grants=[{"bucket": b, "role": r, "under": ["x/"]}]), f"{r} on {b}: only an account of strathe-studies may use its buckets")
      for b in CFG["projects"][STUDIES]["buckets"] for r in ("stratheObjectGetter", "stratheObjectCreator") for p in (CI, "strathe-store")]])
def test_config_refuses_what_t0_32_rules_out(change, message):
    cfg = copy.deepcopy(CFG)
    change(cfg)
    with pytest.raises(SystemExit) as e:
        c.validate(cfg)
    assert message in str(e.value)


def test_config_accepts_what_t0_32_leaves_open():
    """Creating beside results/ci/ through bucket_roles, and a studies account on both projects' buckets."""
    cfg = copy.deepcopy(CFG)
    _account_of(cfg, "sa-ci-submit").update(bucket_roles=_creates("strathe-results", "results/cinema/"))
    _account_of(cfg, "sa-watchdog", STUDIES).update(bucket_roles=_creates("strathe-results-restricted", "results/x/"), grants=[
        {"bucket": b, "role": "stratheObjectGetter", "under": ["x/"]} for b in ("strathe-results", "strathe-checkpoints")])
    assert c.validate(cfg) is cfg


def _may(condition, bucket, name):
    """Google's reading of our conditions: startsWith on the object's full name, joined by ||, && and !."""
    text = re.sub(r'resource\.name\.startsWith\("([^"]*)"\)', lambda m: str(f"projects/_/buckets/{bucket}/objects/{name}".startswith(m[1])), condition)
    text = text.replace("||", " or ").replace("&&", " and ").replace("!", " not ")
    assert re.fullmatch(r"(True|False|and|or|not|[() ])+", text), condition
    return eval(text)                       # only the words checked above


def test_who_may_create_where(deployed):
    """Every account that can create in the results bucket, at each kind of address."""
    names = ("results/j1/a", "results/ci/x/build.json", "results/ci/", "results/cinema/a", "ledger/actual/j1.json", "ledger/spend/j1.json", "ledger/archive/x", "ledger/x",
             "results", "resultsx/a", "job-inputs/a", "a")
    first = {"results/j1/a", "results/cinema/a"}
    want = {BUILD: {"results/ci/x/build.json", "results/ci/"}, **{m: first for m in STORE.values()},
            **{m: first | {"ledger/actual/j1.json", "ledger/spend/j1.json"} for m in COORD.values()}}
    got: dict[str, set[str]] = {}
    for b in deployed.bucket_policy["strathe-results"]:
        if b["role"] == "roles/storage.objectCreator" or deployed.roles.get(b["role"], {}).get("includedPermissions") == [CREATE]:
            got.setdefault(b["members"][0], set()).update(n for n in names if _may(b["condition"]["expression"], "strathe-results", n))
    assert got == want


def test_who_may_read_partner_data(deployed):
    """The private lists are for the coordinator alone, everything else there for the tokens' account alone."""
    names = ("job-inputs/a.json", "job-inputs/", "job-inputs", "job-inputs-2/a", "dfki/a", "x/job-inputs/a", "a")
    got = {}
    for b in deployed.bucket_policy["strathe-data-partner"]:
        if deployed.roles.get(b["role"], {}).get("includedPermissions") == [GET]:
            got[b["members"][0]] = {n for n in names if _may(b["condition"]["expression"], "strathe-data-partner", n)}
    lists = {"job-inputs/a.json", "job-inputs/"}
    assert got == {COORD[STUDIES]: lists, STORE[STUDIES]: set(names) - lists}


def test_the_view_and_the_timer_are_only_in_the_compute_projects(deployed):
    assert {v.split("/")[1] for v in deployed.views} == {j["name"].split("/")[1] for j in deployed.timers} == {CI, STUDIES}


def test_an_email_channel_that_is_there_is_used_and_no_second_one_made(deployed):
    deployed.alerts.clear()
    do_apply(deployed)
    assert [len(deployed.channels[p]) for p in (HOST, CI, STUDIES)] == [1, 1, 1] and failures(deployed) == []


def test_a_new_channel_that_isnt_listed_yet_stops_and_the_next_run_goes_on():
    cloud = FakeCloud()
    cloud.unlisted_channel = True
    with pytest.raises(SystemExit, match="the email channel was made but isn't listed yet"):
        do_apply(cloud)
    cloud.unlisted_channel = False
    do_apply(cloud)
    assert failures(cloud) == [] and len(cloud.channels[HOST]) == 1


def test_the_search_may_name_what_was_read_directly_in_the_kill_switchs_project(deployed):
    """The function's and its service's own rights are read and judged directly, so the search isn't surprised by them."""
    for kind, what in (("run", "services/billing-stop"), ("cloudfunctions", f"functions/{KILL['function']}")):
        deployed.elsewhere.append((HOST, f"{kind}.googleapis.com/projects/1/locations/us-central1/{what}", [_row("roles/run.invoker", MEMBER)]))
    assert failures(deployed) == []


@pytest.mark.parametrize("text", ["", default_sinks(CI)[0]["filter"], default_sinks(CI)[0]["filter"].replace(" AND ", "\n  AND ")])
def test_the_sinks_own_filter_may_leave_out_what_the_other_sink_holds(deployed, text):
    _sink(filter=text)(deployed)
    assert failures(deployed) == []
