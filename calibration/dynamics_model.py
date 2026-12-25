"""
Simplified 6-DOF underwater vehicle dynamics — a STAND-IN for HoloOcean.

Not the final simulator. Exists to build/test the calibration optimizer,
objective function, and train/held-out split logic against real trajectory
data before HoloOcean is available (needs a GPU/Linux machine we don't have
access to yet). Project history and rationale for this approach live in the
repo README, not here — code comments below explain WHY things are the way
they are, not the backstory.

## Coordinate frames
- Body-fixed frame: SNAME/Fossen convention — x forward (surge), y
  starboard (sway), z down (heave); roll about x, pitch about y, yaw
  about z.
- The reference dataset's own frame: ROS FLU body / ENU world (z up; every
  depth in it is negative), not FRD/NED (PROJECT_STATUS.md #62). It is used
  as-is, so the shipped reference calibration is the vehicle described in
  that frame: a half turn about x of the FRD description. The equations are
  unchanged by that turn except for two signs: the restoring force's net
  buoyancy and the surge-pitch added-mass coupling Xq_dot. So the reference
  calibration's net_buoyancy_z and Xq_dot have the opposite sign to the
  real vehicle's; simulations of it are a self-consistent mirror image. Lab
  logs are converted to FRD/NED at ingestion.

## Assumptions (all of them, one place)
- Constant timestep (fixed dt, no variable-rate integration)
- No Coriolis/centripetal coupling terms
- No ocean current
- Diagonal damping; added mass diagonal unless a vehicle lists couplings (MASS_COUPLINGS)
- Orientation (roll/pitch) is TEACHER-FORCED from real logged data, not
  self-integrated — see TEACHER_FORCED_ORIENTATION below. This is the
  single most important caveat in this file; read that section.
- Logged thruster forces/torques (Fx..Tz) are taken as ground truth input,
  not re-derived from PWM (see vehicle_spec.yaml's thruster_model section).

## Structural non-identifiability (found via diagnose_calibration.py)
Rotational inertia (Ixx/Iyy/Izz) and rotational added mass (Kp_dot/Mq_dot/
Nr_dot) were originally SEPARATE calibration targets. A Jacobian-based
identifiability analysis found Izz and Nr_dot correlated at EXACTLY -1.000
— not just "hard to separate," but mathematically impossible to separate
from velocity-only data, because they only ever appear as a SUM
(M_diag[yaw] = Izz + Nr_dot) everywhere in this model. Velocity data can
observe that sum; it can never determine how it splits. Confirmed
algebraically (not just inferred from correlation) that roll (Ixx+Kp_dot)
and pitch (Iyy+Mq_dot) have the identical structure. All three axes were
therefore COLLAPSED into single effective-inertia parameters (Ieff_roll,
Ieff_pitch, Ieff_yaw) — 6 fields became 3, removing the degeneracy at the
model level rather than trying to optimize around it. If Ixx/Iyy/Izz are
ever needed individually again (e.g. a future CAD-based measurement),
that value becomes a KNOWN CONSTANT in VehicleConstants, not a
calibration target — recalibrating Ieff_* would then back out the
implied added-mass term as Ieff - known_inertia.

## Physics reference
Standard rigid-body + hydrodynamic model, M*nu_dot + D(nu)*nu + g(eta) = tau,
per Fossen, T.I. (2011), "Handbook of Marine Craft Hydrodynamics and Motion
Control", Wiley — general form of the 6-DOF equations of motion and the
restoring-force vector g(eta) implemented below as a diagonal-only
simplification (no specific equation numbers cited here deliberately,
rather than risk citing ones I can't verify against the source text).

## Numerical stability
Forward Euler integration (v_next = v + sub_dt*v_dot), not RK4. Forward
Euler becomes unstable as the integration step grows relative to the
system's fastest time constant — CONFIRMED by direct reproduction, not
just theorized: at the empirically-determined real data rate of 10Hz
(dt=0.1s), the DEFAULT (uncalibrated, weakly-damped) parameter set
overflowed to NaN, while the SAME parameters integrated fine at 50Hz
(dt=0.02s). That's not a sign 10Hz is wrong — it's that using the data's
own sample interval AS the physics integration step conflates two
different things that don't have to be equal.

FIX: SimulationConfig.physics_dt (default 0.02s) sets the target INTERNAL
integration step, independent of dt (the external data sample interval).
dt is subdivided into ceil(dt/physics_dt) sub-steps internally, holding
the force/orientation input constant across them (zero-order hold — real
data isn't available any finer than dt anyway). At dt=0.02s (50Hz) this
is a no-op (1 sub-step, identical to the old behavior). At dt=0.1s (10Hz)
this now takes 5 sub-steps of ~0.02s each, matching the same internal
resolution already validated as stable — confirmed to fix the NaN found
above, not just theorized to.

This does not guarantee stability for every possible parameter combination
at every possible dt — if simulate_trajectory() still raises
FloatingPointError, check whether physics_dt itself needs to shrink further
before assuming the parameters are at fault.
TODO: replace with RK4 if stiffness becomes an issue even with sub-stepping.

## THE MOST IMPORTANT CAVEAT: teacher forcing
This model is driven by the REAL, LOGGED roll/pitch at every timestep
(TrajectoryInputs.roll_pitch_series) rather than integrating its own
orientation forward. Deliberate for this MVP — it isolates the calibration
problem (damping/added-mass/buoyancy fit) from compounding orientation-
integration error. BUT it means this model's RMSE is NOT directly
comparable to a true forward simulator (HoloOcean) that must integrate
orientation itself and can't "see" ground truth partway through a rollout.
Never present this model's accuracy as equivalent to a from-scratch
closed-loop simulator's — every result object carries
`used_teacher_forced_orientation` so downstream comparison code can check
this before treating two RMSE numbers as apples-to-apples.

## Interface stability
simulate_trajectory() is the swap point: objective.py and optimizer.py
depend only on this function's signature, not its internals. A future
HoloOcean-backed (or Isaac Sim, or MuJoCo) implementation matches the same
shape: (params, vehicle, sim_config, trajectory) -> SimulationResult.
"""
from __future__ import annotations

import math

from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np
from scipy.spatial.transform import Rotation

