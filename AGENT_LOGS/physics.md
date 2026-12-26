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
