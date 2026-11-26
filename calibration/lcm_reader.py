"""
lcm_reader.py -- read the fields an ingest spec names straight out of LCM logs (lcm-logger's event logs), and put
them on one uniform time grid (PROJECT_STATUS.md #94; calibration/LOG_FORMATS.md).

Used by data_ingestion.py when an ingest spec says `source: {format: lcm, lcm_types: [my_types/*.lcm]}`. Needs the
`lcm` Python package (pip install lcm; it ships lcm-gen). Your message definitions (.lcm files) are turned into
Python with lcm-gen once and cached under ~/.strathe/lcm_types; each message is decoded by its type's fingerprint, so
the channel's name doesn't have to say its type.

Columns are `<CHANNEL>.<field>`, with `[i]` for array elements and dots into nested types:
    STATE_ESTIMATE.vel_body[0]        an array element
    THRUSTER_CMD.pwm[3]
    NAV.pose.orientation[2]           a field of a nested type
A channel name with dots in it works too: the longest channel in the log that the reference starts with is used.

Time: `stamp: header` (the default) uses the message's own `utime` field when it has one (microseconds, Unix time,
the LCM convention), else the time lcm-logger received it; `stamp: receive` always uses the receive time. Both are
Unix time, so the session date can come from the recording.
"""
from __future__ import annotations

import glob
import hashlib
import importlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import sysconfig
from typing import Optional, Sequence

from rosbag_reader import series_to_grid

CACHE = os.path.join(os.path.expanduser("~"), ".strathe", "lcm_types")
COLUMN_KINDS = ("scalar", "array element", "nested type")   # what a column reference can name
_PART = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)((?:\[\d+\])*)")


class LcmLogError(ValueError):
    pass


def _is_windows() -> bool:
    return os.name == "nt"


# Windows' "a DLL it needs wasn't found" (STATUS_DLL_NOT_FOUND), as Python reports the exit code, unsigned and signed
_DLL_NOT_FOUND = (0xC0000135, 0xC0000135 - 2 ** 32)


def _lcm_gen() -> str:
    """lcm-gen's path: the one the running Python's lcm installed (its own folder, then its scripts folder: a venv that
    isn't activated still has it there), else whichever is on PATH. This Python's own comes first because its DLLs are
    the ones put on PATH on Windows, and a different Python's lcm-gen on PATH may not match them. On Windows it's
    lcm-gen.exe, which a plain lcm-gen path misses."""
    names = ("lcm-gen.exe", "lcm-gen") if _is_windows() else ("lcm-gen",)
    for d in dict.fromkeys([os.path.dirname(sys.executable), sysconfig.get_path("scripts")]):
        for name in names:
            if d and os.path.isfile(os.path.join(d, name)):
                return os.path.join(d, name)
    found = shutil.which("lcm-gen")
    if found:
        return found
    raise LcmLogError("reading LCM logs needs lcm-gen, which comes with the lcm package: pip install lcm")


def _run_lcm_gen(exe: str, args: Sequence[str], **kw):
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True, env=_lcm_gen_env(), **kw)
    except OSError as e:   # not an executable, blocked, removed since it was found
        raise LcmLogError(f"lcm-gen ({exe}) couldn't start: {e}") from e


def _lcm_dll_dirs() -> list:
    """The folders the PyPI lcm wheel keeps lcm-gen.exe's DLLs in on Windows: the lcm package's own folder (glib, iconv,
    intl, pcre2) and site-packages\\bin (lcm.dll). Neither is on the DLL search path, so lcm-gen.exe can't start unless
    they're put on its PATH."""
    try:
        spec = importlib.util.find_spec("lcm")
    except (ImportError, ValueError):
        spec = None
    dirs = []
    for pkg in (getattr(spec, "submodule_search_locations", None) or []):
        dirs += [pkg, os.path.join(os.path.dirname(pkg), "bin")]
    return [d for d in dict.fromkeys(dirs) if os.path.isdir(d)]


