"""T0-08: the build strathe-t1, the T1 runner and the merge script (plan §2 rule 6, §2c).

Domain: cloudbuild.yaml, tests/cloudbuild/t1.py and scripts/merge.sh. The scripts really run, in a shell, with stand-ins for
docker, git, wget and gh that record how they are called. No network, no Google login. What only a live build can show (the
trigger, the accounts, the registry, the time it takes) is in T0-08's log.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent))
import t1  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SH, BASH = shutil.which("sh"), shutil.which("bash")
if sys.platform == "win32" and SH:      # Git's own, not WSL's, which can be first on the PATH
    BASH = str(Path(SH).with_name("bash.exe"))
SHA, DIGEST = "0123456789abcdef" * 2 + "01234567", "sha256:" + "ab" * 32
REPO = "us-central1-docker.pkg.dev/strathe-ci/strathe/strathe"
PINNED = re.compile(r"[a-z0-9.-]+\.[a-z]+/[a-z0-9./_-]+:[\w.-]+@sha256:[0-9a-f]{64}")
BUILD = yaml.safe_load((ROOT / "cloudbuild.yaml").read_text(encoding="utf-8"))
STEPS = {s["id"]: s for s in BUILD["steps"]}
TOOLS = tomllib.loads((ROOT / "toolchain.lock").read_text(encoding="utf-8"))
ENV = {"PROJECT_ID": "strathe-ci", "TRIGGER_NAME": "strathe-t1", "REPO_FULL_NAME": "AbdoulayeSeydi/strathe", "COMMIT_SHA": SHA,
       "SERVICE_ACCOUNT_EMAIL": "sa-build@strathe-ci.iam.gserviceaccount.com", "BUILD_ID": "b-1"}


def images_in(node):
    """Every image a build or job file names: a step's `name`, and any key that says image."""
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, str) and ("image" in k.lower() or k == "name" and "id" in node):
                yield v
            yield from images_in(v)
    elif isinstance(node, list):
        for v in node:
            yield from images_in(v)


def unpinned(text):
    return [i for i in images_in(yaml.safe_load(text)) if not PINNED.fullmatch(i)]


def test_every_image_in_the_build_and_the_jobs_is_pinned():
    files = [ROOT / "cloudbuild.yaml", *(p for p in (ROOT / "jobs").rglob("*") if p.suffix in (".yaml", ".yml", ".json"))]
    assert {str(f): u for f in files if (u := unpinned(f.read_text(encoding="utf-8")))} == {}
    assert len(list(images_in(BUILD))) == len(BUILD["steps"])


@pytest.mark.parametrize("text", ["steps: [{id: a, name: gcr.io/cloud-builders/docker}]", "steps: [{id: a, name: 'docker.io/x/y:1'}]",
                                  "image: docker.io/x/y:latest", "task: {container: {imageUri: 'gcr.io/a/b@sha256:12'}}"])
def test_the_lint_refuses_an_image_without_a_digest(text):
    assert len(unpinned(text)) == 1


def test_the_step_image_is_in_the_toolchain_lock():
    tool = TOOLS["cloud_build_step"]
    assert set(images_in(BUILD)) == {f"{tool['image']}@{tool['digest']}"}


def test_the_build_declares_its_limits_and_only_the_last_step_passes_it():
    assert list(STEPS) == ["commit", "image", "t1", "report", "verdict"]
    assert BUILD["timeout"] == "5400s"
    assert BUILD["options"] == {"machineType": "E2_HIGHCPU_8", "logging": "CLOUD_LOGGING_ONLY", "automapSubstitutions": True,
                                "env": ["MACHINE=E2_HIGHCPU_8", "USD_PER_MINUTE=0.0156"]}
    assert set(BUILD) == {"steps", "timeout", "options"}
    for s in BUILD["steps"]:                 # nothing that lets a step fail, or run out of order
        assert set(s) == {"id", "name", "script"} and s["script"].startswith("#!/bin/sh\nset -eu\n")


# ---- the steps' own scripts, with stand-ins ----

