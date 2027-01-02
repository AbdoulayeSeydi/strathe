"""T0-11V: the bill from Google's export (A-062, A-104). BigQuery is a stand-in that carries out what our query says, in Python, on made-up rows. So
this shows what we take from an answer, and not that BigQuery accepts the query: no P-check is claimed. BREAKS, at the end, breaks each rule."""
import datetime as dt
import random
import re
import sys
import types
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]
from services.coordinator import cost  # noqa: E402
from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Transient  # noqa: E402

SOURCE = (ROOT / "services" / "cloud" / "billing.py").read_text(encoding="utf-8")
START, MIN = dt.datetime(2027, 1, 10, 12, tzinfo=dt.timezone.utc), dt.timedelta(minutes=1)
TABLE = "strathe-ci.billing_export.gcp_billing_export_v1_01ABCD_234567_89EF01"      # a made-up number


def module(source):
    m: Any = types.ModuleType("billing_under_test")
    exec(compile(source, "billing.py", "exec"), m.__dict__)
    return m


m = module(SOURCE)


def row(usd, job=None, project="strathe-ci", hours=0.0, currency="USD", **labels):
    """One row of the export, by Google's page: `labels` is a list, `cost` a binary fraction before credits."""
    named = ({"job_id": job} if job is not None else {}) | labels
    return {"project": {"id": project}, "cost": usd, "currency": currency, "usage_end_time": START + dt.timedelta(hours=hours), "credits": [{"amount": -usd if usd else 0}],
            "labels": [{"key": k, "value": x} for k, x in named.items()]}


class BigQuery:
    """`answer` changes what it says."""
    def __init__(self, rows, answer=lambda a: a):
        self.rows, self.answer, self.asked, self.now = rows, answer, [], START

    def ask(self, method, url, query, body):
        self.asked.append((method, url, query, body))
        self.now += MIN
        assert body["useLegacySql"] is False and body["parameterMode"] == "NAMED"
        given = {p["name"]: p["parameterValue"]["value"] for p in body["queryParameters"] if p["parameterType"] == {"type": "STRING"}}
        assert set(re.findall(r"@(\w+)", body["query"])) == set(given)
        groups: dict = {}
        for r in self.rows:
            if r["project"]["id"] == given["project"]:
                groups.setdefault(max((x["value"] for x in r["labels"] if x["key"] == given["label"]), default=None), []).append(r)
        out = []
        for job, rows in groups.items():
            exact = sum((Decimal(r["cost"]).quantize(Decimal("1e-9"), ROUND_HALF_UP) for r in rows if r["cost"] is not None), Decimal(0))
            newest = max(r["usage_end_time"] for r in rows)
            out.append({"f": [{"v": x} for x in (job, format(exact.normalize(), "f"), str(sum(r["currency"] != "USD" for r in rows)), str(sum(r["cost"] is None for r in rows)), f"{newest:%Y-%m-%dT%H:%M:%SZ}")]})
        return self.answer({"jobComplete": True, "totalRows": str(len(out)), **({"rows": out} if out else {})})

    def read(self, project="strathe-ci"):
        return m.Billing(self.ask, project, TABLE, "us-central1", MIN, lambda: self.now).read()


def test_the_query():
    """Its text is compared whole, because no BigQuery reads it here: a change needs a look at Google's pages."""
    b = BigQuery([row(1.0)])
    b.read()
    ((method, url, query, body),) = b.asked
    assert (method, url, query) == ("POST", "https://bigquery.googleapis.com/bigquery/v2/projects/strathe-ci/queries", {})
    text = " ".join(body.pop("query").split())
    assert text == ("SELECT job, CAST(SUM(CAST(cost AS NUMERIC)) AS STRING), COUNTIF(currency IS NULL OR currency != 'USD'), COUNTIF(cost IS NULL), "
                    "FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%SZ', MAX(usage_end_time), 'UTC') FROM (SELECT cost, currency, usage_end_time, "
                    "(SELECT MAX(l.value) FROM UNNEST(labels) AS l WHERE l.key = @label) AS job "
                    "FROM `strathe-ci.billing_export.gcp_billing_export_v1_01ABCD_234567_89EF01` WHERE project.id = @project) GROUP BY job")
    assert body == {"useLegacySql": False, "parameterMode": "NAMED", "location": "us-central1", "maximumBytesBilled": "52428800", "timeoutMs": 45000, "queryParameters": [
        {"name": "label", "parameterType": {"type": "STRING"}, "parameterValue": {"value": "job_id"}}, {"name": "project", "parameterType": {"type": "STRING"}, "parameterValue": {"value": "strathe-ci"}}]}
    assert 2 * 31 * 24 * 12 * 52428800 < 0.9 * 2**40       # both projects, every 5 minutes for a month


