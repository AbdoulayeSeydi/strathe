# Tether: the tests, and what counts as passing, fixed before running them

Written 16 Dec 2026 and committed before any of these runs. Results go in [TETHER.md](TETHER.md), passes and failures alike.

**What was already known.** The method that reads the cable from the thrust (`length_m: from_positions`) was worked out on DFKI's 14 tethered
runs and on cables simulated by Strathe's own model. Cutting out the taut stretches (`drop_above_n: 5`, 0.5 s either side, pieces of 3 s or more kept) was chosen with quick per-axis models on
DFKI's circle and serpentine runs; those models' scores on the 4 test runs were seen too. So test C confirms, it isn't blind. A and B are blind: their rigs hadn't been
run, except a few under seed 1 to check that the simulator behaves.

Nothing in `tether.read_cable` or the cable model may change between this commit and the results. If something has to, the results so far are reported
and new seeds are drawn.

## A. Unseen rigs (`stress/tether_rigs.py read`, 100 rigs, seed 2026)

A cable from another simulator, MuJoCo: rigid links that resist bending, its own water drag. Random vehicles (8 to 300 kg), cables (3 to 12 m) and holds (15 to 60 cm of give at
full thrust). Logs with thrust off by a scale (8% standard deviation), a position clock up to 0.15 s late, an anchor misplaced by 5 cm and an attachment point by
3 cm (per axis), 0.5 to 3 cm of position noise, a vehicle 0.5% off neutral, and a current of about 3 cm/s. Counted over the rigs whose cable ran out for 10 s or more:

1. Read rather than refused: at least 90%.
2. Average pull, in the log's own newtons: median within 10% of the truth, and within 25% for at least 80% of rigs.
3. Taut or slack (a tenth of full thrust) right: median at least 85% of the time.

Over the rigs whose cable never ran out: at least 90% refused.

## B. Calibration on cables that aren't Strathe's (`make`, `score`; 12, 45 and 180 kg)

Trained on tethered recordings, judged on free ones. Against ignoring the tether, with the taut stretches cut:

1. Surge skill higher on all three vehicles.
2. Average size of the surge, sway and heave drag errors at least halved on all three.

## C. DFKI's real vehicle, full calibration, tethered recordings only, no tension used

1. Surge skill with the taut stretches cut: above the 0.74 of correcting every stretch.
2. No more than 0.02 below free runs only (0.79).
3. No other axis worse by more than 0.02 than correcting every stretch.

## D. Everything together on DFKI: tethered (cut) and free recordings

Surge at least that of free runs only. If not, the advice is to use free runs alone.

## What happened to the first run of A and B

It was thrown out, and these are its numbers. Seed 2026: 73 of 100 rigs read, 26 simulator blow-ups, 1 refused; length off by 2 cm (median), average pull 0.51 of the "truth",
within 25% on 2 rigs, taut or slack right 42% of the time. B, two of three vehicles (the third blew up), the cut against ignoring the cable: surge skill 0.62 to 0.93 and
0.64 to 0.96, drag errors 111% to 57% and 148% to 88%. **A and B would both have failed.**

The fault was in the test rig. MuJoCo put its own water drag on the vehicle (24 to 52% on top of the intended drag at 0.4 m/s, on three rigs), and the rig counted it as cable
pull. So both the true pull and the true drag it scored against were wrong. The check that should have been there from the start, that with no cable the rest of Newton's second law is
zero, is now a test. The time step went from 4 to 2 ms to stop the blow-ups, and the cable now carries along its own added mass. Nothing in `read_cable`, the
cable model or the pass marks changed. **The second run uses new seeds: 2027 for A, 78 for B.** A rig that still blows up counts as not read.

## Added after C's results were in

