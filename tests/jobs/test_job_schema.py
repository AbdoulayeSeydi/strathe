"""The job definition and the job manifest (plan section 2c, T0-11A). All values here are made up; no job is described."""
import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module                      # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


v = _load("job_validate", "jobs/schema/validate.py")
JOB_SCHEMA, MANIFEST_SCHEMA = v.load_schema("job.schema.json"), v.load_schema("manifest.schema.json")
GIB, DAY = 2**30, 86400
A, B, C = "a" * 64, "b" * 64, "c" * 64
APPROVED = {"machines": {"n9-standard-4": {"vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platforms": ["Test Lake"]}}, "max_disk_bytes": 100 * GIB}
UUID = "01234567-89ab-4cde-8f01-23456789abc"


def definition():
    return {
        "name": "coverage_pilot", "purpose": "Measure the pilot's cost", "ledger_claims": ["P-2.12", "P-4.6"], "tier": "T2",
        "image": f"us-central1-docker.pkg.dev/strathe-ci/strathe/strathe@sha256:{A}", "git_sha": "1" * 40,
        "command": "python", "args": ["-m", "study"],
        "machine": {"type": "n9-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "Test Lake"},
        "threads": {"OMP_NUM_THREADS": 1, "OPENBLAS_NUM_THREADS": 1, "OPENBLAS_CORETYPE": "Haswell"},
        "region": "us-central1", "provisioning": "SPOT", "task_count": 10, "parallelism": 4, "timeout_per_task": 1200,
        "max_retry_count": 3, "retry_exit_codes": [50001, 50003],
        "checkpoint": {"interval": 300, "uri_prefix": "gs://strathe-checkpoints/checkpoints/pilot-1/", "fingerprint_fields": ["inputs"]},
        "inputs": [{"uri": "gs://strathe-data-open/ntnu/run1.csv", "sha256": B, "rights_record": "ntnu_ariel", "data_use_entry": "use-1"}],
        "seeds": {"job_seed": 7, "task_seed_rule": "philox-6c"},
        "outputs": {"prefix": "results/pilot-1/", "files": ["summary.json", "tables/cost.csv"]},
        "resource_gate": {"runtime_per_task": 640, "memory_bytes": 8 * GIB, "failure_rate": 0.02, "agent_log_bytes": 2**14,
                          "output_bytes": 2**20, "checkpoint_bytes": 2**20},
        "max_estimated_cost_usd": "2.50", "max_cost_usd_hard": "9.00", "max_wall_clock": 5400, "boot_allowance": 110, "vm_overhead": "0.10",
        "tasks_per_vm": 1,
        "disks": [{"kind": "boot", "type": "pd-balanced", "size_bytes": 50 * GIB}, {"kind": "new", "type": "pd-ssd", "size_bytes": 100 * GIB}],
        "resources": ["cpu_vm", "boot_disk", "new_disk"],
        "max_output_bytes": GIB, "max_checkpoint_bytes": GIB, "max_objects": 600, "max_class_a_ops": 1000, "max_class_b_ops": 10000,
        "max_log_bytes": 2**26, "network": {"external_ip": False, "private_google_access": True, "region_only": True},
        "approval": "none", "labels": {"job_id": "pilot-1", "tier": "t2", "ledger_claim": "p-2_12"}}


def attempt(n, outcome="committed", code=0):
    return {"attempt_id": attempt_id(n), "started_at": "2026-12-26T12:00:00Z", "ended_at": "2026-12-26T12:10:00Z",
            "exit_code": code, "preempted": code == 50001, "outcome": outcome, "ending": "batch" if code == 50001 else "attempt"}


def file(path, sha, **more):
    return {"path": path, "sha256": sha, "md5": sha[:32], "size_bytes": 10, **more}


def attempt_id(n):
    return f"20261226T120000Z-{UUID}{n}"


def manifest():
    paths = [f"tasks/{i}/attempts/{attempt_id(n)}/_attempt/{x}.json" for i, n, both in ((0, 0, 0), (0, 1, 1), (1, 2, 1)) for x in ("start", "end")[:1 + both]]
    paths += ["definition.json", "facts.json"]
    return {
        "job_id": "pilot-1", "project": "strathe-studies", "git_sha": "1" * 40,
        "image": f"us-central1-docker.pkg.dev/strathe-ci/strathe/strathe@sha256:{A}", "job_definition_sha256": A, "uv_lock_sha256": B,
        "data_rights_record_ids": ["ntnu_ariel"], "data_use_entries": ["use-1"],
        "inputs": [{"sha256": B, "rights_record": "ntnu_ariel"}, {"sha256": C, "rights_record": None}],
        "machine": {"type": "n9-standard-4", "series": "n9", "cpu_models": ["Test CPU @ 2 GHz"], "region": "us-central1", "provisioning": "SPOT",
                    "threads": {"OMP_NUM_THREADS": 1, "OPENBLAS_NUM_THREADS": 1, "OPENBLAS_CORETYPE": "Haswell", "MKL_CBWR": "COMPATIBLE"}},
        "seeds": {"job_seed": 7, "task_seed_rule": "philox-6c"},
        "started_at": "2026-12-26T12:00:00Z", "ended_at": "2026-12-26T12:30:00Z",
        "tasks": [{"index": 0, "seed": 11, "attempts": [attempt(0, "orphaned", 50001), attempt(1)], "differing": []}, {"index": 1, "seed": 12, "attempts": [attempt(2)], "differing": []}],
        "cancellation": None, "approval": {"account": "owner", "at": "2026-12-26T11:00:00Z", "build_id": "b-1"},
        "outputs": [file("tasks/0/COMPLETE.json", "d" * 64, **{"class": "B"}), file("tasks/1/COMPLETE.json", "e" * 64, **{"class": "B"}),
                    file(f"tasks/0/attempts/{attempt_id(1)}/summary.json", C, **{"class": "C"}), file(f"tasks/1/attempts/{attempt_id(2)}/summary.json", "9" * 64, **{"class": "C"}),
                    *(file(x, f"{i}" * 64, **{"class": "B"}) for i, x in enumerate(paths))],
        "logs": [file("logs/batch.jsonl", "f" * 64)],
        "requests": {"class_a_ops": 12, "class_b_ops": 3},
        "cost": {"e_usd": "2.10", "w_usd": "8.70", "w_wall_usd": "8.00", "deadline": "2026-12-26T13:14:00Z", "accrued_usd": "1.02",
                 "actual_usd": [{"service": "Compute Engine", "usd": "0.98"}, {"service": "Cloud Storage", "usd": "0.01"}]}}


def check(d):
    return v.check_definition(d, APPROVED)


def change(doc, path, value):
    """A copy of doc with the field at 'a.0.b' set to value, or removed if value is KeyError."""
    doc = copy.deepcopy(doc)
    *way, last = [int(k) if k.isdigit() else k for k in path.split(".")]
    here = doc
    for k in way:
        here = here[k]
    if value is KeyError:
        del here[last]
    else:
        here[last] = value
    return doc


def named(path):
    """'a.0.b' as the refusals write it: a[0].b"""
    return re.sub(r"\.(\d+)", r"[\1]", path)


def fields(schema, doc, path=""):
    """(path, its schema, whether it is required) for every field of doc, all the way down. A list is followed through its first entry."""
    if isinstance(doc, dict):
        for k, x in doc.items():
            yield f"{path}{k}", schema["properties"][k], k in schema["required"]
            yield from fields(schema["properties"][k], x, f"{path}{k}.")
    elif isinstance(doc, list) and doc:
        yield from fields(schema["items"], doc[0], f"{path}0.")


def cancelled():
    m = change(manifest(), "cancellation", {"at": "2026-12-26T12:20:00Z", "reason": "deadline", "uid": "uid-1"})
    return change(change(m, "tasks.1.attempts", []), "outputs", [x for x in m["outputs"] if not x["path"].startswith("tasks/1/")])


FOLDER = {"uri": "gs://strathe-data-open/dives/", "files": [{"path": "s1.csv", "sha256": A}, {"path": "s1.CSV", "sha256": B}, {"path": "more/s1.csv", "sha256": A}],
          "rights_record": "ntnu_ariel", "data_use_entry": "use-2"}


def folder_definition():
    return change(definition(), "inputs", [copy.deepcopy(FOLDER)])


DOCS = {"definition": (JOB_SCHEMA, definition, check), "manifest": (MANIFEST_SCHEMA, manifest, v.check_manifest),
        "cancelled": (MANIFEST_SCHEMA, cancelled, v.check_manifest), "folder": (JOB_SCHEMA, folder_definition, check)}
FIELDS = [(kind, *f) for kind, (schema, make, _) in DOCS.items() for f in fields(schema, make())
          if f[0].startswith({"cancelled": "cancellation", "folder": "inputs.0.files"}.get(kind, ""))]
IDS = [f"{f[0]}-{f[1]}" for f in FIELDS]


# ---------------------------------------------------------------- the two examples, and the plan


def test_the_examples_are_accepted():
    assert check(definition()) == [] and v.check_manifest(manifest(), "pilot-1") == []


def test_the_fields_are_exactly_those_of_the_plans_table():
    plan = (ROOT / "REMEDIATION_PLAN.md").read_text(encoding="utf-8")
    table = plan.split("**Job definition (`jobs/*.yaml`): required fields.**\n")[1].split("\n\n")[0].splitlines()[2:]
    names = [n for row in table for n in re.findall(r"`(\w+)`", row.split("|")[1])]
    assert len(table) == 30 and len(names) == len(set(names)) == 39
    assert set(names) == set(JOB_SCHEMA["properties"]) == set(JOB_SCHEMA["required"])


def test_the_region_is_the_one_the_projects_are_set_up_in():
    region = json.loads((ROOT / "infra/projects/config.json").read_text(encoding="utf-8"))["compute_region"]
    assert JOB_SCHEMA["properties"]["region"]["enum"] == MANIFEST_SCHEMA["properties"]["machine"]["properties"]["region"]["enum"] == [region]


def test_the_buckets_are_the_projects_buckets():
    projects = json.loads((ROOT / "infra/projects/config.json").read_text(encoding="utf-8"))["projects"]
    assert set(projects["strathe-ci"]["buckets"]) == v.OPEN_BUCKETS | {"strathe-checkpoints-ci"}
    assert set(projects["strathe-studies"]["buckets"]) == v.RESTRICTED_BUCKETS | {"strathe-checkpoints"}


OWNERS_LIST = {("n2-standard-4", 4, 16, "Intel Ice Lake"), ("n2-standard-8", 8, 32, "Intel Ice Lake"), ("n2d-standard-4", 4, 16, "AMD Milan")}


def on(kind, vcpu, gib, platform, disk=10 * GIB):
    """The example on this machine, with a new disk of this size, checked against the real approved.json."""
    d = definition()
    d["machine"] = {"type": kind, "vcpu": vcpu, "memory_bytes": gib * GIB, "min_cpu_platform": platform}
    d["disks"][1]["size_bytes"] = disk
    return [e.split(":")[0] for e in v.check_definition(d)]


def test_only_what_the_owner_approved_is_accepted():
    """The owner's decision of 26 Dec 2026 (AGENT_LOGS/review.md, owner inbox 16, point 3)."""
    approved = v.load_approved()
    assert {(k, m["vcpu"], m["memory_bytes"] / GIB, p) for k, m in approved["machines"].items() for p in m["min_cpu_platforms"]} == OWNERS_LIST
    assert approved["max_disk_bytes"] == 100 * GIB
    for machine in OWNERS_LIST:
        assert on(*machine) == on(*machine, disk=100 * GIB) == []
        assert on(*machine, disk=101 * GIB) == ["disks[1].size_bytes"]
        assert on(*machine[:3], "Intel Cascade Lake") == ["machine.min_cpu_platform"]
    assert on("n2d-standard-4", 4, 16, "Intel Ice Lake") == on("n2-standard-4", 4, 16, "AMD Milan") == ["machine.min_cpu_platform"]
    assert on("n2-standard-8", 4, 16, "Intel Ice Lake") == ["machine.vcpu", "machine.memory_bytes"]
    for other in ("n2-standard-16", "n2d-standard-8", "e2-standard-4", "a2-highgpu-1g", "N2-standard-4"):
        assert on(other, 4, 16, "Intel Ice Lake") == ["machine.type"]


def private_inputs(text):
    """Every address in a private bucket, anywhere in a YAML file that isn't a comment. A file that can't be read as YAML is searched as it is."""
    try:
        docs = list(yaml.load_all(text, Loader=yaml.BaseLoader))
    except yaml.YAMLError:
        docs = [text]
    found, todo = [], docs
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            todo += [*x.keys(), *x.values()]
        elif isinstance(x, (list, tuple)):
            todo += x
        elif isinstance(x, str) and any(b in x.casefold() for b in PRIVATE):
            found.append(x)
    return found


PRIVATE = ("strathe-data-partner", "strathe-results-restricted", "strathe-sealed")


def test_no_job_definition_in_git_names_a_private_input():
    """The repository is public, and a definition holds each input's address and SHA-256 (A-082, A-093)."""
    assert set(PRIVATE) == v.RESTRICTED_BUCKETS
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", "jobs"], capture_output=True, check=True).stdout.decode("utf-8")
    files = [f for f in out.split("\0") if f.casefold().endswith((".yaml", ".yml"))]
    assert {f: found for f in files if (found := private_inputs((ROOT / f).read_text(encoding="utf-8")))} == {}


@pytest.mark.parametrize("bucket", PRIVATE)
def test_a_made_up_definition_with_a_private_input_is_found(bucket):
    one = f"gs://{bucket}/x/s1.csv"
    d = yaml.safe_dump(edited(inputs=[{**INPUT, "uri": one}]))
    assert private_inputs(d) == [one] and private_inputs(yaml.safe_dump(definition())) == []
    assert private_inputs("a: 1\n---\n" + d) == [one]                                # a second document
    assert private_inputs(f"inputs: [{{uri: gs://{bucket.upper()}/x}}]") and private_inputs(f"{one}: 1") and private_inputs(f"uri: [{one}")
    assert private_inputs(f'uri: "gs://{bucket[:-1]}\\x{ord(bucket[-1]):x}/x"')       # one letter escaped
    assert private_inputs(f"# never gs://{bucket}/\na: 1") == []


BUCKET = re.compile("|".join(PRIVATE).encode(), re.I)
SHA256 = re.compile(rb"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", re.I)
NEAR = 3        # lines, in the agents' logs only: they name the buckets and quote public hashes (of the plan, of images) far apart


def bucket_with_hash(name, data):
    """Whether this file names a private bucket and also holds a SHA-256, in either case: a list of private files would."""
    if not re.fullmatch(r"AGENT_LOGS/[^/]+\.md", name):
        return bool(BUCKET.search(data) and SHA256.search(data))
    lines = data.splitlines()
    buckets, hashes = ([i for i, x in enumerate(lines) if rx.search(x)] for rx in (BUCKET, SHA256))
    return any(abs(i - j) <= NEAR for i in buckets for j in hashes)


def test_no_file_in_git_holds_a_private_bucket_with_a_hash():
    """The owner's rule for the whole repository (AGENT_LOGS/review.md, owner inbox 17, point 3). tests/ runs on every pull request, also
    when the calibration suite is skipped. It can't see a hash that is cut, or written another way than as 64 hex digits."""
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout.decode("utf-8")
    files = [f for f in out.split("\0") if f and (ROOT / f).is_file()]
    assert len(files) > 100 and "AGENT_LOGS/platform.md" in files
    assert [f for f in files if bucket_with_hash(f, (ROOT / f).read_bytes())] == []


@pytest.mark.parametrize("bucket", PRIVATE)
@pytest.mark.parametrize("digits", ["0123456789abcdef" * 4, "0123456789ABCDEF" * 4])
def test_a_made_up_list_of_private_files_is_found(bucket, digits):
    def text(gap):
        return f"gs://{bucket}/x\n".encode() + b"-\n" * (gap - 1) + digits.encode() + b"\n"
    for name in ("a.txt", "jobs/x.yaml", "AGENT_LOGS/x.csv", "AGENT_LOGS/sub/x.md", "x/AGENT_LOGS/x.md", "AGENT_TASKS.yaml"):
        assert bucket_with_hash(name, text(1)) and bucket_with_hash(name, text(500)), name
    log = "AGENT_LOGS/x.md"
    assert bucket_with_hash(log, text(1)) and bucket_with_hash(log, text(3)) and not bucket_with_hash(log, text(4))
    assert bucket_with_hash(log, f"{digits}\r\n-\r\n-\r\n{bucket.upper()}".encode()) and bucket_with_hash(log, f"{bucket} {digits}".encode())
    assert not bucket_with_hash(log, f"{digits}\n-\n-\n-\n{bucket}".encode())
    assert not bucket_with_hash("a.txt", f"{bucket} {digits[1:]}".encode()) and not bucket_with_hash("a.txt", f"{bucket} {digits}0".encode())
    assert not bucket_with_hash("a.txt", bucket.encode()) and not bucket_with_hash("a.txt", digits.encode())


@pytest.mark.skipif(not (ROOT / "services/coordinator/cost.py").exists(), reason="T0-11B's cost.py and prices.yaml aren't on this branch yet")
def test_every_approved_machine_and_disk_type_has_a_price_for_the_same_size():
    table = yaml.safe_load((ROOT / "jobs/prices.yaml").read_text(encoding="utf-8"))
    for kind, m in v.load_approved()["machines"].items():
        priced = table["machines"][kind]
        assert (priced["vcpu"], priced["memory_gib"] * GIB) == (m["vcpu"], m["memory_bytes"]), kind
    types = JOB_SCHEMA["properties"]["disks"]["items"]["properties"]["type"]["enum"]
    assert {f"disk_{t}" for t in types} == {name for name in table["prices"] if name.startswith("disk_")}
    assert table["region"] == JOB_SCHEMA["properties"]["region"]["enum"][0]


# ---------------------------------------------------------------- every field, one at a time


@pytest.mark.parametrize("kind,path,schema,required", FIELDS, ids=IDS)
def test_each_field_is_needed_and_has_its_type(kind, path, schema, required):
    _, make, run = DOCS[kind]
    missing = run(change(make(), path, KeyError))
    required = required or path in ("inputs.0.sha256", "inputs.0.files")        # one of the two, by the kind of input
    assert (missing == [f"{named(path)}: missing"]) if required else (missing == [])
    kinds = [schema["type"]] if isinstance(schema["type"], str) else schema["type"]
    for name, value in {"object": {}, "array": [], "string": "x", "boolean": True, "integer": 3, "number": 0.5, "null": None}.items():
        if name not in kinds and not (name == "integer" and "number" in kinds):
            errors = run(change(make(), path, value))
            assert len(errors) == 1 and errors[0].startswith(f"{named(path)}: "), (name, errors)
    if "string" in kinds:
        assert run(change(make(), path, " ")) == [f"{named(path)}: blank"]


@pytest.mark.parametrize("kind", DOCS)
def test_unknown_fields_are_refused_in_every_object(kind):
    schema, make, run = DOCS[kind]
    places = [""] + [f"{p}." for _, p, s, _ in (f for f in FIELDS if f[0] == kind) if "object" in s["type"] and (kind, p) != ("manifest", "cancellation")]
    places += [f"{p}.0." for _, p, s, _ in (f for f in FIELDS if f[0] == kind) if "array" in s["type"] and s["items"]["type"] == "object"]
    assert len(places) == {"definition": 11, "manifest": 13, "cancelled": 2, "folder": 2}[kind]          # every object of the two schemas
    for place in places:
        quiet = place.startswith("inputs.")                                   # there no reason repeats what was written (test_partner.py)
        assert run(change(make(), f"{place}extra", 1)) == [f"{named(place[:-1])}: has a field that isn't known here" if quiet else
                                                           f"{named(place + 'extra')}: not a known field"]


def test_raw_batch_json_is_refused():
    batch = {"taskGroups": [{"taskSpec": {}}], "allocationPolicy": {"instances": []}, "logsPolicy": {"destination": "CLOUD_LOGGING"}}
    for name in batch:
        assert check({**definition(), name: batch[name]}) == [f"{name}: not a known field"]
    errors = check(batch)
    assert {f"{k}: not a known field" for k in batch} <= set(errors) and "image: missing" in errors


@pytest.mark.parametrize("value", [None, [], "job", 3])
def test_something_else_than_an_object_is_refused(value):
    assert len(check(value)) == len(v.check_manifest(value)) == 1 and check(value)[0].startswith("the document: ")


# What each constrained field allows, written out by hand: whole numbers that may be 0, text that may be anything but blank,
# and lists that may repeat themselves. Every other number must be at least 1, all other text follows a pattern or a list of choices.
MAY_BE_ZERO = {"output_bytes", "checkpoint_bytes", "max_retry_count", "boot_allowance", "max_checkpoint_bytes", "max_class_b_ops", "job_seed", "size_bytes of a file", "index", "seed",
               "class_a_ops", "class_b_ops"}
FREE_TEXT = {"purpose", "args", "min_cpu_platform", "OPENBLAS_CORETYPE", "uri_prefix", "fingerprint_fields", "data_use_entry", "prefix",
             "files", "data_use_entries", "cpu_models", "reason", "account", "build_id", "path", "service", "uid", "differing"}
MAY_REPEAT = {"args", "files", "inputs", "disks", "outputs", "logs", "tasks", "attempts", "actual_usd"}


def _name(path):
    names = [p for p in path.split(".") if not p.isdigit()]
    return "size_bytes of a file" if names[-1] == "size_bytes" and names[0] in ("outputs", "logs") else names[-1]


def _kind(schema):
    return next(k for k in ([schema["type"]] if isinstance(schema["type"], str) else schema["type"]) if k != "null")


@pytest.mark.parametrize("kind,path,schema,required", FIELDS, ids=IDS)
def test_each_field_refuses_values_it_doesnt_allow(kind, path, schema, required):
    _, make, run = DOCS[kind]
    name, of = _name(path), _kind(schema)
    shown = "this value doesn't match" if path.startswith("inputs.") else "?!"

    def refused(at, value, why):
        errors = run(change(make(), at, value))
        assert len(errors) == 1 and errors[0].startswith(f"{named(at)}: ") and why in errors[0], (at, value, errors)

    if of == "integer" and name not in ("exit_code", "tasks_per_vm"):
        refused(path, -1, "is outside")
        if name not in MAY_BE_ZERO:
            refused(path, 0, "is outside")
    elif of == "number":
        refused(path, -0.5, "is outside")
    elif of == "string" and name not in FREE_TEXT:
        refused(path, "?!", shown)
    elif of == "array":
        items = schema["items"]
        first = make()
        for k in path.split("."):
            first = first[int(k) if k.isdigit() else k]
        if _kind(items) == "string" and name not in FREE_TEXT:
            refused(f"{path}.0", "?!", "?!")
        if name not in MAY_REPEAT:
            refused(path, [*first, first[0]] if first else ["x", "x"], "names the same thing twice")


# ---------------------------------------------------------------- the definition's rules. (field, its new value, the refusal's field)

NEW = {"kind": "new", "type": "pd-ssd", "size_bytes": 10 * GIB}
BOOT = {**NEW, "kind": "boot", "size_bytes": 30 * GIB}
INPUT = definition()["inputs"][0]
IMAGE = "us-central1-docker.pkg.dev/strathe-ci/strathe/strathe"

REFUSED = [
    ("ledger_claims", [], "ledger_claims"), ("ledger_claims", ["P-2.12", "P-2.12"], "ledger_claims"), ("ledger_claims.0", "p 2", "ledger_claims[0]"),
    ("tier", "T4", "tier"), ("git_sha", "1" * 39, "git_sha"), ("git_sha", "1" * 40 + "\n", "git_sha"), ("git_sha", "main", "git_sha"),
    ("image", f"{IMAGE}:latest", "image"), ("image", f"{IMAGE}:v1@sha256:{A}", "image"), ("image", IMAGE, "image"), ("image", f"docker.io/x/y/z@sha256:{A}", "image"),
    # The physics-engineer's findings of 30 Dec 2026 (8a6d605): Docker refuses such names, and nobody knows how Batch passes such text on
    *(("image", f"us-central1-docker.pkg.dev/strathe-ci/strathe/{x}@sha256:{A}", "image") for x in ("../../other/repo/img", "a//b", "-x", "a/", "a/-b", "x-", "a..b", "a._b", "a___b", ".a", "a/.", "")),
    *(("command", x, "command") for x in ("python --privileged", "-c", "--privileged", "python\n", "python\n-c", "", " python", "a;b", "$(a)", "pyth\u00f6n", "a\tb", "a=b")),
    *(("threads.MKL_CBWR", x, "threads.MKL_CBWR") for x in ("COMPATIBLE\nSTRATHE_DEADLINE=2099-01-01T00:00:00Z", "COMPATIBLE\n", "", "avx2", "AVX2,", "AVX2,STRICT,STRICT", "A B", "A=B")),
    ("machine.type", "a2-highgpu-1g", "machine.type"), ("machine.type", "n9-standard-8", "machine.type"), ("machine.type", "n9-custom-4-16384", "machine.type"),
    ("machine.vcpu", 8, "machine.vcpu"), ("machine.memory_bytes", 32 * GIB, "machine.memory_bytes"), ("machine.min_cpu_platform", "Other Lake", "machine.min_cpu_platform"),
    ("threads.OMP_NUM_THREADS", 0, "threads.OMP_NUM_THREADS"),
    ("region", "europe-west1", "region"), ("provisioning", "PREEMPTIBLE", "provisioning"),
    ("task_count", 0, "task_count"), ("task_count", 100001, "task_count"), ("parallelism", 0, "parallelism"), ("parallelism", 4001, "parallelism"),
    ("parallelism", 11, "parallelism"), ("timeout_per_task", 639, "timeout_per_task"), ("timeout_per_task", 5401, "timeout_per_task"),
    ("max_wall_clock", 5399, "max_wall_clock"), ("max_wall_clock", 14 * DAY + 1, "max_wall_clock"), ("boot_allowance", 111, "max_wall_clock"),
    ("boot_allowance", -1, "boot_allowance"), ("vm_overhead", "-0.1", "vm_overhead"), ("vm_overhead", "10%", "vm_overhead"), ("vm_overhead", 0.1, "vm_overhead"),
    ("resource_gate.failure_rate", float("nan"), "resource_gate.failure_rate"), ("resource_gate.failure_rate", float("inf"), "resource_gate.failure_rate"),
    ("max_retry_count", 11, "max_retry_count"), ("max_retry_count", -1, "max_retry_count"), ("max_retry_count", 0, "retry_exit_codes"),
    ("retry_exit_codes", [50001, 1], "retry_exit_codes[1]"), ("retry_exit_codes", [50001, 0], "retry_exit_codes[1]"),
    ("retry_exit_codes", [50001, 50004], "retry_exit_codes[1]"), ("retry_exit_codes", [50001, 50005], "retry_exit_codes[1]"),
    ("retry_exit_codes", [50001, 50001], "retry_exit_codes"), ("retry_exit_codes", [50003], "provisioning"),
    ("checkpoint.interval", 0, "checkpoint.interval"), ("checkpoint.uri_prefix", "gs://strathe-checkpoints/checkpoints/pilot-10/", "checkpoint.uri_prefix"),
    ("checkpoint.uri_prefix", "gs://strathe-checkpoints/checkpoints/pilot-1", "checkpoint.uri_prefix"), ("checkpoint.fingerprint_fields", [], "checkpoint.fingerprint_fields"),
    ("max_checkpoint_bytes", 0, "max_checkpoint_bytes"),
    ("inputs", [{**INPUT, "uri": f"gs://strathe-data-open/f{i}"} for i in range(8)], "inputs"), ("inputs", [INPUT, INPUT], "inputs[1].uri"),
    ("inputs.0.uri", "strathe-data-open/x", "inputs[0].uri"), ("inputs.0.uri", "gs://strathe-data-open/", "inputs[0].uri"), ("inputs.0.uri", "gs://strathe-data-open/folder/", "inputs[0].files"), ("inputs.0.uri", "gs://strathe-data-open/folder/", "inputs[0].sha256"),
    ("inputs.0.uri", "gs://strathe-data-open/a//", "inputs[0].uri"), ("inputs.0.uri", "gs://strathe-data-open/../", "inputs[0].uri"), ("inputs.0.files", FOLDER["files"], "inputs[0].files"),
    ("inputs.0.uri", "gs://strathe-data-open/*", "inputs[0].uri"), ("inputs.0.uri", "gs://strathe-data-open/a/../b", "inputs[0].uri"), ("inputs.0.uri", "gs://strathe-data-open/a//b", "inputs[0].uri"),
    ("inputs.0.uri", "gs://strathe-data-open/x#12", "inputs[0].uri"), ("inputs.0.uri", "gs://somewhere-else/x", "inputs[0].uri"), ("inputs.0.uri", "gs://strathe-checkpoints/x", "inputs[0].uri"),
    ("inputs.0.uri", "gs://strathe-data-partner/x", "approval"), ("inputs.0.uri", "gs://strathe-sealed/x", "approval"), ("inputs.0.uri", "gs://strathe-results-restricted/x", "approval"),
    ("inputs.0.sha256", "B" * 64, "inputs[0].sha256"), ("inputs.0.rights_record", None, "inputs[0].rights_record"), ("inputs.0.data_use_entry", None, "inputs[0].data_use_entry"),
    ("seeds.job_seed", -1, "seeds.job_seed"), ("seeds.task_seed_rule", "attempt", "seeds.task_seed_rule"),
    ("outputs.prefix", "results/pilot-2/", "outputs.prefix"), ("outputs.prefix", "results/<job_id>/", "outputs.prefix"), ("outputs.files", [], "outputs.files"),
    ("outputs.files", ["a", "../b"], "outputs.files[1]"), ("outputs.files", ["/a"], "outputs.files[0]"), ("outputs.files", ["a\\b"], "outputs.files[0]"), ("outputs.files", ["a:b"], "outputs.files[0]"),
    ("outputs.files", ["a\x07"], "outputs.files[0]"), ("outputs.files", ["manifest.json"], "outputs.files[0]"), ("outputs.files", ["a", "A"], "outputs.files[1]"),
    ("resource_gate.memory_bytes", 16 * GIB + 1, "resource_gate.memory_bytes"), ("resource_gate.failure_rate", 1.01, "resource_gate.failure_rate"), ("resource_gate.runtime_per_task", 641, "max_wall_clock"),
    ("max_estimated_cost_usd", "2.5", "max_estimated_cost_usd"), ("max_estimated_cost_usd", "-2.50", "max_estimated_cost_usd"), ("max_cost_usd_hard", "$9.00", "max_cost_usd_hard"), ("max_cost_usd_hard", 9.0, "max_cost_usd_hard"),
    ("tasks_per_vm", 2, "tasks_per_vm"), ("tasks_per_vm", 0, "tasks_per_vm"),
    ("disks", [NEW], "disks"), ("disks", [BOOT, BOOT], "disks"), ("disks", [BOOT, NEW, NEW], "disks"), ("disks", [NEW, NEW], "disks"),
    ("disks.1.kind", "existing", "disks[1].kind"), ("disks.1.type", "local-ssd", "disks[1].type"), ("disks.1.type", "pd-extreme", "disks[1].type"),
    ("disks.1.size_bytes", 101 * GIB, "disks[1].size_bytes"), ("disks.0.size_bytes", 101 * GIB, "disks[0].size_bytes"), ("disks.1.size_bytes", 20 * GIB + 1, "disks[1].size_bytes"),
    ("resources", ["cpu_vm", "boot_disk"], "resources"), ("resources", ["boot_disk", "new_disk"], "resources"), ("resources", ["cpu_vm", "boot_disk", "gpu"], "resources[2]"),
    *[("resources", ["cpu_vm", "boot_disk", "new_disk", x], "resources[3]") for x in ("tpu", "local_ssd", "nfs", "bucket_mount", "external_ip", "reservation", "instance_template")],
    ("max_output_bytes", 0, "max_output_bytes"), ("max_output_bytes", 2**26 - 1, "max_output_bytes"), ("max_checkpoint_bytes", -1, "max_checkpoint_bytes"), ("max_objects", 0, "max_objects"), ("max_class_a_ops", 0, "max_class_a_ops"),
    ("max_class_b_ops", -1, "max_class_b_ops"), ("max_log_bytes", 0, "max_log_bytes"),
    ("network.external_ip", True, "network.external_ip"), ("network.private_google_access", False, "network.private_google_access"), ("network.region_only", False, "network.region_only"),
    ("approval", "agent", "approval"), ("labels.job_id", "Pilot-1", "labels.job_id"), ("labels.job_id", "x" * 64, "labels.job_id"), ("labels.job_id", "other", "outputs.prefix"),
    ("labels.tier", "t1", "labels.tier"), ("labels.ledger_claim", "p-9_9", "labels.ledger_claim"),
]


@pytest.mark.parametrize("path,value,where", REFUSED, ids=[f"{i}-{p}" for i, (p, _, _) in enumerate(REFUSED)])
def test_the_definition_is_refused_and_the_field_named(path, value, where):
    assert where in {e.split(": ")[0] for e in check(change(definition(), path, value))}


def edited(**changes):
    d = definition()
    for path, value in changes.items():
        d = change(d, path.replace("__", "."), value)
    return d


T1 = {"tier": "T1", "labels__tier": "t1", "checkpoint__uri_prefix": "gs://strathe-checkpoints-ci/checkpoints/pilot-1/"}    # A-103 b
NO_CHECKPOINT = {"checkpoint": None, "max_checkpoint_bytes": 0, "resource_gate__checkpoint_bytes": 0}


@pytest.mark.parametrize("changes", [
    {"provisioning": "STANDARD", **NO_CHECKPOINT}, {"provisioning": "STANDARD", "max_retry_count": 0, "retry_exit_codes": []},
    {"retry_exit_codes": [50001, 50002, 50003, 50006], "max_retry_count": 10, "max_class_a_ops": 1500, "max_objects": 1000}, {"max_wall_clock": 14 * DAY}, {"timeout_per_task": 640}, {"timeout_per_task": 5400},
    {"parallelism": 10}, {"vm_overhead": "0"}, {"resource_gate__failure_rate": 1}, {"resource_gate__memory_bytes": 16 * GIB}, {"inputs": []},
    {"inputs": [{**INPUT, "uri": f"gs://strathe-data-open/f{i}"} for i in range(7)]},
    {"inputs__0": {"uri": "gs://strathe-results/results/old/summary.json", "sha256": A, "rights_record": None, "data_use_entry": None}},
    {"inputs__0__uri": "gs://strathe-data-partner/x", "approval": "human"}, {"disks": [BOOT], "resources": ["boot_disk", "cpu_vm"]},
    T1, {"labels__ledger_claim": "p-4_6"}, {"threads__MKL_CBWR": "COMPATIBLE"}, {"threads__MKL_CBWR": "AVX2,STRICT"}, {"args": []},
    {"command": "/opt/venv/bin/python3.14"}, {"command": "sh"}, *({"image": f"us-central1-docker.pkg.dev/strathe-ci/strathe/{x}@sha256:{A}"} for x in ("a", "a/b/c", "a-b", "a--b", "a.b_c__d", "0/1")),
    {"args": ["-c", "one\nline"]},
], ids=str)
def test_what_the_plan_allows_is_accepted(changes):
    assert check(edited(**changes)) == []


def test_a_folder_may_hold_any_number_of_files():
    files = [{"path": f"session{i:02}.csv", "sha256": A} for i in range(29)]
    seven = [{**FOLDER, "uri": f"gs://strathe-data-open/f{i}/", "files": files} for i in range(7)]
    assert check(folder_definition()) == check(edited(inputs=seven)) == []
    assert [e.split(": ")[0] for e in check(edited(inputs=[*seven, FOLDER]))] == ["inputs"]


def test_a_folder_with_no_files_is_refused():
    assert [e.split(": ")[0] for e in check(edited(inputs=[{**FOLDER, "files": []}]))] == ["inputs[0].files"]


@pytest.mark.parametrize("path", ["../x", "/x", "x/", "a//b", "./x", "a\\b", "a:b", "a\x07", "s1.csv"])
def test_a_folders_files_are_plain_paths_listed_once(path):
    d = folder_definition()
    d["inputs"][0]["files"].append({"path": path, "sha256": C})
    assert [e.split(": ")[0] for e in check(d)] == ["inputs[0].files[3].path"]


@pytest.mark.parametrize("inside", ["dives/s1.csv", "dives/more/x"])
def test_an_input_inside_another_is_refused_in_either_order(inside):
    one = {**INPUT, "uri": f"gs://strathe-data-open/{inside}"}
    sub = {**FOLDER, "uri": "gs://strathe-data-open/dives/more/"}
    for other in (one, sub):
        assert [e.split(": ")[0] for e in check(edited(inputs=[FOLDER, other]))] == ["inputs[1].uri"]
        assert [e.split(": ")[0] for e in check(edited(inputs=[other, FOLDER]))] == ["inputs[0].uri"]
    beside = [FOLDER, {**INPUT, "uri": "gs://strathe-data-open/dives2.csv"}, {**INPUT, "uri": "gs://strathe-data-open/dives"}]
    assert check(edited(inputs=beside)) == []


def test_a_folder_follows_its_buckets_rules():
    partner = {**FOLDER, "uri": "gs://strathe-data-partner/x/"}
    assert [e.split(": ")[0] for e in check(edited(inputs=[partner]))] == ["approval"]
    assert [e.split(": ")[0] for e in check(edited(inputs=[{**FOLDER, "uri": "gs://elsewhere/x/"}]))] == ["inputs[0].uri"]


@pytest.mark.parametrize("changes,where", [
    (NO_CHECKPOINT, "provisioning"), ({"checkpoint": None, "provisioning": "STANDARD", "resource_gate__checkpoint_bytes": 0}, "max_checkpoint_bytes"),
    ({"checkpoint": None, "provisioning": "STANDARD", "max_checkpoint_bytes": 0}, "resource_gate.checkpoint_bytes"),
    ({"resource_gate__checkpoint_bytes": 0}, "resource_gate.checkpoint_bytes"),
    ({"tier": "T1", "labels__tier": "t1"}, "checkpoint.uri_prefix"), ({"checkpoint__uri_prefix": T1["checkpoint__uri_prefix"]}, "checkpoint.uri_prefix"),
    ({"provisioning": "STANDARD", "retry_exit_codes": []}, "retry_exit_codes"),
    ({**T1, "approval": "human", "inputs__0__uri": "gs://strathe-data-partner/x"}, "inputs[0].uri"),
    ({"task_count": 6000, "parallelism": 4001}, "parallelism"), ({"resources": ["cpu_vm", "boot_disk", "new_disk", "new_disk"]}, "resources"),
    ({"disks": []}, "disks"),
    *[({"labels__job_id": j, "outputs__prefix": f"results/{j}/", "checkpoint__uri_prefix": f"gs://strathe-checkpoints/checkpoints/{j}/"}, "labels.job_id") for j in ("ci", "ledger", "results")],
], ids=str)
def test_combinations_that_are_refused(changes, where):
    errors = [e.split(": ")[0] for e in check(edited(**changes))]
    assert errors == [where] or (changes == {"disks": []} and errors == [where, "resources"])


# ---------------------------------------------------------------- the manifest's rules


MANIFEST_REFUSED = [
    ("job_id", "ci", "job_id"), ("job_id", "ledger", "job_id"), ("job_id", "results", "job_id"), ("job_id", "Pilot", "job_id"), ("project", "strathe-store", "project"), ("approval", None, "approval"),
    ("machine.series", "n2", "machine.series"), ("machine.cpu_models", [], "machine.cpu_models"),
    ("started_at", "2026-02-30T00:00:00Z", "started_at"), ("started_at", "2026-12-26 11:59", "started_at"), ("ended_at", "2026-12-26T11:58:59Z", "ended_at"), ("cost.deadline", "2026-12-26T24:00:00Z", "cost.deadline"),
    ("inputs.0.rights_record", "other", "inputs[0].rights_record"), ("data_use_entries", [], "data_use_entries"), ("data_rights_record_ids", ["ntnu_ariel", "ntnu_ariel"], "data_rights_record_ids"),
    ("outputs.0.md5", None, "outputs[0].md5"), ("logs.0.md5", "x", "logs[0].md5"), ("outputs.0.class", "D", "outputs[0].class"), ("outputs.0.size_bytes", -1, "outputs[0].size_bytes"),
    ("outputs.2.path", "manifest.json", "outputs[2].path"), ("outputs.2.path", "../x", "outputs[2].path"), ("logs.0.path", f"tasks/0/attempts/{attempt_id(1)}/summary.json", "logs[0].path"), ("logs.0.path", f"tasks/0/attempts/{attempt_id(1)}/SUMMARY.json", "logs[0].path"), ("logs", [], "logs"),
    ("tasks", [], "tasks"), ("tasks.1.index", 2, "tasks"), ("tasks.1.index", 0, "tasks"),
    ("tasks.1.attempts.0.attempt_id", f"20261226T120000Z-{UUID}1", "tasks[1].attempts[0].attempt_id"), ("tasks.1.attempts.0.attempt_id", "1", "tasks[1].attempts[0].attempt_id"),
    ("tasks.1.attempts.0.ended_at", "2026-12-26T11:00:00Z", "tasks[1].attempts[0].ended_at"), ("tasks.1.attempts.0.started_at", "2026-13-26T11:00:00Z", "tasks[1].attempts[0].started_at"),
    ("tasks.0.attempts.0.outcome", "committed", "tasks[0].attempts"), ("tasks.1.attempts.0.outcome", "orphaned", "tasks[1].attempts"), ("tasks.1.attempts", [], "tasks[1].attempts"),
    ("outputs.1.path", "tasks/1/other.json", "outputs"), ("cancellation", {"at": "2026-12-26T25:00:00Z", "reason": "x", "uid": "u"}, "cancellation.at"), ("approval.at", "2026-12-32T00:00:00Z", "approval.at"),
    ("cost.actual_usd", [], "cost.actual_usd"), ("cost.actual_usd.1.service", "Compute Engine", "cost.actual_usd"), ("cost.w_usd", "8.7", "cost.w_usd"),
]


@pytest.mark.parametrize("path,value,where", MANIFEST_REFUSED, ids=[f"{i}-{p}" for i, (p, _, _) in enumerate(MANIFEST_REFUSED)])
def test_the_manifest_is_refused_and_the_field_named(path, value, where):
    assert where in {e.split(": ")[0] for e in v.check_manifest(change(manifest(), path, value))}


def test_what_a_manifest_may_say():
    assert v.check_manifest(cancelled()) == []
    assert v.check_manifest(change(manifest(), "cost.actual_usd", None)) == []                      # the billing export comes later
    assert v.check_manifest(change(manifest(), "tasks.1.attempts.0.exit_code", 50001)) == []        # preempted after its commit
    vanished = change(manifest(), "tasks.0.attempts.0", {**manifest()["tasks"][0]["attempts"][0], "ending": "unknown", "ended_at": None, "exit_code": None, "preempted": None})
    assert v.check_manifest(vanished) == []
    ci = change(change(manifest(), "project", "strathe-ci"), "approval", None)
    assert v.check_manifest(ci) == []
    own = change(change(change(manifest(), "inputs", manifest()["inputs"][1:]), "data_use_entries", []), "data_rights_record_ids", ["ntnu_ariel"])
    assert v.check_manifest(own) == []                                                              # rights inherited through an own result


def test_a_complete_file_needs_a_committed_attempt():
    m = cancelled()
    m["outputs"].append(manifest()["outputs"][1])
    assert [e.split(": ")[0] for e in v.check_manifest(m)] == ["outputs"]


def test_a_manifest_in_another_jobs_folder_is_refused():
    assert [e.split(": ")[0] for e in v.check_manifest(manifest(), "pilot-2")] == ["job_id"]


# ---------------------------------------------------------------- the two scripts that already read manifests


@pytest.mark.parametrize("make", [manifest, cancelled])
def test_both_scripts_read_an_accepted_manifest(make):
    m = make()
    assert v.check_manifest(m) == []
    job = _load("archive_pull", "scripts/archive_pull.py").parse_job_manifest(json.dumps(m).encode(), "pilot-1")
    assert job.files == {x["path"]: x["sha256"] for x in m["outputs"] + m["logs"]}
    assert job.records == ["ntnu_ariel"] and job.image == m["image"]
    seen = _load("delete_partner", "scripts/archive/delete_partner.py").parse_manifest(m)
    assert seen.job_id == "pilot-1" and seen.inputs == {B: {"ntnu_ariel"}, C: {None}}
    assert seen.outputs == {x["sha256"]: (x.get("class", "B"), x["md5"]) for x in m["outputs"] + m["logs"]}


@pytest.mark.parametrize("path", ["a", "a/b.csv", "a b", "é", "", "/a", "a/", "a//b", "./a", "../a", "a\\b", "a:b", "a\nb", "a\x00", "manifest.json"])
def test_a_path_accepted_here_is_accepted_by_both_scripts(path):
    ours = v.check_manifest(change(manifest(), "logs.0.path", path)) == []
    pull, delete = _load("archive_pull", "scripts/archive_pull.py"), _load("delete_partner", "scripts/archive/delete_partner.py")
    m = change(manifest(), "logs.0.path", path)
    theirs = []
    for read, refused in ((lambda: pull.parse_job_manifest(json.dumps(m).encode(), "pilot-1"), pull.Refused), (lambda: delete.parse_manifest(m), delete.Refused)):
        try:
            read()
            theirs.append(True)
        except refused:
            theirs.append(False)
    assert ours == (path in ("a", "a/b.csv", "a b", "é")) and (not ours or all(theirs))


# ---------------------------------------------------------------- reading files


def test_yaml_is_read_one_way_only():
    read = v.read_definition
    assert read("a: 6:00\nb: 010\nc: no\nd: 1_000\ne: 2026-12-26\nf: 1e5") == {"a": "6:00", "b": "010", "c": "no", "d": "1_000", "e": "2026-12-26", "f": "1e5"}
    assert read("a: 12\nb: -3\nc: 0.10\nd: true\ne: null\nf:") == {"a": 12, "b": -3, "c": 0.1, "d": True, "e": None, "f": None}
    for bad in ("a: 1\na: 2", "a: {b: 1, b: 2}", "a: [", "a: !!python/object:os.system x", "? [a]\n: 1"):
        with pytest.raises(ValueError):
            read(bad)
    assert check(read(yaml.safe_dump(definition()))) == []


def test_json_is_read_one_way_only():
    assert v.read_manifest(json.dumps(manifest()).encode()) == manifest()
    for bad in ('{"a": 1, "a": 2}', '{"a": {"b": 1, "b": 1}}', '{"a": NaN}', '{"a": -Infinity}', "{", b"\xff"):
        with pytest.raises(ValueError):
            v.read_manifest(bad)


@pytest.mark.parametrize("schema", [
    {"type": "string", "format": "date"}, {"type": "object", "properties": {}, "required": []}, {"type": "object", "properties": {}, "required": ["a"], "additionalProperties": False},
    {"type": "array", "items": {"type": "string", "maxLength": 3}}, {"pattern": "x"}, {"type": "date"},
    {"type": "object", "properties": {"a": {"const": 1}}, "required": [], "additionalProperties": False}], ids=str)
def test_a_schema_this_script_cant_fully_apply_is_refused(schema):
    with pytest.raises(ValueError):
        v.known(schema, "x")


def test_a_very_long_number_is_refused_and_not_printed():
    assert check(change(definition(), "task_count", 10**5000)) == ["task_count: a very long number is outside 1 to 100000"]


def test_the_command_line(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps(manifest()), encoding="utf-8")
    (tmp_path / "job.yaml").write_text(yaml.safe_dump({**definition(), "tier": "T9"}), encoding="utf-8")
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")

    def run(*names):
        r = subprocess.run([sys.executable, str(ROOT / "jobs/schema/validate.py"), *(str(tmp_path / n) for n in names)], capture_output=True, text=True)
        return r.returncode, r.stdout

    code, out = run("manifest.json")
    assert code == 0 and out.strip().endswith("manifest.json: ok")
    code, out = run("job.yaml", "manifest.json")
    assert code == 1 and "job.yaml: tier: 'T9' is not one of T1, T2, T3" in out and "manifest.json: ok" in out
    assert run("notes.txt")[0] == run("absent.json")[0] == 1 and run()[0] == 2
