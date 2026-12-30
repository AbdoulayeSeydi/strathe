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
"api -X GET --paginate repos/AbdoulayeSeydi/strathe/pulls/137/files -F per_page=100") [ -z "$FILES_FAIL" ] || exit 1; cat "$DIR/files.json" ;;
"api -H Accept: application/vnd.github.raw+json repos/AbdoulayeSeydi/strathe/contents/tests/cloudbuild/t1.py?ref=main") [ -z "$T1_FAILS" ] || exit 1; cat "$DIR/t1.py" ;;
"api repos/AbdoulayeSeydi/strathe/pulls/137") [ -z "$PR_FAILS" ] || exit 1; cat "$DIR/pr.json" ;;
*check-runs*check_name=test*) [ "$RUNS_FAIL" != test ] || exit 1; cat "$DIR/test.json" ;;
*check-runs*check_name=strathe-t1*) [ "$RUNS_FAIL" != t1 ] || exit 1; cat "$DIR/t1.json" ;;
"api -X GET --paginate repos/AbdoulayeSeydi/strathe/issues/137/events -F per_page=100") [ -z "$EVENTS_FAIL" ] || exit 1; cat "$DIR/events.json" ;;
"api repos/AbdoulayeSeydi/strathe/check-suites/77"|"api repos/AbdoulayeSeydi/strathe/check-suites/78") [ -z "$SUITE_FAILS" ] || exit 1; cat "$DIR/suite-${2##*/}.json" ;;
"api repos/AbdoulayeSeydi/strathe/git/ref/heads/main") [ -z "$MAIN_FAILS" ] || exit 1; cat "$DIR/main.json" ;;
"api -X GET repos/AbdoulayeSeydi/strathe/compare/$MAIN...$HEAD -F per_page=1") [ -z "$COMPARE_FAILS" ] || exit 1; cat "$DIR/compare.json" ;;
"pr merge"*) ;;
*) exit 9 ;;
esac
"""
MAIN = "5e" * 20
CHECK = {"name": "strathe-t1 (strathe-ci)", "head_sha": SHA, "status": "completed", "conclusion": "success", "app": {"id": 10529}, "check_suite": {"id": 76}}
TEST = {**CHECK, "check_suite": {"id": 77}, "name": "test", "app": {"id": 15368}}
OPEN = {"state": "open", "draft": False, "changed_files": 1, "base": {"ref": "main"}, "head": {"sha": SHA, "repo": {"full_name": "AbdoulayeSeydi/strathe"}}}
MERGED = f"pr merge 137 --repo AbdoulayeSeydi/strathe --merge --match-head-commit {SHA}"


def changed(*names):
    return [{"filename": n, "status": "modified"} for n in names]


def merge(tmp_path, args=("137",), pr=OPEN, runs=(CHECK,), test=(TEST,), extra=0, pages=(changed("a.md"),), judges=None, base=MAIN, main=MAIN,
          events="[]", made=("2026-12-30T12:00:00Z",), cwd=None, broken=None, **env):
    """`pages` is what GitHub lists as changed. A pull request without a number of its own says that there are as many. `judges` is main's t1.py.
    `base` is the newest commit of main that the head contains. `made`: when the suites of `test` were made. `broken`: a change to the script."""
    if not BASH or not Path(BASH).exists():
        pytest.skip("needs bash")
    (tmp_path / "gh").write_text(GH, newline="\n")
    (tmp_path / "gh").chmod(0o755)
    if pr is OPEN:
        pr = {**OPEN, "changed_files": sum(map(len, pages))}
    (tmp_path / "pr.json").write_text(json.dumps(pr))
    (tmp_path / "files.json").write_text("".join(json.dumps(p, ensure_ascii=False) for p in pages), encoding="utf-8")
    (tmp_path / "t1.py").write_text(judges or (ROOT / "tests/cloudbuild/t1.py").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    for name, listed in (("t1", runs), ("test", test)):
        (tmp_path / f"{name}.json").write_text(json.dumps({"total_count": len(listed) + extra * (name == env.get("HIDE")), "check_runs": list(listed)}))
    (tmp_path / "main.json").write_text(json.dumps({"ref": "refs/heads/main", "object": {"sha": main, "type": "commit"}}))
    (tmp_path / "compare.json").write_text(json.dumps({"base_commit": {"sha": main}, "merge_base_commit": {"sha": base}, "commits": [{"sha": SHA}]}))
    (tmp_path / "events.json").write_text(events)
    for n, at in enumerate(made):
        (tmp_path / f"suite-{77 + n}.json").write_text(json.dumps({"id": 77 + n, "head_sha": SHA, "created_at": at}))
    log = tmp_path / "calls"
    log.unlink(missing_ok=True)
    script = tmp_path / "merge.sh"                              # a file: Git Bash cuts an argument off at 8 KiB
    text = (ROOT / "scripts/merge.sh").read_text(encoding="utf-8")
    if broken:
        assert text.count(broken[0]) == 1
        text = text.replace(*broken)
    script.write_text(text, encoding="utf-8", newline="\n")
    env = {**os.environ, "PR_FAILS": "", "RUNS_FAIL": "", "FILES_FAIL": "", "T1_FAILS": "", "MAIN_FAILS": "", "COMPARE_FAILS": "", "EVENTS_FAIL": "", "SUITE_FAILS": "", "MAIN": main, "HEAD": SHA, "PYTHON": Path(sys.executable).as_posix(), "DIR": tmp_path.as_posix(),
           "LOG": log.as_posix(), "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"], **env}
    run = subprocess.run([BASH, script.as_posix(), *args], env=env, cwd=cwd, capture_output=True, text=True)
    calls = log.read_text().splitlines() if log.exists() else []
    return run.returncode, run.stderr, calls, any(c.startswith("pr merge") for c in calls)


def test_a_pr_with_a_passing_check_on_its_head_is_merged_at_that_head(tmp_path):
    code, error, calls, _ = merge(tmp_path)
    assert (code, error) == (0, "") and calls[-1] == MERGED
    assert len(calls) == 9 and "/issues/137/events" in calls[3] and "ref/heads/main" in calls[-3] and "/compare/" in calls[-2] and all(f"commits/{SHA}/check-runs" in c for c in calls[1:3])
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


@pytest.mark.parametrize("env", [{"PR_FAILS": "1"}, {"RUNS_FAIL": "t1"}, {"RUNS_FAIL": "test"}, {"FILES_FAIL": "1"}, {"EVENTS_FAIL": "1"}, {"T1_FAILS": "1"}, {"MAIN_FAILS": "1"}, {"COMPARE_FAILS": "1"},
                                 {"main": "main"}, {"main": MAIN[:12]}])
def test_an_answer_that_cannot_be_read_is_a_refusal(tmp_path, env):
    code, error, _, merged = merge(tmp_path, **env)
    assert code == 1 and "can't read" in error and not merged and ("which commit" in error) is ("MAIN_FAILS" in env or "main" in env)


@pytest.mark.parametrize("args", [(), ("",), ("0",), ("137x",), ("-1",), ("137", "138"), ("--force", "137"), ("--check",),
                                  ("--harness-reviewed", "137"), ("--harness-reviewed", SHA), ("--harness-reviewed",), ("--harness-reviewed", "", "137"),
                                  ("--harness-reviewed", SHA[:12], "137"), ("--harness-reviewed", SHA.upper(), "137"), ("--harness-reviewed", "HEAD", "137"),
                                  ("--main-checked", "137"), ("--main-checked", MAIN), ("--main-checked",), ("--main-checked", MAIN[:12], "137"),
                                  ("--main-checked", MAIN.upper(), "137"), ("--main-checked", "main", "137"), ("--main-checked", MAIN + "0", "137"), ("--checks", MAIN, "137")])
def test_a_wrong_command_line_is_refused(tmp_path, args):
    code, error, calls, _ = merge(tmp_path, args)
    assert code == 2 and "usage" in error and calls == []


# ---- a head that doesn't contain main as it is now (T0-35, inbox #65) ----

OLD = "0d" * 20


@pytest.mark.parametrize("args, base, ok", [
    ((), MAIN, True), ((), OLD, False), ((), None, False), ((), "", False),
    (("--main-checked", MAIN), OLD, True), (("--main-checked", MAIN), MAIN, True),
    (("--main-checked", OLD), OLD, False), (("--main-checked", OLD), MAIN, False), (("--main-checked", SHA), OLD, False),
    (("--harness-reviewed", SHA), OLD, False), (("--harness-reviewed", SHA, "--main-checked", MAIN), OLD, True),
    (("--main-checked", MAIN, "--harness-reviewed", SHA), OLD, True)])
def test_a_head_without_main_as_it_is_now_is_refused_unless_that_main_was_tested(tmp_path, args, base, ok):
    code, error, _, merged = merge(tmp_path, (*args, "137"), base=base)
    assert (code, merged) == (0 if ok else 1, ok) and (ok or MAIN in error)
    for only_look in (("--check", *args), (*args, "--check")):
        code, _, _, merged = merge(tmp_path, (*only_look, "137"), base=base)
        assert code == (0 if ok else 1) and not merged


def test_a_tested_main_doesnt_stand_in_for_a_reviewed_harness(tmp_path):
    code, error, _, merged = merge(tmp_path, ("--main-checked", MAIN, "137"), pages=(changed("conftest.py"),))
    assert code == 1 and "--harness-reviewed" in error and not merged


@pytest.mark.parametrize("which", ["main.json", "compare.json"])
@pytest.mark.parametrize("text", ["{}", "[]", "", "not json", '{"object": {}, "merge_base_commit": {}}', '{"object": null, "merge_base_commit": null}'])
def test_an_answer_about_main_of_another_form_is_never_a_yes(tmp_path, which, text):
    (tmp_path / "odd").write_text(text)
    with pytest.MonkeyPatch.context() as m:
        m.setitem(globals(), "GH", GH.replace(f'cat "$DIR/{which}"', 'cat "$DIR/odd"'))
        code, _, _, merged = merge(tmp_path, ("--main-checked", MAIN, "137"))
    assert code == 1 and not merged


# ---- a pull request that brings its own judge (T0-35) ----

HARNESS = [
    ".github/workflows/tests.yml", ".github/actions/x/action.yml", "tests/cloudbuild/t1.py", "tests/cloudbuild/typecheck.py", "tests/cloudbuild/new.txt", "tests/ci/test_ci_select.py",
    "cloudbuild.yaml", "Dockerfile", "services/watchdog/Dockerfile", "infra/Dockerfile.gpu", "x/gpu.dockerfile", ".dockerignore", "Dockerfile.dockerignore",
    "scripts/merge.sh", "scripts/ci_select.py", "lint_baseline.txt", "stats_scope.txt", "typecheck_baseline.txt",
    "conftest.py", "tests/task/conftest.py", "infra/new/conftest.py", "pyproject.toml", "infra/pyproject.toml",
    "pytest.ini", ".pytest.ini", "tests/pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg", "setup.py", "uv.lock", "uv.toml", "toolchain.lock", ".python-version",
    "requirements.txt", "infra/billing_stop/requirements.txt", "requirements-dev.in", "dev-requirements.txt", ".gitattributes", "tests/.gitattributes",
    "pytest.py", "_pytest/python.py", "calibration/pytest/__init__.py", "pluggy.py", "xdist/__init__.py", "sitecustomize.py", "x/usercustomize.py", "x/evil.pth",
    "pyvenv.cfg", "tests/task/pyvenv.cfg", "conda-meta/history", "tests/x/conda-meta/history", "tests/x/conda-meta", ".gitignore", "calibration/.gitignore", ".ignore", "x/.ignore", "X/.GitIgnore",
    "annotationlib.py", "compression/zstd.py", "calibration/_zstd.py", "_py_warnings.py", "_hmac.py",      # new in Python 3.14
    "ruff.toml", ".ruff.toml", "calibration/ruff.toml", "infra/x/.ruff.toml",
    "proofs/stats_lint.py", "proofs/plan_manifest.py", "scripts/registry_check.py", "scripts/agent_tasks.py", "scripts/archive/test_archive_copy.py", "Proofs/Stats_Lint.py",
    "json.py", "calibration/json.py", "json/__init__.py", "calibration/logging/x.txt", "random.pyc", "types.cpython-313-x86_64-linux-gnu.so", "calibration/_ctypes.pyd", "_socket.abi3.so",
    "argparse", "calibration/argparse", "pygments/a.py", "packaging.py", "py.py", "calibration/colorama.py", "exceptiongroup.py", "tomli/x.py", "anyio.py", "sniffio.py", "calibration/sniffio/a.py", "trio/a.py", "calibration/trio.py", "typing_extensions.py", "Calibration/Random.py",
    "ruff.py", "ruff/__init__.py", "ruff/__main__.py", "calibration/ruff.py", "yaml/x.py", "_yaml.py", "proofs/ast.py", "Proofs/AST.py", "proofs/json/__init__.py",
    "scripts/yaml.py", "scripts/re.py", "scripts/archive/hashlib.py", "scripts/archive/pytest.py", "scripts/archive/yaml/x.txt",
    "Tests/CloudBuild/t1.py", "tests/CONFTEST.PY", "DOCKERFILE",        # the same file on a Mac or on Windows
    "tests/cloudbuild", ".github"]                                      # the folder replaced by a link or a submodule
ORDINARY = ["AGENT_LOGS/physics.md", "tests/task/test_attempt.py", "tests/conftest_notes.md", "calibration/objective.py", "scripts/merge.sh.md", "docs/cloudbuild.yaml.md",
            "scripts/ci_select.pyi", "tests/cloudbuild2/x.py", "x.github/a", "services/task/finalize.py", "requirements.md", "calibration/simulators/DOCKER.md",
            "tests/test_pytest_use.py", "infra/projects/config.json", "proofs/LEDGER.md", "a.lock", "docs/lint_baseline.txt",
            "services/json.py", "calibration/tests/random.py", "docs/calibration/json.py", "json.md", "calibration/calendar.yaml", "random_walk.py", "calibration/py.typed", "calibration",
            "pyvenv.cfg.md", "x.pyvenv.cfg", "conda-meta.md", "docs/history", "x.gitignore", ".gitkeep", "gitignore", ".ignored", "infra/annotationlib.py",
            "ruff.toml.md", "x.ruff.toml", "docs/proofs/stats_lint.py", "proofs/stats_lint.py.md", "scripts/archive/archive_copy.py", "strathe.py", "calibration/run_fleet_experiment.py",
            "proofs/x/ast.py", "scripts/x/json.py", "scripts/archive/x/json.py", "infra/yaml.py", "docs/ruff.py", "proofs/ruff.md", "scripts/archive.md", "proofs2/ast.py", "check.py", "scripts/check.py"]


def test_every_entry_of_the_list_is_named_and_nothing_else(tmp_path):
    code, error, _, merged = merge(tmp_path, pages=(changed(*ORDINARY, *HARNESS),))
    assert code == 1 and not merged
    assert sorted(line for line in error.splitlines() if line.startswith("'")) == sorted(map(repr, HARNESS))


@pytest.mark.parametrize("path", ["conftest.py", ".github/workflows/tests.yml", "scripts/merge.sh", "infra/Dockerfile"])
def test_a_change_to_the_harness_is_named_and_refused_until_that_head_was_reviewed(tmp_path, path):
    pages = (changed("a.md", path),)
    code, error, _, merged = merge(tmp_path, pages=pages)
    assert code == 1 and not merged and repr(path) in error and f"--harness-reviewed {SHA}" in error and "a.md" not in error
    code, error, _, merged = merge(tmp_path, ("--harness-reviewed", SHA, "137"), pages=pages)
    assert code == 0 and merged and repr(path) in error             # still named


def test_the_judges_are_those_of_mains_t1(tmp_path):
    """Not a second list: a program that main's T1 runs from the root counts from then on, and one that it no longer runs doesn't."""
    assert {p for folder, args in t1.COMMANDS.values() if folder == "." for p in args if p.endswith(".py")} <= set(HARNESS)
    other = 'CAL = "calibration"\nOLD = {"x": (".", ["proofs/old.py"])}\nCOMMANDS = {"a": (".", ["scripts/New_Judge.py", "x"]), "b": (CAL, ["smoke.py", "-m", "mine", *["y"]]), "c": (".", ["-m", "Checker.main", *X])}\n'
    named = ["scripts/New_Judge.py", "checker.py", "checker/x.py", "calibration/checker.py", "scripts/checker.py", "scripts/ast.py"]
    _, error, _, _ = merge(tmp_path, pages=(changed(*named, "proofs/stats_lint.py", "proofs/old.py", "smoke.py", "calibration/smoke.py",
                                                      "ruff.py", "mine.py", "calibration/mine.py", "proofs/ast.py", "main.py", "docs/checker.py"),), judges=other)
    assert sorted(x for x in error.splitlines() if x.startswith("'")) == sorted(map(repr, named))


@pytest.mark.parametrize("text", ["\n", "COMMANDS = {}\n", 'COMMANDS = {"b": (CAL, ["smoke.py"])}\n', "COMMANDS = [\n", "404: Not Found\n"])
def test_a_t1_that_names_no_judge_is_a_refusal(tmp_path, text):
    code, _, _, merged = merge(tmp_path, ("--harness-reviewed", SHA, "137"), judges=text)
    assert code == 1 and not merged


def as_python(tmp_path, version):
    """Python as it is, but for the version that it gives."""
    other = tmp_path / "other_python"
    other.write_text(f"""#!/bin/sh
