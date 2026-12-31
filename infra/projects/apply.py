"""Create the plan §2c projects (T0-07). THE OWNER runs this; agents have no Google Cloud login.

    python3 infra/projects/apply.py --billing-account XXXXXX-XXXXXX-XXXXXX           # shows the commands
    python3 infra/projects/apply.py --billing-account XXXXXX-XXXXXX-XXXXXX --apply   # runs them

- It creates what is missing and stops at the first error. Running it again continues.
- The kill switch's role is granted, and read back, BEFORE billing is linked, so no project can
  spend money the kill switch can't stop.
- Quotas can only be lowered after billing is linked, because Compute Engine can't be enabled without
  it. They come straight after that, before any bucket or registry exists.
- Our own service accounts get exactly the roles in config.json, after every project is there, because some use another
  project's buckets. A new account can take a minute to be known everywhere; if a role is refused because of that, run
  this again.
- It links nothing while the kill switch's own project isn't linked: the kill switch would be off (T0-32).
- The coordinator's timer and its alert come once the service strathe-coordinator is deployed: run this again then.
- Three alerts send an email to the login that runs this. The address is never shown.
- It creates no VM, no external address and no way into the jobs network (T0-31).
- It makes the two archive buckets, empty (T0-45). A bucket's region can't be changed later, so an archive bucket that is
  already there is left as it is, whatever its settings; check.py names what is wrong with it.
- It never deletes anything, never locks a bucket, and never changes an existing budget, retention
  or soft-delete setting: check.py reports those differences for you to decide.
"""
import argparse
import json
import shlex
import sys

import common as c


class Live:
    """Which services of a project can be read now."""

    def __init__(self, services):
        self.services, self.exists = services, bool(services)

    def __call__(self, service):
        return f"{service}.googleapis.com" in self.services