from fin_force import Actuators, actuator_wrench, prepare
from loaded_terms import loaded_wrench

NO_CONTROLS = ("this vehicle has fins or other actuators, but this replay wasn't given their logged controls: "
               "its forces can't be worked out without them")

# Order used ONLY internally for vector<->object conversion at the
# optimizer boundary (scipy.optimize needs a flat float array). Nothing
# outside CalibrationParameters.to_vector()/from_vector() should construct
# or index a raw vector by hand — that's exactly the fragile-string-key
# failure mode this dataclass exists to prevent.
_PARAM_ORDER = (
    "Ieff_roll", "Ieff_pitch", "Ieff_yaw",
    "Xu", "Yv", "Zw", "Kp", "Mq", "Nr",
    "Xuu", "Yvv", "Zww", "Kpp", "Mqq", "Nrr",
    "Xu_dot", "Yv_dot", "Zw_dot",
    "net_buoyancy_z", "cg_cb_offset_z",
    "Xq_dot", "Zq_dot",
    "thruster_time_constant_s",
    "cg_cb_offset_x", "Zuw", "Muw", "Muq",
    "Xv_dot", "Xw_dot", "Xp_dot", "Xr_dot", "Yw_dot", "Yp_dot", "Yq_dot", "Yr_dot",
    "Zp_dot", "Zr_dot", "Kq_dot", "Kr_dot", "Mr_dot",
    "fin_lift_slope_a", "fin_lift_slope_b", "fin_inflow_a", "fin_inflow_b", "fin_drag0",
    "fin_bias_roll", "fin_bias_pitch", "fin_bias_yaw", "fin_servo_T", "thrust_scale",
    "Yuu", "Zuu", "Kuu", "Muu", "Nuu",
)
HULL_ASYMMETRY = ("Yuu", "Zuu", "Kuu", "Muu", "Nuu")

# Every off-diagonal entry of the symmetric mass matrix, by name: (row, column, name) over u, v, w, p, q, r. M[i, j] and
# M[j, i] are one number, so Nv_dot is Yr_dot and Mw_dot is Zq_dot. Each is the matrix's own entry, the total of rigid
# body and added mass, not SNAME's sign. Zero for a vehicle that doesn't list it.
MASS_COUPLINGS = (
    (0, 1, "Xv_dot"), (0, 2, "Xw_dot"), (0, 3, "Xp_dot"), (0, 4, "Xq_dot"), (0, 5, "Xr_dot"),
    (1, 2, "Yw_dot"), (1, 3, "Yp_dot"), (1, 4, "Yq_dot"), (1, 5, "Yr_dot"),
    (2, 3, "Zp_dot"), (2, 4, "Zq_dot"), (2, 5, "Zr_dot"),
    (3, 4, "Kq_dot"), (3, 5, "Kr_dot"), (4, 5, "Mr_dot"),
)
# what a vehicle symmetric about its centre plane (x-z) can have: the others link the two halves, so they need
# `symmetry: none` in the vehicle description
XZ_SYMMETRIC_COUPLINGS = ("Xw_dot", "Xq_dot", "Zq_dot", "Yp_dot", "Yr_dot", "Kr_dot")

TEACHER_FORCED_ORIENTATION = True  # see module docstring — comparison code
                                    # elsewhere should check this flag
                                    # before comparing RMSE across backends


