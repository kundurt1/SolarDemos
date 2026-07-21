"""Pydantic-validated configuration for synthetic telemetry generation."""

from __future__ import annotations

from pydantic import BaseModel, Field


class VehicleConfig(BaseModel):
    """Driving-profile / vehicle-dynamics parameters."""

    mass_kg: float = 250.0
    v_max_mps: float = 22.0
    a_accel_mps2: float = 1.4
    a_brake_mps2: float = 2.0
    crr: float = 0.01
    cd_a: float = 0.60
    air_density: float = 1.225
    gravity: float = 9.81
    regen_efficiency: float = 0.55


class PackConfig(BaseModel):
    """Battery pack / cell electro-thermal parameters."""

    n_cells: int = 32
    v_min_cell: float = 3.0
    v_max_cell: float = 4.15
    capacity_ah: float = 90.0
    r_int_ohm: float = 0.02
    r_int_spread: float = 0.10
    thermal_mass_j_per_k: float = 800.0
    tau_cooling_s: float = 600.0
    heat_coeff: float = 1.0
    initial_soc: float = 0.85
    initial_soc_spread: float = 0.01


class ArrayConfig(BaseModel):
    """Solar array / MPPT string parameters."""

    n_strings: int = 4
    isc_string_a: float = 3.0
    irradiance_base_w_m2: float = 800.0
    string_efficiency_spread: float = 0.05


class AmbientConfig(BaseModel):
    """Ambient temperature and irradiance environmental drift."""

    ambient_start_c: float = 25.0
    ambient_drift_c: float = 5.0
    ambient_noise_std_c: float = 0.3
    cloud_event_rate_per_hour: float = 3.0
    cloud_dip_frac: float = 0.35
    cloud_duration_s: float = 45.0


class FaultCounts(BaseModel):
    """How many runs get each fault signature injected -- a fixed count per
    type, not a per-run probability. With only ~40 runs total, sampling each
    fault type independently at a low per-run rate has enough variance that a
    whole fault type can land at zero occurrences (or, worse, zero occurrences
    in the test split specifically) purely by chance. A fixed count guarantees
    every fault type is actually represented, which `data.loaders.split_by_run`
    then stratifies across train/val/test.
    """

    thermal_runaway: int = 2
    current_spike: int = 2
    cell_divergence: int = 2
    string_dropout: int = 2
    # Remaining runs -> nominal-only.


class GeneratorConfig(BaseModel):
    """Top-level synthetic-data generation config."""

    seed: int = 0
    n_runs: int = 40
    dt_s: float = 1.0
    duration_min_s: float = 1200.0
    duration_max_s: float = 2400.0
    vehicle: VehicleConfig = Field(default_factory=VehicleConfig)
    pack: PackConfig = Field(default_factory=PackConfig)
    array: ArrayConfig = Field(default_factory=ArrayConfig)
    ambient: AmbientConfig = Field(default_factory=AmbientConfig)
    fault_counts: FaultCounts = Field(default_factory=FaultCounts)
