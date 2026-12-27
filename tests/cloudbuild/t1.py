"""T1, as the build strathe-t1 runs it inside the official image (plan §2c).

    python tests/cloudbuild/t1.py --sha <commit> --out <folder>

Runs every part below, even after one fails, from a copy of the code that it can write to (the image's own is read-only).
Exit 0 only if every part passes. A test part that collects nothing, or leaves no report, fails.
Writes t1.json (the commit, and for each part the result, times, counts and the reason of every skipped test) and junit/*.xml.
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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


def counts(junit):
    """Tests, failures and skip reasons in a pytest report. No report counts as no tests."""
    if not junit.exists():
        return {"tests": 0, "failed": 0, "skipped": {}}
    cases = list(ET.parse(junit).iter("testcase"))
    skipped = {f"{c.get('classname')}::{c.get('name')}": c.find("skipped").get("message", "") for c in cases if c.find("skipped") is not None}
    return {"tests": len(cases), "failed": sum(c.find("failure") is not None or c.find("error") is not None for c in cases), "skipped": skipped}


def run(name, folder, command, code, junit=None):
    print(f"\n===== {name}", flush=True)
    start = time.time()
    exit_code = subprocess.run([sys.executable, *command], cwd=code / folder).returncode
    part = {"exit": exit_code, "seconds": round(time.time() - start, 1), "passed": exit_code == 0}
    if junit:
        part.update(counts(junit))
        part["passed"] &= part["tests"] > len(part["skipped"]) and part["failed"] == 0
    return part


def main(argv, tests=TESTS, commands=COMMANDS):
    args = argparse.ArgumentParser()
    args.add_argument("--sha", required=True)
    args.add_argument("--out", required=True, type=Path)
    args = args.parse_args(argv)
    if os.environ.get("STRATHE_GIT_SHA") != args.sha:
        sys.exit("refused: this image isn't the image of that commit")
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
        parts = {n: run(n, folder, command, code) for n, (folder, command) in commands.items()}
        for n, (folder, paths) in tests.items():
            junit = out / "junit" / f"{n}.xml"
            command = ["-m", "pytest", *paths, "-q", "-m", "not slow", f"--junitxml={junit}"]
            parts[n] = run(n, folder, command, code, junit)
    passed = all(p["passed"] for p in parts.values())
    (out / "t1.json").write_text(json.dumps({"commit": args.sha, "passed": passed, "parts": parts}, indent=1), encoding="utf-8")
    print("\n===== T1")
    for n, p in parts.items():
        tests_run = f", {p['tests']} tests, {len(p['skipped'])} skipped, {p['failed']} failed" if "tests" in p else ""
        print(f"{'passed' if p['passed'] else 'FAILED'}  {n}: exit {p['exit']}, {p['seconds']} s{tests_run}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
