"""Conformal coverage ~= nominal on the test split (CLAUDE.md invariant #5 and
"Invariant tests worth writing"). Split conformal's guarantee is a marginal
one in expectation; with a small synthetic test set this is a sanity floor
against gross miscalibration, not an exact statistical test.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from common.splits import split_run_ids
from common.windows import Window, sample_windows
from models.conformal import apply_intervals, conformal_quantiles
from models.features import build_feature_table
from models.residual_gbm import ResidualGBM
from physics.fit import fit_physics_params
from sim.vehicle import DEFAULT_SPEC

_HORIZONS_S = [300.0, 900.0]
_STRIDE_S = 60.0


def _windows_for(
    runs: dict[str, pd.DataFrame], run_ids: list[str], rng: np.random.Generator
) -> list[Window]:
    windows: list[Window] = []
    for rid in run_ids:
        windows.extend(sample_windows(runs[rid], _HORIZONS_S, _STRIDE_S, rng))
    return windows


def test_conformal_intervals_achieve_reasonable_coverage(
    synthetic_runs: dict[str, pd.DataFrame],
) -> None:
    run_ids = list(synthetic_runs.keys())
    train_ids, cal_ids, test_ids = split_run_ids(run_ids, seed=1234)
    train_runs = {rid: synthetic_runs[rid] for rid in train_ids}

    physics_params, _ = fit_physics_params(train_runs, DEFAULT_SPEC, seed=0)

    rng = np.random.default_rng(0)
    train_df = build_feature_table(
        _windows_for(synthetic_runs, train_ids, rng), DEFAULT_SPEC, physics_params
    )
    cal_df = build_feature_table(
        _windows_for(synthetic_runs, cal_ids, rng), DEFAULT_SPEC, physics_params
    )
    test_df = build_feature_table(
        _windows_for(synthetic_runs, test_ids, rng), DEFAULT_SPEC, physics_params
    )

    gbm = ResidualGBM(random_state=0, n_estimators=100).fit(train_df)

    cal_pred = cal_df.assign(residual_pred=gbm.predict_residual(cal_df))
    cal_pred["ml_pred_drop"] = cal_pred["physics_pred_drop"] + cal_pred["residual_pred"]
    quantiles = conformal_quantiles(cal_pred, "ml_pred_drop", "actual_drop", coverage=0.9)

    test_pred = test_df.assign(residual_pred=gbm.predict_residual(test_df))
    test_pred["ml_pred_drop"] = test_pred["physics_pred_drop"] + test_pred["residual_pred"]
    test_pred = apply_intervals(test_pred, "ml_pred_drop", quantiles)

    lower_ok = test_pred["actual_drop"] >= test_pred["lower"]
    upper_ok = test_pred["actual_drop"] <= test_pred["upper"]
    coverage = float((lower_ok & upper_ok).mean())

    assert coverage >= 0.6, f"empirical coverage {coverage:.2f} is far below the 90% target"
