"""Breaks scripts/archive_pull.py on purpose, one line at a time, and checks that the named test fails each time.

    python tests/archive_pull/mutations.py [workers]        # about a minute; exit 1 if any break goes unnoticed

Each break goes into a temporary copy; the real script is never touched."""
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / "scripts" / "archive_pull.py"
E, H, T = "test_archive_export.py", "test_archive_health.py", "test_archive_transport.py"

# (code, what it becomes, file, test that must fail)
STOPS = "test_a_private_record_that_is_missing_or_unreadable_stops_everything"
EXPORTED = "test_a_file_known_only_by_its_md5_is_never_exported"
BREAKS = [
    # P-0.14 a
    ('if disk_hash(partial) != want:', 'if False:', E, "test_an_object_that_doesnt_match_the_job_manifest_is_refused"),
    ('if disk_hash(partial) != want:', 'if False:', E, "test_the_comparison_reads_the_disk_not_what_was_sent"),
    ('os.chmod(vol.root / rel, 0o444)', 'pass', E, "test_files_are_read_only_and_incoming_is_empty"),
    ('        shutil.rmtree(folder)\n        return entries', '        return entries', E,
     "test_files_are_read_only_and_incoming_is_empty"),
    ('old += b"\\n"', 'pass', E, "test_the_existing_manifest_is_kept"),
    ('if r not in objs and s not in dead]', 'if False]', E, "test_a_file_missing_from_the_bucket_is_refused"),
    ('(lambda: sha) if sha else lambda: reader.fetch(bucket, obj.name, None)', '(lambda: sha)', E,
     "test_an_object_the_manifest_doesnt_list_is_archived_and_reported"),
    ('return Reader(self.stores[tier],', 'return Reader(self.stores[OPEN],', E,
     "test_each_tier_is_read_by_its_own_account_onto_its_own_volume"),
    ('if partners else self.cfg.private_group]', 'if partners else OPEN]', E,
     "test_each_tier_is_read_by_its_own_account_onto_its_own_volume"),
    ('self._receipt(reader, bucket,', 'self._receipt(reader, RESULTS[OPEN],', E,
     "test_restricted_names_stay_off_the_open_volume"),
    # a2
    ('            if not archive_allowed(self.registry, r):', '            if False:', E,
     "test_partner_data_need_a_record_that_allows_archive_copies"),
    ('        if not archive_allowed(self.registry, record): ', '        if False: ', E,
     "test_partner_data_need_a_record_that_allows_archive_copies"),
    ('.get("archive_copies") == "allowed"', '.get("archive_copies") != "not_allowed"', E,
     "test_partner_data_need_a_record_that_allows_archive_copies"),
    ('or d.get("source_id") != record', '', E, "test_rights_records_of_both_kinds"),
    ('if len(partners) > 1:', 'if False:', E, "test_two_partners_in_one_job_are_refused"),
    ('            if records:\n', '            if False:\n', E, "test_partner_data_in_the_open_bucket_is_an_incident"),
    # a3
    ('if not hits and since <= t < until:', 'if False:', E, "test_every_read_is_in_our_log_and_matches_googles"),
    ('if since <= w[2] < until and not w[3]]', 'if False]', E, "test_every_read_is_in_our_log_and_matches_googles"),
    ('key=lambda w: w[1])[:1]:', 'key=lambda w: w[1]):', E, "test_every_read_is_in_our_log_and_matches_googles"),
    ('        append_lines(self.path, base)\n', '', E, "test_the_log_is_written_before_the_read"),
    ('not e.get("ok")])', 'False])', E, "test_the_log_is_written_before_the_read"),
    ('        self.check_drive(self.cfg.volumes[OPEN if tier == OPEN else self.cfg.private_group])\n', '', E,
     "test_restricted_reads_are_logged_on_the_private_volume_or_not_made"),
    ('f.write(b"\\n" if torn else b"")', 'pass', E, "test_a_log_line_cut_short_is_skipped_and_the_next_one_is_kept"),
    # b
    ('self.check_drive(vol)                                                   # still', 'pass  #', E,
     "test_a_drive_swapped_during_the_copy_is_noticed_before_anything_moves"),
    ('if not (target.is_file() and disk_hash(target) == want):', 'if True:', E,
     "test_unplugging_in_the_middle_leaves_nothing_that_looks_complete_and_resumes"),
    ('if not (target.is_file() and disk_hash(target) == want):', 'if not target.is_file():', E,
     "test_a_file_damaged_while_waiting_in_incoming_is_fetched_again"),
    ('        for p in sorted((vol.root / INCOMING).glob("*/commit.json")):', '        for p in []:', E,
     "test_a_crash_at_any_later_step_is_finished_by_the_next_run"),
    ('        for p in sorted((vol.root / INCOMING).glob("*/commit.json")):', '        for p in []:', E,
     "test_a_crash_in_the_middle_of_moving_loose_files_is_finished"),
    ('msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)' if os.name == "nt" else
     'fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)', 'pass', E, "test_two_runs_cant_use_one_volume"),
    ('            except DriveGone:\n                raise\n            except Refused as e:\n                failed',
     '            except Refused as e:\n                failed', E,
     "test_one_bad_job_doesnt_stop_the_others_but_a_missing_drive_does"),
    # d
    ('if d.volume_uuid.upper() != vol.uuid.upper():', 'if False:', E, "test_a_wrong_full_or_unencrypted_drive_is_refused"),
    ('if not d.encrypted:', 'if False:', E, "test_a_wrong_full_or_unencrypted_drive_is_refused"),
    ('if not d.ownership:', 'if False:', E, "test_a_wrong_full_or_unencrypted_drive_is_refused"),
    ('if not d.writable:', 'if False:', E, "test_a_wrong_full_or_unencrypted_drive_is_refused"),
    ('d.free * 10 < need * 11', 'd.free < need', E, "test_room_for_the_job_plus_ten_percent"),
    ('d.get("EncryptionThisVolumeProper") is True', 'True', E, "test_what_diskutil_says_is_read_strictly"),
    ('d.get("CryptoMigrationOn") is not True', 'True', E, "test_what_diskutil_says_is_read_strictly"),
    # f, names, receipts, folders, repository, config
    ('or find_secret(partial))', 'or None)', E, "test_a_secret_never_reaches_the_drive"),
    ('tail = data[-512:]', 'tail = b""', E, "test_a_secret_across_two_blocks_is_found"),
    ('any(p in ("", ".", "..") for p in parts)', 'False', E, "test_a_name_that_could_leave_its_folder_is_refused"),
    ('return unicodedata.normalize("NFC", r).casefold()', 'return r', E, "test_names_the_drive_cant_tell_apart_are_refused"),
    ('if any(old.get(r) != s for r, s in files.items()):', 'if False:', E,
     "test_a_receipt_with_other_hashes_is_an_incident"),
    ('rel = f"{rel}.{sha[:12]}"', 'continue', E, "test_a_growing_folder_fetches_only_what_is_new_and_keeps_old_versions"),
    ('"--branches", "--tags", "--remotes"', '"--all"', E, "test_the_repository_bundle"),
    ('or m.group(1) != g:', 'or False:', E, "test_an_unsafe_config_is_refused"),
    ('partners = sorted({self.cfg.records[r] for r in records})', 'partners = records', E,
     "test_all_records_of_one_partner_share_its_volume"),
    ('if r in self.cfg.records or r.startswith("partner_")})', 'if r in self.cfg.records})', E,
     "test_a_partner_record_missing_from_the_config_is_refused"),
    ('for kind in ("outputs", "logs"):', 'for kind in ("outputs",):', E, "test_the_shared_job_manifest_example"),
    ("if i[\"rights_record\"] is not None and i[\"rights_record\"] not in records:", 'if False:', E,
     "test_a_job_manifest_that_isnt_right_is_refused"),
    ('i["rights_record"] is not None and', '', E, "test_what_else_a_job_manifest_may_hold"),
    ('f["class"] not in ("A", "B", "C")', 'False', E, "test_a_job_manifest_that_isnt_right_is_refused"),
    ('if any((p / ".git").exists() for p in args.config.resolve().parents):', 'if False:', E,
     "test_the_config_stays_outside_git"),
    # two copies
    ('if self.copy is None:\n            return False\n        health', 'if self.copy is None:\n            return True\n        health',
     H, "test_safe_needs_both_copies"),
    ('        bad = self._read_back(vol, todo)\n', '        bad = []\n', H, "test_a_bad_second_copy_is_not_safe"),
    ('        self._verify(vol, todo)\n', '', H, "test_the_copy_is_made_from_verified_files_only"),
    ('                self.copy.put(vol.group, d, [name])', '                pass', H,
     "test_the_manifest_goes_to_the_second_copy_too"),
    ('dir=vol.root / INCOMING', 'dir=None', H,
     "test_restricted_files_are_scrambled_in_the_copy_and_never_leave_their_volume"),
    # c
    ('elif found[0] == sha:', 'elif found[0]:', H,
     "test_a_damaged_file_is_found_and_restored_from_the_second_copy"),
    ('if not (d / rel).is_file() or disk_hash(d / rel) != sha:', 'if not (d / rel).is_file():', H,
     "test_a_damaged_second_copy_never_replaces_anything"),
    ('self.check_drive(vol)       # if the drive', 'pass  #', H, "test_an_unplugged_drive_isnt_damage"),
    ('            if rep.read_errors:\n', '            if False:\n', H, "test_a_read_error_stops_all_writing_to_the_drive"),
    ('rep.copy_differs = [r for r in rels if states[r] != "same"]', 'pass', H,
     "test_the_second_copy_is_compared_with_the_drive"),
    ('rep.copy_unlisted = sorted(there - set(manifest))', 'pass', H, "test_the_second_copy_is_compared_with_the_drive"),
    ('rep.sample_bad = self._read_back(vol, {r: good[r] for r in chosen})', 'pass', H, "test_the_sample_is_really_read"),
    ('len(good), self._unlisted(vol, manifest)', 'len(good), []', H, "test_files_the_manifest_doesnt_list_are_reported"),
    # A-072
    ('            if want in dead:\n                continue\n', '', H, "test_unlisted_and_weekly_objects_are_skipped_too"),
    ('if r not in objs and s not in dead]', 'if r not in objs]', H,
     "test_a_file_already_deleted_from_the_cloud_doesnt_block_the_rest"),
    ('if dead.holds(s, staged(r)) or dead.holds(s, vol.root / r)]:', 'if False]:', H,
     "test_a_request_that_arrives_during_the_copy_is_honoured"),
    ('if dead.holds(s, staged(r)) or dead.holds(s, vol.root / r)]:', 'if False]:', H,
     "test_a_request_that_arrives_after_a_crash_is_honoured_by_the_recovery"),
    ('                if sha in dead:\n', '                if False:\n', H,
     "test_deleted_data_still_on_the_drive_are_reported"),
    ('                    if p.exists():\n                        rep.still_present.append(rel)\n', '', H,
     "test_deleted_data_still_on_the_drive_are_reported"),
    ('raise Refused(f"tombstone {p.name}', 'continue\n            raise Refused(f"tombstone {p.name}', H,
     "test_an_unreadable_tombstone_stops_everything"),
    ('raise yaml.YAMLError("a key is repeated")', 'pass', H, "test_an_unreadable_tombstone_stops_everything"),
    ('    if not registry.is_dir():', '    if False:', H, "test_a_missing_registry_isnt_the_same_as_no_requests"),
    ('o["sha256"].lower() for', 'o["sha256"] for', H, "test_a_tombstone_hash_in_capitals_counts"),
    # A-096
    ('if not private.is_dir():', 'if False:', H,
     "test_a_private_folder_that_isnt_there_stops_everything_even_without_a_request"),
    ('            self._copy_manifest(vol, stored) ', '            pass ', H,
     "test_nothing_comes_back_once_the_manifest_lines_are_gone"),
    ('if d["private_record"] and request not in records:', 'if False:', H,
     "test_a_private_record_that_is_missing_or_unreadable_stops_everything"),
    ('if d["private_record"] and request not in records:', 'if request not in records:', H,
     "test_the_private_volume_must_be_attached_only_once_a_request_has_a_record"),
    ('for request, d in records.items():', 'for request, d in ((r, records[r]) for r in known if r in records):', H,
     "test_a_private_record_that_git_doesnt_name_yet_counts"),
    ('if any((p / ".git").exists() for p in (real, *real.parents)):', 'if False:', H,
     "test_private_records_are_refused_inside_git"),
    ('p.name.endswith(".yaml.tmp")', 'False', H, "test_a_write_that_was_cut_short_is_ignored"),
    ('p.name.endswith(".yaml.tmp")', 'p.name.endswith(".tmp")', H, "test_an_unreadable_tombstone_stops_everything"),
    ('or {"objects", "place_md5"} & set(d):', 'or False:', H, "test_an_unreadable_tombstone_stops_everything"),
    ('deleted += sum(s in dead and', 'deleted += sum(False and', H,
     "test_nothing_comes_back_once_the_manifest_lines_are_gone"),
    ('return whole and not bad', 'return not bad', H, "test_restore_without_the_jobs_own_manifest_isnt_complete"),
    # T0-27: place_md5
    ('or {"objects", "place_md5"} & set(d):', 'or "objects" in d:', H, "test_an_unreadable_tombstone_stops_everything"),
    ('or not all(HEX32.fullmatch(h) for h in md5s):', 'or False:', H, STOPS),
    ('if not isinstance(by_place, list) or', 'if', H, STOPS),
    ('d.get("place_md5", [])', '(d.get("place_md5") or [])', H, STOPS),
    ('o["md5"].lower() for', 'o["md5"] for', H, "test_an_md5_in_capitals_counts"),
    ('md5s = [o["md5"].lower() for o in by_place]', 'md5s = [o["md5"].lower() for o in by_place + d.get("kept", [])]', H,
     "test_a_model_the_agreement_lets_us_keep_is_exported"),
    ('            if dead.meet(None, i.md5): ', '            if False: ', H, EXPORTED),
    ('if dead.holds(s, staged(r)) or dead.holds(s, vol.root / r)]:', 'if s in dead]:', H,
     "test_a_request_by_md5_after_a_crash_is_honoured_by_the_recovery"),
    ('is not True and not dead.holds(s, vol.root / r)}', 'is not True and s not in dead}', H,
     "test_a_growing_folder_isnt_sent_to_the_second_copy_either"),
    ('if dead.md5s and p.is_file() and dead.meet(sha, found[1]):', 'if False:', H,
     "test_both_copies_of_a_file_known_only_by_its_md5_are_reported"),
    ('if dead.md5s and p.is_file() and dead.meet(sha, found[1]):', 'if False:', H,
     "test_a_file_on_the_drive_known_only_by_its_md5_isnt_sent_to_the_second_copy"),
    ('            if now_dead.holds(sha, d / rel):', '            if False:', H,
     "test_the_monthly_check_doesnt_repair_a_file_known_only_by_its_md5"),
    ('                elif manifest[rel] in dead: ', '                elif False: ', H,
     "test_the_monthly_check_doesnt_repair_a_file_known_only_by_its_md5"),
    ('            dead.meet(s, job.md5.get(r))\n            dead.meet(s, objs', '            dead.meet(s, objs', H,
     "test_after_the_deletion_the_job_manifests_md5_explains_what_is_missing"),
    ('            dead.meet(s, objs[r].md5 if r in objs else None)\n', '', H, EXPORTED),
    ('        for r, s in job.files.items():\n            dead.meet(s, job.md5.get(r))\n', '', H,
     "test_after_the_deletion_the_job_manifests_md5_explains_what_is_missing"),
    ('for r, s in want.items() if dead.md5s else ():', 'for r, s in ():', H, EXPORTED),
    ('if dead.holds(sha, drive / rel):', 'if sha in dead:', H,
     "test_restore_doesnt_bring_back_a_file_known_only_by_its_md5"),
    ('bool(self.md5s) and path.is_file()', 'path.is_file()', H, "test_md5s_are_read_only_when_a_request_needs_them"),
    # status, g
    ('age >= REMIND_DAYS', 'age > REMIND_DAYS', H, "test_status_with_and_without_the_drive"),
    ('- dt.timedelta(days=DEADLINE_DAYS) - today', '- today', H, "test_status_with_and_without_the_drive"),
    ('+ dt.timedelta(days=retention_days)', '', H, "test_clean_up_refuses_everything_else"),
    ('elif not p.is_file() or disk_hash(p) != sha:', 'elif False:', H, "test_clean_up_refuses_everything_else"),
    ('elif o.md5 and disk_hash(p, "md5") != o.md5:', 'elif False:', H, "test_clean_up_refuses_everything_else"),
    ('                elif self.copy is None:', '                elif False:', H, "test_clean_up_refuses_everything_else"),
    ('for r, (s, _) in sound.items()})) if sound else set()', 'for r, (s, _) in sound.items()})) if False else set()', H,
     "test_clean_up_refuses_everything_else"),
    ('elif sha is None or listed.get(short, sha) != sha:', 'elif sha is None:', H,
     "test_clean_up_compares_the_drive_with_the_jobs_own_manifest"),
    # h
    ('if not p.is_file() or disk_hash(p) != sha:\n                p.unlink', 'if False:\n                p.unlink', H,
     "test_restore_notices_a_bad_file"),
    ('if s not in dead and todo.get(base + r) != s]', 'if False]', H, "test_restore_checks_the_jobs_own_manifest"),
    ('            if dead.holds(sha, drive / rel):\n                deleted += 1\n                continue\n', '', H,
     "test_restore_doesnt_bring_deleted_data_back"),
    ('if any(os.path.samefile(p, drive) for p in (near, *near.parents)):', 'if False:', H,
     "test_restore_refuses_an_unsafe_folder"),
    ('if any((p / ".git").exists() for p in (near, *near.parents)):', 'if False:', H,
     "test_restore_refuses_an_unsafe_folder"),
    # T0-29: the plan's layout
    ('JOBS, REPORTS, LEDGER = "results/", "results/ci/"', 'JOBS, REPORTS, LEDGER = "", "ci/"', E,
     "test_no_jobs_is_said_aloud"),
    ('JOBS, REPORTS, LEDGER = "results/", "results/ci/"', 'JOBS, REPORTS, LEDGER = "results/", "ci/"', E,
     "test_the_plans_layout_end_to_end"),
    ('NOT_JOBS = {"ci", "ledger", "results"}', 'NOT_JOBS = {"ci"}', E, "test_whatever_is_at_an_unknown_place_is_reported"),
    ('job_id in NOT_JOBS:', 'False:', E, "test_a_folder_of_the_plan_is_never_a_job"),
    ('if JOB_ID.fullmatch(j) and j not in NOT_JOBS)', 'if j not in NOT_JOBS)', E,
     "test_whatever_is_at_an_unknown_place_is_reported"),
    ('in [prefix + x for x in objects] + [', 'in [', E,
     "test_whatever_is_at_an_unknown_place_is_reported"),
    (' + [f"{prefix}{x}/" for x in folders]:', ':', E,
     "test_whatever_is_at_an_unknown_place_is_reported"),
    ('if x == JOBS or x.endswith', 'if x.endswith', E,
     "test_the_restricted_bucket_holds_only_jobs_and_receipts"),
    ('and any(p.startswith(x) for p in read):', 'and False:', E,
     "test_the_config_can_add_a_weekly_source_but_not_drop_one"),
    ('                    look.append(x) ', '                    pass ', E,
     "test_whatever_is_at_an_unknown_place_is_reported"),
    ('[f"{RECEIPTS}/"] * (tier == RESTRICTED)', '[]', E,
     "test_the_restricted_bucket_holds_only_jobs_and_receipts"),
    ('[f"{RECEIPTS}/"] * (tier == RESTRICTED)', '[LEDGER]', E,
     "test_the_restricted_bucket_holds_only_jobs_and_receipts"),
    ('read += [w["prefix"] for w in self.cfg.weekly if w["bucket"] == bucket]', 'read += [REPORTS, LEDGER]', E,
     "test_the_config_can_add_a_weekly_source_but_not_drop_one"),
    ('for w in self.cfg.weekly if w["bucket"] == bucket]', 'for w in self.cfg.weekly]', E,
     "test_a_source_in_another_bucket_doesnt_make_a_place_known"),
    ('weekly += [w for w in raw.get("weekly") or [] if w not in weekly]', 'weekly = raw.get("weekly") or weekly', E,
     "test_the_config_can_add_a_weekly_source_but_not_drop_one"),
    ('or [] if w not in weekly]', 'or []]', E,
     "test_the_config_can_add_a_weekly_source_but_not_drop_one"),
    ('failed, jobs = self.misplaced(reader, tier),', 'failed, jobs = 0,', E, "test_whatever_is_at_an_unknown_place_is_reported"),
    ('bad = self.misplaced(self.reader(OPEN), OPEN)', 'bad = 0', E, "test_whatever_is_at_an_unknown_place_is_reported"),
    ('        self.misplaced(store, tier)\n', '', E, "test_whatever_is_at_an_unknown_place_is_reported"),
    ('return "EMPTY" if not objs else', 'return', E, "test_an_empty_weekly_source_is_never_safe"),
    ('return "EMPTY" if not objs else', 'return "EMPTY" if not entries else', E, "test_an_empty_weekly_source_is_never_safe"),
    ('if not o.name.endswith("/")]', ']', E, "test_an_empty_weekly_source_is_never_safe"),
    ('bad += state == "EMPTY"', 'pass', E, "test_an_empty_weekly_source_is_never_safe"),
    ('"DELETED" if not entries else "SAFE" if both', '"SAFE" if both', E,
     "test_a_weekly_source_deleted_on_request_isnt_safe_either"),
    ('        if not objs:\n            raise', '        if False:\n            raise', E, "test_no_jobs_is_said_aloud"),
    ('        if not jobs:\n', '        if False:\n', E, "test_no_jobs_is_said_aloud"),
    ('                unfinished += 1\n', '', E, "test_no_jobs_is_said_aloud"),
    ('return 1 if archive.weekly() else 0', 'archive.weekly()\n        return 0', E, "test_the_commands_exit_codes"),
    ('return 1 if state == "EMPTY" else 0', 'return 0', E, "test_the_commands_exit_codes"),
    ('rel, uri = f"04_cloud/results/{job_id}/{short}"', 'rel, uri = f"04_cloud/results/{o.name}"', H,
     "test_clean_up_lists_only_objects_with_two_verified_copies"),
    ('if o["name"] != prefix])', '])', T, "test_cloud_storage_calls"),
    # transport
    ('page = d.get("nextPageToken")', 'page = None', T, "test_cloud_storage_calls"),
    ('"ifGenerationMatch": 0', '"x": 0', T, "test_cloud_storage_calls"),
    ("urllib.parse.quote(name, safe='')", "urllib.parse.quote(name)", T, "test_cloud_storage_calls"),
    ('            if left:  ', '            if False:  ', T, "test_cloud_storage_errors_are_refusals"),
    ('self._clock() - self._at > 40 * 60', 'False', T, "test_tokens_are_impersonated_renewed_and_never_on_a_command_line"),
    ('new.remove_header("Authorization")', 'pass', T, "test_an_image_is_pulled_archived_and_restored"),
    ('                if sha(d) != d:', '                if False:', T, "test_a_wrong_image_is_refused"),
    ('!= [top]:', '== []:', T, "test_a_wrong_image_is_refused"),
    ('        if group not in self.crypt:\n            raise Refused(f"no pass', '        if False:\n            raise Refused(f"no pass',
     T, "test_restricted_data_are_never_sent_without_a_key"),
    ('if len(stored) != len(readable):', 'if False:', T, "test_a_wrong_or_shared_passphrase_is_refused"),
    ('if copy.is_empty(g):', 'if False:', T, "test_the_first_passphrase_of_a_group_is_asked_twice"),
    ('if copy.is_empty(g):', 'if True:', T, "test_the_first_passphrase_of_a_group_is_asked_twice"),
    ('if len(given[g]) < MIN_PASSPHRASE:', 'if False:', T, "test_the_first_passphrase_of_a_group_is_asked_twice"),
    ('if len(set(given.values())) != len(given):', 'if False:', T, "test_a_wrong_or_shared_passphrase_is_refused"),
    ('states.get(rel, "differs")', 'states.get(rel, "same")', T, "test_a_file_rclone_doesnt_report_isnt_called_the_same"),
    ('if p.returncode not in ok:', 'if False:', T, "test_a_failed_rclone_is_a_refusal"),
    ('self.tokens[OPEN if group == OPEN else RESTRICTED]()', 'self.tokens[OPEN]()', T, "test_rclone_round_trip"),
]