FAKE = r"""#!/bin/sh
printf '%s\n' "${0##*/} $*" >> "$LOG"
"""
GIT = FAKE + r"""case "$1 $2" in
"rev-parse HEAD") echo "$HEAD_IS" ;;
"status --porcelain") printf %s "$DIRTY" ;;
"log -1") case "$*" in *%ct*) echo 1798305479 ;; *) echo 2026-12-26T17:17:59Z ;; esac ;;
"show HEAD:uv.lock") echo lock ;;
esac
"""
WGET = FAKE + r"""case "$*" in
*metadata.google.internal*) echo '{"access_token":"tok.en-1","expires_in":3599}' ;;
*storage.googleapis.com*) exit $UPLOAD_FAILS ;;
esac
"""
DOCKER = FAKE + r"""case "$*" in
login*) cat > "$DIR/password" ;;
"buildx imagetools inspect --raw"*) echo "$RAW" ;;
"buildx imagetools inspect"*) [ -n "$BEFORE" ] && echo "$BEFORE" || exit 1 ;;
"buildx build"*) [ -z "$BUILD_FAILS" ] || exit 1; echo "{ \"containerimage.digest\": \"$BUILT\" }" > "$DIR/build.json" ;;
"buildx version") echo buildx-1 ;;
version*) echo "29 / 29" ;;
"image inspect"*) echo "$LABEL" ;;
run*) exit $T1_CODE ;;
cp*) [ -z "$NO_REPORT" ] || exit 1; mkdir -p "$DIR/report/junit"; echo '{}' > "$DIR/report/t1.json"; echo '<x/>' > "$DIR/report/junit/a.xml" ;;
esac
"""


