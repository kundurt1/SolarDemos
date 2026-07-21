"""MAPE on SoC @ each horizon; calibration (empirical interval coverage vs.
nominal, mean interval width). CLAUDE.md invariant #2: report the error curve
across horizons, not a single number — `per_horizon_metrics` always groups by
horizon and every caller iterates the full result.

MAPE is computed on the *absolute* SoC(t+H) level (soc0 - predicted_drop),
not on the drop itself: a 5-minute window's SoC drop can be near zero (a
descent + good solar can net out to ~0), which would make a drop-relative
MAPE meaningless (dividing by ~0). SoC(t+H) itself is bounded well away from
zero in practice, so it's the denominator CLAUDE.md's "MAPE on SoC" actually
means. MAE, by contrast, is identical whether computed on the drop or on the
absolute level (a difference of differences), so it's computed on the drop
directly for simplicity.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.typing import NDArray


def mape(actual: NDArray[np.float64], predicted: NDArray[np.float64], eps: float = 1e-3) -> float:
    """Mean absolute percentage error, in percent. `eps` guards near-zero SoC drops."""
    denom = np.maximum(np.abs(actual), eps)
    return float(np.mean(np.abs(actual - predicted) / denom) * 100.0)


def mae(actual: NDArray[np.float64], predicted: NDArray[np.float64]) -> float:
    """Mean absolute error, in SoC fraction."""
    return float(np.mean(np.abs(actual - predicted)))


def per_horizon_metrics(
    df: pd.DataFrame,
    actual_col: str,
    physics_col: str,
    ml_col: str,
    soc0_col: str = "soc0",
) -> pd.DataFrame:
    """Physics-baseline vs. residual-model MAPE/MAE at every horizon present in `df`.

    `actual_col`/`physics_col`/`ml_col` are SoC-*drop* columns; `soc0_col` is
    the SoC at the start of the window, used to convert to absolute SoC(t+H)
    for MAPE's denominator (see module docstring).
    """
    rows = []
    for h_raw, group in df.groupby("horizon_s"):
        h = float(h_raw)  # type: ignore[arg-type]
        soc0 = group[soc0_col].to_numpy()
        actual_drop = group[actual_col].to_numpy()
        physics_drop = group[physics_col].to_numpy()
        ml_drop = group[ml_col].to_numpy()
        actual_soc_h = soc0 - actual_drop
        rows.append(
            {
                "horizon_s": h,
                "horizon_min": h / 60.0,
                "n": len(group),
                "physics_mape_pct": mape(actual_soc_h, soc0 - physics_drop),
                "physics_mae_soc": mae(actual_drop, physics_drop),
                "ml_mape_pct": mape(actual_soc_h, soc0 - ml_drop),
                "ml_mae_soc": mae(actual_drop, ml_drop),
            }
        )
    return pd.DataFrame(rows)


def interval_calibration(
    df: pd.DataFrame, actual_col: str, lower_col: str, upper_col: str
) -> pd.DataFrame:
    """Empirical coverage and mean width of the prediction interval, per horizon."""
    rows = []
    for h_raw, group in df.groupby("horizon_s"):
        h = float(h_raw)  # type: ignore[arg-type]
        actual = group[actual_col].to_numpy()
        lower = group[lower_col].to_numpy()
        upper = group[upper_col].to_numpy()
        covered = (actual >= lower) & (actual <= upper)
        rows.append(
            {
                "horizon_s": h,
                "horizon_min": h / 60.0,
                "empirical_coverage": float(np.mean(covered)),
                "mean_interval_width_soc": float(np.mean(upper - lower)),
            }
        )
    return pd.DataFrame(rows)
