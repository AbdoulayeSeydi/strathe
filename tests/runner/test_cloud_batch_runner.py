"""T0-11G and T0-11P: the runner's refusals (P-0.3), on real temporary Git repositories with a remote on the same disk. GitHub's checks, the registry,
T1's reports and the coordinator are stand-ins, so this shows that the logic is right, not that the real services answer as assumed: no P-check is
claimed. BREAKS, at the end, breaks each rule on purpose and checks that a named case notices."""
import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path
from unittest import mock

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "scripts/cloud_batch_runner.py").read_text(encoding="utf-8")
_spec = importlib.util.spec_from_file_location("job_samples", ROOT / "tests/jobs/test_job_schema.py")
assert _spec and _spec.loader                           # for the type checker: a path that ends in .py always has both
_samples = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_samples)
IMAGE, JOB, BUILD = _samples.definition()["image"], "run-2", "0a1b2c3d-1111-2222-3333-444455556666"


def module(source=SOURCE):
    m = types.ModuleType("runner")
    m.__file__ = str(ROOT / "scripts/cloud_batch_runner.py")
    exec(compile(source, m.__file__, "exec"), m.__dict__)
    return m


REAL = module()


def definition():
    """The sample of T0-11A as it is committed: with a machine that is really approved, and without what the runner fills in. Here it is a T1
    job with checkpoints; study() makes one of T2."""
    d, (name, spec) = _samples.definition(), next(iter(REAL.validate.load_approved()["machines"].items()))
    d["machine"] = {"type": name, "vcpu": spec["vcpu"], "memory_bytes": spec["memory_bytes"], "min_cpu_platform": spec["min_cpu_platforms"][0]}
    d["resource_gate"]["memory_bytes"] = spec["memory_bytes"] // 2
    d["tier"], d["labels"]["tier"] = "T1", "t1"
    del d["git_sha"], d["image"], d["labels"]["job_id"], d["outputs"]["prefix"], d["checkpoint"]["uri_prefix"]
    return d


def study(d):
    d["tier"], d["labels"]["tier"] = "T2", "t2"


def git(folder, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    run = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=folder, env=env,
                         capture_output=True, text=True, check=True)
    return run.stdout.strip()


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    top = tmp_path_factory.mktemp("template")
    git(top, "init", "-q", "--bare", "-b", "main", "remote.git")
    git(top, "init", "-q", "-b", "main", "work")
    work = top / "work"
    git(work, "config", "core.autocrlf", "false")
    (work / "jobs").mkdir()
    (work / "jobs/pilot.yaml").write_text(yaml.safe_dump(definition()), encoding="utf-8", newline="\n")
    (work / "code.py").write_text("x = 1\n", newline="\n")
    (work / ".gitignore").write_text("*.log\n", newline="\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "one")
    git(work, "push", "-q", "../remote.git", "main")
    return top


class World:
    """A clean clone whose HEAD is pushed and green, and an image built from it. Each case then changes one thing."""
    def __init__(self, folder):
        self.work, self.remote = folder / "work", folder / "remote.git"
        self.path, self.image, self.job, self.build = "jobs/pilot.yaml", IMAGE, JOB, BUILD
        self.sent, self.asked, self.down, self.env = [], [], set(), {}
        self.head_is_green()

    def head_is_green(self):
        self.sha = git(self.work, "rev-parse", "HEAD")
        self.answer = {"total_count": 1, "check_runs": [{"name": "strathe-t1 (strathe-ci)", "app": {"id": 10529}, "head_sha": self.sha,
                                                         "status": "completed", "conclusion": "success"}]}
        self.found = {"org.opencontainers.image.revision": self.sha}
        self.report = {"commit": self.sha, "build_id": BUILD, "image": IMAGE, "t1_exit": 0, "minutes": 9.5}
        self.reports = {f"results/ci/{self.sha}/{BUILD}/build.json": self.report}

    @property
    def run(self):
        return self.answer["check_runs"][0]

    def commit(self, push=True):
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "--allow-empty", "-m", "more")
        if push:
            self.push("main")
        self.head_is_green()

    def push(self, where):
        git(self.work, "push", "-q", "-f", str(self.remote), f"HEAD:{where}")

    def define(self, change, path="jobs/pilot.yaml"):
        d = definition()
        change(d)
        self.path = path
        (self.work / path).write_text(yaml.safe_dump(d), encoding="utf-8", newline="\n")
        self.commit()

    # the four stand-ins
    def check_runs(self, sha):
        self.asked.append(sha)
        if "github" in self.down:
            raise TimeoutError("no answer")
        return copy.deepcopy(self.answer)

    def labels(self, image):
        self.asked.append(image)
        if "registry" in self.down:
            raise ConnectionError("no answer")
        return dict(self.found)

    def get(self, bucket, name):
        self.asked.append(name)
        if "reports" in self.down:
            raise ConnectionError("no answer")
        x = {("strathe-results", k): v for k, v in self.reports.items()}[bucket, name]
        return x if isinstance(x, bytes) else json.dumps(x).encode()

    def submit_study(self, build):
        self.sent.append(build)
        return "accepted"

    def submit(self, d, path, build):
        self.sent.append((d, path, build))
        if "coordinator" in self.down:
            raise TimeoutError("the answer was lost")
        return "accepted"


