"""The data registry's validator, on made-up records. Run: python -m pytest tests/registry"""
import copy
import contextlib
import datetime
import io
import json
import os
import random
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import registry_check as rc  # noqa: E402

A, B, C, D = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)
SOURCE = dict(
    kind="source", source_id="lake_rov", title="Lake ROV runs", owner="A university", held=True, held_since="2026-09-01", version="v1",
    access_route="direct download", citation="Someone, 2025", size_bytes=10, vehicle_ids=["rov_one"], gate="G5", state="ACTIVE",
    rights_status="CLEARED", licence_scope="explicit_data",
    licence=dict(name="CC BY 4.0", text_sha256=A, page="https://example.org/data", read_on="2026-12-25", attribution="Someone, 2025"),
    permissions=dict(commercial_use="allowed", derived_models="allowed", cloud_storage="allowed", archive_copies="allowed"),
    internal_testing=dict(permitted=True, basis="licence"),
    use_history=[dict(date="2026-10-01", use="fit")], use_history_complete=True, confirmatory_eligible=False, use_class=["D"],
    channels=[dict(name="depth", type="pressure", unit="Pa")],
    files=[dict(sha256=B, bytes=9, form="raw", places=["drive"]),
           dict(sha256=C, bytes=1, form="converted", raw_sha256=B, places=["drive", "mac"])],
    sessions=[dict(session_id="s1", raw_sha256=B, start_time="unknown", vehicle_id="rov_one", configuration_id="plain",
                   role="development", uses=["fit"])])
PARTNER = dict(
    kind="partner_source", source_id="partner_x_pool", held=True, held_since="2026-12-22", state="ACTIVE", rights_status="UNRESOLVED", licence_scope="none",
    internal_testing=dict(permitted=True, basis="A-085"), use_history=[dict(date="unknown", use="score")],
    use_history_complete=False, confirmatory_eligible=False, fitted_models_on_withdrawal="not_agreed", archive_copies="unknown",
    private_record_sha256=D)
VEHICLE = dict(
    kind="vehicle", vehicle_id="rov_one", design_id="small_rov", identity="serial number 1", used_in_development=True,
    source_ids=["lake_rov"], configurations=[dict(configuration_id="plain", description="as sold")], possible_same_as=[], evidence=[])


class Gone:
    def __repr__(self):
        return "GONE"                       # so that a test's name is the same every time


GONE = Gone()


def edited(record, changes):
    r = copy.deepcopy(record)
    for path, value in changes.items():
        *parents, last = [int(p) if p.isdigit() else p for p in path.split(".")]
        at = r
        for p in parents:
            at = at[p]
        if value is GONE:
            del at[last]
        else:
            at[last] = value
    return r


def named(record):
    """The record, with each entry of its history naming the sessions that say they had that use. An entry that none explains stays as it is."""
    r = copy.deepcopy(record)
    for entry in r["use_history"]:
        if ids := [s["session_id"] for s in r.get("sessions", []) if entry["use"] in s["uses"]]:
            entry["sessions"] = ids
    return r


E, F = "e" * 64, "f" * 64
# three dives, split by the plan's sealing rule; the frozen procedure has fitted the training one
SPLIT = named(edited(SOURCE, {
    "gate": "G7", "files": SOURCE["files"] + [dict(sha256=h, bytes=9, form="raw", places=["drive"]) for h in (E, F)],
    "sessions": [dict(session_id=f"s{i + 1}", raw_sha256=h, start_time="unknown", independent_unit=f"dive_{i + 1}", vehicle_id="rov_one",
                      configuration_id="plain", role=role, uses=uses)
                 for i, (h, role, uses) in enumerate([(B, "proper_training", ["fit"]), (E, "conformal_calibration", []), (F, "sealed", [])])]}))
READY = edited(SPLIT, {"use_history": [], "sessions.0.uses": [], "confirmatory_eligible": True})                   # split, unused
UNSPLIT = edited(READY, {"gate": "G5", **{f"sessions.{i}.role": "unassigned" for i in range(3)}})                  # not split yet


def used(*uses):
    return [dict(date="unknown", use=u) for u in uses]


def write(folder, *records):
    for r in records:
        name = r.get("vehicle_id") if r["kind"] == "vehicle" else r["source_id"]
        path = folder / ("vehicles" if r["kind"] == "vehicle" else "sources") / f"{name}.yaml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(yaml.safe_dump(r, sort_keys=False), encoding="utf-8")


TODAY = datetime.date(2026, 12, 31)         # fixed, so that these tests don't depend on the clock


def problems(folder, *records):
    write(folder, *records)
    return rc.check(folder, today=TODAY)[1]


def test_good_records_pass(tmp_path):
    write(tmp_path, SOURCE, PARTNER, VEHICLE)
    assert rc.check(tmp_path) == (3, [])


# --- the task's acceptance test ---
@pytest.mark.parametrize("field", ["rights_status", "licence_scope"])
@pytest.mark.parametrize("record", [SOURCE, PARTNER], ids=["source", "partner"])
@pytest.mark.parametrize("value", [GONE, None, "", "   ", "TBD", "cleared", [], True], ids=repr)
def test_blank_rights_status_or_scope_is_rejected(tmp_path, record, field, value):
    found = problems(tmp_path, VEHICLE, SOURCE, edited(record, {field: value}))
    assert any(x.startswith(f"sources/{record['source_id']}.yaml: {field}: ") for x in found)


@pytest.mark.parametrize("record", [SOURCE, PARTNER, VEHICLE], ids=lambda r: r["kind"])
def test_every_required_field_is_needed_and_cant_be_blank(tmp_path, record):
    for field in rc.load_schemas()[record["kind"]]["required"]:
        if field != "kind":
            assert f"{field}: missing" in rc.schema_errors(edited(record, {field: GONE}), rc.load_schemas()[record["kind"]])
            assert f"{field}: blank" in rc.schema_errors(edited(record, {field: None}), rc.load_schemas()[record["kind"]])


