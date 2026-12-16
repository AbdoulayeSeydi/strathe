# Why the tether can be trusted: the mathematics

What is proved here holds for **every** vehicle, cable, thrust and current, because the proofs use no particular values. What
mathematics can't prove is that a model matches a particular real cable. Only measurements do that: [TETHER.md](TETHER.md)
has those, and their limits.

`stress/prove_tether.py` attacks each claim with random vehicles (3 kg to 2 t) and cables (1 to 300 m); `tests/test_tether.py`
checks them in CI.

## The model

Nodes `p_0 ... p_n` of mass `m` (the cable's own and the water it carries), the anchor at one end, the vehicle's attachment point
at the other. Segment `i` has free length `l`, stiffness `k_i`, length `|d_i|`, stretch `c_i = |d_i| - l` and tension

    T_i = k_i * max(0, c_i + tau * dc_i/dt)   when c_i > 0,      T_i = 0   when c_i <= 0

so `T_i >= 0` **by construction: the cable can't push.** The first segment's `1/k` also carries the give of whatever holds it.
Each node feels its neighbours' tensions, its weight in water and drag across and along the cable.

Over a sub-step `h`, with `b = tau / h`, `s_i` = last step's stretch (0 if slack) and `q` the positions the nodes would reach
without tension, the new positions are

    p = argmin G(p),   G(p) = sum_j (p_j - q_j)' M_j (p_j - q_j) / (2 h^2)  +  sum_i U_i(|d_i|)
    U_i'(L) = T_i = k_i * max(0, (1 + b)(L - l) - b s_i)

`M_j = m I` for a node. For the vehicle's end, `M_n = (J M^-1 J')^-1`: the mass the vehicle shows at its attachment point, with `M`
its 6x6 mass matrix and `J` mapping its motion to that point.

## Claim 1. Each step has exactly one answer, and the solver finds it

- `U_i` is convex and non-decreasing in `L`: its slope `k max(0, ...)` is never negative and never decreases.
- `L = |p_i - p_(i-1)|` is convex in `p` (it's a norm of a linear function). A convex non-decreasing function of a convex function is
  convex, so every `U_i(|d_i|)` is convex in `p`.
- The mass term is strictly convex: every `M_j` is positive definite.

So `G` is strictly convex and grows without bound: **one minimiser exists, always.** Its Hessian is at least `mu I` with
`mu = (lightest M_j) / h^2`, so Newton's direction always points downhill, and Newton with a backtracking line search converges to it
from any start. At the minimum the gradient is zero, which is Newton's second law with the tension evaluated at the new positions.

**A certificate, not a tolerance.** Strong convexity gives `|p - p*| <= |grad G(p)| / mu`. The code reports that bound as
`Tether.worst_error_m`: how far, at most, any step of a run stopped from the exact answer.

## Claim 2. The cable never adds energy

*The tension.* Over a step, the work a segment takes in is `T (c - s)`. Its elastic energy is `E = k c_+^2 / 2`. Then `T (c - s) >= E(c) - E(s)`:
- stretched and pulling: `T (c - s) = k c (c - s) + k b (c - s)^2 >= k c (c - s) >= k (c^2 - s^2) / 2`;
- stretched but not pulling: then `(1 + b) c <= b s`, so `c < s`, and `0 >= k (c^2 - s^2) / 2`;
- slack: `T = 0` and `E(c) = 0 <= E(s)`.

*The motion.* With `v = (p - x)/h`, `v^` the velocity before tension, and `M (v - v^) = -h grad U`:
`v'Mv/2 - v^'Mv^/2 = v'M(v - v^) - (v - v^)'M(v - v^)/2 <= -h v' grad U`, and `h v' grad U =
sum_i T_i u_i . (d_i - d_i,old)` with `u_i = d_i / |d_i|`. Since `u_i . d_i,old <= |d_i,old|`, each term is at least `T_i (|d_i| - |d_i,old|)`, and that
is at least `T_i (c - s)` because `s >= |d_i,old| - l`. So the nodes lose at least the work the segments took in.

Adding the two: **kinetic + elastic energy after tension <= before it, whatever the step size, stiffness and mass.** There is no
largest stable stiffness. Drag scales each velocity component through the water by a factor between 0 and 1, so it only removes energy too.

*With the vehicle.* Its end is in the same minimisation, so the statement covers vehicle and cable together. The rest of the vehicle's
equations are Strathe's own: the Coriolis force does no work (`v' C(v) v = 0`) and its damping removes energy. They're integrated
explicitly, which is first-order accurate; that's why the attack allows a rise of 1% and not exactly 0.

## Claim 3. The vehicle can't go further than the energy allows

Let `C` be the whole cable's compliance (`sum 1/k_i`). Segments in series store at least `delta^2 / (2 C)` at total stretch `delta`
(Cauchy-Schwarz). By claim 2 that energy can only have come from the start and from the work of the steady force `F` (thrust, buoyancy,
the water's push) over the distance moved, at most `D + delta`. So

    delta^2 / (2 C) <= E_0 + F (D + delta)      =>      delta <= C F + sqrt( (C F)^2 + 2 C (E_0 + F D) )

and the attachment point stays within `length + delta` of the anchor. At rest, `delta = C F` at most.

## Claim 4. The pull is applied as Newton's laws require

The force on the vehicle is minus the force on the cable's last segment, at the attachment point `r`: a force `F` and a torque `r x F`. It's added
after the thrusters' lag, at every sub-step. The total momentum of vehicle and cable changes only by the anchor's pull and the water.

## Claim 5. A sub-step short enough for the vehicle

Explicit damping is stable while `h |M^-1 d(damping)/dv| < 2`. With damping `(D + Q|v|) v` the rate is at most the largest row sum of
`|M^-1| (|D| + 2 |Q v|)`. On a tether each sub-step is cut until that product is below 0.5 (`tether.split`). Ordinary vehicles need no
cut. A 3 kg torpedo twisted by an off-axis cable does: before this, it blew up.

## What isn't proved

- **That a real cable behaves like this.** Bending stiffness, snagging, waves, vortex-induced vibration and a current that varies with depth are left out.
- **The final position after a violent snap.** Energy and reach stay bounded, but when the cable snatches a heavy vehicle the path afterwards
  depends sensitively on small differences, as it does in reality.
- **Accuracy in time** is first order: halving the sub-step halves the error. The attack reports how much it changes.