@pytest.fixture
def world(template, tmp_path):
    shutil.copytree(template, tmp_path / "w")
    return World(tmp_path / "w")


# ---------------------------------------------------------------- the cases: what is changed, and the only reason that may be given

CASES = {}


def case(reason):
    def add(f):
        CASES[f.__name__] = (f, reason)
        return f
    return add


ACCEPTED, STUDY = None, "study"                       # a study is accepted too, and not sent
DIRTY, HIDDEN, UNPUSHED = r"the working tree isn't clean: ", r"the working tree: Git was told not to compare code\.py", r"the commit [0-9a-f]{40} isn't on a branch of "
NOT_GREEN, NO_RUN = r"strathe-t1: \w+, \w+ on [0-9a-f]{40}", r"strathe-t1: no complete answer"
OWN, REPORT = r"the working tree: ignored, but by no committed \.gitignore: ", r"T1's report: "
LABEL = r"the image: its label org\.opencontainers\.image\.revision is "


@case(ACCEPTED)
def everything_right(w): pass


@case(ACCEPTED)
def an_ignored_file(w): (w.work / "a.log").write_text("x")


@case(ACCEPTED)
def a_newer_commit_on_the_branch(w):
    w.commit()
    git(w.work, "checkout", "-q", "HEAD~1")
    w.head_is_green()


@case(ACCEPTED)
def on_a_side_branch(w):
    w.commit(push=False)
    w.push("refs/heads/agent/x")


@case(ACCEPTED)
def another_branch_isnt_in_this_clone(w): foreign(w, "refs/heads/other")


@case(ACCEPTED)
def without_a_checkpoint(w):
    w.define(lambda d: d.update(checkpoint=None, max_checkpoint_bytes=0, provisioning="STANDARD",
                                resource_gate={**d["resource_gate"], "checkpoint_bytes": 0}))


@case(STUDY)
def a_study(w): w.define(study, f"jobs/{JOB}.yaml")


@case(STUDY)
def a_study_on_partner_data(w):
    """Its registry code alone names the data, as Git may have it."""
    w.define(lambda d: (study(d), d.update(inputs=[{"registry_code": "partner_a_flights"}], approval="human")), f"jobs/{JOB}.yaml")


@case(r"the definition: a study's file is jobs/<job id>\.yaml, so this one can only be the job pilot$")
def a_study_in_a_file_with_another_name(w): w.define(study)


@case(r"the definition: inputs\[0\]: partner data; in Git its registry_code alone names it")
def a_partners_address_in_git(w):
    w.define(lambda d: (study(d), d["inputs"][0].update(uri="gs://strathe-data-partner/x"), d.update(approval="human")), f"jobs/{JOB}.yaml")


@case(r"the definition: tier: ")
def no_tier(w): w.define(lambda d: d.pop("tier"))


@case(ACCEPTED)
def windows_line_ends_on_disk(w):
    """With autocrlf the file on disk differs from the committed one, and the tree is clean. Its new date makes Git compare it again."""
    git(w.work, "config", "core.autocrlf", "true")
    (w.work / "code.py").unlink()
    git(w.work, "checkout", "code.py")
    assert (w.work / "code.py").read_bytes() == b"x = 1\r\n"
    os.utime(w.work / "code.py", (1e9, 1e9))


@case(DIRTY + " M code.py")
def git_variables_name_another_repository(w):
    """A Git hook, for example, sets GIT_DIR. Here it names a clean copy while the real tree is dirty."""
    git(w.work.parent, "clone", "-q", str(w.remote), "clean")
    w.env = {"GIT_DIR": str(w.work.parent / "clean/.git"), "GIT_WORK_TREE": str(w.work.parent / "clean")}
    a_changed_file(w)


@case(DIRTY + " M code.py")
def a_change_hidden_by_a_file_monitor(w):
    """Git asks the program in core.fsmonitor what changed. This one always says: nothing."""
    monitor = w.work.parent / "monitor.sh"
    monitor.write_text("#!/bin/sh\nprintf 'token\\0'\n", newline="\n")
    monitor.chmod(0o755)
    os.utime(w.work / "code.py", (1e9, 1e9))            # Git trusts the monitor only about a file that is older than the index
    git(w.work, "status")
    git(w.work, "config", "core.fsmonitor", monitor.as_posix())
    git(w.work, "update-index", "--fsmonitor")
    git(w.work, "status")
    a_changed_file(w)


def foreign(w, ref):
    """Someone else pushes a commit that this clone doesn't have."""
    git(w.work.parent, "clone", "-q", str(w.remote), "else")
    git(w.work.parent / "else", "commit", "-q", "--allow-empty", "-m", "theirs")
    git(w.work.parent / "else", "push", "-q", "-f", str(w.remote), f"HEAD:{ref}")


@case(DIRTY + " M code.py$")
def a_changed_file(w): (w.work / "code.py").write_text("x = 2\n")


@case(DIRTY + "M  code.py")
def a_staged_change(w):
    a_changed_file(w)
    git(w.work, "add", "code.py")


@case(DIRTY + " D code.py")
def a_deleted_file(w): (w.work / "code.py").unlink()


