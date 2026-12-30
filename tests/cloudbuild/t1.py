"""T1, as the build strathe-t1 runs it inside the official image (plan §2c).

    python tests/cloudbuild/t1.py --sha <commit> --out <folder>
    python tests/cloudbuild/t1.py --write-list <t1.json>        # make t1_list.json from the report of a run without failures

Runs every part below, even after one fails, from a copy of the code that it can write to (the image's own is read-only).
Exit 0 only if every part passes. A test part that collects nothing, or leaves no report, fails.
Writes t1.json (the commit, and for each part the result, times and counts, the tests of each file, and the names of those
skipped, xfailed, xpassed and deselected) and junit/*.xml.
A test part also fails if tests disappear (T0-36), by t1_list.json, which only a reviewed change alters and which says for each
reason to skip why we accept it: a skip, an xfail mark or
a deselection that isn't listed, or whose reason is another one; a test file that gives no test; fewer tests in a file than listed;
a test that was collected and didn't run. And it fails if a test returns a value or its thread fails, of which pytest only warns.
Any part fails if it changes a file of the commit. What it changed or left there is gone before the next part.
Not seen: a test that is replaced by a weaker one, and tests added since the list was written that go again. More tests, and
listed skips that run now, never fail.
Not here yet: the golden stand_in subset (Phase 4). Tests that need a
downloaded dataset or a simulator skip in the image; t1.json names each.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
LIST = HERE / "t1_list.json"
CAL = "calibration"
FLEET = ["test_comm_channel.py", "test_experiment_schema.py", "test_formation_hold_task.py", "test_two_agent_formation_env.py",
         "test_two_agent_orchestrator.py", "test_mujoco_backend.py", "test_mlflow_fleet_schema.py", "test_track_b_config.py",
         "test_data_split.py", "test_phase2_config.py", "test_mujoco_arena_core.py"]
SMOKE = ["../strathe.py", "fleet", "--config", "ci_smoke_experiment.yaml"]
# name: (folder, pytest arguments or None, command)
TESTS = {
    "proofs": (".", ["proofs"]),                                     # P-0.1 and P-0.2
    "repository": (".", ["tests"]),
    "billing_stop": (".", ["infra/billing_stop"]),
    "projects": (".", ["infra/projects"]),
    "calibration": (CAL, ["tests", "-n", "auto"]),
    "fleet": (CAL, FLEET),
}
COMMANDS = {
    "plan_manifest": (".", ["proofs/plan_manifest.py"]),
    "stats_lint": (".", ["proofs/stats_lint.py"]),                   # the banned-API rule (A-040)
    "registry_check": (".", ["scripts/registry_check.py"]),
    "agent_tasks": (".", ["scripts/agent_tasks.py", "check"]),
    "archive": (".", ["scripts/archive/test_archive_copy.py"]),       # it has its own runner and prints what it skips
    # Code that can't be right: syntax errors, wrong comparisons and formats, undefined names.
    "ruff": (".", ["-m", "ruff", "check", "--no-cache", "--select", "E9,F63,F7,F82", "."]),
    "typecheck": (".", ["tests/cloudbuild/typecheck.py"]),           # mypy; only the errors in typecheck_baseline.txt are allowed
    "smoke_default": (CAL, ["run_fleet_experiment.py", "--config", "ci_smoke_experiment.yaml"]),
    "smoke_noisy": (CAL, [*SMOKE, "--mode", "both", "--buoyancy", "-2", "2", "--name", "ci_noisy_smoke"]),
    "smoke_open_water": (CAL, [*SMOKE, "--mode", "noisy", "--noise", "open_water", "--start-fix-error", "0",
                               "--name", "ci_open_water_smoke"]),
    "smoke_optical": (CAL, [*SMOKE, "--link", "acoustic", "optical", "hybrid", "--optical-water", "harbor", "--optical-terminals",
                            "fore_aft_cones", "--optical-compare-omni", "--name", "ci_optical_smoke"]),
}

# A test that returns False, or whose thread fails, has failed
WARNINGS = [x for w in ("PytestReturnNotNoneWarning", "PytestUnhandledThreadExceptionWarning") for x in ("-W", f"error::pytest.{w}")]
KINDS = ("skipped", "xfailed", "xpassed")


def counts(junit):
    """Tests, failures, and those that didn't run or whose failure is expected, in a pytest report. No report counts as no tests."""
    if not junit.exists():
        return {"tests": 0, "failed": 0, "without_result": 0}
    cases = list(ET.parse(junit).iter("testcase"))
    return {"tests": len(cases), "failed": sum(c.find("failure") is not None or c.find("error") is not None for c in cases),
            "without_result": sum(c.find("skipped") is not None for c in cases)}