C's result raised a question the protocol had missed: does correcting the slack part do anything, or is cutting enough? Two more fits on the tethered runs alone, taut stretches
dropped by the logged tension and **no** correction, keeping pieces of 3 s or more (as in C) and of 10 s or more (Strathe's default). No pass mark: they're a comparison, and they're reported whatever they say.

## Results

A passed (its "refuse the rest" mark had no rigs to try). B passed on two vehicles; the third stopped at two unreadable recordings, and passes with them left out, which is a change made after
seeing the failure. C failed marks 2 and 3. D failed. Numbers: [TETHER.md](TETHER.md); A's rigs one by one: `stress/results_tether_rigs.csv`. C's ingest spec is the
no-tension one in TETHER.md with `drop_above_n: 5` and `min_segment_s: 3`.

# Second protocol: one give for the rig, and whether the tethered recordings help

Written 17 Dec 2026 and committed before these runs. Two opt-in additions come from the failures above:

- **`anchor_stiffness_n_per_m: shared`.** The 45 kg vehicle's two unreadable recordings were ones where it only leaned on the cable: distance and thrust hardly changed, so one recording can't tell the cable's length from the
  rig's give. One rig has one give, so it's read from all of them (the median) and then used for each. It was worked out on test B's three vehicles and DFKI's 14 runs, where it reads all 27 and all 14, and refuses all 20
  recordings with no cable. So those prove nothing more: E is on new rigs.
- **`calibrate --check-tethered`.** Test D failed because DFKI's tethered recordings made the fit a little worse. With this, halves of the free training recordings are predicted with and without the tethered ones, which
  are used only if the average skill over surge, sway, heave and yaw is better. The held-out session takes no part.

## E. Shared give on unseen rigs (`stress/tether_rigs.py share`, 15 rigs, 8 recordings each, seed 3001)

Over tethered recordings whose cable ran out for 10 s or more:

1. Read: at least 97%, and no fewer than when each is read alone.
2. The 90th percentile of the length error: smaller than alone.
3. Average pull within 25%: at least 90%, and no fewer than alone.

With no cable: at least 95% refused.

## F. Choosing (`check_make`, `check_score`; new vehicles of 14, 60 and 140 kg, seed 79)

Six cases: each vehicle with its anchor surveyed as a lab would, and with it 1 m off, which should make the tethered recordings harmful. Judged on held-out free runs, average skill:

1. The choice costs at most 0.01 against the better option in at least 5 of the 6.
2. It never costs more than 0.03.

## G. DFKI, again

Not blind: these 4 test runs have been scored many times, so passing would show little and nothing will be tuned on them. With `--check-tethered` and the shared give: average skill at most 0.01 below free runs alone.

## H. DFKI's tethered runs alone, with the shared give (added before any run of E to H started)

Not blind either, and no pass mark: does the shared give recover any of what test C lacked? Two fits, taut stretches cut and not cut, against 0.76 and 0.74 surge skill with each recording read alone and 0.79 from free runs.

## Results of the second protocol (18 Dec 2026)

- **E passed:** read 90 of 90 (89 alone), 90th-percentile length error 13.2 cm (16.5 alone), pull within 25% on 83 of 90 (78 alone), 30 of 30 cable-free recordings refused. `stress/results_tether_share.csv`.
- **F passed, on a second run of half its cases.** The three right-anchor cases ran as planned. The three with the anchor 1 m off stopped at their first unreadable recording; `unreadable: leave_out` was
  added after seeing that (a change made after the failure, like B's), and those three were run again with it. Then all six chose the free runs and lost nothing. The tethered recordings hurt in all six,
  so the cases where they should help didn't arise: the check's choosing them was not tested.
- **G passed:** the check chose the free runs, so the fit is free runs alone (surge 0.79, average over the four axes 0.635).
- **H:** no gain. Cut 0.75 surge (0.76 alone), not cut 0.74 (0.74 alone). The shared give's pull is no closer to DFKI's load cell either (average error 9.9% against 10.0%).

Numbers: [TETHER.md](TETHER.md).

# Test I: does `--check-tethered` take the tethered recordings when they help?

Written 18 Dec 2026 and committed before any run. In F the tethered recordings hurt in all six cases, so the check was never asked to choose them. I gives it a case where they should help: a lab that flew
mostly on the cable.

**Setup** (`stress/tether_rigs.py scarce_make`, `scarce_score`; seed 97): three new vehicles of 20, 80 and 200 kg. Each has 6 tethered recordings of 120 s, only **2 free recordings of 60 s** to train on, and
4 free recordings of 120 s on another day, held out. Each vehicle is run twice: with the anchor where a lab would survey it ("good"), and with it 2 m off ("bad"). Fits as in F (`--max-nfev 30`, seed 63).
Both options are always fitted, so what the choice cost can be measured. Judged on the held-out free runs, average skill over surge, sway, heave and yaw.

A case "needs the tethered" if fitting with them beats free alone by more than 0.02 there.

1. **Taking them when they help:** in the cases that need the tethered, the check takes them in all but at most one. **If fewer than 2 cases need them, I is inconclusive**, not a pass.
2. **Not losing:** as F. The choice costs at most 0.01 against the better option in at least 5 of the 6, and never more than 0.03.

Nothing is tuned on these results; a failure is reported as one.

## Result of I (18 Dec 2026): inconclusive

| Vehicle | Anchor | Chose | Held-out skill: chosen | with the tethered | free alone | lost by the choice |
|---|---|---|---|---|---|---|
| 20 kg | good | free | 0.858 | 0.829 | 0.858 | 0.000 |
| | 2 m off | free | 0.858 | 0.701 | 0.858 | 0.000 |
| 80 kg | good | free | 0.882 | 0.825 | 0.882 | 0.000 |
| | 2 m off | free | 0.882 | 0.775 | 0.882 | 0.000 |
| 200 kg | good | free | 0.929 | 0.921 | 0.929 | 0.000 |
| | 2 m off | free | 0.929 | 0.741 | 0.929 | 0.000 |

- **Mark 1: inconclusive.** No case needed the tethered recordings: even with only 2 free recordings of 60 s, free alone beat fitting with the tethered ones in all six (by 0.008 to 0.188 on the held-out runs).
  So I didn't make the case it was written for, and the check still hasn't been seen to take tethered recordings when they help.
- **Mark 2: passed.** The choice cost nothing in all six.
- What the check saw (its two halves, free / with the tethered): 20 kg 0.82, 0.83 / 0.79, 0.81 (good) and 0.67, 0.66 (2 m off); 80 kg 0.85, 0.87 / 0.78, 0.81 and 0.72, 0.77;
  200 kg 0.90, 0.90 / 0.88, 0.92 and 0.69, 0.73. The one split vote (200 kg, good: one half better with the tethered) is also the case where the two were closest on held-out runs (0.008).
- With the anchor 2 m off, 3, 2 and 3 of the 6 tethered recordings were left out as unreadable (20, 80, 200 kg).
- Not tried, since it would be tuning after seeing the results: fewer or shorter free recordings still, or a cable model that matches the simulated cable exactly. A case where the tethered recordings help
  may need free recordings that miss a whole motion (e.g. no heave), which is a different test.
