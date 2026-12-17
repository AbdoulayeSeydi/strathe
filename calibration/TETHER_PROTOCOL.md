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
