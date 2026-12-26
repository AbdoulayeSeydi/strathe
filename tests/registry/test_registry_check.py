"""The data registry's validator, on made-up records. Run: python -m pytest tests/registry"""
import copy
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import registry_check as rc  # noqa: E402

A, B, C, D = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)
SOURCE = dict(
    kind="source", source_id="lake_rov", title="Lake ROV runs", owner="A university", held=True, version="v1",
    access_route="direct download", citation="Someone, 2025", size_bytes=10, vehicle_ids=["rov_one"], gate="G5", state="ACTIVE",
    rights_status="CLEARED", licence_scope="explicit_data",
    licence=dict(name="CC BY 4.0", text_sha256=A, page="https://example.org/data", read_on="2026-12-25", attribution="Someone, 2025"),
    permissions=dict(commercial_use="allowed", derived_models="allowed", cloud_storage="allowed", archive_copies="allowed"),
    internal_testing=dict(permitted=True, basis="licence"),
    use_history=[dict(date="2026-10-01", use="fit")], use_history_complete=True, confirmatory_eligible=False, use_class=["D"],
    files=[dict(sha256=B, bytes=9, form="raw", places=["drive"]),
           dict(sha256=C, bytes=1, form="converted", raw_sha256=B, places=["drive", "mac"])],
    sessions=[dict(session_id="s1", raw_sha256=B, start_time="unknown", vehicle_id="rov_one", configuration_id="plain",
                   role="development", uses=["fit"])])
PARTNER = dict(
    kind="partner_source", source_id="partner_x_pool", held=True, state="ACTIVE", rights_status="UNRESOLVED", licence_scope="none",
    internal_testing=dict(permitted=True, basis="A-085"), use_history=[dict(date="unknown", use="score")],
    use_history_complete=False, confirmatory_eligible=False, fitted_models_on_withdrawal="not_agreed", archive_copies="unknown",
    private_record_sha256=D)
VEHICLE = dict(
    kind="vehicle", vehicle_id="rov_one", design_id="small_rov", identity="serial number 1", used_in_development=True,
    source_ids=["lake_rov"], configurations=[dict(configuration_id="plain", description="as sold")], possible_same_as=[], evidence=[])
GONE = object()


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


def write(folder, *records):
    for r in records:
        name = r.get("vehicle_id") if r["kind"] == "vehicle" else r["source_id"]
        path = folder / "records" / f"{name}.yaml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(yaml.safe_dump(r, sort_keys=False), encoding="utf-8")


def problems(folder, *records):
    write(folder, *records)
    return rc.check(folder)[1]


def test_good_records_pass(tmp_path):
    write(tmp_path, SOURCE, PARTNER, VEHICLE)
    assert rc.check(tmp_path) == (3, [])


# --- the task's acceptance test ---
@pytest.mark.parametrize("field", ["rights_status", "licence_scope"])
@pytest.mark.parametrize("record", [SOURCE, PARTNER], ids=["source", "partner"])
@pytest.mark.parametrize("value", [GONE, None, "", "   ", "TBD", "cleared", [], True], ids=repr)
def test_blank_rights_status_or_scope_is_rejected(tmp_path, record, field, value):
    found = problems(tmp_path, VEHICLE, SOURCE, edited(record, {field: value}))
    assert any(x.startswith(f"records/{record['source_id']}.yaml: {field}: ") for x in found)


@pytest.mark.parametrize("record", [SOURCE, PARTNER, VEHICLE], ids=lambda r: r["kind"])
def test_every_required_field_is_needed_and_cant_be_blank(tmp_path, record):
    for field in rc.load_schemas()[record["kind"]]["required"]:
        if field != "kind":
            assert f"{field}: missing" in rc.schema_errors(edited(record, {field: GONE}), rc.load_schemas()[record["kind"]])
            assert f"{field}: blank" in rc.schema_errors(edited(record, {field: None}), rc.load_schemas()[record["kind"]])


# --- one wrong thing at a time: (changes to SOURCE, the start of the only problem) ---
OPEN = {"rights_status": "UNRESOLVED"}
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
    ({**OPEN, "licence_scope": "none", "gate": "G1", "held": False}, "internal_testing: data without a licence"),
    ({"rights_status": "REFUSED"}, "rights_status: REFUSED, but"),
    ({"state": "WITHDRAWN", "state_reason": "asked"}, "internal_testing: a WITHDRAWN source"),
    ({"state": "PARKED"}, "state_reason: missing"),
    ({"use_class": GONE}, "gate: G5 needs a use_class"),
    ({"files": GONE, "sessions": GONE}, "gate: G5 needs its files"),
    ({"use_history": [], "sessions.0.uses": [], "confirmatory_eligible": True, "use_history_complete": False}, "confirmatory_eligible: needs"),
    ({"sessions.0.uses": [], "confirmatory_eligible": True}, "confirmatory_eligible: needs"),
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
])
def test_one_wrong_thing(tmp_path, changes, problem):
    found = [x for x in problems(tmp_path, VEHICLE, edited(SOURCE, changes)) if x.startswith("records/lake_rov.yaml")]
    assert len(found) == 1 and found[0].startswith("records/lake_rov.yaml: " + problem)


