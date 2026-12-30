"""A-106: a job's max_wall_clock leaves its finalization the time that its work needs (plan section 2c, "The deadline"). BREAKS, at the end,
breaks each part of the rule on purpose. 0.1 s a read and 50 MB a second are the plan's assumptions; nothing here measures them."""
import functools
import random
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
from test_job_schema import APPROVED, DAY, GIB, definition  # noqa: E402
from test_job_schema import v as real  # noqa: E402

SOURCE = (ROOT / "jobs" / "schema" / "validate.py").read_text(encoding="utf-8")


def module(source):
    m = types.ModuleType("validate_under_test")
    m.__file__ = real.__file__                      # it finds its schemas beside it
    exec(compile(source, "validate.py", "exec"), m.__dict__)
    return m


v = module(SOURCE)


def job(tasks, parallel, files, out, runtime, boot):
    d = definition()
    d["resource_gate"]["runtime_per_task"] = runtime
    d["outputs"]["files"] = [f"f{i}" for i in range(files)]
    return {**d, "task_count": tasks, "parallelism": parallel, "max_output_bytes": out, "boot_allowance": boot, "timeout_per_task": max(runtime, 301)}


def refusals(d, wall):
    return [e for e in v.check_definition({**d, "max_wall_clock": wall}, APPROVED) if e.startswith("max_wall_clock: ")]


def shortest(d, most=14 * DAY):
    """The shortest one that is accepted, found by halving, so from the check alone."""
    low, high = 0, most
    assert not refusals(d, high)
    while high - low > 1:
        half = (low + high) // 2
        low, high = (half, high) if refusals(d, half) else (low, half)
    return high


@pytest.mark.parametrize("case, seconds", [
    # The example: 3 rounds of 640 + 110 s. Its 52 reads and 1 GiB take 26.7 s, less than a task. 1.5 x (2,250 + 640 + 110) + 900
    ((10, 4, 2, GIB, 640, 110), 5400),
    # The plan's first: 8,002 reads and 2 GiB are 800.2 + 42.94967296 s. 1.5 x (100 x 160 + 843.14967296 + 100) + 900 = 26,314.72...
    ((1000, 10, 5, 2 * GIB, 60, 100), 26315),
    # The plan's second: 400,002 reads and 100 GiB are 40,000.2 + 2,147.483648 s, 11.7 hours. 1.5 x (1,000 x 30 + 42,147.683648 + 20) + 900
    ((100_000, 100, 1, 100 * GIB, 10, 20), 109_152),
    # One task that is as long as the finalization to the last digit: 2 + 4 reads and 20,000,000 bytes are 1 s. 1.5 x 2 + 900
    ((1, 1, 1, 20_000_000, 1, 0), 903),
    ((1, 1, 1, 20_000_001, 1, 0), 904)])            # one byte more, and a second is rounded up
def test_hand_worked_cases(case, seconds):
    d = job(*case)
    assert shortest(d) == seconds and refusals(d, seconds - 1) and not refusals(d, seconds)
    assert f"at least {seconds} s" in refusals(d, seconds - 1)[0]


def test_the_example_is_accepted_whole_at_its_limit():
    assert v.check_definition(definition(), APPROVED) == []
    assert len(v.check_definition({**definition(), "max_wall_clock": 5399}, APPROVED)) == 1


def test_random_jobs_on_both_sides():
    """2,000 jobs, seed 106, against whole nanoseconds: a read is 10^8 of them, and a byte at 50 MB a second is 20."""
    rng, longer = random.Random(106), 0
    for _ in range(2000):
        tasks = rng.choice([1, 2, 10, 999, 20_000, 100_000])
        parallel = rng.randint(max(1, tasks // 200), min(tasks, 5000))
        files, out, runtime, boot = rng.randint(1, 20), rng.randint(1, rng.choice([GIB, 200 * GIB])), rng.randint(1, 900), rng.randint(0, 400)
        second = 10**9
        reads = 2 + tasks + tasks * files + 2 * tasks           # COMPLETE.json, the files, and an attempt's two records
        last = max(runtime * second, reads * 10**8 + out * 20)
        rounds = tasks // parallel + (tasks % parallel > 0)
        planned = rounds * (runtime + boot) * second + last + boot * second
        wall = -(-(3 * planned + 1800 * second) // (2 * second))
        longer += last > runtime * second
        d = job(tasks, parallel, files, out, runtime, boot)
        if wall > 14 * DAY:
            assert refusals(d, 14 * DAY)            # no deadline that Batch allows is long enough
        else:
            assert refusals(d, wall - 1) and not refusals(d, wall), (d, wall)
    assert 300 < longer < 1900


CASES = [m for m in test_hand_worked_cases.pytestmark if m.name == "parametrize"][0].args[1]


def by_hand():
    for case, seconds in CASES:
        test_hand_worked_cases(case, seconds)


@functools.cache
def passes_unbroken(test):
    test()
    return True


BREAKS = [
    ("need(d[\"max_wall_clock\"] >= least_wall", "need(True"), ("need(d[\"max_wall_clock\"] >= least_wall", "need(d[\"max_wall_clock\"] > least_wall"),
    ("math.ceil(shortest_wall_clock(d))", "math.floor(shortest_wall_clock(d))"),
    ("finalization = max(runtime, Fraction(reads, 10) + Fraction(d[\"max_output_bytes\"], 50_000_000))", "finalization = runtime"),        # as before A-106
    ("max(runtime, Fraction(reads, 10)", "max(0, Fraction(reads, 10)"), ("Fraction(reads, 10) + ", ""), ("Fraction(reads, 10)", "Fraction(reads, 100)"),
    (" + Fraction(d[\"max_output_bytes\"], 50_000_000)", ""), ("50_000_000", "50 * 2**20"), ("reads = 2 + ", "reads = "),
    ("(len(d[\"outputs\"][\"files\"]) + 3)", "(len(d[\"outputs\"][\"files\"]) + 1)"), ("(len(d[\"outputs\"][\"files\"]) + 3)", "3"),
    ("rounds = -(-d[\"task_count\"] // d[\"parallelism\"])", "rounds = d[\"task_count\"] // d[\"parallelism\"]"),
    ("Fraction(3, 2) * (rounds", "(rounds"), ("finalization + boot) + 900", "finalization) + 900"), ("finalization + boot) + 900", "finalization + boot)"),
    ("finalization + boot) + 900", "finalization + boot + 900)"), ("rounds * (runtime + boot)", "rounds * runtime"),
]


@pytest.mark.parametrize("n", range(len(BREAKS)))
@pytest.mark.parametrize("test", [by_hand, test_random_jobs_on_both_sides], ids=["by hand", "random"])
def test_a_broken_rule_is_noticed(n, test, monkeypatch):
    old, new = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in validate.py {SOURCE.count(old)} times"
    assert passes_unbroken(test)
    monkeypatch.setitem(globals(), "v", module(SOURCE.replace(old, new)))
    try:
        test()
    except NameError:                               # the break itself is wrong, so it shows nothing
        raise
    except Exception:
        return
    pytest.fail(f"{test} doesn't notice {new!r}")
