"""T0-11D: what runs inside a task (plan section 2c; the properties of P-0.6 and P-0.7), offline, on a stand-in for Cloud Storage.
mutations.py breaks each rule on purpose and checks that the test named there notices."""
import copy
import datetime as dt
import json
import random
import re
import subprocess
import sys
import textwrap
import threading
import time
from dataclasses import astuple

import pytest
from conftest import FILES, GIB, RESULTS, ROOT, RULES, T0, Job, Killed, a, definition, f, s, sha, study

CP = "strathe-checkpoints"


def kill_at(job, op, part, nth=1, done=False):
    """The VM disappears at the nth request of this kind whose name has `part`: before it is carried out, or just after."""
    seen = []

    def hook(o, name, after):
        if o == op and part in name and after == done:
            seen.append(name)
            if len(seen) == nth:
                job.store.hook = lambda *_: None
                raise Killed
    job.store.hook = hook


def test_the_example_is_a_definition_that_the_schema_accepts():
    m = definition()["machine"]
    approved = {"machines": {m["type"]: {"vcpu": 4, "memory_bytes": 16 * GIB, "min_cpu_platforms": ["Test Lake"]}}, "max_disk_bytes": 100 * GIB}
    assert f.schema.check_definition(definition(), approved) == []


def test_a_task_runs_and_commits(job):
    assert job.run(1) == s.OK
    c = json.loads(job.store.objects[RESULTS, job.commit(1)])
    assert (c["job_id"], c["task_index"], c["attempt_id"], c["seed"]) == ("pilot-1", 1, job.attempt(1), 7001)
    assert c["files"] == {n: {"sha256": sha(b), "md5": s.hashes(b)["md5"], "size_bytes": len(b)} for n, b in job.outputs(1, 1).items()}
    assert job.store.log[-2:] == [("create", job.commit(1)), ("create", f"results/pilot-1/tasks/1/attempts/{job.attempt(1)}/_attempt/end.json")]


# ---------------------------------------------------------------- P-0.6: inputs

@pytest.mark.parametrize("name", ["ntnu/run1.csv", "pool/one.csv", "pool/deep/two.csv"])
@pytest.mark.parametrize("how", ["changed", "gone"])
def test_a_wrong_or_missing_input_stops_before_computing(job, name, how):
    job.put(name, b"other") if how == "changed" else job.store.objects.pop(("strathe-data-open", name))
    assert job.run(work=lambda t: pytest.fail("the work ran")) == s.INPUT
    assert name in job.said[-1] and not job.store.names("COMPLETE") and job.store.names("end.json")


def test_a_file_that_isnt_declared_stops_before_computing(job):
    job.put("pool/extra.csv", b"5,6")
    assert job.run(work=lambda t: pytest.fail("the work ran")) == s.INPUT and "extra.csv" in job.said[-1]


def test_the_work_gets_exactly_the_declared_inputs(job):
    def work(task):
        one, folder = task.inputs
        assert one.name == "run1.csv" and one.read_bytes() == b"5,6"
        assert {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()} == {"one.csv": b"1,2", "deep/two.csv": b"3,4"}
        study(task)
    assert job.run(work=work) == s.OK


# ---------------------------------------------------------------- P-0.7

def test_a_a_second_write_is_refused_and_changes_nothing(job):
    io = s.Metered(job.store, s.Limits(9, 9, 9, 99, 99))
    io.create(RESULTS, "results/pilot-1/x", b"first")
    for again in (b"second", b"first"):
        with pytest.raises(s.Exists):
            io.create(RESULTS, "results/pilot-1/x", again)
    assert job.store.objects[RESULTS, "results/pilot-1/x"] == b"first"
    assert not [n for n in dir(io) if re.search("delete|overwrite|update|copy|move", n)]


def test_b_a_retry_after_three_files_commits_the_same_bytes(job, tmp_path):
    whole = Job(tmp_path / "whole")
    assert whole.run() == s.OK
    kill_at(job, "create", "trace.bin")
    with pytest.raises(Killed):
        job.run()
    assert [n for n, b in job.outputs(1).items() if b] == FILES[:3] and not job.store.names("COMPLETE")
    before = dict(job.store.objects)
    assert job.run() == s.OK
    assert job.attempt(1) != job.attempt(2) and job.outputs(2) == whole.outputs(1) and None not in job.outputs(2).values()
    assert before.items() <= job.store.objects.items()                        # the first attempt's files are untouched
    assert json.loads(job.store.objects[RESULTS, job.commit()])["attempt_id"] == job.attempt(2)


def test_b_a_stop_at_any_request_is_recovered(tmp_path):
    """The same, with the VM lost before each request in turn, and after each create."""
    whole = Job(tmp_path / "whole")
    whole.run()
    for n in range(len(whole.store.log)):
        for after in (False, True):
            if after and whole.store.log[n][0] != "create":
                continue
            j, seen = Job(tmp_path / f"{n}-{after}"), []

            def hook(op, name, done):
                seen.append(done)
                if len(j.store.log) == n + 1 and done == after:
                    j.store.hook = lambda *_: None
                    raise Killed
            j.store.hook = hook
            with pytest.raises(Killed):
                j.run()
            committed = bool(j.store.names("COMPLETE"))
            assert j.run() == s.OK, (n, after, j.said)
            winner = 1 if committed else 2
            assert j.outputs(winner) == whole.outputs(1), (n, after)
            assert json.loads(j.store.objects[RESULTS, j.commit()])["attempt_id"].endswith(f"{winner:012x}")


def test_c_a_retry_after_the_commit_verifies_and_doesnt_compute(job):
    assert job.run() == s.OK
    before, at = job.store.names(), len(job.store.log)
    assert job.run(work=lambda t: pytest.fail("the work ran")) == s.OK
    assert {n for op, n in job.store.log[at:] if op == "get"} == {job.commit(), *(f"results/pilot-1/tasks/0/attempts/{job.attempt(1)}/{x}" for x in FILES)}
    assert {n.split("/_attempt/")[1] for n in set(job.store.names()) - set(before)} == {"start.json", "end.json"}


@pytest.mark.parametrize("how", ["changed", "gone"])
def test_c_a_damaged_commit_isnt_accepted(job, how):
    job.run()
    key = (RESULTS, f"results/pilot-1/tasks/0/attempts/{job.attempt(1)}/fit.json")
    if how == "changed":
        job.store.objects[key] = b"rot"
    else:
        del job.store.objects[key]
    assert job.run() == s.REFUSED and "fit.json" in job.said[-1]


@pytest.mark.parametrize("change", [{"job_id": "other"}, {"task_index": 1}, {"attempt_id": "../x"}, {"files": {}}, {"seed": None}, None])
def test_c_a_commit_that_isnt_this_tasks_isnt_accepted(job, change):
    job.run()
    c = json.loads(job.store.objects[RESULTS, job.commit()])
    job.store.objects[RESULTS, job.commit()] = b"{" if change is None else json.dumps({**c, **change}).encode()
    assert job.run() == s.REFUSED and "COMPLETE.json isn't this task's" in job.said[-1]


