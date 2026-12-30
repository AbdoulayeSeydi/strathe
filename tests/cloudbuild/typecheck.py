"""Type checks in T1 (plan section 2c, pipeline step 4), in baseline mode: the errors that existed are listed, a new one fails.

    python tests/cloudbuild/typecheck.py                    # exit 1 on an error that typecheck_baseline.txt doesn't list
    python tests/cloudbuild/typecheck.py --write-baseline   # take out the lines whose error is gone; it never adds one

Domain: every .py and .pyi file that git lists, checked by the mypy that uv.lock pins, on Linux with Python 3.14, which is the
official image. Anywhere else it refuses, because the installed libraries change what mypy sees.
An error is its file, mypy's code and its message, without the line, so moving code isn't a new error. Each is counted.
Refused as well (exit 2): a baseline other than the one whose SHA-256 is below, a comment or a decorator that switches mypy off,
and a run of mypy that crashed or gave something else than its list.
Not seen: a wrong import of our own module (a module that isn't found counts as unknown; T1's tests import them), what a library
without types returns, an error that comes back after its fix while its line is still in the baseline, and code that mypy takes for
unreachable: after `assert False` or a `return`, below `if not TYPE_CHECKING`, or below a comparison of sys.platform or sys.version_info that is false in
the image.
"""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tokenize
import tomllib
from collections import Counter
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE = "typecheck_baseline.txt"
# SHA-256 of typecheck_baseline.txt. A changed baseline needs a changed line here, so a review can't miss it.
BASELINE_SHA256 = "2241a8bffc1443058d8b46ba54e5acaad9f3db05698dd6955c0c9a58469baaa2"
HEAD = ("# Type errors that existed when the check started (T0-24). Only new ones fail. A new error is fixed, never added here.\n"
        "# Shortened by: python tests/cloudbuild/typecheck.py --write-baseline\n# count\tpath\tcode\tmessage\n")
SWITCH_OFF = re.compile(r"#\s*(type:\s*ignore|mypy:)")
SWITCH_OFF_NAMES = ("no_type_check", "no_type_check_decorator")          # from typing: mypy skips what they decorate


class Refused(Exception):
    """The check can't give an answer. Never a pass."""


def refuse_other_places(root, platform=sys.platform, python=sys.version_info[:2]):
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    pinned = [p["version"] for p in lock["package"] if p["name"] == "mypy"]
    try:
        installed = version("mypy")
    except PackageNotFoundError:
        installed = None
    if platform != "linux" or tuple(python) != (3, 14) or pinned != [installed]:
        raise Refused(f"needs the official image: Linux, Python 3.14 and mypy {pinned}; "
                      f"here {platform}, {'.'.join(map(str, python))}, {installed}")


def python_files(root):
    listed = subprocess.run(["git", "ls-files", "-z", "--", "*.py", "*.pyi"], cwd=root, capture_output=True)
    files = sorted(set(listed.stdout.decode("utf-8").split("\0")) - {""})
    if listed.returncode or not files:
        raise Refused("git lists no Python files here")
    return files


def switched_off(root, files):
    """Comments and decorators that hide errors from mypy. Text inside a string is neither."""
    found = []
    for name in files:
        try:
            tokens = list(tokenize.tokenize(io.BytesIO((root / name).read_bytes()).readline))
        except (SyntaxError, tokenize.TokenError) as error:
            raise Refused(f"{name} can't be read: {error}") from error
        found += [f"{name}:{t.start[0]}" for t in tokens if t.type == tokenize.COMMENT and SWITCH_OFF.search(t.string)
                  or t.type == tokenize.NAME and t.string in SWITCH_OFF_NAMES]
    return found


def run_mypy(root, files):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MYPY")}
    # -P: without it Python looks for mypy, and for all that mypy imports, in the repository first, and a mypy.py there would take its place
    done = subprocess.run([sys.executable, "-P", "-m", "mypy", "--config-file", "pyproject.toml", "--cache-dir", os.devnull,
                           "--output", "json", "--", *files], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout, done.stderr


def errors_in(code, out, err):
    """{(path, code, message): [lines]} of a run of mypy. Its exit code is 0 without errors, 1 with errors, 2 if it failed."""
    if code not in (0, 1) or err.strip():
        raise Refused(f"mypy didn't finish (exit {code}): {(err or out).strip()[-600:]}")
    found: dict[tuple[str, str, str], list[int]] = {}
    try:
        for line in out.strip().splitlines():                        # without errors it prints one empty line
            e = json.loads(line)
            if e["severity"] == "error":
                message = re.sub(r"\bline \d+", "line N", " ".join(e["message"].split()))
                found.setdefault((e["file"].replace("\\", "/"), e["code"] or "-", message), []).append(e["line"])
    except (ValueError, KeyError, TypeError) as error:
        raise Refused(f"mypy's list can't be read: {error!r}") from error
    if bool(found) != (code == 1):
        raise Refused(f"mypy's exit code {code} doesn't fit its {len(found)} errors")
    return found


def read_baseline(root, sha256=None):
    if not (root / BASELINE).is_file():
        raise Refused(f"there is no {BASELINE}")
    raw = (root / BASELINE).read_bytes()
    if hashlib.sha256(raw).hexdigest() != (sha256 or BASELINE_SHA256):
        raise Refused(f"{BASELINE} isn't the reviewed one: its SHA-256 is {hashlib.sha256(raw).hexdigest()}")
    baseline: Counter[tuple[str, ...]] = Counter()
    for line in raw.decode("utf-8").splitlines():
        if not line.startswith("#"):
            count, *key = line.split("\t")
            baseline[tuple(key)] += int(count)
    return baseline


def compare(found, baseline):
    """(new errors with their lines, baseline entries that are gone)."""
    new = [(key, lines) for key, lines in sorted(found.items()) if len(lines) > baseline[key]]
    return new, [key for key in sorted(baseline) if len(found.get(key, [])) < baseline[key]]


def write_baseline(root, counts):
    body = "".join(f"{n}\t" + "\t".join(key) + "\n" for key, n in sorted(counts.items()) if n > 0)
    (root / BASELINE).write_bytes((HEAD + body).encode("utf-8"))
    print(f"baseline: {sum(counts.values())} errors. Its SHA-256, for typecheck.py: "
          f"{hashlib.sha256((HEAD + body).encode('utf-8')).hexdigest()}")


def main(argv, root=ROOT, mypy=run_mypy, place=refuse_other_places):
    if argv not in ([], ["--write-baseline"]):
        print(__doc__)
        return 2
    try:
        place(root)
        files = python_files(root)
        hidden = switched_off(root, files)
        if hidden:
            raise Refused("lines that switch mypy off: " + ", ".join(hidden))
        found = errors_in(*mypy(root, files))
        total = sum(map(len, found.values()))
        if argv and not (root / BASELINE).exists():                  # the first one
            write_baseline(root, {key: len(lines) for key, lines in found.items()})
            return 0
        baseline = read_baseline(root)
        new, gone = compare(found, baseline)
        for (path, code, message), lines in new:
            print(f"NEW  {path}:{','.join(map(str, lines))}: {message}  [{code}] ({len(lines)} now, {baseline[path, code, message]} listed)")
        for path, code, message in gone:
            print(f"note: gone, run --write-baseline: {path}: {message}  [{code}]")
        print(f"{'FAIL' if new else 'ok'}: {total} type errors in {len(files)} files, {len(new)} not in the baseline")
        if argv and not new:
            write_baseline(root, {key: min(n, len(found.get(key, []))) for key, n in baseline.items()})
        return 1 if new else 0
    except Refused as why:
        print(f"refused: {why}")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