@dataclass
class CalibrationParameters:
    """
    The 20 unknowns the optimizer solves for, as named fields — not a raw
    vector. A typo like Xu_dot -> Xudot fails immediately at construction
    (dataclass raises TypeError for an unexpected/missing field) instead
    of silently corrupting a fit. Inertia lives here, not in
    VehicleConstants — no CAD is available, so it's genuinely unknown,
    not a known constant (see vehicle_spec.yaml).
    """
    Ieff_roll: float   # = Ixx + Kp_dot, COLLAPSED — see module docstring,
    Ieff_pitch: float  # = Iyy + Mq_dot,   "Structural non-identifiability"
    Ieff_yaw: float    # = Izz + Nr_dot, section. These three were previously
                       # six separate fields (Ixx/Iyy/Izz + Kp_dot/Mq_dot/
                       # Nr_dot); diagnose_calibration.py's Jacobian analysis
                       # proved Izz/Nr_dot correlate at exactly -1.000 —
                       # velocity-only data can observe their SUM, never the
                       # individual values, so keeping them separate wasn't
                       # just hard to fit, it was mathematically impossible
                       # to fit uniquely. Roll/pitch have the identical
                       # algebraic structure (confirmed by inspection, not
                       # inferred from correlation) and were collapsed too.
    Xu: float
    Yv: float
    Zw: float
    Kp: float
    Mq: float
    Nr: float
    Xuu: float
    Yvv: float
    Zww: float
    Kpp: float
    Mqq: float
    Nrr: float
    Xu_dot: float
    Yv_dot: float
    Zw_dot: float
    net_buoyancy_z: float
    cg_cb_offset_z: float

    # Off-diagonal added-mass coupling — surge-pitch and heave-pitch,
    # the physically best-motivated cross-terms for a BlueROV2's real
    # vertical (top-bottom) asymmetry (open frame, buoyancy above
    # thrusters — the SAME asymmetry cg_cb_offset_z already models for
    # the restoring force). Defaults to 0.0 — both for a sensible "no
    # coupling" starting point, AND so existing saved
    # calibrated_parameters.yaml files (from before this was added)
    # still load correctly via CalibrationParameters(**old_dict), with
    # these two fields implicitly zero (reduces exactly to the prior
    # model — see _mass_matrix()'s regression test).
    Xq_dot: float = 0.0
    Zq_dot: float = 0.0

    # Thruster spin-up (PROJECT_STATUS.md #66): the wrench the thrusters actually apply follows the commanded one
    # with this first-order time constant, in seconds (see apply_thruster_lag). 0.0 = no lag, the model before
    # #66: older calibrated_parameters.yaml files load with it, and a vehicle_spec.yaml without it holds it at 0.
    thruster_time_constant_s: float = 0.0

    # Torpedo-shaped hulls (PROJECT_STATUS.md #71). A slender hull moving forward at u makes lift and a lift moment
    # proportional to u*w (and u*v), and its rotational damping grows with u. The destabilizing Munk moment is
    # already in the model (the added-mass Coriolis term, (Zw_dot - Xu_dot)*u*w); these are what balance it on a
    # real hull. Axisymmetric hull: one set of coefficients for both planes (Prestero 2001, REMUS):
    #   heave/pitch:  Z += Zuw*u*w,   M += Muw*u*w + Muq*u*q
    #   sway/yaw:     Y += Zuw*u*v,   N += -Muw*u*v + Muq*u*r
    # cg_cb_offset_x: centre of gravity ahead of the centre of buoyancy, m (positive pitches the nose down).
    # All default to 0.0: the model before #71, for older calibrated_parameters.yaml files and for vehicle specs
    # that don't list them (held at 0, like the thruster lag).
    cg_cb_offset_x: float = 0.0
    Zuw: float = 0.0
    Muw: float = 0.0
    Muq: float = 0.0

    # The rest of the mass matrix's off-diagonal entries (MASS_COUPLINGS, #97). All 0.0: the model before they existed.
    Xv_dot: float = 0.0
    Xw_dot: float = 0.0
    Xp_dot: float = 0.0
    Xr_dot: float = 0.0
    Yw_dot: float = 0.0
    Yp_dot: float = 0.0
    Yq_dot: float = 0.0
    Yr_dot: float = 0.0
    Zp_dot: float = 0.0
    Zr_dot: float = 0.0
    Kq_dot: float = 0.0
    Kr_dot: float = 0.0
    Mr_dot: float = 0.0

    # Fins and a propeller (fin_force.py, #97). Only used by a vehicle with actuators (VehicleConstants.actuators).
    fin_lift_slope_a: float = 0.0  # lift per radian, fins in group 0 (the effective fin-and-hull product)
    fin_lift_slope_b: float = 0.0  # group 1
    fin_inflow_a: float = 0.0      # how much of the local flow angle the fin sees, group 0
    fin_inflow_b: float = 0.0
    fin_drag0: float = 0.0         # a fin's drag at zero lift
    fin_bias_roll: float = 0.0     # zero offsets: what the fins are really at when the log says centred, rad
    fin_bias_pitch: float = 0.0
    fin_bias_yaw: float = 0.0
    fin_servo_T: float = 0.0       # the fins' first-order lag, s; commanded angles only
    thrust_scale: float = 1.0      # the propeller curve's true scale

    # A hull that isn't symmetric (a camera or a sensor on one side): the steady side force, lift and moments it feels just
    # from moving forward, HULL_ASYMMETRY x u|u| with u through the water. The vehicle holds them off with constant
    # thrust. All 0.0: the model before they existed.
    Yuu: float = 0.0
    Zuu: float = 0.0
    Kuu: float = 0.0
    Muu: float = 0.0
    Nuu: float = 0.0

    def validate(self) -> None:
        """Cheap sanity checks — called once per construction, not per
        integration step, so this doesn't cost anything in the hot loop."""
        for name in ("Ieff_roll", "Ieff_pitch", "Ieff_yaw"):
            v = getattr(self, name)
            if v <= 0:
                raise ValueError(f"{name} must be positive, got {v}")
        if self.thruster_time_constant_s < 0:
            raise ValueError(f"thruster_time_constant_s must be >= 0, got {self.thruster_time_constant_s}")
        for name in _PARAM_ORDER:
            v = getattr(self, name)
            if not np.isfinite(v):
                raise ValueError(f"{name} is not finite: {v}")

    def to_vector(self) -> np.ndarray:
        """Flattens to the order scipy.optimize.least_squares expects."""
        return np.array([getattr(self, name) for name in _PARAM_ORDER], dtype=float)

    @classmethod
    def from_vector(cls, vec: np.ndarray) -> "CalibrationParameters":
        """Inverse of to_vector(). Raises immediately on a length mismatch
        rather than silently misassigning values to the wrong field."""
        if len(vec) != len(_PARAM_ORDER):
            raise ValueError(
                f"Expected {len(_PARAM_ORDER)} values {_PARAM_ORDER}, got {len(vec)}"
            )
        params = cls(**dict(zip(_PARAM_ORDER, vec)))
        params.validate()
        return params

    @property
    def param_names(self) -> tuple:
        """Read-only view of the vector ordering, for code building bounds arrays."""
        return _PARAM_ORDER


ATTITUDE_HOLDS = ("sample", "linear")   # VehicleConstants.attitude_hold


@dataclass
class VehicleConstants:
    """Truly known/measured quantities — NOT touched by calibration.
    Mass, and what steers a fin-steered vehicle; inertia lives in
    CalibrationParameters instead, since no CAD is available and it's a
    genuine unknown."""
    mass_kg: float
    actuators: Optional[Actuators] = None  # fin_force.py; None: the logged forces are everything that drives it
    restoring: str = "simplified"   # simplified | exact: the righting moment's weight (righting_weight, #100 Part 5)
    thruster_dynamics: Optional[object] = None   # actuator_dynamics.ThrusterDynamics (#100 Part 4), or None
    # How the teacher-forced replay uses the logged roll and pitch between two samples (ATTITUDE_HOLDS). "sample", the
    # default and every Strathe model before it: each sample's attitude is held until the next. "linear": interpolated
    # across the step, as a vehicle's attitude changes. The truth's own flight isn't the sample hold's minimum on a fin
    # vehicle (triage 28 Nov: Strathe's own model, clean logs, 1.46e-4 at the truth vs 9.0e-5 at a fit 4% off its fin
    # lift; linear 4.8e-8 at the truth).
    attitude_hold: str = "sample"
    loaded: Optional[object] = None   # loaded_terms.LoadedTerms: what a payload adds (`strathe payload`); None: no payload

    def validate(self) -> None:
        if self.mass_kg <= 0:
            raise ValueError(f"mass_kg must be positive, got {self.mass_kg}")
        if self.restoring not in ("simplified", "exact"):
            raise ValueError(f"restoring must be simplified or exact, got {self.restoring!r}")
        if self.attitude_hold not in ATTITUDE_HOLDS:
            raise ValueError(f"attitude_hold must be one of {', '.join(ATTITUDE_HOLDS)}, got {self.attitude_hold!r}")


