"""The real store of storage.py: Cloud Storage's JSON API, with nothing but Python's own library (plan section 2c, A-060; T0-11T).

    Storage(token)      token() gives the storage token of the moment (main.Tokens.get)

It has the three calls that storage.py describes. Each is exactly one HTTP request on a connection of its own, never repeated here and never
sent on to another address. What Google answers, or doesn't, becomes one of these:

    Exists      412 to a create: ifGenerationMatch=0 lets it succeed only if there is no such object
    Missing     404 to a get
    Transient   408, 429, 5xx, no answer, an answer that is cut short, or a download that isn't what Cloud Storage says it stores
    Refused     anything else, with the status and Google's one-word reason. Neither the token nor the rest of the answer is in it

A file that can't be read, or a sink that can't be written, raises its own error, because another request wouldn't help.
Google's pages, all read on 30 Dec 2026, below https://docs.cloud.google.com/storage/docs/: json_api/v1/objects/insert, get and list;
json_api/v1/status-codes; request-endpoints; request-preconditions; retry-strategy; transcoding; xml-api/reference-headers."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import ssl
from contextlib import contextmanager
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import quote, urlencode

from services.task.storage import PAGE, Exists, Item, Missing, Transient

HOST = "storage.googleapis.com"
UPLOAD, OBJECTS = "/upload/storage/v1/b/{}/o", "/storage/v1/b/{}/o"
DOWNLOAD = "/download/storage/v1/b/{}/o/{}"  # without /download, status-codes says, a download is answered with a redirect (303)
TIMEOUT = 60                                # seconds without a byte; our choice
BLOCK = 1 << 20                             # bytes held in memory at once; our choice
ANSWER = 1 << 24                            # bytes of an answer that isn't a download; our choice. A page's 1,000 names of 1,024 bytes are far less


class Refused(Exception):
    """An answer that another try wouldn't change."""


def _connection() -> HTTPSConnection:
    return HTTPSConnection(HOST, timeout=TIMEOUT, context=ssl.create_default_context())


def _path(form: str, bucket: str, *name: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]", bucket, re.ASCII) or name and name[0] in ("", ".", ".."):
        raise Refused("not a name of a bucket or an object")                 # an empty name would ask for a listing
    return form.format(bucket, *(quote(x, safe="") for x in name))


def _md5(text: str) -> str:
    """Google's base64 as hex."""
    data = base64.b64decode(text, validate=True)
    if len(data) != 16:
        raise ValueError("not an MD5")
    return data.hex()


def _blocks(data: bytes | Path, size: int):
    if isinstance(data, bytes):
        yield from (data[i:i + BLOCK] for i in range(0, size, BLOCK))
        return
    with open(data, "rb") as f:
        while size:
            if not (block := f.read(min(BLOCK, size))):
                raise Refused("the file became shorter while it was sent")
            size -= len(block)
            yield block


def _read(r, n: int) -> bytes:
    """The next bytes of the answer, b"" at its end."""
    try:
        data = r.read(n)
    except (OSError, HTTPException) as e:
        raise Transient(f"Cloud Storage's answer broke off: {type(e).__name__}") from None
    if not data and r.length:                                                # http.client says nothing if the connection ends too early
        raise Transient(f"Cloud Storage's answer broke off, {r.length} bytes before its end")
    return data


def _whole(r) -> bytes:
    data = b""
    while block := _read(r, BLOCK):
        data += block
        if len(data) > ANSWER:
            raise Refused("Cloud Storage's answer is too long")
    return data


def _reason(r) -> str:
    try:
        reason = json.loads(_whole(r))["error"]["errors"][0]["reason"]
        return f" {reason}" if re.fullmatch(r"[A-Za-z]{1,40}", reason) else ""
    except (Transient, Refused, ValueError, KeyError, IndexError, TypeError, RecursionError):
        return ""


