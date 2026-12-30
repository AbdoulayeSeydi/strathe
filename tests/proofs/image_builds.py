"""Judges P-0.8 (plan section 2c, A-047) from what Cloud Build left behind: do uncached builds of one commit on different days give one digest?

    python tests/proofs/image_builds.py COMMIT RECORDS LIST.json REGISTRY.json [--explained FILE.json] [--pc sha256:...]

RECORDS  a copy of gs://strathe-results/results/ci: RECORDS/COMMIT/BUILD_ID/build.json, as cloudbuild.yaml writes it.
LIST     Cloud Build's own list, exported by the owner's session: {"command", "trigger_id", "listed_at", "builds"}. "builds" is the whole
         answer of "command", which is `gcloud builds list --project=strathe-ci --region=REGION --limit=LIMIT --format=json`, word for word
         and without a filter. gcloud gives 50 builds if no limit is named, and those of "global" if no region is (its reference page, read
         27 Dec 2026), so a list that reached its limit is refused: the build that is missing could be the one that disproves P-0.8. So is
         a list of exactly 50, in case the command that ran wasn't the one that is written here: export it again after the next build.
REGISTRY the second source, exported after the last build ended: {"command", "listed_at", "images", "configs"}. "images" is the whole answer
         of REGISTRY_COMMAND below. Google's page on managing images says that --include-tags "shows all versions of images, including
         digests and tags", and the command's own page names no limit but "unlimited" (both read 27 Dec 2026). The list has no labels, so
         "configs" gives for each digest the answer of `docker buildx imagetools inspect IMAGE@DIGEST --format '{{json .Image}}'`: its
         config.Labels holds the commit (Docker's page on that command, and config.md of the OCI image specification).
FILE     {BUILD_ID: {"digest": "sha256:..." or null, "log": "..."}} for builds without a record. "log" is the build's log, or at least the
         whole log of its step `image` with the build's ID, as text or as entries of Cloud Logging. If that step never started, "log" says why.

A build whose digest differs from the earlier one stops before it saves a record. So each build in the list needs a record, and one without
is a failure until its log explains it. The digest in a log can disprove P-0.8 but never counts as one of the two builds.
BuildKit names the digest before it pushes the image ("exporting manifest", in exporter/containerimage/writer.go of moby/buildkit). So the
program reads it from the log, not from the explanation, and believes "no digest" only of a step that never started or of a whole log. The
registry alone doesn't show every digest: a push that fails, or a tag that is refused because it exists, leaves nothing there.
A step's log begins with "Starting Step" and ends with "Finished Step", after a failure or a cancellation too. That is from the source of
Google's local builder (cloud-build-local, build/build.go, read 27 Dec 2026). A real log hasn't been compared yet: in another form the
answer is "not enough evidence". One where lines are missing between the two isn't noticed.
The registry shows what a filtered list of builds would hide, because sa-build can't delete there. What stays unseen is a build that is
missing from the list and whose image never reached the registry.

A trigger can hold steps of its own or name another file. So the steps that Cloud Build lists for each build must be those of the commit's
cloudbuild.yaml, and those must be steps that a person has read, by their SHA-256 in KNOWN: they build the image once, without a cache.
The hash covers options.env too, because every step gets it. A file with other ones needs a look, and then its hash here. Of a build's
options, the machine and env are compared, and volumes, secretEnv and pool must be empty: they too would change what a step does or where.
With the option automapSubstitutions, Cloud Build gives every step the build's substitutions as environment variables, and lists them in
its env. That was seen in the first real list (29 Dec 2026), after this program had answered "not enough evidence" because of it. So env is
worked out from the build's own fields and compared as a whole: a variable that is missing, extra, different or named twice is refused. The
order isn't compared, because Google's differs from step to step. Without the option in the commit's file, a step may have no env.

The answer is one of three, and the exit code says which:
  0  pass                 every digest is the same, in the registry too, and two builds with a record started on different UTC dates, at least 12 hours apart
  1  fail                 two digests differ, or a build has no record and no explanation
  2  not enough evidence  anything else, any input that can't be trusted included
Only the digests are judged. P-0.8 also asks that the image contains no build-time values, and T1's result is another check: neither is
judged here. A pass holds for the builds in the list, at the time of the list.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

PASS, FAIL, NOT_ENOUGH = "pass", "fail", "not enough evidence"
PROJECT = "strathe-ci"                                  # these four as in cloudbuild.yaml; a test compares them
REPO = "us-central1-docker.pkg.dev/strathe-ci/strathe/strathe"
LIST_COMMAND = rf"gcloud builds list --project={PROJECT} --region=(global|[a-z]+-[a-z]+[0-9]+) --limit=([1-9][0-9]*) --format=json"
# SHA-256 of {"env": options.env, "steps": steps} as JSON with sorted keys. The steps were read on 27 Dec 2026: one build, with --no-cache, and
# its digest is the one that is recorded. env was read on 29 Dec 2026: MACHINE and USD_PER_MINUTE, which only the record's cost uses.
KNOWN = ("d44ee2413b5aedfef11dedcff49d2c84a06d977836a7a664999ab0b5df241546",)
REGISTRY_COMMAND = f"gcloud artifacts docker images list {REPO.rsplit('/', 1)[0]} --include-tags --format=json"
LABEL = "org.opencontainers.image.revision"             # as in the Dockerfile
ACCOUNT = "sa-build@strathe-ci.iam.gserviceaccount.com"
MACHINE = "E2_HIGHCPU_8"
APART = dt.timedelta(hours=12)                          # the orchestrator's choice: two builds around midnight aren't two days
DIGEST = r"sha256:[0-9a-f]{64}"
COMMIT = "[0-9a-f]{40}"
# https://docs.cloud.google.com/build/docs/api/reference/rest/v1/projects.builds (read 27 Dec 2026). STATUS_UNKNOWN is refused.
ENDED = ("SUCCESS", "FAILURE", "INTERNAL_ERROR", "TIMEOUT", "CANCELLED", "EXPIRED")
NOT_ENDED = ("PENDING", "QUEUED", "WORKING")
# "The default substitutions" that a build can always be given, but may have no value for: then they are empty. The others that mapped()
# works out are on the same page: https://docs.cloud.google.com/build/docs/configuring-builds/substitute-variable-values (read 29 Dec 2026)
EMPTY = ("REPO_NAME", "REPO_FULL_NAME", "BRANCH_NAME", "TAG_NAME")
# The names that a substitution may have: those of that page, and our own, which begin with _
NAMES = (*EMPTY, "PROJECT_ID", "BUILD_ID", "PROJECT_NUMBER", "LOCATION", "TRIGGER_NAME", "COMMIT_SHA", "REVISION_ID", "SHORT_SHA", "REF_NAME",
         "TRIGGER_BUILD_CONFIG_PATH", "SERVICE_ACCOUNT_EMAIL", "SERVICE_ACCOUNT")
# https://docs.cloud.google.com/build/docs/api/reference/rest/v1/projects.builds (read 27 Dec 2026)
STEP_RESULTS = ("timing", "pullTiming", "status", "exitCode")      # a step's only output fields. All others say what runs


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


def inputs(steps, what):
    """What each step runs: its fields without the results, and without the empty ones, which are the same as none."""
    need(isinstance(steps, list) and steps and all(isinstance(x, dict) for x in steps), f"{what} has no steps")
    return [{k: v for k, v in x.items() if k not in STEP_RESULTS and v not in (None, "", [], {}, False)} for x in steps]


def mapped(b, name):
    """The environment that automapSubstitutions gives each step: the build's own substitutions, and those that follow from its other fields."""
    given, (_, number, _, region, _, _), account = b["substitutions"], b["name"].split("/"), b["serviceAccount"]
    need(all(isinstance(v, str) and (k in NAMES or re.fullmatch("_[A-Z0-9_]+", k)) for k, v in given.items()), f"{name} has a malformed or unknown substitution")
    follow = {"PROJECT_ID": b["projectId"], "BUILD_ID": b["id"], "PROJECT_NUMBER": number, "LOCATION": region, "SERVICE_ACCOUNT": account,
              "SERVICE_ACCOUNT_EMAIL": account.split("/")[-1]}
    same = {**follow, "REVISION_ID": given["COMMIT_SHA"], "SHORT_SHA": given["COMMIT_SHA"][:7]}
    need(all(given.get(k, v) == v for k, v in same.items()), f"{name} has a substitution that contradicts its other fields")
    return {**dict.fromkeys(EMPTY, ""), **given, **follow}


