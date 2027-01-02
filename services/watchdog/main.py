"""The watchdog as a program (plan section 2c, "The watchdog (A-048)", A-103; P-0.10, P-0.13; T0-12C).

    python -m services.watchdog.main

One call is one run of watchdog.run() with the real services, and then it ends: 0 after a complete run, 1 after any other. Cloud Scheduler starts
the Cloud Run job strathe-watchdog every 5 minutes. A run that failed needs no second try: the next one comes, and does everything again.

    STRATHE_PROJECT         the project that it watches. The settings are the coordinator's own, from the same files and with the same checks
    STRATHE_TEST_JOB,       for P-0.10 only, in strathe-ci: the job_id of one test job, and its lower ceiling in dollars. Both or neither.
    STRATHE_TEST_CEILING    watchdog.run() refuses them elsewhere, and then the run isn't complete

What a person is told by, two metrics of our own (Google makes each at its first point; whole numbers, GAUGE, resource `global`):

    HEARTBEAT   1 after each complete run. No point for 15 minutes is the alarm
    ALERTS      1 for each trouble in each run that finds it, with its key in the label `trouble`. So the same trouble is the same time series in
                every run, and a new one is a new series. Its text is in the log, under the same key in `alert`

The order: every alert is in the log at once. The metric gets them together, after the rules: a Monitoring that doesn't answer must not hold up a
cancellation. Then comes the heartbeat's metric and then Firestore's document, which the coordinator reads. Each is written only if all before it
was. So no job is accepted for longer than 15 minutes while nobody could be told of a trouble, and the time in Firestore is Firestore's own.
A run that breaks off, or that Cloud Run stops at its time limit (SIGTERM, then 10 seconds), still sends what it has, as far as the time
goes. If even that is lost, there was no heartbeat either.

Google's pages, read on 31 Dec 2026, below https://docs.cloud.google.com/: monitoring/api/ref_v3/rest/v3/projects.timeSeries/create (200 series in a
request, each once and with one point; an empty answer if all were written), .../v3/TimeSeries, .../v3/TypedValue (int64Value is text),
monitoring/custom-metrics/creating-metrics (made at the first point; one series at most every 5 seconds; `global` is allowed), monitoring/quotas (1,024
for a label's value), run/docs/container-contract (exit codes, SIGTERM).
Only a real run can show: that monitoring.timeSeries.create alone is enough for the first point of a metric that doesn't exist yet. No page says so."""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib
import os
import signal
import sys
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from services.cloud import batch, compute
from services.coordinator import reservations as rs
from services.coordinator import service
from services.coordinator.cost import Refused
from services.watchdog import watchdog

HEARTBEAT, ALERTS = "custom.googleapis.com/strathe/watchdog_heartbeat", "custom.googleapis.com/strathe/watchdog_alerts"
SERIES, LABEL = 200, 1024                   # Google's limits: time series in one request, characters in a label's value
NO_ADDRESS = "https://watchdog.invalid"     # the settings hold the coordinator's address, for the jobs that it starts; the watchdog starts none


class Stopped(BaseException):
    """Cloud Run ends the run. Not an Exception, so that no rule takes it for its own failure and goes on."""


def label(key: str) -> str:
    """The key as Google takes it. One that had to be changed gets its hash, so that two troubles never become one."""
    plain = key.encode("ascii", "backslashreplace").decode()
    if plain == key and len(key) <= LABEL:
        return key
    end = "... " + hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()
    return plain[:LABEL - len(end)] + end