def together(job, works):
    """Runs one attempt for each work at the same time, each on a VM of its own. All have finished computing before any uploads."""
    gate, codes = threading.Barrier(len(works)), [None] * len(works)

    def one(i, work):
        def waits(task):
            work(task)
            gate.wait(20)
        codes[i] = job.run(work=waits, folder=job.tmp / f"vm-{i}")
    threads = [threading.Thread(target=one, args=x) for x in enumerate(works)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    return codes


def test_d_of_attempts_at_once_one_commits_and_the_others_agree(job):
    job.d["max_objects"] = job.d["max_class_a_ops"] = 4000
    assert together(job, [study] * 4) == [s.OK] * 4
    assert sum(x.endswith(": committed") for x in job.said) == 1 and sum("committed first, with the same files" in x for x in job.said) == 3
    assert len(job.store.names("COMPLETE")) == 1


def test_d_attempts_that_differ_are_a_determinism_failure(job):
    def differs(task):
        study(task, save=False)
        (task.out / "fit.json").write_bytes(b"another result")
    codes = together(job, [lambda t: study(t, save=False), differs])
    assert sorted(codes) == [s.OK, s.DISAGREE] and "fit.json" in next(x for x in job.said if "determinism failure" in x)
    with pytest.raises(s.Stop) as e:
        job.finalize()
    assert e.value.code == s.DISAGREE and "fit.json" in str(e.value)


def interrupted(job, after=3):
    """A first attempt that is lost once `after` checkpoints are complete."""
    kill_at(job, "create", ".ckpt.sha256", after, done=True)
    with pytest.raises(Killed):
        job.run()
    return [n for n in job.store.names(".ckpt") if n.endswith(".ckpt")]


def resumed(job, **more):
    """The state that the next attempt gets, and its result."""
    states = []

    def work(task):
        states.append(task.state)
        study(task)
    code = job.run(work=work, **more)
    return states[0] and states[0][:1], code


def test_e_resume_takes_the_highest_valid_checkpoint(job, tmp_path):
    whole = Job(tmp_path / "whole")
    whole.run()
    interrupted(job)
    assert resumed(job) == (b"3", s.OK) and job.outputs(2) == whole.outputs(1)
    assert [re.search(r"seq-(\d+)-.*(\d)\.ckpt$", n).groups() for n in job.store.names(".ckpt") if n.endswith(".ckpt")] == [
        ("1", "1"), ("2", "1"), ("3", "1"), ("4", "2"), ("5", "2"), ("6", "2")]


def test_e_ten_comes_after_nine(job):
    kill_at(job, "create", ".ckpt.sha256", 10, done=True)
    with pytest.raises(Killed):
        job.run(work=lambda t: [t.checkpoint(b"%d" % (i % 10)) for i in range(1, 12)])
    assert resumed(job)[0] == b"0"


@pytest.mark.parametrize("damage", ["checkpoint", "sidecar", "no sidecar"])
def test_e_a_corrupt_checkpoint_is_skipped(job, tmp_path, damage):
    whole = Job(tmp_path / "whole")
    whole.run()
    last = (CP, interrupted(job)[-1])
    side = (CP, last[1] + ".sha256")
    if damage == "checkpoint":
        job.store.objects[last] += b"!"
    elif damage == "sidecar":
        job.store.objects[side] = b"0" * 64 + b"\n"
    else:
        del job.store.objects[side]
    assert resumed(job) == (b"2", s.OK) and job.outputs(2) == whole.outputs(1)
    assert "seq-4-" in job.store.names(f"{2:012x}.ckpt")[0]                   # the number after the highest there, valid or not


@pytest.mark.parametrize("field, value", [("git_sha", "2" * 40), ("seeds", {"job_seed": 8, "task_seed_rule": "philox-6c"}), ("args", [])])
def test_e_a_checkpoint_of_other_code_or_seeds_is_refused(job, field, value):
    interrupted(job)
    job.d[field] = value
    assert resumed(job) == (None, s.OK)


def test_e_a_field_named_in_the_definition_counts(job):
    job.d["checkpoint"]["fingerprint_fields"] = ["region"]
    interrupted(job)
    job.d["region"] = "elsewhere"
    assert resumed(job) == (None, s.OK)
    job.d["checkpoint"]["fingerprint_fields"] = ["regoin"]
    assert job.run(1) == s.REFUSED and "regoin" in job.said[-1]


def test_e_a_checkpoint_of_another_seed_is_refused_whatever_the_fields(job):
    job.d["checkpoint"]["fingerprint_fields"] = ["region"]
    interrupted(job)
    job.d["seeds"]["job_seed"] = 8
    assert resumed(job) == (None, s.OK)


def test_e_a_taken_number_is_followed_by_the_next(job):
    fixed = "20270110T120000Z-01234567-89ab-4cde-8f01-00000000000a"
    io = s.Metered(job.store, s.Limits(99, 99, 99, 0, 9999))
    first, second = (a.Checkpoints(io, job.d, 0, 7000, fixed) for _ in range(2))
    first.save(b"x")
    second.save(b"y")
    assert [n.split("/")[-1][:6] for n in job.store.names(".ckpt.sha256")] == ["seq-1-", "seq-2-"]
    assert first.resume() == b"y"


def test_a_job_without_checkpoints(job):
    job.d.update(checkpoint=None, max_checkpoint_bytes=0)
    assert job.run(work=lambda t: study(t, save=False)) == s.OK and not job.store.names("checkpoints/")
    assert job.run(1) == s.REFUSED                                            # the work asks for one all the same


def test_a_checkpoint_is_due_after_the_interval(job, monkeypatch):
    clock, seen = [100.0], []
    monkeypatch.setattr(a.time, "monotonic", lambda: clock[0])

    def work(task):
        for t in (399.9, 400.0):
            clock[0] = t
            seen.append(task.due())
        task.checkpoint(b"1")
        seen.append(task.due())
        study(task)
    assert job.run(work=work) == s.OK and seen == [False, True, False]


# ---------------------------------------------------------------- seeds

def test_no_job_runs_with_an_unknown_seed_rule(job):
    assert job.run(seed_rules={}) == s.REFUSED and "isn't known" in job.said[-1]
    assert job.store.log == []


def test_the_seed_rule_gives_the_plans_test_values(job):
    """Plan section 2c, A-100. The third value was also worked out without NumPy."""
    assert [a.philox_6c(7, 0), a.philox_6c(7, 1), a.philox_6c(2**70, 12)] == [14934529476159751829, 5183723472611559397, 15968922976529579597]
    assert set(a.SEED_RULES) == {"philox-6c"}
    seeds = []

    def work(task):
        seeds.append(task.seed)
        raise ValueError("no")
    assert [job.run(i, work, seed_rules=None) for i in (0, 0, 1)] == [s.FAILED] * 3
    assert seeds == [14934529476159751829] * 2 + [5183723472611559397] and {type(x) for x in seeds} == {int}


@pytest.mark.parametrize("job_seed, index", [(7.0, 0), (True, 0), (-1, 0), ("7", 0), (7, 0.0), (7, -1)])
def test_the_seed_rule_takes_whole_numbers_only(job_seed, index):
    with pytest.raises(s.Stop) as e:
        a.philox_6c(job_seed, index)
    assert e.value.code == s.REFUSED


def test_a_retry_has_the_same_seed_and_another_task_has_its_own(job):
    seeds = []

    def work(task):
        seeds.append(task.seed)
        raise ValueError("no")
    assert [job.run(i, work) for i in (0, 0, 1)] == [s.FAILED] * 3 and seeds == [7000, 7000, 7001]


# ---------------------------------------------------------------- the deadline

def test_nothing_starts_from_the_deadline_on(job):
    job.end = job.now + dt.timedelta(seconds=1)                               # run() moves the clock by one second
    guard = job.deadline()
    assert job.run(deadline=guard) == s.DEADLINE and job.store.log == [] and guard.timer is None


@pytest.mark.parametrize("where", ["before the work", "at a checkpoint", "at due()", "before the outputs", "before the commit"])
def test_a_task_past_its_deadline_stops(job, where):
    def late():
        job.now = job.end

    def work(task):
        if where == "before the work":
            pytest.fail("the work ran")
        task.checkpoint(b"1")
        if where in ("at a checkpoint", "at due()"):
            late()
            task.checkpoint(b"2") if where == "at a checkpoint" else task.due()
            pytest.fail("the work went on")
        study(task, save=False)
        if where == "before the outputs":
            late()
    if where == "before the work":
        job.store.hook = lambda op, name, done: late() if op == "list" and "checkpoints/" in name else None
    if where == "before the commit":
        job.store.hook = lambda op, name, done: late() if name.endswith("trace.bin") and done else None
    assert job.run(work=work) == s.DEADLINE
    assert not job.store.names("COMPLETE") and len(job.store.names(".ckpt.sha256")) == (where != "before the work")
    assert json.loads(job.store.objects[RESULTS, job.store.names("end.json")[0]])["exit_code"] == s.DEADLINE


def test_the_process_ends_at_the_deadline_even_far_from_a_checkpoint():
    code = textwrap.dedent("""
        import datetime as dt, sys, time
        from services.task import storage as s
        s.Deadline(s.utcnow() + dt.timedelta(seconds=0.5)).arm()
        while True:
            sum(range(1000))
    """)
    began = time.monotonic()
    p = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, timeout=30)
    assert p.returncode == s.DEADLINE and time.monotonic() - began >= 0.5


def test_a_task_arms_the_deadline_and_disarms_it(job):
    killed: list = []
    guard = s.Deadline(job.end, lambda: job.now, killed.append)
    at_work = []
    assert job.run(deadline=guard, work=lambda t: (at_work.append(guard.timer.is_alive()), study(t))) == s.OK
    guard.timer.join(5)
    assert at_work == [True] and guard.timer.interval == pytest.approx(4499) and not guard.timer.is_alive() and not killed


def test_a_deadline_needs_a_time_zone():
    with pytest.raises(s.Stop):
        s.Deadline(dt.datetime(2027, 1, 1))


# ---------------------------------------------------------------- limits

def test_the_shares_of_all_attempts_and_the_finalization_fit_in_the_jobs_limits():
    for n, retries, scale in ((1, 0, 1), (2, 3, 1), (7, 10, 9), (1000, 2, 900)):                     # scale: of what the tasks use
        d = definition()
        d.update(task_count=n, max_retry_count=retries, **{k: d[k] * scale for k in ("max_objects", "max_class_a_ops", "max_class_b_ops", "max_log_bytes")})
        one, runs, (fa, fb) = a.shares(d), n * (retries + 1), a.limits.finalize_requests(d)
        assert min(astuple(one)) > 0
        # the runs of the finalization and one more for the record; the coordinator's four files, with ten tries that fail
        assert one.class_a * runs + (retries + 2) * fa + 14 <= d["max_class_a_ops"] and one.class_b * runs + (retries + 2) * fb + 14 <= d["max_class_b_ops"]
        assert one.objects * runs + 6 <= d["max_objects"] and one.checkpoint_bytes * runs <= d["max_checkpoint_bytes"]
        assert one.output_bytes * runs + d["max_log_bytes"] + len(a.encode(d)) + sum(
            getattr(a.limits, k)(d) for k in ("facts_bytes", "manifest_bytes", "record_bytes")) <= d["max_output_bytes"]
        assert a.log_share(d) * runs + (retries + 1) * 2**16 + (runs + retries + 1) * 2**14 <= d["max_log_bytes"]


@pytest.mark.parametrize("field, share", [("class_a", 13), ("objects", 12), ("class_b", 8), ("checkpoint_bytes", 376), ("output_bytes", 2500)])
def test_a_task_over_a_limit_stops_before_the_request(job, monkeypatch, field, share):
    real = a.shares(job.d)
    monkeypatch.setattr(a, "shares", lambda d: s.Limits(**{**real.__dict__, field: share}))
    if field == "class_b":                                                    # eight are needed, one of them sent before for the definition, and the two of a damaged checkpoint are too many
        job.store.objects[CP, interrupted(job)[-1]] += b"!"
    at, objects = len(job.store.log), len(job.store.objects)
    size = {b: sum(len(v) for (k, _), v in job.store.objects.items() if k == b) for b in (RESULTS, CP)}

    def work(task):
        study(task)
        (task.out / "trace.bin").write_bytes(b"x" * 900)
    assert job.run(work=work, before=1) == s.LIMIT, job.said
    ops = [op for op, _ in job.store.log[at:]]
    used = {"class_a": ops.count("create") + ops.count("list"), "class_b": ops.count("get") + 1, "objects": len(job.store.objects) - objects,
            "output_bytes": sum(len(v) for (k, _), v in job.store.objects.items() if k == RESULTS) - size[RESULTS],
            "checkpoint_bytes": sum(len(v) for (k, _), v in job.store.objects.items() if k == CP) - size[CP]}
    assert used[field] <= share and field in job.said[-1] and not job.store.names("COMPLETE")
    assert len(job.store.names("end.json")) == 1


def test_a_job_whose_limits_are_too_low_never_starts(job):
    job.d["max_objects"] = 93                                                 # (93 - 6) // 8 attempts = 10, and each needs 7 and two checkpoints of 2
    assert job.run() == s.LIMIT and job.store.log == [] and "objects leaves 10 for each of 8 attempts, which need 11" in job.said[-1]
    job.d.update(max_objects=94, max_output_bytes=2**20)
    assert job.run() == s.LIMIT and "output_bytes" in job.said[-1] and job.store.log == []
    job.d.update(max_output_bytes=GIB, max_log_bytes=4 * 2**16 + 12 * 2**14 + 8 * 2**13 - 1)       # four runs of the finalization, 12 of the agent
    assert job.run() == s.LIMIT and "log_bytes leaves 8191" in job.said[-1] and job.store.log == []
    job.d["max_log_bytes"] += 1
    assert job.run(work=lambda t: study(t, save=False)) == s.OK               # study() saves more often than the pilot's runtime says


def test_the_task_and_the_validator_use_the_same_numbers():
    assert a.limits.PAGE == s.PAGE and a.limits.END_RECORD == a.RESERVE.output_bytes and a.shares.__globals__["limits"] is a.limits
    d = definition()
    assert set(a.limits.FIELDS) - {"log_bytes"} == set(s.Limits.__dataclass_fields__)
    assert f.schema.limits.shares(d) == a.limits.shares(d) and f.schema.limits.errors(d) == []


def test_an_attempts_records_fit_in_what_it_needs(job):
    """With the longest seed. The bound on the commit is exact: these two files of one byte have 18 digits less than the largest size."""
    job.d["outputs"]["files"] = ["\u00e9" * 100 + ".bin", "a/b.csv"]

    def work(task):
        (task.out / "a").mkdir()
        [(task.out / x).write_bytes(b"x") for x in job.d["outputs"]["files"]]
    assert job.run(1, work=work, seed_rules={"philox-6c": lambda *_: 2**64 - 1}, cpu=lambda: "\u00e9" * 64) == s.OK
    size = {x: len(job.store.objects[RESULTS, n]) for x in ("COMPLETE", "start", "end") for n in job.store.names(x + ".json")}
    assert a.limits.commit_bytes(job.d) == size["COMPLETE"] + 2 * 18 and size["start"] <= 512 and size["end"] <= 1024


