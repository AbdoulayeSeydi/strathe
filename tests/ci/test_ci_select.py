"""The selection behind GitHub's check (scripts/ci_select.py, T0-23): what it runs, and that a doubt never skips the calibration suite."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import ci_select as c  # noqa: E402

FULL, SKIP = True, False

TABLE = [
    # one path that can skip it
    (["infra/projects/check.py"], SKIP),
    (["proofs/LEDGER.md"], SKIP),
    (["AGENT_LOGS/platform.md", "AGENT_TASKS.yaml"], SKIP),
    (["REMEDIATION_PLAN.md", "proofs/PLAN_AMENDMENTS.md", "proofs/test_p0_1.py"], SKIP),
    (["data_registry/schema.json", "scripts/registry_check.py", "tests/registry/test_registry_check.py"], SKIP),
    (["scripts/archive/archive_copy.py", ".claude/agents/reviewer.md", "setup/create_agent_user.sh"], SKIP),
    (["tests/packaging/test_packaging.py"], SKIP),
    (["jobs/schema/job.schema.json", "jobs/schema/validate.py", "jobs/prices.yaml", "tests/jobs/test_job_schema.py"], SKIP),
    (["services/coordinator/cost.py", "tests/coordinator/test_cost.py"], SKIP),
    (["scripts/archive_pull.py", "scripts/archive/delete_partner.py", "tests/archive_pull/test_archive_pull.py"], SKIP),
    # the review's list of what always runs it
    (["calibration/dynamics_model.py"], FULL),
    (["calibration/README.md"], FULL),
    (["conftest.py"], FULL),
    (["proofs/conftest.py"], FULL),
    (["pyproject.toml"], FULL),
    (["infra/pyproject.toml"], FULL),
    (["uv.lock"], FULL),
    (["toolchain.lock"], FULL),
    (["requirements.txt"], FULL),
    (["infra/billing_stop/requirements.txt"], FULL),
    (["requirements-dev.in"], FULL),
    (["setup.cfg"], FULL),
    (["Dockerfile"], FULL),
    (["infra/Dockerfile"], FULL),
    (["infra/Dockerfile.gpu"], FULL),
    (["services/coordinator/Dockerfile"], FULL),
    (["services/coordinator/requirements.txt"], FULL),
    (["services/pyproject.toml"], FULL),
    (["jobs/conftest.py"], FULL),
    ([".github/workflows/tests.yml"], FULL),
    ([".github/CODEOWNERS"], FULL),
    (["scripts/ci_select.py"], FULL),
    (["tests/ci/test_ci_select.py"], FULL),
    # files outside calibration/ that the suite reads
    (["LIMITS.md"], FULL),
    (["README.md"], FULL),
    (["LAB_GUIDE.md"], FULL),
    (["strathe.py"], FULL),
    (["data/download_dataset.sh"], FULL),
    (["calibration_output/metrics.json"], FULL),
    (["calibration_output_10hz_coriolis/metrics.json"], FULL),
    # one such path among many others is enough, wherever it is in the list
    (["infra/projects/check.py", "calibration/objective.py"], FULL),
    (["calibration/objective.py", "infra/projects/check.py"], FULL),
    (["proofs/a.py", "AGENT_TASKS.yaml", "LIMITS.md", "infra/a.py"], FULL),
    # fail closed: nothing, the unknown, and near misses
    ([], FULL),
    ([""], FULL),
    (["new_file.md"], FULL),
    (["new_folder/file.py"], FULL),
    (["scripts/new_script.py"], FULL),
    ([".gitignore"], FULL),
    ([".gitmodules"], FULL),
    (["PROJECT_STATUS.md"], FULL),
    (["infra"], FULL),                          # a folder replaced by a file, link or submodule
    (["infra2/a.py"], FULL),
    (["jobs"], FULL),
    (["services"], FULL),
    (["strathe_jobs/x.yaml"], FULL),
    (["Jobs/x.yaml"], FULL),
    (["calibration/jobs/x.yaml"], FULL),
    (["scripts/archive_pull.py.bak"], FULL),
    (["scripts/archive_pull/a.py"], FULL),
    (["services/coordinator/cost.py", "calibration/objective.py"], FULL),
    (["infrastructure.md"], FULL),
    (["x/infra/a.py"], FULL),
    (["x/CLAUDE.md"], FULL),
    (["CLAUDE.md.py"], FULL),
    (["Infra/a.py"], FULL),
    (["INFRA/Conftest.py"], FULL),
    (["Calibration/a.py"], FULL),
    (["tests/CI/a.py"], FULL),
    (["infra/DOCKERFILE"], FULL),
    ([" infra/a.py"], FULL),
    (["infra\\a.py"], FULL),
    (["infra/a.py\ncalibration/b.py"], SKIP),   # one odd file name inside infra/, not two paths
]


@pytest.mark.parametrize("paths, full", TABLE, ids=lambda v: repr(v)[:70])
def test_what_each_list_of_changed_files_runs(paths, full):
    got, reason = c.choose(paths)
    assert got is full, reason
    assert reason


# ---------------------------------------------------------------- with real git: the test merge GitHub checks out

def _git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                        "-c", "core.autocrlf=false", *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def _write(repo, path, text):
    f = Path(repo, path)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


@pytest.fixture
def pr(tmp_path):
    """make(change) -> (env, repo): HEAD is the merge of a pull request into a main that has moved on in calibration/ meanwhile."""
    def make(change, files=None):
        repo = tmp_path / "repo"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        for p in ("calibration/a.py", "calibration/a2.py", "infra/b.py", "proofs/c.py", "proofs/c2.py", "LIMITS.md"):
            _write(repo, p, f"{p}\n" * 20)
        for p, text in (files or {}).items():
            _write(repo, p, text)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "start")
        _git(repo, "switch", "-qc", "topic")
        change(repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "change", "--allow-empty")
        head = _git(repo, "rev-parse", "HEAD")
        _git(repo, "switch", "-q", "main")
        _write(repo, "calibration/later.py", "main moved on\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "later")
        _git(repo, "merge", "-q", "--no-ff", "-m", "test merge", "topic")
        event = tmp_path / "event.json"
        event.write_text(json.dumps({"pull_request": {"base": {"ref": "main"}, "head": {"sha": head}}}), encoding="utf-8")
        return {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_EVENT_PATH": str(event)}, str(repo)
    return make


def test_a_pull_request_is_judged_by_its_own_changes_not_by_what_main_did_since(pr):
    env, repo = pr(lambda r: _write(r, "infra/b.py", "new\n"))
    full, reason = c.select(env, repo)
    assert full is False, reason


@pytest.mark.parametrize("change", [
    lambda r: _write(r, "calibration/a.py", "new\n"),
    lambda r: _write(r, "calibration/é ü.py", "new\n"),
    lambda r: _git(r, "mv", "calibration/a.py", "infra/a.py"),
    lambda r: _git(r, "mv", "infra/b.py", "calibration/b.py"),
    lambda r: _git(r, "rm", "-q", "calibration/a.py"),
    lambda r: _git(r, "rm", "-q", "LIMITS.md"),
    lambda r: None,
], ids=["edit", "odd name", "moved out", "moved in", "deleted", "deleted LIMITS.md", "nothing changed"])
def test_these_pull_requests_run_the_full_suite(pr, change):
    env, repo = pr(change)
    assert c.select(env, repo)[0] is True


def test_deleting_and_moving_inside_the_listed_folders_still_skips(pr):
    env, repo = pr(lambda r: (_git(r, "rm", "-q", "proofs/c.py"), _git(r, "mv", "infra/b.py", "proofs/b.py")))
    full, reason = c.select(env, repo)
    assert full is False and "all 3 changed" in reason     # the old and the new path of the move, and the deletion


def test_when_the_changes_or_the_base_are_unknown_the_full_suite_runs(pr, tmp_path):
    env, repo = pr(lambda r: _write(r, "infra/b.py", "new\n"))
    assert c.select(env, repo)[0] is False                  # the control: only the doubt below changes the answer
    for name in ("push", "schedule", "workflow_dispatch", "merge_group", "pull_request_target", "", None):
        assert c.select({**env, "GITHUB_EVENT_NAME": name}, repo)[0] is True, name
    assert c.select({}, repo)[0] is True
    assert c.select({"GITHUB_EVENT_NAME": "pull_request"}, repo)[0] is True
    assert c.select(env, str(tmp_path / "nowhere"))[0] is True
    good = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    bad = tmp_path / "bad.json"
    for text in ("", "{}", "[]", '{"pull_request": null}', json.dumps({"pull_request": {**good["pull_request"], "base": {"ref": "release"}}}),
                 json.dumps({"pull_request": {**good["pull_request"], "head": {"sha": "0" * 40}}})):
        bad.write_text(text, encoding="utf-8")
        assert c.select({**env, "GITHUB_EVENT_PATH": str(bad)}, repo)[0] is True, text


def test_a_checkout_that_is_not_the_test_merge_runs_the_full_suite(pr, tmp_path):
    env, repo = pr(lambda r: _write(r, "infra/b.py", "new\n"))
    shallow = tmp_path / "shallow"
    for depth, full in ((1, True), (2, False)):             # the workflow checks out 2 commits deep; 1 hides the parents
        subprocess.run(["git", "clone", "-q", "--depth", str(depth), Path(repo).as_uri(), f"{shallow}{depth}"], check=True)
        got, reason = c.select(env, f"{shallow}{depth}")
        assert got is full, reason
    first, head = _git(repo, "rev-parse", "HEAD^1"), _git(repo, "rev-parse", "HEAD^2")
    three = _git(repo, "commit-tree", "HEAD^{tree}", "-p", first, "-p", head, "-p", f"{first}^", "-m", "a merge of three")
    _git(repo, "checkout", "-q", three)
    assert c.select(env, repo)[0] is True
    _git(repo, "switch", "-q", "topic")                     # the branch itself, not its merge
    assert c.select(env, repo)[0] is True


# ---------------------------------------------------------------- the verdict: what counts as a pass

RESULTS = ("success", "failure", "cancelled", "skipped", "", None)
PASSES = {("success", "success", "success", f) for f in ("true", "false", "", None, "False")} | {("success", "success", "skipped", "false")}


def test_only_these_results_pass():
    """Every combination: a part that failed, was cancelled, was skipped or didn't report never passes, but for the one skip that was chosen."""
    got = {(a, b, s, f) for a in RESULTS for b in RESULTS for s in RESULTS for f in ("true", "false", "", None, "False")
           if not c.verdict(a, b, s, f)}
    assert got == PASSES


