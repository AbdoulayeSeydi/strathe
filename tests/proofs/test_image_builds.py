"""T0-09A: the judgement of P-0.8 on stand-ins. No real build is judged here, so no P-check is claimed. The form of Cloud Build's list is
taken from Google's reference page; the substitutions and each step's env are as in the first real list (29 Dec 2026), with other values. BREAKS, at the end, breaks each rule and checks that its named case notices."""
import copy
import functools
import datetime as dt
import itertools
import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "tests/proofs/image_builds.py").read_text(encoding="utf-8")
CLOUDBUILD = (ROOT / "cloudbuild.yaml").read_text(encoding="utf-8")
SHA, OTHER = "a" * 40, "b" * 40
A, B, C = ("sha256:" + x * 64 for x in "123")
HOME = "us-central1-docker.pkg.dev/strathe-ci/strathe"
DAY1 = dt.datetime(2027, 1, 10, 9, tzinfo=dt.timezone.utc)
NOW = DAY1 + dt.timedelta(days=5)
ACCOUNT = "sa-build@strathe-ci.iam.gserviceaccount.com"
HOUR = dt.timedelta(hours=1)


def module(source=SOURCE):
    m = types.ModuleType("image_builds_under_test")
    exec(compile(source, "image_builds.py", "exec"), m.__dict__)
    return m


REAL = module()
REAL.yaml = types.SimpleNamespace(safe_load=functools.lru_cache(yaml.safe_load), YAMLError=yaml.YAMLError)     # 12,800 cases read one file
STEPS = yaml.safe_load(CLOUDBUILD)["steps"]
LISTED = "gcloud builds list --project=strathe-ci --region=global --limit=1000 --format=json"


def env(name, commit=SHA):
    """All 20 variables of a real list, written out here and not worked out from the build. Google gives each step another order."""
    return [f"COMMIT_SHA={commit}", f"REVISION_ID={commit}", f"SHORT_SHA={commit[:7]}", "BRANCH_NAME=agent/x=y", "REF_NAME=agent/x=y", "TAG_NAME=",
            "REPO_NAME=strathe", "REPO_FULL_NAME=AbdoulayeSeydi/strathe", "TRIGGER_NAME=strathe-t1", "TRIGGER_BUILD_CONFIG_PATH=cloudbuild.yaml",
            "_BASE_BRANCH=main", "_HEAD_BRANCH=agent/x=y", "_HEAD_REPO_URL=https://github.com/AbdoulayeSeydi/strathe", "_PR_NUMBER=7",
            "PROJECT_ID=strathe-ci", "PROJECT_NUMBER=123", "LOCATION=global", f"BUILD_ID={name}",
            f"SERVICE_ACCOUNT=projects/strathe-ci/serviceAccounts/{ACCOUNT}", f"SERVICE_ACCOUNT_EMAIL={ACCOUNT}"]


def build(name, start, status="SUCCESS", commit=SHA):
    b = {"id": name, "name": f"projects/123/locations/global/builds/{name}", "projectId": "strathe-ci", "status": status, "createTime": start.isoformat(), "startTime": start.strftime("%Y-%m-%dT%H:%M:%S.123456789Z"),
         "finishTime": (start + HOUR).strftime("%Y-%m-%dT%H:%M:%S.5Z"), "buildTriggerId": "t-1",
         "substitutions": {"COMMIT_SHA": commit, "REVISION_ID": commit, "SHORT_SHA": commit[:7], "BRANCH_NAME": "agent/x=y", "REF_NAME": "agent/x=y",
                           "REPO_NAME": "strathe", "REPO_FULL_NAME": "AbdoulayeSeydi/strathe", "TRIGGER_NAME": "strathe-t1", "TRIGGER_BUILD_CONFIG_PATH": "cloudbuild.yaml",
                           "_BASE_BRANCH": "main", "_HEAD_BRANCH": "agent/x=y", "_HEAD_REPO_URL": "https://github.com/AbdoulayeSeydi/strathe", "_PR_NUMBER": "7"},
         "serviceAccount": f"projects/strathe-ci/serviceAccounts/{ACCOUNT}", "options": {"machineType": "E2_HIGHCPU_8", "env": ["MACHINE=E2_HIGHCPU_8", "USD_PER_MINUTE=0.0156"]},
         "steps": [copy.deepcopy(x) | {"env": env(name, commit)[i:] + env(name, commit)[:i], "status": status, "timing": {"startTime": start.isoformat()}, "exitCode": i} for i, x in enumerate(STEPS)]}
    if status in ("PENDING", "QUEUED", "WORKING"):
        del b["finishTime"]
    return b


def record(name, start, digest=A):
    return {"commit": SHA, "build_id": name, "image": f"us-central1-docker.pkg.dev/strathe-ci/strathe/strathe@{digest}", "t1_exit": 0,
            "written_at": (start + HOUR / 2).strftime("%Y-%m-%dT%H:%M:%SZ"), "machine": "E2_HIGHCPU_8", "service_account": ACCOUNT}


class World:
    """Two good builds a day apart, a build of another commit, and the image of each commit. Each case changes one thing."""
    def __init__(self):
        self.commit, self.cloudbuild, self.explained = SHA, CLOUDBUILD, {}
        self.reader = None                    # a stand-in for json.loads, for a reader that gives up in a way this machine may not show
        self.records = {n: record(n, s) for n, s in (("b1", DAY1), ("b2", DAY1 + 24 * HOUR))}
        self.list: dict = {"command": LISTED, "trigger_id": "t-1", "listed_at": (DAY1 + 72 * HOUR).isoformat(),
                     "builds": [build("b1", DAY1), build("b2", DAY1 + 24 * HOUR), build("x", DAY1, commit=OTHER)]}
        self.registry: dict = {"command": f"gcloud artifacts docker images list {HOME} --include-tags --format=json", "listed_at": (DAY1 + 73 * HOUR).isoformat(),
                         "images": [], "configs": {}}
        self.image(A)
        self.image(C, OTHER)

    def image(self, digest, commit=SHA):
        self.registry["images"].append({"package": f"{HOME}/strathe", "version": digest, "tags": []})
        self.registry["configs"][digest] = {"config": {"Labels": {"org.opencontainers.image.revision": commit}}}

    def add(self, name="b3", start=DAY1 + 30 * HOUR, status="FAILURE", digest=None):
        self.list["builds"].append(build(name, start, status))
        if digest:
            self.records[name] = record(name, start, digest) | {"t1_exit": 0 if status == "SUCCESS" else 1}

    def move(self, start):
        """The second build starts at this time instead."""
        self.list["builds"][1], self.records["b2"] = build("b2", start), record("b2", start)

    def judge(self, m=REAL):
        text = lambda v: v if v is None or isinstance(v, str) else json.dumps(v)
        args = (self.commit, {k: text(v) for k, v in self.records.items()}, text(self.list), text(self.registry), self.cloudbuild, text(self.explained))
        if self.reader is None:
            return m.judge(*args, now=NOW)
        real = m.json
        m.json = types.SimpleNamespace(**{**vars(real), "loads": self.reader})
        try:
            return m.judge(*args, now=NOW)
        finally:
            m.json = real


def put(path, value):
    """A case that sets one value: put("list builds 0 status", "FAILURE"). Without a value it takes the entry away."""
    def change(w):
        first, *keys, last = path.split()
        at = getattr(w, first)
        for k in keys:
            at = at[int(k) if isinstance(at, list) else k]
        last = int(last) if isinstance(at, list) else last
        if value is GONE:
            del at[last]
        else:
            at[last] = value
    return change


GONE = object()


def gives_up(text, **_):
    """json.loads giving up on deep nesting. How deep that is depends on the machine's C stack: 100,000 brackets raise RecursionError on
    Windows, and a ValueError at the end of the text on GitHub's Linux with Python 3.14. This makes the RecursionError certain."""
    raise RecursionError("maximum recursion depth exceeded while decoding a JSON array from a unicode string")
EDGE = "0001-01-01T00:00:00+23:00"                      # in UTC this is before the year 1
OK, NO, OPEN = REAL.PASS, REAL.FAIL, REAL.NOT_ENOUGH
MIDNIGHT = dt.datetime(2027, 1, 11, tzinfo=dt.timezone.utc)


def log(*made, name="b3", keep=slice(None)):
    """A build's log. The step's two lines are those of Google's local builder, the lines between them those of a real BuildKit v0.35.2."""
    lines = [f'starting build "{name}"', 'Starting Step #0 - "commit"', 'Finished Step #0 - "commit"', 'Starting Step #1 - "image"',
             *[f'Step #1 - "image": #24 {x}' for x in ("exporting layers 54.6s done", *[f"exporting manifest {d} 0.0s done" for d in made], f"exporting config {C} 0.0s done")],
             'Step #1 - "image": ERROR: failed to push', 'Finished Step #1 - "image"', "ERROR"]
    return "\n".join(lines[keep])


def explain(digest, *made, text=None, **more):
    """The third build failed. The explanation gives this digest, and the log shows those."""
    def change(w):
        w.add()
        w.explained["b3"] = {"digest": digest, "log": log(*made) if text is None else text, **more}
    return change


def step(status, timing=GONE, digest=None, text="the step commit refused"):
    """The third build failed, and this is what Google's list says about its step image."""
    def change(w):
        explain(digest, text=text)(w)
        its = w.list["builds"][-1]["steps"][1]
        del its["timing"]
        its.update({"status": status} | ({} if timing is GONE else {"timing": timing}))
    return change