def step(tmp_path, name, started=1798305479, **change):
    """Run one step's script. /workspace and /tmp become the test's folder. Returns the exit code, the error text and the calls."""
    tools = tmp_path / "bin"
    tools.mkdir(exist_ok=True)
    for tool, text in (("git", GIT), ("wget", WGET), ("docker", DOCKER)):
        (tools / tool).write_text(text, newline="\n")
        (tools / tool).chmod(0o755)
    shutil.copy(ROOT / "toolchain.lock", tmp_path)
    (tmp_path / ".git").mkdir(exist_ok=True)
    if name == "report" and started is not None:
        (tmp_path / ".git/strathe-started").write_text(f"{started}\n")
    here = tmp_path.as_posix()
    script = re.sub("/workspace|/tmp(?=/)", lambda m: here, STEPS[name]["script"])
    log = tmp_path / "calls"
    log.unlink(missing_ok=True)
    env = {**os.environ, **ENV, **dict(e.split("=") for e in BUILD["options"]["env"]), "HEAD_IS": SHA, "DIRTY": "", "UPLOAD_FAILS": "0", "RAW": '{"config": {}}', "BEFORE": "", "BUILT": DIGEST,
           "BUILD_FAILS": "", "LABEL": SHA, "T1_CODE": "0", "NO_REPORT": "", "DIR": here, "LOG": log.as_posix(), **change}
    env["PATH"] = str(tools) + os.pathsep + os.environ["PATH"]
    run = subprocess.run([SH, "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True)
    return run.returncode, run.stderr, log.read_text().splitlines() if log.exists() else []


def test_the_right_commit_is_accepted(tmp_path):
    assert step(tmp_path, "commit")[:2] == (0, "")


def test_the_build_notes_when_it_started_where_git_and_docker_ignore_it(tmp_path):
    before = int(time.time())
    step(tmp_path, "commit")
    assert before <= int((tmp_path / ".git/strathe-started").read_text()) <= time.time()
    assert ".git" in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("change, why", [
    ({"PROJECT_ID": "strathe-studies"}, "project"), ({"TRIGGER_NAME": ""}, "trigger"), ({"TRIGGER_NAME": "other"}, "trigger"),
    ({"REPO_FULL_NAME": "someone/strathe"}, "repository"), ({"COMMIT_SHA": ""}, "commit"), ({"HEAD_IS": "f" * 40}, "commit"),
    ({"SERVICE_ACCOUNT_EMAIL": "1-compute@developer.gserviceaccount.com"}, "sa-build"), ({"DIRTY": "?? extra.py"}, "aren't in the commit"),
    ({"DIRTY": "!! ignored.pyc"}, "aren't in the commit")])
def test_anything_else_is_refused(tmp_path, change, why):
    code, error, _ = step(tmp_path, "commit", **change)
    assert code == 1 and error.startswith("refused: ") and why in error


def test_ignored_files_are_looked_for(tmp_path):
    assert "git status --porcelain --ignored" in step(tmp_path, "commit")[2]


def test_the_image_is_built_as_the_dockerfile_says(tmp_path):
    code, error, calls = step(tmp_path, "image")
    assert (code, error) == (0, "")
    build = next(c for c in calls if c.startswith("docker buildx build"))
    lock = hashlib.sha256(b"lock\n").hexdigest()
    for part in ("--no-cache", "--platform linux/amd64", "--provenance=false", "--sbom=false", f"GIT_SHA={SHA}", "SOURCE_DATE_EPOCH=1798305479",
                 "COMMIT_TIME=2026-12-26T17:17:59Z", f"UV_LOCK_SHA256={lock}",
                 f"--output type=image,name={REPO}:{SHA},push=true,oci-mediatypes=true,rewrite-timestamp=true "):
        assert part in build
    kit = TOOLS["buildkit"]
    assert any(f"--driver-opt image={kit['image']}@{kit['digest']} " in c for c in calls)
    assert (tmp_path / "image.txt").read_text().strip() == f"{REPO}@{DIGEST}"
    assert (tmp_path / "password").read_text().strip() == "tok.en-1"
    assert not any("tok.en-1" in c for c in calls)


def test_a_commit_built_before_must_give_the_same_digest(tmp_path):
    code, _, calls = step(tmp_path, "image", BEFORE=DIGEST)
    build = next(c for c in calls if c.startswith("docker buildx build"))
    assert code == 0 and f"name={REPO},push-by-digest=true," in build and f"{REPO}:{SHA}," not in build
    (tmp_path / "image.txt").unlink()
    code, error, _ = step(tmp_path, "image", BEFORE="sha256:" + "cd" * 32)
    assert code == 1 and "isn't reproducible" in error and not (tmp_path / "image.txt").exists()


@pytest.mark.parametrize("change, why", [({"BUILD_FAILS": "1"}, ""), ({"BUILT": ""}, "no digest"), ({"BUILT": "sha256:12"}, "no digest"),
                                         ({"RAW": '{"manifests": []}'}, "is an index"), ({"LABEL": "f" * 40}, "label"), ({"LABEL": ""}, "label")])
def test_a_wrong_image_goes_no_further(tmp_path, change, why):
    code, error, _ = step(tmp_path, "image", **change)
    assert code != 0 and why in error and not (tmp_path / "image.txt").exists()


def t1_step(tmp_path, **change):
    (tmp_path / "image.txt").write_text(f"{REPO}@{DIGEST}\n")
    return step(tmp_path, "t1", **change)


def test_t1_runs_in_the_pushed_image_without_a_network(tmp_path):
    code, _, calls = t1_step(tmp_path)
    assert code == 0 and (tmp_path / "t1.exit").read_text() == "0\n"
    assert calls[0] == f"docker run --name t1 --network none {REPO}@{DIGEST} python tests/cloudbuild/t1.py --sha {SHA} --out {tmp_path.as_posix()}/report"


@pytest.mark.parametrize("change, kept", [({}, "0"), ({"T1_CODE": "1"}, "1"), ({"T1_CODE": "137"}, "137"), ({"NO_REPORT": "1"}, "99")])
def test_the_verdict_is_t1s_and_the_report_is_saved_first(tmp_path, change, kept):
    assert t1_step(tmp_path, **change)[0] == 0
    assert (tmp_path / "t1.exit").read_text().strip() == kept
    assert step(tmp_path, "report")[0] == 0
    code, error, _ = step(tmp_path, "verdict")
    assert (code, "T1 failed" in error) == ((0, False) if kept == "0" else (1, True))


def test_no_verdict_is_a_failure(tmp_path):
    assert step(tmp_path, "verdict")[0] == 1


def test_the_report_gives_the_minutes_the_cost_and_what_that_leaves_out(tmp_path):
    t1_step(tmp_path)
    started = int(time.time()) - 1800
    assert step(tmp_path, "report", started=started)[0] == 0
    record = json.loads((tmp_path / "report/build.json").read_text())
    assert 30 <= record["minutes"] < 31 and record["usd_per_minute"] == 0.0156 and record["machine"] == "E2_HIGHCPU_8"
    assert record["usd"] == pytest.approx(record["minutes"] * 0.0156, abs=2e-4) and 0.468 <= record["usd"] < 0.4836      # 30 to 31 minutes
    assert "before the first step" in record["cost_leaves_out"]


def test_no_start_time_is_a_failure(tmp_path):
    t1_step(tmp_path)
    assert step(tmp_path, "report", started=None)[0] != 0


def test_the_report_is_written_once_into_the_builds_own_folder(tmp_path):
    t1_step(tmp_path)
    code, error, calls = step(tmp_path, "report")
    assert (code, error) == (0, "")
    sent = [c for c in calls if "storage.googleapis.com" in c]
    names = [c.rsplit("&name=", 1)[1] for c in sent]
    assert names == [f"results%2Fci%2F{SHA}%2Fb-1%2F{f}" for f in ("build.json", "junit%2Fa.xml", "t1.json", "toolchain.lock")]
    assert all("/b/strathe-results/o?uploadType=media&ifGenerationMatch=0&" in c and "Bearer tok.en-1 " in c for c in sent)
    record = json.loads((tmp_path / "report/build.json").read_text())
    assert (record["commit"], record["build_id"], record["image"], record["t1_exit"]) == (SHA, "b-1", f"{REPO}@{DIGEST}", 0)
    assert step(tmp_path, "report", UPLOAD_FAILS="1")[0] != 0
    (tmp_path / "report/core").write_bytes(b"ab\0cd")
    code, error, calls = step(tmp_path, "report")
    assert code == 1 and "core isn't a text file" in error and not any("%2Fcore" in c for c in calls)


# ---- T1 itself ----

def small_t1(tmp_path, monkeypatch, body="def test_a():\n    pass\n", command="pass", sha=SHA, extra=()):
    code = tmp_path / "code"
    code.mkdir()
    (code / "test_x.py").write_text(body)
    for name, text in dict(extra).items():
        (code / name).write_text(text)
    monkeypatch.setattr(t1, "ROOT", code)
    monkeypatch.setenv("STRATHE_GIT_SHA", SHA)
    monkeypatch.setattr(t1.tempfile, "tempdir", str(tmp_path))
    if sys.platform == "win32" and not shutil.which("chmod"):
        pytest.skip("needs chmod, as in the image")
    exit_code = t1.main(["--sha", sha, "--out", str(tmp_path / "out")], {"unit": (".", ["test_x.py", "-p", "no:cacheprovider"])},
                        {"tool": (".", ["-c", command])})
    return exit_code, json.loads((tmp_path / "out/t1.json").read_text())


def test_t1_passes_and_says_what_was_skipped(tmp_path, monkeypatch):
    body = "import pytest\ndef test_a():\n    pass\ndef test_b():\n    pytest.skip('no dataset')\n"
    code, report = small_t1(tmp_path, monkeypatch, body)
    assert code == 0 and report["passed"] and report["commit"] == SHA
    assert report["parts"]["unit"]["skipped"] == {"test_x::test_b": "no dataset"} and report["parts"]["unit"]["tests"] == 2


@pytest.mark.parametrize("body, command", [
    ("def test_a():\n    assert 0\n", "pass"), ("import nothing_here\n", "pass"), ("", "pass"),
    ("import pytest\ndef test_a():\n    pytest.skip('x')\n", "pass"),                          # everything skipped
    ("import os\ndef test_a():\n    os._exit(0)\n", "pass"),                                   # exit 0, and no report
    ("def test_a():\n    pass\n", "raise SystemExit(3)")])
def test_t1_fails_on_any_part_and_still_reports(tmp_path, monkeypatch, body, command):
    code, report = small_t1(tmp_path, monkeypatch, body, command)
    assert code == 1 and not report["passed"] and set(report["parts"]) == {"unit", "tool"}


def test_t1_gives_its_copy_a_git_list_of_exactly_the_images_files_and_no_commit(tmp_path, monkeypatch):
    body = """import subprocess
def git(*a):
    return subprocess.run(["git", *a], capture_output=True, text=True)
def test_list():
    listed = git("ls-files", "-z", "--full-name", ":/").stdout.split("\\0")[:-1]
    assert "ignored.log" in listed and "test_x.py" in listed and ".gitignore" in listed
    assert git("rev-parse", "--verify", "HEAD").returncode != 0
"""
    code, report = small_t1(tmp_path, monkeypatch, body, extra={".gitignore": "*.log\n", "ignored.log": "x"})
    assert code == 0 and report["parts"]["unit"]["tests"] == 1


def test_t1_refuses_another_commits_image(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="refused"):
        small_t1(tmp_path, monkeypatch, sha="f" * 40)


def test_t1_runs_every_test_file():
    """A new folder of tests must be added to T1. test_c0_1 is a script to run by hand: it has no tests for pytest."""
    paths = [(ROOT / folder / p).resolve() for folder, args in [*t1.TESTS.values(), *t1.COMMANDS.values()]
             for p in args if "/test" in p or p in ("proofs", "tests") or p.startswith(("infra/", "test_"))]
    assert all(p.exists() for p in paths)
    found = [p for d in ("calibration", "infra", "proofs", "scripts", "tests") for p in (ROOT / d).rglob("test_*.py") if "venv" not in p.parts]
    left = {p.name for p in found if not any(p == q or q in p.parents for q in paths)}
    assert len(found) > 100 and left == {"test_c0_1_pose_source_equivalence.py"}


def test_t1_runs_what_githubs_check_runs():
    jobs = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))["jobs"]
    steps = [s for job in jobs.values() for s in job["steps"] if s.get("working-directory") == "calibration"]
    runs = [s["run"].split() for s in steps if s.get("run", "").startswith(("python ", "pytest "))]
    mine = [args for _, args in t1.COMMANDS.values()]
    fleet = [r for r in runs if r[0] == "pytest" and "tests/" not in r]
    assert len(runs) == 6 and len(fleet) == 1 and [w for w in fleet[0] if w.endswith(".py")] == t1.FLEET
    smoke = [r[1:] for r in runs if r[0] == "python"]
    assert len(smoke) == 4 and [r for r in smoke if r not in mine] == []