def test_the_label_is_the_one_on_the_vms():
    source = (ROOT / "services" / "coordinator" / "render.py").read_text(encoding="utf-8")
    assert source.count('"labels": dict(d["labels"])') == 2 and '["labels"]["job_id"]' in source and m.LABEL == "job_id"


def test_a_bill():
    b = BigQuery([row(1.25, "job-1", hours=1), row(0.1, "job-1", tier="t1"), row(0.2, "job-2"), row(3.0, hours=2.5), row(0.5, other="job-1"), row(99.0, "job-1", project="strathe-studies", hours=9), row(0.0, "job-3")])
    bill, newest = b.read()
    assert (bill.total, bill.read_at, newest) == ("5.05", START, START + dt.timedelta(hours=2.5))         # read_at: before the query
    assert bill.jobs == {"job-1": "1.35", "job-2": "0.2", "job-3": "0"}
    assert cost.money(bill.total) == Fraction("5.05")   # the form that reservations.compare() takes


def test_random_bills():
    """Against the exact sum of the rows, each at 9 decimals: 200 bills of 1 to 60 rows, some of them corrections below zero."""
    rng = random.Random(1)
    below = 0
    for _ in range(200):
        rows = [row(rng.uniform(-1, 3) * 10 ** rng.randrange(-6, 3), rng.choice([None, "a", "b", "c", ""]), rng.choice(["strathe-ci", "strathe-ci", "strathe-studies"]), rng.randrange(-900, 1)) for _ in range(rng.randrange(1, 61))]
        mine = [r for r in rows if r["project"]["id"] == "strathe-ci"]
        if not mine:
            continue
        bill, newest = BigQuery(rows).read()

        def total(chosen):
            return sum((Fraction(Decimal(r["cost"]).quantize(Decimal("1e-9"), ROUND_HALF_UP)) for r in chosen), Fraction(0))
        jobs = {x["labels"][0]["value"] for x in mine if x["labels"]} - {""}
        each = {j: total(r for r in mine if r["labels"] and r["labels"][0]["value"] == j) for j in jobs}
        below += any(x < 0 for x in each.values())
        assert Fraction(bill.total) == max(total(mine), 0) and {j: Fraction(x) for j, x in bill.jobs.items()} == {j: max(x, Fraction(0)) for j, x in each.items()}
        assert newest == max(r["usage_end_time"] for r in mine)
        cost.money(bill.total), [cost.money(x) for x in bill.jobs.values()]
    assert below > 20


def test_what_isnt_complete():
    rows = [row(1.0, "a"), row(2.0)]
    for change, kind in (({"jobComplete": False}, Transient), ({"jobComplete": None}, Refused), ({"jobComplete": "true"}, Refused), ({"pageToken": "x"}, Refused), ({"totalRows": "3"}, Refused), ({"totalRows": None}, Refused), ({"errors": [{"reason": "x"}]}, Refused),
                         ({"rows": None}, Refused), ({"rows": []}, Refused), ({"rows": [], "totalRows": "0"}, Refused)):
        with pytest.raises(kind) as e:
            BigQuery(rows, lambda a, change=change: {**a, **change}).read()
        assert type(e.value) is kind and "01ABCD" not in str(e.value)
    with pytest.raises(Refused):
        BigQuery(rows, lambda a: []).read()
    with pytest.raises(Refused, match="nothing of this project"):
        BigQuery(rows).read("strathe-studies")
    assert BigQuery(rows, lambda a: {**a, "errors": []}).read()


def test_rows_that_arent_right():
    good = ["a", "1.5", "0", "0", "2027-01-10T12:00:00Z"]
    for i, x in ((0, 1), (1, None), (1, "1e3"), (1, "NaN"), (1, 1.5), (1, ""), (1, "1,5"), (2, "1"), (2, None), (2, 0), (3, "1"), (4, None), (4, "2027-01-10T12:00:00"), (4, "2027-01-10 12:00:00Z"), (4, "2027-13-10T12:00:00Z")):
        cells = [{"v": x if i == j else y} for j, y in enumerate(good)]
        with pytest.raises(Refused):
            BigQuery([row(1.0)], lambda a, cells=cells: {**a, "rows": [{"f": cells}]}).read()
    for wrong in ({}, None, {"f": None}, {"f": [{"v": x} for x in good[:4]]}, {"f": [{"v": x} for x in [*good, "x"]]}, {"f": [{"x": x} for x in good]}, good):
        with pytest.raises(Refused):
            BigQuery([row(1.0)], lambda a, wrong=wrong: {**a, "rows": [wrong]}).read()
    twice = {"f": [{"v": x} for x in good]}
    with pytest.raises(Refused):
        BigQuery([row(1.0)], lambda a: {**a, "rows": [twice, twice], "totalRows": "2"}).read()


