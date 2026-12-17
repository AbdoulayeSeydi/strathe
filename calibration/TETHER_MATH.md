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

## Claim 6. The cable's length can be read from the thrust

With no tension logged, `length_m: from_positions` uses Newton's second law along the cable. Let `r` be the distance from the anchor, `f` the
thrust away from it, `L` the free length and `1/k = 1/(hold) + L/EA` the give of cable and rig in series. While the cable is straight and taut:

    f = k (r - L) + m r'' + d r'

with `m` the vehicle's mass and added mass along the cable and `d` its drag there, linearised (`r''` has the turning part `|v_across|^2 / r` taken off).
It's linear in `k`, `-k L`, `m` and `d`, so least squares has exactly one answer whenever the columns `(r, 1, r'', r')` aren't a
combination of each other over the taut samples; a vehicle that settles at two different pulls is enough to separate `k` and `L`. At rest
it reduces to `L = r - f / k`: the furthest point less the stretch that the thrust there explains.

Taking the stretch as a constant is wrong in general: it's `f / k`, which differs with every vehicle's thrust and every rig. And leaving out `m r''` puts
the length too long, because the furthest point is where the vehicle is being braked and the pull is more than the thrust.

Which samples are taut depends on `L`, so the two are solved in turn until `L` stops moving by 0.1 mm. That this loop converges is checked on
logs, not proved. Neglected: the cable's weight and bow, the vehicle's net buoyancy, and a current. Each adds a force `e` along the cable and moves
`L` by `e / k`.

## Claim 7. Thrust that's off by a scale doesn't matter to the cable

Thrust from a PWM curve is usually off by some factor `s`. Claim 6's balance is homogeneous: if `(k, L, m, d)` solves `f = k (r - L) + m r'' + d r'`, then
`(s k, L, s m, s d)` solves it for `s f`, with the same residuals times `s`. So **the length read is unchanged and the pull comes out in the log's own newtons**, scaled like
the thrust. The vehicle's equation is homogeneous in the same way, so the calibration sees one consistent factor on every force, and predicts the same motion. A load cell
doesn't have this property: its true newtons disagree with mis-scaled thrust, which puts an error `(1 - s) T` into the fit. (Exact for `k`, the give of cable and
rig together; splitting it into the two uses the cable's known stiffness.)

## Claim 8. What an error in the pull does to the drag, and why cutting helps

Write the force balance along an axis as `y = Phi theta + T`, with `theta` the mass and drag and `T` the cable's pull. With a pull that's wrong by `e(t)`, least squares returns

    theta^ - theta = (Phi' Phi)^-1 Phi' e     =>     |theta^ - theta| <= |e| / sigma_min(Phi)

(`Phi (Phi'Phi)^-1` has norm `1 / sigma_min`). More data doesn't remove it: `|e|` and `sigma_min` both grow as `sqrt(n)`. Say the model's error is
at most a share `rho` of the pull, plus `e0`. Keep only samples whose modelled pull is at most `c`: each then has `|e| <= (rho c + e0)/(1 - rho)` at most, so

    |theta^ - theta| <= sqrt(n_kept) (rho c + e0) / ((1 - rho) sigma_min(Phi_kept))

while correcting every stretch carries `rho T` at the full pull. The bound falls with `c` and rises as `sigma_min(Phi_kept)` shrinks. So **cutting helps when
what's left still moves the vehicle enough, and not otherwise**: a theorem about when, not a promise that it always does. Ignoring the cable is `rho = 1` at the full pull.

Strathe's fit replays the motion instead of solving this line, so the bound describes its linearisation; how much it gains is measured.

## Claim 9. Roll and pitch can't be calibrated from logs where nobody commanded them

Suppose the roll torque is only ever the autopilot's answer to the roll itself, `tau = -K phi - D p`. The model is `p' = g tau - c sin(phi) - d p`. For any `a`, in small angles,

    (g, c, d)  and  (g + a, c - a K, d - a D)     give the same p' at every instant.

A whole line of different vehicles fits the logs equally well, whatever the amount of data or the method. Only a torque that doesn't come from the roll itself breaks the
tie: a stick movement or a free-decay test. On DFKI the roll and pitch sticks were off centre 0% of the time in every recording. With noise the fit picks some point on that line: in a simulated
closed loop with a true gain of 3.85, it returned -4.1, 13.4 and 8.6.

## What isn't proved

- **That a real cable behaves like this.** Bending stiffness, snagging, waves, vortex-induced vibration and a current that varies with depth are left out.
- **The final position after a violent snap.** Energy and reach stay bounded, but when the cable snatches a heavy vehicle the path afterwards
  depends sensitively on small differences, as it does in reality (TETHER.md has the sizes).
- **Accuracy in time** is first order: halving the sub-step halves the error. The attack reports how much it changes.
