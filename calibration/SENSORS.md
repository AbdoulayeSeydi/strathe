# Your vehicle's sensors

Strathe calibrates from what your vehicle actually measures. A DVL is one sensor among several, not a
requirement (PROJECT_STATUS.md #96). This page covers which sensors Strathe reads, which motion each one
lets it calibrate, and how to log them.

`strathe calibrate` uses whatever your logs have:
- **A DVL reading at every sample:** the original velocity fit, unchanged.
- **Anything else:** the sensor suite. No DVL, a DVL with gaps, depth, position fixes, GPS.

`--sensors` chooses explicitly.

## What each sensor tells calibration

| Sensor | What it measures | Axes it lets Strathe calibrate |
|---|---|---|
| Gyro (any IMU) | body rates p, q, r | roll, pitch, yaw. Always present: with no gyro logged, the rates are derived from the orientation |
| Orientation (AHRS, IMU filter, compass) | roll, pitch, heading | required: it turns body motion into the world |
| DVL, or motion-capture velocity | body velocity u, v, w | surge, sway, heave |
| Depth sensor (pressure) | depth | heave |
| USBL, LBL, motion capture | world position, with a vertical | surge, sway, heave |
| GPS (at the surface) | world position, horizontal only | surge, sway (while surfaced) |
| Accelerometer | specific force (acceleration plus gravity's reaction) | read and checked; used only with `--use-accelerometer` (experimental: #96 measures what it adds) |

No software can calibrate an axis that no sensor sees. With only a depth sensor and an IMU, Strathe has
nothing that shows how fast the vehicle moves forward or sideways. Ingestion says so ("no sensor sees surge,
sway motion"), and calibration keeps your vehicle description's values for those axes rather than inventing
them.

## How calibration uses them

Each recording is replayed in short windows: 10 s by default, `--prediction-horizon-s` to change.

**Where each window starts:**
- the gyro's rates;
- a body velocity: the DVL's reading where it has one. Otherwise it comes from a *state smoother*: a Kalman filter
  and smoother running Strathe's own physics with every sensor's readings, before and after that moment.

**What's compared:** each sensor's actual readings with what it would have read on the simulated motion:
- **Gyro:** the simulated body rates.
- **DVL:** the simulated body velocity, where it read.
- **Position fix:** the simulated velocity turned by the logged orientation and summed into a path. Where the
  window started isn't known to the fix's accuracy, so that start is removed exactly: each window's residuals are
  taken about their own mean.
- **Depth:** the same as a position fix's vertical.
- **Accelerometer (opt-in):** the simulated acceleration plus gravity's reaction, its own bias removed per window.

**Scaling.** Each sensor axis is scaled by what predicting no motion gets wrong on it, and by its number of
readings. So a 1 Hz GPS at the surface counts as much as a 50 Hz gyro, and neither swamps the other.

**Not fitted against itself.** The smoother only chooses where windows start. The fit is always scored against the
real readings, never against the smoother's estimate.

**Refitting with better starts.** After the fit, the smoother runs again with the fitted values and the fit is
repeated (`--anchor-rounds`, 2 by default). Better physics gives better starting velocities.

**Where each sensor sits.** The vehicle description's optional `sensors:` section
(`templates/vehicle_spec_template.yaml`) gives each sensor's mount, by its ingest name, in body FRD metres from the
torques' reference point.
- A DVL there reads v + ω×r.
- A USBL transponder's or GPS antenna's fix is of its own point.
- A pressure port reads its own depth.
- `track: water` marks a DVL that measures velocity through the water rather than over the seabed: calibration adds
  the water current back.

Calibration models all of these. Leaving a mount out means the sensor is at the reference point.

**Axes no sensor sees.** With depth but no DVL and no horizontal fixes, no sensor reads surge or sway. Their values
still move the turning rate and depth, so calibration infers them from those. Calibration says so in the log,
`metrics.json`, `calibrated_parameters.yaml` and the report ("Surge: inferred, not measured"), and the report doesn't
call those axes trusted, since nothing in the logs can check them.

Held-out skill with the velocity hidden (#96, R-3i, D-3i, K-3i):

| Vehicle | Inferred | Held | With velocity |
|---|---|---|---|
| Tank BlueROV2 | 0.340 | −0.047 | 0.394 |
| DFKI BlueROV2 | 0.364 | −0.018 | 0.401 |
| KTH BlueROV2 | 0.210 | −0.372 | 0.271 |

- **The vehicle has to turn.** Below 0.15 rad/s RMS of yaw rate, the turning rate barely shows surge and sway, so
  they're held at your description's values and the report says why. URI's ALPHA RISE turned at about 0.05 rad/s:
  inferring took its sway to −3.0 skill, and held it scored 0.04 against −0.44.
- **`--unseen hold`** keeps your description's values whatever the vehicle did. Use it if you trust them, for
  instance from a tow test.
- **An axis with nothing near it stays held.** With no depth sensor either, surge, sway and heave all keep your
  description's values ("Surge: not calibrated").

**The report.** It gains a section, "What your sensors could calibrate". It gives each sensor's own held-out skill
(1 = perfect, 0 = no better than assuming the vehicle didn't move), and judges each motion by the sensors that
measured it.

**Validation.** Position drift is measured against your vehicle's own position fixes (or depth): an independent
measurement, not its velocity.

**Your own simulator.** `fit-sim` and `export-sim` work from the sensors too: Stonefish, Gazebo, MuJoCo,
HoloOcean and external simulators.
- Your simulator runs free over each window, as with a DVL.
- It starts from the estimated velocity.
- It's scored against what each sensor read: its path, under the logged attitude, against the fixes and depth; its rates
  against the gyro; and its velocity against the DVL where the DVL read.
- Drift is measured against the position fixes.

Starting velocities come from a physics-free smoother, since your simulator may model any vehicle. Give a Strathe
calibration and they come from its physics instead, which was about 4x closer to the truth in our tests (2 against
8 cm/s from 1 Hz fixes):
- `--from-strathe CALIBRATION` also puts the calibration's values into your model, and `export-sim` always has one.
  A simulator that can't take Strathe's model (MuJoCo) refuses it.
- `--starts-from CALIBRATION` gives only the starts, for any simulator.

With either, or with `export-sim`, a delay the calibration took off a late position sensor's fixes is taken off
here too, so the simulator is fitted to the same fixes. fit-sim doesn't look for a delay itself: without a
calibration, give it as `delay_s:` in the ingest spec.

On real data, with the hidden truth (#96, FS-real-*), held-out mean skill over 10 s free runs:

| | fit-sim | `--starts-from` | Strathe's calibration, same sensors | the model before fitting |
|---|---|---|---|---|
| DFKI BlueROV2: depth, gyro, attitude | 0.084 | 0.084 | −0.107 | −1.53 |
| URI ALPHA RISE: GPS at the surface, depth, IMU | 0.126 | 0.126 | 0.101 | −0.36 |
| URI ALPHA RISE with its DVL (a control) | 0.123 | | 0.173 | −0.36 |

The physics-aided starts made no measurable difference on either. On URI with no DVL, surge stays at 0.82, as with
the DVL (0.81).

**Everything else works the same with sensors:**
- `--restarts`, the automatic retry of a failed fit, `--finish`;
- `--estimate-current`, `--drag prior`, `--free-decay`, `--exclude-axes`;
- the one-session split and the web page.

## Logging them: the ingest spec

Start from a template:
- `templates/ingest_ardusub_no_dvl.yaml`: an ArduSub vehicle with no DVL (`.bin` logs);
- `templates/ingest_rosbag_sensors.yaml`: a ROS vehicle's IMU, pressure, GPS, USBL and DVL;
- `templates/ingest_csv_usbl.yaml`: CSV logs with a USBL, LBL or motion-capture fix and a depth sensor.

```yaml
body_velocity:            # leave out u, v, w with no DVL; leave out p, q, r if no gyro is logged
  columns: {p: ..., q: ..., r: ...}
  # angular_delay_s: 0.02   the gyro's latency, if you know it (orientation: {delay_s: ...} for the attitude's)
  # with a DVL: u, v, w too, and linear_gaps: keep so its dropouts stay dropouts
  # linear_drop_when: [{column: <lock flag or variance>, above: 0.99}]   if it writes 0 when it loses the bottom
  # linear_scale: 1.0      its own scale, e.g. for the water's real speed of sound
depth:                    # a depth reading, or a pressure (Pa, hPa, kPa, mbar, bar, psi)
  pressure: {column: ..., unit: mbar, water: salt, surface: auto}
position:                 # one fix, or a list of them
  - {use: calibrate, source: usbl, x: ..., y: ..., z: ..., delay_s: 0.3}
  - {use: calibrate, source: gps, latlon: {lat: ..., lon: ...},
     drop_when: [{column: <fix status>, below: 0}]}
accelerometer: {x: ..., y: ..., z: ..., unit: m/s^2}
```

- **Placed where they happened, never interpolated.** A 1 Hz USBL fix on a 10 Hz recording fills one sample
  in ten; the other nine are empty. Interpolating would invent smooth readings and hide the noise
  calibration has to weigh. A sensor faster than the recording is averaged into each sample.
- **Doesn't shorten the recording.** GPS that only has a fix at the surface leaves the underwater part
  empty for GPS, but the recording keeps its full length.
- **`drop_when:`** drops readings by another column, e.g. GPS whose fix status is below 0, or below 0.5 m of
  depth.
- **`delay_s:`** is a sensor's latency (a USBL fix arrives after the vehicle was there; depth read through a slow
  link or filter). Given in the ingest spec's `position:` or `depth:` block, it's taken off the readings' times at
  ingest. Given as `delay_s:` on the sensor in the
  vehicle description's `sensors:`, calibration takes it off. Either way it's taken as said, 0 included (0: the
  fixes are on time). Give it in one place: both is refused.
- **Left out, calibration looks for a delay** in each position and depth sensor's readings. It shifts them
  earlier, 0 to 2 s, and asks the state smoother (the description's physics driven by the logged thrust) which
  shift explains them best.
  - **With two or more training recordings (#98),** each recording's minute with the most readings is scored (up to
    the 8 recordings with the most) and the evidence added up, first at 0.5 s steps, then at 0.1 s. A delay is
    **taken off before the fit** when it is at least 0.2 s for a position sensor or 0.1 s for depth, explains the
    readings at least 3.0 better in log-likelihood than no delay over all of them together, and is still found
    within 0.2 s when the recording that gains most is left out, so no single recording decides it.
  - **Each later anchor round scans it again with the fitted values,** from the readings' own times. The
    description's physics finds a delay short (fixes 0.3 s late read 0.2 s); the fitted values find it as it is.
  - **With one recording,** the scan from before #98: a shift of 0.5 s or more, at least 0.5 better per fix (0.3 per
    second of depth readings).
  - The report says how many recordings agreed, or why a delay wasn't taken off: under the floor, too little
    evidence, one recording deciding it, the recordings disagreeing, or fixes too slow. Reloading the calibration (validation, identifiability,
    `estimate-current`, fit-sim, export-sim, and finishing a fit from its checkpoint) takes off the same delay.
  - **Measured on a known truth, through calibrate (PROJECT_STATUS.md #98):** fixes 0.3 s late were found at 0.3 s
    and held-out skill went from 0.966 to 0.997 (0.996 with them on time); depth 0.2 s late from 0.988 to 0.996;
    fixes 1 s late were found at 1.0 s (0.8 s before #98), 0.906 to 0.997. On time, synthetic and the tank's and KTH's
    motion capture: nothing taken off. Fixes 0.1 and 0.2 s late, and 0.3 s late at one fix every 5 s, can't be told
    apart from on time; give those as `delay_s:`.
  - **When the recordings disagree, nothing is taken off.** Each recording is also scored at its own best delay; when
    that fits them better than the pooled delay by more than 2.0 in log-likelihood per recording, on average, one delay
    doesn't fit them all, and the report says so with each recording's own reading. DFKI's Bar30, logged separately
    from its motion capture and merged by time, reads 0.2-0.6 s late in some recordings and on time in most (3.86 per
    recording over its 8 longest; every consistent known truth 1.01 or less), so nothing is taken off it. Half the
    recordings 0.4 s late and half on time: nothing taken off. If your sensors are logged by separate systems, give
    `delay_s:`, 0 if you know they're on time.
  - **Fixes too slow to show a small delay:** when a position sensor's fixes come more than 1.5 s apart and nothing
    was taken off, the report says they're too slow and to give `delay_s:`. At one fix every 5 s, 0.3 s late isn't
    seen even over 600 s windows.

- **A gyro's or an orientation's latency** is given in the ingest spec as `body_velocity.angular_delay_s` (the gyro's
  p, q, r) or `orientation.delay_s`, in seconds. Ingest takes it off before resampling: the gyro read at t + delay by
  linear interpolation, the orientation by slerp, so a delay under one sample works too. 0 is taken as said and changes
  nothing. Calibration doesn't look for these (PROJECT_STATUS.md #98): with the description's physics the logs can't
  tell a late gyro from a late orientation, and a thruster that spins up 0.15 s late makes an on-time gyro look 0.1-0.2
  s late, which would have shifted real vehicles' on-time sensors (the tank's gyro 0.1 s, DFKI's orientation 0.5 s,
  URI's gyro 0.5 s). So ingest only says when the gyro and the orientation's own rate of turn match best with one of
  them shifted, and names the key to give.

  Measured
  through calibration before #98 (PROJECT_STATUS.md #96), position fixes:
  - **Fixes with no delay** (the tank's and DFKI's, made from motion capture, and DFKI's motion capture itself):
    0.0 s, no gain, nothing taken off.
  - **URI's real GPS:** at least 2 s, but 0.125 per fix over 26 fixes: said, not taken off. URI's DVL couldn't
    confirm a delay either way: a vehicle at the surface barely accelerates.
  - **Fixes late, on a known truth** (B-applied-*): 1 s late was found at 0.8 s and taken off, and held-out skill
    went from 0.876 to 0.982 (0.993 with the fixes on time). On other recordings, 1 s late: 0.915 to 0.975; 2 s
    late, found "at least 2.0 s": 0.875 to 0.995. Fixes on time: nothing taken off, skill unchanged. 0.3 s late is
    too little to tell (0.2 s, 0.035 per fix): nothing taken off, and it still costs 0.035 of skill.
  - **A delay given** (B-given-*): `delay_s: 1` on the same 1 s late fixes reached 0.9925. `delay_s: 0` was taken
    as said (0.876), and the report says the fixes still look 0.8 s late.
  - **The thresholds' history:** the first, 2 per fix, missed the 1 s case (1.21 per fix; B-latency-1 failed).
    0.5 was then chosen from these numbers and tested on recordings and noise it wasn't chosen on
    (B-latency-fresh-*): 0 s quiet (0.0 per fix), 1 s warned (0.8 s, 2.39 per fix), 2 s warned ("at least
    2.0 s", 7.23 per fix). Those rows ran when a delay was only said.
  Depth (B-depthlag-*; the bar, 0.3 per second, was chosen from the scan alone on the reference recordings and on
  real depth, then tested on fresh recordings):
  - **Real depth on time:** the tank's and DFKI's Bar30 0.0 s; URI's 1 Hz depth 0.5 s, but at 0.003 per second:
    nothing taken off.
  - **1 s late, nothing given:** found 1.0 s (2.26 per second) and taken off: held-out skill 0.9925, the same as
    on time (0.9926). Given `delay_s: 0`, it's taken as said: 0.948, and the report says the readings look late.
    Given `delay_s: 1`: 0.9925.
  - **Fresh recordings, depth the only vertical sensor:** 0, 0.5, 1 and 2 s late found at 0.0, 0.5, 1.0 and 2.0 s
    (0.53 to 0.90 per second when late) and taken off; on time, nothing taken off.
  - **Depth and the gyro only:** 1 s late found at 1.0 s and taken off; on time, nothing.
  - **1 Hz depth** (as URI logs it): 1 s late found at 0.8 s (0.67 per second) and taken off; on time, nothing.
  - **0.3 s late** read 0.2 to 0.3 s at 0.30 to 0.43 per second, under the 0.5 s it takes: not taken off.
- **Canonical columns** in the ingested CSVs:
  - `pos_<name>_n`, `_e`, `_d`: world NED, m;
  - `depth_<name>`: m, positive down;
  - `acc_x`, `_y`, `_z`: body FRD, m/s²;
  - `Bu`, `Bv`, `Bw`: NaN where the DVL had no reading.
- **What not to use as a sensor:** a filtered navigation solution (robot_localization's `/odometry/filtered`,
  ArduPilot's EKF velocity, MOOS `NAV_*`). It usually fuses the DVL and a model, so it isn't an independent
  measurement. `source: odometry` with `use: calibrate` is refused.

## What ingestion checks

Every check prints its numbers into `ingest_report.json`. A check that finds a problem stops ingestion with
what to fix; `skip_checks:` turns it into a warning for logs you know are right.

| Check | Catches |
|---|---|
| `gyro_vs_orientation` | deg/s declared as rad/s (slope 57), a flipped axis (slope −1), the gyro and the orientation on different clocks (their lag is named). Only judged where the two clearly follow each other |
| `accelerometer` | g declared as m/s² (reads 1 at rest), a frame or mount error (gravity not along the orientation's down; a ROS IMU reads +9.81 on z at rest, which is right) |
| `depth_vs_position` | a depth sign flipped against a position fix's vertical, or the wrong unit |
| `depth_vs_thrust` | with depth as the only vertical sensor: a flipped sign, from depth falling when the thrusters push down (correlation −0.4 or lower refuses, −0.2 to −0.4 warns). It needs 60 s and 0.5 m of depth change to judge |
| `dvl_vs_depth` | a DVL whose vertical speed, turned to the world, disagrees with the depth sensor's rate: outside 0.8–1.25 times it warns (never refuses), and validation's report says so too. Its mount's angles or its vertical reading are off, or the depth's unit is. On OOI's REMUS 600s the depth rate was 0.96–1.01 times the DVL's on five missions and 0.67 times on the 2024 one; the band was set from those six (#97) |
| depth rate | depth changing faster than 5 m/s: a wrong unit, or not a depth |
| position outliers | fixes the vehicle couldn't reach at `max_speed_mps` from the last good one are dropped. Over 20% dropped is refused (two systems mixed, or the wrong unit). The tolerance comes from the kind of fix (`noise_m:` to set it) |
| `heading_vs_position` | with no DVL: a mirrored or offset heading, from the fixes against the thrust |
| force direction | with no DVL: thrust pushing against the motion between fixes and depth readings |

Real data so far:
- **DFKI's and URI's gyros:** match their orientation with slope 1.00–1.04 and R² ≥ 0.99.
- **Depth against the thrust:** on the tank's 9 recordings, URI's 2 and DFKI's 5 long enough to judge, none was
  refused. With the sign flipped, all 9 tank recordings and all 5 DFKI ones were refused; on URI one was refused, and
  the other (correlation +0.26 as logged) got a warning.
- **URI's raw IMU:** reads 9.80–9.82 m/s² along gravity at rest.
- **URI's RTK GPS track:** matches the thrust direction within 13–22°.
- **DFKI's heading:** mirrored on purpose in a test, it is now refused by the gyro check. Before #96 it was
  only warned about.
- **KTH's Marinarium BlueROV2 (PX4):** its motion capture is in PX4's frames, gravity matching its accelerometer to
  0.6 m/s². Its velocity matches its positions to 1 cm/s by the messages' own stamps, not by the bag's receive times.
  Its gyro was too quiet on roll and pitch on one day to check against the attitude, and the report says so
  (`examples/marinarium/`).

## Noise

`ingest_report.json` gives each sensor's own rate and its white noise, measured on its own readings with
`fit-noise`'s robust second difference. A sensor smoothed by the logging system (a filtered depth, an RTK
solution) says so, since its noise can't be measured from the log. `strathe fit-noise` measures the position
and depth channels too. For a sensor the vehicle doesn't have (no DVL), it writes the `typical` preset's value
and says it wasn't measured: the simulators model a DVL and a depth sensor on every vehicle.

### A DVL away from the reference point

A DVL at `position_m` also reads the vehicle's turning: its own swing round the reference point, rate × distance.
By default the prediction adds that swing with the **simulated** rates, so the DVL helps fit roll, pitch and yaw too.
Where roll and pitch are predicted badly, which is usual on an ROV (LIMITS.md), their error then shows up as surge, sway
and heave error, and giving the right position can score worse than giving none.

`rates: logged` takes the swing off the readings with your gyro instead:

```yaml
sensors:
  dvl: {position_m: [-0.08, -0.13, 0.26], rates: logged}
```

The skill numbers then describe the reference point's motion, not the DVL's. `position_m` is only as good as the drawing
it came from.

### A DVL that smooths its own output

Some DVLs run a filter inside, so what they report follows the true velocity late: after a change, a first-order lag. That
isn't a fixed delay, and shifting the readings doesn't undo it. Give its time constant and the prediction goes through the
same lag before it's compared:

```yaml
sensors:
  dvl: {position_m: [0.25, 0.0, 0.10], lag_s: 0.5}
```

Windows then start from the smoothed velocity, not from the late reading. It can't be combined with `rates: logged`: the
swing goes through the lag too. Strathe doesn't look for a lag; it comes from the maker or a measurement.

### Position without the DVL: a small preview

`imu_localization.py` estimates position from the IMU, a depth sensor and the thruster commands, helped by the calibrated
model, using only the past. It learns its heading, biases and the current while a DVL and fixes are there. It's a preview,
used from Python only: its limits are at the top of the file. Set `model_min_depth_m` so the model isn't used at the surface,
where thrusters suck air; a model that runs away is restarted from the filter's own velocity.

### The noise the calibration assumes

Where a window has no DVL reading, its starting velocity comes from a state smoother that weighs each sensor by
its reading noise. Strathe takes that noise, in order, from:

1. `noise:` in your vehicle description's `sensors:` section: one reading's standard deviation (m, or m/s for a
   DVL);
2. what ingestion measured on your logs, when the readings weren't smoothed;
3. `grade:`, a datasheet preset from `calibration/sensor_grades.yaml`: `nucleus1000` (DVL, 0.5 cm/s), `bar30`
   (2 mm), `bar02` (0.16 mm), `rtk_f9p` (RTK GNSS, 0.01 m CEP), `gnss_f9p` (standalone, 1.5 m CEP), `ugps_g2`
   (Water Linked Underwater GPS G2, 0.2% of range: give `range_m:` too);
4. otherwise, a default for the sensor's kind.

```yaml
sensors:
  bar30: {grade: bar30, position_m: [-0.2, 0.0, 0.1]}
  usbl:  {grade: ugps_g2, range_m: 40}
  dvl:   {noise: 0.008}              # your own number wins
```

The report lists the noise used for each sensor and where it came from. A datasheet number is a best case,
which is why your logs' own measurement comes first. On a test vehicle with 5 cm fixes
(`tests/test_measurements.py`), assuming 8.5 mm made the physics-aided starts 6× worse (5.2 against 0.84 cm/s),
and assuming 1.27 m made the physics-free ones 2.6× worse (21 against 8 cm/s). Grades exist only for sensors whose
datasheet states a per-reading noise. The Water Linked A50 publishes only its long-term accuracy (±1.01%), which
is a scale error, not noise, so give its `noise:` yourself.

**Two sensors of the same kind, of different quality** (a USBL and a GPS, two pressure sensors) are each their own
channel, weighed by their own noise, so say each one's. With a 0.17 m USBL and a 1.27 m GPS both left at the
0.2 m default, the GPS was trusted 6× too much, and adding it lowered held-out skill from 0.993 to 0.960
(B-redundant-position, known truth). Give the GPS `grade: gnss_f9p` or its `noise:`.

## Fin-steered vehicles

A fin's force goes as speed squared, so surge can't be inferred from the turning it causes: inference is off for these vehicles, and with no
DVL or position fixes calibration is refused. Position fixes work, with more data than a DVL needs ([FINS.md](FINS.md)).