def righting_weight(mass_kg: float, net_buoyancy_z: float, restoring: str = "simplified", g: float = 9.81) -> float:
    """The force the CG-CB offset turns into a righting moment (#100 Part 5). The model's equations are about the
    centre of gravity (its mass matrix has no m * r_G coupling), so buoyancy B = W + net_buoyancy_z acts at the centre
    of buoyancy, offset -(cg_cb_offset) from it: the exact moment is B (offset x down). "simplified" (the default,
    every Strathe model before #100) uses the weight W, exact only when neutrally buoyant. A fitted offset absorbs the
    difference (it ends at offset x W / B, with the same predictions); a measured one doesn't."""
    W = mass_kg * g
    return W + net_buoyancy_z if restoring == "exact" else W


def cb_offset_for_buoyancy(params, mass_kg: float, restoring: str = "simplified") -> Tuple[float, float, float]:
    """(CG-CB x, z, scale): where the centre of buoyancy goes in a simulator that applies the calibrated buoyancy B there
    (Gazebo, Stonefish), so its righting moment is the calibration's. An exact calibration's offset as it is (scale 1);
    a simplified one's times W / B, since it was fitted against the weight. Only for a model that carries the net
    buoyancy: otherwise the force at its CB isn't B."""
    scale = (righting_weight(mass_kg, params.net_buoyancy_z, restoring)
             / righting_weight(mass_kg, params.net_buoyancy_z, "exact"))
    return params.cg_cb_offset_x * scale, params.cg_cb_offset_z * scale, scale


@dataclass
class SimulationConfig:
    dt: float                    # the DATA's sample interval (e.g. 0.1s at 10Hz)
    physics_dt: float = 0.005    # target INTERNAL integration step. dt is
                                  # subdivided into ceil(dt/physics_dt) sub-steps,
                                  # each holding the force/orientation input constant
                                  # (zero-order hold, since real data isn't available
                                  # any finer than dt anyway). This decouples "how
                                  # coarsely the data was sampled" from "how fine the
                                  # physics integration needs to be for stability" —
                                  # see the "Numerical stability" module docstring
                                  # section for the original (pre-Coriolis) finding
                                  # this was built for.
                                  #
                                  # TIGHTENED from 0.02 to 0.005 after adding Coriolis
                                  # terms: confirmed via direct reproduction that
                                  # 0.02 crashes (NaN) at DEFAULT (weakly-damped)
                                  # parameters once real-scale forces push velocity
                                  # large enough for the Coriolis terms (quadratic in
                                  # velocity) to overflow — reproduced cleanly at
                                  # force magnitude ~100+, confirmed 0.005 resolves it
                                  # up to force magnitude 200 with consistent,
                                  # converged max|nu| values (a genuine resolution
                                  # fix, not a different physics answer).
                                  #
                                  # HONEST TRADEOFF: this changes the OLD "50Hz is a
                                  # no-op (1 sub-step)" regression guarantee from the
                                  # original sub-stepping fix — at 50Hz (dt=0.02) this
                                  # new default now takes 4 sub-steps, not 1. Findings
                                  # #1-11 in PROJECT_STATUS.md were computed with the
                                  # OLD default (physics_dt=0.02, 1 substep at 50Hz) —
                                  # pass physics_dt=0.02 explicitly to exactly
                                  # reproduce those specific historical numbers.
                                  # Going forward, both 10Hz and 50Hz get more
                                  # numerically robust integration by default.
    seed: Optional[int] = None  # Reserved for future sensor-noise / current
                                 # disturbance injection. Unused today —
                                 # the hook exists so adding noise later
                                 # doesn't require touching every call site.
    debug: bool = False

    def validate(self) -> None:
        if self.dt <= 0:
            raise ValueError(f"dt must be positive, got {self.dt}")
        if not (0.001 <= self.dt <= 1.0):
            # Widened from the old 0.001-0.1s range now that sub-stepping
            # handles integration stability internally — this range is now
            # about "is this a plausible data sample interval at all" (1Hz
            # to 1000Hz), not "is Forward Euler stable at this exact step."
            raise ValueError(
                f"dt={self.dt}s is outside the plausible range for real "
                f"telemetry sample intervals (0.001s-1.0s, i.e. 1Hz-1000Hz)."
            )
        if self.physics_dt <= 0 or self.physics_dt > self.dt:
            raise ValueError(
                f"physics_dt must be positive and <= dt, got physics_dt="
                f"{self.physics_dt} vs dt={self.dt}"
            )

    @property
    def n_substeps(self) -> int:
        return max(1, int(np.ceil(self.dt / self.physics_dt)))

    @property
    def sub_dt(self) -> float:
        return self.dt / self.n_substeps


@dataclass
class TrajectoryInputs:
    """One run's worth of driving data for the simulator."""
    nu0: np.ndarray                 # shape (6,) initial [u,v,w,p,q,r]
    forces_torques: np.ndarray      # shape (N,6) logged Fx,Fy,Fz,Tx,Ty,Tz
    roll_pitch_series: np.ndarray   # shape (N,2) REAL LOGGED roll,pitch
                                     # (radians) — see TEACHER_FORCED_ORIENTATION
    current_body_series: Optional[np.ndarray] = None  # (N,3) water current in body
                                     # axes per sample (m/s); None = still water
    control_series: Optional[np.ndarray] = None  # (N,Actuators.width) fin angles and the like, per sample

    def validate(self) -> None:
        n = self.forces_torques.shape[0]
        if self.forces_torques.shape != (n, 6):
            raise ValueError(f"forces_torques must be (N,6), got {self.forces_torques.shape}")
        if self.roll_pitch_series.shape != (n, 2):
            raise ValueError(f"roll_pitch_series must be (N,2), got {self.roll_pitch_series.shape}")
        if self.nu0.shape != (6,):
            raise ValueError(f"nu0 must be shape (6,), got {self.nu0.shape}")
        if self.current_body_series is not None and (
                self.current_body_series.shape != (n, 3) or not np.all(np.isfinite(self.current_body_series))):
            raise ValueError(f"current_body_series must be finite (N,3), got {self.current_body_series.shape}")
        if self.control_series is not None and (
                self.control_series.shape[0] != n or not np.all(np.isfinite(self.control_series))):
            raise ValueError(f"control_series must be finite with one row per sample, got {self.control_series.shape}")
        for name, arr in [("forces_torques", self.forces_torques),
                           ("roll_pitch_series", self.roll_pitch_series),
                           ("nu0", self.nu0)]:
            if not np.all(np.isfinite(arr)):
                raise ValueError(f"{name} contains NaN or inf")