def test_another_currency_and_a_row_without_a_cost():
    for wrong in (row(1.0, currency="CAD"), row(1.0, "a", currency="EUR"), row(None)):
        with pytest.raises(Refused, match="US dollars"):
            BigQuery([row(1.0), wrong]).read()


def test_an_error_of_the_request_passes():
    for error in (Transient("x"), Refused("x")):
        def ask(*_, error=error):
            raise error
        with pytest.raises(type(error)):
            m.Billing(ask, "strathe-ci", TABLE, "us-central1", MIN, lambda: START).read()


def test_the_name_of_the_table():
    """It goes into the query's text, so nothing else may."""
    for table in ("", "x", TABLE.lower().replace("v1_", "v1_x"), TABLE + "`", TABLE + " ", TABLE + "\n", "a`b." + TABLE, TABLE.replace("strathe-ci.", ""), TABLE.replace("_v1_", "_resource_v1_")):
        with pytest.raises(ValueError) as e:
            m.Billing(None, "strathe-ci", table, "us-central1", MIN, None)
        assert "01ABCD" not in str(e.value)


def test_no_billing_account_in_the_files():
    for name in ("services/cloud/billing.py", "services/coordinator/service.py", "services/coordinator/settings.json"):
        assert not re.search(r"[0-9A-F]{6}[-_][0-9A-F]{6}[-_][0-9A-F]{6}", (ROOT / name).read_text(encoding="utf-8")), name


forms = [test_rows_that_arent_right]
BREAKS: list = [
    ("read_at = self._clock()                         #", "read_at = self._clock() + dt.timedelta(seconds=60) #", [test_a_bill]),
    ('        if not a["jobComplete"]:\n            raise Transient("the bill: the query isn\'t over yet")\n', "", [test_what_isnt_complete]),
    ('raise Transient("the bill: the query isn\'t over yet")', 'raise Refused("the bill: the query isn\'t over yet")', [test_what_isnt_complete]),
    (' or type(a.get("jobComplete")) is not bool:', ":", [test_what_isnt_complete]),
    ('if a.get("errors") or ', "if ", [test_what_isnt_complete]),
    ('or a.get("pageToken") ', "", [test_what_isnt_complete]),
    (' or a.get("totalRows") != str(len(rows))', "", [test_what_isnt_complete]),
    ('        if not rows:\n            raise Refused("the bill: the export has nothing of this project")\n', "        if not rows:\n            return Bill('0', {}, read_at), read_at\n", [test_what_isnt_complete]),
    ('if (foreign, empty) != ("0", "0"):', 'if foreign != "0":', [test_another_currency_and_a_row_without_a_cost]),
    ('if (foreign, empty) != ("0", "0"):', 'if empty != "0":', [test_another_currency_and_a_row_without_a_cost]),
    ('not re.fullmatch(r"-?\\d+(\\.\\d+)?", usd, re.ASCII)', "not usd", forms),
    ("if not (job is None or isinstance(job, str)) or not", "if not", forms),
    ('not re.fullmatch(r"[0-9T:-]{19}Z", newest)', "not newest", forms),
    ("        if len({job for job, _, _ in found}) < len(found):\n            raise _another_form()\n", "", forms),
    ("return job, Decimal(usd)", "return job or None, Decimal(usd)", [test_random_bills]),
    ('format(max(x, Decimal(0)), "f")', 'format(x, "f")', [test_random_bills]),
    ('for job, usd, _ in found if job}', "for job, usd, _ in found}", [test_a_bill]),
    ("total = sum((usd for _, usd, _ in found), Decimal(0))", "total = sum((usd for job, usd, _ in found if job), Decimal(0))", [test_a_bill]),
    ("max(newest for _, _, newest in found)", "min(newest for _, _, newest in found)", [test_a_bill]),
    ("        if not re.fullmatch(TABLE, table):", "        if not re.match(TABLE, table):", [test_the_name_of_the_table]),
    ("WHERE project.id = @project)", ")", [test_the_query]),
    ("CAST(cost AS NUMERIC)", "cost", [test_the_query]),
    ("MAX_BYTES = 50 * 2**20", "MAX_BYTES = 60 * 2**20", [test_the_query]),
    ('LABEL = "job_id"', 'LABEL = "tier"', [test_the_label_is_the_one_on_the_vms]),
    ('"useLegacySql": False, ', "", [test_the_query]),
    ("total_seconds() * 750", "total_seconds() * 1000", [test_the_query]),
]
BREAKS = [b for b in BREAKS if b[2]]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, tests = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in billing.py {SOURCE.count(old)} times"
    for t in tests:
        t()                                             # passes on the real code
    monkeypatch.setitem(globals(), "m", module(SOURCE.replace(old, new)))
    for t in tests:
        try:
            t()
        except NameError:                               # the break itself is wrong, so it shows nothing
            raise
        except (Exception, pytest.fail.Exception):
            return
    pytest.fail(f"nothing notices {new!r} for {old!r}")
