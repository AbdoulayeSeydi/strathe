"""Batch's logs of one job, through our log view, behind the coordinator's interface (plan section 2c, A-103 h; T0-11X).

    Logs(ask, project, location, bucket, view, reserved_at(store))      location, bucket and view from `logs` in infra/projects/config.json
        entries(job_uid)    Google's LogEntry of the job, oldest first, one page at a time
        written(job_uid)    their bytes. It raises Gone if some may have been deleted by now

`ask(method, url, query, body)` is call.py's: one request, never repeated. Its errors pass unchanged. If a page fails, entries() raises in the middle of
the list, so nobody takes the first part for all of it.

**written() counts the entries that the view shows**, each as the JSON that Google gives, names and labels included. It doesn't read the ingestion
metric, which submission.py names: the coordinator has no right to read metrics (monitoring.timeSeries.list), and Google's page gives
logging.googleapis.com/byte_count only the labels `log` and `severity`, none for a job. Google charges for "the actual size of the log entries prior to
indexing" and doesn't say how it is measured. The JSON spells out every name, so it should be more, but that isn't proved.

Google deletes an entry 30 days after it came (the bucket's default; nothing of ours changes it). What is gone looks like what never was, and the sum
would be too small without anybody noticing. So written() needs the job's reservation, before which it can't have logged anything, and gives a number only
until a day before the oldest entry could go. That is stricter than counting from the job's end. After it, a person has to say what the logs cost.

Google allows 60 of these requests a minute for the whole project. So the pages of one Logs are at least PAUSE apart, across jobs too.

Google's pages, read on 30 Dec 2026: https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/entries/list (a page can be empty although another
follows; logging.views.access is enough for a view), https://docs.cloud.google.com/logging/quotas, https://docs.cloud.google.com/batch/docs/analyze-job-using-logs
(labels.job_uid), https://docs.cloud.google.com/monitoring/api/metrics_gcp_i_o and https://cloud.google.com/products/observability/pricing.

Only a real job can show:
  - that every entry of both logs has the label job_uid, the agent's too. One without it would be missing here, and nothing would say so. To compare: the
    view's entries of a time in which only one job ran
  - how long the answers are: 1,000 entries of the largest size, 256 KiB, would be more than call.py takes (64 MiB)
  - how late an entry can come: log_file() takes what is there when the job's VMs are gone
  - how far written() is from what Google charges: the project's byte_count over a day with one job"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from typing import Any, Callable, Iterator

from services.cloud.batch import items, pages
from services.coordinator.submission import BATCH_LOGS
from services.task.gcs import Refused

URL = "https://logging.googleapis.com/v2/entries:list"
PAGE = 1000                                 # entries in one answer; our choice
KEPT, MARGIN = dt.timedelta(days=30), dt.timedelta(days=1)            # the second is our choice
PAUSE = 1.5                                 # seconds between two requests, so 40 a minute at most; our choice


class Gone(Exception):
    """Some of the job's entries may have been deleted, so nobody can say how many there were."""


def reserved_at(store) -> Callable[[str], dt.datetime]:
    """When the reservation was made that a job or a finalization with this UID belongs to."""
    def of(job_uid: str) -> dt.datetime:
        found = [r["reserved_at"] for r in store.run(lambda tx: tx.list("reservations")).values() if job_uid in (r["uid"], r["fin_uid"])]
        if len(found) != 1:
            raise Refused(f"{len(found)} reservations have this Batch job")
        return dt.datetime.fromisoformat(found[0])
    return of


class Logs:
    def __init__(self, ask: Callable[..., Any], project: str, location: str, bucket: str, view: str, since: Callable[[str], dt.datetime],
                 now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        if not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", x) for x in (project, location, bucket, view)):
            raise ValueError("not the name of a log view")
        self._ask, self._clock, self._sleep, self._last = ask, clock, sleep, -PAUSE
        self._since, self._now = since, now
        self._view = f"projects/{project}/locations/{location}/buckets/{bucket}/views/{view}"
        self._logs = {f"projects/{project}/logs/{x}" for x in BATCH_LOGS}

    def _page(self, body: dict) -> dict:
        now = self._clock()
        if (wait := self._last + PAUSE - now) > 0:
            self._sleep(wait)
            now += wait
        self._last = now
        return self._ask("POST", URL, {}, body)

    def entries(self, job_uid: str) -> Iterator[dict]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", job_uid):                  # it stands in the filter
            raise ValueError("not the UID of a Batch job")
        names = " OR ".join(f'"{x}"' for x in sorted(self._logs))
        body = {"resourceNames": [self._view], "filter": f'logName=({names}) AND labels.job_uid="{job_uid}"', "orderBy": "timestamp asc", "pageSize": PAGE}
        try:
            for page in pages(lambda token: self._page({**body, **({"pageToken": token} if token else {})})):
                for x in items(page, "entries"):
                    if x.get("logName") not in self._logs or (x.get("labels") or {}).get("job_uid") != job_uid:
                        raise ValueError("an entry of another job or log")
                    yield x
        except (ValueError, TypeError, AttributeError) as e:
            raise Refused(f"Cloud Logging's answer has another form: {e}") from None

    def written(self, job_uid: str) -> int:
        since = self._since(job_uid)
        size = sum(len(json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")) for x in self.entries(job_uid))
        if self._now() - since > KEPT - MARGIN:             # asked afterwards: reading takes time too
            raise Gone(f"Cloud Logging keeps entries for {KEPT.days} days, and the job was reserved on {since.date()}")
        return size