def _run(tmp_path, command, **env):
    summary = tmp_path / "summary.md"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ci_select.py"), *command], capture_output=True, text=True, cwd=tmp_path,
                       env={**{k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}, "GITHUB_STEP_SUMMARY": str(summary), **env})
    return r, summary.read_text(encoding="utf-8") if summary.exists() else ""


def test_the_command_prints_one_output_line_and_a_summary(pr, tmp_path):
    env, repo = pr(lambda r: _write(r, "infra/b.py", "new\n"))
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ci_select.py"), "select"], capture_output=True, text=True, cwd=repo,
                       env={**os.environ, **env, "GITHUB_STEP_SUMMARY": str(tmp_path / "s.md")})
    assert (r.returncode, r.stdout) == (0, "full=false\n"), r.stderr
    assert "skipped" in (tmp_path / "s.md").read_text(encoding="utf-8")
    r, summary = _run(tmp_path, ["select"], GITHUB_EVENT_NAME="push")
    assert (r.returncode, r.stdout) == (0, "full=true\n") and "runs in full" in summary


def test_a_file_name_cant_add_an_output_line():
    """A name with a line break is reported escaped, so nothing in it can pass for the selection's own output."""
    full, reason = c.choose(["calibration/x\nfull=false"])
    assert full is True and "\n" not in reason