class Applier:
    def __init__(self, g, cfg, account, execute, out=print):
        self.g, self.cfg, self.account, self.execute, self.out = g, cfg, account, execute, out
        self.login = None

    def do(self, *args):
        shown = shlex.join(args).replace(self.account, "<billing-account>").replace(self.login or "\0", "<your login>")
        self.out(("RUN   " if self.execute else "WOULD ") + "gcloud " + shown)
        if self.execute:
            self.g.run(list(args))

    def all(self):
        self.g.run(["quotas", "preferences", "--help"])   # stops here if this gcloud lacks it
        budgets = c.list_budgets(self.g, self.cfg, self.account)
        bad = c.kill_switch_problems(self.g, self.cfg, self.account, budgets)
        host = self.cfg["kill_switch"]["project"]
        if not c.has_binding(c.iam_policy(self.g, host), self.cfg["kill_switch"]["role"], c.kill_member(self.cfg)):
            bad.append(f"{host} doesn't grant it {self.cfg['kill_switch']['role']}")
        linked = c.linked_projects(self.g, self.account)
        if host not in linked:
            bad.append(f"{host} isn't linked to the billing account, so the kill switch is off. First find out why (README: The kill switch has fired)")
        you = [a["account"] for a in self.g.read(["auth", "list", "--filter=status:ACTIVE"])]
        if len(you) != 1:
            bad.append("gcloud needs exactly one active login, which also gets the alerts")
        if bad:
            raise SystemExit("Nothing was changed. The kill switch isn't as the plan describes it:\n- "
                             + "\n- ".join(bad))
        self.login, state = you[0], {}
        for name, spec in self.cfg["projects"].items():
            self.out(f"\n== {name}")
            state[name] = self.project(name, spec, linked, budgets)
        for name, (_, live) in state.items():
            self.out(f"\n== {name}: access")
            self.roles(name, live("iam"))
            self.access(name, live)
        self.out(f"\n== {host}: alert")
        self.alert(host, c.switch_alert(self.cfg))
        for name, (_, live) in state.items():
            if self.cfg["projects"][name]["compute"]:
                self.timer(name, live("run"))
        # Last, because a stop here must leave everything else done.
        for name, (found, live) in state.items():
            for role_id, r in self.cfg["projects"][name].get("custom_roles", {}).items():
                self.swap_role(name, found, role_id, r, live("iam"))

    def project(self, name, spec, linked, budgets):
        found = c.find_project(self.g, name)
        if not found:
            self.do("projects", "create", name, f"--name={name}")
            found = c.find_project(self.g, name) if self.execute else None
            if self.execute and not found:
                raise SystemExit(f"{name} was created but isn't listed yet. Run this again in a minute.")
        exists = bool(found)

        role, member = self.cfg["kill_switch"]["role"], c.kill_member(self.cfg)
        if not (exists and c.has_binding(c.iam_policy(self.g, name), role, member)):
            self.do("projects", "add-iam-policy-binding", name, f"--member={member}", f"--role={role}",
                    "--condition=None")
            if self.execute and not c.has_binding(c.iam_policy(self.g, name), role, member):
                raise SystemExit(f"{name}: the kill switch's role isn't in the policy. Billing was not linked.")
        if name not in linked:
            self.do("billing", "projects", "link", name, f"--billing-account={self.account}")

        have = c.enabled_services(self.g, name) if exists else set()
        missing = sorted(set(spec["services"]) - have)
        if missing:
            self.do("services", "enable", *missing, f"--project={name}")
        # What can be read now. Without --apply, a service that is still off can't be, but the others can, so that a
        # dry run doesn't show an existing bucket or role as missing.
        live = Live(have | set(missing if self.execute else []) if exists else set())

        if spec["compute"]:
            self.quotas(name, spec["cpu_quota"], live("compute"))
            self.default_account(name, found, live("compute"))
            self.network(name, live("compute"))
            self.database(name, live("firestore"))
        self.buckets(name, spec["buckets"], live("storage"))
        self.archive(name, spec, live("storage"))
        if spec.get("registry"):
            self.registry(name, spec["registry"], live("artifactregistry"))
        if spec["compute"]:
            self.log_view(name, live("logging"))
        have = {a["email"] for a in (self.g.read(["iam", "service-accounts", "list", f"--project={name}"])
                                     if live("iam") and c.accounts_of(spec) else [])}
        for sa in c.accounts_of(spec):
            if c.account_email(name, sa) not in have:
                self.do("iam", "service-accounts", "create", sa, f"--project={name}")
        if not any(b.get("displayName") == budget_name(name) for b in budgets):
            self.do(*budget_args(self.cfg, name, spec, self.account))
        return found, live

    def log_view(self, name, live):
        """The view that shows Batch's two logs and nothing else (A-103 h)."""
        v = self.cfg["logs"]
        where = [f"--bucket={v['bucket']}", f"--location={v['location']}", f"--project={name}"]
        have = self.g.read(["logging", "views", "list", *where]) if live else []
        if not any(x["name"].endswith(f"/views/{v['view']}") for x in have):
            self.do("logging", "views", "create", v["view"], *where, f"--log-filter={v['filter']}")

    def timer(self, name, live):
        """The coordinator's timer, its one right and the alert that it is silent (A-103 j), once there is a service to call."""
        co, project, place = self.cfg["coordinator"], f"--project={name}", f"--location={self.cfg['compute_region']}"
        service = c.coordinator_service(self.g, self.cfg, name) if live else None
        self.out(f"\n== {name}: the coordinator's timer")
        if service is None:
            self.out(f"LATER {co['service']} isn't deployed in {name}. Run this again afterwards: it then makes the timer and its alert")
            return
        policy = self.g.read(["run", "services", "get-iam-policy", co["service"], f"--region={self.cfg['compute_region']}", project])
        for role, member, condition in sorted(c.our_access(self.cfg, name)["service"] - c.bindings(policy), key=str):
            self.do("run", "services", "add-iam-policy-binding", co["service"], f"--region={self.cfg['compute_region']}", project,
                    f"--member={member}", f"--role={role}", f"--condition=expression={condition},title=only-the-timers-path")
        want = c.timer_job(self.cfg, name, service["status"]["url"])
        if want["name"] not in {j["name"] for j in self.g.read(["scheduler", "jobs", "list", place, project])}:
            self.do("scheduler", "jobs", "create", "http", co["timer"], place, project, f"--schedule={want['schedule']}", f"--uri={want['uri']}",
                    f"--http-method={want['httpMethod']}", f"--oidc-service-account-email={want['account']}", f"--oidc-token-audience={want['audience']}")
        if c.TIMER_METRIC not in {m["name"] for m in self.g.read(["logging", "metrics", "list", project])}:
            self.do("logging", "metrics", "create", c.TIMER_METRIC, project, "--description=Successful calls of the coordinator's timer",
                    f"--log-filter={c.timer_calls(self.cfg, name)}")
        self.alert(name, c.timer_alert())

    def alert(self, name, policy):
        """An alert that sends an email to you."""
        project = f"--project={name}"
        if policy["displayName"] in {p.get("displayName") for p in self.g.read(["monitoring", "policies", "list", project])}:
            return
        channels = c.email_channels(self.g, name, self.login)
        if not channels:
            self.do("beta", "monitoring", "channels", "create", project, "--type=email", "--display-name=Strathe alerts",
                    f"--channel-labels=email_address={self.login}")
            channels = c.email_channels(self.g, name, self.login) if self.execute else {"THE-NEW-CHANNEL"}
            if not channels:
                raise SystemExit(f"{name}: the email channel was made but isn't listed yet. Run this again in a minute.")
        self.do("monitoring", "policies", "create", project, f"--policy={json.dumps({**policy, 'notificationChannels': sorted(channels)[:1]})}")

    def network(self, name, live):
        """The jobs' own network. A new network lets nothing in (VPC's implied rules), and Private Google Access lets a VM
        without an external address reach Google's services."""
        n, project = self.cfg["jobs_network"], f"--project={name}"
        nets = {x["name"] for x in (self.g.read(["compute", "networks", "list", project]) if live else [])}
        subnets = self.g.read(["compute", "networks", "subnets", "list", project]) if live else []
        if n["name"] not in nets:
            self.do("compute", "networks", "create", n["name"], project, "--subnet-mode=custom")
        if not any(s["name"] == n["subnet"] and s["network"].endswith(f"/networks/{n['name']}") for s in subnets):
            self.do("compute", "networks", "subnets", "create", n["subnet"], project, f"--network={n['name']}",
                    f"--region={self.cfg['compute_region']}", f"--range={n['range']}", "--stack-type=IPV4_ONLY",
                    "--enable-private-ip-google-access")

    def database(self, name, live):
        """Firestore's first database, which has the free tier. No point-in-time recovery, because that has none."""
        have = self.g.read(["firestore", "databases", "list", f"--project={name}"]) if live else []
        if not any(d["name"].endswith("/databases/(default)") for d in have):
            self.do("firestore", "databases", "create", f"--project={name}", "--database=(default)",
                    f"--location={self.cfg['compute_region']}", "--type=firestore-native", "--delete-protection")

    def roles(self, name, live):
        """Our own roles, each read back before anyone gets it."""
        wanted, project = c.our_roles(self.cfg, name), f"--project={name}"
        there = {x["name"] for x in self.g.read(["iam", "roles", "list", project, "--show-deleted"])} if live and wanted else set()
        for role_id in wanted:
            permissions, exists = self.cfg["roles"][role_id], c.custom_role(name, role_id) in there
            if not exists:
                self.do("iam", "roles", "create", role_id, project, f"--title={role_id}",
                        f"--permissions={','.join(permissions)}", "--stage=GA")
            if exists or self.execute:
                bad = c.live_role_problems(self.g, name, role_id, permissions)
                if bad:
                    raise SystemExit(f"{name}: the role {role_id} {'; '.join(bad)}. Nobody was given it.")

    def swap_role(self, name, found, role_id, r, live):
        """Give a Google account our own narrow role in place of a broad one (plan A-098). The broad role goes only
        after the narrow one was read back, so the account is never without what it needs."""
        role, project = c.custom_role(name, role_id), f"--project={name}"
        member = r["member"].format(number=found["projectNumber"] if found else "PROJECT_NUMBER")
        there = live and role in {x["name"] for x in self.g.read(["iam", "roles", "list", project, "--show-deleted"])}
        if not there:
            self.do("iam", "roles", "create", role_id, project, f"--title={role_id}",
                    f"--permissions={','.join(r['permissions'])}", "--stage=GA")
        if there or self.execute:
            bad = c.live_role_problems(self.g, name, role_id, r["permissions"])
            if bad:
                raise SystemExit(f"{name}: the role {role_id} {'; '.join(bad)}. {r['replaces']} was not removed.")
        if not (live and c.has_binding(c.iam_policy(self.g, name), role, member)):
            self.do("projects", "add-iam-policy-binding", name, f"--member={member}", f"--role={role}", "--condition=None")
            if self.execute and not c.has_binding(c.iam_policy(self.g, name), role, member):
                raise SystemExit(f"{name}: {role_id} isn't in the policy. {r['replaces']} was not removed.")
        if not live:
            self.out(f"WOULD remove {r['replaces']} from {member}, if it has it")
        elif c.has_binding(c.iam_policy(self.g, name), r["replaces"], member):
            self.do("projects", "remove-iam-policy-binding", name, f"--member={member}", f"--role={r['replaces']}",
                    "--condition=None")

    def default_account(self, name, found, live):
        """Enabling Compute Engine can give its default account Editor, which could delete results."""
        if not live:
            self.out(f"WOULD remove roles/editor from {name}'s default Compute Engine account, if it has it")
            return
        member = f"serviceAccount:{found['projectNumber']}-compute@developer.gserviceaccount.com"
        if c.has_binding(c.iam_policy(self.g, name), "roles/editor", member):
            self.do("projects", "remove-iam-policy-binding", name, f"--member={member}", "--role=roles/editor",
                    "--condition=None")

    def quotas(self, name, cap, live):
        region = self.cfg["compute_region"]
        if not live:
            self.out(f"WOULD lower every vCPU quota above {cap} (all regions, and in {region}) to {cap}")
            return
        limits = c.cpu_quotas(self.g, name, region)
        limits.setdefault("CPUS_ALL_REGIONS", float("inf"))
        high = sorted(c.over_cap(limits, cap))
        if not high:
            return
        scope = [f"--project={name}", f"--billing-project={name}"]
        infos = self.g.read(["quotas", "info", "list", "--service=compute.googleapis.com", *scope])
        asked = {p["name"].rsplit("/", 1)[-1] for p in self.g.read(["quotas", "preferences", "list", *scope])}
        for metric in high:
            pref = f"strathe-{metric.lower().replace('_', '-')}"
            if pref in asked:
                self.out(f"NOTE  {metric}: already requested as {pref}, not in force yet")
                continue
            dims = [] if metric == "CPUS_ALL_REGIONS" else ["region"]
            ids = [i["quotaId"] for i in infos if i.get("metric") == f"compute.googleapis.com/{metric.lower()}"
                   and i.get("dimensions", []) == dims]
            if len(ids) != 1:
                self.out(f"NOTE  {metric}: no single matching quota ID; lower it in the console (Quotas page)")
                continue
            self.do("quotas", "preferences", "create", "--service=compute.googleapis.com", *scope,
                    f"--quota-id={ids[0]}", f"--preferred-value={cap}", f"--preference-id={pref}",
                    *([f"--dimensions=region={region}"] if dims else []), "--allow-high-percentage-quota-decrease")

    def buckets(self, name, buckets, live):
        if not buckets:
            return
        have = {b["name"]: b for b in
                (self.g.read(["storage", "buckets", "list", f"--project={name}", "--raw"]) if live else [])}
        for bucket, s in buckets.items():
            if bucket not in have:
                args = ["storage", "buckets", "create", f"gs://{bucket}", f"--project={name}",
                        f"--location={self.cfg['compute_region']}", "--default-storage-class=STANDARD",
                        "--uniform-bucket-level-access", "--public-access-prevention"]
                if s.get("retention_days"):
                    args.append(f"--retention-period={s['retention_days'] * 86400}s")
                if s.get("soft_delete") is False:
                    args.append("--soft-delete-duration=0")
                if s.get("delete_after_days"):
                    args.append(f"--lifecycle-file={c.HERE / 'checkpoints_lifecycle.json'}")
                self.do(*args)
            if s["versioning"] and not have.get(bucket, {}).get("versioning", {}).get("enabled"):
                self.do("storage", "buckets", "update", f"gs://{bucket}", "--versioning")

    def archive(self, name, spec, live):
        """The archive's buckets (plan §2d), in the archive's own region. Only those that aren't there: nothing is ever changed on
        one that is. Soft delete is always stated, because Google's default is 7 days.
        https://docs.cloud.google.com/sdk/gcloud/reference/storage/buckets/create"""
        wanted = spec.get("archive_buckets", {})
        have = {b["name"] for b in (self.g.read(["storage", "buckets", "list", f"--project={name}", "--raw"]) if live and wanted else [])}
        for bucket, s in wanted.items():
            if bucket not in have:
                days = s["soft_delete_days"]
                self.do("storage", "buckets", "create", f"gs://{bucket}", f"--project={name}", f"--location={spec['archive_region']}",
                        "--default-storage-class=ARCHIVE", "--uniform-bucket-level-access", "--public-access-prevention",
                        f"--soft-delete-duration={f'{days}d' if days else 0}")

    def registry(self, name, repo, live):
        where = [f"--project={name}", f"--location={self.cfg['compute_region']}"]
        have = self.g.read(["artifacts", "repositories", "list", *where]) if live else []
        if not any(r["name"].endswith(f"/repositories/{repo}") for r in have):
            self.do("artifacts", "repositories", "create", repo, *where, "--repository-format=docker",
                    "--immutable-tags")

    def access(self, name, live):
        """The roles that our own service accounts lack. A role that shouldn't be there is check.py's to report."""
        want = c.our_access(self.cfg, name)
        if not any(want.values()):
            return
        repo, project = self.cfg["projects"][name].get("registry"), f"--project={name}"
        place = f"--location={self.cfg['compute_region']}"
        accounts = {a["email"] for a in (self.g.read(["iam", "service-accounts", "list", project]) if live("iam") else [])}
        # Without --apply, a bucket or registry that is still to be made can't be read.
        buckets = {b["name"] for b in self.g.read(["storage", "buckets", "list", project, "--raw"])} if live("storage") else set()
        repos = self.g.read(["artifacts", "repositories", "list", project, place]) if live("artifactregistry") and repo else []
        for where, wanted in want.items():
            if not wanted or where == "service":        # the service's right comes with the timer
                continue
            if where == "logs":
                v = self.cfg["logs"]
                target = ["logging", "views", "add-iam-policy-binding", v["view"], f"--bucket={v['bucket']}", f"--location={v['location']}", project]
                there = live("logging") and any(x["name"].endswith(f"/views/{v['view']}") for x in self.g.read(["logging", "views", "list", *target[4:]]))
            elif where == "project":
                target, there = ["projects", "add-iam-policy-binding", name], live.exists
            elif where == "registry":
                target, there = ["artifacts", "repositories", "add-iam-policy-binding", repo, project, place], bool(repos)
            elif "@" in where:
                target, there = ["iam", "service-accounts", "add-iam-policy-binding", where, project], where in accounts
            else:
                target, there = ["storage", "buckets", "add-iam-policy-binding", f"gs://{where}"], where in buckets
            read = [a.replace("add-iam-policy-binding", "get-iam-policy") for a in target]
            for role, member, condition in sorted(wanted - (c.bindings(self.g.read(read)) if there else set()), key=str):
                extra = [] if where == "registry" else ["--condition=None"] if condition is None else [
                    f"--condition=expression={condition},title={'only-these-folders' if ' || ' in condition else 'only-one-folder'}"]
                self.do(*target, f"--member={member}", f"--role={role}", *extra)


