"""One request to Google or GitHub, with nothing but Python's own library (plan section 2c; T0-11W).

    ask = caller(Settings.request_timeout)
    ask(method, url, query={}, body=None) -> dict        the answer's JSON; a list from the calls that stream, such as Firestore's runQuery

    fetch = fetcher(Settings.request_timeout)            for what isn't JSON: a file, or an image's manifest
    fetch(method, url, query={}, headers={}, data=None, token=True) -> (status, headers, bytes)

ask knows Google's APIs and GitHub's. fetch knows Google's APIs and the image registry, and gives back 2xx and 3xx as they are. With
token=False it gets any https address, one that the registry named for example, as it stands and without our token. Of the caller's headers it
sends only Accept, Accept-Encoding and Content-Type. For both:

Exactly one request, on a connection of its own. It is never repeated here and never sent on to another address. For Google it carries the
token of the machine's own account, asked of the metadata server each time, and for GitHub none. All of it, the token included, ends within
the time limit, however slowly the answer comes, and after that nothing more is sent. What comes back, or doesn't, becomes one of these.
Each has .status (None without an answer) and .reason (Google's one word, or ""):

    Missing     404, if the service itself says so: with its own form of an error, in Google's with this same code
    Exists      409, or 412 to a POST, in the same way
    Transient   408, 429, 499, 5xx, no answer, one that is cut short or can't be read, a 409 or 412 that isn't in the service's own form,
                GitHub's 403 if it is about its limits, and ABORTED. That is a 409 too, but it says that another transaction was faster.
                **The request may have been carried out all the same,** except after ABORTED
    Refused     anything else: Google said no and did nothing. Also a 404 that isn't in the service's own form, for example of a wrong address,
                what is refused here before it is sent, and a machine without a token

So a caller may take Refused as "it wasn't done", and nothing else. No error has the token, the address or Google's own text in it.

Pages, read on 30 Dec 2026, below https://docs.cloud.google.com/: compute/docs/access/authenticate-workloads (the token; the metadata server
returns the same one until 5 minutes before its end), compute/docs/troubleshooting/troubleshoot-metadata-server (its 429 and 503 pass, and
tokens that it has kept aren't limited), run/docs/container-contract (the same address on Cloud Run), firestore/native/docs/understand-error-codes
(ABORTED). Also https://google.aip.dev/193 (the error's form) and, below https://docs.github.com/en/rest/using-the-rest-api/,
getting-started-with-the-rest-api and rate-limits-for-the-rest-api. The registry's form of an error: the distribution-spec of
https://github.com/opencontainers.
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
GITHUB, REGISTRY = "api.github.com", "us-central1-docker.pkg.dev"
URL = re.compile(r"https://([a-z0-9-]+(?:\.[a-z0-9-]+)+)(/[A-Za-z0-9/._~!$&'()*+,;=:@%-]*)")
ANYWHERE = re.compile(r"https://([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z][A-Za-z0-9-]*)(/[!-\"$-~]*)")          # no user, port, number or fragment
HEADERS = ("Accept", "Accept-Encoding", "Content-Type")     # what a caller of fetch may set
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
        c.putrequest(method, target, skip_accept_encoding=True)             # Python would add one of its own to the caller's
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


def _within(end: float, host: str, method: str, target: str, headers: Mapping[str, str], data: bytes | None):
    """The same, or None if there was no whole answer by then. The time limit of a socket is only that of one step, and none at all while a
    name is looked up. So a thread does the work, and is left alone when the time is over."""
    got: list = []
    line: list = []

    def work():
        try:
            got.append(_exchange(host, method, target, headers, data, end, line))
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


def _json(text: bytes):
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def _reason(e) -> str:
    """The name of Google's error: `status` in the newer form, the first `reason` in the older one."""
    try:
        reason = e.get("status") or e["errors"][0]["reason"]
        return reason if re.fullmatch(r"[A-Za-z0-9_]{1,63}", reason) else ""
    except (KeyError, IndexError, TypeError, AttributeError):
        return ""


def _word(host: str, status: int, answer) -> str | None:
    """The error's name, or "" if it has none; None if this isn't the service's own form of an error, so that somebody else may have answered."""
    try:
        if host == GITHUB:
            return "" if isinstance(answer["message"], str) and str(answer.get("status", status)) == str(status) else None
        if host == REGISTRY:
            code = answer["errors"][0]["code"]
            return code if re.fullmatch(r"[A-Za-z0-9_]{1,63}", code) else None
        e = (answer[0] if isinstance(answer, list) else answer)["error"]                    # a call that streams puts it in a list
        return _reason(e) if host.endswith(".googleapis.com") and type(e["code"]) is int and e["code"] == status else None
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


def _service(host: str) -> str:
    known = host in (GITHUB, REGISTRY) or host.endswith(".googleapis.com")
    return ".".join(host.split(".")[-3:]) if known else "another address"                   # what stands before it can be a bucket's name