def what_ran(seen):
    """What plugin/t1_seen.py saw, with the number of tests in each file. Without its report, nothing ran."""
    found = json.loads(seen.read_text(encoding="utf-8")) if seen.exists() else {}
    files = Counter(name.split("::")[0] for name in found.get("ran", []))
    return {"files": dict(sorted(files.items())), **{k: found.get(k, {}) for k in KINDS}, "deselected": found.get("deselected", []),
            "not_run": found.get("not_run", [])}


def test_files(code, folder, paths):
    """The test files below these paths, by the names that pytest takes when nobody changes them."""
    found = [p for path in paths if (p := code / folder / path).is_file()]
    for path in paths:
        found += [f for pattern in ("test_*.py", "*_test.py") for f in (code / folder / path).rglob(pattern)]
    return {f.relative_to(code).as_posix() for f in found}


def disappeared(part, listed, files):
    """What this part no longer tests, by the list: one line for each, with its name."""
    if listed is None:
        return ["this part isn't on the list"]
    marked = {**part["xfailed"], **part["xpassed"]}                 # a mark hides the next failure also while the test passes
    lines = [f"{what}, not on the list: {name} ({reason})" for what, now, old in
             (("skipped", part["skipped"], listed["skipped"]), ("marked xfail", marked, listed["xfailed"]))
             for name, reason in sorted(now.items()) if old.get(name) != reason]
    lines += [f"deselected, not on the list: {name}" for name in part["deselected"] if name not in listed["deselected"]]
    lines += [f"collected, but it didn't run: {name}" for name in part["not_run"]]
    lines += [f"no test was collected in {f}" for f in sorted(files) if not part["files"].get(f) and f not in part["skipped"]]
    return lines + [f"fewer tests in {f}: {part['files'].get(f, 0)}, on the list {n}" for f, n in sorted(listed["files"].items())
                    if part["files"].get(f, 0) < n]


