"""SoC-error -> laps-of-uncertainty translation.

CLAUDE.md invariant #4: "±X% SoC at 30 min => ±Y laps of uncertainty" is the
reason anyone built this — a strategist plans a charging stop against laps,
not raw SoC percent. This module converts a SoC prediction-interval half-width
into a ± lap count using the average energy consumed per completed lap,
estimated directly from telemetry (not from the physics baseline, so the
translation itself doesn't inherit the baseline's bias).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def soc_drop_per_lap(telemetry_df: pd.DataFrame) -> float:
    """Average SoC consumed per completed lap.

    `telemetry_df` is raw per-timestep telemetry (as produced by
    sim.vehicle.simulate_run) concatenated across one or more runs — columns
    run_id, lap_idx, soc — NOT the windowed feature table.
    """
    drops = []
    for _, run_df in telemetry_df.groupby("run_id"):
        for _, lap_df in run_df.groupby("lap_idx"):
            if len(lap_df) < 2:
                continue
            drops.append(lap_df["soc"].iloc[0] - lap_df["soc"].iloc[-1])
    if not drops:
        raise ValueError("No complete laps found in telemetry_df to estimate SoC-per-lap.")
    return float(np.mean(drops))


def laps_of_uncertainty(interval_half_width_soc: float, soc_per_lap: float) -> float:
    """± laps until a charging stop is required, given a SoC uncertainty half-width."""
    if soc_per_lap <= 0:
        raise ValueError("soc_per_lap must be positive.")
    return interval_half_width_soc / soc_per_lap


def laps_table(telemetry_df: pd.DataFrame, interval_df: pd.DataFrame) -> pd.DataFrame:
    """Add a laps-of-uncertainty column to eval.metrics.interval_calibration's output."""
    soc_per_lap = soc_drop_per_lap(telemetry_df)
    out = interval_df.copy()
    out["soc_per_lap"] = soc_per_lap
    out["laps_of_uncertainty"] = out["mean_interval_width_soc"].apply(
        lambda width: laps_of_uncertainty(width / 2.0, soc_per_lap)
    )
    return out
