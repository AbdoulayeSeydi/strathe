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

`length_m: from_positions` reads the cable's free length, and how much what holds it gives, from your thrust: held at the cable's end, the vehicle pulls as
hard as it pushes ([TETHER_MATH.md](TETHER_MATH.md), claim 6). The report prints both; check them against what you know of the rig.

- **Each recording must pull the cable taut** for 5 s or more in all. One that doesn't is refused by name, not guessed: 38 of 38 tethered recordings were read and 16 of
  16 free ones refused.
- **If you know the length, give it.** 10 cm changes the average pull by about a fifth. The give is then read from the log, or give `anchor_stiffness_n_per_m`.
- **It needs thrust** (`wrench:`), and assumes a vehicle near neutral and little current: a steady force `e` along the cable moves the length by `e / give`.

How close it gets, against the load cell:

| | Length | Give | Average pull, predicted / measured |
|---|---|---|---|
| DFKI's 14 runs | within 16 cm of the load cell's own answer | 74 to 179 N/m (one rig, about 100) | median 1.04 (0.96 to 1.32) |
| Three simulated vehicles, 24 runs | 1 cm short to 7 cm long, of 5 m | 11% low to 17% high | median 0.89 (0.78 to 0.98) |

The method was worked out on these recordings. So it was then frozen and tried on **100 random rigs it had never seen**, with MuJoCo's cable instead of Strathe's and a lab's errors in the logs
(thrust off by a scale, a late position clock, a misplaced anchor, noise, a current). Pass marks were fixed first ([TETHER_PROTOCOL.md](TETHER_PROTOCOL.md)):

