"""Check a job definition or a job manifest without a network (plan section 2c, T0-11A).

    python jobs/schema/validate.py FILE...      # .yaml: a job definition; .json: a job manifest. Exit 1 if any is refused

Fields and types are in job.schema.json and manifest.schema.json. The rules between fields are here. Each refusal starts with its field.
check_definition() and check_manifest() return every refusal found; an empty list means accepted. The rules between fields are checked
only once the fields themselves are right.

approved.json holds the approved machine types, {type: {"vcpu", "memory_bytes", "min_cpu_platforms", "core_types"}}, and the smallest
and largest disks. The owner approved the machines and the largest disk on 26 Dec 2026. Sizes, platform names and what us-central1 has
were compared that day with Google's pages: https://docs.cloud.google.com/compute/docs/general-purpose-machines,
.../instances/specify-min-cpu-platform and .../regions-zones. The other numbers in it, read on 27 Dec 2026:
  min_disk_bytes  of a zonal disk, by type: https://docs.cloud.google.com/compute/docs/disks/add-persistent-disk
  min_boot_bytes  Batch's own: https://docs.cloud.google.com/batch/docs/vm-os-environment-overview
  core_types      what OPENBLAS_CORETYPE may be. Only Haswell, which needs AVX2: both platforms have it, and our image's OpenBLAS
                  0.3.33 was seen to use it when asked. It was also seen to ignore a name it doesn't have, Zen included, without a word,
                  and SkylakeX to crash a CPU without AVX-512. The names: driver/others/dynamic.c in github.com/OpenMathLib/OpenBLAS

A definition in Git names a partner's dataset by its registry code and nothing else, because the repository is public (A-101):
{"registry_code": "partner_a_flights"} is its whole entry in `inputs`. check_submitted() checks such a definition, and merge() puts in what
the private list says and checks the result in full. The list is one JSON object:
  {"job_id": "...", "inputs": [{"registry_code", "uri", "sha256" or "files", "data_use_entry"}, ...]}
It names exactly the definition's codes, each at least once. An entry's rights_record is its code.

Reasons go to logs and public records, and a list written by hand has mistakes. So no reason about the list, or about anything in `inputs`,
repeats what was written there: it says where, and which rule.

limits.py says how the job's limits are divided. A definition that leaves an attempt less than it needs is refused here, by its functions.

Not checked here, because it needs a network or the coordinator's records: that the image, commit, inputs and rights records exist and
agree, that an input folder holds exactly the files listed for it, prices, E, W, the approval threshold, the quota and the allowance.
"""
import copy
import datetime
import decimal
import importlib.util
import json
import math
import re
import sys
from fractions import Fraction
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("strathe_job_limits", HERE / "limits.py")      # this file is also run and loaded by its path
assert _spec and _spec.loader
limits = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(limits)
KEYWORDS = {"$schema", "title", "description", "type", "properties", "required", "additionalProperties", "enum", "pattern", "items",
            "minItems", "maxItems", "uniqueItems", "minimum", "maximum"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "number": (int, float), "null": type(None)}
