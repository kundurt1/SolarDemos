"""Lap-structured driving profiles: speed trace v(t) and route grade theta(t).

Speed is generated directly in the time domain as a periodic function of
"phase within lap" (a corner-and-straight shape scaled by a cruise speed and a
driver-aggressiveness factor), then integrated to get distance traveled. Grade
is a function of *position along the lap* (a sum of sinusoids in distance,
averaging to ~zero net elevation change per lap — a closed-loop track), so it
repeats consistently every time the vehicle passes the same point on course.
This ordering avoids the circularity of trying to define speed as a function
of a position that itself depends on speed.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class DrivingTrace:
    t_s: NDArray[np.float64]
    v_mps: NDArray[np.float64]  # true speed
    a_mps2: NDArray[np.float64]  # true acceleration, dv/dt
    s_m: NDArray[np.float64]  # true cumulative distance
    theta_rad: NDArray[np.float64]  # true road grade angle at current position
    lap_idx: NDArray[np.int64]


def _corner_shape(
    phase: NDArray[np.float64], corner_fracs: NDArray[np.float64], depth: float, width: float
) -> NDArray[np.float64]:
    """Speed multiplier in (1-depth, 1], dipping near each corner fraction of the lap."""
    shape = np.ones_like(phase)
    for frac in corner_fracs:
        d = np.abs(((phase - frac + 0.5) % 1.0) - 0.5)  # circular distance to corner
        shape -= depth * np.exp(-0.5 * (d / width) ** 2)
    return np.clip(shape, 1.0 - depth, 1.0)


def generate_speed_and_grade(
    duration_s: float,
    dt_s: float,
    rng: np.random.Generator,
    lap_length_m: float,
    v_cruise_mps: float,
    aggressiveness: float,
    n_corners: int = 4,
    n_hills: int = 3,
    hill_grade_amplitude: float = 0.03,
) -> DrivingTrace:
    """Generate one run's speed and grade traces.

    `aggressiveness` in roughly [0.5, 1.5]: scales corner-speed depth (higher
    aggressiveness = later, harder braking = deeper corner dips) and adds
    driver-noise variance on top of the deterministic shape.
    """
    n = int(round(duration_s / dt_s)) + 1
    t_s = (np.arange(n) * dt_s).astype(np.float64)

    nominal_lap_time_s = lap_length_m / v_cruise_mps
    phase = (t_s / nominal_lap_time_s) % 1.0

    corner_fracs = (np.arange(n_corners) + 0.5) / n_corners
    corner_depth = np.clip(0.25 + 0.15 * (aggressiveness - 1.0), 0.1, 0.6)
    shape = _corner_shape(phase, corner_fracs, depth=corner_depth, width=0.03)

    driver_noise = rng.normal(0.0, 0.03 * aggressiveness, size=n)
    # Low-pass filter the noise so acceleration stays physically smooth.
    alpha = dt_s / 3.0
    smoothed_noise = np.empty(n)
    acc = 0.0
    for i in range(n):
        acc = alpha * driver_noise[i] + (1 - alpha) * acc
        smoothed_noise[i] = acc

    v_mps = np.clip(v_cruise_mps * shape * (1.0 + smoothed_noise), 0.5, None)
    a_mps2 = np.gradient(v_mps, dt_s)

    s_m = np.concatenate([[0.0], np.cumsum((v_mps[:-1] + v_mps[1:]) / 2.0 * dt_s)])
    lap_idx = np.floor(s_m / lap_length_m).astype(np.int64)

    s_in_lap = s_m % lap_length_m
    hill_fracs = (np.arange(n_hills) + 0.5) / n_hills
    hill_wavelengths = lap_length_m / (np.arange(n_hills) + 1)
    grade_phase = 2.0 * np.pi * s_in_lap[:, None] / hill_wavelengths[None, :]
    hill_offsets = 2.0 * np.pi * hill_fracs[None, :]
    slope = (hill_grade_amplitude * np.sin(grade_phase + hill_offsets)).sum(axis=1)
    slope -= slope.mean()  # net-zero elevation change per lap on average
    theta_rad = np.arctan(slope)

    return DrivingTrace(
        t_s=t_s, v_mps=v_mps, a_mps2=a_mps2, s_m=s_m, theta_rad=theta_rad, lap_idx=lap_idx
    )
