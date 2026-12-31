"""T0-11X: services/cloud/logs.py against a stand-in for Cloud Logging. No network. BREAKS, at the end, breaks each rule on purpose."""
import datetime as dt
import json
import random
import sys
import types
from pathlib import Path
from typing import Any, Callable

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from services.coordinator.submission import log_file  # noqa: E402
from services.task.gcs import Refused  # noqa: E402
from services.task.storage import Transient  # noqa: E402

SOURCE = (ROOT / "services" / "cloud" / "logs.py").read_text(encoding="utf-8")
CONFIG = json.loads((ROOT / "infra" / "projects" / "config.json").read_text(encoding="utf-8"))
PROJECT, WHERE = "strathe-ci", CONFIG["logs"]
VIEW = f"projects/{PROJECT}/locations/{WHERE['location']}/buckets/{WHERE['bucket']}/views/{WHERE['view']}"
UID = "rsv-1-0a1b2c"
T0 = dt.datetime(2027, 1, 5, 12, tzinfo=dt.timezone.utc)


def module(source, name="logs_under_test"):
    m = types.ModuleType(name)
    exec(compile(source, f"{name}.py", "exec"), m.__dict__)
    return m


m = module(SOURCE)


class Wrong(BaseException):
    """A request that Google's page doesn't allow, or that comes too soon. No adapter catches it by mistake."""


def entry(n=0, uid=UID, log="batch_task_logs", text="hello"):
    return {"logName": f"projects/{PROJECT}/logs/{log}", "timestamp": f"2027-01-05T12:{n // 60:02}:{n % 60:02}Z", "insertId": str(n), "textPayload": text,
            "resource": {"type": "batch.googleapis.com/Job", "labels": {"job_id": uid}}, "labels": {"job_uid": uid, "task_index": "0"}}


class Google:
    """entries.list with one view, which allows 60 requests in any minute, and its clock. `pages`: the answers, None for one without a page."""

    def __init__(self, entries=(), page=3, slow=0.0):
        self.entries, self.page, self.now, self.slow = list(entries), page, 1000.0, slow
        self.times: list[float] = []
        self.slept: list[float] = []
        self.odd: dict[int, Any] = {}

    def __call__(self, method, url, query={}, body=None):
        if (method, url, dict(query)) != ("POST", "https://logging.googleapis.com/v2/entries:list", {}) or body["resourceNames"] != [VIEW]:
            raise Wrong("only the view may be read")          # sa-coordinator has roles/logging.viewAccessor on it, and nothing else
        names = " OR ".join(f'"projects/{PROJECT}/logs/{x}"' for x in ("batch_agent_logs", "batch_task_logs"))
        uid = body["filter"].split('"')[-2]
        if body["filter"] != f'logName=({names}) AND labels.job_uid="{uid}"' or body["orderBy"] != "timestamp asc" or not 1 <= body["pageSize"] <= 1000 \
                or set(body) - {"resourceNames", "filter", "orderBy", "pageSize", "pageToken"}:
            raise Wrong(body)
        self.times.append(self.now)
        self.now += self.slow
        if len(self.times) > 400 or sum(self.times[-1] - t < 60 for t in self.times) > 60:
            raise Wrong("too many requests")
        start = int(body.get("pageToken", "p0")[1:])
        if isinstance(odd := self.odd.get(start), Exception):
            raise odd
        mine = [x for x in self.entries if x["labels"]["job_uid"] == uid]
        out: dict[str, Any] = {"entries": mine[start:start + self.page]} if mine[start:start + self.page] else {}
        if start + self.page < len(mine):
            out["nextPageToken"] = f"p{start + self.page}"
        return {**out, **odd} if isinstance(odd, dict) else out if odd is None else odd

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def logs(g, **where):
    return m.Logs(g, **{"project": PROJECT, **{k: WHERE[k] for k in ("location", "bucket", "view")}, **where}, since=lambda uid: T0,
                  now=lambda: T0 + dt.timedelta(seconds=g.now - 1000), clock=lambda: g.now, sleep=g.sleep)


@pytest.mark.parametrize("n", [0, 1, 3, 4, 20])
def test_all_entries_on_all_pages(n):
    mine = [entry(i, log=("batch_task_logs", "batch_agent_logs")[i % 2]) for i in range(n)]
    g = Google([entry(99, uid="other"), *mine])
    assert list(logs(g).entries(UID)) == mine
    lines = log_file(PROJECT, UID, logs(g).entries(UID), 10**6).splitlines()            # what the coordinator makes of it
    assert len(lines) == n + 1 and json.loads(lines[-1]) == {"batch_job_uid": UID, "cut": False, "entries": n}


def test_an_empty_page_isnt_the_end():
    """Google's page says so."""
    g = Google([entry(i) for i in range(9)])
    g.odd[3] = {"entries": []}
    assert [x["insertId"] for x in logs(g).entries(UID)] == ["0", "1", "2", "6", "7", "8"]


