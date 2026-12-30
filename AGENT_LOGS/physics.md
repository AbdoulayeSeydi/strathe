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

## 2026-12-29 · T0-15B: the five findings on the partner deletion, for review

**Files:** `scripts/archive/delete_partner.py`, `tests/delete_partner/test_delete_partner.py`, this log. Made-up data, fakes and temporary folders only. `--execute` stays refused. No P-check is claimed.

1. **Sealed data in another group's encrypted folder (high).** (a) `manifest_hashes()` gives each object the SHA-256 from its group's own manifest; the contract of `Place.scan()` asks the
   real adapter for it. (b) An object without a usable hash blocks closing in every folder but the partner's own. (c) Manifest lines go only when nothing else is left in that place.
   **One more of the same kind, found while rereading:** a file that only a manifest puts in the partner's folder, and that the request forgot, would have lost its line and stayed.
   The run now stops and asks.
2. **Private lists and merged definitions (medium).** `Item.codes`. One of the partner's codes makes the object class A and leads to its job, so also to the job's results, checkpoints and logs. Without codes it
   blocks closing. A job whose definition is seen only during the run keeps the request open for one more run.
3. **What a job made from an unlisted file (medium).** An input of unknown origin is reported for every job, whoever it names, and so is a file known only by its place that another job read. The run
   refuses until the request settles it. **I report and don't trace by myself:** a common file in a partner job's folder would otherwise pull unrelated jobs into the deletion. Once
   the file is in `objects`, everything made from it is traced.
4. **Links (low).** Counted, never followed, and one that leads outside the scanned folder, or nowhere, blocks closing. `os.walk` does enter Windows junctions, as the statistician wrote; it no longer can.
5. **Logs and Git (low).** `studies-logs` and `git-history` are required places, and come last, so that neither holds up a deletion. Logs go by their job. `GitPlace` is a real adapter: it
   hashes every file that a repository stores, packed or on no branch, and refuses shallow and partial clones. A hit blocks, and nothing is deleted. New option `--repo DIR` for the dry run. This
   repository: 5,367 files in under 3 s.

**Tests:** 296 passed (231 before), 27 of them breaks that a named test must notice (26 on Linux, where links to folders are never entered). `tests/jobs` 548, `tests/ci` 125 and `proofs/test_p0_1.py` 34 passed.
**My own planting, before the statistician's:** 896 cases (4 kinds of file x 14 places x 4 owners x 2 folders x live or old): 790 `CLOSED`, 106 pending. Behind a `CLOSED` only log entries of an unrelated job
stayed. Another 796 random cases with a second copy, a manifest line or a missing MD5: no copy of a named file stayed. A file that nothing names, outside the partner's own storage and jobs, can't be found
by any scan. Both ran before the last addition to point 1, which can only make the program stop more often.

**Changed in existing tests, and why:** the fake cloud copy now takes its hashes from its manifests, so its two other files have a name and a line; the two new places are in the test world and in the expected order; the
test of a copy planted everywhere leaves out those two, which have tests of their own. No expected result was weakened.

**Its limits**
- **For T0-11H:** every `definition.json` and private list needs the codes in its metadata, **an empty list if there are none.** Without that field each open definition blocks every deletion.
- **For T0-15, the real adapters:** the codes; the hashes from each group's manifest, and those of the manifests themselves; one item per job for the logs; every ref of GitHub fetched first, pull requests included; `strathe-checkpoints-ci`.
- A job that read an unlisted file under somebody else's record, when only a bucket holds that file: buckets give MD5, inputs have SHA-256, so nothing links the two. The job schema is the first defence there.
- A link to outside blocks until the folder it leads to is part of what is scanned. If the owner scans a folder with many such links, that means scanning a higher one.
- Git: a copy is found only if it is the same file, byte for byte.

## 2026-12-29 · T0-15B: the finding of the review at 14:58 (a job that nobody knows), and the table of #49