def at_midnight(w):
    w.list["builds"][0], w.records["b1"] = build("b1", MIDNIGHT - HOUR), record("b1", MIDNIGHT - HOUR)
    w.move(MIDNIGHT + HOUR)


def alone(w):
    del w.records["b2"], w.list["builds"][1]


def alone_and_explained(w):
    alone(w)
    explain(A, A)(w)


def green(change):
    """The same, but the third build succeeded."""
    return lambda w: (change(w), w.list["builds"][-1].update(status="SUCCESS"))


def expired(digest, text):
    def change(w):
        never_started(w)
        w.explained["b3"] = {"digest": digest, "log": text}
    return change


def never_started(w):
    w.add(status="EXPIRED")
    del w.list["builds"][-1]["startTime"]


def never_started_but_recorded(w):
    w.add(status="EXPIRED", digest=A)
    del w.list["builds"][-1]["startTime"]


def twice(w):
    w.list["builds"].append(copy.deepcopy(w.list["builds"][0]))


def name_twice(w):
    w.records["b1"] = json.dumps(w.records["b1"]).replace('"commit"', f'"image": "{A}", "commit"', 1)


def in_file(old, new):
    def change(w):
        assert w.cloudbuild.count(old) == 1
        w.cloudbuild = w.cloudbuild.replace(old, new)
        for b in w.list["builds"]:                      # they ran the changed file, so nothing but the file is wrong
            b["steps"] = with_env(yaml.safe_load(w.cloudbuild)["steps"], b)
    return change


def with_env(steps, b):
    return [{**x, "env": env(b["id"], b["substitutions"]["COMMIT_SHA"])} for x in steps]


def environment(change, steps=range(5)):
    """Changes the env of these steps of the first build: a list of 20 texts."""
    def case(w):
        for i in steps:
            change(w.list["builds"][0]["steps"][i]["env"])
    return case


def swap(old, new):
    return lambda e: e.__setitem__(e.index(old), new)


def no_option(value):
    """The commit's file doesn't set automapSubstitutions, or sets it to something else."""
    def change(w):
        file = yaml.safe_load(w.cloudbuild)
        file["options"].pop("automapSubstitutions")
        if value is not GONE:
            file["options"]["automapSubstitutions"] = value
        w.cloudbuild = json.dumps(file)
    return change


def global_env(more):
    """The commit's file names one variable more, and both builds had it."""
    def change(w):
        file = yaml.safe_load(w.cloudbuild)
        file["options"]["env"] += yaml.safe_load(more)
        w.cloudbuild = json.dumps(file)
        for b in w.list["builds"]:
            b["options"]["env"] = file["options"]["env"]
    return change


def no_global_env(w):
    for b in w.list["builds"]:
        del b["options"]["env"]


def without_env(w):
    for b in w.list["builds"]:
        for x in b["steps"]:
            del x["env"]


def consistent(name, value):
    """The first build has this substitution, and its steps' env agrees with it."""
    def change(w):
        b = w.list["builds"][0]
        b["substitutions"][name] = value
        for x in b["steps"]:
            x["env"] = [e for e in x["env"] if not e.startswith(name + "=")] + [f"{name}={value}"]
    return change


def typed(old, new):
    """The list's command is another one."""
    assert LISTED.count(old) == 1
    return put("list command", LISTED.replace(old, new))


def alike(w):
    """Two digests with the same first 12 digits: one in the registry only."""
    w.image(A[:19] + "0" * 52)


def fifty(w):
    w.list["builds"] += [build(f"y{i}", DAY1, commit=OTHER) for i in range(47)]


def hidden(w):
    """The build that disproved P-0.8 isn't in the list, but its image is in the registry."""
    w.image(B)


def by_hand(**more):
    """The third build was started without a trigger."""
    def change(w):
        b = w.list["builds"][2]
        del b["buildTriggerId"]
        b.update({"substitutions": {}} | more)
    return change