GIB = 2**30
OPEN_BUCKETS = {"strathe-data-open", "strathe-results"}                 # plan section 2c, A-060, A-071
RESTRICTED_BUCKETS = {"strathe-data-partner", "strathe-results-restricted", "strathe-sealed"}
OWN_RESULTS = {"strathe-results", "strathe-results-restricted"}
REGISTRY = "us-central1-docker.pkg.dev/strathe-ci/strathe/"              # the only one; infra/projects/config.json
CHECKPOINTS = "gs://strathe-checkpoints/checkpoints/"                    # of T2 and T3; limits.checkpoint_bucket() gives every tier's
CI, STUDIES = "strathe-ci", "strathe-studies"
CODE = r"^partner_[a-z]_[a-z0-9]+$"      # a partner's record in the registry: SOURCE_ID in scripts/archive/delete_partner.py; a test compares them
NAMED_BY_CODE = {"strathe-data-partner", "strathe-results-restricted"}   # what is in them never has its address or hash in Git
NOT_JOBS = {"ci", "ledger", "results"}   # other folders in the results bucket; scripts/archive_pull.py refuses the same names
LISTS = "job-inputs"                                                    # the folder of the private lists in strathe-data-partner (plan section 2d)
PREEMPTED = 50001                                                       # Batch's exit code for a preempted Spot VM (job.schema.json)
OWN = "_attempt"                         # each attempt's own two records are below it (services/task/attempt.py; a test compares them)
RECORDS = {f"{OWN}/start.json", f"{OWN}/end.json"}
FIXED = ("definition.json", "facts.json")  # what the coordinator writes into the job's folder for the finalization (A-103)
DISAGREE = 43                            # an attempt whose files differ from the committed ones (services/task/storage.py)
ATTEMPT_ID_LENGTH = 53                   # 20270110T120001Z-, and a UUID of 36
MAX_NAME = 1024                          # bytes of an object's whole name: https://docs.cloud.google.com/storage/docs/objects, 27 Dec 2026
MAX_PART = 255                           # bytes between two slashes: NAME_MAX of Linux, include/uapi/linux/limits.h
MAX_WORD = 131_071                       # bytes of one argument: MAX_ARG_STRLEN of Linux, 32 pages with the zero at the end, include/uapi/linux/binfmts.h
MAX_WORDS = 500_000                      # bytes in JSON of the image's name, the command and its arguments. A choice: half of the 1 MB that Batch takes for
#                                          a whole job (https://docs.cloud.google.com/batch/quotas, 30 Dec 2026). The rest of a request is a few kB
CLOCKS = datetime.timedelta(seconds=60)  # how far the clocks of two machines may differ. A choice: far more than synchronised clocks
#                                          do, and far less than a job takes. Times from one clock are compared exactly


# ---------------------------------------------------------------- reading


class Loader(yaml.SafeLoader):
    """YAML without its surprises: a repeated key is an error, 6:00 isn't 360, 010 isn't 8, `no` isn't false, a date is text."""


TWICE = "a key appears twice"


def _mapping(loader, node, deep=False):
    keys = [loader.construct_object(k, deep=True) for k, _ in node.value]
    for k in keys:
        if keys.count(k) > 1:
            raise yaml.constructor.ConstructorError(None, None, TWICE, node.start_mark)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


Loader.add_constructor("tag:yaml.org,2002:map", _mapping)
Loader.yaml_implicit_resolvers = {}
for _tag, _pattern, _first in (("bool", r"true|false", "tf"), ("null", r"null|~|", ["n", "~", ""]), ("int", r"-?(?:0|[1-9][0-9]*)", "-0123456789"),
                               ("float", r"-?(?:0|[1-9][0-9]*)\.[0-9]+", "-0123456789")):
    Loader.add_implicit_resolver(f"tag:yaml.org,2002:{_tag}", re.compile(rf"(?:{_pattern})\Z"), list(_first))


def read_definition(text):
    """A job definition from YAML text. Raises ValueError if it can't be read one way only, without the text around the mistake."""
    try:
        return yaml.load(text, Loader)
    except (yaml.YAMLError, RecursionError, TypeError) as e:
        mark, why = getattr(e, "problem_mark", None), TWICE if getattr(e, "problem", None) == TWICE else type(e).__name__
        raise ValueError(f"not readable as YAML: {why}" + (f", line {mark.line + 1}, column {mark.column + 1}" if mark else "")) from None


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


def sendable(text):
    """Every service, file name and program argument can hold it. A NUL ends a program's argument, and half a character has no UTF-8."""
    return "\0" not in text and not any("\ud800" <= c <= "\udfff" for c in text)