class Storage:
    def __init__(self, token):
        self._token = token

    @contextmanager
    def _ask(self, method: str, path: str, query: dict, data: bytes | Path | None = None):
        """The answer to one request, if its status is 200."""
        token = self._token()
        if not re.fullmatch(r"[\x21-\x7e]+", token):
            raise Refused("the token has another form")                      # http.client would repeat it in its error
        size = None if data is None else len(data) if isinstance(data, bytes) else os.stat(data).st_size
        c, sent = _connection(), True
        try:
            try:
                c.putrequest(method, f"{path}?{urlencode(query, quote_via=quote, safe='')}", skip_accept_encoding=True)
                c.putheader("Authorization", f"Bearer {token}")
                c.putheader("Accept-Encoding", "gzip")                       # as stored: otherwise Google unpacks an object that is stored as gzip
                if size is not None:
                    c.putheader("Content-Type", "application/octet-stream")
                    c.putheader("Content-Length", str(size))
                c.endheaders()
            except (OSError, HTTPException) as e:
                raise Transient(f"Cloud Storage can't be reached: {type(e).__name__}") from None
            for block in _blocks(data, size) if data is not None and size else ():
                try:
                    c.send(block)
                except OSError:                                              # Google may have answered already, and closed: 412, for example
                    sent = False
                    break
            try:
                r = c.getresponse()
            except (OSError, HTTPException) as e:
                raise Transient(f"Cloud Storage doesn't answer: {type(e).__name__}") from None
            if r.status in (408, 429) or r.status >= 500 or r.status == 200 and not sent:
                raise Transient(f"Cloud Storage doesn't answer: {r.status}")
            if r.status != 200:
                raise {("POST", 412): Exists, ("GET", 404): Missing}.get((method, r.status), Refused)(f"Cloud Storage: {r.status}{_reason(r)}")
            yield r
        finally:
            c.close()

    def _json(self, *request):
        with self._ask(*request) as r:
            text = _whole(r)
        try:
            return json.loads(text)                                          # the callers refuse what isn't an object
        except (ValueError, RecursionError):
            raise Refused("Cloud Storage's answer has another form") from None

    def create(self, bucket: str, name: str, data: bytes | Path) -> str:
        """Creates the object if there is none of this name, and returns the MD5 of what is stored, in hex."""
        _path(DOWNLOAD, bucket, name)                                        # only to check the name
        a = self._json("POST", _path(UPLOAD, bucket), {"uploadType": "media", "name": name, "ifGenerationMatch": 0, "fields": "md5Hash"}, data)
        try:
            return _md5(a["md5Hash"])
        except (ValueError, KeyError, TypeError):
            raise Refused("Cloud Storage's answer has no MD5") from None

    def get(self, bucket: str, name: str, sink) -> None:
        """Writes the object to the sink. On any error the sink has a part of it."""
        size, md5 = 0, hashlib.md5(usedforsecurity=False)
        with self._ask("GET", _path(DOWNLOAD, bucket, name), {"alt": "media"}) as r:
            while block := _read(r, BLOCK):
                size += len(block)
                md5.update(block)
                sink.write(block)
            given = ",".join(r.headers.get_all("x-goog-hash", []))
            stored, said = r.headers.get("x-goog-stored-content-length"), re.search(r"(?:^|[,\s])md5=([\w+/=]+)", given)
            if not (r.chunked or r.headers.get("Content-Length") or stored or said):
                raise Refused("a download without a length or an MD5")       # nobody could see that it was cut short
            if stored and stored != str(size) or said and said[1] != base64.b64encode(md5.digest()).decode():
                raise Transient("the download isn't what Cloud Storage says it stores")

    def list(self, bucket: str, prefix: str, page: str | None) -> tuple[list[Item], str | None]:
        """One page: it can be empty although another one follows. An object that was put together from parts has no MD5, and "" here."""
        query = {"prefix": prefix, "maxResults": PAGE, "fields": "items(name,size,md5Hash),nextPageToken", **({"pageToken": page} if page else {})}
        path = _path(OBJECTS, bucket)
        try:
            a = self._json("GET", path, query)
        except Missing as e:
            raise Refused(f"the bucket isn't there. {e}") from None
        try:
            following = a.get("nextPageToken") or None
            if following is not None and not isinstance(following, str):
                raise ValueError
            return [Item(str(x["name"]), int(x["size"]), _md5(x["md5Hash"]) if x.get("md5Hash") else "") for x in a.get("items", [])], following
        except (ValueError, KeyError, TypeError, AttributeError):
            raise Refused("Cloud Storage's answer has another form") from None
