"""Definitions that can't run and manifests that contradict themselves are refused (T0-11M: the break hunt in AGENT_LOGS/platform.md,
27 Dec 2026). Each case is one change to an example that is accepted; BREAKS shows that each rule is needed for its case."""
import json
import sys
import types

import pytest
from test_job_schema import A, B, BOOT, C, FOLDER, GIB, INPUT, NEW, ROOT, UUID, attempt_id, change, definition, manifest, v

N2 = {"type": "n2-standard-4", "vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platform": "Intel Ice Lake"}
N2D = {**N2, "type": "n2d-standard-4", "min_cpu_platform": "AMD Milan"}
OWN = f"tasks/0/attempts/{attempt_id(1)}/"
JOB = "strathe-results/results/pilot-1/"
LONGEST = 1024 - len(f"results/pilot-1/tasks/9/attempts/{attempt_id(1)}/")          # what is left for an output's path; 10 tasks


def of(make, *changes):
    doc = make()
    for path, value in changes:
        doc = change(doc, path, value)
    return doc


def on_n2(*changes):
    return of(definition, ("machine", N2), *changes)


def folder(*paths, uri="gs://strathe-data-open/dives/", **more):
    return ("inputs", [{**FOLDER, "uri": uri, "files": [{"path": p, "sha256": A} for p in paths], **more}])


def one(uri, **more):
    return ("inputs", [{**INPUT, "uri": f"gs://{uri}", **more}])