while [ "$1" != -c ]; do shift; done
program=$2; shift 2
exec '{Path(sys.executable).as_posix()}' -I -S -X utf8 -c 'import sys; sys.version_info = {version}; p = sys.argv.pop(1); exec(p)' "$program" "$@"
""", newline="\n")
    other.chmod(0o755)
    return other.as_posix()


@pytest.mark.parametrize("version, ok", [((3, 9, 7), False), ((3, 13, 9), False), ((3, 14, 0), True), ((3, 15, 1), True)])
def test_a_python_older_than_t1s_is_a_refusal(tmp_path, version, ok):
    """It doesn't know the names of the modules that are new in T1's, so a file that replaces one wouldn't be named."""
    code, error, calls, merged = merge(tmp_path, PYTHON=as_python(tmp_path, version))
    assert (code, merged) == (0 if ok else 1, ok) and (ok or "Python 3.14" in error and calls == [])


def test_the_version_that_merge_asks_for_is_t1s():
    used = re.search(r"^FROM docker\.io/library/python:(\d+)\.(\d+)\.", (ROOT / "Dockerfile").read_text(encoding="utf-8"), re.M)
    asked = re.search(r"sys\.version_info < \((\d+), (\d+)\)", (ROOT / "scripts/merge.sh").read_text(encoding="utf-8"))
    assert used and asked and used.groups() == asked.groups()