@dataclass
class SimulationResult:
    nu: np.ndarray                          # shape (N,6) simulated velocity trajectory
    used_teacher_forced_orientation: bool    # always True for this backend
    debug_info: Optional[dict] = None        # populated only if SimulationConfig.debug=True
                                              # -> {"damping_force", "restoring_force", "acceleration"},
                                              # each shape (N,6), for inspecting the fit term-by-term


# ---------------------------------------------------------------------------
# Thruster lag (PROJECT_STATUS.md #66)
# ---------------------------------------------------------------------------
# The thrusters reach a new command over a fraction of a second (propeller spin-up), modelled as a first-order lag
# on the whole body wrench (identical thrusters, and the wrench is linear in their thrusts):
#     d(applied)/dt = (commanded - applied) / T
# Commands are held for each sample (dt). Over one sample the applied wrench moves from y to u + (y - u) * a,
# a = exp(-dt / T), and its exact average over the sample is u + (y - u) * k, k = T/dt * (1 - a). Every simulator
# applies that average for the sample: calibration replays (on whole logged series, objective.py), validation, and
# the arena/fleet cores (ThrusterLag, one step at a time), so all of them see the same discretisation. Velocity
# responds to the wrench linearly within a sample, so the average is what matters. T = 0 returns the command
# itself, bit-for-bit: no lag, the model before #66.

def _lag_coefficients(T: float, dt: float) -> tuple:
    a = math.exp(-dt / T)
    return a, T / dt * (1.0 - a)


def apply_thruster_lag(forces_torques: np.ndarray, T: float, dt: float, initial=None) -> np.ndarray:
    """The wrench applied over each sample, (N,6), for commands held over each sample. initial: the applied wrench
    at the first sample (default: the first command, i.e. steady). T <= 0: the commands, unchanged."""
    if T <= 0:
        return forces_torques
    u = np.asarray(forces_torques, dtype=float)
    a, k = _lag_coefficients(T, dt)
    y = np.empty_like(u)  # applied wrench at the start of each sample
    y[0] = u[0] if initial is None else np.asarray(initial, dtype=float)
    if len(u) > 1:
        from scipy.signal import lfilter
        # y[n+1] = a*y[n] + (1-a)*u[n], started from y[0]
        zi = (a * y[0])[None, :]
        y[1:] = lfilter([1.0 - a], [1.0, -a], u[:-1], axis=0, zi=zi)[0]
    return u + (y - u) * k


class ThrusterLag:
    """apply_thruster_lag one sample at a time, for simulators stepped with one command per dt."""

    def __init__(self):
        self.applied = None

    def reset(self, applied=None):
        """applied: the wrench the thrusters are producing now (default: none, they're stopped)."""
        self.applied = None if applied is None else np.array(applied, dtype=float)

    def step(self, tau, T: float, dt: float):
        """The wrench to apply over this step for command tau. T <= 0: tau itself."""
        if T <= 0:
            self.applied = None
            return tau
        u = np.asarray(tau, dtype=float)
        y = np.zeros_like(u) if self.applied is None else self.applied
        a, k = _lag_coefficients(T, dt)
        self.applied = u + (y - u) * a
        return u + (y - u) * k


def quaternion_to_roll_pitch(qx, qy, qz, qw):
    """
    Quaternion -> roll (phi), pitch (theta), radians. Uses
    scipy.spatial.transform.Rotation rather than a hand-rolled formula —
    fewer places for a sign/axis-order bug to hide undetected.
    """
    qx = np.atleast_1d(qx); qy = np.atleast_1d(qy)
    qz = np.atleast_1d(qz); qw = np.atleast_1d(qw)
    rot = Rotation.from_quat(np.stack([qx, qy, qz, qw], axis=-1))
    euler = rot.as_euler("xyz")  # roll, pitch, yaw, per the SNAME body-frame order
    return euler[..., 0], euler[..., 1]


def _restoring_forces(roll, pitch, mass_kg, net_buoyancy_z, cg_cb_offset_z, g=9.81, cg_cb_offset_x=0.0,
                      restoring="simplified"):
    """
    Simplified restoring force/moment vector g(eta) — see module docstring
    for the Fossen reference. Assumes CG/CB laterally aligned (only a
    z-offset between them) and near-neutral buoyancy.
    """
    W = mass_kg * g
    B = W + net_buoyancy_z
    diff = W - B  # = -net_buoyancy_z
    W = righting_weight(mass_kg, net_buoyancy_z, restoring, g)   # the moments' weight from here on

    Fx = diff * np.sin(pitch)
    Fy = -diff * np.cos(pitch) * np.sin(roll)
    Fz = -diff * np.cos(pitch) * np.cos(roll)
    Tx = cg_cb_offset_z * W * np.cos(pitch) * np.sin(roll)
    Ty = cg_cb_offset_z * W * np.sin(pitch)
    Tz = 0.0
    if cg_cb_offset_x:  # Fossen (2011) eq. 4.6, x_g - x_b
        Ty = Ty + cg_cb_offset_x * W * np.cos(pitch) * np.cos(roll)
        Tz = -cg_cb_offset_x * W * np.cos(pitch) * np.sin(roll)
    return np.array([Fx, Fy, Fz, Tx, Ty, Tz])


def _hull_lift_force(params: CalibrationParameters, v: np.ndarray) -> Optional[np.ndarray]:
    """Lift, lift moment and speed-dependent rotational damping of a slender hull (CalibrationParameters, #71), and the
    steady loads of a hull that isn't symmetric (HULL_ASYMMETRY),
    as a force on the vehicle; None when the vehicle has none, so other vehicles compute exactly as before."""
    asym = has_hull_asymmetry(params)
    if not (params.Zuw or params.Muw or params.Muq or asym):
        return None
    u, vv, w, _p, q, r = v
    f = np.array([0.0, params.Zuw * u * vv, params.Zuw * u * w, 0.0,
                  params.Muw * u * w + params.Muq * u * q, -params.Muw * u * vv + params.Muq * u * r])
    if asym:
        f[1:] += np.array([getattr(params, n) for n in HULL_ASYMMETRY]) * (u * abs(u))
    return f


