"""T0-11D: what runs inside a task (plan section 2c; the properties of P-0.6 and P-0.7), offline, on a stand-in for Cloud Storage.
mutations.py breaks each rule on purpose and checks that the test named there notices."""
import copy
import datetime as dt
import json
import re
import subprocess
import sys
import textwrap
import threading
import time
from dataclasses import astuple

import pytest
from conftest import FILES, GIB, RESULTS, ROOT, RULES, Job, Killed, a, definition, f, s, sha, study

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
    """Runs one attempt for each work at the same time. All have finished computing before any uploads."""
    gate, codes = threading.Barrier(len(works)), [None] * len(works)

    def one(i, work):
        def waits(task):
            work(task)
            gate.wait(20)
        codes[i] = job.run(work=waits)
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
    killed = []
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
    for n, retries, scale in ((1, 0, 1), (2, 3, 1), (7, 10, 9), (1000, 2, 900)):
        d = definition()
        d.update(task_count=n, max_retry_count=retries, **{k: d[k] * scale for k in ("max_objects", "max_class_a_ops", "max_class_b_ops")})
        one, runs, (fa, fb) = a.shares(d), n * (retries + 1), a.finalize_requests(d)
        assert min(astuple(one)) > 0
        assert one.class_a * runs + (retries + 1) * fa + 1 <= d["max_class_a_ops"] and one.class_b * runs + (retries + 1) * fb <= d["max_class_b_ops"]
        assert one.objects * runs + 2 <= d["max_objects"] and one.checkpoint_bytes * runs <= d["max_checkpoint_bytes"]
        assert one.output_bytes * runs + d["max_log_bytes"] + a.manifest_bytes(d) <= d["max_output_bytes"]


@pytest.mark.parametrize("field, share", [("class_a", 12), ("objects", 12), ("class_b", 5), ("checkpoint_bytes", 300), ("output_bytes", 1500)])
def test_a_task_over_a_limit_stops_before_the_request(job, monkeypatch, field, share):
    real = a.shares(job.d)
    monkeypatch.setattr(a, "shares", lambda d: s.Limits(**{**real.__dict__, field: share}))
    if field == "class_b":                                                    # four are needed, and the two of a checkpoint are too many
        interrupted(job)
    at, objects = len(job.store.log), len(job.store.objects)
    size = {b: sum(len(v) for (k, _), v in job.store.objects.items() if k == b) for b in (RESULTS, CP)}

    def work(task):
        study(task)
        (task.out / "trace.bin").write_bytes(b"x" * 900)
    assert job.run(work=work) == s.LIMIT, job.said
    ops = [op for op, _ in job.store.log[at:]]
    used = {"class_a": ops.count("create") + ops.count("list"), "class_b": ops.count("get"), "objects": len(job.store.objects) - objects,
            "output_bytes": sum(len(v) for (k, _), v in job.store.objects.items() if k == RESULTS) - size[RESULTS],
            "checkpoint_bytes": sum(len(v) for (k, _), v in job.store.objects.items() if k == CP) - size[CP]}
    assert used[field] <= share and field in job.said[-1] and not job.store.names("COMPLETE")
    assert len(job.store.names("end.json")) == 1


def test_a_job_whose_limits_are_too_low_never_starts(job):
    job.d["max_objects"] = 57                                                 # (57 - 2) // 8 attempts = 6, and each needs 7
    assert job.run() == s.LIMIT and job.store.log == [] and "objects leaves 6 for each of 8 attempts, which need 7" in job.said[-1]
    job.d.update(max_objects=58, max_output_bytes=2**20)
    assert job.run() == s.LIMIT and "output_bytes" in job.said[-1] and job.store.log == []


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

def finished(job, first=1):
    """Task 0: a lost attempt, the job's `first`, and then a commit. Task 1: a commit, and a retry after it."""
    kill_at(job, "create", "trace.bin")
    with pytest.raises(Killed):
        job.run()
    assert [job.run(), job.run(1), job.run(1)] == [s.OK] * 3
    return {job.attempt(first): {"ended_at": None, "exit_code": 50001, "preempted": True}}


