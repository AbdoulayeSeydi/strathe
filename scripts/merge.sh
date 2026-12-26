#!/usr/bin/env bash
# Merge a pull request, only if Cloud Build's strathe-t1 and GitHub's test both passed on its exact head (plan §2 rule 6, decision #9).
#   scripts/merge.sh --check 137    say whether it may be merged, and change nothing
#   scripts/merge.sh 137            the same, then merge
# For the owner: agents never merge. It is a procedure, not enforcement: GitHub's own button still works.
# Needs gh (logged in) and python3.
set -euo pipefail
repo=AbdoulayeSeydi/strathe
check=0
if [ "${1:-}" = --check ]; then check=1; shift; fi
if [ $# -ne 1 ] || ! [[ $1 =~ ^[1-9][0-9]*$ ]]; then echo "usage: scripts/merge.sh [--check] <pull request number>" >&2; exit 2; fi
no() { echo "refused: $1" >&2; exit 1; }
# Reads JSON on standard input; the program is the first argument.
py() { "${PYTHON:-python3}" -c "$@"; }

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
    sys.exit("refused: {} on {} is {}, {}".format(name, sha, bad[0]["status"], bad[0]["conclusion"]))' "$sha" "$1" "$2" || exit 1
}
passed "strathe-t1 (strathe-ci)" 10529    # Google Cloud Build (https://api.github.com/apps/google-cloud-build)
passed test 15368                         # GitHub Actions (https://api.github.com/apps/github-actions): it has the datasets

echo "strathe-t1 and test passed on $sha"
[ $check = 1 ] || gh pr merge "$1" --repo "$repo" --merge --match-head-commit "$sha"
