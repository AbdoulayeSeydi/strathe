"""Judges P-0.8 (plan section 2c, A-047) from what Cloud Build left behind: do uncached builds of one commit on different days give one digest?

    python tests/proofs/image_builds.py COMMIT RECORDS LIST.json [--explained FILE.json] [--pc sha256:...]

RECORDS  a copy of gs://strathe-results/results/ci: RECORDS/COMMIT/BUILD_ID/build.json, as cloudbuild.yaml writes it.
LIST     Cloud Build's own list, exported by the owner's session: {"project", "region", "trigger_id", "listed_at", "limit", "builds"}.
         "builds" is the whole answer of `gcloud builds list --region=REGION --limit=LIMIT --format=json`, without a filter. That command
         gives 50 builds if no limit is named, and those of "global" if no region is (its reference page, read 27 Dec 2026), so a list
         that reached its limit is refused: the build that is missing could be the one that disproves P-0.8.
FILE     {BUILD_ID: {"digest": "sha256:..." or null, "log": "what the build's log says"}} for builds without a record.

A build whose digest differs from the earlier one stops before it saves a record. So each build in the list needs a record, and one without
is a failure until its log explains it. The digest in an explanation can disprove P-0.8 but never counts as one of the two builds.

The answer is one of three, and the exit code says which:
  0  pass                 every digest is the same, and two builds with a record started on different UTC dates, at least 12 hours apart
  1  fail                 two digests differ, or a build has no record and no explanation
  2  not enough evidence  anything else, any input that can't be trusted included
Only the digests are judged. P-0.8 also asks that the image contains no build-time values, and T1's result is another check: neither is
judged here. A pass holds for the builds in the list, at the time of the list.
"""
import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

PASS, FAIL, NOT_ENOUGH = "pass", "fail", "not enough evidence"
PROJECT = "strathe-ci"                                  # these four as in cloudbuild.yaml; a test compares them
REPO = "us-central1-docker.pkg.dev/strathe-ci/strathe/strathe"
ACCOUNT = "sa-build@strathe-ci.iam.gserviceaccount.com"
MACHINE = "E2_HIGHCPU_8"
APART = dt.timedelta(hours=12)                          # the orchestrator's choice: two builds around midnight aren't two days
DIGEST = r"sha256:[0-9a-f]{64}"
COMMIT = "[0-9a-f]{40}"
# https://docs.cloud.google.com/build/docs/api/reference/rest/v1/projects.builds (read 27 Dec 2026). STATUS_UNKNOWN is refused.
ENDED = ("SUCCESS", "FAILURE", "INTERNAL_ERROR", "TIMEOUT", "CANCELLED", "EXPIRED")
NOT_ENDED = ("PENDING", "QUEUED", "WORKING")


class Refused(Exception):
    """This input can't be trusted."""


def need(ok, why):
    if not ok:
        raise Refused(why)


def read(text, what):
    """One JSON object, in which no name appears twice."""
    def once(pairs):
        need(len({k for k, _ in pairs}) == len(pairs), f"{what} gives a name twice")
        return dict(pairs)
    try:
        value = json.loads(text, object_pairs_hook=once)
    except (ValueError, RecursionError):
        raise Refused(f"{what} isn't JSON") from None
    need(isinstance(value, dict), f"{what} isn't an object")
    return value


def time(value, what):
    try:
        t = dt.datetime.fromisoformat(value)
        need(t.tzinfo is not None, f"{what} has no time zone")
        return t.astimezone(dt.timezone.utc)
    except (TypeError, ValueError, OverflowError):      # the last one: at the edge of the calendar, UTC has no such time
        raise Refused(f"{what} isn't a time") from None


def uncached(cloudbuild):
    """The commit's own build file builds once, without a cache."""
    lines = [x for x in cloudbuild.splitlines() if not x.lstrip().startswith("#")]
    commands = [x.split() for x in re.sub(r"\\\n", " ", "\n".join(lines)).splitlines() if re.search(r"\bbuildx build\b|\bdocker build\b", x)]
    need(len(commands) == 1, "the commit's cloudbuild.yaml doesn't have exactly one build command")
    need("--no-cache" in commands[0] and not any(w.startswith("--cache-from") for w in commands[0]), "the commit's build file uses a cache")


