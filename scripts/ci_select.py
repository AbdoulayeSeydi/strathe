"""Choose what GitHub's check runs for a change, and decide whether the check passed (T0-23).

    python scripts/ci_select.py select     # in GitHub Actions: prints full=true or full=false
    python scripts/ci_select.py verdict    # in GitHub Actions: exit 0 only if every part that had to run passed
    python scripts/ci_select.py skips X..  # exit 0 only if every skipped test in these JUnit reports of the calibration run is on MAY_SKIP

The full calibration suite is skipped only for a pull request into main whose every changed path is on SKIP_FILES or SKIP_DIRS.
Anything else, a doubt or an error included, runs it. Standard library only: this runs before anything is installed.
"""
import ast
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

BASE = "main"

# Paths the calibration suite doesn't read. tests/ci/test_ci_select.py checks that against calibration/ and strathe.py.
# A file elsewhere, this script included, runs the full suite until someone adds it here.
SKIP_DIRS = (".claude/agents/", "AGENT_LOGS/", "data_registry/", "infra/", "jobs/", "proofs/", "scripts/archive/", "services/", "setup/",
             "tests/")
SKIP_FILES = ("AGENT_DEPENDENCIES.md", "AGENT_ORCHESTRATION.md", "AGENT_TASKS.yaml", "CLAUDE.md", "PRODUCT_VISION.md",
              "REMEDIATION_PLAN.md", "UNIT_ECONOMICS.md", "lint_baseline.txt", "scripts/agent_tasks.py", "scripts/archive_pull.py",
              "scripts/registry_check.py", "stats_scope.txt")

# These run the full suite wherever they are, inside a skipped folder too. Compared in lower case.
FULL_DIRS = (".github/", "calibration/", "tests/ci/")
FULL_NAMES = ("conftest.py", "pyproject.toml", "uv.lock", "toolchain.lock", "setup.cfg", "pytest.ini", "tox.ini")
FULL_NAME_STARTS = ("requirements", "dockerfile")

# (test module, its reason) for each test that may skip in GitHub's calibration run, which has every package and dataset but these (T0-34).
# Anything else that skips there fails the check: nobody would notice that it no longer runs. Pytest names a module from its root folder,
# which is the repository, because pyproject.toml is there, although the run starts in calibration/.
MAY_SKIP = {
    ("calibration.tests.test_keep_awake", "macOS only"),
    ("calibration.tests.test_log_formats", "lcm not installed (optional: pip install lcm)"),
    ("calibration.tests.test_open_water_noise", "SOLAQUA data bags not downloaded (see fit_solaqua_noise.py)"),
    ("calibration.tests.test_sim_docker_real", "Strathe's Gazebo Docker image not built"),
    ("calibration.tests.test_sim_docker_real", "Strathe's Stonefish Docker image not built"),
    ("calibration.tests.test_simfit_gazebo", "Gazebo replay tool not built"),
}


class Unknown(Exception):
    """The list of changed files can't be trusted."""


def why_full(path):
    """The reason this path needs the full suite, or None if it can be skipped."""
    low = path.lower()
    name = low.rsplit("/", 1)[-1]
    if low.startswith(FULL_DIRS) or name in FULL_NAMES or name.startswith(FULL_NAME_STARTS):
        return "always needs the full suite"
    if path in SKIP_FILES or (path.startswith(SKIP_DIRS) and not path.endswith("/")):
        return None
    return "isn't on the list of paths that can skip it"


def choose(paths):
    """(full, reason) for a list of changed paths. An empty list is a doubt, so it is full."""
    if not paths:
        return True, "no changed file was found"
    for p in paths:
        reason = why_full(p)
        if reason:
            return True, f"{p!r} {reason}"
    return False, f"all {len(paths)} changed paths are on the list the calibration suite doesn't read"


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if r.returncode:
        raise Unknown(f"git {args[0]} failed: {os.fsdecode(r.stderr).strip()[:200]}")
    return os.fsdecode(r.stdout)