LABELS = f"registry configs {A} config Labels"
CASES = {  # name: (change, verdict, words in the reasons)
    "two good builds": (lambda w: None, OK, A),
    "three good builds": (lambda w: w.add(status="SUCCESS", digest=A), OK, "3 builds"),
    "T1 failed, the digest counts": (lambda w: w.add(digest=A), OK, "3 builds"),
    "a failed build, explained": (explain(None), OK, "2 builds"),
    "a failed build with the same digest": (explain(A, A), OK, "2 builds"),
    "another trigger's build of another commit": (put("list builds 2 buildTriggerId", "t-2"), OK, A),
    "a build without a trigger or a commit": (by_hand(), OK, "they name no commit: x"),
    "it is named beside a failure too": (lambda w: (w.add(), by_hand()(w)), NO, "they name no commit: x"),
    "51 builds": (lambda w: (fifty(w), w.list["builds"].append(build("z", DAY1, commit=OTHER))), OK, A),
    "an image twice in the registry": (lambda w: w.image(A), OK, A),
    # the registry
    "a hidden build's image": (hidden, NO, "the digests differ"),
    "a hidden build's image, without a record": (lambda w: (alone(w), w.image(B)), NO, "the digests differ"),
    "a record's image isn't there": (lambda w: (w.registry["images"].pop(0), w.registry["configs"].pop(A)), OPEN, "isn't in the registry"),
    "a record's image has another commit's label": (put(f"{LABELS} org.opencontainers.image.revision", OTHER), OPEN, "with this commit's label"),
    "the registry's list is too old": (put("registry listed_at", (DAY1 + 24.9 * HOUR).isoformat()), OPEN, "older than the end"),
    "the registry's list at the last end": (put("registry listed_at", (DAY1 + 25 * HOUR + dt.timedelta(seconds=0.5)).isoformat()), OK, A),
    "older than a failed build's end": (lambda w: (explain(None)(w), put("registry listed_at", (DAY1 + 26 * HOUR).isoformat())(w)), OPEN, "older than the end"),
    "the registry's list from the future": (put("registry listed_at", (NOW + HOUR).isoformat()), OPEN, "registry's list is from the future"),
    "without the untagged images": (put("registry command", f"gcloud artifacts docker images list {HOME} --format=json"), OPEN, "isn't the answer of"),
    "a field more in the registry's list": (put("registry limit", 5), OPEN, "four fields"),
    "no images": (put("registry images", None), OPEN, "no images"),
    "an image without a digest": (put("registry images 0 version", "latest"), OPEN, "without a digest"),
    "an image of another registry": (put("registry images 0 package", "docker.io/library/python"), OPEN, "isn't in our registry"),
    "an image without a label": (put(LABELS, {}), OPEN, "doesn't name a commit"),
    "an image without labels": (put(LABELS, None), OPEN, "doesn't name a commit"),
    "an image without a config": (put(f"registry configs {C}", GONE), OPEN, "doesn't name a commit"),
    "a label that is no commit": (put(f"{LABELS} org.opencontainers.image.revision", SHA[:7]), OPEN, "doesn't name a commit"),
    "a config without an image": (put(f"registry configs {B}", {}), OPEN, "a config of an image"),
    "the registry's list isn't JSON": (lambda w: setattr(w, "registry", "x"), OPEN, "registry's list isn't JSON"),
    # passed over
    "another trigger's build of no commit": (lambda w: w.list["builds"][2].update(buildTriggerId="t-2", substitutions={}), OPEN, "a trigger started the build x"),
    "our commit only as REVISION_ID": (by_hand(substitutions={"REVISION_ID": SHA}), OPEN, "names this commit, but not as its own"),
    "our commit in its short form": (by_hand(tags=[SHA[:7].upper()]), OPEN, "names this commit, but not as its own"),
    "our commit beside another one": (put("list builds 2 sourceProvenance", {"resolvedRepoSource": {"commitSha": SHA}}), OPEN, "names this commit, but not as its own"),
    "a green build explained without a digest": (green(explain(None)), OPEN, "succeeded, so its log shows a digest"),
    "a green build whose step never started": (green(step("QUEUED")), OPEN, "succeeded, so its log shows a digest"),
    "a green build explained with its digest": (green(explain(A, A)), OK, A),
    # what the log shows
    "the log shows a digest, the explanation none": (explain(None, B), NO, f"b3 gave {B}"),
    "the log shows our digest, the explanation none": (explain(None, A), OPEN, "says None, but its log shows"),
    "the log shows our digest, the explanation another": (explain(B, A), OPEN, "but its log shows"),
    "the log shows a digest twice": (explain(A, A, A), OK, "2 builds"),
    "the log shows two digests": (explain(A, A, B), OPEN, "a digest that is cut, or with two"),
    "the log cuts a digest": (explain(None, A[:-1]), OPEN, "a digest that is cut, or with two"),
    "the log cuts a digest at its start": (explain(None, "sha256:"), OPEN, "a digest that is cut, or with two"),
    "a digest that the log doesn't show": (explain(A), OPEN, "gives a digest that its log doesn't show"),
    "a log without its end": (explain(None, text=log(keep=slice(0, -2))), OPEN, "whole log of the step image"),
    "a log without its start": (explain(None, text="b3\n" + log(keep=slice(4, None))), OPEN, "whole log of the step image"),
    "only the end of another step": (explain(None, text=log(keep=slice(0, -2)) + '\nFinished Step #0 - "commit"'), OPEN, "whole log of the step image"),
    "a few words instead of a log": (explain(None, text="b3 failed, it gave no digest"), OPEN, "whole log of the step image"),
    "another build's log": (explain(None, text=log(name="b1")), OPEN, "doesn't name this build"),
    "another build's log with another digest": (explain(B, text=log(B, name="x")), OPEN, "doesn't name this build"),
    "only the step's log, with the build's ID": (explain(None, text="b3\n" + log(keep=slice(3, -1))), OK, "2 builds"),
    "a log as Cloud Logging's entries": (explain(None, text=json.dumps([{"textPayload": x} for x in log().split("\n")])), OK, "2 builds"),
    "the same with another digest": (explain(None, text=json.dumps([{"textPayload": x} for x in log(B).split("\n")])), NO, f"b3 gave {B}"),
    "a log with the newest line first": (explain(None, text="\n".join(reversed(log().split("\n")))), OK, "2 builds"),
    "the step image never started": (step("QUEUED"), OK, "2 builds"),
    "it never started, but has a time": (step("QUEUED", {"startTime": "x"}), OPEN, "doesn't name this build"),
    "it was cancelled, and only words say so": (step("CANCELLED"), OPEN, "doesn't name this build"),
    "the list doesn't say whether it started": (step(None), OPEN, "doesn't name this build"),
    "it never started, but has a digest": (step("QUEUED", digest=B), OPEN, "its step image never started"),
    "it never started, but the log shows a digest": (step("QUEUED", text=log(B)), OPEN, "its step image never started"),
    "a build that expired in the queue, explained": (expired(None, "nothing ran"), OK, "2 builds"),
    "it expired in the queue, but has a digest": (expired(A, "nothing ran"), OPEN, "its step image never started"),
    "exactly 50 builds": (fifty, OPEN, "exactly 50 builds"),
    "another region": (typed("global", "europe-west1"), OPEN, "it is of the list's region"),
    "a region that is a pattern": (typed("global", ".*"), OPEN, "the list isn't the answer of"),
    "an ID with a space": (lambda w: w.list["builds"].append(build("a b", DAY1, commit=OTHER)), OPEN, "without an ID"),
    "another image without a digest": (lambda w: w.image("latest", OTHER), OPEN, "without a digest"),
    "an explanation in another form": (lambda w: (w.add(), w.explained.update(b3=["x"])), OPEN, "incomplete"),
    "an explanation whose log is no text": (explain(None, text=5), OPEN, "incomplete"),
    "a build without a name": (put("list builds 2 name", GONE), OPEN, "it is of the list's region"),
    "a build with another's name": (put("list builds 2 name", "projects/123/locations/global/builds/b1"), OPEN, "it is of the list's region"),
    # disproved
    "two digests": (put("records b2 image", record("b2", DAY1, B)["image"]), NO, "the digests differ"),
    "a third digest": (lambda w: w.add(digest=B), NO, "the digests differ"),
    "the log shows another digest": (explain(B, B), NO, "the digests differ"),
    "a build without a record": (lambda w: w.add(), NO, "b3 (FAILURE) has no record"),
    "a green build without a record": (lambda w: w.add(status="SUCCESS"), NO, "b3 (SUCCESS) has no record"),
    "a folder without build.json": (lambda w: (w.add(), w.records.update(b3=None)), NO, "b3 (FAILURE) has no record"),
    "a build that expired in the queue": (never_started, NO, "b3 (EXPIRED) has no record"),
    "two digests, and a refused record": (lambda w: (w.add(digest=B), w.add("b4"), w.records.update(b4={})), NO, "the digests differ"),
    # too little
    "one build": (alone, OPEN, "two are needed"),
    "one build and a log": (alone_and_explained, OPEN, "two are needed"),
    "one day": (lambda w: w.move(DAY1 + 13 * HOUR), OPEN, "not on two UTC dates"),
    "around midnight": (at_midnight, OPEN, "not on two UTC dates"),
    "a second less than 12 hours": (lambda w: w.move(DAY1 + 24 * HOUR) or w.list["builds"].__setitem__(0, build("b1", DAY1 + 12 * HOUR + dt.timedelta(seconds=1)))
                                    or w.records.update(b1=record("b1", DAY1 + 12 * HOUR + dt.timedelta(seconds=1))), OPEN, "not on two UTC dates"),
    "exactly 12 hours": (lambda w: w.list["builds"].__setitem__(0, build("b1", DAY1 + 12 * HOUR)) or w.records.update(b1=record("b1", DAY1 + 12 * HOUR)), OK, A),
    "a build still runs": (lambda w: w.add(status="WORKING"), OPEN, "hadn't ended"),
    # the list can't be trusted
    "a shortened list": (typed("1000", "3"), OPEN, "reached its limit"),
    "no limit": (typed(" --limit=1000", ""), OPEN, "the list isn't the answer of"),
    "another field": (put("list filter", "status=SUCCESS"), OPEN, "exactly its four fields"),
    "another project's list": (typed("strathe-ci", "strathe-studies"), OPEN, "the list isn't the answer of"),
    "no region": (typed(" --region=global", ""), OPEN, "the list isn't the answer of"),
    "a region that can't be": (typed("global", "x"), OPEN, "the list isn't the answer of"),
    "a list with a filter": (typed(" --format", " --filter=status=SUCCESS --format"), OPEN, "the list isn't the answer of"),
    "a limit of no builds": (typed("1000", "0"), OPEN, "the list isn't the answer of"),
    "a command that is no text": (put("list command", None), OPEN, "the list isn't the answer of"),
    "builds that are no list": (put("list builds", {}), OPEN, "has no builds"),
    "a list of 100 with the limit 100": (lambda w: (w.list["builds"].extend(build(f"y{i}", DAY1, commit=OTHER) for i in range(97)), typed("1000", "100")(w)), OPEN, "reached its limit"),
    "no trigger": (put("list trigger_id", ""), OPEN, "name its trigger"),
    "a list older than a build": (put("list listed_at", (DAY1 + 24.6 * HOUR).isoformat()), OPEN, "after the list"),
    "a list from the future": (put("list listed_at", (NOW + HOUR).isoformat()), OPEN, "from the future"),
    "a list without a time zone": (put("list listed_at", "2027-01-13T09:00:00"), OPEN, "no time zone"),
    "a list without a time": (put("list listed_at", 5), OPEN, "isn't a time"),
    "a build twice": (twice, OPEN, "twice"),
    "a build without an ID": (put("list builds 2 id", GONE), OPEN, "without an ID"),
    "a build with a blank ID": (put("list builds 2 id", " "), OPEN, "without an ID"),
    "a build of ours without a commit": (put("list builds 2 substitutions", GONE), OPEN, "doesn't say which commit"),
    "a short commit in the list": (put("list builds 2 substitutions COMMIT_SHA", SHA[:7]), OPEN, "malformed commit"),
    "a commit in capitals": (put("list builds 2 substitutions COMMIT_SHA", SHA.upper()), OPEN, "malformed commit"),
    "a commit with a space": (put("list builds 2 substitutions COMMIT_SHA", SHA + " "), OPEN, "malformed commit"),
    "a number as the commit": (put("list builds 2 substitutions COMMIT_SHA", 0), OPEN, "malformed commit"),
    "an empty commit": (put("list builds 2 substitutions COMMIT_SHA", ""), OPEN, "doesn't say which commit"),
    "another trigger's malformed commit": (lambda w: w.list["builds"][2].update(buildTriggerId="t-2", substitutions={"COMMIT_SHA": SHA[:7]}), OPEN, "malformed commit"),
    "substitutions in another form": (put("list builds 2 substitutions", []), OPEN, "aren't an object"),
    "a list from the edge of the calendar": (put("list listed_at", EDGE), OPEN, "listed_at isn't a time"),
    "a build from the edge of the calendar": (put("list builds 0 startTime", EDGE), OPEN, "the start of the build b1 isn't a time"),
    "not JSON": (lambda w: setattr(w, "list", "[" * 100000), OPEN, "isn't JSON"),
    "a reader that gives up": (lambda w: setattr(w, "reader", gives_up), OPEN, "isn't JSON"),
    "not an object": (lambda w: setattr(w, "list", "[]"), OPEN, "isn't an object"),
    # a build can't be trusted
    "another trigger built this commit": (put("list builds 0 buildTriggerId", "t-2"), OPEN, "wasn't started by the trigger"),
    "an unknown status": (put("list builds 0 status", "STATUS_UNKNOWN"), OPEN, "unknown status"),
    "a build of another project": (put("list builds 0 projectId", "x"), OPEN, "another project"),
    "a build as another account": (put("list builds 0 serviceAccount", "projects/strathe-ci/serviceAccounts/x"), OPEN, "ran as another service account"),
    "a build on another machine": (put("list builds 0 options", {"machineType": "E2_HIGHCPU_32"}), OPEN, "ran on another machine"),
    "a build with a cache in its own steps": (lambda w: w.list["builds"][0]["steps"][1].update(script=STEPS[1]["script"].replace("--no-cache", "--cache-from=x")), OPEN, "steps of the build b1 aren't those"),
    "a build in another image": (put("list builds 0 steps 1 name", "docker"), OPEN, "steps of the build b1 aren't those"),
    "a build with another step's ID": (put("list builds 0 steps 1 id", "x"), OPEN, "steps of the build b1 aren't those"),
    "a step with its own environment": (put("list builds 0 steps 1 env", ["BUILDX_BUILDER=x"]), OPEN, "environment of the step 1 of the build b1 isn't what"),
    "a variable more in one step": (environment(lambda e: e.append("BUILDX_BUILDER=x"), [1]), OPEN, "step 1 of the build b1 isn't what its fields give: ['BUILDX_BUILDER']"),
    "a variable more in every step": (environment(lambda e: e.append("DOCKER_HOST=x")), OPEN, "['DOCKER_HOST']"),
    "a variable less in the last step": (environment(lambda e: e.remove("TAG_NAME="), [4]), OPEN, "step 4 of the build b1 isn't what its fields give: ['TAG_NAME']"),
    "a variable less in every step": (environment(lambda e: e.remove("_PR_NUMBER=7")), OPEN, "['_PR_NUMBER']"),
    "another build's ID in the environment": (environment(swap("BUILD_ID=b1", "BUILD_ID=b2")), OPEN, "['BUILD_ID']"),
    "another commit in one step": (environment(swap(f"COMMIT_SHA={SHA}", f"COMMIT_SHA={OTHER}"), [3]), OPEN, "step 3 of the build b1 isn't what its fields give: ['COMMIT_SHA']"),
    "another project's number": (environment(swap("PROJECT_NUMBER=123", "PROJECT_NUMBER=124")), OPEN, "['PROJECT_NUMBER']"),
    "another region in the environment": (environment(swap("LOCATION=global", "LOCATION=us-central1")), OPEN, "['LOCATION']"),
    "another account in the environment": (environment(swap(f"SERVICE_ACCOUNT_EMAIL={ACCOUNT}", "SERVICE_ACCOUNT_EMAIL=x")), OPEN, "['SERVICE_ACCOUNT_EMAIL']"),
    "a tag in the environment only": (environment(swap("TAG_NAME=", "TAG_NAME=v1")), OPEN, "['TAG_NAME']"),
    "a variable twice, the same": (environment(lambda e: e.append("TAG_NAME="), [2]), OPEN, "step 2 of the build b1 names a variable twice"),
    "a variable twice, the wrong value first": (environment(lambda e: e.insert(0, "BUILD_ID=b2"), [2]), OPEN, "names a variable twice"),
    "an entry without a value": (environment(lambda e: e.append("X"), [0]), OPEN, "step 0 of the build b1 is missing or malformed"),
    "no environment": (put("list builds 0 steps 2 env", GONE), OPEN, "step 2 of the build b1 is missing or malformed"),
    "an environment without the option": (no_option(GONE), OPEN, "steps of the build b1 aren't those"),
    "an environment with the option off": (no_option(False), OPEN, "steps of the build b1 aren't those"),
    "the option as a text": (no_option("true"), OPEN, "steps of the build b1 aren't those"),
    "neither the option nor an environment": (lambda w: (no_option(GONE)(w), without_env(w)), OK, "2 builds"),
    "options that are no object": (lambda w: (setattr(w, "cloudbuild", json.dumps({"steps": STEPS, "options": [1]})), without_env(w), no_global_env(w)), OPEN, "options.env aren't known"),
    "a volume for every step": (put("list builds 0 options volumes", [{"name": "x", "path": "/root/.docker"}]), OPEN, "the build b1 has options.volumes"),
    "a secret for every step": (put("list builds 1 options secretEnv", ["DOCKER_HOST"]), OPEN, "the build b2 has options.secretEnv"),
    "a pool of our own": (put("list builds 0 options pool", {"name": "projects/x/locations/y/workerPools/z"}), OPEN, "the build b1 has options.pool"),
    "no volume, secret or pool": (lambda w: w.list["builds"][0]["options"].update(volumes=[], secretEnv=None, pool={}), OK, "2 builds"),
    "a variable in the file that nobody has read": (global_env("      - DOCKER_HOST=x\n"), OPEN, "options.env aren't known"),
    "a variable more for the whole build": (put("list builds 0 options env", ["MACHINE=E2_HIGHCPU_8", "USD_PER_MINUTE=0.0156", "DOCKER_HOST=x"]), OPEN, "options.env of the build b1"),
    "a variable less for the whole build": (put("list builds 1 options env", ["MACHINE=E2_HIGHCPU_8"]), OPEN, "options.env of the build b2"),
    "no variable for the whole build": (put("list builds 0 options env", GONE), OPEN, "options.env of the build b1"),
    "a variable for the whole build that the file lacks": (lambda w: setattr(w, "cloudbuild", w.cloudbuild.replace("    - MACHINE=E2_HIGHCPU_8\n", "")), OPEN, "options.env aren't known"),
    "Docker's own variable as a substitution": (consistent("DOCKER_HOST", "x"), OPEN, "unknown substitution"),
    "the builder as a substitution": (consistent("BUILDX_BUILDER", "x"), OPEN, "unknown substitution"),
    "a substitution in small letters": (consistent("_docker", "x"), OPEN, "unknown substitution"),
    "a tag, in the build too": (consistent("TAG_NAME", "v1"), OK, "2 builds"),
    "a substitution of our own": (consistent("_MORE", ""), OK, "2 builds"),
    "a build ID given as a substitution": (consistent("BUILD_ID", "b2"), OPEN, "the build b1 has a substitution that contradicts its other fields"),
    "another revision": (consistent("REVISION_ID", OTHER), OPEN, "contradicts its other fields"),
    "a short commit of another one": (consistent("SHORT_SHA", OTHER[:7]), OPEN, "contradicts its other fields"),
    "a build without its revision": (put("list builds 0 substitutions REVISION_ID", GONE), OPEN, "['REVISION_ID']"),
    "a substitution that is a number": (put("list builds 0 substitutions _PR_NUMBER", 7), OPEN, "malformed or unknown substitution"),
    "a substitution with an equals sign": (put("list builds 0 substitutions A=B", "x"), OPEN, "malformed or unknown substitution"),
    "a step that may fail": (put("list builds 0 steps 4 allowFailure", True), OPEN, "steps of the build b1 aren't those"),
    "a step that Google fills with empty fields": (lambda w: w.list["builds"][0]["steps"][1].update(waitFor=[], dir="", allowFailure=False, pullTiming={"endTime": "x"}), OK, A),
    "a step too many": (lambda w: w.list["builds"][0]["steps"].append({"name": "x"}), OPEN, "steps of the build b1 aren't those"),
    "a step too few": (put("list builds 0 steps 4", GONE), OPEN, "steps of the build b1 aren't those"),
    "steps in another order": (lambda w: w.list["builds"][0]["steps"].reverse(), OPEN, "steps of the build b1 aren't those"),
    "a build without steps": (put("list builds 0 steps", GONE), OPEN, "the build b1 has no steps"),
    "a failed build with other steps, explained": (lambda w: (explain(A, A)(w), put("list builds 3 steps 0 id", "x")(w)), OPEN, "steps of the build b3 aren't those"),
    "a build that ends before it starts": (put("list builds 0 finishTime", (DAY1 - HOUR).isoformat()), OPEN, "ends before its start"),
    "a build without an end": (put("list builds 0 finishTime", GONE), OPEN, "isn't a time"),
    # a record can't be trusted
    "a record without a build": (lambda w: w.records.update(b9=record("b9", DAY1)), OPEN, "the list has no build b9"),
    "one record in two folders": (put("records b2 build_id", "b1"), OPEN, "is of another build"),
    "a record of another commit": (put("records b1 commit", OTHER), OPEN, "is of another commit"),
    "a record of another account": (put("records b1 service_account", "x"), OPEN, "names another service account"),
    "a record of another machine": (put("records b1 machine", "PC"), OPEN, "names another machine"),
    "the base image's digest": (put("records b1 image", f"docker.io/library/python@{A}"), OPEN, "digest of our image"),
    "a tag, not a digest": (put("records b1 image", f"us-central1-docker.pkg.dev/strathe-ci/strathe/strathe:{SHA}"), OPEN, "digest of our image"),
    "a short digest": (put("records b1 image", record("b1", DAY1)["image"][:-1]), OPEN, "digest of our image"),
    "green, but T1 failed": (put("records b1 t1_exit", 1), OPEN, "disagree on T1"),
    "no T1 result": (put("records b1 t1_exit", None), OPEN, "disagree on T1"),
    "a record from before the build": (put("records b1 written_at", (DAY1 - HOUR).isoformat()), OPEN, "while the build ran"),
    "a record from after the build": (put("records b1 written_at", (DAY1 + 2 * HOUR).isoformat()), OPEN, "while the build ran"),
    "a record of a build that never started": (never_started_but_recorded, OPEN, "while the build ran"),
    "a name twice": (name_twice, OPEN, "gives a name twice"),
    # an explanation can't be trusted
    "an explanation without words": (explain(None, text=" "), OPEN, "incomplete"),
    "an explanation with more": (explain(None, by="x"), OPEN, "incomplete"),
    "an explanation with a bad digest": (explain("sha256:1"), OPEN, "malformed digest"),
    "an explanation of a build with a record": (lambda w: w.explained.update(b1={"digest": None, "log": "x"}), OPEN, "for no build without a record"),
    "an explanation of an unknown build": (lambda w: w.explained.update(b9={"digest": None, "log": "x"}), OPEN, "for no build without a record"),
    # the commit
    "a short commit": (lambda w: setattr(w, "commit", SHA[:7]), OPEN, "full commit ID"),
    "a build with a cache": (in_file(" --no-cache", ""), OPEN, "aren't known to this program"),
    "a cache named": (in_file(" --no-cache", " --no-cache --cache-from=x"), OPEN, "aren't known to this program"),
    "no cache, then a cache": (in_file(" --no-cache", " --no-cache --no-cache=false"), OPEN, "aren't known to this program"),
    "no cache for one stage": (in_file(" --no-cache", " --no-cache-filter=build"), OPEN, "aren't known to this program"),
    "a second build, docker image build": (in_file("      docker pull -q", "      docker image build .\n      docker pull -q"), OPEN, "aren't known to this program"),
    "a second build, bake": (in_file("      docker pull -q", "      docker buildx bake\n      docker pull -q"), OPEN, "aren't known to this program"),
    "a second build, buildctl": (in_file("      docker pull -q", "      buildctl build\n      docker pull -q"), OPEN, "aren't known to this program"),
    "no cache only in a comment": (in_file("docker buildx build --builder strathe --no-cache", "# docker buildx build --no-cache\n      docker buildx build --builder strathe"), OPEN, "aren't known to this program"),
    "no cache, in quotes": (in_file(" --no-cache", ' --no-cache "--no-cache=false"'), OPEN, "aren't known to this program"),
    "a cache in quotes": (in_file(" --no-cache", ' --no-cache "--cache-from=x"'), OPEN, "aren't known to this program"),
    "a variable with more options": (in_file(" --no-cache", " --no-cache $MORE"), OPEN, "aren't known to this program"),
    "no cache only behind a #": (in_file(" --no-cache", " # --no-cache"), OPEN, "aren't known to this program"),
    "no cache only in an echo": (in_file("docker buildx build --builder strathe --no-cache", "echo --no-cache; docker buildx build --builder strathe"), OPEN, "aren't known to this program"),
    "a comment that cuts the command": (in_file("        --build-arg GIT_SHA", "        # \\\n        --build-arg GIT_SHA"), OPEN, "aren't known to this program"),
    "a comment about docker build": (in_file("      docker pull -q", "      # docker build isn't run again\n      docker pull -q"), OPEN, "aren't known to this program"),
    "a second build after a comment": (in_file("      docker pull -q", '      # note \\\n      docker build .\n      docker pull -q'), OPEN, "aren't known to this program"),
    "a second build with a word cut in two": (in_file("      docker pull -q", '      docker bui\\\n      ld .\n      docker pull -q'), OPEN, "aren't known to this program"),
    "a second build with quotes in the word": (in_file("      docker pull -q", '      doc"ker" b\'uil\'d .\n      docker pull -q'), OPEN, "aren't known to this program"),
    "a second build after a joined line": (in_file("      docker pull -q", '      echo x \\\n        && docker build .\n      docker pull -q'), OPEN, "aren't known to this program"),
    "a second build as args": (in_file("  - id: verdict\n", '  - id: more\n    name: docker.io/library/docker:29.10.2-cli@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\n    args: [build, -t, x, .]\n  - id: verdict\n'), OPEN, "aren't known to this program"),
    "a second build behind an entrypoint": (in_file("  - id: verdict\n", '  - id: more\n    name: docker.io/library/docker:29.10.2-cli@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\n    entrypoint: bash\n    args: [-c, docker build .]\n  - id: verdict\n'), OPEN, "aren't known to this program"),
    "a script with its own environment": (in_file("  - id: verdict\n", '  - id: more\n    name: docker.io/library/docker:29.10.2-cli@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\n    script: echo\n    env: [DOCKER_BUILDKIT=0]\n  - id: verdict\n'), OPEN, "aren't known to this program"),
    "a script in another folder": (in_file("  - id: verdict\n", '  - id: more\n    name: docker.io/library/docker:29.10.2-cli@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\n    script: echo\n    dir: x\n  - id: verdict\n'), OPEN, "aren't known to this program"),
    "a step without a script": (in_file("  - id: verdict\n", '  - id: more\n    name: docker.io/library/docker:29.10.2-cli@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\n  - id: verdict\n'), OPEN, "aren't known to this program"),
    "a script that is a number": (in_file("  - id: verdict\n", '  - id: more\n    name: docker.io/library/docker:29.10.2-cli@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\n    script: 5\n  - id: verdict\n'), OPEN, "aren't known to this program"),
    "a step in another image": (in_file("  - id: verdict\n", '  - id: more\n    name: gcr.io/kaniko-project/executor:debug@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\n    script: /kaniko/executor\n  - id: verdict\n'), OPEN, "aren't known to this program"),
    "a step in an image without a digest": (in_file("  - id: verdict\n", '  - id: more\n    name: docker.io/library/docker:29.10.2-cli\n    script: echo\n  - id: verdict\n'), OPEN, "aren't known to this program"),
    "a comment with a backslash": (in_file("      docker pull -q", "      # note \\\n      docker pull -q"), OPEN, "aren't known to this program"),
    "a build file that isn't YAML": (lambda w: setattr(w, "cloudbuild", "a: ["), OPEN, "no readable steps"),
    "a build file without steps": (lambda w: setattr(w, "cloudbuild", "steps:"), OPEN, "aren't known to this program"),
    "a build file that is a word": (lambda w: setattr(w, "cloudbuild", "x"), OPEN, "no readable steps"),
    "two digests that begin alike": (alike, NO, "the digests differ"),
    "a second build": (in_file("      docker pull -q", "      docker build .\n      docker pull -q"), OPEN, "aren't known to this program"),
    "no build if there was one before": (in_file("      docker buildx build --builder", '      [ -z "$before" ] || { echo; exit 0; }\n      docker buildx build --builder'), OPEN, "aren't known to this program"),
    "a word less in a comment of a step": (in_file("# Tags never change. ", "# "), OPEN, "aren't known to this program"),
    "a build file without the field steps": (lambda w: setattr(w, "cloudbuild", "a: 1"), OPEN, "no readable steps"),
    "a step that is a date": (lambda w: setattr(w, "cloudbuild", "steps: [2026-12-27]"), OPEN, "no readable steps"),
    "steps that hold themselves": (lambda w: setattr(w, "cloudbuild", "steps: &a [*a]"), OPEN, "no readable steps"),
}


