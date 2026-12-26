"""The one quantile convention for Strathe's reported statistics (plan section 0, A-033, A-040, A-092).

The constants and functions are the same code as in the plan's Appendix A; test_p0_2.py fails if they drift apart.
The rank is computed in exact rational arithmetic, so it is right for any number of values. An int or a fractions.Fraction q is used as
given. A float q means a level with at most three decimals: within 1e-12 of one (0 and 1 included) it is taken as that level, so
1 - 0.95 is 0.05; any other float is refused. Among equal values, the one that comes first in the input is ranked first.
"""
import math
import numbers
from fractions import Fraction

_LEVEL_GRID = 1000                    # a float q stands for a level with at most three decimals (A-092)
_LEVEL_SNAP = Fraction(1, 10**12)     # ...and must lie within 1e-12 of it


def _exact_value(x):
    """x as an exact Fraction, so ints of any size and floats of any precision compare exactly (A-092).
    Raises ValueError for a non-finite value."""
    if isinstance(x, numbers.Integral):
        return Fraction(int(x))
    if isinstance(x, numbers.Rational):
        return Fraction(int(x.numerator), int(x.denominator))
    try:                                            # every Python and NumPy float type, longdouble included,
        n, d = x.as_integer_ratio()                 # gives its exact value without rounding to 64 bits
    except (ValueError, OverflowError):
        raise ValueError(f"non-finite value: {x!r}") from None
    except AttributeError:                          # another Real type: its float value, if finite
        f = float(x)
        if not math.isfinite(f):
            raise ValueError(f"non-finite value: {x!r}") from None
        n, d = f.as_integer_ratio()
    return Fraction(int(n), int(d))


def _exact_level(q):
    """q as an exact Fraction in [0, 1] (A-092)."""
    if isinstance(q, bool) or not isinstance(q, numbers.Real):
        raise TypeError("q must be a real number")
    if isinstance(q, numbers.Integral):
        level = Fraction(int(q))
    elif isinstance(q, numbers.Rational):
        level = Fraction(int(q.numerator), int(q.denominator))
    else:
        x = float(q)
        if not math.isfinite(x):
            raise ValueError("q must be finite")
        level = Fraction(round(x * _LEVEL_GRID), _LEVEL_GRID)
        if abs(Fraction(x) - level) > _LEVEL_SNAP:
            raise ValueError("a float q must be a level with at most three decimals; "
                             "pass a fractions.Fraction for any other level")
    if not 0 <= level <= 1:
        raise ValueError("q must satisfy 0 <= q <= 1")
    return level


def nearest_rank(values, q):
    """The q-quantile as the ceil(q*n)-th smallest value (k >= 1); no interpolation.
    The rank is computed in exact rational arithmetic (A-092).
    Raises ValueError for empty input, q outside [0, 1], a float q that isn't a three-decimal level,
    or non-finite values; TypeError for non-numeric values (bools and strings included)."""
    level = _exact_level(q)
    v = list(values)
    if not v:
        raise ValueError("empty input")
    for x in v:
        if isinstance(x, bool) or not isinstance(x, numbers.Real):
            raise TypeError(f"non-numeric value: {x!r}")
    keyed = sorted(((_exact_value(x), i) for i, x in enumerate(v)))   # exact order; ValueError if non-finite
    k = max(1, math.ceil(level * len(v)))
    return v[keyed[k - 1][1]]
