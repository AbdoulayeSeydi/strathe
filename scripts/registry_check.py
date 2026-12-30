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
  gates      G2 on needs a scope that covers the data, the saved text or confirmation, attribution, and no permission that is
             not_allowed; one that is unknown is enough only while the source is UNRESOLVED; G3 on needs files; G4 on channels; G5 on a use
             class; G6 on sessions that all have a role; G7 a converted file; BLOCKED_RIGHTS stays at G1; a state other than ACTIVE needs
             its reason; REFUSED can't be ACTIVE or used for testing
  held       a source that is held says since when, and only a held one lists files; a file is in the cloud only if that is allowed, or
             unknown for an UNRESOLVED source that may be used for testing
  unlicensed what has no licence (scope 'none' or 'code_only'), or hasn't passed G2 yet, may be used for testing only if the data were
             held on 22 Dec 2026 (P-1.9, A-085). A partner's record can't show that it passed G2, so there it is always by that day
  history    a session's uses are all in its source's history, and are ones its role allows; an entry that names sessions and those
             sessions' uses agree, and once a source is split every entry names them; a sealed session has no use, or is in one score
             entry; a source with a sealed or calibration session has a complete history that its sessions explain
  leakage    all sessions cut from one raw file, or in one independent unit, have the same role
  sealing    a split source has at least 3 independent units, each session naming its own, and at least a third of them, rounded up,
             is sealed; no vehicle starts at the same instant in two units, as far as the start times say
  eligible   confirmatory_eligible needs an ACTIVE source that isn't REFUSED, an empty and complete history, and 3 independent units.
             A partner can't be eligible yet: its record has nowhere to show them
  repeats    sources joined by repeat_of, in either direction and through chains, share their uses: none is eligible, or has a sealed or
             calibration session, if another was used or may have been, and only one of them may be split
  vehicles   used_in_development may be false only if every use of the vehicle's sources is explained by the frozen procedure (see
             development_reasons()) and it can't be the same as a development vehicle, through any chain of possible_same_as;
             possible_same_as is recorded on both sides
  files      a converted file names a raw file of the same record, a raw file belongs to one record and is no other's
             converted file, and a session's raw file is listed; a hash given as evidence (licence, confirmation, private record) isn't a
             data file's
  links      vehicles, sources, configurations and repeats exist, and vehicle and source records name each other
"""
import datetime
import json
import math
import re
import sys
from fractions import Fraction
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "data_registry" / "schema.json"
NOT_RECORDS = {"listings", "deletions"}
# What the frozen procedure does to a session, by its preregistered role (plan sections 2e and 5a); any other use develops Strathe
FROZEN_USES = {"proper_training": {"ingestion", "fit", "score"}, "conformal_calibration": {"ingestion", "score"},
               "sealed": {"ingestion", "score"}}
FRESH = {"sealed", "conformal_calibration"}     # roles whose sessions nothing may have seen before (plan section 5e)
HELD_BY = "2026-12-22"                          # the day of A-085: what we held then may be used for testing without a licence
MIN_UNITS = 3                                   # plan section 2e, sealing rule: below this, everything is for development
WHEN = re.compile(r"(\d{4}-\d\d-\d\d)(?:T(\d\d:\d\d(?::\d\d)?)(?:\.\d+)?(?:Z|[+-](\d\d:\d\d))?)?", re.ASCII)
LATEST_ZONE = datetime.timedelta(hours=14)      # the zone furthest ahead of UTC (IANA tz database: Pacific/Kiritimati, UTC+14)
FOLDER = {"source": "sources", "partner_source": "sources", "vehicle": "vehicles"}
KEYWORDS = {"$schema", "title", "description", "type", "properties", "required", "additionalProperties", "enum", "pattern",
            "items", "minItems", "minimum"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "number": (int, float)}


class Loader(yaml.SafeLoader):
    """Plain YAML, except that a repeated key is an error, dates stay text, and a number means what it looks like."""


def _mapping(loader, node, deep=False):
    keys = [loader.construct_object(k, deep=True) for k, _ in node.value]
    for k in keys:
        if keys.count(k) > 1:
            raise yaml.constructor.ConstructorError(None, None, f"{k!r} appears twice", node.start_mark)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


def _number(construct):
    def number(loader, node):
        """YAML reads 010 as 8 and 1:30 as 90."""
        if re.match(r"[-+]?0[0-9_]|.*:", str(node.value)):
            raise yaml.constructor.ConstructorError(None, None, f"{node.value!r} has a leading zero or a colon, so it isn't a plain number",
                                                    node.start_mark)
        return construct(loader, node)
    return number


Loader.add_constructor("tag:yaml.org,2002:map", _mapping)
Loader.add_constructor("tag:yaml.org,2002:int", _number(yaml.SafeLoader.construct_yaml_int))
Loader.add_constructor("tag:yaml.org,2002:float", _number(yaml.SafeLoader.construct_yaml_float))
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


def show(value):
    """repr(), except for an integer too long for Python to write out."""
    try:
        return repr(value)
    except ValueError:
        return "a value with a very long number"


def schema_errors(value, schema, where=""):
    if value is None or (isinstance(value, str) and not value.strip()):
        return [f"{where}: blank"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{where}: {show(value)} is not one of {', '.join(schema['enum'])}"]
    kind = schema.get("type")
    if kind and (not isinstance(value, TYPES[kind]) or (isinstance(value, bool) and kind != "boolean")):
        return [f"{where}: {show(value)} should be {kind}"]
    out = []
    if kind == "object":
        here = f"{where}." if where else ""
        out += [f"{here}{k}: missing" for k in schema["required"] if k not in value]
        for k, v in value.items():
            k = k if isinstance(k, str) else show(k)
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
        out.append(f"{where}: {show(value)} doesn't match {schema['pattern']}")
    elif isinstance(value, float) and not math.isfinite(value):
        out.append(f"{where}: {show(value)} isn't a finite number")
    elif "minimum" in schema and not value >= schema["minimum"]:
        out.append(f"{where}: {show(value)} is below {schema['minimum']}")
    return out


def covers_data(r):
    """Gate G2's licence-scope rule."""
    return r["licence_scope"] in ("explicit_data", "declared_on_dataset")