def known_steps(cloudbuild):
    """(the steps of the commit's own build file, if a person has read them and options.env; its options)."""
    try:
        file = yaml.safe_load(cloudbuild)
        steps, options = file["steps"], file.get("options")
        options = options if isinstance(options, dict) else {}
        found = hashlib.sha256(json.dumps({"env": options.get("env") or [], "steps": steps}, sort_keys=True).encode()).hexdigest()
    except (yaml.YAMLError, TypeError, KeyError, ValueError, RecursionError):
        raise Refused("the commit's cloudbuild.yaml has no readable steps") from None
    need(found in KNOWN, f"the steps of the commit's cloudbuild.yaml and its options.env aren't known to this program: {found}")
    return steps, options


def read_list(text, commit, now):
    """({id: build} of this commit, the IDs of the builds that name no commit, the time of the list). Builds of other commits are left out."""
    t = read(text, "the list")
    need(set(t) == {"command", "trigger_id", "listed_at", "builds"}, "the list doesn't have exactly its four fields")
    typed = re.fullmatch(LIST_COMMAND, t["command"]) if isinstance(t["command"], str) else None
    need(typed, f"the list isn't the answer of: {LIST_COMMAND}")
    assert typed                                        # for the type check: need() has refused None
    region, limit = typed[1], int(typed[2])
    need(isinstance(t["trigger_id"], str) and t["trigger_id"].strip(), "the list doesn't name its trigger")
    need(isinstance(t["builds"], list), "the list has no builds")
    need(len(t["builds"]) < limit, "the list reached its limit, so builds may be missing")
    need(len(t["builds"]) != 50, "the list has exactly 50 builds, Google's own limit, so builds may be missing")
    listed, builds, nameless, seen = time(t["listed_at"], "listed_at"), {}, [], set()
    need(listed <= now, "the list is from the future")
    for b in t["builds"]:
        need(isinstance(b, dict) and isinstance(b.get("id"), str) and re.fullmatch("[A-Za-z0-9-]+", b["id"]), "the list has a build without an ID")
        need(b["id"] not in seen, f"the list has the build {b['id']} twice")
        seen.add(b["id"])
        need(isinstance(b.get("name"), str) and re.fullmatch(rf"projects/[^/]+/locations/{region}/builds/{b['id']}", b["name"]),
             f"the name of the build {b['id']} doesn't show that it is of the list's region")
        given = {} if b.get("substitutions") is None else b["substitutions"]
        need(isinstance(given, dict), f"the substitutions of the build {b['id']} aren't an object")
        its = given.get("COMMIT_SHA")
        its = None if its == "" else its                # Google's page: a value that is missing becomes an empty text
        ours = b.get("buildTriggerId") == t["trigger_id"]
        # Google's pages don't say that the list shows this value. Until a real list does, its absence is never a pass.
        need(its is not None or not ours, f"the list doesn't say which commit the build {b['id']} is of")
        need(its is None or isinstance(its, str) and re.fullmatch(COMMIT, its), f"the build {b['id']} names a malformed commit")
        # A build may be passed over only if it shows another commit, or if no trigger started it: then cloudbuild.yaml refuses to run.
        need(its is not None or "buildTriggerId" not in b, f"a trigger started the build {b['id']}, but the list doesn't say of which commit")
        need(its == commit or commit[:7] not in json.dumps(b).lower(), f"the build {b['id']} names this commit, but not as its own")
        if its is None:
            nameless.append(b["id"])
        elif its == commit:
            need(ours, f"the build {b['id']} of this commit wasn't started by the trigger")
            builds[b["id"]] = b
    return builds, nameless, listed