def _failed(host: str, method: str, status: int, word: str | None, headers) -> Exception:
    limited = host == GITHUB and status == 403 and (headers.get("Retry-After") or headers.get("X-RateLimit-Remaining") == "0")
    if status in (408, 429, 499) or not 200 <= status < 500 or word == "ABORTED" or limited or word is None and status in (409, 412):
        kind: type[Exception] = Transient
    elif status == 404 and word is not None:
        kind = Missing
    elif status == 409 or (method, status) == ("POST", 412):
        kind = Exists
    else:
        kind = Refused
    return failure(kind, f"{_service(host)}: {status} {word or ''}".rstrip(), status, word or "")


def _text(value) -> str:
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) not in (str, int):
        raise TypeError("a value of the query is neither text, a whole number nor a truth value")
    return str(value)


def _seconds(limit: dt.timedelta) -> float:
    if limit.total_seconds() <= 0:
        raise ValueError("the time limit must be above 0")
    return limit.total_seconds()


def _ours(url: str, also: str) -> tuple[str, str]:
    """(host, path) of an address that may get our token, or of `also`."""
    m = URL.fullmatch(url)
    if m is None or not (m[1].endswith(".googleapis.com") or m[1] == also) or {".", ".."} & {unquote(x) for x in m[2].split("/")}:
        raise failure(Refused, "not an address that this may ask")
    return m[1], m[2]


def _once(end: float, host: str, method: str, target: str, query: Mapping[str, Any], headers: dict, data: bytes | None, token: bool):
    """(status, headers, body) of the one request, or Transient."""
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        raise failure(Refused, "not a method that this knows")
    pairs = [(k, _text(x)) for k, v in query.items() for x in (v if isinstance(v, (list, tuple)) else [v])]
    if pairs:
        target += "?" + urlencode(pairs, quote_via=quote, safe="")
    headers = {"User-Agent": "python-http.client", "Connection": "close", "Accept-Encoding": "identity", **headers}   # GitHub wants the first
    if data is not None or method not in ("GET", "DELETE"):
        headers["Content-Length"] = str(len(data or b""))
    if token:
        headers["Authorization"] = f"Bearer {_token(end)}"
    got = _within(end, host, method, target, headers, data)
    if got is None:
        raise failure(Transient, f"{_service(host)}: no whole answer in time")
    return got


def caller(limit: dt.timedelta) -> Callable[..., Any]:
    seconds = _seconds(limit)

    def ask(method: str, url: str, query: Mapping[str, Any] = {}, body: dict | None = None) -> Any:
        end = time.monotonic() + seconds
        host, path = _ours(url, GITHUB)
        data = None if body is None else json.dumps(body, allow_nan=False).encode("ascii")
        headers = {} if data is None else {"Content-Type": "application/json"}
        if host == GITHUB:
            headers |= {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        status, names, text = _once(end, host, method, path, query, headers, data, host != GITHUB)
        answer = _json(text) if text or status != 204 else {}
        if not 200 <= status < 300:
            raise _failed(host, method, status, _word(host, status, answer), names)
        if not isinstance(answer, (dict, list)):            # it said yes, so this can't be Refused
            raise failure(Transient, f"{_service(host)}: {status}, but its answer can't be read", status)
        for part in answer if isinstance(answer, list) else ():
            if isinstance(part, dict) and "error" in part:  # the stream had begun when it failed
                code = part["error"].get("code") if isinstance(part["error"], dict) else None
                raise _failed(host, method, code if type(code) is int and code >= 400 else 500, _reason(part["error"]), names)
        return answer
    return ask


def fetcher(limit: dt.timedelta) -> Callable[..., tuple[int, Any, bytes]]:
    seconds = _seconds(limit)

    def fetch(method: str, url: str, query: Mapping[str, Any] = {}, headers: Mapping[str, str] = {}, data: bytes | None = None, token: bool = True):
        end = time.monotonic() + seconds
        given = {k.title(): v for k, v in headers.items()}
        if len(given) != len(headers) or not set(given) <= set(HEADERS) or not all(re.fullmatch(r"[ -~]*", v) for v in given.values()):
            raise failure(Refused, "not a header that this may send")
        if data is not None and not isinstance(data, bytes):
            raise TypeError("what is sent must be bytes")
        if token:
            host, target = _ours(url, REGISTRY)
        else:
            m = ANYWHERE.fullmatch(url)
            if m is None or m[1].lower() == METADATA or method != "GET" or query or data is not None:
                raise failure(Refused, "without the token only a GET of a whole https address")        # not of the machine's own tokens
            host, target = m[1].lower(), m[2]
        status, names, body = _once(end, host, method, target, query, given, data, token)
        if not 200 <= status < 400:
            raise _failed(host, method, status, _word(host, status, _json(body)), names)
        return status, names, body
    return fetch