def when_errors(where, value, today):
    """A date, or an ISO 8601 date and time with an optional offset, that exists and isn't after `today`; or 'unknown'."""
    if value == "unknown":
        return []
    found = WHEN.fullmatch(value)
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


def instant(value):
    """(whether the offset is known, exact seconds, in UTC if it is) for a valid start time; None if it gives no time of day.
    Plain arithmetic: datetime can't hold more than 6 decimals, or a UTC time before the year 1."""
    found = WHEN.fullmatch(value)
    if not found or not found[2]:
        return None
    day, clock, offset = found.groups()
    parts = [int(x) for x in clock.split(":")]
    seconds = datetime.date.fromisoformat(day).toordinal() * 86400 + sum(x * u for x, u in zip(parts, (3600, 60, 1)))
    seconds += Fraction((re.search(r"\.\d+", value) or ["0"])[0])
    if offset:
        shift = int(offset[:2]) * 3600 + int(offset[3:]) * 60
        seconds += shift if value[-6] == "-" else -shift
    return bool(offset) or value.endswith("Z"), seconds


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
    if r["held"] != ("held_since" in r):
        out.append("held_since: missing, and the source is held" if r["held"] else "held_since: the source isn't held")
    out += when_errors("held_since", r.get("held_since", "unknown"), today)
    licensed = covers_data(r) and r.get("gate", "G1") != "G1"        # a partner's record has no gate, and no place for evidence
    if testing and not licensed and not (r["held"] and r.get("held_since", HELD_BY) <= HELD_BY):
        out.append(f"internal_testing: data without a licence that passed G2 may be tested on only if held on {HELD_BY} (P-1.9, A-085)")
    if r["confirmatory_eligible"] and (r["state"] != "ACTIVE" or r["rights_status"] == "REFUSED"):
        out.append("confirmatory_eligible: needs an ACTIVE source that isn't REFUSED")
    if r["confirmatory_eligible"] and (r["use_history"] or not r["use_history_complete"]):
        out.append("confirmatory_eligible: needs an empty and complete use history")
    return out


def partner_errors(r, today):
    out = rights_errors(r, today)
    if r["rights_status"] == "CLEARED":
        out.append("rights_status: a partner can't be CLEARED until its record can hold the evidence (a date and a SHA-256)")
    if r["confirmatory_eligible"]:
        out.append("confirmatory_eligible: a partner's record can't show 3 independent sessions, so it can't be eligible yet")
    return out


def unexplained_uses(source):
    """Uses in the source's history that none of its sessions has."""
    return sorted({u["use"] for u in source["use_history"]} - {u for s in source.get("sessions", []) for u in s["uses"]})