def read_build(b, steps, its_options, listed):
    """When this build of the list started and ended; both None if it hasn't ended."""
    name, status, options = f"the build {b['id']}", b.get("status"), b.get("options")
    need(status in ENDED + NOT_ENDED, f"{name} has the unknown status {status!r}")
    need(b.get("projectId") == PROJECT, f"{name} is of another project")
    need(b.get("serviceAccount") == f"projects/{PROJECT}/serviceAccounts/{ACCOUNT}", f"{name} ran as another service account")
    need(isinstance(options, dict) and options.get("machineType") == MACHINE, f"{name} ran on another machine")
    for k in ("volumes", "secretEnv", "pool"):
        need(not options.get(k), f"{name} has options.{k}, which this program doesn't know")
    need((options.get("env") or []) == (its_options.get("env") or []), f"options.env of {name} isn't that of the commit's cloudbuild.yaml")
    ran = inputs(b.get("steps"), name)
    envs = [x.pop("env", None) for x in ran] if its_options.get("automapSubstitutions") is True else []
    need(ran == steps, f"the steps of {name} aren't those of the commit's cloudbuild.yaml")
    for i, env in enumerate(envs):
        its = f"the environment of the step {i} of {name}"
        need(isinstance(env, list) and all(isinstance(x, str) and "=" in x for x in env), f"{its} is missing or malformed")
        assert isinstance(env, list)                    # for the type check: need() has refused anything else
        found = dict(x.split("=", 1) for x in env)
        need(len(found) == len(env), f"{its} names a variable twice")
        want = mapped(b, name)
        need(found == want, f"{its} isn't what its fields give: {sorted(k for k in {*found, *want} if found.get(k) != want.get(k))}")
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