# --- one wrong thing at a time: (changes to SOURCE, the start of the only problem) ---
OPEN = {"rights_status": "UNRESOLVED"}
NOT_HELD = {"held": False, "held_since": GONE, "files": GONE, "sessions": GONE}
@pytest.mark.parametrize("changes, problem", [
    ({"licence_scope": "none", "gate": "G1"}, "rights_status: CLEARED, but licence_scope none"),
    ({"licence_scope": "code_only", "gate": "G1"}, "rights_status: CLEARED, but licence_scope code_only"),
    ({"licence_scope": "declared_on_dataset"}, "rights_status: CLEARED with scope declared_on_dataset"),
    ({"permissions.commercial_use": "not_allowed"}, "permissions.commercial_use: CLEARED needs"),
    ({"permissions.archive_copies": "unknown"}, "permissions.archive_copies: CLEARED needs"),
    ({"licence.text_sha256": GONE}, "licence.text_sha256: CLEARED needs"),
    ({"licence.attribution": GONE}, "licence.attribution: CLEARED needs"),
    ({**OPEN, "licence_scope": "none"}, "gate: G5 needs G2"),
    ({**OPEN, "state": "BLOCKED_RIGHTS", "state_reason": "no reply"}, "gate: a BLOCKED_RIGHTS source"),
    ({**OPEN, "licence_scope": "none", "gate": "G1", **NOT_HELD}, "internal_testing: data without a licence"),
    ({"rights_status": "REFUSED"}, "rights_status: REFUSED, but"),
    ({"state": "WITHDRAWN", "state_reason": "asked"}, "internal_testing: a WITHDRAWN source"),
    ({"state": "PARKED"}, "state_reason: missing"),
    ({"use_class": GONE}, "gate: G5 needs a use_class"),
    ({"files": GONE, "sessions": GONE}, "gate: G5 needs its files"),
    ({"use_history": []}, "sessions[0].uses: this session was used"),
    ({"files.1.raw_sha256": A}, "files[1].raw_sha256: a converted file must name"),
    ({"files.1.raw_sha256": GONE}, "files[1].raw_sha256: a converted file must name"),
    ({"files.0.raw_sha256": A}, "files[0].raw_sha256: only a converted file"),
    ({"sessions.0.raw_sha256": C}, "sessions[0].raw_sha256: not a raw file"),
    ({"sessions.0.configuration_id": "loaded"}, "sessions[0].configuration_id: vehicle rov_one has no loaded"),
    ({"repeat_of": "elsewhere"}, "repeat_of: no other source elsewhere"),
    ({"licence.read_on": "last week"}, "licence.read_on: 'last week' doesn't match"),
    ({"files.0.sha256": "abc"}, "files[0].sha256: 'abc' doesn't match"),
    ({"size_bytes": -1}, "size_bytes: -1 is below 0"),
    ({"size_bytes": True}, "size_bytes: True should be integer"),
    ({"licnce": "MIT"}, "licnce: not a field"),
    # values outside a field's domain
    ({"licence.read_on": "2026-13-45"}, "licence.read_on: '2026-13-45' isn't a real date"),
    ({"licence.read_on": "2026-02-29"}, "licence.read_on: '2026-02-29' isn't a real date"),
    ({"licence.read_on": "\u0662\u0660\u0662\u0666-12-25"}, "licence.read_on: '\u0662\u0660\u0662\u0666-12-25' doesn't match"),
    ({"sessions.0.start_time": "2026-10-01T10:30:59.\u0663Z"}, "sessions[0].start_time: "),
    ({"licence.owner_confirmation": dict(date="2026-04-31", sha256=A)}, "licence.owner_confirmation.date: '2026-04-31'"),
    ({"use_history.0.date": "2026-02-30"}, "use_history[0].date: '2026-02-30' isn't a real date"),
    ({"sessions.0.start_time": "lunch"}, "sessions[0].start_time: 'lunch' isn't a real date"),
    ({"sessions.0.start_time": "2026-10-01T24:30Z"}, "sessions[0].start_time: "),
    ({"sessions.0.start_time": "2026-10-01T10:30+25:00"}, "sessions[0].start_time: "),
    ({"sessions.0.start_time": "2026-10-01T10:30Z\n"}, "sessions[0].start_time: "),
    ({"licence.text_sha256": A + "\n"}, "licence.text_sha256: "),
    ({"channels": [dict(name="u", type="speed", rate_hz=float("inf"))]}, "channels[0].rate_hz: inf isn't a finite number"),
    ({"channels": [dict(name="u", type="speed", rate_hz=float("nan"))]}, "channels[0].rate_hz: nan isn't a finite number"),
    ({"size_bytes": "ten"}, "size_bytes: 'ten' should be integer"),
    ({"title": "  "}, "title: blank"),
    ({"use_class": []}, "use_class: needs at least 1"),
    ({"rights_status": "REFUSED", "internal_testing.permitted": False}, "rights_status: REFUSED, but"),            # still active
    ({"rights_status": "REFUSED", "state": "PARKED", "state_reason": "refused"}, "rights_status: REFUSED, but"),   # still tested on
    ({"sessions.0.vehicle_id": "rov_two"}, "sessions[0].vehicle_id: rov_two isn't in vehicle_ids"),
    ({"repeat_of": "lake_rov"}, "repeat_of: no other source lake_rov"),
    # gates
    ({"channels": GONE}, "gate: G5 needs its channels"),
    ({"channels": []}, "gate: G5 needs its channels"),
    ({"gate": "G6", "sessions": GONE}, "gate: G6 needs its sessions"),
    ({"gate": "G6", "sessions.0.role": "unassigned"}, "gate: G6 needs its sessions"),
    ({"gate": "G7", "files": SOURCE["files"][:1]}, "gate: G7 needs a converted file"),
    # leakage and history
    ({"sessions.0.uses": ["fit", "score"]}, "sessions[0].uses: score isn't in the source's use_history"),
    # evidence that is really a data file
    ({"licence.text_sha256": B}, "licence.text_sha256: this is the hash of a data file in sources/lake_rov.yaml"),
    ({"licence.owner_confirmation": dict(date="2026-12-25", sha256=C)}, "licence.owner_confirmation.sha256: this is the hash of a data"),
    # the future
    ({"licence.read_on": "2099-01-01"}, "licence.read_on: '2099-01-01' is in the future"),
    ({"use_history.0.date": "2099-01-01"}, "use_history[0].date: '2099-01-01' is in the future"),
    ({"sessions.0.start_time": "2099-01-01T00:00Z"}, "sessions[0].start_time: '2099-01-01T00:00Z' is in the future"),
    # the same thing listed twice
    ({"vehicle_ids": ["rov_one"] * 2}, "vehicle_ids: rov_one is listed twice"),
    ({"files": SOURCE["files"] + SOURCE["files"][1:]}, f"files: {C} is listed twice"),
    ({"sessions": SOURCE["sessions"] * 2}, "sessions: s1 is listed twice"),
])
def test_one_wrong_thing(tmp_path, changes, problem):
    found = [x for x in problems(tmp_path, VEHICLE, edited(SOURCE, changes)) if x.startswith("sources/lake_rov.yaml")]
    assert len(found) == 1 and found[0].startswith("sources/lake_rov.yaml: " + problem)


