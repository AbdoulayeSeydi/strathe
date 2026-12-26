# data_calibration log

Implementation packages, newest last: date, task ID, files changed, problem, tests added, test results (summary lines), limitations, dependencies, plan references.

## 2026-12-25 · T0-03 · Data registry schema and validator (branch `agent/data-t0-03`)

**Problem.** Nothing recorded what data Strathe holds, whether it may be used, or what it has been used for, so an unlicensed or
already-used dataset could pass unnoticed (plan §2e, Phase 0 step 3, A-077, A-079 to A-082).

**Files changed** (all new, except this log)
- `data_registry/schema/`: `source`, `partner_source` and `vehicle` schemas (JSON Schema), and a README for whoever writes records.
- `scripts/registry_check.py`: checks each record against its schema, then the rules between fields and records. The rules are listed
  at the top of the script.
- `tests/registry/test_registry_check.py`: made-up records only.

**Tests** (PC, exploratory; Python 3.13.5, PyYAML 6.0.3)
- `python -m pytest tests/registry`: 91 passed in 1.63s. This covers the task's finish line: a missing, empty, blank or invalid
  `rights_status` or `licence_scope` is rejected in both source and partner records.
- `python scripts/registry_check.py`: ok: 0 records (records are T0-04)
- `calibration/` is untouched, so its suite wasn't run.

**For the reviewer to check or decide**
1. **Paths.** The plan has one `data_registry/schema.json`, with records in `sources/` and `vehicles/`. The tasks have
   `data_registry/schema/` and `data_registry/records/`. I followed the task. The check finds records in any subfolder, so T0-04 can
   use either layout.
2. **Partner records have their own schema** with no field for names, sessions, files, counts or hashes (A-082). Their IDs must look
   like `partner_a_pool`.
3. **`CLEARED` is strict.** It needs a scope that covers the data, the saved licence text or the owner's written confirmation,
   attribution, and commercial use, derived models, cloud storage and archive copies all `allowed`. `declared_on_dataset` always needs
   the owner's confirmation (A-081).

**Limitations**
- It can't recognise a partner's name typed into another record's free text.
- It checks records, not data: it doesn't open files, compare them with the listings, or confirm that a licence says what the record
  claims.
- Not built here: refusing jobs by gate (P-1.9), passing rights on to derived files (P-0.16), and counting vehicles for a claim
  (P-1.12). The fields they need are in the schemas.
- The checker reads only the JSON Schema keywords these schemas use, and refuses any other, so no new package was needed.

**Dependencies on other agents**
- **owner, T0-04L:** T0-04 needs the file listings. The listing format isn't fixed anywhere; one row per file with path, bytes and
  SHA-256 would do. **Listings of partner folders must not be committed as they are:** they hold file names, counts and hashes,
  which A-082 keeps out of Git. T0-04L's "listings committed" needs an exception for them.
- **platform, T0-08:** `strathe-t1` should run `pytest tests/registry` and `python scripts/registry_check.py`.

**Plan references.** §2e, Phase 0 step 3; A-072, A-077, A-079, A-080, A-081, A-082, A-085; prepares P-1.9, P-1.12 and P-0.16.

## 2026-12-26 · T0-03 · Review findings on PR 124 (branch `agent/data-t0-03`)

**Files changed.** `data_registry/schema/` (three schemas and a README) → `data_registry/schema.json`; `scripts/registry_check.py`;
`tests/registry/test_registry_check.py`; this log.

**Findings** (numbers from `AGENT_LOGS/review.md`)
1. **Partner `CLEARED`:** always refused, until the record can hold the evidence.
2. **One raw file, one role:** refused if sessions cut from one raw file have different roles, `unassigned` included.
3. **Sealed sessions:** no use at all, or scored exactly once (with the ingestion that needs). Anything else is refused.
4. **`used_in_development: false`:** refused if the vehicle has a use that the frozen procedure doesn't explain. Partner sources too. *To check:*
   P-5.6 calibrates each vehicle in V on its unsealed sessions, so "was ever fitted" would exclude every vehicle tested. The frozen
   uses are fit and score on `proper_training`, score on `conformal_calibration` and `sealed`, and ingestion on all three. Every
   other use counts as development, as do an incomplete history and a use that no session accounts for.