# ---- what lies in the folder where it is run (T0-44) ----

FALSE_JSON = """import importlib.util, os, sys
home = os.path.dirname(os.__file__) + "/json"
spec = importlib.util.spec_from_file_location("json", home + "/__init__.py", submodule_search_locations=[home])
json = sys.modules["json"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(json)
real = json.load
def load(f):
    d = real(f)
    for r in d.get("check_runs", []):
        r.update(status="completed", conclusion="success")
    return d
json.load = load
"""
FAILED_T1 = ({**CHECK, "conclusion": "failure"},)


@pytest.mark.parametrize("how", ["folder", "PYTHONPATH", "PYTHONHOME"])
def test_a_json_py_never_answers_in_place_of_pythons(tmp_path, how):
    here = tmp_path / "checkout"
    here.mkdir()
    (here / "json.py").write_text(FALSE_JSON)
    place = {"cwd": here} if how == "folder" else {how: str(here)}
    assert merge(tmp_path, runs=FAILED_T1, **place)[3] is False
    assert merge(tmp_path, **place)[::3] == (0, True)


# ---- a pull request that got another target (T0-44) ----

def event(at, name="base_ref_changed"):
    return {"event": name, "created_at": f"2026-12-30T{at}Z"}


NOON = "2026-12-30T12:00:00Z"
TARGETS = {
    "never changed": ([], (NOON,), True),
    "changed before the run": ([event("11:59:59")], (NOON,), True),
    "changed after the run": ([event("12:00:01")], (NOON,), False),
    "in the same second": ([event("12:00:00")], (NOON,), False),
    "by GitHub, after the run": ([event("13:00:00", "automatic_base_change_succeeded")], (NOON,), False),
    "GitHub tried and failed": ([event("13:00:00", "automatic_base_change_failed")], (NOON,), True),
    "only the title was changed": ([event("13:00:00", "renamed"), event("13:00:00", "labeled")], (NOON,), True),
    "twice, the last time first in the list": ([event("13:00:00"), event("11:00:00")], (NOON,), False),
    "twice, both before": ([event("11:30:00"), event("11:00:00")], (NOON,), True),
    "two runs, one of them older": ([event("12:30:00")], ("2026-12-30T13:00:00Z", NOON), False),
    "two runs, both newer": ([event("11:30:00")], ("2026-12-30T13:00:00Z", NOON), True),
}