def test_the_log_is_cut_at_the_attempts_share():
    out: list = []
    log = a.CutLog(out.append, 5010)
    for i in range(9):
        assert log.write(b"line %d\nha" % i) == 9
    text = b"".join(out)
    assert text.startswith(b"line 0\nhaline 1\nhaline 2\n") and text.count(b"\n") == len(out) == 4 and b"cut here" in out[-1] and b"5010" in out[-1]
    assert sum(len(a.encode(x.decode())) + a.ENTRY for x in out) <= 5010
    log.write(b"more\n")
    log.close()
    assert len(out) == 4                                                      # nothing after the note, and one note


def test_a_line_without_an_end_isnt_kept_in_memory():
    out: list = []
    log = a.CutLog(out.append, 10**6)
    log.write(b"x" * (3 * a.LINE + 5))
    assert [len(x) for x in out] == [a.LINE + 1] * 3 and log.rest == b"x" * 5


def test_the_limits_say_what_they_keep_back():
    """Written out again for the example: 2 tasks, 3 retries, 4 files, 8 attempts, 3 input files."""
    d, m = definition(), a.limits
    assert m.finalize_requests(d) == (1 + 1 + 10, 2 + 2 * (1 + 4) + 2 * 8 + 10)
    kept, need = m.kept_back(d), m.needed(d)
    assert (kept["class_a"], kept["class_b"], kept["objects"]) == (5 * 12 + 14, 5 * 38 + 14, 6)
    assert kept["log_bytes"] == 4 * 2**16 + (4 + 8) * 2**14 and m.record_bytes(d) == 8192 + 24 and m.facts_bytes(d) > 16384 + 8 * 1024
    assert (need["class_a"], need["class_b"], need["objects"]) == (4 + 3 + 1 + 1 + 4, 1 + 1 + 2 + 3 + 1, 7 + 4)       # 600 s and a checkpoint every 300 s
    assert need["output_bytes"] == 512 + m.commit_bytes(d) + 1024 + 100 and need["log_bytes"] == 8192 and need["checkpoint_bytes"] == 2 * (148 + 40)


def test_every_way_of_writing_keeps_within_the_log(job):
    """Whole lines, pieces of lines, empty lines, and lines longer than one entry: what is passed on is the start of what was written."""
    for seed in range(300):
        r = random.Random(seed)
        out: list = []
        limit, log = r.randrange(2200, 90000), None
        log = a.CutLog(out.append, limit)
        data = b"".join(r.choice((b"\n", b"x" * r.randrange(60), b"y" * r.randrange(40000), b"z\n", b'"' * r.randrange(3000), b"\xff\x00" * r.randrange(3000),
                          "\u00e9\U0001f600".encode() * r.randrange(3000))) for _ in range(r.randrange(60)))
        at = 0
        while at < len(data):
            n = r.choice((1, 100, 50000))
            log.write(data[at:at + n])
            at += n
        log.close()
        assert sum(len(a.encode(x.decode("utf-8", "replace"))) + a.ENTRY for x in out) <= limit and all(len(x) <= a.LINE + 1 and x.count(b"\n") == 1 for x in out)
        passed = b"".join(x.rstrip(b"\n") for x in (out[:-1] if log.cut else out))
        assert data.replace(b"\n", b"").startswith(passed) and (log.cut or passed == data.replace(b"\n", b""))
        assert log.cut == (b"cut here" in b"".join(out[-1:]))
    with pytest.raises(s.Stop):
        a.CutLog(out.append, 1000)


def test_a_stop_is_final_even_if_the_work_catches_it(job, monkeypatch):
    io = s.Metered(job.store, s.Limits(2, 0, 9, 3, 0))
    with pytest.raises(s.Stop):
        io.create(RESULTS, "results/pilot-1/big", b"1234")
    with pytest.raises(s.Stop):
        io.create(RESULTS, "results/pilot-1/small", b"1")
    assert job.store.log == []

    monkeypatch.setattr(a, "shares", lambda d: s.Limits(99, 99, 99, 9999, 10))

    def work(task):
        with pytest.raises(s.Stop):
            task.checkpoint(b"1")
        study(task, save=False)
    assert job.run(work=work) == s.LIMIT and not job.store.names("COMPLETE")


def test_every_try_is_counted_and_reported(job):
    left = [2]

    def hook(op, name, done):
        if op == "create" and name.endswith("fit.json") and not done and left[0]:
            left[0] -= 1
            raise s.Transient("503")
    job.store.hook = hook
    assert job.run() == s.OK and job.slept == [1, 2]
    end = json.loads(job.store.objects[RESULTS, job.store.names("end.json")[0]])
    assert (end["class_a_ops"], end["class_b_ops"]) == (job.store.count("create", "list"), job.store.count("get"))
    assert sum(n.endswith("fit.json") for _, n in job.store.log) == 3


def test_storage_that_keeps_failing_ends_the_task(job):
    def hook(op, name, done):
        if name.endswith("fit.json"):
            raise s.Transient("503")
    job.store.hook = hook
    assert job.run() == s.STORAGE and job.slept == [1, 2, 4, 8] and not job.store.names("COMPLETE")


@pytest.mark.parametrize("how", ["keeps failing", "another md5", "403"])
def test_a_storage_stop_is_final_even_if_the_work_catches_it(job, how):
    real = job.store.create

    def create(bucket, name, data):
        if "seq-1-" not in name:
            return real(bucket, name, data)
        if how == "another md5":
            return "0" * 32
        raise s.Transient("503") if how == "keeps failing" else PermissionError("403")
    job.store.create = create

    def work(task):
        with pytest.raises(s.Stop):
            task.checkpoint(b"1")
        at = len(job.store.log)
        with pytest.raises(s.Stop):
            task.checkpoint(b"2")
        assert len(job.store.log) == at
        study(task, save=False)
    assert job.run(work=work) == s.STORAGE and not job.store.names("COMPLETE") and job.store.names("end.json")


@pytest.mark.parametrize("part", ["start.json", "fit.json", "COMPLETE.json", ".ckpt"])
def test_an_object_whose_answer_was_lost_is_ours(job, part):
    lost = []

    def hook(op, name, done):
        if op == "create" and name.endswith(part) and done and not lost:
            lost.append(name)
            raise s.Transient("connection reset")
    job.store.hook = hook
    assert job.run() == s.OK and lost and job.said[-1].endswith(": committed")


def test_an_object_that_isnt_ours_after_a_lost_answer_is_refused(job):
    def hook(op, name, done):
        if op == "create" and not done:
            job.store.hook = lambda *_: None
            job.store.objects[RESULTS, name] = b"theirs"
            raise s.Transient("connection reset")
    job.store.hook = hook
    with pytest.raises(s.Exists):
        s.Metered(job.store, s.Limits(9, 9, 9, 99, 9), sleep=lambda _: None).create(RESULTS, "results/pilot-1/x", b"ours")


def test_a_download_that_breaks_off_starts_again(job):
    failed, contents = [], []

    def hook(op, name, done):
        if op == "get" and name == "pool/one.csv" and done and not failed:
            failed.append(name)
            raise s.Transient("connection reset")
    job.store.hook = hook
    assert job.run(work=lambda t: (contents.append((t.inputs[1] / "one.csv").read_bytes()), study(t))) == s.OK
    assert failed and contents == [b"1,2"]


def test_a_stored_object_with_another_md5_stops_the_task(job):
    real = job.store.create
    job.store.create = lambda b, n, data: real(b, n, data) if not n.endswith("fit.json") else "0" * 32
    assert job.run() == s.STORAGE and "fit.json" in job.said[-1]


# ---------------------------------------------------------------- exit codes and the work's own failures

def test_batch_never_retries_our_exit_codes():
    schema = json.loads((ROOT / "jobs/schema/job.schema.json").read_text(encoding="utf-8"))
    retried = schema["properties"]["retry_exit_codes"]["items"]["enum"]
    ours = [s.FAILED, s.DEADLINE, s.LIMIT, s.INPUT, s.DISAGREE, s.REFUSED, s.STORAGE]
    assert len(set(ours)) == 7 and all(0 < c < 126 and c not in retried for c in ours)


@pytest.mark.parametrize("error", [ValueError("no"), SystemExit(0), SystemExit(50001), MemoryError()])
def test_work_that_fails_is_never_a_success_or_a_retry(job, error):
    def work(task):
        raise error
    assert job.run(work=work) == s.FAILED and not job.store.names("COMPLETE") and job.store.names("end.json")


@pytest.mark.parametrize("how", ["missing", "extra"])
def test_the_work_must_write_exactly_the_expected_files(job, how):
    def work(task):
        study(task)
        (task.out / "trace.bin").unlink() if how == "missing" else (task.out / "notes.txt").write_text("x")
    assert job.run(work=work) == s.FAILED and not job.store.names("COMPLETE")
    assert ("trace.bin" if how == "missing" else "notes.txt") in job.said[-1] and not job.store.names("fit.json")


def test_an_output_cant_take_the_place_of_the_attempts_records(job):
    job.d["outputs"]["files"] = ["_Attempt/end.json"]
    assert job.run() == s.REFUSED and job.store.log == []


@pytest.mark.parametrize("index", [-1, 2])
def test_a_task_that_the_job_doesnt_have(job, index):
    assert job.run(index) == s.REFUSED and job.store.log == []


def test_the_cpu_model(tmp_path):
    p = tmp_path / "cpuinfo"
    p.write_text("processor\t: 0\nmodel name\t: Test CPU @ 2 GHz\nflags\t: x\n")
    assert a.cpu_model(p) == "Test CPU @ 2 GHz"
    p.write_text("processor\t: 0\n")
    for path in (p, tmp_path / "none"):
        with pytest.raises(s.Stop):
            a.cpu_model(path)


def test_the_attempt_id_is_the_one_the_manifest_wants():
    pattern = f.schema.load_schema("manifest.schema.json")["properties"]["tasks"]["items"]["properties"]["attempts"]["items"]["properties"]["attempt_id"]["pattern"]
    first, second = (a.new_attempt_id(dt.datetime(2027, 1, 10, 7, tzinfo=dt.timezone(dt.timedelta(hours=-5)))) for _ in range(2))
    assert f.schema.matches(pattern, first) and re.fullmatch(a.ATTEMPT_ID, first) and first.startswith("20270110T120000Z-") and first != second


# ---------------------------------------------------------------- the finalization

CANCELLED = {"at": "2027-01-10T12:00:30Z", "reason": "deadline", "uid": "uid-1"}
NONE_LEFT = {"events": [], "dropped": 0, "shortened": 0}


def finished(job):
    """Task 0: a lost attempt, and then a commit. Task 1: a commit, and a retry after it."""
    kill_at(job, "create", "trace.bin")
    with pytest.raises(Killed):
        job.run()
    assert [job.run(), job.run(1), job.run(1)] == [s.OK] * 3


