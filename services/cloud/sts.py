"""The two calls that make a job's storage token (plan section 2c, A-105): tokens.Google.

    1. generateAccessToken: a token of the project's sa-job-storage-*, which lives for only the seconds asked for
    2. the exchange at sts.googleapis.com: that token for one with the job's access boundary. Only this one leaves here

The first goes through `ask`, as every client's calls do. The second can't: Google's page says that the Authorization header, which `ask` adds,
can make it fail, and its example sends a form and not JSON. So it is sent from here, once, on a connection of its own, to that one address.
Like `ask` it ends within the time limit, however slowly the answer comes. No error has a token, the boundary or Google's own text in it.

What goes wrong is storage.Transient (another try may help) or gcs.Refused. tokens.answer() turns both into its own refusal.

Pages, read on 30 Dec 2026, below https://docs.cloud.google.com/iam/docs/: reference/credentials/rest/v1/projects.serviceAccounts/generateAccessToken,
reference/sts/rest/v1/TopLevel/token, reference/sts/rest/v1/Options and create-downscoped-short-lived-credentials (the form and its fields).
Only the real service can show:
- that the exchanged token ends no later than the first one. The earlier of the two times counts here, but Google decides (P-0.12);
- whether a boundary above 2,048 characters is taken: the page on Options says that it "should not exceed" that. Nothing is refused here for it;
- whether a narrower scope than cloud-platform is enough for the first token. The account's own rights limit it in any case."""
from __future__ import annotations

import datetime as dt
import json
import re
import socket
import ssl
import threading
import time
from http.client import HTTPSConnection
from typing import Any, Callable
from urllib.parse import urlencode

from services.task.gcs import Refused
from services.task.storage import Transient

HOST, PATH = "sts.googleapis.com", "/v1/token"
FIRST = "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{}:generateAccessToken"       # the page wants the "-"
SCOPE = "https://www.googleapis.com/auth/cloud-platform"
ACCESS_TOKEN = "urn:ietf:params:oauth:token-type:access_token"
EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCOUNT = r"sa-job-storage-[a-z]+@strathe-[a-z]+\.iam\.gserviceaccount\.com"
VISIBLE = r"[\x21-\x7e]+"
ANSWER = 1 << 16                            # bytes; our choice. The page: a token has at most 12,288


def _connection(seconds: float) -> HTTPSConnection:
    return HTTPSConnection(HOST, timeout=seconds, context=ssl.create_default_context())


def _post(form: dict, limit: dt.timedelta) -> tuple[int, bytes] | None:
    """(status, body), or None if there was no whole answer within the limit. A socket's own time limit is only that of one step, so a thread
    does the work and is left alone when the time is over."""
    end = time.monotonic() + limit.total_seconds()
    c, got = _connection(limit.total_seconds()), []

    def work():
        try:
            c.connect()
            if time.monotonic() < end:                      # otherwise the caller has given up
                c.request("POST", PATH, urlencode(form).encode("ascii"), {"Content-Type": "application/x-www-form-urlencoded", "Connection": "close"})
                r = c.getresponse()
                body = r.read(ANSWER + 1)
                if not r.length and len(body) <= ANSWER:    # http.client says nothing if the connection ends too early
                    got.append((r.status, body))
        except Exception:                                   # its text and its traceback could hold the token
            pass
        finally:
            c.close()
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(limit.total_seconds())
    if got:
        return got[0]
    try:
        line: Any = c.sock
        socket.socket.shutdown(line, socket.SHUT_RDWR)
    except (OSError, TypeError):                            # it isn't connected, or is closed already
        pass
    return None


def _refuse(what: str) -> Refused:
    return Refused(f"{what}: Google's answer has another form")


class Google:
    """`account` is the one with the storage rights. `clock` gives the time, with its time zone."""
    def __init__(self, ask: Callable[..., Any], account: str, limit: dt.timedelta, clock: Callable[[], dt.datetime]):
        if not re.fullmatch(ACCOUNT, account):
            raise ValueError("the tokens are made from an account sa-job-storage-* only")
        if limit <= dt.timedelta(0):
            raise ValueError("the time limit must be above 0")
        self._ask, self._account, self._limit, self._clock = ask, account, limit, clock

    def token(self, boundary: dict, seconds: int) -> tuple[str, dt.datetime]:
        if type(seconds) is not int or not 0 < seconds <= 900:              # A-105: less than 15 minutes, and Google's own default is an hour
            raise Refused("a storage token lives for 1 to 900 seconds")
        if not isinstance(boundary, dict) or list(boundary) != ["accessBoundary"]:
            raise Refused("without an access boundary there is no token")   # it would have all the rights of the account
        value, ends = self._first(seconds)
        return self._narrow(value, ends, boundary)

    def _first(self, seconds: int) -> tuple[str, dt.datetime]:
        what = "generateAccessToken"
        a = self._ask("POST", FIRST.format(self._account), {}, {"scope": [SCOPE], "lifetime": f"{seconds}s"})
        value, ends = (a.get("accessToken"), a.get("expireTime")) if isinstance(a, dict) else (None, None)
        if not (isinstance(value, str) and re.fullmatch(VISIBLE, value)):
            raise _refuse(what)
        if not (isinstance(ends, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,9})?Z", ends, re.ASCII)):
            raise _refuse(what)
        try:
            return value, dt.datetime.fromisoformat(ends)
        except ValueError:                                  # the 32nd, for example
            raise _refuse(what) from None

    def _narrow(self, value: str, ends: dt.datetime, boundary: dict) -> tuple[str, dt.datetime]:
        what, asked = "the exchange", self._clock()         # before the request, so that the time it takes makes no token look younger
        got = _post({"grant_type": EXCHANGE, "requested_token_type": ACCESS_TOKEN, "subject_token_type": ACCESS_TOKEN, "subject_token": value,
                     "options": json.dumps(boundary, separators=(",", ":"))}, self._limit)
        if got is None:
            raise Transient(f"{what}: no whole answer in time")
        status, body = got
        if status in (408, 429) or status >= 500:
            raise Transient(f"{what}: {status}")
        if status != 200:
            raise Refused(f"{what}: {status}")
        try:
            a = json.loads(body)
        except (ValueError, RecursionError):
            raise _refuse(what) from None
        narrow = a.get("access_token") if isinstance(a, dict) else None
        if not (isinstance(narrow, str) and re.fullmatch(VISIBLE, narrow)) or a.get("issued_token_type") != ACCESS_TOKEN or a.get("token_type") != "Bearer":
            raise _refuse(what)
        if narrow == value:
            raise Refused(f"{what}: it gave the same token back")           # that one has no boundary
        if "expires_in" in a:                               # the page: it is there for a service account's token
            left = a["expires_in"]
            if type(left) is not int or not 0 < left <= 43200:              # 12 hours, the most that any token of an account may live
                raise _refuse(what)
            ends = min(ends, asked + dt.timedelta(seconds=left))
        return narrow, ends
