"""The local job runner's checks before anything is submitted (plan section 2c, the clean-revision rule; P-0.3).

    python scripts/cloud_batch_runner.py jobs/NAME.yaml --image REGISTRY/PATH@sha256:DIGEST --job-id ID --t1-build BUILD
    python scripts/cloud_batch_runner.py --study-build BUILD       (only inside an approved study's build)

This is a convenience, not the protection: whoever controls this computer can go around it. The coordinator repeats every check it can
(the commit on GitHub, a green strathe-t1, the image's label, T1's report on it, the definition). It can't see the working tree, so only this script looks there.

One commit counts, HEAD, and it is refused unless
  - the working tree is clean: an untracked file counts, unless a committed .gitignore names it, and so does a file Git was told not to compare;
  - a branch on GitHub has the commit now; the local copy of a remote branch says nothing about that;
  - strathe-t1 passed on it;
  - the image was built from it, by its label org.opencontainers.image.revision;
  - T1 passed this very image: the build named with --t1-build says so in results/ci/<commit>/<build>/build.json (A-103). The label alone isn't
    enough, because the image is pushed before T1 runs in it. The build is named because this account may read these reports, but not list them;
  - jobs/schema/validate.py accepts the definition, read from the commit and not from the disk.
A lookup that fails is a refusal. A file can't hold the SHA of its own commit, so the definition leaves out what FILLED_IN names.

A T1 job goes to the coordinator of strathe-ci, with the path of its file. A study (T2, T3) isn't sent from here: the owner approves a build that the
tag study-<job id> starts, and in that build this script sends the build's ID and nothing else (A-103). Here a study is only checked beforehand.

GitHub's checks, the registry, T1's reports and the coordinator are interfaces. Their adapters come with T0-11, so until then this command refuses every job.
"""
import argparse
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/AbdoulayeSeydi/strathe.git"
# Cloud Build names its check "<trigger> (<project>)". Another app may use the same name, so the app counts too: https://api.github.com/apps/google-cloud-build
CHECK, APP = "strathe-t1 (strathe-ci)", 10529
REVISION = "org.opencontainers.image.revision"          # https://github.com/opencontainers/image-spec/blob/main/annotations.md
REPORTS = "strathe-results"                             # the bucket of T1's reports, under results/ci/
BUILD = r"[A-Za-z0-9-]{1,64}"                           # an ID of Cloud Build: a UUID today. It becomes a part of an object's name
FILLED_IN = ("git_sha", "image", "labels.job_id", "outputs.prefix", "checkpoint.uri_prefix")
GIT_TIMEOUT = 60                                        # seconds; our choice, one Git command takes far less

_spec = importlib.util.spec_from_file_location("job_validate", ROOT / "jobs/schema/validate.py")
assert _spec and _spec.loader                           # for the type checker: a path that ends in .py always has both
validate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(validate)


class GitHub(Protocol):
    def check_runs(self, sha: str) -> dict:
        """GitHub's answer to GET /repos/{owner}/{repo}/commits/{sha}/check-runs with check_name=CHECK, app_id=APP, filter=latest and
        per_page=100 (https://docs.github.com/en/rest/checks/runs), unchanged."""


class Registry(Protocol):
    def labels(self, image: str) -> dict:
        """The labels in the configuration of exactly this image@digest."""


class Reports(Protocol):
    def get(self, bucket: str, name: str) -> bytes:
        """This object. Raises if there is none."""


class Coordinator(Protocol):
    """An exception says nothing about whether the call arrived."""
    def submit(self, definition: dict, path: str, t1_build: str) -> str:
        """In strathe-ci: a T1 job, the path of its file in the commit, and the build whose report names its image."""

    def submit_study(self, build_id: str) -> str:
        """In strathe-studies: the approved build that is asking. The coordinator looks up everything else itself."""


# ---------------------------------------------------------------- Git


