"""Breaks one rule at a time in a temporary copy, and checks that the named test fails. Without a break, every test must pass first.

    python tests/task/mutations.py [workers]       # about a minute with 6"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S, A, F, L = "storage.py", "attempt.py", "finalize.py", "../../jobs/schema/limits.py"
CONTROL = (S, "import", "import", "test_")
BREAKS = [
    # storage.py
    (S, "if self.now() >= self.at:", "if self.now() > self.at:", "test_nothing_starts_from_the_deadline_on"),
    (S, "if at.tzinfo is None:", "if False:", "test_a_deadline_needs_a_time_zone"),
    (S, "        timer.start()\n", "", "test_the_process_ends_at_the_deadline"),
    (S, "total_seconds()), DEADLINE)", "total_seconds()), OK)", "test_the_process_ends_at_the_deadline"),
    (S, "                timer.cancel()", "                pass", "test_a_task_arms_the_deadline_and_disarms_it"),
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
    (S, "        self.last_timer = self._start(LAST_REQUEST, code)", "        pass", "test_a_last_record_that_hangs"),
    (S, "self._start(LAST_REQUEST, code)", "self._start(LAST_REQUEST, DEADLINE)", "test_a_last_record_that_hangs"),
    (S, "for timer in (self.timer, self.last_timer):", "for timer in (self.timer,):", "test_nothing_ends_the_process_once"),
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
    (L, 'return d["task_count"] * (d["max_retry_count"] + 1)', 'return d["task_count"]', "test_a_job_whose_limits_are_too_low"),
    (L, '"class_a": (runs + 1) * a + WRITTEN + SPARE', '"class_a": 0', "test_the_shares_of_all_attempts"),
    (L, '"class_a": (runs + 1) * a', '"class_a": runs * a', "test_the_shares_of_all_attempts"),
    (L, '(runs + 1) * a + WRITTEN + SPARE', '(runs + 1) * a', "test_the_shares_of_all_attempts"),
    (L, '"class_b": (runs + 1) * b', '"class_b": runs * b', "test_the_shares_of_all_attempts"),
    (L, '(runs + 1) * b + WRITTEN + SPARE', '(runs + 1) * b', "test_the_shares_of_all_attempts"),
    (L, "OWN_FILES = 6", "OWN_FILES = 2", "test_the_shares_of_all_attempts|test_a_job_whose_limits"),
    (L, " + facts_bytes(d)", "", "test_the_shares_of_all_attempts"),
    (L, " + record_bytes(d)", "", "test_the_shares_of_all_attempts"),
    (L, " + len(encode(d))", "", "test_the_shares_of_all_attempts"),
    (L, "finalize_log_bytes(d) + attempts_of(d) *", "attempts_of(d) *", "test_the_shares_of_all_attempts|test_a_job_whose_limits"),
    (L, 'finalize_log_bytes(d) + attempts_of(d) * d["resource_gate"]["agent_log_bytes"]', "finalize_log_bytes(d)", "test_the_shares_of_all_attempts|test_a_job_whose_limits"),
    (L, "PAGE = 1000 ", "PAGE = 999 ", "test_the_task_and_the_validator"),
    (L, "END_RECORD = 1024", "END_RECORD = 1023", "test_the_task_and_the_validator"),
    (L, '"seed": 2**64', '"seed": 0', "test_an_attempts_records_fit"),
    (L, "START_RECORD = 512", "START_RECORD = 100", "test_the_limits_say_what_they_keep"),
    (A, "if log_share(d) < limits.LOG_LEAST:", "if False:", "test_a_job_whose_limits"),
    (A, """replace"))) + ENTRY""", """replace")))""", "test_every_way_of_writing"),
    (A, "limit - self._cost(self.note)", "limit", "test_every_way_of_writing"),
    (A, "                self.cut = True\n", "", "test_the_log_is_cut|test_every_way_of_writing"),
    (A, "while len(self.rest) >= LINE:", "while False:", "test_a_line_without_an_end"),
    (A, "            if self.rest:\n                self._pass(self.rest)\n", "", "test_every_way_of_writing"),
    (A, "        if self.left < 0:", "        if False:", "test_every_way_of_writing"),
    (F, 'if isinstance(facts["logs"], list) and len(facts["logs"]) > 1:', "if False:", "test_no_manifest_with_more_logs"),
    (F, "stored - log + d[\"max_log_bytes\"] + len(raw) + limits.record_bytes(d)", "stored + len(raw)", "test_no_manifest_for_a_job_over"),
    (F, '"max_log_bytes": log + limits.finalize_log_bytes(d),', "", "test_no_manifest_for_a_job_over"),
    (F, '"max_log_bytes": log + limits.finalize_log_bytes(d),', '"max_log_bytes": log,', "test_the_jobs_own_log_leaves_room"),
    (L, 'return d["max_log_bytes"] - finalize_log_bytes(d)', 'return d["max_log_bytes"]', "test_the_jobs_own_log_leaves_room"),
    (L, '+ saves + 2 * points,', '+ saves,', "test_an_attempt_has_room_for_the_checkpoints"),
    (L, '"objects": files + 3 + 2 * points', '"objects": files + 3', "test_an_attempt_has_room_for_the_checkpoints"),
    (L, '(CHECKPOINT_LEAST + pilot["checkpoint_bytes"]) * points', 'int(saves)', "test_an_attempt_has_room_for_the_checkpoints"),
    (L, '(CHECKPOINT_LEAST + pilot["checkpoint_bytes"])', 'CHECKPOINT_LEAST', "test_an_attempt_has_room_for_the_checkpoints"),
    (L, 'END_RECORD + pilot["output_bytes"]', 'END_RECORD', "test_the_limits_say_what"),
    (A, 'self.bucket = limits.checkpoint_bucket(d["tier"])', 'self.bucket = "strathe-checkpoints"', "test_a_ci_job_keeps"),
    (L, 'if tier == "T1" else', 'if tier != "T3" and tier != "T2" and False else', "test_a_ci_job_keeps"),
    (L, 'CHECKPOINT_LEAST = 148', 'CHECKPOINT_LEAST = 147', "test_an_attempt_has_room_for_the_checkpoints"),
    (L, 'max(1, d["resource_gate"]["runtime_per_task"] // d["checkpoint"]["interval"])', '1', "test_an_attempt_has_room_for_the_checkpoints"),
    (L, 'max(1, d["resource_gate"]["runtime_per_task"] // d["checkpoint"]["interval"])', 'd["resource_gate"]["runtime_per_task"] // d["checkpoint"]["interval"]',
     "test_an_attempt_has_room_for_the_checkpoints"),
    (A, 'len(encode(part.decode("utf-8", "replace"))) + ENTRY', 'len(part) + ENTRY', "test_every_way_of_writing"),
    (L, '"objects": OWN_FILES', '"objects": 0', "test_a_job_whose_limits_are_too_low"),
    (L, " + manifest_bytes(d)", "", "test_the_shares_of_all_attempts"),
    (L, "(d[field] - kept[k]) // attempts_of(d)", "(d[field] - kept[k])", "test_the_shares_of_all_attempts"),
    (L, "2 * attempts_of(d) + SPARE)", "attempts_of(d) + SPARE)", "test_the_finalization_fits"),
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
    (A, "    finally:\n        deadline.disarm()\n    if start:\n        deadline.last(code)", "    if start:\n        pass", "test_a_task_arms_the_deadline|test_a_last_record_that_hangs"),
    (A, "    deadline.check()\n    _work(", "    _work(", "test_a_task_past_its_deadline_stops"),
    (A, "        self.deadline.check()\n        return self.interval", "        return self.interval", "test_a_task_past_its_deadline_stops"),
    (A, "(Exception, SystemExit, KeyboardInterrupt)", "(Exception, KeyboardInterrupt)", "test_work_that_fails"),
    (A, "f.casefold().split", "f.split", "test_an_output_cant_take"),
    (A, 'if not 0 <= index < d["task_count"]:', 'if not index < d["task_count"]:', "test_a_task_that_the_job_doesnt_have"),
    (A, 'if not 0 <= index < d["task_count"]:', 'if not 0 <= index <= d["task_count"]:', "test_a_task_that_the_job_doesnt_have"),
    (A, 'io.used["class_a"] + 1', 'io.used["class_a"]', "test_every_try_is_counted"),
    (A, "    if start:\n", "    if start and code == OK:\n", "test_work_that_fails"),
    (A, "    if not m:\n", "    if False:\n", "test_the_cpu_model"),
    (A, "now.astimezone(dt.timezone.utc):%Y", "now:%Y", "test_the_attempt_id_is"),
    (A, "(Exception, SystemExit, KeyboardInterrupt)", "(Exception, SystemExit)", "test_an_interrupt_from_the_work"),
    # the break hunts of 27 Dec 2026: attempt.py
    (A, "    if start:\n        deadline.last(code)", "    if start:\n        pass", "test_a_last_record_that_hangs"),
    (A, "        finally:\n            deadline.disarm()", "", "test_nothing_ends_the_process_once"),
    (L, "+ inputs + 1, 1 + files)", "+ inputs + 1, 0)", "test_what_an_attempt_needs"),
    (L, "+ inputs + 1, 1 + files)", "+ inputs, 1 + files)", "test_what_an_attempt_needs"),
    (L, "max(1 + 2 * saves", "max(1 + saves", "test_what_an_attempt_needs"),
    (L, 'max(1, -(-len(x["files"]) // PAGE))', "1", "test_each_page_of_a_folders"),
    (L, 'max(1, -(-len(x["files"]) // PAGE))', '-(-len(x["files"]) // PAGE)', "test_each_page_of_a_folders"),
    (A, "        if e is task.refusal:\n            raise\n", "", "test_a_job_without_checkpoints"),
    (A, "code = io.stopped.code if io.stopped else", "code = e.code if io.stopped else", "test_a_real_stop_keeps"),
    (A, "io.stopped.code if io.stopped else DEADLINE", "DEADLINE", "test_the_work_cant_choose|test_a_real_stop_keeps"),
    (A, "DEADLINE if task.deadline.now() >= task.deadline.at else FAILED", "FAILED", "test_a_real_stop_keeps"),
    (A, "DEADLINE if task.deadline.now() >= task.deadline.at else FAILED", "e.code", "test_the_work_cant_choose"),
    (A, "e.code or FAILED", "e.code", "test_exit_0_needs_a_commit"),
    (A, 'if c.get("reservation_id") != reservation:', "if False:", "test_a_commit_of_another_reservation"),
    (A, 'commit = read_commit(io.read(bucket, here + "COMPLETE.json"), d, index, reservation)',
     'commit = read_commit(io.read(bucket, here + "COMPLETE.json"), d, index, "e" * 32)', "test_a_commit_of_another_reservation"),
    (A, 'other = read_commit(io.read(bucket, here + "COMPLETE.json"), d, index, reservation)',
     'other = read_commit(io.read(bucket, here + "COMPLETE.json"), d, index, "e" * 32)', "test_a_commit_of_another_reservation"),
    (F, "read_commit(raw, d, i, reservation)", 'read_commit(raw, d, i, "e" * 32)', "test_a_commit_of_another_reservation"),
    (A, "        check_reservation(reservation)\n", "", "test_without_a_reservation_id"),
    (F, "    check_reservation(reservation)\n", "", "test_without_a_reservation_id"),
    (A, 'if not isinstance(reservation, str) or not re.fullmatch("[0-9a-f]{32}", reservation):', "if not reservation:", "test_without_a_reservation_id"),
    (A, 're.fullmatch("[0-9a-f]{32}", reservation)', 're.match("[0-9a-f]{32}$", reservation)', "test_without_a_reservation_id"),
    (A, 'if commit["seed"] != seed:', "if False:", "test_a_retry_refuses_a_commit"),
    (A, "    if task.is_symlink() or task.is_junction():", "    if False:", "test_nothing_behind_a_link"),
    (A, "            dest.mkdir(parents=True) ", "            pass", "test_each_page_of_a_folders"),
    (A, "re.fullmatch(ATTEMPT_ID, old.name, re.ASCII) and", "", "test_an_attempt_removes"),
    (A, "and old.is_dir():", "or True:", "test_an_attempt_removes"),
    (A, "                shutil.rmtree(old)", "                pass", "test_an_attempt_removes"),
    (A, 'f"task-{index}"', '"task"', "test_an_attempt_removes"),
    (A, "except OSError as e:                                         # what", "except ZeroDivisionError as e:  #", "test_a_folder_that_cant_be_removed"),
    (L, "+ 1200 * attempts_of(d) + inputs", "+ 1200 * attempts_of(d)", "test_the_room_for_the_manifest"),
    (L, '"rights_record": x["rights_record"]})) * len(x.get("files", [0]))', '"rights_record": None})) * len(x.get("files", [0]))', "test_the_room_for_the_manifest"),
    (L, '+ len(encode([x["rights_record"], x["data_use_entry"]]))', "", "test_the_room_for_the_manifest"),
    (L, "400 + 12 * len(f)", "400", "test_the_room_for_the_manifest"),
    # the break hunts of 27 Dec 2026: finalize.py
    (F, "errors = errors or [f\"{k}: {m[k]}", "errors = errors or [] and [f\"{k}: {m[k]}", "test_a_manifest_of_another_definition"),
    (F, '"git_sha": d["git_sha"], "image": d["image"]}\n    errors', '"image": d["image"]}\n    errors', "test_a_manifest_of_another_definition"),
    (F, '"git_sha": d["git_sha"], "image": d["image"]}\n    errors', '"git_sha": d["git_sha"]}\n    errors', "test_a_manifest_of_another_definition"),
    (F, 'mine = {"job_definition_sha256": facts["job_definition_sha256"], ', "mine = {", "test_a_manifest_of_another_definition"),
    (F, "        if not item or (", "        if item and (", "test_the_log_must_be"),
    (F, '(item.size, item.md5) != (x["size_bytes"], x["md5"])', 'item.md5 != x["md5"]', "test_the_log_must_be"),
    (F, '(item.size, item.md5) != (x["size_bytes"], x["md5"])', 'item.size != x["size_bytes"]', "test_the_log_must_be"),
    (F, " and m[3] in written:", ":", "test_no_manifest_beside_a_file"),
    (F, 'if not x["path"].startswith("tasks/")}', "}", "test_no_manifest_beside_a_file"),
    (F, "        elif name not in others:", '        elif name not in others and "COMPLETE" not in name:', "test_no_manifest_beside_a_file"),
    (F, "all(r[k] >= 0 for", "all(True for", "test_a_negative_count"),
    (F, "all(r[k] >= 0 for", "all(r[k] > 0 for", "test_a_negative_count"),
    (F, 'if not isinstance(facts["vanished"], dict):', "if False:", "test_a_fact_in_another_form"),
    (F, "errors += schema.field_errors(end,", "schema.field_errors(end,", "test_a_fact_in_another_form"),
    (F, "errors = [e for k in COPIED for", "errors = [e for k in () for", "test_a_fact_in_another_form"),
    (F, 'not isinstance(facts["classes"], dict) or', "", "test_a_fact_in_another_form"),
    (F, 'if d["approval"] == "human" and facts["approval"] is None:', "if False:", "test_no_manifest_without_the_approval"),
    (F, 'if d["approval"] == "human" and', "if d and", "test_no_manifest_without_the_approval|test_the_manifest_is_accepted"),
    # finalize.py
    (F, "if set(facts) != FACTS:", "if False:", "test_no_manifest_for_what_shouldnt|test_what_batch_counted"),
    (F, 'set(facts["classes"]) != set(d["outputs"]["files"]):', "False:", "test_no_manifest_for_what_shouldnt"),
    (F, 'if "manifest.json" in there:', "if False:", "test_the_manifest_is_created_once"),
    (F, "errors = schema.check_manifest(m, job_id)\n", "errors = []\n", "test_the_manifest_is_created_once"),
    (F, "if m and int(m[1]) in found and", "if m and", "test_no_manifest_for_what_shouldnt"),
    (F, "        elif name not in others:", "        elif False:", "test_no_manifest_for_what_shouldnt"),
    (F, 'if commit["seed"] != seed:', "if False:", "test_no_manifest_for_what_shouldnt"),
    (F, "            verify_commit(io, bucket, d, i, commit)\n", "", "test_no_manifest_when_a_committed_file"),
    (F, 'elif not facts["cancellation"]:', "elif False:", "test_no_manifest_for_an_incomplete_job"),
    (F, "                if differ:", "                if False:", "test_no_manifest_when_a_lost_attempt"),
    (F, 'if f"{OWN}/start.json" not in files:', "if False:", "test_no_manifest_for_what_shouldnt"),
    (F, "set(r) == set(fields)", "True", "test_no_manifest_for_what_shouldnt"),
    (F, 'elif attempt_id in facts["vanished"]:', "elif True:", "test_how_a_lost_attempt_ended"),
    (F, '"class_a_ops": share.class_a,', '"class_a_ops": 0,', "test_the_requests_in_the_manifest"),
    (F, "runs * a + limits.WRITTEN + limits.SPARE,", "runs * a,", "test_the_requests_in_the_manifest"),
    (F, "runs * a + limits.WRITTEN + limits.SPARE,", "a + limits.WRITTEN + limits.SPARE,", "test_the_requests_in_the_manifest"),
    (F, "+ runs * b + limits.WRITTEN + limits.SPARE}", "+ b + limits.WRITTEN + limits.SPARE}", "test_the_requests_in_the_manifest"),
    (F, "silent * share.class_a", "0", "test_the_requests_in_the_manifest"),
    (F, "silent * share.class_b", "0", "test_the_requests_in_the_manifest"),
    (F, '"class_b_ops": share.class_b}', '"class_b_ops": 0}', "test_the_requests_in_the_manifest"),
    (F, 'facts["attempts"] < len(starts)', "False", "test_what_batch_counted"),
    (F, 'd["max_retry_count"] + 1\n', "1\n", "test_the_requests_in_the_manifest"),
    (F, '"max_class_a_ops": requests["class_a_ops"],\n              "max_class_b_ops": requests["class_b_ops"]}', "}", "test_what_batch_counted"),
    (S, "self.stopped = self.stopped or Stop(code, why)", "pass", "test_a_storage_stop_is_final"),
    (S, 'raise self._halt(STORAGE, f"storage still', 'raise Stop(STORAGE, f"storage still', "test_a_storage_stop_is_final"),
    (S, 'raise self._halt(STORAGE, f"{name}: the stored', 'raise Stop(STORAGE, f"{name}: the stored', "test_a_storage_stop_is_final"),
    (S, 'raise self._halt(STORAGE, f"{type(e)', 'raise Stop(STORAGE, f"{type(e)', "test_a_storage_stop_is_final"),
    (F, "if errors := schema.check_manifest(manifest, job):", "if errors := []:", "test_no_manifest_that_the_validator"),
    (F, '"max_objects": len(there) + 3, ', "", "test_no_manifest_for_a_job_over"),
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
        if text.count(old) != 1 and job[1] is not CONTROL:
            return i, f"NOT ONE PLACE ({text.count(old)}): {old!r}"
        p.write_text(text.replace(old, new), encoding="utf-8")
        r = subprocess.run([sys.executable, "-B", "-m", "pytest", "tests/task", "-q", "-x", "--tb=line", "-p", "no:cacheprovider", "--basetemp",
                            str(Path(tmp, "b")), "-k", test.replace("|", " or ")], cwd=tmp, capture_output=True, text=True, timeout=300,
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if job[1] is CONTROL:
            return i, None if r.returncode == 0 else f"THE TESTS FAIL WITHOUT A BREAK (exit {r.returncode}): {r.stdout.splitlines()[-1:]}"
        failed = r.returncode == 1 and re.search(r"\d+ failed", r.stdout) and " error" not in r.stdout.splitlines()[-1]
        return i, None if failed else f"NOT NOTICED by {test} (exit {r.returncode}): {old!r} -> {new!r}"


def main():
    if why := one((-1, CONTROL))[1]:
        print(why)
        return True
    with ThreadPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 6) as pool:
        bad = [(i, why) for i, why in pool.map(one, enumerate(BREAKS)) if why]
    print(*(f"{i}: {why}" for i, why in bad), f"{len(BREAKS) - len(bad)} of {len(BREAKS)} breaks noticed", sep="\n")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