def has_hull_asymmetry(params) -> bool:
    """Whether the vehicle has the steady loads of a hull that isn't symmetric (HULL_ASYMMETRY)."""
    return any(getattr(params, n, 0.0) for n in HULL_ASYMMETRY)


class NonPhysicalMass(ValueError):
    """The mass matrix isn't positive-definite: no real vehicle has these values. A fit treats it as a very bad fit
    rather than stopping (objective.residuals_for_run)."""


def mass_matrix(params: CalibrationParameters, vehicle: VehicleConstants) -> np.ndarray:
    """The full 6x6 mass matrix, rigid body and added mass: the one place it's built. Raises NonPhysicalMass unless it's
    positive-definite (Cholesky: positive diagonal entries aren't enough once there are off-diagonal terms)."""
    m = vehicle.mass_kg
    M = np.diag([
        m + params.Xu_dot, m + params.Yv_dot, m + params.Zw_dot,
        params.Ieff_roll, params.Ieff_pitch, params.Ieff_yaw,
    ])
    for i, j, name in MASS_COUPLINGS:
        M[i, j] = M[j, i] = getattr(params, name)
    try:
        np.linalg.cholesky(M)
    except np.linalg.LinAlgError:
        big = ", ".join(f"{n}={getattr(params, n):g}" for _, _, n in MASS_COUPLINGS if getattr(params, n))
        raise NonPhysicalMass(
            f"Mass matrix is not positive-definite for this parameter combination "
            f"(off-diagonal {big or 'none'}, too large relative to the diagonal terms): a nonphysical mass matrix, "
            f"not just a numerically awkward one. Check the limits of these in the vehicle description."
        )
    return M


def _mass_and_damping_arrays(params: CalibrationParameters, vehicle: VehicleConstants):
    """M (mass_matrix), linear_damping and quad_damping from params/vehicle, so simulate_trajectory() and
    compute_acceleration() build these identically."""
    M = mass_matrix(params, vehicle)
    linear_damping = np.array([params.Xu, params.Yv, params.Zw, params.Kp, params.Mq, params.Nr])
    quad_damping = np.array([params.Xuu, params.Yvv, params.Zww, params.Kpp, params.Mqq, params.Nrr])
    return M, linear_damping, quad_damping


def _coriolis_centripetal_force(M: np.ndarray, v: np.ndarray) -> np.ndarray:
    """
    C(nu) @ nu — the rigid-body Coriolis-centripetal contribution this
    model was missing entirely until finding #16 (PROJECT_STATUS.md).
    This is THE specific gap findings #5, #10, #12, and #13 independently
    converged on (rotational DOFs fitting far worse than translational,
    damping compensating for absent cross-coupling) — closing it here,
    not working around it further.

    Takes the FULL mass matrix M (6x6 — may include off-diagonal added-
    mass coupling, e.g. Xq_dot/Zq_dot; see CalibrationParameters), not
    just its diagonal. Uses the GENERAL Fossen construction: generalized
    momentum p = M @ nu (computed from the FULL matrix, mixing linear and
    angular components when off-diagonal coupling exists), then p ITSELF
    (not M) is split into linear/angular halves to build the standard
    skew-symmetric block form:
        C(nu) = [[0, -S(p_lin)], [-S(p_lin), -S(p_ang)]]
    This is a genuine generalization from the original (diagonal-only)
    derivation — VERIFIED, not assumed, before being trusted: confirmed
    energy-conserving (nu^T C(nu) nu ~ 0 to floating-point precision,
    10,000 random trials) even WITH nonzero off-diagonal linear-angular
    mass coupling, AND confirmed to reduce EXACTLY to the original
    diagonal-only formula when the off-diagonal terms are zero (max
    difference ~3e-13 across 1,000 trials — floating-point noise, not an
    approximation).

    Returns C(nu)@nu, shape (6,). Callers SUBTRACT this from tau,
    matching M*nu_dot = tau - C(nu)*nu - D(nu)*nu - g(eta) — the
    standard form, with this file's damping_force already embedding the
    -D(nu)*nu sign (its coefficients are negative, so it's ADDED, not
    subtracted, elsewhere in this function).
    """
    p = M @ v
    p_lin, p_ang = p[:3], p[3:]

    def _skew(x: np.ndarray) -> np.ndarray:
        return np.array([
            [0.0, -x[2], x[1]],
            [x[2], 0.0, -x[0]],
            [-x[1], x[0], 0.0],
        ])

    C = np.zeros((6, 6))
    C[:3, 3:] = -_skew(p_lin)
    C[3:, :3] = -_skew(p_lin)
    C[3:, 3:] = -_skew(p_ang)
    return C @ v


def _relative_to_water(v, current_body):
    """(v_r, transport) for a water current. v is velocity over ground; the
    hydrodynamic forces act on the velocity RELATIVE TO THE WATER,
    v_r = v - [c_b; 0], where c_b is the current in body axes. For a current
    that is constant and irrotational in the world frame, Fossen (2011)
    Property 10.1 gives M v_r_dot + C(v_r) v_r + D(v_r) v_r + g = tau with the
    full (rigid-body + added) mass matrix, and since c_b = R^T V_c,
    d(c_b)/dt = -omega x c_b, so v_dot = v_r_dot + [-omega x c_b; 0].
    Returns (v, None) when there is no current, so the no-current path is
    bit-for-bit the original computation."""
    if current_body is None:
        return v, None
    cb = np.asarray(current_body, dtype=float)
    if not np.any(cb):
        return v, None
    v_r = np.array(v, dtype=float, copy=True)
    v_r[:3] -= cb
    transport = np.zeros(6)
    transport[:3] = -np.cross(v[3:6], cb)
    return v_r, transport


def _actuator_force(params, vehicle, v, controls, sr, cr, sp, cp) -> Optional[np.ndarray]:
    """What the vehicle's fins and propeller do (fin_force.py), from its velocity through the water. None without any."""
    act = vehicle.actuators
    if act is None:
        return None
    if controls is None:
        raise ValueError(NO_CONTROLS)
    return np.array(actuator_wrench(act, prepare(act, params), params, [float(x) for x in v], controls, sr, cr, sp, cp))