@case(DIRTY + r"\?\? new/n\.py")
def an_untracked_file(w):
    (w.work / "new").mkdir()
    (w.work / "new/n.py").write_text("x")


@case(OWN + "'evil\\.py'$")
def a_file_hidden_by_the_clones_exclude_file(w):
    (w.work / ".git/info/exclude").write_text("evil.py\n")
    (w.work / "evil.py").write_text("x")
    (w.work / "a.log").write_text("x")                  # by a committed rule: not named


@case(OWN + "'evil\\.py'$")
def a_file_hidden_by_the_users_own_rules(w):
    (w.work.parent / "mine").write_text("evil.py\n")
    git(w.work, "config", "core.excludesFile", (w.work.parent / "mine").as_posix())
    (w.work / "evil.py").write_text("x")


@case(OWN + "'evil\\.py'$")
def the_users_rules_are_a_committed_file(w):
    (w.work / "rules.txt").write_text("evil.py\n", newline="\n")
    w.commit()
    git(w.work, "config", "core.excludesFile", "rules.txt")            # Git names it as it stands here
    (w.work / "evil.py").write_text("x")


@case(OWN + "'evil\\.tmp'$")
def the_users_rules_are_a_committed_gitignore_of_another_folder(w):
    (w.work / "sub").mkdir()
    (w.work / "sub/.gitignore").write_text("*.tmp\n", newline="\n")
    w.commit()
    git(w.work, "config", "core.excludesFile", "sub/.gitignore")
    (w.work / "evil.tmp").write_text("x")
    (w.work / "sub/a.tmp").write_text("x")              # its own folder: not named


@case(OWN + "'sub/evil\\.py'$")
def the_users_rules_are_a_committed_gitignore_that_names_its_own_folder(w):
    """There sub/ means sub/sub/. At the top it hides all of sub/."""
    (w.work / "sub").mkdir()
    (w.work / "sub/.gitignore").write_text("sub/\n", newline="\n")
    w.commit()
    git(w.work, "config", "core.excludesFile", "sub/.gitignore")
    (w.work / "sub/evil.py").write_text("x")


@case(OWN + r"'cache/\.gitignore, cache/d/evil\.py'$")
def a_folder_that_hides_itself(w):
    """As many tools do with their caches."""
    (w.work / "cache/d").mkdir(parents=True)
    (w.work / "cache/.gitignore").write_text("*\n")
    (w.work / "cache/d/evil.py").write_text("x")


@case(OWN + r"'new/\\udce9\\n.*evil\.py'$" if sys.platform == "linux" else OWN + "'new/é ü evil\\.py'$")
def a_hidden_file_with_an_odd_name(w):
    (w.work / ".git/info/exclude").write_text("*evil.py\n")
    (w.work / "new").mkdir()
    name = b"new/\xe9\n evil.py" if sys.platform == "linux" else "new/é ü evil.py".encode()
    (w.work / os.fsdecode(name)).write_text("x")


@case(ACCEPTED)
def an_ignored_file_with_an_odd_name(w):
    """Git tells which rule names it, so the name has to survive the question and the answer. On Linux any byte may be in it."""
    (w.work / os.fsdecode(b"\xe9\n.log" if sys.platform == "linux" else "é ü.log".encode())).write_text("x")


@case(ACCEPTED)
def ignored_by_a_committed_rule_and_by_the_clones(w):
    (w.work / ".git/info/exclude").write_text("*.log\n")
    (w.work / "a.log").write_text("x")


@case(ACCEPTED)
def a_folder_that_hides_itself_under_a_committed_rule(w):
    with open(w.work / ".gitignore", "a", newline="\n") as f:
        f.write("cache/\n")
    w.commit()
    a_folder_that_hides_itself(w)


@case(ACCEPTED)
def a_committed_rule_further_down(w):
    (w.work / "sub").mkdir()
    (w.work / "sub/.gitignore").write_text("*.tmp\n", newline="\n")
    w.commit()
    (w.work / "sub/a.tmp").write_text("x")


@case(DIRTY + r"\?\? new/n\.py")
def untracked_files_hidden_by_a_setting(w):
    an_untracked_file(w)
    git(w.work, "config", "status.showUntrackedFiles", "no")


@case(HIDDEN)
def a_change_hidden_by_assume_unchanged(w):
    git(w.work, "update-index", "--assume-unchanged", "code.py")
    a_changed_file(w)


@case(HIDDEN)
def a_change_hidden_by_skip_worktree(w):
    git(w.work, "update-index", "--skip-worktree", "code.py")
    a_changed_file(w)


@case(DIRTY + " M inner")
def a_change_in_a_submodule_hidden_by_a_setting(w):
    git(w.work, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(w.remote), "inner")
    git(w.work, "config", "-f", ".gitmodules", "submodule.inner.ignore", "all")
    w.commit()
    (w.work / "inner/code.py").write_text("x = 2\n")


@case(UNPUSHED + r".*remote\.git$")
def never_pushed(w): w.commit(push=False)


@case(UNPUSHED)
def the_local_copy_of_the_branch_is_wrong(w):
    w.commit(push=False)
    git(w.work, "update-ref", "refs/remotes/origin/main", "HEAD")