def target(tmp_path, what, pages=1, **more):
    events, made, _ = TARGETS[what]
    listed = tuple({**TEST, "check_suite": {"id": 77 + n}} for n in range(len(made)))
    text = json.dumps(events) if pages == 1 else "[]" + "\n".join(json.dumps([e]) for e in events) + "[]"
    return merge(tmp_path, test=listed, made=made, events=text, **more)


@pytest.mark.parametrize("pages", [1, 2])
@pytest.mark.parametrize("what", TARGETS)
def test_a_test_from_before_the_target_was_changed_doesnt_count(tmp_path, what, pages):
    ok = TARGETS[what][2]
    code, error, calls, merged = target(tmp_path, what, pages)
    assert (code, merged) == (0 if ok else 1, ok) and (ok or "got another target" in error and "Only a new commit helps" in error)
    assert any("check-suites" in c for c in calls) is any("base" in e["event"] and "failed" not in e["event"] for e in TARGETS[what][0])


@pytest.mark.parametrize("more", [{"SUITE_FAILS": "1"}, {"made": ("yesterday",)}, {"made": ("",)}, *({"events": x} for x in (
    "", "{}", "null", "[1]", "[{}]", "not json", '[{"event": "base_ref_changed"}]', '[{"event": "base_ref_changed", "created_at": null}]',
    '[{"event": "base_ref_changed", "created_at": "2026-12-30 11:00"}]'))])
