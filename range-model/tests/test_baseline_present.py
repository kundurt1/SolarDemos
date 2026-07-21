"""The physics baseline is in every results table (CLAUDE.md invariant #3):
eval.metrics.per_horizon_metrics must always report physics_* columns
alongside ml_*, at every horizon, regardless of which one wins.
"""

from __future__ import annotations

import pandas as pd

from eval.metrics import per_horizon_metrics


def test_per_horizon_metrics_always_reports_physics_baseline() -> None:
    df = pd.DataFrame(
        {
            "horizon_s": [300.0, 300.0, 900.0, 900.0],
            "soc0": [0.90, 0.85, 0.80, 0.75],
            "actual_drop": [0.05, 0.06, 0.15, 0.17],
            "physics_pred_drop": [0.04, 0.07, 0.20, 0.10],  # sometimes worse, sometimes better
            "ml_pred_drop": [0.05, 0.055, 0.16, 0.16],
        }
    )
    out = per_horizon_metrics(df, "actual_drop", "physics_pred_drop", "ml_pred_drop")

    expected_cols = {"physics_mape_pct", "physics_mae_soc", "ml_mape_pct", "ml_mae_soc"}
    assert expected_cols.issubset(out.columns)
    assert len(out) == 2  # one row per horizon — never collapsed to a single number
    assert (out["physics_mape_pct"] > 0).all()
