"""Check a job definition or a job manifest without a network (plan section 2c, T0-11A).

    python jobs/schema/validate.py FILE...      # .yaml: a job definition; .json: a job manifest. Exit 1 if any is refused

Fields and types are in job.schema.json and manifest.schema.json. The rules between fields are here. Each refusal starts with its field.
check_definition() and check_manifest() return every refusal found; an empty list means accepted. The rules between fields are checked
only once the fields themselves are right.

approved.json holds the approved machine types, {type: {"vcpu", "memory_bytes", "min_cpu_platforms"}}, and the largest disk. The
owner approved them on 26 Dec 2026. Sizes, platform names and what us-central1 has were compared that day with Google's pages:
https://docs.cloud.google.com/compute/docs/general-purpose-machines, .../instances/specify-min-cpu-platform and .../regions-zones.

Not checked here, because it needs a network or the coordinator's records: that the image, commit, inputs and rights records exist and
agree, that an input folder holds exactly the files listed for it, prices, E, W, the approval threshold, the quota and the allowance.
"""
import datetime
import json
import math
import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
KEYWORDS = {"$schema", "title", "description", "type", "properties", "required", "additionalProperties", "enum", "pattern", "items",
            "minItems", "maxItems", "uniqueItems", "minimum", "maximum"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "number": (int, float), "null": type(None)}
GIB = 2**30
OPEN_BUCKETS = {"strathe-data-open", "strathe-results"}                 # plan section 2c, A-060, A-071
RESTRICTED_BUCKETS = {"strathe-data-partner", "strathe-results-restricted", "strathe-sealed"}
OWN_RESULTS = {"strathe-results", "strathe-results-restricted"}
CHECKPOINTS = "gs://strathe-checkpoints/checkpoints/"
NOT_JOBS = {"ci", "ledger"}                                             # folders beside the jobs': T1 reports, receipts and spend records
PREEMPTED = 50001                                                       # Batch's exit code for a preempted Spot VM (job.schema.json)


# ---------------------------------------------------------------- reading


class Loader(yaml.SafeLoader):
    """YAML without its surprises: a repeated key is an error, 6:00 isn't 360, 010 isn't 8, `no` isn't false, a date is text."""


def _mapping(loader, node, deep=False):
    keys = [loader.construct_object(k, deep=True) for k, _ in node.value]
    for k in keys:
        if keys.count(k) > 1:
            raise yaml.constructor.ConstructorError(None, None, f"{k!r} appears twice", node.start_mark)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


Loader.add_constructor("tag:yaml.org,2002:map", _mapping)
Loader.yaml_implicit_resolvers = {}
for _tag, _pattern, _first in (("bool", r"true|false", "tf"), ("null", r"null|~|", ["n", "~", ""]), ("int", r"-?(?:0|[1-9][0-9]*)", "-0123456789"),
                               ("float", r"-?(?:0|[1-9][0-9]*)\.[0-9]+", "-0123456789")):
    Loader.add_implicit_resolver(f"tag:yaml.org,2002:{_tag}", re.compile(rf"(?:{_pattern})\Z"), list(_first))


def read_definition(text):
    """A job definition from YAML text. Raises ValueError if it can't be read one way only."""
    try:
        return yaml.load(text, Loader)
    except (yaml.YAMLError, RecursionError, TypeError) as e:
        raise ValueError(f"not readable as YAML: {e}") from None