def try_one(job):
    n, (old, new, file, test) = job
    source = SCRIPT.read_text(encoding="utf-8")
    if source.count(old) != 1:
        return f"NOT APPLIED ({source.count(old)} matches): {old!r}"
    with tempfile.TemporaryDirectory(prefix="strathe_mut_", ignore_cleanup_errors=True) as d:
        broken = Path(d) / "archive_pull.py"
        broken.write_text(source.replace(old, new), encoding="utf-8")
        compile(broken.read_text(encoding="utf-8"), "broken", "exec")
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "--basetemp",
                            str(Path(d) / "t"), f"{HERE / file}", "-k", test], capture_output=True, text=True,
                           env={**os.environ, "ARCHIVE_PULL_SCRIPT": str(broken), "PYTHONDONTWRITEBYTECODE": "1"})
    if r.returncode != 1 or " failed" not in r.stdout or " error" in r.stdout.splitlines()[-1]:
        return f"NOT NOTICED by {test} (exit {r.returncode}): {old!r}"
    return None


if __name__ == "__main__":
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else max(1, (os.cpu_count() or 2) // 2)
    with ThreadPoolExecutor(workers) as pool:
        problems = [p for p in pool.map(try_one, enumerate(BREAKS)) if p]
    print("\n".join(problems + [f"{len(BREAKS) - len(problems)} of {len(BREAKS)} breaks noticed"]))
    sys.exit(1 if problems else 0)
