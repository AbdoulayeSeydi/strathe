# Fin-steered vehicles

Strathe calibrates two kinds of vehicle, and every command and report says which one it's on.

| | Hover | Fin-steered |
|---|---|---|
| What steers it | Thrusters | Fins and a propeller (or a gimballed tail) |
| Examples | BlueROV2, ALPHA RISE | REMUS, Iver, LAUV, Hugin, Autosub, Tethys, Bluefin, Dorado |
| What the logs must have | Thruster commands or forces | Fin angles and propeller rpm |
| Vehicle description | `vehicle_spec_template.yaml` | `vehicle_spec_fin_template.yaml` |

A hull's shape doesn't decide this: ALPHA RISE is torpedo-shaped, and its thrusters steer it, so it's hover.

## Say what kind of vehicle it is

In the vehicle description:

```yaml
vehicle:
  name: my_auv
  steering: fin     # hover | fin | vectored | hybrid
```

- `hover`: thrusters steer it. This is the default.
- `fin`: fins and a propeller.
- `vectored`: a gimballed tail or thruster. Give `propeller:` with `gimbal: true`.
- `hybrid`: fins and steering thrusters.
- `glider`: refused. Calibration needs a propeller's thrust, and a glider moves by changing its buoyancy.

## Describe the fins

`describe-vehicle` writes it from a tape measure:

```bash
python strathe.py describe-vehicle --mass 30.5 --length 1.6 --diameter 0.19 --steering fin --fins cross --fin-x -0.7 --fin-radius 0.12 --fin-area 0.0133 --fin-span 0.086 --propeller-diameter 0.14 --kt0 0.45 --kt1 -0.4 --out my_auv.yaml
```

Fin lift's limits come from the fins' shape. The off-diagonal mass the fins and centre of gravity make is worked out and held,
because logs rarely separate it. By hand, the sections look like this:

```yaml
fins:
  layout: cross       # cross | x | y3 | rudder_only | custom
  x_m: -0.7           # from the torque reference point, forward positive
  radius_m: 0.15      # centre of pressure from the hull's axis
  area_m2: 0.012      # one fin
  span_m: 0.1         # one fin, root to tip
  limit_deg: 20       # the servos' end stops
  stall_deg: 20
  servo: {rate_limit_deg_s: 60}

propeller:
  diameter_m: 0.14
  kt0: 0.45           # thrust coefficient with no forward speed
  kt1: -0.4           # its change with advance ratio
  position_m: [-0.75, 0, 0]
```

For an unusual layout, use `layout: custom` and list each fin with `name`, `position_m` and `span_axis`.

Moving mass and a buoyancy engine (Tethys-class vehicles):

```yaml
moving_mass: {mass_kg: 6.0, axis: [1, 0, 0]}
buoyancy_engine: true
```

## Log the fin angles

In the ingest spec, in place of `wrench:`:

```yaml
fins:
  source: measured              # measured: what the fins did. commanded: what they were told
  unit: deg                     # deg | rad | percent (with full_scale_deg) | pwm_us (with pwm_us_per_deg)
  channels: {rudder: rudder_deg, elevator: elevator_deg}   # or one per fin, by its name in the description
  positive_turns: starboard     # which way a positive rudder turns the vehicle
  positive_pitches: nose_up     # which way a positive elevator pitches it
propeller: {column: prop_rpm, unit: rpm}
```

Other blocks: `gimbal: {y: ..., z: ..., unit: deg}`, `moving_mass: {column: ..., unit: mm}`, and
`buoyancy_engine: {column: ..., unit: litre}`.

Prefer measured angles if you have them. Commanded ones go through the servo's end stops, lag and top speed.

If your fin angles are a percent of a full scale you don't know, give your best guess and widen `fin_lift_slope_a` and `_b`'s lower limits:
the slope takes the scale. OOI's REMUS 600 logs are like this, and their fit wanted fins weaker than half the geometry's estimate.