@pytest.mark.parametrize("changes", [
    {"licence_scope": "declared_on_dataset", "licence.owner_confirmation": dict(date="2026-12-30", sha256=A)},
    {"licence_scope": "declared_on_dataset", **OPEN},                                    # testing only, until the owner confirms
    {"licence_scope": "none", "gate": "G1", **OPEN, "licence.name": "none"},             # like the reference dataset today
    {"use_history": [], "sessions.0.uses": [], "confirmatory_eligible": True},
    {"rights_status": "REFUSED", "state": "WITHDRAWN", "state_reason": "asked", "internal_testing.permitted": False},
])
def test_states_the_plan_allows(tmp_path, changes):
    assert problems(tmp_path, VEHICLE, edited(SOURCE, changes)) == []


# --- partner records hold no details ---
@pytest.mark.parametrize("field", ["title", "owner", "sessions", "files", "vehicle_ids", "size_bytes", "note"])
def test_partner_record_has_no_place_for_details(tmp_path, field):
    assert problems(tmp_path, edited(PARTNER, {field: "x"})) == [f"records/partner_x_pool.yaml: {field}: not a field of this record"]
    found = problems(tmp_path, edited(PARTNER, {"use_history": [dict(date="unknown", use="fit", note="x")]}))
    assert found == ["records/partner_x_pool.yaml: use_history[0].note: not a field of this record"]


def test_a_partner_id_needs_the_partner_schema(tmp_path):
    assert any("source_id: 'partner_x_pool' doesn't match" in x for x in problems(tmp_path, edited(SOURCE, {"source_id": "partner_x_pool"})))


# --- between records ---
def test_links_between_records(tmp_path):
    second = edited(SOURCE, {"source_id": "sea_rov", "sessions": GONE})
    found = problems(tmp_path, SOURCE, VEHICLE, second)
    assert found == [f"records/sea_rov.yaml: files: raw file {B[:12]}... already belongs to records/lake_rov.yaml",
                     "records/sea_rov.yaml: vehicle_ids: vehicle rov_one doesn't list source sea_rov"]


def test_missing_vehicle_and_source(tmp_path):
    assert problems(tmp_path, SOURCE) == ["records/lake_rov.yaml: vehicle_ids: no record for rov_one"]
    found = problems(tmp_path, SOURCE, edited(VEHICLE, {"source_ids": ["lake_rov", "nowhere"], "possible_same_as": ["rov_one"]}))
    assert found == ["records/rov_one.yaml: source_ids: no record for nowhere", "records/rov_one.yaml: possible_same_as: no other vehicle rov_one"]


def test_an_id_is_used_once_and_names_the_file(tmp_path):
    write(tmp_path, SOURCE, VEHICLE)
    (tmp_path / "copy.yaml").write_text((tmp_path / "records" / "rov_one.yaml").read_text())
    found = rc.check(tmp_path)[1]
    assert "copy.yaml: the file must be named after the record's ID" in found
    assert any("vehicle_id: rov_one is already used by copy.yaml" in x for x in found)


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


def test_unquoted_dates_are_accepted(tmp_path):
    write(tmp_path, SOURCE, VEHICLE)
    path = tmp_path / "records" / "lake_rov.yaml"
    path.write_text(path.read_text().replace("'2026-12-25'", "2026-12-25"))
    assert "read_on: 2026-12-25" in path.read_text() and rc.check(tmp_path)[1] == []


def test_command(tmp_path, capsys):
    write(tmp_path, SOURCE, VEHICLE)
    assert rc.main(["", str(tmp_path)]) == 0 and "ok: 2 records" in capsys.readouterr().out
    write(tmp_path, edited(SOURCE, {"rights_status": None}))
    assert rc.main(["", str(tmp_path)]) == 1 and "lake_rov.yaml: rights_status: blank" in capsys.readouterr().out
    assert rc.main(["", str(tmp_path / "missing")]) == 1


def test_schema_with_a_keyword_the_checker_ignores_is_refused(tmp_path):
    (tmp_path / "x.schema.json").write_text('{"type": "string", "maxLength": 3}')
    with pytest.raises(ValueError):
        rc.load_schemas(tmp_path)


def test_the_real_registry_is_valid():
    assert rc.check()[1] == []
