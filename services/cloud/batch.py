"""Google Batch behind the interfaces of the coordinator and the watchdog (plan section 2c; P-0.10, P-0.11, P-0.13; T0-11X).

    Batch(ask, project, region)     create, get, jobs and cancel, as reservations.py describes them
    Tasks(ask, project, region)     events and attempts, as submission.py and watchdog.py describe them

`ask(method, url, query, body)` is call.py's: one request, never repeated. It raises Missing, Exists, Transient or Refused, each with .status
and .reason, Google's own word for the error. Here they become what reservations.py expects:

    None            only if Google itself says NOT_FOUND. A 404 without that word can be a wrong address, and proves nothing
    AlreadyExists   Google says ALREADY_EXISTS
    Rejected        Google says no to a create, in its own words: only then is the money released at once
    Unavailable     everything else: no answer, one that can't be read, or a part of a list that is missing

**A job outside our region** gets the name REGION/NAME. No reservation has such a name, so the watchdog treats it as unregistered, and
cancel() finds the right one. Under its bare name a foreign rsv-<id> would have the job of that reservation cancelled in its place.

An attempt starts when its task is RUNNING. The time before that is counted only if it fails before it runs: Batch may assign a task to a VM on
which another one still runs. The watchdog sees the VMs themselves every 5 minutes, and vm_overhead stands for the rest. What the record leaves open is
counted long, never short:
  - a task that is RUNNING without an event that says so counts from its newest event, or else from the job's creation
  - an attempt of which only the end is on record counts from the end before it, or else from the job's creation. It may never have had a VM
  - an attempt without an end counts until now, or, once the job has ended, until the job's newest event

Google's pages, read on 30 Dec 2026, below https://docs.cloud.google.com/batch/docs/: reference/rest/v1/projects.locations.jobs with create, get,
list and cancel, and projects.locations.jobs.taskGroups.tasks with list; view-jobs-tasks (the one task group is called group0, and tasks count from
0); troubleshooting (exit codes from 50001, and an event's text); locations. The fields also from
https://batch.googleapis.com/$discovery/rest?version=v1.

Only a real job can show:
  - that the location "-" lists the jobs of every region. No page of the API says so; `gcloud batch jobs list` does it without a location. If Google
    refuses it, every run of the watchdog fails, and no new job starts
  - that batch.jobs.delete is enough to cancel. No page names the permission (infra/projects/config.json)
  - what cancelling a job that has just ended is answered with. Here it is an error, and the next run sees that the job has ended
  - whether an event's text names the VM ("on zones/ZONE/instances/INSTANCE_ID", as on the page troubleshooting). Then attempts could be matched
    with the VMs, which watchdog.py doesn't do yet
  - whether a lost VM leaves an event, with 50002, and how long after it was lost; whether each retry has a RUNNING of its own
  - whether a task's events are in the order of their times, and whether all of them are kept
  - whether a cancelled job's tasks get an event for their end"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Callable, Iterator

from services.coordinator.reservations import FINAL, AlreadyExists, Job, Rejected, Unavailable
from services.task.gcs import Refused
from services.task.storage import Exists, Missing
from services.watchdog.watchdog import Attempt

HOST = "https://batch.googleapis.com/v1/"
PAGE = 100                                  # jobs or tasks in one answer; our choice. A job comes with its whole specification
GROUP = "group0"                            # what Batch calls the only task group of a job
NAME = r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?"                  # Batch's rule for a job ID
ENDS = ("SUCCEEDED", "FAILED")


def pages(ask_page: Callable[[str | None], dict]) -> Iterator[dict]:
    """Every page of a list. ask_page(token) gives one. A token that comes again would never end, so it is an error."""
    token, seen = None, set()
    while True:
        page = ask_page(token)
        if not isinstance(page, dict):
            raise ValueError("a page of the list has another form")
        yield page
        token = page.get("nextPageToken") or None
        if token is None:
            return
        if not isinstance(token, str) or token in seen:
            raise ValueError("the list's next page has another form, or came before")
        seen.add(token)


def items(page: dict, name: str) -> list[dict]:
    """The page's entries. Google leaves the field out if there are none."""
    found = page.get(name) or []
    if not isinstance(found, list) or not all(isinstance(x, dict) for x in found):
        raise ValueError(f"{name} has another form")
    return found