@pytest.mark.parametrize("base, changes, problem", [
    # eligible for a confirmatory claim
    (UNSPLIT, {"use_history_complete": False}, "confirmatory_eligible: needs an empty and complete use history"),
    (UNSPLIT, {"use_history": used("fit")}, "confirmatory_eligible: needs an empty and complete use history"),
    *[(UNSPLIT, {"state": state, "state_reason": "x", "internal_testing.permitted": False, "gate": gate}, "confirmatory_eligible: needs an ACTIVE")
      for state, gate in (("PARKED", "G5"), ("WITHDRAWN", "G5"), ("UNSUITABLE", "G5"), ("ACQUIRE_FAILED", "G5"), ("BLOCKED_RIGHTS", "G1"))],
    (UNSPLIT, {"rights_status": "REFUSED", "state": "WITHDRAWN", "state_reason": "x", "internal_testing.permitted": False},
     "confirmatory_eligible: needs an ACTIVE"),
    (UNSPLIT, {"sessions": GONE}, "sessions: 0 independent units; with fewer than 3"),
    (UNSPLIT, {"sessions.1.independent_unit": "dive_1"}, "sessions: 2 independent units; with fewer than 3"),
    (UNSPLIT, {"sessions.2.independent_unit": GONE}, "sessions[2].independent_unit: missing"),
    (UNSPLIT, {f"sessions.{i}.role": "development" for i in range(3)}, "sessions: 0 of 3 independent units sealed, and the rule is at least 1"),
    # the split
    (SPLIT, {"sessions.2.role": "proper_training"}, "sessions: 0 of 3 independent units sealed, and the rule is at least 1"),
    (SPLIT, {"sessions.0.independent_unit": GONE}, "sessions[0].independent_unit: missing"),
    (SPLIT, {"sessions.1.raw_sha256": F}, f"sessions: raw file {F[:12]}... has sessions in more than one role (conformal_calibration, sealed)"),
    # uses a role doesn't allow
    *[(SPLIT, {"sessions.2.uses": list(uses), "use_history": used("fit", *sorted(set(uses) - {"fit"}))},
       "sessions[2].uses: a sealed session may only be scored, once")
      for uses in (["fit"], ["ingestion"], ["score", "score"], ["score", "human_inspection"], ["ingestion", "score", "fit"])],
    *[(SPLIT, {"sessions.1.uses": [use], "use_history": used(*sorted({"fit", use}))},
       f"sessions[1].uses: a conformal_calibration session can't have been used for {use}")
      for use in ("fit", "model_selection", "threshold_choice", "noise_study", "human_inspection", "other")],
    *[(SPLIT, {"sessions.0.uses": ["fit", use], "use_history": used("fit", use)},
       f"sessions[0].uses: a proper_training session can't have been used for {use}")
      for use in ("model_selection", "threshold_choice", "noise_study", "human_inspection", "other")],
    # uses nobody can place
    (SPLIT, {"use_history_complete": False}, "sessions: sealed or calibration sessions need a complete use history"),
])
def test_one_wrong_thing_about_a_split(tmp_path, base, changes, problem):
    found = problems(tmp_path, VEHICLE, named(edited(base, changes)))
    assert len(found) == 1 and found[0].startswith("sources/lake_rov.yaml: " + problem)


def test_a_use_that_no_session_of_a_split_explains(tmp_path):
    assert problems(tmp_path, VEHICLE, named(edited(SPLIT, {"use_history": used("fit", "score")}))) == [
        "sources/lake_rov.yaml: use_history[1].sessions: missing, and the sessions are split",
        "sources/lake_rov.yaml: sessions: sealed or calibration sessions need a complete use history that the sessions explain"]


def split(roles):
    """A source with one dive for each letter: t(raining), c(alibration), s(ealed), d(evelopment)."""
    names = dict(t="proper_training", c="conformal_calibration", s="sealed", d="development")
    raw = [f"{i:064x}" for i in range(len(roles))]
    return edited(SPLIT, {
        "use_history": [], "files": [dict(sha256=h, bytes=9, form="raw", places=["drive"]) for h in raw]
        + [dict(sha256=C, bytes=1, form="converted", raw_sha256=raw[0], places=["pc"])],
        "sessions": [{**SPLIT["sessions"][1], "session_id": f"s{i}", "raw_sha256": h, "independent_unit": f"dive_{i}", "role": names[r]}
                     for i, (h, r) in enumerate(zip(raw, roles))]})


@pytest.mark.parametrize("roles, need", [                                                # a third, rounded up, by hand
    ("tcs", 1), ("ttcs", 2), ("tttcs", 2), ("tttttcs", 3), ("ttttttttcs", 4), ("ddds", 2), ("tttcss", 2), ("tttttcss", 3), ("tttttttcss", 4)])
def test_a_third_of_the_dives_is_sealed(tmp_path, roles, need):
    have = roles.count("s")
    expected = [] if have >= need else [
        f"sources/lake_rov.yaml: sessions: {have} of {len(roles)} independent units sealed, and the rule is at least {need}"]
    assert problems(tmp_path, VEHICLE, split(roles)) == expected


@pytest.mark.parametrize("roles", ["s", "ts", "c", "t", "tc"])
def test_too_few_dives_cant_be_split(tmp_path, roles):
    assert problems(tmp_path, VEHICLE, split(roles)) == [
        f"sources/lake_rov.yaml: sessions: {len(roles)} independent units; with fewer than 3 everything is for development"]