# ---- the merge script ----

GH = r"""#!/bin/sh
printf '%s\n' "$*" >> "$LOG"
case "$*" in
"api repos/AbdoulayeSeydi/strathe/pulls/137") [ -z "$PR_FAILS" ] || exit 1; cat "$DIR/pr.json" ;;
*check-runs*check_name=test*) [ "$RUNS_FAIL" != test ] || exit 1; cat "$DIR/test.json" ;;
*check-runs*check_name=strathe-t1*) [ "$RUNS_FAIL" != t1 ] || exit 1; cat "$DIR/t1.json" ;;
"pr merge"*) ;;
*) exit 9 ;;
esac
"""
CHECK = {"name": "strathe-t1 (strathe-ci)", "head_sha": SHA, "status": "completed", "conclusion": "success", "app": {"id": 10529}}
TEST = {**CHECK, "name": "test", "app": {"id": 15368}}
OPEN = {"state": "open", "draft": False, "base": {"ref": "main"}, "head": {"sha": SHA, "repo": {"full_name": "AbdoulayeSeydi/strathe"}}}
MERGED = f"pr merge 137 --repo AbdoulayeSeydi/strathe --merge --match-head-commit {SHA}"


def merge(tmp_path, args=("137",), pr=OPEN, runs=(CHECK,), test=(TEST,), extra=0, **env):
    if not BASH or not Path(BASH).exists():
        pytest.skip("needs bash")
    (tmp_path / "gh").write_text(GH, newline="\n")
    (tmp_path / "gh").chmod(0o755)
    (tmp_path / "pr.json").write_text(json.dumps(pr))
    for name, listed in (("t1", runs), ("test", test)):
        (tmp_path / f"{name}.json").write_text(json.dumps({"total_count": len(listed) + extra * (name == env.get("HIDE")), "check_runs": list(listed)}))
    log = tmp_path / "calls"
    script = (ROOT / "scripts/merge.sh").read_text(encoding="utf-8")
    env = {**os.environ, "PR_FAILS": "", "RUNS_FAIL": "", "PYTHON": Path(sys.executable).as_posix(), "DIR": tmp_path.as_posix(),
           "LOG": log.as_posix(), "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"], **env}
    run = subprocess.run([BASH, "-c", script, "merge.sh", *args], env=env, capture_output=True, text=True)
    calls = log.read_text().splitlines() if log.exists() else []
    return run.returncode, run.stderr, calls, any(c.startswith("pr merge") for c in calls)