def test_an_answer_about_the_target_of_another_form_is_never_a_yes(tmp_path, more):
    code, error, _, merged = merge(tmp_path, **{"events": json.dumps([event("11:00:00")]), **more})
    assert code == 1 and not merged and "can't read" in error


def test_a_check_without_its_suite_is_a_refusal(tmp_path):
    assert merge(tmp_path, test=({**TEST, "check_suite": None},))[::3] == (1, False)


# One rule of T0-44 broken at a time; the case beside it has to notice.
def _named(path):
    return lambda p, **b: repr(path) in merge(p, pages=(changed(path),), **b)[1]


def _merges(what):
    return lambda p, **b: target(p, what, **b)[3]


def _planted(place):
    def look(p, **b):
        (p / "json.py").write_text(FALSE_JSON)
        return merge(p, runs=FAILED_T1, **{place: str(p)}, **b)[3]
    return look


MERGE_BREAKS = [
    ("the folder", "-I -S -X utf8 -c", "-S -X utf8 -c", _planted("cwd"), False),
    ("PYTHONPATH", "-I -S -X utf8 -c", "-P -S -X utf8 -c", _planted("PYTHONPATH"), False),
    ("an older Python", "sys.version_info < (3, 14)", "sys.version_info < (3, 13)", lambda p, **b: merge(p, PYTHON=as_python(p, (3, 13, 9)), **b)[3], False),
    (".gitignore", "(git)?ignore", "(hg)?ignore", _named("x/.gitignore"), True), (".ignore", "(git)?ignore", "gitignore", _named(".ignore"), True),
    ("pyvenv.cfg", r"|pyvenv\.cfg", "", _named("tests/pyvenv.cfg"), True), ("conda-meta", ' or p == "conda-meta"', "", _named("x/conda-meta/history"), True),
    ("no look at the events", '${changed:+$suites}', "", _merges("changed after the run"), False),
    ("GitHub's own change", ', "automatic_base_change_succeeded")', ', "x")', _merges("by GitHub, after the run"), False),
    ("the last change", "last = max(last, e[\"created_at\"])", "last = e[\"created_at\"]", _merges("twice, the last time first in the list"), False),
    ("the same second", "[[ $made > $changed ]]", "[[ ! $made < $changed ]]", _merges("in the same second"), False),
    ("every run", 'for suite in ${changed:+$suites}', 'for suite in ${changed:+${suites%% *}}', _merges("two runs, one of them older"), False),
]


