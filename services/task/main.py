"""The program that Batch starts in each container, for a task and for the job's finalization (plan section 2c; A-067, A-101, A-103; T0-11Q).

    python -m services.task.main <module>:<function> [arguments]      one task: attempt.run_task(), whose work is function(task, *arguments)
    python -m services.task.main --finalize                           the finalization: finalize.finalize()

In this order, and each refusal comes before anything is computed:
  1. the variables that the coordinator and the image give are there and well formed, the image is of the job's commit, and the work is in our own
     code, not in a library;
  2. it isn't past the job's deadline, and from here on the process ends at it, the finalization too: W prices the machines only until then
     (A-101, A-106);
  3. the coordinator gives a storage token for this job, to the VM's own identity. It is renewed before it ends, at the next request to storage;
  4. a task's definition.json is the one that was reserved, by its SHA-256, and names this very command.

Then the process ends with the exit code of the task or the finalization, also if a thread is left, or a child process that still writes.
All that the process and its children write goes through one CutLog. No token is in a message, a repr() or a file.

Not here: the client for Cloud Storage. main() takes it as `connect`."""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.client import HTTPException
from importlib.machinery import PathFinder
from pathlib import Path

from jobs.schema import limits
from services.task.attempt import CutLog, log_share, run_task
from services.task.finalize import finalize
from services.task.storage import FAILED, LIMIT, OK, REFUSED, STORAGE, Deadline, Limits, Metered, Missing, Stop, Transient, utcnow

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ("-m", "services.task.main")      # a definition's args begin with it, and its command is python
FINALIZE = "--finalize"
WORK = r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*"
FORMS = {
    "STRATHE_JOB_ID": r"[a-z0-9][a-z0-9_-]{0,62}", "STRATHE_RESERVATION_ID": r"[0-9a-f]{32}",
    "STRATHE_RESULTS_BUCKET": r"strathe-results(?:-restricted)?", "STRATHE_COORDINATOR": r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)+",
    "STRATHE_DEADLINE": r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", "STRATHE_DEFINITION_SHA256": r"[0-9a-f]{64}",
    "STRATHE_COMMIT": r"[0-9a-f]{40}",      # the definition's git_sha
    "STRATHE_GIT_SHA": r"[0-9a-f]{40}"}     # the image's own, from the Dockerfile

METADATA = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"
#                                             https://docs.cloud.google.com/compute/docs/instances/verifying-instance-identity, read 30 Dec 2026
TIMEOUT = 30                                # seconds for one answer; our choice
ANSWER = 2**16                              # bytes of one answer; our choice, far above a token's length
WAITS = (1, 2, 4, 8, 16, 32)                # seconds between the tries for the first token. Our choice: Batch doesn't retry the exit code after them
RENEW = dt.timedelta(minutes=5)             # a token lives for 14 minutes (tokens.py), so it is renewed after 9
LEAST = dt.timedelta(minutes=1)             # an old token serves until here, if the coordinator can't be reached for a new one
READS = 3                                   # tries for definition.json. Every valid definition leaves an attempt at least 3 Class B requests (limits.needed),
#                                             so an attempt that ends here never sent more than the finalization counts for it
DRAIN = 5                                   # seconds for the last output, before the process ends without it


# ---------------------------------------------------------------- the token

@dataclass(frozen=True)
class Token:
    value: str = field(repr=False)
    expires: dt.datetime


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):         # another address would get our identity
        return None


_open = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect).open


def _answer(who: str, request: urllib.request.Request) -> str:
    """The body of a 200. Transient if another try may help, otherwise Stop. Neither repeats the request or the answer, which can hold a token."""
    try:
        with _open(request, timeout=TIMEOUT) as r:
            status, body = r.status, r.read(ANSWER + 1)
            if r.length and len(body) <= ANSWER:                             # read(n) says nothing if the connection breaks off
                status = "cut short"
    except urllib.error.HTTPError as e:
        status, body = e.code, b""
        e.close()
    except (OSError, HTTPException) as e:                                    # URLError and a timeout are OSErrors
        status, body = type(e).__name__, b""
    if status == 200 and len(body) <= ANSWER:
        return body.decode("utf-8", "replace")
    if isinstance(status, str) or status in (408, 429) or status >= 500:
        raise Transient(f"{who} doesn't answer: {status}")
    raise Stop(REFUSED, f"{who} refused: {status}" if status != 200 else f"{who}: its answer is too long")


