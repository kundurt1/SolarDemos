"""Per-cell (or per-string) deviation from the pack/sibling median.

This is the key feature for this problem: a degrading cell or a dropped
string reveals itself as a *relative* deviation from its siblings at the
same instant, long before its absolute value looks unusual. Because the
comparison is cross-sectional -- computed from other channels at the *same*
timestamp -- it is causal by construction; no future timestep is ever
touched. Rolling statistics of the residual (via `features.windows`) are
still trailing-only, same as everywhere else in this package.
"""

from __future__ import annotations

import pandas as pd

from features.windows import rolling_stats


def sibling_median(df: pd.DataFrame, cols: list[str]) -> pd.Series:
    """Robust "expected value" at each timestamp: the median across siblings.

    Median (not mean) so that a single failing sibling doesn't drag the
    reference value toward itself -- that would shrink its own residual and
    mask exactly the failure we want to catch.
    """
    return df[cols].median(axis=1)


def cross_sectional_residuals(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """One residual column per input column: `{col}_resid = value - sibling_median`."""
    ref = sibling_median(df, cols)
    out = pd.DataFrame(index=df.index)
    for col in cols:
        out[f"{col}_resid"] = df[col] - ref
    return out


def add_residual_features(
    df: pd.DataFrame,
    cols: list[str],
    rolling_window: int | None = None,
) -> pd.DataFrame:
    """Cross-sectional residuals plus, optionally, their trailing rolling mean/std
    (captures a *slow drift* off the pack, not just an instantaneous blip).

    Returns only the new engineered columns (not a copy of `df`) -- built via
    one `pd.concat` rather than assigning columns one at a time, which
    otherwise fragments the frame across dozens of per-cell inserts.
    """
    resid = cross_sectional_residuals(df, cols)
    if rolling_window is None:
        return resid

    rolling_frames = []
    for col in resid.columns:
        stats = rolling_stats(resid[col], rolling_window, stats=("mean", "std"))
        rolling_frames.append(
            pd.DataFrame(
                {f"{col}_roll{rolling_window}_{stat}": values for stat, values in stats.items()}
            )
        )
    return pd.concat([resid, *rolling_frames], axis=1)


def max_abs_residual(df: pd.DataFrame, cols: list[str]) -> pd.Series:
    """Worst-case per-row residual magnitude across all siblings -- used directly
    by the fixed-threshold baseline.
    """
    ref = sibling_median(df, cols)
    resid = df[cols].sub(ref, axis=0)
    return resid.abs().max(axis=1)
