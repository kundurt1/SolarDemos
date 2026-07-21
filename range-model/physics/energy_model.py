"""The physics baseline: forward energy integration with fittable, *constant*
parameters. This is deliberately simpler than sim/vehicle.py — it assumes a
constant motor efficiency, a constant nameplate pack capacity, and ideal MPPT
tracking. It is a strong baseline precisely because it gets the dominant
v^3 drag, rolling resistance, and grade terms right; what it misses (the
hidden effects in sim/vehicle.py) is exactly the residual models/residual_gbm.py
is trained to predict.

Given telemetry over a planned window [t, t+H], `predict_soc_drop` integrates
`P_pack` and returns the physics-only SoC drop — used directly as the baseline
prediction and as the reference every residual is measured against.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from common.constants import G_M_S2, RHO_AIR_KG_M3
from common.types import PhysicsParams, VehicleSpec
from sim.solar import array_power_ideal_w


def p_drive_w(
    v_mps: NDArray[np.float64],
    a_mps2: NDArray[np.float64],
    theta_rad: NDArray[np.float64],
    mass_kg: float,
    params: PhysicsParams,
) -> NDArray[np.float64]:
    """Mechanical propulsion power: drag + rolling resistance + grade + acceleration."""
    return (
        0.5 * RHO_AIR_KG_M3 * params.cda_m2 * v_mps**3
        + params.crr * mass_kg * G_M_S2 * np.cos(theta_rad) * v_mps
        + mass_kg * G_M_S2 * np.sin(theta_rad) * v_mps
        + mass_kg * a_mps2 * v_mps
    )


def p_pack_w(
    v_mps: NDArray[np.float64],
    a_mps2: NDArray[np.float64],
    theta_rad: NDArray[np.float64],
    irradiance_w_m2: NDArray[np.float64],
    spec: VehicleSpec,
    params: PhysicsParams,
) -> NDArray[np.float64]:
    """Net pack power under the baseline's assumptions: constant eta, ideal MPPT tracking."""
    p_drive = p_drive_w(v_mps, a_mps2, theta_rad, spec.mass_kg, params)
    p_prop = np.clip(p_drive, 0.0, None)  # no regen, matching the generator
    p_load = p_prop / params.eta_motor + spec.p_aux_w
    p_solar = array_power_ideal_w(irradiance_w_m2, spec)
    return p_load - p_solar


def predict_soc_drop(
    v_mps: NDArray[np.float64],
    a_mps2: NDArray[np.float64],
    theta_rad: NDArray[np.float64],
    irradiance_w_m2: NDArray[np.float64],
    dt_s: float,
    spec: VehicleSpec,
    params: PhysicsParams,
) -> float:
    """Physics-only predicted SoC drop over a telemetry window [t, t+H].

    Uses the same rectangular (forward-Euler) integration rule as the
    generator's SoC update, so the two are directly comparable at the same dt.
    """
    p_net = p_pack_w(v_mps, a_mps2, theta_rad, irradiance_w_m2, spec, params)
    energy_j = float(np.sum(p_net) * dt_s)
    return energy_j / spec.e_pack_nominal_j


def predict_soc_path(
    v_mps: NDArray[np.float64],
    a_mps2: NDArray[np.float64],
    theta_rad: NDArray[np.float64],
    irradiance_w_m2: NDArray[np.float64],
    soc0: float,
    dt_s: float,
    spec: VehicleSpec,
    params: PhysicsParams,
) -> NDArray[np.float64]:
    """Physics-only SoC trajectory starting from soc0, for plotting/diagnostics."""
    p_net = p_pack_w(v_mps, a_mps2, theta_rad, irradiance_w_m2, spec, params)
    cum_energy_j = np.concatenate([[0.0], np.cumsum(p_net[:-1]) * dt_s])
    return soc0 - cum_energy_j / spec.e_pack_nominal_j