def ask(address: str, reservation: str) -> Token:
    """One request for this job's token. The VM's identity token goes along twice: Cloud Run checks the one in X-Serverless-Authorization and
    takes its signature off, and the coordinator checks the signature of the other one itself
    (https://docs.cloud.google.com/run/docs/authenticating/service-to-service, read 30 Dec 2026)."""
    query = urllib.parse.urlencode({"audience": address, "format": "full"})             # full: with the VM in it, which the coordinator wants
    me = _answer("the metadata server", urllib.request.Request(f"{METADATA}?{query}", headers={"Metadata-Flavor": "Google"})).strip()
    if not re.fullmatch(r"[\w-]+\.[\w-]+\.[\w-]+", me, re.ASCII):
        raise Stop(REFUSED, "the metadata server's answer isn't an identity token")
    headers = {"Authorization": f"Bearer {me}", "X-Serverless-Authorization": f"Bearer {me}", "Content-Type": "application/json"}
    text = _answer("the coordinator", urllib.request.Request(f"{address}/token", json.dumps({"reservation_id": reservation}).encode(), headers, method="POST"))
    try:
        a = json.loads(text)
        value, expires = a["token"], dt.datetime.fromisoformat(a["expires"])
        good = a["service"] == "strathe-coordinator" and re.fullmatch(r"[\x21-\x7e]+", value) and expires.tzinfo is not None
    except (ValueError, KeyError, TypeError):
        good = False
    if not good:
        raise Stop(REFUSED, "the coordinator's answer has another form")
    return Token(value, expires)


class Tokens:
    """get() gives a token that lives for at least LEAST, and asks for a new one from RENEW before the end on. For several threads."""

    def __init__(self, new, now=utcnow):
        self.new, self.now, self.lock = new, now, threading.Lock()
        self.token: Token | None = None

    def _left(self) -> dt.timedelta:
        return self.token.expires - self.now() if self.token else dt.timedelta(0)

    def get(self) -> str:
        with self.lock:
            if self._left() < RENEW:
                try:
                    self.token = self.new()
                except Transient:
                    if self._left() < LEAST:
                        raise
            if self.token is None or self._left() < LEAST:
                raise Stop(REFUSED, "the coordinator's token has ended, or ends within a minute")
            return self.token.value


def _first(tokens: Tokens, sleep) -> None:
    for wait in (*WAITS, None):
        try:
            tokens.get()
            return
        except Transient as e:
            if wait is None:
                raise Stop(STORAGE, f"no token after {len(WAITS) + 1} tries: {e}") from None
        sleep(wait)


# ---------------------------------------------------------------- the output, and the end

class Output:
    """Takes over the process's standard output and error. What is written waits in a pipe until begin() says how much may be logged, and then
    goes through one CutLog to the real output. finish() ends the process, whatever else still runs."""

    def __init__(self):
        self.real, self.ending = os.dup(1), threading.Lock()
        self.reader: threading.Thread | None = None
        self.pipe, end = os.pipe()
        for stream in (sys.stdout, sys.stderr):
            stream.flush()
        for n in (1, 2):
            os.dup2(end, n)
        os.close(end)

    def begin(self, limit: int) -> threading.Thread:
        self.reader = threading.Thread(target=self._copy, args=(CutLog(self._pass, limit),), daemon=True)
        self.reader.start()
        return self.reader

    def _pass(self, data: bytes) -> None:
        try:
            while data:
                data = data[os.write(self.real, data):]
        except OSError:                     # nobody listens any more. The pipe is still emptied, or the task would wait for ever
            pass

    def _copy(self, log: CutLog) -> None:
        while data := os.read(self.pipe, 2**16):
            log.write(data)
        log.close()

    def finish(self, code: int) -> None:
        """Doesn't return. A child process can keep the pipe open and another thread can hold a stream, so nothing here is waited for longer than DRAIN."""
        if not self.ending.acquire(blocking=False):
            threading.Event().wait()        # another thread is ending the process
        try:
            timer = threading.Timer(DRAIN, os._exit, (code,))
            timer.daemon = True
            timer.start()
            reader = self.reader or self.begin(limits.LOG_LEAST)
            _flush(sys.stdout, sys.stderr)
            nothing = os.open(os.devnull, os.O_WRONLY)
            for n in (1, 2):
                os.dup2(nothing, n)         # the pipe's last ends in this process
            reader.join(DRAIN)
        finally:
            os._exit(code)


