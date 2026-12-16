# Strathe for labs: from your vehicle's logs to results

This page is the whole path for a lab: what to record, which file to start from, which commands to run, and what
comes back. Every command also has a form on the local web page (`python strathe.py web`), except where noted.
Known limits, with what to do about each, are in [LIMITS.md](LIMITS.md).

## 1. Install and check

```bash
pip install -r requirements.txt
python strathe.py check
```

`check` says what's missing, if anything. Python 3.12 or newer (the pinned numpy and scipy need it); macOS, Linux or Windows.

## 2. What to record

**The minimum: calibration from ordinary runs.**
- **Logs from two or more days, if you can.** Strathe checks itself on whole days it never saw during calibration.
  **One day works too**: it then holds out recordings within the day (or the last part of one long recording), and
  the report says that check is easier than a new day ([calibration/ONE_SESSION.md](calibration/ONE_SESSION.md)).
- **How the vehicle moved:** a DVL (gaps are fine), an EKF that fuses one, or **no DVL at all**: position fixes
  (USBL, LBL, GPS at the surface, motion capture) and depth. With no fixes either, depth and the gyro can infer surge
  and sway if the vehicle turns. Strathe says what it measured, what it inferred and what it held at your description's
  values ([calibration/SENSORS.md](calibration/SENSORS.md)).
- **Orientation**, and the **body rates** from the IMU.
- **What each thruster was told:** ESC PWM in µs, normalized commands (with your command-to-thrust table), or logged forces.
- **Varied driving:** manoeuvres on every axis you care about, at several speeds.
- **The tether slack, or described.** A taut tether gets learned as drag. If you can't keep it slack, log its tension, or the vehicle's position and where the cable is held, and add a `tether:` block (`calibration/TETHER.md`).

**Better:**
- **Battery voltage:** thrust drops as the battery sags (17% from 15.3 to 13.1 V on a T200). With your own command-to-thrust table, say the battery voltage it was measured at (`curve_voltage:`).
- **An independent position track** (USBL, motion capture), to check position accuracy.
- **A note per log:** conditions, current, tether, what was run.

**Optional extras, each with its own step:**

| You record | It calibrates | Protocol / format |
|---|---|---|
| Tilt-and-release tests in a tank, about 30–60 min | roll and pitch (free decay) | [FREE_DECAY_PROTOCOL.md](calibration/FREE_DECAY_PROTOCOL.md) |
| Your modems' message logs: send time, receive time or lost, range | the acoustic and/or optical link | [link_log_template.csv](calibration/templates/link_log_template.csv) |
| Logs in a steady current | calibration in that current | `calibrate --current-world-mps`, or `--estimate-current` if unknown |
| Nothing extra: the same logs | your sensors' white noise and DVL dropouts, for realistic simulation (biases need an independent reference) | `fit-noise` (command line only) |
| Nothing extra: the same logs, plus your **Stonefish** scenario | your own Stonefish vehicle model: its drag, added mass, buoyancy and CG, scored against the original on unseen recordings | `fit-stonefish` ([calibration/stonefish/README.md](calibration/stonefish/README.md)) |
| Nothing extra: your calibration, plus your **Stonefish** scenario | your calibration's values put into your Stonefish vehicle (minutes), scored the same way | `export-stonefish` ([calibration/stonefish/README.md](calibration/stonefish/README.md)) |
| Nothing extra: the same logs, plus **another simulator's** model (Gazebo, MuJoCo, HoloOcean, in-house) | the same, in your simulator: `fit-sim` and `export-sim`, one workflow for all | `fit-sim --sim ...` ([calibration/simulators/README.md](calibration/simulators/README.md)) |

**Stonefish or Gazebo not installed?** Strathe can run them in Docker, with nothing to compile:
`python strathe.py setup-sim stonefish --docker` (or `gazebo`) once, then the commands above use the image, with
the same results ([calibration/simulators/DOCKER.md](calibration/simulators/DOCKER.md)).

## 3. Pick a template

**Fins or a gimballed tail?** Read [calibration/FINS.md](calibration/FINS.md) first: your logs need fin angles and propeller rpm rather
than forces, and a DVL or position fixes. The templates are `ingest_fin_csv.yaml`, `ingest_fin_moos.yaml`, `ingest_fin_rosbag.yaml` and
`vehicle_spec_fin_template.yaml`. The web page's calibrate card makes you choose hover or fin, and refuses a choice your description
contradicts.