def starting(*times):
    return edited(split("tcs"), {f"sessions.{i}.start_time": t for i, t in enumerate(times)})


SAME = "sources/lake_rov.yaml: sessions: rov_one starts at the same time in units {}, so they aren't independent"


@pytest.mark.parametrize("a, b", [
    ("2026-01-01T10:00Z", "2026-01-01T10:00Z"), ("2026-01-01T10:00Z", "2026-01-01T10:00:00.000+00:00"),
    ("2026-01-01T10:00Z", "2026-01-01T05:00-05:00"), ("2026-01-01T10:00Z", "2026-01-01T15:45+05:45"),
    ("2026-01-01T02:00+03:00", "2025-12-31T23:00Z"), ("2024-02-29T23:30-01:00", "2024-03-01T00:30Z"),       # another day
    ("2026-01-01T10:00", "2026-01-01T10:00:00"),                                       # no offset, the same clock
    ("2026-01-01T10:00:01.5Z", "2026-01-01T10:00:01.50Z"), ("0001-01-01T00:00+05:00", "0001-01-01T00:00+05:00")])
def test_one_vehicle_cant_start_two_dives_at_once(tmp_path, a, b):
    for x, y in ((a, b), (b, a)):
        assert problems(tmp_path, VEHICLE, starting(x, y, "unknown")) == [SAME.format("dive_0, dive_1")]


def test_three_dives_at_once_cant_be_eligible(tmp_path):
    """The reviewer's record."""
    r = edited(UNSPLIT, {f"sessions.{i}.start_time": "2026-01-01T10:00Z" for i in range(3)})
    assert problems(tmp_path, VEHICLE, r) == [SAME.format("dive_1, dive_2, dive_3")]


@pytest.mark.parametrize("times", [
    ("2026-01-01T10:00Z", "2026-01-01T10:01Z", "2026-01-01T10:00:01Z"), ("2026-01-01T10:00Z", "2026-01-01T10:00+01:00", "2026-01-01T10:00-01:00"),
    ("2026-01-01T10:00:00.0000001Z", "2026-01-01T10:00:00.0000002Z", "2026-01-01T10:00Z"), ("2026-01-01T10:00Z", "2026-01-02T10:00Z", "2025-01-01T10:00Z"),
    ("unknown", "unknown", "unknown"), ("2026-01-01", "2026-01-01", "2026-01-01"),      # can't be checked: no time of day
    ("2026-01-01T10:00", "2026-01-01T10:00Z", "unknown")])                             # nor this: one offset isn't known
def test_start_times_that_differ_or_cant_be_compared(tmp_path, times):
    assert problems(tmp_path, VEHICLE, starting(*times)) == []


def test_one_start_time_is_fine_for_two_vehicles_or_one_dive(tmp_path):
    now = "2026-01-01T10:00Z"
    (tmp_path / "one").mkdir()
    two = edited(starting(now, now, "unknown"), {"vehicle_ids": ["rov_one", "rov_two"], "sessions.1.vehicle_id": "rov_two"})
    assert problems(tmp_path, VEHICLE, edited(VEHICLE, {"vehicle_id": "rov_two"}), two) == []
    one = split("tcss")
    one["sessions"][3].update(independent_unit="dive_2", start_time=now)
    one["sessions"][2]["start_time"] = now
    assert problems(tmp_path / "one", VEHICLE, one) == []


def test_instant_against_datetime():
    """The library as an independent reference, wherever it can hold the time."""
    rng, epoch = random.Random(0), datetime.datetime(1, 1, 1, tzinfo=datetime.timezone.utc)
    for _ in range(3000):
        zone = datetime.timezone(datetime.timedelta(minutes=rng.randint(-1439, 1439)))
        t = datetime.datetime(rng.randint(2, 9998), rng.randint(1, 12), rng.randint(1, 28), rng.randrange(24), rng.randrange(60),
                              rng.randrange(60), rng.choice([0, rng.randrange(10 ** 6)]), tzinfo=zone)
        since = t - epoch
        assert rc.instant(t.isoformat()) == (True, (since.days + 1) * 86400 + since.seconds + Fraction(since.microseconds, 10 ** 6))


def test_two_sealed_sessions_of_one_dive_count_once(tmp_path):
    r = split("ttcss")
    r["sessions"][4]["independent_unit"] = "dive_3"
    assert problems(tmp_path, VEHICLE, r) == [
        "sources/lake_rov.yaml: sessions: 1 of 4 independent units sealed, and the rule is at least 2"]


@pytest.mark.parametrize("roles, sealing", [("dds", []), ("ttc", ["sessions: 0 of 3 independent units sealed, and the rule is at least 1"])])
def test_sealed_and_calibration_sessions_each_need_a_complete_history(tmp_path, roles, sealing):
    want = ["sessions: sealed or calibration sessions need a complete use history that the sessions explain", *sealing]
    assert problems(tmp_path, VEHICLE, edited(split(roles), {"use_history_complete": False})) == ["sources/lake_rov.yaml: " + w for w in want]


def test_one_dive_has_one_role(tmp_path):
    r = split("tcstcs")
    r["sessions"][3]["independent_unit"] = "dive_2"                                    # training, on a sealed dive
    assert problems(tmp_path, VEHICLE, r) == [
        "sources/lake_rov.yaml: sessions: independent unit dive_2 has sessions in more than one role (proper_training, sealed)"]


@pytest.mark.parametrize("record", [SPLIT, READY, UNSPLIT, split("d"), split("dddd"), split("dds"), named(edited(SPLIT, {
    "sessions.0.uses": ["ingestion", "fit", "score"], "sessions.1.uses": ["ingestion", "score"], "sessions.2.uses": ["score"],
    "use_history": used("ingestion", "fit", "score")}))], ids=["split", "ready", "unsplit", "one dive", "development", "development and sealed", "scored"])
def test_splits_the_plan_allows(tmp_path, record):
    assert problems(tmp_path, VEHICLE, record) == []