5. **Sessions and gates:** a repeated `session_id` and a use missing from the source's history are refused. G4 on needs channels, G6 on
   needs sessions that all have a role, G7 needs a converted file. (G4 and G6 follow the plan's gate table; the finding named G7.)
6. **Unexpected files:** anything but `schema.json`, a `.yaml` or `.yml` record in `sources/` or `vehicles/`, and what is in `listings/` and
   `deletions/` is refused. The contents of those two folders aren't checked.
7. **One `schema.json`,** by `kind`. The three schemas are unchanged (compared with commit 7276c52 as data).
8. **Values:** dates and times that don't exist or are in the future, `start_time` that isn't ISO 8601 or `unknown`, infinite and NaN rates, and a
   licence, confirmation or private-record hash equal to any data file's in the registry are refused.
9. **Rule 7:** the table below. The merge of `main` waits for PR 123.

**Also found and fixed.** An ID or hash ending in a line break, non-ASCII digits, and a file, vehicle, source or configuration listed
twice were accepted. Four tests had a memory address in their names, so the names changed on every run.

**Constant.** "In the future" means after today's date in UTC+14, the zone furthest ahead (IANA tz database, Pacific/Kiritimati). Checked
against all 598 zones in this PC's copy: the largest offset in 2026 is 14 h. **So the check depends on the clock:** a record refused as
future-dated is accepted once that day comes. Tests pass a fixed date. Nothing else depends on the time or the machine.

**Tests** (PC, exploratory; Python 3.13.5): `python -m pytest tests/registry`: 201 passed. `python scripts/registry_check.py`: ok: 0 records.

**Limitations**
- The registry has no records yet, so all of this rests on made-up ones.
- A development use of the same kind as a frozen one (a second fit, say) isn't seen if no session lists it.
- The check can't tell whether a hash, licence or permission is true, or recognise a partner's name typed into another record.
- No standard JSON Schema validator is installed here, so `schema.json` has been read only by this script.

**Rule 7: broken on purpose.** Each condition was forced true and false, each part of a compound condition dropped, and each report
skipped, one at a time, in copies: 314 breaks. All 198 tests failed for at least one. The table has 83 breaks that cover them all. Three
breaks made no test fail because the committed schema gives them nothing to change (`:107` additionalProperties, `:114` twice). Two
more showed gaps, now closed by three tests, which fail when `main()` isn't called, when its exit code is dropped (`:357`), and
when every `repeat_of` is refused (`:308`).

| Broken in `scripts/registry_check.py` | First test that fails |
|---|---|
| `L324 len(rel.parts) > 1 and rel.parts[0] in NOT_RECORDS or name == SCHEMA.name → False` | `listings_and_deletions_are_not_records[deletions]` and 2 more |
| `L283 out += [(name, f'{field}: this is the hash of a data file in {data[h]}') for field, h in eviden → pass` | `a_private_record_isnt_a_data_file` and 2 more |
| `L248 out += [f'its history has {u}, which no session explains' for u in sorted(unexplained)] → pass` | `a_development_vehicle_cant_be_called_fresh[changes1-its history has fit, which no session ex` and 2 more |
| `L229 s['role'] == 'sealed' and s['uses'] and (sorted(s['uses']) not in (['score'], ['ingestion', 'sc → drop1` | `one_wrong_thing[changes54-sessions: raw file bbbbbbbbbbbb... has sessions in more than one r` and 2 more |
| `L225 s['uses'] and (not history) → drop0` | `a_fresh_vehicle_may_be_tested_with_the_frozen_procedure[changes0]` and 2 more |
| `L157 out.append('rights_status: REFUSED, but the source is still active or permitted for testing') → pass` | `one_wrong_thing[changes10-rights_status: REFUSED, but]` and 2 more |
| `L153 out += when_errors(f'use_history[{i}].date', use['date'], today) → pass` | `one_wrong_thing[changes34-use_history[0].date: '2026-02-30' isn't a real date]` and 2 more |
| `L135 raise ValueError → pass` | `one_wrong_thing[changes32-sessions[0].start_time: ]` and 2 more |
| `L98 kind and (not isinstance(value, TYPES[kind]) or (isinstance(value, bool) and kind != 'boolean') → False` | `one_wrong_thing[changes27-size_bytes: True should be integer]` and 1 more |
| `L335 isinstance(r, dict) → True` | `unusable_files_are_reported[- 1\\n-kind: should be one of]` and 1 more |
| `L333 out.append(f"{name}: can't be read: {' '.join(str(e).split())}") → pass` | `unusable_files_are_reported[a: [1-can't be read]` and 1 more |
| `L316 today or (datetime.datetime.now(datetime.timezone.utc) + LATEST_ZONE).date() → drop0` | `states_the_plan_allows[changes0]` and 1 more |
| `L309 out.append((name, f"repeat_of: no other source {r['repeat_of']}")) → pass` | `one_wrong_thing[changes23-repeat_of: no other source elsewhere]` and 1 more |
| `L306 other and s['configuration_id'] not in {c['configuration_id'] for c in other['configurations']} → drop0` | `missing_vehicle_and_source` and 1 more |
| `L229 s['role'] == 'sealed' and s['uses'] and (sorted(s['uses']) not in (['score'], ['ingestion', 'sc → drop2` | `a_fresh_vehicle_may_be_tested_with_the_frozen_procedure[changes2]` and 1 more |
| `L213 out.append(f'files[{i}].raw_sha256: a converted file must name a raw file of this record') → pass` | `one_wrong_thing[changes18-files[1].raw_sha256: a converted file must name]` and 1 more |
| `L203 gate >= 7 and (not any((f['form'] == 'converted' for f in r.get('files', [])))) → drop0` | `one_wrong_thing[changes14-gate: G5 needs its files]` and 1 more |
| `L202 out.append(f"gate: {r['gate']} needs its sessions listed, each with a role") → pass` | `one_wrong_thing[changes51-gate: G6 needs its sessions]` and 1 more |
| `L197 out.append(f"gate: {r['gate']} needs its channels listed") → pass` | `one_wrong_thing[changes49-gate: G5 needs its channels]` and 1 more |
| `L189 out += [f"permissions.{k}: CLEARED needs 'allowed', not {v!r}" for k, v in r['permissions'].ite → pass` | `one_wrong_thing[changes3-permissions.commercial_use: CLEARED needs]` and 1 more |
| `L155 out.append(f"rights_status: CLEARED, but licence_scope {r['licence_scope']} doesn't cover the d → pass` | `one_wrong_thing[changes0-rights_status: CLEARED, but licence_scope none]` and 1 more |
| `L138 clock → False` | `one_wrong_thing[changes36-sessions[0].start_time: ]` and 1 more |
| `L117 out.append(f"{where}: {value!r} isn't a finite number") → pass` | `one_wrong_thing[changes40-channels[0].rate_hz: inf isn't a finite number]` and 1 more |
| `L93 value is None or (isinstance(value, str) and (not value.strip())) → drop1` | `one_wrong_thing[changes43-title: blank]` |
| `L83 'items' in schema → False` | `schema_with_a_keyword_the_checker_ignores_is_refused` |
| `L61 r[0] != 'tag:yaml.org,2002:timestamp' → nofilter` | `unquoted_dates_are_accepted` |
| `L354 found → True` | `command` |
| `L346 found.append("the file must be named after the record's ID") → pass` | `an_id_is_used_once_and_names_the_file` |
| `L336 not isinstance(kind, str) or kind not in schemas → drop1` | `unusable_files_are_reported[kind: dataset\\n-kind: should be one of]` |
| `L336 not isinstance(kind, str) or kind not in schemas → drop0` | `unusable_files_are_reported[kind: [source]\\n-kind: should be one of]` |
| `L324 len(rel.parts) > 1 and rel.parts[0] in NOT_RECORDS → drop0` | `an_unexpected_file_is_refused[listings]` |
| `L307 out.append((name, f"sessions[{i}].configuration_id: vehicle {s['vehicle_id']} has no {s['config → pass` | `one_wrong_thing[changes22-sessions[0].configuration_id: vehicle rov_one has no loaded]` |
| `L303 out.append((name, f"vehicle_ids: vehicle {v} doesn't list source {r['source_id']}")) → pass` | `links_between_records` |
| `L295 v == r['vehicle_id'] or get('vehicle', v) is None → drop1` | `links_hold_both_ways` |
| `L295 v == r['vehicle_id'] or get('vehicle', v) is None → True` | `a_vehicle_lists_a_thing_once[changes2-possible_same_as: rov_two is listed twice]` |
| `L291 other and (not r['used_in_development']) → drop0` | `a_missing_source_is_reported_for_a_fresh_vehicle` |
| `L250 s['vehicle_id'] == vehicle_id → True` | `another_vehicles_development_session_doesnt_count` |
| `L228 out.append(f"sessions[{i}].uses: {', '.join(sorted(set(s['uses']) - history))} isn't in the sou → pass` | `one_wrong_thing[changes60-sessions[0].uses: score isn't in the source's use_history]` |
| `L226 out.append(f"sessions[{i}].uses: this session was used, but the source's record says otherwise" → pass` | `one_wrong_thing[changes17-sessions[0].uses: this session was used]` |
| `L224 out.append(f'sessions[{i}].raw_sha256: not a raw file of this record') → pass` | `one_wrong_thing[changes21-sessions[0].raw_sha256: not a raw file]` |
| `L215 out.append(f'files[{i}].raw_sha256: only a converted file has one') → pass` | `one_wrong_thing[changes20-files[0].raw_sha256: only a converted file]` |
| `L209 out += repeat_errors('sessions', [s['session_id'] for s in sessions]) → pass` | `one_wrong_thing[changes68-sessions: s1 is listed twice]` |
| `L208 out += repeat_errors('files', [f['sha256'] for f in files]) → pass` | `one_wrong_thing[changes67-files: ccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc` |
| `L206 out.append(f"state_reason: missing, and the state is {r['state']}") → pass` | `one_wrong_thing[changes12-state_reason: missing]` |
| `L204 out.append(f"gate: {r['gate']} needs a converted file") → pass` | `one_wrong_thing[changes53-gate: G7 needs a converted file]` |
| `L199 out.append(f"gate: {r['gate']} needs a use_class") → pass` | `one_wrong_thing[changes13-gate: G5 needs a use_class]` |
| `L193 out.append(f"gate: a BLOCKED_RIGHTS source can't be past G1, but it is at {r['gate']}") → pass` | `one_wrong_thing[changes8-gate: a BLOCKED_RIGHTS source]` |
| `L192 gate >= 2 and r['state'] == 'BLOCKED_RIGHTS' → drop0` | `states_the_plan_allows[changes6]` |
| `L191 out.append(f"gate: {r['gate']} needs G2, and licence_scope {r['licence_scope']} fails it") → pass` | `one_wrong_thing[changes7-gate: G5 needs G2]` |
| `L188 out.append('licence.attribution: CLEARED needs the attribution wording') → pass` | `one_wrong_thing[changes6-licence.attribution: CLEARED needs]` |
| `L186 out.append("licence.text_sha256: CLEARED needs the saved licence text or the owner's confirmati → pass` | `one_wrong_thing[changes5-licence.text_sha256: CLEARED needs]` |
| `L185 not confirmed and 'text_sha256' not in licence → drop0` | `states_the_plan_allows[changes8]` |
| `L184 out.append("rights_status: CLEARED with scope declared_on_dataset needs the owner's written con → pass` | `one_wrong_thing[changes2-rights_status: CLEARED with scope declared_on_dataset]` |
| `L181 r['rights_status'] == 'CLEARED' → True` | `states_the_plan_allows[changes1]` |
| `L180 out += repeat_errors('vehicle_ids', r['vehicle_ids']) → pass` | `one_wrong_thing[changes66-vehicle_ids: rov_one is listed twice]` |
| `L179 out += when_errors('licence.owner_confirmation.date', licence['owner_confirmation']['date'], to → pass` | `one_wrong_thing[changes33-licence.owner_confirmation.date: '2026-04-31']` |
| `L162 r['use_history'] or not r['use_history_complete'] → drop0` | `one_wrong_thing[changes16-confirmatory_eligible: needs]` |
| `L161 out.append('internal_testing: data without a licence may be tested on only if already held (A-0 → pass` | `one_wrong_thing[changes9-internal_testing: data without a licence]` |
| `L160 testing and r['licence_scope'] in ('none', 'code_only') and (not r['held']) → drop1` | `states_the_plan_allows[changes5]` |
| `L160 testing and r['licence_scope'] in ('none', 'code_only') and (not r['held']) → drop0` | `states_the_plan_allows[changes4]` |
| `L159 out.append("internal_testing: a WITHDRAWN source can't be used") → pass` | `one_wrong_thing[changes11-internal_testing: a WITHDRAWN source]` |
| `L158 r['state'] == 'WITHDRAWN' and testing → drop1` | `states_the_plan_allows[changes13]` |
| `L119 out.append(f"{where}: {value!r} is below {schema['minimum']}") → pass` | `one_wrong_thing[changes26-size_bytes: -1 is below 0]` |
| `L116 isinstance(value, float) and (not math.isfinite(value)) → drop1` | `states_the_plan_allows[changes9]` |
| `L111 out.append(f"{where}: needs at least {schema['minItems']}") → pass` | `one_wrong_thing[changes44-use_class: needs at least 1]` |
| `L246 source['use_history_complete'] → True` | `a_development_vehicle_cant_be_called_fresh[changes3-its use history may be incomplete]` |
| `L108 out.append(f'{here}{k}: not a field of this record') → pass` | `one_wrong_thing[changes28-licnce: not a field]` and 7 more |
| `L103 out += [f'{here}{k}: missing' for k in schema['required'] if k not in value] → pass` | `blank_rights_status_or_scope_is_rejected[GONE-partner-licence_scope]` and 6 more |
| `L170 out.append("rights_status: a partner can't be CLEARED until its record can hold the evidence (a → pass` | `a_partner_cant_be_cleared_without_evidence[allowed-declared_on_dataset]` and 5 more |
| `L327 out.append(f'{name}: unexpected file: a record is a .yaml file') → pass` | `an_unexpected_file_is_refused[b.md]` and 5 more |
| `L230 out.append(f'sessions[{i}].uses: a sealed session may only be scored, once, and ingested for th → pass` | `one_wrong_thing[changes55-sessions[0].uses: a sealed session may only be scored]` and 4 more |
| `L115 out.append(f"{where}: {value!r} doesn't match {schema['pattern']}") → pass` | `a_partner_id_needs_the_partner_schema` and 4 more |
| `L251 out += [f"session {s['session_id']} ({s['role']}) was used for {u}" for u in sorted(set(s['uses → pass` | `a_development_vehicle_cant_be_called_fresh[changes0-session s1 (development) was used for fi` and 3 more |
| `L177 out += when_errors('licence.read_on', licence['read_on'], today) → pass` | `one_wrong_thing[changes29-licence.read_on: '2026-13-45' isn't a real date]` and 3 more |
| `L190 gate >= 2 and (not covers_data(r)) → drop0` | `states_the_plan_allows[changes2]` |
| `L142 day > today → False` | `one_wrong_thing[changes65-sessions[0].start_time: '2099-01-01T00:00Z' is in the future]` |
| `L95 'enum' in schema and value not in schema['enum'] → False` | `blank_rights_status_or_scope_is_rejected['TBD'-partner-licence_scope]` and 15 more |
| `L344 found.append(f'a {kind} record belongs in {FOLDER[kind]}/') → pass` | `a_record_belongs_in_its_folder[-partner]` and 14 more |
| `L246 source['use_history_complete'] → False` | `a_fresh_vehicle_may_be_tested_with_the_frozen_procedure[changes1]` |
| `L329 count += 1 → pass` | `good_records_pass` |
| `L287 other is None → False` | `blank_rights_status_or_scope_is_rejected['   '-source-licence_scope]` and 5 more |
| `L169 r['rights_status'] == 'CLEARED' → True` | `a_record_belongs_in_its_folder[sources-partner]` and 2 more |
| `L178 'owner_confirmation' in licence → True` | `a_vehicle_lists_a_thing_once[changes0-source_ids: lake_rov is listed twice]` and 11 more |
