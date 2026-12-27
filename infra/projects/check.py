"""Check that the live Google Cloud settings match plan §2c (T0-07). Read-only; THE OWNER runs it.

    python3 infra/projects/check.py --billing-account XXXXXX-XXXXXX-XXXXXX

Exit code 0 only if every check passes; 1 if any fails; 2 if none fails but something couldn't be
checked yet, because T0-01 hasn't created it. A setting that can't be read is a FAIL, never a pass.
"""
import argparse
import sys

import common as c
from apply import budget_name


class Checker:
    def __init__(self, g, cfg, account):
        self.g, self.cfg, self.account, self.results = g, cfg, account, []
        self.unchecked = []

    def add(self, where, what, ok, detail=""):
        self.results.append((bool(ok), where, what, str(detail)))

    def section(self, where, what, fn, *args):
        """Run one group of checks; an unreadable or unexpected answer is a failure."""
        try:
            return fn(*args)
        except (c.GcloudError, KeyError, TypeError, ValueError, AttributeError) as e:
            self.add(where, what, False, f"couldn't be checked: {type(e).__name__}: {e}")

    def all(self):
        self.budgets = []
        self.section("account", "budgets readable", self.read_budgets)
        self.section("kill switch", "works as decision #22 describes", self.kill_switch)
        self.section("account", "kill switch covers every linked project", self.coverage)
        for name, spec in self.cfg["projects"].items():
            self.section(name, "project", self.project, name, spec)
        return all(r[0] for r in self.results)

    def read_budgets(self):
        self.budgets = c.list_budgets(self.g, self.cfg, self.account)

    def kill_switch(self):
        bad = c.kill_switch_problems(self.g, self.cfg, self.account, self.budgets)
        self.add("kill switch", "works as decision #22 describes", not bad, "; ".join(bad))

    def coverage(self):
        """EVERY project on the billing account, not only the ones in config.json (A-090)."""
        role, member = self.cfg["kill_switch"]["role"], c.kill_member(self.cfg)
        linked = c.linked_projects(self.g, self.account)
        for p in sorted(linked | set(self.cfg["projects"]) | {self.cfg["kill_switch"]["project"]}):
            self.section(p, "kill switch can unlink it", lambda p=p: self.add(
                p, "kill switch can unlink it", c.has_binding(c.iam_policy(self.g, p), role, member),
                f"needs {role} for {member}, without a condition"))
            self.section(p, "not open to the public", self.not_public, p)
        self.section(self.cfg["kill_switch"]["project"], "only allowed roles", self.host_roles)
        for p in self.cfg["projects"]:
            self.add(p, "linked to this billing account", p in linked, "not linked")

    def not_public(self, name):
        bad = [f"{b['role']}: {m}" for b in c.iam_policy(self.g, name).get("bindings", [])
               for m in b.get("members", []) if m in c.PUBLIC]
        self.add(name, "not open to the public", not bad, "; ".join(bad))

    def host_roles(self):
        """Whoever can change the kill switch's project can switch it off, so any role that isn't listed fails."""
        host = self.cfg["kill_switch"]["project"]
        number = c.find_project(self.g, host)["projectNumber"]
        self.allowed_roles(host, number, self.cfg["kill_switch"]["other_roles"])

    def project(self, name, spec):
        found = c.find_project(self.g, name)
        self.add(name, "exists", found, "not found")
        if not found:
            return
        number = str(found["projectNumber"])
        self.section(name, "services", self.services, name, spec)
        self.section(name, "no broad roles for service accounts", self.broad_roles, name)
        agents = [self.cfg["google_agents"].get(s, {}) for s in spec["services"]]
        self.section(name, "only allowed roles", self.allowed_roles, name, number, *agents)
        self.section(name, "only known buckets", self.known_buckets, name, spec)
        self.section(name, "alert budget", self.budget, name, number, spec)
        if spec["compute"]:
            self.section(name, "vCPU quotas", self.quotas, name, spec["cpu_quota"])
        for bucket, s in spec["buckets"].items():
            self.section(name, bucket, self.bucket, name, number, bucket, s)
        if spec.get("registry"):
            self.section(name, "image registry", self.registry, name, spec["registry"])
        for sa in spec.get("service_accounts", {}):
            self.section(name, f"service account {sa}", self.service_account, name, sa)
        for role_id, r in spec.get("custom_roles", {}).items():
            self.section(name, f"custom role {role_id}", self.custom_role, name, role_id, r)
        if spec.get("archive_region"):
            self.section(name, "archive buckets", self.archive, name, number, spec)

    def services(self, name, spec):
        have = c.enabled_services(self.g, name)
        missing = set(spec["services"]) - have
        self.add(name, "services enabled", not missing, "missing: " + ", ".join(sorted(missing)))
        along = {s for svc in spec["services"] for s in self.cfg.get("services_enabled_with", {}).get(svc, [])}
        extra = sorted(have - set(spec["services"]) - set(self.cfg["default_services"]) - along)
        self.add(name, "only known services", not extra, "not in config.json: " + ", ".join(extra))
        if not spec["compute"]:
            banned = have & {f"{s}.googleapis.com" for s in (
                "compute", "batch", "run", "cloudbuild", "container", "cloudfunctions", "appengine",
                "dataflow", "dataproc", "aiplatform", "notebooks", "workstations", "tpu")}
            self.add(name, "has no compute (§2d)", not banned, "enabled: " + ", ".join(sorted(banned)))

    def broad_roles(self, name):
        """§2c least privilege: no service account is Owner or Editor, Google's own API service agent included
        (it had an exception until T0-22; the live projects showed it doesn't need one)."""
        bad = sorted({m for b in c.iam_policy(self.g, name).get("bindings", [])
                      if b["role"] in ("roles/owner", "roles/editor") for m in b.get("members", [])
                      if m.startswith("serviceAccount:")})
        self.add(name, "no broad roles for service accounts", not bad, "Owner or Editor: " + ", ".join(bad))

    def allowed_roles(self, name, number, *others):
        """§2c least privilege, as an allowlist: you as Owner, the kill switch, and the agents Google
        creates for the enabled services (IAM's service agents page). A task that adds an account adds it."""
        you = [a["account"] for a in self.g.read(["auth", "list", "--filter=status:ACTIVE"])]
        ok = {("roles/owner", f"user:{a}", None) for a in you}
        ok.add((self.cfg["kill_switch"]["role"], c.kill_member(self.cfg), None))
        for roles in others:
            ok |= {(role, m.format(number=number), None) for role, members in roles.items() for m in members}
        ours = c.our_access(name, self.cfg["projects"][name])["project"] if name in self.cfg["projects"] else set()
        ours = ours | {(c.custom_role(name, i), r["member"].format(number=number), None)
                       for i, r in self.cfg["projects"].get(name, {}).get("custom_roles", {}).items()}
        bad = c.differences(c.bindings(c.iam_policy(self.g, name)), ok | ours, ours, extra="")
        self.add(name, "only allowed roles", not bad, "; ".join(bad))

    def service_account(self, name, sa):
        """It exists, works, has no key, and nobody was given access to it. Only the project's Owner and
        Google's Cloud Build agent can act as it, through their roles on the project."""
        email, bad = c.account_email(name, sa), []
        found = [a for a in self.g.read(["iam", "service-accounts", "list", f"--project={name}"]) if a["email"] == email]
        if not found:
            self.add(name, f"service account {sa}", False, "not found")
            return
        if found[0].get("disabled"):
            bad.append("is disabled")
        if self.g.read(["iam", "service-accounts", "keys", "list", f"--iam-account={email}", "--managed-by=user",
                        f"--project={name}"]):
            bad.append("has a key, which could leave Google Cloud")
        bad += c.differences(c.bindings(self.g.read(
            ["iam", "service-accounts", "get-iam-policy", email, f"--project={name}"])), set(), set())
        self.add(name, f"service account {sa}", not bad, "; ".join(bad))

    def custom_role(self, name, role_id, r):
        bad = c.live_role_problems(self.g, name, role_id, r["permissions"])
        self.add(name, f"custom role {role_id}", not bad, "; ".join(bad))

    def known_buckets(self, name, spec):
        have = {b["name"] for b in self.g.read(["storage", "buckets", "list", f"--project={name}", "--raw"])}
        extra = sorted(have - set(spec["buckets"]) - set(spec.get("archive_buckets", {})))
        self.add(name, "only known buckets", not extra, "not in config.json: " + ", ".join(extra))

    def bucket_access(self, name, bucket):
        """The defaults Cloud Storage grants on a new bucket with uniform access (its "IAM roles" page), and exactly
        what config.json gives our own service accounts."""
        policy = self.g.read(["storage", "buckets", "get-iam-policy", f"gs://{bucket}"])
        ok = {(f"roles/storage.legacy{what}{level}", f"{who}:{name}", None) for what in ("Bucket", "Object")
              for who, level in (("projectOwner", "Owner"), ("projectEditor", "Owner"), ("projectViewer", "Reader"))}
        ours = c.our_access(name, self.cfg["projects"][name]).get(bucket, set())
        return c.differences(c.bindings(policy), ok | ours, ours)

    def budget(self, name, number, spec):
        b = c.only_budget(self.budgets, budget_name(name))
        if b is None:
            self.add(name, "alert budget", False, f"there isn't exactly one named '{budget_name(name)}'")
            return
        f, bad = b.get("budgetFilter", {}), []
        if c.budget_usd(b) != spec["alert_budget_usd"]:
            bad.append(f"amount isn't ${spec['alert_budget_usd']}")
        if f.get("projects") not in ([f"projects/{number}"], [f"projects/{name}"]):
            bad.append("doesn't cover exactly this project")
        if any(f.get(x) for x in ("services", "labels", "subaccounts", "resourceAncestors")):
            bad.append("has an extra filter")
        if f.get("creditTypesTreatment") != "EXCLUDE_ALL_CREDITS":
            bad.append("counts credits, so it never alerts during the trial")
        if not c.budget_is_cumulative(b):
            bad.append("starts again each period")
        elif c.late_start(b, self.cfg):
            bad.append(c.late_start(b, self.cfg))
        got = sorted(r.get("thresholdPercent") for r in b.get("thresholdRules", [])
                     if r.get("spendBasis", "CURRENT_SPEND") == "CURRENT_SPEND")
        if got != self.cfg["budget_thresholds"]:
            bad.append(f"alerts at {got}, not {self.cfg['budget_thresholds']}")
        if b.get("notificationsRule", {}).get("disableDefaultIamRecipients"):
            bad.append("emails to the billing administrators are off")
        self.add(name, "alert budget", not bad, "; ".join(bad))

    def quotas(self, name, cap):
        limits = c.cpu_quotas(self.g, name, self.cfg["compute_region"])
        self.add(name, "all-regions vCPU quota exists", "CPUS_ALL_REGIONS" in limits,
                 "without it, each region and machine family adds to the spending rate")
        self.add(name, "regional vCPU quota readable", "CPUS" in limits, "CPUS missing")
        high = c.over_cap(limits, cap)
        self.add(name, f"vCPU quotas at most {cap}", not high, high)

    def bucket(self, name, number, bucket, s):
        b, bad = self.g.read(["storage", "buckets", "describe", f"gs://{bucket}", "--raw"]), []
        if str(b["projectNumber"]) != number:
            bad.append("belongs to another project")
        bad += self.common_bucket(b, self.cfg["compute_region"]) + self.bucket_access(name, bucket)
        if bool(b.get("versioning", {}).get("enabled")) != s["versioning"]:
            bad.append(f"versioning must be {'on' if s['versioning'] else 'off'}")
        if not s.get("retention_days"):
            bad += self.holds(b)
        want = s.get("retention_days", 0) * 86400
        if int(b.get("retentionPolicy", {}).get("retentionPeriod", 0)) != want:
            bad.append(f"retention must be {s['retention_days']} days" if want else "must have no retention policy")
        if s.get("soft_delete") is False and \
                str(b.get("softDeletePolicy", {}).get("retentionDurationSeconds")) != "0":
            bad.append("soft delete must be off")
        rules = b.get("lifecycle", {}).get("rule", [])
        days = s.get("delete_after_days")
        if rules != ([{"action": {"type": "Delete"}, "condition": {"age": days}}] if days else []):
            bad.append(f"lifecycle must delete after {days} days" if days else "must have no lifecycle rules")
        self.add(name, f"bucket {bucket}", not bad, "; ".join(bad))

    @staticmethod
    def common_bucket(b, region):
        bad, iam = [], b.get("iamConfiguration", {})
        if b.get("location", "").lower() != region:
            bad.append(f"is in {b.get('location')}, not {region}")
        if not iam.get("uniformBucketLevelAccess", {}).get("enabled"):
            bad.append("uniform bucket-level access is off")
        if iam.get("publicAccessPrevention") != "enforced":
            bad.append("public-access prevention isn't enforced")
        if b.get("retentionPolicy", {}).get("isLocked"):
            bad.append("is LOCKED (irreversible): not allowed before P-0.15 and an amendment")
        return bad

    @staticmethod
    def holds(b):
        """Other settings that can block a deletion we owe someone (A-072)."""
        bad = []
        if b.get("objectRetention", {}).get("mode"):
            bad.append("object retention is on")
        if b.get("defaultEventBasedHold"):
            bad.append("new objects get a hold")
        return bad

    def registry(self, name, repo):
        r = self.g.read(["artifacts", "repositories", "describe", repo, f"--project={name}",
                         f"--location={self.cfg['compute_region']}"])
        bad = []
        if r.get("format") != "DOCKER":
            bad.append("isn't a Docker repository")
        if not r.get("dockerConfig", {}).get("immutableTags"):
            bad.append("tags aren't immutable")
        if r.get("cleanupPolicies"):
            bad.append("has a clean-up policy, which could delete an image the ledger cites")
        policy = self.g.read(["artifacts", "repositories", "get-iam-policy", repo, f"--project={name}",
                              f"--location={self.cfg['compute_region']}"])
        ours = c.our_access(name, self.cfg["projects"][name])["registry"]
        bad += c.differences(c.bindings(policy), ours, ours)
        self.add(name, "image registry", not bad, "; ".join(bad))

    def archive(self, name, number, spec):
        """T0-01 creates these buckets; until then they are 'not checked', never a pass (§2d)."""
        have = {b["name"] for b in self.g.read(["storage", "buckets", "list", f"--project={name}", "--raw"])}
        for bucket, s in spec["archive_buckets"].items():
            if bucket in have:
                self.section(name, f"bucket {bucket}", self.archive_bucket, name, number, bucket, s,
                             spec["archive_region"])
            else:
                self.unchecked.append((name, f"bucket {bucket}", "T0-01 hasn't created it"))

    def archive_bucket(self, name, number, bucket, s, region):
        b = self.g.read(["storage", "buckets", "describe", f"gs://{bucket}", "--raw"])
        bad = self.common_bucket(b, region) + self.bucket_access(name, bucket)
        if str(b["projectNumber"]) != number:
            bad.append("belongs to another project")
        if b.get("storageClass") != "ARCHIVE":
            bad.append("default storage class isn't ARCHIVE")
        if b.get("lifecycle", {}).get("rule"):
            bad.append("must have no lifecycle rules")
        days = s["soft_delete_days"]
        if str(b.get("softDeletePolicy", {}).get("retentionDurationSeconds")) != str(days * 86400):
            bad.append(f"soft delete must be {f'{days} days' if days else 'off'}")
        if s["restricted"]:                      # a deleted partner copy must really be gone (A-072)
            bad += self.holds(b)
            if b.get("versioning", {}).get("enabled"):
                bad.append("versioning must be off")
            if b.get("retentionPolicy"):
                bad.append("must have no retention policy")
        self.add(name, f"bucket {bucket}", not bad, "; ".join(bad))


def main():
    ap = argparse.ArgumentParser(description="Check the live settings against plan §2c. Read-only.")
    ap.add_argument("--billing-account")
    account = c.billing_account(ap.parse_args().billing_account)
    chk = Checker(c.Gcloud(), c.load_config(), account)
    ok = chk.all()
    for passed, where, what, detail in chk.results:
        line = f"{'PASS' if passed else 'FAIL'}  {where}: {what}" + ("" if passed or not detail else f" ({detail})")
        print(line.replace(account, "<billing-account>"))
    for where, what, why in chk.unchecked:
        print(f"NOT CHECKED  {where}: {what} ({why})")
    failed = sum(not r[0] for r in chk.results)
    print(f"\n{len(chk.results) - failed} passed, {failed} failed, {len(chk.unchecked)} not checked")
    sys.exit(1 if not ok else 2 if chk.unchecked else 0)


if __name__ == "__main__":
    main()