@pytest.mark.parametrize("changes", [
    {"licence_scope": "declared_on_dataset", "licence.owner_confirmation": dict(date="2026-12-30", sha256=A)},
    {"licence_scope": "declared_on_dataset", **OPEN},                                    # testing only, until the owner confirms
    {"licence_scope": "none", "gate": "G1", **OPEN, "licence.name": "none"},             # like the reference dataset today
    {"licence_scope": "none", "gate": "G1", **OPEN, **NOT_HELD, "internal_testing.permitted": False},   # found, not used
    {"gate": "G2", **NOT_HELD, "use_history": []},                                       # licensed, not downloaded yet
    {**OPEN, "gate": "G1", "state": "BLOCKED_RIGHTS", "state_reason": "no reply"},
    {"gate": "G1", "files": GONE, "sessions": GONE, "channels": GONE, "use_class": GONE},
    {"licence.text_sha256": GONE, "licence.owner_confirmation": dict(date="2026-12-25", sha256=A)},
    {"channels": [dict(name="u", type="speed", rate_hz=12.5)]},
    {"rights_status": "REFUSED", "state": "WITHDRAWN", "state_reason": "asked", "internal_testing.permitted": False},
])
def test_states_the_plan_allows(tmp_path, changes):
    assert problems(tmp_path, VEHICLE, edited(SOURCE, changes)) == []


@pytest.mark.parametrize("when", ["2024-02-29", "2026-10-01T10:30", "2026-10-01T10:30:59.123456789Z", "2026-10-01T23:59:59-03:30"])
def test_real_dates_and_times_are_accepted(tmp_path, when):
    assert problems(tmp_path, VEHICLE, edited(SOURCE, {"sessions.0.start_time": when})) == []


@pytest.mark.parametrize("changes, problem", [
    ({"source_ids": ["lake_rov"] * 2}, "source_ids: lake_rov is listed twice"),
    ({"configurations": VEHICLE["configurations"] * 2}, "configurations: plain is listed twice"),
    ({"possible_same_as": ["rov_two"] * 2}, "possible_same_as: rov_two is listed twice"),
])
def test_a_vehicle_lists_a_thing_once(tmp_path, changes, problem):
    two = edited(VEHICLE, {"vehicle_id": "rov_two", "possible_same_as": ["rov_one"] if "possible_same_as" in changes else []})
    found = problems(tmp_path, edited(SOURCE, {"vehicle_ids": ["rov_one", "rov_two"]}), two, edited(VEHICLE, changes))
    assert found == ["vehicles/rov_one.yaml: " + problem]


def test_today_is_the_last_day_a_date_may_name(tmp_path):
    write(tmp_path, VEHICLE, edited(SOURCE, {"licence.read_on": "2026-12-26"}))
    assert rc.check(tmp_path, today=datetime.date(2026, 12, 26))[1] == []
    assert rc.check(tmp_path, today=datetime.date(2026, 12, 25))[1] == ["sources/lake_rov.yaml: licence.read_on: '2026-12-26' is in the future"]


def test_the_default_today_is_the_date_furthest_ahead(tmp_path, monkeypatch):
    class Clock(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 25, 10, 0, tzinfo=tz)                  # 26 December in UTC+14 only
    monkeypatch.setattr(rc.datetime, "datetime", Clock)
    write(tmp_path, VEHICLE, edited(SOURCE, {"licence.read_on": "2026-12-26"}))
    assert rc.check(tmp_path)[1] == []
    write(tmp_path, edited(SOURCE, {"licence.read_on": "2026-12-27"}))
    assert len(rc.check(tmp_path)[1]) == 1


# --- partners and rights ---
@pytest.mark.parametrize("scope", ["explicit_data", "declared_on_dataset"])
@pytest.mark.parametrize("copies", ["allowed", "not_allowed", "unknown"])
def test_a_partner_cant_be_cleared_without_evidence(tmp_path, scope, copies):
    found = problems(tmp_path, edited(PARTNER, {"rights_status": "CLEARED", "licence_scope": scope, "archive_copies": copies}))
    assert len(found) == 1 and found[0].startswith("sources/partner_x_pool.yaml: rights_status: a partner can't be CLEARED")


def test_a_private_record_isnt_a_data_file(tmp_path):
    found = problems(tmp_path, SOURCE, VEHICLE, edited(PARTNER, {"private_record_sha256": B}))
    assert found == ["sources/partner_x_pool.yaml: private_record_sha256: this is the hash of a data file in sources/lake_rov.yaml"]


# --- vehicles kept out of V (A-080) ---
FRESH = edited(VEHICLE, {"used_in_development": False})


@pytest.mark.parametrize("changes, why", [
    ({}, "session s1 (development) was used for fit"),
    ({"sessions": GONE}, "its history has fit, which no session explains"),
    ({"sessions.0.uses": []}, "its history has fit, which no session explains"),
    ({"use_history": [], "sessions.0.uses": [], "use_history_complete": False}, "its use history may be incomplete"),
    ({"sessions.0.role": "unassigned"}, "session s1 (unassigned) was used for fit"),
])
def test_a_development_vehicle_cant_be_called_fresh(tmp_path, changes, why):
    assert problems(tmp_path, FRESH, edited(SOURCE, changes)) == [
        f"vehicles/rov_one.yaml: used_in_development: can't be false, because of lake_rov: {why}"]


@pytest.mark.parametrize("i, role, use", [(1, "conformal_calibration", "fit"), (0, "proper_training", "threshold_choice")])
def test_a_use_outside_the_frozen_procedure_counts_twice(tmp_path, i, role, use):
    source = named(edited(SPLIT, {"sessions.0.uses": [], f"sessions.{i}.uses": [use], "use_history": used(use)}))
    found = problems(tmp_path, FRESH, source)
    assert found == [f"sources/lake_rov.yaml: sessions[{i}].uses: a {role} session can't have been used for {use}",
                     f"vehicles/rov_one.yaml: used_in_development: can't be false, because of lake_rov: session s{i + 1} ({role}) was used for {use}"]


@pytest.mark.parametrize("source", [
    edited(SOURCE, {"use_history": [], "sessions.0.uses": []}),                          # never used
    SPLIT,                                                                               # calibrated with the frozen procedure
    named(edited(SPLIT, {"sessions.1.uses": ["score"], "sessions.2.uses": ["ingestion", "score"], "use_history": used("fit", "ingestion", "score")})),
], ids=["unused", "fitted", "scored"])
def test_a_fresh_vehicle_may_be_tested_with_the_frozen_procedure(tmp_path, source):
    assert problems(tmp_path, FRESH, source) == []