def test_the_manifest_is_accepted_and_the_archive_script_reads_it(job):
    finished(job)
    m = job.finalize()
    raw = job.store.objects[RESULTS, "results/pilot-1/manifest.json"]
    assert f.schema.check_manifest(f.schema.read_manifest(raw), "pilot-1") == [] and json.loads(raw) == m
    sys.path.insert(0, str(ROOT / "scripts"))
    import archive_pull
    read = archive_pull.parse_job_manifest(raw, "pilot-1")
    there = {n[len("results/pilot-1/"):]: sha(job.store.objects[RESULTS, n]) for n in job.store.names("results/pilot-1/") if "manifest" not in n}
    assert read.files.items() <= there.items() and read.records == ["ntnu_ariel"]
    lost = job.attempt(1)
    assert sorted(set(there) - set(read.files)) == [f"tasks/0/attempts/{lost}/{x}" for x in FILES[:3]]      # the orphan's outputs only

    assert [[(x["attempt_id"][-1], x["outcome"], x["exit_code"], x["preempted"], x["ending"]) for x in t["attempts"]] for t in m["tasks"]] == [
        [("1", "orphaned", 50001, True, "batch"), ("2", "committed", 0, False, "attempt")],
        [("3", "committed", 0, False, "attempt"), ("4", "orphaned", 0, False, "attempt")]]
    assert m["tasks"][0]["attempts"][0]["ended_at"] == "2027-01-10T12:00:01Z" and [t["differing"] for t in m["tasks"]] == [[], []]
    assert [t["seed"] for t in m["tasks"]] == [7000, 7001] and m["machine"]["cpu_models"] == ["Test CPU @ 2 GHz"]
    assert [x["sha256"] for x in m["inputs"]] == [sha(b"5,6"), sha(b"1,2"), sha(b"3,4")] and m["data_use_entries"] == ["use-1"]
    assert {x["path"].split("/")[-1]: x["class"] for x in m["outputs"]}["fit.json"] == "C"
    assert (m["started_at"], m["ended_at"]) == ("2027-01-10T12:00:01Z", "2027-01-10T12:01:04Z")


def test_the_requests_in_the_manifest_are_never_too_low(job):
    """With what the bucket doesn't show: a refused finalization, an attempt lost before start.json, and tries that fail at the end."""
    kill_at(job, "create", "start.json")
    with pytest.raises(Killed):
        job.run()
    finished(job)
    job.put("results/pilot-1/notes.txt", b"x", RESULTS)
    refused(job)                                                              # it sends requests, and then finds what isn't the job's
    del job.store.objects[RESULTS, "results/pilot-1/notes.txt"]
    left = [3]

    def hook(op, name, done):
        if op == "create" and name.endswith("manifest.json") and not done and left[0]:
            left[0] -= 1
            raise s.Transient("503")
    job.store.hook = hook
    m, (class_a, class_b), share = job.finalize(), a.limits.finalize_requests(job.d), a.shares(job.d)
    assert left == [0] and len(job.store.names("start.json")) == job.n - 1
    ends = [json.loads(job.store.objects[RESULTS, n]) for n in job.store.names("end.json")]
    # Whole shares: attempt 1 left nothing and 2 no end.json. Batch's list of task 1 has an attempt after a success, so it counts 4, 2 of them unseen,
    # and with attempt 1 that makes 3. Each task may have 4 attempts, and those that neither the bucket nor a list shows may each have tried 5 times to
    # read definition.json, and 5 times to store start.json
    unshown = 4 * job.d["task_count"] - (job.n - 1) - 3
    assert unshown > 0 and min(share.class_a, share.class_b) > 5
    assert m["requests"] == {"class_a_ops": sum(e["class_a_ops"] for e in ends) + 4 * share.class_a + unshown * 5 + 4 * class_a + 14,
                             "class_b_ops": sum(e["class_b_ops"] for e in ends) + 4 * share.class_b + unshown * 5 + 4 * class_b + 14}
    assert job.store.count("create", "list") + 1 <= m["requests"]["class_a_ops"] <= job.d["max_class_a_ops"]
    assert job.store.count("get") <= m["requests"]["class_b_ops"] <= job.d["max_class_b_ops"]


def test_more_requests_than_the_job_may_send_are_refused(job):
    job.run()
    job.run(1)
    assert "finalize_runs" in refused(job, finalize_runs=1)                   # not a fact: a run can't know how many came before it
    key = (RESULTS, job.store.names("end.json")[0])
    end = json.loads(job.store.objects[key])
    job.store.objects[key] = a.encode({**end, "class_a_ops": 1000, "class_b_ops": 1000})
    message = refused(job, s.LIMIT)
    assert "over its own limits" in message and "max_class_a_ops" in message and "max_class_b_ops" in message


def refused(job, code=s.REFUSED, **facts):
    with pytest.raises(s.Stop) as e:
        job.finalize(**facts)
    assert e.value.code == code and not job.store.names("manifest.json")
    return str(e.value)


def test_no_manifest_for_an_incomplete_job(job):
    job.run()
    assert "task 1 isn't complete" in refused(job)
    m = job.finalize(cancellation=CANCELLED)
    assert m["cancellation"] == CANCELLED and [len(t["attempts"]) for t in m["tasks"]] == [1, 0]


def test_no_manifest_when_a_committed_file_is_damaged(job):
    finished(job)
    job.store.objects[RESULTS, f"results/pilot-1/tasks/0/attempts/{job.attempt(2)}/fit.json"] = b"rot"
    # the lost attempt's fit.json was right, but the damage is found first
    assert "doesn't match the SHA-256" in refused(job)


def test_no_manifest_when_a_lost_attempt_had_other_results(job):
    finished(job)
    job.store.objects[RESULTS, f"results/pilot-1/tasks/0/attempts/{job.attempt(1)}/fit.json"] = b"another"
    assert "determinism failure" in refused(job, s.DISAGREE)
    m = job.finalize(cancellation=CANCELLED)                                  # never citable, so it names the difference (platform log, a6de3c2)
    assert [t["differing"] for t in m["tasks"]] == [["fit.json"], []]


def test_a_cancelled_job_names_the_difference_of_a_task_without_a_commit(job):
    job.run(1)
    for value in (b"1", b"2"):
        kill_at(job, "create", "COMPLETE.json")
        with pytest.raises(Killed):
            job.run()
        job.store.objects[RESULTS, f"results/pilot-1/tasks/0/attempts/{job.attempt(job.n)}/trace.bin"] = value
    assert "isn't complete" in refused(job)
    m = job.finalize(cancellation=CANCELLED)
    assert m["tasks"][0]["differing"] == ["trace.bin"] and {x["outcome"] for x in m["tasks"][0]["attempts"]} == {"orphaned"}


# ---------------------------------------------------------------- Batch's list (data log of 27 Dec 2026, 7483dcc)

def ending(job, **facts):
    """What the manifest says of task 0's first attempt, which left no end.json, and the manifest."""
    job.store.objects.pop((RESULTS, "results/pilot-1/manifest.json"), None)
    m = job.finalize(**facts)
    x = m["tasks"][0]["attempts"][0]
    return (x["ending"], x["ended_at"], x["exit_code"], x["preempted"]), m


LOST, NOBODY = ("batch", "2027-01-10T12:00:01Z", 50001, True), ("unknown", None, None, None)


def lost_and_done(job):
    """Task 0: a lost attempt, one that failed on its own account, and a commit. Task 1: a commit. Every ending is in Batch's list."""
    kill_at(job, "create", "trace.bin")
    with pytest.raises(Killed):
        job.run()
    job.now += dt.timedelta(seconds=200)
    assert job.run(work=lambda t: 1 / 0) == s.FAILED
    job.now += dt.timedelta(seconds=200)
    assert [job.run(), job.run(1)] == [s.OK] * 2


def moved(e, seconds):
    at = dt.datetime.strptime(e["eventTime"][:19], "%Y-%m-%dT%H:%M:%S") + dt.timedelta(seconds=seconds)
    return {**e, "eventTime": f"{at:%Y-%m-%dT%H:%M:%S}{e['eventTime'][19:]}"}


def exits(e, code):
    return {**e, "taskExecution": {"exitCode": code}}


# Task 0's list has ASSIGNED, RUNNING and an end for each of its three attempts: places 0 to 8. Each case gives another list, and whether it is used
LISTS = {
    "as it is": (lambda x: x, True),
    "nothing at all": (lambda x: [], False),
    "without ASSIGNED": (lambda x: [e for e in x if e["taskState"] != "ASSIGNED"], True),
    "a state that says nothing of an end": (lambda x: [{**x[0], "taskState": "PENDING"}, *x], True),
    "an event without a state": (lambda x: [{k: v for k, v in x[0].items() if k != "taskState"}, *x], True),
    "a success with its 0 written out": (lambda x: [*x[:8], exits(x[8], 0)], True),
    "times without decimals": (lambda x: [{**e, "eventTime": e["eventTime"][:19] + "Z"} for e in x], True),
    "the decimals count": (lambda x: [*x[:7], {**x[7], "eventTime": x[7]["eventTime"][:19] + ".5Z"}, x[8]], False),
    "out of order": (lambda x: [x[1], x[0], *x[3:6], x[2], *x[6:]], False),
    "something after the success": (lambda x: [*x, x[0] | {"eventTime": x[8]["eventTime"]}], False),
    "a success with another code": (lambda x: [*x[:8], exits(x[8], 1)], False),
    "a success with 50001": (lambda x: [*x[:2], {**x[2], "taskState": "SUCCEEDED"}, *x[3:]], False),
    "the last failed, without a code": (lambda x: [*x[:8], {**x[8], "taskState": "FAILED"}], False),
    "a failure with 0": (lambda x: [*x[:2], exits(x[2], 0), *x[3:]], False),
    "a failure without a code": (lambda x: [*x[:2], {k: v for k, v in x[2].items() if k != "taskExecution"}, *x[3:]], False),
    "a code that is text": (lambda x: [*x[:2], exits(x[2], "50001"), *x[3:]], False),
    "a code that is true": (lambda x: [*x[:2], exits(x[2], True), *x[3:]], False),
    "an execution that is a list": (lambda x: [*x[:2], {**x[2], "taskExecution": []}, *x[3:]], False),
    "an event that is text": (lambda x: ["RUNNING", *x], False),
    "a time that isn't one": (lambda x: [{**x[0], "eventTime": "today"}, *x[1:]], False),
    "a time that is a number": (lambda x: [{**x[0], "eventTime": 5}, *x[1:]], False),
    "a day that isn't one": (lambda x: [{**x[0], "eventTime": "2027-02-30T12:00:00Z"}, *x[1:]], False),
    "an end is missing": (lambda x: [*x[:2], *x[3:]], False),
    "the last end is missing": (lambda x: x[:8], False),
    "a RUNNING is missing": (lambda x: [x[0], *x[2:]], False),
    "a RUNNING twice": (lambda x: [*x[:2], *x[1:]], False),
    "an end twice": (lambda x: [*x[:3], *x[2:]], False),
    "too many ends": (lambda x: [*x[:3] * 3, *x[3:]], False),
    "another code than the attempt's own": (lambda x: [*x[:5], exits(x[5], 7), *x[6:]], False),
    "the VM was lost after the attempt's own end": (lambda x: [*x[:5], exits(x[5], 50006), *x[6:]], True),
    "50000 isn't Batch's own": (lambda x: [*x[:5], exits(x[5], 50000), *x[6:]], False),
    "50007 isn't Batch's own": (lambda x: [*x[:5], exits(x[5], 50007), *x[6:]], False),
    "ended 60 s before our start": (lambda x: [moved(e, -60) if i < 3 else e for i, e in enumerate(x)], True),
    "ended 61 s before our start": (lambda x: [moved(e, -61) if i < 3 else e for i, e in enumerate(x)], False),
    "ended 60 s after the next start": (lambda x: [*x[:2], moved(x[2], 261), *(moved(e, 200) for e in x[3:])], True),
    "ended 61 s after the next start": (lambda x: [*x[:2], moved(x[2], 262), *(moved(e, 200) for e in x[3:])], False),
}


