"""The plan's Appendix A script: the committed copy is the plan's, and it still prints the plan's numbers.

Run whole (python proofs/plan_calcs/coverage_power.py) it takes a minute or two. Here every top-level statement still runs,
but the independent ones run side by side: imports, functions, classes and assignments are repeated in each worker, and a loop over a
literal tuple is split into one piece per item.
"""
import ast
import contextlib
import io
import re
from concurrent.futures import ProcessPoolExecutor

import pytest

import plan_manifest

pytestmark = pytest.mark.proof
SCRIPT = plan_manifest.ROOT / "proofs" / "plan_calcs" / "coverage_power.py"
EXPECTED = SCRIPT.with_name("expected_output.txt")      # every line; checked by hand against each "# expected" comment in Appendix A
_space, _done = {}, 0


def pieces():
    """(shared statements, [(how many of them come first, independent statement)]) as source, in script order."""
    shared, rest = [], []
    for node in ast.parse(plan_manifest.read(SCRIPT)).body:
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.ClassDef, ast.Assign)):
            shared.append(ast.unparse(node))
        elif isinstance(node, ast.For) and isinstance(node.iter, ast.Tuple):
            for item in list(node.iter.elts):
                node.iter.elts = [item]
                rest.append((len(shared), ast.unparse(node)))
        else:
            rest.append((len(shared), ast.unparse(node)))
    return shared, rest


def run(job):
    """Jobs arrive in script order, so a worker only ever moves forward through the shared statements."""
    global _done
    shared, (before, piece) = job
    for source in shared[_done:before]:
        exec(source, _space)
    _done = max(_done, before)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(piece, dict(_space))
    return out.getvalue()


def test_committed_script_is_appendix_a():
    assert plan_manifest.read(SCRIPT) == plan_manifest.appendix_script(plan_manifest.read(plan_manifest.PLAN))


def lines(text):
    """Without what depends on the machine or the NumPy version, not on the plan: rounding noise (the script itself asserts that it is
    below 1e-12) and how a NumPy number is written."""
    text = re.sub(r"\bnp\.float64\(([^)]*)\)", r"\1", text)
    return re.sub(r"\b\d\.\de-1[4-9]\b", "~0", text).splitlines()


def test_appendix_a_prints_the_plans_numbers():
    shared, rest = pieces()
    assert len(rest) > 80
    with ProcessPoolExecutor(6) as pool:                  # the script's own asserts run here too
        out = "".join(pool.map(run, [(shared, p) for p in rest]))
    assert lines(out) == lines(plan_manifest.read(EXPECTED))
    assert len(lines(out)) == 97


def test_only_rounding_noise_is_ignored():
    assert lines("a 2.0e-16, 0.058\nb np.float64(0.04)") == ["a ~0, 0.058", "b 0.04"]
    assert lines("3.0e-04 2.3e-08 1.0e-12") == ["3.0e-04 2.3e-08 1.0e-12"]