def read_log(said, b):
    """The digest that this build without a record made, or None if it is shown that it made none."""
    name = f"the explanation of {b['id']}"
    need(isinstance(said, dict) and set(said) == {"digest", "log"} and isinstance(said["log"], str) and said["log"].strip(), f"{name} is incomplete")
    need(said["digest"] is None or isinstance(said["digest"], str) and re.fullmatch(DIGEST, said["digest"]), f"{name} has a malformed digest")
    log, made = said["log"], set(re.findall("exporting manifest (sha256:[0-9a-f]*)", said["log"]))
    need(made or b["status"] != "SUCCESS", f"the build {b['id']} succeeded, so its log shows a digest")
    at, step = next((i, x) for i, x in enumerate(b["steps"]) if x.get("id") == "image")
    # Google's page on viewing build results: a step that doesn't start is QUEUED once its build has ended (read 27 Dec 2026)
    if "startTime" not in b or step.get("status") == "QUEUED" and "timing" not in step:
        need(not made and said["digest"] is None, f"{name} shows a digest, but its step image never started")
        return None
    need(b["id"] in log, f"{name} has a log that doesn't name this build")
    need(len(made) <= 1 and all(re.fullmatch(DIGEST, d) for d in made), f"{name} has a log with a digest that is cut, or with two")
    if made:
        return made.pop()
    need(said["digest"] is None, f"{name} gives a digest that its log doesn't show")
    # as text, or in the entries of Cloud Logging, where JSON puts a backslash before each quote
    need(all(re.search(rf'{x} Step #{at} - \\?"image\\?"', log) for x in ("Starting", "Finished")), f"{name} doesn't have the whole log of the step image")
    return None