@pytest.mark.parametrize("chain", [1, 2])
def test_a_vehicle_that_may_be_a_development_vehicle_cant_be_called_fresh(tmp_path, chain):
    """rov_one, perhaps the same as rov_two, perhaps the same as rov_three; the last of the chain was used."""
    names = ["rov_one", "rov_two", "rov_three"][:chain + 1]
    unused = edited(SOURCE, {"use_history": [], "sessions.0.uses": [], "vehicle_ids": names})
    fleet = [edited(FRESH, {"vehicle_id": n, "used_in_development": n == names[-1], "possible_same_as": [m for k, m in enumerate(names) if abs(k - i) == 1]})
             for i, n in enumerate(names)]
    expected = [f"vehicles/{n}.yaml: used_in_development: can't be false while this may be {names[-1]}, which was used" for n in names[:-1]]
    assert sorted(problems(tmp_path, unused, *fleet)) == sorted(expected)
    fleet[-1]["used_in_development"] = False                                            # all fresh: the claim is worked out both ways
    assert problems(tmp_path, *fleet) == []


def test_possible_same_as_is_on_both_sides(tmp_path):
    both = edited(SOURCE, {"vehicle_ids": ["rov_one", "rov_two"]})
    found = problems(tmp_path, both, VEHICLE, edited(VEHICLE, {"vehicle_id": "rov_two", "possible_same_as": ["rov_one"]}))
    assert found == ["vehicles/rov_two.yaml: possible_same_as: rov_one doesn't list rov_two back"]


def test_another_vehicles_development_session_doesnt_count(tmp_path):
    two = {**SOURCE["sessions"][0], "session_id": "s2", "vehicle_id": "rov_two"}
    both = edited(SOURCE, {"vehicle_ids": ["rov_one", "rov_two"], "sessions": [{**SOURCE["sessions"][0], "uses": []}, two]})
    assert problems(tmp_path, FRESH, both, edited(VEHICLE, {"vehicle_id": "rov_two"})) == []


def test_a_vehicle_of_a_used_partner_source_cant_be_called_fresh(tmp_path):
    found = problems(tmp_path, PARTNER, edited(FRESH, {"source_ids": ["partner_x_pool"]}))
    assert [x.split("partner_x_pool: ")[1] for x in found] == ["its use history may be incomplete", "its history has score, which no session explains"]


def test_partner_dates_are_checked_too(tmp_path):
    found = problems(tmp_path, edited(PARTNER, {"use_history.0.date": "2026-00-01"}))
    assert found == ["sources/partner_x_pool.yaml: use_history[0].date: '2026-00-01' isn't a real date or time"]


# --- partner records hold no details ---
@pytest.mark.parametrize("field", ["title", "owner", "sessions", "files", "vehicle_ids", "size_bytes", "note"])
def test_partner_record_has_no_place_for_details(tmp_path, field):
    assert problems(tmp_path, edited(PARTNER, {field: "x"})) == [f"sources/partner_x_pool.yaml: {field}: not a field of this record"]
    found = problems(tmp_path, edited(PARTNER, {"use_history": [dict(date="unknown", use="fit", note="x")]}))
    assert found == ["sources/partner_x_pool.yaml: use_history[0].note: not a field of this record"]


def test_a_partner_id_needs_the_partner_schema(tmp_path):
    assert any("source_id: 'partner_x_pool' doesn't match" in x for x in problems(tmp_path, edited(SOURCE, {"source_id": "partner_x_pool"})))


def test_a_partner_cant_be_eligible_yet(tmp_path):
    found = problems(tmp_path, edited(PARTNER, {"use_history": [], "use_history_complete": True, "confirmatory_eligible": True}))
    assert found == ["sources/partner_x_pool.yaml: confirmatory_eligible: a partner's record can't show 3 independent sessions, so it can't be eligible yet"]


# --- repeats share their uses ---
def copies(*records):
    """The records as separate sources: other IDs and other raw files, as re-encoded copies have."""
    out = []
    for n, r in enumerate(records):
        text = json.dumps(r)
        for h in (B, C, E, F):
            text = text.replace(h, h[:-1] + str(n))
        out.append({**json.loads(text), "source_id": f"copy_{n}"})
    return out


USED = edited(SOURCE, {"sessions": GONE})
UNUSED = edited(USED, {"use_history": []})
BECAUSE = "because {} copy_{} was used or may have been"


@pytest.mark.parametrize("record, problem", [
    (UNSPLIT, "confirmatory_eligible: can't be true, " + BECAUSE.format("its repeat", 9)),
    (edited(SPLIT, {}), "sessions: none can be sealed or for calibration, " + BECAUSE.format("the repeat", 9)),
], ids=["eligible", "split"])
@pytest.mark.parametrize("other", [USED, edited(UNUSED, {"use_history_complete": False})], ids=["used", "unknown"])
@pytest.mark.parametrize("links", [{0: 1}, {1: 0}, {0: 2, 2: 1}, {2: 0, 2.5: 1}, {0: 2, 1: 2}], ids=str)
def test_a_repeat_shares_uses(tmp_path, record, problem, other, links):
    """links: {a: b} means copy_a repeats copy_b. Directly or through copy_2, in either direction."""
    records = copies(record, other, UNUSED)
    if 2.5 in links:                                                                    # 0 <- 2, 2 <- 1
        links = {2: 0, 1: 2}
    for a, b in links.items():
        records[a]["repeat_of"] = f"copy_{b}"
    records = records if 2 in links or 2 in links.values() else records[:2]
    vehicle = edited(VEHICLE, {"source_ids": [r["source_id"] for r in records]})
    assert problems(tmp_path, vehicle, *records) == ["sources/copy_0.yaml: " + problem.replace("copy_9", "copy_1")]
    for r in records:
        r.pop("repeat_of", None)
    assert problems(tmp_path, vehicle, *records) == []                                  # unrelated sources share nothing


