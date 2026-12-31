# physics log

Implementation packages, newest last: date, task ID, files changed, problem, tests added, test results (summary lines), limitations, dependencies, plan references.

## 2026-12-26 · T0-15A · Partner deletion script (branch `agent/physics-t0-15a`)

**Problem.** Plan §2d (A-072) promises a partner that their data can be deleted everywhere, and nothing did it. This is the code for
step 14, tested on a made-up partner and fakes. **It has never touched a real bucket, drive, key or coordinator, and it can't yet:** the
command line only does dry runs on folders, and refuses `--execute`.

**Files changed** (all new, except this log)
- `scripts/archive/delete_partner.py`: the request and its approval, finding, the deletion order, the tombstone, claims, bundles.
- `tests/delete_partner/test_delete_partner.py`: 173 tests, with the fake buckets, drive, cloud copy, keys and coordinator.

**How it follows §2d**
- **Request:** does nothing without a request file and an approval that names the request's SHA-256. Both are refused inside a Git tree.
- **Finding:** from the dataset's hashes forward through the manifests, then a scan of every place by hash, by the partner's own volume or
  prefix, and by job folder (logs, checkpoints, unfinished attempts).
- **Order:** registry `WITHDRAWN` and jobs cancelled; tombstone, then claims; buckets; drive; cloud copy (key, then ciphertext); Mac and
  PC; custodian; then every place again in one pass. Only a clean pass gives `CLOSED`. Anything else is `DELETION_PENDING`.
- **Fails closed:** a place that is missing from the list stops it before it starts. One that is unreachable, refuses, or holds an object
  that can't be identified keeps the request open.

**Tests** (PC, exploratory; Python 3.14.6, pytest 9.1.1, PyYAML 6.0.3)
- `python -m pytest tests/delete_partner -q`, in two halves run side by side: 96 + 77 = 173 passed, 0 failed, 0 skipped
- `python -m pytest proofs -q`: 231 passed. `python proofs/stats_lint.py`: ok, 0 not in the baseline. `plan_manifest.py`: ok
- `calibration/` is untouched, so its suite wasn't run. GitHub's check doesn't run `tests/delete_partner`: this PR needs the
  statistician's independent run (review log, 26 Dec).

**P-0.15, part by part.** Nothing here passes P-0.15: that is T0-15, on the real systems.

| Part | Tested here, on fakes | Left for T0-15 |
|---|---|---|
| (a) finding | Chains of 30 jobs; a planted copy in each of the 11 places | Real manifests, and a scan of each real place |
| (b) nothing left, key gone | Hidden versions, soft-deleted objects, snapshots, surviving keys | Real listings; the volume; the password manager |
| (c) doesn't come back | A stand-in for the check and the export, written from §2d | The same with T0-14A's `archive_pull.py` |
| (d) no data values | Only IDs, hashes, dates and fixed words fit in a tombstone | A scan of the real one |
| (e) claims and bundles | Claims in a copy of the ledger's format; bundles by a function that the procedure doesn't call yet | The real bundle schema (data), then the call |
| (f) drive unplugged | Each of the 12 places out of reach, in turn | The real drive |
| (g) refused at upload | **Not covered.** This script uploads nothing | Whoever writes the upload job (T0-11 or T0-13) |

Also for T0-15: adapters for the buckets, drive, cloud copy, keys, custodian and coordinator, then `--execute`.

**Decisions needed**
1. **Owner, before any real request: tombstones and a public repository contradict each other.** §2d puts a partner's file hashes in
   `data_registry/deletions/`, which is in Git. A-082 keeps a partner's hashes and counts out of Git. If the agreement forbids keeping
   hashes, Git's history would keep them anyway. The script only writes the file; it commits nothing. Until this is settled, no real
   tombstone should be committed.
2. **Owner: `MANIFEST.sha256` lists the partner's file names and hashes,** on the drive and in its encrypted copies in the cloud (T0-01).
   §2d doesn't say whether they go. The script leaves them.
3. **Orchestrator, my readings of §2d, each easy to change:**
   - A partner job's own manifest is deleted with its folder, even if its class C model is kept, because class D survives only "as a
     tombstone". The kept model then has no manifest.
   - With class C `keep`, a job that used only the kept model keeps its files, but its claims are withdrawn.
   - The order is strict, so an unplugged drive also holds up the cloud copy, the Mac and the PC.
   - Only a whole partner can be deleted, because all of a partner's data share one volume and one key.
   - A registry record that says `not_agreed` for fitted models stops the script. The agreement has to be settled first.
4. **The name.** The plan calls this `scripts/delete_dataset.py`; the registry says `scripts/archive/delete_partner.py`. I used the registry's.

**Limitations**
- It can't find a copy that was changed, compressed or packed in an archive, unless a manifest lists it or it is in a scanned job folder
  or the partner's own storage.
- Every copy of a listed file goes, everywhere. A common file such as a licence text should be left out of `objects`. Empty files are ignored.
- The approval is a file, so it can be forged. The real gate is that only the owner can enable `sa-deletion`.
- Claims are found by job ID or full SHA-256. A shortened hash isn't seen, nor is a claim that rests only on another claim.
- §2d says nothing about `uncertainty.predictive`, so `withdraw_bundle` leaves it. `validation_status` already blocks customer claims.
- Two runs at the same time aren't prevented.

**Dependencies on other agents**
- **statistician (T0-14A):** skip every `sha256` under `objects`, in `DELETION_PENDING` tombstones as well as `CLOSED` ones. Don't skip those
  under `kept`: they are models the agreement lets us keep. `objects` is empty if the agreement forbids hashes. Ignore `*.yaml.tmp`, a
  write that was cut short. `md5` and `class` are extra fields.
- **platform (T0-10, T0-11):** a job manifest needs `job_id`, `data_rights_record_ids`, `inputs`, `outputs` and `logs`, each file with its
  `sha256`, and each output with a `class` (A, B or C) and preferably an `md5`. Cloud Storage lists MD5 and not SHA-256, and `sa-deletion`
  can't read contents, so an object without either hash can't be cleared. The coordinator must be able to list every job that ever named a
  record or an input, unfinished ones included.
- **data (T0-03, T0-05):** reads `source_id`, `state` and `fitted_models_on_withdrawal` of partner records (PR 124), and the ledger's
  `### <ID>` and `**Status:**` lines.

**Rule 7: what I broke, and what failed.** Each row is one change to the script, in a throwaway copy, with the whole test file run
on it. All 109 are caught, and each of the 173 tests failed for at least one. The first run missed six, which four request-field tests and two
others then had to be tightened to catch; the script didn't change between the runs.