def test_a_pr_with_a_passing_check_on_its_head_is_merged_at_that_head(tmp_path):
    code, error, calls, _ = merge(tmp_path)
    assert (code, error) == (0, "") and calls[-1] == MERGED
    assert len(calls) == 4 and all(f"commits/{SHA}/check-runs" in c for c in calls[1:3])
    assert "app_id=10529" in calls[1] and "check_name=strathe-t1 (strathe-ci)" in calls[1]
    assert "app_id=15368" in calls[2] and "check_name=test " in calls[2]


def test_check_only_changes_nothing(tmp_path):
    code, _, _, merged = merge(tmp_path, ("--check", "137"))
    assert code == 0 and not merged


@pytest.mark.parametrize("which, good", [("runs", CHECK), ("test", TEST)])
@pytest.mark.parametrize("change", [
    None, {"conclusion": "failure"}, {"conclusion": "neutral"}, {"conclusion": "skipped"}, {"conclusion": "cancelled"},
    {"conclusion": "timed_out"}, {"status": "in_progress", "conclusion": None}, {"status": "queued", "conclusion": None},
    {"head_sha": "f" * 40}, {"app": {"id": 1}}, {"name": "strathe-t1"}, "one of two failed"])
def test_a_pr_without_both_checks_passing_on_its_head_is_refused(tmp_path, which, good, change):
    runs = () if change is None else (good, {**good, "conclusion": "failure"}) if isinstance(change, str) else ({**good, **change},)
    code, error, _, merged = merge(tmp_path, **{which: runs})
    assert code == 1 and error.startswith("refused: ") and good["name"] in error and not merged