def git(root, *args, stdin="", fine=(0,)):
    """Run one Git command that changes nothing; it may end with a code in `fine`. The caller's GIT_* variables could point it at another repository, so they are dropped."""
    env = {k: x for k, x in os.environ.items() if not k.upper().startswith("GIT_")}
    env |= {"GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_OPTIONAL_LOCKS": "0"}
    run = subprocess.run(["git", "-c", "core.fsmonitor=false", *args], cwd=root, env=env, input=stdin.encode(errors="surrogateescape"), capture_output=True, timeout=GIT_TIMEOUT)
    if run.returncode not in fine:
        raise RuntimeError(f"git {args[0]}: {run.stderr.decode(errors='replace').strip()[:300]}")
    return run.stdout


def own_rules(root):
    """The untracked files that Git ignores by a rule that isn't in a committed .gitignore: one in .git/info/exclude, in core.excludesFile, or in
    a .gitignore that is itself untracked, such as those that tools write into their caches. Nobody reviewed such a rule. A committed rule goes
    before the first two, so a file that both name is all right, unless the clone's own rule names its whole folder."""
    names = git(root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard").decode(errors="surrogateescape").split("\0")[:-1]
    if not names:
        return []
    committed = set(git(root, "ls-files", "-z").decode(errors="surrogateescape").split("\0"))
    # For each name that a rule still ignores without core.excludesFile: the file with the rule, its line, the rule, the name. The setting may
    # name a committed .gitignore, whose rules mean something else outside its own folder. Git ends with 1 if no rule is left.
    told = git(root, "-c", "core.excludesFile=", "check-ignore", "-v", "-z", "--stdin", stdin="".join(f"{x}\0" for x in names), fine=(0, 1))
    parts = told.decode(errors="surrogateescape").split("\0")
    allowed = {name for source, name in zip(parts[0::4], parts[3::4]) if source in committed}
    return [x for x in names if x not in allowed]


def tree_errors(root):
    """What `git status` finds changed against HEAD. These can't hide a change: status.showUntrackedFiles, a submodule's ignore setting,
    core.fsmonitor, assume-unchanged and skip-worktree. These still can: a clean filter, core.worktree, a file whose size and date are
    unchanged, a rename by case only with core.ignorecase=true (usual on Windows), a file mode with core.fileMode=false, and inside a
    submodule its own clone's ignore rules. The job runs the image and not the working tree, so nothing depends on them."""
    changes = git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--ignore-submodules=none").decode(errors="replace").split("\0")
    out = [f"the working tree isn't clean: {', '.join(c for c in changes if c)[:300]}"] if any(changes) else []
    # `ls-files -v` marks a skip-worktree file with S and an assume-unchanged one with a small letter: `git status` hides changes in both.
    hidden = [x[2:] for x in git(root, "ls-files", "-v", "-z").decode(errors="replace").split("\0") if x and (x[0] == "S" or x[0].islower())]
    out += [f"the working tree: Git was told not to compare {', '.join(hidden)[:300]}"] if hidden else []
    own = own_rules(root)
    return out + ([f"the working tree: ignored, but by no committed .gitignore: {repr(', '.join(own))[:300]}"] if own else [])


def pushed_errors(root, sha, repository):
    """The remote is asked now. Its branches that aren't in this clone can't be searched, so they don't count. .git/info/grafts and a
    url.*.insteadOf setting for the repository's address can still mislead this; the coordinator asks GitHub itself.
    A remote of this clone may have the address as its name. Git would then ask that one, so it is refused."""
    if repository in git(root, "remote").decode(errors="replace").splitlines():
        return [f"the remote: this clone has one that is named {repository}, and Git would ask it and not that address (git remote remove)"]
    tips = {line.split("\t")[0] for line in git(root, "ls-remote", "--heads", repository).decode().splitlines()}
    kinds = [line.split() for line in git(root, "cat-file", "--batch-check", stdin="".join(f"{t}\n" for t in sorted(tips))).decode().splitlines()]
    known = [k[0] for k in kinds if k[1] == "commit"]
    left = git(root, "rev-list", "--max-count=1", "--stdin", stdin=f"{sha}\n" + "".join(f"^{t}\n" for t in known))
    if not left:
        return []
    unknown = len(tips) - len(known)
    return [f"the commit {sha} isn't on a branch of {repository}" + (f"; {unknown} of its branches aren't in this clone (git fetch)" if unknown else "")]


# ---------------------------------------------------------------- GitHub, the image and the definition


def check_errors(answer, sha):
    """Why this answer doesn't show that strathe-t1 passed on the commit."""
    runs = [r for r in answer["check_runs"] if r["name"] == CHECK and r["app"]["id"] == APP and r["head_sha"] == sha]
    if not runs or len(runs) != answer["total_count"]:
        return [f"strathe-t1: no complete answer for the check {CHECK} of the app {APP} on {sha}"]
    return [f"strathe-t1: {r['status']}, {r['conclusion']} on {sha}" for r in runs if (r["status"], r["conclusion"]) != ("completed", "success")]


def image_errors(labels, sha):
    found = labels.get(REVISION)
    return [] if found == sha else [f"the image: its label {REVISION} is {validate.show(found)}, not {sha}"]


def report_errors(raw, sha, image, build):
    """Why this build.json doesn't show that T1 passed this image (A-103)."""
    r = validate.read_manifest(raw)
    if not isinstance(r, dict) or (r.get("commit"), r.get("build_id")) != (sha, build):
        return [f"T1's report: it isn't the one of the build {build} on {sha}"]
    if type(r.get("t1_exit")) is not int or r["t1_exit"] != 0:
        return [f"T1's report: T1 didn't pass in the build {build}, its exit code is {validate.show(r.get('t1_exit'))}"]
    return [] if r.get("image") == image else [f"T1's report: the build {build} tested {repr(r.get('image'))[:200]}, not {image}"]


def fill_in(definition, sha, image, job_id):
    """The definition as it is submitted. Raises ValueError if the file sets a field that is filled in."""
    if not isinstance(definition, dict):
        raise ValueError(f"{validate.show(definition)} isn't a set of fields")
    checkpoints = f"gs://{validate.limits.checkpoint_bucket(definition.get('tier'))}/checkpoints/{job_id}/"        # each project has its own
    values = (sha, image, job_id, f"results/{job_id}/", checkpoints)
    out = dict(definition)
    for field, value in zip(FILLED_IN, values):
        *parent, name = field.split(".")
        inside = out
        if parent:
            if not isinstance(out.get(parent[0]), dict):
                continue                                # no checkpoint, or a mistake that validate.py names
            inside = out[parent[0]] = dict(out[parent[0]])
        if name in inside:
            raise ValueError(f"{field}: is filled in by the runner, so the file must leave it out")
        inside[name] = value
    return out


def read_definition(root, sha, path):
    if not re.fullmatch(r"jobs/[A-Za-z0-9_-]+\.yaml", path):
        raise ValueError(f"{path!r} isn't jobs/NAME.yaml")
    return validate.read_definition(git(root, "cat-file", "blob", f"{sha}:{path}").decode("utf-8"))


# ---------------------------------------------------------------- all of it


def is_study(definition):
    return definition.get("tier") != "T1"


def check(path, image, job_id, t1_build, github, registry, reports, root=ROOT, repository=REPOSITORY):
    """(every reason to refuse, the definition to submit). The definition is None if there is a reason."""
    errors = []

    def step(what, look):
        """The reasons that look() returns. Whatever goes wrong in it is a reason too."""
        try:
            found = look()
        except Exception as e:                          # any failed lookup is a refusal, whichever error its adapter raises
            found = [f"{what}: {type(e).__name__}: {e}"]
        errors.extend(found)
        return not found

    filled = {}
    try:
        sha = git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    except Exception as e:
        return [f"the commit: {type(e).__name__}: {e}"], None

    def definition():
        filled.update(fill_in(read_definition(root, sha, path), sha, image, job_id))
        study = is_study(filled)
        found = validate.check_submitted(filled, validate.STUDIES if study else validate.CI)
        if study and not found and path != f"jobs/{job_id}.yaml":       # A-103 (k): the coordinator takes the file from the tag, which names the job
            found.append(f"a study's file is jobs/<job id>.yaml, so this one can only be the job {path[5:-5]}")
        return [f"the definition: {e}" for e in found]

    def report():
        if not re.fullmatch(BUILD, t1_build):
            return [f"T1's report: {validate.show(t1_build)} isn't the ID of a build"]
        return report_errors(reports.get(REPORTS, f"results/ci/{sha}/{t1_build}/build.json"), sha, image, t1_build)

    step("the working tree", lambda: tree_errors(root))
    step("the remote", lambda: pushed_errors(root, sha, repository))
    step("strathe-t1", lambda: check_errors(github.check_runs(sha), sha))
    if step("the definition", definition):              # an image that isn't named by its digest is refused there, and not looked up
        step("the image", lambda: image_errors(registry.labels(image), sha))
        step("T1's report", report)
    return errors, None if errors else filled


def submit(path, image, job_id, t1_build, github, registry, reports, coordinator, root=ROOT, repository=REPOSITORY):
    """(every reason to refuse, the answer). The coordinator is called once, and only for a T1 job without a reason. Its errors are passed on."""
    errors, definition = check(path, image, job_id, t1_build, github, registry, reports, root, repository)
    if errors:
        return errors, None
    if is_study(definition):
        return [], f"checked, and nothing is sent: a study starts with the tag study-{job_id} on {definition['git_sha']} and the owner's approval"
    return [], coordinator.submit(definition, path, t1_build)


def submit_study(build_id, coordinator):
    """Inside the approved build. Its account may call the coordinator and nothing else, so nothing is checked here (A-103)."""
    if not re.fullmatch(BUILD, build_id):
        return [f"the build: {validate.show(build_id)} isn't the ID of a build"], None
    return [], coordinator.submit_study(build_id)


class NotConnected:
    """Stands where an adapter will be."""
    def _refuse(self, *_):
        raise NotImplementedError("not connected yet (T0-11)")

    check_runs = labels = get = submit = submit_study = _refuse


def main(argv=None):
    p = argparse.ArgumentParser(description="Check a job, and submit it once the coordinator is connected (T0-11). Until then every job is refused.",
                                epilog="A definition is public. Data of a partner are named by their registry_code alone, and this is checked. A free text or an "
                                       "argument that repeats what a partner's file is called can't be recognised: please look for it yourself.")
    p.add_argument("definition", nargs="?", help="jobs/NAME.yaml, as committed; for a study jobs/<job id>.yaml")
    p.add_argument("--image", help="the image, by digest")
    p.add_argument("--job-id")
    p.add_argument("--t1-build", metavar="BUILD", help="the ID of the strathe-t1 build that tested this image")
    p.add_argument("--study-build", metavar="BUILD", help="only inside an approved study's build: its own ID, and nothing else")
    a = p.parse_args(argv)
    job = (a.definition, a.image, a.job_id, a.t1_build)
    none = NotConnected()
    if a.study_build is not None:
        if any(x is not None for x in job):
            p.error("--study-build is given alone: the coordinator looks up everything else")
        try:
            errors, answer = submit_study(a.study_build, none)
        except NotImplementedError as e:                # goes when the coordinator is connected
            errors, answer = [f"the coordinator: {e}"], None
    elif None in job:
        p.error("a job needs its file, --image, --job-id and --t1-build")
    else:
        errors, answer = submit(*job, none, none, none, none)
    print("\n".join(f"refused: {e}" for e in errors) if errors else answer)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