def as_expected(name, m=REAL):
    change, verdict, words = CASES[name]
    w = World()
    change(w)
    got, reasons = w.judge(m)
    return got == verdict and any(words in r for r in reasons)


@pytest.mark.parametrize("name", CASES)
def test_case(name):
    assert as_expected(name)


def test_every_combination_of_three_builds():
    """8 x 8 x 8 states and 5 x 5 start times: the verdict is the one that the rule in the plan gives, written here a second time."""
    states = {"record A": A, "record B": B, "nothing": None, "log A": A, "log B": B, "log, no digest": None, "runs": None, "bad record": None}
    offsets = [dt.timedelta(hours=h) for h in (0, 11, 14.99, 15, 26)]        # from 09:00: midnight comes after 15 hours
    n = 0
    for kinds in itertools.product(states, repeat=3):
        for second, third in itertools.product(offsets, repeat=2):
            w, starts = World(), [DAY1, DAY1 + second, DAY1 + third]
            w.records, w.list["builds"], w.registry["images"], w.registry["configs"] = {}, [], [], {}
            for digest in sorted({d for k in kinds if (d := states[k])}):
                w.image(digest)                         # what each build pushed
            for i, (kind, start) in enumerate(zip(kinds, starts)):
                w.add(f"b{i}", start, "WORKING" if kind == "runs" else "FAILURE", states[kind] if kind.startswith("record") else None)
                if kind == "bad record":
                    w.records[f"b{i}"] = "{}"
                if kind.startswith("log"):
                    w.explained[f"b{i}"] = {"digest": states[kind], "log": log(*[d for d in (states[kind],) if d], name=f"b{i}")}
            recorded = [s for k, s in zip(kinds, starts) if k.startswith("record")]
            two_days = any(x.date() != y.date() and abs(x - y) >= 12 * HOUR for x in recorded for y in recorded)
            if "nothing" in kinds or {"record A", "log A"} & set(kinds) and {"record B", "log B"} & set(kinds):
                expected = NO
            else:
                expected = OK if two_days and not {"runs", "bad record"} & set(kinds) else OPEN
            assert w.judge()[0] == expected, (kinds, second, third)
            n += 1
    assert n == 8 ** 3 * 25