def changed_paths(repo, event):
    """What merging this pull request changes on main: HEAD is GitHub's test merge, its first parent is main.
    --no-renames lists a moved file under its old path and its new one."""
    pr = event["pull_request"]
    if pr["base"]["ref"] != BASE:
        raise Unknown(f"the pull request is into {pr['base']['ref']!r}, not {BASE!r}")
    parents = git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
    if len(parents) != 2:
        raise Unknown(f"HEAD has {len(parents)} parents in this checkout, not the 2 of a test merge")
    if parents[1] != pr["head"]["sha"]:
        raise Unknown("the test merge isn't of the pull request's head")
    return [p for p in git(repo, "diff", "--name-only", "--no-renames", "--ignore-submodules=none", "-z", parents[0], "HEAD").split("\0") if p]


def select(env, repo="."):
    """(full, reason) for this run. Never raises: an error means the full suite."""
    try:
        name = env.get("GITHUB_EVENT_NAME")
        if name != "pull_request":
            return True, f"the event is {name!r}, not a pull request"
        with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
            event = json.load(f)
        return choose(changed_paths(repo, event))
    except Exception as e:
        return True, f"the changed files can't be determined ({type(e).__name__}: {e})"


def verdict(selected, short, suite, full):
    """Problems with this run, given each job's result and the selection's output. Empty means the check passes.
    GitHub's results are success, failure, cancelled and skipped; anything but success is a problem, except a full suite
    skipped because the selection said exactly 'false'."""
    out = [f"{job}: {result or 'no result'}" for job, result in (("selection", selected), ("short tests", short)) if result != "success"]
    if suite != "success" and not (suite == "skipped" and full == "false" and selected == "success"):
        out.append(f"calibration suite: {suite or 'no result'} (selection said full={full or 'nothing'})")
    return out


def skipped(report):
    """(how many tests, [(module, test, reason)] of those skipped or expected to fail) in one JUnit report of pytest."""
    tests = list(ET.parse(report).getroot().iter("testcase"))
    out = []
    for t in tests:
        s = t.find("skipped")
        if s is not None:
            reason = s.get("message") or ""
            if reason == "collection skipped":      # the module as a whole: no class name, and the text is ('path', line, 'Skipped: reason')
                reason = str(ast.literal_eval(s.text)[2]).removeprefix("Skipped: ")
            out.append((t.get("classname") or t.get("name") or "", t.get("name") or "", reason))
    return len(tests), out


def skips(reports):
    """(problems, what was skipped) of the calibration run. A report that is missing, unreadable or empty is a problem."""
    problems, seen = [], []
    if not reports:
        problems.append("no report was given")
    for r in reports:
        try:
            n, found = skipped(r)
        except Exception as e:
            problems.append(f"{r} can't be read ({type(e).__name__})")
            continue
        if not n:
            problems.append(f"{r} has no test")
        for module, test, reason in found:
            seen.append(f"{module}::{test}: {reason}")
            if (module, reason) not in MAY_SKIP:
                problems.append(f"{module}::{test} skipped, which isn't on the list: {reason!r}")
    return problems, seen


def main(argv, env):
    if argv[1:] == ["select"]:
        full, reason = select(env)
        print(f"full={'true' if full else 'false'}")
        text = f"Calibration suite: {'runs in full' if full else 'skipped'}, because {reason}."
    elif argv[1:] == ["verdict"]:
        found = verdict(env.get("SELECTED"), env.get("SHORT"), env.get("SUITE"), env.get("FULL"))
        text = "Not passed. " + "; ".join(found) if found else f"Passed. Calibration suite: {env['SUITE']}."
    elif argv[1:2] == ["skips"]:
        found, seen = skips(argv[2:])
        text = "\n".join([f"Calibration run: {len(seen)} tests skipped" + (". Not passed:" if found else ", all on the list:"),
                          *(f"- {line!r}" for line in found or seen)])
    else:
        print(__doc__, file=sys.stderr)
        return 2
    text = text.encode("ascii", "backslashreplace").decode()
    print(text, file=sys.stderr)
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n\n")
    return 1 if argv[1:] != ["select"] and found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv, os.environ))
