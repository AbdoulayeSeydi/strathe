"""One request to one of Google's JSON APIs, or GitHub's, with nothing but Python's own library (plan section 2c; T0-11W).

    ask = caller(Settings.request_timeout)
    ask(method, url, query={}, body=None) -> dict        the answer's JSON; a list from the calls that stream, such as Firestore's runQuery

Exactly one request, on a connection of its own. It is never repeated here and never sent on to another address. For Google it carries the
token of the machine's own account, asked of the metadata server each time, and for GitHub none. All of it, the token included, ends within
the time limit, however slowly the answer comes, and after that nothing more is sent. What comes back, or doesn't, becomes one of these.
Each has .status (None without an answer) and .reason (Google's one word, or ""):

    Missing     404
    Exists      409, or 412 to a POST
    Transient   408, 429, 499, 5xx, no answer, one that is cut short or can't be read, GitHub's 403 if it is about its limits, and
                ABORTED. That is a 409 too, but it says that another transaction was faster. **The request may have been carried out all
                the same,** except after ABORTED
    Refused     anything else: Google said no and did nothing. Also what is refused here before it is sent, and a machine without a token

So a caller may take Refused as "it wasn't done", and nothing else. No error has the token, the address or Google's own text in it.

Pages, read on 30 Dec 2026, below https://docs.cloud.google.com/: compute/docs/access/authenticate-workloads (the token; the metadata server
returns the same one until 5 minutes before its end), compute/docs/troubleshooting/troubleshoot-metadata-server (its 429 and 503 pass, and
tokens that it has kept aren't limited), run/docs/container-contract (the same address on Cloud Run), firestore/native/docs/understand-error-codes
(ABORTED). Also https://google.aip.dev/193 (the error's form) and, below https://docs.github.com/en/rest/using-the-rest-api/,
getting-started-with-the-rest-api and rate-limits-for-the-rest-api.
Not on these pages: that ABORTED comes as 409, and in which form an error comes in the middle of a stream. Every form that is known is read.
Only a real call can show: the first, the second, and that Cloud Run's metadata server keeps a token as Compute Engine's does."""
from __future__ import annotations

import datetime as dt
import json
import re
import socket
import ssl
import threading
import time
from http.client import HTTPConnection, HTTPSConnection
from typing import Any, Callable, Mapping
from urllib.parse import quote, unquote, urlencode

from services.task.gcs import Refused
from services.task.storage import Exists, Missing, Transient

METADATA, TOKEN = "metadata.google.internal", "/computeMetadata/v1/instance/service-accounts/default/token"
GITHUB = "api.github.com"
URL = re.compile(r"https://([a-z0-9-]+(?:\.[a-z0-9-]+)+)(/[A-Za-z0-9/._~!$&'()*+,;=:@%-]*)")
ANSWER = 1 << 26                            # bytes; our choice. All reservations of the project come in one answer


def failure(kind: type[Exception], text: str, status: int | None = None, reason: str = "") -> Exception:
    e = kind(text)
    vars(e).update(status=status, reason=reason)
    return e


def _connection(host: str, timeout: float) -> HTTPConnection:
    if host == METADATA:                                    # inside the machine, without TLS
        return HTTPConnection(host, timeout=timeout)
    return HTTPSConnection(host, timeout=timeout, context=ssl.create_default_context())


def _exchange(host: str, method: str, target: str, headers: Mapping[str, str], data: bytes | None, end: float, line: list):
    """(status, headers, body) of one request."""
    c = _connection(host, max(end - time.monotonic(), 0.001))
    line.append(c)
    try:
        c.connect()
        left = end - time.monotonic()
        if left <= 0:
            raise TimeoutError                              # the caller has given up: a request must not arrive later than it thinks
        c.sock.settimeout(left)
        c.putrequest(method, target)
        for name, value in headers.items():
            c.putheader(name, value)
        c.endheaders(data)
        r = c.getresponse()
        body = r.read(ANSWER + 1)
        if r.length or len(body) > ANSWER:                  # http.client says nothing if the connection ends too early
            raise EOFError
        return r.status, r.headers, body
    finally:
        c.close()


def _within(end: float, host: str, *request):
    """The same, or None if there was no whole answer by then. The time limit of a socket is only that of one step, and none at all while a
    name is looked up. So a thread does the work, and is left alone when the time is over."""
    got: list = []
    line: list = []

    def work():
        try:
            got.append(_exchange(host, *request, end, line))
        except Exception:                                   # its text and its traceback could hold the request
            got.append(None)
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(max(end - time.monotonic(), 0))
    if got:
        return got[0]
    for c in line:                                          # what is still being sent or read ends now
        try:
            socket.socket.shutdown(c.sock, socket.SHUT_RDWR)
        except (OSError, TypeError):                        # it isn't connected, or is closed already
            pass
    return None