def test_the_verdict_command_fails_unless_everything_passed(tmp_path):
    ok = dict(SELECTED="success", SHORT="success", SUITE="skipped", FULL="false")
    assert _run(tmp_path, ["verdict"], **ok)[0].returncode == 0
    for change in (dict(FULL="true"), dict(FULL=""), dict(SHORT="failure"), dict(SHORT="skipped"), dict(SUITE="cancelled"), dict(SELECTED="failure")):
        r, summary = _run(tmp_path, ["verdict"], **{**ok, **change})
        assert r.returncode == 1 and "Not passed" in summary, change
    assert _run(tmp_path, ["verdict"])[0].returncode == 1
    assert _run(tmp_path, [])[0].returncode == 2


# ---------------------------------------------------------------- the list itself

def _tracked(*where):
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", *where], capture_output=True, check=True).stdout.decode("utf-8")
    return [f for f in out.split("\0") if f]


def test_the_list_holds_exact_folders_and_files_that_exist():
    tracked = set(_tracked())
    for d in c.SKIP_DIRS:
        assert d.endswith("/") and any(f.startswith(d) for f in tracked), d
    for f in c.SKIP_FILES:
        assert f in tracked and c.why_full(f) is None, f


# The web app (calibration/strathe_web.py) has pages at /jobs/<form>, which are addresses and not the folder jobs/. The app and two of its
# tests also use the bare word, for a job's page and for a folder of their own in tmp_path.
WEB_FORMS = {"arena", "calibrate", "comms_study", "describe_stonefish", "describe_vehicle", "export_sim", "export_stonefish", "fit_link", "fit_sim",
             "fit_stonefish", "fleet", "free_decay", "ingest", "setup_docker", "train_fleet"}
JOBS_WORD_IN = {"calibration/strathe_web.py", "calibration/tests/test_strathe_cli.py", "calibration/tests/test_cli_same_second.py"}


def _is_the_web_apps(rest, file):
    """Whether jobs + rest is the web app's address or its tests' own folder, not the repository's jobs/."""
    return (rest or "/").strip("/.") in WEB_FORMS or rest in (None, "/") and file in JOBS_WORD_IN


