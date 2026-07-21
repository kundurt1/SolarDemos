"""Typed parameter containers shared across the pipeline.

The split between `VehicleSpec`, `PhysicsParams`, and `GeneratorParams` is
deliberate and mirrors the modeling philosophy in CLAUDE.md:

- `VehicleSpec` — nameplate constants that are genuinely *known* (mass, array
  area, pack capacity rating, nominal voltage, aux/hotel load). Both the
  synthetic generator and the physics baseline agree on these. Aux load lives
  here rather than in `PhysicsParams` because on a real vehicle it's something
  you'd characterize directly (bench-measure standby draw), not infer from
  driving data — folding it into the least-squares fit as a 4th free
  parameter made it degenerate with Crr (both are hard to tell apart from a
  roughly-constant offset over a window unless speed varies enormously).
- `PhysicsParams` — the small set of parameters the physics baseline *fits*
  from data (Cd*A, Crr, a constant-equivalent motor efficiency) — exactly the
  three CLAUDE.md names. This is the strong baseline.
- `GeneratorParams` — the *true* parameters used only by the synthetic
  simulator, a superset that adds the effects a constant-parameter physics
  model cannot represent: a speed/load-dependent motor efficiency map,
  temperature-dependent pack resistance/capacity, and MPPT tracking loss.
  The gap between what `PhysicsParams` can express and what `GeneratorParams`
  actually does is the residual the ML model is trained to learn.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VehicleSpec:
    """Known, fixed vehicle constants shared by the generator and the baseline."""

    mass_kg: float
    array_area_m2: float
    array_eta_nominal: float  # nameplate array efficiency under ideal MPPT tracking
    e_pack_nominal_j: float  # nameplate pack energy at reference temperature T_REF_K
    v_pack_nominal_v: float  # nominal pack voltage, used for I = P / V approximations
    p_aux_w: float  # constant auxiliary/hotel electrical load, bench-characterized (known)


@dataclass(frozen=True)
class PhysicsParams:
    """The physics baseline's fittable parameters (physics/fit.py estimates these)."""

    cda_m2: float  # drag area Cd*A
    crr: float  # rolling resistance coefficient
    eta_motor: float  # constant equivalent motor efficiency, 0 < eta <= 1

    def to_dict(self) -> dict[str, float]:
        return {"cda_m2": self.cda_m2, "crr": self.crr, "eta_motor": self.eta_motor}

    @staticmethod
    def from_dict(d: dict[str, float]) -> PhysicsParams:
        return PhysicsParams(cda_m2=d["cda_m2"], crr=d["crr"], eta_motor=d["eta_motor"])


@dataclass(frozen=True)
class GeneratorParams:
    """True parameters used only by the synthetic simulator (sim/vehicle.py).

    `cda_m2` and `crr` are shared in name with `PhysicsParams` — the baseline
    is fitting toward these true values. `eta_motor_peak` and the
    thermal/resistive/MPPT parameters below have **no counterpart** in
    `PhysicsParams`; they are the hidden effects that create the residual.
    """

    cda_m2: float
    crr: float
    eta_motor_peak: float  # peak of the true speed/load-dependent efficiency map
    r_internal_ohm_ref: float  # pack internal resistance at T_REF_K
    thermal_mass_j_per_k: float  # pack thermal mass, for dT/dt from I^2R heating
    cooling_w_per_k: float  # convective cooling coefficient to ambient
    capacity_fade_per_k2: float  # quadratic capacity de-rate away from T_REF_K
    mppt_track_loss_coeff: float  # tracking-loss sensitivity to |dG/dt| / (G + eps)
    noise_std_v_mps: float  # sensor noise on measured speed
    noise_std_irradiance_w_m2: float  # sensor noise on measured irradiance


@dataclass(frozen=True)
class RunConfig:
    """Per-run scenario parameters sampled by the generator (sim/vehicle.py)."""

    run_id: str
    seed: int
    duration_s: float
    dt_s: float
    lap_length_m: float
    v_cruise_mps: float
    aggressiveness: float
    hour_of_day_start: float
    ambient_temp_k: float

    def to_dict(self) -> dict[str, float | str]:
        return {
            "run_id": self.run_id,
            "seed": self.seed,
            "duration_s": self.duration_s,
            "dt_s": self.dt_s,
            "lap_length_m": self.lap_length_m,
            "v_cruise_mps": self.v_cruise_mps,
            "aggressiveness": self.aggressiveness,
            "hour_of_day_start": self.hour_of_day_start,
            "ambient_temp_k": self.ambient_temp_k,
        }