If the autopilot also rolls the vehicle with its fins, log the `aileron` channel too, or each fin's own angle. Without it the roll
command is taken as zero, and calibration warns: the fit then can't see what holds the roll, and makes up for it elsewhere. OOI's
REMUS 600s log one, and their first real fits were run without it (#97).

Templates: `ingest_fin_csv.yaml`, `ingest_fin_moos.yaml`, `ingest_fin_rosbag.yaml`. PX4, LCM and DDS logs take the same `fins:` block in
their own templates (`LOG_FORMATS.md`).

## What ingestion checks

| Check | What it catches |
|---|---|
| `fin_direction` | A rudder or elevator whose sign is reversed: positive angles go with the opposite motion. It says which key to flip |
| A fin channel past 90° | The wrong `unit` |
| A thruster column named like a fin | A servo that would be read as thrust |

`skip_checks: [fin_direction]` skips the sign check, and the report still shows the numbers.

## What's refused, and what to do

| Message says | Do this |
|---|---|
| Logs have fin channels, description is hover | Say `steering: fin` and describe the fins, or leave the channels out of the ingest spec |
| Description is fin, logs have no fin channels | Add a `fins:` block to the ingest spec |
| Needs a speed source | Log a DVL or position fixes. A fin's force goes as speed squared, so speed can't be inferred from the turning it causes |
| A fin calibration, with nothing to say what its fins are | Give `--spec` to `export-sim`: otherwise the fins would be left out of the model |
| The model has no fin for one you described | Add it to the model, or let `convert-sim --spec` write them |
| A glider | `strathe fin-check` reads a glider's rudder; calibration doesn't apply |

## Check a rudder without calibrating

```bash
python strathe.py fin-check --data my_prepared_logs
```

It reads recordings from `strathe ingest` and says whether each fin's sign is right, how quickly the vehicle responds and how much
it turns per unit of fin angle. It's the only fin command for a glider, and a quick first step for any vehicle.

A Slocum glider's logs need no ingest: point `--data` at a folder of `dbd2asc` text files (`.asc`). It reads `m_fin`, `c_fin`,
`m_heading` and `m_depth`, works out the turn rate from the heading, and leaves out time at the surface.

## How far to trust a fit

The report has a Fins section. It says what the logs covered: the speeds, fin angles and turning. **Predictions outside that range
aren't supported.**

- **Log some real manoeuvres.** Straight survey lines don't pin down a fin's lift. On a simulated REMUS, a fit trained only on survey
  lines predicted more survey lines well, but its rudder lift was 39% off and its predictions of hard manoeuvres were poor. Under 20
  manoeuvres per group of fins, the report warns. A manoeuvre counts only when the vehicle answers it: its own turning or pitching has
  to swing the flow at its fins past ±1° (rate × the fins' lever arm ÷ speed), so an autopilot that keeps an unstable vehicle on a line,
  moving its fins all the time, doesn't count as manoeuvring. Fins that barely moved are held and listed in the same warning
  (`few_manoeuvres` in `metrics.json`). Deliberate turns and dives fix this.
- **A group of fins that barely moved keeps its geometry value**, and the report says so.
- **No DVL? Log longer.** Position fixes can stand in for a DVL, but speed is then estimated. On a simulated REMUS with clean fixes at
  1 Hz, 100 s of training left the pitching fins' lift 20% off; 10 minutes brought it to 2.4%.
- **Fin lift and inertia are found together.** If the description's turning inertia is 20% off, so is the lift, while predictions
  barely change. Treat the prediction as the result, not the fin value alone.
- **Each new deployment is flown at its own trim.** Re-ballasting moves the fin angles that hold a vehicle steady, so before a held-out
  recording is flown, the fit's fin biases are moved until the model, flying itself 10 s at a time on the logged fins, ends as often
  above the logged roll, pitch and heading as below. That trim comes from the deployment's other recordings only, so no recording is
  scored at a trim its own flights set; a recording with no other recording of its deployment (or under 10 such flights) keeps the
  fit's. The model accounts for speed, attitude and manoeuvres, so flying differently doesn't count as a trim change. The report says by
  how much, and shows the flight without it. Log at least two recordings on each deployment.
- **The heading trim comes from straight flights.** After that, the rudder trim alone is set again from the other recordings' flights
  whose heading changed under 3° in 10 s. On logs that turn one way most of the time, a trim that also zeroes the turning flights
  follows the turn and leaves the model flying a slow false turn on straight lines (OOI's 2019 REMUS: +10.5° in 30 s).
- **Each held-out recording is flown in the sideways flow it was in.** A vehicle flying straight moves with the water, so a steady
  sideways velocity over ground there (OOI's REMUS logs: -0.23 to +0.17 m/s) is a current across its path or a velocity sensor mounted
  slightly turned. Flown in still water, the model crabs off course. Each recording's flow is its own mean sideways velocity over ground
  on straight flight (turning under 0.5°/s, faster than 0.5 m/s), added to any current you gave. A survey line flies one heading, so a
  current can't be told from a turned sensor; the flow is fixed to the hull, which is the same thing on one heading.
- **Each 30 s flight uses nothing logged after its start.** Its sideways flow comes from the 10 s before it (the straight samples' mean
  sideways velocity over ground, or the recording's own flow when there are too few). After 10 s of straight flight it starts moving
  with the water sideways and not turning: at 1 Hz, the gyro's sample of a vehicle holding a line is mostly its wobble. On real
  REMUS logs the vehicle held its lines through rudder the model would otherwise follow. A flight starting in a turn starts from
  the logged state. Holding course is scored on the log as it is.
- **Depth is scored against your depth sensor** when your logs have one (a `depth_` column), even if the fit used the DVL alone, and
  the report warns when the DVL's vertical speed and the depth sensor's rate disagree (`dvl_vs_depth`, SENSORS.md).
- **Read "Flying on its own" first.** The fit's windows feed the logged pitch back in, which hides what the elevator does to depth.
  That section has the model fly itself for 30 s on the logged fin angles, on recordings it never saw.
  On straight lines, assuming the vehicle holds its course is hard to beat: an autopilot logged the fins that held the line, and any
  model flown open loop on them drifts a little. So the report also gives heading on the windows where the vehicle really turned
  (heading changed by more than 30°), where holding course is the wrong answer.

### How a fin fit works

A fin fit runs in two stages, and takes longer than a hover fit because of it.

1. **Short windows.** Each recording is replayed in 2 s windows, each starting from the real state. A hover fit replays whole recordings,
   but that's wrong for many fin vehicles: see below. `--prediction-horizon-s` changes the length.
   **`attitude_hold: linear` in your vehicle description** (opt-in) is worth it for logs at about 10 Hz. The windows replay your logged roll and pitch; by default each
   sample's attitude is held until the next, while the vehicle's turns smoothly. On Strathe's own fin model with clean logs that hold
   left fin lift 2-13% off, and the truth wasn't even the windows' best answer; interpolated, fin lift came out within 0.013% (median)
   and 61 of 65 recovery rows passed against 42, none passing before and failing after (triage, 28 Nov; `stress/run_hold.py`, bars
   committed before its fits). **At 1 Hz, leave it out if heading is what you need.** On OOI's real REMUS logs (1 Hz), the same fit
   made with each hold and flown on five held-out missions, `linear` was worse on 30 s heading on all five (by 0.05 to 0.70°, and it
   beat holding course on two missions instead of five), and better on pitch on all five (by 0.5 to 0.9°) and on depth on four
   (`stress/run_ohold.py`, bars and the rule for changing the default committed before its fits). So it isn't the default. That is
   one training mission and one seed; with your own logs, fit both ways and compare the report's flights.
2. **Flights.** The fit goes on from there with the model flying itself for 10 s at a time, on its own attitude, and scores its roll, pitch
   and heading against the log. Windows alone never show the fit what its own pitch does. Recordings shorter than 10 s can't do this,
   and the report says so.
   Only flights flown at speed (over 0.3 m/s for most of their 10 s) count: below it the fins have no authority, and fitting those flights
   fits the hull to what the fins can't explain. With fewer than 20 at speed the fit keeps the first stage's values and the report says so.
   This stage stops when it has converged, as the first does, or after `--max-nfev` steps (at most 100). A stable vehicle stops early; an
   unstable one uses most of them. Its time grows with the length of the logs: about 30 evaluations a step, each flying every 10 s of the
   recordings. On a 1.6 h real log that is about 25 minutes a step, so up to about 40 hours; a smaller `--max-nfev` trades accuracy for time.

### A vehicle that's unstable on its own

Many torpedo AUVs are unstable with their fins held still, and fly straight because an autopilot is always correcting them. Published
values for a REMUS double any small error every 0.7 s. The report warns when a fit finds this, and gives a 5 s flight next to the 30 s one.

**On logged fins, nothing can fly such a vehicle far.** Not even its true equations: fed the same 10 Hz fin log, they end up 68 and 146
degrees from where it really went after 30 s. So a large 30 s number on such a vehicle doesn't mean the fit is bad. Use the 5 s number, and
to see it fly for longer, put your autopilot on it in your simulator, as you would on the real vehicle.

## In your simulator

`fit-sim`, `export-sim`, `fit-stonefish`, `export-stonefish` and `convert-sim` all take `--spec` with the vehicle description. The fins go
through the simulator's own physics: Strathe sends each fin's logged angle, and the propeller, gimbal, moving mass and buoyancy engine are already
in the logged force.

| Simulator | What a fin is there | What `fit-sim` tunes |
|---|---|---|
| Gazebo | A link on a revolute joint `fin_<name>`, with a `LiftDrag` plugin | `fin_cla`, the lift slope |
| Stonefish | A `rudder` actuator `fin_<name>` | `fin_lift`, every rudder's `lift_coeff` |
| HoloOcean | The Fossen class's own fins, matched by where they stand | `CL_delta` |
| MuJoCo | A child body on a hinge `fin_<name>` with an ellipsoid geom | Each fin's Kutta lift |
| Your own | `fin_<name>` columns in the replay contract (`simulators/SIMULATOR_PROTOCOL.md`) | Your knobs |

`convert-sim --spec` writes the fins into a converted model. Strathe's Docker images need rebuilding to take fin angles:
`strathe setup-sim gazebo --docker`, or `stonefish`.

**Exporting a calibration.** `export-sim` writes each fin's own lift, so rudders and elevators can differ, and scales it if the model's fin
area differs from the description's. Each fin needs its own place in the model, named as above. What can't be carried is in the report:
the engine uses the full flow angle rather than the fitted inflow, so a centred fin damps more there, and fin zero offsets stay on your
joints or commands. A `fit-sim` from those values tunes one lift for all the fins. MuJoCo can't take an export; calibrate your MuJoCo model
with `fit-sim`.

**HoloOcean's fins are a cross.** Its class has four fins. Another layout is refused or goes fin by fin to the nearest, never two on one.

**In Docker,** `--stonefish-data /src/Tests/Data` is the image's own folder of meshes, which generated fins use.

A fit with fin lift in it first tries seven lifts from 0.3 to 2.4 times the model's, and starts from the best: a vehicle that turns hard goes
round in circles, which gives a local search a rough cost past the true lift.

**MuJoCo isn't a foil.** On a fin in steady flow, its fluid model's lift jumps by about 0.17 in lift coefficient at the smallest angle, then rises nearly linearly at about 2.6 per radian, so a centred fin can chatter. Stonefish's `Rudder` drops
lift to zero at stall and never uses `drag_coeff`.

## In experiments

`arena`, `fleet` and `train-fleet` run a calibrated fin vehicle on the stand-in physics. An action's six numbers ask for the same things:
surge is the propeller, and roll, pitch and yaw go to the fins through the same mixing the logs use. Sway and heave ask nothing of it: a
fin vehicle can't push sideways, so a policy has to turn. It also can't steer below the speed its fins need. The MuJoCo backend takes a
wrench, so it refuses a fin vehicle.

## How fins are modelled

A thruster's force can be logged. A fin's can't: it depends on how fast the water passes the fin and at what angle. So it's
worked out inside the physics at every step, from the state and the logged angle. A centred fin still pushes back when the
flow meets it at an angle, which is why fins add damping that grows with speed.
