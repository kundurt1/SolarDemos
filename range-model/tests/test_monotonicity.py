"""Monotonicity: holding route and weather fixed, higher average speed must
mean higher energy per lap. If the model violates that, it learned noise
(CLAUDE.md, "Invariant tests worth writing").
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from common.types import RunConfig
from sim.vehicle import DEFAULT_GEN_PARAMS, DEFAULT_SPEC, simulate_run


def _mean_energy_per_lap_j(df: pd.DataFrame, dt_s: float) -> float:
    energies = []
    for _, lap_df in df.groupby("lap_idx"):
        if len(lap_df) < 2:
            continue
        energies.append(float(np.sum(lap_df["p_pack_net_w"].to_numpy()[:-1]) * dt_s))
    assert len(energies) >= 2, "test needs at least two completed laps to compare"
    return float(np.mean(energies))


def test_higher_speed_increases_energy_per_lap() -> None:
    base: dict[str, Any] = dict(
        seed=11,
        duration_s=1200.0,
        dt_s=1.0,
        lap_length_m=4000.0,
        aggressiveness=1.0,
        hour_of_day_start=11.0,
        ambient_temp_k=298.15,
    )
    low = RunConfig(run_id="low_speed", v_cruise_mps=8.0, **base)
    high = RunConfig(run_id="high_speed", v_cruise_mps=16.0, **base)

    df_low = simulate_run(low, spec=DEFAULT_SPEC, gen=DEFAULT_GEN_PARAMS)
    df_high = simulate_run(high, spec=DEFAULT_SPEC, gen=DEFAULT_GEN_PARAMS)

    energy_low = _mean_energy_per_lap_j(df_low, low.dt_s)
    energy_high = _mean_energy_per_lap_j(df_high, high.dt_s)

    assert energy_high > energy_low