def test_nothing_is_read_beyond_what_is_wanted():
    """log_file() stops at its limit."""
    g = Google([entry(i, text="x" * 1000) for i in range(100)])
    assert b'"cut":true' in log_file(PROJECT, UID, logs(g).entries(UID), 5000).replace(b" ", b"") and len(g.times) == 2


@pytest.mark.parametrize("start", [0, 3, 6])
@pytest.mark.parametrize("odd", [Transient("no answer"), Refused("403"), [], None, "x", {"entries": 5}, {"entries": [5]}, {"entries": [entry(uid="other")]}, {"entries": [{}]},
                                 {"entries": [entry(log="cloudaudit.googleapis.com%2Factivity")]}, {"entries": [{**entry(), "labels": "x"}]}, {"entries": [{**entry(), "logName": []}]}, {"nextPageToken": 5},
                                 {"nextPageToken": "p3"}], ids=str)
def test_a_part_that_fails_is_never_left_out(start, odd):
    g = Google([entry(i) for i in range(9)])
    if odd is None:
        g.entries, start = [], 0                            # an answer without anything is an empty log
        assert list(logs(g).entries(UID)) == [] and logs(g).written(UID) == 0
        return
    g.odd = {start: odd, **({6: odd, 0: {"nextPageToken": "p3"}} if odd == {"nextPageToken": "p3"} else {})}
    kind = type(odd) if isinstance(odd, Exception) else Refused
    for read in (lambda x: list(x.entries(UID)), lambda x: x.written(UID)):
        with pytest.raises(kind):
            read(logs(g))