@pytest.mark.parametrize("name", LISTS)
def test_batchs_list_is_used_only_if_it_holds_together(job, name):
    """Otherwise the ending is unknown, the finished work stays, and the count of attempts is the most that the job allows."""
    lost_and_done(job)
    change, used = LISTS[name]
    events = {**job.events, 0: change(job.events[0])}
    job.now += dt.timedelta(seconds=300)
    said, m = ending(job, events=events)
    assert said[0] == ("batch" if used else "unknown") and (said[2:] == LOST[2:] if used else said == NOBODY)
    assert [x["ending"] for x in m["tasks"][0]["attempts"][1:]] == ["attempt"] * 2 and m["tasks"][0]["attempts"][1]["exit_code"] == s.FAILED
    assert len([x for x in m["outputs"] if x["path"].endswith("COMPLETE.json")]) == 2
    right = job.finalize_again()["requests"]
    share = a.shares(job.d)
    assert m["requests"]["class_a_ops"] - right["class_a_ops"] == (0 if used else share.class_a - 5)        # 4 may have run, and 3 are known
    assert m["requests"]["class_b_ops"] - right["class_b_ops"] == (0 if used else share.class_b - 5)


def history(rng):
    """A made-up task: the true end of each attempt, Batch's list of it, and what the bucket shows of the attempts that left a start.json."""
    now, true, ours = T0, [], []
    events: list = []
    for k in range(rng.randint(1, 4)):
        now += dt.timedelta(seconds=rng.randint(1, 400))
        begin = now + dt.timedelta(seconds=rng.randint(-25, 25))              # our clock isn't Batch's
        events.append({"eventTime": f"{now:%Y-%m-%dT%H:%M:%SZ}", "taskState": "RUNNING"})
        now += dt.timedelta(seconds=rng.randint(30, 3000))
        code = rng.choice([0, 1, 43, 50001, 50001, 50002])
        events.append({"eventTime": f"{now:%Y-%m-%dT%H:%M:%SZ}", "taskState": "FAILED" if code else "SUCCEEDED"} | ({"taskExecution": {"exitCode": code}} if code else {}))
        true.append((now.replace(tzinfo=None), code))
        if rng.random() < .85:
            ours.append({"started_at": f"{begin:%Y-%m-%dT%H:%M:%SZ}", "batch_attempt": k, "exit_code": code if code < 50000 and rng.random() < .8 else None})
        if code == 0:
            break
    return true, events, ours, (now + dt.timedelta(seconds=60)).replace(tzinfo=None)


def test_a_whole_list_always_gives_the_true_endings():
    """2,000 made-up tasks (seed 5), whose true endings are known."""
    rng, d = random.Random(5), definition()
    for _ in range(2000):
        true, events, ours, now = history(rng)
        assert f._ends(d, {"events": events, "dropped": 0}, ours, now) == (true, len(true))


def test_batchs_last_end_isnt_after_the_finalization(job):
    lost_and_done(job)
    done = job.now + dt.timedelta(seconds=60)                                 # finalize() moves the clock by 60 s, and task 0 ended 1 s before now
    for late, used in ((60, True), (61, False)):
        job.now = done - dt.timedelta(seconds=60)
        events = {**job.events, 0: [*job.events[0][:8], moved(job.events[0][8], 61 + late)]}
        assert (ending(job, events=events)[0] == LOST) == used


def test_a_list_with_events_left_out_isnt_used(job):
    lost_and_done(job)
    facts = job.facts()
    facts["batch"][0]["dropped"] = 1
    job.now += dt.timedelta(seconds=60)
    job.fixed(facts)
    assert job.last()["tasks"][0]["attempts"][0]["ending"] == "unknown"


@pytest.mark.parametrize("numbers, used", [((0, 1, 2), True), ((None, 1, 2), False), ((0, None, 2), True), ((0, 1, None), True), ((None,) * 3, False), ((0, 0, 1), False),
                                           ((0, 1, 1), False), ((1, 0, 2), False), ((0, 1, 3), False), ((0, 2, 1), False)])
def test_an_attempt_is_matched_by_batchs_number_only(job, numbers, used):
    """`used`: the lost attempt gets its ending. A number that is there twice, or beyond the list, spoils the list for the whole task."""
    lost_and_done(job)
    for n, number in enumerate(numbers, 1):
        key = (RESULTS, f"results/pilot-1/tasks/0/attempts/{job.attempt(n)}/_attempt/start.json")
        job.store.objects[key] = a.encode({**json.loads(job.store.objects[key]), "batch_attempt": number})
    assert ending(job)[0] == (LOST if used else NOBODY)


def test_an_attempt_that_left_nothing_is_counted_from_batchs_list(job):
    kill_at(job, "create", "start.json")
    with pytest.raises(Killed):
        job.run()
    assert [job.run(), job.run(1)] == [s.OK] * 2
    m, share = job.finalize(), a.shares(job.d)
    ends = [json.loads(job.store.objects[RESULTS, n]) for n in job.store.names("end.json")]
    class_a, _ = a.limits.finalize_requests(job.d)
    assert m["requests"]["class_a_ops"] == sum(e["class_a_ops"] for e in ends) + share.class_a + 5 * 5 + 4 * class_a + 14 and len(m["tasks"][0]["attempts"]) == 1


def test_a_list_shorter_than_what_we_saw_isnt_used(job):
    """The attempts have no numbers, so only their count tells that Batch's list lacks one."""
    lost_and_done(job)
    for n in (1, 2, 3):
        key = (RESULTS, f"results/pilot-1/tasks/0/attempts/{job.attempt(n)}/_attempt/start.json")
        job.store.objects[key] = a.encode({**json.loads(job.store.objects[key]), "batch_attempt": None})
    whole = ending(job)[1]["requests"]
    short = ending(job, events={**job.events, 0: job.events[0][3:]})[1]["requests"]
    share = a.shares(job.d)                                                   # the whole list counts 3 attempts, the short one can't, so it counts 4
    assert (short["class_a_ops"] - whole["class_a_ops"], short["class_b_ops"] - whole["class_b_ops"]) == (share.class_a - 5, share.class_b - 5)


@pytest.mark.parametrize("listed", ["whole", "without the last attempt", "empty"])
@pytest.mark.parametrize("tries", [1, 5])
def test_no_list_hides_the_requests_of_attempts_that_left_nothing(job, listed, tries):
    """The job was cancelled. All 4 attempts of task 0 were lost before start.json was stored, after 1 or 5 tries. `[]` also stands for a list
    that isn't known (limits.facts_file()), and it looks like a task that never started. (Statistician, 9954684.)"""
    job.run(1)
    known, before = job.store.count("create", "list"), job.store.count("create")
    for _ in range(4):
        left = [tries]

        def hook(op, name, done):
            if op == "create" and name.endswith("start.json") and not done:
                left[0] -= 1
                if not left[0]:
                    raise Killed
                raise s.Transient("503")
        job.store.hook = hook
        with pytest.raises(Killed):
            job.run()
        job.store.hook = lambda *_: None
    assert job.store.count("create") - before == 4 * tries and len(job.store.names("start.json")) == 1
    events = {"whole": job.events[0], "without the last attempt": job.events[0][:-3], "empty": []}[listed]
    m, share, (class_a, class_b) = job.finalize(cancellation=CANCELLED, events={**job.events, 0: events}), a.shares(job.d), a.limits.finalize_requests(job.d)
    end = json.loads(job.store.objects[RESULTS, job.store.names("end.json")[0]])
    shown = {"whole": 4, "without the last attempt": 3, "empty": 0}[listed]
    assert m["tasks"][0]["attempts"] == []
    assert m["requests"]["class_a_ops"] - 4 * class_a - 14 == known + shown * share.class_a + (4 - shown + 3) * 5 >= known + 4 * tries
    assert m["requests"]["class_b_ops"] - 4 * class_b - 14 == end["class_b_ops"] + shown * share.class_b + (4 - shown + 3) * 5
    assert m["requests"]["class_a_ops"] <= job.d["max_class_a_ops"] and m["requests"]["class_b_ops"] <= job.d["max_class_b_ops"]


def test_an_attempts_tries_stay_within_its_share(job, monkeypatch):
    """The meter stops an attempt at its share, so where a share is smaller than the tries it is what counts. Then every attempt counts whole."""
    job.run(1)
    whole = job.finalize(cancellation=CANCELLED, events={**job.events, 0: []})["requests"]
    for kind in ("class_a", "class_b"):
        share = getattr(a.shares(job.d), kind)
        for tries, each in ((share - 1, share - 1), (share, share), (share + 1, share), (10**6, share)):
            monkeypatch.setattr(f, "TRIES", tries)
            assert job.finalize_again(cancellation=CANCELLED, events={**job.events, 0: []})["requests"][f"{kind}_ops"] - whole[f"{kind}_ops"] == 7 * (each - 5)


def lost(job, times, number=None):
    """Task 1 is done, and task 0 lost this many attempts, a second apart. With `number`, each says that it is this one."""
    job.run(1)
    for _ in range(times):
        kill_at(job, "create", "trace.bin")
        with pytest.raises(Killed):
            job.run(environ={} if number is None else {"BATCH_TASK_RETRY_ATTEMPT": str(number)})


def test_two_attempts_with_one_number_spoil_the_list(job):
    """So close together that no time tells them apart."""
    lost(job, 2, number=0)
    assert ending(job, cancellation=CANCELLED)[0] == NOBODY


@pytest.mark.parametrize("apart, used", [(0, False), (1, True)])
def test_an_end_that_is_listed_twice_spoils_the_list(job, apart, used):
    """Attempt 2 was lost before its start.json, so nothing else tells that its end in the list is attempt 1's again."""
    lost(job, 1, number=0)
    first = [moved(e, -30) for e in job.events[0]]
    extra = moved(first[2], apart)
    assert (ending(job, cancellation=CANCELLED, events={**job.events, 0: [*first, extra]})[0][0] == "batch") == used


@pytest.mark.parametrize("more, used", [(0, True), (3, True), (4, False)])
def test_a_list_with_more_ends_than_attempts_are_allowed_isnt_used(job, more, used):
    """3 retries, so 4 ends at most. The others left nothing in the bucket."""
    lost(job, 1, number=0)
    said, _ = ending(job, cancellation=CANCELLED, events={**job.events, 0: job.events[0] * (1 + more)})
    assert said[0] == ("batch" if used else "unknown")