ODD: tuple = (None, True, -1, 0, 1.5, "", " ", "x", [], {}, [None], EDGE, "9999-12-31T23:59:59-23:00", SHA[:7], SHA.upper(), "\ud800")


def leaves(value, path):
    """Every place in the list or the records, the containers included."""
    yield path
    for k, v in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield from leaves(v, f"{path} {k}")


def test_no_odd_value_passes_or_stops_the_program():
    """Every value of the input is taken away and replaced by each odd one. Only these don't matter: when a build was asked for, a step's results, an image's tags,
    and what a build of another commit says about itself beyond its ID, name and commit."""
    paths = [p for at in ("list", "records", "registry") for p in leaves(getattr(World(), at), at) if " " in p]
    free = re.compile(r"list builds \d createTime|list builds \d steps \d (status|timing|exitCode)( .*)?|list builds 2( (?!substitutions( COMMIT_SHA)?$|id|name).*)?|registry images \d tags( .*)?")
    for path in paths:
        for value in (GONE, *ODD):
            w = World()
            put(path, value)(w)
            verdict, _ = w.judge()                      # no exception
            assert verdict != OK or free.fullmatch(path) or vars(w) == vars(World()), (path, value)
    assert len(paths) > 60


def test_no_cut_of_a_log_hides_its_digest():
    """The third build made another digest that never reached the registry, and the explanation says in good faith that there was none."""
    whole = log(B)
    for i in range(len(whole)):
        for text in (whole[:i], whole[i:], "b3 " + whole[i:]):
            w = World()
            explain(None, text=text)(w)
            assert w.judge()[0] != OK, text


def test_no_odd_explanation_passes():
    w = World()
    explain(None)(w)
    assert w.judge()[0] == OK
    for path in ("explained b3", "explained b3 digest", "explained b3 log"):
        for value in (GONE, *ODD):
            if (path, value) != ("explained b3 digest", None):
                w = World()
                explain(None)(w)
                put(path, value)(w)
                assert w.judge()[0] != OK, (path, value)


