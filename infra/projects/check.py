"""Check that the live Google Cloud settings match plan §2c (T0-07). Read-only; THE OWNER runs it.

    python3 infra/projects/check.py --billing-account XXXXXX-XXXXXX-XXXXXX

Exit code 0 only if every check passes; 1 if any fails; 2 if none fails but something couldn't be
checked yet, because T0-01 hasn't created it or the coordinator isn't deployed. A setting that can't be read is a FAIL, never a pass.
"""
import argparse
import json
import re
import sys
from urllib.parse import urlsplit

import common as c
from apply import budget_name


class Checker:
    def __init__(self, g, cfg, account):
        self.g, self.cfg, self.account, self.results = g, cfg, account, []
        self.unchecked, self.holders = [], set()
        self.read, self.ids = set(), {}         # every resource whose own policy was read, and the accounts' numbers

    def add(self, where, what, ok, detail=""):
        self.results.append((bool(ok), where, what, str(detail)))

    def held(self, where, policy, resource):
        """Every role in a policy that was read, for the list at the end. `resource` is Google's full name without the //
        (https://docs.cloud.google.com/asset-inventory/docs/asset-names)."""
        self.read.add(resource)
        rows = c.bindings(policy)
        self.holders |= {(where, *row) for row in rows}
        return rows

    def listed(self, args):
        """A list that must have been read in full: an empty answer, or a region that didn't answer, isn't an empty list."""
        found = json.loads(self.g.run([*args, "--format=json"]))
        if type(found) is not list or re.search(r"unreachable|not respond|partial|could not|failed", self.g.said, re.I):
            raise ValueError(f"the list isn't complete: {self.g.said.strip()[:200]}")
        return found

    def section(self, where, what, fn, *args):
        """Run one group of checks; an unreadable or unexpected answer is a failure."""
        try:
            return fn(*args)
        except (c.GcloudError, KeyError, TypeError, ValueError, AttributeError) as e:
            self.add(where, what, False, f"couldn't be checked: {type(e).__name__}: {e}")

    def all(self):
        self.budgets = []
        self.section("account", "exactly one login", self.one_login)
        self.section("account", "budgets readable", self.read_budgets)
        self.section("billing account", "only known members", self.billing_members)
        self.section("kill switch", "works as decision #22 describes", self.kill_switch)
        self.section("account", "kill switch covers every linked project", self.coverage)
        self.section(self.cfg["kill_switch"]["project"], "kill switch's project", self.host)
        for name, spec in self.cfg["projects"].items():
            self.section(name, "project", self.project, name, spec)
        for name in (self.cfg["kill_switch"]["project"], *self.cfg["projects"]):        # last: it needs to know what was read
            self.section(name, "no right anywhere else", self.elsewhere, name)
        return all(r[0] for r in self.results)

    def elsewhere(self, name):
        """Google's search covers the policies of every kind of resource that it knows, so it finds a right on something that no check
        above reads. Those that were read are judged there, from the resource itself, because the search can be behind."""
        found = self.listed(["asset", "search-all-iam-policies", f"--scope=projects/{name}", f"--billing-project={self.cfg['asset_search_project']}"])
        rows = [(self.full_name(x["resource"]), x["policy"]) for x in found]
        if f"cloudresourcemanager.googleapis.com/projects/{name}" not in {r for r, _ in rows}:
            raise ValueError("the search didn't even find the project's own policy, so its answer isn't complete")
        bad = sorted(f"{r}: {role}: {m}" for r, policy in rows if r not in self.read for role, m, _ in c.bindings(policy))
        self.add(name, "no right anywhere else", not bad, "; ".join(bad))

    def full_name(self, resource):
        """Google's search may give a project by its number, and an account by its own."""
        numbers = {str(p["projectNumber"]): p["projectId"] for p in (
            c.find_project(self.g, n) for n in (self.cfg["kill_switch"]["project"], *self.cfg["projects"])) if p}
        name = re.sub(r"/projects/(\d+)(?=/|$)", lambda m: f"/projects/{numbers.get(m[1], m[1])}", resource.removeprefix("//"))
        return re.sub(r"(?<=/serviceAccounts/)\d+$", lambda m: self.ids.get(m[0], m[0]), name)

    def one_login(self):
        """`only allowed roles` accepts the active login as Owner, so a second one would be accepted too."""
        you = [a["account"] for a in self.listed(["auth", "list", "--filter=status:ACTIVE"])]
        self.add("account", "exactly one login", len(you) == 1, "active: " + (", ".join(sorted(you)) or "none"))

    def billing_members(self):
        """Whoever administers the billing account can link a project again after a stop. And without its role here the kill
        switch can't list the projects, so it would stop nothing."""
        k = self.cfg["kill_switch"]
        you = {("roles/billing.admin", f"user:{a['account']}", None) for a in self.listed(["auth", "list", "--filter=status:ACTIVE"])}
        needed = {(role, m, None) for role, members in k["billing_account_roles"].items() for m in members}
        bad = c.differences(self.held("billing account", self.g.read(["billing", "accounts", "get-iam-policy", self.account]),
                                      f"cloudbilling.googleapis.com/billingAccounts/{self.account}"), you | needed, needed)
        self.add("billing account", "only known members", not bad, "; ".join(bad))

    def host(self):
        """The kill switch's project: whoever can act as its account, or change its code, its topic or its function, can switch it off."""
        k = self.cfg["kill_switch"]
        host, number = k["project"], str(c.find_project(self.g, k["project"])["projectNumber"])
        ours = {c.account_email(host, sa) for sa in k["accounts"]}
        self.section(host, "only known services", self.host_runs, host)
        self.section(host, "only known service accounts", self.known_accounts, host, ours,
                     {f"{number}-compute@developer.gserviceaccount.com": "Compute Engine", f"{host}@appspot.gserviceaccount.com": "App Engine"})
        for sa in k["accounts"]:
            self.section(host, f"service account {sa}", self.service_account, host, sa, set())
        self.section(host, "no HMAC keys", self.hmac_keys, host)
        self.section(host, "buckets", self.host_buckets, host)
        self.section(host, "topics", self.host_topics, host)
        self.section(host, "messages get to the function", self.host_delivery, host)
        self.section(host, "function", self.host_function, host)
        self.section(host, "image registries", self.host_registries, host)
        self.section(host, "alert after a day without a message", self.alert, host, "alert after a day without a message", c.switch_alert(self.cfg))
        self.section(host, "a message in the last day", self.recent, host, "a message in the last day", c.switch_calls(self.cfg), "1d")

    def alert(self, name, what, want):
        """The alert exists, is on, says exactly this, and sends an email to you."""
        found = [p for p in self.listed(["monitoring", "policies", "list", f"--project={name}"]) if p.get("displayName") == want["displayName"]]
        if len(found) != 1:
            self.add(name, what, False, f"there isn't exactly one named '{want['displayName']}'")
            return
        p, bad = found[0], []
        if p.get("enabled") is not True:
            bad.append("is off")
        condition, = want["conditions"]
        have = [x.get("conditionThreshold", {}) for x in p.get("conditions", [])]
        if len(have) != 1 or any(have[0].get(k) != v for k, v in condition["conditionThreshold"].items()) or \
                set(have[0]) - set(condition["conditionThreshold"]) - {"trigger"} or have[0].get("trigger", {}) not in ({}, {"count": 1}):
            bad.append("doesn't watch for what config.json and common.py say")
        you = [a["account"] for a in self.listed(["auth", "list", "--filter=status:ACTIVE"])]
        if not any(c.email_channels(self.g, name, a) & set(p.get("notificationChannels", [])) for a in you):
            bad.append("sends no email to you")
        self.add(name, what, not bad, "; ".join(bad))

    def recent(self, name, what, log_filter, age):
        """One such entry in the log. This also shows that the filter finds what it should."""
        found = self.listed(["logging", "read", log_filter, f"--freshness={age}", "--limit=1", f"--project={name}"])
        self.add(name, what, found, f"none in the last {age}")

    def host_runs(self, host):
        """Whatever runs here could run as the kill switch's account. The services limit what can run at all; then no VM and no
        Cloud Run job. The function's own service is checked with the function."""
        k = self.cfg["kill_switch"]
        on = {s["config"]["name"] for s in self.listed(["services", "list", "--enabled", f"--project={host}"])}
        missing = set(k["needed_services"]) - on
        self.add(host, "services enabled", not missing, "the kill switch can't work without: " + ", ".join(sorted(missing)))
        extra = self.unknown_services(on, {*k["needed_services"], *k["other_services"]})
        spare = [s for s in extra if s in k["can_be_turned_off"]]
        rest = [s for s in extra if s not in spare]
        self.add(host, "only known services", not extra, "; ".join([*["not in config.json: " + ", ".join(rest)] * bool(rest),
                                                                    *["you can turn off (README): " + ", ".join(spare)] * bool(spare)]))
        found = [f"VM {v['name']}" for v in self.listed(["compute", "instances", "list", f"--project={host}"])] if "compute.googleapis.com" in on else []
        found += [f"Cloud Run job {j['metadata']['name']}" for j in self.listed(["run", "jobs", "list", f"--project={host}"])]
        self.add(host, "nothing else runs", not found, ", ".join(sorted(found)))

    def unknown_services(self, on, known):
        """The enabled services that aren't known, on by default, or brought along by a known one."""
        along = {s for svc in known for s in self.cfg.get("services_enabled_with", {}).get(svc, [])}
        return sorted(on - known - set(self.cfg["default_services"]) - along)

    def host_buckets(self, host):
        """The function's code lies in one of them. Google names them, so only their rights are checked."""
        bad = []
        for b in self.listed(["storage", "buckets", "list", f"--project={host}", "--raw"]):
            wrong = self.bucket_access(host, b["name"], set())
            if not b.get("iamConfiguration", {}).get("uniformBucketLevelAccess", {}).get("enabled"):
                wrong.append("uniform bucket-level access is off, so each file could have rights of its own")
            bad += [f"{b['name']}: {w}" for w in wrong]
        self.add(host, "buckets", not bad, "; ".join(bad))

    def host_topics(self, host):
        """Only Cloud Billing may publish, and nobody has a right on a subscription: whoever takes a message from it hides it."""
        k, bad = self.cfg["kill_switch"], []
        for kind in ("topics", "subscriptions"):
            names = [x["name"].rsplit("/", 1)[-1] for x in self.listed(["pubsub", kind, "list", f"--project={host}"])]
            if kind == "topics" and k["topic"] not in names:
                bad.append(f"{k['topic']} not found")
            for x in names:
                needed = {(r, m, None) for r, members in k["topic_roles"].items() for m in members} if (kind, x) == ("topics", k["topic"]) else set()
                policy = self.g.read(["pubsub", kind, "get-iam-policy", x, f"--project={host}"])
                bad += [f"{x}: {w}" for w in c.differences(self.held(f"{host} {kind[:-1]} {x}", policy, f"pubsub.googleapis.com/projects/{host}/{kind}/{x}"), needed, needed)]
        self.add(host, "topics", not bad, "; ".join(bad))

    def host_delivery(self, host):
        """The function's description names its topic, but what brings it the messages is a subscription (T0-33 c). Fields:
        https://docs.cloud.google.com/pubsub/docs/reference/rest/v1/projects.subscriptions"""
        k, bad = self.cfg["kill_switch"], []
        topic, url = f"projects/{host}/topics/{k['topic']}", self.function(host)["uri"]
        for t in self.listed(["pubsub", "topics", "list", f"--project={host}"]):
            if t["name"] == topic and t.get("messageTransforms"):
                bad.append("the topic changes its messages (messageTransforms)")
        why = {s["name"].rsplit("/", 1)[-1]: self.undelivered(s, url) for s in self.listed(["pubsub", "subscriptions", "list", f"--project={host}"])
               if s.get("topic") == topic}
        if all(why.values()):                               # also if there is none
            bad.append("no subscription brings the messages to the function: " + ("; ".join(f"{n} {', '.join(w)}" for n, w in sorted(why.items())) or "none"))
        self.add(host, "messages get to the function", not bad, "; ".join(bad))

    def undelivered(self, s, url):
        """Why this subscription may not bring every message to that service, in the form that the function reads."""
        push = s.get("pushConfig") or {}
        to = urlsplit(push.get("pushEndpoint", ""))
        return [text for wrong, text in (
            (s.get("state") != "ACTIVE" or s.get("detached"), "isn't active"),
            (s.get("filter"), "has a filter"),
            (s.get("messageTransforms"), "changes its messages"),
            ("expirationPolicy" not in s or s["expirationPolicy"].get("ttl"), "can expire"),
            ((to.scheme, to.netloc) != ("https", urlsplit(url).netloc), "doesn't push to the function's service"),
            (push.get("noWrapper"), "pushes without the wrapper that the function reads"),
            ((push.get("oidcToken") or {}).get("serviceAccountEmail") != self.cfg["kill_switch"]["service_account"], "doesn't push as sa-billing-stop"))
            if wrong]

    def function(self, host):
        k = self.cfg["kill_switch"]
        return self.g.read(["functions", "describe", k["function"], f"--region={k['function_region']}", f"--project={host}"])["serviceConfig"]

    def host_function(self, host):
        """The function and the Cloud Run service under it have policies of their own. Another service could run as the same account."""
        k, bad = self.cfg["kill_switch"], []
        where = [f"--region={k['function_region']}", f"--project={host}"]
        service = self.function(host)["service"].rsplit("/", 1)[-1]
        have = sorted(s["metadata"]["name"] for s in self.listed(["run", "services", "list", f"--project={host}"]))
        if have != [service]:
            bad.append(f"must have exactly the Cloud Run service {service}, but has: " + ", ".join(have))
        may = {("roles/run.invoker", c.kill_member(self.cfg), None)}
        for what, ok, command in (("function", set(), ["functions", "get-iam-policy", k["function"]]),
                                  ("Cloud Run service", may, ["run", "services", "get-iam-policy", service])):
            policy = self.g.read([*command, *where])
            full = f"projects/{host}/locations/{k['function_region']}/"
            full = f"run.googleapis.com/{full}services/{service}" if what != "function" else f"cloudfunctions.googleapis.com/{full}functions/{k['function']}"
            bad += [f"{what}: {w}" for w in c.differences(self.held(f"{host} {what}", policy, full), ok, set())]
        # `policy` is the service's now. Without this role there or on the project, every message is refused.
        if not any(c.has_binding(p, "roles/run.invoker", c.kill_member(self.cfg)) for p in (policy, c.iam_policy(self.g, host))):
            bad.append("sa-billing-stop may not call the service, so no message can start it")
        self.add(host, "function", not bad, "; ".join(bad))

    def host_registries(self, host):
        """The function's image lies in one that Google makes."""
        bad = []
        for r in self.registries(host):
            _, _, _, location, _, repo = r.split("/")
            policy = self.g.read(["artifacts", "repositories", "get-iam-policy", repo, f"--project={host}", f"--location={location}"])
            bad += [f"{location}/{repo}: {w}" for w in c.differences(self.held(f"{host} registry {repo}", policy, f"artifactregistry.googleapis.com/{r}"), set(), set())]
        self.add(host, "image registries", not bad, "; ".join(bad))

    def registries(self, name):
        """The full names of all registries, in every location. Without the service there are none."""
        on = {s["config"]["name"] for s in self.listed(["services", "list", "--enabled", f"--project={name}"])}
        if "artifactregistry.googleapis.com" not in on:
            return []
        return sorted(r["name"] for r in self.listed(["artifacts", "repositories", "list", f"--project={name}", "--location=all"]))

    def known_registries(self, name, spec):
        want = [f"projects/{name}/locations/{self.cfg['compute_region']}/repositories/{spec['registry']}"] if spec.get("registry") else []
        extra = sorted(set(self.registries(name)) - set(want))
        self.add(name, "only known registries", not extra, "not in config.json: " + ", ".join(extra))

    def no_parent(self, name):
        """A role on a folder or an organization holds in the project too, and no policy of the project shows it."""
        parent = c.find_project(self.g, name).get("parent")
        self.add(name, "nothing above it", not parent, f"has the parent {parent}")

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
            self.section(p, "nothing above it", self.no_parent, p)
        host = self.cfg["kill_switch"]["project"]
        # It unlinks its own project last. Whatever is linked again while that one isn't can spend, and nothing stops it.
        self.add(host, "linked to this billing account", host in linked, "not linked, so the kill switch is off. Link it before any other project")
        self.section(host, "only allowed roles", self.host_roles)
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
            self.section(name, "jobs network", self.network, name)
            self.section(name, "no external addresses", self.addresses, name)
            self.section(name, "VMs run only as runners", self.vm_accounts, name, spec)
            self.section(name, "Firestore", self.database, name)
            self.section(name, "Batch's log view", self.log_views, name)
            self.section(name, "who makes a token is logged", self.token_log, name)
            self.section(name, "coordinator and its timer", self.coordinator, name, spec)
        for bucket, s in spec["buckets"].items():
            self.section(name, bucket, self.bucket, name, number, bucket, s)
        self.section(name, "only known registries", self.known_registries, name, spec)
        if spec.get("registry"):
            self.section(name, "image registry", self.registry, name, spec["registry"])
        if "iam.googleapis.com" in spec["services"]:
            self.section(name, "only known service accounts", self.known_accounts, name, {c.account_email(name, sa) for sa in c.accounts_of(spec)},
                         {f"{number}-compute@developer.gserviceaccount.com": "Compute Engine"})
        self.section(name, "no HMAC keys", self.hmac_keys, name)
        for sa in c.accounts_of(spec):
            self.section(name, f"service account {sa}", self.service_account, name, sa, c.our_access(self.cfg, name)[c.account_email(name, sa)])
        for role_id in c.our_roles(self.cfg, name):
            self.section(name, f"custom role {role_id}", self.custom_role, name, role_id, {"permissions": self.cfg["roles"][role_id]})
        for role_id, r in spec.get("custom_roles", {}).items():
            self.section(name, f"custom role {role_id}", self.custom_role, name, role_id, r)
        if spec.get("archive_region"):
            self.section(name, "archive buckets", self.archive, name, number, spec)

    def services(self, name, spec):
        have = c.enabled_services(self.g, name)
        missing = set(spec["services"]) - have
        self.add(name, "services enabled", not missing, "missing: " + ", ".join(sorted(missing)))
        extra = self.unknown_services(have, set(spec["services"]))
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
        you = [a["account"] for a in self.listed(["auth", "list", "--filter=status:ACTIVE"])]
        ok = {("roles/owner", f"user:{a}", None) for a in you}
        ok.add((self.cfg["kill_switch"]["role"], c.kill_member(self.cfg), None))
        for roles in others:
            ok |= {(role, m.format(number=number), None) for role, members in roles.items() for m in members}
        ours = c.our_access(self.cfg, name)["project"] if name in self.cfg["projects"] else set()
        ours = ours | {(c.custom_role(name, i), r["member"].format(number=number), None)
                       for i, r in self.cfg["projects"].get(name, {}).get("custom_roles", {}).items()}
        bad = c.differences(self.held(name, c.iam_policy(self.g, name), f"cloudresourcemanager.googleapis.com/projects/{name}"), ok | ours, ours, extra="")
        self.add(name, "only allowed roles", not bad, "; ".join(bad))

    def service_account(self, name, sa, ours):
        """It exists, works, has no key, and nobody was given access to it, except the coordinator to its project's
        runners. The project's Owner and Google's own agents can act as it, through their roles on the project."""
        email, bad = c.account_email(name, sa), []
        found = [a for a in self.listed(["iam", "service-accounts", "list", f"--project={name}"]) if a["email"] == email]
        if not found:
            self.add(name, f"service account {sa}", False, "not found")
            return
        if found[0].get("disabled"):
            bad.append("is disabled")
        bad += self.keys_and_users(name, email, ours)
        self.add(name, f"service account {sa}", not bad, "; ".join(bad))

    def keys_and_users(self, name, email, ours):
        """What is wrong with who can act as this account: a key, or somebody it wasn't given to."""
        bad = []
        if self.listed(["iam", "service-accounts", "keys", "list", f"--iam-account={email}", "--managed-by=user",
                        f"--project={name}"]):
            bad.append("has a key, which could leave Google Cloud")
        return bad + c.differences(self.held(email, self.g.read(
            ["iam", "service-accounts", "get-iam-policy", email, f"--project={name}"]),
            f"iam.googleapis.com/projects/{name}/serviceAccounts/{email}"), ours, ours)

    def hmac_keys(self, name):
        """The other kind of key: it opens Cloud Storage with its account's rights, and isn't among the account's normal keys."""
        found = [f"{k.get('accessId')} of {k.get('serviceAccountEmail')}" for k in self.listed(["storage", "hmac", "list", f"--project={name}"])]
        self.add(name, "no HMAC keys", not found, ", ".join(sorted(found)))

    def known_accounts(self, name, ours, defaults):
        """An account that nobody listed could be given a role elsewhere. The default accounts may exist: Google makes them,
        and they have no role here. But nobody may have a key for one or act as it."""
        accounts = self.listed(["iam", "service-accounts", "list", f"--project={name}"])
        have = {a["email"] for a in accounts}
        self.ids |= {str(a["uniqueId"]): a["email"] for a in accounts if "uniqueId" in a}
        extra = sorted(have - ours - set(defaults))
        self.add(name, "only known service accounts", not extra, "not in config.json: " + ", ".join(extra))
        for email, label in defaults.items():
            bad = self.keys_and_users(name, email, set()) if email in have else []
            self.add(name, f"default {label} account", not bad, "; ".join(bad))

    def vm_accounts(self, name, spec):
        """A VM acts as its account, and whoever gets into the VM does too."""
        runners = {c.account_email(name, sa) for sa in c.accounts_of(spec) if sa.startswith("sa-runner-")}
        bad = [f"{v['name']} runs as {a['email']}" for v in self.listed(["compute", "instances", "list", f"--project={name}"])
               for a in v.get("serviceAccounts", []) if a["email"] not in runners]
        self.add(name, "VMs run only as runners", not bad, "; ".join(sorted(bad)))

    def network(self, name):
        """Plan 2c: no external addresses, Private Google Access, nothing comes in. Without a rule of its own, a VPC network lets
        nothing in, so any rule or policy fails here, whatever it says."""
        n, project, bad = self.cfg["jobs_network"], f"--project={name}", []
        region = self.cfg["compute_region"]
        nets = {x["name"]: x for x in self.listed(["compute", "networks", "list", project])}
        extra = sorted(set(nets) - {n["name"], "default"})
        self.add(name, "only known networks", not extra, "not in config.json: " + ", ".join(extra))
        net = nets.get(n["name"])
        if net is None:
            self.add(name, "jobs network", False, f"{n['name']} not found")
            return
        if net.get("autoCreateSubnetworks") is not False:
            bad.append("makes subnets by itself")
        if net.get("peerings"):
            bad.append("is connected to another network")

        def on_it(x):
            return x["network"].endswith(f"/networks/{n['name']}")
        subnets = [s for s in self.listed(["compute", "networks", "subnets", "list", project]) if on_it(s)]
        if [s["name"] for s in subnets] != [n["subnet"]]:
            bad.append(f"must have exactly the subnet {n['subnet']}")
        for s in subnets:
            for wrong, what in ((not s["region"].endswith(f"/regions/{region}"), f"isn't in {region}"),
                                (s.get("ipCidrRange") != n["range"], f"has the range {s.get('ipCidrRange')}, not {n['range']}"),
                                (s.get("privateIpGoogleAccess") is not True, "has no Private Google Access, so a job couldn't reach Google's services"),
                                (s.get("stackType", "IPV4_ONLY") != "IPV4_ONLY", "has IPv6"),
                                (s.get("secondaryIpRanges"), "has a second range"),
                                (s.get("logConfig", {}).get("enable") or s.get("enableFlowLogs"), "writes flow logs, which cost money")):
                if wrong:
                    bad.append(f"{s['name']} {what}")
        rules = sorted(r["name"] for r in self.listed(["compute", "firewall-rules", "list", project]) if on_it(r))
        if rules:
            bad.append("has firewall rules: " + ", ".join(rules))
        for scope in ("--global", f"--regions={region}"):
            if policies := self.listed(["compute", "network-firewall-policies", "list", project, scope]):
                bad.append("the project has firewall policies: " + ", ".join(sorted(p["name"] for p in policies)))
        self.add(name, "jobs network", not bad, "; ".join(bad))

    def addresses(self, name):
        """Neither a reserved external address, which also costs money, nor a VM with one of its own (the list of addresses
        has only reserved ones), nor a router, which Cloud NAT needs."""
        found = [f"address {a['name']}" for a in self.listed(["compute", "addresses", "list", f"--project={name}"])
                 if a.get("addressType", "EXTERNAL") != "INTERNAL"]
        found += [f"VM {v['name']}" for v in self.listed(["compute", "instances", "list", f"--project={name}"])
                  if any(i.get("accessConfigs") or i.get("ipv6AccessConfigs") for i in v["networkInterfaces"])]
        found += [f"router {r['name']}" for r in self.listed(["compute", "routers", "list", f"--project={name}"])]
        self.add(name, "no external addresses", not found, ", ".join(sorted(found)))

    def database(self, name):
        """Exactly one database, because only one has the free tier."""
        have, bad = self.listed(["firestore", "databases", "list", f"--project={name}"]), []
        if [d["name"].rsplit("/", 1)[-1] for d in have] != ["(default)"]:
            self.add(name, "Firestore", False, "must have exactly the database (default), but has: " + ", ".join(d["name"] for d in have))
            return
        d, = have
        for key, want in (("type", "FIRESTORE_NATIVE"), ("locationId", self.cfg["compute_region"]), ("databaseEdition", "STANDARD"),
                          ("deleteProtectionState", "DELETE_PROTECTION_ENABLED"),
                          ("pointInTimeRecoveryEnablement", "POINT_IN_TIME_RECOVERY_DISABLED")):
            if d.get(key) != want:
                bad.append(f"{key} is {d.get(key)}, not {want}")
        if d.get("freeTier") is not True:
            bad.append("Google doesn't mark it for the free tier")
        self.add(name, "Firestore", not bad, "; ".join(bad))

    def log_views(self, name):
        """The coordinators read logs through one view, which shows Batch's two logs. Nobody has a right on any other view."""
        v, seen, bad = self.cfg["logs"], [], []
        ours = f"projects/{name}/locations/{v['location']}/buckets/{v['bucket']}/views/{v['view']}"
        for bucket in self.listed(["logging", "buckets", "list", f"--project={name}"]):
            _, _, _, location, _, b = bucket["name"].split("/")
            where = [f"--bucket={b}", f"--location={location}", f"--project={name}"]
            for x in self.listed(["logging", "views", "list", *where]):
                view, short = x["name"], x["name"].rsplit("/", 1)[-1]
                want = c.our_access(self.cfg, name)["logs"] if view == ours else set()
                policy = self.g.read(["logging", "views", "get-iam-policy", short, *where])
                bad += [f"{b}/{short}: {w}" for w in c.differences(self.held(f"{name} log view {b}/{short}", policy, f"logging.googleapis.com/{view}"), want, want)]
                if view == ours:
                    seen.append(x)
        if len(seen) != 1:
            bad.append(f"{v['view']} not found")
        elif " ".join(seen[0].get("filter", "").split()) != v["filter"]:
            bad.append(f"{v['view']} shows something else: {seen[0].get('filter')}")
        self.add(name, "Batch's log view", not bad, "; ".join(bad))

    def token_log(self, name):
        """Google logs every token that is made of an account, and no setting of ours turns that off. Only the log's own way into its
        bucket could lose it (README). Batch's logs and the timer's calls take the same way."""
        where, bad = f"projects/{name}/locations/global/buckets/_Default", []
        sinks = [s for s in self.listed(["logging", "sinks", "list", f"--project={name}"]) if s["name"] == "_Default"]
        buckets = [b for b in self.listed(["logging", "buckets", "list", f"--project={name}"]) if b["name"] == where]
        if len(sinks) != 1 or len(buckets) != 1:
            self.add(name, "who makes a token is logged", False, "there isn't exactly one sink and one bucket _Default")
            return
        s, b = sinks[0], buckets[0]
        if s.get("destination") != f"logging.googleapis.com/{where}" or s.get("disabled"):
            bad.append("the sink _Default is off or goes elsewhere")
        left_out = [x for x in re.split(r"\s+AND\s+", s.get("filter", "").strip()) if x and not re.fullmatch(
            r'NOT LOG_ID\("(cloudaudit|externalaudit)\.googleapis\.com/(activity|system_event|access_transparency)"\)', x, re.I)]
        if left_out or s.get("exclusions"):
            bad.append("the sink _Default leaves something out: " + ", ".join([*left_out, *[str(x.get("name")) for x in s.get("exclusions", [])]]))
        if b.get("retentionDays", 0) < 30 or b.get("lifecycleState") != "ACTIVE":
            bad.append(f"_Default is {b.get('lifecycleState')} and keeps its entries for {b.get('retentionDays')} days, not 30")
        self.add(name, "who makes a token is logged", not bad, "; ".join(bad))

    def coordinator(self, name, spec):
        """Only the coordinator's service runs here, as its own account, and only its timer may call it, at one address. The task that
        lets others call it adds them."""
        co, region, project = self.cfg["coordinator"], self.cfg["compute_region"], f"--project={name}"
        services = self.listed(["run", "services", "list", project])
        extra = [f"service {s['metadata']['name']}" for s in services if s["metadata"]["name"] != co["service"]]
        extra += [f"job {j['metadata']['name']}" for j in self.listed(["run", "jobs", "list", project])]
        jobs = self.listed(["scheduler", "jobs", "list", f"--location={region}", project])
        mine = [s for s in services if s["metadata"]["name"] == co["service"]]
        timer = f"projects/{name}/locations/{region}/jobs/{co['timer']}"
        extra += [f"timer {j['name'].rsplit('/', 1)[-1]}" for j in jobs if j["name"] != timer or not mine]
        self.add(name, "nothing else runs on Cloud Run or a timer", not extra, ", ".join(sorted(extra)))
        if not mine:
            self.unchecked.append((name, "coordinator and its timer", f"{co['service']} isn't deployed yet"))
            return
        if len(mine) != 1:
            self.add(name, "coordinator's service", False, "is in more than one region")
            return
        s, bad = mine[0], []
        if s["metadata"].get("labels", {}).get("cloud.googleapis.com/location") != region:
            bad.append(f"isn't in {region}")
        if s["spec"]["template"]["spec"].get("serviceAccountName") != c.account_email(name, c.coordinator_of(spec)):
            bad.append(f"runs as {s['spec']['template']['spec'].get('serviceAccountName')}")
        if str(s["metadata"].get("annotations", {}).get("run.googleapis.com/invoker-iam-disabled", "false")).lower() != "false":
            bad.append("lets everybody call it, whatever the rights say")
        policy = self.g.read(["run", "services", "get-iam-policy", co["service"], f"--region={region}", project])
        ours = c.our_access(self.cfg, name)["service"]
        bad += c.differences(self.held(f"{name} service {co['service']}", policy, f"run.googleapis.com/projects/{name}/locations/{region}/services/{co['service']}"), ours, ours)
        self.add(name, "coordinator's service", not bad, "; ".join(bad))
        self.section(name, "coordinator's timer", self.timer, name, [j for j in jobs if j["name"] == timer], s["status"]["url"])
        self.section(name, "timer's metric", self.timer_metric, name)
        self.section(name, "alert after 15 minutes without the timer", self.alert, name, "alert after 15 minutes without the timer", c.timer_alert())
        self.section(name, "timer called in the last 15 minutes", self.recent, name, "timer called in the last 15 minutes", c.timer_calls(self.cfg, name), "15m")

    def timer(self, name, jobs, url):
        if not jobs:
            self.add(name, "coordinator's timer", False, "not found")
            return
        j, want = jobs[0], c.timer_job(self.cfg, name, url)
        http = j.get("httpTarget", {})
        have = {"name": j["name"], "schedule": j.get("schedule"), "uri": http.get("uri"), "httpMethod": http.get("httpMethod"),
                "account": http.get("oidcToken", {}).get("serviceAccountEmail"), "audience": http.get("oidcToken", {}).get("audience")}
        bad = [f"{k} is {have[k]}, not {v}" for k, v in want.items() if have[k] != v]
        if j.get("state") != "ENABLED":
            bad.append(f"is {j.get('state')}")
        if http.get("body"):
            bad.append("sends an input")
        self.add(name, "coordinator's timer", not bad, "; ".join(bad))

    def timer_metric(self, name):
        found = [m for m in self.listed(["logging", "metrics", "list", f"--project={name}"]) if m["name"] == c.TIMER_METRIC]
        ok = len(found) == 1 and found[0].get("filter") == c.timer_calls(self.cfg, name) and not found[0].get("disabled")
        self.add(name, "timer's metric", ok, f"{c.TIMER_METRIC} isn't there, is off, or counts something else")

    def custom_role(self, name, role_id, r):
        bad = c.live_role_problems(self.g, name, role_id, r["permissions"])
        self.add(name, f"custom role {role_id}", not bad, "; ".join(bad))

    def known_buckets(self, name, spec):
        have = {b["name"] for b in self.listed(["storage", "buckets", "list", f"--project={name}", "--raw"])}
        extra = sorted(have - set(spec["buckets"]) - set(spec.get("archive_buckets", {})))
        self.add(name, "only known buckets", not extra, "not in config.json: " + ", ".join(extra))

    def bucket_access(self, name, bucket, ours):
        """The defaults Cloud Storage grants on a new bucket with uniform access (its "IAM roles" page), and exactly
        what config.json gives our own service accounts. A managed folder has a policy of its own that adds to the
        bucket's (https://docs.cloud.google.com/storage/docs/managed-folders), so there may be none."""
        policy = self.g.read(["storage", "buckets", "get-iam-policy", f"gs://{bucket}"])
        ok = {(f"roles/storage.legacy{what}{level}", f"{who}:{name}", None) for what in ("Bucket", "Object")
              for who, level in (("projectOwner", "Owner"), ("projectEditor", "Owner"), ("projectViewer", "Reader"))}
        folders = sorted(str(f.get("name", f.get("url", f))) for f in self.listed(["storage", "managed-folders", "list", f"gs://{bucket}"]))
        return c.differences(self.held(f"gs://{bucket}", policy, f"storage.googleapis.com/{bucket}"), ok | ours, ours) + \
            ["has managed folders, whose rights add to the bucket's: " + ", ".join(folders)] * bool(folders)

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
        bad += self.common_bucket(b, self.cfg["compute_region"]) + self.bucket_access(name, bucket, c.our_access(self.cfg, name)[bucket])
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
        ours = c.our_access(self.cfg, name)["registry"]
        bad += c.differences(self.held(f"{name} registry {repo}", policy, f"artifactregistry.googleapis.com/{r['name']}"), ours, ours)
        self.add(name, "image registry", not bad, "; ".join(bad))

    def archive(self, name, number, spec):
        """apply.py creates these buckets (T0-45); until then they are 'not checked', never a pass (§2d)."""
        have = {b["name"] for b in self.listed(["storage", "buckets", "list", f"--project={name}", "--raw"])}
        for bucket, s in spec["archive_buckets"].items():
            if bucket in have:
                self.section(name, f"bucket {bucket}", self.archive_bucket, name, number, bucket, s,
                             spec["archive_region"])
            else:
                self.unchecked.append((name, f"bucket {bucket}", "apply.py hasn't created it yet"))

    def archive_bucket(self, name, number, bucket, s, region):
        b = self.g.read(["storage", "buckets", "describe", f"gs://{bucket}", "--raw"])
        bad = self.common_bucket(b, region) + self.bucket_access(name, bucket, set())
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
    print("Who holds each role, as it is live:")
    for where, role, member, condition in sorted(chk.holders, key=str):
        print(f"HOLDS  {where}: {role}: {member}" + (f" if {condition}" if condition else ""))
    print()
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