@pytest.mark.parametrize("runs, used", [(0, True), (1, True), (2, False)])
def test_an_attempt_that_we_didnt_see_has_no_two_runs_either(job, runs, used):
    lost(job, 1, number=0)
    _, run, end = job.events[0]
    assert (ending(job, cancellation=CANCELLED, events={**job.events, 0: [*job.events[0], *[run] * runs, moved(end, 1)]})[0][0] == "batch") == used


def test_a_run_that_stops_at_running_counts_as_started(job):
    """One attempt was lost, and a second is listed as RUNNING without an end, and left nothing in the bucket."""
    kill_at(job, "create", "trace.bin")
    with pytest.raises(Killed):
        job.run()
    job.run(1)
    m = job.finalize(cancellation=CANCELLED)
    job.event(0, "RUNNING")
    n = job.finalize_again(cancellation=CANCELLED)
    assert n["requests"]["class_a_ops"] - m["requests"]["class_a_ops"] == a.shares(job.d).class_a - 5            # a whole share instead of the tries
    assert n["tasks"][0]["attempts"][0]["ending"] == "batch"


def test_an_attempt_that_batch_never_saw_the_end_of_is_unknown(job):
    """The job was cancelled, and the list of the last attempt stops at RUNNING. It counts as started."""
    job.run(1)
    kill_at(job, "create", "trace.bin")
    with pytest.raises(Killed):
        job.run()
    job.events[0].pop()
    said, m = ending(job, cancellation=CANCELLED)
    assert said == NOBODY and m["tasks"][1]["attempts"][0]["ending"] == "attempt"


@pytest.mark.parametrize("value, number", [("0", 0), ("3", 3), ("4", None), ("-1", None), ("", None), ("01", None), ("1.0", None), (" 1", None), ("\u0661", None), ("1\n", None), (None, None)])
def test_the_start_record_has_batchs_number(job, value, number):
    """The example allows 3 retries. Without a usable number the work goes on all the same."""
    assert job.run(environ={} if value is None else {"BATCH_TASK_RETRY_ATTEMPT": value}) == s.OK
    record = json.loads(job.store.objects[RESULTS, job.store.names("start.json")[0]])
    assert record["batch_attempt"] == number and set(record) == {"started_at", "cpu_model", "batch_attempt"}


def test_the_start_record_fits_in_what_is_kept_back():
    name = "\U0001f600" * 16                                                  # 64 bytes, which is all that Linux keeps, at their longest in JSON
    assert len(a.encode({"started_at": "2027-01-10T12:00:01Z", "cpu_model": name, "batch_attempt": 10})) <= a.limits.START_RECORD


def test_the_facts_never_take_more_than_is_kept_back(job):
    """The longest events, more of them than there is room for, and the longest reason."""
    d, m = job.d, a.limits
    long = {"type": "STATUS_CHANGED", "description": "\U0001f600" * 5000, "eventTime": "2027-01-10T12:00:01.123456789Z", "taskState": "FAILED", "taskExecution": {"exitCode": 50001}}
    facts = {**job.facts(cancellation={**CANCELLED, "reason": "\U0001f600" * 5000}), "registry_codes": ["partner_a_" + "x" * 50] * 20}
    del facts["batch"]
    raw = m.facts_file(d, facts, [[long] * 40] * 2)
    got = json.loads(raw)
    assert len(raw) <= m.facts_bytes(d) and len(got["cancellation"]["reason"]) == 1000 and got["cancellation"]["reason"].endswith("...")
    for x in got["batch"]:
        assert (len(x["events"]), x["dropped"], x["shortened"]) == (32, 8, 32)
        for e in x["events"]:
            assert 1024 - 12 < len(m.encode(e)) <= 1024 and {**e, "description": 0} == {**long, "description": 0} and str(long["description"]).startswith(e["description"])
    whole = [{**long, "description": "short", "more": 1}]
    assert m.batch_events(d, whole) == {"events": whole, "dropped": 0, "shortened": 0}      # as it is, with what we don't know
    assert m.batch_events(d, [{**long, "taskState": "x" * 2000}]) == {"events": [], "dropped": 1, "shortened": 0}
    assert m.batch_events(d, [{**whole[0], "more": "x" * 2000}])["events"] == [{**long, "description": "short"}]
    wrong: list = [([[]], {}), ([[]] * 3, {}), ([[]] * 2, {"uv_lock_sha256": "x" * 100000})]
    for events, more in wrong:
        with pytest.raises(ValueError):
            m.facts_file(d, {**facts, **more}, events)


def test_the_codes_of_our_own_earlier_results_are_in_the_manifest(job):
    """A finished job never names fewer partners than its definition's codes. An input of open data alone can't bring one."""
    job.run()
    job.run(1)
    assert "data_rights_record_ids" in refused(job, registry_codes=["partner_b_pool"])
    job.d["inputs"][0]["rights_record"] = "partner_a_flights"
    assert job.finalize(registry_codes=["partner_b_pool", "partner_a_flights"])["data_rights_record_ids"] == ["ntnu_ariel", "partner_a_flights", "partner_b_pool"]


# ---------------------------------------------------------------- the two fixed files

def ready(job):
    job.run()
    job.run(1)
    job.now += dt.timedelta(seconds=60)
    job.fixed(job.facts())


def stopped(job, code=s.REFUSED, **more):
    with pytest.raises(s.Stop) as e:
        job.last(**more)
    assert e.value.code == code and not job.store.names("/manifest.json")
    return str(e.value)


@pytest.mark.parametrize("name", ["definition.json", "facts.json"])
def test_a_fixed_file_that_is_missing_or_unreadable_is_refused(job, name):
    ready(job)
    key = (RESULTS, f"results/pilot-1/{name}")
    good = job.store.objects.pop(key)
    assert f"{name} isn't there" in stopped(job)
    for bad in (b"", b"[]", b"{", good[:-3], b'{"a": 1, "a": 1}', b"\xff"):
        job.store.objects[key] = bad
        assert name in stopped(job), bad
    job.store.objects[key] = good
    m = job.last()
    assert {x["path"]: (x["sha256"], x["class"]) for x in m["outputs"] if x["path"] == name} == {name: (sha(good), "B")}


def test_the_definition_is_the_jobs_own_and_the_one_of_the_facts(job):
    ready(job)
    key = (RESULTS, "results/pilot-1/definition.json")
    good = job.store.objects[key]
    for change, why in (({"purpose": "Another"}, "facts.job_definition_sha256"), ({"task_count": 0}, "task_count"), ({"more": 1}, "more"),
                        ({"labels": {**job.d["labels"], "job_id": "pilot-2"}}, "another job's"), ({"outputs": {**job.d["outputs"], "prefix": "results/pilot-2/"}}, "another job's")):
        job.store.objects[key] = a.encode({**job.d, **change})
        assert why in stopped(job)
    job.store.objects[key] = json.dumps(job.d, indent=1).encode()             # another layout is the same definition
    job.last()
    sys.path.insert(0, str(ROOT))
    from services.coordinator.reservations import definition_sha256
    assert definition_sha256(job.d) == json.loads(job.store.objects[RESULTS, "results/pilot-1/facts.json"])["job_definition_sha256"]
    assert good == a.encode(job.d)


def test_nothing_is_finalized_beside_the_record_of_no_manifest(job):
    ready(job)
    job.last()
    job.put("results/pilot-1/NO_MANIFEST.json", b"{}", RESULTS)
    for _ in range(2):                                                        # with a manifest beside it (A-102 d), and without
        with pytest.raises(s.Stop) as e:
            job.last()
        assert e.value.code == s.REFUSED and "NO_MANIFEST.json says" in str(e.value)
        job.store.objects.pop((RESULTS, "results/pilot-1/manifest.json"), None)
    assert not job.store.names("/manifest.json")


def test_no_manifest_for_what_shouldnt_be_there(job):
    job.run()
    job.run(1)
    for name in ("results/pilot-1/notes.txt", f"results/pilot-1/tasks/2/attempts/{job.attempt(1)}/fit.json"):
        job.put(name, b"x", RESULTS)
        assert name in refused(job)
        del job.store.objects[RESULTS, name]
    start = next(n for n in job.store.names("start.json"))
    good = job.store.objects.pop((RESULTS, start))
    assert "start.json isn't there" in refused(job)
    job.put(start, b"{}", RESULTS)
    assert "isn't readable" in refused(job)
    job.put(start, good, RESULTS)
    assert "facts" in refused(job, extra=1) and "classes" in refused(job, classes={"fit.json": "C"})
    commit = json.loads(job.store.objects[RESULTS, job.commit()])
    job.put(job.commit(), json.dumps({**commit, "seed": 1}).encode(), RESULTS)
    assert "seed" in refused(job)


def test_no_manifest_that_the_validator_refuses(job):
    job.run()
    job.run(1)
    assert "approval" in refused(job, project="strathe-studies")


def test_no_manifest_for_a_job_over_its_own_limits(job):
    job.run()
    job.run(1)
    at = len(job.store.names("results/")) + 3                                 # the log export, and the two fixed files, are added by finalize()
    job.d["max_objects"] = at + 2                                             # manifest.json, and what may still come: a log and a record
    assert "max_objects" in refused(job, s.LIMIT)
    job.d["max_objects"] = 400
    size = sum(len(v) for (b, _), v in job.store.objects.items() if b == RESULTS)
    job.d["max_output_bytes"] = size + 2**20 + a.limits.record_bytes(job.d)   # and manifest.json has no room
    assert "max_output_bytes" in refused(job, s.LIMIT)
    job.d["max_output_bytes"] = GIB
    job.d["max_log_bytes"] = 2
    assert "max_log_bytes" in refused(job, s.LIMIT)


def test_the_jobs_own_log_leaves_room_for_the_finalizations(job):
    """The export stops at job_log_bytes(), and exactly that many bytes are still accepted."""
    job.run()
    job.run(1)
    job.d["max_log_bytes"] = 4 * 2**16 + 12 * 2**14 + 8 * 2**13                 # the least that validate.py takes: 65,536 for the attempts' text,
    most = a.limits.job_log_bytes(job.d)
    assert most == 8 * 2**14 + 8 * 2**13                                        # and what Batch's agent writes about them
    for size, fits in ((most + 1, False), (most, True)):
        job.log = b"x" * size
        if fits:
            assert job.finalize()["logs"][0]["size_bytes"] == size
        else:
            assert "max_log_bytes" in refused(job, s.LIMIT)


def test_an_attempt_has_room_for_the_checkpoints_that_its_runtime_gives(job, monkeypatch):
    """With exactly what needed() asks for, every checkpoint is saved, and one more isn't. One is asked for even if the interval is longer."""
    for runtime, interval, n in ((600, 300, 2), (899, 300, 2), (900, 300, 3), (10, 300, 1)):
        job.d["resource_gate"]["runtime_per_task"], job.d["checkpoint"]["interval"] = runtime, interval
        need = a.needed(job.d)
        least(job, monkeypatch, checkpoint_bytes=need.checkpoint_bytes)
        assert a.limits.checkpoints_of(job.d) == n and need.checkpoint_bytes == (148 + 40) * n
        at = len(job.store.names(".ckpt"))

        def work(task, n=n):
            [task.checkpoint(b"s" * 40) for _ in range(n)]
            study(task, save=False)
        assert job.run(work=work) == s.OK, job.said
        assert len(job.store.names(".ckpt")) == at + 2 * n
        assert sum(len(v) for (b, k), v in job.store.objects.items() if b == CP) == need.checkpoint_bytes
        job.store.objects = {k: v for k, v in job.store.objects.items() if k[0] not in (RESULTS, CP)}
    job.d["checkpoint"] = None
    assert a.limits.checkpoints_of(job.d) == a.needed(job.d).checkpoint_bytes == 0


