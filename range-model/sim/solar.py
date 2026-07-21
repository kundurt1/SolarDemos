"""Solar irradiance and array power.

Irradiance is a clear-sky sinusoid over time-of-day with multiplicative cloud
transients (a smoothed random walk "clearness index"). Array power has two
versions:

- `array_power_ideal` — nameplate area * nameplate efficiency * irradiance,
  assuming perfect MPPT tracking. This is what both the generator and the
  physics baseline can agree is "known" from the array spec sheet.
- `array_power_true` — the ideal power scaled down by an MPPT tracking-loss
  factor that gets worse when irradiance is changing quickly (clouds passing
  overhead confuse the tracker). Only the generator applies this; the physics
  baseline has no way to know it, so it is one of the residual's sources.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from common.types import GeneratorParams, VehicleSpec


def clear_sky_irradiance_w_m2(
    t_s: NDArray[np.float64],
    hour_of_day_start: float,
    day_length_h: float = 12.0,
    peak_w_m2: float = 950.0,
) -> NDArray[np.float64]:
    """Clear-sky irradiance envelope: zero outside daylight, sinusoidal peak at solar noon."""
    hour = hour_of_day_start + t_s / 3600.0
    # Daylight window centered on hour 12, width day_length_h.
    half = day_length_h / 2.0
    phase = (hour - 12.0) / half  # in (-1, 1) during daylight
    envelope = np.cos(phase * np.pi / 2.0)
    daylight = np.abs(phase) < 1.0
    return np.where(daylight, np.clip(envelope, 0.0, 1.0) * peak_w_m2, 0.0)


def cloud_clearness_index(
    n_steps: int,
    dt_s: float,
    rng: np.random.Generator,
    volatility: float = 0.15,
    smoothing_s: float = 60.0,
) -> NDArray[np.float64]:
    """Smoothed random walk in [~0.3, 1.0] modeling passing clouds.

    1.0 = perfectly clear, lower = cloud attenuation. Smoothed with a simple
    exponential filter so it varies on a cloud-sized timescale, not per-sample.
    """
    raw = rng.normal(loc=0.0, scale=volatility, size=n_steps)
    alpha = dt_s / max(smoothing_s, dt_s)
    smoothed = np.empty(n_steps)
    acc = 0.0
    for i in range(n_steps):
        acc = alpha * raw[i] + (1 - alpha) * acc
        smoothed[i] = acc
    index = 1.0 - np.abs(smoothed)
    return np.clip(index, 0.3, 1.0)


def true_irradiance_w_m2(
    t_s: NDArray[np.float64],
    hour_of_day_start: float,
    rng: np.random.Generator,
    dt_s: float,
) -> NDArray[np.float64]:
    """Ground-truth irradiance signal: clear-sky envelope * cloud clearness index."""
    clear = clear_sky_irradiance_w_m2(t_s, hour_of_day_start)
    clearness = cloud_clearness_index(len(t_s), dt_s, rng)
    return clear * clearness


def measured_irradiance_w_m2(
    true_irradiance: NDArray[np.float64],
    rng: np.random.Generator,
    noise_std_w_m2: float,
) -> NDArray[np.float64]:
    """Sensor-noised irradiance as it would appear in telemetry."""
    noisy = true_irradiance + rng.normal(0.0, noise_std_w_m2, size=true_irradiance.shape)
    return np.clip(noisy, 0.0, None)


def array_power_ideal_w(
    irradiance_w_m2: NDArray[np.float64], spec: VehicleSpec
) -> NDArray[np.float64]:
    """Nameplate array power under perfect MPPT tracking — the baseline's model of solar input."""
    return irradiance_w_m2 * spec.array_area_m2 * spec.array_eta_nominal


def mppt_tracking_efficiency(
    irradiance_w_m2: NDArray[np.float64],
    dt_s: float,
    track_loss_coeff: float,
) -> NDArray[np.float64]:
    """Tracking efficiency in (0, 1], degraded when irradiance changes quickly.

    `|dG/dt| / (G + eps)` is a dimensionless "relative volatility" measure;
    scaling it by `track_loss_coeff` and subtracting from 1 gives an efficiency
    that dips during rapidly changing cloud cover and returns to ~1 under
    steady irradiance.
    """
    eps = 10.0  # W/m^2, avoids blow-up near dawn/dusk when G -> 0
    dg_dt = np.gradient(irradiance_w_m2, dt_s)
    relative_volatility = np.abs(dg_dt) / (irradiance_w_m2 + eps)
    eff = 1.0 - track_loss_coeff * relative_volatility
    return np.clip(eff, 0.5, 1.0)


def array_power_true_w(
    irradiance_w_m2: NDArray[np.float64],
    spec: VehicleSpec,
    gen: GeneratorParams,
    dt_s: float,
) -> NDArray[np.float64]:
    """True array power: nameplate power scaled by imperfect MPPT tracking."""
    ideal = array_power_ideal_w(irradiance_w_m2, spec)
    eff = mppt_tracking_efficiency(irradiance_w_m2, dt_s, gen.mppt_track_loss_coeff)
    return ideal * eff
