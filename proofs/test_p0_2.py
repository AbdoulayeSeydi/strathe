"""P-0.2: nearest_rank() against hand-computed order statistics, its input contract, and the banned-call lint."""
import ast
import math
import random
import statistics
import subprocess
import sys
from fractions import Fraction

import numpy as np
import pytest

import plan_manifest
import stats_lint
from nearest_rank import nearest_rank

pytestmark = pytest.mark.proof


# --- the order statistic ---
@pytest.mark.parametrize("values, q, want", [
    ([5], 0.0, 5), ([5], 0.9, 5), ([5], 1.0, 5),                       # n = 1
    ([1, 1, 3, 4], 0.50, 1), ([2, 2, 2], 0.9, 2),                      # ties
    (range(1, 11), 0.90, 9), (range(1, 11), 0.50, 5),                  # q*n a whole number
    (range(1, 21), 0.95, 19), (range(1, 101), 0.99, 99),
    (range(1, 38), 0.90, 34), ([1, 2, 3], 0.5, 2),                     # q*n not a whole number
    ([3, 1, 2], 0.0, 1), ([3, 1, 2], 1.0, 3),                          # the ends
    ([-1.5, 2, np.float64(0.5), np.int64(7)], 0.75, 2),
    (range(1, 101), Fraction(7, 100), 7),
])
def test_hand_computed(values, q, want):
    assert nearest_rank(values, q) == want