def instant(text: Any) -> dt.datetime:
    """Google's time, with up to nine digits after the second, of which Python keeps six."""
    at = dt.datetime.fromisoformat(text) if isinstance(text, str) else None
    if at is None or at.tzinfo is None:
        raise ValueError("not a time with a time zone")
    return at


def _reason(e: Exception) -> str:
    return getattr(e, "reason", "") or ""


class _Client:
    def __init__(self, ask: Callable[..., Any], project: str, region: str):
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project) or not re.fullmatch(r"[a-z]+-[a-z]+[0-9]+", region):
            raise ValueError("not a project and a region")
        self._ask, self.region = ask, region
        self._at = f"projects/{project}/locations/"

    def _path(self, name: str) -> str:
        """The resource name of a job that is called NAME, or REGION/NAME outside our region."""
        m = re.fullmatch(rf"(?:([a-z]+-[a-z]+[0-9]+)/)?({NAME})", name)
        if m is None:
            raise Unavailable("not the name of a Batch job")
        return f"{self._at}{m[1] or self.region}/jobs/{m[2]}"

    def _request(self, what: str, *request) -> dict:
        """One answer of Google's. Missing passes; every other failure is Unavailable."""
        try:
            answer = self._ask(*request)
        except Missing:
            raise
        except Exception as e:
            raise Unavailable(f"{what}: {type(e).__name__} {_reason(e)}".rstrip()) from None
        if not isinstance(answer, dict):
            raise Unavailable(f"{what}: the answer has another form")
        return answer

    def _all(self, what: str, url: str, field: str) -> list[dict]:
        """Every entry on every page. A place that Google couldn't reach makes the list incomplete, and so do an error and a 404."""
        out: list[dict] = []
        try:
            for page in pages(lambda token: self._request(what, "GET", url, {"pageSize": PAGE, **({"pageToken": token} if token else {})})):
                if page.get("unreachable"):
                    raise ValueError("Google couldn't reach every place")
                out += items(page, field)
        except (Missing, ValueError) as e:
            raise Unavailable(f"{what}: {type(e).__name__} {e}") from None
        return out

    def _job(self, x: dict) -> Job:
        try:
            place = re.fullmatch(rf"projects/[^/]+/locations/([a-z0-9-]+)/jobs/({NAME})", x["name"])
            uid, state = x["uid"], (x.get("status") or {}).get("state", "STATE_UNSPECIFIED")
            if place is None or not isinstance(uid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", uid) or not isinstance(state, str):
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError):
            raise Unavailable("a job in Batch's answer has another form") from None
        return Job(place[2] if place[1] == self.region else f"{place[1]}/{place[2]}", uid, state)

    def _whole(self, name: str) -> dict | None:
        """Google's Job resource, or None if Google says that there is none."""
        try:
            x = self._request(f"reading {name}", "GET", HOST + self._path(name))
        except Missing as e:
            if _reason(e) != "NOT_FOUND":
                raise Unavailable(f"reading {name}: a 404 that isn't Batch's own") from None
            return None
        if self._job(x).name != name:
            raise Unavailable(f"reading {name}: Batch answered with another job")
        return x


class Batch(_Client):
    def create(self, name: str, spec: dict) -> str:
        """`spec` is render.batch_request()'s. The name in it is the only thing that keeps a second job from being made."""
        if spec["jobId"] != name or spec["parent"] != self._at + self.region or not re.fullmatch(NAME, name):
            raise ValueError("the request is for another job, project or region")          # nothing was sent, and nothing is released
        try:
            made = self._ask("POST", f"{HOST}{spec['parent']}/jobs", {"jobId": name}, spec["job"])
        except Exists as e:
            if _reason(e) == "ALREADY_EXISTS":
                raise AlreadyExists(name) from None
            raise Unavailable(f"creating {name}: 409 {_reason(e)}") from None
        except (Refused, Missing) as e:
            if getattr(e, "status", None) in (400, 401, 403, 404) and _reason(e):
                raise Rejected(f"{name}: {_reason(e)}") from None
            raise Unavailable(f"creating {name}: an answer that isn't Batch's own") from None
        except Exception as e:
            raise Unavailable(f"creating {name}: {type(e).__name__} {_reason(e)}".rstrip()) from None
        if not isinstance(made, dict) or (job := self._job(made)).name != name:
            raise Unavailable(f"creating {name}: Batch answered with another job")
        return job.uid

    def get(self, name: str) -> Job | None:
        x = self._whole(name)
        return None if x is None else self._job(x)

    def jobs(self) -> list[Job]:
        """Every job of the project, in every region: nobody else would notice one that was started elsewhere."""
        return [self._job(x) for x in self._all("listing the jobs", f"{HOST}{self._at}-/jobs", "jobs")]

    def cancel(self, name: str) -> None:
        """Returns once Google has accepted it. The job is gone when it is CANCELLED."""
        try:
            started = self._request(f"cancelling {name}", "POST", f"{HOST}{self._path(name)}:cancel", {}, {})
        except Missing as e:
            raise Unavailable(f"cancelling {name}: there is no such job {_reason(e)}".rstrip()) from None
        if started.get("error"):
            raise Unavailable(f"cancelling {name}: Google's operation failed")


