"""Check the data registry (plan section 2e: A-077, A-079 to A-082).

    python scripts/registry_check.py [folder]      # default data_registry/; exit 1 if any record is wrong

Each record is checked against its schema in data_registry/schema.json, then:
  places     sources and partner sources are in sources/, vehicles in vehicles/, and nothing else is in the folder but schema.json
             (listings/ and deletions/ hold no records and aren't checked)
  names      the file is named after its ID, and an ID is used once
  values     dates and times exist in the calendar and aren't in the future anywhere on Earth (so this depends on the clock), numbers are finite, and a list doesn't name the same thing twice
  cleared    CLEARED needs a licence scope that covers the data (explicit_data, or declared_on_dataset with the owner's written
             confirmation), the saved licence text or confirmation, attribution, and all four permissions allowed. A partner record
             can't be CLEARED yet: it has nowhere to put the evidence
  gates      G2 on needs a scope that covers the data; G3 on needs files; G4 on channels; G5 on a use class; G6 on sessions that all have
             a role; G7 a converted file; BLOCKED_RIGHTS stays at G1; a state
             other than ACTIVE needs its reason; REFUSED can't be ACTIVE or used for testing
  unlicensed licence scope 'none' may be used for testing only if the data are already held (A-085)
  history    confirmatory_eligible needs an empty, complete history and no used session; a session's uses are all in its source's
             history; a sealed session has no use, or was scored once
  leakage    all sessions cut from one raw file have the same role
  vehicles   used_in_development may be false only if every use of the vehicle's sources is explained by the frozen procedure: see
             development_reasons()
  files      a converted file names a raw file of the same record, a raw file belongs to one record, and a session's raw file is listed; a
             hash given as evidence (licence, confirmation, private record) isn't a data file's
  links      vehicles, sources, configurations and repeats exist, and vehicle and source records name each other
"""
import datetime
import json
import math
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "data_registry" / "schema.json"
NOT_RECORDS = {"listings", "deletions"}
# What the frozen procedure does to a session, by its preregistered role (plan sections 2e and 5a); any other use develops Strathe
FROZEN_USES = {"proper_training": {"ingestion", "fit", "score"}, "conformal_calibration": {"ingestion", "score"},
               "sealed": {"ingestion", "score"}}
LATEST_ZONE = datetime.timedelta(hours=14)      # the zone furthest ahead of UTC (IANA tz database: Pacific/Kiritimati, UTC+14)
FOLDER = {"source": "sources", "partner_source": "sources", "vehicle": "vehicles"}
KEYWORDS = {"$schema", "title", "description", "type", "properties", "required", "additionalProperties", "enum", "pattern",
            "items", "minItems", "minimum"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "number": (int, float)}


class Loader(yaml.SafeLoader):
    """Plain YAML, except that a repeated key is an error and dates stay text."""


def _mapping(loader, node, deep=False):
    keys = [loader.construct_object(k, deep=True) for k, _ in node.value]
    for k in keys:
        if keys.count(k) > 1:
            raise yaml.constructor.ConstructorError(None, None, f"{k!r} appears twice", node.start_mark)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


Loader.add_constructor("tag:yaml.org,2002:map", _mapping)
Loader.yaml_implicit_resolvers = {c: [r for r in rs if r[0] != "tag:yaml.org,2002:timestamp"]
                                  for c, rs in yaml.SafeLoader.yaml_implicit_resolvers.items()}


def load_schemas(path=SCHEMA):
    """{kind: its schema}. The file must offer exactly the kinds it defines, and they must be the ones this script has a folder for."""
    top = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(top) - {"$schema", "title", "description"} != {"oneOf", "$defs"}:
        raise ValueError(f"{path}: should hold oneOf and $defs only")
    if top["oneOf"] != [{"$ref": f"#/$defs/{k}"} for k in top["$defs"]] or set(top["$defs"]) != set(FOLDER):
        raise ValueError(f"{path}: oneOf and $defs should both list {', '.join(FOLDER)}")
    for kind, schema in top["$defs"].items():
        _known(schema, kind)
    return top["$defs"]


def _known(schema, where):
    """This file reads a small part of JSON Schema; refuse a keyword it would otherwise ignore."""
    if set(schema) - KEYWORDS:
        raise ValueError(f"{where}: unsupported schema keyword {sorted(set(schema) - KEYWORDS)}")
    for name, sub in schema.get("properties", {}).items():
        _known(sub, f"{where}.{name}")
    if "items" in schema:
        _known(schema["items"], f"{where}[]")


def matches(pattern, value):
    """The pattern as JSON Schema means it: \\d is 0-9 only, and $ is the very end (Python's also allows a final line break)."""
    return re.search(re.sub(r"\$$", r"\\Z", pattern), value, re.ASCII)