**Fixed.** `Jobs.known()` is new: every job the coordinator has a record of. A job is known if a manifest, the codes on its list or definition, or the coordinator names it. Entries in `studies-logs` of any other job block closing as `unidentified`, a
`fin-` name too. The contract of `scan()` now says that a finalization's entries come under the job it finalizes, found by the reservation.
The same holds for a job's folder in `strathe-results-restricted` and `strathe-checkpoints`, and for a file that lies beside those folders. **I added the restricted volume of the drive,** because once the credit is over that is the only copy. The key of what lies there starts
with `restricted/`; that is in the contract too. A file in such a folder can be settled with `not_partner_data`. Log entries can't, because they have no hash: they wait for the coordinator's word or for their retention.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Log entries and job folders: the partner's go, another known job's stay, all others block | 4 places x 10 kinds of job (the partner's, found in two ways; an untranslated finalization; unknown; a name that only starts the same; no name; known in four ways) | all 40 cases | what the real coordinator and adapter answer (T0-11H, T0-15) |
| Nothing planted stays behind a `CLOSED` if a scan can tell whose it is | 4 kinds of file x 14 places x 4 owners x 5 folders x live or old x plain, in another group's manifest, and for raw data without MD5 | all 5,040 cases, each with a chance of 1 in 4 of a second copy somewhere (seeds 1 to 10): 3,697 closed, 1,045 pending, 298 refused | a file that nothing names, outside the partner's storage and jobs. That is all that was left in 9 cases |
| An unknown job's item: closed only if the item itself is gone | the 288 of those cases in the two buckets and the logs, without a second copy | all; gone in each of the 104 that closed | |
| Every rule is needed | 38 broken rules | all 38 noticed by a named test | rules without a break in the list; T0-15A's have theirs in its own entry |
| It doesn't depend on the machine | Windows; Linux in the image that is on the PC, offline | 356 passed on Windows, 350 on Linux | 5 tests of the Git adapter on Linux, because that image has no `git`. GitHub's check runs them |
| Links | inside, outside, to nowhere; a junction on Windows, a symbolic link on Linux | every case | mounted volumes |
| Git's history | committed and deleted, packed, on no branch, shallow, partial, no repository | every case, with real repositories | what GitHub keeps and this clone lacks |

This replaces the numbers of the entry above. `tests/jobs/test_job_schema.py` 548 passed. No P-check is claimed.

## 2026-12-29 · T0-15B: the statistician's three findings on `5de8fe7`, all fixed

**1 (medium), the encrypted copy.** `Item` has the decrypted name now. Every rule about folders looks at that name where there is one, and at the key otherwise: the partner's job, a job that nobody knows, `restricted/`, private lists and merged definitions. The listing (`--list`) shows it beside the encrypted name, so that a person can judge it.
**2 (low), the root of a restricted bucket.** In `strathe-results-restricted` and `strathe-checkpoints`, whatever isn't in the folder of a known job blocks closing, wherever it lies: `job-zz-9/x.bin`, `x.bin`, `ledger/x.json`. A known job's folder at the root counts as that job's.
**3 (low), MD5 against SHA-256.** In the list of what the program can't do.
**One more of the same kind, added by me:** a file in a folder that is called the partner's (their code, or a prefix of the request), but that nothing names, wasn't asked about if the adapter didn't give an owner. It blocks closing now, in every place, and `not_partner_data` settles it.

**What the owner will see:** a file found only in the encrypted copy is known only by its SHA-256. Until the request gives its MD5 too, the buckets' files that have only an MD5 can't be told from it, so the run stays pending and deletes nothing there. With the MD5 in `objects` it closes, and the file is gone (tested).

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Behind a `CLOSED`, nothing planted is left that is known, or lies in the folder of the partner, their job or an unknown job | encrypted copy: 4 kinds of file x 40 folders x 4 owners x live or old x only there, on the drive too, or in no manifest x with or without its MD5. Root of the two buckets: 4 kinds x 8 folders x 3 owners x live or old | all 8,064 cases, on the final code: 5,496 closed, 2,416 pending, 152 refused; no copy left | `results/<unknown job>` outside `restricted/` in the encrypted copy or on the drive, if nothing names the file: 02 to 06 have such folders of their own. Two things planted at once: the statistician's worlds |
| Nothing of others is deleted | the same runs | every one checked | |
| Every rule is needed | 43 broken rules, 5 of them new | all noticed by a named test | |
| It doesn't depend on the machine | Windows; Linux, offline | 404 passed on Windows; 398 on Linux, one of them in a second run because my first copy lacked the ledger | 5 tests on Linux that need `git`, which the image lacks. GitHub's check runs them |

`tests/jobs` 548 passed. Made-up data only; no P-check is claimed. The statistician's 10,584 cases are theirs to run again.