def test_a_ci_job_keeps_its_checkpoints_in_its_own_bucket(job):
    """T1 uses strathe-checkpoints-ci for writing and for going on; the other tiers use strathe-checkpoints (A-103 b)."""
    ci = "strathe-checkpoints-ci"
    for tier, mine, other in (("T1", ci, CP), ("T3", CP, ci)):
        job.d["tier"], job.store.objects = tier, {k: v for k, v in job.store.objects.items() if k[0] not in (RESULTS, CP, ci)}
        job.store.own = ((RESULTS, "results/pilot-1/"), (mine, "checkpoints/pilot-1/"))
        with pytest.raises(Killed):
            kill_at(job, "create", ".ckpt.sha256", done=True)
            job.run(work=lambda t: t.checkpoint(b"half"))
        job.store.hook = lambda *_: None
        states: list = []

        def work(task, states=states):
            states.append(task.state)
            task.state = None                                                 # study() would read a number from it
            study(task, save=False)
        assert job.run(work=work) == s.OK, job.said
        assert states == [b"half"] and not [k for k in job.store.objects if k[0] == other] and [k for k in job.store.objects if k[0] == mine]


def test_no_manifest_with_more_logs_than_the_limits_keep_back(job):
    """manifest.requests would no longer be an upper bound (platform log, a6de3c2)."""
    job.run()
    job.run(1)
    job.put("results/pilot-1/logs/more.jsonl", b"{}\n", RESULTS)
    logs = job.facts()["logs"]
    assert "2 files" in refused(job, logs=[*logs, {**logs[0], "path": "logs/more.jsonl"}])


def test_the_manifest_is_created_once(job):
    job.run()
    job.run(1)
    first = job.finalize()
    raw, at = job.store.objects[RESULTS, "results/pilot-1/manifest.json"], len(job.store.log)
    assert job.finalize() == first and "create" not in {op for op, _ in job.store.log[at:]}
    del job.store.objects[RESULTS, "results/pilot-1/manifest.json"]

    def hook(op, name, done):                                                 # another finalization is a moment earlier
        if op == "create" and not done:
            job.store.objects[RESULTS, "results/pilot-1/manifest.json"] = raw
    job.store.hook = hook
    assert job.finalize() == first
    job.store.hook = lambda *_: None
    job.store.objects[RESULTS, "results/pilot-1/manifest.json"] = raw.replace(b'"pilot-1"', b'"pilot-2"')
    with pytest.raises(s.Stop):
        job.finalize()


def test_the_finalization_fits_in_what_is_kept_back_for_it(job):
    """The most that a job can leave: every attempt used, and each lost one with its records."""
    job.d.update(task_count=2, max_retry_count=3)
    for i in (0, 1):
        for _ in range(3):
            assert job.run(i, work=lambda t: 1 / 0) == s.FAILED
        assert job.run(i) == s.OK
    job.store.page = 1000
    at = len(job.store.log)
    job.finalize()
    ops = [op for op, _ in job.store.log[at:]]
    class_a, class_b = a.limits.finalize_requests(job.d)
    assert ops.count("get") == class_b - a.limits.SPARE and len(ops) - ops.count("get") <= class_a - a.limits.SPARE
    assert len(job.store.objects[RESULTS, "results/pilot-1/manifest.json"]) <= a.limits.manifest_bytes(job.d)


# ---------------------------------------------------------------- the break hunts of 27 Dec 2026

def least(job, monkeypatch, **more):
    """Each attempt gets exactly what needed() asks for, and enough bytes."""
    share = s.Limits(**{**a.needed(job.d).__dict__, "output_bytes": 10**6, "checkpoint_bytes": 10**6, **more})
    monkeypatch.setattr(a, "shares", lambda d: share)


@pytest.mark.parametrize("outputs", [1, 2, 5, 30])
@pytest.mark.parametrize("inputs", [0, 1, 4])
@pytest.mark.parametrize("checkpoint", [False, True])
def test_what_an_attempt_needs_is_enough_for_every_way_through(job, monkeypatch, outputs, inputs, checkpoint):
    """An attempt that computes from a checkpoint and loses the race, and a retry after the commit. Each has read its definition before."""
    job.d["outputs"]["files"] = [f"{i}.bin" for i in range(outputs)]
    job.d["inputs"] = [{**job.d["inputs"][0], "uri": f"gs://strathe-data-open/pool/{i}"} for i in range(inputs)]
    for i in range(inputs):
        job.put(f"pool/{i}", b"5,6")

    def work(task):
        [(task.out / x).write_bytes(b"x") for x in job.d["outputs"]["files"]]
    if checkpoint:
        with pytest.raises(Killed):
            kill_at(job, "create", ".ckpt.sha256", done=True)
            job.run(work=lambda t: t.checkpoint(b"1"))
    else:
        job.d["checkpoint"] = None
    least(job, monkeypatch)

    def rival(task):
        assert (task.state is not None) == checkpoint
        assert job.run(work=work, folder=job.tmp / "vm-2", before=1) == s.OK
        work(task)
    assert job.run(work=rival, before=1) == s.OK and "committed first, with the same files" in job.said[-1], job.said
    assert job.run(work=lambda t: pytest.fail("the work ran"), before=1) == s.OK, job.said


@pytest.mark.parametrize("n, pages", [(None, 0), (0, 1), (1, 1), (1000, 1), (1001, 2), (2500, 3)])
def test_each_page_of_a_folders_listing_is_counted(job, monkeypatch, n, pages):
    job.d["inputs"][1]["files"] = [{"path": f"{i}.csv", "sha256": sha(b"1")} for i in range(n or 0)]
    for name in ("one.csv", "deep/two.csv"):
        del job.store.objects["strathe-data-open", f"pool/{name}"]
    for i in range(n or 0):
        job.put(f"pool/{i}.csv", b"1")
    if n is None:
        job.d["inputs"].pop()
    job.store.page = 1000
    assert a.needed(job.d).class_a == 4 + 3 + pages + 1 + 2 * 2
    least(job, monkeypatch)
    at = len(job.store.log)

    def work(task):
        [task.checkpoint(b"1") for _ in range(2)]
        study(task, save=False)
    assert job.run(work=work) == s.OK, job.said
    assert sum(op != "get" for op, _ in job.store.log[at:]) == a.needed(job.d).class_a


@pytest.mark.parametrize("code", [0, 1, 40, 41, 45, 50001, None])
def test_the_work_cant_choose_the_exit_code(job, code):
    def work(task):
        raise s.Stop(code, "mine")
    assert job.run(work=work) == s.FAILED and "mine" in job.said[-1] and not job.store.names("COMPLETE")
    assert json.loads(job.store.objects[RESULTS, job.store.names("end.json")[0]])["exit_code"] == s.FAILED


@pytest.mark.parametrize("why, code", [("limit", s.LIMIT), ("deadline", s.DEADLINE), ("storage", s.STORAGE)])
def test_a_real_stop_keeps_its_code_whatever_the_work_makes_of_it(job, monkeypatch, why, code):
    real = a.shares(job.d)
    if why == "limit":
        monkeypatch.setattr(a, "shares", lambda d: s.Limits(**{**real.__dict__, "checkpoint_bytes": 2 * 188}))

    def work(task):
        if why == "deadline":
            job.now = job.end
        if why == "storage":
            job.store.hook = lambda op, name, done: (_ for _ in ()).throw(s.Transient("503")) if "ckpt" in name else None
        try:
            task.checkpoint(b"1" * 400)
        except s.Stop:
            raise s.Stop(0, "all is well") from None
    assert job.run(work=work) == code and not job.store.names("COMPLETE")


def test_exit_0_needs_a_commit_even_if_the_work_changes_a_real_stop(job, monkeypatch):
    real = a.shares(job.d)
    monkeypatch.setattr(a, "shares", lambda d: s.Limits(**{**real.__dict__, "checkpoint_bytes": 2 * 188}))

    def work(task):
        try:
            task.checkpoint(b"1" * 400)
        except s.Stop as e:
            e.code = 0
            raise
    assert job.run(work=work) == s.FAILED and not job.store.names("COMPLETE")


def test_an_interrupt_from_the_work_leaves_its_record(job):
    def work(task):
        raise KeyboardInterrupt
    try:
        code = job.run(work=work)
    except KeyboardInterrupt:                                                 # which would end pytest too
        code = None
    assert code == s.FAILED and job.store.names("end.json")


def test_a_retry_refuses_a_commit_with_another_seed(job):
    assert job.run() == s.OK
    job.d["seeds"]["job_seed"] = 8
    assert job.run(work=lambda t: pytest.fail("the work ran")) == s.DISAGREE and "seed 7000, not 8000" in job.said[-1]


@pytest.mark.parametrize("how, code", [("commits", s.OK), ("fails", s.FAILED), ("is late", s.DEADLINE)])
def test_a_last_record_that_hangs_doesnt_keep_the_process(job, monkeypatch, how, code):
    """The clock is real here: end.json hangs, and the process is ended with the attempt's own exit code."""
    monkeypatch.setattr(s, "LAST_REQUEST", 0.3)
    ended, killed = threading.Event(), []
    guard = s.Deadline(job.end, lambda: job.now, lambda c: (killed.append(c), ended.set()))

    def hook(op, name, done):
        if name.endswith("end.json") and not done:
            assert guard.last_timer.interval == 0.3 and ended.wait(20)
    job.store.hook = hook

    def work(task):
        if how == "fails":
            raise ValueError("no")
        if how == "is late":
            job.now = job.end
        study(task)
    assert job.run(work=work, deadline=guard) == code and killed == [code]


def test_nothing_ends_the_process_once_the_last_record_is_written(job, monkeypatch):
    monkeypatch.setattr(s, "LAST_REQUEST", 0.2)
    killed: list = []
    guard = s.Deadline(job.end, lambda: job.now, killed.append)
    assert job.run(deadline=guard) == s.OK
    guard.last_timer.join(5)
    time.sleep(0.3)
    assert not guard.last_timer.is_alive() and killed == []


def test_a_commit_of_another_reservation_is_refused(job):
    """The same job_id twice at once. The second job must not take the first one's results: not on a retry, in a race or in the manifest."""
    old, new = "e" * 32, "f" * 32
    assert [job.run(), job.run(1)] == [s.OK] * 2 and json.loads(job.store.objects[RESULTS, job.commit()])["reservation_id"] == old
    job.reservation, job.d["args"] = new, []
    assert job.run(work=lambda t: pytest.fail("the work ran")) == s.REFUSED and old in job.said[-1] and new in job.said[-1]
    assert old in refused(job)
    raw = {i: job.store.objects.pop((RESULTS, job.commit(i))) for i in (0, 1)}
    assert job.run(work=lambda t: (study(t), job.put(job.commit(), raw[0], RESULTS))) == s.REFUSED and old in job.said[-1]
    job.put(job.commit(), a.encode({k: v for k, v in json.loads(raw[0]).items() if k != "reservation_id"}), RESULTS)
    assert job.run() == s.REFUSED and "None" in job.said[-1]