def test_every_line_of_the_steps_counts():
    """The builds ran the changed file too, so only its hash can show the change."""
    n = 0
    for i, s in enumerate(STEPS):
        lines = s["script"].split("\n")
        for k in range(len(lines) - 1):                 # the last one is empty
            w, steps = World(), copy.deepcopy(STEPS)
            steps[i]["script"] = "\n".join(lines[:k] + lines[k + 1:])
            w.cloudbuild = json.dumps({"steps": steps})     # JSON is YAML too
            for b in w.list["builds"]:
                b["steps"] = steps
            verdict, reasons = w.judge()
            assert verdict == OPEN and "aren't known to this program" in reasons[0], lines[k]
            n += 1
    assert n == sum(s["script"].count("\n") for s in STEPS) > 70


def test_the_known_steps_are_ours():
    """They build once, without a cache, and record the digest that this build gave."""
    w = World()
    w.cloudbuild = json.dumps({"steps": STEPS, "options": yaml.safe_load(CLOUDBUILD)["options"]})
    assert w.judge()[0] == OK
    script = STEPS[1]["script"]
    assert STEPS[1]["id"] == "image" and script.count("docker buildx build --builder strathe --no-cache ") == 1


def test_every_registry_beside_two_good_builds():
    """Each of three digests is labelled with our commit, with another one, or not in the registry. The builds gave A."""
    for of in itertools.product((SHA, OTHER, None), repeat=3):
        w = World()
        w.registry["images"], w.registry["configs"] = [], {}
        for digest, commit in zip((A, B, C), of):
            if commit:
                w.image(digest, commit)
        assert w.judge()[0] == (NO if SHA in of[1:] else OK if of[0] == SHA else OPEN), of