class Tasks(_Client):
    def _tasks(self, name: str) -> dict[int, dict]:
        """{index: TaskStatus} of all tasks that Batch lists."""
        out: dict[int, dict] = {}
        for x in self._all(f"listing the tasks of {name}", f"{HOST}{self._path(name)}/taskGroups/{GROUP}/tasks", "tasks"):
            job, _, index = str(x.get("name")).partition(f"/taskGroups/{GROUP}/tasks/")
            m = re.fullmatch(r"(0|[1-9][0-9]*)", index) if job.endswith(f"/jobs/{name.split('/')[-1]}") else None
            status = x.get("status") or {}
            if m is None or not isinstance(status, dict) or out.setdefault(int(m[1]), status) is not status:
                raise Unavailable(f"a task of {name} has another form, or is there twice")
            try:
                items(status, "statusEvents")
            except ValueError:
                raise Unavailable(f"the events of a task of {name} have another form") from None
        return out

    def events(self, name: str, task_count: int) -> list:
        """Google's events of each task, unchanged and in Google's order. [] for a task that a complete list doesn't have."""
        found = self._tasks(name)
        if any(i >= task_count for i in found):
            raise Unavailable(f"{name} has more tasks than its definition")
        return [items(found.get(i, {}), "statusEvents") for i in range(task_count)]

    def attempts(self, job: Job) -> list[Attempt]:
        """Every attempt of every task, by Batch's record."""
        found = self._tasks(job.name)
        resource: list[dict] = []

        def whole() -> dict:
            if not resource:
                if (x := self._whole(job.name)) is None:
                    raise ValueError("the job isn't there any more")
                resource.append(x)
            return resource[0]
        out = []
        try:
            for i in sorted(found):
                for started, ended in self._runs(found[i], lambda: instant(whole()["createTime"])):
                    if ended is None and job.state in FINAL:                                # nothing of it runs any more
                        x = whole()
                        ended = max([instant(e["eventTime"]) for e in items(x["status"], "statusEvents")] or [instant(x["updateTime"])])
                        ended = max(started, ended)
                    out.append(Attempt(started, ended))
        except (ValueError, KeyError, TypeError):
            raise Unavailable(f"Batch's record of the attempts of {job.name} has another form") from None
        return out

    @staticmethod
    def _runs(status: dict, created: Callable[[], dt.datetime]) -> list[tuple]:
        """[(start, end or None)] of one task."""
        steps = [(instant(e.get("eventTime")), e["taskState"]) for e in items(status, "statusEvents") if e.get("taskState")]
        steps.sort(key=lambda x: x[0])                      # events of the same moment stay in Google's order
        out: list[tuple] = []
        running: dt.datetime | None = None
        assigned: dt.datetime | None = None
        last: dt.datetime | None = None                     # the newest end
        for at, state in steps:
            if state == "RUNNING":
                if running:                                 # its VM was lost, and nothing says when: until the next one started, at most
                    out.append((running, at))
                running = at
            elif state == "ASSIGNED":
                assigned = at
            elif state in ENDS:
                out.append((running or assigned or last or min(created(), at), at))         # it can fail before it runs, on a VM that never reported
                running, assigned, last = None, None, at
        if running is None and status.get("state") == "RUNNING":
            running = steps[-1][0] if steps else created()
        return out + ([(running, None)] if running else [])