def read_list(text, commit, now):
    """({id: build} of this commit, the IDs of the builds that name no commit, the time of the list). Builds of other commits are left out."""
    t = read(text, "the list")
    need(set(t) == {"project", "region", "trigger_id", "listed_at", "limit", "builds"}, "the list doesn't have exactly its six fields")
    need(t["project"] == PROJECT, f"the list isn't of the project {PROJECT}")
    need(isinstance(t["region"], str) and re.fullmatch(r"global|[a-z]+-[a-z]+\d+", t["region"]), "the list doesn't name its region")
    need(isinstance(t["trigger_id"], str) and t["trigger_id"].strip(), "the list doesn't name its trigger")
    need(type(t["limit"]) is int and isinstance(t["builds"], list), "the list has no limit or no builds")
    need(len(t["builds"]) < t["limit"], "the list reached its limit, so builds may be missing")
    listed, builds, nameless, seen = time(t["listed_at"], "listed_at"), {}, [], set()
    need(listed <= now, "the list is from the future")
    for b in t["builds"]:
        need(isinstance(b, dict) and isinstance(b.get("id"), str) and re.fullmatch("[A-Za-z0-9-]+", b["id"]), "the list has a build without an ID")
        need(b["id"] not in seen, f"the list has the build {b['id']} twice")
        seen.add(b["id"])
        given = {} if b.get("substitutions") is None else b["substitutions"]
        need(isinstance(given, dict), f"the substitutions of the build {b['id']} aren't an object")
        its = given.get("COMMIT_SHA")
        its = None if its == "" else its                # Google's page: a value that is missing becomes an empty text
        ours = b.get("buildTriggerId") == t["trigger_id"]
        # Google's pages don't say that the list shows this value. Until a real list does, its absence is never a pass.
        need(its is not None or not ours, f"the list doesn't say which commit the build {b['id']} is of")
        need(its is None or isinstance(its, str) and re.fullmatch(COMMIT, its), f"the build {b['id']} names a malformed commit")
        if its is None:                                 # not the trigger's, and then cloudbuild.yaml refuses to run
            nameless.append(b["id"])
        elif its == commit:
            need(ours, f"the build {b['id']} of this commit wasn't started by the trigger")
            builds[b["id"]] = b
    return builds, nameless, listed


def read_build(b, listed):
    """When this build of the list started and ended; both None if it hasn't ended."""
    name, status, options = f"the build {b['id']}", b.get("status"), b.get("options")
    need(status in ENDED + NOT_ENDED, f"{name} has the unknown status {status!r}")
    need(b.get("projectId") == PROJECT, f"{name} is of another project")
    need(b.get("serviceAccount") == f"projects/{PROJECT}/serviceAccounts/{ACCOUNT}", f"{name} ran as another service account")
    need(isinstance(options, dict) and options.get("machineType") == MACHINE, f"{name} ran on another machine")
    if status in NOT_ENDED:
        return None, None
    end = time(b.get("finishTime"), f"the end of {name}")
    start = time(b["startTime"], f"the start of {name}") if "startTime" in b else None      # one that expired in the queue may have none
    need((start or end) <= end <= listed, f"{name} ends before its start or after the list")
    return start, end


def read_record(text, commit, b, start, end):
    """The digest that this build recorded."""
    name = f"the record of {b['id']}"
    r = read(text, name)
    need(r.get("build_id") == b["id"], f"{name} is of another build")
    need(r.get("commit") == commit, f"{name} is of another commit")
    need(r.get("service_account") == ACCOUNT, f"{name} names another service account")
    need(r.get("machine") == MACHINE, f"{name} names another machine")
    need(isinstance(r.get("image"), str) and re.fullmatch(rf"{re.escape(REPO)}@{DIGEST}", r["image"]), f"{name} doesn't give the digest of our image")
    need(type(r.get("t1_exit")) is int and (b["status"] != "SUCCESS" or r["t1_exit"] == 0), f"{name} and the build's status disagree on T1")
    written = time(r.get("written_at"), f"the time of {name}")
    need(start is not None and start <= written <= end, f"{name} wasn't written while the build ran")
    return r["image"].split("@")[1]