@pytest.mark.parametrize("which", ["t1", "test"])
def test_checks_that_github_did_not_list_are_a_refusal(tmp_path, which):
    code, _, _, merged = merge(tmp_path, extra=1, HIDE=which)
    assert code == 1 and not merged


@pytest.mark.parametrize("change", [
    {"state": "closed"}, {"draft": True}, {"base": {"ref": "other"}}, {"head": {"sha": SHA, "repo": {"full_name": "someone/strathe"}}},
    {"head": {"sha": SHA, "repo": None}}, {"head": {"sha": "main", "repo": {"full_name": "AbdoulayeSeydi/strathe"}}}])
def test_a_pr_that_cannot_go_into_main_is_refused(tmp_path, change):
    code, error, calls, merged = merge(tmp_path, pr={**OPEN, **change})
    assert code == 1 and error.startswith("refused: it") and len(calls) == 1 and not merged


@pytest.mark.parametrize("env", [{"PR_FAILS": "1"}, {"RUNS_FAIL": "t1"}, {"RUNS_FAIL": "test"}])
def test_an_answer_that_cannot_be_read_is_a_refusal(tmp_path, env):
    code, error, _, merged = merge(tmp_path, **env)
    assert code == 1 and "can't read" in error and not merged


@pytest.mark.parametrize("args", [(), ("",), ("0",), ("137x",), ("-1",), ("137", "138"), ("--force", "137"), ("--check",)])
def test_a_wrong_command_line_is_refused(tmp_path, args):
    code, error, calls, _ = merge(tmp_path, args)
    assert code == 2 and "usage" in error and calls == []