@case(UNPUSHED)
def a_replaced_commit_claims_it(w):
    """`git replace` can show the pushed commit as if it had the unpushed one as its parent."""
    w.commit(push=False)
    git(w.work, "replace", "HEAD~1", git(w.work, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "false"))


@case(UNPUSHED)
def removed_from_the_remote_after_the_push(w):
    w.commit()
    git(w.remote, "update-ref", "refs/heads/main", "main~1")


@case(UNPUSHED)
def only_a_tag_and_a_pull_request_have_it(w):
    w.commit(push=False)
    w.push("refs/tags/v1")
    w.push("refs/pull/1/head")


@case(UNPUSHED + r".*; 1 of its branches aren't in this clone")
def pushed_but_the_branch_isnt_in_this_clone(w):
    w.commit(push=False)
    foreign(w, "refs/heads/main")


@case(UNPUSHED)
def no_branch_at_all(w):
    git(w.remote, "update-ref", "-d", "refs/heads/main")


@case(r"the remote: this clone has one that is named .*remote\.git")
def a_remote_has_the_address_as_its_name(w):
    """Git asks it instead, and it has a commit that the real one doesn't."""
    w.commit(push=False)
    git(w.work.parent, "clone", "-q", "--bare", str(w.work), "other.git")
    w.remote = f"file://{'/' if os.name == 'nt' else ''}{w.remote.as_posix()}"           # Git takes no name that begins with /
    git(w.work, "config", f"remote.{w.remote}.url", str(w.work.parent / "other.git"))
    assert w.sha in git(w.work, "ls-remote", "--heads", str(w.remote))


@case(r"the remote: RuntimeError: git ls-remote: ")
def the_remote_is_gone(w): w.remote = w.remote.with_name("none.git")


@case(NOT_GREEN)
def t1_failed(w): w.run["conclusion"] = "failure"


@case(NOT_GREEN)
def t1_was_skipped(w): w.run["conclusion"] = "skipped"


@case(NOT_GREEN)
def t1_is_running(w): w.run.update(status="in_progress", conclusion=None)


@case(NOT_GREEN)
def t1_says_success_but_isnt_completed(w): w.run["status"] = "in_progress"


# Every other conclusion and status that GitHub lists: https://docs.github.com/en/rest/checks/runs, read 27 Dec 2026.
CONCLUSIONS = ("action_required", "cancelled", "failure", "neutral", "skipped", "stale", "timed_out")
STATUSES = ("queued", "in_progress", "waiting", "requested", "pending")
for _c in CONCLUSIONS:
    CASES[f"t1 ended as {_c}"] = (lambda w, c=_c: w.run.update(conclusion=c), rf"strathe-t1: completed, {_c} on ")
for _s in STATUSES:
    CASES[f"t1 is {_s}"] = (lambda w, s=_s: w.run.update(status=s), rf"strathe-t1: {_s}, success on ")


@case(NOT_GREEN)
def one_of_two_runs_failed(w):
    w.answer["check_runs"].append({**w.run, "conclusion": "failure"})
    w.answer["total_count"] = 2


@case(NO_RUN)
def t1_never_ran(w): w.answer = {"total_count": 0, "check_runs": []}


@case(NO_RUN)
def another_check_passed(w): w.run["name"] = "test"


@case(NO_RUN)
def another_app_uses_the_name(w): w.run["app"]["id"] = 15368


@case(NO_RUN)
def the_check_is_of_another_commit(w): w.run["head_sha"] = "0" * 40


@case(NO_RUN)
def github_sent_only_a_part(w): w.answer["total_count"] = 2


@case(r"strathe-t1: KeyError: ")
def github_sent_something_else(w): w.answer = {"message": "Not Found"}


@case(r"strathe-t1: TimeoutError: no answer")
def github_is_down(w): w.down.add("github")


@case(LABEL + "'0{40}'")
def the_image_is_of_another_commit(w): w.found = {"org.opencontainers.image.revision": "0" * 40}


@case(LABEL + "None")
def the_image_has_no_label(w): w.found = {}


@case(LABEL)
def the_label_is_a_short_sha(w): w.found = {"org.opencontainers.image.revision": w.sha[:12]}


@case(REPORT + r"the build .* tested '.*@sha256:b+', not ")
def t1_passed_another_image(w): w.report["image"] = IMAGE.split("@")[0] + "@sha256:" + "b" * 64


@case(REPORT + "T1 didn't pass in the build .*, its exit code is 1$")
def t1_failed_in_that_build(w):
    """A later build of the commit was green, so the check is green too. The image has the commit's label all the same (A-103)."""
    w.report["t1_exit"] = 1
    w.reports[f"results/ci/{w.sha}/later/build.json"] = {**w.report, "build_id": "later", "t1_exit": 0, "image": "another"}


_exit: object
for _exit in (None, "0", False, 0.0, [], 99):
    CASES[f"the exit code is {_exit!r}"] = (lambda w, x=_exit: w.report.update(t1_exit=x), REPORT + "T1 didn't pass")


@case(REPORT + "T1 didn't pass")
def the_report_has_no_exit_code(w): del w.report["t1_exit"]