class Monitor:
    def __init__(self, ask: Callable[..., Any], project: str, clock: Callable[[], dt.datetime]):
        self._ask, self._project, self._clock = ask, project, clock
        self._waiting: dict[str, None] = {}                 # in their order
        self._sent: set[str] = set()

    def alert(self, key: str, text: str) -> None:
        service.say("WARNING", text, alert=key)
        if key not in self._sent:
            self._waiting[key] = None

    def write(self, kind: str, labels: list[dict]) -> None:
        """One point, 1, for each of these time series. Raises unless Google says that it has written them all."""
        at = self._clock().astimezone(dt.timezone.utc).replace(tzinfo=None).isoformat() + "Z"
        answer = self._ask("POST", f"https://monitoring.googleapis.com/v3/projects/{self._project}/timeSeries", {}, {"timeSeries": [
            {"metric": {"type": kind, "labels": x}, "resource": {"type": "global", "labels": {"project_id": self._project}}, "metricKind": "GAUGE",
             "valueType": "INT64", "points": [{"interval": {"endTime": at}, "value": {"int64Value": "1"}}]} for x in labels]})
        if answer != {}:
            raise ValueError("Monitoring didn't say that it has written everything")

    def send(self) -> None:
        """What is waiting. If a part fails, the others are sent all the same, and it raises. What failed goes on waiting."""
        keys, failed = list(self._waiting), None
        for part in (keys[i:i + SERIES] for i in range(0, len(keys), SERIES)):
            try:
                self.write(ALERTS, [{"trouble": label(k)} for k in part])
            except Exception as e:
                failed = e
                continue
            self._sent.update(part)
            for k in part:
                del self._waiting[k]
        if failed:
            raise failed


@dataclass(frozen=True)
class Cloud:
    ask: Callable[..., Any]
    store: Any
    batch: Any
    attempts: Callable[..., Any]
    compute: Any


def connect(config: service.Config) -> Cloud:
    """The real services. Those of T0-11W are looked up by name, as in service.py, because they come with their own task."""
    def of(module: str, name: str) -> Any:
        return getattr(importlib.import_module(f"services.cloud.{module}"), name)
    s, region = config.settings, config.prices.region
    ask = of("call", "caller")(s.request_timeout)
    return Cloud(ask, of("firestore", "Store")(ask, s.project), batch.Batch(ask, s.project, region), batch.Tasks(ask, s.project, region).attempts,
                 compute.Compute(ask, s.project, region))


def once(config: service.Config, options: watchdog.Options, cloud: Cloud, clock: Callable[[], dt.datetime]) -> bool:
    """One run. True if it was complete, and everybody who has to know it does."""
    monitor, report = Monitor(cloud.ask, config.settings.project, clock), None

    def heartbeat(_: dt.datetime) -> None:
        monitor.send()
        monitor.write(HEARTBEAT, [{}])
        cloud.store.run(lambda tx: tx.set(rs.HEARTBEAT, {"at": tx.time().isoformat()}))
    try:
        report = watchdog.run(settings=config.settings, options=options, store=cloud.store, batch=cloud.batch, attempts=cloud.attempts, compute=cloud.compute,
                              prices=config.prices, alert=monitor.alert, heartbeat=heartbeat, clock=clock)
    except Stopped:
        monitor.alert("watchdog: stopped", "the run was stopped before its end, probably at its time limit")
    except Exception as e:
        monitor.alert("watchdog: broken off", f"the run broke off: {type(e).__name__}: {e}")
    try:
        monitor.send()
    except Exception as e:
        service.say("ERROR", f"the alerts of this run didn't all reach their metric: {type(e).__name__}: {e}")
    if report is None:
        return False
    service.say("INFO" if report.heartbeat else "ERROR", "the run is complete" if report.heartbeat else "the run isn't complete, so there is no heartbeat",
                project=config.settings.project, cancelled=report.cancelled, deleted=report.deleted, unaccounted=list(report.unaccounted), problems=report.problems)
    return report.heartbeat


def _stop(*_) -> None:
    raise Stopped


def main(environ: Mapping[str, str] = os.environ, connect: Callable[[service.Config], Cloud] = connect,
         clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc)) -> int:
    try:
        config = service.load(environ.get("STRATHE_PROJECT", ""), NO_ADDRESS)
        cloud = connect(config)
    except (ValueError, Refused) as e:                      # ours, without an address in it
        service.say("ERROR", f"the watchdog doesn't start: {e}")
        return 1
    except Exception as e:
        service.say("ERROR", f"the watchdog doesn't start ({type(e).__name__})")
        return 1
    options = watchdog.Options(test_job_id=environ.get("STRATHE_TEST_JOB") or None, test_ceiling_usd=environ.get("STRATHE_TEST_CEILING") or None)
    signal.signal(signal.SIGTERM, _stop)                    # the first process of a container has no default action for it
    return 0 if once(config, options, cloud, clock) else 1


if __name__ == "__main__":
    sys.exit(main())
