"""Multi-horizon rollout: combine the physics baseline, the residual GBM
correction, and conformal intervals into one predictions table spanning all
evaluated horizons. eval/report.py leads with the error-vs-horizon curve built
from this table — CLAUDE.md invariant #2: report the *curve*, not one number.
"""

from __future__ import annotations

import pandas as pd

from models.conformal import apply_intervals
from models.residual_gbm import ResidualGBM


def rollout_predictions(
    feature_df: pd.DataFrame, gbm: ResidualGBM, quantiles: dict[float, float]
) -> pd.DataFrame:
    """Given a feature table (physics_pred_drop + actual_drop already computed),
    add the residual-corrected ML prediction and its conformal interval."""
    out = feature_df.copy()
    out["residual_pred"] = gbm.predict_residual(feature_df)
    out["ml_pred_drop"] = out["physics_pred_drop"] + out["residual_pred"]
    out = apply_intervals(out, "ml_pred_drop", quantiles)
    return out