def schema_errors(value, schema, where=""):
    if value is None or (isinstance(value, str) and not value.strip()):
        return [f"{where}: blank"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{where}: {value!r} is not one of {', '.join(schema['enum'])}"]
    kind = schema.get("type")
    if kind and (not isinstance(value, TYPES[kind]) or (isinstance(value, bool) and kind != "boolean")):
        return [f"{where}: {value!r} should be {kind}"]
    out = []
    if kind == "object":
        here = f"{where}." if where else ""
        out += [f"{here}{k}: missing" for k in schema["required"] if k not in value]
        for k, v in value.items():
            if k in schema["properties"]:
                out += schema_errors(v, schema["properties"][k], f"{here}{k}")
            elif not schema.get("additionalProperties", True):
                out.append(f"{here}{k}: not a field of this record")
    elif kind == "array":
        if len(value) < schema.get("minItems", 0):
            out.append(f"{where}: needs at least {schema['minItems']}")
        for i, v in enumerate(value):
            out += schema_errors(v, schema["items"], f"{where}[{i}]")
    elif kind == "string" and "pattern" in schema and not matches(schema["pattern"], value):
        out.append(f"{where}: {value!r} doesn't match {schema['pattern']}")
    elif isinstance(value, float) and not math.isfinite(value):
        out.append(f"{where}: {value!r} isn't a finite number")
    elif "minimum" in schema and not value >= schema["minimum"]:
        out.append(f"{where}: {value!r} is below {schema['minimum']}")
    return out


def covers_data(r):
    """Gate G2's licence-scope rule."""
    return r["licence_scope"] in ("explicit_data", "declared_on_dataset")


def when_errors(where, value, today):
    """A date, or an ISO 8601 date and time with an optional offset, that exists and isn't after `today`; or 'unknown'."""
    if value == "unknown":
        return []
    found = re.fullmatch(r"(\d{4}-\d\d-\d\d)(?:T(\d\d:\d\d(?::\d\d)?)(?:\.\d+)?(?:Z|[+-](\d\d:\d\d))?)?", value, re.ASCII)
    try:
        if not found:
            raise ValueError
        day = datetime.date.fromisoformat(found[1])
        for clock in found.groups()[1:]:
            if clock:
                datetime.time.fromisoformat(clock)
    except ValueError:
        return [f"{where}: {value!r} isn't a real date or time"]
    return [f"{where}: {value!r} is in the future"] if day > today else []


def repeat_errors(where, values):
    return [f"{where}: {v} is listed twice" for v in sorted({v for v in values if values.count(v) > 1})]


def rights_errors(r, today):
    """Rules shared by both kinds of source."""
    out, testing = [], r["internal_testing"]["permitted"]
    for i, use in enumerate(r["use_history"]):
        out += when_errors(f"use_history[{i}].date", use["date"], today)
    if r["rights_status"] == "CLEARED" and not covers_data(r):
        out.append(f"rights_status: CLEARED, but licence_scope {r['licence_scope']} doesn't cover the data")
    if r["rights_status"] == "REFUSED" and (testing or r["state"] == "ACTIVE"):
        out.append("rights_status: REFUSED, but the source is still active or permitted for testing")
    if r["state"] == "WITHDRAWN" and testing:
        out.append("internal_testing: a WITHDRAWN source can't be used")
    if testing and r["licence_scope"] in ("none", "code_only") and not r["held"]:
        out.append("internal_testing: data without a licence may be tested on only if already held (A-085)")
    if r["confirmatory_eligible"] and (r["use_history"] or not r["use_history_complete"]):
        out.append("confirmatory_eligible: needs an empty and complete use history")
    return out


def partner_errors(r, today):
    out = rights_errors(r, today)
    if r["rights_status"] == "CLEARED":
        out.append("rights_status: a partner can't be CLEARED until its record can hold the evidence (a date and a SHA-256)")
    return out


def source_errors(r, today):
    out = rights_errors(r, today)
    gate, licence = int(r["gate"][1]), r["licence"]
    out += when_errors("licence.read_on", licence["read_on"], today)
    if "owner_confirmation" in licence:
        out += when_errors("licence.owner_confirmation.date", licence["owner_confirmation"]["date"], today)
    out += repeat_errors("vehicle_ids", r["vehicle_ids"])
    if r["rights_status"] == "CLEARED":
        confirmed = "owner_confirmation" in licence
        if r["licence_scope"] == "declared_on_dataset" and not confirmed:
            out.append("rights_status: CLEARED with scope declared_on_dataset needs the owner's written confirmation (A-081)")
        if not confirmed and "text_sha256" not in licence:
            out.append("licence.text_sha256: CLEARED needs the saved licence text or the owner's confirmation")
        if "attribution" not in licence:
            out.append("licence.attribution: CLEARED needs the attribution wording")
        out += [f"permissions.{k}: CLEARED needs 'allowed', not {v!r}" for k, v in r["permissions"].items() if v != "allowed"]
    if gate >= 2 and not covers_data(r):
        out.append(f"gate: {r['gate']} needs G2, and licence_scope {r['licence_scope']} fails it")
    if gate >= 2 and r["state"] == "BLOCKED_RIGHTS":
        out.append(f"gate: a BLOCKED_RIGHTS source can't be past G1, but it is at {r['gate']}")
    if gate >= 3 and not r.get("files"):
        out.append(f"gate: {r['gate']} needs its files listed with their SHA-256")
    if gate >= 4 and not r.get("channels"):
        out.append(f"gate: {r['gate']} needs its channels listed")
    if gate >= 5 and "use_class" not in r:
        out.append(f"gate: {r['gate']} needs a use_class")
    sessions = r.get("sessions", [])
    if gate >= 6 and (not sessions or any(s["role"] == "unassigned" for s in sessions)):
        out.append(f"gate: {r['gate']} needs its sessions listed, each with a role")
    if gate >= 7 and not any(f["form"] == "converted" for f in r.get("files", [])):
        out.append(f"gate: {r['gate']} needs a converted file")
    if r["state"] != "ACTIVE" and "state_reason" not in r:
        out.append(f"state_reason: missing, and the state is {r['state']}")
    files = r.get("files", [])
    out += repeat_errors("files", [f["sha256"] for f in files])
    out += repeat_errors("sessions", [s["session_id"] for s in sessions])
    raw = {f["sha256"] for f in files if f["form"] == "raw"}
    for i, f in enumerate(files):
        if f["form"] == "converted" and f.get("raw_sha256") not in raw:
            out.append(f"files[{i}].raw_sha256: a converted file must name a raw file of this record")
        if f["form"] == "raw" and "raw_sha256" in f:
            out.append(f"files[{i}].raw_sha256: only a converted file has one")
    history = {use["use"] for use in r["use_history"]}
    for h in sorted({s["raw_sha256"] for s in sessions}):
        roles = sorted({s["role"] for s in sessions if s["raw_sha256"] == h})
        if len(roles) > 1:
            out.append(f"sessions: raw file {h[:12]}... has sessions in more than one role ({', '.join(roles)})")
    for i, s in enumerate(sessions):
        out += when_errors(f"sessions[{i}].start_time", s["start_time"], today)
        if s["raw_sha256"] not in raw:
            out.append(f"sessions[{i}].raw_sha256: not a raw file of this record")
        if s["uses"] and not history:
            out.append(f"sessions[{i}].uses: this session was used, but the source's record says otherwise")
        elif set(s["uses"]) - history:
            out.append(f"sessions[{i}].uses: {', '.join(sorted(set(s['uses']) - history))} isn't in the source's use_history")
        if s["role"] == "sealed" and s["uses"] and sorted(s["uses"]) not in (["score"], ["ingestion", "score"]):
            out.append(f"sessions[{i}].uses: a sealed session may only be scored, once, and ingested for that")
        if s["vehicle_id"] not in r["vehicle_ids"]:
            out.append(f"sessions[{i}].vehicle_id: {s['vehicle_id']} isn't in vehicle_ids")
    return out


def vehicle_errors(r, today):
    return (repeat_errors("source_ids", r["source_ids"]) + repeat_errors("possible_same_as", r["possible_same_as"])
            + repeat_errors("configurations", [c["configuration_id"] for c in r["configurations"]]))


def development_reasons(vehicle_id, source):
    """Why this source shows that the vehicle was used to develop Strathe (A-080), or might have been: [] if it doesn't.
    A frozen use is one that FROZEN_USES allows for the session's role. A use in the source's history that no session accounts for
    counts against every vehicle of the source. Not seen: a development use of the same kind as a frozen one, if no session shows it."""
    sessions = source.get("sessions", [])
    out = [] if source["use_history_complete"] else ["its use history may be incomplete"]
    unexplained = {u["use"] for u in source["use_history"]} - {u for s in sessions for u in s["uses"]}
    out += [f"its history has {u}, which no session explains" for u in sorted(unexplained)]
    for s in sessions:
        if s["vehicle_id"] == vehicle_id:
            out += [f"session {s['session_id']} ({s['role']}) was used for {u}"
                    for u in sorted(set(s["uses"]) - FROZEN_USES.get(s["role"], set()))]
    return out


def evidence_hashes(r):
    """[(field, hash or None)] of the documents a record rests on."""
    licence = r.get("licence", {})
    return [("licence.text_sha256", licence.get("text_sha256")), ("private_record_sha256", r.get("private_record_sha256")),
            ("licence.owner_confirmation.sha256", licence.get("owner_confirmation", {}).get("sha256"))]


def link_errors(records):
    """[(name, problem)] for the rules between records. records: {name: record}, each already valid on its own."""
    out, ids, raw = [], {}, {}
    for name, r in records.items():
        key = r.get("vehicle_id") if r["kind"] == "vehicle" else r["source_id"]
        group = "vehicle" if r["kind"] == "vehicle" else "source"
        if (group, key) in ids:
            out.append((name, f"{group}_id: {key} is already used by {ids[group, key][0]}"))
        else:
            ids[group, key] = (name, r)
        for h in {f["sha256"] for f in r.get("files", []) if f["form"] == "raw"}:
            if h in raw:
                out.append((name, f"files: raw file {h[:12]}... already belongs to {raw[h]}"))
            raw.setdefault(h, name)

    def get(group, key):
        return ids.get((group, key), (None, None))[1]

    data = {f["sha256"]: name for name, r in records.items() for f in r.get("files", [])}
    for name, r in records.items():
        out += [(name, f"{field}: this is the hash of a data file in {data[h]}") for field, h in evidence_hashes(r) if h in data]
        if r["kind"] == "vehicle":
            for s in r["source_ids"]:
                other = get("source", s)
                if other is None:
                    out.append((name, f"source_ids: no record for {s}"))
                elif other["kind"] == "source" and r["vehicle_id"] not in other["vehicle_ids"]:
                    out.append((name, f"source_ids: {s} doesn't list vehicle {r['vehicle_id']}"))
                if other and not r["used_in_development"]:
                    out += [(name, f"used_in_development: can't be false, because of {s}: {why}")
                            for why in development_reasons(r["vehicle_id"], other)]
            for v in r["possible_same_as"]:
                if v == r["vehicle_id"] or get("vehicle", v) is None:
                    out.append((name, f"possible_same_as: no other vehicle {v}"))
        elif r["kind"] == "source":
            for v in r["vehicle_ids"]:
                other = get("vehicle", v)
                if other is None:
                    out.append((name, f"vehicle_ids: no record for {v}"))
                elif r["source_id"] not in other["source_ids"]:
                    out.append((name, f"vehicle_ids: vehicle {v} doesn't list source {r['source_id']}"))
            for i, s in enumerate(r.get("sessions", [])):
                other = get("vehicle", s["vehicle_id"])
                if other and s["configuration_id"] not in {c["configuration_id"] for c in other["configurations"]}:
                    out.append((name, f"sessions[{i}].configuration_id: vehicle {s['vehicle_id']} has no {s['configuration_id']}"))
            if "repeat_of" in r and (r["repeat_of"] == r["source_id"] or get("source", r["repeat_of"]) is None):
                out.append((name, f"repeat_of: no other source {r['repeat_of']}"))
    return out


def check(folder=ROOT / "data_registry", today=None):
    """(number of records, ["file: field: problem"]). today: the last day a date may name; by default, today's date in the zone
    furthest ahead."""
    today = today or (datetime.datetime.now(datetime.timezone.utc) + LATEST_ZONE).date()
    folder, schemas = Path(folder), load_schemas()
    if not folder.is_dir():
        return 0, [f"{folder}: no such folder"]
    out, good, count = [], {}, 0
    for path in sorted(p for p in folder.rglob("*") if not p.is_dir()):
        rel = path.relative_to(folder)
        name = rel.as_posix()
        if (len(rel.parts) > 1 and rel.parts[0] in NOT_RECORDS) or name == SCHEMA.name:
            continue
        if path.suffix.lower() not in (".yaml", ".yml"):
            out.append(f"{name}: unexpected file: a record is a .yaml file")
            continue
        count += 1
        try:
            r = yaml.load(path.read_text(encoding="utf-8"), Loader)
        except (yaml.YAMLError, UnicodeDecodeError) as e:
            out.append(f"{name}: can't be read: {' '.join(str(e).split())}")
            continue
        kind = r.get("kind") if isinstance(r, dict) else None
        if not isinstance(kind, str) or kind not in schemas:
            out.append(f"{name}: kind: should be one of {', '.join(schemas)}")
            continue
        found = schema_errors(r, schemas[kind])
        if not found:
            good[name] = r
            found = {"source": source_errors, "partner_source": partner_errors, "vehicle": vehicle_errors}[kind](r, today)
            if rel.parts[:-1] != (FOLDER[kind],):
                found.append(f"a {kind} record belongs in {FOLDER[kind]}/")
            if path.stem != r["vehicle_id" if kind == "vehicle" else "source_id"]:
                found.append("the file must be named after the record's ID")
        out += [f"{name}: {x}" for x in found]
    return count, out + [f"{n}: {x}" for n, x in link_errors(good)]


def main(argv):
    count, found = check(*argv[1:2])
    print("\n".join(found) if found else f"ok: {count} records")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