@case(REPORT + "it isn't the one of the build")
def the_report_is_of_another_commit(w): w.report["commit"] = "0" * 40


@case(REPORT + "it isn't the one of the build")
def the_report_is_of_another_build(w): w.report["build_id"] = "later"


@case(REPORT + "KeyError: ")
def there_is_no_such_build(w): w.build = "none"


@case(REPORT + "ConnectionError: no answer")
def the_reports_are_down(w): w.down.add("reports")


for _name, _raw in {"isn't JSON": b'{"t1_exit": }', "names T1's result twice": b'{"t1_exit": 1, "t1_exit": 0}', "is a list": b"[]", "is empty": b""}.items():
    CASES[f"the report {_name}"] = (lambda w, x=_raw: w.reports.update({f"results/ci/{w.sha}/{BUILD}/build.json": x}),
                                    REPORT + ("it isn't the one of the build" if _raw == b"[]" else "ValueError: not readable as JSON"))
for _build in ("", "../x", "a/b", "x" * 65, "b\n", "é"):
    CASES[f"the build {_build[:5]!r}"] = (lambda w, x=_build: setattr(w, "build", x), REPORT + ".* isn't the ID of a build$")


@case(r"the image: ConnectionError: no answer")
def the_registry_is_down(w): w.down.add("registry")


@case(r"the definition: parallelism: more than task_count")
def the_definition_breaks_a_rule(w): w.define(lambda d: d.update(parallelism=11))


@case(r"the definition: image: .* doesn't match")
def the_image_is_a_tag(w): w.image = IMAGE.split("@")[0] + ":latest"


@case(r"the definition: labels\.job_id: ")
def the_job_id_is_wrong(w): w.job = "../x"


@case(r"the definition: ValueError: not readable as YAML")
def the_definition_isnt_yaml(w):
    (w.work / "jobs/pilot.yaml").write_text("a: [\n")
    w.commit()


@case(r"the definition: ValueError: \['a'\] isn't a set of fields")
def the_definition_is_a_list(w):
    (w.work / "jobs/pilot.yaml").write_text("- a\n")
    w.commit()


@case(r"the definition: RuntimeError: git cat-file: ")
def the_definition_isnt_committed(w):
    (w.work / ".gitignore").write_text("jobs/mine.yaml\n")
    w.commit()
    shutil.copy(w.work / "jobs/pilot.yaml", w.work / "jobs/mine.yaml")
    w.path = "jobs/mine.yaml"


for _path in ("jobs/../code.yaml", "jobs/a/b.yaml", "code.py", "jobs/pilot.json", "/jobs/pilot.yaml", "jobs\\pilot.yaml", "jobs/pilot.yaml\n", ""):
    CASES[f"path {_path!r}"] = (lambda w, p=_path: setattr(w, "path", p), r"the definition: ValueError: .* isn't jobs/NAME\.yaml")
for _field in REAL.FILLED_IN:
    def _set(d, f=_field):
        *parent, name = f.split(".")
        (d[parent[0]] if parent else d)[name] = "x"
    CASES[f"the file sets {_field}"] = (lambda w, s=_set: w.define(s), rf"the definition: ValueError: {re.escape(_field)}: is filled in")


