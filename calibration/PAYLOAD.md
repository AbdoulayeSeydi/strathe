# A payload on a calibrated vehicle

`strathe payload` works out what a fixed payload does to a vehicle you've calibrated, without recalibrating, and what your
position-hold controller needs to cope with it.

```bash
python strathe.py payload --params <calibration>/calibrated_parameters.yaml --payload my_payload.yaml \
    --thrusters my_thrusters.yaml --gains my_gains.yaml --out loaded/
```

It writes to `loaded/`:
- `payload_report.md`: before and after. **Read this first**; "Fix before you fly" is at the top when something is wrong.
- `gains.yaml`: the constant vertical force and the position and heading gains for the loaded vehicle.
- `calibrated_parameters.yaml`, `vehicle_spec.yaml` and (with `--thrusters`) `thrusters.yaml`: the loaded vehicle, for `arena`, `fleet` and the exports.

## The payload file

Copy `templates/payload_template.yaml`.

```yaml
water_density_kg_m3: 1000            # when an item gives volume_m3 or drag_area_m2
items:
  - name: side gripper
    mass_kg: 1.2                     # in air
    position_m: [0.20, 0.12, 0.10]   # forward, right, down, from the point your thruster layout is measured from
    volume_m3: 0.0005                # or buoyancy_n
    size_m: [0.30, 0.08, 0.08]       # for its inertia; or inertia_kg_m2
    drag_area_m2: [0.0064, 0.024, 0.024]
    added_mass_kg: [0.1, 0.5, 0.5]
    remove: false                    # true: take it OFF a vehicle calibrated with it
```
Measure the mass and position. Without `drag_area_m2` and `added_mass_kg` those are left out, and the report says so.

## What it predicts

Heel and trim at rest, thrust used to hold depth, top speed each way, time to get going, roll and pitch periods, and how far it
pitches when driven. On the reference BlueROV2 Heavy, the gripper above heels it 10 degrees, trims it 17 degrees nose-down and takes top
speed upwards from 1.09 to 0.90 m/s.

## The controller

The loop is `kp * error + ki * integral(error) - kd * velocity + hold` on x, y, z and heading. Give yours with `--gains` (`templates/gains_template.yaml`):

```yaml
gains:
  x: {kp: 100, ki: 2.5, kd: 65}      # N per m, N per m s, N per m/s
  y: {kp: 100, ki: 2.5, kd: 85}
  z: {kp: 135, ki: 3.5, kd: 105}
  yaw: {kp: 25, ki: 0.6, kd: 21}     # N m per rad, ...
```
- **Change the hold force first.** It carries the payload's weight. On both examples tried, a 1.2 kg gripper and a 6 kg skid, the old setup never
  settled in depth, and the new hold force alone fixed it with the old gains.
- **New gains are offered only if they're better** on the loaded vehicle, also with the payload's weight and drag 25% wrong either way, and with no
  more than 10% overshoot. Otherwise it keeps yours and says so.
- **For an autopilot's own gains** (ArduSub) the report gives a multiplier per axis that keeps the response you have now.

## Why the numbers can be trusted, and where they can't

**Proved for every payload** (`stress/prove_payload.py`, run in CI, with every quantity a free symbol): the loaded vehicle's equations are exactly the original
vehicle's plus the payload's, with each weight, buoyancy, drag and added mass at its own point. Mass matrix, Coriolis force, forces and righting
moment all agree identically; the Coriolis force does no work; drag at any point only takes energy out. `tests/test_payload.py` also checks all three
engines against a separate derivation at random states.

**Not proved, because mathematics can't:**
- That your calibration is right. Trim depends on the centre of gravity's height below the centre of buoyancy, which logs often don't pin down
  (LIMITS.md). Measure it with `strathe free-decay`.
- That the payload doesn't disturb the water around the hull and thrusters. It's treated as if it doesn't.
- Anything on a real vehicle: **nobody has recorded one with and without a payload for us to check.** Start with lower gains.

**Other simulators:** exports carry the payload's mass, buoyancy, inertia and fore-aft and vertical balance. They can't hold the heel or the drag's
moments, and the export says what it left out.