def test_the_manifest_is_accepted_and_the_archive_script_reads_it(job):
    vanished = finished(job)
    m = job.finalize(vanished=vanished)
    raw = job.store.objects[RESULTS, "results/pilot-1/manifest.json"]
    assert f.schema.check_manifest(f.schema.read_manifest(raw), "pilot-1") == [] and json.loads(raw) == m
    sys.path.insert(0, str(ROOT / "scripts"))
    import archive_pull
    read = archive_pull.parse_job_manifest(raw, "pilot-1")
    there = {n[len("results/pilot-1/"):]: sha(job.store.objects[RESULTS, n]) for n in job.store.names("results/pilot-1/") if "manifest" not in n}
    assert read.files.items() <= there.items() and read.records == ["ntnu_ariel"]
    lost = job.attempt(1)
    assert sorted(set(there) - set(read.files)) == [f"tasks/0/attempts/{lost}/{x}" for x in FILES[:3]]      # the orphan's outputs only

    assert [[(x["attempt_id"][-1], x["outcome"], x["exit_code"], x["preempted"]) for x in t["attempts"]] for t in m["tasks"]] == [
        [("1", "orphaned", 50001, True), ("2", "committed", 0, False)], [("3", "committed", 0, False), ("4", "orphaned", 0, False)]]
    assert [t["seed"] for t in m["tasks"]] == [7000, 7001] and m["machine"]["cpu_models"] == ["Test CPU @ 2 GHz"]
    assert [x["sha256"] for x in m["inputs"]] == [sha(b"5,6"), sha(b"1,2"), sha(b"3,4")] and m["data_use_entries"] == ["use-1"]
    assert {x["path"].split("/")[-1]: x["class"] for x in m["outputs"]}["fit.json"] == "C"
    assert (m["started_at"], m["ended_at"]) == ("2027-01-10T12:00:01Z", "2027-01-10T12:01:04Z")


def test_the_requests_in_the_manifest_are_never_too_low(job):
    """With what the bucket doesn't show: a refused finalization, an attempt lost before start.json, and tries that fail at the end."""
    kill_at(job, "create", "start.json")
    with pytest.raises(Killed):
        job.run()
    vanished = finished(job, 2)
    refused(job)                                                              # it sends requests, and then finds no word on attempt 2
    left = [3]

    def hook(op, name, done):
        if op == "create" and name.endswith("manifest.json") and not done and left[0]:
            left[0] -= 1
            raise s.Transient("503")
    job.store.hook = hook
    m, (class_a, class_b), share = job.finalize(vanished=vanished, finalize_runs=2), a.finalize_requests(job.d), a.shares(job.d)
    assert left == [0] and len(job.store.names("start.json")) == job.n - 1
    ends = [json.loads(job.store.objects[RESULTS, n]) for n in job.store.names("end.json")]
    assert m["requests"] == {"class_a_ops": sum(e["class_a_ops"] for e in ends) + 2 * share.class_a + 2 * class_a + 1,
                             "class_b_ops": sum(e["class_b_ops"] for e in ends) + 2 * share.class_b + 2 * class_b}
    assert job.store.count("create", "list") + 1 <= m["requests"]["class_a_ops"] <= job.d["max_class_a_ops"]
    assert job.store.count("get") <= m["requests"]["class_b_ops"] <= job.d["max_class_b_ops"]


def test_what_batch_counted_must_fit_what_is_there(job):
    job.run()
    job.run(1)
    assert "facts.attempts" in refused(job, attempts=1) and "facts.finalize_runs" in refused(job, finalize_runs=0)
    assert "over its own limits" in refused(job, s.LIMIT, finalize_runs=99) and "over its own limits" in refused(job, s.LIMIT, attempts=99)


def refused(job, code=s.REFUSED, **facts):
    with pytest.raises(s.Stop) as e:
        job.finalize(**facts)
    assert e.value.code == code and not job.store.names("manifest.json")
    return str(e.value)


def test_no_manifest_for_an_incomplete_job(job):
    job.run()
    assert "task 1 isn't complete" in refused(job)
    m = job.finalize(cancellation={"at": "2027-01-10T12:00:30Z", "reason": "deadline"})
    assert [len(t["attempts"]) for t in m["tasks"]] == [1, 0]


def test_no_manifest_when_a_committed_file_is_damaged(job):
    vanished = finished(job)
    job.store.objects[RESULTS, f"results/pilot-1/tasks/0/attempts/{job.attempt(2)}/fit.json"] = b"rot"
    # the lost attempt's fit.json was right, but the damage is found first
    assert "doesn't match the SHA-256" in refused(job, vanished=vanished)


def test_no_manifest_when_a_lost_attempt_had_other_results(job):
    vanished = finished(job)
    job.store.objects[RESULTS, f"results/pilot-1/tasks/0/attempts/{job.attempt(1)}/fit.json"] = b"another"
    assert "determinism failure" in refused(job, s.DISAGREE, vanished=vanished)


def test_how_a_lost_attempt_ended_is_never_guessed(job):
    finished(job)
    assert "facts.vanished" in refused(job)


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
    job.d["max_objects"] = len(job.store.names("results/")) + 1               # the log export's object is added by facts()
    assert "over its own limits" in refused(job, s.LIMIT)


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
    class_a, class_b = a.finalize_requests(job.d)
    assert ops.count("get") == class_b - a.SPARE and len(ops) - ops.count("get") <= class_a - a.SPARE
    assert len(job.store.objects[RESULTS, "results/pilot-1/manifest.json"]) <= a.manifest_bytes(job.d)


def test_the_definition_isnt_changed(job):
    before = copy.deepcopy(job.d)
    job.run()
    job.run(1)
    job.finalize()
    assert job.d == before and RULES["philox-6c"](7, 1) == 7001