def test_the_constants_are_those_of_the_build_file():
    assert REAL.PROJECT == "strathe-ci" and '[ "$PROJECT_ID" = strathe-ci ]' in CLOUDBUILD
    assert f'"$SERVICE_ACCOUNT_EMAIL" = {REAL.ACCOUNT} ]' in CLOUDBUILD
    assert f"machineType: {REAL.MACHINE}\n" in CLOUDBUILD and f"- MACHINE={REAL.MACHINE}\n" in CLOUDBUILD
    registry = re.search(r"registry=(\S+)\n\s+repo=\$registry/\$PROJECT_ID/(\S+)", CLOUDBUILD)
    assert registry
    assert REAL.REPO == f"{registry[1]}/{REAL.PROJECT}/{registry[2]}"
    saved = CLOUDBUILD.split("build.json <<END")[1].split("END")[0]
    assert set(record("b", DAY1)) <= set(re.findall(r'"(\w+)":', saved))
    assert f"LABEL {REAL.LABEL}=$GIT_SHA" in (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "results/ci/$COMMIT_SHA/$BUILD_ID/$f" in CLOUDBUILD


def test_the_pcs_digest_is_only_reported():
    texts = {"b1": json.dumps(record("b1", DAY1)), "b3": None}
    assert REAL.about_pc(A, texts).endswith("build gave " + A + ": the same as the cloud's")
    assert "NOT the same" in REAL.about_pc(B, texts)
    assert "NOT the same" in REAL.about_pc(A, texts | {"b2": json.dumps(record("b2", DAY1, B))})
    assert "no cloud digest" in REAL.about_pc(A, {})
    assert "malformed" in REAL.about_pc(A[:-1], texts)


@pytest.fixture(scope="module")
def commit(tmp_path_factory):
    """A small repository that has our cloudbuild.yaml in one commit."""
    folder = tmp_path_factory.mktemp("repo")
    (folder / "cloudbuild.yaml").write_text(CLOUDBUILD, encoding="utf-8", newline="\n")
    for c in (["init", "-q"], ["add", "."], ["-c", "user.name=x", "-c", "user.email=x@example.invalid", "commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(folder), "-c", "core.autocrlf=false", *c], check=True)
    return folder, subprocess.run(["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


def command(m, commit, tmp_path, capsys, change=None, *more):
    repo, sha = commit
    w = World()
    if change:
        change(w)
    for name, r in w.records.items():
        (tmp_path / "ci" / sha / name).mkdir(parents=True)
        if r is not None:
            (tmp_path / "ci" / sha / name / "build.json").write_text(json.dumps(r).replace(SHA, sha), encoding="utf-8")
    (tmp_path / "list.json").write_text(re.sub(rf"\b{SHA[:7]}\b", sha[:7], json.dumps(w.list).replace(SHA, sha)), encoding="utf-8")
    (tmp_path / "registry.json").write_text(json.dumps(w.registry).replace(SHA, sha), encoding="utf-8")
    (tmp_path / "why.json").write_text(json.dumps(w.explained), encoding="utf-8")
    code = m.main([sha, str(tmp_path / "ci"), str(tmp_path / "list.json"), str(tmp_path / "registry.json"), "--explained", str(tmp_path / "why.json"), "--repo", str(repo), *more], NOW)
    return code, capsys.readouterr().out


@pytest.mark.parametrize("name, code", [("two good builds", 0), ("two digests", 1), ("a folder without build.json", 1), ("the log shows another digest", 1), ("one build", 2)])
def test_the_command(name, code, commit, tmp_path, capsys):
    got, out = command(REAL, commit, tmp_path, capsys, CASES[name][0])
    assert got == code and out.startswith(CASES[name][1] + ":") and CASES[name][2] in out


@pytest.mark.parametrize("pc", [A, B, "x"])
def test_the_pc_never_changes_the_exit_code(pc, commit, tmp_path, capsys):
    code, out = command(REAL, commit, tmp_path, capsys, None, "--pc", pc)
    assert code == 0 and "the PC's" in out.splitlines()[-1]
    (tmp_path / "again").mkdir()
    assert command(REAL, commit, tmp_path / "again", capsys, alone, "--pc", pc)[0] == 2


def test_missing_input(commit, tmp_path, capsys):
    repo, sha = commit
    assert command(REAL, commit, tmp_path, capsys)[0] == 0
    good = [sha, str(tmp_path / "ci"), str(tmp_path / "list.json"), str(tmp_path / "registry.json"), "--repo", str(repo)]
    assert REAL.main(good, NOW) == 0
    (tmp_path / "ci" / SHA).mkdir()
    capsys.readouterr()
    for at, value, words in ((0, SHA, "cloudbuild.yaml can't be read"), (0, "../ci/" + sha, "isn't a full commit ID"), (1, str(tmp_path), "refused"),
                             (2, str(tmp_path / "none.json"), "refused"), (3, str(tmp_path / "none.json"), "refused")):
        assert REAL.main(good[:at] + [value] + good[at + 1:], NOW) == 2 and words in capsys.readouterr().out, value
    (tmp_path / "ci" / sha / "b1" / "build.json").write_bytes(b"\xff\xfe")
    assert REAL.main(good, NOW) == 2


def test_a_crash_is_no_judgement(commit, tmp_path, capsys, monkeypatch):
    """Python's own exit code for a crash is 1, which means "fail" here."""
    monkeypatch.setitem(REAL.__dict__, "judge", lambda *a, **k: 1 // 0)
    code, out = command(REAL, commit, tmp_path, capsys)
    assert code == 2 and out == "not enough evidence: the program stopped with ZeroDivisionError\n"


BREAKS = [  # what breaks, the old text, the new text, the case that must notice
    ("the hours don't count", " or max(starts) - min(starts) < APART", "", "around midnight"),
    ("the date doesn't count", "min(starts).date() == max(starts).date() or ", "", "one day"),
    ("less than 12 hours", "hours=12", "hours=11", "a second less than 12 hours"),
    ("more than 12 hours", "min(starts) < APART", "min(starts) <= APART", "exactly 12 hours"),
    ("one build is enough", "if len(starts) < 2:", "if len(starts) < 1:", "one build"),
    ("differing digests pass", "if len(set(digests.values())) > 1:", "if False:", "two digests"),
    ("three digests are needed", "if len(set(digests.values())) > 1:", "if len(set(digests.values())) > 2:", "a third digest"),
    ("a missing record passes", "failed.append(f\"the build {i} ({b['status']}) has", "print(f\"the build {i} ({b['status']}) has", "a build without a record"),
    ("a failure hides behind a refusal", "return FAIL if failed else", "return FAIL if failed and not refused else", "two digests, and a refused record"),
    ("a refusal passes", "reasons = failed + [f\"refused: {x}\" for x in refused]", "reasons = failed + []", "a record without a build"),
    ("a running build is left out", "missing.append(f\"the build {i} hadn't", "print(f\"the build {i} hadn't", "a build still runs"),
    ("a shortened list", 'need(len(t["builds"]) < limit', 'need(len(t["builds"]) <= limit', "a list of 100 with the limit 100"),
    ("no limit is fine", " --limit=([1-9][0-9]*)", "(?: --limit=([1-9][0-9]*))?", "no limit"),
    ("a limit of 0", "([1-9][0-9]*)", "([0-9]+)", "a limit of no builds"),
    ("any form of builds", 'need(isinstance(t["builds"], list)', "need(True", "builds that are no list"),
    ("more fields", 'need(set(t) == {"command", "trigger_id"', 'need(set(t) >= {"command", "trigger_id"', "another field"),
    ("any project's list", "list --project={PROJECT}", "list --project=[a-z-]+", "another project's list"),
    ("no region", " --region=(global|", "(?: --region=)?(|global|", "no region"),
    ("any region", "[a-z]+-[a-z]+[0-9]+", "[a-z]+", "a region that can't be"),
    ("no trigger", 'need(isinstance(t["trigger_id"], str) and t["trigger_id"].strip()', "need(True", "no trigger"),
    ("an old list", "<= end <= listed", "<= end", "a list older than a build"),
    ("a future list", "need(listed <= now", "need(True", "a list from the future"),
    ("no time zone", "need(t.tzinfo is not None", "need(True", "a list without a time zone"),
    ("a build twice", 'need(b["id"] not in seen', "need(True", "a build twice"),
    ("an unnamed build", 'isinstance(b.get("id"), str) and re.fullmatch("[A-Za-z0-9-]+", b["id"])', 'b.setdefault("id", "?")', "a build without an ID"),
    ("any ID", 're.fullmatch("[A-Za-z0-9-]+", b["id"])', 'b["id"]', "a build with a blank ID"),
    ("an unnamed commit", "need(its is not None or not ours", "need(True", "a build of ours without a commit"),
    ("every build needs a commit", "need(its is not None or not ours", "need(its is not None", "a build without a trigger or a commit"),
    ("another trigger's silence counts", 'need(its is not None or "buildTriggerId" not in b', "need(True", "another trigger's build of no commit"),
    ("our commit elsewhere in a build", "need(its == commit or commit[:7] not in json.dumps(b).lower()", "need(True", "our commit beside another one"),
    ("only the full commit is looked for", "commit[:7] not in", "commit not in", "our commit in its short form"),
    ("only builds without a commit are searched", "need(its == commit or commit[:7]", "need(its is not None or commit[:7]", "our commit beside another one"),
    ("a region may be a pattern", "(global|[a-z]+-[a-z]+[0-9]+)", "([^ ]+)", "a region that is a pattern"),
    ("any list command", 'need(typed, f"the list', 'typed = typed or re.search("region=(.*?) --limit=(.*?) ", t["command"]); need(True, f"the list', "a list with a filter"),
    ("a command of any type", ' if isinstance(t["command"], str) else None\n    need(typed', "\n    need(typed", "a command that is no text"),
    ("an ID of any form", 're.fullmatch("[A-Za-z0-9-]+", b["id"])', 'b["id"]', "an ID with a space"),
    ("an image of any name", 're.fullmatch(DIGEST, i["version"])', 'i["version"]', "another image without a digest"),
    ("exactly 50", 'need(len(t["builds"]) != 50', "need(True", "exactly 50 builds"),
    ("more than 50", 'need(len(t["builds"]) != 50', 'need(len(t["builds"]) < 50', "51 builds"),
    ("a name in another region", "/locations/{region}/", "/locations/[^/]+/", "another region"),
    ("no name", 'need(isinstance(b.get("name"), str) and', 'need(b.setdefault("name", None) is None or', "a build without a name"),
    ("another build's name", "/builds/{b['id']}", "/builds/.*", "a build with another's name"),
    ("the registry isn't compared", "digests |= {", "_ = {", "a hidden build's image"),
    ("other commits' images count", "if c == commit}", "if c}", "two good builds"),
    ("a record's image may be missing", "need(given <= ours", "need(True", "a record's image isn't there"),
    ("its label isn't compared", "need(given <= ours", "need(given <= set(images)", "a record's image has another commit's label"),
    ("an old list of images", "need(all(end <= seen", "need(True or all(end <= seen", "the registry's list is too old"),
    ("the last end itself is too old", "need(all(end <= seen", "need(all(end < seen", "the registry's list at the last end"),
    ("only recorded builds have an end", "ends += [end] if end else []", "ends += [end] if end and records.get(i) else []", "older than a failed build's end"),
    ("a future list of images", 'need(listed <= now, "the registry', 'need(True, "the registry', "the registry's list from the future"),
    ("any command", 'need(t["command"] == REGISTRY_COMMAND', "need(True", "without the untagged images"),
    ("more fields in the registry's list", 'need(set(t) == {"command"', 'need(set(t) >= {"command"', "a field more in the registry's list"),
    ("any form of images", 'need(isinstance(t["images"], list) and', 't["images"] = t["images"] or []; need(', "no images"),
    ("any version", 'isinstance(i.get("version"), str) and re.fullmatch(DIGEST, i["version"])', "True", "an image without a digest"),
    ("any registry", 'i["package"].startswith(REPO.rsplit("/", 1)[0] + "/")', "True", "an image of another registry"),
    ("an image without a label is left out", 'need(isinstance(its, str) and re.fullmatch(COMMIT, its), f"the label', 'its = its or "?"; need(True, f"the label', "an image without a config"),
    ("any label", "re.fullmatch(COMMIT, its), f\"the label", "its, f\"the label", "a label that is no commit"),
    ("configs left over", 'need(set(t["configs"]) == set(commits)', "need(True", "a config without an image"),
    ("the registry isn't needed", "        refused.append(str(e))\n    if len(set", "        seen = now\n    if len(set", "the registry's list isn't JSON"),
    ("any form of commit", "isinstance(its, str) and re.fullmatch(COMMIT, its)", "True", "a short commit in the list"),
    ("capitals in a commit", "re.fullmatch(COMMIT, its)", "re.fullmatch(COMMIT, its.lower())", "a commit in capitals"),
    ("spaces in a commit", "re.fullmatch(COMMIT, its)", "re.fullmatch(COMMIT, its.strip())", "a commit with a space"),
    ("a commit of any type", "need(its is None or isinstance(its, str) and", "need(not isinstance(its, str) or", "a number as the commit"),
    ("only the trigger's commits have a form", "need(its is None or isinstance", "need(not ours or its is None or isinstance", "another trigger's malformed commit"),
    ("an empty commit is one", 'its = None if its == "" else its', "pass", "an empty commit"),
    ("any form of substitutions", "need(isinstance(given, dict)", "given = given if isinstance(given, dict) else {}; need(True", "substitutions in another form"),
    ("a build is left out silently", " if nameless else []", " if False else []", "a build without a trigger or a commit"),
    ("it isn't named beside a failure", "reasons + notes", "reasons", "it is named beside a failure too"),
    ("any trigger", 'need(ours, f"the build', 'need(True, f"the build', "another trigger built this commit"),
    ("other commits count", "if its == commit:", "if its:", "two good builds"),
    ("any status", "need(status in ENDED + NOT_ENDED", "need(True", "an unknown status"),
    ("any project's build", 'need(b.get("projectId") == PROJECT', "need(True", "a build of another project"),
    ("any account", 'need(b.get("serviceAccount") ==', 'need(True or b.get("serviceAccount") ==', "a build as another account"),
    ("any machine", 'need(isinstance(options, dict) and options.get("machineType") == MACHINE', "need(True", "a build on another machine"),
    ("an end before the start", "need((start or end) <= end", "need(end", "a build that ends before it starts"),
    ("a build that never started stops the program", ' if "startTime" in b else None', "", "a build that expired in the queue"),
    ("a record without a build", "sorted(set(records) - set(builds))", "()", "a record without a build"),
    ("any build's record", 'need(r.get("build_id") == b["id"]', "need(True", "one record in two folders"),
    ("any commit's record", 'need(r.get("commit") == commit', "need(True", "a record of another commit"),
    ("any account in a record", 'need(r.get("service_account") == ACCOUNT', "need(True", "a record of another account"),
    ("any machine in a record", 'need(r.get("machine") == MACHINE', "need(True", "a record of another machine"),
    ("any image", 'rf"{re.escape(REPO)}@{DIGEST}", r["image"]', 'rf".*@{DIGEST}", r["image"]', "the base image's digest"),
    ("any end of the digest", "[0-9a-f]{64}", "[0-9a-f]+", "a short digest"),
    ("T1's result isn't compared", '(b["status"] != "SUCCESS" or r["t1_exit"] == 0)', "True", "green, but T1 failed"),
    ("T1's result may be missing", 'type(r.get("t1_exit")) is int and (b["status"] != "SUCCESS" or r["t1_exit"] == 0)', 'not r.get("t1_exit")', "no T1 result"),
    ("T1 must pass", '(b["status"] != "SUCCESS" or r["t1_exit"] == 0)', 'r["t1_exit"] == 0', "T1 failed, the digest counts"),
    ("written before", "and start <= written <= end", "and written <= end", "a record from before the build"),
    ("written after", "and start <= written <= end", "and start <= written", "a record from after the build"),
    ("a record without a start", "need(start is not None and start <=", "need(start is None or start <=", "a record of a build that never started"),
    ("a name twice", "need(len({k for k, _ in pairs}) == len(pairs)", "need(True", "a name twice"),
    ("odd JSON stops the program", "except (ValueError, RecursionError):", "except ValueError:", "a reader that gives up"),
    ("any JSON", "need(isinstance(value, dict)", "need(True", "not an object"),
    ("empty words", ' and said["log"].strip()', "", "an explanation without words"),
    ("more in an explanation", 'set(said) == {"digest", "log"}', 'set(said) >= {"digest", "log"}', "an explanation with more"),
    ("any digest in an explanation", 'isinstance(said["digest"], str) and re.fullmatch(DIGEST, said["digest"])', "True", "an explanation with a bad digest"),
    ("an explanation beside a record", " or records.get(i) is not None:", ":", "an explanation of a build with a record"),
    ("an explanation of nothing", "if i not in builds or records", "if records", "an explanation of an unknown build"),
    ("a short commit", 'need(re.fullmatch(COMMIT, commit)', 'need(re.match("[0-9a-f]", commit)', "a short commit"),
    ("the environment isn't compared", "need(found == want", "need(True", "a variable more in one step"),
    ("a variable may be missing", "need(found == want", "need(found.items() <= want.items()", "a variable less in the last step"),
    ("a variable may be extra", "need(found == want", "need(found.items() >= want.items()", "a variable more in every step"),
    ("only the names count", "need(found == want", "need(set(found) == set(want)", "another build's ID in the environment"),
    ("only the first step's environment counts", "enumerate(envs)", "enumerate(envs[:1])", "another commit in one step"),
    ("any name in capitals", '(k in NAMES or re.fullmatch("_[A-Z0-9_]+", k))', 're.fullmatch("[A-Z_][A-Z0-9_]*", k)', "Docker's own variable as a substitution"),
    ("our own names in any form", '"_[A-Z0-9_]+"', '"_.+"', "a substitution in small letters"),
    ("options.env isn't compared", 'need((options.get("env") or []) ==', 'need(True or (options.get("env") or []) ==', "a variable more for the whole build"),
    ("options.env may be missing", 'need((options.get("env") or []) ==', 'need(not options.get("env") or (options.get("env") or []) ==', "no variable for the whole build"),
    ("nobody has read options.env", '{"env": options.get("env") or [], "steps": steps}', "steps", "two good builds"),
    ("options.env isn't in the hash", '{"env": options.get("env") or [], "steps"', '{"env": ["MACHINE=E2_HIGHCPU_8", "USD_PER_MINUTE=0.0156"], "steps"', "a variable in the file that nobody has read"),
    ("options.volumes", '("volumes", "secretEnv", "pool")', '("secretEnv", "pool")', "a volume for every step"),
    ("options.secretEnv", '("volumes", "secretEnv", "pool")', '("volumes", "pool")', "a secret for every step"),
    ("options.pool", '("volumes", "secretEnv", "pool")', '("volumes", "secretEnv")', "a pool of our own"),
    ("empty options are refused", "need(not options.get(k), f", "need(k not in options, f", "no volume, secret or pool"),
    ("a variable twice", "need(len(found) == len(env)", "need(True", "a variable twice, the wrong value first"),
    ("no environment is fine", "need(isinstance(env, list) and all(", "env = env or [f'{k}={v}' for k, v in mapped(b, name).items()]; need(all(", "no environment"),
    ("the option isn't read", 'its_options.get("automapSubstitutions") is True', "True", "an environment without the option"),
    ("the option may be anything", 'its_options.get("automapSubstitutions") is True', 'its_options.get("automapSubstitutions")', "the option as a text"),
    ("options stop the program", "options if isinstance(options, dict) else {}", "options", "options that are no object"),
    ("no variable is empty", '{**dict.fromkeys(EMPTY, ""), ', "{", "two good builds"),
    ("an empty one wins", '{**dict.fromkeys(EMPTY, ""), **given, **follow}', '{**given, **dict.fromkeys(EMPTY, ""), **follow}', "a tag, in the build too"),
    ("a contradiction is fine", "need(all(given.get(k, v) == v for", "need(True or all(given.get(k, v) == v for", "another revision"),
    ("the revision isn't compared", '"REVISION_ID": given["COMMIT_SHA"], ', "", "another revision"),
    ("the short commit isn't compared", ', "SHORT_SHA": given["COMMIT_SHA"][:7]}', "}", "a short commit of another one"),
    ("any substitution", "need(all(isinstance(v, str) and (k in NAMES", "need(True or all(isinstance(v, str) and (k in NAMES", "a substitution with an equals sign"),
    ("the steps aren't compared", "need(ran == steps", "need(ran", "a build with a cache in its own steps"),
    ("only the scripts are compared", "need(ran == steps", "need([x.get(\"script\") for x in ran] == [x.get(\"script\") for x in steps]", "a build in another image"),
    ("other fields of a step don't count", "if k not in STEP_RESULTS and", "if k in (\"id\", \"name\", \"script\", \"env\") and", "a step that may fail"),
    ("a step's results count", "if k not in STEP_RESULTS and", "if", "two good builds"),
    ("empty fields count", ' and v not in (None, "", [], {}, False)', "", "a step that Google fills with empty fields"),
    ("an image is known by 12 digits", "in the registry ({d})", "in the registry ({d[7:19]})", "two digests that begin alike"),
    ("the calendar's edge stops the program", "(TypeError, ValueError, OverflowError)", "(TypeError, ValueError)", "a build from the edge of the calendar"),
    ("a log counts as a build", "digests[i] = made ", "starts.append(start); digests[i] = made ", "one build and a log"),
    ("the log's digest is ignored", "digests[i] = made ", "pass ", "the log shows another digest"),
    ("the explanation's digest is taken", "digests[i] = made ", 'digests[i] = why[i]["digest"] or "sha256:" + "1" * 64 ', "the log shows a digest, the explanation none"),
    ("an explanation may say otherwise", 'need(why[i]["digest"] == made', "need(True", "the log shows our digest, the explanation none"),
    ("a green build without a digest", 'need(made or b["status"] != "SUCCESS"', "need(True", "a green build explained without a digest"),
    ("a green build whose step never started", 'need(made or b["status"] != "SUCCESS"', "need(True", "a green build whose step never started"),
    ("a green build can't be explained", 'need(made or b["status"] != "SUCCESS"', 'need(b["status"] != "SUCCESS"', "a green build explained with its digest"),
    ("a log needs no name", 'need(b["id"] in log', "need(True", "another build's log"),
    ("another build's digest counts", 'need(b["id"] in log', "need(True", "another build's log with another digest"),
    ("two digests in a log", "need(len(made) <= 1 and", "need(", "the log shows two digests"),
    ("a cut digest", "all(re.fullmatch(DIGEST, d) for d in made)", "True", "the log cuts a digest"),
    ("a cut digest isn't seen", "(sha256:[0-9a-f]*)", "(sha256:[0-9a-f]{64})", "the log cuts a digest"),
    ("a digest cut at its start isn't seen", "(sha256:[0-9a-f]*)", "(sha256:[0-9a-f]+)", "the log cuts a digest at its start"),
    ("BuildKit's line isn't read", "exporting manifest (", "exporting a manifest (", "the log shows a digest, the explanation none"),
    ("a config is a manifest", "exporting manifest (", "exporting (?:manifest|config) (", "a failed build, explained"),
    ("a digest without a log", 'need(said["digest"] is None, f"{name} gives', 'need(True, f"{name} gives', "a digest that the log doesn't show"),
    ("no end is needed", '("Starting", "Finished")', '("Starting",)', "a log without its end"),
    ("no start is needed", '("Starting", "Finished")', '("Finished",)', "a log without its start"),
    ("any step's end", 'Step #{at} - \\\\?"image\\\\?"', "Step #[0-9]", "only the end of another step"),
    ("a log as entries", '\\\\?"image\\\\?"', '"image"', "a log as Cloud Logging's entries"),
    ("no step ever waits", 'step.get("status") == "QUEUED"', "False", "the step image never started"),
    ("a waiting step may have a time", ' and "timing" not in step', "", "it never started, but has a time"),
    ("no time is enough", 'step.get("status") == "QUEUED" and', "True and", "the list doesn't say whether it started"),
    ("a cancelled step never started", 'step.get("status") == "QUEUED"', 'step.get("status") != "SUCCESS"', "it was cancelled, and only words say so"),
    ("a build without a start needs a log", '"startTime" not in b or', "", "a build that expired in the queue, explained"),
    ("never started, with a digest", 'need(not made and said["digest"] is None', "need(not made", "it never started, but has a digest"),
    ("never started, with a digest in the log", 'need(not made and said["digest"] is None', 'need(said["digest"] is None', "it never started, but the log shows a digest"),
    ("any steps", "need(found in KNOWN", "need(True", "no build if there was one before"),
    ("any steps, with a second build", "need(found in KNOWN", "need(True", "a second build"),
    ("any steps, with a cache", "need(found in KNOWN", "need(True", "a cache in quotes"),
    ("one more step is fine", '"steps": steps}', '"steps": [x for x in steps if x.get("id") != "more"]}', "a second build as args"),
    ("a build may have no steps", "need(isinstance(steps, list) and steps and all(", "steps = steps or []; need(all(", "a build without steps"),
    ("odd YAML stops the program", "yaml.YAMLError, TypeError,", "TypeError,", "a build file that isn't YAML"),
    ("a date stops the program", "yaml.YAMLError, TypeError,", "yaml.YAMLError,", "a step that is a date"),
    ("no steps stop the program", "TypeError, KeyError,", "TypeError,", "a build file without the field steps"),
    ("a loop stops the program", "KeyError, ValueError, RecursionError", "KeyError, RecursionError", "steps that hold themselves"),
]


STOPS = {("no limit is fine", "TypeError"), ("a command of any type", "TypeError"), ("odd YAML stops the program", "ParserError"),
         ("a build that never started stops the program", "KeyError"), ("a record without a start", "TypeError"), ("odd JSON stops the program", "RecursionError"),
         ("the calendar's edge stops the program", "OverflowError"), ("a date stops the program", "TypeError"), ("no steps stop the program", "KeyError"),
         ("a loop stops the program", "ValueError"), ("options stop the program", "AttributeError")}


@pytest.mark.parametrize("why, old, new, name", BREAKS, ids=[b[0] for b in BREAKS])
def test_a_broken_rule_is_noticed(why, old, new, name):
    assert SOURCE.count(old) >= 1 and as_expected(name)
    broken = module(SOURCE.replace(old, new))
    try:
        noticed = not as_expected(name, broken)
    except (TypeError, KeyError, ValueError, RecursionError, AttributeError, OverflowError, yaml.YAMLError) as e:
        noticed = (why, type(e).__name__) in STOPS      # the broken program stopped, and this is how
    assert noticed