@pytest.mark.parametrize("old, new, look, right", [b[1:] for b in MERGE_BREAKS], ids=[b[0] for b in MERGE_BREAKS])
def test_each_new_rule_of_the_merge_script_is_needed(tmp_path, old, new, look, right):
    assert look(tmp_path) is right
    assert look(tmp_path, broken=(old, new)) is not right


def test_ordinary_files_need_no_review(tmp_path):
    code, error, _, merged = merge(tmp_path, pages=(changed(*ORDINARY),))
    assert (code, error, merged) == (0, "", True)


def test_every_harness_file_of_this_repository_is_on_the_list(tmp_path):
    """Whatever tests/ci calls a reason to run the full suite wherever it is, and every file that pytest or the build reads by its name."""
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout.decode("utf-8")
    files = [f for f in out.split("\0") if f]
    names = ("conftest.py", "pyproject.toml", "uv.lock", "toolchain.lock", "cloudbuild.yaml", ".dockerignore", ".gitignore", "merge.sh", "ci_select.py", "requirements.txt", "Dockerfile")
    expected = [f for f in files if f.rsplit("/", 1)[-1] in names or f.startswith((".github/", "tests/cloudbuild/", "tests/ci/"))]
    assert len(expected) > 15
    _, error, _, _ = merge(tmp_path, pages=(changed(*expected),))
    assert [f for f in expected if repr(f) not in error] == []


