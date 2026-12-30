"""What pytest saw: a plugin for t1.py, which loads it with -p t1_seen --t1-seen=FILE.

FILE gets the names (node IDs) of the tests that ran, of those that were collected and didn't run, and of those skipped, xfailed,
xpassed and deselected, the first three with their reasons. A module that is skipped as a whole is named by its file. pytest's own report can't give this: it leaves out the
deselected tests and those that pass with an xfail mark. With pytest-xdist the workers deselect and the controller writes.
"""
import json

import pytest


class Seen:
    def __init__(self, config):
        self.config = config
        self.ran: set[str] = set()
        self.collected: set[str] = set()
        self.deselected: set[str] = set()
        self.skipped: dict[str, str] = {}
        self.xfailed: dict[str, str] = {}
        self.xpassed: dict[str, str] = {}

    def pytest_deselected(self, items):
        self.deselected.update(i.nodeid for i in items)

    def pytest_collection_finish(self, session):            # with xdist only the workers have items, and it fails by itself if one stops
        self.collected.update(i.nodeid for i in getattr(session, "items", []))

    def _skip(self, report):
        reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
        self.skipped[report.nodeid] = reason.removeprefix("Skipped: ")

    def pytest_collectreport(self, report):
        if report.skipped:
            self._skip(report)

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or not report.passed:      # a set-up that passed is no result yet
            self.ran.add(report.nodeid)
        if hasattr(report, "wasxfail"):
            (self.xfailed if report.skipped else self.xpassed)[report.nodeid] = report.wasxfail.removeprefix("reason: ")
        elif report.skipped:
            self._skip(report)

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error):
        self.deselected.update(getattr(node, "workeroutput", {}).get("t1_deselected", []))

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self):
        if hasattr(self.config, "workeroutput"):
            self.config.workeroutput["t1_deselected"] = sorted(self.deselected)
            return
        with open(self.config.getoption("--t1-seen"), "w", encoding="utf-8") as file:
            json.dump({"ran": sorted(self.ran), "not_run": sorted(self.collected - self.ran), "deselected": sorted(self.deselected),
                       "skipped": self.skipped, "xfailed": self.xfailed, "xpassed": self.xpassed}, file)


def pytest_addoption(parser):
    parser.addoption("--t1-seen", metavar="FILE", required=True, help="t1.py's list of what ran and what didn't")


def pytest_configure(config):
    config.pluginmanager.register(Seen(config), "t1-seen")
