"""P-0.2: nearest_rank() against hand-computed order statistics, its input contract, and the banned-call lint."""
import ast
import math
import numbers
import random
import statistics
import subprocess
import sys
from decimal import Decimal
from fractions import Fraction

import numpy as np
import pytest

import plan_manifest
import stats_lint
from nearest_rank import _exact_level, nearest_rank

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
    (range(1, 21), 1 - 0.95, 1), (range(1, 101), 0.07, 7), (range(1, 101), 0.55, 55),      # floating point gives one rank too high
    ([3, 1, 2], 0, 1), ([3, 1, 2], 1, 3), ([3, 1, 2], np.int64(1), 3),                     # whole levels
])
def test_hand_computed(values, q, want):
    assert nearest_rank(values, q) == want


@pytest.mark.parametrize("write", [lambda p: p / 1000, lambda p: 1 - (1000 - p) / 1000, lambda p: p * 0.001,
                                   lambda p: np.float64(p / 1000), lambda p: Fraction(p, 1000)],
                         ids=["literal", "one minus", "product", "numpy", "fraction"])
def test_every_three_decimal_level_is_exact(write):
    assert [_exact_level(write(p)) for p in range(1001)] == [Fraction(p, 1000) for p in range(1001)]


def test_against_an_exact_integer_reference():
    """Every level from 0.000 to 1.000: the rank is ceil(p*n/1000) in integer arithmetic."""
    for n in [*range(1, 31), 40, 125, 200]:
        values = range(1, n + 1)
        for p in range(1001):
            assert nearest_rank(values, p / 1000) == max(1, -(-p * n // 1000)), (p, n)


def test_a_level_between_the_three_decimal_ones_needs_a_fraction():
    assert nearest_rank(range(1, 10), Fraction(1, 3)) == 3 and nearest_rank(range(1, 11), Fraction(1, 3)) == 4
    for q in (1 / 3, 0.0505, 0.95 + 2e-12, 0.95 - 2e-12, 1 + 2e-12, -2e-12):
        with pytest.raises(ValueError):
            nearest_rank([1, 2], q)
    assert nearest_rank(range(1, 21), 0.95 + 5e-13) == nearest_rank(range(1, 21), 0.95 - 5e-13) == 19
    assert nearest_rank([1, 2], 1 + 5e-13) == 2 and nearest_rank([1, 2], -5e-13) == 1                 # taken as 1 and as 0


def test_against_numpys_inverted_cdf():
    rng = random.Random(0)
    for _ in range(500):
        v = [rng.choice([rng.gauss(0, 1), rng.randint(-3, 3)]) for _ in range(rng.randint(1, 60))]
        for q in (0.0, 0.05, 0.5, 0.9, 0.95, 0.99, 1.0):
            got = nearest_rank(v, q)
            assert got in v and got == np.quantile(v, q, method="inverted_cdf")


def test_differs_from_the_interpolated_median():
    assert nearest_rank([1, 2, 3, 4], 0.5) == 2 and np.median([1, 2, 3, 4]) == statistics.median([1, 2, 3, 4]) == 2.5


# --- the order of the values ---
class Wide(float):
    """A float with more than 64 bits, as np.longdouble has on x86 Linux."""
    def __new__(cls, value):
        self = super().__new__(cls, float(value))
        self.exact = Fraction(value)
        return self

    def as_integer_ratio(self):
        return self.exact.numerator, self.exact.denominator


@numbers.Real.register
class Plain:
    """A real type with no as_integer_ratio."""
    def __init__(self, value):
        self.value = value

    def __float__(self):
        return self.value


@numbers.Rational.register
class Ratio:
    """A rational type with only what the standard asks for, a numerator and a denominator."""
    def __init__(self, numerator, denominator):
        self.numerator, self.denominator = numerator, denominator

    def __float__(self):
        return self.numerator / self.denominator


BIG, STEP = np.longdouble(1), np.finfo(np.longdouble).eps
PAIRS = {                                                              # (smaller, larger): one apart, however they are written
    "int and numpy float": (np.float64(2 ** 53), 2 ** 53 + 1), "numpy ints": (np.int64(2 ** 62), np.int64(2 ** 62 + 1)),
    "numpy float and numpy int": (np.float64(2 ** 53), np.int64(2 ** 53 + 1)), "huge int": (np.float64(1), 10 ** 400),
    "huge ints": (10 ** 400, 10 ** 400 + 1), "fractions": (Fraction(1, 3) - Fraction(1, 10 ** 30), Fraction(1, 3)),
    "float and fraction": (Fraction(1, 10), 0.1), "small floats": (np.float32(0.1), np.float16(0.1) + np.float16(0.001)),
    "stand-in wide floats": (Wide(Fraction(1, 3)), Wide(Fraction(1, 3) + Fraction(1, 10 ** 30))), "longdouble": (BIG, BIG + STEP),
    "too wide for a float": (10 ** 308, Wide.__new__(Wide, 1)), "no as_integer_ratio": (Plain(1.5), Plain(2.5)),
    "other rationals": (Ratio(2 ** 53, 1), Ratio(2 ** 53 + 1, 1))}
PAIRS["too wide for a float"][1].exact = Fraction(10 ** 400)


@pytest.mark.parametrize("low, high", PAIRS.values(), ids=PAIRS)
def test_values_are_ranked_exactly(low, high):
    for pair in ([low, high], [high, low]):
        assert nearest_rank(pair, 0.5) is low and nearest_rank(pair, 1.0) is high


def test_equal_values_keep_their_order():
    assert type(nearest_rank([1.0, 1], 0.5)) is float and type(nearest_rank([1, 1.0], 0.5)) is int


def test_random_mixed_values_against_scaled_integers():
    """Values k + j/4 near 0, 2^53 and 2^62, in every type that holds them exactly: the reference sorts the integers 4k + j."""
    rng = random.Random(0)
    for _ in range(3000):
        base, values, scaled = rng.choice([0, 2 ** 53, 2 ** 62]), [], []
        for _ in range(rng.randint(1, 9)):
            four = 4 * base + rng.randint(-20, 20)
            types = [lambda: Fraction(four, 4)] + [lambda: four // 4, lambda: np.int64(four // 4)] * (four % 4 == 0)
            types += [lambda: four / 4, lambda: np.float64(four / 4)] * (Fraction(four / 4) == Fraction(four, 4))
            values.append(rng.choice(types)())
            scaled.append(four)
        p = rng.randint(0, 1000)
        got = nearest_rank(values, p / 1000)
        want = sorted(scaled)[max(1, -(-p * len(scaled) // 1000)) - 1]
        assert scaled[next(i for i, v in enumerate(values) if v is got)] == want


# --- the input contract ---
@pytest.mark.parametrize("values, q, error", [
    ([], 0.5, ValueError), ([1, 2], 1.5, ValueError), ([1, 2], -0.1, ValueError), ([1, 2], math.nan, ValueError),
    ([1, math.nan], 0.5, ValueError), ([1, math.inf], 0.5, ValueError), ([1, -math.inf], 0.5, ValueError),
    (np.array([1.0, np.nan]), 0.5, ValueError),
    ([1, True], 0.5, TypeError), ([1, np.True_], 0.5, TypeError), ([1, "2"], 0.5, TypeError), ("123", 0.5, TypeError),
    ([1, None], 0.5, TypeError), ([1, 2], "0.5", TypeError), ([1, 2], True, TypeError),
    ([1, 2], math.inf, ValueError), ([1, 2], -math.inf, ValueError), ([1, 2], 2, ValueError), ([1, 2], -1, ValueError),
    ([1, 2], Fraction(3, 2), ValueError), ([1, 2], Fraction(-1, 10 ** 30), ValueError),
    ([1, np.longdouble("inf")], 0.5, ValueError), ([1, np.float32("nan")], 0.5, ValueError), ([1, Plain(math.inf)], 0.5, ValueError),
    ([1, Plain(math.nan)], 0.5, ValueError), ([1, Decimal(1)], 0.5, TypeError), ([1, 1j], 0.5, TypeError),
])
def test_refuses(values, q, error):
    with pytest.raises(error):
        nearest_rank(values, q)


@pytest.mark.parametrize("values, q, message", [
    *[([1, 2], q, "q must be a real number") for q in (None, 1j, "0.5", True, Decimal("0.5"))],
    *[([1, x], 0.5, "non-finite value: ") for x in (math.nan, math.inf, np.float32("nan"), np.longdouble("-inf"), Plain(math.nan))],
    *[([1, x], 0.5, "non-numeric value: ") for x in (None, 1j, "2", False, Decimal(1))]])
def test_says_what_it_refuses(values, q, message):
    with pytest.raises((TypeError, ValueError), match=message):
        nearest_rank(values, q)


def test_leaves_its_input_alone():
    v = [3, 1, 2]
    nearest_rank(v, 0.5)
    assert v == [3, 1, 2]


def test_same_code_as_the_plan():
    def code(source):
        """Everything nearest_rank() rests on: the constants and the three functions."""
        return {getattr(n, "name", None) or n.targets[0].id: ast.dump(n) for n in ast.parse(source).body
                if getattr(n, "name", "") in ("_exact_value", "_exact_level", "nearest_rank")
                or isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "").startswith("_LEVEL")}
    plan = code(plan_manifest.appendix_script(plan_manifest.read(plan_manifest.PLAN)))
    assert len(plan) == 5 and plan == code(plan_manifest.read(plan_manifest.ROOT / "proofs" / "nearest_rank.py"))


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
    ("import numpy.ma as ma\nma.median(x)", ["numpy.ma.median"]),
    ("import numpy.ma\nnumpy.median(x)", ["numpy.median"]), ("n = 1\nimport numpy\nn = numpy\nn.median(x)", ["numpy.median"]),
    ("import numpy as np\nhasattr(np, 'median')", []), ("hasattr(df, 'median')", []),
    ("from numpy import mean\nmedian(x)", []), ("getattr()", []),
    ("import_module()\n__import__()\n__import__(3)\nimport_module(3)\ngetattr(np)\ngetattr(np, 3)", []),
    ("import pandas as pd\nf = pd.Series.median", ["method.median"]),
    # a banned name from anywhere else (T0-42)
    ("from torch import quantile\nquantile(x, 0.5)", ["method.quantile"]), ("from torch import quantile as q\nq(x, 0.5)", ["method.quantile"]),
    ("from jax.numpy import nanmedian as m\nk = m\nk(x)", ["method.nanmedian", "method.nanmedian"]),
    ("from scipy.ndimage import median, mean\nmean(x); median(x)", ["method.median"]), ("import torch.quantile as q\nq(x)", ["method.quantile"]),
    ("from helpers import median\nmedian(x)", ["method.median"]), ("from . import median\nmedian(x)", ["method.median"]),
    ("from .numpy import median\nmedian(x)", ["method.median"]), ("from ..stats import quantile as q\nf(q)", ["method.quantile"]),
    ("from numpy import median\ndef f():\n    from torch import median\nmedian(x)", ["numpy.median"]),
    ("from torch import median\n__all__ = ['median']", []), ("from torch import mean as median\nmedian(x)", []),
    ("import median\nmedian(x)", []), ("from .numpy import *\nmedian(x)", []), ("from . import *\nmedian(x)", []),
    # a name that is given to itself
    ("from numpy.ma import median as m\nm = m\nm(x)", ["numpy.ma.median"] * 2), ("import scipy.stats.qmc as q\nq = q\nq.scale(x)", []),
    ("import scipy.stats.qmc as q\nimport numpy.ma.core as c\nq = c\nc = q\nq.median(x)", ["numpy.core.median"]),
    # methods that aren't called where they are read
    ("f = x.quantile\nf(0.9)", ["method.quantile"]), ("g.agg(pd.Series.median)", ["method.median"]), ("row.median", ["method.median"]),
    ("getattr(df, 'quantile')(0.9)", ["method.quantile"]), ("getattr(df, 'mean')()", []),
    ("self.median = x\ndel self.quantile", []),
    # a method named in a string
    ("df.agg('median')", ["method.median"]), ("g.agg({'a': ['mean', 'median']})", ["method.median"]),
    ("g.transform(func='quantile')", ["method.quantile"]), ("df.pivot_table(aggfunc='median')", ["method.median"]),
    ("df.agg('mean'); df.rename('median'); print('median')", []),
    *[(f"df.{how}('{f}')", [f"method.{f}"]) for how in ("agg", "apply") for f in ("percentile", "nanmedian", "nanpercentile", "nanquantile")],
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
    ("attrgetter('mean', 'median')(df)", ["method.median"]), ("attrgetter('quantile', 'a.median', 'median', name)(df)", ["method.median", "method.quantile"]),
    ("attrgetter(name, 'std', 'nanmedian')(np)", ["method.nanmedian"]), ("methodcaller('fillna', 'median')(df); getattr(df, 'mean', 'median')", []),
    ("x.__getattribute__('median')()", ["method.median"]), ("object.__getattribute__(x, 'quantile')(0.9)", ["method.quantile"]),
    ("df.__getattr__('median')()", ["method.median"]), ("x.__getattribute__('mean'); x.__getattribute__(name); x.__getattribute__()", []),
    ("vars(np)['percentile'](x, 5)", ["method.percentile"]), ("np.__dict__['median'](x)", ["method.median"]),
    ("vars(np)['mean'](x); vars(np)[name]; vars(np)['median'] = 1; row['median']; f(np)['median']; row.cells['median']", []),
    ("methodcaller('mean'); attrgetter(name); methodcaller(); attrgetter('a.x')", []),
    ("attrgetter('median.__call__')(df)", ["method.median"]), ("attrgetter('a.quantile.b', 'x.y')(df)", ["method.quantile"]),
    ("# np.median(x)\ns = 'np.median(x)'", []),
])
def test_lint_finds(source, want):
    assert names(source) == want


@pytest.mark.parametrize("source", [
    "import numpy as np\ngetattr(np, name)(x)", "how = 'median'\ndf.agg(how)", "eval('np.median(x)')", "from helpers import middle\nmiddle(x)",
    "from torch import *\nmedian(x)", "x.reduce('median')", "from operator import attrgetter as ag\nag('median')(x)", "g = getattr\ng(np, 'median')(x)",
    "partial(getattr, np)('median')(x)", "f = df.agg\nf('median')", "getattr(np, f'median')(x)", "getattr(*(np, 'median'))(x)",
    "match np:\n    case object(median=m):\n        m(x)", "operator.itemgetter('median')(vars(np))",
    "from scipy.stats.mstats import mquantiles\nmquantiles(x)", "df.describe()", "import statistics\nstatistics.median_low(x)",
    "from scipy.stats import iqr\niqr(x)", "vars(np).get('median')(x)", "from numpy import *\nglobals()['median'](x)",
    "df.eval('a.median()')", "exec('np.median(x)')", "sorted(x)[len(x) // 2]",
])
def test_known_limit_the_lint_cant_see(source):
    """What P-0.2 says it doesn't cover. If one starts being found, narrow the limits in the ledger."""
    assert names(source) == []


# One new rule broken at a time; the case beside it has to notice.
LINT_BREAKS = [
    ("in list(resolve(node.value)):", "in resolve(node.value):", "from numpy.ma import median as m\nm = m\nm(x)", ["numpy.ma.median"] * 2),
    ('module = "." * node.level + ', "module = ", "from .numpy import median\nmedian(x)", ["method.median"]),
    ('if is_banned(f"{module}.{f}"):', "if True:", "from pandas import *\nmedian(x)", []),
    ('for full in meanings if "." in full]', "for full in meanings if False]", "from torch import median\nmedian(x)", ["method.median"]),
    ('for full in meanings if "." in full]', "for full in meanings]", "import median\nmedian(x)", []),
    ('"attrgetter": slice(None)', '"attrgetter": slice(1)', "attrgetter('mean', 'median')", ["method.median"]),
    ('"methodcaller": slice(1)', '"methodcaller": slice(None)', "methodcaller('fillna', 'median')", []),
    ('"getattr": slice(1, 2)', '"getattr": slice(1, None)', "getattr(df, 'mean', 'median')", []),
    ('"__getattribute__": slice(2)', '"__getattribute__": slice(1)', "object.__getattribute__(x, 'median')", ["method.median"]),
    ('"__getattribute__": slice(2)', '"__getattribute__": slice(1, 2)', "x.__getattribute__('median')", ["method.median"]),
    (', "__getattr__": slice(2)}', "}", "x.__getattr__('median')", ["method.median"]),
    ("in sorted(NAMES):", 'in ("median", "quantile"):', "df.agg('nanmedian')", ["method.nanmedian"]),
    ('for part in name.split(".")]', 'for part in name.split(".")[-1:]]', "attrgetter('median.__call__')", ["method.median"]),
    ("in sorted(NAMES & set(looked_up)):", "in sorted(NAMES & set(looked_up))[:1]:", "attrgetter('median', 'quantile')", ["method.median", "method.quantile"]),
]


@pytest.mark.parametrize("old, new, source, want", LINT_BREAKS)
def test_each_new_rule_of_the_lint_is_needed(old, new, source, want):
    assert names(source) == want
    text = plan_manifest.read(stats_lint.__file__)
    assert text.count(old) == 1
    broken = {"__name__": "broken", "__file__": stats_lint.__file__}
    exec(compile(text.replace(old, new), "broken", "exec"), broken)
    try:
        got = [name for _, name, _ in broken["banned_uses"](source)]
    except RuntimeError:                                                           # the set changed while it was read
        got = None
    assert got != want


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
    every = {p for g in ("calibration", "jobs", "proofs", "scripts", "services") for p in (stats_lint.ROOT / g).rglob("*.py")}
    assert {p.name for p in every - set(stats_lint.scope())} == {"test_p0_2.py"}
