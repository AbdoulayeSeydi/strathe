"""
loaded_terms.py -- the forces a payload adds that the calibrated parameters can't hold (written by `strathe payload`).

The model's equations are about the centre of gravity. A payload moves it, and then:
- a sideways shift heels the vehicle (the parameters have fore-aft and vertical offsets only);
- the hull's drag still acts where the hull is, now away from the centre of gravity, so driving pitches and yaws it;
- the payload's own drag acts at the payload.
Each point's drag uses that point's own velocity (v + omega x r), so it always takes energy out.

VehicleConstants.loaded holds one of these, read from a vehicle description's `loaded:` block. None (every vehicle
without a payload) leaves the engines' arithmetic exactly as it was. No dependencies on the rest of Strathe.
"""
from __future__ import annotations

from dataclasses import dataclass

import math


@dataclass(frozen=True)
class LoadedTerms:
    cg_cb_offset_y: float = 0.0            # m: centre of gravity right of the centre of buoyancy
    hull_at_m: tuple = (0.0, 0.0, 0.0)     # where the hull's calibrated drag acts, from the centre of gravity (FRD)
    drag: tuple = ()                       # ((x, y, z), (kx, ky, kz)): quadratic drag kx|u|u ... at a point, N/(m/s)^2

    @classmethod
    def from_dict(cls, d):
        if not d:
            return None
        bad = set(d) - {"cg_cb_offset_y", "hull_at_m", "drag", "source"}
        if bad:
            raise ValueError(f"loaded: unknown key(s) {sorted(bad)}; `strathe payload` writes this block")

        def three(x):
            t = tuple(float(v) for v in x)
            if len(t) != 3 or not all(math.isfinite(v) for v in t):
                raise ValueError(f"loaded: needs 3 finite numbers, got {x}")
            return t
        out = cls(float(d.get("cg_cb_offset_y", 0.0)), three(d.get("hull_at_m", (0, 0, 0))),
                  tuple((three(i["at_m"]), three(i["k"])) for i in d.get("drag", ())))
        return out if out != cls() else None

    def to_dict(self) -> dict:
        return {"cg_cb_offset_y": self.cg_cb_offset_y, "hull_at_m": list(self.hull_at_m),
                "drag": [{"at_m": list(r), "k": list(k)} for r, k in self.drag]}


def _at(v, r):
    """The velocity of the point r: v + omega x r."""
    return (v[0] + v[4] * r[2] - v[5] * r[1], v[1] + v[5] * r[0] - v[3] * r[2], v[2] + v[3] * r[1] - v[4] * r[0])


def loaded_wrench(terms: LoadedTerms, lin, quad, righting_weight: float, v, up) -> list:
    """[Fx..Tz] to add to the other forces. v: body velocity through the water; up: world-up in body axes,
    [sin(pitch), -cos(pitch) sin(roll), -cos(pitch) cos(roll)]; lin, quad: the hull's calibrated damping."""
    W, y = righting_weight, terms.cg_cb_offset_y
    out = [0.0, 0.0, 0.0, -y * W * up[2], 0.0, y * W * up[0]]   # -g(eta), Fossen (2011) eq. 4.6, y_g - y_b
    r = terms.hull_at_m
    if r[0] or r[1] or r[2]:
        h = _at(v, r)
        F = [(lin[i] + quad[i] * abs(h[i])) * h[i] for i in range(3)]
        for i in range(3):   # the engine already applied the hull's drag at the centre of gravity
            out[i] += F[i] - (lin[i] + quad[i] * abs(v[i])) * v[i]
        _moment(out, r, F)
    for r, k in terms.drag:
        h = _at(v, r)
        F = [-k[i] * abs(h[i]) * h[i] for i in range(3)]
        for i in range(3):
            out[i] += F[i]
        _moment(out, r, F)
    return out


def _moment(out, r, F):
    out[3] += r[1] * F[2] - r[2] * F[1]
    out[4] += r[2] * F[0] - r[0] * F[2]
    out[5] += r[0] * F[1] - r[1] * F[0]