def _unique(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a key appears twice")
    return out


def _no_constant(name):
    raise ValueError(f"{name} isn't JSON")


def read_manifest(data):
    """A job manifest from JSON bytes or text. Raises ValueError if it can't be read one way only."""
    try:
        return json.loads(data, object_pairs_hook=_unique, parse_constant=_no_constant)
    except (ValueError, RecursionError) as e:
        raise ValueError(f"not readable as JSON: {e}") from None


# ---------------------------------------------------------------- fields and types


def load_schema(name):
    schema = json.loads((HERE / name).read_text(encoding="utf-8"))
    known(schema, name)
    return schema


def known(schema, where):
    """This file reads a small part of JSON Schema. Refuse whatever it would otherwise ignore."""
    if set(schema) - KEYWORDS:
        raise ValueError(f"{where}: unsupported schema keyword {sorted(set(schema) - KEYWORDS)}")
    kinds = _kinds(schema)
    if not kinds or set(kinds) - set(TYPES):
        raise ValueError(f"{where}: needs a type this script knows")
    if "object" in kinds:
        if schema.get("additionalProperties") is not False or not set(schema["required"]) <= set(schema["properties"]):
            raise ValueError(f"{where}: an object must refuse unknown fields, and define those it requires")
        for name, sub in schema["properties"].items():
            known(sub, f"{where}.{name}")
    if "array" in kinds:
        known(schema["items"], f"{where}[]")


def _kinds(schema):
    kinds = schema.get("type", [])
    return [kinds] if isinstance(kinds, str) else kinds


def _is(value, kind):
    return isinstance(value, TYPES[kind]) and (kind == "boolean" or not isinstance(value, bool))


def show(value):
    """repr(), shortened; Python refuses to write out a very long integer."""
    try:
        text = repr(value)
    except ValueError:
        return "a very long number"
    return text if len(text) <= 80 else text[:77] + "..."


def matches(pattern, value):
    """The pattern as JSON Schema means it: \\d is 0-9 only, and $ is the very end (Python's also allows a final line break)."""
    return re.search(re.sub(r"\$$", r"\\Z", pattern), value, re.ASCII)


def field_errors(value, schema, where=""):
    at, kinds = where or "the document", _kinds(schema)
    if value is None and "null" in kinds:
        return []
    if value is None or (isinstance(value, str) and not value.strip()):
        return [f"{at}: blank"]
    if not any(_is(value, k) for k in kinds):
        return [f"{at}: {show(value)} should be {' or '.join(kinds)}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{at}: {show(value)} is not one of {', '.join(str(v) for v in schema['enum'])}"]
    out = []
    if isinstance(value, dict):
        here = f"{where}." if where else ""
        out += [f"{here}{k}: missing" for k in schema["required"] if k not in value]
        for k, v in value.items():
            name = k if isinstance(k, str) else show(k)
            if isinstance(k, str) and k in schema["properties"]:
                out += field_errors(v, schema["properties"][k], here + name)
            else:
                out.append(f"{here}{name}: not a known field")
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            out.append(f"{at}: needs at least {schema['minItems']}")
        if len(value) > schema.get("maxItems", math.inf):
            out.append(f"{at}: {len(value)} entries, at most {schema['maxItems']} allowed")
        if schema.get("uniqueItems") and any(v in value[:i] for i, v in enumerate(value)):
            out.append(f"{at}: names the same thing twice")
        for i, v in enumerate(value):
            out += field_errors(v, schema["items"], f"{where}[{i}]")
    elif isinstance(value, str):
        if "pattern" in schema and not matches(schema["pattern"], value):
            out.append(f"{at}: {show(value)} doesn't match {schema['pattern']}")
    elif isinstance(value, float) and not math.isfinite(value):
        out.append(f"{at}: {show(value)} isn't a finite number")
    elif value < schema.get("minimum", -math.inf) or value > schema.get("maximum", math.inf):
        out.append(f"{at}: {show(value)} is outside {schema.get('minimum', 'any')} to {schema.get('maximum', 'any')}")
    return out


def plain(path):
    """A relative path that stays in its folder, on any drive."""
    return path.isprintable() and "\\" not in path and ":" not in path and not {"", ".", ".."} & set(path.split("/"))


def path_error(path):
    """Why this can't be a file's path inside a job's folder, or None."""
    if not plain(path):
        return "isn't a plain relative path"
    return "is the manifest itself" if path.casefold() == "manifest.json" else None


def _paths(where, paths):
    """Bad paths, and paths that would be one file on a drive that ignores case."""
    out, seen = [], set()
    for at, p in zip(where, paths):
        if why := path_error(p) or ("appears twice, ignoring case" if p.casefold() in seen else None):
            out.append(f"{at}: {show(p)} {why}")
        seen.add(p.casefold())
    return out


# ---------------------------------------------------------------- the job definition


def load_approved(path=HERE / "approved.json"):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_definition(d, approved=None):
    """Every reason to refuse this definition, each starting with its field."""
    return field_errors(d, load_schema("job.schema.json")) or _definition_rules(d, load_approved() if approved is None else approved)


def _definition_rules(d, approved):
    out = []

    def need(ok, message):
        if not ok:
            out.append(message)

    m, job, retries = d["machine"], d["labels"]["job_id"], d["max_retry_count"]
    spec = approved["machines"].get(m["type"])
    if spec is None:
        out.append(f"machine.type: {m['type']} isn't on the approved list (approved.json)")
    else:
        need(m["vcpu"] == spec["vcpu"], f"machine.vcpu: {m['type']} has {spec['vcpu']}")
        need(m["memory_bytes"] == spec["memory_bytes"], f"machine.memory_bytes: {m['type']} has {spec['memory_bytes']}")
        need(m["min_cpu_platform"] in spec["min_cpu_platforms"],
             f"machine.min_cpu_platform: {show(m['min_cpu_platform'])} isn't approved for {m['type']}")
    need(d["resource_gate"]["memory_bytes"] <= m["memory_bytes"], "resource_gate.memory_bytes: the pilot used more memory than the machine has")

    kinds = [x["kind"] for x in d["disks"]]
    need(kinds.count("boot") == 1, "disks: exactly one boot disk is needed")
    need(kinds.count("new") <= 1, "disks: at most one new disk is allowed")
    for i, x in enumerate(d["disks"]):
        need(x["size_bytes"] <= approved["max_disk_bytes"], f"disks[{i}].size_bytes: over the cap of {approved['max_disk_bytes']} (approved.json)")
        need(x["size_bytes"] % GIB == 0, f"disks[{i}].size_bytes: must be a whole number of GiB, the unit disks are made in")
    asked = {"cpu_vm"} | {f"{k}_disk" for k in kinds}
    need(set(d["resources"]) == asked, f"resources: must be exactly what machine and disks ask for: {', '.join(sorted(asked))}")

    need(d["parallelism"] <= d["task_count"], "parallelism: more than task_count")
    need(d["resource_gate"]["runtime_per_task"] <= d["timeout_per_task"], "timeout_per_task: shorter than the pilot's runtime per task")
    need(d["timeout_per_task"] <= d["max_wall_clock"], "timeout_per_task: longer than max_wall_clock")
    rounds = -(-d["task_count"] // d["parallelism"])
    planned = rounds * (d["resource_gate"]["runtime_per_task"] + d["boot_allowance"])
    need(2 * d["max_wall_clock"] >= 3 * planned, f"max_wall_clock: must be at least 1.5 times the planned {planned} s")

    need(bool(d["retry_exit_codes"]) == (retries > 0),
         "retry_exit_codes: needed if and only if max_retry_count is above 0; Batch retries every failure when none are given")
    cp = d["checkpoint"]
    if cp is None:
        need(d["max_checkpoint_bytes"] == 0, "max_checkpoint_bytes: must be 0 without a checkpoint")
    else:
        need(cp["uri_prefix"] == f"{CHECKPOINTS}{job}/", f"checkpoint.uri_prefix: must be {CHECKPOINTS}{job}/")
        need(d["max_checkpoint_bytes"] > 0, "max_checkpoint_bytes: must be above 0 with a checkpoint")
    if d["provisioning"] == "SPOT":
        need(cp is not None, "provisioning: SPOT is only for jobs with a checkpoint")
        need(PREEMPTED in d["retry_exit_codes"], f"provisioning: SPOT needs a retry on exit code {PREEMPTED}, preemption")

    uris = [x["uri"] for x in d["inputs"]]
    for i, x in enumerate(d["inputs"]):
        at, (bucket, name) = f"inputs[{i}]", x["uri"][5:].split("/", 1)
        need(x["uri"] not in uris[:i], f"{at}.uri: appears twice")
        folder = name.endswith("/")
        need(plain(name[:-1] if folder else name), f"{at}.uri: isn't a plain object or folder name")
        need(not any(x["uri"].startswith(u) for u in uris if u.endswith("/") and u != x["uri"]), f"{at}.uri: is inside another input")
        for k, wanted in (("files", folder), ("sha256", not folder)):
            need(wanted or k not in x, f"{at}.{k}: only for {'one object' if folder else 'a folder, whose uri ends in /'}")
            need(not wanted or k in x, f"{at}.{k}: missing")
        seen = set()
        for j, p in enumerate(f["path"] for f in x.get("files", [])):
            need(plain(p), f"{at}.files[{j}].path: {show(p)} isn't a plain relative path")
            need(p not in seen, f"{at}.files[{j}].path: appears twice")
            seen.add(p)
        need(bucket in OPEN_BUCKETS | RESTRICTED_BUCKETS, f"{at}.uri: {bucket} isn't a data or results bucket")
        if bucket in RESTRICTED_BUCKETS:
            need(d["tier"] != "T1", f"{at}.uri: a T1 job may read the open tier only")
            need(d["approval"] == "human", "approval: must be human for a job that reads partner, restricted or sealed data")
        for k in ("rights_record", "data_use_entry"):
            need(x[k] is not None or bucket in OWN_RESULTS, f"{at}.{k}: only the project's own results may have none")

    need(d["max_output_bytes"] >= d["max_log_bytes"], "max_output_bytes: below max_log_bytes, but the exported logs count towards it")
    need(job not in NOT_JOBS, f"labels.job_id: {job} is another folder's name")
    need(d["labels"]["tier"] == d["tier"].lower(), "labels.tier: differs from tier")
    need(d["labels"]["ledger_claim"] in {c.lower().replace(".", "_") for c in d["ledger_claims"]},
         "labels.ledger_claim: isn't one of ledger_claims in lower case with _ for the dot")
    need(d["outputs"]["prefix"] == f"results/{job}/", f"outputs.prefix: must be results/{job}/")
    files = d["outputs"]["files"]
    return list(dict.fromkeys(out + _paths([f"outputs.files[{i}]" for i in range(len(files))], files)))


# ---------------------------------------------------------------- the job manifest


def check_manifest(m, job_id=None):
    """Every reason to refuse this manifest, each starting with its field. job_id: the folder it was found in, if known."""
    return field_errors(m, load_schema("manifest.schema.json")) or _manifest_rules(m, job_id)


def _time(value):
    try:
        return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def _manifest_rules(m, job_id):
    out = []

    def need(ok, message):
        if not ok:
            out.append(message)

    def span(where, start, end):
        """Both times exist, and end isn't before start."""
        times = {k: _time(v) for k, v in ((start[0], start[1]), (end[0], end[1])) if v is not None}
        bad = [k for k, t in times.items() if t is None]
        out.extend(f"{where}{k}: isn't a real time" for k in bad)
        if not bad and len(times) == 2 and times[end[0]] < times[start[0]]:
            out.append(f"{where}{end[0]}: before {start[0]}")

    need(job_id in (None, m["job_id"]), f"job_id: this manifest is another job's, not {job_id}'s")
    need(m["job_id"] not in NOT_JOBS, f"job_id: {m['job_id']} is another folder's name")
    need(m["machine"]["series"] == m["machine"]["type"].split("-")[0], "machine.series: isn't the machine type's")
    span("", ("started_at", m["started_at"]), ("ended_at", m["ended_at"]))
    need(_time(m["cost"]["deadline"]), "cost.deadline: isn't a real time")

    for i, x in enumerate(m["inputs"]):
        need(x["rights_record"] is None or x["rights_record"] in m["data_rights_record_ids"],
             f"inputs[{i}].rights_record: isn't in data_rights_record_ids")
    need(m["data_use_entries"] or all(x["rights_record"] is None for x in m["inputs"]), "data_use_entries: reading a dataset is a use, so one is needed")

    files = [(f"{k}[{i}].path", x["path"]) for k in ("outputs", "logs") for i, x in enumerate(m[k])]
    out += _paths(*zip(*files))
    names = {x["path"] for x in m["outputs"]}
    need([t["index"] for t in m["tasks"]] == list(range(len(m["tasks"]))), "tasks: must list every index once, in order from 0")
    ids = set()
    for i, t in enumerate(m["tasks"]):
        for j, x in enumerate(t["attempts"]):
            at = f"tasks[{i}].attempts[{j}]."
            need(x["attempt_id"] not in ids, f"{at}attempt_id: appears twice")
            ids.add(x["attempt_id"])
            span(at, ("started_at", x["started_at"]), ("ended_at", x["ended_at"]))
        committed = sum(x["outcome"] == "committed" for x in t["attempts"])
        need(committed <= 1, f"tasks[{i}].attempts: only one attempt can be the committed one")
        need(committed or m["cancellation"], f"tasks[{i}].attempts: none was committed, and the job wasn't cancelled")
        need(bool(committed) == (f"tasks/{t['index']}/COMPLETE.json" in names),
             f"outputs: tasks/{t['index']}/COMPLETE.json must be there if and only if the task has a committed attempt")
    if m["cancellation"]:
        need(_time(m["cancellation"]["at"]), "cancellation.at: isn't a real time")
    if m["approval"]:
        need(_time(m["approval"]["at"]), "approval.at: isn't a real time")
    need(m["approval"] or m["project"] != "strathe-studies", "approval: a strathe-studies job needs one")
    services = [x["service"] for x in m["cost"]["actual_usd"] or []]
    need(len(services) == len(set(services)), "cost.actual_usd: names a service twice")
    return out


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    bad = 0
    for name in argv:
        path = Path(name)
        try:
            if path.suffix in (".yaml", ".yml"):
                errors = check_definition(read_definition(path.read_text(encoding="utf-8")))
            elif path.suffix == ".json":
                errors = check_manifest(read_manifest(path.read_bytes()))
            else:
                errors = ["the file: must be .yaml (a job definition) or .json (a job manifest)"]
        except (OSError, ValueError) as e:
            errors = [f"the file: {e}"]
        bad += bool(errors)
        print("\n".join(f"{name}: {e}" for e in errors) or f"{name}: ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
