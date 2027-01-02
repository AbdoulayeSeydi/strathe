"""What Google's billing export shows of one project (plan section 2c, A-062, A-104): submission.Billing.

    read() -> (reservations.Bill, until when the newest usage lasted that the export shows)

One query with BigQuery's jobs.query, which answers with one row for each job_id and one for all the rest. Whatever isn't complete is an error and
never a smaller bill: a query that isn't over in time, a second page, another currency, a row of another form, or no row at all.

- **All of the project's cost is in it, since the export began,** and none is taken off for credits: the trial's credit would make each cost 0. The
  allowance is one for the whole trial (decision #17), so no date limits the query. The exact sum is made by BigQuery as NUMERIC, because the
  column is a binary fraction.
- **A sum below zero counts as 0.** Google corrects costs with negative rows. For a job that takes less off the remainder, which is the safe side.
- **What it costs:** Google charges at least 10 MB for each query and gives 1 TiB a month (plan section 2c, read 27 Dec 2026). A query may read at most
  MAX_BYTES, otherwise BigQuery refuses it without a charge. With one every 5 minutes, which is the most that the timer asks for, both projects
  together stay below 0.9 TiB in 31 days. The export's own size limits it further.

The table's name holds the number of the billing account, so it comes from the deployment and is in no file in Git. It is in no error either.

Pages, read on 30 Dec 2026, below https://docs.cloud.google.com/: bigquery/docs/reference/rest/v2/jobs/query, .../QueryParameter,
billing/docs/how-to/export-data-bigquery-tables/standard-usage (the columns) and billing/docs/how-to/bq-examples (the cost before credits).
Only the real export can show:
- the form of a row, {"f": [{"v": ...}]}: the page names f and v and doesn't write it out. Any other form is an error here;
- that Batch's label job_id is on the rows of a job's VMs and disks, and how late they come. The page says "within a day", and sometimes later;
- that the export and the right to query it are there. infra/projects/config.json doesn't have them yet."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from services.coordinator.reservations import Bill
from services.task.gcs import Refused
from services.task.storage import Transient

URL = "https://bigquery.googleapis.com/bigquery/v2/projects/{}/queries"
TABLE = r"[a-z][a-z0-9-]{4,28}[a-z0-9]\.[A-Za-z0-9_]{1,200}\.gcp_billing_export_v1_[0-9A-F]{6}_[0-9A-F]{6}_[0-9A-F]{6}"
MAX_BYTES = 50 * 2**20
LABEL = "job_id"                                        # services/coordinator/render.py puts the definition's labels on the VMs and disks
QUERY = """SELECT job, CAST(SUM(CAST(cost AS NUMERIC)) AS STRING), COUNTIF(currency IS NULL OR currency != 'USD'), COUNTIF(cost IS NULL),
  FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%SZ', MAX(usage_end_time), 'UTC')
FROM (SELECT cost, currency, usage_end_time, (SELECT MAX(l.value) FROM UNNEST(labels) AS l WHERE l.key = @label) AS job FROM `{}` WHERE project.id = @project)
GROUP BY job"""


def _text(name: str, value: str) -> dict:
    return {"name": name, "parameterType": {"type": "STRING"}, "parameterValue": {"value": value}}


def _another_form() -> Refused:
    return Refused("the bill: BigQuery's answer has another form")


def _row(row) -> tuple[str | None, Decimal, dt.datetime]:
    try:
        job, usd, foreign, empty, newest = (x["v"] for x in row["f"])
        if (foreign, empty) != ("0", "0"):
            raise Refused("the bill: a row has no cost, or isn't in US dollars")
        if not (job is None or isinstance(job, str)) or not re.fullmatch(r"-?\d+(\.\d+)?", usd, re.ASCII) or not re.fullmatch(r"[0-9T:-]{19}Z", newest):
            raise ValueError
        return job, Decimal(usd), dt.datetime.fromisoformat(newest)
    except (ValueError, KeyError, TypeError, InvalidOperation):
        raise _another_form() from None


def _usd(x: Decimal) -> str:
    return format(max(x, Decimal(0)), "f")


class Billing:
    """`table` is PROJECT.DATASET.TABLE, `region` that of its dataset. `limit` is the time limit of `ask`."""
    def __init__(self, ask: Callable[..., Any], project: str, table: str, region: str, limit: dt.timedelta, clock: Callable[[], dt.datetime]):
        if not re.fullmatch(TABLE, table):
            raise ValueError("the billing export: its table isn't PROJECT.DATASET.gcp_billing_export_v1_<billing account>")
        self._ask, self._project, self._clock = ask, project, clock
        self._query = {"query": QUERY.format(table), "useLegacySql": False, "parameterMode": "NAMED", "location": region, "maximumBytesBilled": str(MAX_BYTES),
                       "timeoutMs": int(limit.total_seconds() * 750),       # three quarters of the limit, so that BigQuery's "not yet" still arrives
                       "queryParameters": [_text("label", LABEL), _text("project", project)]}

    def read(self) -> tuple[Bill, dt.datetime]:
        read_at = self._clock()                         # before the query: what comes in later isn't in this bill
        a = self._ask("POST", URL.format(self._project), {}, dict(self._query))
        if not isinstance(a, dict) or type(a.get("jobComplete")) is not bool:
            raise _another_form()
        if not a["jobComplete"]:
            raise Transient("the bill: the query isn't over yet")
        rows = a.get("rows", [])
        if a.get("errors") or a.get("pageToken") or not isinstance(rows, list) or a.get("totalRows") != str(len(rows)):
            raise Refused("the bill: BigQuery's answer isn't complete")
        if not rows:
            raise Refused("the bill: the export has nothing of this project")
        found = [_row(x) for x in rows]
        if len({job for job, _, _ in found}) < len(found):
            raise _another_form()
        total = sum((usd for _, usd, _ in found), Decimal(0))
        return Bill(_usd(total), {job: _usd(usd) for job, usd, _ in found if job}, read_at), max(newest for _, _, newest in found)