def read_registry(text, now):
    """({digest: the commit in its label}, the time of the list) of every image in the registry."""
    t = read(text, "the registry's list")
    need(set(t) == {"command", "listed_at", "images", "configs"}, "the registry's list doesn't have exactly its four fields")
    need(t["command"] == REGISTRY_COMMAND, f"the registry's list isn't the answer of: {REGISTRY_COMMAND}")
    need(isinstance(t["images"], list) and isinstance(t["configs"], dict), "the registry's list has no images or no configs")
    listed, commits = time(t["listed_at"], "the registry's listed_at"), {}
    need(listed <= now, "the registry's list is from the future")
    for i in t["images"]:
        need(isinstance(i, dict) and isinstance(i.get("version"), str) and re.fullmatch(DIGEST, i["version"]), "the registry's list has an image without a digest")
        digest, config = i["version"], t["configs"].get(i["version"])
        need(isinstance(i.get("package"), str) and i["package"].startswith(REPO.rsplit("/", 1)[0] + "/"), f"the image {digest} isn't in our registry")
        labels = config.get("config") if isinstance(config, dict) else None
        labels = labels.get("Labels") if isinstance(labels, dict) else None
        its = labels.get(LABEL) if isinstance(labels, dict) else None
        need(isinstance(its, str) and re.fullmatch(COMMIT, its), f"the label of the image {digest} doesn't name a commit")
        commits[digest] = its
    need(set(t["configs"]) == set(commits), "the registry's list has a config of an image that isn't in it")
    return commits, listed


def judge(commit, records, listing, registry, cloudbuild, explained="{}", *, now):
    """(verdict, reasons). records: {folder name: text of build.json, or None if the folder has none}."""
    refused, failed, missing, digests, starts, ends = [], [], [], {}, [], []
    try:
        need(re.fullmatch(COMMIT, commit), "the commit isn't a full commit ID")
        steps, its_options = known_steps(cloudbuild)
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
            start, end = read_build(b, steps, its_options, listed)
            ends += [end] if end else []
            if end is None:
                missing.append(f"the build {i} hadn't ended when the list was made")
            elif records.get(i) is not None:
                digests[i] = read_record(records[i], commit, b, start, end)
                starts.append(start)
            elif i in why:
                made = read_log(why[i], b)
                if made:
                    digests[i] = made                   # whatever the explanation says
                    need(why[i]["digest"] == made, f"the explanation of {i} says {why[i]['digest']}, but its log shows {made}")
            else:
                failed.append(f"the build {i} ({b['status']}) has no record, and nothing explains it")
        except Refused as e:
            refused.append(str(e))
    try:
        images, seen = read_registry(registry, now)
        need(all(end <= seen for end in ends), "the registry's list is older than the end of the last build")
        ours, given = {d for d, c in images.items() if c == commit}, set(digests.values())
        digests |= {f"an image in the registry ({d})": d for d in sorted(ours)}
        need(given <= ours, "a build's digest isn't in the registry's list with this commit's label")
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
                  f"as Cloud Build's list of {listed:%Y-%m-%d %H:%M} UTC and the registry's of {seen:%Y-%m-%d %H:%M} UTC show"] + notes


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
    p = argparse.ArgumentParser(description="Judge P-0.8's digests from the build records, Cloud Build's own list and the registry's.")
    p.add_argument("commit")
    p.add_argument("records", type=Path)
    p.add_argument("list", type=Path)
    p.add_argument("registry", type=Path)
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
        verdict, reasons = judge(a.commit, records, a.list.read_text(encoding="utf-8"), a.registry.read_text(encoding="utf-8"), git.stdout,
                                 a.explained.read_text(encoding="utf-8") if a.explained else "{}", now=now or dt.datetime.now(dt.timezone.utc))
    except (Refused, OSError, UnicodeError) as e:
        records, verdict, reasons = {}, NOT_ENOUGH, [f"refused: {e}"]
    print(f"{verdict}: the digests of {a.commit}", *reasons, sep="\n  ")
    if a.pc:
        print(about_pc(a.pc, records))
    return {PASS: 0, FAIL: 1, NOT_ENOUGH: 2}[verdict]


if __name__ == "__main__":
    sys.exit(main())
