"""Banned quantile and median calls in Strathe's statistical code (plan section 0, A-040), in baseline mode (A-087).

    python proofs/stats_lint.py                    # exit 1 if there is a call the baseline doesn't list
    python proofs/stats_lint.py --write-baseline   # rewrite lint_baseline.txt; the diff should only lose lines

stats_scope.txt lists the statistical code by path. lint_baseline.txt lists the calls it already had: count, path, name and
source text, with no line numbers, so moving code around inside a file changes nothing.

Found, called or merely passed along:
  - any attribute that is read and has a banned function's name (.percentile, .nanmedian, .quantiles...), whatever it is read from. One
    that isn't known to be numpy's or statistics' is reported as method.<name>: pandas, torch, or numpy under a name not followed;
  - a banned function called by its own name or another, after from numpy import median as m, a star import, or m = median. One that is
    imported by a banned name from anywhere else (from torch import quantile, from helpers import median) is reported as method.<name>;
  - a banned function's name as a plain string in getattr(), attrgetter() (each part of each of its names), methodcaller(),
    x.__getattribute__() or x.__getattr__(), or as the key in vars(x)[...] or x.__dict__[...];
  - such a name as a string in an argument of .agg(), .aggregate(), .apply(), .transform(), .pivot_table() or .crosstab().
A name keeps every meaning it is given anywhere in the file, so reusing it never hides a use, but can report one that is harmless.
Not seen: a name built or stored at run time (getattr(np, name), df.agg(how)), eval, exec and df.eval, other look-ups by string
(vars(np).get("median"), globals()["median"]), one of the functions above under another name or handed on (attrgetter as ag, g = getattr,
partial(getattr, np), f = df.agg), its name in an f-string or after a star (f"median", getattr(*(np, "median"))), a class pattern
(case object(median=m)), a function's name as a string for any other method (xarray's x.reduce("median")), a banned
function that another file hands on under another name (from helpers import middle) or by a star (from helpers import *), functions that
compute quantiles under another name (df.describe(), statistics.median_low, scipy.stats.iqr), a median written by hand, notebooks.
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
NAMES = {f for _, f in FUNCTIONS}
BY_NAME = {"agg", "aggregate", "apply", "transform", "pivot_table", "crosstab"}      # pandas methods that take a function's name
LOOKUPS = {"getattr": slice(1, 2), "attrgetter": slice(None), "methodcaller": slice(1),      # where each has the names it looks up
           "__getattribute__": slice(2), "__getattr__": slice(2)}                            # x.f("median") or type(x).f(x, "median")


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
    parts = name.split(".")
    return (parts[0], parts[-1]) in FUNCTIONS


def _string(call, i):
    """The call's i-th argument if it is a plain string."""
    node = call.args[i] if len(call.args) > i else None
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _called(node):
    """The last name of what is called: f for f() and for a.f(); None for anything else."""
    return getattr(node.func, "attr", getattr(node.func, "id", None)) if isinstance(node, ast.Call) else None


def _looked_up(node):
    """The names that getattr(x, "name"), attrgetter("name", "other"), methodcaller("name"), vars(x)["name"] or x.__dict__["name"] reads."""
    if isinstance(node, ast.Subscript):
        if _called(node.value) == "vars" or getattr(node.value, "attr", None) == "__dict__":
            return [getattr(node.slice, "value", None)]
    elif _called(node) in LOOKUPS:
        given = [_string(node, i) or "" for i in range(len(node.args))[LOOKUPS[_called(node)]]]
        return [part for name in given for part in name.split(".")]                    # attrgetter("ma.median")
    return []


def _resolver(tree):
    """A function from a syntax node to the full names of everything it may refer to, as far as the file imports that by name."""
    names = {}

    def add(name, full):
        names.setdefault(name, set()).add(full)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                add(a.asname or a.name.split(".")[0], a.name if a.asname else a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")          # one of ours begins with a dot, so .numpy isn't numpy
            for a in node.names:
                if a.name != "*":
                    add(a.asname or a.name, f"{module}.{a.name}")
                else:                                                # what a star brings is known for numpy and statistics only
                    for f in NAMES:
                        if is_banned(f"{module}.{f}"):
                            add(f, f"{module}.{f}")

    def resolve(node):
        if isinstance(node, ast.Name):
            return names.get(node.id, set())
        if isinstance(node, ast.Attribute):
            return {f"{base}.{node.attr}" for base in resolve(node.value)}
        if _called(node) == "__import__":
            return {(_string(node, 0) or "").split(".")[0]}
        if _called(node) == "import_module":
            return {_string(node, 0) or ""}
        if _called(node) == "getattr" and _string(node, 1):
            return {f"{base}.{_string(node, 1)}" for base in resolve(node.args[0])}
        return set()

    known = -1
    while known != sum(map(len, names.values())):                # x = numpy; y = x
        known = sum(map(len, names.values()))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for full in list(resolve(node.value)):           # m = m adds to the set that it is read from
                    parts = full.split(".")
                    for target in node.targets:
                        if isinstance(target, ast.Name):         # first and last part only: x = x.a must come to an end
                            add(target.id, ".".join(parts[:1] + parts[1:][-1:]))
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
        if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)) and not isinstance(node.ctx, ast.Load):
            continue
        meanings = resolve(node)
        name = min(filter(is_banned, meanings), default=None)
        if isinstance(node, ast.Attribute):
            looked_up = [node.attr]
        elif isinstance(node, ast.Name):                             # from torch import quantile as q
            looked_up = [full.split(".")[-1] for full in meanings if "." in full]
        else:
            looked_up = _looked_up(node)
        if name:
            report(node, name)
        elif NAMES & set(looked_up):
            for method in sorted(NAMES & set(looked_up)):
                report(node, f"method.{method}")
        elif _called(node) in BY_NAME:
            given = [n.value for a in node.args + [k.value for k in node.keywords] for n in ast.walk(a) if isinstance(n, ast.Constant)]
            for method in sorted(NAMES):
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
