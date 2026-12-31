"""Compute Engine behind the watchdog's interface (plan section 2c, the sweep, A-068; P-0.10, P-0.13; T0-11X).

    Compute(ask, project, region)
        list()          [Resource]: every VM, disk, snapshot and reserved IP address of the project, each VM with its disks
        delete(r)       deletes that disk

`ask(method, url, query, body)` is call.py's: one request, never repeated. Its errors pass unchanged, and an answer of another form raises Refused.

**Nothing is left out in silence.** Google is never asked for partial results (returnPartialSuccess), all pages are read, and a warning in an answer is
an error, except NO_RESULTS_ON_PAGE, which every empty zone has. A resource without an ID or a time raises too.

**A VM's disks** are joined with the list of disks, because the VM itself names neither their type nor their price. The VMs are read first: the disks
of a new VM exist before it. If one isn't in the list, because it went away in between, the VM's disks are unknown: None. A local SSD
is no disk of its own, so the VM's own entry counts.

**Deleting.** The API's page takes only a disk's name, which can be used again. So delete() reads the list once more, and deletes only if the disk
with exactly this ID is still there and nothing uses it. If it is gone already, there is nothing left to do. Google itself refuses to delete a disk that is
attached. The answer means that the deletion has begun; the next run sees whether the disk is gone.

Not seen: snapshots that are kept in another region than ours. Google has one list for the global ones and one for each region; ours and the global
one are read. No account of ours may make any.

Google's pages, read on 30 Dec 2026, below https://docs.cloud.google.com/compute/docs/reference/rest/v1/: instances/aggregatedList, disks/aggregatedList,
addresses/aggregatedList, snapshots/list, regionSnapshots/list, disks/delete and regionDisks/delete, each with its permission. The fields also from
https://compute.googleapis.com/$discovery/rest?version=v1.

Only a real job can show:
  - that Batch puts the job's labels on its VMs and on all their disks, the boot disk too. One without job_id is never deleted, only reported
  - that a disk's type and size come as the price table has them, for the boot disk too
  - whether a disk without users is listed without the field, as here, and how long after its VM is gone
  - whether a region that is down makes the whole request fail, or comes as a warning. Both raise here
  - whether Batch keeps an IP address of its own; it would be reported after an hour"""
from __future__ import annotations

import re
from typing import Any, Callable

from services.cloud.batch import instant, items, pages
from services.task.gcs import Refused
from services.task.storage import Missing
from services.watchdog.watchdog import Resource

HOST = "https://compute.googleapis.com/compute/v1/"
PAGE = 500                                  # the most that Google gives
GIB = 2**30                                 # Google's "GB" of a disk
NAME = r"[a-z](?:[-a-z0-9]{0,61}[a-z0-9])?"
Dicts = list[dict]                          # inside the class, `list` is its own
Resources = list[Resource]


def _last(url: Any) -> str:
    """The name at the end of a link, or "" without one."""
    if url is None:
        return ""
    if not isinstance(url, str) or not re.fullmatch(r"[a-z0-9.-]+", name := url.rsplit("/", 1)[-1]):
        raise ValueError("a link of another form")
    return name


def _size(gb: Any) -> int:
    if gb is None:
        return 0                                            # not known
    if not re.fullmatch(r"[0-9]{1,9}", str(gb)):
        raise ValueError("a size of another form")
    return int(gb) * GIB