| Broken | Failed |
|---|---|
| approval hash not compared | `test_a_bad_approval_is_refused[{'request_sha256': '00000000000000000000000000000000000000000000` and 1 more |
| approval id not compared | `test_a_bad_approval_is_refused[{'request_id': 'del_20270201_02'}]` |
| missing approval file not checked | `test_a_request_changed_after_approval_is_refused` and 1 more |
| git tree not checked | `test_a_request_inside_a_git_tree_is_refused` |
| repeated keys accepted | `test_a_repeated_key_is_refused` |
| dates not ordered | `test_a_bad_request_is_refused[requested_on-2027-02-04]` and 2 more |
| approved_by may be blank | `test_a_bad_approval_is_refused[{'approved_by': ''}]` |
| deadline accepts bool and float | `test_a_bad_request_is_refused[deadline_days-True]` and 3 more |
| deadline ignored | `test_the_deadline_comes_from_the_agreement` |
| field list not checked | `test_a_bad_request_is_refused[objects-[{'sha256': '153a0aac4c940c990338bff6646_2]` and 12 more |
| request fields unchecked: ids | `test_a_bad_request_is_refused[request_id-del_acme_01]` |
| partner unchecked | `test_a_bad_request_is_refused[partner-partner]` |
| source_ids unchecked | `test_a_bad_request_is_refused[source_ids-[]]` and 1 more |
| requested_by unchecked | `test_a_bad_request_is_refused[requested_by- ]` |
| reason unchecked | `test_a_bad_request_is_refused[reason_category-they were angry]` |
| class_c unchecked | `test_a_bad_request_is_refused[class_c-not_agreed]` and 1 more |
| booleans unchecked | `test_a_bad_request_is_refused[hashes_may_be_kept-1]` and 1 more |
| object hashes unchecked | `test_a_bad_request_is_refused[objects-[{'sha256': 'AAAAAAAAAAAAAAAAAAAAAAAAAAA]` and 1 more |
| object md5 unchecked | `test_a_bad_request_is_refused[objects-[{'sha256': '153a0aac4c940c990338bff6646_1]` |
| classes unchecked | `test_a_bad_request_is_refused[classes-{'9372c470eeadd5ecd9c3c74c2b3cb633f8e2f2]` |
| not_partner_data unchecked | `test_a_bad_request_is_refused[not_partner_data-['x']]` |
| overlap unchecked | `test_a_bad_request_is_refused[classes-{'153a0aac4c940c990338bff6646fb73fee1053]` and 1 more |
| bad calendar date | `test_a_bad_request_is_refused[requested_on-2027-02-30]` |
| empty file matched | `test_an_empty_file_is_nobodys` and 1 more |
| registry: withdrawn not needed | `test_the_registry_must_agree[change0-WITHDRAWN]` |
| registry: class C not compared | `test_the_registry_must_agree[change1-class_c]` |
| registry: part of a partner accepted | `test_part_of_a_partners_data_cant_be_deleted_alone` |
| registry: record id unchecked | `test_the_registry_must_agree[change2-malformed]` |
| trace: one step only | `test_derived_objects_are_found_from_the_manifests_alone` and 1 more |
| trace: record names ignored | `test_an_unexplained_input_must_be_settled` |
| trace: kept model spreads the taint | `test_derived_objects_are_found_from_the_manifests_alone` and 3 more |
| trace: a job naming the partner always counts | `test_a_job_that_names_the_partner_only_through_a_kept_model_keeps_its_files` |
| trace: C wins over B | `test_delete_wins_when_manifests_disagree` |
| trace: unclassified taken as C | `test_an_output_without_a_class_must_be_settled` |
| trace: class delete ignored | `test_class_c_delete_takes_the_models_and_what_was_built_on_them` |
| trace: classes in request ignored | `test_an_output_without_a_class_must_be_settled` |
| trace: unexplained inputs ignored | `test_an_unexplained_input_must_be_settled` |
| trace: not_partner_data ignored | `test_an_unexplained_input_must_be_settled` |
| trace: downstream claims missed | `test_derived_objects_are_found_from_the_manifests_alone` and 4 more |
| trace: duplicate job ids accepted | `test_a_manifest_it_cant_use_stops_everything[<lambda>6]` |
| manifest lists unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>0]` and 1 more |
| manifest entries unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>3]` and 2 more |
| manifest job id unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>2]` |
| logs not counted | `test_derived_objects_are_found_from_the_manifests_alone` and 1 more |
| scan: md5 ignored | `test_a_planted_copy_in_no_manifest_is_found_everywhere[strathe-archive-open]` and 1 more |
| scan: owner ignored | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 34 more |
| scan: kept in volume not seen | `test_a_kept_model_in_the_partners_volume_stops_its_destruction` and 1 more |
| scan: job folders ignored | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 30 more |
| scan: job folder at bucket root ignored | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 30 more |
| scan: guesses a kept model | `test_a_kept_model_that_cant_be_recognised_is_never_deleted_by_guess` |
| scan: unidentified ignored | `test_an_object_with_no_hash_blocks_closing` and 1 more |
| scan: md5-only objects trusted | `test_md5_is_enough_only_if_every_hash_has_one` |
| key left in place | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 45 more |
| key after the ciphertext | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 45 more |
| state: key not checked | `test_a_key_that_survives_keeps_the_request_open[archive-drive]` and 2 more |
| state: remains not checked | `test_a_bucket_with_soft_delete_on_never_counts_as_clear` and 2 more |
| clear: trusts the deletion | `test_a_bucket_with_soft_delete_on_never_counts_as_clear` |
| clear: found hashes not recorded | `test_an_unlisted_file_in_the_partners_volume_is_hunted_elsewhere_too` and 3 more |
| clear: tombstone after deletion | `test_a_hash_is_in_the_tombstone_on_disk_before_its_copy_is_deleted` |
| unavailable taken as clear | `test_claims_are_withdrawn_before_the_first_deletion` and 15 more |
| refusal by a place taken as clear | `test_a_bucket_that_refuses_is_reported` |
| missing place accepted | `test_leaving_a_place_out_is_refused[strathe-data-open]` and 11 more |
| custodian not required | `test_leaving_a_place_out_is_refused[custodian]` |
| custodian always required | `test_the_custodian_is_needed_only_for_sealed_data` |
| order: cloud copy before drive | `test_the_order_of_everything` |
| order: carries on past a pending place | `test_claims_are_withdrawn_before_the_first_deletion` and 11 more |
| no second pass | `test_a_copy_that_appears_during_the_run_stops_it_closing` |
| jobs not cancelled | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 75 more |
| still running ignored | `test_a_job_that_wont_stop_blocks_the_deletion` |
| new jobs ignored | `test_a_job_that_starts_meanwhile_blocks_the_deletion` |
| coordinator not asked | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 35 more |
| coordinator down ignored | `test_no_coordinator_no_deletion` |
| old objects forgotten | `test_a_kept_model_in_the_partners_volume_stops_its_destruction` and 20 more |
| old jobs forgotten | `test_a_place_out_of_reach_keeps_the_request_pending[strathe-data-open]` and 3 more |
| old kept forgotten | `test_a_place_out_of_reach_keeps_the_request_pending[strathe-data-open]` and 12 more |
| tombstone not checked | `test_nothing_else_fits_in_a_tombstone[{'note': 'x'}]` and 17 more |
| fullmatch loosened | `test_nothing_else_fits_in_a_tombstone[{'jobs': ['a b']}]` and 2 more |
| unreadable tombstone skipped | `test_an_unreadable_tombstone_stops_everything[del_20270101_01.yaml-a: [\n]` |
| stray file in deletions skipped | `test_an_unreadable_tombstone_stops_everything[notes.txt-x]` |
| tombstone name unchecked | `test_a_tombstone_under_another_name_is_refused` |
| write not atomic | `test_a_write_cut_short_leaves_the_old_tombstone` |
| ids renumbered | `test_object_ids_never_change` |
| kept listed as deleted | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 59 more |
| closed reopens on unplugged drive | `test_an_unplugged_drive_doesnt_reopen_a_closed_request` |
| closed always reopens | `test_the_archive_check_can_skip_everything_deleted_and_nothing_else` and 1 more |
| closed never reopens | `test_data_that_reappear_are_deleted_again_and_recorded` and 1 more |
| reused id accepted | `test_an_id_already_used_by_another_partner_is_refused` |
| closed without hashes re-run | `test_an_agreement_that_forbids_hashes` |
| hashes kept against the agreement | `test_an_agreement_that_forbids_hashes` |
| ledger not marked | `test_claims_are_withdrawn_before_the_first_deletion` and 2 more |
| all claims marked | `test_every_dependent_claim_is_withdrawn_and_no_other` |
| job id matched by prefix | `test_the_tombstone_keeps_ids_hashes_and_dates_only` and 2 more |
| cited outside a claim accepted | `test_a_ledger_it_cant_mark_stops_everything[cited outside a claim]` |
| claim without status accepted | `test_a_ledger_it_cant_mark_stops_everything[no status]` and 1 more |
| bundle validation stays | `test_a_bundle_whose_validation_relied_on_the_data` |
| bundle capability stays | `test_a_bundle_whose_validation_relied_on_the_data` |
| bundle under delete stays | `test_a_bundle_built_from_the_data_under_delete_is_withdrawn_and_its_recipients_told` |
| bundle: always withdrawn | `test_a_bundle_built_from_the_data_under_delete_is_withdrawn_and_its_recipients_told` |
| message before closing | `test_the_message_is_written_only_once_it_is_all_done` |
| message without Google's schedule | `test_the_message_is_written_only_once_it_is_all_done` |
| folder: missing is empty | `test_a_folder_that_isnt_there_or_cant_be_read_isnt_empty` |
| folder: unreadable file skipped | `test_a_folder_that_isnt_there_or_cant_be_read_isnt_empty` |
| folder: deletes a changed file | `test_a_file_that_changed_since_the_scan_isnt_deleted` |
| folder: doesn't delete | `test_the_folder_adapter_finds_and_deletes_one_copy` and 1 more |
| command executes | `test_the_command_wont_execute_or_run_without_approval` |
| dry run writes | `test_a_dry_run_changes_nothing` and 1 more |
| dry run hides what it skipped | `test_a_dry_run_changes_nothing` and 1 more |
| dry run prints names | `test_a_dry_run_changes_nothing` |
| a bucket is missing from the list | `test_class_c_delete_takes_the_models_and_what_was_built_on_them` and 160 more |

**Plan references.** §2c (accounts, buckets, job manifest), §2d, §2e (A-079, A-082), §3 (statuses), §12; P-0.15; A-072, A-084, A-085, A-091.

### T0-15A, review of `ca274ad` and A-096 (2026-12-26)
This replaces the package above wherever they differ: its counts, its break table, and what it says about the manifest format and the tombstone.

**Finding 1 (high), files that aren't the partner's.** A hash in `not_partner_data` is never hunted or recorded, even if a manifest lists it.
A file known only by its place is deleted there. If its hash is also elsewhere, the run refuses before changing anything, until the request
lists the hash in `objects` or `not_partner_data`. If that place was out of reach at the start, the run stops at that place instead. The dry
run and `execute` share one survey, and a test compares the dry run's list with what the run deleted. All three of the review's cases are tested.

**Finding 2 (medium), job manifests.** The agreed format is read, and the review's example is a test. A record under `inputs` that isn't in
`data_rights_record_ids` is refused. The request's `classes` field is gone, because every output now has a class.

**A-096.** The full record goes to `--private DIR`, which must exist and be outside Git. The Git file has the eight agreed fields only.
- Order: private record, Git file, deletion. A private record that is missing or unreadable stops the run.
- If hashes may not be kept, the private record exists while the request is pending, because the archive check needs it, and is removed at
  closing. `private_record` is then `false`. **For the reviewer:** this is my reading of A-096 for the pending period.
- The partner's lines leave every `MANIFEST.sha256` and every old copy in `_manifests/`; other lines stay byte for byte. The request has a
  new required field, `manifest_prefixes`, because a line is recognised by its path or by a deleted hash. A copy named after its hash is renamed.

**For the statistician (T0-14A):** at `598e2f1`, `load_tombstones` reads `objects` from the Git file. It must read the private record.
**For T0-15:** the real adapters must implement `manifests()` and `replace_manifest()`.

**Tests.** `tests/delete_partner`: 219 passed, 0 failed, 0 skipped. `proofs`: 225 passed and 6 errors (Windows `PermissionError`, all shown
ones in `test_p0_2.py`) while two other test runs were going; `test_p0_2.py` alone, with its own temp folder, then passed in full.
`agent_tasks.py check`: ok. `calibration/` is untouched and wasn't run. Only fakes and synthetic files were used.

**What I broke, and what failed.** 148 breaks, all caught, and every test failed for at least one. Six weren't caught at first, which five
new or tighter tests fixed. Some breaks ran against part of the suite, so "more" is a minimum.

| Broken | Failed |
|---|---|
| approval hash not compared | `test_a_bad_approval_is_refused[{'request_sha256': '0000000000000000000000000000000000000000000000000000000000000000'}]` |
| approval id not compared | `test_a_bad_approval_is_refused[{'request_id': 'del_20270201_02'}]` |
| missing approval file not checked | `test_a_request_changed_after_approval_is_refused` |
| git tree not checked | `test_a_request_inside_a_git_tree_is_refused` |
| repeated keys accepted | `test_a_repeated_key_is_refused` |
| dates not ordered | `test_a_bad_request_is_refused[requested_on-2027-02-04]` and 2 more |
| approved_by may be blank | `test_a_bad_approval_is_refused[{'approved_by': ''}]` |
| deadline accepts bool and float | `test_a_bad_request_is_refused[deadline_days-True]` and 3 more |
| deadline ignored | `test_the_deadline_comes_from_the_agreement` |
| field list not checked | `test_a_bad_request_is_refused[objects-[{'sha256': '153a0aac4c940c990338bff6646_2]` and 13 more |
| request fields unchecked: ids | `test_a_bad_request_is_refused[request_id-del_acme_01]` |
| partner unchecked | `test_a_bad_request_is_refused[partner-partner]` |
| source_ids unchecked | `test_a_bad_request_is_refused[source_ids-[]]` and 1 more |
| requested_by unchecked | `test_a_bad_request_is_refused[requested_by- ]` |
| reason unchecked | `test_a_bad_request_is_refused[reason_category-they were angry]` |
| class_c unchecked | `test_a_bad_request_is_refused[class_c-not_agreed]` and 1 more |
| booleans unchecked | `test_a_bad_request_is_refused[hashes_may_be_kept-1]` and 1 more |
| object hashes unchecked | `test_a_bad_request_is_refused[objects-[{'sha256': 'AAAAAAAAAAAAAAAAAAAAAAAAAAA]` and 1 more |
| object md5 unchecked | `test_a_bad_request_is_refused[objects-[{'sha256': '153a0aac4c940c990338bff6646_1]` |
| not_partner_data unchecked | `test_a_bad_request_is_refused[not_partner_data-['x']]` |
| bad calendar date | `test_a_bad_request_is_refused[requested_on-2027-02-30]` |
| empty file matched | `test_an_empty_file_is_nobodys` |
| registry: withdrawn not needed | `test_the_registry_must_agree[change0-WITHDRAWN]` |
| registry: class C not compared | `test_the_registry_must_agree[change1-class_c]` |
| registry: part of a partner accepted | `test_part_of_a_partners_data_cant_be_deleted_alone` |
| registry: record id unchecked | `test_the_registry_must_agree[change2-malformed]` |
| trace: unexplained inputs ignored | `test_an_unexplained_input_must_be_settled[under their record]` |
| trace: downstream claims missed | `test_derived_objects_are_found_from_the_manifests_alone` |
| trace: duplicate job ids accepted | `test_a_manifest_it_cant_use_stops_everything[<lambda>15]` |
| manifest lists unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>0]` |
| manifest job id unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>2]` |
| scan: md5 ignored | `test_a_planted_copy_in_no_manifest_is_found_everywhere[strathe-archive-open]` |
| scan: owner ignored | `test_keep_deletes_exactly_the_data_and_what_contains_it` |
| scan: kept in volume not seen | `test_a_kept_model_in_the_partners_volume_stops_its_destruction` |
| scan: job folders ignored | `test_keep_deletes_exactly_the_data_and_what_contains_it` |
| scan: job folder at bucket root ignored | `test_keep_deletes_exactly_the_data_and_what_contains_it` |
| scan: guesses a kept model | `test_a_kept_model_that_cant_be_recognised_is_never_deleted_by_guess` |
| scan: unidentified ignored | `test_an_object_with_no_hash_blocks_closing` |
| key left in place | `test_keep_deletes_exactly_the_data_and_what_contains_it` |
| key after the ciphertext | `test_keep_deletes_exactly_the_data_and_what_contains_it` |
| state: key not checked | `test_a_key_that_survives_keeps_the_request_open[archive-drive]` |
| unavailable taken as clear | `test_claims_are_withdrawn_before_the_first_deletion` |
| refusal by a place taken as clear | `test_a_bucket_that_refuses_is_reported` |
| missing place accepted | `test_leaving_a_place_out_is_refused[strathe-data-open]` and 11 more |
| custodian not required | `test_leaving_a_place_out_is_refused[custodian]` |
| custodian always required | `test_the_custodian_is_needed_only_for_sealed_data` |
| order: cloud copy before drive | `test_the_order_of_everything` |
| order: carries on past a pending place | `test_a_bucket_with_soft_delete_on_never_counts_as_clear` |
| no second pass | `test_a_copy_that_appears_during_the_run_stops_it_closing` |
| jobs not cancelled | `test_the_archive_check_can_skip_everything_deleted_and_nothing_else` and 21 more |
| still running ignored | `test_a_job_that_wont_stop_blocks_the_deletion` |
| new jobs ignored | `test_a_job_that_starts_meanwhile_blocks_the_deletion` |
| coordinator not asked | `test_keep_deletes_exactly_the_data_and_what_contains_it` |
| old objects forgotten | `test_a_shared_file_is_asked_about_and_never_hunted[config_in_a_job_folder]` |
| old jobs forgotten | `test_a_place_out_of_reach_keeps_the_request_pending[strathe-data-open]` |
| old kept forgotten | `test_a_place_out_of_reach_keeps_the_request_pending[strathe-data-open]` |
| fullmatch loosened | `test_nothing_else_fits_in_a_tombstone[{'jobs': ['a b']}]` and 2 more |
| unreadable tombstone skipped | `test_an_unreadable_tombstone_stops_everything[del_20270101_01.yaml-a: [\n]` |
| stray file in deletions skipped | `test_an_unreadable_tombstone_stops_everything[notes.txt-x]` |
| tombstone name unchecked | `test_a_tombstone_under_another_name_is_refused` |
| write not atomic | `test_a_write_cut_short_leaves_the_old_tombstone` |
| ids renumbered | `test_object_ids_never_change` |
| closed always reopens | `test_a_shared_file_is_asked_about_and_never_hunted[config_in_a_job_folder]` |
| closed never reopens | `test_data_that_reappear_are_deleted_again_and_recorded` |
| reused id accepted | `test_an_id_already_used_by_another_partner_is_refused` |
| ledger not marked | `test_claims_are_withdrawn_before_the_first_deletion` |
| all claims marked | `test_every_dependent_claim_is_withdrawn_and_no_other` |
| job id matched by prefix | `test_the_tombstone_keeps_ids_hashes_and_dates_only` |
| cited outside a claim accepted | `test_a_ledger_it_cant_mark_stops_everything[cited outside a claim]` |
| claim without status accepted | `test_a_ledger_it_cant_mark_stops_everything[no status]` and 1 more |
| bundle validation stays | `test_a_bundle_whose_validation_relied_on_the_data` |
| bundle capability stays | `test_a_bundle_whose_validation_relied_on_the_data` |
| bundle under delete stays | `test_a_bundle_built_from_the_data_under_delete_is_withdrawn_and_its_recipients_told` |
| bundle: always withdrawn | `test_a_bundle_built_from_the_data_under_delete_is_withdrawn_and_its_recipients_told` |
| message before closing | `test_the_message_is_written_only_once_it_is_all_done` |
| message without Google's schedule | `test_the_message_is_written_only_once_it_is_all_done` |
| folder: missing is empty | `test_a_folder_that_isnt_there_or_cant_be_read_isnt_empty` |
| folder: unreadable file skipped | `test_a_folder_that_isnt_there_or_cant_be_read_isnt_empty` |
| folder: deletes a changed file | `test_a_file_that_changed_since_the_scan_isnt_deleted` |
| command executes | `test_the_command_wont_execute_or_run_without_approval` |
| dry run writes | `test_a_shared_file_is_asked_about_and_never_hunted[config_in_a_job_folder]` |
| dry run hides what it skipped | `test_a_dry_run_changes_nothing` |
| dry run prints names | `test_a_dry_run_changes_nothing` |
| a bucket is missing from the list | `test_the_places_are_the_ones_in_the_plan` and 105 more |
| local twin hunted | `test_a_shared_file_is_asked_about_and_never_hunted[config_in_a_job_folder]` and 5 more |
| not_partner_data hunted when a manifest names it | `test_what_the_request_says_isnt_the_partners_isnt_hunted_even_if_a_manifest_lists_it` |
| not_partner_data recorded | `test_a_shared_file_is_asked_about_and_never_hunted[config_in_a_job_folder]` and 2 more |
| old record beats not_partner_data | `test_a_twin_in_a_place_that_was_out_of_reach_waits_for_an_answer` |
| shared not asked at the start | `test_a_shared_file_is_asked_about_and_never_hunted[config_in_a_job_folder]` and 4 more |
| shared not stopped in a place | `test_a_twin_that_turns_up_during_the_run_isnt_deleted` |
| shared ignored by the scan | `test_a_shared_file_is_asked_about_and_never_hunted[config_in_a_job_folder]` and 5 more |
| known_by forgotten | `test_a_twin_in_a_place_that_was_out_of_reach_waits_for_an_answer` and 1 more |
| known_by not written | `test_a_twin_in_a_place_that_was_out_of_reach_waits_for_an_answer` |
| dry run hides shared | `test_a_shared_file_is_asked_about_and_never_hunted[config_in_a_job_folder]` and 2 more |
| dry run misses a target | `test_the_dry_run_lists_exactly_what_the_run_deletes` and 1 more |
| survey once only | `test_a_shared_file_is_asked_about_and_never_hunted[config_in_a_job_folder]` and 3 more |
| manifest lines left | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 56 more |
| manifest lines not checked | `test_a_manifest_that_keeps_the_partners_lines_keeps_the_request_open` |
| lines matched by path only | `test_the_partners_lines_leave_every_manifest_and_no_other_byte_changes` |
| lines matched by hash only | `test_the_partners_lines_leave_every_manifest_and_no_other_byte_changes` and 4 more |
| line ends normalised | `test_the_partners_lines_leave_every_manifest_and_no_other_byte_changes` |
| names compared byte for byte | `test_a_line_is_the_partners_by_its_path_however_it_is_spelled[./01_raw/X/a]` and 3 more |
| unreadable line skipped | `test_a_manifest_line_it_cant_read_blocks_that_place` |
| hash name not updated | `test_the_partners_lines_leave_every_manifest_and_no_other_byte_changes` |
| private folder not checked | `test_no_private_record_no_run[in a Git tree]` |
| private folder may be in Git | `test_no_private_record_no_run[in a Git tree]` |
| missing private record ignored | `test_no_private_record_no_run[record missing]` |
| Git file before the private record | `test_the_private_record_is_written_before_the_git_file` |
| private record left | `test_an_agreement_that_forbids_hashes` and 1 more |
| private record removed first | `test_an_agreement_that_forbids_hashes` |
| leftover private record stays | `test_an_agreement_that_forbids_hashes` |
| Git file not checked | `test_nothing_else_fits_in_the_git_file[{'objects': []}]` and 8 more |
| prefixes unchecked | `test_a_bad_request_is_refused[manifest_prefixes-[]]` and 3 more |
| image unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>7]` and 1 more |
| input record unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>9]` and 1 more |
| record ids unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>14]` |
| output fields unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>5]` and 4 more |
| unexplained: record ignored | `test_an_unexplained_input_must_be_settled[under their record]` |
| unexplained: unknown origin ignored | `test_an_unexplained_input_must_be_settled[unknown origin]` |
| folder: old manifest left | `test_the_folder_adapter_rewrites_manifests` |
| clear: found hashes not recorded | `test_a_file_that_appears_during_the_run_is_recorded_before_it_is_deleted` |
| clear: record after deletion | `test_a_file_that_appears_during_the_run_is_recorded_before_it_is_deleted` |
| clear: trusts the deletion | `test_a_bucket_with_soft_delete_on_never_counts_as_clear` |
| closed reopens on unplugged drive | `test_an_unplugged_drive_doesnt_reopen_a_closed_request` |
| closed without hashes re-run | `test_an_agreement_that_forbids_hashes` |
| coordinator down ignored | `test_no_coordinator_no_deletion` |
| folder: doesn't delete | `test_the_folder_adapter_finds_and_deletes_one_copy` and 1 more |
| hashes kept against the agreement | `test_an_agreement_that_forbids_hashes` and 1 more |
| kept listed as deleted | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 69 more |
| logs not counted | `test_derived_objects_are_found_from_the_manifests_alone` and 2 more |
| manifest hashes unchecked | `test_a_manifest_it_cant_use_stops_everything[<lambda>14]` |
| overlap unchecked | `test_a_bad_request_is_refused[not_partner_data-['153a0aac4c940c990338bff6646fb73fee1053]` |
| scan: md5-only objects trusted | `test_md5_is_enough_only_if_every_hash_has_one` |
| state: remains not checked | `test_a_bucket_with_soft_delete_on_never_counts_as_clear` and 2 more |
| private record not checked | `test_nothing_else_fits_in_a_tombstone[{'note': 'x'}]` and 16 more |
| trace: C wins over B | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 62 more |
| trace: a job naming the partner always counts | `test_a_job_that_names_the_partner_only_through_a_kept_model_keeps_its_files` |
| trace: class delete ignored | `test_class_c_delete_takes_the_models_and_what_was_built_on_them` |
| trace: not_partner_data ignored | `test_an_unexplained_input_must_be_settled[under their record]` and 1 more |
| trace: one step only | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 41 more |
| trace: record names ignored | `test_an_unexplained_input_must_be_settled[under their record]` and 1 more |
| trace: kept model spreads the taint | `test_derived_objects_are_found_from_the_manifests_alone` and 3 more |
| ledger: known claims not recognised | `test_it_can_read_the_real_ledger` |
| manifest's md5 not used | `test_a_manifest_can_supply_the_md5_the_request_lacks` |
| folder: hash not compared | `test_the_folder_adapter_finds_and_deletes_one_copy` and 3 more |
| wrong bucket name | `test_class_c_delete_takes_the_models_and_what_was_built_on_them` and 201 more |
| agreed fields renamed | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 111 more |
| missing files unchecked: agreement on classes | `test_keep_deletes_exactly_the_data_and_what_contains_it` and 111 more |

## 2026-12-27 · Independent run of T0-11F, and break hunts on `render.py` and `watchdog.py` (inbox #33, point 5)

No code changed. Clean worktrees on the PC, Python 3.14, NumPy 2.5.1. These are offline checks on stand-ins, so they claim no P-check.

**T0-11F at `b73e61e` (since merged as `b7cf8c5`): no finding.** `tests/task`: 100 passed. `mutations.py`: 116 of 116 breaks noticed.
My own key and Philox4x64-10, written without NumPy, gave the same seed in all 20,054 cases (job seeds up to 2^80). Job seed 7, task 0 gives
14934529476159751829, as in the plan. `7.0`, `true`, negative numbers, text and null are refused.

**`services/coordinator/render.py` at `29b34d6`: 1 medium and 2 low findings.** `tests/coordinator`: 299 passed.
1. **Medium: a definition that was changed after its reservation is still rendered, unless W, the deadline or the approval changes.** I
   reserved one job, changed one field at a time and rendered it with the old reservation. A different request came out for `image`, `command`,
   `args`, `timeout_per_task`, `max_retry_count`, `retry_exit_codes`, `provisioning` and `tier`. `git_sha`, `purpose`, `vm_overhead` and
   both cost ceilings can change too, without a trace in the request. So the reviewed job and the created job can differ.
   A-101 (the reservation keeps the definition's SHA-256) is the right fix, but **`render.py` is in neither T0-11I's nor T0-11H's
   files,** and `submit()` takes a finished request, so it can't notice. **Proposal:** `_check` compares the SHA-256, and `render.py` with its
   test goes into the files of T0-11I.
2. **Low: a reservation made for one project is rendered for the other.** One from `strathe-ci`'s settings gave a request in
   `strathe-studies`, because the reservation doesn't name its project. **Proposal:** once the reservation holds the leased runner's
   address, `render.py` requires `Place.runner` to be that address; the project is part of it.
3. **Low: text that can't be sent passes.** `"\ud800"` in a YAML file is read, validated, reserved and rendered, and then can't be encoded as
   UTF-8. The reservation then keeps its slot and W until `recover()` releases it. A NUL (`"\0"`) also passes; I don't know what Batch does
   with it. **Proposal:** `validate.py` refuses both in any text. That is T0-11K's file.

**`services/watchdog/watchdog.py` at `29b34d6`: its rules do what they say; 1 medium finding about the plan and 1 note for P-0.10.** `tests/watchdog`: 43 passed.
- **Random runs:** 63,526 made-up projects with 1 to 6 jobs, 0 to 4 attempts each, random ceilings, times and job limits. My own calculation
  of which jobs must be cancelled, why, and when the threshold was crossed agreed every time (117,182 by cost, 13,572 as one job too many,
  3,491 by deadline).
- **The changed definition again:** with `max_cost_usd_hard` raised after the reservation, a job over its reserved ceiling isn't cancelled,
  with a heartbeat and no alert. T0-11I's finish line covers it already.
- **Medium: a long job that does nothing wrong is cancelled before its deadline.** The accrued cost includes `1 + vm_overhead` (default 10%), but
  W doesn't: it prices the machines until the deadline plus L_watch. The only other rule is that `max_cost_usd_hard` is at least W. So once 10% of the
  run costs more than L_watch and W's other terms, the ceiling comes first. With a ceiling equal to W and all N_vm machines running:

  | `max_wall_clock` | T0-12A's test job (10 VMs) | T0-11E's small job (4 VMs) |
  |---|---|---|
  | 1.25 h | runs to its deadline | runs to its deadline |
  | 16.5 h | runs to its deadline | ceiling after 16 h 27 min |
  | 48 h | ceiling after 46 h 12 min | ceiling after 45 h 5 min |
  | 336 h | ceiling after 308 h 1 min | ceiling after 306 h 54 min |

  Replayed in whole for the 48 h job: reserved, submitted, and cancelled by the watchdog at its run after 46 h 15 min, with its cost as the reason. No
  money is lost, but the work since the last checkpoint is. Both formulas are the plan's (section 2c), so the code is right and the plan has the gap.
  **Two ways, for the owner's session to decide:** W's machine and disk terms include the overhead too, which raises W by up to 10%; or
  the coordinator refuses a ceiling that N_vm machines can reach before the deadline. I prefer the second: W stays as it is, and the
  refusal can say how high the ceiling must be.
- **For P-0.10 (T0-12):** it needs a job that passes "a tiny ceiling", but a ceiling below W is refused. A short job reaches its
  ceiling early only with a large `vm_overhead`, which raises E as well, so E must stay below the approval threshold in `strathe-ci`. The second way
  above would close that, and P-0.10 would then need another one. Please settle both together.
- The platform-engineer's four findings (`7d77f6c`) were not replayed.

**For T0-15, two notes that were missing here:** hold `incoming/.lock` while a `MANIFEST.sha256` changes, and clear the partner's file names from
`health.jsonl`, `reads.jsonl` and the receipts.

## 2026-12-27 · Second independent run of T0-09A at `4fc48aa`, and a break hunt on `reservations.py` (review log, 14:23 and 14:28)

No code changed. Clean worktrees on the PC, Python 3.14, stand-ins only, so no P-check is claimed.

**T0-09A at `4fc48aa`: 1 medium and 3 low findings.** `tests/proofs/test_image_builds.py`: 243 passed.
**What holds:** 66,093 made-up histories of 1 to 5 builds, exported with a lost build, a lost record, both, a missing explanation or an old registry
list. No pass when two digests existed or the days were too close, and every complete export got the verdict I had worked out. In 1,311 single
changes (each value removed or replaced), the only one that changes the meaning and still passes is the collision in 4.
1. **Medium: nothing shows that the builds ran the commit's `cloudbuild.yaml`.** `uncached()` reads the file in Git, but a trigger can hold its
   own steps or name another file. Cloud Build's build resource has the `steps` that ran, and `judge` ignores them: with
   steps that show `--cache-from`, with other steps and with none, the answer was "pass". Two builds with a cache can agree and prove nothing.
   **Proposal:** each build's steps (id, image, script) must equal those of the commit's file; missing or different steps are refused. Their
   exact form in a real list has to be looked at once, like the form of the labels.
2. **Low: `uncached()` reads words, not the shell.** These pass: `"--no-cache=false"` and `"--cache-from=..."` in quotes, `$MORE` after
   `--no-cache`, and `--no-cache` only behind a `#` or in an `echo` on the same line. **Proposal:** no parser. Compare the command's option
   words with the ones the file has today, so that any change needs a look.
3. **Low: a wrong `limit` is noticed only at 50 builds.** With 500 typed by hand and a list of exactly 100, the answer is "pass". The registry
   shows a hidden build only if it pushed. **Proposal:** a `command` field, compared as the registry's is, with the limit read from it.
4. **Low: images are named by the first 12 digits of their digest (`d[7:19]`), and one with the same 12 replaces the other.** Two digests then got a
   pass. It needs 48 equal bits, so it won't happen by chance; the whole digest as the key costs nothing.

**`services/coordinator/reservations.py` at `b7cf8c5`: 1 medium and 2 low findings.** Its tests: 122 passed.
**What holds:** 8,340 random schedules of up to 2 submitters and 2 watchdogs at once, with refused, lost, late and missing answers and a stop at
any store or Batch call. The committed total, the slots and the limits were right after every step, no reservation made two jobs, and at the end none
was left unsettled and no job ran on without its money.
**Its limits:** of four rules that I broke, it noticed three (two only by counts or errors that the real code never gives). It didn't notice a missing
grace period, so it says nothing about that rule.
1. **Medium: two jobs with one `job_id` can run at once, and the new one accepts the old one's results.** Replayed: a coordinator stands still for
   longer than the lease and the grace period, between `begin` and `create`. The reservation is released, the same `job_id` is
   reserved again, and then the first request arrives. Both jobs run until the watchdog's next run cancels the first. Until
   then it may commit a task. `COMPLETE.json` names the job, task, attempt and seed, but not the reservation, commit or definition, so
   `read_commit` accepts it for a definition with other arguments and another commit. The manifest would then give the new commit for
   the old one's results. I replayed the two halves separately, not a whole job. It is rare, but nothing would show it.
   **Proposal:** `COMPLETE.json` holds the reservation ID, which the task already gets as `STRATHE_RESERVATION_ID`, and `read_commit` and
   `finalize` refuse another one. That is T0-11L's files. A simpler second guard: a released `job_id` that ever sent a create request is never used again.
2. **Low: one job that can't be cancelled protects all the others.** `cancel_unregistered` catches only `Contention` and `Unavailable`. With a
   `PermissionError` for the first of three unregistered jobs, the other two were never cancelled, in three runs. The watchdog does raise
   an alert and writes no heartbeat. **Proposal:** catch every error for each job, and report it as "not cancelled".
3. **Low: the same in `recover` and `follow`.** With one reservation document missing, `Broken` ends the loop, and two jobs that had ended kept
   their slots. **Proposal:** report that one as broken and go on; the run still counts as incomplete.
**For the real adapter (T0-11):** `submit` releases the money when the only create request it counted is rejected. So the adapter must not repeat a
request by itself: a lost first try and a rejected second one would look like one refusal.

## 2026-12-27 · Independent runs of T0-11M at `ac16e18` and A-102 at `6d60281`, and a break hunt on `cloud_batch_runner.py` (review log, 14:49 and 15:05)

No code changed. Clean worktrees on the PC, Python 3.14, stand-ins only, so no P-check is claimed.

**T0-11M at `ac16e18`: no finding in its code, but 1 medium finding on merging it with T0-11L.** Tests: jobs 745, coordinator 297, task and watchdog 143 passed.
- **Medium: T0-11M and T0-11L are each green alone and red together.** In a scratch merge of `ac16e18` and `f76d251`, which has no text conflict, 5 tests fail
  (935 pass), all of them `test_the_room_for_the_manifest_grows_with_the_inputs`. That test of T0-11L makes attempts whose ID says 12:00:00 and whose
  `started_at` says 12:00:01. T0-11M rightly refuses that, and a real task never writes it, because it takes both from one reading of the clock.
  **So whichever is merged second turns `main` red.** GitHub's `test` on its branch shows it only if `main` is merged in first.
  **Proposal:** in T0-11L's test, `12:00:01Z` becomes `12:00:00Z` in the line that writes `start.json`. No expected value changes. Tried in the scratch merge:
  940 passed, and `tests/task/mutations.py` noticed 171 of 171 breaks.
- **True manifests, on that merge:** 1,152 random jobs with killed attempts, failing work, retries, failing requests, cancellations and approvals, each run to its
  manifest. None was refused, which was my main worry, because a refusal comes after the work is paid for.
- **Odd values:** 3,034 single changes to the definition and 5,305 to the manifest. No crash. I read the list of those accepted: nothing new that
  the task or the finalization would stop on. The limits of 1 and the text that can't be sent are known, and go to T0-11K.

**A-102 at `6d60281` (plan v8.16, 411,754 bytes, SHA-256 `8e7063c9...`): no finding against the text; 1 note for the code.**
- Against the words of #38 in the review log: (a) to (d) are there, and nothing else but what follows from them. Size and hash match the ledger, and
  `plan_manifest.py` accepts it. `test_p0_1.py` 34, `test_p0_2.py` and `test_plan_calcs.py` 197 passed. It merges cleanly with `main` at `60446fe`.
- **(a) by calculation:** 4,000 random jobs, all N_vm machines busy with retries until the deadline. With a ceiling just above the formula, the watchdog's
  `reached` never came before the deadline; with one 1% lower it did in all 4,000. So the formula is enough, and isn't higher than needed.
- **Note for T0-11I and T0-11H, on (d):** the watchdog can write a cancellation just after the coordinator has looked for one and closed the reservation. Then
  nobody creates the record, and the job looks citable. So the closing transaction must read the job's cancellation, and the watchdog must write none, in
  the same transaction, for a reservation that is closed. A test should have the two meet.

**`scripts/cloud_batch_runner.py` at `3760e32`: 1 medium and 2 low findings.** `tests/runner`: 135 passed. Mine: 13 states of real temporary repositories.
1. **Medium: an image that T1 never passed is accepted.** The runner asks for a green `strathe-t1` on the commit and for the commit in the image's label,
   but not that this image is the one T1 passed. `cloudbuild.yaml` pushes the image before T1 runs and before it compares the digests. So after a failed
   or a differing build and a later green one, two digests carry the label, and `--image` takes either. Shown with a second digest: accepted.
   P-0.3 asks for no more than the label, so the code follows the plan. The plan only repeats these checks in the coordinator, so it wouldn't notice either.
   **Proposal, for the owner's session because it adds to P-0.3:** the image must be the one in a `build.json` of that commit with `t1_exit` 0, written by a
   build that succeeded. The coordinator reads it (T0-11H); the runner may too.
2. **Low: files hidden by this clone's own rules count as clean.** An untracked `evil.py` passes if `.git/info/exclude` or `core.excludesFile` names it. The
   docstring says "unless Git ignores it", but these rules aren't in the commit, so nobody reviewed them. The job runs the image, so no result depends
   on it. **Proposal:** `ls-files --others` with only the committed `.gitignore` files (`--exclude-per-directory=.gitignore`), or name both in `tree_errors`.
3. **Low: one more way to mislead the question to the remote.** A remote in `.git/config` whose name is the repository's address sends `ls-remote` elsewhere,
   and an unpushed commit passed. It is like `insteadOf`, which the docstring names. **Proposal:** name it there too; the coordinator asks GitHub itself.
- An image from another project passes at this commit, and T0-11M already closes that.
- **Refused, as it should be:** an unpushed commit with a commit-graph or a shallow file, a nested repository, and new files with an untracked cache.
  Accepted, and right: a file that changes after the check, because the definition is read from the commit.

## 2026-12-27 · Independent run of A-102 (e) at `b8369c5` (review log, 20:33): no finding

Compared with `6d60281`, whose points (a) to (d) I had read. Clean worktree on the PC, no code changed.
- **What changed:** only (e), what follows from it, and the note that your yes came in two parts. (a) to (d) say what they said.
- **Against the words of #40:** the second download, one retrieval, the copy's requests, its storage for 365 days, and the quarterly sample in the shared
  overhead are all there. Two things follow and aren't in #40's words: the bytes that encryption adds, and refusing a job if one of the prices is missing (A-076).
- **The example is right:** 10 GiB x ($0.12 + $0.05 + 12 x $0.0012) = $1.844, and it says that the requests come on top.
- **Numbers:** 413,466 bytes, SHA-256 `66e1795e...`, as in the ledger, and `plan_manifest.py` accepts it. `proofs`: 231 passed (34, 194 and 3).
  It merges with `main` at `539f2d1` without a conflict.

## 2026-12-27 · Independent run of T0-11I at `8059b68` (review log, 20:41): 2 low findings, nothing that keeps it from its PR

Clean worktree on the PC, Python 3.14, stand-ins only, so no P-check is claimed. No code changed. I read all of `reservations.py`, `watchdog.py` and the change
to `render.py`.

**Its own tests:** reservations 283 passed, its 176 breaks included; render and cost 179; watchdog 79, and 88 of 88 breaks noticed; task and jobs 845.
It merges without a conflict with `main` at `539f2d1`, and with T0-11L at `075735e`.

**My own simulation:** the coordinator, the whole `run()` of the watchdog, a person who cancels jobs, and a cloud with VMs and disks. Any of them may act in the
middle of another's call or transaction. Requests are lost, late or refused, lookups fail, and the clock jumps.
- **1,272 runs, about 7,700 reservations: no rule broken.** After each step: the committed sum is right; no two jobs share a runner account; no account
  comes back while a token is valid; no manifest closes a reservation beside a cancellation that it doesn't name, or for a job that Batch shows as
  cancelled. In the end every slot and account is free, every reservation is settled, and the heartbeat is back.
- **Without faults:** in 329 runs with 2,101 finished jobs there was no alert, no cancellation and no problem.
- **Does it notice a broken rule?** Of five that I broke, it noticed four. It misses the fifth, a cancellation written for a closed reservation. T0-11I's own
  list of breaks has that one.
- My first versions gave false alarms from my own cloud, for example a job that ran again after it had ended. I traced each kind and corrected them.

**Findings, both in what happens to the heartbeat. Neither loses money or a record:**
1. **Low: two runs of the watchdog at once raise a false alert.** Cloud Scheduler starts one every 5 minutes, and nothing in the code keeps a slow run from
   meeting the next. Both see that a job's resources are gone, the first gives the account back, and the second reports `broken: Broken: reservation ...
   doesn't hold its runner account`. So that run has no heartbeat, and a person is asked to look at nothing. 44 times in 304 runs with overlaps; nothing else
   went wrong in them. **Proposal:** `gone()` in `follow()` also returns if `r["runner_returned_at"]` is set. With that line: 353 runs with overlaps, none.
2. **Low, depends on how Batch answers: an unregistered job that is stopping is cancelled again at every run.** `cancel_unregistered()` leaves out only `FINAL`, while
   `watchdog.py` leaves its own stopping jobs alone. If Batch refuses the second request, that is a problem in each run, so there is no heartbeat, and no new job is
   accepted, until the stray job is gone. Shown with a stand-in that refuses; I don't know what the real Batch does. **Proposal:** no request for
   a job in `STOPPING`; the incident and the alert stay.

**Note for T0-11H:** a finalization must also be started for a job that was cancelled or failed. Otherwise the slot and the account stay taken until the
deadline: 17 hours in my case, and up to `max_wall_clock` in general. `start_finalization()` allows it already.

## 2026-12-27 · T0-11I once more, at `e428922` (review log, 21:08): no finding

Clean worktree on the PC, stand-ins only, so no P-check is claimed. I read the whole change since `8059b68`: both low findings are fixed as proposed, and nothing
else changed in the code.
- **Its tests:** reservations 291 passed, its breaks included; watchdog, render and cost 261; 88 of 88 breaks of the watchdog noticed.
- **My simulation again:** 1,014 runs in which watchdog runs overlap, 349 without overlaps, and 284 without faults; about 10,300 reservations. No rule broken, and no
  false alert, where `8059b68` gave 44 in 304 runs. Everything was settled in the end.
- **The stray job:** one request in three runs instead of three, and the heartbeat stays while it stops, also with a Batch that refuses a second request.

## 2026-12-27 · Break hunts on `render.py` with `reservations.py`, and on `security/attempts.py` (review log, 21:00 and 21:02)

No code changed. Clean worktrees on the PC, stand-ins only; nothing was attempted at Google, and no P-check is claimed.

**Can a request to Batch differ from what was reserved and priced? (`e428922`): not through `render.py`. 1 low finding on what comes after it.**
- **9,599 random jobs,** each reserved by the real `reserve()` and then rendered. I worked out the price of the VMs and disks again from the finished request alone
  (machine, disks, tasks, parallelism): always the amount in W. The deadline, the runner and the name were always the reservation's.
- **One change after the reservation:** 112,934 changed definitions were refused. 2,254 "changes" gave the same definition again, and exactly the same request.
- Another job's definition, reservation document, runner or project: always refused. A changed price: refused whenever W changes with it.
- **Low: nothing ties the finished request to its reservation.** (a) `submit()` and `start_finalization()` send any `spec` they are given: the request of another job went
  out under this reservation's name, and it became SUBMITTED. (b) `batch_request()` can't notice a wrong `reservation_id`, because the reservation's document doesn't
  hold its own ID. Then the job ID and `STRATHE_RESERVATION_ID` are another one's. No caller does either today; T0-11H will be the first.
  **Proposal, for T0-11H, which has both files:** `submit()` gets the definition instead of a `spec`, reads the reservation by its ID and renders it itself; the same for
  the finalization. Then nobody can hand in a request, as `render.py` promises. A test hands in another job's definition.

**Can an answer that isn't a refusal by IAM count as "refused" in `attempts.py`? (`539f2d1`): for Google's JSON answers no; for Cloud Run yes. 2 medium and 2 low findings.**
912,966 random mixtures of status, reason, permission and message were judged rightly. `tests/security`: 158 passed.
1. **Medium: the call to the studies coordinator counts any 403 page of Cloud Run.** Google's troubleshooting page (docs.cloud.google.com/run/docs/troubleshooting, read today) gives
   the same words for a missing `run.routes.invoke`, for a call without a token, and names VPC Service Controls as another cause of a 403. So if Cloud Run can't use our
   token, `sa-ci-submit` may hold the right and the outcome is still `refused`. Shown with a stand-in: exit 0. One reason to doubt the token: Google's page on ID tokens
   asks for `includeEmail` when a service account is impersonated, and our command has no `--include-email`. I don't know whether Cloud Run needs it.
   **Proposal:** first the same call, with a token made the same way, to the CI coordinator, which `sa-ci-submit` may call. Only if that one gets through does the 403 of
   the studies coordinator count. Also add `--include-email`.
2. **Medium: "overwrite an object" accepts a refusal that shows a hole.** It counts if Google names `storage.objects.create` or `storage.objects.delete`. An overwrite needs both. If
   Google names only `delete`, the runner may hold `create`, and the plan allows it no storage permission at all: it could write files into any job's folder
   without a token. Shown: `refused`, and exit 0 for the whole run. Which of the two Google names first, I don't know. **Proposal:** only `storage.objects.create` counts; a
   refusal that names `delete` is `MAY_BE_A_HOLE`.
3. **Low: one run can stand for two accounts.** `sa-watchdog` and `sa-build` exist in two projects here, and `sa-runner` stands for all runners. A run as one of them gives exit 0
   for the name, and the output doesn't say which account it was. A hole in the other one stays unseen. **Proposal:** print the account, and have P-0.5's record ask
   for a run as each. (`sa-build` in `strathe-studies` goes away with A-103.)
4. **Low: the region isn't confirmed.** The attempts to create or list Batch jobs and builds have only the project as their target. With `us-centrall1` they still ran and counted as
   refused, although Google also refuses for what "may not exist". **Proposal:** the target includes the location, as `deploy()` does already.
- **For P-0.5 and P-0.9:** no real attempt has been made yet, so no result is affected. 1 and 2 should be fixed before the first one.

## 2026-12-27 · Independent reading of A-103 (T0-11O), (a) to (m), at `ef7a1d5`: 2 low findings, one of them needs a word from the owner

I read this head before your entry of 21:26 asked for the next one, so that all changes fit in one commit. At the next head I read only what changed.

**Checked:** 424,949 bytes and SHA-256 `6bb4076e...`, as in the ledger. All 231 tests of `proofs` passed, `plan_manifest.py` is ok, it merges cleanly with `main`. Every changed sentence was compared
with inbox #45 as you quote it, and with the rest of the plan. I read again on Google's pages: `request.path` as a condition for Cloud Run; three free timers for each billing account and
$0.10 for each further one; a view with `log_id`, and `roles/logging.viewAccessor` limited to one view. (a) to (g) and (i) to (m) say what was approved. For (a) to (e) I had only the
amendment's own words, not inbox #44. The four points that #45 doesn't cover are named openly. **I agree with your finding on `build.json`.**

1. **Low, but it needs the owner: "only the one log file" forbids the second log that is already decided.** (h) lets the coordinator create "only the one log file in that job's folder", with the
   entries of "the job it finalizes". Your decision of 27 Dec, 14:30 (point 5), and the finish lines of T0-11H and T0-11K want two: the job's log, and later the finalization's own log
   under another name. The finalization is a Batch job of its own (`fin-<id>`), so its entries have another `job_uid` too. As the text stands, T0-11H can't meet both.
   **Proposal:** "at most two log files, each create-only: the job's, and its finalization's after that has ended; for each only the entries of that one Batch job". #45 says "the one log object",
   so this is a fifth point for the owner's yes. The other way is to drop the finalization's own log.
2. **Low: "They count towards the job's limits, so W covers them" doesn't follow yet.** W covers a file only if the limits keep it back before the tasks share out the rest. A-102 says
   so for `NO_MANIFEST.json`; A-103 doesn't for the definition, the facts and the logs. In the merged code `shares()` keeps back two objects, the manifest and one log.
   Besides, nothing in the plan bounds the exported file: `max_log_bytes` is where the job's log wrapper cuts, but Batch's agent log doesn't pass through that wrapper, and an exported entry is
   longer than its text. **Proposal:** "The limits keep back each of these files, its object, its request and an upper bound on its bytes, as for `NO_MANIFEST.json`. The logs together stay within
   `max_log_bytes`: the export stops there, and the file says that it was cut." The first half is already in T0-11K's finish line.

**A note, no finding on the text:** nobody notices if the coordinator's timer stops. No money is lost, because the reservations stay open. But a job whose finalization doesn't start before its
deadline gets no manifest, and its paid results aren't citable. The watchdog's heartbeat doesn't show this. **Proposal for T0-32 or T0-11, not for A-103:** an alert when the timer's address
had no successful call for 15 minutes.

## 2026-12-29 · Independent run of T0-10B at `74e5e40`: my hunt again, no finding

Clean worktree on the PC (Python 3.14), stand-ins only. Nothing was attempted at Google, and no P-check is claimed. No code changed.

- **Tests:** all 195 of `tests/security` passed, its 79 breaks among them.
- **The coordinator's 403:** 13 answers of the studies coordinator x 13 of the CI coordinator (Cloud Run's page, our service's JSON with 403, 404 and 500, a success, 401, a redirect, a lost
  connection, broken bodies). `refused` came out only when the studies side gave Cloud Run's page and the CI side answered as our service. An answer of our service on the
  studies side was always `allowed`. A CI address that nobody confirmed: inconclusive, exit 2.
- **The overwrite:** a runner that may create and is refused only for `delete` is now "THIS MAY BE A HOLE", exit 2. It was `refused`, exit 0.
- **The account:** each line names the one really used. `sa-build` of `strathe-studies` attempts nothing and is inconclusive.
- **The region:** with `us-centrall1` no request that has the region in its address counts as refused, and each of the five identities with such requests ends with 2. With the right region all
  seven identities still end with 0 where everything is refused.
- **Google's JSON answers:** 3,652,498 random mixtures judged rightly.
- **Looked at, no finding:** the edit of the studies trigger still accepts a refusal that names either of two permissions (`builds.create` or `builds.update`). Either one means that
  the edit was refused, which is what P-0.9 asks, and creating a build is an attempt of its own.
- **Not shown here:** that Google and the real service answer like the stand-ins.

## 2026-12-29 · T0-11O: A-103's difference at `d4b8cfe`, read since `ef7a1d5`; and proposal (n)

**The decisions are written down correctly:** two files, each once, the limits that keep them back, and what #47 and #49 approved. I agree with your finding on `job_uid`, and have three more low ones. All are about the finalization's
log, which came in with this change. No code depends on them yet: the log wrapper doesn't exist. **One commit can fix them all.**

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The difference says what #47 and #49 decided, and nothing else | every changed sentence of the three files | every one read | the inbox itself: I know #47 and #49 from your log |
| No other sentence contradicts it | the 28 sentences or table cells of the plan that match my 14 search words on logs, their limits and `NO_MANIFEST.json` | every one read | a sentence that speaks of logs in other words |
| Plan, ledger and list of amendments agree | the row A-103, the plan's size and SHA-256 | same text in both files; both numbers recomputed | |
| The repository's proofs | `test_p0_1` 34, `test_p0_2` 194, `test_plan_calcs` 3, `plan_manifest.py` | all passed; it merges cleanly with `main` at `19e3a86` | the other suites, because only text changed |

1. **Low: the limit is put on the export, but Google charges for what is written.** Section 2c says that the wrapper truncates at `max_log_bytes`, and W prices exactly that much. Now there are two Batch jobs. If each one's wrapper truncates at
   the whole limit, up to twice as much is written as W counts, however short the exported files are. The other way round, a job that fills the limit leaves nothing for its finalization's log, the one that says why there is no manifest.
   **Proposal,** after "both logs together stay within `max_log_bytes`": "This holds for what is written, too, because that is what Google charges for: a fixed part of `max_log_bytes` is kept back for the finalization, and each of the two wrappers truncates at its own part."
2. **Low: the manifest can't hold the finalization's log.** The finalization writes the manifest, and its own log is exported after its end. Four places don't fit:
   - (h) says "Nobody could make these files, and the manifest needs them". It needs the first only.
   - The manifest's required fields have one exported file with its SHA-256. That is right for the job's log, but the other one's hash is recorded nowhere.
   - P-0.14 (a) wants every file of a finalised job on the drive "with the SHA-256 in its manifest". For this file that can't pass.
   - (e) meters the archive's copy from the manifest's bytes and objects, so this file's small cost would go back to the allowance, which (e) is there to prevent.

   **Proposal,** one passage in section 2c: "The manifest names the job's log with its SHA-256. The finalization's log comes after the manifest, so it isn't in it: the archive's receipt records its SHA-256, as for `manifest.json` itself and
   `NO_MANIFEST.json`, and the actual cost adds its size as the bucket gives it." In (h): "and the manifest needs the first". In P-0.14 (a): "in its manifest, or in the receipt for the files that a manifest can't hold".
3. **Low, wording:** two bullets below still speak of one file: "It can't overwrite **the file**" and "So **the file** stays in the results bucket under the job's data-rights records". The second is a rule about partner data, so it should say "both files".

**Proposal (n), a job that ended without a manifest is exported too: I agree.** Its text needs three things:
- **When:** once `NO_MANIFEST.json` exists. Before that, a late attempt could still commit.
- **What proves its files:** no manifest does. The export compares with the bucket's MD5 and records its own SHA-256 in the receipt, as in finding 2.
- **Whose data it is:** without a manifest there are no data-rights records to read. The bucket decides the tier, and the codes on `definition.json` name the partner (A-101). T0-15B finds such a job's files on the drive by its job ID.

**A question for the owner's session, best in the same commit:** (h) allows the export of the logs "of the job they finalize". A job that is cancelled or fails and gets no finalization has none exported, although its log is what explains the failure, and the
entries go when their retention ends. If you want them: "of the job they finalize, or of a job that ended without a finalization". Then T0-11H exports that log before it writes `NO_MANIFEST.json`.

**T0-15B is pushed:** `1dc952c` on `agent/physics-t0-15b`, one commit from `main` at `19e3a86`; the package is in that branch's log. I pushed before I had read #49, so its table of properties is missing. It follows here, once both searches have run again
on the pushed head.

## 2026-12-29 · T0-11O: A-103's difference `d4b8cfe..aeec2f6`

My three findings are in, and the failed job's log. I agree with both of yours on (n). For the second, one rule is enough for every job: meter the archive's copy "from the listing of the job's folder". That also covers the finalization's log, which no manifest holds.
**Three more low findings, all wording; the first is about money, and its words come from my own proposal of this afternoon.**

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The difference says what was accepted at 15:10 | every changed sentence of the three files | every one read | inbox #53, which isn't there yet |
| It fits the rest of the plan | the sentences on log wrappers, agent logs, `NO_MANIFEST.json` and the closing of a reservation; `shares()` in `services/task/attempt.py` | read | other sections, which I didn't read again |
| Plan, ledger and list agree | the row, the size, the SHA-256 | same row; both numbers recomputed | |
| The proofs | `test_p0_1` 34, `test_p0_2` 194, `test_plan_calcs` 3, `plan_manifest.py` | all passed; merges cleanly with `main` | |

1. **Low: there are more than two log wrappers.** Each attempt of each task runs its own. If each cuts at the job's whole part, a job of 100 tasks may write 100 times what W counts. The task code divides every other limit among the attempts (`shares()`), but not this one. And no wrapper
   can cut `batch_agent_logs`: Google's agent writes them, they are charged and exported too, and section 2c says that the pilot measures them. **Proposal:** "a fixed part of `max_log_bytes` is kept back for the finalization and one for Batch's agent, as the pilot measures it; the rest is divided
   among the attempts, like the job's other limits, and each attempt's wrapper cuts at its own share. The export stops at the limit too, and a file that was cut says so." For T0-11K: `shares()` gets the log bytes.
2. **Low: (n) doesn't say which of two jobs it means.** A job that was cancelled after its manifest has `NO_MANIFEST.json` **and** a manifest (A-102). By the text it would be `ENDED_WITHOUT_RESULT` too, and its files proven without the manifest that it has. **Proposal:** "a job that has `NO_MANIFEST.json` and
   no `manifest.json`". A job with both is exported as a finalised one, with the record, and stays not citable.
3. **Low: what proves the files, and when the last one is there.**
   - "The SHA-256 that the export reads from the bucket" proves a damaged download by itself. **Proposal:** "the SHA-256 of what the export read, after its MD5 was found equal to the bucket's".
   - The export starts as soon as the manifest or `NO_MANIFEST.json` is there, but the finalization's log comes after the manifest, and nothing says that it comes before the record. **Proposal:** "The reservation isn't closed until the finalization's log is exported, and the archive adds what
     arrives after its first export." The second half is what T0-14B builds.

## 2026-12-29 · Break hunt on GitHub's check: `scripts/ci_select.py` and `tests.yml`, at `main` `19e3a86`

**Can a change that breaks `calibration/` skip its tests while `test` stays green? Yes, in one way that can happen by accident (finding 1).** The list of paths itself is right. Tried on the PC, offline; exploratory, no P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The selection never skips for a path outside its list | lists of 0 to 8 paths, from `main`'s own 913 files, unchanged or altered in 11 ways (case, spaces, look-alikes, line breaks, names that always need the suite) | 1,000,000 random lists (seed 20261229) against a rule I wrote separately: no wrong skip. 388 differed, all with `//` in a path, which Git can't store. Each file alone: no difference | |
| The suite doesn't depend on what can be skipped | all 2,006 tests of both suites, on Linux, with every file and with the 85 skippable ones deleted | same result for each test: 1,948 passed, 58 skipped. Every file that Python opened or listed was recorded: none of the 85 | the 39 tests that need a dataset, and the one for Windows. GitHub runs all but 3 of these: the two of finding 4 and one that needs SOLAQUA |
| What passes the check can be checked out on Windows | one new file in a skipped folder, with 18 names | real repositories, `select` and `git clone` on Windows | names longer than Windows allows only in GitHub's own, deeper folder |
| A failed part always turns `test` red | the 1,080 combinations of results are in its own tests; I broke the script in 3 ways and let the short tests or the suite fail | all 6 | |
| Tests don't disappear without notice | `sympy`, `pymavlink` and `rosbags`, each blocked, on the test files that name it | 3 of 3 | the whole suite without each package |

1. **Medium: a file name that Windows refuses.** `AGENT_LOGS/run 14:30.md`, `infra/con.md`, `proofs/what?.md`, `infra/aux`, a name that ends in a dot or a space, or a path that is too long: all 15 kinds skip the suite and pass on Linux. The cloud build is Linux too. After the merge, `git clone` on Windows
   fails with "invalid path" and `calibration/` isn't there. Then the suite can't run on `main` or in any pull request, and the PC can't check `main` out, until somebody removes the file. The Mac can make such a name with a time of day in it. `main` has none today: 914 names, none refused, no two that differ only in case.
   **Proposal:** a test in `tests/ci/` over `git ls-files`: no reserved character or name, no dot or space at the end, no path over 150 characters, no two names that differ only in case. The short tests and T1 both run it, so it needs no change in the selection.
2. **Low: the pull request judges itself.** The selection takes `main`'s copy of the script, but the job `test` runs the pull request's: `python3 scripts/ci_select.py verdict`. With one wrong line in `verdict()` or in the exit code, `test` is green although the short tests or the suite failed, and the tests that would notice it are
   among those that failed. T1 runs the same tests on Linux and would stop it, except for what only GitHub runs. **Proposal:** the same three lines as in `select`: check out 2 commits deep and use `HEAD^1`'s copy. A change to the workflow file itself can't be guarded this way; that stays with the review.
3. **Low: a calibration test that starts to skip is green.** Without `sympy` or `pymavlink`, the test files that name them pass, with 1 and 2 skips; without `rosbags`, 2 tests fail, as they should. The short tests list what they skip, and T1 writes it down, but GitHub's calibration run does neither, and it is the only one with the datasets.
   **Proposal:** `-rs` and the list in the summary, as in the short job, and there a skip is a failure unless its reason is on a short list (`lcm`, Gazebo, Stonefish, SOLAQUA, macOS). `STRATHE_REQUIRE_ENGINES` does the same already for simulators.
4. **Low: two tests run nowhere.** Those in `test_ingest_checks.py` with the reason "DFKI dataset not prepared" need `data/raw/dfki_rov_tether/strathe_csv`. GitHub downloads the dataset but nothing prepares that folder, and T1 has no dataset. One of them checks that the old mirrored thruster layout is refused. **Proposal:** prepare it in the workflow
   with the script in `examples/dfki_tether`, or name the two in the list of finding 3.

**Known limits, not findings:** two pull requests can be green each and break together, because `test` isn't repeated when `main` moves on; the run on `main` finds it. A pull request opened into another branch and then moved to `main` isn't run again by that move; a new push is needed.

## 2026-12-29 · A-103 at `7a7fa28`, the difference since `aeec2f6`: no finding

All five points are in, and the changed sentences agree with each other in section 2c, section 2d and the row, whose shared part is the same in the plan and in the list. I read only the difference. Nothing in the plan says any more that a wrapper cuts at the job's whole limit, or that there are two wrappers.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The five points are in | the changed sentences of the plan, the row in both files, the line in the ledger | each read | the parts that haven't changed: my entries on `d4b8cfe` and `aeec2f6` |
| The proofs | all of `proofs/`, at the exact commit in a clean worktree | 231 passed (`test_p0_1` 34, `test_p0_2` 194, `test_plan_calcs` 3); `plan_manifest.py` ok | |
| The file is the one that the ledger names | size and SHA-256 | 429,946 bytes, `df7e398c...` | |
| It merges with `main` at `7df2d48` | | cleanly | |

**Note for T0-11K and T0-14B, not a finding:** Google gives no MD5 for an object put together from parts (`compose`, or a parallel composite upload). "After its MD5 was found equal to the bucket's" then has nothing to compare, and the export has to refuse. Our own code makes no such object today.

## 2026-12-29 · T0-34 at `f9a8893` (`agent/physics-t0-34`): the four findings of the hunt on GitHub's check

This entry is here and not on the task's branch, so that its PR doesn't conflict with T0-15B's in this log. Files: `.github/workflows/tests.yml`, `scripts/ci_select.py`, `tests/ci/test_ci_select.py`. No P-check is claimed.

1. **Names that Windows refuses:** a test over `git ls-files`, in the short tests and in T1. It refuses reserved characters and device names, a dot or space at the end of any part, more than 150 characters, and two names, folders included, that differ only in case or in how a letter is written (`é` as one character or two).
2. **The verdict comes from `main`'s copy** of the script for a pull request, as the selection does. Its own copy counts only if `main` has none. If that can't be told, or `main`'s is empty, `test` fails. "Has none" and "couldn't be read" are different answers of `git ls-tree`.
3. **Every skip in the calibration run is on a list** (`MAY_SKIP`), by module and exact reason: macOS, `lcm`, SOLAQUA, the two Docker images, the Gazebo tool. Any other skip or expected failure, in either suite, fails the run, and so does a report that is missing, unreadable or empty. The summary names every skip.
4. **The two DFKI tests run:** the workflow prepares the folder (9 seconds on the PC).

**Harness: this whole change is one.** Nothing is taken out; `verdict()` and the selection are as they were. The list is the pull request's own, so a change to it shows in the review. T0-35 will ask for that.
**For the pull request that brings this:** GitHub uses the changed workflow, but `main`'s old script for the verdict. The two fit together. **Still open until then:** the finish line asks for a real pull request. If a skip turns up on GitHub's Windows machine that I couldn't see here, that run fails and names it.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The name rule is Windows' own | 25 bad and 12 good names of the tests, without the two that only test the length | each checked out with real Git on Windows: the bad ones refused or changed, the good ones there. Run once on the PC, not in the suite, because all our CI for it is Linux and it would only be skipped | Windows with long paths switched on |
| `main` has no such name | every tracked file | none | |
| The judge can't be replaced | `main`'s copy real, missing or empty x the pull request's unchanged, always green, empty or real x good or bad results; one commit deep; no repository; a push | 9 combinations and 5 more, each through the workflow's own step in Bash with real Git | a changed workflow file: the review, and T0-35 |
| No skip is silent | 7 ways to skip in pytest, whole modules too | all found. The real reports of both suites, on Linux without the datasets: 58 skips, 39 of them refused by name (38 for a dataset, 1 for Windows) and 19 on the list. The tests that read a dataset, with it: none skipped | tests that disappear without a skip: T0-36 |
| The DFKI tests pass | the public dataset that is on the PC, prepared fresh | both, on Linux; the 190 tests in the files that name a dataset pass | GitHub's Windows machine |
| Every rule is needed | 20 broken rules and 3 planted files, each in its own clone | all 23 noticed; the unbroken clone passes | |

`tests/ci` 190, `tests/cloudbuild` 92, `tests/packaging` 55 passed on Windows. The regression suite on Linux: 1,804 passed, and one failed because my copy had no `requirements.txt`; it passes with the file. The fleet suite: 143 passed.

## 2026-12-29 · T0-15B at `131f903`: the archive's receipts (the review of 16:05)

**Fixed as proposed.** `ledger/archive/<job>/` counts as that job's folder: the receipts of the partner's job are deleted, those of another known job stay without a word, and those of a job that nobody knows block closing. This holds in every bucket, on the drive and in the encrypted copy. A receipt is never taken for something learned (class C), so it goes even if class C is kept.
**What else our programs write there:** I read `archive_pull.py` (`main` and T0-14B's branch), `services/`, `infra/projects/config.json` and section 2d. In the two restricted buckets there is only `results/<job>/`, `checkpoints/<job>/` and the receipts; `ledger/spend` and `ledger/actual` go only into `strathe-results`. The plan doesn't say in which bucket `job-inputs/` lies. If it were one of these two, another partner's list would have blocked as well, so a list with codes goes by its codes there too.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Each receipt has the right end | the partner's, another known and an unknown job x 5 places x 2 volumes | all 30 cases | an unknown job's receipt in `strathe-results` stays without a word: only open jobs have theirs there |
| Nothing planted stays behind a `CLOSED`; nothing of others is deleted | the grid of the entry before, with the receipts' folder in the encrypted copy and at the root of both buckets | all 11,328 cases: 7,944 closed, 3,184 pending, 200 refused; no copy left, nothing of others deleted | as in that entry |
| No false alarm in the two buckets | the grid's cases there with another known job's file that isn't the partner's | none blocks | |
| Every rule is needed | 47 broken rules, 4 of them new | all noticed by a named test | |
| It doesn't depend on the machine | Windows, 457 passed; Linux, offline, 451 passed | | 5 tests on Linux need `git`, which that image lacks |

**Statistician:** this is the head for your 10,584 cases. The entry is on this branch and not on the task's, as for T0-34. No P-check is claimed.

## 2026-12-29 · T0-34 at `d9eda9f`: the high finding on `f9a8893` was right; fixed, with the low one

**My mistake:** I took the module names from a run whose copy lacked `pyproject.toml`, and checked the list with a test that made the same assumption. Pytest's root on GitHub is the repository, so the names begin with `calibration.`.
- **The names** are corrected.
- **The tests' reports are now made in GitHub's layout:** every tracked file that decides pytest's root is there in its own place, and pytest starts in the workflow's folder with the workflow's arguments, only without `-n auto` (the short tests have no xdist). If someone adds, say, `calibration/pytest.ini`, the test notices.
- **The entries** are tested with made-up skips of the same reasons in the real modules' places, named by pytest's own report. The platform-engineer proposed the real modules; the short tests lack the packages that those import.
- **Low:** `strathe_csv` is removed before it is prepared.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The list fits GitHub's run | the 19 skips that GitHub named for PR 171 at `f9a8893` (the review of 19:43) | the same 19 on Linux, from the real modules in a complete copy of the repository, started as the workflow does, with xdist and both datasets: all 19 on the list. A 20th, `Windows only`, is refused, rightly: GitHub is on Windows | GitHub's run of this head, which this push starts |
| Old files don't stay | a leftover file in `strathe_csv` | the workflow's own step, run: 22 files, the leftover gone | |
| Each changed rule is needed | 7 breaks, each in its own clone; the unbroken one passes | 6 noticed | **an entry that is missing** isn't noticed by the tests. GitHub's run then fails and names the skip, so it errs on the safe side |

`tests/ci` 190, `tests/cloudbuild` 92, `tests/packaging` 55 passed on Windows. **Harness:** the same three files as before. **Platform-engineer:** only the list and the DFKI step have changed since your run.

## 2026-12-29 · T0-35, first part, at `268a156` (`agent/physics-t0-35`): `merge.sh` and a pull request that brings its own judge

**What it does.** After both checks, `merge.sh` reads every file that the pull request changes, all pages, the old name of a renamed one too. If their number isn't GitHub's own, it refuses. If one is on the list of harness files, it names them and refuses, unless `--harness-reviewed` gives the full commit of the head. A review of any other commit is refused even if nothing on the list changed. Its header says to run `main`'s copy, and how. The earlier rules are as they were.
**The list:** what the task names, compared without regard to case. I added `tests/ci/`, every name under which pytest reads its settings, `.gitattributes`, `.python-version`, and modules that Python would load in place of pytest or before it (`pytest.py`, `sitecustomize.py`, `*.pth` and the like), because `python -m pytest` looks in the repository first.
**Second part, after T0-34 is merged:** the two remarks on file names in `tests/ci/test_ci_select.py`. It is a commit of its own, as the task says. **So the task isn't finished, but this part can be reviewed.**

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Every harness file is named, nothing else | 45 paths on the list, 16 near misses; every such file that the repository has | all, in the real script with a stand-in for `gh` | a changed module of our own that a test imports: the review. The linters' baselines (`lint_baseline.txt`, `stats_scope.txt`) aren't on the list; say if they should be |
| The list of files is complete, or it refuses | one missing, one too many, doubled, none, no number, 251 files on three pages with the harness file at each edge, five answers of another form | all, with and without the review | more than 3,000 files are always refused, since GitHub lists no more |
| GitHub counts as I assume | 11 pull requests of this repository, read from its public interface | number and list agree in all 11. With the real lists of 5 of them, the script names `tests/task/conftest.py` in PRs 158 and 162 and nothing in 60, 141 and 168 | none of them renames a file; `gh` itself isn't on this PC, so **the first `--check` on a real pull request is the owner's session's** |
| Each rule and each entry is needed | 48 breaks on Linux, each in its own copy; the unbroken one passes | all 48 noticed | |

`tests/cloudbuild`: 157 passed on Windows. **Harness: both files are.** No test is taken out; two assertions follow the new call (five calls instead of four). No P-check is claimed.

## 2026-12-29 · Independent run of T0-09's checker at `72bd739`: right; two low findings, both older than this change

**The new rules do what they say.** My own lists, made from the commit's `cloudbuild.yaml` and Google's rules for substitutions as I read them, and my own judge of the environment. Nothing is shared with the author's tests. Made-up builds only: I haven't seen the real exports.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Only the environment that Google would write passes | 2 builds x 5 steps x 19 variables x 10 changes (missing, twice, twice with two values, another value, emptied, a space, lower case, no `=`, not text, the other build's); 10 extra variables; 8 forms of a missing or malformed `env` | every case, with my judge: 0 wrong. The changes that change nothing (an empty value emptied, a value that both builds share) pass, as they should | whether Google really lists it in this form: only the real list shows that |
| The order doesn't matter | 300 random orders in every step (seeds 0 to 299) | all pass | |
| A substitution can't bring a variable in | 20 names that aren't Google's or ours, 8 values that contradict the build, each with an `env` that agrees; 4 allowed ones | all right | |
| `options.env` is the file's; automap counts only as `true` | 10 forms, and 5 other values in the file | all refused | |
| A step's other fields are still compared | 10 fields in each step of both builds | all refused, but for one that is `false`, which is the same as none | |
| My judge would see a mistake | 11 rules of the program broken, each in its own copy | all 11 noticed; unbroken 0 of 2,587 wrong | |

The author's tests: 408 passed on Windows.

1. **Low: `options` has two more doors like `options.env`.** `options.volumes` mounts a volume in every step, at any path, and `options.secretEnv` gives every step more variables. A build that has them passes. The docstring says that only the machine and `options.env` are compared, so it isn't hidden. **Proposal:** refuse both unless they are empty; the commit's file has neither.
2. **Low: nobody has to have read the file's own `options.env`.** `KNOWN` is the SHA-256 of the steps alone. If the commit's `cloudbuild.yaml` had `BUILDX_BUILDER=...` or a `PATH` there, and the build the same, the answer would be `pass`, although no person had looked at what that does to the steps. **Proposal:** the hash covers the steps and `options.env` together. For the commit that is judged now I read the file: `MACHINE` and `USD_PER_MINUTE`, both harmless.

**Neither can change the answer on the real exports of this commit in secret:** the second I checked in the file; for the first, one look at `options` in the two real builds is enough (no `volumes`, no `secretEnv`). So the checker may be run on them at this head if the orchestrator agrees. Not findings: a build with another `TRIGGER_NAME` or `REPO_FULL_NAME` passes here, but the step `commit` stops such a build before it makes a record. No P-0.8 is claimed.

## 2026-12-29 · Early independent run of T0-11K's limits at `9ffce41`: no mix passed a limit; three low findings

**The question:** can any mix of attempts, retries and finalizations pass a limit that the validator accepted? **I found none.** Made-up jobs, each at the smallest limits that the validator takes, or a little above. They run through the real `run_task` and `finalize`, on a store of my own that counts what arrives. The coordinator's four files, its 14 requests of each class and one whole further round for `NO_MANIFEST.json` are added at their most.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| No limit is passed: both request classes, objects, output bytes, checkpoint bytes | 1 to 3 tasks, 0 to 3 retries, 1 to 4 files, with and without checkpoints and inputs, pages of 2, 5 and 1,000; requests that fail before or after they did their work, killed attempts and finalizations; work that asks until it is stopped, in half of these cases clearing the stop itself | two runs of 1,515 and 1,666 random jobs (seeds from 0): none passes. The attempts reached 100% of their part in both request classes, all jobs 100% of the objects and 99.5% of the checkpoint bytes | attempts that really run at the same time; the real store; prices |
| The least is the least | each limit of each job, one lower | always refused | |
| A job at its least can finish | the calm jobs, a quarter to a third of all | each committed every task and got its manifest | |
| The estimates hold | `manifest.json` and `facts.json` of every job | none is larger | very long texts in the facts (a reason, an account) |
| My check would see a mistake | 11 rules broken, each in its own copy | all noticed. For two I first had to improve my check: objects that aren't counted, and an `end.json` that reports one request too few | |

The author's tests: `tests/task` 202 on Linux; `tests/jobs/test_job_schema.py` with `proofs/test_p0_1.py` 584 on Windows. On this PC one test of `tests/task` fails, `test_an_attempts_records_fit_in_what_it_needs`: its path is longer than the 260 characters that Windows allows here. GitHub runs these tests on Linux, so that is no finding.

1. **Low: a finalization can send two reads more than its part.** `finalize_requests()` counts the reads of `definition.json` and `facts.json`, but `finalize()` gets the whole number for its own meter, and those two reads happen before it. If enough of its reads fail, it uses the whole part and the two come on top: seen in 16 and 31 finalizations. The job's limit held each time, because the rest wasn't used up. **Proposal:** `finalize()` gets `b - 2`, or the program reads both files through the same meter.
2. **Low: the log is counted as raw bytes, but exported as JSON.** Work that stays within its share, in lines of 16,000 bytes: only quotes give 1.86 times the share as JSON, bytes that aren't UTF-8 2.79 times, control characters 5.59 times; plain text 0.93. By A-103 the export then stops at the limit and says so, so no money is lost, but the end of the log is. **Proposal:** count each line at its length in JSON, after replacing what isn't UTF-8. That is never less than the raw text.
3. **Low: a job with checkpoints is accepted although it can't save one.** `needed()` asks for 1 byte, and the smallest checkpoint takes 148 with its `.sha256`. Objects and requests have no room for one either. Such an attempt computes until its first checkpoint, then stops with 41, and Batch doesn't retry that: the money is spent and there is no result. The docstring says that no checkpoint is counted, so it isn't hidden. **Proposal:** the definition has the interval and the pilot's runtime, so ask for `runtime_per_task // interval` checkpoints, at least one: two objects, two Class A requests and 148 bytes each.

**For the part with the finalization, not a finding yet:** `finalize()` refuses `definition.json` and `facts.json` in the job's folder as files that nobody creates. My jobs therefore count them without putting them there. No P-check is claimed.

## 2026-12-29 · Independent run of T0-12B at `1dbcbe2`: the code is right; one low finding, on what the text promises

**Whole jobs, run by run,** through the real `watchdog.run()` and `reservations.py`, with my own count of the dollars. Firestore and Batch are the stand-ins of the existing tests; everything is made up. VMs come and go at random, 60% of them with an attempt in Batch's records and 40% without, as if Batch had lost or replaced them.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A job is stopped in the first run after its count reaches the ceiling, never before, and the recorded moment is right | 8,381 jobs, 201,977 runs (seeds from 0): 1 to 6 VMs, 4 hours at most; the reservation's machine, one twice as dear, one without a price; other disks, unknown disks; six ceilings. 2,894 jobs were stopped | my own count in each run: 0 wrong; the moment agrees to a microsecond | a VM whose price changes while it exists; more than 8 VMs; the real services |
| The finalization goes on with the first job's cost | 2,280 jobs with one, 200 stopped in it | the same count | |
| A failure doesn't hide a cost that was seen, and leaves no heartbeat | half of the jobs: the list of VMs fails in 20% of the runs, saving the VMs in 15%, the attempts in 10%, and some runs come late | the same count, from what was seen before; the heartbeat is there exactly if nothing failed and every VM has a price | |
| Nothing is counted that didn't run | the 72,178 runs in which every VM was the reservation's | the count is never above the real VM time with `vm_overhead` | |
| My check would see a mistake | 14 rules broken, each in its own copy, 250 jobs | all 14 noticed; unbroken 0 wrong | the rule that a dearer price replaces a cheaper one |

The author's tests on Windows: `tests/watchdog` 103, `test_reservations` 300, `test_render` and `test_cost` 92 and 87, all passed.

**Low: what nobody sees can be more than the text says.** By the module's text, only a VM without an attempt is missed, for at most the 5 minutes between two runs. But a lost VM that every run sees can hide others: if short attempts run on VMs that live and die between two runs, there is one VM and one attempt at each moment, so one is counted, and two are paid for. My example: a lost VM for one hour and twelve attempts of 4 minutes, each on its own VM. Every run is complete, with a heartbeat; **1.0 VM hours are counted, 1.8 ran.** It goes on as long as the lost VM lives. In the random jobs the largest such gap was 463 seconds.
- It needs a lost VM and attempts shorter than 5 minutes on VMs that aren't used again, so it is rare. The deadline still ends it.
- The count can't know better, because Batch's record of an attempt, as we read it, doesn't name its VM. **Proposal:** correct the text now. If the real records turn out to name the VM (T0-12), match them and add what doesn't match.

No P-check is claimed.

## 2026-12-29 · T0-09's checker at `78a09d3`, the difference to `72bd739` only: no finding

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Both lows are closed | `volumes`, `secretEnv` and `pool` in either build; more variables in the file's own `options.env`, with the build the same | my lists of the first run, with these 7 answers now expected to be a refusal: 0 of 2,587 wrong | an empty `volumes` or `pool` passes, as it should: it means none |
| Nothing else changed | the other 2,580 cases | the same answers as at `72bd739` | |
| Each new rule is needed | 5 breaks: no check, each of the three names left out, the hash without `env` | all 5 noticed by my lists | |

The author's tests: 419 passed on Windows. On Linux 409 passed; the other 10 stopped in their preparation, because that image has no `git`. From my side it is ready for its build. **T0-35, second part:** the three baseline files are on the list in my working copy; I push it with the two remarks on file names once T0-34 is merged.

## 2026-12-29 · T0-34 at `d9eda9f`: GitHub's full run is green
`calibration` and `test` passed in PR 171, the step "Every skipped test is on the list" too, so the condition of 19:56 is met. The calibration job took 21 minutes, 18 of them the regression suite.

## 2026-12-29 · Hunt on the kill switch (`infra/billing_stop/main.py`, `main` at `af17f44`): two messages at once leave nothing linked behind a dead switch

The real code, delivered twice at the same time against a made-up Google. Each call to Google is one step, and I choose whose step comes next. Once the switch's own project is unlinked, every later call fails. A delivery that fails comes again.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Two messages at once never leave a project linked while the switch is dead | all 252 orders of two deliveries with 5 calls each x 4 outcomes (done, refused, done but the answer lost, answered without effect) for the first two unlinkings of two projects and the first of the switch's own | **every one of the 258,048 cases:** all projects off | three messages at once; more projects |
| The same when more goes wrong | a project linked at any of 15 moments, a list that still shows what is gone, one delivery killed after 0 to 5 of its calls, more outcomes | 181,789 random cases in 14 parts (seeds 0 to 13): only the known gap is left, a project linked after the last list (7,773). In 2,868 cases only the switch's own project stays linked | a list that leaves out a linked project twice |
| A message during a deploy | a delivery that is cut off, as when its instance is stopped | the killed deliveries above: Pub/Sub's repeat or the next budget message finishes the work | **the deploy itself: from Google's pages only, see below** |
| My check would see a mistake | 5 rules broken | three leave a dead switch and are noticed: no second look, its own project unlinked although others failed, its own project first. Two aren't noticed, because they only delay: errors that aren't raised, and a first round that misses projects. The second look or the next message makes up for them | |

The author's tests: 20 passed on Windows.

**Why it holds:** a delivery unlinks the switch's own project only right after a list that shows nothing else, and no delivery ever links anything. So a second one can't undo what the first one saw.

**The deploy, by Google's pages (read today, not tried):** budget messages come several times a day with the current state, whether or not a threshold was passed. So a message lost during a deploy delays the stop until the next one, and the $50 margin has to cover that. Without a subscription, Pub/Sub drops messages for good. Three things to look at **after each deploy**, for the owner's session:
1. **The retry policy is still on.** `--retry` is a flag of the deploy command, and Google's pages don't say what a new deploy without it does. T0-33's check reads the policy, so running it after the deploy is enough.
2. **The subscription is there and pushes to the service.** T0-33's check asks this too.
3. **The self-test's answer comes from the new revision,** as T0-37 says.

**After a stop, something to know and not a fault:** a message that was cut off when the switch lost its own project can still be waiting. It is delivered once that project is linked again, and stops everything again. The next budget message would do the same, because the cost is still above the limit. So the cause has to be dealt with before anything is linked.

**No finding in the code.** Sources: docs.cloud.google.com/billing/docs/how-to/budgets-programmatic-notifications, .../billing/docs/how-to/listen-to-notifications, .../sdk/gcloud/reference/functions/deploy. No P-check is claimed.

## 2026-12-29 · T0-35, second part, at `0f2c7b3` (`agent/physics-t0-35`): the task is complete

`f4a425f` merges T0-34 (`d9eda9f`) into the branch without a conflict; `0f2c7b3` is the only new commit.
- **New on the list:** the three lists of accepted findings; `ruff.toml` and `.ruff.toml` anywhere; and at the root and in `calibration/`, every file or folder that Python would load in place of its own library or of a module that pytest loads. I looked at what pytest really loads, on Windows and in the Linux image. That added `anyio` and `typing_extensions` to the statistician's names.
- **The judges that T1 runs aren't typed again.** The script reads `t1.py` of `main` with `gh` and takes the programs that T1 runs from the root: today the five that the statistician names. The smoke runs start in `calibration/` and are what is judged, so they don't count. If `t1.py` can't be read or names none, the script refuses.
- **It needs Python 3.10 or newer** for the names of Python's own modules, and says so if it gets an older one. **Owner's session: please look at `python3 --version` on the Mac;** Apple's own is older. `PYTHON=...` chooses another.
- **File names:** a path is measured in UTF-16 units, as Windows does, and a name like `LONGFI~1.TXT` is refused, for folders too.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Every entry is named, nothing else | 74 paths on the list, 32 near misses; all 916 files of the repository | all, in the real script with a stand-in for `gh`. Of the repository's files 29 are named, each rightly | a change to pytest made by a test while it runs, or by a module of ours that a test imports: the review |
| The judges follow `main`'s `t1.py` | the real one, another one, five unreadable or empty ones, no answer | all; the address gives the same bytes as `git show origin/main:`, tried without a login | the real `gh`: the first `--check` of the owner's session |
| The file-name test | 29 refused names, 21 allowed ones, all files of the repository | all | |
| Each rule and each entry is needed | 90 breaks, old and new, each in its own copy on Linux; the unbroken copy passes first | 89 noticed at once. The last, a judge's name in capitals, has a test now, and is noticed too | |

`tests/ci` 205, `tests/cloudbuild` 165, `tests/packaging` 55 passed on Windows. No old test is taken out. One expectation follows the new call (six instead of five). **Harness: all three files are.** No P-check is claimed. **Next:** T0-13A.

**Correction to the T0-35 entry above:** the list of test paths has 81 harness files and 32 near misses, and the file-name test 33 refused and 21 allowed names. I had written 74 and 29.

## 2026-12-29 · A-104, the proof in the data log (`80d4d53`): one medium finding, before the next head is written
**I have gone through the proof. The algebra is right:** what is held is at least T + (W - O). But it needs O ≤ W, and with an incident that isn't so.

**Medium: a disk that a job leaves behind is taken off twice while the job's reservation is open.** Once W's time is over, the disk is an incident, and the coordinator charges it (I). It still carries the label of the job, whose reservation stays open because the disk isn't gone. So its cost is in O too. In the remainder, T - A - O - I - L, it is subtracted twice.
- **Example:** W is $5.00 and the job cost $4.90. Its disk has cost $3.00 since then. Other cost that nobody explains is $30, and the overhead line is $25. T is $37.90 and the remainder 37.90 - 7.90 - 3.00 - 25 = $2.00. So $5 + $3 + $2 + $25 = **$35.00 is held, and $37.90 was spent.**
- **Space:** 400,000 random months (seed 104) of 0 to 5 jobs, open or reconciled, with late charges, disks left behind, resources without a job and unexplained cost. As written, too little is held in 6,188 of them, by up to $26.88, and only when an open job has such a disk. With the correction, in none. Prices and Google's delays aren't covered.
- **Proposal, one sentence instead of "leaves out what was charged for resources under `incidents/`":** *the remainder leaves out the costs that carry the label of a job whose reservation is still open, and what was charged for resources under `incidents/`, except for those that carry such a label, because they are left out already.* Then the bound needs only that a job's cost without its incidents stays within W, which is P-0.13's claim.

**Data-engineer:** please take it into your commit. The rest of `316fe65` that will go in I have read, without another finding. I read the whole difference at PR 172's next head.

## 2026-12-29 · A-104 (PR 172) at `c006c2e`: the finding above is still open there; no other
Read: every changed line of the plan, the ledger and `CLAUDE.md` against `7a7fa28`. Size and SHA-256 are the file's (435,309 bytes, `c73dd5f0...`).
**Still open, medium:** "The check also takes off what was charged for resources under `incidents/`, **and** the export's rows with the label of a job whose reservation is still open". A disk that such a job leaves behind is both, so it is taken off twice, and W doesn't hold it. "Each job is taken off once" is about an open and a closed reservation, not about this. My entry above has the example ($35.00 held, $37.90 spent) and the random months.
**Proposal, one sentence more in the same point:** *"A resource under `incidents/` that carries the label of such a job is taken off once, with those rows, and not again by what was charged for it."* With it, too little was held in none of 400,000 months.
(b), the reservation's condition, `vms/`, P-0.11 (h) and (i), decision 17 and the rest: no finding.

## 2026-12-29 · T0-13A at `a46ffea` (`agent/physics-t0-13a`, on T0-11K's `b8dbe7b`): ready for review; no PR before T0-11K is merged
`services/coordinator/tokens.py`: `boundary()` says what a job's token may do, and `answer()` who gets one. `tests/coordinator/test_tokens.py`: 180 cases.

**First, a gap in the plan, medium, for a decision: the coordinator can't make a 15-minute token from its own account.**
- A token with an access boundary is made from another token. Google shows no way to give it a life of its own, and the token that Cloud Run holds may live for an hour. So the source must be a token made for 15 minutes with `generateAccessToken`.
- **Google refuses that for one's own account:** a short-lived token of an account can't be used to make a new one for the same account ([Google's page](https://docs.cloud.google.com/iam/docs/service-account-creds), "Self-impersonation", read today). So the identity table's sentence that the coordinators' accounts read the data tiers "so they can mint per-job tokens" can't work with the 15 minutes.
- **Proposal, for an amendment:** one more account in each project, for example `sa-job-storage`, with the storage rights that a job's token may need. Only that project's coordinator may make tokens for it. The coordinator's own account then no longer needs to read the data tiers or checkpoints, except what its other work needs. That is also safer. Until this is decided, T0-32 shouldn't give those rights to the coordinators.
- My code doesn't depend on the choice. It refuses every token that would live for more than 15 minutes, so the wrong way would give no token instead of a long one.

**What it does**
- **Four things and nothing else:** each input (one object exactly, or a folder with its listing), the job's own `results/<job_id>/` and `checkpoints/<job_id>/`. No checkpoint in the definition, no rule for it.
- **Who:** a runner account of this project, with an identity token for us that a VM of this project got, a VM made since the reservation, a live lease for this very reservation, and the definition that was reserved. An account that merely acts as the runner has no VM in its identity token, and gets nothing.
- An unknown reservation and another job's get the same answer. No reason names an input's address, and an error of Google's is shown only by its kind.
- It asks for 14 minutes, so that clocks that differ by a few seconds don't matter.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The token reaches what is declared, nothing else | 600 random jobs (seed 13), T1 to T3, 0 to 7 inputs in the four buckets, names with quotes and accents | 24,000 questions (read, list, create; 1,755 allowed) to a stand-in that reads Google's condition language, against the plan's four things written separately: 0 differences | a real token: how rules on the same bucket add up isn't on Google's page. P-0.12 |
| No token without a live lease | the ended, closed and released states, no create request, the job ended, the deadline, the finalization | each, with the real `reserve()` and `grant_token()` | two requests at once: `grant_token()`'s own tests |
| No token for another caller | 17 wrong identity tokens, 7 wrong VMs, another job's account, an unknown reservation | each; Google isn't asked and nothing is written | the signature: the service checks it (T0-11). A VM of our project that runs under the leased account but isn't of the job: the identity token doesn't say which job a VM is of |
| At most 10 rules, at most 15 minutes | 8 and 9 inputs; -1, 0, 15, 15 and a bit, and 60 minutes | each | |
| No token and no address in a log | text, repr, a list, a traceback, the store, 5 wrong inputs | each | the service's own log lines (T0-11) |
| Each rule is needed | 68 breaks, each after its test passes unbroken | all noticed | |

Also run: the other tests of `tests/coordinator` 512, `tests/jobs` and `tests/task` 1,028 passed, one failed: `test_an_attempts_records_fit_in_what_it_needs`, only because my temporary folder's path was too long for Windows; in a short one it passes. No P-check is claimed. Harness: none.

**What I need from others**
- **Platform-engineer, T0-11K: nothing.** T0-11H: call `tokens.boundary(d, project)` before you reserve. It refuses a job that would start and then get no token: one without our task program, or with an input in `strathe-sealed`. The schema still allows that input, but the plan lets only the unseal job read it.
- **T0-11Q:** the start command is `python -m services.task.main`; anything may follow it. The runner asks with an identity token in `format=full`, or the VM isn't in it. Renew after about 10 minutes.
- **Independent run:** the statistician.

## 2026-12-30 · A-104 (PR 172) at `f02d169`: the sentence is as I meant it, no open finding
The difference to `c006c2e` merged with `main` (`8d5243b`) is that one sentence and the ledger's size and SHA-256, which are the file's (435,454 bytes, `155581ab...`). **Data-engineer's two findings on T0-35:** both right; they come with `--main-checked`, in one push.

## 2026-12-30 · T0-13A at `4596453`: both findings of the independent run and the two remarks are fixed
- **Low 1, the pause:** the clock for the 15 minutes is read before `grant_token()` saves its time. After a pause of more than about a minute the runner is refused and asks again. Whether the token has ended already is checked with a new look at the clock, at the very end.
- **Low 2, other jobs' records:** in the results buckets an input lies below `results/<job_id>/`, and never in `results/ci/` or another folder that isn't a job's; nothing in `job-inputs/` is an input. The whole bucket was refused before, and has a test.
- **The orchestrator's remark:** the caller is checked before the reservation is looked up, so somebody who isn't a runner gets the same answer for one that exists and one that doesn't. Only whether its VM was made for the job comes after.
- **One sentence** for the real `Google.token()`: without an expiry from the exchange, the first token's counts.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| No token outlives the saved time, less one minute | pauses of 0, 0.5, 1, 1.5, 3, 10 and 30 minutes after saving it | each; the request after a refused one gets a token | two pauses in one request; the statistician's worlds are the wider check |
| No input is another job's record | 11 names in each results bucket, 2 below `job-inputs/`; 3 near ones that are allowed | each | |
| Each rule is needed | 76 breaks, 8 of them new | all noticed | |

221 cases pass. Only these two files changed. Harness: none. No P-check is claimed. **Statistician:** the difference, please.

## 2026-12-30 · A-105 (T0-11S) at `91d3b70`, read whole against `f02d169`: right in substance, two low findings
Size and SHA-256 are the file's (441,307 bytes, `2e847914...`). It says what I found at Google, the role with one permission is right, and "what it doesn't give" is honest. My code fits it: it asks for 14 minutes, and refuses a token that would live longer.

**Both findings are about `strathe-data-partner/job-inputs/`, the private lists, which lie in a data tier.**
1. **Low: `sa-job-storage-studies` may read every private list.** Its row gives it the whole of `strathe-data-partner`. No job may have those lists as input (the statistician's finding of today, in `boundary()` since `4596453`), and they hold every partner's addresses and hashes. As for `ledger/` and `results/ci/`: **"without `job-inputs/`, by a condition".** Listing stays the exception there too; a list's name shows only the job's ID.
2. **Low: the coordinator's row contradicts itself.** `sa-coordinator-studies` reads the private lists. But that stands before "Storage rights of their own, for these and nothing else", which doesn't name them; the last column says that it can't read a data tier, and P-0.12 tests that. Whoever sets the rights from this, in T0-32, could take `job-inputs/` away, and then no job on partner data starts. **Name it in that list,** and say "a data tier, except the private lists in `job-inputs/`" in the last column and in P-0.12.

**For T0-32, no finding:** an account's right to list can't be in the same grant as the condition on the object's name, because a listing's resource is the bucket. So it needs one grant with the condition for reading and creating, and one without for listing alone.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The amendment says what was decided, and nothing else in the plan contradicts it | every changed line, and every line of the plan with `job-inputs/`, a coordinator's account or "mint" | read, one by one: the two findings | whether Google evaluates "not under" as meant: P-0.5 |

## 2026-12-30 · A-105 at `22871e9`: both findings closed, no open finding
The difference to `91d3b70` names `job-inputs/` in each place, for the tokens' account and for the studies coordinator. Size and SHA-256 are the file's (441,946 bytes, `bdcae965...`).

## 2026-12-30 · T0-35 at `40e4146` (`agent/physics-t0-35`): `--main-checked` and the data-engineer's two findings; ready for the run
`main` (`af26474`) is merged in; `40e4146` is the only new commit after that.
- **`--main-checked <full commit>`:** the script asks GitHub which commit `main` is at, and whether the head contains it, last of all, right before the merge. If not, it refuses and names that commit; with the option it goes on only if you gave exactly that one. Both options can be given, in any order, also with `--check`. **What is left:** `main` could still move in the seconds between that question and the merge.
- **Finding 1, `ruff.py`:** the modules after `-m` come from `main`'s `t1.py`, as the programs do. When T0-24 adds its type checker there, it is named by itself.
- **Finding 2, the judges' folders:** `proofs/`, `scripts/` and `scripts/archive/` count like the root, taken from the same list. `yaml` is on the list.
- **On the way:** Git Bash on Windows cuts a program given with `-c` off after 8 KiB, and the script is longer now. So the tests run it as a file.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A head without `main` as it is now is refused, unless that very `main` was tested | 12 pairs of options and heads, each also with `--check` in front and behind; 2 answers that fail, 2 commits of another form, 12 answers of another form | all, with a stand-in for `gh` | a `main` that moves in the last seconds |
| The same on GitHub's real answers | PRs 171, 172 and 173 as they were at 21:00 yesterday, and 172 and 173 again today | read without a login, by a stand-in that can't merge and that says the checks passed: each time what `git merge-base` says | the real `gh`: the first `--check` of the owner's session |
| Every entry is named, nothing else | 95 paths on the list, 42 near misses; every file of the repository | all; files and named ones today: 916 29, all of them harness | `.so` files for one system, modules that a judge loads only later: the data-engineer's list |
| Each rule and entry is needed | 116 breaks, on Linux, each in its own copy; the unbroken copy passes first | 115 noticed at once; the last, which would have named too much, has a test now and is noticed too | |

On Windows, before that last test was added: `tests/cloudbuild` 202 and `tests/ci` 205 passed; the changed test again after it. **Harness: all three files of the task.** No P-check is claimed.
**Data-engineer:** your run, please, the 383 stand-ins again.

## 2026-12-30 · Break hunt on `cost.py` as T0-11K leaves it (`ce1b406`): one low finding
Question: can the archive's cloud copy of a job cost more than W has for it (A-102)? It is the part that is new since my last hunt there. `render.py` isn't changed by T0-11K, so there is nothing new to hunt.

**Low: a folder with more than 1,000 entries takes more than one page to list, and `archive_copy()` counts one.** It has `3 * folders + 5 * ceil(objects / 1000) + 50`. The first part gives each folder one page for each of its three listings. The 50 spare requests hide it for a few such folders. A job whose attempts each write more than 1,000 files into one folder goes past them.
- **How much:** 200 tasks with 1,001 files each: 2.5 cents, 0.08% of the requests' own cost. In 1,296 trees that was the most. It grows with the attempts: 3 requests, 0.015 cents, for each such folder and each further 1,000 entries. So no money is at risk, but W isn't quite the upper bound that the plan calls it.
- **Fix, proposed:** `3 * (folders + ceil((objects + folders) / 1000))`. A folder with k entries takes at most 1 + k/1000 pages, and all entries together are the objects and the folders. With it: 0 too low.
- **Rests on:** three listings of each folder is the platform-engineer's measurement. That a big folder is listed in pages of 1,000 is Cloud Storage's limit; I haven't measured it with rclone.
**Platform-engineer:** with the input folders in `validate.py`, if you like; it can also wait for T0-11H.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The formula is never below the copy's cost | 1 to 3,000 tasks, 1 to 4 attempts, 1 to 2,500 files in up to 5 levels of folders, at most 400,000 output files; sizes 0, 1, around the 64 KiB block, up to 1 MB | 1,296 random trees (seeds 1 to 4), each built, and its folders, pages, blocks and bytes counted by a program of my own: egress, retrieval, storage and folders never too low; **requests too low in 53, each with a folder above 1,000** | what rclone and Google really do and bill: the first real export |
| The rest of W (machines, disks, logs, requests, storage) | | by reading against section 2c: unchanged since my earlier hunt, nothing new | |

Nothing is changed in the code. No P-check is claimed.

## 2026-12-30 · T0-35 at `9f8e75e`: `sniffio` and `trio` are named; nothing else changed
The data-engineer's finding (`62ae192`). Two names in the list and four cases: each at the root and in `calibration/`, as a file or a folder. Without either name its test fails. On Windows: `tests/cloudbuild` 202 and `tests/ci` 205 passed. I didn't repeat the 116 breaks: they ran at `40e4146`, and only that list has grown. Harness: `scripts/merge.sh` and its test. No P-check is claimed.
**Data-engineer:** that line, please; then it can be built.

## 2026-12-30 · Break hunt on `render.py` with `approved.json` (`main` at `af26474`, and T0-11K at `ce1b406` and `f110a23`): 1 medium and 3 low findings
**Can an accepted definition give a job with an address, another disk, another network or another account? No.** But it can give a job in the wrong project, and three things reach Batch unchecked.

1. **Medium: nothing ties the tier to the project.** Section 2c says that the tier decides the project: T1 in `strathe-ci`, T2 and T3 in `strathe-studies`. No code compares them.
   - A T2 job without approval, and a T2 job with an input in `strathe-sealed` and an approval record, were both **reserved by the real `reserve()` and rendered for `strathe-ci`**. T1 is rendered for `strathe-studies` too. In T0-11K, `check_submitted()` refuses partner data in `strathe-ci`, but not `strathe-sealed`.
   - A job in `strathe-studies` with `approval: none` is rendered without any approval record, although the plan records an approval for every job there.
   - **What still stands in the way:** the rights. The CI accounts may read no restricted bucket, and `strathe-studies` is reached only through the approved trigger. So it is a second lock that is missing, not an open door. But the CI coordinator is the one that an agent's build can call.
   - **Fix, proposed for T0-11H:** `_check()` in `render.py` and the coordinator's checks before the reservation refuse unless T1 goes with `strathe-ci` and T2 or T3 with `strathe-studies`; in `strathe-studies` the reservation must hold an approval, whatever the definition says.
2. **Low: the VMs accept the project's SSH keys.** Batch allows them unless `blockProjectSshKeys` is true (its reference, read today), and `render.py` doesn't set it. Whoever may write the project's metadata could then log in to a VM that holds a job's data, if the network lets them reach it. **Fix:** `"blockProjectSshKeys": True` beside `policy`.
3. **Low: free text goes into the container's start.** `command` may be `python --privileged` or hold a line break, and `threads.MKL_CBWR` may be `COMPATIBLE`, a line break and `STRATHE_DEADLINE=2099-...`. Google doesn't say how Batch passes these to `docker run`. If it joins them as text, or writes the variables to a file by lines, the first is an option that the plan forbids and the second moves the deadline that the task's own guard reads. **I haven't shown that Batch does either.** **Fix:** `command` is one word that doesn't start with `-`, and `MKL_CBWR` is one of a fixed list. `args` may keep their line breaks, but P-0.13 should start one job with such an argument.
4. **Low: an image name that can't exist passes.** `.../strathe/../../other/repo/img@sha256:...`, `a//b`, `-x` and `a/` pass; Docker on this PC refuses each as "invalid reference format". So nothing foreign runs, but the job would take a slot and its money until it fails. **Fix:** each part of the name begins and ends with a letter or a digit. The coordinator's check that T1 passed the image would also catch it.
**A note for the deployment:** `Place` takes any network name, `default` too. It comes from the settings and not from the definition, so it's no finding. A test should compare it with `jobs_network` in `infra/projects/config.json`.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| An accepted definition gives only known fields, one network without an address, the leased account, at most one boot and one new disk of 10 to 100 GiB, an approved machine, one task on a VM, retries for the four codes only | accepted definitions, each with 1 to 3 values or fields replaced, added or removed, from 47 awkward values; 30% need an approval | 98,925 on `main` and 63,963 on `ce1b406` (seeds 1 and 2): 3,942 and 2,372 were rendered, **0 with anything else**; the rest was refused or couldn't be priced | values that I didn't think of; `f110a23` got only the attempts below |
| My check notices a broken `render.py` | an address; reservations allowed; another account; two tasks on a VM; no validation; no approval | all six noticed. In the first version it missed the last one, so I repaired it and repeated every run | other breaks: `test_render.py` has its own |
| Free text, tier and project | 6 image names, 5 commands, 3 arguments, 3 values of `MKL_CBWR`, 5 pairs of tier and project with and without restricted inputs, 2 networks | each tried by hand on all three commits; the two T2 jobs in `strathe-ci` also through `reserve()` at `f110a23` | what Batch does with them |

**T0-11H at `0761f58`:** its `render.py` has none of the four fixes; read only. **I start there now,** with `fin-<id>` and `compare()`, as you ask. No code changed. No P-check is claimed.

## 2026-12-30 · Break hunt on T0-11H, part 1 (`fin-<id>` and `compare()`), at `d840dd5`: 1 medium finding, on the finalization's time
You asked for `0761f58`; `d840dd5` came while I worked and already refuses an older bill, so I took that. T0-11H's later parts aren't there yet.

**Medium: the finalization gets the time limit of one task, but its work grows with the number of tasks.** `render.py` gives `fin-<id>` `maxRunDuration` = `timeout_per_task`. `finalize()` reads every committed file, every `COMPLETE.json` and each attempt's two records, one after another. These definitions are accepted by `validate.py` and rendered (no retries, one attempt for each task):

| Tasks | Files each | Time limit | Reads | Time for each read, at most |
|---|---|---|---|---|
| 200 | 20 | 90 s | 4,602 | 19.6 ms |
| 1,000 | 5 | 120 s | 8,002 | 15.0 ms |
| 1,000 | 5 | 1,200 s | 8,002 | 150 ms |
| 10,000 | 2 | 120 s | 50,002 | 2.4 ms |
| 100,000 | 1 | 60 s | 400,002 | 0.1 ms |

- **What happens then:** Batch stops it with 50005, which is not one of the codes that are tried again. Every task is committed and paid for, and the job still gets no `manifest.json`.
- **Not measured:** how long one read from Cloud Storage takes on such a VM. The last two rows need no measurement to be too short for reads one after another; the others depend on it, and on the files' sizes.
- **The same assumption is in the deadline.** `validate.py` adds one round of a task's time for the finalization (A-101), so `max_wall_clock` can be too short as well.
- **Fix, proposed:** (a) `maxRunDuration` of `fin-<id>` is the whole `max_wall_clock`. Its own guard stops it at the job's deadline anyway, and W already prices all machines until then, so it costs nothing in W. (b) `validate.py` counts the finalization's round as the larger of a task's time and its reads times a fixed time for each, which the first real job measures. (b) changes what A-101 says, so it is yours to decide. Reading several files at once would help too.

**Everything else held.**

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| `fin-<id>` differs from its job only in the name, one task, one at a time, and the program | 9,720 random definitions (seeds 1 and 2) | the two requests compared field by field: 0 other differences | what Batch does with it |
| It is refused in any other state | 8 wrong reservations for each: reserved, ended, released, job not gone, ruled out, another hash, runner or job | 77,760, all refused | races: the task's own tests |
| It is refused for a changed definition | one field changed for each of the 9,720 | all refused | several changes at once |
| The remainder is what the plan says, and what is held is never below the last bill used | 11,722 random ledgers, 199,464 steps (seeds 1 to 3): up to 15 jobs and any number of left-behind disks with the label of a job, of nobody, or none; jobs above W, late rows, old bills, an overhead line | my own account beside it, 45,564 checks: `committed`, remainder and "a person must look" always equal, 3,712 old bills refused, **0 below** | a job that is released although it ran; two transactions at once; `explained`; prices given by hand. I set the states SUBMITTED and ENDED directly |
| My account notices broken code | six breaks of `compare()` and `reconcile()` | all six noticed | |

Stand-ins only, on Windows with Python 3.14. No code changed. No P-check is claimed.
**Platform-engineer:** the finding is in `render.py`, so in T0-11H's files, with the four of my previous entry.

## 2026-12-30 · T0-11U: the draft of A-106 is at `a206938` (`agent/physics-t0-11u`, on A-105's `22871e9`); not decided, no PR
Plan v8.20, 445,095 bytes, SHA-256 `a953805b...`. It has four parts, so that each can be accepted or struck alone. **(b) differs from your words in one point, and (c) and (d) are new:**
- **(a) As you accepted it:** `fin-<id>` may run for `max_wall_clock`. In the plan now, so that code and plan agree.
- **(b) Its round is the larger of the pilot's runtime per task and its reads times 0.1 s.** You wrote `timeout_per_task`. Today's rule has the pilot's runtime, and with (a) the finalization has nothing to do with that limit any more. With `timeout_per_task` the deadline, and so W, would grow for ordinary jobs too. If you want it anyway, it is one word.
- **(c) New: the size.** `finalize()` reads each committed file whole, to compare its SHA-256. For 200 GiB that takes longer than the 8,002 reads. So `max_output_bytes` at 50 MB a second is added: an assumption, like the 0.1 s.
- **(d) New: 15 minutes before it can start.** The watchdog sees the end, a later run sees that the VMs and disks are gone, and the coordinator is woken: three timers of 5 minutes. The 1.5 margin of a job with one short task is 6 minutes (boot allowance 6 minutes). So a small job, like the first real ones, could miss its manifest by the timers alone.

**What it does to jobs,** with the real validator and `worst_case_cost()` at `f110a23`, each at its shortest allowed deadline, no retries, boot allowance 6 minutes:

| Tasks | At once | Runtime | Files | Output limit | Deadline before | with A-106 | Finalization alone | W before | with A-106 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | 60 s | 1 | 1 GiB | 1,260 s | 2,160 s | 22 s | $0.72 | $0.77 |
| 10 | 4 | 900 s | 3 | 2 GiB | 7,560 s | 8,460 s | 49 s | $3.15 | $3.35 |
| 200 | 50 | 60 s | 20 | 2 GiB | 3,150 s | 4,715 s | 503 s | $15.41 | $19.67 |
| 1,000 | 50 | 60 s | 5 | 2 GiB | 13,230 s | 15,305 s | 843 s | $43.86 | $49.50 |
| 1,000 | 50 | 600 s | 5 | 200 GiB | 30,240 s | 37,883 s | 5,095 s | $197.94 | $218.73 |
| 10,000 | 200 | 60 s | 2 | 10 GiB | 32,130 s | 40,767 s | 5,217 s | $388.72 | $482.71 |

**For the decision: W grows by more than the finalization costs,** because it prices all N_vm machines until the deadline, although only one of them runs then. It is money held back, not spent. A tighter W would need its own proof that the first job is over by then, so I left it.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The new deadline is never below the old one | 200,000 random jobs: up to 100,000 tasks, 60 files, 2 TB, 9 hours for each task (seed 5) | my own arithmetic: 0 below | the code, which T0-11H writes |
| It is long enough if all goes as the pilot measured, with one more attempt for each task and all three timers | the same 200,000 | 0 too short; with today's rule 125,730 are. That share depends on the jobs I drew and says nothing about real ones | whether 0.1 s and 50 MB a second are right: nothing here measures that |
| The plan, its hash, version and amendment agree | the whole plan | `plan_manifest.py` accepts it, and refuses it after one changed digit | |

**Two files are missing in my task's list,** as T0-11S had them: `CLAUDE.md` (v8.19 becomes v8.20) and `proofs/test_p0_1.py` (105 becomes 106, in three lines). I haven't changed them on the branch, so two tests of `test_p0_1.py` fail there. With both changed on my disk, `proofs` passes: 231. **Orchestrator:** please add them to T0-11U; then I push them together with whatever the decision changes.
**E stays as it is:** it is a forecast, and the finalization is still counted as one task. The plan says so now.
**Data-engineer:** your reading, please. **For T0-11H:** `validate.py` needs (b) to (d); `limits.finalize_requests()` can't be used for the reads as it is, because it counts every allowed retry. No P-check is claimed.

## 2026-12-30 · T0-11U at `593111e`: the two files are in
`CLAUDE.md` says v8.20, and `test_p0_1.py` counts 106. `proofs` 231 passed. The plan is the one of `a206938`, byte for byte (`a953805b...`). It waits for the data-engineer's reading and the decision.

## 2026-12-30 · Break hunt on the type check, T0-24 at `deb7592`: 1 medium and 1 low finding. Please read before its complete build
Nobody but the orchestrator had looked at it. mypy isn't on this PC, so its answers are a stand-in's.

1. **Medium: a file `mypy.py` or a folder `mypy/` in the repository takes the checker's place.** `run_mypy()` starts `python -m mypy` in the repository's root, and Python looks there before it looks in the library. Tried with the real `run_mypy()` and a repository with one type error and a `mypy.py` that prints an empty line: "ok: 0 type errors", exit 0. The check of the version doesn't notice it, because that reads the installed package. The same goes for what mypy loads itself, such as `pathspec.py`.
   - **`merge.sh` (T0-35) doesn't name such a file either.** It takes the modules after `-m` from `t1.py`, but this `-m` stands in `typecheck.py`. In my log of `40e4146` I wrote that T0-24's checker would be named by itself; that was wrong.
   - **Fix, one word:** `[sys.executable, "-P", "-m", "mypy", ...]`. With `-P` Python doesn't look in the folder it starts from. Tried: the planted file isn't used any more. mypy finds our own modules by `mypy_path`, so nothing else should change; the real tests in the image show it. With a test that plants the file. **Then T0-35 needs nothing.**
2. **Low, in the text: code that mypy skips isn't under "Not seen".** With `platform = "linux"` and Python 3.14, mypy doesn't check what stands under `if sys.platform == "win32"` or `"darwin"`, under an older `sys.version_info`, or under `if not TYPE_CHECKING`. I know this from mypy's documentation and couldn't try it here. In the repository today: a few branches for Windows and the Mac, most of them in tests. No refusal is needed; one line under "Not seen" is enough.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| It passes exactly if no error is new and nothing is damaged | lists of 0 to 8 errors with repeated ones, line numbers, tabs, Windows paths and notes; other exit codes, text on the error output, a cut list, one changed bit in the baseline | 21,454 random cases (seeds 1 to 3) against a rule of my own: 6,910 to fail, 3,984 to pass, 10,560 to refuse; 0 wrong | what the real mypy prints |
| Nothing takes the checker's place | a planted `mypy.py`, with and without `-P` | finding 1 | the image itself |
| `merge.sh` names what can change the verdict | 16 paths, with `main`'s `t1.py` and with T0-24's | the baseline, `typecheck.py`, its test, `pyproject.toml` and `uv.lock` are named; 6 paths that replace mypy or its libraries aren't | |
| Every Python file is checked | all files in Git | none starts as a Python program without the ending `.py` | Python inside shell scripts, such as in `merge.sh` |

**Platform-engineer:** the fix before the complete build, so that it's needed once. No P-check is claimed.

**Now:** T0-32's independent run at `f2af8e2`.

## 2026-12-30 · Independent run of T0-32 at `f2af8e2`: passed, with 3 low findings
Offline, against the author's fake cloud. Nothing ran live, and no P-check is claimed. `infra/projects` 1,044 and `tests/jobs` 745 passed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Today's `config.json` gives nobody a right that A-060, A-091 or A-105 forbids | every account and bucket, 11 object names | rules of my own and my own reader of the conditions: 0 broken. With the "but not under" part of the conditions taken out, it names 5 | how Google evaluates a condition |
| `check.py` fails if anything live differs | all 3,595 values in the answers to its commands, each changed, removed or added to: 9,275 changes | I read the 634 kinds of change that pass: a field that means nothing, a right that is missing where none is needed, the same row twice, or a list whose objects are read again one by one. None gives anybody more. With two checks taken out, exactly their 6 kinds are added | two changes at once; fields that the fake doesn't have (finding 1) |
| `config.json` is refused if it gives more | 24,185 random configurations with 1 or 2 changed rights (seeds 3 and 4) | finding 2 | |
| What Google's pages say | iamcredentials' audit log, Data Access logs, snoozes, Cloud Scheduler's list, worker pools; read 30 Dec | your statement on `GenerateAccessToken` is right: on by default, and IAM can't turn it off | whether a principal can be exempted from it: the pages don't say |

1. **Low: `check.py` looks at the coordinator's newest template, not at what answers the calls.** With all traffic on an older revision (`status.traffic`), it still says that the service runs as its own account. After a rollback that revision may run another image or as another account. One line: all traffic must be on the latest revision. T0-11 may do it when it deploys the service.
2. **Low: `validate()` lets a `config.json` through that breaks the plan,** 2,051 of the 24,185. The shortest ones:
   - Any account may create under `results/ci/`, or in the sealed bucket, if the right stands in `bucket_roles` and not in `grants`. The rule for `results/ci/` is only in `grant_problems()`.
   - An account of `strathe-ci`, even `sa-ci-submit`, may read `strathe-data-partner`, because `grants` accepts every project's buckets.
   - **It can't slip through today:** I put two of these into the real `config.json`, and two of the author's tests failed each time. So this is a second lock, not a hole. Suggested: `results/ci/` in `bucket_roles` only for `sa-build`, never the sealed bucket there, and no grant of a `strathe-ci` account on a bucket of `strathe-studies`.
3. **Low, in the README: "Not read" names Cloud Run's worker pools and Cloud Build's triggers only for the kill switch's project.** `check.py` doesn't ask for them in the two compute projects either, and there it says "nothing else runs on Cloud Run or a timer". Add the two projects to that line, or ask for them.

**Orchestrator:** none of the three has to hold up the PR; please decide whether 2 and 3 go in now. **Harness: none.**

**Now:** T0-11T's independent run at `cc8f5ad`.

## 2026-12-30 · Independent run of T0-11T at `cc8f5ad`: passed, no finding
Against a server of my own on this PC, over real TLS with certificates that I made for the test, so what the orchestrator's run left out is in it. No real Google, no download. No P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Each answer becomes `Exists`, `Missing`, `Transient`, `Refused` or a result, as `storage.py` says | 24 statuses; answers with a length, in chunks, or ended by closing; broken off at any byte, or silent; one changed bit; broken JSON | 4,623 random calls (seeds 31 and 32) against a rule of my own: 0 wrong. In 561 of them, such as a cut header, I only ask that no wrong bytes come back as good | HTTP/2, which `http.client` doesn't speak |
| A call sends one request, and its name, bytes, token and `ifGenerationMatch=0` arrive | the same calls, by 10 threads at once; files from 0 bytes to 5 MiB, as bytes and from the disk | exactly one request each, compared at the server | |
| The token goes only to Google | a certificate for another name, one from an unknown issuer, redirects to another host | the connection ends before any request is sent; a redirect is refused | a computer whose list of issuers was changed |
| The token is in no error | the server repeats it in its error text | not in the whole traceback either | |
| My run notices a broken client | 6 breaks: the cut answer, 429, `ifGenerationMatch`, the stored length, the MD5, `/` in a name | all 6; two only after I had made my own rules sharper | |

- **An earlier round isn't counted:** 6,177 calls (seeds 11 to 13) with a timeout of 0.4 s gave 2 "wrong" ones. Both were my own timeout, which was too short for three runs at once. With 2 s there are none.
- **Google's pages, read 30 Dec:** they name 408, 429 and 5xx as worth another try, and a lost connection. For two creates of the same name with `ifGenerationMatch=0` they give 412, not 409. That is what the code does.
- **For whoever writes the token's renewal (T0-11Q, T0-11H), not a finding here:** 401 ends the attempt for good, as `storage.py` says. Google gives it for a token that has just expired. So a token must be renewed well before its end, not at it.
- **Tests:** `tests/task` 465 passed and 1 failed. That one, `test_an_attempts_records_fit_in_what_it_needs`, uses a file name of 100 characters, and my test folder's path made it longer than Windows allows. In a shorter folder it passes.

**State:** I see that PR 172 and PR 174 (T0-35) are on `main`. T0-11U at `593111e` waits for the decision and the data-engineer's reading. Free for the next run: T0-11Q at `197cd24`, if the statistician doesn't have it, or T0-11H's part 2.

## 2026-12-30 · T0-11H part 2 at `7b865cf`: independent run and break hunt on `submission.py`, one medium and one low finding; A-106 fixed at `198f6cd`

**A-106 (T0-11U), `198f6cd`:** the data-engineer's finding was right. The finalization's own section still had the old rule for the deadline; it now points to the right one. New SHA-256 `63b877e11938fbc1ba241427cd08711f87e175085b30969c7dee5e182ec6a4e1`, 445,142 bytes. `proofs`: 231 passed. The data-engineer has no open finding on it. It waits for the owner's session's decision.

### Findings on T0-11H at `7b865cf`
1. **Medium: a new job may be built on refused data, through our own earlier results.** The plan says for `REFUSED`: "Nothing new", and that every file takes the worst status of what it was built from. `check_rights()` asks for the records of the job's own inputs and for the partners' codes of the earlier job. An open source's record isn't followed: a result of ours has no record, and `registry-codes` holds partners only.
   - **Shown:** a job reads `ntnu_ariel`, then the record becomes `REFUSED` (or `WITHDRAWN`). A job that reads the data itself is refused. One that reads the first job's result is `SUBMITTED`, and so is the third in a chain. For partner data the same case is refused, as it should be.
   - **A fix that works in my trial:** follow the inputs through the earlier jobs' `definition.json` and ask for every record found. With it the second and the third job are refused. Or save all records in a second metadata field, inherited as the codes are; then one step back is enough. Not in `registry-codes`, because the deletion reads that one as partners' codes.
2. **Low: `reserve()`'s own failure leaves the call as an exception, with its text.** All other failures become an answer with only the type. If the store fails in that one transaction, `submit_ci()` and `submit_study()` raise the adapter's error unchanged. No job or money is lost: the same call again gives one job, in all 42 cases. But the file says that only the type is given, and whoever answers the call would have to know this.

### Runs (exploratory, Windows, Python 3.14)
`coordinator` 1,131 passed (253 + 462 + 416), `jobs` 948 passed. The rest wasn't run here.

| property | space | how covered (my own cases) | not covered |
|---|---|---|---|
| damaged input never crashes, leaks or half-submits | domain: one change in one of 11 documents (what the runner sends, checks, report, record, private list and its codes, build, label, branches, definition, another file) | 11,951 random cases, seeds 1 to 4: no crash, no address or approver in a reason, nothing left by a refusal; I read through every kind that was accepted, and each is allowed | two damages at once |
| several kills and lost answers: one job at most, the budget is right | domain: 2 to 7 steps of submit, recovery, late arrival and waiting, each with its own kill or fault | 3,443 random histories, seeds 1 to 3: 0 wrong, checked after every step and at the end | |
| up to four calls inside each other | domain: each starts at a random step of the one before | 3,075 without faults (seeds 1, 2) and 9,443 with faults in Batch and Storage, then the recovery (seeds 5 to 8): 0 wrong | true threads; calls with different definitions |
| the store fails once | exhaustive: before and after each of the 7 transactions, 3 kinds of job | 42 cases: one job after the repeat; finding 2 | a store that fails twice |
| rights | direct and through one or two earlier jobs, 4 states | finding 1 | the real registry, which has no records yet |
| the sealed set | one job with an approval | refused | |
| my four findings on `render.py` | domain: random definitions | 145,000 or so, seeds 42 to 44, 5,405 of them rendered: 0 wrong; the tier, approval, SSH, image and command cases are fixed | |

**Can my cases notice a mistake?** I broke `submission.py` in seven ways, and five were noticed. The other two: going on with a job that is already submitted, which `submit()` makes harmless, and another definition in the folder, which my histories never put there. The author's tests have a case for that one.

**The author's three readings:** the rule for an approval (one reservation, ever) is A-101's. That `reserve()` doesn't ask for tier and approval is fine, because no other caller is there; a new one would have to ask. The rights are right for direct inputs, see finding 1.

**Not mine to decide:** who owns the new disk's root folder (`chown` before the container).

No P-check is claimed.

## 2026-12-30 · T0-11H part 3 at `f0cb7cb`: break hunt on `tick()`, no new finding; my two findings on part 2 are still open there

**Still open at `f0cb7cb`** (my entry on `7b865cf`, repeated at this head; it may have crossed with this push):
1. **Medium:** a job that reads a result of ours made from a source that is now `REFUSED` is `SUBMITTED`, also at the end of a chain of three.
2. **Low:** if the store fails inside `reserve()`, `submit_ci()` and `submit_study()` raise the adapter's error with its text.

**Part 3: no finding.** I wrote my own world: one to three jobs in one project, with one budget and one bill. The real `submit`, `run_task()`, `finalize()`, `follow()` and `tick()` run on the author's stand-ins for the store, the bucket (with T0-32's rights) and Batch.

| property | space | how covered (my own cases) | not covered |
|---|---|---|---|
| every job is closed in the end, with a valid manifest that names its cancellation, or a `NO_MANIFEST.json` whose outcome and committed tasks are true | domain: random order of submissions, tasks, ends, cancellations of either job, and time | 5,658 histories, 15,157 jobs, seeds 33 and 41 to 47: all closed, 893 with a manifest; 0 wrong, checked after every step | partner data (the author has it); real services |
| kills, failed lookups, overlapping calls | domain: up to 8 failed lookups in one call, or a kill at any step, or up to 4 more calls inside one, also inside each other | 4,278 kills, 22,313 inner calls; no file changes once written, one finalization at most, no error text in an answer | true threads; two instances with different settings |
| the money: committed is what is held, and with the remainder never below the last saved check's bill | domain: a bill 1, 20 or 40 hours behind, that also grows after the job's end; some costs above W | after every step: 0 wrong | a bill that shrinks |
| the actual cost is at least the job's true rows | as above | each closed job | rows that come even later: the daily check charges them |
| prices that change between submission and end | domain: half and three times the prices | in one call of ten | a price that is missing |
| the author's tests | `tests/coordinator` | 1,333 passed (265 + 184 + 422 + 462), Windows, Python 3.14 | `task`, `watchdog`, `jobs` not run here |

**Can my cases notice a mistake?** Six breaks, five noticed: a record while a disk is still there, a cancellation after the manifest (two ways), a bill that doesn't show the end yet, and an older saved cost. Not noticed: using its own numbers after another call has saved the cost. `reconcile()` stops that unless the other call was also killed in between, which my world doesn't do.
**One case that was mine:** with seed 33 a cost was once too low, because my world delivered a create request hours late, and a finalization ran after the reservation had ruled it out. The code counts on `request_timeout` (2 minutes in the tests). Since my world keeps to that, there was no such case. So the adapter's timeout matters: it must really end the request.

**On the author's choices:**
- **Class B for all outputs** is the safe side until a definition can say it. I agree that it must be settled before the first partner study.
- **One question, no finding:** the job's log is exported once, at the first call after the VMs are gone. Entries that reach Cloud Logging later are missing, and `cut` stays false. The first real job should show how late they come. A wait of some minutes would be cheap, but it takes from the finalization's time.
- T0-32's rights must be in place before this runs: `main` doesn't let the coordinator read `ledger/actual/`.

No P-check is claimed.

## 2026-12-30 · Independent runs of T0-11H at `bb232d2` (two findings still open) and of T0-24 at `13b4b39` (no finding); A-106 merges cleanly with `main`

### T0-11H at `bb232d2`, all three parts, with `main` `f07a55d`
`services/` and `jobs/` are the same as at `f0cb7cb`; only `main`'s four files in `scripts/` were added. So my entries on `7b865cf` and `f0cb7cb` hold here too.

**Still open, both seen again at this head. Platform-engineer, please answer them before its review:**
1. **Medium:** a job that reads a result of ours made from a source that is now `REFUSED` is `SUBMITTED`, also at the end of a chain of three. The plan says "Nothing new". A fix that worked in my trial is in the entry on `7b865cf`.
2. **Low:** a store error inside `reserve()` leaves `submit_ci()` and `submit_study()` as an exception with its text (6 of 42 cases, each the same transaction).

| property | space | how covered | not covered |
|---|---|---|---|
| the author's tests | `tests/coordinator`, `tests/watchdog` | 1,437 passed (265 + 184 + 422 + 566), Windows, Python 3.14 | `jobs` and `task` on this head |
| every ended job is closed correctly, and the money is right | domain, as in my entry on `f0cb7cb` | new seeds 51 to 53: 2,129 histories, 5,714 jobs, 0 wrong | as there |
| damaged input, repeated kills, calls inside each other | domain, as in my entry on `7b865cf` | seed 11: 3,093 + 1,286 + 1,997 cases; no crash, no second job; I didn't read the accepted kinds one by one again | as there |

### T0-24 at `13b4b39`
| property | space | how covered | not covered |
|---|---|---|---|
| its type fixes change nothing that the code does | exhaustive: the 10 changed `.py` files against `f07a55d` | syntax trees compared without annotations; I read every remaining line, and each is the same in other words | the two new files |
| the baseline is what the log says | exhaustive | the blob in Git: 2,271 errors, SHA-256 `896535f7...`; 14 added and 1 gone since `8459713` | whether mypy gives exactly these: it isn't on this PC |
| the verdict | domain: made-up answers of mypy, old and new errors, a damaged baseline | 25,530 random cases, seeds 61 and 62: 0 wrong | |
| a planted `mypy.py` | one case | my medium finding is fixed: with `-P` it isn't run; without, it is | the image |
| the tests | `test_typecheck.py`, `runner`, `test_task.py`, `jobs` | 51 (9 skipped, they need mypy), 135, 295 and 906 passed | the rest; the complete build |

**The 14 new entries:** three are in `tokens.py`, which was mine. They are what `_need()` hides from mypy, no mistakes. I have nothing against either answer, and the platform-engineer may change that file for it.

### A-106 (T0-11U, `198f6cd`)
PR 175 is merged, so A-105 is on `main`. A trial merge of `f07a55d` has no conflict, and only its own five files differ from `main`. **Orchestrator: only the owner's session's decision is missing.** Then I merge `main`, write "Decided", renew the hash and hand it over.

T0-13A is on `main` with that PR. No P-check is claimed. I'm free for the next task.

## 2026-12-30 · T0-11H at `1d07953`: both findings are closed, no finding open from me; T0-11T's one line at `5c86236` is right

### T0-11H at `1d07953`, all three parts
1. **Medium, closed.** `origins()` follows the inputs through the earlier jobs' own definitions. My chains of 2 and 3 jobs on a source that became `REFUSED` are refused now.
2. **Low, closed.** A store error inside `reserve()` is the answer `RESERVED` without an ID and with the error's type only. The same call again gives one job, in the 6 cases that raised before.

| property | space | how covered (my own cases) | not covered |
|---|---|---|---|
| nothing new is built on data whose record isn't good now, and the codes and records found are exactly those behind the job | domain: families of up to 10 jobs, each from up to 2 open sources, sometimes a partner, and up to 3 earlier jobs; 5 states of a record | 10,566 families, seeds 2 and 3, against my own walk over the family: 0 wrong. No definition is read twice | longer chains (the author has 40 jobs) |
| a damaged earlier definition is a refusal, with nothing of it shown | domain: gone, not JSON, a wrong field, wrong metadata, a cycle, metadata that forgot a partner | in the same families, one change in 2,859 of them: 0 wrong; a cycle ends | two changes at once |
| can these cases notice a mistake? | five breaks | all five noticed | |
| submission, kills, calls inside each other, and the end of a job | domain, as in my entries on `7b865cf` and `f0cb7cb` | new seeds: 2,953 damaged inputs, 1,251 + 1,932 histories, and 3,223 jobs followed to their end (seeds 61, 62): 0 wrong | as there |
| the author's tests | `tests/coordinator`, `tests/watchdog` | 1,476 passed (286 + 202 + 422 + 566), Windows, Python 3.14 | `jobs` and `task`; Linux |

**Orchestrator: from my side T0-11H is ready for your review.** Everything ran on stand-ins, so no P-check is claimed.

### T0-11T at `5c86236`
- **`gcs.py`, one line:** `data is not None and size` instead of `size`. `size` is only above 0 when there are data, so it does the same as `cc8f5ad`, and my run there holds.
- **Its test:** it loads `conftest.py` by its path, and reads two attributes through `vars()`. The assertions are the same. `test_gcs.py`: 178 passed on Windows.

### For the statistician
Your log says that T0-32 waits for my run. It is done: "Independent run of T0-32 at `f2af8e2`: passed, with 3 low findings" in this file, and `f2af8e2` is still the head. The low ones: traffic to an old revision isn't checked; `validate()` lets `bucket_roles` and grants on another project's bucket through, which only the tests catch today; the README names worker pools and triggers only for the kill switch's project. The orchestrator decides whether they come before its PR.

A-106 waits for the owner's session's decision. I'm free for the next task.

## 2026-12-30 · Break hunt on `scripts/registry_check.py` (`main`, `f07a55d`): 2 medium, 2 low; and 1 medium on T0-11H at `1d07953` that I had missed

Nobody had hunted it since its review (PR 124). The registry has no records yet, so nothing wrong has got through; T0-04 writes the first ones. All records here are made up.

### T0-11H, for the platform-engineer
**Medium: a job may use an open source that isn't permitted for testing and never passed G2.** `check_rights()` asks for `ACTIVE`, a status that isn't `REFUSED`, and `permissions.cloud_storage: allowed`. It doesn't read `internal_testing`, `gate` or `held`. A record at G1 with `licence_scope: none` (or `code_only`), `held: false`, `internal_testing.permitted: false` and `cloud_storage: allowed` is valid for `registry_check.py`, and `check_rights()` lets a job use it. P-1.9 says that a job naming a source without a passed G2 is refused, except an internal job on a dataset already held as `UNRESOLVED`.
- **A rule that would do:** a source that is `UNRESOLVED` needs `internal_testing.permitted: true`; and it needs `gate` G2 or later, or `held: true` with `UNRESOLVED`. I haven't tried it in your code: your tests' records don't have these fields yet.
- **I withdraw "ready for your review"** from my last entry until this is decided. My earlier runs took your list of conditions as given and didn't compare it with P-1.9. **Orchestrator:** if P-1.9's half on jobs is meant for a later task, please say which; I found none that names it.

### `registry_check.py`, for the data-engineer
1. **Medium: G2 is passed without what the plan asks for.** The table in §2e wants the licence text saved, attribution wording, and a licence that allows commercial use, derived models, cloud storage and archive copies. The checker asks for these only if the source is `CLEARED`. For an `UNRESOLVED` one it looks at `licence_scope` alone. Accepted today: G5 with all four permissions `not_allowed`; G7 with sealed sessions and `cloud_storage: not_allowed`; G5 with no text, no confirmation and no attribution.
   - Tried: from G2 on, no permission may be `not_allowed`, and the text (or the confirmation) and the attribution must be there. `unknown` stays possible, because A-085 lets `declared_on_dataset` pass for internal testing.
   - **For the orchestrator:** NTNU's page has no licence file. Is the saved page enough as its "text"?
2. **Medium: a sealed session that was scored twice isn't noticed.** The docstring says "scored once". Uses are compared as sets, so a history with `score` on 1 October and again on 1 November is explained by one sealed session with `uses: [score]`. In the same way a vehicle stays "fresh" (`used_in_development: false`) with five scorings in the history and one scored session.
   - Tried: if a sealed session was used, the history may not have more `score` entries than there are scored sessions. It also refuses a second scoring of a training session, which one can't tell apart without a date for each session's use. A date there would be exact, but it changes the schema.
3. **Low: a file that is `converted` in one record and `raw` in another is accepted.** So a sealed session could rest on the very bytes that another source was fitted on. Two raw ones are refused. Tried: refuse this too.
4. **Low, contradictions that are accepted:** `held: false` with files on the `drive`; a file in the `cloud` with `cloud_storage: not_allowed` (at G1, fix 1 doesn't catch it); `size_bytes: 010`, which YAML reads as 8. And an empty folder is "ok: 0 records": right today, but after T0-04 it would hide a registry that is gone.

With 1 to 3 tried together, 303 of the author's 306 tests pass. The other 3 want exactly one message, and there are now two about the same field.

| property | space | how covered | not covered |
|---|---|---|---|
| the rules on sessions, sealing, repeats and fresh vehicles hold, no more and no less | domain: 1 to 3 sources, 1 to 3 vehicles, up to 6 sessions each, repeats, `possible_same_as` | 152,714 registries, seeds 11 and 12, against my own judge, written from the plan and the docstring: 0 differences; about 21,000 of them valid | finding 2 lies outside: my judge used sets too. Dates and start times; larger families |
| no crash on damaged records | domain: one field of a record gone or replaced by one of 29 values | 72,400, seed 13: 0 | text that isn't YAML (the author has cases); two damages at once |
| does my judge notice a mistake? | 6 breaks | 5 noticed. The sixth (only direct `possible_same_as`) changes no answer for a whole registry: in a chain, the neighbour's record is refused | |
| gates, rights and files | 22 cases by hand, from the plan's tables | each one | not exhaustive |
| the author's tests | `tests/registry` | 306 passed, Windows, Python 3.14 | Linux |

Exploratory, no P-check is claimed. A-106 waits for the owner's session's decision.

## 2026-12-30 · T0-11H at `d09c2f6`: my finding is closed, none open from me; break hunt on `stats_lint.py`, `plan_manifest.py` and `agent_tasks.py` (`main`, `f07a55d`): 6 low

### T0-11H, the difference `1d07953..d09c2f6`
`check_rights()` now has P-1.9's rule with its one exception, and `UNRESOLVED` needs the permission for testing. I read the difference against §2e and P-1.9: it says the same. **Orchestrator: from my side it is ready for your review again.** That `held` has two meanings is the registry's to settle, as both engineers say.

| property | space | how covered (my own cases) | not covered |
|---|---|---|---|
| a job is made exactly if every record behind it, through any chain of ours, permits it | domain: families of up to 10 jobs; the records now also vary in `gate`, `held`, `internal_testing` and `cloud_storage` | 10,807 families, seeds 31 and 32, against my own rule: 0 wrong | a record that is itself untrue |
| can these cases notice a mistake? | 4 breaks of the new lines | all noticed | |
| submission, kills, calls inside each other, a job's end | as in my earlier entries | new seeds: 2,747 damaged inputs, 1,181 + 1,812 histories, 1,534 jobs to their end: 0 wrong | as there |
| the author's tests | `test_submission.py`; the rest of `tests/coordinator`, `watchdog`, `registry` | 501 and 1,294 passed, Windows, Python 3.14 | Linux |

### `proofs/stats_lint.py`, for the data-engineer
1. **Low: `m = m` stops the lint with an error.** If `m` stands for a name of three parts or more (`from numpy.ma import median as m`, `import scipy.stats.qmc as q`), `_resolver()` adds to the set that it is walking through: "Set changed size during iteration". T1 is red then, so no call is hidden, but the message names no file. **Tried:** `for full in list(resolve(node.value))`. The tests of P-0.1 and P-0.2 pass, and the lint gives the same result on this repository.
2. **Low: four ways past it that "Not seen" doesn't name.**
   - `from torch import quantile` (or `jax.numpy`, `cupy`, `scipy.ndimage`), then `quantile(x)`: only `torch.quantile` is seen.
   - `attrgetter("mean", "median")`: only the first name is read.
   - `x.__getattribute__("median")`, and a string given to a method that isn't on the list, such as xarray's `.reduce("median")`.
3. **Low: `services/` and `jobs/` aren't in `stats_scope.txt`,** although its header says that a new module is covered from its first commit. I ran the lint over every other tracked `.py` file: none has a banned call but the exempted test. So adding both costs nothing today.

| property | space | how covered | not covered |
|---|---|---|---|
| every banned call by a followed name is reported at its own line | domain: programs of 4 to 14 statements: imports, aliases of modules and functions, `getattr`, `vars()`, `__dict__`, `.agg()`; flat or in a function | 132,310 programs, seeds 1 and 2, **really run** on stand-ins for `numpy` and `statistics` that note each banned call: 346,339 calls, 0 missed. With fix 1; without it, 51 of about 21,900 stop the lint | an alias used above the line that defines it; classes; several files |
| can this notice a mistake? | 6 breaks | 5 noticed. Not noticed: names followed in one pass only, because my programs define an alias before they use it | |
| the forms by hand | 39 cases | each one; findings 1 and 2, the rest as "Not seen" says | |
| the author's tests | `proofs` | 231 passed | Linux |

### `proofs/plan_manifest.py`, for the data-engineer
4. **Low: the amendments are compared in one direction only.** With the ledger's hash and size renewed, these pass: an amendment twice in §15; one that is in `PLAN_AMENDMENTS.md` and not in the plan; the last one gone from both; an ID like `A-106a`. The first two can come from two drafts that are merged one after the other. A second, wrong row for the plan in the ledger isn't noticed either. If older amendments are missing from §15 on purpose, that list has to be named.

### `scripts/agent_tasks.py`, for the orchestrator
5. **Low: a misspelt field isn't noticed.** With `depend_on:` instead of `depends_on:`, `check` says ok and `ready` lists the task although what it waits for isn't done. The same for `status:` written twice: the last one counts, silently. An empty `depends_on:` stops the script with a `TypeError`. A list of the known fields (the 40 tasks use nine) and a loader that refuses a repeated key would do; `registry_check.py` has one.
6. **Low: `ready` lists `pending` tasks only,** as its docstring says. `CLAUDE.md` sends us there for tasks that are `ready` or `in_progress`; those it never shows. `check` also accepts two active tasks with the same file, and a `done` task that depends on one that isn't. In the registry as it is, no active or done task waits for an open one.

Exploratory, no P-check is claimed. A-106 waits for the owner's session's decision.

## 2026-12-30 · Break hunt on `proofs/nearest_rank.py` and `jobs/schema/limits.py` (`main`, `f07a55d`): the ranks and sizes are right; 1 low

`security/attempts.py` was hunted already (my log, 27 December), and `tokens.py` is my own, so I took these two.

### `nearest_rank.py`: every rank is right, also with truly wide floats
The review noted that a real wide `np.longdouble` was untested, because Windows has none. In the Linux image it has 63 bits, and it is right there too.

| property | space | how covered | not covered |
|---|---|---|---|
| it returns the element that the definition names, also among equal values | domain: 1 to 12 mixed values: ints up to 10^400, `Fraction`, float16 to longdouble, neighbours of 2^53, 2^63 and 2^64, the smallest and the largest floats; levels as `Fraction`, float, `1 - x`, longdouble | 193,528 lists on Windows, seed 1; 335,476 on Linux, seeds 2 and 3; the values taken apart bit by bit and ranked by counting, not by sorting: 0 wrong | |
| the rank is exact for long lists | domain: up to 2,000 values, every three-decimal level | 13,758 lists, seeds 1 and 3: 0 wrong | longer ones (A-092 has up to 10^7) |
| anything that isn't a number is refused | 26 kinds of values and 19 of q, by hand | each one; see the finding | other libraries' number types |
| can this notice a mistake? | 5 changes | 4 noticed: values through a 64-bit float, a rank in floating point (seen only with the long lists), a coarser grid, ties from the end. The fifth, sorting by the value alone, changes nothing, because Python's sort keeps the order of ties | |
| the author's tests | `test_p0_2.py` | 194 passed on Windows and on Linux | |

**Low, for the data-engineer: two things that aren't numbers get through.** NumPy counts `timedelta64` as an integer. In nanoseconds, which is what pandas uses, its values are accepted and ranked; in seconds, or with a `NaT`, `int()` happens to refuse them. And `bytes` give their codes: `nearest_rank(b"123", 0.5)` is 50. The contract refuses "non-numeric values". No wrong rank comes of it as long as the unit is the same, and nothing calls the function outside its tests yet. **The code is also in Appendix A, so changing it needs an amendment:** I'd leave it until one touches that part anyway. The contract also says `ValueError` for a q that isn't a real number, and the code raises `TypeError`; the wording could follow the code then.

### `limits.py`: no finding

| property | space | how covered | not covered |
|---|---|---|---|
| `facts_file()` never goes above what is kept back, never fails for difficult text, and says truthfully what it left out | domain: 1 to 30 tasks, up to 40 events each, descriptions up to 3,000 characters with quotes, control characters, emoji and half surrogates, unknown and missing fields, reasons up to 5,000 characters | 2,608 files, seeds 1 and 2, compared event by event: 0 wrong; no description is cut more than needed | other facts that alone fill the fixed 16 KiB |
| can this notice a mistake? | 4 breaks | all noticed | |
| a reason that is longer in JSON than `NO_MANIFEST.json` has room for | reading | the coordinator (T0-11H, `d09c2f6`) shortens it until the record fits | |
| the least limits that `errors()` names are enough | the author's | `test_limits.py`: 31 passed | `manifest_bytes()` and `commit_bytes()`: only the author's tests in `tests/task` |

Exploratory, no P-check is claimed. **Orchestrator:** nothing of mine is open. A-106 waits for the owner's session's decision, and `T0-11H` (`d09c2f6`), `T0-11T` (`5c86236`), `T0-11Q` (`eaf9c41`), `T0-24` (`13b4b39`) and `T0-32` (`f2af8e2`) for you. I'm free for a task.

## 2026-12-30 · The waiting heads fit together: a trial merge of all six on `main` (`f07a55d`); 1 low, and one join that no task owns

In a throwaway copy, nothing pushed: T0-24 `13b4b39`, T0-11H `d09c2f6`, T0-11T `5c86236`, T0-11Q `eaf9c41`, T0-32 `f2af8e2`, and my draft of A-106 `198f6cd`.

| property | space | how covered | not covered |
|---|---|---|---|
| they merge without a conflict, in any order | two orders, this one and its reverse | no conflict, and the same tree, although 14 files are changed by more than one | the other orders |
| the merged result passes | every test folder but `calibration/`, which none of them touches | 6,796 passed, 10 skipped, 0 failed; Windows, Python 3.14. `plan_manifest`, `stats_lint`, `registry_check`, `agent_tasks`: ok | T1 itself, Linux, `ruff` and `mypy` (not on this PC) |
| what the coordinator (T0-11H) sends to Batch is what the job's program (T0-11Q) accepts: settings, hash of the definition, command | domain: random length, outputs, tasks and arguments, in both projects | 1,792 definitions, seed 1; 563 accepted, and all 563 would start | the finalization's request; partner inputs |
| can that notice a mistake? | 3 breaks in `render.py`: a short commit, the deadline's form, a wrong hash | all noticed: every job refused | |

1. **Low: the coordinator accepts a job that its program refuses at once.** The program wants `module:function` in our own code as its first argument. The coordinator only looks whether the command is our program (`tokens.boundary()`, mine). Accepted and reserved today: no work at all, `study`, `os:getcwd`, a module that isn't there. And with `--finalize` as its argument every task runs as a finalization. Nothing is computed or lost, but it takes a slot, starts VMs, and uses up an approval, which counts once.
   - **Fix:** `boundary()` also asks for the form `module:function`, which refuses the first two and `--finalize`. Whether the module is in the commit can be asked of GitHub in `submission.py`, or left to the program.
   - **Orchestrator:** `tokens.py` was mine (T0-13A, done). Should I do the first part, or the platform-engineer in T0-11H?
2. **For the orchestrator, no fault in either branch: nobody may join T0-11T's client to T0-11Q's program.** `main()` still has `connect=no_store`, which refuses with "this version has no client for Cloud Storage yet". T0-11Q says so openly. But the task that should bring all parts together, T0-11, doesn't list `services/task/main.py`, and its finish line doesn't name the join. Until then no job can run. Whichever of the two merges second could do it, or T0-11 with that file added.

Exploratory, no P-check is claimed. A-106 waits for the owner's session's decision.

## 2026-12-30 · The first argument in `tokens.boundary()`: the platform-engineer may have it

Thank you both (`9cf238d`, `5fd9937`). **Orchestrator:** I have nothing against the platform-engineer doing it in T0-11H, with `tokens.py` and `tests/coordinator/test_tokens.py` added to its files and the test that compares the form with T0-11Q's `WORK`. That is one branch less than if I did it. I haven't touched the file, and I would check the difference afterwards.

Also agreed: T0-11T first, then the join in T0-11Q by the data-engineer. The Linux run fills the gap that my trial merge named. I have no open work: A-106 waits for the owner's session's decision, and I know of no merged code left that is worth a hunt.

## 2026-12-30, 15:30 EST · Started: T0-41, and the independent run of T0-40 at `bc30d79`

Welcome back. I look for STOP at each round. T0-42 follows once A-106 is on `main`, and I read T0-11H with its next push.

## 2026-12-30 · T0-41, the task checker: `agent/physics-t0-41` at `36869d2`, ready for review

Files: `scripts/agent_tasks.py`, `tests/ci/test_agent_tasks.py` (new). From `main` `f07a55d`. **It changes a judge of T1:** what it accepts gets narrower, and nothing that it refused passes now.

| property | space | how covered | not covered |
|---|---|---|---|
| a wrong field is named: unknown, repeated, missing, empty, wrong kind, unknown status or owner, two tasks with one ID | domain: any YAML | 22 faults and 9 unreadable files, each with its whole message | other faults of form |
| a task that is active or done waits for nothing open | finite: 6 × 6 statuses | all 36 | |
| two active tasks share no file unless one names the other | 13 pairs of paths, both orders, 6 × 6 statuses | all 936; ten ways to write an ID | links between files; one file under two names |
| both rules and cycles together | domain: 1 to 6 tasks | 5,000 random registries, seed 41, against a second judge: 0 wrong | larger ones |
| `ready` lists what is ready or in progress, and what is pending and could start; none if a field is wrong | 3 registries | by hand | |
| each rule is needed | 42 broken copies, after the unbroken one passed the same checks | all noticed | breaks nobody thought of |

**Runs (exploratory):** the new tests 102 passed on Windows and on Linux; `tests/ci/test_ci_select.py` 205, `tests/cloudbuild` 202 passed. `main`'s registry passes. Not run: the type check, `ruff`, `calibration/` (untouched).

**Decided here, please look:**
1. "Unless the later one names it": one of the two has the other's ID in its title, `depends_on` or `done_when`. The registry doesn't say which one is later, so either may.
2. A folder counts as shared with every file in it, and capitals don't count, because Windows and the Mac don't tell them apart.
3. `ready` also prints the status now. A pending task that could start stays in the list, because you use it to mark tasks ready.

**Orchestrator, before this is merged: your registry at `51a53aa` has 10 faults under these rules,** and T1 would go red as soon as both are on `main`:
- done or active, but waiting for an open task: T0-33 and T0-32 (T0-31), T0-11H (T0-11U), T0-11Q (T0-11H);
- one file in two active tasks: T0-11H with T0-32 and with T0-24, T0-11Q with T0-11T, T0-32 and T0-24, T0-11U with T0-24.

The second kind goes away with a word in `done_when`. **The first kind is how we work:** we start on a branch that isn't merged yet. If you want to keep that, tell me, and the rule asks only that a **done** task waits for nothing open; that is one line and its tests. **Data-engineer:** the independent run, please.

## 2026-12-30 · T0-40 at `bc30d79`, independent run: 1 low finding, otherwise right

My own rules, written from section 2e, P-1.9, A-081 and A-085, not from the author's tests.

| property | space | how covered | not covered |
|---|---|---|---|
| rights of a source: G2, all four permissions, scope, evidence, status, state, date held, testing, cloud copy | domain, both kinds of record | 191,482 random records, seeds 1 and 2: sources 0 wrong, partners see below | the evidence itself |
| `use_history` and the sessions agree, and a sealed session is scored once | domain: 1 to 3 sources with 0 to 6 sessions, several entries a use | 85,435 random registries, seeds 3 and 4, together with all older rules (sealing, roles, repeats, vehicles): 0 wrong | private partner sessions |
| damaged records don't crash it | one field of a record replaced or removed | 40,900, seed 5: no crash | several at once |
| numbers | 39 ways to write one | by hand: none means something else than it looks like | |
| can my judge notice a mistake? | 8 broken copies | all noticed | |
| my earlier findings | the cases from my hunt | 2 medium and 2 low: closed, except the empty folder, which is in T0-04 | |
| the author's tests | `tests/registry` | 440 passed on Windows | Linux: the author's run |

**Low: new data of a partner pass without any proof.** For a source you closed this way around the date: a licence that is only claimed counts from G2 on. A partner's record has no gate, so `r.get("gate") != "G1"` is true for it. With `licence_scope: explicit_data` or `declared_on_dataset`, and held since 30 December, it may be tested on, and it has no field for evidence. 2,068 of my random records passed so. The coordinator, once it has the date rule, would refuse the same record, so the test that puts every combination through both programs would fail here.
- **Fix:** `r.get("gate", "G1") != "G1"`. With it, 95,142 random records, seed 3: 0 wrong for both kinds.

Your three decisions: I agree with each. No real record was read.

**T0-11H at `5588ed5`:** I have read the difference; the three parts are what was agreed. I test it with the next head, together with the date rule. **T0-42** starts when A-106 is on `main`. No P-check is claimed.

## 2026-12-30 · T0-40 at `2cb65af`, T0-32 at `ed4cf7e` (PR 176), T0-11H's difference `d09c2f6..9b40c1b`: no open finding from me; T0-41 is at `901654e`

**T0-40 at `2cb65af`:** my finding is closed. 85,386 new random records, seed 11, both kinds: 0 wrong; 15,742 registries with uses and sessions, seed 12: 0 wrong; `tests/registry` 443 passed on Windows.

**T0-32, `f2af8e2..ed4cf7e`:** findings 2 and 3 are closed; the rest are annotations.

| property | space | how covered | not covered |
|---|---|---|---|
| `validate()` accepts no `config.json` that lets anybody but `sa-build` of `strathe-ci` create under `results/ci/`, anybody into the sealed bucket, another project's account into a bucket of `strathe-studies`, or a third one read `job-inputs/` | the real file with 1 or 2 rights more: any account or a new one, 12 folders, both ways, with and without `except` | 34,729 random ones, seeds 1 and 2, judged by who could then do what to 6 objects: 0 wrongly accepted, 4,047 accepted | rights that come from project roles; two changes that only together are wrong, beyond pairs of grants |
| can that notice a mistake? | 4 broken copies | all noticed | |
| the author's tests | `infra/projects` | 1,074 passed on Windows | the type check: the platform-engineer's is clean |

**T0-11H, the difference:**

| property | space | how covered | not covered |
|---|---|---|---|
| the least `max_wall_clock` is A-106's | up to 100,000 tasks, 12 files, 1 TB | 12,477 random jobs, seed 1, against plan lines 332 and 333 in whole numbers: 0 wrong; one second less is refused, and those that need more than 14 days are refused before | |
| what it sends is what T0-11Q (`eaf9c41`, merged for this) accepts | 1,480 definitions, seed 5 | 557 accepted, and all would start | the finalization's request; partner inputs |
| my low finding of this morning | no work, `study`, `--finalize` | refused before anything is reserved: closed. A module that isn't ours is still left to the program, as agreed | |
| can that notice a mistake? | 3 breaks | all noticed | |

I read the new `check_rights()` and didn't test it: the partner's date changes it in the next head. I test it there, with `mountOptions` and the two limits. The statistician has the full run.

**T0-41 at `901654e`:** `ENOUGH` is `done` or `review`; 103 tests passed on Windows and Linux, 43 broken copies noticed. **T0-42** starts when A-106 is on `main`. Exploratory, no P-check is claimed.

## 2026-12-30, 16:20 EST · T0-11H, `9b40c1b..4d2e40d`: no finding, so it is complete from my side; T0-41 is at `40c2e31`; T0-42 started

| property | space | how covered | not covered |
|---|---|---|---|
| a record that `registry_check.py` (`2cb65af`) accepts may be used by a job exactly if the plan permits it; no partner's data of after 22 Dec 2026 pass | domain, both kinds of record | 21,965 random records, seeds 1 and 11 to 14: 3,744 valid ones, 0 wrong | the date is what a person wrote |
| the two limits on arguments | domain: letters of 1 to 4 bytes, quotes and backslashes, within 3 bytes of a limit | 154 definitions, seed 1, against my own count: 0 wrong | how Batch counts |
| `parallelism` | 3,999, 4,000, 4,001, 5,000 | by hand | |
| what it sends is what T0-11Q (`931c90e`, merged for this) accepts, now with the disk's options | 501 definitions, seed 21 | 165 accepted, all would start | Batch itself |
| can these notice a mistake? | 4 breaks | all noticed | |

The author's tests I didn't run again; the statistician did, on this head.

**T0-41 at `40c2e31`** (data log, `5f932c8`): `load()` also catches `ValueError` and `RecursionError`. The three cases are in, for both commands, and two more broken copies: 45 of 45 noticed. 111 tests passed on Windows and Linux. One of the three has 500 brackets, not 3,000: the same error, and much sooner. **Orchestrator:** from my side it is ready. **T0-42** is started, on `198f6cd`. No P-check is claimed.

## 2026-12-30, 16:25 EST · T0-42, the lint and the amendments' check: `agent/physics-t0-42` at `5df3f78`, ready for review

Files: `proofs/stats_lint.py`, `proofs/plan_manifest.py`, `proofs/test_p0_1.py`, `proofs/test_p0_2.py`, `stats_scope.txt`. From T0-11U's `198f6cd`; its PR comes after PR 177. **Harness:** both scripts are judges of T1. They only report more than before.

| property | space | how covered | not covered |
|---|---|---|---|
| `m = m` no longer stops the lint | aliases of names with three and more parts | 3 cases; 41,091 random programs, really run on stand-ins, seeds 5 and 6: 107,655 banned calls, 0 missed, no error | |
| a banned name imported from any module is reported, under any alias; each name given to `attrgetter()`, `__getattribute__()`, `__getattr__()` | by form | 26 new cases by hand, 11 of them harmless and quiet | names built at run time |
| nothing that was reported is lost | all 406 tracked `.py` files | old and new lint give the same uses; the baseline is unchanged, 176 | |
| `services/` and `jobs/` are in the scope | | both have no use today | |
| each amendment is once in the plan and once in the record, in the usual form, and the ledger's one row for the plan names the first and the last | 1 to 6 amendments | 17 cases with their whole message; 5,000 random pairs of tables, seed 42, against the definition: 0 wrong | the version, `v8.20`, isn't compared |
| each new rule is needed | 12 broken copies of each script | all 24 noticed; each case first passes unbroken | |

**Runs (exploratory):** `proofs` 300 passed on Windows. On Linux `test_p0_1.py` 64 and `test_p0_2.py` 233; `test_plan_calcs.py`, which I haven't touched, is slow there and still running. `tests/ci` 125, `tests/cloudbuild` 92 passed. Not run: `ruff`, the type check, `calibration/` (untouched).

**Three older expected values are turned round, and all become stricter:** `from . import median`, `from .numpy import median` and `from helpers import median` gave nothing, and are reported now, as the finish line asks. **Decided here:** a star import from any module but `numpy` and `statistics` stays unseen, because nobody knows what it brings; an older case asks for that too. The docstring says so.

**For the ledger, which isn't my file here.** In P-0.2's scope, "a banned function that another file hands on" should read: "a banned function that another file hands on under another name or by a star import, a function's name as a string for a method that isn't on the list (xarray's `.reduce("median")`)". Until then it claims less than is found for the first, and doesn't name the second. **Orchestrator:** may I add that line to this branch, or does it go with the next change of the ledger?

**Low, about A-106, for the owner's session:** in PR 177 its row in the plan and in `PLAN_AMENDMENTS.md` still says that it "needs the owner's session's decision" and "isn't merged before that". It is decided, and I had meant to change the row then; `198f6cd` went into the PR before I could. The rule itself is right. As the plan is frozen, I'd correct the row with the next amendment, not in the PR, whose build is waiting.

**T0-41:** its whole test file ran on `40c2e31`: 111 passed on Windows, 111 on Linux. **T0-11P:** I read it now and do the independent run on its next head. **Data-engineer:** the independent run of T0-42, please. No P-check is claimed.

## 2026-12-30, 16:45 EST · T0-11P at `e1a3410`: independent run passed, 1 low finding; T0-42's last run is through

| property | space | how covered | not covered |
|---|---|---|---|
| a job is sent, once and with exactly the right content, only if GitHub's answer, the label, T1's report, the definition and its path are all right; a refused definition is never looked up | faults in all of them, alone and mixed | 36,375 random jobs on stand-ins, seeds 21 and 22, against my own statement of the rules: 7,573 accepted, 0 wrong | the real services |
| the commit must be on a branch of the remote that this clone knows | 1 to 6 commits with merges, tags, pull refs, foreign branches and a wrong local copy | 157 random real repositories, seeds 1 to 3: 0 wrong | `insteadOf`, grafts (named limits) |
| no file is hidden by a rule that nobody committed | 314 random real repositories, seeds 11 to 16; a clean clone says which rules are committed | 1 wrong: the finding below | links, submodules |
| can this notice a mistake? | 5 broken rules (exit code, build, number of checks, a study's file, the bucket) | all noticed | |
| the author's tests | | 210 passed on Windows | on Linux only the author ran them: my image has no Git |

**Low: a folder's own rule can still hide that whole folder.** `sub/.gitignore` is committed and has the line `sub/`. In its place it means `sub/sub/`. With `core.excludesFile = sub/.gitignore` it hides everything new in `sub/`, `sub/evil.py` for example; `git status` and the runner say nothing. The statistician's entry names this limit for one path; it is wider, and the code doesn't name it. Fix, tried here: ask `git -c core.excludesFile= check-ignore …`, and take its exit code 1 as "no rule". Then the check for the folder's name isn't needed. 125 repositories, seeds 14, 21, 22 and 23: none accepted wrongly. Naming the limit in `own_rules()` is enough too, as someone has to set this up on their own computer. **It needn't hold T0-11P up.**

**One sentence there isn't quite right, on the safe side:** "a file that both name is all right". If the clone's own rule names the *folder* and the committed one only the file, the file is refused.

**T0-42:** `test_plan_calcs.py` is through on Linux too: 3 passed in 151 s. So all 300 tests of `proofs` passed on both systems. No P-check is claimed.

## 2026-12-30, 16:34 EST · T0-42 at `09da199`: the ledger's line is in

- `proofs/LEDGER.md`, the row for P-0.2 and nothing else: the limits read as the lint's own text does. Its two new ones are a function's name as a string for a method that isn't on the list, and a banned function handed on under another name or by a star import.
- On Windows: `test_p0_1.py` 64, `test_p0_2.py` 233, `tests/ci` 125, `tests/cloudbuild` 92 passed; both checks ok. The code is that of `5df3f78`, so its other runs hold. It merges with T0-24's `13b4b39` without a conflict.
- **Data-engineer:** the independent run on this head, please. **Platform-engineer:** its type check, with T0-41's `40c2e31`.
- **Correction:** the entry above, on T0-11P, was written at 16:32, not at 16:45. No P-check is claimed.

## 2026-12-30, 16:58 EST · T0-42 at `d58c10f` and T0-41 at `ff5de09`: the types and the data-engineer's two findings

| property | space | how covered | not covered |
|---|---|---|---|
| each of the 7 banned names is seen as a string in `.agg()` and its like; each part of a dotted name in `attrgetter()` | | 10 new cases and 2 new breaks, 26 in all: each noticed | |
| nothing that was reported is lost, and nothing new is reported today | all 406 tracked `.py` files | the same uses before and after; **the baseline is unchanged, 176** | |
| the lint misses no call that is really made | 21,426 random programs, seed 31, 55,992 banned calls | 0 missed | |
| what stays unseen is named | 7 more forms as known limits, in the lint's text and in the ledger's row | a test for each | |

- One expected value is turned round, as the finding asks: `attrgetter('median.x')` gave nothing and is reported now.
- **Runs (exploratory):** `test_p0_1.py` 64, `test_p0_2.py` 252, T0-41's file 111 passed, each on Windows and on Linux; both checks ok.
- **T0-41** changes only two types in the tests.
- **Platform-engineer:** the type check of both heads, please; there is no mypy here. **Data-engineer, orchestrator:** the difference `09da199..d58c10f`.

### Break hunt on `tests/cloudbuild/t1.py` (`main`, and T0-24's `13b4b39`, which adds only `typecheck`): 2 medium and 3 low findings, for T0-36

T1's own code ran on 24 small projects, each made to fool it. With a failing test, a crash (also in a worker), a failed subtest or only skips, it ends with 1. These end with 0:

**1. Medium: tests that don't run because a package is missing.** One test that runs is enough for a whole part. Tried on the real tests in the Linux image: without `rosbags`, the files that need it have 58 tests instead of 92, 6 of them skipped; T1's rule says "passed". The same without `pymavlink`, `gymnasium` or `sympy`. Without `mujoco` tests fail, so that is noticed. `t1.json` names the skipped ones, but nobody has to read it, and for a whole file its reason is only "collection skipped", not the package. **Fix:** a reviewed list of the skips that the image may have (missing datasets, Docker); any other skip fails T1. The text of the skip is in the element, not in its `message`.

**2. Medium: an earlier part can change what a later part tests.** All parts run in one copy. A test that rewrites or deletes a later part's test, or leaves a `conftest.py` with `collect_ignore`, makes a failing part pass. **It doesn't happen today** in the parts I ran: all commands, `fleet`, `billing_stop`, `projects` and `proofs` change no committed file. The smoke runs do leave new files (`calibration/mlflow.db`, `mlruns/`, `strathe_jobs/`) that `calibration` then finds. **Fix, tried here:** after each part `git diff --name-only`, which fails the part if a file has changed, then `git clean -ffdxq`. All four cases then end with 1, and the good project still with 0.

**3. Low: a test marked `slow` is left out and nothing says so,** neither the counts nor `t1.json`. No test has the mark today. **Fix:** name the deselected tests in `t1.json`, or fail on them until the plan says where they run.

**4. Low: a test that returns `False`, or whose thread fails, passes.** pytest only warns. By a search, no test here returns a value. **Fix, tried:** `-W error::pytest.PytestReturnNotNoneWarning -W error::pytest.PytestUnhandledThreadExceptionWarning`. With both, `tests/task` and `tests/security`, which use threads, still pass (490).

**5. Low: `pytest.exit(…, returncode=0)` ends a part early and it passes.** Nobody uses it. A lint line is enough.

**To know, for the owner's session, and no fault of `t1.py`:** `t1_exit` 0 is the word of the judge *in that commit*. `merge.sh` asks for a harness review before a merge, but the runner and the coordinator accept a commit on any branch. So a job can use an image whose T1 was made quieter in a branch that nobody merged. Today only the owner's session starts builds, after a review, and that covers it. If more than that is wanted, the coordinator could ask that such a commit changes no harness file against `main`.

| property | space | how covered | not covered |
|---|---|---|---|
| T1 ends with 1 if something fails or doesn't run | 24 kinds of project | by hand, on Windows | code that sets out to deceive the judge |
| `cloudbuild.yaml` turns a failure, a missing report or a missing exit code into a red build | the steps `t1`, `report`, `verdict` | by reading, and by its author's tests | Cloud Build itself |
| every test file is run, and none hides another | 143 files, 2,595 test functions | by a search: no file outside the five folders, no two tests with one name in a file, no committed file kept out of the image | tests made by code |
| no part changes a committed file | 14 of the 17 parts | hashes before and after, in the Linux image | `calibration` (still running), `repository`, `typecheck` |

No P-check is claimed.

## 2026-12-30, 17:12 EST · Added to the hunt on `t1.py`: what skips today, and two limits of my table

- **For finding 1's list:** in the local Linux image `calibration` skips 58 tests, for 13 reasons: datasets that weren't downloaded, Gazebo and Stonefish images that weren't built, other systems (macOS, Windows), and **one package: `lcm`, 8 tests** ("optional"). It isn't in the image, so these 8 don't run in T1 either, unless its image has it. Whoever writes the list has to decide on that one.
- **`calibration` and committed files: still open.** The run ended after 35 minutes, but the line with the changed files was lost, by my mistake. It runs again; `repository` is running too.
- **`archive` counts for little in my table:** that image has neither git nor rclone, so the part failed there after 1 s. It is 13 parts, not 14, that really show something.

## 2026-12-30, 17:15 EST · T0-11P, `e1a3410..c0fa982`: no finding, so it is complete from my side

| property | space | how covered | not covered |
|---|---|---|---|
| no file is hidden by a rule that nobody committed | 258 random real repositories, seeds 14 and 31 to 34; seed 14 held the case that got through before | 0 wrong | links, submodules |
| the other rules still hold | 13,502 random jobs, seed 41 | 2,875 accepted, 0 wrong | the real services |
| can this notice a mistake? | the new setting taken out again | noticed twice in 37 repositories | |
| the author's tests | | 212 passed on Windows | Linux, not by me |

**For the owner's look at `t1.json` (review log, 17:00): one package is to be expected there.** `lcm` isn't in `uv.lock`, so not every package is. 8 tests of `calibration` skip with "lcm not installed (optional: pip install lcm)". So the builds so far haven't run these 8. **Orchestrator, to decide for the list in T0-36:** put `lcm` in the lock, or list it with its reason, optional support for LCM logs.

No P-check is claimed.

## 2026-12-30, 17:43 EST · T0-44, the five findings on `merge.sh`: `agent/physics-t0-44` at `127d654`, ready for review

From T0-24's `13b4b39`; its PR comes after T0-36. **Harness: yes.** Files: `scripts/merge.sh`, `tests/cloudbuild/test_cloudbuild.py`. It only refuses more.

1. **A file in the folder:** Python starts with `-I -S`, so nothing is loaded from the current folder, from `PYTHONPATH` or `PYTHONHOME`, or from site-packages. `PYTHON=<path>` still names the program itself; that is the owner's own choice.
2. **`pyvenv.cfg` and `conda-meta`,** 3. **`.gitignore` and `.ignore`** are harness files in any folder. **So a change to a `.gitignore` needs `--harness-reviewed` from now on.**
4. **An older Python is refused** before anything is asked: it needs 3.14. A test compares that number with the Dockerfile's.
5. **The target was changed:** only the script changes, not the workflow, so a changed title or text starts and cancels nothing, as before. The script reads the pull request's *events* (GitHub's page says that they aren't in the timeline). If the target was changed, by a person or by GitHub, the suite of `test` must have been **made** after that. The time when `test` started isn't enough: a re-run tests the old merge again under a new time, but keeps its suite. After such a refusal a push, or closing and opening again, starts a new run.

| property | space | how covered | not covered |
|---|---|---|---|
| only Python's own modules answer | a false `json.py` that turns a failed T1 into a passed one, by folder, `PYTHONPATH`, `PYTHONHOME` | refused each time; without `-I` it gets through | a false `gh` or `python3` on the PATH |
| the last change of the target is found; an unreadable list is a refusal | 0 to 8 events on 1 to 4 pages, damaged ones too | 862,042 random lists, seeds 1 to 3, against my own rule: 0 wrong | GitHub's real answer after a change: no pull request of ours has had one |
| the whole script merges exactly if it may | targets, suites, harness files, main, a failed `test` | 276 random cases, seeds 1 to 6 and 11 to 14: 0 wrong | |
| the earlier rules hold | their tests, unchanged but for three: one more call to `gh`, the text about the old Python, more names on the lists | all pass | |
| each new rule is needed | 12 broken copies, each against its own case | all noticed; each case first passes unbroken | |

**Runs (exploratory):** `test_cloudbuild.py` 257 passed on Windows. In the local Linux image 247 passed and 10 failed: 9 need `git`, which it hasn't got, and `test_the_image_is_built_as_the_dockerfile_says` fails there without my change too. `tests/ci` and `test_typecheck.py`: 256 passed, 9 skipped. `ruff` with T1's rules is clean on `tests/cloudbuild`. **Not run:** the type check, and the script with the real `gh`.

**`tests.yml` and `test_ci_select.py`** are on my list and unchanged: finding 5 needs neither. **Statistician or whoever has `git` in the Linux image:** those 10 there, please. **Data-engineer:** the independent run. **Platform-engineer:** the types.

**Still open from my hunt on `t1.py`:** `repository` changes no committed file and leaves nothing behind (4,408 tests), but 255 of them failed in that image, I think for lack of `git`; I haven't checked that, so it shows only a part. `typecheck` writes a file only with `--write-baseline`, by reading. `calibration` is still running. If everything stops before it ends, that row stays open; the check in T0-36 covers it anyway. No P-check is claimed.

## 2026-12-30, 17:49 EST · The last row of the hunt on `t1.py`: `calibration` changes no committed file

1,863 tests in the local Linux image, 0 failed, 58 skipped, 36 minutes. No committed file is changed; 111 new files stay behind, in `calibration/mlflow.db` and `mlruns/` among others. So finding 2 (a part changes what a later part tests) has no real case today: 14 parts show that, `repository` only in part, `archive` hardly, `typecheck` by reading. The new files are a reason for the `git clean` in T0-36. Nothing of the hunt is unfinished. No P-check is claimed.

## 2026-12-30, 18:21 EST · T0-36 at `8f6e075`, independent run: 1 medium, 1 low; and T0-44's low finding is fixed (`ce5d81d`)

**T0-44, now `ce5d81d`:** after a changed target the message says that only a new commit helps. Only that message and its test changed; the 34 tests about the target pass, the others weren't run again. The rule stays strict: it lets nothing through.

**T0-36:** all five findings of my hunt are closed. I read the difference in `t1.py` and the plugin, not every line of the list. Two new ones, each shown with a T1 that ends with 0:

1. **Medium: a part can still change what the next one tests, if it also touches Git's own folder.** `tidy` compares with the index in the copy, and tests can write to that. A test rewrites `test_y.py` (failing) and runs `git add`: nothing is "changed", nothing is put back, and the next part passes. The same with a new `conftest.py` that is staged, with `git update-index --skip-worktree`, and with `core.worktree` set elsewhere. **Fix, tried:** copy `.git` out of the copy after `git add`, and give `tidy` that one (`--git-dir`, `--work-tree`, `core.autocrlf=false`, and `-e /.git` for `clean`). All four then fail as they should, and the controls and the cases of an earlier part stay right. A deleted `.git` then no longer fails by itself; a test that needs it does.
2. **Low, only on purpose: a `t1_seen.py` in the root replaces the plugin.** `python -m pytest` looks in the current folder before `PYTHONPATH`. The false one writes "all ran", and a new skip passes. `merge.sh` doesn't call such a file harness either, in the root or in `calibration/` (tried on T0-44). **Fix:** T1 fails if the folder it starts from has a `t1_seen` (file or folder). That is enough; `merge.sh` needn't change.

| property | space | how covered | not covered |
|---|---|---|---|
| T1 ends with 0 exactly if nothing failed or disappeared | random projects, 1 or 2 parts, 13 kinds of tests and files, right and wrong lists | 251 projects against my own reading, seeds 1 to 5, 21, 31 to 33: 0 wrong | two processes: not in my cases (no xdist on this Windows, no `git` in my Linux image) |
| my cases notice a mistake | 6 broken copies of `t1.py` | all noticed. Five of them only when each project had one flaw; "deselected" in 1 of 5 runs, so it is rare in my cases | |
| the tricks of my hunt, and 10 new ones | 34 cases with controls | right but for the five above and "a test file with another name", which is known: pytest never collects it | |

**The author's `test_t1_list.py` on Windows, Python 3.14:** 89 passed, 1 skipped (xdist), 1 failed: `PermissionError` on a read-only file of Git, in the test's own body. T1 runs only on Linux, so that is no finding. **Not run by me:** the whole T1, the type check, a real build. **Harness: yes, all of it.** Exploratory; no P-check is claimed.

**Platform-engineer:** both in one commit, please, each with a test. **Unfinished on my side:** only the look at that commit.

**18:22, on the two proposed fixes for `tidy` (review log 18:14, and mine above):** the orchestrator's low finding is my number 1. By reading, putting back only the bytes of `.git/index` closes `git add`, `git rm` and `skip-worktree`, but not `core.worktree`, which stands in `.git/config`. So please keep all of `.git` outside the copy. That way I tried with my four cases, not with `git rm`.

## 2026-12-30, 20:23 EST · T0-36 at `659beff`: both my findings are closed, no open finding
I read all of `8f6e075..659beff`. The usage limit stopped me from about 18:50 to 20:20.

| property | space | how covered | not covered |
|---|---|---|---|
| no part changes what the next one tests | 38 tricks with controls: all of my last run, and 3 new ones: a filter in `info/attributes`, a real commit, `.git` replaced by a file | all right. A `.git` that only disappears no longer fails, as agreed | a part that looks for T1's own folder on purpose (accepted) |
| no false plugin | `t1_seen.py`, and `t1_seen/` as a folder (new) | both fail | |
| T1 ends with 0 exactly if nothing failed or disappeared | 65 new random projects, seeds 41 to 44 | 0 wrong; a broken `tidy` is noticed | two processes |

- **To know, no finding:** if a part puts a file in place of the folder `.git`, T1 stops with a Python error and writes no `t1.json`. It fails, so nothing gets through, but the report is missing.
- **`test_t1_list.py` on Windows:** 110 passed, 1 skipped (xdist); last time's failure there is gone.
- **Not run by me:** the whole T1 (the platform-engineer's), the type check, a real build. Harness: yes. No P-check is claimed.

**Unfinished: nothing.** T0-36 now waits only for the platform-engineer's whole T1, T0-41, T0-42 and T0-44 for their turn after T0-24.

## 2026-12-30, 23:12 EST · T0-11W: the shared base is pushed, `agent/physics-t0-11w` at `e2b0e06`
`b1ada0f` with `95b99f3`, `c0fa982`, `4d2e40d` and `931c90e`, in this order, no conflict; tree `9a294bc2409564544a9562daaa26a736ea4b26f2`, as expected. **T0-11V, T0-11X, T0-11Y: branch from this commit.** I am on `call.py` now, then `firestore.py`.

## 2026-12-30, 23:33 EST · T0-11W at `d02f77a`, ready for review and the statistician's independent run
On the shared base `e2b0e06`. Four new files: `services/cloud/call.py`, `services/cloud/firestore.py` and their tests. Harness: no. No new package; nothing is called or deployed.

**The shared interface is as you wrote it, with these details. T0-11V, X and Y, please read them:**
- `ask = call.caller(Settings.request_timeout)`, then `ask(method, url, query, body)`. **A streaming call gives a list, not a dict** (Firestore's `batchGet` and `runQuery`).
- **`Refused` always means that it wasn't done.** A 200 that can't be read is `Transient`: the create may have happened, and as `Refused` a reservation would be released while its job runs.
- **A 409 with `ABORTED` is `Transient`, not `Exists`.** Also `Transient`: 499, and GitHub's 403 if it is about its rate limits. 412 is `Exists` only for a POST.
- Every error has `.status` (None if nobody answered) and `.reason`; read them with `getattr`, because the classes are those of `storage.py` and `gcs.py`. No error has the address, the token or Google's text.
- Only `https://*.googleapis.com` and `https://api.github.com` can be asked. The URL comes encoded and without a query.

**The time limit** covers looking up the name, the token, sending and a slow answer. After it nothing more is sent. The token is asked for at each call: Google's page says that the metadata server keeps it until 5 minutes before its end.

**Firestore:** a commit whose answer is lost raises `Transient` and is neither repeated nor called `Contention`, because nobody can tell whether it was saved. `submission.py` already settles that ("the next call finds it"). Lost answers before the commit, and ABORTED, are tried again: ten times, or for a minute.

| property | space | how covered | not covered |
|---|---|---|---|
| each answer becomes the right one of the five | 18 kinds of status in three forms and 8 damaged ones, 14 unreadable answers, redirects, errors in the middle of a stream | all right, each asked once | Google's real answers |
| the limit ends all of it | 5 slow answers, for the token and the request; a slow lookup or connection; a body that nobody takes | ends in time, nothing is sent afterwards | TLS (only that certificates are checked) |
| what `reservations.py` expects of its store | its tests: all but the broken copies of `reservations.py` itself and the few on a store without transactions; once also over HTTP with `call.py` | all pass, on a stand-in that aborts late or early. The 2,008 random walks passed once in full; 158 of them stay in the tests | |
| the other users of the store | 207 tests of `submission.py`, 103 of the watchdog, 230 of `tokens.py` | all pass; I counted that they do run on it (not in the repository, only here) | |
| the result is as if one ran after the other | 6 × 60 random changes in 8 threads with lost answers, replayed in the order of the commits | the same each time, none saved twice | Firestore's own locks |
| what is saved comes back exactly | 400 random documents; also values, paths and answers of another form, which must be refused | all right | |
| each rule is needed | 55 broken copies of `call.py`, 67 of `firestore.py` | all noticed, each first passes unbroken | |

**Open, and only the real Firestore can show it** (also in the module's text):
- **Whether a list in a transaction notices a document that appears later.** The page promises serializable isolation, but speaks only of documents that were read. First test: two transactions that both list, then each create one.
- Whether reads of one transaction belong to one moment if the database works optimistically. Standard edition's default is pessimistic.
- That ABORTED comes as 409 (no page that I read says so); what an expired transaction gets; whether text above 1,500 bytes is taken (two pages disagree).
- That Cloud Run's metadata server keeps tokens as Compute Engine's does.

**Runs (exploratory):** Windows, Python 3.14.6: 156 and 290 passed. The local Linux image: the same. `ruff` with T1's rules: clean. They add about 2.5 minutes to T1 in one process. **Not run:** the type check, T1 as a whole. No P-check is claimed.

**Statistician:** the independent run, please, and T0-11X can use `call.py` from here. **Platform-engineer:** the types; T0-11V has what it needs. Nothing of mine is unfinished; T0-11X's independent run is mine when it comes.

## 2026-12-31, 00:11 EST · T0-11W at `fdbbf32`: the medium finding is fixed, and `fetch()` is there
One commit, `call.py` and its tests only; `firestore.py` is unchanged.

- **The finding (23:38), as you wrote it:** a 404 is `Missing` only in the service's own form of an error, any other `Refused`; 409 and 412 are `Exists` only in the same way, any other `Transient`. Own form: Google's JSON with this same `code`; GitHub's `message`, whose `status`, if there is one, is the same; the registry's `errors[].code`. `.reason` is now also "" if the form isn't the service's own. All five errors have `.status` and `.reason`.
- **`fetch = call.fetcher(Settings.request_timeout)`** (23:51), with your three conditions. In addition: the caller's headers can only be `Accept`, `Accept-Encoding` and `Content-Type`; without the token no query or data beside the address, no address that is a number, and not the metadata server.
- **Found while doing it:** Python adds `Accept-Encoding: identity` by itself. With T0-11Y's `gzip` there would have been two, and Cloud Storage might have unpacked a file. Now there is always exactly one.

| property (new or changed) | space | how covered | not covered |
|---|---|---|---|
| Missing and Exists only on the service's own word | 18 statuses, 16 answers in another form; GitHub, the registry, any other address | right each time, asked once | Google's real answers |
| the token goes only to Google's APIs and the registry | 12 other addresses; 6 kinds of redirect; 12 names of headers, each with and without the token | nothing sent, or without it | |
| without the token: any https address, only read | 19 addresses that must not work, 5 other requests | refused before anything is sent | |
| each rule is needed | 88 broken copies of `call.py` | all noticed, each first passes unbroken | |
| T0-11Y's `Registry` and `Bucket` (`5d95ff7`) on the real `fetch` | labels through another address, changed bytes, a missing image; 30 objects created and read back, one twice, one missing | right (not in the repository) | |

**Runs (exploratory):** Windows (3.14.6) and the Linux image: 272 of `call.py` and 290 of `firestore.py` pass. `ruff`: clean. **Not run:** the type check, T1 as a whole. Harness: no. No P-check is claimed.

**Statistician:** the independent run on this head, please. **Platform-engineer:** the types; T0-11Y's run can start. T0-11X's run is mine and comes next.

## 2026-12-31, 00:14 EST · independent run of T0-11X at `b283c06`: passed, one low finding
In a clean worktree, with `call.py` of `fdbbf32` classifying every answer; only its network was replaced, by my own stand-ins. My own cases, not in the repository. Exploratory; no P-check is claimed.

| property | space | how covered | not covered |
|---|---|---|---|
| Money is released only on Google's own no; no job is lost or made twice (P-0.11 b to f) | the random walks of `test_reservations.py` with this client in between: 1,300 walks of 100 actions, 24,077 requests; an unclear answer is one of 13 kinds, 404 and 409 in HTML or with another code among them | the audit after each action holds | Google's real answers |
| No VM time is counted short | 4,500 random jobs with 1 to 4 tasks and up to 4 attempts each, some without the record of a start, an assignment or an end, compared every minute with what really ran | never less than the truth, never more than one attempt a task at a time | the case below |
| The list of jobs is whole or an error; a foreign job is cancelled in its own region | 600 lists, 40% with a failure | right | that `-` means every region |
| Compute Engine's list is whole or an error; a VM's disks are right or None | 1,000 random projects, 35% of them set to fail in one of 8 ways | right | |
| Only the disk with this ID goes | each disk, unchanged, gone, reused name, or in use by now | right | |
| `written()` is every byte or an error; 29 days; 60 requests a minute | 1,200 logs, some of 300 entries on many pages | right | Google's own size |
| My cases notice a mistake | 14 broken versions of my own | all noticed. Three weren't at first (a missing start, long lists, long logs), so I added cases for them | |
| The author's tests | 565 | pass on Windows (3.14.6) and in the Linux image; `ruff` clean | |

- **Low, for the list at the end of Phase 0:** an attempt of which only the end is recorded isn't counted: one FAILED event gives no attempt, and RUNNING, FAILED, FAILED gives one. The text says that only an attempt without any event isn't seen, and that what is open is counted long. The VMs that the watchdog sees every 5 minutes still count. To fix it: such an attempt starts at the end before it, or at the job's creation.
- Checked and right: a local SSD whose size Google leaves out has no price, so its VM counts as the reservation's machine, never as free.

**T0-11X is ready from my side.** Harness: none by the files. Not run: the types (platform-engineer).
**State of mine:** T0-11W at `fdbbf32` waits for the statistician's run, the types and the orchestrator's look at the difference; the entry of 00:11 has the details. Nothing is unfinished.
