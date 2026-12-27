"""Breaks one rule at a time in a temporary copy, and checks that the named test fails.

    python tests/task/mutations.py [workers]       # under a minute with 6"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S, A, F = "storage.py", "attempt.py", "finalize.py"
BREAKS = [
    # storage.py
    (S, "if self.now() >= self.at:", "if self.now() > self.at:", "test_nothing_starts_from_the_deadline_on"),
    (S, "if at.tzinfo is None:", "if False:", "test_a_deadline_needs_a_time_zone"),
    (S, "self.timer.start()", "pass", "test_the_process_ends_at_the_deadline"),
    (S, "self.kill, (DEADLINE,)", "self.kill, (OK,)", "test_the_process_ends_at_the_deadline"),
    (S, "            self.timer.cancel()", "            pass", "test_a_task_arms_the_deadline_and_disarms_it"),
    (S, "if self.stopped and not last:", "if False:", "test_a_stop_is_final"),
    (S, "if self.deadline and not last:", "if False:", "test_a_task_past_its_deadline_stops"),
    (S, "if self.deadline and not last:", "if self.deadline:", "test_a_task_past_its_deadline_stops"),
    (S, "if self.used[k] + n > limit:", "if False:", "test_a_task_over_a_limit_stops"),
    (S, "if self.used[k] + n > limit:", "if self.used[k] > limit:", "test_a_task_over_a_limit_stops"),
    (S, "(0 if last else getattr(self.reserve, k))", "0", "test_a_task_over_a_limit_stops"),
    (S, "            self._spend(last, **{kind: 1})\n            try:", "            i or self._spend(last, **{kind: 1})\n            try:", "test_every_try_is_counted"),
    (S, "if i == tries - 1:", "if False:", "test_storage_that_keeps_failing"),
    (S, "self.sleep(2**i)", "self.sleep(1)", "test_every_try_is_counted"),
    (S, "self._spend(last, objects=1, **", "self._spend(last, **", "test_a_task_over_a_limit_stops"),
    (S, "**{kind: entry[\"size_bytes\"]})", "**{kind: 0})", "test_a_task_over_a_limit_stops"),
    (S, "if not e.after_a_failure:\n                raise", "if True:\n                raise", "test_an_object_whose_answer_was_lost"),
    (S, "if not e.after_a_failure:\n                raise", "if False:\n                raise", "test_a_a_second_write_is_refused"),
    (S, "            if md5 != entry[\"md5\"]:\n                raise\n", "            md5 = entry[\"md5\"]\n", "test_an_object_that_isnt_ours"),
    (S, "        if md5 != entry[\"md5\"]:\n            raise self", "        if False:\n            raise self", "test_a_stored_object_with_another_md5"),
    (S, "            if page is None:", "            if True:", "test_e_resume_takes_the_highest"),
    (S, 'with open(dest, "wb") as f:', 'with open(dest, "ab") as f:', "test_a_download_that_breaks_off"),
    # attempt.py: seeds and limits
    (A, "if rule is None:", "rule = rule or (lambda s, i: s + i)\n    if rule is None:", "test_no_job_runs_with_an_unknown"),
    (A, "digest()[:16]", "digest()[16:]", "test_the_seed_rule_gives"),
    (A, '"big")).random_raw', '"little")).random_raw', "test_the_seed_rule_gives"),
    (A, ', separators=(",", ":"))\n    return Philox(', ')\n    return Philox(', "test_the_seed_rule_gives"),
    (A, '"task_seed", 0', '"task", 0', "test_the_seed_rule_gives"),
    (A, "[job_seed, index, ", "[index, job_seed, ", "test_the_seed_rule_gives"),
    (A, '"task_seed", 0, 0, 0, 0]', '"task_seed", 0, 0, 0]', "test_the_seed_rule_gives"),
    (A, '"big")).random_raw()', '"big")).random_raw(2)[1].item()', "test_the_seed_rule_gives"),
    (A, "if any(type(n) is not int or n < 0", "if any(n < 0", "test_the_seed_rule_takes"),
    (A, "type(n) is not int or n < 0", "type(n) is not int", "test_the_seed_rule_takes"),
    (A, 'rule(d["seeds"]["job_seed"], index)', 'rule(d["seeds"]["job_seed"], 0)', "test_a_retry_has_the_same_seed"),
    (A, "(d[\"max_retry_count\"] + 1)\n\n\ndef finalize", "1\n\n\ndef finalize", "test_a_job_whose_limits_are_too_low"),
    (A, '(d["max_class_a_ops"] - runs * a - 1)', '(d["max_class_a_ops"])', "test_the_shares_of_all_attempts"),
    (A, '(d["max_class_b_ops"] - runs * b)', '(d["max_class_b_ops"])', "test_the_shares_of_all_attempts"),
    (A, '(d["max_objects"] - 2)', 'd["max_objects"]', "test_a_job_whose_limits_are_too_low"),
    (A, '(d["max_output_bytes"] - d["max_log_bytes"] - manifest_bytes(d))', '(d["max_output_bytes"] - d["max_log_bytes"])', "test_the_shares_of_all_attempts"),
    (A, 'd["max_checkpoint_bytes"] // n)', 'd["max_checkpoint_bytes"])', "test_the_shares_of_all_attempts"),
    (A, "2 * attempts_of(d) + SPARE)", "attempts_of(d) + SPARE)", "test_the_finalization_fits"),
    (A, "getattr(share, k) < getattr(need, k)]", "False]", "test_a_job_whose_limits_are_too_low"),
    # attempt.py: the commit
    (A, 'c["job_id"] == d["labels"]["job_id"]', "True", "test_c_a_commit_that_isnt_this_tasks"),
    (A, 'c["task_index"] == index', "True", "test_c_a_commit_that_isnt_this_tasks"),
    (A, 're.fullmatch(ATTEMPT_ID, c["attempt_id"], re.ASCII)', "True", "test_c_a_commit_that_isnt_this_tasks"),
    (A, 'type(c["seed"]) is int', "True", "test_c_a_commit_that_isnt_this_tasks"),
    (A, 'set(c["files"]) == set(d["outputs"]["files"])', "True", "test_c_a_commit_that_isnt_this_tasks"),
    (A, "        if found != entry:", "        if False:", "test_c_a_damaged_commit"),
    (A, "        except Missing:\n            raise Stop(REFUSED, f\"{full}", "        except Missing:\n            continue\n            raise Stop(REFUSED, f\"{full}", "test_c_a_damaged_commit"),
    (A, "        verify_commit(io, bucket, d, index, commit)\n        return", "        return", "test_c_a_retry_after_the_commit"),
    (A, 'other["files"] != entries or', "False or", "test_d_attempts_that_differ"),
    (A, 'attempts/{attempt_id}/{f}", files[f])', 'attempts/{f}", files[f])', "test_b_a_retry_after_three_files"),
    (A, "set(files) != set(expected)", "set(files) - set(expected)", "test_the_work_must_write_exactly"),
    (A, "set(files) != set(expected)", "set(expected) - set(files)", "test_the_work_must_write_exactly"),
    # attempt.py: inputs
    (A, "            if extra:", "            if False:", "test_a_file_that_isnt_declared"),
    (A, "            if found != sha:", "            if False:", "test_a_wrong_or_missing_input"),
    (A, '["sha256"]\n            except Missing:', '["sha256"]\n            except ZeroDivisionError:', "test_a_wrong_or_missing_input"),
    (A, "        out.append(dest)\n", "        out.insert(0, dest)\n", "test_the_work_gets_exactly"),
    # attempt.py: checkpoints
    (A, 'fields = {*ALWAYS, *d["checkpoint"]["fingerprint_fields"]}', "fields = {*ALWAYS}", "test_e_a_field_named"),
    (A, 'fields = {*ALWAYS, *', 'fields = {*', "test_e_a_checkpoint_of_other_code"),
    (A, '"seed": seed, **{k', '**{k', "test_e_a_checkpoint_of_another_seed"),
    (A, "if fields - set(d):", "if False:", "test_e_a_field_named"),
    (A, "found = sorted((int(m[1]), m[0])", "found = sorted((m[1], m[0])", "test_e_ten_comes_after_nine"),
    (A, "for _, name in reversed(found):", "for _, name in found:", "test_e_resume_takes_the_highest"),
    (A, 'if name + ".sha256" not in names:', "if False:", "test_e_a_corrupt_checkpoint"),
    (A, 'want == (hashlib.sha256(data).hexdigest() + "\\n").encode()', "True", "test_e_a_corrupt_checkpoint"),
    (A, "and data.startswith(self.head):", "and True:", "test_e_a_checkpoint_of_other_code"),
    (A, "self.next = found[-1][0] + 1 if found else 1", "self.next = 1", "test_e_resume_takes_the_highest"),
    (A, "            except Exists:\n                continue", "            except Exists:\n                raise", "test_e_a_taken_number"),
    (A, ">= self.interval", "> self.interval", "test_a_checkpoint_is_due"),
    (A, "        self.checkpoints.save(state)\n        self.saved = time.monotonic()", "        self.checkpoints.save(state)", "test_a_checkpoint_is_due"),
    (A, "if self.checkpoints is None:", "if False:", "test_a_job_without_checkpoints"),
    # attempt.py: the deadline, and what the work may do
    (A, "        deadline.check()\n        deadline.arm()", "        deadline.arm()", "test_nothing_starts_from_the_deadline_on"),
    (A, "        deadline.arm()\n", "", "test_a_task_arms_the_deadline"),
    (A, "        deadline.disarm()", "        pass", "test_a_task_arms_the_deadline"),
    (A, "    deadline.check()\n    work(task)", "    work(task)", "test_a_task_past_its_deadline_stops"),
    (A, "        self.deadline.check()\n        return self.interval", "        return self.interval", "test_a_task_past_its_deadline_stops"),
    (A, "    except SystemExit as e:", "    except ZeroDivisionError as e:", "test_work_that_fails"),
    (A, "f.casefold().split", "f.split", "test_an_output_cant_take"),
    (A, 'if not 0 <= index < d["task_count"]:', 'if not index < d["task_count"]:', "test_a_task_that_the_job_doesnt_have"),
    (A, 'if not 0 <= index < d["task_count"]:', 'if not 0 <= index <= d["task_count"]:', "test_a_task_that_the_job_doesnt_have"),
    (A, 'io.used["class_a"] + 1', 'io.used["class_a"]', "test_every_try_is_counted"),
    (A, "    if start:\n", "    if start and code == OK:\n", "test_work_that_fails"),
    (A, "    if not m:\n", "    if False:\n", "test_the_cpu_model"),
    (A, "now.astimezone(dt.timezone.utc):%Y", "now:%Y", "test_the_attempt_id_is"),
    # finalize.py
    (F, "if set(facts) != FACTS:", "if False:", "test_no_manifest_for_what_shouldnt"),
    (F, 'if set(facts["classes"]) != set(d["outputs"]["files"]):', "if False:", "test_no_manifest_for_what_shouldnt"),
    (F, 'if "manifest.json" in there:', "if False:", "test_the_manifest_is_created_once"),
    (F, "errors = schema.check_manifest(m, job_id)\n", "errors = []\n", "test_the_manifest_is_created_once"),
    (F, "if m and int(m[1]) in found:", "if m:", "test_no_manifest_for_what_shouldnt"),
    (F, "        elif not re.fullmatch(r", "        elif False and not re.fullmatch(r", "test_no_manifest_for_what_shouldnt"),
    (F, 'if commit["seed"] != seed:', "if False:", "test_no_manifest_for_what_shouldnt"),
    (F, "            verify_commit(io, bucket, d, i, commit)\n", "", "test_no_manifest_when_a_committed_file"),
    (F, 'elif not facts["cancellation"]:', "elif False:", "test_no_manifest_for_an_incomplete_job"),
    (F, "                if differ:", "                if False:", "test_no_manifest_when_a_lost_attempt"),
    (F, 'if f"{OWN}/start.json" not in files:', "if False:", "test_no_manifest_for_what_shouldnt"),
    (F, "set(r) == set(fields)", "True", "test_no_manifest_for_what_shouldnt"),
    (F, 'elif attempt_id in facts["vanished"]:', "elif True:", "test_how_a_lost_attempt_ended"),
    (F, '"class_a_ops": share.class_a,', '"class_a_ops": 0,', "test_the_requests_in_the_manifest"),
    (F, "runs * a + 1,", "runs * a,", "test_the_requests_in_the_manifest"),
    (F, "runs * a + 1,", "a + 1,", "test_the_requests_in_the_manifest"),
    (F, "+ runs * b}", "+ b}", "test_the_requests_in_the_manifest"),
    (F, "silent * share.class_a", "0", "test_the_requests_in_the_manifest"),
    (F, "silent * share.class_b", "0", "test_the_requests_in_the_manifest"),
    (F, '"class_b_ops": share.class_b}', '"class_b_ops": 0}', "test_the_requests_in_the_manifest"),
    (F, 'facts["attempts"] < len(starts)', "False", "test_what_batch_counted"),
    (F, 'facts["finalize_runs"] < 1', "False", "test_what_batch_counted"),
    (F, '"max_class_a_ops": requests["class_a_ops"],\n              "max_class_b_ops": requests["class_b_ops"]}', "}", "test_what_batch_counted"),
    (S, "self.stopped = self.stopped or Stop(code, why)", "pass", "test_a_storage_stop_is_final"),
    (S, 'raise self._halt(STORAGE, f"storage still', 'raise Stop(STORAGE, f"storage still', "test_a_storage_stop_is_final"),
    (S, 'raise self._halt(STORAGE, f"{name}: the stored', 'raise Stop(STORAGE, f"{name}: the stored', "test_a_storage_stop_is_final"),
    (S, 'raise self._halt(STORAGE, f"{type(e)', 'raise Stop(STORAGE, f"{type(e)', "test_a_storage_stop_is_final"),
    (F, "if errors := schema.check_manifest(manifest, job):", "if errors := []:", "test_no_manifest_that_the_validator"),
    (F, '"max_objects": len(there) + 1, ', "", "test_no_manifest_for_a_job_over"),
    (F, "    except Exists:\n        return", "    except ZeroDivisionError:\n        return", "test_the_manifest_is_created_once"),
    (F, "min(starts)", "max(starts)", "test_the_manifest_is_accepted"),
    (F, 'facts["classes"][f])', '"B")', "test_the_manifest_is_accepted"),
]


def one(job):
    i, (name, old, new, test) = job
    with tempfile.TemporaryDirectory(prefix="t011d-", ignore_cleanup_errors=True) as tmp:
        for part in ("services/task", "tests/task", "jobs", "scripts"):
            shutil.copytree(ROOT / part, Path(tmp, part), ignore=shutil.ignore_patterns("__pycache__"))
        p = Path(tmp, "services/task", name)
        text = p.read_text(encoding="utf-8")
        if text.count(old) != 1:
            return i, f"NOT ONE PLACE ({text.count(old)}): {old!r}"
        p.write_text(text.replace(old, new), encoding="utf-8")
        r = subprocess.run([sys.executable, "-B", "-m", "pytest", "tests/task", "-q", "-x", "--tb=line", "-p", "no:cacheprovider", "--basetemp",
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