class Compute:
    def __init__(self, ask: Callable[..., Any], project: str, region: str):
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project) or not re.fullmatch(r"[a-z]+-[a-z]+[0-9]+", region):
            raise ValueError("not a project and a region")
        self._ask, self.project, self.region = ask, project, region

    def _pages(self, path: str):
        """Each page of one list. One with a warning isn't the whole list."""
        def page(token):
            a = self._ask("GET", f"{HOST}projects/{self.project}/{path}", {"maxResults": PAGE, **({"pageToken": token} if token else {})})
            if isinstance(a, dict):
                self._complete(a)
            return a
        yield from pages(page)

    @staticmethod
    def _complete(part: dict) -> None:
        warning = part.get("warning")
        if part.get("unreachables") or warning and warning.get("code") != "NO_RESULTS_ON_PAGE":
            raise ValueError("Google says that a part is missing")

    def _aggregated(self, what: str) -> Dicts:
        """All of one kind, in every zone and region."""
        out: Dicts = []
        for page in self._pages(f"aggregated/{what}"):
            scopes = page.get("items") or {}
            if not isinstance(scopes, dict) or not all(isinstance(x, dict) for x in scopes.values()):
                raise ValueError("the places have another form")
            for scope in scopes.values():
                self._complete(scope)
                out += items(scope, what)
        return out

    def _place(self, link: Any) -> str | None:
        """zones/ZONE/disks/NAME or regions/REGION/disks/NAME: the same disk in every form of its link. None if it isn't a disk of this project."""
        m = re.search(rf"(?:^|/)projects/([^/]+)/((?:zones|regions)/{NAME}/disks/{NAME})$", link) if isinstance(link, str) else None
        return m[2] if m and m[1] == self.project else None

    @staticmethod
    def _resource(kind: str, x: dict, **more) -> Resource:
        labels = x.get("labels") or {}
        if not re.fullmatch(r"[0-9]{1,20}", str(x.get("id"))) or not isinstance(x.get("name"), str) or not isinstance(labels, dict):
            raise ValueError(f"a {kind} has another form")
        return Resource(kind, str(x["id"]), x["name"], instant(x.get("creationTimestamp")), dict(labels), **more)

    def _disk(self, x: dict) -> Resource:
        users = x.get("users")
        ok = users is None or isinstance(users, list) and all(isinstance(u, str) for u in users)
        return self._resource("disk", x, users=tuple(users or ()) if ok else None, type=_last(x.get("type")), size_bytes=_size(x.get("sizeGb")))

    def _disks_of(self, vm: dict, known: dict) -> tuple | None:
        """((type, bytes), ...), or None if one of them isn't known."""
        out = []
        for d in items(vm, "disks"):
            if d.get("type") == "SCRATCH":
                out.append(("local-ssd", _size(d.get("diskSizeGb"))))
                continue
            disk = known.get(self._place(d.get("source")))
            if disk is None or not disk.type or not disk.size_bytes:
                return None
            out.append((disk.type, disk.size_bytes))
        return tuple(out) or None                           # every VM has a boot disk

    def list(self) -> Resources:
        try:
            vms = self._aggregated("instances")             # before the disks, see above
            disks = [(self._place(x.get("selfLink")), self._disk(x)) for x in self._aggregated("disks")]
            known = {place: d for place, d in disks if place}
            found = [self._resource("vm", x, type=_last(x.get("machineType")), disks=self._disks_of(x, known)) for x in vms]
            found += [d for _, d in disks]
            for path in ("global/snapshots", f"regions/{self.region}/snapshots"):
                found += [self._resource("snapshot", x) for page in self._pages(path) for x in items(page, "items")]
            found += [self._resource("address", x) for x in self._aggregated("addresses")]
        except (ValueError, TypeError, AttributeError) as e:
            raise Refused(f"Compute Engine's list isn't complete or has another form: {e}") from None
        return list({(r.kind, r.id): r for r in found}.values())            # one that moved to the next page meanwhile comes twice

    def delete(self, r: Resource) -> None:
        if r.kind != "disk":
            raise ValueError("only a disk is ever deleted")
        try:
            now = [(self._place(x.get("selfLink")), self._disk(x)) for x in self._aggregated("disks")]
        except (ValueError, TypeError, AttributeError) as e:
            raise Refused(f"Compute Engine's list isn't complete or has another form: {e}") from None
        same = [(place, d) for place, d in now if d.id == r.id]
        if not same:
            return
        place, d = same[0]
        if d.users != () or place is None:
            raise Refused("the disk is in use, or it isn't known where it is")
        try:
            started = self._ask("DELETE", f"{HOST}projects/{self.project}/{place}")
        except Missing:
            return                                          # it went away in between
        if not isinstance(started, dict) or started.get("error"):
            raise Refused("Compute Engine's deletion failed")
        if str(started.get("targetId", r.id)) != r.id:
            raise Refused(f"another disk, ID {started['targetId']}, had taken this one's name and is being deleted")