def judge(commit, records, listing, cloudbuild, explained="{}", *, now):
    """(verdict, reasons). records: {folder name: text of build.json, or None if the folder has none}."""
    refused, failed, missing, digests, starts = [], [], [], {}, []
    try:
        need(re.fullmatch(COMMIT, commit), "the commit isn't a full commit ID")
        uncached(cloudbuild)
        builds, nameless, listed = read_list(listing, commit, now)
        why = read(explained, "the explanations")
    except Refused as e:
        return NOT_ENOUGH, [f"refused: {e}"]
    refused += [f"the list has no build {i} of this commit, but it has a folder" for i in sorted(set(records) - set(builds))]
    for i in sorted(why):
        if i not in builds or records.get(i) is not None:
            refused.append(f"the explanation of {i} is for no build without a record")
    for i, b in sorted(builds.items()):
        try:
            start, end = read_build(b, listed)
            if end is None:
                missing.append(f"the build {i} hadn't ended when the list was made")
            elif records.get(i) is not None:
                digests[i] = read_record(records[i], commit, b, start, end)
                starts.append(start)
            elif i in why:
                e = why[i]
                need(isinstance(e, dict) and set(e) == {"digest", "log"} and isinstance(e["log"], str) and e["log"].strip(), f"the explanation of {i} is incomplete")
                need(e["digest"] is None or isinstance(e["digest"], str) and re.fullmatch(DIGEST, e["digest"]), f"the explanation of {i} has a malformed digest")
                if e["digest"]:
                    digests[i] = e["digest"]
            else:
                failed.append(f"the build {i} ({b['status']}) has no record, and nothing explains it")
        except Refused as e:
            refused.append(str(e))
    if len(set(digests.values())) > 1:
        failed.append("the digests differ: " + ", ".join(f"{i} gave {d}" for i, d in sorted(digests.items())))
    if len(starts) < 2:
        missing.append(f"{len(starts)} build(s) with a record, and two are needed")
    elif min(starts).date() == max(starts).date() or max(starts) - min(starts) < APART:
        missing.append(f"the first and the last build started {max(starts) - min(starts)} apart, not on two UTC dates and {APART} apart")
    reasons = failed + [f"refused: {x}" for x in refused] + missing
    notes = [f"left out, because the trigger didn't start them and they name no commit: {', '.join(nameless)}"] if nameless else []
    if reasons:
        return FAIL if failed else NOT_ENOUGH, reasons + notes
    return PASS, [f"{len(starts)} builds, from {min(starts):%Y-%m-%d %H:%M} to {max(starts):%Y-%m-%d %H:%M} UTC, all gave {next(iter(digests.values()))}",
                  f"as Cloud Build's list of {listed:%Y-%m-%d %H:%M} UTC shows"] + notes


def about_pc(pc, records):
    """A line about the PC's digest. It never changes the verdict: it says something about the machine, and is none of the two builds."""
    if not re.fullmatch(DIGEST, pc):
        return "the PC's digest is malformed, so it wasn't compared"
    cloud = {d for text in records.values() if text for d in re.findall(rf"{re.escape(REPO)}@({DIGEST})", text)}
    return f"the PC's build gave {pc}: " + ("no cloud digest to compare it with" if not cloud else "the same as the cloud's" if cloud == {pc} else "NOT the same as the cloud's")


def main(argv=None, now=None):
    """The exit code. A crash is no judgement, and Python's own exit code for one is 1, so it becomes 2 here."""
    try:
        return command(argv, now)
    except Exception as e:
        print(f"{NOT_ENOUGH}: the program stopped with {type(e).__name__}")
        return 2


def command(argv, now):
    p = argparse.ArgumentParser(description="Judge P-0.8's digests from the build records and Cloud Build's own list.")
    p.add_argument("commit")
    p.add_argument("records", type=Path)
    p.add_argument("list", type=Path)
    p.add_argument("--explained", type=Path)
    p.add_argument("--pc", help="the digest of a build of this commit on the PC")
    p.add_argument("--repo", default=".", help="a clone that has the commit")
    a = p.parse_args(argv)
    try:
        need(re.fullmatch(COMMIT, a.commit), "the commit isn't a full commit ID")
        folder = a.records / a.commit
        records = {f.name: (f / "build.json").read_text(encoding="utf-8") if (f / "build.json").exists() else None for f in folder.iterdir()}
        git = subprocess.run(["git", "-C", a.repo, "show", f"{a.commit}:cloudbuild.yaml"], capture_output=True, text=True, encoding="utf-8")
        need(git.returncode == 0, "the commit's cloudbuild.yaml can't be read")
        verdict, reasons = judge(a.commit, records, a.list.read_text(encoding="utf-8"), git.stdout,
                                 a.explained.read_text(encoding="utf-8") if a.explained else "{}", now=now or dt.datetime.now(dt.timezone.utc))
    except (Refused, OSError, UnicodeError) as e:
        records, verdict, reasons = {}, NOT_ENOUGH, [f"refused: {e}"]
    print(f"{verdict}: the digests of {a.commit}", *reasons, sep="\n  ")
    if a.pc:
        print(about_pc(a.pc, records))
    return {PASS: 0, FAIL: 1, NOT_ENOUGH: 2}[verdict]


if __name__ == "__main__":
    sys.exit(main())
