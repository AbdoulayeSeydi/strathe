"""The one quantile convention for Strathe's reported statistics (plan section 0, A-033, A-040).

The function is the same code as in the plan's Appendix A; test_p0_2.py fails if they drift apart.
q * n is computed in floating point. At the plan's levels (0.05, 0.50, 0.90, 0.95, 0.99) that is exact enough for every n
up to 5,000, but a level such as 0.07 or 0.55, or a computed one such as 1 - 0.95, can land one rank high when q * n should be a whole
number, without a warning. Pass fractions.Fraction(7, 100) for such a level. An int too large for a float raises OverflowError.
"""
import math
import numbers


def nearest_rank(values, q):
    """The q-quantile as the ceil(q*n)-th smallest value (k >= 1); no interpolation.
    Raises ValueError for empty input, q outside [0, 1], or non-finite values;
    TypeError for non-numeric values (bools and strings included)."""
    if isinstance(q, bool) or not isinstance(q, numbers.Real):
        raise TypeError("q must be a real number")
    if not (0.0 <= float(q) <= 1.0):
        raise ValueError("q must satisfy 0 <= q <= 1")
    v = list(values)
    if not v:
        raise ValueError("empty input")
    for x in v:
        if isinstance(x, bool) or not isinstance(x, numbers.Real):
            raise TypeError(f"non-numeric value: {x!r}")
        if not math.isfinite(float(x)):
            raise ValueError(f"non-finite value: {x!r}")
    v.sort()
    k = max(1, math.ceil(q * len(v)))
    return v[k - 1]