def test_against_an_exact_integer_reference():
    """The plan's levels, every n to 5,000: the rank is ceil(k*n/100) in integer arithmetic."""
    for k in (5, 50, 90, 95, 99):
        assert all(max(1, math.ceil(k / 100 * n)) == max(1, -(-k * n // 100)) for n in range(1, 5001))
        for n in range(1, 200):
            assert nearest_rank(range(1, n + 1), k / 100) == max(1, -(-k * n // 100))


def test_against_numpys_inverted_cdf():
    rng = random.Random(0)
    for _ in range(500):
        v = [rng.choice([rng.gauss(0, 1), rng.randint(-3, 3)]) for _ in range(rng.randint(1, 60))]
        for q in (0.0, 0.05, 0.5, 0.9, 0.95, 0.99, 1.0):
            got = nearest_rank(v, q)
            assert got in v and got == np.quantile(v, q, method="inverted_cdf")


def test_differs_from_the_interpolated_median():
    assert nearest_rank([1, 2, 3, 4], 0.5) == 2 and np.median([1, 2, 3, 4]) == statistics.median([1, 2, 3, 4]) == 2.5


def test_known_limit_a_float_level_can_land_one_rank_high():
    assert nearest_rank(range(1, 101), 0.07) == 8 and nearest_rank(range(1, 101), Fraction(7, 100)) == 7
    assert nearest_rank(range(1, 21), 1 - 0.95) == 2 and nearest_rank(range(1, 21), 0.05) == 1       # a computed level


def test_known_limit_an_int_too_large_for_a_float_is_an_overflow_error():
    with pytest.raises(OverflowError):
        nearest_rank([10 ** 400], 0.5)


# --- the input contract ---
@pytest.mark.parametrize("values, q, error", [
    ([], 0.5, ValueError), ([1, 2], 1.5, ValueError), ([1, 2], -0.1, ValueError), ([1, 2], math.nan, ValueError),
    ([1, math.nan], 0.5, ValueError), ([1, math.inf], 0.5, ValueError), ([1, -math.inf], 0.5, ValueError),
    (np.array([1.0, np.nan]), 0.5, ValueError),
    ([1, True], 0.5, TypeError), ([1, np.True_], 0.5, TypeError), ([1, "2"], 0.5, TypeError), ("123", 0.5, TypeError),
    ([1, None], 0.5, TypeError), ([1, 2], "0.5", TypeError), ([1, 2], True, TypeError),
])
def test_refuses(values, q, error):
    with pytest.raises(error):
        nearest_rank(values, q)


def test_leaves_its_input_alone():
    v = [3, 1, 2]
    nearest_rank(v, 0.5)
    assert v == [3, 1, 2]


def test_same_code_as_the_plan():
    def body(source):
        return next(ast.dump(n) for n in ast.parse(source).body if getattr(n, "name", "") == "nearest_rank")
    plan = plan_manifest.appendix_script(plan_manifest.read(plan_manifest.PLAN))
    assert body(plan) == body(plan_manifest.read(plan_manifest.ROOT / "proofs" / "nearest_rank.py"))


# --- the lint ---
def names(source):
    return [name for _, name, _ in stats_lint.banned_uses(source)]


@pytest.mark.parametrize("source, want", [
    *[(f"import numpy as np\nnp.{f}(x, 0.5)", [f"numpy.{f}"])
      for f in ("quantile", "percentile", "median", "nanquantile", "nanpercentile", "nanmedian")],
    ("import numpy\nnumpy.median(x)", ["numpy.median"]),
    ("from numpy import median as mid\nmid(x)", ["numpy.median"]),
    ("import numpy as np\nf = np.median", ["numpy.median"]),                      # passed along, not called
    ("import statistics\nstatistics.median(x)", ["statistics.median"]),
    ("from statistics import quantiles\nquantiles(x)", ["statistics.quantiles"]),
    ("df['a'].quantile(0.9)", ["method.quantile"]), ("df.groupby('a').b.median()", ["method.median"]),
    ("def f():\n    import numpy as np\n    return np.median(x)", ["numpy.median"]),
    ("import numpy as np\nnp.mean(x); np.sort(x); summary['median']; row.mean", []),
    # imported or reached another way
    ("from numpy import *\nmedian(x)", ["numpy.median"]), ("from statistics import *\nquantiles(x)", ["statistics.quantiles"]),
    ("from numpy import *\npercentiles(x); sort(x)", []), ("from pandas import *\nmedian(x)", []),
    ("import numpy as np\ngetattr(np, 'median')(x)", ["numpy.median"]), ("import numpy as np\ngetattr(np, 'mean')(x)", []),
    ("__import__('numpy').median(x)", ["numpy.median"]), ("__import__('numpy.ma').median(x)", ["numpy.median"]),
    ("import importlib\nimportlib.import_module('numpy').median(x)", ["numpy.median"]),
    ("from importlib import import_module\nimport_module('numpy.ma').median(x)", ["numpy.ma.median"]),
    ("import numpy as np\nnp.ma.median(x)", ["numpy.ma.median"]), ("from numpy.ma import median\nmedian(x)", ["numpy.ma.median"]),
    ("import numpy\nn = numpy\nk = n\nk.median(x)", ["numpy.median"]),
    ("import numpy as np\nf = np.median\nf(x)", ["numpy.median", "numpy.median"]),
    ("from . import median\nmedian(x)", []), ("from .numpy import median\nmedian(x)", []), ("import numpy.ma as ma\nma.median(x)", ["numpy.ma.median"]),
    ("import numpy.ma\nnumpy.median(x)", ["numpy.median"]), ("n = 1\nimport numpy\nn = numpy\nn.median(x)", ["numpy.median"]),
    ("import numpy as np\nhasattr(np, 'median')", []), ("hasattr(df, 'median')", []),
    ("from numpy import mean\nmedian(x)", []), ("getattr()", []),
    ("import_module()\n__import__()\n__import__(3)\nimport_module(3)\ngetattr(np)\ngetattr(np, 3)", []),
    ("import pandas as pd\nf = pd.Series.median", ["method.median"]),
    # methods that aren't called where they are read
    ("f = x.quantile\nf(0.9)", ["method.quantile"]), ("g.agg(pd.Series.median)", ["method.median"]), ("row.median", ["method.median"]),
    ("getattr(df, 'quantile')(0.9)", ["method.quantile"]), ("getattr(df, 'mean')()", []),
    ("self.median = x\ndel self.quantile", []),
    # a method named in a string
    ("df.agg('median')", ["method.median"]), ("g.agg({'a': ['mean', 'median']})", ["method.median"]),
    ("g.transform(func='quantile')", ["method.quantile"]), ("df.pivot_table(aggfunc='median')", ["method.median"]),
    ("df.agg('mean'); df.rename('median'); print('median')", []),
    ("pd.crosstab(a, b, v, aggfunc='median')", ["method.median"]), ("from pandas import crosstab\ncrosstab(a, aggfunc='quantile')", ["method.quantile"]),
    # a name used twice keeps both meanings
    ("import numpy as np\nnp.percentile(x, 5)\ndef f():\n    import math as np", ["numpy.percentile"]),
    ("def f():\n    import math as np\nimport numpy as np\nnp.percentile(x, 5)", ["numpy.percentile"]),
    ("from numpy import median as m\nm(x)\ndef f():\n    from math import floor as m", ["numpy.median"]),
    ("from math import floor as m\ndef f():\n    from numpy import median as m\nm(x)", ["numpy.median"]),
    ("import numpy, math\nn = numpy\nn = math\nn.percentile(x, 5)", ["numpy.percentile"]),
    ("from numpy import mean, median\nm = mean\nm = median\nm(x)", ["numpy.median", "numpy.median"]),
    ("import numpy as np\nimport statistics as np\nnp.median(x)", ["numpy.median"]),                      # one use, one line
    ("import numpy\nx = numpy\nx = x.ma\nx.median(y)", ["numpy.ma.median"]),                              # comes to an end
    ("import numpy\nx = numpy\nwhile 1:\n    x = x.a\n    x = x.b\nx.mean(y)", []),
    # numpy under a name that isn't followed
    ("import numpy\nn: object = numpy\nn.percentile(x, 5)", ["method.percentile"]),
    ("import numpy\n(n := numpy)\nn.percentile(x, 5)", ["method.percentile"]),
    ("import numpy\nn, k = numpy, 1\nn.percentile(x, 5)", ["method.percentile"]),
    ("import numpy\ndef f(x, n=numpy):\n    return n.percentile(x, 5)", ["method.percentile"]),
    ("import numpy\nfor n in [numpy]:\n    n.percentile(x, 5)", ["method.percentile"]),
    ("import numpy\nself.n = numpy\nself.n.nanmedian(x)", ["method.nanmedian"]),
    *[(f"n.{f}(x)", [f"method.{f}"]) for f in ("quantile", "percentile", "median", "nanquantile", "nanpercentile", "nanmedian", "quantiles")],
    # looked up by a plain string
    ("import operator\noperator.methodcaller('median')(df)", ["method.median"]), ("methodcaller('quantile', 0.9)(df)", ["method.quantile"]),
    ("operator.attrgetter('percentile')(np)", ["method.percentile"]), ("attrgetter('ma.median')(np)", ["method.median"]),
    ("getattr(n, 'nanmedian')(x)", ["method.nanmedian"]),
    ("vars(np)['percentile'](x, 5)", ["method.percentile"]), ("np.__dict__['median'](x)", ["method.median"]),
    ("vars(np)['mean'](x); vars(np)[name]; vars(np)['median'] = 1; row['median']; f(np)['median']; row.cells['median']", []),
    ("methodcaller('mean'); attrgetter(name); methodcaller(); attrgetter('median.x')", []),
    ("# np.median(x)\ns = 'np.median(x)'", []),
])
def test_lint_finds(source, want):
    assert names(source) == want


@pytest.mark.parametrize("source", [
    "import numpy as np\ngetattr(np, name)(x)", "how = 'median'\ndf.agg(how)", "eval('np.median(x)')", "from helpers import median\nmedian(x)",
    "from scipy.stats.mstats import mquantiles\nmquantiles(x)", "df.describe()", "import statistics\nstatistics.median_low(x)",
    "from scipy.stats import iqr\niqr(x)", "vars(np).get('median')(x)", "from numpy import *\nglobals()['median'](x)",
    "df.eval('a.median()')", "exec('np.median(x)')", "sorted(x)[len(x) // 2]",
])
def test_known_limit_the_lint_cant_see(source):
    """What P-0.2 says it doesn't cover. If one starts being found, narrow the limits in the ledger."""
    assert names(source) == []


def project(tmp_path, code):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text(code)
    (tmp_path / "stats_scope.txt").write_text("pkg/**/*.py\n")
    assert stats_lint.main(["--write-baseline"], tmp_path) == 0
    return tmp_path / "pkg" / "a.py"


def test_baseline_mode_fails_only_on_new_calls(tmp_path):
    old = "import numpy as np\nm = np.median(x)\n"
    f = project(tmp_path, old)
    assert stats_lint.main([], tmp_path) == 0
    f.write_text("import numpy as np\n\n\n# moved\nm = np.median(x)\n")
    assert stats_lint.main([], tmp_path) == 0
    f.write_text(old + "k = np.median(x)\n")                                       # the same call a second time
    assert stats_lint.main([], tmp_path) == 1
    f.write_text(old + "k = x.quantile(0.9)\n")
    assert stats_lint.main([], tmp_path) == 1
    f.write_text("m = nearest_rank(x, 0.5)\n")                                     # fixed: still passes
    assert stats_lint.main([], tmp_path) == 0
    (tmp_path / "pkg" / "new.py").write_text(old)                                  # a new file
    assert stats_lint.main([], tmp_path) == 1


def test_what_the_command_says(tmp_path, capsys):
    f = project(tmp_path, "import numpy as np\nm = np.median(x)\nk = np.mean(x)\n")
    assert capsys.readouterr().out == "baseline: 1 uses in 1 files\n"
    base = tmp_path / "lint_baseline.txt"
    base.write_text(base.read_text() + "\n")                                       # a blank line is not an entry
    assert stats_lint.main([], tmp_path) == 0 and capsys.readouterr().out == "ok: 1 uses in 1 files, 0 not in the baseline\n"
    f.write_text("m = x.median()\n")
    assert stats_lint.main([], tmp_path) == 1
    assert capsys.readouterr().out == (
        "pkg/a.py:1: method.median is banned here, use nearest_rank(values, q): x.median()\n"
        "note: no longer used, run --write-baseline: pkg/a.py: np.median(x)\nFAIL: 1 uses in 1 files, 1 not in the baseline\n")
    assert stats_lint.main(["--fix"], tmp_path) == 2 and "Banned quantile" in capsys.readouterr().out


def test_the_script_itself():
    run = subprocess.run([sys.executable, stats_lint.__file__, "--help"], capture_output=True, text=True)
    assert run.returncode == 2 and "--write-baseline" in run.stdout


def test_a_folder_in_scope_isnt_a_file(tmp_path):
    f = project(tmp_path, "")
    (tmp_path / "pkg" / "sub.py").mkdir()
    assert stats_lint.scope(tmp_path) == [f]


def test_scope_refuses_a_path_that_matches_nothing(tmp_path):
    project(tmp_path, "")
    (tmp_path / "stats_scope.txt").write_text("pkg/**/*.py\ngone.py\n")
    with pytest.raises(ValueError):
        stats_lint.scope(tmp_path)


def test_no_new_banned_call_in_strathe():
    new, _ = stats_lint.compare(stats_lint.scan(), stats_lint.read_baseline())
    assert new == []


def test_only_this_file_is_exempt():
    every = {p for g in ("calibration", "proofs", "scripts") for p in (stats_lint.ROOT / g).rglob("*.py")}
    assert {p.name for p in every - set(stats_lint.scope())} == {"test_p0_2.py"}
