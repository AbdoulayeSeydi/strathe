"""Breaks one rule at a time in a temporary copy, and checks that the named test fails. First, every test must pass in a copy without a break.

    python tests/watchdog/mutations.py [workers]       # under a minute with 6"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE = "services/watchdog/watchdog.py"
BREAKS = [
    # the accrued cost and L_watch
    ("cost.machine_per_hour(job[\"machine\"][\"type\"], prices) + cost.disks", "0 * cost.machine_per_hour(job[\"machine\"][\"type\"], prices) + cost.disks", "test_the_accrued_cost_is"),
    (' + cost.disks_per_hour(job["disks"], prices)', "", "test_the_accrued_cost_is"),
    ('return hour * (1 + cost.money(job["vm_overhead"], "vm_overhead"))', "return hour", "test_the_accrued_cost_is"),
    ("if a.ended is not None and a.ended < a.started:", "if False:", "test_a_cost_that_cant_be_worked_out"),
    ("now if a.ended is None else a.ended, 1, 0, 0", "a.ended or a.started, 1, 0, 0", "test_the_accrued_cost_is"),
    ("(end := min(end, now)) > start:", "end > start:", "test_when_the_ceiling_was_reached"),
    ("(end := min(end, now)) > start:", "(end := min(end, now)) != start:", "test_at_each_moment"),
    ("for at, sign in ((start, 1), (end, -1)):", "for at, sign in ((start, 1), (end, 0)):", "test_when_the_ceiling_was_reached"),
    ("return since + dt.timedelta(microseconds=math.floor(left / rate * 10**6))", "return until", "test_when_the_ceiling_was_reached"),
    ("        left -= rate * _seconds(until - since)\n", "", "test_when_the_ceiling_was_reached"),
    # the VMs that were seen
    ("price + max(0, tries - machines) * usual", "price + tries * usual", "test_at_each_moment"),
    ("price + max(0, tries - machines) * usual", "max(price, tries * usual)", "test_at_each_moment"),
    ("price + max(0, tries - machines) * usual", "price + (tries - machines) * usual", "test_at_each_moment"),
    ("price + max(0, tries - machines) * usual", "max(tries, machines) * usual", "test_at_each_moment"),
    ("price + max(0, tries - machines) * usual", "tries * usual", "test_a_job_without_attempts"),
    ('own = usual if v["usd_per_hour"] is None else', "own = 0 if v['usd_per_hour'] is None else", "test_a_vm_without_a_price"),
    ('cost.money(v["usd_per_hour"]) * (1 + cost.money(job["vm_overhead"], "vm_overhead"))', "cost.money(v['usd_per_hour'])", "test_at_each_moment"),
    (", self.seen(reservation_id))", ")", "test_a_vm_that_is_gone"),
    ('{**kept, **self.unsaved.get(reservation_id, {})}', "kept", "test_vms_that_cant_be_saved"),
    ('{**kept, **self.unsaved.get(reservation_id, {})}', "{x: v for x, v in kept.items() if x in {y.id for y in self.compute.list()}}", "test_a_vm_that_is_gone"),
    ('    r.step("keeping the VMs", r.look)\n', "", "test_a_job_without_attempts"),
    ('    r.step("keeping the VMs", r.look)\n', "    r.look()\n", "test_if_the_list_fails"),
    ('if x.kind == "vm" and (job_id', "if (job_id", "test_what_is_kept"),
    ('            self.step(f"keeping the VMs of {job_id}", self.keep, job_id, vms, now)', "            self.keep(job_id, vms, now)", "test_vms_that_cant_be_saved"),
    ('if reservation_id is None or r["state"] == rs.RELEASED:', "if reservation_id is None:", "test_a_vm_that_no_reservation"),
    ('if reservation_id is None or r["state"] == rs.RELEASED:', 'if r["state"] == rs.RELEASED:', "test_a_vm_that_no_reservation"),
    ("rate = self.vm_per_hour(x)", "rate = self.per_hour(x)", "test_what_is_kept"),
    ("        if rate is None:\n            self.problem", "        if False:\n            self.problem", "test_a_vm_without_a_price"),
    ("x.disks or [(\"\", 0)]", "x.disks or []", "test_a_vm_without_a_price"),
    ("len(known) < len(disks) else", "False else", "test_a_vm_without_a_price"),
    ("None if machine is None or", "None if", "test_a_vm_without_a_price"),
    ('x.type != r["machine"]["type"] or', "", "test_a_vm_that_isnt"),
    ('or x.disks is not None and sorted(x.disks) != planned:', ":", "test_a_vm_that_isnt"),
    ("sorted(x.disks) != planned", "list(x.disks) != planned", "test_a_vm_that_isnt"),
    ("sorted(x.disks) != planned", "set(x.disks) != set(planned)", "test_a_vm_that_isnt"),
    ('self.alert(f"another machine: vm {x.id}"', 'str(f"another machine: vm {x.id}"', "test_a_vm_that_isnt"),
    ("if not gone or None in gone:", "if not gone:", "test_l_watch_is_measured"),
    ("if max(gone) <= crossed:", "if False:", "test_l_watch_is_measured"),
    ("math.ceil(_seconds(max(gone)", "math.floor(_seconds(max(gone)", "test_l_watch_is_measured"),
    ("seconds.append(math.ceil(_seconds(max(gone)", "seconds.append(math.ceil(_seconds(min(gone)", "test_l_watch_is_measured"),
    # one run
    ('            self.report.problems.append(f"alert {key}: {type(e).__name__}: {e}")', "            pass", "test_an_alert_that_cant_be_sent"),
    ('        self.report.problems.append(f"{what}: {why}")\n', "", "test_a_cost_that_cant_be_worked_out"),
    ('        self.alert(f"watchdog: {what}"', '        str(f"watchdog: {what}"', "test_a_cost_that_cant_be_worked_out"),
    ("        saved = self.store.run(ask)\n        self.batch.cancel(job.name)", "        self.batch.cancel(job.name)\n        saved = self.store.run(ask)", "test_the_reason_is_saved_before"),
    ('self.step(f"saving that {job.name} is cancelled", self.store.run, accept)', "pass", "test_the_first_reason_stays"),
    ('self.step(f"saving that {job.name} is cancelled", self.store.run, accept)', "self.store.run(accept)", "test_a_cancellation_that_batch_accepted"),
    ("job.uid, reason, crossed, now)", "job.uid, reason, now, now)", "test_a_job_is_cancelled_when_its_cost"),
    ("self.store.run(lambda tx: rs.owner(tx, job))", 'self.store.run(lambda tx: (job.name[4:], tx.get(f"reservations/{job.name[4:]}")))', "test_a_job_is_never_judged"),
    # the ceiling for a test
    ('own if r["job_id"] != test.test_job_id else min(own, test.test_ceiling_usd, key=cost.money)', "own", "test_the_test_ceiling_cancels"),
    ('if r["job_id"] != test.test_job_id else', "if test.test_job_id is None else", "test_the_test_ceiling_cancels"),
    ("min(own, test.test_ceiling_usd, key=cost.money)", "test.test_ceiling_usd", "test_the_test_ceiling_never_raises"),
    ("min(own, test.test_ceiling_usd, key=cost.money)", "min(own, test.test_ceiling_usd)", "test_the_test_ceiling_never_raises"),
    ("    if settings.project != CI:", "    if False:", "test_a_test_ceiling_that_isnt"),
    ("    if None in (options.test_job_id, options.test_ceiling_usd):", "    if False:", "test_a_test_ceiling_that_isnt"),
    ('    cost.money(options.test_ceiling_usd, "test_ceiling_usd")\n', "", "test_a_test_ceiling_that_isnt"),
    ("            r.options = Options(options.clock_ahead)", "            pass", "test_a_test_ceiling_that_isnt"),
    # the finalization, and what the watchdog didn't stop itself
    ("            tries = [*tries, *self.attempts(rs.Job(first, r[\"uid\"], r[\"batch_state\"]))]", "            pass", "test_both_jobs_share"),
    ("            tries = [*tries, *self.attempts(rs.Job(first, r[\"uid\"], r[\"batch_state\"]))]", "            pass", "test_a_finalization_whose_first_job"),
    ('                self.step(f"recording the cancellation of {job.name}", self.not_ours, job, reservation_id, r)', "                pass", "test_a_job_that_someone_else"),
    ("        if not saved:", "        if False:", "test_a_closed_reservation_gets_no_cancellation"),
    ("        if not saved:", "        if True:", "test_the_first_reason_stays"),
    ("        if not self.store.run(lambda tx: rs.record", "        if None is self.store.run(lambda tx: rs.record", "test_a_job_that_is_stopped_after"),
    ("if self.now() >= deadline:", "if self.now() > deadline:", "test_a_job_is_cancelled_at_its_deadline"),
    ("        if crossed is None:\n            return False", "        if True:\n            return False", "test_a_job_is_cancelled_when_its_cost"),
    ('> dt.timedelta(seconds=r["l_watch_s"])', '>= dt.timedelta(seconds=r["l_watch_s"])', "test_a_cancellation_slower"),
    ('dt.datetime.fromisoformat(c["crossed"]) >', "self.now() >", "test_a_cancellation_slower"),
    ("            if job.state in rs.FINAL:\n                continue\n            found =", "            found =", "test_a_job_that_is_being_cancelled"),
    ("if job.state in rs.STOPPING:\n                continue", "if False:\n                continue", "test_a_job_that_is_being_cancelled"),
    ('if ended := r["job_ended_at" if job.name == rs.job_name(reservation_id) else "fin_ended_at"]:', "if ended := None:", "test_a_job_that_runs_after_its_end"),
    ('"job_ended_at" if job.name == rs.job_name(reservation_id) else "fin_ended_at"', '"job_ended_at"', "test_a_job_that_runs_after_its_end"),
    ("if not self.step(f\"checking {job.name}\", self.judge, job, reservation_id, r):", "if self.step(f\"checking {job.name}\", self.judge, job, reservation_id, r) or True:", "test_a_job_that_is_cancelled_anyway"),
    ("                if since is not None:", "                if True:", "test_a_job_without_an_age"),
    ("sorted(running, key=lambda x: x[:2])[", "sorted(running, key=lambda x: x[:2], reverse=True)[", "test_the_newest_jobs"),
    ("[self.settings.max_concurrent_jobs:]", "[self.settings.max_concurrent_jobs + 1:]", "test_the_newest_jobs"),
    ('if tx.get(f"incidents/{j.uid}") is not None]', "]", "test_an_unregistered_job_that_has_ended"),
    ('if tx.get(f"incidents/{j.uid}") is not None]', "if False]", "test_an_unregistered_job_that_has_ended"),
    ('if what.startswith("not cancelled"):', "if False:", "test_an_unregistered_job_that_cant"),
    ('            elif what == "cancelled":', "            elif False:", "test_an_unregistered_job_is_cancelled"),
    ("                if answer.startswith(NOT_DONE):", "                if False:", "test_a_failed_lookup_releases"),
    ('"busy", "broken")', '"busy")', "test_a_broken_reservation"),
    ('if x.kind in ("vm", "disk")}', "}", "test_a_snapshot_keeps_no_account"), ('if x.kind in ("vm", "disk")}', 'if x.kind == "vm"}', "test_random_runs"),
    ('elif answer == "job missing":', "elif False:", "test_a_job_that_batch_lost"),
    # the sweep
    ("for x in rs._budget(tx)[\"runners\"].values()]", "for x in ()]", "test_only_a_forgotten"),
    ("for x in rs._budget(tx)[\"runners\"].values()]", "for x in rs._budget(tx)[\"holders\"]]", "test_the_finalizations_disk"),
    ("        found = self.compute.list()                     #", "        early = self.paid_for()\n        self.paid_for = lambda: early\n        found = self.compute.list()  #",
     "test_the_reservations_are_read_after"),
    ("or job_id in paid and now <= paid[job_id]", "", "test_only_a_forgotten"),
    ("job_id in paid and now <= paid[job_id]", "job_id in paid", "test_a_resource_of_a_job_that_should"),
    ("job_id in paid and now <= paid[job_id]", "job_id in paid and now < paid[job_id]", "test_a_resource_is_accounted_for_until"),
    ("now - r.created <= GRACE_AGE or", "now - r.created < GRACE_AGE or", "test_only_a_forgotten"),
    ("now - r.created <= GRACE_AGE or", "", "test_only_a_forgotten"),
    ("        if r.created - now > self.options.clock_ahead:", "        if False:", "test_a_resource_from_the_future"),
    ("        if r.created - now > self.options.clock_ahead:", "        if r.created - now >= self.options.clock_ahead:", "test_a_resource_from_the_future"),
    ("if size > 0 else None", "", "test_a_resource_without_a_price"),
    ("if size > 0 else None", "if size != 0 else None", "test_a_resource_without_a_price"),
    ('        rs.record_resource(self.store, r.id, f"{r.kind} {r.name}", r.created, rate, job_id or "") ', "        pass ", "test_a_forgotten_resource_is_recorded"),
    (', job_id or "")', ")", "test_the_label_arrives"), (', job_id or "")', ", job_id)", "test_the_label_arrives"), (', job_id or "")', ', "")', "test_the_label_arrives"),
    ("rs.resources_gone, self.store, {r.id for r in found}, now)", "lambda *a: {})", "test_a_forgotten_resource_is_recorded"),
    ('            self.problem(f"closing the incident of {x}", why)', "            pass", "test_an_incident_that_cant"),
    ('self.report.unaccounted[f"{r.kind} {r.id}"]', 'self.report.unaccounted[f"{r.kind} {r.name}"]', "test_two_resources"),
    ('self.alert(f"unaccounted: {r.kind} {r.id}"', 'self.alert(f"unaccounted: {r.kind} {r.name}"', "test_two_resources"),
    ("self.report.deleted.append(r.id)", "self.report.deleted.append(r.name)", "test_only_a_forgotten"),
    ('r.kind == "disk" and bool(job_id)', "bool(job_id)", "test_only_a_forgotten"),
    ("and bool(job_id) and", "and", "test_only_a_forgotten"),
    ("bool(job_id) and r.users == ()", "bool(job_id) and not r.users", "test_only_a_forgotten"),
    ("bool(job_id) and r.users == ()", "bool(job_id)", "test_only_a_forgotten"),
    ("/ cost.HOURS_PER_MONTH if size", "if size", "test_only_a_forgotten"),
    ('            self.alert(f"not deleted: {r.kind} {r.id}"', '            str(f"not deleted: {r.kind} {r.id}"', "test_the_alert_comes_first"),
    ('            self.step(f"judging {r.kind} {r.name}, ID {r.id}", self.sweep_one, r, paid, now)', "            self.sweep_one(r, paid, now)", "test_a_resource_that_cant_be_judged"),
    # the order, and the heartbeat
    ('    r.step("checking the jobs", r.jobs)\n', "", "test_a_job_is_cancelled_at_its_deadline"),
    ('    r.step("settling the reservations", r.leases)\n', "", "test_reservations_are_settled"),
    ("    if not r.report.problems:\n", "    if True:\n", "test_when_batch_is_down"),
    ("r.report.heartbeat = not r.report.problems", "r.report.heartbeat = True", "test_a_heartbeat_that_fails"),
    ("heartbeat(r.now())", "None", "test_a_complete_run_writes"),
]


def one(job):
    i, (old, new, test) = job
    with tempfile.TemporaryDirectory(prefix="t012a-", ignore_cleanup_errors=True) as tmp:
        for part in ("services", "tests/watchdog", "tests/coordinator", "jobs"):
            shutil.copytree(ROOT / part, Path(tmp, part), ignore=shutil.ignore_patterns("__pycache__"))
        p = Path(tmp, MODULE)
        text = p.read_text(encoding="utf-8")
        if text.count(old) != 1:
            return i, f"NOT ONE PLACE ({text.count(old)}): {old!r}"
        p.write_text(text.replace(old, new), encoding="utf-8")
        r = subprocess.run([sys.executable, "-B", "-m", "pytest", "tests/watchdog", "-q", "-x", "--tb=line", "-p", "no:cacheprovider", "--basetemp",
                            str(Path(tmp, "b")), "-k", test], cwd=tmp, capture_output=True, text=True, timeout=300,
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        failed = r.returncode == 1 and re.search(r"\d+ failed", r.stdout) and " error" not in r.stdout.splitlines()[-1]
        return i, None if failed else f"NOT NOTICED by {test} (exit {r.returncode}): {old!r} -> {new!r}"


def unbroken():
    """Every test passes in a copy, and each name in BREAKS is a test's. Otherwise a break that "is noticed" means nothing."""
    with tempfile.TemporaryDirectory(prefix="t012a-", ignore_cleanup_errors=True) as tmp:
        for part in ("services", "tests/watchdog", "tests/coordinator", "jobs"):
            shutil.copytree(ROOT / part, Path(tmp, part), ignore=shutil.ignore_patterns("__pycache__"))
        r = subprocess.run([sys.executable, "-B", "-m", "pytest", "tests/watchdog", "-v", "-p", "no:cacheprovider", "--basetemp", str(Path(tmp, "b"))],
                           cwd=tmp, capture_output=True, text=True, timeout=300, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    missing = [test for *_, test in BREAKS if f"::{test}" not in r.stdout]
    if r.returncode or missing:
        print("WITHOUT A BREAK:", r.stdout[-2000:], f"not a test: {missing}")
    return not r.returncode and not missing


def main():
    if not unbroken():
        return True
    with ThreadPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 6) as pool:
        bad = [(i, why) for i, why in pool.map(one, enumerate(BREAKS)) if why]
    print(*(f"{i}: {why}" for i, why in bad), f"{len(BREAKS) - len(bad)} of {len(BREAKS)} breaks noticed", sep="\n")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
