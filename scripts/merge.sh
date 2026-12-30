#!/usr/bin/env bash
# Merge a pull request, only if Cloud Build's strathe-t1 and GitHub's test both passed on its exact head (plan §2 rule 6, decision #9).
#   scripts/merge.sh --check 137    say whether it may be merged, and change nothing
#   scripts/merge.sh 137            the same, then merge
#   scripts/merge.sh --harness-reviewed <head> 137      for a pull request that changes how pull requests are judged (T0-35)
# Such a pull request brings its own judge, so its green checks prove less. It is refused, and the files are named, unless you give the
# full commit whose changes to those files were reviewed separately. A newer push needs a new review.
#   scripts/merge.sh --main-checked <main> 137          for a pull request that doesn't contain main as it is now
# Its checks saw another tree than the one that would land on main. So it is refused, unless you give the full commit of main with which the
# merged tree was tested. If main has moved again since, that needs a new test. Both options may be given.
# Run main's copy, never the pull request's, which could have been changed as well:
#   git fetch origin && bash <(git show origin/main:scripts/merge.sh) --check 137
# For the owner: agents never merge. It is a procedure, not enforcement: GitHub's own button still works.
# Needs gh (logged in) and python3, 3.14 or newer: the list below has the names of its modules, and T1 runs 3.14. PYTHON=<path> names another one.
set -euo pipefail
repo=AbdoulayeSeydi/strathe
check=0 reviewed= tested=
usage() { echo "usage: scripts/merge.sh [--check] [--harness-reviewed <full commit>] [--main-checked <full commit>] <pull request number>" >&2; exit 2; }
while [[ ${1:-} = --* ]]; do
  case $1 in
    --check) check=1; shift; continue ;;
    --harness-reviewed) reviewed=${2:-} ;;
    --main-checked) tested=${2:-} ;;
    *) usage ;;
  esac
  [[ ${2:-} =~ ^[0-9a-f]{40}$ ]] || usage
  shift 2