def long(n):
    """A path of n bytes, in parts of at most 200."""
    return "/".join(["x" * 200] * (n // 201) + ["y" * (n % 201)])


def words(n):
    """Arguments that make n bytes in JSON, with the example's image and command."""
    four = ["x" * 100_000] * 4
    return [*four, "y" * (n - len(json.dumps([definition()["image"], definition()["command"], *four, ""])))]


NULL = {"rights_record": None, "data_use_entry": None}
PERSON = [("approval", "human")]
FINGERPRINT, FILES, THREADS = "checkpoint.fingerprint_fields", "outputs.files", "threads.OPENBLAS_CORETYPE"
# name: (changes to the definition on an approved machine, the field that is refused, or None if it is accepted)
DEFINITIONS: dict = {
    "as it is": ([], None),
    "no checkpoint": ([("checkpoint", None), ("max_checkpoint_bytes", 0), ("resource_gate.checkpoint_bytes", 0), ("provisioning", "STANDARD")], None),
    "fingerprint: two real fields": ([(FINGERPRINT, ["inputs", "vm_overhead"])], None),
    "fingerprint: no such field": ([(FINGERPRINT, ["inputs", "input"])], f"{FINGERPRINT}[1]"),
    "own records": ([(FILES, ["a", "_attempt/x.json"])], f"{FILES}[1]"),
    "own records, other case": ([(FILES, ["_Attempt/x.json"])], f"{FILES}[0]"),
    "a name that only starts like them": ([(FILES, ["_attempts/x.json", "x/_attempt"])], None),
    "output is a folder": ([(FILES, ["a", "a/b"])], f"{FILES}[0]"),
    "output is a folder, deeper and later": ([(FILES, ["a/b/c", "x", "a/B"])], f"{FILES}[2]"),
    "output is a folder, other case": ([(FILES, ["A/b", "a"])], f"{FILES}[1]"),
    "outputs side by side": ([(FILES, ["a/b", "a/c", "a.b"])], None),
    "input file is a folder": ([folder("a", "a/b")], "inputs[0].files[0].path"),
    "input files that differ by case": ([folder("a", "A/b")], None),
    "part of 255 bytes": ([(FILES, ["x/" + "é" * 127 + "x"])], None),
    "part of 256 bytes": ([(FILES, ["x/" + "é" * 128])], f"{FILES}[0]"),
    "input part of 256 bytes": ([folder("ok", "x" * 256)], "inputs[0].files[1].path"),
    "input name part of 256 bytes": ([one("strathe-data-open/" + "x" * 256)], "inputs[0].uri"),
    "longest output": ([(FILES, [long(LONGEST)])], None),
    "output one byte too long": ([(FILES, [long(LONGEST + 1)])], f"{FILES}[0]"),
    "output too long for the last task only": ([(FILES, [long(LONGEST)]), ("task_count", 11)], f"{FILES}[0]"),
    "longest input": ([one("strathe-data-open/" + long(1024))], None),
    "input one byte too long": ([one("strathe-data-open/" + long(1025))], "inputs[0].uri"),
    "longest input file": ([folder(long(1024 - 6))], None),
    "input file one byte too long": ([folder(long(1024 - 5))], "inputs[0].files[0].path"),
    "own results": ([one(f"{JOB}x.json", **NULL)], "inputs[0].uri"),
    "own results, the folder": ([folder("x", uri=f"gs://{JOB}")], "inputs[0].uri"),
    "own results, a folder above": ([folder("x", uri="gs://strathe-results/results/")], "inputs[0].uri"),
    "own results, restricted": ([one("strathe-results-restricted/results/pilot-1/x"), ("approval", "human")], "inputs[0].uri"),
    "own prefix in the open data": ([one("strathe-data-open/results/pilot-1/x")], None),
    "an object named like the own folder": ([one("strathe-results/results/pilot-1", **NULL)], "inputs[0].uri"),
    "the actual costs": ([folder("a.json", uri="gs://strathe-results/ledger/actual/", **NULL)], "inputs[0].uri"),
    "one actual cost, restricted": ([one("strathe-results-restricted/ledger/actual/a.json"), ("approval", "human")], "inputs[0].uri"),
    "T1's reports": ([folder("build.json", uri="gs://strathe-results/results/ci/abc/", **NULL)], "inputs[0].uri"),
    "one of T1's reports": ([one("strathe-results/results/ci/abc/build.json", **NULL)], "inputs[0].uri"),
    "results of a job named almost ci": ([one("strathe-results/results/ci-1/x", **NULL)], None),
    "another folder with ci in it": ([one("strathe-results/results/a/ci/x", **NULL)], None),
    "beside the results": ([one("strathe-results/other/a/x", **NULL)], "inputs[0].uri"),
    "one private list": ([one("strathe-data-partner/job-inputs/a.json"), *PERSON], "inputs[0].uri"),
    "the private lists": ([folder("a.json", uri="gs://strathe-data-partner/job-inputs/"), *PERSON], "inputs[0].uri"),
    "the whole partner bucket": ([folder("a.json", uri="gs://strathe-data-partner/"), *PERSON], "inputs[0].uri"),
    "a private list by a longer way": ([one("strathe-data-partner//job-inputs/a.json"), *PERSON], "inputs[0].uri"),
    "a dataset named almost like the lists": ([one("strathe-data-partner/job-inputs-2/a.json"), *PERSON], None),
    "a dataset with such a folder in it": ([one("strathe-data-partner/a/job-inputs/a.json"), *PERSON], None),
    "another job's folder": ([folder("x", uri="gs://strathe-results/results/old/")], None),
    "another job's results": ([one("strathe-results/results/pilot-10/x.json", **NULL)], None),
    "longest argument": ([("args", ["-m", "x" * 131_071])], None), "an argument of a byte more": ([("args", ["-m", "x" * 131_072])], "args[1]"),
    "longest in letters of two bytes": ([("args", ["x" + "\u00e9" * 65_535])], None), "a byte more in such letters": ([("args", ["\u00e9" * 65_536])], "args[0]"),
    "a command that is too long": ([("command", "x" * 131_072)], "command"),
    "as many words as fit": ([("args", words(500_000))], None), "a letter more": ([("args", words(500_001))], "args"),
    "as many when each is six signs in JSON": ([("args", ["\u00e9" * 60_000, "\u00e9" * 20_000])], None), "too many when each is six": ([("args", ["\u00e9" * 60_000, "\u00e9" * 24_000])], "args"),
    "an argument with a zero byte": ([("args", ["a", "a\0b"])], "args[1]"),
    **{f"half a character, {ord(x):x}": ([("args", [f"a{x}"])], "args[0]") for x in "\ud800\udbff\udc00\udfff"},
    "whole characters beside those": ([("args", ["\ud7ff\ue000\U0001f600"])], None), "an empty argument": ([("args", [""])], "args[0]"),
    "largest seed": ([("seeds.job_seed", 2**64 - 1)], None),
    "seed over 64 bits": ([("seeds.job_seed", 2**64)], "seeds.job_seed"),
    "seed of 5,001 digits": ([("seeds.job_seed", 10**5000)], "seeds.job_seed"),
    "smallest disks": ([("disks", [BOOT, NEW])], None),
    **{f"smallest {k}": ([("disks", [{**BOOT, "type": k}, {**NEW, "type": k}])], None) for k in ("pd-standard", "pd-balanced", "pd-ssd")},
    **{f"new {k} of 9 GiB": ([("disks.1", {**NEW, "type": k, "size_bytes": 9 * GIB})], "disks[1].size_bytes") for k in ("pd-standard", "pd-balanced", "pd-ssd")},
    "boot disk of 29 GiB": ([("disks.0", {**BOOT, "size_bytes": 29 * GIB})], "disks[0].size_bytes"),
    "image from another region": ([("image", f"europe-west1-docker.pkg.dev/strathe-ci/strathe/strathe@sha256:{A}")], "image"),
    "image from another project": ([("image", f"us-central1-docker.pkg.dev/strathe-ci2/strathe/strathe@sha256:{A}")], "image"),
    "image from another repository": ([("image", f"us-central1-docker.pkg.dev/strathe-ci/strathe2/strathe@sha256:{A}")], "image"),
    "as many threads as vCPUs": ([("threads.OMP_NUM_THREADS", 4), ("threads.OPENBLAS_NUM_THREADS", 4)], None),
    "OMP over the vCPUs": ([("threads.OMP_NUM_THREADS", 5)], "threads.OMP_NUM_THREADS"),
    "OpenBLAS over the vCPUs": ([("threads.OPENBLAS_NUM_THREADS", 5)], "threads.OPENBLAS_NUM_THREADS"),
    **{f"core type {k}": ([(THREADS, k)], THREADS) for k in ("Zen", "SkylakeX", "Banana", "haswell", "Haswell ")},
    "core type SkylakeX on AMD": ([("machine", N2D), (THREADS, "SkylakeX")], THREADS),
    "AMD": ([("machine", N2D)], None),
    "a checkpoint just before the time limit": ([("checkpoint.interval", 1199)], None),
    "a checkpoint at the time limit": ([("checkpoint.interval", 1200)], "checkpoint.interval"),
    "restricted, with both": ([one("strathe-results-restricted/results/old/x"), ("approval", "human")], None),
    "restricted, no data use": ([one("strathe-results-restricted/results/old/x", data_use_entry=None), ("approval", "human")], "inputs[0].data_use_entry"),
    "restricted, neither": ([one("strathe-results-restricted/results/old/x", **NULL), ("approval", "human")], "inputs[0].data_use_entry", "inputs[0].rights_record"),
    "open own results, both": ([one("strathe-results/results/old/x")], None),
    "open own results, no data use": ([one("strathe-results/results/old/x", data_use_entry=None)], "inputs[0].data_use_entry"),
    "open own results, a data use only": ([one("strathe-results/results/old/x", rights_record=None)], "inputs[0].rights_record"),
    "open data, neither": ([one("strathe-data-open/x", **NULL)], "inputs[0].data_use_entry", "inputs[0].rights_record"),
    "open own results, no record": ([one("strathe-results/results/old/x", **NULL)], None),
}


def without(*ends):
    return ("outputs", [x for x in manifest()["outputs"] if not x["path"].endswith(ends)])


def plus(path, **more):
    return ("outputs", [*manifest()["outputs"], {**manifest()["outputs"][0], "path": path, "sha256": "ab" * 32, **more}])


def said(task, n, ending, ended_at, exit_code, preempted):
    """What the manifest says of one attempt's end."""
    fields = {"ending": ending, "ended_at": ended_at, "exit_code": exit_code, "preempted": preempted}
    return [(f"tasks.{task}.attempts.{n}.{k}", x) for k, x in fields.items()]


CANCEL = ("cancellation", {"at": "2026-12-26T12:20:00Z", "reason": "deadline", "uid": "uid-1"})


def lasting(start, end):
    return [(f"tasks.0.attempts.1.{k}", x) for k, x in (("started_at", start), ("ended_at", end))]


CODE, END, APPROVED_AT = "tasks.0.attempts.1.exit_code", "tasks.0.attempts.1.ended_at", "approval.at"
RECORD = f"tasks/1/attempts/{attempt_id(2)}/_attempt/"
MANIFESTS = {
    "as it is": ([], None),
    "only its records": ([without("summary.json")], "outputs"),
    "no result of a committed attempt": ([without(f"{attempt_id(1)}/summary.json")], "outputs"),
    "committed attempts with other files": ([plus(f"{OWN}more.json")], "outputs"),
    "a result under the attempt that wasn't committed": ([("outputs.2.path", f"tasks/0/attempts/{attempt_id(0)}/summary.json")], "outputs", "outputs[2].path"),
    "a file of an attempt that isn't listed": ([plus(f"tasks/0/attempts/{attempt_id(7)}/summary.json")], "outputs[11].path"),
    "a file of an attempt of another task": ([plus(f"tasks/1/attempts/{attempt_id(1)}/summary.json")], "outputs[11].path"),
    "a file outside every task": ([plus("summary.json")], "outputs[11].path"),
    "a commit of a task that isn't there": ([plus("tasks/77/COMPLETE.json")], "outputs[11].path"),
    "a file beside the commit": ([plus("tasks/0/other.json")], "outputs[11].path"),
    "a file below the commit": ([plus("tasks/0/COMPLETE.json/x")], "outputs[0].path", "outputs[11].path"),
    "a commit in another folder": ([plus("jobs/0/COMPLETE.json")], "outputs[11].path"),
    "an attempt in another folder": ([plus(f"jobs/0/attempts/{attempt_id(1)}/summary.json")], "outputs[11].path"),
    "cancelled before any attempt": ([("cancellation", {"at": "2026-12-26T12:00:00Z", "reason": "x", "uid": "u"}), ("tasks.0.attempts", []), ("tasks.1.attempts", []), ("outputs", manifest()["outputs"][-2:])], None),
    "no start.json": ([without(f"{RECORD}start.json")], "outputs"),
    "no end.json: nobody knows how it ended": ([without(f"{RECORD}end.json"), *said(1, 0, "unknown", None, None, None)], None),
    "no end.json, though the ending is its own": ([without(f"{RECORD}end.json")], "outputs"),
    "an end.json, though the ending is Batch's": (said(1, 0, "batch", "2026-12-26T12:10:00Z", 0, False), "outputs"),
    "unknown, but with a time": (said(0, 0, "unknown", "2026-12-26T12:10:00Z", None, None), "tasks[0].attempts[0].ending"),
    "unknown, but with a code": (said(0, 0, "unknown", None, 1, None), "tasks[0].attempts[0].ending"),
    "unknown, but preempted": (said(0, 0, "unknown", None, None, True), "tasks[0].attempts[0].ending"),
    "Batch's, without a time": (said(0, 0, "batch", None, 50001, True), "tasks[0].attempts[0].ending"),
    "Batch's, without a word on preemption": (said(0, 0, "batch", "2026-12-26T12:10:00Z", 50001, None), "tasks[0].attempts[0].ending", "tasks[0].attempts[0].preempted"),
    "its own, without a code": ([("tasks.1.attempts.0.exit_code", None)], "tasks[1].attempts[0].ending"),
    "its own, and preempted": ([("tasks.1.attempts.0.preempted", True)], "tasks[1].attempts[0].preempted"),
    "Batch's 50001, not preempted": (said(0, 0, "batch", "2026-12-26T12:10:00Z", 50001, False), "tasks[0].attempts[0].preempted"),
    "Batch's 50002, preempted": (said(0, 0, "batch", "2026-12-26T12:10:00Z", 50002, True), "tasks[0].attempts[0].preempted"),
    "Batch's end 60 s before our start": (said(0, 0, "batch", "2026-12-26T11:59:00Z", 50001, True), None),
    "Batch's end 61 s before our start": (said(0, 0, "batch", "2026-12-26T11:58:59Z", 50001, True), "tasks[0].attempts[0].ended_at"),
    "its own end 1 s before its start": ([("tasks.1.attempts.0.ended_at", "2026-12-26T11:59:59Z")], "tasks[1].attempts[0].ended_at"),
    "a difference in a job that wasn't cancelled": ([("tasks.0.differing", ["summary.json"])], "tasks[0].differing"),
    "a difference in a cancelled job": ([CANCEL, ("tasks.0.differing", ["summary.json"])], None),
    "a difference between one attempt and itself": ([CANCEL, ("tasks.1.differing", ["summary.json"])], "tasks[1].differing"),
    "no definition.json": ([without("definition.json")], "outputs"),
    "no facts.json": ([without("facts.json")], "outputs"),
    "a third file beside them": ([plus("more.json")], "outputs[11].path"),
    "a partner's code through another partner's result": ([("data_rights_record_ids", ["partner_a_x", "partner_b_y"]), ("inputs", [{"sha256": B, "rights_record": "partner_a_x"}])], None),
    "a partner's code through open data": ([("data_rights_record_ids", ["ntnu_ariel", "partner_b_y"]), ("inputs", manifest()["inputs"][:1])], "data_rights_record_ids[1]"),
    "another record through a partner's result": ([("data_rights_record_ids", ["partner_a_x", "other"]), ("inputs", [{"sha256": B, "rights_record": "partner_a_x"}])], "data_rights_record_ids[1]"),
    "a file and a folder": ([("logs.0.path", "tasks/0/attempts")], "logs[0].path"),
    "starts before its first attempt": ([("started_at", "2026-12-26T11:59:59Z")], "started_at"),
    "starts after its first attempt": ([("started_at", "2026-12-26T12:00:01Z")], "started_at"),
    "an ID of another second": (lasting("2026-12-26T12:00:01Z", "2026-12-26T12:10:00Z"), "tasks[0].attempts[1].attempt_id"),
    "an attempt ends 60 s after the job": ([(END, "2026-12-26T12:31:00Z")], None),
    "an attempt ends 61 s after the job": ([(END, "2026-12-26T12:31:01Z")], "tasks[0].attempts[1].ended_at"),
    "approved 60 s after the start": ([(APPROVED_AT, "2026-12-26T12:01:00Z")], None),
    "approved 61 s after the start": ([(APPROVED_AT, "2026-12-26T12:01:01Z")], "approval.at"),
    "a deadline at the start": ([("cost.deadline", "2026-12-26T12:00:00Z")], None),
    "a deadline before the start": ([("cost.deadline", "2026-12-26T11:59:59Z")], "cost.deadline"),
    "cancelled before the first attempt started": ([("cancellation", {"at": "2026-12-26T11:00:00Z", "reason": "x", "uid": "u"})], None),
    "one request for each object": ([("requests.class_a_ops", 11)], None),
    "one request too few": ([("requests.class_a_ops", 10)], "requests.class_a_ops"),
    "one hash, two sizes": ([("outputs.3.sha256", C), ("outputs.3.md5", C[:32]), ("outputs.3.size_bytes", 11)], "outputs[3]"),
    "one hash, two MD5s": ([("outputs.3.sha256", C)], "outputs[3]"),
    "one hash, twice the same": ([("outputs.3.sha256", C), ("outputs.3.md5", C[:32])], None),
    "a log with a result's hash and another size": ([("logs.0.sha256", C), ("logs.0.md5", C[:32]), ("logs.0.size_bytes", 11)], "logs[0]"),
    "a record that may come through an own result": ([("data_rights_record_ids", ["ntnu_ariel", "other"])], None),
    "a record that no input has": ([("data_rights_record_ids", ["ntnu_ariel", "other"]), ("inputs", manifest()["inputs"][:1])], "data_rights_record_ids[1]"),
    "W_wall is W": ([("cost.w_wall_usd", "8.70")], None),
    "W_wall over W": ([("cost.w_wall_usd", "8.71")], "cost.w_wall_usd"),
    "W_wall over W, not as text": ([("cost.w_usd", "10.00"), ("cost.w_wall_usd", "9.00")], None),
    "W below E": ([("cost.e_usd", "50.00")], None),                         # E holds a safety factor and the overhead, W doesn't
    "committed, though storage failed afterwards": ([(CODE, 45)], None),
    "committed, how it ended isn't known": ([without(f"{OWN}_attempt/end.json"), *said(0, 1, "unknown", None, None, None)], None),
    "committed, though it disagreed": ([(CODE, 43)], CODE.replace(".0.", "[0].").replace(".1.", "[1].")),
    "an orphan that disagreed": ([("tasks.0.attempts.0.exit_code", 43), ("tasks.0.attempts.0.preempted", False)], None),
    "seed over 64 bits": ([("seeds.job_seed", 2**64)], "seeds.job_seed"),
}
ALL: dict = {("definition", k): (on_n2, x[0], x[1:]) for k, x in DEFINITIONS.items()} | {("manifest", k): (lambda *c: of(manifest, *c), x[0], x[1:]) for k, x in MANIFESTS.items()}


def verdict(kind, name, module=v):
    make, changes, _ = ALL[kind, name]
    errors = {"definition": module.check_definition, "manifest": module.check_manifest}[kind](make(*changes))
    return sorted({e.split(": ")[0] for e in errors})


@pytest.mark.parametrize("kind,name", ALL, ids=lambda x: x)
def test_case(kind, name):
    assert verdict(kind, name) == [f for f in ALL[kind, name][2] if f]


def manifest_of(d):
    """The example's manifest with all that finalize() takes over from the definition d."""
    m, given = manifest(), {f"tasks/{i}/attempts/{attempt_id(n)}/": i for i, n in ((0, 1), (1, 2))}
    kept = [x for x in m["outputs"] if not x["path"].endswith("summary.json")]
    results = [{**kept[0], "path": at + p, "sha256": f"f{i}{j:062x}"} for at, i in given.items() for j, p in enumerate(d["outputs"]["files"])]
    return {**m, **{k: d[k] for k in ("git_sha", "image", "seeds")}, "job_id": d["labels"]["job_id"], "outputs": kept + results,
            "requests": {"class_a_ops": len(kept + results), "class_b_ops": 0},
            "inputs": [{"sha256": f["sha256"], "rights_record": x["rights_record"]} for x in d["inputs"] for f in x.get("files", [x])],
            "data_rights_record_ids": sorted({x["rights_record"] for x in d["inputs"]} - {None}),
            "data_use_entries": sorted({x["data_use_entry"] for x in d["inputs"]} - {None}),
            "machine": {"type": d["machine"]["type"], "series": d["machine"]["type"].split("-")[0], "cpu_models": ["Test CPU"], "region": d["region"],
                        "provisioning": d["provisioning"], "threads": d["threads"]}}


def refused_manifests(module=v):
    """The accepted definitions among the cases whose manifest would be refused, so that paid work couldn't be cited."""
    accepted = {k: on_n2(*x[0]) for k, x in DEFINITIONS.items()}
    accepted = {k: d for k, d in accepted.items() if not module.check_definition(d)}
    assert len(accepted) >= sum(x[1] is None for x in DEFINITIONS.values())
    return {k: e for k, d in accepted.items() if (e := module.check_manifest(manifest_of(d), "pilot-1"))}


def test_an_accepted_definition_has_an_accepted_manifest():
    assert refused_manifests() == {}


@pytest.mark.parametrize("text", ["\ud800", "x\udfff/y"])
def test_half_a_character_is_refused_and_doesnt_stop_the_check(text):
    for changes in ([(FILES, [text])], [one(f"strathe-data-open/{text}")], [folder(text)], [folder("x", uri=f"gs://strathe-data-open/{text}/")], [(FINGERPRINT, [text])]):
        assert v.check_definition(on_n2(*changes))
    assert v.check_manifest(of(manifest, plus(text)))


def test_times_at_the_ends_of_the_calendar_dont_stop_the_check():
    for t in ("0001-01-01T00:00:00Z", "9999-12-31T23:59:59Z", "0000-01-01T00:00:00Z"):
        for path in ("started_at", "ended_at", "approval.at", "cost.deadline", "tasks.0.attempts.1.started_at", END):
            assert isinstance(v.check_manifest(of(manifest, (path, t))), list)


def test_the_constants_are_those_of_the_code_that_uses_them():
    sys.path.insert(0, str(ROOT))
    from services.task import attempt, storage
    assert (v.OWN, v.DISAGREE) == (attempt.OWN, storage.DISAGREE)
    assert v.ATTEMPT_ID_LENGTH == len(attempt_id(0)) == len(f"20261226T120000Z-{UUID}0")
    projects = json.loads((ROOT / "infra/projects/config.json").read_text(encoding="utf-8"))
    ours = {f"{projects['compute_region']}-docker.pkg.dev/{p}/{s['registry']}/" for p, s in projects["projects"].items() if s.get("registry")}
    assert ours == {v.REGISTRY}


def test_the_approved_disks_and_core_types():
    """Google's tables, read on 27 Dec 2026: 10 GiB for a zonal disk of each type. 30 GB is Batch's smallest boot disk."""
    approved = v.load_approved()
    types_ = v.load_schema("job.schema.json")["properties"]["disks"]["items"]["properties"]["type"]["enum"]
    assert approved["min_disk_bytes"] == dict.fromkeys(types_, 10 * GIB) and approved["min_boot_bytes"] == 30 * GIB
    assert {k: m["core_types"] for k, m in approved["machines"].items()} == dict.fromkeys(approved["machines"], ["Haswell"])


def test_an_approved_list_that_leaves_something_out_is_no_way_around_it():
    short = {"machines": {k: {x: y for x, y in m.items() if x != "core_types"} for k, m in v.load_approved()["machines"].items()}, "max_disk_bytes": 100 * GIB}
    assert v.check_definition(on_n2(), short) == []
    for name in ("core type Zen", "new pd-ssd of 9 GiB", "boot disk of 29 GiB"):
        assert v.check_definition(on_n2(*DEFINITIONS[name][0]), short)


def calls_for(tasks):
    """How many function calls the check of a manifest with this many tasks takes."""
    m = manifest()
    m["tasks"], m["outputs"] = [], m["outputs"][-2:]
    for i in range(tasks):
        name = f"20261226T120000Z-01234567-89ab-4cde-8f01-{i:012x}"
        m["tasks"].append({"index": i, "seed": i, "attempts": [{**manifest()["tasks"][1]["attempts"][0], "attempt_id": name}], "differing": []})
        m["outputs"] += [{"path": f"tasks/{i}/{x}", "sha256": B, "md5": B[:32], "size_bytes": 10, "class": "B"}
                         for x in ("COMPLETE.json", f"attempts/{name}/a", f"attempts/{name}/_attempt/start.json", f"attempts/{name}/_attempt/end.json")]
    m["requests"]["class_a_ops"] = 4 * tasks + 2
    m["logs"][0].update(sha256=A, md5=A[:32])
    steps = [0]

    def count(frame, event, arg):
        steps[0] += 1

    sys.setprofile(count)
    try:
        errors = v._manifest_rules(m, "pilot-1")
    finally:
        sys.setprofile(None)
    assert errors == []
    return steps[0]


def test_ten_times_the_tasks_take_ten_times_the_work():
    """A rule that looks through all tasks for each file would take a hundred times. Batch allows 100,000 tasks."""
    assert 9 < calls_for(2000) / calls_for(200) < 11


# ---------------------------------------------------------------- each rule is needed: (the text in validate.py, broken, the case that shows it)

D, M = "definition", "manifest"
BREAKS = [
    ("MAX_WORD = 131_071", "MAX_WORD = 131_070", D, "longest argument"), ("MAX_WORD = 131_071", "MAX_WORD = 131_072", D, "an argument of a byte more"),
    ("need(size(word) <= MAX_WORD,", "need(len(word) <= MAX_WORD,", D, "a byte more in such letters"), ("need(size(word) <= MAX_WORD,", "need(True,", D, "an argument of a byte more"),
    ("(\"command\", d[\"command\"]), *(", "(\"command\", \"\"), *(", D, "a command that is too long"),
    ("MAX_WORDS = 500_000", "MAX_WORDS = 499_999", D, "as many words as fit"), ("*d[\"args\"]])) <= MAX_WORDS", "*d[\"args\"]])) <= MAX_WORDS + 1", D, "a letter more"),
    ("len(json.dumps([d[\"image\"], d[\"command\"], *d[\"args\"]]))", "sum(map(size, [d[\"image\"], d[\"command\"], *d[\"args\"]]))", D, "too many when each is six"),
    ("need(x in d, f\"checkpoint", "need(True, f\"checkpoint", D, "fingerprint: no such field"),
    ("need(p.casefold().split(\"/\")[0] != OWN,", "need(True,", D, "own records"),
    ("need(p.casefold().split(\"/\")[0] != OWN,", "need(p.split(\"/\")[0] != OWN,", D, "own records, other case"),
    ("need(p.casefold().split(\"/\")[0] != OWN,", "need(not p.startswith(OWN),", D, "a name that only starts like them"),
    ("\"is also a folder\" if p.casefold() in within else None", "None", D, "output is a folder"),
    ("within = [], set(), folders(p.casefold() for p in paths)", "within = [], set(), folders(paths)", D, "output is a folder, other case"),
    ("\"is also a folder\" if p.casefold() in within else None", "None", M, "a file and a folder"),
    ("for n in range(1, len(parts))", "for n in range(1, 2)", D, "output is a folder, deeper and later"),
    ("for n in range(1, len(parts))", "for n in range(1, len(parts) + 1)", D, "outputs side by side"),
    ("need(p not in within,", "need(True,", D, "input file is a folder"),
    ("    if long_part(path):", "    if False:", D, "part of 256 bytes"),
    ("MAX_PART = 255", "MAX_PART = 254", D, "part of 255 bytes"), ("MAX_PART = 255", "MAX_PART = 256", D, "part of 256 bytes"),
    ("return len(text.encode(\"utf-8\", \"surrogatepass\"))", "return len(text)", D, "part of 256 bytes"),
    ("not long_part(p) and size(name + p)", "size(name + p)", D, "input part of 256 bytes"),
    ("need(not long_part(name) and size(name)", "need(size(name)", D, "input name part of 256 bytes"),
    ("MAX_NAME = 1024", "MAX_NAME = 1023", D, "longest output"), ("MAX_NAME = 1024", "MAX_NAME = 1025", D, "output one byte too long"),
    ("need(longest + size(p) <= MAX_NAME,", "need(True,", D, "output one byte too long"),
    ("{d['task_count'] - 1}/attempts//", "0/attempts//", D, "output too long for the last task only"),
    ("ATTEMPT_ID_LENGTH = 53", "ATTEMPT_ID_LENGTH = 52", D, "output one byte too long"),
    ("not long_part(name) and size(name) <= MAX_NAME", "not long_part(name)", D, "input one byte too long"),
    ("size(name + p) <= MAX_NAME", "size(p) <= MAX_NAME", D, "input file one byte too long"),
    ("not name.startswith(own)", "True", D, "own results"), ("not name.startswith(own)", "name != own", D, "own results"),
    ("need(bucket not in OWN_RESULTS or not", "need(bucket != 'strathe-results' or not", D, "own results, restricted"),
    ("need(bucket not in OWN_RESULTS or len", "need(bucket != 'strathe-results' or len", D, "one actual cost, restricted"),
    ("len(parts) > 2 and parts[0]", "len(parts) > 1 and parts[0]", D, "an object named like the own folder"),
    ("parts[0] == \"results\" and parts[1] not in NOT_JOBS", "parts[0] == \"results\"", D, "T1's reports"), ("parts[0] == \"results\" and parts[1] not in NOT_JOBS", "parts[1] not in NOT_JOBS", D, "beside the results"),
    ("parts[1] not in NOT_JOBS, f\"{at}", "not name.startswith('results/ci'), f\"{at}", D, "results of a job named almost ci"), ("parts[1] not in NOT_JOBS, f\"{at}", "'ci' not in parts, f\"{at}", D, "another folder with ci in it"),
    ("parts[0] != LISTS,", "True,", D, "one private list"), ("parts[0] != LISTS,", "True,", D, "the private lists"), ("parts[0] != LISTS,", "not name.startswith(LISTS),", D, "a dataset named almost like the lists"),
    ("parts[0] != LISTS,", "LISTS not in parts,", D, "a dataset with such a folder in it"),
    ("own = f\"results/{job}/\"", "own = f\"results/{job}\"", D, "another job's results"),
    ("need(x[\"size_bytes\"] >= least,", "need(True,", D, "new pd-ssd of 9 GiB"),
    ("approved[\"min_boot_bytes\"] if x[\"kind\"] == \"boot\" else 0", "0", D, "boot disk of 29 GiB"),
    ("approved[\"min_boot_bytes\"] if x[\"kind\"] == \"boot\" else 0", "approved[\"min_boot_bytes\"]", D, "smallest disks"),
    ("need(d[\"image\"].startswith(REGISTRY),", "need(True,", D, "image from another project"),
    ("strathe-ci/strathe/\"", "strathe-ci/strathe\"", D, "image from another repository"),
    ("strathe-ci/strathe/\"", "strathe-ci\"", D, "image from another project"),
    ("(\"OMP_NUM_THREADS\", \"OPENBLAS_NUM_THREADS\"):", "(\"OPENBLAS_NUM_THREADS\",):", D, "OMP over the vCPUs"),
    ("(\"OMP_NUM_THREADS\", \"OPENBLAS_NUM_THREADS\"):", "(\"OMP_NUM_THREADS\",):", D, "OpenBLAS over the vCPUs"),
    ("need(d[\"threads\"][k] <= m[\"vcpu\"],", "need(d[\"threads\"][k] < m[\"vcpu\"],", D, "as many threads as vCPUs"),
    ("need(core in spec", "need(True or core in spec", D, "core type Zen"), ("need(core in spec", "need(core.capitalize() in spec", D, "core type haswell"),
    ("need(cp[\"interval\"] < d", "need(True or d", D, "a checkpoint at the time limit"),
    ("need(cp[\"interval\"] < d", "need(cp[\"interval\"] <= d", D, "a checkpoint at the time limit"),
    ("need(cp[\"interval\"] < d", "need(cp[\"interval\"] + 1 < d", D, "a checkpoint just before the time limit"),
    ("bucket in OWN_RESULTS - RESTRICTED_BUCKETS", "bucket in OWN_RESULTS", D, "restricted, neither"),
    ("bucket in OWN_RESULTS - RESTRICTED_BUCKETS", "False", D, "open own results, no record"),
    ("bucket in OWN_RESULTS - RESTRICTED_BUCKETS", "True", D, "open data, neither"),
    ("all(x[k] is None for k in pair)", "any(x[k] is None for k in pair)", D, "open own results, no data use"),
    ("all(x[k] is None for k in pair)", "any(x[k] is None for k in pair)", D, "open own results, a data use only"),
    ('pair = ("rights_record", "data_use_entry")', 'pair = ("rights_record",)', D, "restricted, no data use"),
    ('pair = ("rights_record", "data_use_entry")', 'pair = ("data_use_entry",)', D, "open own results, a data use only"),
    # the manifest
    ("    out += _files_of_attempts(m)\n", "", M, "a file outside every task"),
    ("        if key not in has:", "        if key is None:\n            continue\n        if key not in has:", M, "a file outside every task"),
    (" and parts[1] in indices:", ":", M, "a commit of a task that isn't there"), (" and parts[2] == \"COMPLETE.json\"", "", M, "a file beside the commit"),
    ("elif key not in done and parts[4] not in RECORDS:", "elif False:", M, "a result under the attempt that wasn't committed"),
    ("elif key not in done and parts[4] not in RECORDS:", "elif key not in done:", M, "as it is"),
    ("{(str(t[\"index\"]), x[\"attempt_id\"]): set()", "{(i, x[\"attempt_id\"]): set() for i in \"01\"", M, "a file of an attempt of another task"),
    ("if f\"{OWN}/start.json\" not in files:", "if False:", M, "no start.json"), ("if f\"{OWN}/start.json\" not in files:", "if not RECORDS <= files:", M, "no end.json: nobody knows how it ended"),
    ("            if not results:", "            if False:", M, "only its records"), ("elif results != first:", "elif False:", M, "committed attempts with other files"),
    ("m[\"started_at\"] == min(starts)", "True", M, "starts after its first attempt"), ("m[\"started_at\"] == min(starts)", "m[\"started_at\"] <= min(starts)", M, "starts before its first attempt"),
    ("need(x[\"attempt_id\"][:16] ==", "need(True or", M, "an ID of another second"),
    ("or stop - end <= CLOCKS", "or True", M, "an attempt ends 61 s after the job"), ("or stop - end <= CLOCKS", "or stop <= end", M, "an attempt ends 60 s after the job"),
    ("or at - begin <= CLOCKS", "or True", M, "approved 61 s after the start"), ("or at - begin <= CLOCKS", "or at <= begin", M, "approved 60 s after the start"),
    ("or begin <= deadline", "or True", M, "a deadline before the start"), ("or begin <= deadline", "or begin < deadline", M, "a deadline at the start"),
    ("need(m[\"requests\"][\"class_a_ops\"] >= len", "need(True or len", M, "one request too few"), ("[\"class_a_ops\"] >= len", "[\"class_a_ops\"] > len", M, "one request for each object"),
    ("(x[\"md5\"], x[\"size_bytes\"])) == (x[\"md5\"], x[\"size_bytes\"])", "x[\"md5\"]) == x[\"md5\"]", M, "one hash, two sizes"),
    ("(x[\"md5\"], x[\"size_bytes\"])) == (x[\"md5\"], x[\"size_bytes\"])", "x[\"size_bytes\"]) == x[\"size_bytes\"]", M, "one hash, two MD5s"),
    ("need(x in named or inherited,", "need(True,", M, "a record that no input has"), ("need(x in named or inherited,", "need(x in named,", M, "a record that may come through an own result"),
    ("inherited = None in named or", "inherited =", M, "a record that may come through an own result"),
    (" or matches(CODE, x) and any(matches(CODE, y) for y in named if y)", "", M, "a partner's code through another partner's result"),
    ("or matches(CODE, x) and any(", "or any(", M, "another record through a partner's result"),
    ("and any(matches(CODE, y) for y in named if y)", "", M, "a partner's code through open data"),
    ("[f\"outputs: {x} isn't there\" for x in FIXED if x not in paths]", "[]", M, "no definition.json"),
    ('FIXED = ("definition.json", "facts.json")', 'FIXED = ("definition.json",)', M, "no facts.json"),
    ('if x["path"] in FIXED:', 'if "/" not in x["path"]:', M, "a third file beside them"),
    ("(f\"{OWN}/end.json\" in files) != (key in own_word)", "key in own_word and f\"{OWN}/end.json\" not in files", M, "an end.json, though the ending is Batch's"),
    ("(f\"{OWN}/end.json\" in files) != (key in own_word)", "key not in own_word and f\"{OWN}/end.json\" in files", M, "no end.json, though the ending is its own"),
    ("len(blank) == (3 if x[\"ending\"] == \"unknown\" else 0)", "bool(blank) == (x[\"ending\"] == \"unknown\")", M, "unknown, but with a time"),
    ("len(blank) == (3 if x[\"ending\"] == \"unknown\" else 0)", "x[\"ending\"] != \"unknown\" or len(blank) == 3", M, "Batch's, without a time"),
    ("(\"ended_at\", \"exit_code\", \"preempted\") if", "(\"ended_at\", \"exit_code\") if", M, "Batch's, without a word on preemption"),
    ("need(x[\"ending\"] != \"attempt\" or", "need(True or", M, "its own, and preempted"),
    ("need(x[\"ending\"] != \"batch\" or", "need(True or", M, "Batch's 50001, not preempted"),
    ("(x[\"exit_code\"] == PREEMPTED)", "(x[\"exit_code\"] >= PREEMPTED)", M, "Batch's 50002, preempted"),
    ("CLOCKS if x[\"ending\"] == \"batch\" else datetime.timedelta(0)", "datetime.timedelta(0)", M, "Batch's end 60 s before our start"),
    ("CLOCKS if x[\"ending\"] == \"batch\" else datetime.timedelta(0)", "CLOCKS", M, "its own end 1 s before its start"),
    ("times[start[0]] - times[end[0]] > apart:", "times[start[0]] - times[end[0]] >= apart > start[1:]:" if False else "not apart and times[start[0]] > times[end[0]]:", M, "Batch's end 61 s before our start"),
    ("need(not t[\"differing\"] or m[\"cancellation\"] and", "need(not t[\"differing\"] or", M, "a difference in a job that wasn't cancelled"),
    ("m[\"cancellation\"] and len(t[\"attempts\"]) > 1", "m[\"cancellation\"]", M, "a difference between one attempt and itself"),
    ("need(decimal.Decimal(m[\"cost\"][\"w_wall_usd\"]) <=", "need(True or", M, "W_wall over W"),
    ("need(decimal.Decimal(m[\"cost\"][\"w_wall_usd\"]) <= decimal.Decimal(m[\"cost\"][\"w_usd\"])", "need(m[\"cost\"][\"w_wall_usd\"] <= m[\"cost\"][\"w_usd\"]", M, "W_wall over W, not as text"),
    ("(x[\"outcome\"], x[\"exit_code\"]) != (\"committed\", DISAGREE)", "True", M, "committed, though it disagreed"),
    ("(x[\"outcome\"], x[\"exit_code\"]) != (\"committed\", DISAGREE)", "x[\"exit_code\"] != DISAGREE", M, "an orphan that disagreed"),
]
SOURCE = (ROOT / "jobs/schema/validate.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("n", range(len(BREAKS)), ids=lambda n: f"{n}-{BREAKS[n][3]}")
def test_a_broken_rule_is_noticed(n):
    old, new, kind, name = BREAKS[n]
    assert verdict(kind, name) != verdict(kind, name, broken(old, new))


def broken(old, new):
    assert SOURCE.count(old) == 1, f"{old!r} is in validate.py {SOURCE.count(old)} times"
    m = types.ModuleType("broken_validate")
    m.__file__ = v.__file__                         # it finds its schemas beside it
    exec(compile(SOURCE.replace(old, new), "validate.py", "exec"), m.__dict__)
    return m


def test_a_manifest_that_would_be_refused_is_noticed():
    """If the data use may be missing, as it could before this rule."""
    no_use = broken('pair = ("rights_record", "data_use_entry")', 'pair = ("rights_record",)')
    assert {"restricted, no data use", "open own results, no data use"} <= set(refused_manifests(no_use))