def budget_name(project):
    return f"{project} alerts"


def budget_args(cfg, project, spec, account):
    """Alerts only. Credits are excluded: otherwise the trial credit keeps the total at $0 and no alert
    is ever sent. It must not publish to the kill switch's topic."""
    return ["billing", "budgets", "create", f"--billing-account={account}",
            f"--billing-project={cfg['kill_switch']['project']}", f"--display-name={budget_name(project)}",
            f"--budget-amount={spec['alert_budget_usd']}USD", f"--filter-projects=projects/{project}",
            "--credit-types-treatment=exclude-all-credits", f"--start-date={cfg['trial_start_date']}",
            *[f"--threshold-rule=percent={t}" for t in cfg["budget_thresholds"]]]


def main():
    ap = argparse.ArgumentParser(description="Create the plan §2c projects. Without --apply, only shows commands.")
    ap.add_argument("--billing-account")
    ap.add_argument("--apply", action="store_true", help="run the commands")
    a = ap.parse_args()
    account = c.billing_account(a.billing_account)
    try:
        Applier(c.Gcloud(), c.load_config(), account, a.apply).all()
    except c.GcloudError as e:
        sys.exit(f"STOPPED: {e}")
    print("\nDone. Now run check.py." if a.apply else "\nNothing was changed. Add --apply to run these.")


if __name__ == "__main__":
    main()