done
if [ $# -ne 1 ] || ! [[ $1 =~ ^[1-9][0-9]*$ ]]; then usage; fi
no() { echo "refused: $1" >&2; exit 1; }
# Reads JSON on standard input; the program is the first argument. -I and -S: only Python's own modules, whatever lies in this folder, in
# site-packages or in a PYTHON... variable. A json.py here could otherwise answer in place of the judge (T0-44). -I ignores PYTHONUTF8 as well.
py() { "${PYTHON:-python3}" -I -S -X utf8 -c "$@"; }
py 'import sys; sys.exit(sys.version_info < (3, 14))' < /dev/null || no "it needs Python 3.14 or newer, the version that T1 runs"

pr=$(gh api "repos/$repo/pulls/$1") || no "can't read pull request $1"
sha=$(printf %s "$pr" | py '
import json, re, sys
p, repo = json.load(sys.stdin), sys.argv[1]
why = ("it is not open" if p["state"] != "open" else "it is a draft" if p["draft"] is not False
       else "it does not go into main" if p["base"]["ref"] != "main"
       else "it comes from another repository" if (p["head"]["repo"] or {}).get("full_name") != repo
       else "" if re.fullmatch("[0-9a-f]{40}", p["head"]["sha"]) else "its head is not a commit")
sys.exit("refused: " + why) if why else print(p["head"]["sha"])' "$repo") || exit 1

# The check $1 from the GitHub app $2 must have passed on the head. Another app may use the same name, so the app counts too.
passed() {
  local runs
  runs=$(gh api -X GET "repos/$repo/commits/$sha/check-runs" -f "check_name=$1" -F "app_id=$2" -f filter=latest -F per_page=100) \
    || no "can't read the check $1 of $sha"
  printf %s "$runs" | py '
import json, sys
d, sha, name, app = json.load(sys.stdin), sys.argv[1], sys.argv[2], int(sys.argv[3])
runs = [r for r in d["check_runs"] if r["name"] == name and r["app"]["id"] == app and r["head_sha"] == sha]
if not runs or len(runs) != d["total_count"]:
    sys.exit(f"refused: no {name} from the GitHub app {app} on {sha}")
bad = [r for r in runs if (r["status"], r["conclusion"]) != ("completed", "success")]
if bad:
    sys.exit("refused: {} on {} is {}, {}".format(name, sha, bad[0]["status"], bad[0]["conclusion"]))
print(*(int(r["check_suite"]["id"]) for r in runs))' "$sha" "$1" "$2" || exit 1
}
passed "strathe-t1 (strathe-ci)" 10529 > /dev/null    # Google Cloud Build (https://api.github.com/apps/google-cloud-build)
suites=$(passed test 15368) || exit 1                 # GitHub Actions (https://api.github.com/apps/github-actions): it has the datasets

# `test` runs on the merge with the branch that the pull request goes into. If that was changed to main, no new run starts, and a re-run tests
# the old merge again. So a suite counts only if it was made after the last change; a re-run keeps its suite and that suite's time.
events=$(gh api -X GET --paginate "repos/$repo/issues/$1/events" -F per_page=100) || no "can't read the events of pull request $1"
changed=$(printf %s "$events" | py '
import json, re, sys
text, at, last = sys.stdin.read().strip(), 0, ""
while at < len(text) or not text:       # one list for each page, or one for all
    page, at = json.JSONDecoder().raw_decode(text, at)
    at += len(text[at:]) - len(text[at:].lstrip())
    for e in page if isinstance(page, list) else sys.exit(1):
        if e["event"] in ("base_ref_changed", "automatic_base_change_succeeded"):
            if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", e["created_at"]):
                sys.exit(1)
            last = max(last, e["created_at"])
print(last)') || no "can't read whether the target of pull request $1 was changed"
for suite in ${changed:+$suites}; do
  made=$(gh api "repos/$repo/check-suites/$suite" | py '
import json, re, sys
made = json.load(sys.stdin)["created_at"]
print(made) if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", made) else sys.exit(1)') || no "can't read when test was started"
  [[ $made > $changed ]] || no "the pull request got another target at $changed, and test is from $made. Only a new commit helps: a re-run keeps its time, and after closing and reopening GitHub still lists the old one"
done

# Does it change its own judge? GitHub lists at most 3,000 files, in pages; the pull request itself says how many there are.
[ -z "$reviewed" ] || [ "$reviewed" = "$sha" ] || no "the harness was reviewed at $reviewed, but the head is $sha"
files=$(gh api -X GET --paginate "repos/$repo/pulls/$1/files" -F per_page=100) || no "can't read the files of pull request $1"
count=$(printf %s "$pr" | py 'import json, sys; print(json.load(sys.stdin).get("changed_files"))') || no "can't read how many files it changes"
t1=$(gh api -H "Accept: application/vnd.github.raw+json" "repos/$repo/contents/tests/cloudbuild/t1.py?ref=main") || no "can't read main's t1.py"
harness=$(printf %s "$files" | py '
import ast, json, re, sys
FOLDERS = (".github/", "tests/cloudbuild/", "tests/ci/")
FILES = ("cloudbuild.yaml", ".dockerignore", "scripts/merge.sh", "scripts/ci_select.py",
         "lint_baseline.txt", "stats_scope.txt", "typecheck_baseline.txt")    # a line more there makes the judge quieter
# Wherever they are: what sets pytest up, what is installed, and what Python would load in place of pytest or before it
NAMES = re.compile(r"conftest\.py|\.?pytest\.(ini|toml)|tox\.ini|setup\.(cfg|py)|pyproject\.toml|uv\.(lock|toml)|toolchain\.lock|\.python-version"
                   r"|.*requirements.*\.(txt|in)|(.*\.)?dockerfile(\..*)?|\.gitattributes|.*\.pth|\.?ruff\.toml"
                   r"|\.(git)?ignore|pyvenv\.cfg")    # ruff passes over what the first two name, and pytest over the folder of the third
MODULES = re.compile(r"(_?pytest|pluggy|xdist|execnet|iniconfig|sitecustomize|usercustomize)(\.py)?")
# Python looks in the folder it starts from before it looks in the library. There, these replace a module that pytest or a judge loads
FIRST = {m.casefold() for m in sys.stdlib_module_names} | {"pygments", "packaging", "py", "colorama", "exceptiongroup", "tomli", "anyio", "sniffio", "trio", "typing_extensions", "yaml", "_yaml"}
# What T1 runs from the root judges, by the list in t1.py of main: its programs, and the modules after -m
RUN = [[str(getattr(x, "value", "")).casefold() for x in command.elts]
       for a in ast.parse(sys.argv[2]).body if isinstance(a, ast.Assign) and getattr(a.targets[0], "id", "") == "COMMANDS"
       for folder, command in (v.elts for v in a.value.values) if getattr(folder, "value", None) == "."]
JUDGES = {x for words in RUN for x in words if x.endswith(".py")}
FIRST |= {module.split(".")[0] for words in RUN for flag, module in zip(words, words[1:]) if flag == "-m"}
STARTS = {"", "calibration/"} | {j[:j.rfind("/") + 1] for j in JUDGES}
if not JUDGES:
    sys.exit("refused: the t1.py of main names no program that judges")

def harness(path):
    low = path.casefold()
    parts = low.split("/")
    here = [low[len(s):].split("/")[0] for s in STARTS if low.startswith(s)]
    return ((low + "/").startswith(FOLDERS) or low in FILES or low in JUDGES or NAMES.fullmatch(parts[-1]) is not None
            or any(MODULES.fullmatch(p) or p == "conda-meta" for p in parts)      # pytest passes over a folder with conda-meta/history too
            or any(re.sub(r"(\.[^.]+)?\.(pyc?|pyd|so)$", "", x) in FIRST for x in here))

text, files, at = sys.stdin.buffer.read().decode("utf-8").strip(), [], 0
while at < len(text):           # one list for each page, or one for all, depending on the version of gh
    page, at = json.JSONDecoder().raw_decode(text, at)
    files += page
    at += len(text[at:]) - len(text[at:].lstrip())
names = {f["filename"] for f in files}
if not files or not len(names) == len(files) == (int(sys.argv[1]) if sys.argv[1].isdigit() else -1):
    sys.exit(f"refused: GitHub listed {len(names)} changed files, but says that there are {sys.argv[1]}")
if any(f["status"] == "renamed" and not f.get("previous_filename") for f in files):
    sys.exit("refused: GitHub gave no old name for a renamed file")
names |= {f["previous_filename"] for f in files if f.get("previous_filename")}
print("\n".join(sorted(ascii(n) for n in names if harness(n))))' "$count" "$t1") || exit 1
if [ -n "$harness" ]; then
  printf 'it changes how pull requests are judged:\n%s\n' "$harness" >&2
  [ "$reviewed" = "$sha" ] || no "review those files separately, then give --harness-reviewed $sha"
fi

# Does the head contain main as it is now? Asked last, so that main has little time to move before the merge.
main=$(gh api "repos/$repo/git/ref/heads/main" | py '
import json, re, sys
commit = json.load(sys.stdin)["object"]["sha"]
print(commit) if re.fullmatch("[0-9a-f]{40}", commit) else sys.exit(1)') || no "can't read which commit main is at"
[ -z "$tested" ] || [ "$tested" = "$main" ] || no "it was tested with main at $tested, but main is at $main"
base=$(gh api -X GET "repos/$repo/compare/$main...$sha" -F per_page=1 | py 'import json, sys; print(json.load(sys.stdin)["merge_base_commit"]["sha"])') \
  || no "can't read whether $sha contains main"
if [ "$base" != "$main" ] && [ -z "$tested" ]; then
  no "its head doesn't contain main at $main. Merge main into it, or test the merged tree and give --main-checked $main"
fi

echo "strathe-t1 and test passed on $sha"
[ $check = 1 ] || gh pr merge "$1" --repo "$repo" --merge --match-head-commit "$sha"