@pytest.mark.parametrize("bad", [None, "", "e" * 31, "e" * 33, "E" * 32, "e" * 32 + "\n", "g" * 32, 7])
def test_without_a_reservation_id_nothing_starts(job, bad):
    good, job.reservation = job.reservation, bad
    assert job.run() == s.REFUSED and "reservation" in job.said[-1] and job.store.log == []
    job.reservation = good
    assert [job.run(), job.run(1)] == [s.OK] * 2
    job.reservation = bad
    at = len(job.store.log)
    assert "malformed" in refused(job) and len(job.store.log) == at


def test_an_attempt_removes_what_earlier_ones_of_its_task_left(job):
    fail = lambda t: ((t.out / "big").write_bytes(b"x"), 1 / 0)  # noqa: E731
    assert [job.run(work=fail), job.run(1, work=fail)] == [s.FAILED] * 2
    own, other = job.tmp / "disk" / "task-0", job.tmp / "disk" / "task-1"
    (own / "notes").mkdir()
    (own / "20270110T120001Z-x").mkdir()
    (own / job.attempt(1).replace("01234567", "76543210")).write_text("a file, not a folder")
    before = {p.name for p in own.iterdir()}
    assert job.run(work=fail) == s.FAILED
    assert {p.name for p in own.iterdir()} == before - {job.attempt(1)} | {job.attempt(3)}
    assert [p.name for p in other.iterdir()] == [job.attempt(2)] and (other / job.attempt(2) / "out" / "big").exists()


def link(at, to):
    """A symbolic link, or on Windows, where that needs a right of its own, a junction."""
    try:
        at.symlink_to(to, target_is_directory=True)
    except OSError:
        import _winapi
        _winapi.CreateJunction(str(to), str(at))


def test_nothing_behind_a_link_is_removed(job):
    precious = job.tmp / "precious"
    precious.mkdir()
    (precious / "data").write_text("x")
    assert job.run(work=lambda t: (link(t.out / "in", precious), 1 / 0)) == s.FAILED
    own = job.tmp / "disk" / "task-0"
    link(own / "20270110T120001Z-01234567-89ab-4cde-8f01-0000000000ff", precious)
    assert job.run(work=lambda t: 1 / 0) == s.FAILED
    assert (precious / "data").read_text() == "x" and not (own / job.attempt(1)).exists() and len(list(own.iterdir())) == 2
    link(job.tmp / "disk" / "task-1", precious)
    assert job.run(1) == s.REFUSED and "is a link" in job.said[-1] and [p.name for p in precious.iterdir()] == ["data"]


def test_a_folder_that_cant_be_removed_is_only_reported(job, monkeypatch):
    assert job.run(work=lambda t: 1 / 0) == s.FAILED

    def no(path):
        raise PermissionError("in use")
    monkeypatch.setattr(a.shutil, "rmtree", no)
    assert job.run() == s.OK and any("couldn't be removed: PermissionError" in x for x in job.said)


@pytest.mark.parametrize("n, name, output", [(0, "ntnu_ariel", "fit.json"), (1, None, "fit.json"), (1000, "ntnu_ariel", "fit.json"), (5000, "a" * 200, "fit.json"),
                                             (3, "ntnu_ariel", "\U0001f600" * 60 + ".json")])
def test_the_room_for_the_manifest_grows_with_the_inputs(job, n, name, output):
    """The job leaves the most it can: every attempt used. Its manifest fits in what is kept back for it."""
    files = [{"path": f"{i}.csv", "sha256": f"{i:064x}"} for i in range(n)]
    job.d["inputs"] = [{"uri": "gs://strathe-data-open/pool/", "rights_record": name, "data_use_entry": "use-\u00e9" * 50, "files": files}] if n else []
    job.d["outputs"]["files"] = [output]
    job.d["max_output_bytes"] = 2**30
    for i in (0, 1):
        for k in range(4):                                                    # the records that four attempts leave, without the inputs
            at = f"results/pilot-1/tasks/{i}/attempts/{job.new_id(T0)}/"
            job.put(at + "_attempt/start.json", a.encode({"started_at": "2027-01-10T12:00:00Z", "cpu_model": f"CPU {i}{k}" * 10, "batch_attempt": k}), RESULTS)
            job.put(at + "_attempt/end.json", a.encode({"ended_at": "2027-01-10T12:00:02Z", "exit_code": 0, "class_a_ops": 9, "class_b_ops": 9}), RESULTS)
        job.put(at + output, b"x", RESULTS)
        job.put(job.commit(i), a.encode({"job_id": "pilot-1", "reservation_id": job.reservation, "task_index": i, "attempt_id": at.split("/")[5], "seed": 7000 + i, "files": {output: s.hashes(b"x")}}), RESULTS)
    m = job.finalize(classes={output: "B"})
    size = len(job.store.objects[RESULTS, "results/pilot-1/manifest.json"])
    assert len(m["inputs"]) == n and size <= a.limits.manifest_bytes(job.d) < size + 80000
    named = [x for x in m["outputs"] if x["path"].endswith(output)]
    without = {**job.d, "outputs": {**job.d["outputs"], "files": []}}
    assert len(named) == 2 and a.limits.manifest_bytes(job.d) - a.limits.manifest_bytes(without) >= len(a.encode(named))
    entries = sum(len(a.encode(m[k])) for k in ("inputs", "data_rights_record_ids", "data_use_entries"))
    assert a.limits.manifest_bytes(job.d) - a.limits.manifest_bytes({**job.d, "inputs": []}) >= entries - 9           # 9: three times an empty list and a line's end


@pytest.mark.parametrize("change", ["the commit", "the image", "the definition"])
def test_a_manifest_of_another_definition_isnt_returned(job, change):
    job.run()
    job.run(1)
    m = job.finalize()
    key = (RESULTS, "results/pilot-1/manifest.json")
    m.update({"the commit": {"git_sha": "2" * 40}, "the image": {"image": m["image"].replace("a" * 64, "d" * 64)},
              "the definition": {"job_definition_sha256": "d" * 64}}[change])
    raw = job.store.objects[key] = a.encode(m)
    for late in (False, True):                                                # there at the start, or created a moment earlier by another run
        if late:
            del job.store.objects[key]
            job.store.hook = lambda op, name, done: job.put(name, raw, RESULTS) if op == "create" and not done else None
        with pytest.raises(s.Stop) as e:
            job.finalize()
        assert e.value.code == s.REFUSED and "but this job's is" in str(e.value)
    assert job.store.objects[key] == raw


@pytest.mark.parametrize("change", [{"size_bytes": 4}, {"md5": "0" * 32}, {"path": "logs/other.jsonl"}])
def test_the_log_must_be_the_one_in_the_bucket(job, change):
    job.run()
    job.run(1)
    log, = job.facts()["logs"]
    wrong = {**log, **change}
    assert "facts.logs" in (refused(job, logs=[wrong]) if "path" not in change else only_log(job, wrong))
    assert job.finalize(logs=[log])["logs"] == [log]


def test_no_manifest_without_the_approval_that_the_definition_asks_for(job):
    job.run()
    job.run(1)
    job.d["approval"] = "human"
    assert "facts.approval" in refused(job)
    given = {"account": "owner", "at": "2027-01-10T11:00:00Z", "build_id": "b-1"}
    assert job.finalize(approval=given)["approval"] == given


def only_log(job, log):
    """The refusal when `log` is named as the job's one exported log, and logs/batch.jsonl isn't there."""
    facts = job.facts(logs=[log])
    del job.store.objects[RESULTS, "results/pilot-1/logs/batch.jsonl"]
    with pytest.raises(s.Stop) as e:
        job.fixed(facts)
        job.last()
    assert e.value.code == s.REFUSED and not job.store.names("/manifest.json")
    return str(e.value)


def test_no_manifest_beside_a_file_that_nothing_of_ours_writes(job):
    job.run()
    job.run(1)
    one = f"results/pilot-1/tasks/0/attempts/{job.attempt(1)}/"
    for name in ("tasks/2/COMPLETE.json", "tasks/99/COMPLETE.json", "tasks/00/COMPLETE.json", "tasks/COMPLETE.json"):
        job.put(f"results/pilot-1/{name}", b"x", RESULTS)
        assert name in refused(job) and name in only_log(job, {"path": name, **s.hashes(b"x")})
        del job.store.objects[RESULTS, f"results/pilot-1/{name}"]
    for name in ("notes.txt", "_attempt/notes.json", "tables/c.csv"):
        job.put(one + name, b"x", RESULTS)
        assert name in refused(job)
        log = {"path": (one + name)[len("results/pilot-1/"):], **s.hashes(b"x")}
        assert name in only_log(job, log)               # naming it as a log doesn't help
        del job.store.objects[RESULTS, one + name]
    job.finalize()


@pytest.mark.parametrize("field", ["class_a_ops", "class_b_ops"])
def test_a_negative_count_of_requests_is_refused(job, field):
    job.run()
    job.run(1)
    key = (RESULTS, job.store.names("end.json")[0])
    end = json.loads(job.store.objects[key])
    job.store.objects[key] = a.encode({**end, field: -1})
    assert "isn't readable" in refused(job)
    job.store.objects[key] = a.encode({**end, field: 0})
    job.finalize()


@pytest.mark.parametrize("fact, value", [
    ("batch", None), ("batch", {}), ("batch", []), ("batch", [NONE_LEFT]), ("batch", [NONE_LEFT] * 3), ("batch", [NONE_LEFT, None]),
    ("batch", [NONE_LEFT, {"events": []}]), ("batch", [NONE_LEFT, {**NONE_LEFT, "more": 1}]), ("batch", [NONE_LEFT, {**NONE_LEFT, "events": {}}]),
    ("batch", [NONE_LEFT, {**NONE_LEFT, "dropped": -1}]), ("batch", [NONE_LEFT, {**NONE_LEFT, "shortened": None}]),
    ("registry_codes", None), ("registry_codes", ["ntnu_ariel"]), ("cancellation", {"at": "2027-01-10T12:00:30Z", "reason": "deadline"}),
    ("logs", None), ("logs", [{}]), ("logs", [None]), ("cancellation", {}), ("cost", None), ("approval", 1), ("project", None), ("classes", None),
    ("job_definition_sha256", "x"), ("uv_lock_sha256", None)])
def test_a_fact_in_another_form_is_refused_and_doesnt_crash(job, fact, value):
    job.run()
    job.run(1)
    assert f"facts.{fact}" in refused(job, **{fact: value})


def test_the_definition_isnt_changed(job):
    before = copy.deepcopy(job.d)
    job.run()
    job.run(1)
    job.finalize()
    assert job.d == before and RULES["philox-6c"](7, 1) == 7001