def _token(end: float) -> str:
    answer = _within(end, METADATA, "GET", TOKEN, {"Metadata-Flavor": "Google"}, None)
    if answer is None or answer[0] == 429 or answer[0] >= 500:
        raise failure(Transient, "the metadata server gives no token now")
    try:
        token = json.loads(answer[2])["access_token"] if answer[0] == 200 else ""
        if re.fullmatch(r"[\x21-\x7e]+", token):
            return token
    except (ValueError, KeyError, TypeError, RecursionError):
        pass
    raise failure(Refused, f"the metadata server has no token for this machine: {answer[0]}")


def _reason(answer) -> str:
    """The error's name: `status` in the newer form, the first `reason` in the older one. A call that streams puts it in a list."""
    try:
        e = (answer[0] if isinstance(answer, list) else answer)["error"]
        reason = e.get("status") or e["errors"][0]["reason"]
        return reason if re.fullmatch(r"[A-Za-z0-9_]{1,63}", reason) else ""
    except (KeyError, IndexError, TypeError, AttributeError):
        return ""


def _failed(host: str, method: str, status: int, reason: str, headers) -> Exception:
    service = ".".join(host.split(".")[-3:])                # what stands before it can be a bucket's name
    limited = host == GITHUB and status == 403 and (headers.get("Retry-After") or headers.get("X-RateLimit-Remaining") == "0")
    if status in (408, 429, 499) or not 200 <= status < 500 or reason == "ABORTED" or limited:
        kind: type[Exception] = Transient
    elif status == 404:
        kind = Missing
    elif status == 409 or (method, status) == ("POST", 412):
        kind = Exists
    else:
        kind = Refused
    return failure(kind, f"{service}: {status} {reason}".rstrip(), status, reason)


def _text(value) -> str:
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) not in (str, int):
        raise TypeError("a value of the query is neither text, a whole number nor a truth value")
    return str(value)


def caller(limit: dt.timedelta) -> Callable[..., Any]:
    seconds = limit.total_seconds()
    if seconds <= 0:
        raise ValueError("the time limit must be above 0")

    def ask(method: str, url: str, query: Mapping[str, Any] = {}, body: dict | None = None) -> Any:
        end = time.monotonic() + seconds
        m = URL.fullmatch(url)
        if m is None or not (m[1].endswith(".googleapis.com") or m[1] == GITHUB) or {".", ".."} & {unquote(x) for x in m[2].split("/")}:
            raise failure(Refused, "not an address of Google's APIs or GitHub's")           # nobody else gets the token
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise failure(Refused, "not a method that this knows")
        host, target = m[1], m[2]
        pairs = [(k, _text(x)) for k, v in query.items() for x in (v if isinstance(v, (list, tuple)) else [v])]
        if pairs:
            target += "?" + urlencode(pairs, quote_via=quote, safe="")
        data = None if body is None else json.dumps(body, allow_nan=False).encode("ascii")
        headers = {"User-Agent": "python-http.client", "Connection": "close"}               # GitHub refuses a request without the first
        if data is not None:
            headers["Content-Type"] = "application/json"
        if data is not None or method not in ("GET", "DELETE"):
            headers["Content-Length"] = str(len(data or b""))
        if host == GITHUB:
            headers |= {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        else:
            headers["Authorization"] = f"Bearer {_token(end)}"
        got = _within(end, host, method, target, headers, data)
        if got is None:
            raise failure(Transient, f"{'.'.join(host.split('.')[-3:])}: no whole answer in time")
        status, names, text = got
        try:
            answer = json.loads(text) if text or status != 204 else {}
        except (ValueError, RecursionError):
            answer = None
        if not 200 <= status < 300:
            raise _failed(host, method, status, _reason(answer), names)
        if not isinstance(answer, (dict, list)):            # it said yes, so this can't be Refused
            raise failure(Transient, f"{'.'.join(host.split('.')[-3:])}: {status}, but its answer can't be read", status)
        for part in answer if isinstance(answer, list) else ():
            if isinstance(part, dict) and "error" in part:  # the stream had begun when it failed
                code = part["error"].get("code") if isinstance(part["error"], dict) else None
                raise _failed(host, method, code if type(code) is int and code >= 400 else 500, _reason(part), names)
        return answer
    return ask