@case(r"the commit: \w+: git rev-parse: ")
def no_commit_yet(w):
    shutil.rmtree(w.work / ".git", onexc=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
    git(w.work, "init", "-q")


def state(w):
    """Every file of the repository's own folder: refs, objects and the index."""
    return {p: p.read_bytes() for p in (w.work / ".git").rglob("*") if p.is_file()}


def right(m, w, reason):
    """"" if this module does what the case says: the one reason and nothing sent, or one submission. And it leaves the repository as it was."""
    before = state(w)
    try:
        with mock.patch.dict(os.environ, w.env):
            errors, answer = m.submit(w.path, w.image, w.job, w.build, w, w, w, w, root=w.work, repository=str(w.remote))
    except Exception as e:
        return f"raised {type(e).__name__}: {e}"
    if state(w) != before:
        return "it changed the repository"
    if reason is None:
        return errors or ("" if answer == "accepted" and len(w.sent) == 1 else "not sent once")
    if reason == STUDY:
        return errors or ("" if f"study-{w.job} on {w.sha}" in str(answer) and w.sent == [] else f"it was sent, or the answer is {answer}")
    if len(errors) != 1 or not re.match(reason, errors[0]):
        return f"reasons: {errors}"
    return "" if (answer, w.sent) == (None, []) else "it was sent"


@pytest.mark.parametrize("name", CASES)
def test_case(world, name):
    change, reason = CASES[name]
    change(world)
    assert right(REAL, world, reason) == ""


# ---------------------------------------------------------------- what is sent, and to whom


def test_what_is_sent_is_the_committed_definition_with_the_five_fields_its_path_and_the_build(world):
    assert right(REAL, world, None) == ""
    want = definition()
    want.update(git_sha=world.sha, image=IMAGE)
    want["labels"]["job_id"], want["outputs"]["prefix"] = JOB, "results/run-2/"
    want["checkpoint"]["uri_prefix"] = "gs://strathe-checkpoints-ci/checkpoints/run-2/"
    assert world.sent == [(want, "jobs/pilot.yaml", BUILD)]
    assert world.asked == [world.sha, IMAGE, f"results/ci/{world.sha}/{BUILD}/build.json"]
    assert REAL.validate.check_definition(want) == []


@pytest.mark.parametrize("tier, bucket", [("T1", "strathe-checkpoints-ci"), ("T2", "strathe-checkpoints"), ("T3", "strathe-checkpoints")])
def test_each_tier_gets_the_checkpoint_bucket_of_its_project(tier, bucket):
    d = definition()
    d["tier"] = tier
    assert REAL.fill_in(d, "1" * 40, IMAGE, JOB)["checkpoint"]["uri_prefix"] == f"gs://{bucket}/checkpoints/run-2/"


def test_an_approved_study_sends_its_builds_id_and_nothing_else(world, monkeypatch, capsys):
    """No lookup, no Git: the account of that build may only call the coordinator."""
    m = module()
    monkeypatch.setattr(m, "NotConnected", lambda: world)
    monkeypatch.setattr(m.subprocess, "run", None)
    assert m.main(["--study-build", BUILD]) == 0 and capsys.readouterr().out == "accepted\n"
    assert world.sent == [BUILD] and world.asked == []
    for odd in ("", "a/b", "x" * 65, BUILD + "\n"):
        assert m.main(["--study-build", odd]) == 1 and "isn't the ID of a build" in capsys.readouterr().out
    assert world.sent == [BUILD]


JOB_ARGS = ["jobs/pilot.yaml", "--image", IMAGE, "--job-id", JOB, "--t1-build", BUILD]


@pytest.mark.parametrize("args", [[], JOB_ARGS[1:], JOB_ARGS[:1] + JOB_ARGS[3:], JOB_ARGS[:3] + JOB_ARGS[5:], JOB_ARGS[:5],
                                  [*JOB_ARGS, "--study-build", BUILD], ["--study-build", BUILD, "--job-id", ""]], ids=str)
def test_half_a_command_is_refused(args, monkeypatch):
    m = module()
    monkeypatch.setattr(m, "NotConnected", lambda: None)
    with pytest.raises(SystemExit) as e:
        m.main(args)
    assert e.value.code == 2


def test_every_reason_is_given_at_once(world):
    world.commit(push=False)
    (world.work / "code.py").write_text("x = 3\n")
    world.run["conclusion"], world.found, world.report["t1_exit"] = "failure", {}, 1
    errors, sent = REAL.submit(world.path, IMAGE, JOB, BUILD, world, world, world, world, root=world.work, repository=str(world.remote))
    assert [any(re.match(r, e) for e in errors) for r in (DIRTY, UNPUSHED, NOT_GREEN, LABEL, REPORT)] == [True] * 5
    assert len(errors) == 5 and sent is None and world.sent == []


def test_a_t1_job_on_partner_data(world):
    """Two rules refuse it, so this isn't one of the cases. Each project has its own list of reasons."""
    world.define(lambda d: d.update(inputs=[{"registry_code": "partner_a_flights"}], approval="human"))
    of_the_project = "the definition: inputs[0].registry_code: strathe-ci runs no job on partner data"
    where = "validate.STUDIES if study else validate.CI)"
    assert SOURCE.count(where) == 1
    for m, named in ((REAL, True), (module(SOURCE.replace(where, "validate.STUDIES)")), False)):
        errors, sent = m.submit(world.path, IMAGE, JOB, BUILD, world, world, world, world, root=world.work, repository=str(world.remote))
        assert "the definition: inputs[0].uri: a T1 job may read the open tier only" in errors and (of_the_project in errors) == named
        assert sent is None and world.sent == []


def test_a_lost_answer_is_passed_on_and_never_sent_again(world):
    world.down.add("coordinator")
    with pytest.raises(TimeoutError, match="the answer was lost"):
        REAL.submit(world.path, IMAGE, JOB, BUILD, world, world, world, world, root=world.work, repository=str(world.remote))
    assert len(world.sent) == 1


def test_the_command_refuses_every_job_until_the_adapters_exist(world, monkeypatch, capsys):
    """main() itself, on this small repository: its real address is never contacted."""
    m = module()
    monkeypatch.setattr(m.submit, "__defaults__", (world.work, str(world.remote)))
    assert m.main(JOB_ARGS) == 1
    assert capsys.readouterr().out.splitlines() == ["refused: strathe-t1: NotImplementedError: not connected yet (T0-11)",
                                                    "refused: the image: NotImplementedError: not connected yet (T0-11)",
                                                    "refused: T1's report: NotImplementedError: not connected yet (T0-11)"]
    assert m.main(["--study-build", BUILD]) == 1        # its error isn't a crash either
    assert capsys.readouterr().out == "refused: the coordinator: not connected yet (T0-11)\n"


def test_the_command_reports_what_the_coordinator_answered(world, monkeypatch, capsys):
    m = module()
    monkeypatch.setattr(m.submit, "__defaults__", (world.work, str(world.remote)))
    monkeypatch.setattr(m, "NotConnected", lambda: world)
    assert m.main(JOB_ARGS) == 0
    assert capsys.readouterr().out == "accepted\n" and len(world.sent) == 1


def test_the_script_starts():
    run = subprocess.run([sys.executable, str(ROOT / "scripts/cloud_batch_runner.py"), "--help"], capture_output=True, text=True)
    assert run.returncode == 0 and "Until then every job is refused" in " ".join(run.stdout.split())


def test_a_refused_definition_isnt_handed_out(world):
    world.run["conclusion"] = "failure"
    assert REAL.check(world.path, IMAGE, JOB, BUILD, world, world, world, world.work, str(world.remote))[1] is None


def test_the_defaults_are_this_repository(world):
    assert REAL.submit.__defaults__ == REAL.check.__defaults__ == (ROOT, "https://github.com/AbdoulayeSeydi/strathe.git")


# ---------------------------------------------------------------- rule 7: each rule broken on purpose

BREAKS = [
    ("the tree isn't checked", '    step("the working tree", lambda: tree_errors(root))\n', "", "a_changed_file"),
    ("untracked files as the settings say", '"--untracked-files=all", ', "", "untracked_files_hidden_by_a_setting"),
    ("untracked files don't count", "--untracked-files=all", "--untracked-files=no", "an_untracked_file"),
    ("ignored files count", '"--untracked-files=all"', '"--untracked-files=all", "--ignored"', "an_ignored_file"),
    ("submodules as the settings say", ', "--ignore-submodules=none"', "", "a_change_in_a_submodule_hidden_by_a_setting"),
    ("assume-unchanged isn't seen", ' or x[0].islower()', "", "a_change_hidden_by_assume_unchanged"),
    ("skip-worktree isn't seen", 'x[0] == "S" or ', "", "a_change_hidden_by_skip_worktree"),
    ("the caller's Git variables count", 'if not k.upper().startswith("GIT_")', "", "git_variables_name_another_repository"),
    ("a file monitor is believed", '"-c", "core.fsmonitor=false", ', "", "a_change_hidden_by_a_file_monitor"),
    ("replaced commits count", '"GIT_NO_REPLACE_OBJECTS": "1", ', "", "a_replaced_commit_claims_it"),
    ("looking writes the index", ', "GIT_OPTIONAL_LOCKS": "0"', "", "windows_line_ends_on_disk"),
    ("looking fetches", 'left = git(', 'git(root, "fetch", "-q", repository, "+refs/heads/*:refs/remotes/origin/*"); left = git(', "another_branch_isnt_in_this_clone"),
    ("anything is a definition", "if not isinstance(definition, dict):", "if False:", "the_definition_is_a_list"),
    ("the push isn't checked", '    step("the remote", lambda: pushed_errors(root, sha, repository))\n', "", "never_pushed"),
    ("the local copy of the remote is believed", '"ls-remote", "--heads", repository', '"ls-remote", "--heads", "."', "never_pushed"),
    ("tags and pull requests count", '"--heads", ', "", "only_a_tag_and_a_pull_request_have_it"),
    ("only a branch's last commit counts", 'left = git(', 'left = sha not in tips or git(', "a_newer_commit_on_the_branch"),
    ("unknown branches are searched", ' if k[1] == "commit"]', "]", "another_branch_isnt_in_this_clone"),
    ("no branch is enough", "if not left:", "if not left or not tips:", "no_branch_at_all"),
    ("an unknown branch is enough", "if not left:", "if not left or len(known) < len(tips):", "pushed_but_the_branch_isnt_in_this_clone"),
    ("T1 isn't checked", '    step("strathe-t1", lambda: check_errors(github.check_runs(sha), sha))\n', "", "t1_failed"),
    ("no run is enough", "if not runs or ", "if ", "t1_never_ran"),
    ("any name", 'r["name"] == CHECK and ', "", "another_check_passed"),
    ("any app", 'r["app"]["id"] == APP and ', "", "another_app_uses_the_name"),
    ("any commit's check", ' and r["head_sha"] == sha]', "]", "the_check_is_of_another_commit"),
    ("a part is enough", ' or len(runs) != answer["total_count"]', "", "github_sent_only_a_part"),
    *((f"{c} counts as passed", '!= ("completed", "success")]', f'not in (("completed", "success"), ("completed", "{c}"))]', f"t1 ended as {c}")
      for c in CONCLUSIONS),
    *((f"{s} counts as completed", '!= ("completed", "success")]', f'not in (("completed", "success"), ("{s}", "success"))]', f"t1 is {s}")
      for s in STATUSES),
    ("only the conclusion counts", '(r["status"], r["conclusion"]) != ("completed", "success")', 'r["conclusion"] != "success"', "t1_says_success_but_isnt_completed"),
    ("only the first run counts", "for r in runs if", "for r in runs[:1] if", "one_of_two_runs_failed"),
    ("the image isn't checked", "step(\"the image\", lambda: image_errors(registry.labels(image), sha))", "pass", "the_image_is_of_another_commit"),
    ("no label is enough", "if found == sha", "if found in (sha, None)", "the_image_has_no_label"),
    ("a short label is enough", "if found == sha", "if sha.startswith(found or '-')", "the_label_is_a_short_sha"),
    ("the definition isn't validated", "for e in found]", "for e in []]", "the_definition_breaks_a_rule"),
    ("read from the disk", 'git(root, "cat-file", "blob", f"{sha}:{path}")', "(root / path).read_bytes()", "the_definition_isnt_committed"),
    ("any path", 'if not re.fullmatch(r"jobs/', 'if False and not re.fullmatch(r"jobs/', "path 'code.py'"),
    ("a line break after the path", "re.fullmatch(r\"jobs/[A-Za-z0-9_-]+\\.yaml\", path)", "re.match(r\"jobs/[A-Za-z0-9_-]+\\.yaml$\", path)", "path 'jobs/pilot.yaml\\n'"),
    ("a field in the file is replaced", "if name in inside:", "if False:", "the file sets git_sha"),
    ("a missing checkpoint stops it", "if not isinstance(out.get(parent[0]), dict):", "if False:", "without_a_checkpoint"),
    ("a failed lookup is no reason", 'found = [f"{what}: {type(e).__name__}: {e}"]', "found = []", "github_is_down"),
    ("a failed lookup raises", "except Exception as e:                          #", "except KeyError as e:  #", "the_registry_is_down"),
    ("Git's errors are ignored", "if run.returncode not in fine:", "if False:", "the_remote_is_gone"),
    ("sent in spite of a reason", "    if errors:\n        return errors, None\n", "    definition = definition or {'tier': 'T1'}\n", "t1_failed"),
    ("never sent", "return [], coordinator.submit(definition, path, t1_build)", "return [], None", "everything_right"),
    # T0-11P
    ("a study is sent", "    if is_study(definition):", "    if False:", "a_study"),
    ("the clone's own rules aren't asked for", "    own = own_rules(root)\n", "    own = []\n", "a_file_hidden_by_the_clones_exclude_file"),
    ("the user's rules aren't seen", '"--ignored", "--exclude-standard"', '"--ignored", "--exclude-from=.git/info/exclude"', "a_file_hidden_by_the_users_own_rules"),
    ("any .gitignore is good", "if source in committed}", 'if source.endswith(".gitignore")}', "a_folder_that_hides_itself"),
    *(("the user's rules count if they are in a committed file", '"-c", "core.excludesFile=", ', "", name) for name in (
        "the_users_rules_are_a_committed_file", "the_users_rules_are_a_committed_gitignore_of_another_folder",
        "the_users_rules_are_a_committed_gitignore_that_names_its_own_folder")),
    ("no rule left is an error", ", fine=(0, 1))", ")", "a_file_hidden_by_the_users_own_rules"),
    ("no file is a committed rule", "if source in committed}", "if False}", "an_ignored_file"),
    ("odd names are lost", 'stdin.encode(errors="surrogateescape")', 'stdin.encode("ascii", errors="ignore")', "an_ignored_file_with_an_odd_name"),
    ("a remote may have the address as its name", "    if repository in git(", "    if False and repository in git(", "a_remote_has_the_address_as_its_name"),
    ("T1's report isn't checked", '        step("T1\'s report", report)\n', "", "t1_passed_another_image"),
    ("any image", 'if r.get("image") == image else', "if True else", "t1_passed_another_image"),
    ("T1 may have failed", 'or r["t1_exit"] != 0:', "or False:", "t1_failed_in_that_build"),
    ("no exit code is enough", 'if type(r.get("t1_exit")) is not int or r["t1_exit"] != 0:', 'if r.get("t1_exit"):', "the_report_has_no_exit_code"),
    ("False is 0", 'if type(r.get("t1_exit")) is not int or r["t1_exit"] != 0:', 'if r.get("t1_exit") != 0:', "the exit code is False"),
    ("a report of any commit", '(r.get("commit"), r.get("build_id")) != (sha, build)', 'r.get("build_id") != build', "the_report_is_of_another_commit"),
    ("a report of any build", '(r.get("commit"), r.get("build_id")) != (sha, build)', 'r.get("commit") != sha', "the_report_is_of_another_build"),
    ("the last of two results counts", "    r = validate.read_manifest(raw)", "    r = __import__('json').loads(raw)", "the report names T1's result twice"),
    ("any build ID", "        if not re.fullmatch(BUILD, t1_build):", "        if False:", "the build '../x'"),
    ("a line break after the build ID", "        if not re.fullmatch(BUILD, t1_build):", '        if not re.match(BUILD + "$", t1_build):', "the build 'b\\n'"),
    ("every tier has the studies' checkpoints", "validate.limits.checkpoint_bucket(definition.get('tier'))", "'strathe-checkpoints'", "everything_right"),
    ("a code isn't understood", "validate.check_submitted(filled, validate.STUDIES if study else validate.CI)", "validate.check_definition(filled)", "a_study_on_partner_data"),
    ("a study's file has any name", "if study and not found and path != ", "if False and path != ", "a_study_in_a_file_with_another_name"),
    ("every file has the job's name", "if study and not found and path != ", "if not found and path != ", "everything_right"),
]


@pytest.mark.parametrize("why, old, new, name", BREAKS, ids=[b[0] for b in BREAKS])
def test_a_broken_rule_is_noticed(world, why, old, new, name):
    assert SOURCE.count(old) == 1
    change, reason = CASES[name]
    change(world)
    assert right(module(SOURCE.replace(old, new)), world, reason) != ""