def compute_acceleration(
    params: CalibrationParameters,
    vehicle: VehicleConstants,
    v: np.ndarray,
    tau: np.ndarray,
    roll: float,
    pitch: float,
    current_body=None,
    controls=None,
):
    """
    THE single-step physics calculation — computes body-frame acceleration
    v_dot given the current body velocity, current net force/torque, and
    current roll/pitch (for the buoyancy restoring term). This is exactly
    the per-step math the stand-in integrator uses internally, extracted
    as its own function so a HoloOcean-integrated backend (which lets
    HoloOcean do the actual position/orientation INTEGRATION, and only
    needs the acceleration from OUR calibratable physics — see
    holoocean_backend.py) uses the IDENTICAL equations, not a
    re-implementation that could silently drift from this one.

    Now includes the Coriolis-centripetal term C(nu)@nu (see
    _coriolis_centripetal_force) — previously entirely absent, the
    specific, repeatedly-identified gap behind this model's weak
    rotational-DOF fit. Adds ZERO new calibration parameters; uses only
    the mass/inertia values already being fit.

    Returns (v_dot, damping_force, g_eta) — the latter two purely for
    optional debug/diagnostic use, matching debug_info's existing fields.

    current_body: optional (3,) water current velocity in BODY axes at this
    instant (m/s). None or zero = still water, identical to before. See
    _relative_to_water for the physics.

    controls: this sample's fin angles and the like, for a vehicle with actuators.
    """
    v, transport = _relative_to_water(v, current_body)
    M, linear_damping, quad_damping = _mass_and_damping_arrays(params, vehicle)
    damping_force = linear_damping * v + quad_damping * np.abs(v) * v
    lift = _hull_lift_force(params, v)
    if lift is not None:
        damping_force = damping_force + lift
    if vehicle.actuators is not None:
        damping_force = damping_force + _actuator_force(params, vehicle, v, controls, math.sin(roll), math.cos(roll),
                                                        math.sin(pitch), math.cos(pitch))
    if vehicle.loaded is not None:
        damping_force = damping_force + _loaded_force(params, vehicle, v, linear_damping, quad_damping, (
            math.sin(pitch), -math.cos(pitch) * math.sin(roll), -math.cos(pitch) * math.cos(roll)))
    g_eta = _restoring_forces(roll, pitch, vehicle.mass_kg, params.net_buoyancy_z, params.cg_cb_offset_z,
                              cg_cb_offset_x=params.cg_cb_offset_x, restoring=getattr(vehicle, "restoring", "simplified"))
    coriolis_force = _coriolis_centripetal_force(M, v)
    # M isn't diagonal in general (MASS_COUPLINGS) — a proper linear solve, not elementwise
    # division, is required. Reduces to exactly the same answer as the
    # old division when M is diagonal (confirmed: solving a diagonal
    # system is mathematically identical to elementwise division).
    v_dot = np.linalg.solve(M, tau + damping_force - g_eta - coriolis_force)
    if transport is not None:
        v_dot = v_dot + transport
    return v_dot, damping_force, g_eta


def _restoring_forces_from_rotation_matrix(R, mass_kg, net_buoyancy_z, cg_cb_offset_z, g=9.81, cg_cb_offset_x=0.0,
                                           restoring="simplified"):
    """The same restoring-force physics as _restoring_forces(), expressed
    directly via the body->world rotation matrix R instead of scalar
    roll/pitch. VERIFIED (not assumed) mathematically identical to
    _restoring_forces(), given roll/pitch extracted from R via the SAME
    'xyz' convention quaternion_to_roll_pitch already uses elsewhere in
    this file: tested directly against a genuine rotation matrix WITH a
    real, nonzero yaw component (not just yaw=0), across multiple
    (roll, pitch, yaw) combinations, matching to machine precision
    (~1e-16) in every case -- confirms down_in_body's yaw-independence
    holds in practice, not just in principle.

    R.T @ [0,0,-1] is world-down expressed in body coordinates -- well
    defined for every valid rotation, with no Euler-angle decomposition
    step to become ill-conditioned near gimbal lock. Intended for callers
    that already have R natively (e.g. mujoco_backend.py's genuine
    forward-simulation path, which reads R directly from MuJoCo's own
    evolving orientation) and would otherwise have to extract roll/pitch
    just to call _restoring_forces()/compute_acceleration(), introducing
    an avoidable numerical step this function skips entirely."""
    W = mass_kg * g
    B = W + net_buoyancy_z
    diff = W - B
    W = righting_weight(mass_kg, net_buoyancy_z, restoring, g)   # the moments' weight from here on
    down_in_body = R.T @ np.array([0.0, 0.0, -1.0])
    Fx, Fy, Fz = diff * down_in_body
    Tx = -cg_cb_offset_z * W * down_in_body[1]
    Ty = cg_cb_offset_z * W * down_in_body[0]
    Tz = 0.0
    if cg_cb_offset_x:  # down_in_body = [sin(pitch), -cos(pitch)sin(roll), -cos(pitch)cos(roll)]
        Ty = Ty - cg_cb_offset_x * W * down_in_body[2]
        Tz = cg_cb_offset_x * W * down_in_body[1]
    return np.array([Fx, Fy, Fz, Tx, Ty, Tz])


def _loaded_force(params, vehicle, v, lin, quad, up) -> np.ndarray:
    """What a payload adds (loaded_terms.py)."""
    W = righting_weight(vehicle.mass_kg, params.net_buoyancy_z, vehicle.restoring)
    return np.array(loaded_wrench(vehicle.loaded, lin, quad, W, v, up))


