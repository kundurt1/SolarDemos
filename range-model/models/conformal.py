"""Split conformal prediction intervals, calibrated per horizon.

Distribution-free: no assumption on the residual's error distribution beyond
exchangeability within a horizon group. Calibrated on a held-out calibration
split (never seen by the GBM during training), so the resulting interval has
a finite-sample marginal coverage guarantee at each horizon independently —
exactly what CLAUDE.md invariant #5 asks for ("prediction intervals, not just
point estimates").
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def conformal_quantiles(
    cal_df: pd.DataFrame, predicted_col: str, actual_col: str, coverage: float = 0.9
) -> dict[float, float]:
    """Per-horizon half-widths: the (n+1)*coverage / n quantile of |actual - predicted|."""
    quantiles: dict[float, float] = {}
    for h_raw, group in cal_df.groupby("horizon_s"):
        h = float(h_raw)  # type: ignore[arg-type]
        scores = np.abs(group[actual_col].to_numpy() - group[predicted_col].to_numpy())
        n = len(scores)
        if n == 0:
            continue
        level = min(np.ceil((n + 1) * coverage) / n, 1.0)
        quantiles[h] = float(np.quantile(scores, level, method="higher"))
    return quantiles


def apply_intervals(
    df: pd.DataFrame, predicted_col: str, quantiles: dict[float, float]
) -> pd.DataFrame:
    """Attach [lower, upper] conformal intervals, keyed by each row's horizon_s."""
    out = df.copy()
    half_width = out["horizon_s"].map(quantiles)
    if half_width.isna().any():
        missing = sorted(out.loc[half_width.isna(), "horizon_s"].unique())
        raise KeyError(f"No conformal quantile calibrated for horizon(s): {missing}")
    out["interval_half_width"] = half_width
    out["lower"] = out[predicted_col] - half_width
    out["upper"] = out[predicted_col] + half_width
    return out