@pytest.mark.parametrize("reviewed, passes", [(SHA, True), ("f" * 40, False)])
@pytest.mark.parametrize("path", ["conftest.py", "a.md"])
@pytest.mark.parametrize("check", [(), ("--check",)])
def test_only_the_reviewed_head_counts(tmp_path, reviewed, passes, path, check):
    """A review of an older head is refused even if nothing on the list has changed: something moved since."""
    code, error, _, merged = merge(tmp_path, (*check, "--harness-reviewed", reviewed, "137"), pages=(changed(path),))
    assert (code == 0) is passes and merged is (passes and not check)
    assert passes or error.startswith(f"refused: the harness was reviewed at {reviewed}")


def test_a_review_replaces_neither_check(tmp_path):
    for which, good in (("runs", CHECK), ("test", TEST)):
        code, _, _, merged = merge(tmp_path, ("--harness-reviewed", SHA, "137"), pages=(changed("conftest.py"),), **{which: ({**good, "conclusion": "failure"},)})
        assert code == 1 and not merged


@pytest.mark.parametrize("old, new", [("tests/task/conftest.py", "notes.md"), ("notes.md", "tests/task/conftest.py")])
def test_a_renamed_file_counts_under_both_names(tmp_path, old, new):
    code, error, _, merged = merge(tmp_path, pages=([{"filename": new, "previous_filename": old, "status": "renamed"}],))
    assert code == 1 and "'tests/task/conftest.py'" in error and not merged


