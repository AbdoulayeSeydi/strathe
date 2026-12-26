"""Check the data registry (plan section 2e: A-077, A-079 to A-082).

    python scripts/registry_check.py [folder]      # default data_registry/; exit 1 if any record is wrong

Each record is checked against its schema in data_registry/schema/, then:
  names      the file is named after its ID, and an ID is used once
  cleared    CLEARED needs a licence scope that covers the data (explicit_data, or declared_on_dataset with the owner's written
             confirmation), the saved licence text or confirmation, attribution, and all four permissions allowed
  gates      G2 on needs a scope that covers the data; G3 on needs files; G5 on a use class; BLOCKED_RIGHTS stays at G1; a state
             other than ACTIVE needs its reason; REFUSED can't be ACTIVE or used for testing
  unlicensed licence scope 'none' may be used for testing only if the data are already held (A-085)
  history    confirmatory_eligible needs an empty, complete history and no used session
  files      a converted file names a raw file of the same record, a raw file belongs to one record, and a session's raw file is listed
  links      vehicles, sources, configurations and repeats exist, and vehicle and source records name each other
"""
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = ROOT / "data_registry" / "schema"
NOT_RECORDS = {"schema", "listings", "deletions"}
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


def load_schemas(folder=SCHEMAS):
    out = {}
    for path in sorted(Path(folder).glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        _known(schema, path.name)
        out[path.name.removesuffix(".schema.json")] = schema
    return out


def _known(schema, where):
    """This file reads a small part of JSON Schema; refuse a keyword it would otherwise ignore."""
    if set(schema) - KEYWORDS:
        raise ValueError(f"{where}: unsupported schema keyword {sorted(set(schema) - KEYWORDS)}")
    for name, sub in schema.get("properties", {}).items():
        _known(sub, f"{where}.{name}")
    if "items" in schema:
        _known(schema["items"], f"{where}[]")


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
    elif kind == "string" and "pattern" in schema and not re.search(schema["pattern"], value):
        out.append(f"{where}: {value!r} doesn't match {schema['pattern']}")
    elif "minimum" in schema and not value >= schema["minimum"]:
        out.append(f"{where}: {value!r} is below {schema['minimum']}")
    return out


def covers_data(r):
    """Gate G2's licence-scope rule."""
    return r["licence_scope"] in ("explicit_data", "declared_on_dataset")


def rights_errors(r):
    """Rules shared by both kinds of source."""
    out, testing = [], r["internal_testing"]["permitted"]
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


def source_errors(r):
    out = rights_errors(r)
    gate, licence = int(r["gate"][1]), r["licence"]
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
    if gate >= 5 and "use_class" not in r:
        out.append(f"gate: {r['gate']} needs a use_class")
    if r["state"] != "ACTIVE" and "state_reason" not in r:
        out.append(f"state_reason: missing, and the state is {r['state']}")
    files = r.get("files", [])
    raw = {f["sha256"] for f in files if f["form"] == "raw"}
    for i, f in enumerate(files):
        if f["form"] == "converted" and f.get("raw_sha256") not in raw:
            out.append(f"files[{i}].raw_sha256: a converted file must name a raw file of this record")
        if f["form"] == "raw" and "raw_sha256" in f:
            out.append(f"files[{i}].raw_sha256: only a converted file has one")
    for i, s in enumerate(r.get("sessions", [])):
        if s["raw_sha256"] not in raw:
            out.append(f"sessions[{i}].raw_sha256: not a raw file of this record")
        if s["uses"] and (r["confirmatory_eligible"] or not r["use_history"]):
            out.append(f"sessions[{i}].uses: this session was used, but the source's record says otherwise")
        if s["vehicle_id"] not in r["vehicle_ids"]:
            out.append(f"sessions[{i}].vehicle_id: {s['vehicle_id']} isn't in vehicle_ids")
    return out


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

    for name, r in records.items():
        if r["kind"] == "vehicle":
            for s in r["source_ids"]:
                other = get("source", s)
                if other is None:
                    out.append((name, f"source_ids: no record for {s}"))
                elif other["kind"] == "source" and r["vehicle_id"] not in other["vehicle_ids"]:
                    out.append((name, f"source_ids: {s} doesn't list vehicle {r['vehicle_id']}"))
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


def check(folder=ROOT / "data_registry", schemas=None):
    """(number of records, ["file: field: problem"])"""
    folder, schemas = Path(folder), schemas or load_schemas()
    if not folder.is_dir():
        return 0, [f"{folder}: no such folder"]
    out, good, count = [], {}, 0
    for path in sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".yaml", ".yml")):
        rel = path.relative_to(folder)
        if rel.parts[0] in NOT_RECORDS:
            continue
        name, count = rel.as_posix(), count + 1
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
            found = {"source": source_errors, "partner_source": rights_errors}.get(kind, lambda _: [])(r)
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
