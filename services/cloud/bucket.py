"""submission.py's Bucket: Cloud Storage for the coordinator (plan section 2c, A-101; T0-11Y).

    Bucket(ask, fetch)      call.caller(Settings.request_timeout) and call.fetcher(Settings.request_timeout)

It reads, lists and creates. It has no way to overwrite or delete: a create carries ifGenerationMatch=0, so it succeeds only if there is no
object of this name. An object is always looked up first, and then exactly that generation of it is downloaded and checked by the MD5 of its
entry. That is two requests for each file, both of Class B.

Missing comes only from get() and metadata(), Exists only from create(). Transient after a create leaves open whether it was made; the caller
settles that by asking again. No error names a bucket or an object, because a name can be a partner's (A-101).

Pages, read on 30 Dec 2026, below https://docs.cloud.google.com/storage/docs/: json_api/v1/objects (md5Hash, metadata), its get, list and
insert (md5Hash there: a create with another content is refused), uploading-objects (the multipart form), request-preconditions, transcoding.

Only a real call can show:
- whether a missing object is 403 or 404 for an account that may not list the bucket (the private list's bucket). Both are safe: with 403 the
  job is refused if it has coded inputs, and goes on without a list if it has none;
- **a 404 can also mean that the bucket isn't there.** Google's word for both is notFound, so get() can't tell them apart. list() can."""
from __future__ import annotations

import base64
import hashlib
import json
from typing import Any, Callable, Mapping
from urllib.parse import quote

from services.task.gcs import DOWNLOAD, HOST, OBJECTS, UPLOAD, Refused, _md5, _path
from services.task.storage import PAGE, Item, Missing, Transient

PAGES = 10_000                                          # our choice: 10 million objects, far above a job's most


def _need(ok, what: str) -> None:
    if not ok:
        raise Refused(f"Cloud Storage: {what}")


def _url(form: str, bucket: str, *name: str) -> str:
    return f"https://{HOST}{_path(form, bucket, *name)}"


class Bucket:
    def __init__(self, ask: Callable[..., Any], fetch: Callable[..., Any]):
        self._ask, self._fetch = ask, fetch

    def _entry(self, bucket: str, name: str, fields: str) -> dict:
        x = self._ask("GET", _url(OBJECTS + "/{}", bucket, name), {"fields": f"name,{fields}"})
        _need(isinstance(x, dict) and x.get("name") == name, "the object's entry has another form")
        return x

    def get(self, bucket: str, name: str) -> bytes:
        x = self._entry(bucket, name, "generation,md5Hash")
        try:
            generation, md5 = str(int(x["generation"])), _md5(x["md5Hash"])
        except (KeyError, TypeError, ValueError):
            raise Refused("Cloud Storage: the object's entry has no generation or MD5") from None
        try:                                            # as stored: without this header Google unpacks an object that is stored as gzip
            status, _, data = self._fetch("GET", _url(DOWNLOAD, bucket, name), {"alt": "media", "generation": generation}, {"Accept-Encoding": "gzip"})
        except Missing:                                 # it was there a moment ago, so another call has to say what is true now
            raise Transient("Cloud Storage: the object went away meanwhile") from None
        _need(status == 200, str(status))
        if hashlib.md5(data, usedforsecurity=False).hexdigest() != md5:
            raise Transient("Cloud Storage: the download isn't what its entry says")
        return data

    def metadata(self, bucket: str, name: str) -> dict[str, str]:
        found = self._entry(bucket, name, "metadata").get("metadata", {})       # an object without any has no such field
        _need(isinstance(found, dict) and all(isinstance(v, str) for v in found.values()), "the metadata have another form")
        return found

    def list(self, bucket: str, prefix: str) -> list[Item]:
        """All of them, in Google's order. Every page is asked for until none follows. An object without an MD5 has "" there."""
        out: list[Item] = []
        page, last = None, b""
        for _ in range(PAGES):
            query = {"prefix": prefix, "maxResults": PAGE, "fields": "items(name,size,md5Hash),nextPageToken", **({"pageToken": page} if page else {})}
            try:
                a = self._ask("GET", _url(OBJECTS, bucket), query)
            except Missing:
                raise Refused("Cloud Storage: the bucket isn't there") from None
            try:
                items = [Item(x["name"], int(x["size"]), _md5(x["md5Hash"]) if x.get("md5Hash") else "") for x in a.get("items", [])]
                page = a.get("nextPageToken")
                names = [x.name.encode() for x in items]
            except (KeyError, TypeError, ValueError, AttributeError):
                raise Refused("Cloud Storage: the list has another form") from None
            _need(page is None or isinstance(page, str) and page, "the list has another form")
            for name in names:                          # Google lists by name, so a page that comes twice, or another prefix's, shows here
                _need(name > last and name.startswith(prefix.encode()), "the list isn't in order, or not of this prefix")
                last = name
            out += items
            if page is None:
                return out
        raise Refused("Cloud Storage: the list doesn't end")

    def create(self, bucket: str, name: str, data: bytes, metadata: Mapping[str, str]) -> None:
        """Raises Exists if there is one of this name, whatever it holds."""
        _path(DOWNLOAD, bucket, name)                   # only to check the name
        _need(all(isinstance(x, str) for kv in metadata.items() for x in kv), "metadata are text")
        md5 = hashlib.md5(data, usedforsecurity=False)
        entry = json.dumps({"name": name, "metadata": dict(metadata), "md5Hash": base64.b64encode(md5.digest()).decode()}).encode("ascii")
        n = 0
        while (mark := b"strathe-%d" % n) in data or mark in entry:         # what separates the parts may be in neither
            n += 1
        body = b"\r\n".join([b"--" + mark, b"Content-Type: application/json; charset=UTF-8", b"", entry, b"--" + mark,
                             b"Content-Type: application/octet-stream", b"", data, b"--" + mark + b"--", b""])
        status, _, answer = self._fetch("POST", _url(UPLOAD, bucket), {"uploadType": "multipart", "ifGenerationMatch": 0, "fields": "name,md5Hash"},
                                        {"Content-Type": f"multipart/related; boundary={mark.decode()}"}, body)
        try:
            x = json.loads(answer) if status == 200 else {}
            stored = (x["name"], _md5(x["md5Hash"]))
        except (ValueError, KeyError, TypeError, RecursionError):
            stored = None
        if stored != (name, md5.hexdigest()):           # it was made, perhaps; the next call finds out
            raise Transient("Cloud Storage: its answer to the create can't be read")