Copy the closest one from [calibration/templates/](calibration/templates/README.md) next to your logs and change the
column or topic names, units and frame. Each template's comments say what every line means.

| Your logs | Template |
|---|---|
| CSV with forces and torques | `ingest_csv_forces.yaml` |
| CSV with ESC PWM, BlueROV2 Heavy | `ingest_csv_pwm_bluerov2_heavy.yaml` |
| CSV with ESC PWM, any vehicle | `ingest_csv_pwm_custom_thrusters.yaml` |
| CSV with normalized commands (e.g. −1..1), any vehicle | `ingest_csv_normalized_thrusters.yaml` |
| ROS 1 / ROS 2 bags, ArduSub + MAVROS | `ingest_rosbag_mavros.yaml` |
| ROS 1 / ROS 2 bags, EKF or DVL + normalized commands | `ingest_rosbag_normalized_thrusters.yaml` |
| ArduSub DataFlash `.bin` / `.log` | `ingest_ardupilot_bin.yaml` |
| MAVLink `.tlog` from a ground station | `ingest_mavlink_tlog.yaml` |
| PX4 `.ulg` | `ingest_px4_ulog.yaml` |
| MOOS-IvP `.alog` | `ingest_moos_alog.yaml` |
| LCM logs, with your `.lcm` types | `ingest_lcm.yaml` (`pip install lcm`) |
| DDS recordings (`.mcap`), without ROS | `ingest_dds_mcap.yaml` |
| **No DVL**, CSV: thrust, gyro, attitude, depth, and USBL / LBL / motion-capture fixes | `ingest_csv_usbl.yaml` |
| **No DVL**, ArduSub `.bin`: its IMU, depth sensor and (if any) a USBL / UGPS fix | `ingest_ardusub_no_dvl.yaml` |
| ROS bags with the vehicle's own sensors: IMU, pressure, GPS, USBL, a DVL with gaps | `ingest_rosbag_sensors.yaml` |
| Free-decay tank tests on ArduSub | `ingest_free_decay_ardupilot.yaml` |

**A sensor that reports late** (a USBL fix after acoustic travel and processing, depth through a slow link): give
its latency as `delay_s:` in its `position:` or `depth:` block, 0 if it's on time. Left out, Strathe looks for a
delay and takes off one the readings clearly show, and the report says so. With two or more recordings it adds
up the evidence from all of them, so a USBL-like fix 0.3 s late or depth 0.1 s late is found; smaller, or with one
recording under 0.5 s, or fixes slower than about one a second, give it. Sensors logged by separate systems can
disagree from recording to recording; then nothing is taken off and the report says so: give `delay_s:` for those. A
gyro's or an orientation's latency is never looked for: give it as `body_velocity.angular_delay_s` or
`orientation.delay_s` if you know it ([calibration/SENSORS.md](calibration/SENSORS.md)).

**Other formats:**
- **PX4, MOOS-IvP, LCM and DDS** are read directly: how to name what to read, and what happens to a damaged log, is in
  [calibration/LOG_FORMATS.md](calibration/LOG_FORMATS.md).
- **ROS 2 bags from a PX4 vehicle:** [examples/marinarium/](calibration/examples/marinarium/README.md) reads KTH's
  Marinarium BlueROV2 (PX4, motion capture, no DVL or pressure sensor) directly, step by step, with what was checked.
- **RTI Connext recordings (SQLite):** export to CSV with RTI's Converter.
- **DUNE/IMC, vendor binaries:** export to CSV, one table per recording.
- **One CSV per sensor:** merge the files onto one time base first ([examples/dfki_tether/](calibration/examples/dfki_tether/README.md) does exactly that, step by step).

**Thrusters:**
- **BlueROV2 Heavy:** the preset.
- **Any other vehicle:** a `layout:` with each thruster's position, the direction it pushes, and whether it's reversed, always in forward-right-down axes.
- **Thrust curve:** give your own command-to-thrust table, or the T200 curve is used.

## 4. Describe your vehicle