def sealing_errors(r):
    """The plan's sealing rule (section 2e), for a source that is split, or that says it can support a confirmatory claim."""
    sessions, out = r.get("sessions", []), []
    roles = {s["role"] for s in sessions}
    if not (r["confirmatory_eligible"] or roles & set(FROZEN_USES)):
        return []
    out += [f"sessions[{i}].independent_unit: missing, so independence can't be shown" for i, s in enumerate(sessions)
            if "independent_unit" not in s]
    if out:
        return out
    units = {s["independent_unit"] for s in sessions}
    for u in sorted(units):
        mixed = sorted({s["role"] for s in sessions if s["independent_unit"] == u})
        if len(mixed) > 1:
            out.append(f"sessions: independent unit {u} has sessions in more than one role ({', '.join(mixed)})")
    starts = {}
    for s in sessions:
        if instant(s["start_time"]):
            starts.setdefault((s["vehicle_id"], instant(s["start_time"])), set()).add(s["independent_unit"])
    out += [f"sessions: {vehicle} starts at the same time in units {', '.join(sorted(shared))}, so they aren't independent"
            for (vehicle, _), shared in sorted(starts.items()) if len(shared) > 1]
    need = -(-len(units) // 3)                                       # a third, rounded up
    sealed = len({s["independent_unit"] for s in sessions if s["role"] == "sealed"})
    if len(units) < MIN_UNITS:
        out.append(f"sessions: {len(units)} independent units; with fewer than {MIN_UNITS} everything is for development")
    elif roles != {"unassigned"} and sealed < need:
        out.append(f"sessions: {sealed} of {len(units)} independent units sealed, and the rule is at least {need}")
    return out


def source_errors(r, today):
    out = rights_errors(r, today)
    gate, licence = int(r["gate"][1]), r["licence"]
    out += when_errors("licence.read_on", licence["read_on"], today)
    if "owner_confirmation" in licence:
        out += when_errors("licence.owner_confirmation.date", licence["owner_confirmation"]["date"], today)
    out += repeat_errors("vehicle_ids", r["vehicle_ids"])
    if r["rights_status"] == "CLEARED":
        if r["licence_scope"] == "declared_on_dataset" and "owner_confirmation" not in licence:
            out.append("rights_status: CLEARED with scope declared_on_dataset needs the owner's written confirmation (A-081)")
    if r["rights_status"] == "CLEARED" or gate >= 2:                # gate G2, and CLEARED at any gate
        what = "CLEARED" if r["rights_status"] == "CLEARED" else r["gate"]
        if not {"text_sha256", "owner_confirmation"} & set(licence):
            out.append(f"licence.text_sha256: {what} needs the saved licence text or the owner's confirmation")
        if "attribution" not in licence:
            out.append(f"licence.attribution: {what} needs the attribution wording")
        enough = ("allowed", "unknown") if r["rights_status"] == "UNRESOLVED" else ("allowed",)
        out += [f"permissions.{k}: {what} needs {' or '.join(map(repr, enough))}, not {v!r}" for k, v in r["permissions"].items() if v not in enough]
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
    if files and not r["held"]:
        out.append("held: false, but the record lists files that we have")
    may = r["permissions"]["cloud_storage"]
    if not (may == "allowed" or may == "unknown" and r["rights_status"] == "UNRESOLVED" and r["internal_testing"]["permitted"]):
        out += [f"files[{i}].places: in the cloud, but permissions.cloud_storage is {may}" for i, f in enumerate(files) if "cloud" in f["places"]]
    out += repeat_errors("files", [f["sha256"] for f in files])
    out += repeat_errors("sessions", [s["session_id"] for s in sessions])
    raw = {f["sha256"] for f in files if f["form"] == "raw"}
    for i, f in enumerate(files):
        if f["form"] == "converted" and f.get("raw_sha256") not in raw:
            out.append(f"files[{i}].raw_sha256: a converted file must name a raw file of this record")
        if f["form"] == "raw" and "raw_sha256" in f:
            out.append(f"files[{i}].raw_sha256: only a converted file has one")
    history = {use["use"] for use in r["use_history"]}
    known = {s["session_id"]: s for s in sessions}
    split = {s["role"] for s in sessions} & set(FROZEN_USES)
    for i, use in enumerate(r["use_history"]):
        names = use.get("sessions", [])
        out += repeat_errors(f"use_history[{i}].sessions", names)
        out += [f"use_history[{i}].sessions: this record has no session {n}" for n in sorted(set(names) - set(known))]
        out += [f"use_history[{i}].sessions: {n} is named, but its uses don't have {use['use']}" for n in sorted(set(names) & set(known))
                if use["use"] not in known[n]["uses"]]
        if split and not names:
            out.append(f"use_history[{i}].sessions: missing, and the sessions are split")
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
        named = [use["use"] for use in r["use_history"] if s["session_id"] in use.get("sessions", [])]
        open_ = {use["use"] for use in r["use_history"] if "sessions" not in use}           # it may have touched any session
        if unnamed := sorted(set(s["uses"]) & history - open_ - set(named)):
            out.append(f"sessions[{i}].uses: no entry of use_history for {', '.join(unnamed)} names this session")
        if s["role"] == "sealed" and named.count("score") > 1:
            out.append(f"sessions[{i}]: a sealed session may only be scored once, and use_history has {named.count('score')} score entries for it")
        wrong = sorted(set(s["uses"]) - FROZEN_USES[s["role"]]) if s["role"] in FROZEN_USES else []
        if s["role"] != "sealed" and wrong:
            out.append(f"sessions[{i}].uses: a {s['role']} session can't have been used for {', '.join(wrong)}")
        if s["role"] == "sealed" and s["uses"] and sorted(s["uses"]) not in (["score"], ["ingestion", "score"]):
            out.append(f"sessions[{i}].uses: a sealed session may only be scored, once, and ingested for that")
        if s["vehicle_id"] not in r["vehicle_ids"]:
            out.append(f"sessions[{i}].vehicle_id: {s['vehicle_id']} isn't in vehicle_ids")
    if FRESH & {s["role"] for s in sessions} and (unexplained_uses(r) or not r["use_history_complete"]):
        out.append("sessions: sealed or calibration sessions need a complete use history that the sessions explain")
    return out + sealing_errors(r)


def vehicle_errors(r, today):
    return (repeat_errors("source_ids", r["source_ids"]) + repeat_errors("possible_same_as", r["possible_same_as"])
            + repeat_errors("configurations", [c["configuration_id"] for c in r["configurations"]]))


def groups(links):
    """{name: every name joined to it, itself included}, from {name: names it points to}; direction doesn't matter."""
    out = {name: {name} for name in links}
    for name, others in links.items():
        for other in others:
            if other in out:
                out[name] |= out[other]
                for member in out[other]:
                    out[member] = out[name]
    return out


def development_reasons(vehicle_id, source):
    """Why this source shows that the vehicle was used to develop Strathe (A-080), or might have been: [] if it doesn't.
    A frozen use is one that FROZEN_USES allows for the session's role. A use in the source's history that no session accounts for
    counts against every vehicle of the source. Not seen: a development use of the same kind as a frozen one, if no session shows it."""
    sessions = source.get("sessions", [])
    out = [] if source["use_history_complete"] else ["its use history may be incomplete"]
    out += [f"its history has {u}, which no session explains" for u in unexplained_uses(source)]
    for s in sessions:
        if s["vehicle_id"] == vehicle_id or vehicle_id not in source["vehicle_ids"]:      # a repeat may name the vehicle otherwise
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
    for name, r in records.items():
        out += [(name, f"files: converted file {h[:12]}... is a raw file of {raw[h]}")
                for h in sorted({f["sha256"] for f in r.get("files", []) if f["form"] == "converted"}) if raw.get(h, name) != name]

    def get(group, key):
        return ids.get((group, key), (None, None))[1]

    repeats = groups({key: [r["repeat_of"]] if "repeat_of" in r else [] for (group, key), (_, r) in ids.items() if group == "source"})
    same = groups({key: r["possible_same_as"] for (group, key), (_, r) in ids.items() if group == "vehicle"})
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
                    out += [(name, f"used_in_development: can't be false, because of {copy}: {why}")
                            for copy in sorted(repeats[s]) for why in development_reasons(r["vehicle_id"], get("source", copy))]
            for v in r["possible_same_as"]:
                if v == r["vehicle_id"] or get("vehicle", v) is None:
                    out.append((name, f"possible_same_as: no other vehicle {v}"))
                elif r["vehicle_id"] not in get("vehicle", v)["possible_same_as"]:
                    out.append((name, f"possible_same_as: {v} doesn't list {r['vehicle_id']} back"))
            if not r["used_in_development"]:
                out += [(name, f"used_in_development: can't be false while this may be {v}, which was used")
                        for v in sorted(same[r["vehicle_id"]]) if get("vehicle", v)["used_in_development"]]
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
            roles = {s["role"] for s in r.get("sessions", [])}
            for copy in sorted(repeats[r["source_id"]] - {r["source_id"]}):
                other = get("source", copy)
                if other["use_history"] or not other["use_history_complete"]:
                    if r["confirmatory_eligible"]:
                        out.append((name, f"confirmatory_eligible: can't be true, because its repeat {copy} was used or may have been"))
                    if roles & FRESH:
                        out.append((name, f"sessions: none can be sealed or for calibration, because the repeat {copy} was used or may have been"))
                if roles & set(FROZEN_USES) and {s["role"] for s in other.get("sessions", [])} & set(FROZEN_USES):
                    out.append((name, f"sessions: split, and so are those of its repeat {copy}; only one of them may be"))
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
        except Exception as e:                       # PyYAML raises many kinds on a bad value: ValueError, KeyError, RecursionError...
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
    text = "\n".join(found) if found else f"ok: {count} records"
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "backslashreplace").decode(encoding))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