def _lcm_gen_env() -> Optional[dict]:
    """The environment to run lcm-gen in: on Windows, PATH starts with the lcm wheel's DLL folders; elsewhere None
    (inherit this one)."""
    if not _is_windows():
        return None
    env = dict(os.environ)
    dirs = _lcm_dll_dirs()
    if dirs:
        env["PATH"] = os.pathsep.join(dirs + ([env["PATH"]] if env.get("PATH") else []))
    return env


def _lcm_gen_failed(r, exe: str, doing: str = "couldn't read your type files") -> str:
    if r.returncode in _DLL_NOT_FOUND:
        where = ", ".join(_lcm_dll_dirs()) or "none found: is lcm installed in this Python?"
        return (f"lcm-gen ({exe}) couldn't start: Windows couldn't find a DLL it needs (0xC0000135). Strathe puts the "
                f"lcm package's DLL folders on its PATH ({where}); if this persists, reinstall lcm in the Python that "
                f"runs Strathe (pip install --force-reinstall lcm)")
    said = (r.stderr or r.stdout or "").strip()[-600:]
    return f"lcm-gen {doing}: {said or f'it exited with code {r.returncode} and printed nothing'}"


def lcm_gen_status() -> tuple:
    """(True, lcm-gen's path) when lcm-gen runs, else (False, why): for `strathe.py check`, since lcm importing
    doesn't mean lcm-gen can start (on Windows its DLLs aren't found unless Strathe puts them on PATH)."""
    try:
        exe = _lcm_gen()
        r = _run_lcm_gen(exe, ["--version"], timeout=60)
    except LcmLogError as e:
        return False, str(e)
    except subprocess.TimeoutExpired:
        return False, "lcm-gen --version didn't finish in 60 s"
    if r.returncode:
        return False, _lcm_gen_failed(r, exe, doing="--version failed")
    return True, exe


def load_types(type_files: Sequence[str]) -> dict:
    """{packed fingerprint (8 bytes): class} for every struct in the .lcm files, generated once and cached."""
    paths = sorted({p for pat in type_files for p in glob.glob(os.path.expanduser(pat))})
    if not paths:
        raise LcmLogError(f"no LCM type files match {list(type_files)}: give your message definitions as "
                          f"source: {{lcm_types: [path/to/*.lcm]}}")
    h = hashlib.sha256(b"".join(open(p, "rb").read() for p in paths)).hexdigest()[:16]
    out = os.path.join(CACHE, h)
    if not os.path.isdir(out):
        exe = _lcm_gen()   # before the folder is made, so a missing lcm-gen leaves nothing half-made in the cache
        tmp = out + ".tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        try:
            r = _run_lcm_gen(exe, ["--python", "--ppath", tmp, *paths])
        except LcmLogError:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        if r.returncode:
            shutil.rmtree(tmp, ignore_errors=True)
            raise LcmLogError(_lcm_gen_failed(r, exe))
        os.replace(tmp, out)
    # generated modules are imported by their package names: a type set imported before with the same names (another
    # vehicle's, or an edited .lcm file) must not be reused, so those modules are dropped and this set's folder comes
    # first on the path
    pkgs = {n for n in os.listdir(out) if os.path.isdir(os.path.join(out, n))}
    for name in [m for m in sys.modules if m.split(".")[0] in pkgs]:
        del sys.modules[name]
    sys.path[:] = [out] + [p for p in sys.path if not p.startswith(CACHE)]
    importlib.invalidate_caches()
    types = {}
    for py in glob.glob(os.path.join(out, "**", "*.py"), recursive=True):
        rel = os.path.relpath(py, out)[:-3].replace(os.sep, ".")
        if rel.endswith("__init__"):
            continue
        mod = importlib.import_module(rel)
        cls = getattr(mod, rel.split(".")[-1], None)
        if cls is not None and hasattr(cls, "_get_packed_fingerprint"):
            types[cls._get_packed_fingerprint()] = cls
    if not types:
        raise LcmLogError(f"no message types in {paths}")
    return types


def _get(msg, path: str, ref: str):
    v = msg
    for name, idx in _PART.findall(path):
        if not hasattr(v, name):
            have = [s for s in getattr(v, "__slots__", [])]
            raise LcmLogError(f"{ref}: the message has no field {name!r} (has: {have})")
        v = getattr(v, name)
        for i in re.findall(r"\d+", idx):
            v = v[int(i)]
    return v