The calibration fits your logs starting from a description of the vehicle: its mass, and a first guess and an
allowed range for its inertia, drag, added mass and buoyancy. **Without `--spec`, Strathe uses a BlueROV2 Heavy
(11.2 kg).** That's right only for a BlueROV2 Heavy. Any other vehicle needs its own description, or the fit is poor
and the simulation can blow up (a 33 kg AUV calibrated as a BlueROV2: no axis trustworthy, PROJECT_STATUS.md #70).

**Write it from a tape measure and a scale** (or from your Gazebo, URDF, MuJoCo or HoloOcean model): no template to
fill in. Ranges are sized from the hull; the logs decide the values
([calibration/DESCRIBE_VEHICLE.md](calibration/DESCRIBE_VEHICLE.md)):

```bash
python strathe.py describe-vehicle --mass 11.5 --length 0.457 --width 0.575 --height 0.254 --out my_vehicle_spec.yaml   # a frame
python strathe.py describe-vehicle --mass 33 --length 1.5 --diameter 0.254 --out my_vehicle_spec.yaml                   # a torpedo
python strathe.py describe-vehicle --from-model my_robot.urdf --sim urdf --out my_vehicle_spec.yaml                    # a model
```

**Off-diagonal added mass** (a fin, or a centre of gravity off the hull's axis, coupling one axis to another):
`describe-vehicle` fits surge-pitch and heave-pitch within a small range, or for a fin vehicle works out its fins'
entries and holds them. Any of the mass matrix's 15 off-diagonal entries can be added, fitted or held ([calibration/DESCRIBE_VEHICLE.md](calibration/DESCRIBE_VEHICLE.md#off-diagonal-added-mass)).

**Have a Stonefish model of your vehicle?** Strathe writes the description from it, with no template to fill in:

```bash
python strathe.py describe-stonefish --scenario my_world.scn --robot my_auv --reference-point -0.76 0 0 --mass 33 --out my_vehicle_spec.yaml
```

- **What it reads:** the model's mass distribution, added mass, drag coefficients, hull size and the centres of
  gravity and buoyancy.
- **What `--mass` does:** give the weighed mass; the model's can differ, and its rigid inertia is then scaled to it.
- **Limits:** sized from the hull (its length and diameter, displaced volume and mass distribution), not from the
  model's values, with the model's values as starting points. A model value outside them (Stonefish's geometric added
  mass can be several times strip theory) starts just inside, and the command says so.
- **Then check two things:** the thruster count, and anything you know better.
- **Calibrate it with `--restarts 4`.** Its limits are wide, so one starting point isn't reliable: on URI's ALPHA RISE,
  one start blew up on the unseen mission (mean skill −3.18) and four matched the hand-written description (+0.191
  against +0.183). It takes about 4× as long. With another seed, one and four starts both gave +0.123, and
  `describe-vehicle`'s description from the size alone +0.197: calibrate with both and keep the better
  ([stonefish/README.md](calibration/stonefish/README.md)).

Otherwise, copy [calibration/templates/vehicle_spec_template.yaml](calibration/templates/vehicle_spec_template.yaml) next
to your logs and fill it in. You need the vehicle's **mass** and its **size**; the template's comments give the formulas for
the rest:

| Value | First guess | Allowed range |
|---|---|---|
| mass | weigh it, in the configuration you logged | fixed |
| inertia (roll, pitch, yaw) | box: m(W²+H²)/12 etc.; cylinder: m·r²/2 (roll), m(3r²+L²)/12 (pitch, yaw); plus the water carried along | about 5× either way |
| added mass | box frame: 0.5–1.5 × mass; cylinder: 0.1 × mass in surge, ρπr²L sideways and vertically | 0 to about 4× |
| drag at speed | ½ρ·Cd·area facing the motion (Cd ≈ 1 broadside, ≈ 0.2 streamlined), or steady thrust ÷ speed² from your logs | about 5× either way |
| net buoyancy | 0 (positive floats) | about ±10% of the weight |
| hull lift, its moment, speed-dependent damping, fore-aft CG offset | **torpedo-shaped hulls only:** keep the template's `hull_lift:` section and `cg_cb_offset_x`; delete them for a box frame | as in the template |

- **From CAD or a pendulum test?** Use the value as the guess, and add it as `reference:`; the report then flags a
  fitted value far from it.
- **The report says a value is stuck at a limit?** Widen that limit once if the physics allows. If it hits the new
  limit too, the model is missing something for your vehicle ([LIMITS.md](LIMITS.md)); don't keep widening.
- **The same file goes to every command:** `calibrate --spec`, `arena --spec`, `train-fleet --spec`,
  `fleet --vehicle-spec`. On the web page, it's the "Vehicle description" field of each card.

`calibrate` warns before it starts when your logs' thrusters aren't a BlueROV2 Heavy's and no `--spec` was given.

## 5. Run it

```bash
# 1. calibrate: convert, check, fit, identifiability, compare with the real vehicle, report
python strathe.py calibrate --ingest-spec my_rov.yaml --spec my_vehicle_spec.yaml --name my_rov

# 2. (optional) roll and pitch from tank tests, then calibrate holding them
python strathe.py free-decay --ingest-spec my_tank_tests.yaml --out my_tank
python strathe.py calibrate --ingest-spec my_rov.yaml --spec my_vehicle_spec.yaml --name my_rov_fd --free-decay my_tank/free_decay.yaml

# 3. (optional) your communication link from message logs
python strathe.py fit-link --log messages.csv --out my_link

# 4. (optional) your own Stonefish model, calibrated from the same logs (calibration/stonefish/README.md);
#    export-stonefish puts your calibration's values into it in minutes; with Stonefish built with
#    calibration/stonefish/stonefish_added_mass.patch it carries the damping as it is (`check` says if yours has it)
python strathe.py fit-stonefish --scenario my_world.scn --robot my_rov --part Hull --ingest-spec my_rov.yaml --reference-point 0 0 0
python strathe.py export-stonefish --calibration calibration_output_my_rov --scenario my_world.scn --robot my_rov --part Hull --reference-point 0 0 0

#    no Stonefish or Gazebo installed? Run them in Docker: build the image once, then the commands use it
#    (calibration/simulators/DOCKER.md)
python strathe.py setup-sim stonefish --docker
#    any other simulator: the same two commands with --sim (calibration/simulators/README.md); e.g. your own:
python strathe.py fit-sim --sim external --simulator my_sim.yaml --ingest-spec my_rov.yaml --reference-point 0 0 0

# 5. use the calibration
python strathe.py arena --params calibration_output_my_rov/calibrated_parameters.yaml --spec my_vehicle_spec.yaml --thrusters my_rov.yaml --task station_keeping --compare-generic
python strathe.py train-fleet --params calibration_output_my_rov/calibrated_parameters.yaml --spec my_vehicle_spec.yaml --thrusters my_rov.yaml --out my_policy
python strathe.py fleet --params calibration_output_my_rov/calibrated_parameters.yaml --vehicle-spec my_vehicle_spec.yaml --thrusters my_rov.yaml --policies my_policy.zip --link-calibration my_link/link_calibration.yaml

# 6. (optional) you've bolted something on since: what changes, what your controller needs, and the loaded vehicle's files
#    (calibration/PAYLOAD.md; start from calibration/templates/payload_template.yaml)
python strathe.py payload --params calibration_output_my_rov/calibrated_parameters.yaml --spec my_vehicle_spec.yaml --payload my_payload.yaml --thrusters my_rov.yaml --out loaded
```

**After adding a payload,** read `loaded/payload_report.md` before you fly: anything to fix comes first. Then use the files in
`loaded/` in place of the originals in step 5. It's a prediction that hasn't been checked on a real vehicle, so log a session
with the payload and recalibrate if you can.

The BlueROV2 Heavy needs no `--spec` (it's the default) and can use `--thrusters bluerov2_heavy`. Train your own
fleet policy before running `fleet` on another vehicle: the shipped policies were trained on the BlueROV2.

**Timing:**
- **Calibration:** a few minutes on a small log set, about an hour on large ones.
- **Keep it awake:** the machine is kept awake, but closing a laptop lid still sleeps it, so keep it on mains power.
- **If it was interrupted:** run the same command again with `--finish` to keep the best result so far. With
  `--estimate-current` it finishes the step that was running, and the report says which.
- **To repeat a calibration exactly:** add `--seed N` with the seed it printed (also in its report).
- **A hard calibration:** add `--restarts 3` (or 4). The fit starts from that many points and keeps the one that fits
  your training recordings best; the first fit takes that many times as long. The report lists each start's result,
  so you can see whether the starting point mattered.
  - **Also from your description's own values:** add `--also-from-description`. Besides its random start, the fit starts
    from the values in your vehicle description, unperturbed, and keeps the lower training cost. On known truth that
    caught every fit that had stopped in a wrong minimum; it takes about twice as long.
  - **With `--estimate-current`,** only the first round restarts, and the start with the lowest round-1 cost isn't
    always the one that ends best. Add `--restart-whole-fit` to run the whole fit, every round, from each starting
    point and keep the lowest *final* training cost. It takes that many times as long; each start's result is kept
    in its `startN` folder, and the report lists their costs round by round.

## 6. What you get back

**`calibration_output_<name>/`**
- **`calibration_report.md`:**
  - a bottom line;
  - a verdict per motion axis (judged against "predict no motion");
  - values stuck at limits, and values the data can't separate;
  - **how the simulation compares with the real vehicle** on unseen recordings: position drift, orientation with the model turning on its own, the 1 s response, command-step timing, and plots;
  - next steps.
- **`calibrated_parameters.yaml`:** your vehicle's model. Every simulation command takes it with `--params`.
- **`validation/`:** the comparison's numbers (`validation.json`) and plots.

**From the optional steps:**
- **`free-decay`:** `free_decay.yaml` and a short report: the roll/pitch swing period, damping and righting.
- **`fit-link`:** `link_calibration.yaml`, a report and plots: delivery against range and latency for each link.
- **`fit-stonefish` / `fit-sim`:** your simulator model with the tuned values changed, and a report comparing it with the original on unseen recordings.
  - **Read the bottom line first.** It says when the calibrated model turns or tilts worse, blows up somewhere, or
    loses to standing still.
  - **When the fit made the attitude worse** by moving the centre of gravity, Strathe fitted again with it held and
    kept the better model. The other is next to it (`..._cg_tuned` or `..._cg_held`), and the report says why.
  - **Gazebo:** `calibrated_world/` runs the result as it is; its `RUN_ME.md` has the one-line command. It uses a
    shorter physics step when the fitted damping needs one.
  - **If it was interrupted:** run the same command again with `--finish`, as for `calibrate`. It finishes from the
    best point so far in minutes, and the report says it isn't converged.
- **`export-stonefish`:** your Stonefish vehicle file with your calibration's values in it, the same comparison, and what Stonefish can't carry.
- **`arena` / `fleet`:** a report each, with confidence intervals, comparing your calibrated model against generic physics.

## 7. When something isn't right

- **Every step stops with a plain message saying what to fix**, for example:
  - a column that isn't there;
  - forces that push against the motion (a reversed layout, a mirrored heading);
  - commands outside their range.
- **Read the report's "Be careful with" and next steps.** It says which axes not to trust and what data would fix them.
- **Many values stuck at their limits, or no axis trustworthy?** Check the vehicle description first (step 4): the
  report says so at the top of "Be careful with" when a BlueROV2's description was used for other thrusters.
- **"Unstable" at the top of a report** means the calibrated simulation blew up on some unseen recordings. Don't simulate with it.
- **"The first fit ... so Strathe tried N more starting points"** at the top of a report: the first fit stalled, or
  ended where the simulation is too sensitive to the values to fit (a barely damped vehicle makes a long replay
  chaotic). Strathe noticed, tried other starting points and kept the lowest training cost. Nothing to do; `--seed`
  still repeats it exactly.
- **"The fit failed" at the top of a report** means the calibrated model is no better than your description's starting
  values even on the recordings it trained on. Strathe has already tried up to 4 starting points by then. Check the
  description's ranges and the data checks, or run again with `--restarts 4`.
- **Only one recording day?** That works: recordings within it are held out, and the report says so
  ([calibration/ONE_SESSION.md](calibration/ONE_SESSION.md)).
- **What Strathe can't do yet:** [LIMITS.md](LIMITS.md) lists every known limit with what to do about it. Roll and pitch prediction and the thruster lag are the main open ones.

## 8. What to send us, if you'd like help

- **The report folder** (`calibration_output_<name>/`): no raw logs needed.
- **Your ingest spec and `ingest_report.json`,** for conversion problems.
- **Your vehicle description** (`my_vehicle_spec.yaml`).

## 9. Test multi-vehicle coordination under acoustic limits

Once you have a calibration, test how a fleet of your vehicles coordinates over your acoustic modems:

```bash
python strathe.py comms-study --params calibration_output_my_vehicle/calibrated_parameters.yaml \
    --vehicle-spec my_vehicle_spec.yaml --modem slow --fleet-size 4 --out my_fleet_comms
```

- **What happens:** 2–12 vehicles hold a formation behind a leader whose turns they can't predict. They know each
  other only through beacons on one shared acoustic channel.
- **What it changes:** one thing at a time: modem delay, bit rate, packet loss, loss bursts, fleet size, beacon
  rate, turn-taking (TDMA) against random access, and how a vehicle predicts a teammate.
- **What it reports:** where coordination holds and where it breaks, with 95% intervals.
- **Your own strategy:** `--controller my_module:MyController`.
- **Web page:** the "Test your fleet's coordination under acoustic limits" form.
- **Full guide:** [calibration/COMMS_STUDY.md](calibration/COMMS_STUDY.md).