def write_list(report, path=None):
    """The list of what this run tested. A run with a failure, or one that left no report, gives none."""
    parts = {n: p for n, p in json.loads(Path(report).read_text(encoding="utf-8"))["parts"].items() if "files" in p}
    bad = [n for n, p in parts.items() if p["exit"] or p["failed"] or p["not_run"] or not p["files"]]
    if bad or not parts:
        sys.exit(f"refused: tests failed or didn't run in {', '.join(bad) or 'this report'}")
    made = {n: {"files": p["files"], "skipped": p["skipped"], "xfailed": {**p["xfailed"], **p["xpassed"]}, "deselected": p["deselected"]}
            for n, p in parts.items()}
    path = path or LIST
    old = json.loads(path.read_text(encoding="utf-8"))["why"] if path.exists() else {}
    why = {reason: old.get(reason, "") for p in made.values() for reason in [*p["skipped"].values(), *p["xfailed"].values()]}
    path.write_text(json.dumps({"parts": made, "why": why}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    for reason in (r for r in why if not why[r]):
        print(f"write in {path.name} why this may stay: {reason}")


def writable(remove, path, _):
    os.chmod(path, 0o700)                                           # Git's files are read-only, and Windows then removes none
    remove(path)


def tidy(code, repo):
    """The files of the commit that changed. The copy is then again as it was, so no part decides what the next one tests.
    `repo` is the copy's .git as it was before the first part, kept elsewhere: a part can write to its own, settings too."""
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

    def git(*args):
        return subprocess.run(["git", "-C", str(code), f"--git-dir={repo}", f"--work-tree={code}", *args],
                              capture_output=True, text=True, encoding="utf-8", env=env)
    changed = git("diff", "--name-only", "--no-ext-diff", "-z")
    back, clean = git("checkout", "-q", "-f", "--", "."), git("clean", "-ffdxq", "-e", "/.git")
    if (code / ".git").exists():
        shutil.rmtree(code / ".git", onexc=writable)
    shutil.copytree(repo, code / ".git")
    broken = [f"git can't tell: {g.stderr.strip()[-200:]}" for g in (changed, back, clean) if g.returncode]
    return broken or changed.stdout.split("\0")[:-1]


def run(name, folder, command, code, repo, junit=None, seen=None):
    print(f"\n===== {name}", flush=True)
    start = time.time()
    # The plugin comes from this folder and not from the copy that the tests can write to
    path = os.pathsep.join(x for x in (str(HERE / "plugin"), os.environ.get("PYTHONPATH")) if x)
    env = {**os.environ, "PYTHONPATH": path} if junit else None
    exit_code = subprocess.run([sys.executable, *command], cwd=code / folder, env=env).returncode
    part: dict[str, Any] = {"exit": exit_code, "seconds": round(time.time() - start, 1), "passed": exit_code == 0}
    if junit:
        part |= counts(junit) | what_ran(seen)
        part["passed"] &= part["tests"] > part["without_result"] and part["failed"] == 0
    part["changed"] = tidy(code, repo)
    part["passed"] &= not part["changed"]
    return part


def main(argv, tests=TESTS, commands=COMMANDS, listed=None):
    if argv[:1] == ["--write-list"] and len(argv) == 2:
        write_list(argv[1])
        return 0
    args = argparse.ArgumentParser()
    args.add_argument("--sha", required=True)
    args.add_argument("--out", required=True, type=Path)
    args = args.parse_args(argv)
    if os.environ.get("STRATHE_GIT_SHA") != args.sha:
        sys.exit("refused: this image isn't the image of that commit")
    if listed is None:
        listed = json.loads(LIST.read_text(encoding="utf-8"))["parts"]
    out = args.out.resolve()
    (out / "junit").mkdir(parents=True)
    os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
    with tempfile.TemporaryDirectory() as tmp:
        code = Path(tmp) / "strathe"
        shutil.copytree(ROOT, code)
        subprocess.run(["chmod", "-R", "u+w", str(code)], check=True)
        # Some tests ask git which files the repository has. The image has no .git, so the copy gets an index of
        # exactly its own files. It has no commit: the image's label says which commit this is.
        subprocess.run(["git", "init", "-q", str(code)], check=True)
        subprocess.run(["git", "-C", str(code), "-c", "core.autocrlf=false", "add", "--all", "--force"], check=True)
        repo = Path(tmp) / "git"
        shutil.copytree(code / ".git", repo)
        parts = {n: run(n, folder, command, code, repo) for n, (folder, command) in commands.items()}
        for n, (folder, paths) in tests.items():
            junit = out / "junit" / f"{n}.xml"
            seen = Path(tmp) / f"{n}.json"
            files = test_files(code, folder, paths)                  # before the tests run, which could change them
            # Python looks in the folder it starts from before it looks for the plugin
            false = [f"{f.relative_to(code).as_posix()} would stand in for T1's plugin" for f in sorted((code / folder).glob("t1_seen*"))]
            command = ["-m", "pytest", *paths, "-q", "-m", "not slow", f"--junitxml={junit}", *WARNINGS, "-p", "t1_seen", f"--t1-seen={seen}"]
            parts[n] = run(n, folder, command, code, repo, junit, seen)
            parts[n]["disappeared"] = false + disappeared(parts[n], listed.get(n), files)
            parts[n]["passed"] &= not parts[n]["disappeared"]
    for n in sorted(listed.keys() - tests.keys()):
        parts[n] = {"exit": None, "seconds": 0, "passed": False, "disappeared": ["this part is on the list and wasn't run"]}
    passed = all(p["passed"] for p in parts.values())
    (out / "t1.json").write_text(json.dumps({"commit": args.sha, "passed": passed, "parts": parts}, indent=1), encoding="utf-8")
    print("\n===== T1")
    for n, p in parts.items():
        tests_run = (f", {p['tests']} tests, {len(p['skipped'])} skipped, {len(p['xfailed']) + len(p['xpassed'])} marked xfail, "
                     f"{len(p['deselected'])} deselected, {p['failed']} failed") if "tests" in p else ""
        print(f"{'passed' if p['passed'] else 'FAILED'}  {n}: exit {p['exit']}, {p['seconds']} s{tests_run}")
        for line in [*p.get("disappeared", []), *(f"changed a file of the commit: {f}" for f in p.get("changed", []))]:
            print(f"        {line}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