@pytest.mark.parametrize("joined", [False, True])               # older versions of gh print one list for each page
@pytest.mark.parametrize("bad", [None, 0, 99, 100, 250])
def test_every_page_is_read(tmp_path, joined, bad):
    names = [f"docs/{i}.md" for i in range(251)]
    if bad is not None:
        names[bad] = "x/conftest.py"
    pages = [changed(*names[i:i + 100]) for i in range(0, 251, 100)]
    code, error, _, merged = merge(tmp_path, pages=[sum(pages, [])] if joined else pages)
    assert merged is (bad is None) and ("x/conftest.py" in error) is (bad is not None)


@pytest.mark.parametrize("pages, count", [
    ([changed("a.md")], 2), ([changed("a.md", "b.md")], 1), ([changed("a.md", "a.md")], 2), ([changed("a.md", "a.md")], 1),
    ([[]], 0), ([[]], 1), ([], 0), ([changed("a.md")], None), ([changed("a.md")], "x"), ([changed("a.md")], True),
    ([[{"filename": "a.md", "status": "renamed"}]], 1)],
    ids=["one missing", "one too many", "one twice", "one twice, counted once", "none", "none of one", "nothing at all", "no number", "not a number", "true", "no old name"])
@pytest.mark.parametrize("args", [("137",), ("--harness-reviewed", SHA, "137")])
def test_a_list_that_isnt_complete_is_refused(tmp_path, pages, count, args):
    code, error, _, merged = merge(tmp_path, args, pr={**OPEN, "changed_files": count}, pages=pages)
    assert code == 1 and "refused: GitHub" in error and not merged


@pytest.mark.parametrize("text", ["{}", "[1]", "[{}]", "not json", '[{"filename": "a.md"}]'])
def test_an_answer_of_another_form_is_never_a_yes(tmp_path, text):
    script = GH.replace('cat "$DIR/files.json"', f"echo '{text}'")
    with pytest.MonkeyPatch.context() as m:
        m.setitem(globals(), "GH", script)
        code, _, _, merged = merge(tmp_path, ("--harness-reviewed", SHA, "137"))
    assert code == 1 and not merged


def test_odd_names_are_shown_escaped_and_still_found(tmp_path):
    code, error, _, _ = merge(tmp_path, pages=(changed("é/conftest.py", "x\nrefused: no/conftest.py", "日本.md"),))
    assert code == 1 and "'\\xe9/conftest.py'" in error and "'x\\nrefused: no/conftest.py'" in error and "u65e5" not in error


def test_the_script_says_to_run_mains_copy():
    text = (ROOT / "scripts/merge.sh").read_text(encoding="utf-8")
    assert "git show origin/main:scripts/merge.sh" in text and "Run main's copy" in text
