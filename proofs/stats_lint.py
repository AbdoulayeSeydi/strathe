"""Banned quantile and median calls in Strathe's statistical code (plan section 0, A-040), in baseline mode (A-087).

    python proofs/stats_lint.py                    # exit 1 if there is a call the baseline doesn't list
    python proofs/stats_lint.py --write-baseline   # rewrite lint_baseline.txt; the diff should only lose lines

stats_scope.txt lists the statistical code by path. lint_baseline.txt lists the calls it already had: count, path, name and
source text, with no line numbers, so moving code around inside a file changes nothing.

Found, called or merely passed along:
  - the banned numpy and statistics functions, in any submodule (numpy.ma.median), under whatever name they were imported as, through
    a star import, __import__() or import_module() with a plain string, getattr() with a plain string, or a plain x = numpy;
  - any other .quantile or .median attribute that is read. It counts as pandas, because a syntax tree has no types; torch's are caught too;
  - "median" or "quantile" written as a string in an argument of .agg(), .aggregate(), .apply(), .transform() or .pivot_table().
Names are tracked per file, not per function, so a name reused for something else can be reported too often, never too seldom.
Not seen: a name built or stored at run time (getattr(np, name), df.agg(how)), eval and exec, a banned function that another file
hands on (from helpers import median), other libraries' functions (scipy.stats.mstats.mquantiles), a median written by hand, notebooks.
"""
import ast
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BANNED = {f"numpy.{n}" for n in ("quantile", "percentile", "median", "nanquantile", "nanpercentile", "nanmedian")}
BANNED |= {"statistics.median", "statistics.quantiles"}
FUNCTIONS = {tuple(n.split(".")) for n in BANNED}
METHODS = {"quantile", "median"}
BY_NAME = {"agg", "aggregate", "apply", "transform", "pivot_table"}      # pandas methods that take a function's name



def scope(root=ROOT):
    """Files named by stats_scope.txt: one path or glob per line, '!' to exempt."""
    keep, drop = set(), set()
    for line in (root / "stats_scope.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            found = {p for p in root.glob(line.lstrip("!")) if p.is_file()}
            if not found:
                raise ValueError(f"stats_scope.txt: nothing matches {line!r}")
            (drop if line.startswith("!") else keep).update(found)
    return sorted(keep - drop)


def is_banned(name):
    """numpy.median, and numpy.ma.median too."""
    parts = (name or "").split(".")
    return (parts[0], parts[-1]) in FUNCTIONS


def _string(call, i):
    """The call's i-th argument if it is a plain string."""
    node = call.args[i] if len(call.args) > i else None
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _resolver(tree):
    """A function from a syntax node to the full name of what it refers to, if the file imports that by name."""
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                names[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            for a in node.names:
                if a.name == "*":
                    names.update({f: f"{node.module}.{f}" for _, f in FUNCTIONS})
                else:
                    names[a.asname or a.name] = f"{node.module}.{a.name}"

    def resolve(node):
        if isinstance(node, ast.Name):
            return names.get(node.id)
        if isinstance(node, ast.Attribute):
            base = resolve(node.value)
            return f"{base}.{node.attr}" if base else None
        if isinstance(node, ast.Call):
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
            if called == "__import__":
                return (_string(node, 0) or "").split(".")[0]
            if called == "import_module":
                return _string(node, 0)
            if called == "getattr" and _string(node, 1) and resolve(node.args[0]):
                return f"{resolve(node.args[0])}.{_string(node, 1)}"
        return None

    known = -1
    while known != len(names):                                   # x = numpy; y = x
        known = len(names)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and resolve(node.value):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        names.setdefault(target.id, resolve(node.value))
    return resolve


def banned_uses(source):
    """[(line, name, source text)] for every banned use in one file."""
    tree = ast.parse(source)
    resolve = _resolver(tree)
    calls = {id(n.func): n for n in ast.walk(tree) if isinstance(n, ast.Call)}
    out = []

    def report(node, name):
        text = re.sub(r"\s+", " ", ast.unparse(calls.get(id(node), node)))
        out.append((node.lineno, name, text))

    for node in ast.walk(tree):
        if isinstance(node, (ast.Name, ast.Attribute)) and not isinstance(node.ctx, ast.Load):
            continue
        name = resolve(node)
        if is_banned(name):
            report(node, name)
        elif isinstance(node, ast.Attribute) and node.attr in METHODS:
            report(node, f"method.{node.attr}")
        elif isinstance(node, ast.Call):
            if getattr(node.func, "id", None) == "getattr" and _string(node, 1) in METHODS:
                report(node, f"method.{_string(node, 1)}")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in BY_NAME:
                given = [n.value for a in node.args + [k.value for k in node.keywords] for n in ast.walk(a) if isinstance(n, ast.Constant)]
                for method in sorted(METHODS):
                    if method in given:
                        report(node, f"method.{method}")
    return sorted(out)


def scan(root=ROOT):
    """{(path, name, text): [lines]} over the scope."""
    found = {}
    for path in scope(root):
        for line, name, text in banned_uses(path.read_text(encoding="utf-8-sig")):
            found.setdefault((path.relative_to(root).as_posix(), name, text), []).append(line)
    return found


def read_baseline(root=ROOT):
    out = Counter()
    for line in (root / "lint_baseline.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            n, path, name, text = line.split("\t", 3)
            out[(path, name, text)] += int(n)
    return out


def compare(found, baseline):
    """(new uses, baseline entries that are gone)."""
    new = [(k, lines) for k, lines in sorted(found.items()) if len(lines) > baseline[k]]
    gone = [k for k in sorted(baseline) if len(found.get(k, [])) < baseline[k]]
    return new, gone


def write_baseline(found, root=ROOT):
    head = ("# Banned quantile and median calls that existed when the rule started (plan A-087). Only new calls fail.\n"
            "# Written by: python proofs/stats_lint.py --write-baseline\n# count\tpath\tname\tsource\n")
    body = "".join(f"{len(v)}\t{k[0]}\t{k[1]}\t{k[2]}\n" for k, v in sorted(found.items()))
    (root / "lint_baseline.txt").write_text(head + body, encoding="utf-8", newline="\n")


def main(argv, root=ROOT):
    found = scan(root)
    total, files = sum(map(len, found.values())), len({k[0] for k in found})
    if argv == ["--write-baseline"]:
        write_baseline(found, root)
        print(f"baseline: {total} uses in {files} files")
        return 0
    if argv:
        print(__doc__)
        return 2
    new, gone = compare(found, read_baseline(root))
    for (path, name, text), lines in new:
        print(f"{path}:{','.join(map(str, lines))}: {name} is banned here, use nearest_rank(values, q): {text}")
    for path, name, text in gone:
        print(f"note: no longer used, run --write-baseline: {path}: {text}")
    print(f"{'FAIL' if new else 'ok'}: {total} uses in {files} files, {len(new)} not in the baseline")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
