# Tethers

A cable pulls on an ROV, turns it, and stops it when it runs out. Ignored, it's learned as drag. Strathe handles it in two places, both off
unless you ask:

| | What it does |
|---|---|
| **Calibrating** (`tether:` in the ingest spec) | Gives the fit the cable's pull as a known force, so it isn't learned as the vehicle's drag |
| **Simulating** (`--tether` in `arena`, `fleet` and `train-fleet`) | A cable that drives the vehicle: force and torque at the attachment point, worked out inside the equations of motion at every sub-step, in all three of Strathe's engines |

Why the numerics can be trusted is proved in [TETHER_MATH.md](TETHER_MATH.md). How well it matches a real cable is measured, below.

## Calibrating from tethered logs

In your ingest spec, one of three ways:

```yaml
# 1. You log the cable's tension
tether:
  tension_column: tension_n          # the CABLE's tension. A load cell on a pulley reads something else: see below
  tension_delay_s: 0.0               # how late its clock is
  position: {x: pos_x, y: pos_y, z: pos_z, unit: m}    # the vehicle, in the spec's world frame
  anchor_m: [3.3, 8.5, -8.5]         # where the cable is held, same frame
  attach_m: [-0.19, -0.10, -0.03]    # on the vehicle, body frame, from the thrusters' origin
  files: "_tethered_"                # only recordings whose file name matches this were tethered

# 2. You don't log tension: worked out from where the vehicle went
tether:
  cable: {length_m: from_positions}  # or the length in metres; see "No tension log"
  position: {x: pos_x, y: pos_y, z: pos_z, unit: m}
  anchor_m: [3.3, 8.5, -8.5]
  attach_m: [-0.19, -0.10, -0.03]
  files: "_tethered_"

# 3. You log the pull itself
tether:
  pull: {x: fx, y: fy, z: fz, frame: world}    # or body
  attach_m: [-0.19, -0.10, -0.03]
```
With a DVL and no positions and no tension, Strathe can't tell when the cable is taut: record with it slack, or drop those stretches (`exclude_samples:`).

**A load cell on a pulley doesn't read the tension.** It reads the squeeze of the cable's two legs: `2 T sin(wrap / 2)`. Convert it first
(`examples/dfki_tether/add_tether_force.py` does, for DFKI's). Uncorrected, the pull looked 40% too big.

**Check the clocks.** DFKI's tension clock is off by up to about a second in some runs, enough to spoil the fit.

### No tension log

`length_m: from_positions` reads the free length off the furthest the vehicle got from the anchor (99th percentile), less 0.36 m. On DFKI's 11 runs, with cables
from 5 to 15 m, that offset was the same to 5 cm. Two conditions: **the cable must have been pulled taut** in each recording, and 0.36 m is DFKI's
rig (reel, hooks, 35-45 N), not a law. Length matters: 10 cm changes the average pull by about a fifth. If you know the length, give it.

## Simulating a tether

```yaml
tether:
  anchor_m: [0, 0, -5]               # world frame, z down
  length_m: 12
  attach_m: [-0.15, 0, 0]            # from the centre of gravity
  anchor_stiffness_n_per_m: 100      # what holds it gives; leave out for a rigid anchor. 100 is DFKI's rig
  # diameter_m, mass_per_m, weight_in_water_n_per_m (+ sinks), axial_stiffness_n, axial_damping_s, drag_normal,
  # drag_tangential, water_density, segments: defaults are Blue Robotics' Fathom tether in fresh water
```
```bash
python strathe.py arena --params my_calibration.yaml --tether my_tether.yaml
python strathe.py fleet --tether my_tethers.yaml
```
With a payload (`strathe payload`), `attach_m` is from the **loaded** centre of gravity: subtract the shift the payload report gives.

For the fleet, one block tethers both vehicles alike; a list gives each its own (`null`: none). The teammate models don't know about the cables, and
the cables don't touch each other. `info["tether_tension_n"]` reports the pull in `arena`. Cost: 0.3 to 0.8 ms per sub-step.

## How well it matches a real cable

DFKI's BlueROV2 (Khanmeh et al., Sci Data 2025; CC BY 4.0): 11 runs, 5 to 15 m of Fathom tether from a fixed pulley, the tension measured and the cable's shape
tracked. Driven with the vehicle's measured track, two settings (the rig's give, and how much longer than its label the free cable is) picked on ten
runs and checked on the eleventh, every run in turn:

| On the run left out (median of 11) | Straight stretchy line | Cable model |
|---|---|---|
| Average pull, predicted / measured | 0.65 | 0.98 (0.66 to 1.32) |
| Variation in the pull explained, R2 | 0.58 | 0.70 (0.54 to 0.78) |
| Taut or slack, right | 87% | 86% (79 to 91%) |
| Cable shape, typical error | 0.54 m | 0.35 m |

All eleven picks were the same: 100 N/m of give and 0.40 m over the label. On one run the average pull is still a third off.

Independently, the surge and sway force the thrusters don't explain follows the corrected measured pull with slopes of **1.08** (95% CI 0.99 to 1.16) and **1.05**
(0.95 to 1.14): the reconstructed force is the one the vehicle felt. Heave doesn't follow it (0.22), and why isn't known.

## Does it improve calibration?

RESULTS_PLACEHOLDER

## What it doesn't cover

- **Real proof is one vehicle and one cable.** No public logs of another tethered vehicle with a known pull or anchor were found. Other vehicles
  were tested in simulation only.
- A cable that snags, touches the bottom or the vehicle, or is paid out and reeled in while you log.
- A current that changes along the cable, waves, and bending stiffness.
- **Simulator exports don't carry the tether**: it's in Strathe's own engines.
- Roll and pitch aren't helped: the pull explains almost none of the leftover roll and pitch torque on DFKI.