def field_errors(value, schema, where="", quiet=False):
    """quiet: name the place and the rule, but neither the value nor an unknown field. Always so in `inputs`."""
    at, kinds, quiet = where or "the document", _kinds(schema), quiet or where == "inputs" or where.startswith("inputs[")
    seen = "this value" if quiet else show(value)
    if value is None and "null" in kinds:
        return []
    if value is None or (isinstance(value, str) and not value.strip()):
        return [f"{at}: blank"]
    if not any(_is(value, k) for k in kinds):
        return [f"{at}: {seen} should be {' or '.join(kinds)}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{at}: {seen} is not one of {', '.join(str(v) for v in schema['enum'])}"]
    if isinstance(value, str) and not sendable(value):
        return [f"{at}: {seen} holds a NUL, or half a character, which can't be sent as UTF-8"]
    out = []
    if isinstance(value, dict):
        here = f"{where}." if where else ""
        out += [f"{here}{k}: missing" for k in schema["required"] if k not in value]
        for k, v in value.items():
            name = k if isinstance(k, str) else show(k)
            if isinstance(k, str) and k in schema["properties"]:
                out += field_errors(v, schema["properties"][k], here + name, quiet)
            elif quiet:
                out.append(f"{at}: has a field that isn't known here")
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
            out += field_errors(v, schema["items"], f"{where}[{i}]", quiet)
    elif isinstance(value, str):
        if "pattern" in schema and not matches(schema["pattern"], value):
            out.append(f"{at}: {seen} doesn't match {schema['pattern']}")
    elif isinstance(value, float) and not math.isfinite(value):
        out.append(f"{at}: {seen} isn't a finite number")
    elif value < schema.get("minimum", -math.inf) or value > schema.get("maximum", math.inf):
        out.append(f"{at}: {seen} is outside {schema.get('minimum', 'any')} to {schema.get('maximum', 'any')}")
    return out


def plain(path):
    """A relative path that stays in its folder, on any drive."""
    return path.isprintable() and "\\" not in path and ":" not in path and not {"", ".", ".."} & set(path.split("/"))


def path_error(path):
    """Why this can't be a file's path inside a job's folder, or None."""
    if not plain(path):
        return "isn't a plain relative path"
    if long_part(path):
        return f"has a part of more than {MAX_PART} bytes"
    return "is the manifest itself" if path.casefold() == "manifest.json" else None


def size(text):
    """Its bytes in UTF-8. Half a character, which JSON and YAML can hold, is counted too and doesn't stop the check."""
    return len(text.encode("utf-8", "surrogatepass"))


def long_part(path):
    return any(size(x) > MAX_PART for x in path.split("/"))


def folders(paths):
    """Every folder that these files are in."""
    return {"/".join(parts[:n]) for parts in (p.split("/") for p in paths) for n in range(1, len(parts))}


def _paths(where, paths):
    """Bad paths, and paths that would be one file, or a file and a folder, on a drive that ignores case."""
    out, seen, within = [], set(), folders(p.casefold() for p in paths)
    for at, p in zip(where, paths):
        if why := path_error(p) or ("appears twice, ignoring case" if p.casefold() in seen else "is also a folder" if p.casefold() in within else None):
            out.append(f"{at}: {show(p)} {why}")
        seen.add(p.casefold())
    return out


# ---------------------------------------------------------------- the job definition


def load_approved(path=HERE / "approved.json"):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_definition(d, approved=None):
    """Every reason to refuse this definition, each starting with its field. approved: another approved.json, for a test. What it
    leaves out stays as strict as the real one: its disks' smallest sizes, and Haswell as the only core type."""
    return field_errors(d, load_schema("job.schema.json")) or _definition_rules(d, {**load_approved(), **(approved or {})})


