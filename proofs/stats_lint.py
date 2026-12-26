"""Banned quantile and median calls in Strathe's statistical code (plan section 0, A-040), in baseline mode (A-087).

    python proofs/stats_lint.py                    # exit 1 if there is a call the baseline doesn't list
    python proofs/stats_lint.py --write-baseline   # rewrite lint_baseline.txt; the diff should only lose lines

stats_scope.txt lists the statistical code by path. lint_baseline.txt lists the calls it already had: count, path, name and
source text, with no line numbers, so moving code around inside a file changes nothing.

Numpy and statistics functions are found by what the name was imported as, called or merely passed along. Any other
.quantile() or .median() method call counts as pandas, because a syntax tree has no types; torch's are caught too.
Not seen: names given as strings, such as df.agg("median").
"""
import ast
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BANNED = {f"numpy.{n}" for n in ("quantile", "percentile", "median", "nanquantile", "nanpercentile", "nanmedian")}
BANNED |= {"statistics.median", "statistics.quantiles"}
METHODS = {"quantile", "median"}
MODULES = {"numpy", "statistics"}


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


def banned_uses(source):
    """[(line, name, source text)] for every banned use in one file."""
    tree = ast.parse(source)
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in MODULES:
                    names[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module in MODULES and not node.level:
            for a in node.names:
                names[a.asname or a.name] = f"{node.module}.{a.name}"

    def resolve(node):
        if isinstance(node, ast.Name):
            return names.get(node.id)
        if isinstance(node, ast.Attribute):
            base = resolve(node.value)
            return f"{base}.{node.attr}" if base else None
        return None

    calls = {id(n.func): n for n in ast.walk(tree) if isinstance(n, ast.Call)}
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Name, ast.Attribute)):
            continue
        name, call = resolve(node), calls.get(id(node))
        if name is None and isinstance(node, ast.Attribute) and node.attr in METHODS and call is not None:
            name = f"method.{node.attr}"
        elif name not in BANNED:
            continue
        text = re.sub(r"\s+", " ", ast.unparse(call or node))
        out.append((node.lineno, name, text))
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
