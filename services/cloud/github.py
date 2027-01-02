"""submission.py's GitHub: this repository, read through GitHub's REST API without a login (plan section 2c, A-103; T0-11Y).

    GitHub(ask)         ask is call.caller(Settings.request_timeout)

Only file() raises Missing. GitHub allows 60 requests an hour without a login, counted for the address that asks. Over it `ask` raises
Transient, which passes through here as it is. So does every other failure: nothing here ever stands in for an answer that didn't come, and
so no limit of GitHub's can look like a commit that isn't there. What isn't the answer that GitHub's pages describe is Refused.
One submission asks 2 requests for the branches (one more for every further 100), at least 1 to compare, 1 for the check, 1 for the folder, 1
for each file that is looked at, and 1 for each source record.

Pages, read on 30 Dec 2026, below https://docs.github.com/en/rest/: branches/branches (list), commits/commits (compare), checks/runs (for a
Git reference), repos/contents (get), using-the-rest-api/rate-limits-for-the-rest-api and using-pagination-in-the-rest-api.

Only a real call can show:
- **whether 60 an hour are enough.** Cloud Run leaves by addresses that it shares, so others may have used them up;
- that a compare with `per_page` still has `status` (the page's example has it, and lists only what changes);
- what file() gets for a symbolic link: the page says its target's content, but not whose `sha`. If they don't belong together it is refused."""
from __future__ import annotations

import base64
import hashlib
import re
from typing import Any, Callable
from urllib.parse import quote

from scripts.cloud_batch_runner import APP, CHECK
from services.task.gcs import Refused
from services.task.storage import Missing

REPOSITORY = "AbdoulayeSeydi/strathe"
PAGE = 100                                              # GitHub's most for one page
PAGES = 100                                             # our choice: 10,000 branches
FOLDER = 1000                                           # the contents call gives no more files of a folder, and doesn't say that it left some out
SHA = re.compile(r"[0-9a-f]{40}")
REF = re.compile(r"main|[0-9a-f]{40}")                  # all that submission.py asks for. Any other branch could be named like a commit
PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*(/[A-Za-z0-9_][A-Za-z0-9._-]*)*")
STATUS = ("ahead", "behind", "diverged", "identical")


def _need(ok, what: str) -> None:
    if not ok:
        raise Refused(f"GitHub: {what}")


class GitHub:
    def __init__(self, ask: Callable[..., Any], repository: str = REPOSITORY):
        self._ask, self._repo = ask, f"https://api.github.com/repos/{repository}"

    def _get(self, path: str, query: dict, kind: type) -> Any:
        try:
            answer = self._ask("GET", self._repo + path, query)
        except Missing:
            raise Refused("GitHub: 404") from None
        _need(isinstance(answer, kind), "the answer has another form")
        return answer

    def branches(self) -> dict[str, str]:
        """GitHub says that a page can have fewer entries than were asked for, so only an empty one is the end."""
        out: dict[str, str] = {}
        for page in range(1, PAGES + 1):
            answer = self._get("/branches", {"per_page": PAGE, "page": page}, list)
            if not answer:
                _need(out, "no branch at all")
                return out
            for x in answer:
                name, commit = (x.get("name"), x.get("commit")) if isinstance(x, dict) else (None, None)
                sha = commit.get("sha") if isinstance(commit, dict) else None
                _need(isinstance(name, str) and name and isinstance(sha, str) and SHA.fullmatch(sha), "a branch has another form")
                out[str(name)] = str(sha)               # one that moved to the next page meanwhile is there twice
        raise Refused("GitHub: the list of branches doesn't end")

    def compare(self, base: str, head: str) -> str:
        _need(SHA.fullmatch(base) and SHA.fullmatch(head), "not two full SHAs")
        status = self._get(f"/compare/{base}...{head}", {"per_page": 1}, dict).get("status")       # of the commits in between one is enough
        _need(status in STATUS, "the comparison has another form")
        return status

    def check_runs(self, sha: str) -> dict:
        _need(SHA.fullmatch(sha), "not a full SHA")
        answer = self._get(f"/commits/{sha}/check-runs", {"check_name": CHECK, "app_id": APP, "filter": "latest", "per_page": PAGE}, dict)
        runs, total = answer.get("check_runs"), answer.get("total_count")
        _need(isinstance(runs, list) and type(total) is int and len(runs) == total, "the list of checks is cut short")
        return answer

    def folder(self, ref: str, path: str) -> list[str]:
        """The names of the files in it, without folders and symbolic links."""
        _need(REF.fullmatch(ref) and PATH.fullmatch(path), "not a commit and a folder")
        answer, out = self._get(f"/contents/{quote(path)}", {"ref": ref}, list), []
        _need(len(answer) < FOLDER, f"a folder of {FOLDER} files or more can be cut short")
        for x in answer:
            _need(isinstance(x, dict) and isinstance(x.get("name"), str) and x.get("path") == f"{path}/{x['name']}" and isinstance(x.get("type"), str),
                  "a file has another form")
            if x["type"] == "file":
                out.append(x["name"])
        return out

    def file(self, ref: str, path: str) -> bytes:
        """Up to 1 MB, which is as much as this call gives. Its content is checked by the SHA-1 that Git names it by."""
        _need(REF.fullmatch(ref) and PATH.fullmatch(path), "not a commit and a file")
        x = self._ask("GET", f"{self._repo}/contents/{quote(path)}", {"ref": ref})      # its 404 is Missing
        _need(isinstance(x, dict) and x.get("type") == "file", "that isn't a file")
        _need(x.get("encoding") == "base64" and isinstance(x.get("content"), str), "the file is above 1 MB, or its content has another form")
        try:
            data = base64.b64decode(x["content"].replace("\n", ""), validate=True)
        except ValueError:
            raise Refused("GitHub: the file's content isn't base64") from None
        _need(x.get("size") == len(data) and x.get("sha") == hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest(),
              "the content isn't the file's")
        return data