def compute_acceleration_from_rotation_matrix(
    params,
    vehicle,
    v,
    tau,
    R,
    current_world=None,
    controls=None,
):
    """Identical physics to compute_acceleration() -- same mass/damping/
    Coriolis logic, reused directly via the SAME
    _mass_and_damping_arrays()/_coriolis_centripetal_force() helper
    functions already in this file, not duplicated -- but takes the
    body->world rotation matrix R directly instead of scalar roll/pitch.
    See _restoring_forces_from_rotation_matrix()'s own docstring for how
    this was verified against the real _restoring_forces() formula,
    including with genuine nonzero yaw.

    Intended for callers that already have R natively (e.g.
    mujoco_backend.py's genuine forward-simulation path) and would
    otherwise have to extract roll/pitch just to call
    compute_acceleration(), introducing an avoidable Euler-angle
    extraction step.

    current_world: optional (3,) water current in WORLD axes (m/s); R turns
    it into body axes (see _relative_to_water)."""
    current_body = None if current_world is None else np.asarray(R).T @ np.asarray(current_world, dtype=float)
    v, transport = _relative_to_water(v, current_body)
    M, linear_damping, quad_damping = _mass_and_damping_arrays(params, vehicle)
    damping_force = linear_damping * v + quad_damping * np.abs(v) * v
    lift = _hull_lift_force(params, v)
    if lift is not None:
        damping_force = damping_force + lift
    if vehicle.actuators is not None:  # world-down in body axes gives what the restoring terms use, with cos(pitch) = 1
        damping_force = damping_force + _actuator_force(params, vehicle, v, controls, R[2, 1], R[2, 2], -R[2, 0], 1.0)
    if vehicle.loaded is not None:
        damping_force = damping_force + _loaded_force(params, vehicle, v, linear_damping, quad_damping,
                                                      (-R[2, 0], -R[2, 1], -R[2, 2]))
    g_eta = _restoring_forces_from_rotation_matrix(R, vehicle.mass_kg, params.net_buoyancy_z, params.cg_cb_offset_z,
                                                   cg_cb_offset_x=params.cg_cb_offset_x,
                                                   restoring=getattr(vehicle, "restoring", "simplified"))
    coriolis_force = _coriolis_centripetal_force(M, v)
    v_dot = np.linalg.solve(M, tau + damping_force - g_eta - coriolis_force)
    if transport is not None:
        v_dot = v_dot + transport
    return v_dot, damping_force, g_eta


def simulate_trajectory(
    params: CalibrationParameters,
    vehicle: VehicleConstants,
    sim_config: SimulationConfig,
    trajectory: TrajectoryInputs,
) -> SimulationResult:
    """
    THE interface everything else in the pipeline depends on. Forward-
    integrates body-frame velocity [u,v,w,p,q,r] via Forward Euler (see
    module docstring, Numerical stability section), using
    compute_acceleration() for the actual physics each sub-step.

    Swap point: a future HoloOcean-backed implementation (see
    holoocean_backend.py) matches this exact signature — (params, vehicle,
    sim_config, trajectory) -> SimulationResult — so nothing calling this
    needs to change. That backend uses compute_acceleration() too, but lets
    HoloOcean's own rigid-body physics do the actual integration instead of
    this function's own Forward Euler loop.
    """
    params.validate()
    vehicle.validate()
    sim_config.validate()
    trajectory.validate()

    _mass_and_damping_arrays(params, vehicle)  # validates M is positive-definite up front, fail fast before the loop

    n_steps = trajectory.forces_torques.shape[0]
    nu = np.zeros((n_steps, 6))
    nu[0] = trajectory.nu0

    debug_info = None

    if sim_config.debug:
        debug_info = {
            "damping_force": np.zeros((n_steps, 6)),
            "restoring_force": np.zeros((n_steps, 6)),
            "acceleration": np.zeros((n_steps, 6)),
        }

    n_substeps = sim_config.n_substeps
    sub_dt = sim_config.sub_dt

    if debug_info is None:
        # Fast path: the identical equations with the mass matrix inverted once
        # (fast_dynamics.py). Equivalence to the reference loop below is tested
        # in tests/test_fast_dynamics.py; ~6x faster, so a full stand-in
        # calibration drops from hours to about an hour. The reference loop
        # still runs whenever debug output is requested.
        from fast_dynamics import simulate_velocity_teacher_forced
        nu = simulate_velocity_teacher_forced(params, vehicle, n_substeps, sub_dt, trajectory.nu0,
                                              np.asarray(trajectory.forces_torques, dtype=float),
                                              np.asarray(trajectory.roll_pitch_series, dtype=float),
                                              trajectory.current_body_series, trajectory.control_series,
                                              hold=vehicle.attitude_hold)
        n_steps = 0  # skip the reference loop

    for k in range(n_steps - 1):
        v = nu[k]
        tau = trajectory.forces_torques[k]
        roll, pitch = trajectory.roll_pitch_series[k]
        roll1, pitch1 = trajectory.roll_pitch_series[k + 1]
        cb = None if trajectory.current_body_series is None else trajectory.current_body_series[k]
        ctl = None if trajectory.control_series is None else trajectory.control_series[k]

        # Sub-step between logged samples k and k+1, holding tau/roll/pitch
        # constant across sub-steps (zero-order hold — real data isn't
        # available any finer than the external dt anyway). Only the LAST
        # sub-step's values are recorded for debug_info, matching this
        # function's existing per-external-sample debug granularity.
        damping_force = g_eta = v_dot = None
        for j in range(n_substeps):
            if vehicle.attitude_hold == "linear":   # the attitude at this sub-step's start, between the two samples
                t = j / n_substeps
                r_, p_ = roll + t * (roll1 - roll), pitch + t * (pitch1 - pitch)
            else:
                r_, p_ = roll, pitch
            v_dot, damping_force, g_eta = compute_acceleration(params, vehicle, v, tau, r_, p_, cb, ctl)
            v = v + v_dot * sub_dt

        nu[k + 1] = v

        if debug_info is not None:
            debug_info["damping_force"][k] = damping_force
            debug_info["restoring_force"][k] = g_eta
            debug_info["acceleration"][k] = v_dot

    if not np.all(np.isfinite(nu)):
        raise FloatingPointError(
            "Simulation produced NaN/inf — likely dt too large, or this "
            "parameter combination made the system unstable (see "
            "Numerical stability note in module docstring). If this fires "
            "during optimization, check the bounds in vehicle_spec.yaml "
            "aren't allowing a nonphysical combination through."
        )

    return SimulationResult(
        nu=nu,
        used_teacher_forced_orientation=TEACHER_FORCED_ORIENTATION,
        debug_info=debug_info,
    )