def read_log(path: str, columns: Sequence[str], resample_hz: float, hold_columns: Sequence[str] = (),
             quaternion_groups: Sequence[Sequence[str]] = (), angle_columns: Optional[dict] = None,
             native_columns: Sequence[str] = (), span_exempt: Sequence[str] = (),
             type_files: Sequence[str] = (), stamp: str = "header") -> tuple:
    """Returns (DataFrame with the time column + one column per reference on a uniform grid, report)."""
    try:
        import lcm
    except ImportError as e:
        raise LcmLogError("reading LCM logs needs the lcm package: pip install lcm") from e
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise LcmLogError(f"{path}: empty or missing log file")
    types = load_types(type_files)
    try:
        log = lcm.EventLog(path, "r")
    except Exception as e:
        raise LcmLogError(f"{path}: can't open as an LCM log ({type(e).__name__}: {e})") from e
    events, counts, unknown, damaged = {}, {}, {}, 0
    while True:
        try:
            ev = log.read_next_event()
        except Exception:   # a damaged tail: keep what was read
            damaged += 1
            break
        if ev is None:
            break
        counts[ev.channel] = counts.get(ev.channel, 0) + 1
        events.setdefault(ev.channel, []).append((ev.timestamp, ev.data))
    log.close()
    channels = sorted(counts, key=len, reverse=True)
    wanted: dict = {}
    for ref in dict.fromkeys(columns):
        ch = next((c for c in channels if ref.startswith(c + ".")), None)
        if ch is None:
            raise LcmLogError(f"{path}: {ref!r} doesn't start with a channel in the log (channels: {sorted(counts)})")
        wanted.setdefault(ch, []).append((ref, ref[len(ch) + 1:]))
    series, clock = {}, {}
    report = {"topics": {}, "warnings": []}
    for ch, refs in wanted.items():
        t, vals = [], {ref: [] for ref, _ in refs}
        used_utime = None
        for ts, data in events[ch]:
            cls = types.get(data[:8])
            if cls is None:
                unknown[ch] = unknown.get(ch, 0) + 1
                continue
            try:
                msg = cls.decode(data)
            except Exception:
                unknown[ch] = unknown.get(ch, 0) + 1
                continue
            row = []
            for ref, field in refs:
                v = _get(msg, field, ref)
                try:
                    row.append(float(v))
                except (TypeError, ValueError):
                    raise LcmLogError(f"{path}: {ref} isn't a number") from None
            own = getattr(msg, "utime", None) if stamp == "header" else None
            used_utime = own is not None if used_utime is None else used_utime
            t.append((own if own is not None else ts) / 1e6)
            for (ref, _), v in zip(refs, row):
                vals[ref].append(v)
        if not t:
            raise LcmLogError(f"{path}: no message on {ch} matches your type files (its fingerprint isn't any "
                              f"type in them): give the .lcm file that defines it")
        series[ch] = (t, vals)
        clock[ch] = "the message's utime field" if used_utime else "lcm-logger's receive time"
    for ch, n in unknown.items():
        report["warnings"].append(f"{ch}: skipped {n} message(s) whose type isn't in your type files")
    if damaged:
        report["warnings"].append("the log ends in a damaged event; it was read up to there")
    df, report = series_to_grid(path, series, resample_hz, hold_columns, quaternion_groups, report, clock, LcmLogError,
                                angle_columns=angle_columns, source_word="channel",
                                native_columns=native_columns, span_exempt=span_exempt)
    report["clock"] = ", ".join(sorted(set(clock.values())))
    return df, report


def log_paths(pattern: str) -> list:
    """Every file the pattern matches: lcm-logger names its logs lcmlog-YYYY-MM-DD.NN, with no fixed extension (and
    .lcm is also the extension of type definitions, so point `files:` at the logs, `lcm_types:` at the types)."""
    return [h for h in sorted(glob.glob(pattern)) if os.path.isfile(h)]