def test_a_vehicle_with_a_sources_id_doesnt_break_the_link(tmp_path):
    a, b = copies(UNSPLIT, USED)
    a["repeat_of"] = "copy_1"
    a["vehicle_ids"] = b["vehicle_ids"] = ["copy_0"]
    for s in a["sessions"]:
        s["vehicle_id"] = "copy_0"
    found = problems(tmp_path, a, b, edited(VEHICLE, {"vehicle_id": "copy_0", "source_ids": ["copy_0", "copy_1"]}))
    assert found == ["sources/copy_0.yaml: confirmatory_eligible: can't be true, because its repeat copy_1 was used or may have been"]


def test_a_refused_source_that_is_still_active_isnt_eligible(tmp_path):
    found = problems(tmp_path, VEHICLE, edited(UNSPLIT, {"rights_status": "REFUSED", "internal_testing.permitted": False}))
    assert found == ["sources/lake_rov.yaml: rights_status: REFUSED, but the source is still active or permitted for testing",
                     "sources/lake_rov.yaml: confirmatory_eligible: needs an ACTIVE source that isn't REFUSED"]


def test_only_one_of_two_repeats_is_split(tmp_path):
    a, b = copies(split("tcs"), split("tcs"))
    for n, r in enumerate((a, b)):
        for item in r["files"] + r["sessions"]:                                         # the same dives, re-encoded: other hashes
            item.update({k: v[:-2] + str(n) + v[-1] for k, v in item.items() if k.endswith("sha256")})
    vehicle = edited(VEHICLE, {"source_ids": ["copy_0", "copy_1"]})
    assert problems(tmp_path, vehicle, a, b) == []
    found = problems(tmp_path, {**b, "repeat_of": "copy_0"})
    assert found == [f"sources/copy_{i}.yaml: sessions: split, and so are those of its repeat copy_{1 - i}; only one of them may be" for i in (0, 1)]


@pytest.mark.parametrize("ids, reason", [(["rov_one"], "session s1 (development) was used for fit"),
                                         (["rov_two"], "session s1 (development) was used for fit"),    # the copy names the vehicle otherwise
                                         (["rov_one", "rov_two"], None)])                              # it was the other vehicle
def test_a_vehicle_takes_on_the_uses_of_a_repeat(tmp_path, ids, reason):
    a, b = copies(UNUSED, edited(SOURCE, {"vehicle_ids": ids, "sessions.0.vehicle_id": ids[-1]}))
    two = edited(VEHICLE, {"vehicle_id": "rov_two", "source_ids": ["copy_1"]})
    one = edited(FRESH, {"source_ids": ["copy_0"] + ["copy_1"] * ("rov_one" in ids)})
    found = problems(tmp_path, {**a, "repeat_of": "copy_1"}, b, one, *[two] * ("rov_two" in ids))
    want = f"vehicles/rov_one.yaml: used_in_development: can't be false, because of copy_1: {reason}"
    assert set(found) == ({want} if reason else set())


def test_groups_against_a_plain_search():
    rng = random.Random(0)
    for _ in range(300):
        n = rng.randint(0, 9)
        links = {i: [rng.randrange(12) for _ in range(rng.choice([0, 0, 1, 1, 2]))] for i in range(n)}      # some point nowhere, or to themselves
        for start, found in rc.groups(links).items():
            seen, todo = set(), [start]
            while todo:
                i = todo.pop()
                if i not in seen:
                    seen.add(i)
                    todo += [j for j in range(n) if j in links[i] or i in links[j]]
            assert found == seen


# --- between records ---
def test_links_between_records(tmp_path):
    second = edited(SOURCE, {"source_id": "sea_rov", "sessions": GONE})
    found = problems(tmp_path, SOURCE, VEHICLE, second)
    assert found == [f"sources/sea_rov.yaml: files: raw file {B[:12]}... already belongs to sources/lake_rov.yaml",
                     "sources/sea_rov.yaml: vehicle_ids: vehicle rov_one doesn't list source sea_rov"]


def test_missing_vehicle_and_source(tmp_path):
    assert problems(tmp_path, SOURCE) == ["sources/lake_rov.yaml: vehicle_ids: no record for rov_one"]
    found = problems(tmp_path, SOURCE, edited(VEHICLE, {"source_ids": ["lake_rov", "nowhere"], "possible_same_as": ["rov_one"]}))
    assert found == ["vehicles/rov_one.yaml: source_ids: no record for nowhere", "vehicles/rov_one.yaml: possible_same_as: no other vehicle rov_one"]


def test_links_hold_both_ways(tmp_path):
    two = edited(VEHICLE, {"vehicle_id": "rov_two", "possible_same_as": ["rov_nine"]})
    assert problems(tmp_path, SOURCE, VEHICLE, two) == ["vehicles/rov_two.yaml: source_ids: lake_rov doesn't list vehicle rov_two",
                                                        "vehicles/rov_two.yaml: possible_same_as: no other vehicle rov_nine"]


def test_a_missing_source_is_reported_for_a_fresh_vehicle(tmp_path):
    assert problems(tmp_path, edited(FRESH, {"source_ids": ["nowhere"]})) == ["vehicles/rov_one.yaml: source_ids: no record for nowhere"]


def test_a_source_may_repeat_another(tmp_path):
    again = edited(SOURCE, {"source_id": "sea_rov", "repeat_of": "lake_rov", "gate": "G2", "files": GONE, "sessions": GONE})
    assert problems(tmp_path, SOURCE, again, edited(VEHICLE, {"source_ids": ["lake_rov", "sea_rov"]})) == []


def test_an_id_is_used_once_and_names_the_file(tmp_path):
    write(tmp_path, SOURCE, VEHICLE)
    (tmp_path / "copy.yaml").write_text((tmp_path / "vehicles" / "rov_one.yaml").read_text())
    found = rc.check(tmp_path)[1]
    assert "copy.yaml: the file must be named after the record's ID" in found
    assert any("vehicle_id: rov_one is already used by copy.yaml" in x for x in found)


@pytest.mark.parametrize("record, right", [(SOURCE, "sources"), (PARTNER, "sources"), (VEHICLE, "vehicles")], ids=["source", "partner", "vehicle"])
@pytest.mark.parametrize("wrong", ["", "records", "sources", "vehicles", "sources/deeper", "schema"])
def test_a_record_belongs_in_its_folder(tmp_path, record, right, wrong):
    write(tmp_path, *[r for r in (SOURCE, PARTNER, VEHICLE) if r is not record])
    name = f"{record.get('source_id') or record['vehicle_id']}.yaml"
    (tmp_path / wrong).mkdir(parents=True, exist_ok=True)
    (tmp_path / wrong / name).write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")
    where = f"{wrong}/{name}" if wrong else name
    expected = [] if wrong == right else [f"{where}: a {record['kind']} record belongs in {right}/"]
    assert rc.check(tmp_path)[1] == expected


