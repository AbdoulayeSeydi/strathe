"""The local job runner's checks before anything is submitted (plan section 2c, the clean-revision rule; P-0.3).

    python scripts/cloud_batch_runner.py jobs/NAME.yaml --image REGISTRY/PATH@sha256:DIGEST --job-id ID

This is a convenience, not the protection: whoever controls this computer can go around it. The coordinator repeats every check it can
(the commit on GitHub, a green strathe-t1, the image's label, the definition). It can't see the working tree, so only this script looks there.

One commit counts, HEAD, and it is refused unless
  - the working tree is clean: an untracked file counts, unless Git ignores it, and so does a file Git was told not to compare;
  - a branch on GitHub has the commit now; the local copy of a remote branch says nothing about that;
  - strathe-t1 passed on it;
  - the image was built from it, by its label org.opencontainers.image.revision;
  - jobs/schema/validate.py accepts the definition, read from the commit and not from the disk.
A lookup that fails is a refusal. A file can't hold the SHA of its own commit, so the definition leaves out what FILLED_IN names.

GitHub's checks, the registry and the coordinator are interfaces. Their adapters come with T0-11, so until then this command refuses every job.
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


class Coordinator(Protocol):
    def submit(self, definition: dict) -> str:
        """Hand over a definition. An exception says nothing about whether it arrived."""


# ---------------------------------------------------------------- Git


def git(root, *args, stdin=""):
    """Run one Git command that changes nothing. The caller's GIT_* variables could point it at another repository, so they are dropped."""
    env = {k: x for k, x in os.environ.items() if not k.upper().startswith("GIT_")}
    env |= {"GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_OPTIONAL_LOCKS": "0"}
    run = subprocess.run(["git", "-c", "core.fsmonitor=false", *args], cwd=root, env=env, input=stdin.encode(), capture_output=True, timeout=GIT_TIMEOUT)
    if run.returncode:
        raise RuntimeError(f"git {args[0]}: {run.stderr.decode(errors='replace').strip()[:300]}")
    return run.stdout


def tree_errors(root):
    """What `git status` finds changed against HEAD. These can't hide a change: status.showUntrackedFiles, a submodule's ignore setting,
    core.fsmonitor, assume-unchanged and skip-worktree. These still can: a clean filter, core.worktree, a file whose size and date are
    unchanged, a rename by case only with core.ignorecase=true (usual on Windows), and a file mode with core.fileMode=false. The job runs
    the image and not the working tree, so nothing depends on them."""
    changes = git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--ignore-submodules=none").decode(errors="replace").split("\0")
    out = [f"the working tree isn't clean: {', '.join(c for c in changes if c)[:300]}"] if any(changes) else []
    # `ls-files -v` marks a skip-worktree file with S and an assume-unchanged one with a small letter: `git status` hides changes in both.
    hidden = [x[2:] for x in git(root, "ls-files", "-v", "-z").decode(errors="replace").split("\0") if x and (x[0] == "S" or x[0].islower())]
    return out + ([f"the working tree: Git was told not to compare {', '.join(hidden)[:300]}"] if hidden else [])


def pushed_errors(root, sha, repository):
    """The remote is asked now. Its branches that aren't in this clone can't be searched, so they don't count. .git/info/grafts and a
    url.*.insteadOf setting for the repository's address can still mislead this; the coordinator asks GitHub itself."""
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


def fill_in(definition, sha, image, job_id):
    """The definition as it is submitted. Raises ValueError if the file sets a field that is filled in."""
    values = (sha, image, job_id, f"results/{job_id}/", f"{validate.CHECKPOINTS}{job_id}/")
    if not isinstance(definition, dict):
        raise ValueError(f"{validate.show(definition)} isn't a set of fields")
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


def check(path, image, job_id, github, registry, root=ROOT, repository=REPOSITORY):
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
        return [f"the definition: {e}" for e in validate.check_definition(filled)]

    step("the working tree", lambda: tree_errors(root))
    step("the remote", lambda: pushed_errors(root, sha, repository))
    step("strathe-t1", lambda: check_errors(github.check_runs(sha), sha))
    if step("the definition", definition):              # an image that isn't named by its digest is refused there, and not looked up
        step("the image", lambda: image_errors(registry.labels(image), sha))
    return errors, None if errors else filled


def submit(path, image, job_id, github, registry, coordinator, root=ROOT, repository=REPOSITORY):
    """(every reason to refuse, the coordinator's answer). It is called once, and only if there is no reason. Its errors are passed on."""
    errors, definition = check(path, image, job_id, github, registry, root, repository)
    return errors, None if errors else coordinator.submit(definition)


class NotConnected:
    """Stands where an adapter will be."""
    def _refuse(self, *_):
        raise NotImplementedError("not connected yet (T0-11)")

    check_runs = labels = submit = _refuse


def main(argv=None):
    p = argparse.ArgumentParser(description="Check a job, and submit it once the coordinator is connected (T0-11). Until then every job is refused.")
    p.add_argument("definition", help="jobs/NAME.yaml, as committed")
    p.add_argument("--image", required=True, help="the image, by digest")
    p.add_argument("--job-id", required=True)
    a = p.parse_args(argv)
    none = NotConnected()
    errors, answer = submit(a.definition, a.image, a.job_id, none, none, none)
    print("\n".join(f"refused: {e}" for e in errors) if errors else answer)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