def test_written_is_the_size_of_every_entry():
    texts = ["", "plain", "Grüße, 水", 'quotes " and \n', "\ud800"]
    g = Google([entry(i, text=t) for i, t in enumerate(texts)] + [entry(9, uid="other")], page=2)
    sizes = [len(json.dumps(entry(i, text=t), ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")) for i, t in enumerate(texts)]
    assert logs(g).written(UID) == sum(sizes) and all(size > len(t.encode("utf-8", "replace")) for size, t in zip(sizes, texts))


@pytest.mark.parametrize("n", [0, 9])
def test_no_number_once_an_entry_may_be_gone(n):
    """An empty log looks the same as one that was deleted. entries() still gives what is there."""
    day = 86400
    for age, fine in ((0, True), (29 * day - 60, True), (29 * day + 1, False), (30 * day, False), (400 * day, False)):
        g = Google([entry(i) for i in range(n)])
        g.now += age
        if fine:
            assert (logs(g).written(UID) > 0) == (n > 0)
        else:
            with pytest.raises(m.Gone):
                logs(g).written(UID)
        assert len(list(logs(g).entries(UID))) == n
    g = Google([entry(i) for i in range(n)], slow=30)
    g.now += 29 * day - 1                                   # it gets too late while it reads
    with pytest.raises(m.Gone):
        logs(g).written(UID)


class Store:
    """Firestore with these reservations."""

    def __init__(self, *reservations):
        self.all = {f"reservations/{i}": {"uid": a, "fin_uid": b, "reserved_at": at} for i, (a, b, at) in enumerate(reservations)}

    def run(self, change):
        return change(self)

    def list(self, collection):
        return dict(self.all) if collection == "reservations" else {}


def test_the_reservation_of_a_job():
    since = m.reserved_at(Store(("u1", None, "2027-01-01T00:00:00+00:00"), ("u2", "f2", "2027-01-02T00:00:00+00:00"), (None, None, "2027-01-03T00:00:00+00:00"),
                                ("twice", None, "2027-01-04T00:00:00+00:00"), ("twice", None, "2027-01-05T00:00:00+00:00")))
    assert [since(u).day for u in ("u1", "u2", "f2")] == [1, 2, 2] and since("u1").tzinfo is not None
    for unknown in ("u9", "twice", ""):
        with pytest.raises(Refused):
            since(unknown)


@pytest.mark.parametrize("slow", [0.0, 0.7, 5.0])
def test_googles_limit_is_kept_over_all_jobs(slow):
    """The stand-in refuses the 61st request of a minute. Nobody waits longer than needed, and nobody at the first."""
    g = Google([entry(i) for i in range(300)], slow=slow)
    x = logs(g)
    assert len(list(x.entries(UID))) == 300 and g.times[0] == 1000.0
    assert x.written("other") == 0
    gaps = [b - a for a, b in zip(g.times, g.times[1:])]
    assert len(gaps) == 100 and all(abs(gap - max(1.5, slow)) < 1e-6 for gap in gaps) and (slow < 1.5 or not g.slept)


@pytest.mark.parametrize("uid", ["", 'x" OR "', "x y", "x\n", "a" * 129])
def test_only_a_uid_gets_into_the_filter(uid):
    g = Google()
    with pytest.raises(ValueError):
        list(logs(g).entries(uid))
    assert not g.times


@pytest.mark.parametrize("where", [{"project": ""}, {"project": "a/b"}, {"location": "x/../y"}, {"bucket": ""}, {"view": "v/x"}, {"view": "-"}])
def test_only_a_views_name(where):
    with pytest.raises(ValueError):
        logs(Google(), **where)


def test_random_logs_come_whole_and_in_order():
    for seed in range(200):
        rng = random.Random(seed)
        uids = [UID, "u2", "u3"]
        all_of = [entry(i, uid=rng.choice(uids), text="y" * rng.randint(0, 50)) for i in range(rng.randint(0, 60))]
        g = Google(all_of, page=rng.randint(1, 9))
        x = logs(g)
        assert [list(x.entries(u)) for u in uids] == [[e for e in all_of if e["labels"]["job_uid"] == u] for u in uids]


def part(start, odd):
    return lambda: test_a_part_that_fails_is_never_left_out(start, odd)


BREAKS: list[tuple[str, str, Callable[[], Any]]] = [
    ('or (x.get("labels") or {}).get("job_uid") != job_uid', "", part(3, {"entries": [entry(uid="other")]})),
    ('x.get("logName") not in self._logs or ', "", part(3, {"entries": [entry(log="cloudaudit.googleapis.com%2Factivity")]})),
    ("AttributeError) as e:", "KeyError) as e:", part(0, {"entries": [{**entry(), "labels": "x"}]})), ("(ValueError, TypeError,", "(ValueError,", part(0, {"entries": [{**entry(), "logName": []}]})),
    ('**({"pageToken": token} if token else {})', "", lambda: test_all_entries_on_all_pages(4)), ('"orderBy": "timestamp asc", ', "", lambda: test_all_entries_on_all_pages(1)),
    ('f\'logName=({names}) AND labels.job_uid="{job_uid}"\'', "f'logName=({names})'", lambda: test_all_entries_on_all_pages(1)), ("PAGE = 1000", "PAGE = 1001", lambda: test_all_entries_on_all_pages(1)),
    ('"resourceNames": [self._view]', '"resourceNames": ["projects/strathe-ci"]', lambda: test_all_entries_on_all_pages(1)),
    ("PAUSE = 1.5", "PAUSE = 0.5", lambda: test_googles_limit_is_kept_over_all_jobs(0.0)), ("            self._sleep(wait)\n", "", lambda: test_googles_limit_is_kept_over_all_jobs(0.0)),
    ("            now += wait\n", "", lambda: test_googles_limit_is_kept_over_all_jobs(0.0)), ("sleep, -PAUSE", "sleep, clock()", lambda: test_googles_limit_is_kept_over_all_jobs(0.0)),
    ("ensure_ascii=False, ", "", test_written_is_the_size_of_every_entry), (', "replace"))', "))", test_written_is_the_size_of_every_entry),
    ("KEPT - MARGIN", "KEPT", lambda: test_no_number_once_an_entry_may_be_gone(0)), ("days=30", "days=31", lambda: test_no_number_once_an_entry_may_be_gone(9)),
    ("        if self._now() - since > KEPT - MARGIN: ", "        if not size and self._now() - since > KEPT - MARGIN: ", lambda: test_no_number_once_an_entry_may_be_gone(9)),
    ("        since = self._since(job_uid)\n", "        since = self._since(job_uid)\n        early = self._now()\n        self._now = lambda: early\n",
     lambda: test_no_number_once_an_entry_may_be_gone(9)),
    ('(r["uid"], r["fin_uid"])', '(r["uid"],)', test_the_reservation_of_a_job), ("        if len(found) != 1:", "        if not found:", test_the_reservation_of_a_job),
    ('r"[A-Za-z0-9_-]{1,128}", job_uid', 'r".*", job_uid', lambda: test_only_a_uid_gets_into_the_filter('x" OR "')),
    ('[A-Za-z0-9_][A-Za-z0-9_-]*"', '.*"', lambda: test_only_a_views_name({"view": "v/x"})),
]


@pytest.mark.parametrize("n", range(len(BREAKS)))
def test_a_broken_rule_is_noticed(n, monkeypatch):
    old, new, test = BREAKS[n]
    assert SOURCE.count(old) == 1, f"{old!r} is in logs.py {SOURCE.count(old)} times"
    test()                                                  # passes on the real code
    monkeypatch.setitem(globals(), "m", module(SOURCE.replace(old, new)))
    try:
        test()
    except NameError:                                       # the break itself is wrong, so it shows nothing
        raise
    except (Exception, Wrong, pytest.fail.Exception):
        return
    pytest.fail(f"nobody notices {new!r}")
