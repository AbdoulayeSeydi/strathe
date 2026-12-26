"""The plan's Appendix A script: the committed copy is the plan's, and it still prints the plan's numbers.

Run whole (python proofs/plan_calcs/coverage_power.py) it takes a minute or two. Here every top-level statement still runs,
but the independent ones run side by side: imports, functions and assignments are repeated in each worker, and a loop over a
literal tuple is split into one piece per item.
"""
import ast
import contextlib
import io
from concurrent.futures import ProcessPoolExecutor

import pytest

import plan_manifest

pytestmark = pytest.mark.proof
SCRIPT = plan_manifest.ROOT / "proofs" / "plan_calcs" / "coverage_power.py"
_space, _done = {}, 0


def pieces():
    """(shared statements, [(how many of them come first, independent statement)]) as source, in script order."""
    shared, rest = [], []
    for node in ast.parse(plan_manifest.read(SCRIPT)).body:
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.Assign)):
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


# Every "# expected" figure in Appendix A, as the script prints it
EXPECTED = """
sustained=203|sustained=365|sustained=422|sustained=474|sustained=475|sustained=515|sustained=528|sustained=621
new N 459 (no correction), 1836 fits|new N 504 (no correction), 2016 fits|new N 560 (no correction), 4480 fits
[0.5, 0.39, 0.24]|p_req 0.6, n_C 9: 0.74 0.77 0.80 0.90 0.92|p_req 0.6, n_C 19: 0.73 0.78 0.81 0.94 0.96
p_req 0.7, n_C 9: 0.47 0.62 0.69 0.75 0.78|p_req 0.7, n_C 19: 0.42 0.59 0.68 0.76 0.81|p_req 0.8, n_C 9: 0.00 0.37 0.31 0.56 0.57
4120 fits|1896 fits|1688 fits|R=1: G >= 6|R=2: G >= 7|R=4: G >= 8|R=8: G >= 9
bound 0.549|bound 0.741|bound 0.819|bound 0.861|bound 0.902|0.7: 9 sessions|0.8: 14 sessions|0.9: 29 sessions
P(pass) 0.968 at 0.05, 0.000 at 0.08|1.000 at 0.85, 0.047 at 0.80|P(pass) 0.942 at 0.05, 0.001 at 0.08|0.049 at 0.80
P(pass) 0.949 at 0.05, 0.013 at 0.08|0.993 at 0.85, 0.043 at 0.80|true 0.82: 0.868
true 0.95: P(pass) = 0.951|true 0.9: P(pass) = 0.046|per fold: 62.5
Holm step 0.00417; merged floor 0.00100; one fold may reach 0.0084|S1 exact 1,905, S2 exact 30,967, worst 60,030
planning 373 M, worst 504 M|1,037 vCPU-h, ~$41|1,401 vCPU-h, ~$56|1,600 vCPU-h, ~$64|16,000 vCPU-h, ~$640
12 months: $37.37|export: $39.17|cap 1.62 $/h; exposure over 24 h response: $39|limit: $545
true 0.99: P(pass) = 1.000|true 0.98: P(pass) = 0.989|true 0.95: P(pass) = 0.032|needed: 580 of 600
600 datasets 0.92, 500 datasets 0.81|reaches 3.55 prior sd|reaches 5.60 prior sd|at least 0.94 of the time|1.49x wider|98.75%: 0.946
3: 0.37, 5: 0.55, 8: 0.69, 10: 0.74, 14: 0.81|counted as five 0.55, correctly 0.22|just false: 0.30
D=2: 0.37, 0.22|D=5: 0.65, 0.55|kept apart 0.19, merged 0.25
n=300: 0.93|n=1000: 0.48|pass) 0.35, P(E3 passes) 1.00|pass) 0.83, P(E3 passes) 1.00|pass) 0.97, P(E3 passes) 1.00|above 0.30
fails 0.059; both of two within 30 days 0.00020|0.90 of scheduled|0.81 of scheduled|0.72 of scheduled
15 8 19|10 18 43|5 71 171|argmin 0.5
v8.1 0.62, Q_boot 0.990, E 0.990|v8.1 0.60, Q_boot 0.989, E 1.000|v8.1 0.43, Q_boot 0.963, E 1.000
with prior term 0.989|with prior term 1.000|with prior term 0.932|covered or flagged 0.978
"""


def test_appendix_a_prints_the_plans_numbers():
    shared, rest = pieces()
    assert len(rest) > 80
    with ProcessPoolExecutor(6) as pool:                  # the script's own asserts run here too
        out = "".join(pool.map(run, [(shared, p) for p in rest]))
    wanted = [x for line in EXPECTED.strip().split("\n") for x in line.split("|")]
    assert [x for x in wanted if x not in out] == []