def _flush(*streams) -> None:
    for stream in streams:
        try:
            stream.flush()
        except Exception:                   # the work may have closed it, or put something else in its place
            pass


def say(text: str) -> None:
    """One line, after what the work wrote. It goes to file descriptor 1 itself, whatever the work did to sys.stdout, and it neither fails nor waits
    for longer than DRAIN: the work is over then, its deadline is disarmed, and the process must still come to its end."""
    def write():
        _flush(sys.stdout)
        data = f"{text}\n".encode("utf-8", "backslashreplace")
        try:
            while data:
                data = data[os.write(1, data):]
        except OSError:                     # the work closed it
            pass
    try:
        writer = threading.Thread(target=write, daemon=True)
        writer.start()
        writer.join(DRAIN)
    except RuntimeError:                    # no thread can be started
        pass


# ---------------------------------------------------------------- one task, or the finalization

def settings(environ) -> dict:
    for name, form in FORMS.items():
        if not re.fullmatch(form, environ.get(name, ""), re.ASCII):
            raise Stop(REFUSED, f"{name} is missing or malformed")
    e = {name: environ[name] for name in FORMS}
    try:
        e["STRATHE_DEADLINE"] = dt.datetime.strptime(e["STRATHE_DEADLINE"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        raise Stop(REFUSED, "STRATHE_DEADLINE isn't a time") from None
    if e["STRATHE_GIT_SHA"] != e["STRATHE_COMMIT"]:
        raise Stop(REFUSED, f"this image is of the commit {e['STRATHE_GIT_SHA']}, but the job's is {e['STRATHE_COMMIT']}")
    return e


def definition(store, e: dict, argv: list[str], deadline: Deadline, sleep) -> tuple[dict, int]:
    """The merged definition that was reserved, from the job's folder, and how many requests that took."""
    name = f"results/{e['STRATHE_JOB_ID']}/definition.json"
    io = Metered(store, Limits(0, READS, 0, 0, 0), deadline, sleep=sleep)
    try:
        d = json.loads(io.read(e["STRATHE_RESULTS_BUCKET"], name))
        found = hashlib.sha256(limits.encode(d)[:-1]).hexdigest()            # as definition_sha256() in reservations.py
    except Missing:
        raise Stop(REFUSED, f"{name} isn't there") from None
    except Stop as stop:
        if stop.code == LIMIT:
            raise Stop(STORAGE, f"{name}: storage still fails after {READS} tries") from None
        raise
    except ValueError:
        found = None
    if found != e["STRATHE_DEFINITION_SHA256"]:
        raise Stop(REFUSED, f"{name} isn't the definition that was reserved")
    if (d["command"], d["args"]) != ("python", [*PROGRAM, *argv]):
        raise Stop(REFUSED, "this isn't the command of the job's definition")
    return d, io.used["class_b"]


def ours(module: str) -> bool:
    """Whether the file that Python would load for the module is in this repository. Nothing is imported for it. Only this file counts: a library
    may also have a folder that is called jobs or scripts, as our packages without an __init__.py are."""
    path: list[str] | None = None
    origin: str | None = None
    for part in module.split("."):
        spec = PathFinder.find_spec(part, path)                              # not the full name: Python would then want its parents imported
        if spec is None:
            return False
        path, origin = list(spec.submodule_search_locations or []), spec.origin
    return origin is not None and Path(origin).resolve().is_relative_to(ROOT)


def work(name: str, arguments: list[str]):
    """The work, imported only when it is called: so an import that fails is a failure of the work, with a record of the attempt. An error that
    isn't an Exception, as asyncio.CancelledError, becomes one: run_task() takes the others for the process being killed."""
    module, function = name.split(":")

    def call(task):
        try:
            return getattr(importlib.import_module(module), function)(task, *arguments)
        except (Exception, SystemExit, KeyboardInterrupt):                   # run_task() knows these
            raise
        except BaseException as e:
            raise RuntimeError(f"{type(e).__name__}: {e}") from e
    return call


def run(argv: list[str], environ, out: Output, connect, new, sleep=time.sleep) -> int:
    """The exit code. `connect` makes the store of storage.py from a function that gives the token of the moment; `new` is ask()."""
    guard = None
    try:
        e, final = settings(environ), argv == [FINALIZE]
        if final:
            out.begin(limits.FINALIZE_LOG)
        else:
            index = environ.get("BATCH_TASK_INDEX", "")
            if not re.fullmatch(r"0|[1-9]\d{0,8}", index, re.ASCII):
                raise Stop(REFUSED, "BATCH_TASK_INDEX is missing or malformed")
            if not argv or not re.fullmatch(WORK, argv[0], re.ASCII):
                raise Stop(REFUSED, f"the first argument must be {FINALIZE} alone, or the work as module:function")
            if not ours(argv[0].split(":")[0]):
                raise Stop(REFUSED, "the work isn't in our own code")
        guard = Deadline(e["STRATHE_DEADLINE"], kill=out.finish)
        guard.check()
        guard.arm()
        tokens = Tokens(lambda: new(e["STRATHE_COORDINATOR"], e["STRATHE_RESERVATION_ID"]))
        _first(tokens, sleep)
        store, job = connect(tokens.get), {"reservation": e["STRATHE_RESERVATION_ID"], "bucket": e["STRATHE_RESULTS_BUCKET"]}
        if final:
            m = finalize(e["STRATHE_JOB_ID"], store=store, deadline=guard, sleep=sleep, **job)
            guard.disarm()
            say(f"finalization: exit {OK}: manifest.json names {len(m['outputs'])} files")
            return OK
        d, before = definition(store, e, argv, guard, sleep)
        out.begin(max(log_share(d), limits.LOG_LEAST))                       # run_task() refuses a smaller share, and needs room to say so
        guard.disarm()                                                       # run_task() arms its own
        folder = Path(environ.get("STRATHE_WORK_DIR") or tempfile.gettempdir()) / "strathe"
        return run_task(d, int(index), store=store, deadline=Deadline(e["STRATHE_DEADLINE"], kill=out.finish), folder=folder,
                        work=work(argv[0], argv[1:]), sleep=sleep, say=say, environ=environ, before=before, **job)
    except Stop as e:
        code, why = e.code or FAILED, str(e)
    except BaseException as e:                                               # nothing may leave the process without its end
        code, why = FAILED, f"{type(e).__name__}: {e}"
    if guard:
        guard.disarm()
    say(f"{'finalization' if argv == [FINALIZE] else 'task'}: exit {code}: {why}")
    return code


def no_store(token):
    raise Stop(REFUSED, "this version has no client for Cloud Storage yet")


def main(argv=None, environ=os.environ, connect=no_store, new=ask, sleep=time.sleep) -> None:
    out = Output()
    code = FAILED
    try:
        code = run(sys.argv[1:] if argv is None else argv, environ, out, connect, new, sleep)
    finally:                                # also if run() fails: a thread that the work left would keep the process alive, past any deadline
        out.finish(code)


if __name__ == "__main__":
    main()