def _names_a_listed_path(text, file=""):
    """The listed path that this string names, if any. The suite has its own tests/ folder, so tests/... counts only if calibration/ lacks it."""
    for listed in [d.rstrip("/") for d in c.SKIP_DIRS] + list(c.SKIP_FILES):
        for m in re.finditer(rf"(?<![\w.-]){re.escape(listed)}(?![\w-])(/[\w./-]*)?", text.replace("\\", "/")):
            if listed == "tests" and (ROOT / "calibration" / m.group(0).rstrip("./")).exists():
                continue
            if listed == "jobs" and _is_the_web_apps(m.group(1), file):
                continue
            if m.group(1) or text.strip() == listed or "." in listed:
                return m.group(0)
    return None


def test_the_calibration_code_names_no_listed_path():
    """Every string in calibration/'s Python and in strathe.py, but for docstrings, and every line of its other text files that aren't prose or data.
    It can't see a path put together from pieces that don't name it, or a walk over the whole repository; for those, the suite was also run
    with every listed path deleted (AGENT_LOGS/data_calibration.md, T0-23)."""
    found, seen = [], 0
    for f in _tracked("calibration", "strathe.py"):
        p = ROOT / f
        if p.suffix == ".py":
            tree = ast.parse(p.read_text(encoding="utf-8"))
            prose = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
            texts = [(n.lineno, n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in prose]
        elif p.suffix in (".yaml", ".txt", ".cpp", ".hpp", ".mjs", ".sdf", ".scn", ".xml", ".patch") or p.name == "Dockerfile":
            texts = list(enumerate(p.read_text(encoding="utf-8").splitlines(), 1))
        else:
            continue
        seen += len(texts)
        found += [f"{f}:{line} names {name}" for line, text in texts if (name := _names_a_listed_path(text, f))]
    assert seen > 10_000 and not found, "\n".join(found)


def test_the_web_apps_addresses_are_not_files_in_jobs():
    """So the exception can't hide a real file: each address is one that the app answers, and jobs/ holds nothing of that name."""
    app = (ROOT / "calibration/strathe_web.py").read_text(encoding="utf-8")
    assert WEB_FORMS == set(re.findall(r'path == "/jobs/(\w+)"', app)) | set(re.findall(r"action=/jobs/(\w+)", app))
    assert not WEB_FORMS & {f.split("/")[1].split(".")[0] for f in _tracked("jobs")}
    assert JOBS_WORD_IN <= set(_tracked("calibration"))


@pytest.mark.parametrize("text, name", [
    ("jobs", "jobs"), ("jobs/", "jobs/"), ("../jobs/prices.yaml", "jobs/prices.yaml"), ("jobs/schema/validate.py", "jobs/schema/validate.py"),
    ("services", "services"), ("..\\services\\coordinator", "services/coordinator"), ("scripts/archive_pull.py", "scripts/archive_pull.py"),
    ("jobs/calibrate/x", "jobs/calibrate/x"), ("POST /jobs/calibrate", None), ("strathe_jobs/x", None), ("two jobs run", None),
    ("the services it needs", None),
    ("infra", "infra"), ("../proofs/LEDGER.md", "proofs/LEDGER.md"), ("..\\infra\\projects", "infra/projects"), ("AGENT_TASKS.yaml", "AGENT_TASKS.yaml"),
    ("tests/registry/test_registry_check.py", "tests/registry/test_registry_check.py"), ("scripts/archive", "scripts/archive"),
    ("tests", None), ("tests/test_tether.py", None), ("the proofs are in TETHER_MATH.md", None), ("LIMITS.md", None)])
def test_the_search_for_listed_paths_finds_them(text, name):
    assert _names_a_listed_path(text) == name


def test_the_bare_word_jobs_is_excused_only_in_the_web_apps_files():
    app = "calibration/strathe_web.py"
    assert _names_a_listed_path("jobs", app) is _names_a_listed_path("/jobs/", app) is None
    assert _names_a_listed_path("../jobs/prices.yaml", app) == "jobs/prices.yaml"
    assert _names_a_listed_path("services", app) == "services"
    assert _names_a_listed_path("/jobs/", "calibration/objective.py") == "jobs/"


# ---------------------------------------------------------------- names that Windows refuses (T0-34)

RESERVED = re.compile(r"(con|prn|aux|nul|conin\$|conout\$|com[0-9\u00b9\u00b2\u00b3]|lpt[0-9\u00b9\u00b2\u00b3]) *(\..*)?", re.IGNORECASE)
# "LONGFI~1.TXT" is what Windows also calls a file with a long name, so a file that really has this name can be taken for it, or replace it
SHORT = re.compile(r"(?=[^.]{2,8}(\.|$))[^.]+~[0-9]+(\.[^.]{0,3})?")
LONGEST = 150                                               # UTF-16 units: Windows allows 260 with the folder that the repository is in


def why_windows_refuses(paths):
    """What keeps Windows from checking these files out as they are: {path: reason}. With one such file, `git checkout` stops half-way there,
    and the calibration run, which is on Windows, can't start on main or in any pull request."""
    out, seen = {}, {}
    for path in paths:
        parts = path.split("/")
        for i, part in enumerate(parts):
            if re.search(r'[<>:"|?*\\\x00-\x1f]', part):
                out[path] = "a character that Windows doesn't allow"
            elif part[-1:] in (".", " "):
                out[path] = "a name that ends in a dot or a space"
            elif RESERVED.fullmatch(part):
                out[path] = "a name that Windows keeps for a device"
            elif SHORT.fullmatch(part):
                out[path] = "a name that can be another file's short name"
            here = "/".join(parts[:i + 1])
            other = seen.setdefault(unicodedata.normalize("NFC", here).casefold(), here)
            if other != here:
                out[path] = f"differs from {other!r} only in case or in how a letter is written"
        if len(path.encode("utf-16-le", "surrogatepass")) // 2 > LONGEST:
            out[path] = f"longer than {LONGEST} characters"
    return out


def test_windows_can_check_out_every_file():
    paths = _tracked()
    assert len(paths) > 900 and why_windows_refuses(paths) == {}


@pytest.mark.parametrize("name", [
    "AGENT_LOGS/run 14:30.md", "proofs/what?.md", "a/b*", "a/<b", "a/b>", 'a/b"c', "a|b", "a\\b", "a/tab\t", "a/line\nbreak", "a:b/c.md",
    "infra/aux", "infra/con.md", "NUL", "nul.tar.gz", "x/Com1.txt", "x/lpt9", "x/com\u00b9", "x/aux .txt", "aux/x.md", "CONIN$", "prn/a",
    "x/end.", "x/end ", "x./end", "x /end", "a/" + "b" * 149,
    "a/" + "\U0001f41f" * 75,                                    # 77 characters, 152 units
    "x/LONGFI~1.TXT", "longf~12", "a~1/b.md", "x/ab1c2d~1.h", "x/A~123456.JSO"])
def test_a_name_that_windows_refuses_is_found(name):
    assert list(why_windows_refuses(["ok.md", name])) == [name]


@pytest.mark.parametrize("name", [
    "console.md", "x/aux_1.md", "x/com10.txt", "x/com", "auxiliary/a", "x/a con.md", ".gitignore", "a/.b", "a b/c d.md", "\u00e9/\u00fc.md",
    "x/nul-1", "a/" + "b" * 148, "a/" + "\U0001f41f" * 74, "x/a~b.md", "x/notes.md~", "x/long_name~1.txt", "longfi~12", "x/a~1.text", "~1", "x/1~x", "x/a.b~1"])
def test_an_ordinary_name_is_fine(name):
    assert why_windows_refuses(["ok.md", name]) == {}


@pytest.mark.parametrize("a, b", [("infra/A.md", "infra/a.md"), ("infra/a.md", "Infra/b.md"), ("x/\u00e9.md", "x/e\u0301.md"), ("x/y", "X/Y/z")])
def test_two_names_that_differ_only_in_case_are_found(a, b):
    assert list(why_windows_refuses([a, b])) == [b] and why_windows_refuses([a, a + "2"]) == {}


# ---------------------------------------------------------------- a calibration test that starts to skip (T0-34)

PYTEST_ROOT = {"pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "pyproject.toml", "tox.ini", "setup.cfg", "setup.py"}


def _pytests_own(tmp_path, files, name="r.xml"):
    """pytest's own report of these made-up files, {path: text}, run as the workflow runs the suite. How it names a module depends on its root
    folder, so every file of the repository that decides about that is there too, in its own place."""
    root = tmp_path / "repo"
    shutil.rmtree(root, ignore_errors=True)
    for f in _tracked():
        if f.rsplit("/", 1)[-1] in PYTEST_ROOT:
            _write(root, f, (ROOT / f).read_text(encoding="utf-8"))
    for f, text in files.items():
        _write(root, f, text)
    step = next(s for s in JOBS["calibration"]["steps"] if s.get("name") == "Run regression suite")
    command = step["run"].split()
    assert command[:2] == ["pytest", "tests/"] and command[3:5] == ["-n", "auto"]        # xdist isn't installed for the short tests
    r = subprocess.run([sys.executable, "-m", *command[:2], "-p", "no:cacheprovider", f"--junitxml={tmp_path / name}"], cwd=root / step["working-directory"],
                       capture_output=True, text=True)
    assert (tmp_path / name).exists(), r.stdout + r.stderr
    return str(tmp_path / name)


def _report(tmp_path, *cases, name="r.xml"):
    return _pytests_own(tmp_path, {"calibration/tests/test_made.py": "import pytest\n" + "\n".join(cases)}, name)


PASS = "def test_ok():\n    pass"


@pytest.mark.parametrize("case, reason", [
    ("def test_a():\n    pytest.skip('no time')", "no time"),
    ("@pytest.mark.skipif(True, reason='not here')\ndef test_a():\n    pass", "not here"),
    ("def test_a():\n    pytest.importorskip('no_such_package')", "could not import 'no_such_package'"),
    ("pytest.importorskip('no_such_package')", "could not import 'no_such_package'"),
    ("pytest.skip('all of it', allow_module_level=True)", "all of it"),
    ("@pytest.mark.xfail(reason='known')\ndef test_a():\n    assert 0", "known"),
    ("@pytest.mark.parametrize('x', [])\ndef test_a(x):\n    pass", "got empty parameter set")])
def test_a_skip_that_isnt_on_the_list_fails(tmp_path, case, reason):
    ok, new = _report(tmp_path, PASS, name="ok.xml"), _report(tmp_path, PASS, case)
    assert c.skips([ok]) == ([], [])
    problems, seen = c.skips([ok, new])
    assert len(problems) == len(seen) == 1 and reason in problems[0] and "calibration.tests.test_made::" in problems[0]
    r, summary = _run(tmp_path, ["skips", ok, new])
    assert r.returncode == 1 and "Not passed" in summary and "calibration.tests.test_made::" in summary
    assert _run(tmp_path, ["skips", ok])[0].returncode == 0


def test_a_skip_on_the_list_passes_only_in_its_own_module(tmp_path, monkeypatch):
    new = _report(tmp_path, PASS, "@pytest.mark.skipif(True, reason='not here')\ndef test_a():\n    pass", "pytest.importorskip('os')")
    for listed, passes in ((("calibration.tests.test_made", "not here"), True), (("tests.test_made", "not here"), False),
                           (("calibration.tests.test_other", "not here"), False), (("calibration.tests.test_made", "not"), False)):
        monkeypatch.setattr(c, "MAY_SKIP", {listed})
        problems, seen = c.skips([new])
        assert (not problems) is passes and len(seen) == 1      # what is on the list is still named in the summary


def test_a_report_that_says_nothing_fails(tmp_path):
    empty, broken = tmp_path / "e.xml", tmp_path / "b.xml"
    empty.write_text("<testsuites><testsuite tests='0'/></testsuites>", encoding="utf-8")
    broken.write_text("<testsuites>", encoding="utf-8")
    ok = _report(tmp_path, PASS)
    for reports in ([], [str(empty)], [str(broken)], [str(tmp_path / "none.xml")], [ok, str(empty)]):
        assert c.skips(reports)[0] and _run(tmp_path, ["skips", *reports])[0].returncode == 1, reports


def test_every_entry_on_the_list_is_a_skip_that_exists(tmp_path):
    """Each file of the suite that has one of these reasons, with a test that skips for it, in pytest's own words: all are on the list, under
    the name that pytest gives them, and the list has no others."""
    made = {}
    for f in _tracked("calibration/tests"):
        text = (ROOT / f).read_text(encoding="utf-8") if f.endswith(".py") else ""
        for i, reason in enumerate(sorted({r for _, r in c.MAY_SKIP})):
            if reason in text:
                made[f] = made.get(f, "import pytest\n") + f"@pytest.mark.skipif(True, reason={reason!r})\ndef test_{i}():\n    pass\n"
    problems, seen = c.skips([_pytests_own(tmp_path, made)])
    assert problems == [] and len(seen) == len(c.MAY_SKIP)
    assert not any("DFKI" in reason or "BlueROV2" in reason or "import" in reason for _, reason in c.MAY_SKIP)      # GitHub has those


# ---------------------------------------------------------------- the workflow that uses it

WORKFLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
JOBS = WORKFLOW["jobs"]


def test_the_workflow_runs_for_pull_requests_and_every_push_to_main():
    on = WORKFLOW[True]                                     # YAML 1.1 reads the key `on` as true
    assert on["push"] == {"branches": ["main"]} and on["pull_request"] is None and "schedule" in on and "workflow_dispatch" in on
    # only a pull request's runs share a group: two merges in a row must not cancel each other's run on main
    assert WORKFLOW["concurrency"]["group"] == "${{ github.workflow }}-${{ github.event_name == 'pull_request' && github.ref || github.run_id }}"


def _bash():
    """Git's own bash on Windows, where plain `bash` can be WSL's."""
    if os.name != "nt":
        return shutil.which("bash")
    return str(Path(subprocess.run(["git", "--exec-path"], capture_output=True, text=True, check=True).stdout.strip()).parents[2] / "bin" / "bash.exe")


@pytest.mark.parametrize("on_main, changed, expected", [
    ("real", "infra/b.py", "false"), ("real", "calibration/a.py", "true"),
    ("real", "scripts/ci_select.py", "true"),               # the pull request's copy always says false; main's copy judges it
    ("none", "infra/b.py", "true")], ids=["skips", "calibration", "breaks the script", "main has no script"])
def test_the_selection_step_as_the_workflow_runs_it(pr, tmp_path, on_main, changed, expected):
    script = (ROOT / "scripts" / "ci_select.py").read_text(encoding="utf-8")
    env, repo = pr(lambda r: _write(r, changed, 'print("full=false")\n'), files={"scripts/ci_select.py": script} if on_main == "real" else {})
    step = JOBS["select"]["steps"][-1]
    assert step["id"] == "choose" and JOBS["select"]["outputs"] == {"full": "${{ steps.choose.outputs.full }}"}
    assert JOBS["select"]["steps"][0]["with"] == {"fetch-depth": 2}
    tools = tmp_path / "bin"                                # python3 is this Python, as on GitHub's Linux machines
    tools.mkdir()
    (tools / "python3").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n', encoding="utf-8", newline="\n")
    (tools / "python3").chmod(0o755)
    (tmp_path / "temp").mkdir()
    r = subprocess.run([_bash(), "--noprofile", "--norc", "-eo", "pipefail", "-c", 'export PATH="$(cd "$TOOLS" && pwd):$PATH"\n' + step["run"]], cwd=repo,
                       capture_output=True, text=True, env={**os.environ, **env, "TOOLS": tools.as_posix(), "RUNNER_TEMP": (tmp_path / "temp").as_posix(),
                                                            "GITHUB_OUTPUT": (tmp_path / "out").as_posix(), "GITHUB_STEP_SUMMARY": (tmp_path / "sum").as_posix()})
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "out").read_text(encoding="utf-8") == f"full={expected}\n", r.stderr


def test_the_required_check_always_reports_and_sees_every_job():
    job = JOBS["test"]
    assert "name" not in job and job["if"] == "${{ always() }}"
    assert set(job["needs"]) == set(JOBS) - {"test"} == {"select", "short", "calibration"}
    assert job["steps"][0]["with"] == {"fetch-depth": 2}
    step = job["steps"][-1]
    assert step["env"] == {"SELECTED": "${{ needs.select.result }}", "SHORT": "${{ needs.short.result }}",
                           "SUITE": "${{ needs.calibration.result }}", "FULL": "${{ needs.select.outputs.full }}"}


def _verdict_step(repo, tmp_path, event, results):
    """Runs the workflow's last step as GitHub does, in this checkout. Gives (exit code, what it said)."""
    step = JOBS["test"]["steps"][-1]
    assert step["shell"] == "bash"
    tools, temp = tmp_path / "bin", tmp_path / "temp"
    tools.mkdir(exist_ok=True)
    (tools / "python3").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n', encoding="utf-8", newline="\n")
    (tools / "python3").chmod(0o755)
    shutil.rmtree(temp, ignore_errors=True)
    temp.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    r = subprocess.run([_bash(), "--noprofile", "--norc", "-eo", "pipefail", "-c", 'export PATH="$(cd "$TOOLS" && pwd):$PATH"\n' + step["run"]], cwd=repo,
                       capture_output=True, text=True, env={**env, "TOOLS": tools.as_posix(), "RUNNER_TEMP": temp.as_posix(), "GITHUB_EVENT_NAME": event,
                                                            **dict(zip(("SELECTED", "SHORT", "SUITE", "FULL"), results))})
    return r.returncode, r.stdout + r.stderr


GOOD, BAD = ("success", "success", "success", "true"), ("success", "failure", "success", "true")
ALWAYS_PASSES = "import sys\nsys.exit(0)\n"


@pytest.mark.parametrize("on_main, own, results, passes", [
    ("real", None, GOOD, True), ("real", None, BAD, False),
    ("real", ALWAYS_PASSES, BAD, False),                    # a pull request can't bring its own judge
    ("real", ALWAYS_PASSES, GOOD, True),
    ("real", "", BAD, False),
    ("none", "real", GOOD, True), ("none", "real", BAD, False),     # main has no script yet: the pull request's own
    ("none", None, GOOD, False),                            # nobody has one
    ("empty", "real", GOOD, False)], ids=lambda v: str(v)[:20])
def test_the_verdict_step_judges_with_mains_copy(pr, tmp_path, on_main, own, results, passes):
    script = (ROOT / "scripts" / "ci_select.py").read_text(encoding="utf-8")
    main = {"real": {"scripts/ci_select.py": script}, "none": {}, "empty": {"scripts/ci_select.py": ""}}[on_main]
    text = script if own == "real" else own
    _, repo = pr(lambda r: text is None or _write(r, "scripts/ci_select.py", text), files=main)
    code, said = _verdict_step(repo, tmp_path, "pull_request", results)
    assert (code == 0) is passes, said


def test_the_verdict_step_fails_if_mains_copy_cant_be_told(pr, tmp_path):
    """The control passes; with one commit less, or outside a repository, nobody can say whether main has a script."""
    script = (ROOT / "scripts" / "ci_select.py").read_text(encoding="utf-8")
    _, repo = pr(lambda r: _write(r, "infra/b.py", "new\n"), files={"scripts/ci_select.py": script})
    for depth, passes in ((2, True), (1, False)):
        shallow = tmp_path / f"shallow{depth}"
        subprocess.run(["git", "clone", "-q", "--depth", str(depth), Path(repo).as_uri(), str(shallow)], check=True)
        code, said = _verdict_step(shallow, tmp_path, "pull_request", GOOD)
        assert (code == 0) is passes, said
    bare = tmp_path / "bare"
    _write(bare, "scripts/ci_select.py", script)
    assert _verdict_step(bare, tmp_path, "pull_request", GOOD)[0] != 0
    assert _verdict_step(bare, tmp_path, "push", GOOD)[0] == 0      # on main itself, its own copy is main's
    assert _verdict_step(bare, tmp_path, "push", BAD)[0] == 1


def test_the_calibration_run_checks_every_skip_of_both_suites():
    steps = JOBS["calibration"]["steps"]
    suites = [s for s in steps if re.search(r"(?m)^\s*pytest\b", s.get("run", ""))]
    reports = [re.search(r'--junitxml="([^"]+)"', s["run"]).group(1) for s in suites]
    assert len(set(reports)) == len(suites) == 2
    check = next(s for s in steps if "ci_select.py skips" in s.get("run", ""))
    assert check["if"] == "${{ !cancelled() }}" and steps.index(check) > steps.index(suites[-1])
    assert re.findall(r'"([^"]+)"', check["run"]) == reports
    names = [s.get("name", "") for s in steps]
    prepare = next(i for i, s in enumerate(steps) if "prepare_dfki_tether.py" in s.get("run", ""))
    assert names.index("Fetch DFKI tether dataset") < prepare < steps.index(suites[0])
    out = "data/raw/dfki_rov_tether/strathe_csv"            # where test_ingest_checks.py looks, inside the folder that is cached
    clean, run = steps[prepare]["run"].splitlines()
    assert steps[prepare]["shell"] == "bash" and clean == f"rm -rf {out}"
    assert run.split() == ["python", "calibration/examples/dfki_tether/prepare_dfki_tether.py", "data/raw/dfki_rov_tether/rov_tether_dataset_v1.2", out]


def test_nothing_hides_a_failure():
    for name, job in JOBS.items():
        for part in [job, *job["steps"]]:
            assert "continue-on-error" not in part, name


def test_only_the_calibration_suite_can_be_skipped():
    assert JOBS["calibration"]["if"] == "${{ !cancelled() && needs.select.outputs.full != 'false' }}"
    assert "if" not in JOBS["select"] and "if" not in JOBS["short"] and "needs" not in JOBS["short"]


def test_the_short_tests_are_the_ones_the_review_lists():
    runs = "\n".join(s.get("run", "") for s in JOBS["short"]["steps"])
    for command in ("python -m pytest proofs -q", "python -m pytest tests -q", "python -m pytest infra -q",
                    "python3 scripts/archive/test_archive_copy.py", "python scripts/agent_tasks.py check"):
        assert command in runs, command


@pytest.mark.parametrize("code", [0, 1])
def test_a_short_step_keeps_its_result_and_lists_what_was_skipped(tmp_path, code):
    steps = [s for s in JOBS["short"]["steps"] if "| tee" in s.get("run", "")]
    assert len(steps) == 5
    for i, step in enumerate(steps):
        assert step["if"] == "${{ !cancelled() }}"
        lines = step["run"].splitlines()
        lines[0] = f"(echo 'SKIPPED [1] x.py: no rclone'; echo '3 passed, 1 skipped'; exit {code})" + lines[0][lines[0].index(" 2>&1 | tee"):]
        summary = tmp_path / f"{i}.md"
        r = subprocess.run([_bash(), "--noprofile", "--norc", "-eo", "pipefail", "-c", "\n".join(lines)], capture_output=True, text=True,
                           env={**os.environ, "RUNNER_TEMP": tmp_path.as_posix(), "GITHUB_STEP_SUMMARY": summary.as_posix()})
        assert r.returncode == code, r.stderr
        text = summary.read_text(encoding="utf-8")
        assert "3 passed, 1 skipped" in text and "- SKIPPED [1] x.py: no rclone" in text