@pytest.mark.parametrize("folder", ["listings", "deletions"])
def test_listings_and_deletions_are_not_records(tmp_path, folder):
    (tmp_path / folder).mkdir()
    (tmp_path / folder / "x.yaml").write_text("a: 1\n")
    assert rc.check(tmp_path) == (0, [])


@pytest.mark.parametrize("name", ["sources/b.json", "sources/b.yaml.txt", "sources/b", "b.md", "vehicles/.yaml.swp", "sources/schema.json", "listings"])
def test_an_unexpected_file_is_refused(tmp_path, name):
    write(tmp_path, SOURCE, VEHICLE)
    (tmp_path / name).write_text("x")
    assert rc.check(tmp_path, today=TODAY) == (2, [f"{name}: unexpected file: a record is a .yaml file"])


# --- files that aren't good YAML, and the command ---
@pytest.mark.parametrize("text, problem", [
    ("kind: source\nkind: vehicle\n", "can't be read"), ("a: [1", "can't be read"),
    ("", "kind: should be one of"), ("- 1\n", "kind: should be one of"), ("kind: dataset\n", "kind: should be one of"),
    ("kind: [source]\n", "kind: should be one of"),
])
def test_unusable_files_are_reported(tmp_path, text, problem):
    (tmp_path / "x.yml").write_text(text)
    count, found = rc.check(tmp_path)
    assert count == 1 and len(found) == 1 and problem in found[0]


@pytest.mark.parametrize("text", [
    "a: " + "9" * 5000, "a: !!timestamp abc", "a: !!bool abc", 'a: !!int ""', "a: " + "[" * 5000, "a: !!float x"],
    ids=["long int", "timestamp", "bool", "empty int", "deep", "float"])
def test_a_value_yaml_cant_read_is_reported(tmp_path, text):
    (tmp_path / "x.yaml").write_text(text)
    count, found = rc.check(tmp_path)
    assert count == 1 and len(found) == 1 and found[0].startswith("x.yaml: can't be read: ")


def test_a_number_too_long_to_write_is_reported(tmp_path):
    text = yaml.safe_dump(edited(SOURCE, {"size_bytes": GONE}))
    write(tmp_path, VEHICLE)
    for extra, problem in (("size_bytes: -0x" + "F" * 5000, "size_bytes: a value with a very long number is below 0"),
                           ("size_bytes: 1\n? 0x" + "F" * 5000 + "\n: 1", "a value with a very long number: not a field of this record")):
        (tmp_path / "sources").mkdir(exist_ok=True)
        (tmp_path / "sources" / "lake_rov.yaml").write_text(text + extra)
        assert f"sources/lake_rov.yaml: {problem}" in rc.check(tmp_path)[1]


def test_text_the_terminal_cant_show_is_escaped(tmp_path):
    write(tmp_path, VEHICLE, edited(SOURCE, {"licence.read_on": "\u0662026-01-01"}))
    run = subprocess.run([sys.executable, rc.__file__, str(tmp_path)], capture_output=True, text=True, encoding="ascii",
                         env={**os.environ, "PYTHONIOENCODING": "ascii", "PYTHONUTF8": "0"})
    assert run.returncode == 1 and "licence.read_on: '\\u0662026-01-01' doesn't match" in run.stdout and run.stderr == ""


def test_output_with_no_encoding(tmp_path):
    write(tmp_path, VEHICLE, SOURCE)
    with contextlib.redirect_stdout(io.StringIO()) as out:
        assert rc.main(["", str(tmp_path)]) == 0
    assert out.getvalue() == "ok: 2 records\n"


def test_unquoted_dates_are_accepted(tmp_path):
    write(tmp_path, SOURCE, VEHICLE)
    path = tmp_path / "sources" / "lake_rov.yaml"
    path.write_text(path.read_text().replace("'2026-12-25'", "2026-12-25"))
    assert "read_on: 2026-12-25" in path.read_text() and rc.check(tmp_path)[1] == []


def test_command(tmp_path, capsys):
    write(tmp_path, SOURCE, VEHICLE)
    assert rc.main(["", str(tmp_path)]) == 0 and "ok: 2 records" in capsys.readouterr().out
    write(tmp_path, edited(SOURCE, {"rights_status": None}))
    assert rc.main(["", str(tmp_path)]) == 1 and "lake_rov.yaml: rights_status: blank" in capsys.readouterr().out
    assert rc.main(["", str(tmp_path / "missing")]) == 1


@pytest.mark.parametrize("record, code, says", [(VEHICLE, 1, "no record for lake_rov"), (PARTNER, 0, "ok: 1 records")], ids=["bad", "good"])
def test_the_script_itself(tmp_path, record, code, says):
    write(tmp_path, record)
    run = subprocess.run([sys.executable, rc.__file__, str(tmp_path)], capture_output=True, text=True)
    assert run.returncode == code and says in run.stdout


def test_schema_with_a_keyword_the_checker_ignores_is_refused(tmp_path):
    top = json.loads(rc.SCHEMA.read_text(encoding="utf-8"))
    path = tmp_path / "schema.json"
    path.write_text(json.dumps(top))
    assert set(rc.load_schemas(path)) == {"source", "partner_source", "vehicle"}
    for changes in ({"$defs.source.properties.title.maxLength": 3}, {"$defs.source.properties.files.items.maxLength": 3},
                    {"oneOf": top["oneOf"][:2]},
                    {"oneOf": top["oneOf"] + [{"$ref": "#/$defs/other"}], "$defs.other": top["$defs"]["vehicle"]}, {"$defs.vehicle": GONE}, {"anyOf": []}):
        path.write_text(json.dumps(edited(top, changes)))
        with pytest.raises(ValueError):
            rc.load_schemas(path)


def test_the_real_registry_is_valid():
    assert rc.check()[1] == []