def shortest_wall_clock(d):
    """Seconds, exactly: plan section 2c, "The deadline" (A-106). 0.1 s for a read and 50 MB a second are the plan's assumptions until the
    first real job has measured them. The 900 s are three timers of 5 minutes, which pass before the finalization starts."""
    runtime, boot = d["resource_gate"]["runtime_per_task"], d["boot_allowance"]
    reads = 2 + d["task_count"] * (len(d["outputs"]["files"]) + 3)
    finalization = max(runtime, Fraction(reads, 10) + Fraction(d["max_output_bytes"], 50_000_000))
    rounds = -(-d["task_count"] // d["parallelism"])
    return Fraction(3, 2) * (rounds * (runtime + boot) + finalization + boot) + 900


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
        core = d["threads"]["OPENBLAS_CORETYPE"]
        need(core in spec.get("core_types", ["Haswell"]), f"threads.OPENBLAS_CORETYPE: {show(core)} isn't approved for {m['type']} (approved.json)")
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        need(d["threads"][k] <= m["vcpu"], f"threads.{k}: more than the machine's {m['vcpu']} vCPUs")
    need(d["image"].startswith(REGISTRY), f"image: must be from {REGISTRY}")
    need(d["resource_gate"]["memory_bytes"] <= m["memory_bytes"], "resource_gate.memory_bytes: the pilot used more memory than the machine has")

    for at, word in (("command", d["command"]), *((f"args[{i}]", x) for i, x in enumerate(d["args"]))):
        need(size(word) <= MAX_WORD, f"{at}: over {MAX_WORD} bytes, the most that Linux takes in one argument")
    need(len(json.dumps([d["image"], d["command"], *d["args"]])) <= MAX_WORDS, f"args: with the image's name and the command over {MAX_WORDS} bytes, and Batch takes 1 MB for a whole job")

    kinds = [x["kind"] for x in d["disks"]]
    need(kinds.count("boot") == 1, "disks: exactly one boot disk is needed")
    need(kinds.count("new") <= 1, "disks: at most one new disk is allowed")
    for i, x in enumerate(d["disks"]):
        need(x["size_bytes"] <= approved["max_disk_bytes"], f"disks[{i}].size_bytes: over the cap of {approved['max_disk_bytes']} (approved.json)")
        least = max(approved["min_disk_bytes"][x["type"]], approved["min_boot_bytes"] if x["kind"] == "boot" else 0)
        need(x["size_bytes"] >= least, f"disks[{i}].size_bytes: a {x['kind']} disk of type {x['type']} has at least {least // GIB} GiB (approved.json)")
        need(x["size_bytes"] % GIB == 0, f"disks[{i}].size_bytes: must be a whole number of GiB, the unit disks are made in")
    asked = {"cpu_vm"} | {f"{k}_disk" for k in kinds}
    need(set(d["resources"]) == asked, f"resources: must be exactly what machine and disks ask for: {', '.join(sorted(asked))}")

    need(d["parallelism"] <= d["task_count"], "parallelism: more than task_count")
    need(d["resource_gate"]["runtime_per_task"] <= d["timeout_per_task"], "timeout_per_task: shorter than the pilot's runtime per task")
    need(d["timeout_per_task"] <= d["max_wall_clock"], "timeout_per_task: longer than max_wall_clock")
    least_wall = math.ceil(shortest_wall_clock(d))
    need(d["max_wall_clock"] >= least_wall, f"max_wall_clock: must be at least {least_wall} s, so that the finalization can end too (A-106)")

    need(bool(d["retry_exit_codes"]) == (retries > 0),
         "retry_exit_codes: needed if and only if max_retry_count is above 0; Batch retries every failure when none are given")
    cp = d["checkpoint"]
    if cp is None:
        need(d["max_checkpoint_bytes"] == 0, "max_checkpoint_bytes: must be 0 without a checkpoint")
        need(d["resource_gate"]["checkpoint_bytes"] == 0, "resource_gate.checkpoint_bytes: must be 0 without a checkpoint")
    else:
        prefix = f"gs://{limits.checkpoint_bucket(d['tier'])}/checkpoints/{job}/"
        need(cp["uri_prefix"] == prefix, f"checkpoint.uri_prefix: must be {prefix} for {d['tier']}")
        need(d["max_checkpoint_bytes"] > 0, "max_checkpoint_bytes: must be above 0 with a checkpoint")
        need(d["resource_gate"]["checkpoint_bytes"] > 0, "resource_gate.checkpoint_bytes: must be what the pilot measured, above 0, with a checkpoint")
        need(cp["interval"] < d["timeout_per_task"], "checkpoint.interval: not shorter than timeout_per_task, so none would be made")
        for i, x in enumerate(cp["fingerprint_fields"]):
            need(x in d, f"checkpoint.fingerprint_fields[{i}]: {show(x)} isn't a field of the definition")
    if d["provisioning"] == "SPOT":
        need(cp is not None, "provisioning: SPOT is only for jobs with a checkpoint")
        need(PREEMPTED in d["retry_exit_codes"], f"provisioning: SPOT needs a retry on exit code {PREEMPTED}, preemption")

    uris = [x["uri"] for x in d["inputs"]]
    for i, x in enumerate(d["inputs"]):
        at, (bucket, name) = f"inputs[{i}]", x["uri"][5:].split("/", 1)
        need(x["uri"] not in uris[:i], f"{at}.uri: appears twice")
        folder = name.endswith("/")
        need(plain(name[:-1] if folder else name), f"{at}.uri: isn't a plain object or folder name")
        need(not long_part(name) and size(name) <= MAX_NAME, f"{at}.uri: over {MAX_PART} bytes in one part, or {MAX_NAME} in all")
        own = f"results/{job}/"
        need(bucket not in OWN_RESULTS or not name.startswith(own),
             f"{at}.uri: holds the job's own results, which change while it runs")
        # Beside the datasets and the results there are other jobs' private lists, the actual costs and T1's reports. No job reads those, nor a
        # folder that holds them. boundary() in services/coordinator/tokens.py refuses the same; a test compares them (T0-13A)
        parts = name.split("/")
        need(bucket not in OWN_RESULTS or len(parts) > 2 and parts[0] == "results" and parts[1] not in NOT_JOBS, f"{at}.uri: isn't below the results of a job")
        need(bucket != "strathe-data-partner" or parts[0] != LISTS, f"{at}.uri: is one of the jobs' private lists")
        need(not any(x["uri"].startswith(u) for u in uris if u.endswith("/") and u != x["uri"]), f"{at}.uri: is inside another input")
        for k, wanted in (("files", folder), ("sha256", not folder)):
            need(wanted or k not in x, f"{at}.{k}: only for {'one object' if folder else 'a folder, whose uri ends in /'}")
            need(not wanted or k in x, f"{at}.{k}: missing")
        paths = [f["path"] for f in x.get("files", [])]
        seen, within = set(), folders(paths)
        for j, p in enumerate(paths):
            need(plain(p), f"{at}.files[{j}].path: isn't a plain relative path")
            need(p not in seen, f"{at}.files[{j}].path: appears twice")
            need(p not in within, f"{at}.files[{j}].path: is also a folder, and no disk can hold both")
            need(not long_part(p) and size(name + p) <= MAX_NAME,
                 f"{at}.files[{j}].path: over {MAX_PART} bytes in one part, or {MAX_NAME} in all")
            seen.add(p)
        need(bucket in OPEN_BUCKETS | RESTRICTED_BUCKETS, f"{at}.uri: isn't in a data or results bucket")
        if bucket in RESTRICTED_BUCKETS:
            need(d["tier"] != "T1", f"{at}.uri: a T1 job may read the open tier only")
            need(d["approval"] == "human", "approval: must be human for a job that reads partner, restricted or sealed data")
        # Reading a dataset is a use, so a manifest with a record needs a data use too. And derived objects are found from the manifests, by
        # record (plan section 2d): a restricted input without one would break that chain.
        pair = ("rights_record", "data_use_entry")
        neither = all(x[k] is None for k in pair) and bucket in OWN_RESULTS - RESTRICTED_BUCKETS
        for k in pair:
            need(x[k] is not None or neither, f"{at}.{k}: missing; an input has both a rights record and a data use, or neither if it is an open result of ours")

    need(d["max_output_bytes"] >= d["max_log_bytes"], "max_output_bytes: below max_log_bytes, but the exported logs count towards it")
    out += limits.errors(d)
    need(job not in NOT_JOBS, f"labels.job_id: {job} is another folder's name")
    need(d["labels"]["tier"] == d["tier"].lower(), "labels.tier: differs from tier")
    need(d["labels"]["ledger_claim"] in {c.lower().replace(".", "_") for c in d["ledger_claims"]},
         "labels.ledger_claim: isn't one of ledger_claims in lower case with _ for the dot")
    need(d["outputs"]["prefix"] == f"results/{job}/", f"outputs.prefix: must be results/{job}/")
    files = d["outputs"]["files"]
    longest = len(f"results/{job}/tasks/{d['task_count'] - 1}/attempts//") + ATTEMPT_ID_LENGTH
    for i, p in enumerate(files):
        need(p.casefold().split("/")[0] != OWN, f"outputs.files[{i}]: {OWN}/ is for each attempt's own records")
        need(longest + size(p) <= MAX_NAME, f"outputs.files[{i}]: its object's name would be over {MAX_NAME} bytes")
    return list(dict.fromkeys(out + _paths([f"outputs.files[{i}]" for i in range(len(files))], files)))


# ---------------------------------------------------------------- partner data (A-101)


def _coded(d):
    """{position in inputs: entry} of the entries that name a registry code."""
    inputs = d.get("inputs") if isinstance(d, dict) else None
    return {i: x for i, x in enumerate(inputs if isinstance(inputs, list) else []) if isinstance(x, dict) and "registry_code" in x}


def check_submitted(d, project, approved=None):
    """Every reason to refuse a definition as it is in Git, for a job of this project. A partner's dataset counts as one input here, because
    only the private list says how many it has; merge() checks that."""
    if project not in (CI, STUDIES):
        return [f"project: {show(project)} runs no jobs"]
    coded, out = _coded(d), []
    if isinstance(d, dict) and isinstance(d.get("inputs"), list):
        only = {"type": "object", "properties": {"registry_code": {"type": "string", "pattern": CODE}}, "required": ["registry_code"],
                "additionalProperties": False}
        inputs, seen = list(d["inputs"]), []
        for i, x in enumerate(d["inputs"]):
            at = f"inputs[{i}]"
            if i in coded:
                wrong = field_errors(x, only, at)
                if project == CI:
                    wrong.append(f"{at}.registry_code: {CI} runs no job on partner data")
                if x["registry_code"] in seen:
                    wrong.append(f"{at}.registry_code: appears twice")
                seen.append(x["registry_code"])
                out += wrong
                inputs[i] = {"uri": f"gs://strathe-data-partner/{i}", "sha256": "0" * 64, "rights_record": "x", "data_use_entry": "x"}   # stands in
            elif isinstance(x, dict):
                uri, record = (str(x.get(k)) if isinstance(x.get(k), str) else "" for k in ("uri", "rights_record"))
                if any(uri.startswith(f"gs://{b}/") for b in NAMED_BY_CODE) or record.startswith("partner_"):    # without showing what it names
                    out.append(f"{at}: partner data; in Git its registry_code alone names it, and the private list has the rest")
        d = {**d, "inputs": inputs}
    return out + check_definition(d, approved)


def _list_schema():
    entry = copy.deepcopy(load_schema("job.schema.json")["properties"]["inputs"]["items"])
    entry["properties"]["registry_code"] = {"type": "string", "pattern": CODE}
    entry["properties"]["data_use_entry"] = {"type": "string"}
    del entry["properties"]["rights_record"]
    entry["required"] = ["registry_code", "uri", "data_use_entry"]
    return {"type": "object", "properties": {"job_id": {"type": "string"}, "inputs": {"type": "array", "items": entry, "minItems": 1}},
            "required": ["job_id", "inputs"], "additionalProperties": False}


def merge(d, private, project, approved=None):
    """(the merged definition, []), or (None, every reason to refuse). d: the definition as it is in Git. private: the job's private list as it
    was read, or None if there is none. The merged one is checked in full."""
    wrong = check_submitted(d, project, approved)
    coded = _coded(d)
    if not wrong and coded and private is None:
        wrong = ["the private list: there is none, but the definition names partner data"]
    if wrong:
        return None, wrong
    lists: dict[str, list] = {x["registry_code"]: [] for x in coded.values()}
    if private is not None:
        wrong = [f"the private list: {e}" for e in field_errors(private, _list_schema(), quiet=True)]
        if not wrong:
            named = {x["registry_code"] for x in private["inputs"]}
            if private["job_id"] != d["labels"]["job_id"]:
                wrong.append("the private list: it is another job's")
            if missing := sorted(set(lists) - named):
                wrong.append(f"the private list: doesn't name {', '.join(missing)}, but the definition does")
            if more := len(named - set(lists)):
                wrong.append(f"the private list: names {more} codes that the definition doesn't")
            wrong += [f"the private list: inputs[{i}].uri: isn't in a restricted bucket" for i, x in enumerate(private["inputs"])
                      if x["uri"][5:].split("/", 1)[0] not in RESTRICTED_BUCKETS]
        if wrong:
            return None, wrong
        for x in private["inputs"]:
            lists[x["registry_code"]].append({**{k: v for k, v in x.items() if k != "registry_code"}, "rights_record": x["registry_code"]})
    whole = copy.deepcopy({**d, "inputs": [y for i, x in enumerate(d["inputs"]) for y in (lists[x["registry_code"]] if i in coded else [x])]})
    wrong = [f"the merged definition: {e}" for e in check_definition(whole, approved)]
    return (None, wrong) if wrong else (whole, [])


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

    def span(where, start, end, apart=datetime.timedelta(0)):
        """Both times exist, and end isn't before start, but for how far the clocks may be apart if there were two."""
        times = {k: _time(v) for k, v in ((start[0], start[1]), (end[0], end[1])) if v is not None}
        bad = [k for k, t in times.items() if t is None]
        out.extend(f"{where}{k}: isn't a real time" for k in bad)
        if not bad and len(times) == 2 and times[start[0]] - times[end[0]] > apart:
            out.append(f"{where}{end[0]}: before {start[0]}")

    need(job_id in (None, m["job_id"]), f"job_id: this manifest is another job's, not {job_id}'s")
    need(m["job_id"] not in NOT_JOBS, f"job_id: {m['job_id']} is another folder's name")
    need(m["machine"]["series"] == m["machine"]["type"].split("-")[0], "machine.series: isn't the machine type's")
    span("", ("started_at", m["started_at"]), ("ended_at", m["ended_at"]))
    begin, end, deadline = _time(m["started_at"]), _time(m["ended_at"]), _time(m["cost"]["deadline"])
    need(deadline, "cost.deadline: isn't a real time")
    need(not (begin and deadline) or begin <= deadline, "cost.deadline: before started_at, and no attempt starts after it")
    need(decimal.Decimal(m["cost"]["w_wall_usd"]) <= decimal.Decimal(m["cost"]["w_usd"]), "cost.w_wall_usd: above w_usd, which it is a part of")

    for i, x in enumerate(m["inputs"]):
        need(x["rights_record"] is None or x["rights_record"] in m["data_rights_record_ids"],
             f"inputs[{i}].rights_record: isn't in data_rights_record_ids")
    need(m["data_use_entries"] or all(x["rights_record"] is None for x in m["inputs"]), "data_use_entries: reading a dataset is a use, so one is needed")

    # An own result without a record may pass on the records of its inputs, so then a record that no input names is right. One made from two
    # partners' data has the record of one, and passes on the other's too
    named = {x["rights_record"] for x in m["inputs"]}
    for i, x in enumerate(m["data_rights_record_ids"]):
        inherited = None in named or matches(CODE, x) and any(matches(CODE, y) for y in named if y)
        need(x in named or inherited, f"data_rights_record_ids[{i}]: no input has it")

    files = [(f"{k}[{i}].path", x["path"]) for k in ("outputs", "logs") for i, x in enumerate(m[k])]
    out += _paths(*zip(*files))
    contents: dict = {}
    for k in ("outputs", "logs"):
        for i, x in enumerate(m[k]):
            need(contents.setdefault(x["sha256"], (x["md5"], x["size_bytes"])) == (x["md5"], x["size_bytes"]),
                 f"{k}[{i}]: another file with this sha256 has another md5 or size_bytes")
    need(m["requests"]["class_a_ops"] >= len(m["outputs"]), "requests.class_a_ops: fewer than outputs, and each was created by a request")
    names = {x["path"] for x in m["outputs"]}
    need([t["index"] for t in m["tasks"]] == list(range(len(m["tasks"]))), "tasks: must list every index once, in order from 0")
    ids = set()
    for i, t in enumerate(m["tasks"]):
        for j, x in enumerate(t["attempts"]):
            at = f"tasks[{i}].attempts[{j}]."
            need(x["attempt_id"] not in ids, f"{at}attempt_id: appears twice")
            ids.add(x["attempt_id"])
            span(at, ("started_at", x["started_at"]), ("ended_at", x["ended_at"]), CLOCKS if x["ending"] == "batch" else datetime.timedelta(0))
            blank = [k for k in ("ended_at", "exit_code", "preempted") if x[k] is None]
            need(len(blank) == (3 if x["ending"] == "unknown" else 0), f"{at}ending: {x['ending']}, but {', '.join(blank) or 'nothing'} is null")
            need(x["ending"] != "attempt" or x["preempted"] is not True, f"{at}preempted: it wrote its own end.json")
            need(x["ending"] != "batch" or x["preempted"] == (x["exit_code"] == PREEMPTED), f"{at}preempted: Batch's exit code for that is {PREEMPTED}")
            need(x["attempt_id"][:16] == re.sub("[-:]", "", x["started_at"]), f"{at}attempt_id: its time isn't started_at")
            stop = x["ended_at"] and _time(x["ended_at"])
            need(not (stop and end) or stop - end <= CLOCKS, f"{at}ended_at: after the job's ended_at")
            need((x["outcome"], x["exit_code"]) != ("committed", DISAGREE), f"{at}exit_code: {DISAGREE} says that another attempt was committed")
        need(not t["differing"] or m["cancellation"] and len(t["attempts"]) > 1,
             f"tasks[{i}].differing: only a cancelled job's manifest may name a difference, between two attempts or more")
        committed = sum(x["outcome"] == "committed" for x in t["attempts"])
        need(committed <= 1, f"tasks[{i}].attempts: only one attempt can be the committed one")
        need(committed or m["cancellation"], f"tasks[{i}].attempts: none was committed, and the job wasn't cancelled")
        need(bool(committed) == (f"tasks/{t['index']}/COMPLETE.json" in names),
             f"outputs: tasks/{t['index']}/COMPLETE.json must be there if and only if the task has a committed attempt")
    starts = [x["started_at"] for t in m["tasks"] for x in t["attempts"]]
    need(not starts or m["started_at"] == min(starts), "started_at: isn't the start of the earliest attempt")
    out += _files_of_attempts(m)
    if m["cancellation"]:
        need(_time(m["cancellation"]["at"]), "cancellation.at: isn't a real time")
    if m["approval"]:
        at = _time(m["approval"]["at"])
        need(at, "approval.at: isn't a real time")
        need(not (at and begin) or at - begin <= CLOCKS, "approval.at: after the job started")
    need(m["approval"] or m["project"] != "strathe-studies", "approval: a strathe-studies job needs one")
    services = [x["service"] for x in m["cost"]["actual_usd"] or []]
    need(len(services) == len(set(services)), "cost.actual_usd: names a service twice")
    return out


def _files_of_attempts(m):
    """`outputs` holds the two fixed files, the files of the manifest's own attempts and nothing else, and none of them is missing."""
    paths = {x["path"] for x in m["outputs"]}
    out: list = [f"outputs: {x} isn't there" for x in FIXED if x not in paths]
    has: dict = {(str(t["index"]), x["attempt_id"]): set() for t in m["tasks"] for x in t["attempts"]}
    indices = {str(t["index"]) for t in m["tasks"]}                      # a cancelled task may have no attempt
    done = {(str(t["index"]), x["attempt_id"]) for t in m["tasks"] for x in t["attempts"] if x["outcome"] == "committed"}
    own_word = {(str(t["index"]), x["attempt_id"]) for t in m["tasks"] for x in t["attempts"] if x["ending"] == "attempt"}
    for i, x in enumerate(m["outputs"]):
        parts = x["path"].split("/", 4)
        if x["path"] in FIXED:
            continue
        if len(parts) == 3 and parts[0] == "tasks" and parts[2] == "COMPLETE.json" and parts[1] in indices:
            continue                                                     # whether it must be there is checked with the task
        key = (parts[1], parts[3]) if len(parts) == 5 and (parts[0], parts[2]) == ("tasks", "attempts") else None
        if key not in has:
            out.append(f"outputs[{i}].path: isn't a file of an attempt that tasks lists")
        elif key not in done and parts[4] not in RECORDS:
            out.append(f"outputs[{i}].path: a file of an attempt that wasn't committed isn't a result")
        else:
            has[key].add(parts[4])
    first = None
    for key, files in has.items():
        at = f"outputs: the attempt {key[1]} of task {key[0]}"
        if f"{OWN}/start.json" not in files:
            out.append(f"{at} has no {OWN}/start.json")
        if (f"{OWN}/end.json" in files) != (key in own_word):
            out.append(f"{at} must have an {OWN}/end.json if and only if its ending is its own word")
        if key in done:
            results = files - RECORDS
            first = results if first is None else first
            if not results:
                out.append(f"{at} was committed, but none of its files is there")
            elif results != first:
                out.append(f"{at} doesn't have the same files as the other committed ones")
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
                d = read_definition(path.read_text(encoding="utf-8"))
                errors = check_submitted(d, CI if isinstance(d, dict) and d.get("tier") == "T1" else STUDIES)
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
