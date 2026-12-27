"""Breaks one rule at a time in a temporary copy, and checks that the named test fails.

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
    ('(1 + cost.money(job["vm_overhead"], "vm_overhead"))', "1", "test_the_accrued_cost_is"),
    ("if a.ended is not None and a.ended < a.started:", "if False:", "test_a_cost_that_cant_be_worked_out"),
    ("now if a.ended is None else min(a.ended, now)", "a.ended or a.started", "test_the_accrued_cost_is"),
    ("now if a.ended is None else min(a.ended, now)", "a.ended or now", "test_when_the_ceiling_was_reached"),
    ("max(a.started, end)", "end", "test_the_accrued_cost_is"),
    ("start <= since and end >= until", "start < since and end >= until", "test_when_the_ceiling_was_reached"),
    ("start <= since and end >= until", "start <= since", "test_when_the_ceiling_was_reached"),
    ("return since + dt.timedelta(microseconds=math.floor(left / running * 10**6))", "return until", "test_when_the_ceiling_was_reached"),
    ("        left -= running * _seconds(until - since)\n", "", "test_when_the_ceiling_was_reached"),
    ("if not gone or None in gone:", "if not gone:", "test_l_watch_is_measured"),
    ("if max(gone) <= crossed:", "if False:", "test_l_watch_is_measured"),
    ("math.ceil(_seconds(max(gone)", "math.floor(_seconds(max(gone)", "test_l_watch_is_measured"),
    ("seconds.append(math.ceil(_seconds(max(gone)", "seconds.append(math.ceil(_seconds(min(gone)", "test_l_watch_is_measured"),
    # one run
    ('            self.report.problems.append(f"alert {key}: {type(e).__name__}: {e}")', "            pass", "test_an_alert_that_cant_be_sent"),
    ('        self.report.problems.append(f"{what}: {why}")\n', "", "test_a_cost_that_cant_be_worked_out"),
    ('        self.alert(f"watchdog: {what}"', '        str(f"watchdog: {what}"', "test_a_cost_that_cant_be_worked_out"),
    ("        self.store.run(ask)\n        self.batch.cancel(job.name)", "        self.batch.cancel(job.name)\n        self.store.run(ask)", "test_the_reason_is_saved_before"),
    ("            if tx.get(path) is None:\n                tx.set(path, {\"job\"", "            if True:\n                tx.set(path, {\"job\"", "test_the_first_reason_stays"),
    ('self.step(f"saving that {job.name} is cancelled", self.store.run, accept)', "pass", "test_the_first_reason_stays"),
    ('self.step(f"saving that {job.name} is cancelled", self.store.run, accept)', "self.store.run(accept)", "test_a_cancellation_that_batch_accepted"),
    ('"crossed": crossed.isoformat()', '"crossed": now.isoformat()', "test_a_job_is_cancelled_when_its_cost"),
    ('r["state"] != rs.RELEASED and r["uid"] in', 'r["uid"] in', "test_a_job_is_never_judged"),
    ('and r["uid"] in (None, job.uid) else None', "else None", "test_a_job_is_never_judged"),
    ("if self.now() >= deadline:", "if self.now() > deadline:", "test_a_job_is_cancelled_at_its_deadline"),
    ('if d["labels"]["job_id"] != r["job_id"]:', "if False:", "test_a_cost_that_cant_be_worked_out"),
    ("        if crossed is None:\n            return False", "        if True:\n            return False", "test_a_job_is_cancelled_when_its_cost"),
    ('> dt.timedelta(seconds=r["l_watch_s"])', '>= dt.timedelta(seconds=r["l_watch_s"])', "test_a_cancellation_slower"),
    ('dt.datetime.fromisoformat(c["crossed"]) >', "self.now() >", "test_a_cancellation_slower"),
    ("            if job.state in rs.FINAL:\n                continue\n            r =", "            r =", "test_a_job_that_is_being_cancelled"),
    ("if job.state in STOPPING:", "if False:", "test_a_job_that_is_being_cancelled"),
    ('if r["state"] in (rs.ENDED, rs.RECONCILED):', "if False:", "test_a_job_that_runs_after_its_end"),
    ("if not self.step(f\"checking {job.name}\", self.judge, job, r):", "if self.step(f\"checking {job.name}\", self.judge, job, r) or True:", "test_a_job_that_is_cancelled_anyway"),
    ("sorted(running, key=lambda x: x[:2])[", "sorted(running, key=lambda x: x[:2], reverse=True)[", "test_the_newest_jobs"),
    ("[self.settings.max_concurrent_jobs:]", "[self.settings.max_concurrent_jobs + 1:]", "test_the_newest_jobs"),
    ('if tx.get(f"incidents/{j.uid}") is not None]', "]", "test_an_unregistered_job_that_has_ended"),
    ('if tx.get(f"incidents/{j.uid}") is not None]', "if False]", "test_an_unregistered_job_that_has_ended"),
    ('if what.startswith("not cancelled"):', "if False:", "test_an_unregistered_job_that_cant"),
    ('            elif what == "cancelled":', "            elif False:", "test_an_unregistered_job_is_cancelled"),
    ("                if answer in NOT_DONE:", "                if False:", "test_a_failed_lookup_releases"),
    ('elif answer == "job missing":', "elif False:", "test_a_job_that_batch_lost"),
    # the sweep
    ('for h in rs._budget(tx)["holders"]}', "for h in ()}", "test_only_a_forgotten"),
    ("        found = self.compute.list()                     # before the reservations: a job's resources come after its reservation\n"
     "        live, now = self.live_job_ids(), self.now()\n", "        live, now = self.live_job_ids(), self.now()\n        found = self.compute.list()\n",
     "test_the_reservations_are_read_after"),
    ("if job_id in live or", "if", "test_only_a_forgotten"),
    ("now - r.created <= GRACE_AGE", "now - r.created < GRACE_AGE", "test_only_a_forgotten"),
    ("or now - r.created <= GRACE_AGE", "", "test_only_a_forgotten"),
    ('r.kind == "disk" and bool(job_id)', "bool(job_id)", "test_only_a_forgotten"),
    ("and bool(job_id) and", "and", "test_only_a_forgotten"),
    ("bool(job_id) and r.users == ()", "bool(job_id) and not r.users", "test_only_a_forgotten"),
    ("bool(job_id) and r.users == ()", "bool(job_id)", "test_only_a_forgotten"),
    ("/ cost.HOURS_PER_MONTH\n", "\n", "test_only_a_forgotten"),
    ('            self.alert(f"not deleted: {name}"', '            str(f"not deleted: {name}"', "test_the_alert_comes_first"),
    ('            self.step(f"judging {r.kind} {r.name}", self.sweep_one, r, live, now)', "            self.sweep_one(r, live, now)", "test_a_resource_that_cant_be_judged"),
    # the order, and the heartbeat
    ('    r.step("checking the jobs", r.jobs)\n', "", "test_a_job_is_cancelled_at_its_deadline"),
    ('    r.step("settling the reservations", r.leases)\n', "", "test_reservations_are_settled"),
    ("    if not r.report.problems:\n", "    if True:\n", "test_when_batch_is_down"),
    ("r.report.heartbeat = not r.report.problems", "r.report.heartbeat = True", "test_a_heartbeat_that_fails"),
    ("heartbeat(r.now())", "None", "test_a_complete_run_writes"),
]
SWEEP = '    r.step("the sweep", r.sweep)                        # before the slots are freed: a job that has just ended has until the next run\n'
LEASES = '    r.step("settling the reservations", r.leases)\n'
BREAKS.append((SWEEP + LEASES, LEASES + SWEEP, "test_a_resource_is_accounted_for_only"))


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


def main():
    with ThreadPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 6) as pool:
        bad = [(i, why) for i, why in pool.map(one, enumerate(BREAKS)) if why]
    print(*(f"{i}: {why}" for i, why in bad), f"{len(BREAKS) - len(bad)} of {len(BREAKS)} breaks noticed", sep="\n")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
