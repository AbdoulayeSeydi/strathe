"""Choose what GitHub's check runs for a change, and decide whether the check passed (T0-23).

    python scripts/ci_select.py select     # in GitHub Actions: prints full=true or full=false
    python scripts/ci_select.py verdict    # in GitHub Actions: exit 0 only if every part that had to run passed

The full calibration suite is skipped only for a pull request into main whose every changed path is on SKIP_FILES or SKIP_DIRS.
Anything else, a doubt or an error included, runs it. Standard library only: this runs before anything is installed.
"""
import json
import os
import subprocess
import sys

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


def main(argv, env):
    if argv[1:] == ["select"]:
        full, reason = select(env)
        print(f"full={'true' if full else 'false'}")
        text = f"Calibration suite: {'runs in full' if full else 'skipped'}, because {reason}."
    elif argv[1:] == ["verdict"]:
        found = verdict(env.get("SELECTED"), env.get("SHORT"), env.get("SUITE"), env.get("FULL"))
        text = "Not passed. " + "; ".join(found) if found else f"Passed. Calibration suite: {env['SUITE']}."
    else:
        print(__doc__, file=sys.stderr)
        return 2
    text = text.encode("ascii", "backslashreplace").decode()
    print(text, file=sys.stderr)
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n\n")
    return 1 if argv[1:] == ["verdict"] and found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv, os.environ))
