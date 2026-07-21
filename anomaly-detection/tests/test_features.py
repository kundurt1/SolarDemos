"""Residual and thermal feature correctness."""

from __future__ import annotations

import numpy as np
import pandas as pd

from features.residuals import cross_sectional_residuals, max_abs_residual, sibling_median
from features.thermal import dT_dt
from features.windows import rolling_stats


def test_sibling_median_and_residual_zero_when_identical():
    df = pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [1.0, 2.0, 3.0], "c": [1.0, 2.0, 3.0]})
    med = sibling_median(df, ["a", "b", "c"])
    np.testing.assert_allclose(med.to_numpy(), [1.0, 2.0, 3.0])
    resid = cross_sectional_residuals(df, ["a", "b", "c"])
    assert (resid.to_numpy() == 0.0).all()


def test_residual_flags_diverging_sibling():
    df = pd.DataFrame({"a": [10.0, 10.0, 10.0], "b": [10.0, 10.0, 10.0], "c": [10.0, 12.0, 20.0]})
    resid = cross_sectional_residuals(df, ["a", "b", "c"])
    # c diverges upward; a and b (matching the median) should have ~zero residual.
    assert resid["c_resid"].iloc[-1] > 5.0
    assert resid["a_resid"].iloc[-1] == 0.0


def test_max_abs_residual_matches_manual_computation():
    df = pd.DataFrame({"a": [1.0, 1.0], "b": [1.0, 1.0], "c": [1.0, 5.0]})
    out = max_abs_residual(df, ["a", "b", "c"])
    # median at row 1 is 1.0, so residuals are [0, 0, 4] -> max abs = 4.0
    assert out.iloc[1] == 4.0


def test_dT_dt_matches_linear_ramp_slope():
    dt_s = 2.0
    temp = pd.Series([10.0, 12.0, 14.0, 16.0])  # slope = 1.0 degC/s at dt=2s per step
    rate = dT_dt(temp, dt_s)
    assert rate.iloc[0] == 0.0  # no history -> filled with 0
    np.testing.assert_allclose(rate.iloc[1:].to_numpy(), 1.0)


def test_rolling_mean_of_constant_series_is_constant():
    s = pd.Series([5.0] * 10)
    stats = rolling_stats(s, window=3, stats=("mean", "std"))
    np.testing.assert_allclose(stats["mean"].to_numpy(), 5.0)
    np.testing.assert_allclose(stats["std"].to_numpy(), 0.0)


def test_rolling_window_uses_only_trailing_history():
    # A single future spike must not affect the rolling mean at earlier timestamps.
    s = pd.Series([1.0, 1.0, 1.0, 1.0, 1.0])
    stats_before = rolling_stats(s, window=3, stats=("mean",))
    s2 = s.copy()
    s2.iloc[4] = 1000.0  # perturb only the last (future, relative to earlier rows) value
    stats_after = rolling_stats(s2, window=3, stats=("mean",))
    np.testing.assert_allclose(
        stats_before["mean"].to_numpy()[:4], stats_after["mean"].to_numpy()[:4]
    )