| | Pass mark | Result |
|---|---|---|
| Rigs read | 90% | 100 of 100 |
| Average pull, median (in the log's own newtons) | within 10% | 2% low |
| Average pull within 25% | 80% of rigs | 98 of 100; the worst two about half the truth |
| Taut or slack right, median | 85% of the time | 97% |
| Cable length | none set | median 0.4 cm long; 80% of rigs between 12 cm short and 14 cm long |

Every one of those rigs ran its cable out, so the "refuse the rest" mark wasn't exercised; 12 simulated logs with no cable at all were all refused.

- **If your thrust is off by a scale, that's fine here:** the length doesn't change and the pull comes out in the log's own newtons (TETHER_MATH.md, claim 7).
- **It can refuse a recording that did pull taut**: one where the vehicle only leaned on the cable, so distance and thrust hardly change and the length can't be told from how much
  the rig gives. On one simulated vehicle it refused 2 of 9. Two settings help; both are off unless you set them:

```yaml
tether:
  cable: {length_m: from_positions, anchor_stiffness_n_per_m: shared}   # one give for the rig, read from all its recordings
  unreadable: leave_out              # a recording still unreadable is left out and named, instead of stopping the ingestion
  ...
```
  - **`shared`**: one rig has one give, so it's read from every recording that shows it (the median) and each length is then read with it. A recording that doesn't show the thrust growing with distance is still
    accepted if the vehicle was held at the cable's end, pushing outward for 5 s or more without moving. The report prints the give and which recordings it came from.
  - **`unreadable: leave_out`** leaves such a recording out of everything (it isn't used as if it had no cable), and the warning names it. Everything else converts exactly as if it weren't there.
    It's a last resort: a wrong `anchor_m` hides taut stretches, so if many are left out, check the anchor first.
  - **Tried on 15 rigs it had never seen** (MuJoCo's cable, a lab's logging errors, 90 tethered recordings and 30 with no cable; pass marks fixed first, test E of [TETHER_PROTOCOL.md](TETHER_PROTOCOL.md)):

| | Each recording read alone | `shared` | Pass mark |
|---|---|---|---|
| Read | 89 of 90 | **90 of 90** | 97%, and no fewer than alone |
| Length error, median / 90th percentile | 6.1 / 16.5 cm | **4.4 / 13.2 cm** | 90th percentile smaller than alone |
| Average pull within 25% | 78 of 90 | **83 of 90** | 90%, and no fewer than alone |
| No cable, refused | 30 of 30 | 30 of 30 | 95% |

  Rig by rig: `stress/results_tether_share.csv`. **On DFKI it reads all 14 runs, but the pull is no closer to the load cell** (average error 9.9% against 10.0% alone, worst 39% against 38%), and the fits
  don't improve (below).

### Cutting out the taut stretches

```yaml
tether:
  cable: {length_m: from_positions}
  drop_above_n: 5                    # drop the samples where the cable pulls harder than this, 0.5 s either side (drop_margin_s)
  ...
min_segment_s: 3                     # optional: keep shorter pieces than the default 10 s
```
The rest is still corrected. Off unless you set it. A pull that's wrong by a share of itself does most harm where the pull is biggest (claim 8), and with no tension log this is how to find
those stretches. Whether it's worth it is below: a little on surge and yaw, at a cost on sway and heave.

### Tethered and free runs together: let the free runs decide

```
python strathe.py calibrate --ingest-spec my_spec.yaml --check-tethered ...
```
If some recordings were tethered and some free, the tethered ones can make the fit worse (on DFKI, they did). With `--check-tethered` the free training recordings are split into two halves; each half
is predicted by a fit made without it, once with the tethered recordings and once without. The tethered ones are used only if that's better on average over surge, sway, heave and yaw.
`tether_check.json` and the report say what was chosen and why. The held-out session takes no part. It takes about 5 times as long, needs at least two free recordings and one tethered one to train on, and
can't be finished from a checkpoint (`--finish`). Off unless you ask.

**Tested on three new simulated vehicles** (14, 60 and 140 kg; 6 tethered and 4 free recordings to train on, 4 free held out), each with its anchor where a lab would survey it and with it 1 m off
(test F; pass marks fixed first):

| Vehicle | Anchor | Chose | Skill on held-out free runs: with the tethered | free alone | lost by the choice |
|---|---|---|---|---|---|
| 14 kg | right | free | 0.862 | 0.932 | 0.000 |
| | 1 m off | free | 0.733 | 0.932 | 0.000 |
| 60 kg | right | free | 0.917 | 0.931 | 0.000 |
| | 1 m off | free | 0.874 | 0.931 | 0.000 |
| 140 kg | right | free | 0.871 | 0.894 | 0.000 |
| | 1 m off | free | 0.873 | 0.894 | 0.000 |

- **Passed:** the choice cost at most 0.01 in at least 5 of 6 (it cost nothing in all 6) and never more than 0.03.
- **Fewer free recordings (test I, pass marks fixed first):** three more vehicles (20, 80 and 200 kg) with only 2 free recordings of 60 s to train on, anchor right or 2 m off. Free alone still
  beat the tethered recordings in all six cases (by 0.008 to 0.188), the check chose free every time and lost nothing. So I is **inconclusive**: the check has still not been seen to take
  tethered recordings where they help, and could turn them down there. Its scores come from halves of the free runs, which are small. Details in TETHER_PROTOCOL.md.
- **Found on the way:** with the anchor 1 m off, all three first stopped at an unreadable recording; `unreadable: leave_out` came from that, and they were then run again (2 or 3 of 6 left out).
- **On DFKI** it chose the free runs (both halves: 0.64 and 0.59 free, 0.61 and 0.54 with the tethered), so it matches free runs alone, 0.79 on surge (test G, which isn't blind).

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
# start from calibration/templates/tether_template.yaml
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

**Yes, against ignoring the tether. On DFKI it's no better than leaving the taut stretches out.**

**DFKI's BlueROV2.** Every fit is judged on the same 4 free recordings, which none trained on (skill: 0 is "assume it doesn't move", 1 is perfect). Two
random starts each; they agreed to 0.01 except where a range is shown:

| Trained on | Surge | Sway | Heave | Yaw | Surge drag at 0.5 m/s |
|---|---|---|---|---|---|
| Tethered runs, tether ignored | 0.59 to 0.64 | 0.69 to 0.71 | 0.46 | 0.41 to 0.42 | 44 to 50 N |
| Tethered runs, logged tension | **0.74** | 0.70 | 0.53 | 0.52 | 31 N |
| Tethered runs, tension and the cable's tracked direction | 0.75 | 0.69 | 0.52 | 0.51 | 29 N |
| Tethered runs, cable model, no tension used | **0.74** | 0.70 | 0.54 | 0.52 | 30 N |
| Tethered runs, no tension used, taut stretches cut (`drop_above_n`) | 0.76 | 0.67 | 0.49 | 0.57 | 26 N |
| Tethered runs, tension, taut stretches cut, the rest corrected | 0.75 | 0.67 | 0.53 | 0.57 | 26 N |
| Tethered runs, taut stretches dropped by the tension log, nothing corrected | 0.75 | 0.67 | 0.54 | 0.56 | 26 N |
| Tethered (cut, no tension used) and free runs | 0.77 | 0.67 | 0.51 | 0.57 | 26 N |
| Taut stretches dropped, free runs added | 0.75 | 0.67 | 0.55 | 0.56 | 26 N |
| Free runs only | 0.79 | 0.67 | 0.53 | 0.55 | 27 N |

- **The pull was being learned as drag:** accounting for it takes the surge drag from 44 to 50 N down to about 30 N; free runs give 27 N, and cutting the taut stretches 26 N.
- **The cable model does as well as the load cell.**
- **If you have free runs, use them, and only them.** Adding the tethered runs made surge a little worse (0.77 against 0.79), which failed the test set for it.
- **If you log tension, dropping the taut stretches is enough** (`exclude_samples:`). It matched correcting them.
- **If you don't log tension, the cable model is what finds them.** That's where the tether block earns its place.
- **The shared give doesn't help here** (test H, no pass mark): taut stretches cut, surge 0.75, sway 0.67, heave 0.49, yaw 0.57 (0.76, 0.67, 0.49, 0.57 with each recording read alone);
  not cut, 0.74, 0.70, 0.54, 0.52, the same as alone.
- **`--check-tethered` keeps the free runs only:** 0.79, 0.67, 0.53, 0.55.
- **Cutting failed its test.** It had to beat 0.74 on surge (it did), come within 0.02 of free runs (it was 0.03 short), and cost no other axis more than 0.02 (sway lost 0.03 and
  heave 0.05; yaw gained 0.05). So it's an option, not the default. Quick per-axis models had predicted 0.80.
- **Roll and pitch can't be calibrated from these logs**, by any method: nobody touched either stick, and then a whole line of vehicles fits equally well (claim 9).
  Do a free-decay test ([FREE_DECAY_PROTOCOL.md](FREE_DECAY_PROTOCOL.md)).

**Three vehicles whose drag is known.** Simulated, on a 5 m cable, then calibrated from the tethered recordings and judged on free ones:

| Vehicle | Tether | Surge skill | Heave skill | Yaw skill | Surge drag error | Heave drag error |
|---|---|---|---|---|---|---|
| Box ROV, 11.5 kg | ignored | 0.65 | 0.85 | 0.68 | +70% | -7% |
| | logged tension | 0.95 | 0.95 | 0.93 | +2% | 0% |
| | known length and give | 0.97 | 0.96 | 0.97 | +3% | -3% |
| | `from_positions` | 0.95 | 0.95 | 0.96 | +5% | -5% |
| Torpedo AUV, 33 kg | ignored | 0.48 | 0.52 | 0.45 | +542% | -2% |
| | logged tension | 0.93 | 0.90 | 0.85 | +56% | +2% |
| | known length and give | 0.95 | 0.93 | 0.95 | +29% | -2% |
| | `from_positions` | 0.92 | 0.87 | 0.90 | +79% | -5% |
| Work ROV, 150 kg | ignored | 0.82 | 0.15 | 0.87 | +30% | +349% |
| | logged tension | 0.96 | 0.85 | 0.97 | 0% | -2% |
| | known length and give | 0.96 | 0.93 | 0.97 | -1% | +1% |
| | `from_positions` | 0.97 | 0.89 | 0.94 | +3% | +3% |

- **A slim vehicle's forward drag stays uncertain:** it's small beside a cable's pull, so even a perfect tension log leaves it tens of percent off. Take it from free runs.
- **This found a fault:** `from_positions` first took off a fixed 0.36 m of stretch, which fitted DFKI's rig only. On the work ROV it did worse than ignoring
  the tether (surge skill 0.77 against 0.82; now 0.97). It now reads the stretch from the thrust.
- The simulated cable is Strathe's own model, which flatters these numbers. Below is the same on someone else's cable.

**The same on MuJoCo's cable, with a lab's logging errors** (`stress/tether_rigs.py make` and `score`). Three new vehicles and cables, no tension used:

| Vehicle | Tether | Surge skill | Sway skill | Heave skill | Yaw skill | Surge drag error | Sway | Heave |
|---|---|---|---|---|---|---|---|---|
| 12 kg | ignored | 0.53 | 0.71 | 0.61 | 0.54 | +131% | -5% | +15% |
| | `from_positions` | 0.92 | 0.77 | 0.90 | 0.57 | +9% | +7% | +1% |
| | and taut stretches cut | 0.94 | 0.78 | 0.91 | 0.96 | +6% | +3% | +1% |
| 45 kg, two recordings left out | ignored | 0.55 | 0.68 | 0.83 | 0.80 | +77% | -15% | +1% |
| | `from_positions` | 0.94 | 0.83 | 0.92 | 0.89 | +9% | +9% | -1% |
| | and taut stretches cut | 0.96 | 0.83 | 0.93 | 0.98 | 0% | +1% | 0% |
| 180 kg | ignored | 0.66 | 0.72 | 0.48 | 0.85 | +63% | -3% | +19% |
| | `from_positions` | 0.92 | 0.81 | 0.86 | 0.93 | +17% | -1% | -1% |
| | and taut stretches cut | 0.94 | 0.82 | 0.89 | 0.90 | +9% | +5% | 0% |

- **Its pass marks** (surge better, and drag errors at least halved, on all three) were met on the 12 and 180 kg vehicles. **The 45 kg one failed as first run:** two of its nine tethered recordings
  couldn't be read, so it didn't calibrate at all. With those two taken out, as the error message says, it meets both.
- Cutting the taut stretches helped surge on all three here, and by less than correcting did.

## Trying to break it

300 random vehicles (3 kg to 2 t) on random cables (1 to 300 m), each claim of [TETHER_MATH.md](TETHER_MATH.md) checked on every one
(`stress/prove_tether.py`, `stress/results_tether.csv`): none blew up, none pushed, none passed its proved reach, and the solver was never more than 5 micrometres
off the exact answer. Energy rose once, by 2%, from the vehicle's own time-stepping.

**Don't trust the exact path after repeated hard snatches.** In 12 of the 300, halving the time step moved the final position by more than 5% of the cable. In the worst five, smaller steps
do close in on one answer, but in four of them a 1 mm nudge grows to 10 to 25 cm within a minute. The average pull moved by 8% at most. Compare averages
over many runs, not one path.

## What it doesn't cover

- **Real proof is one vehicle and one cable.** No public logs of another tethered vehicle with a known pull or anchor were found. Other vehicles
  were tested in simulation only.
- A cable that snags, touches the bottom or the vehicle, or is paid out and reeled in while you log.
- A current that changes along the cable, waves, and bending stiffness.
- **Simulator exports don't carry the tether**: it's in Strathe's own engines.
- Roll and pitch aren't helped: the pull explains almost none of the leftover roll and pitch torque on DFKI.
