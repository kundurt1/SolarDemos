"""Thermal-channel features: dT/dt, cell-vs-pack gradient, rolling thermal residual.

`pandas.Series.diff()` is a *backward* difference (`x[t] - x[t-1]`) -- causal.
We never use `.diff(-1)` or any forward-looking shift in this module.
"""

from __future__ import annotations

import pandas as pd

from features.residuals import add_residual_features
from features.windows import rolling_stats


def dT_dt(temp: pd.Series, dt_s: float) -> pd.Series:
    """Backward-difference temperature rate of change, in deg C / s."""
    return temp.diff().fillna(0.0) / dt_s


def add_thermal_features(
    df: pd.DataFrame,
    cell_temp_cols: list[str],
    dt_s: float,
    rolling_window: int = 60,
) -> pd.DataFrame:
    """For each cell temperature column, returns:
      - `{col}_dTdt`             : instantaneous cooling/heating rate
      - `{col}_resid`            : deviation from the pack median temp (causal, cross-sectional)
      - `{col}_resid_roll*_mean` : trailing rolling mean of that residual (captures slow drift)
      - `{col}_resid_roll*_std`  : trailing rolling std of that residual
      - `{col}_dTdt_roll*_mean`  : smoothed heating rate (raw dT/dt is noisy at 1 Hz)

    Built via `pd.concat` rather than one column assignment per cell, which
    otherwise fragments the frame.
    """
    resid_features = add_residual_features(df, cell_temp_cols, rolling_window=rolling_window)
    dtdt_frames = []
    for col in cell_temp_cols:
        rate = dT_dt(df[col], dt_s)
        stats = rolling_stats(rate, rolling_window, stats=("mean",))
        dtdt_frames.append(
            pd.DataFrame(
                {
                    f"{col}_dTdt": rate,
                    f"{col}_dTdt_roll{rolling_window}_mean": stats["mean"],
                }
            )
        )
    return pd.concat([resid_features, *dtdt_frames], axis=1)
