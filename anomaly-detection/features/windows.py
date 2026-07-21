"""Backward-only rolling-window aggregates.

`pandas.Series.rolling` is trailing (right-aligned) by default -- window
`[t - w + 1, t]` -- which is exactly the causal behavior this project
requires (invariant: no feature may see data from after the prediction
timestamp). We never pass `center=True` anywhere in this module; that is the
one line that would silently break causality, so `test_causal.py` asserts
against it directly.
"""

from __future__ import annotations

import pandas as pd

DEFAULT_STATS = ("mean", "std", "min", "max")


def rolling_stats(
    series: pd.Series,
    window: int,
    stats: tuple[str, ...] = DEFAULT_STATS,
    min_periods: int = 1,
) -> dict[str, pd.Series]:
    """Trailing rolling aggregates of `series` over `window` samples.

    `min_periods=1` means early rows (before a full window is available) get
    a value computed from however much history exists rather than NaN -- runs
    start mid-telemetry in real life too, and downstream models should not
    have to special-case the first `window` rows of every run.
    """
    roll = series.rolling(window=window, min_periods=min_periods, center=False)
    out: dict[str, pd.Series] = {}
    for stat in stats:
        if stat == "mean":
            out["mean"] = roll.mean()
        elif stat == "std":
            out["std"] = roll.std().fillna(0.0)
        elif stat == "min":
            out["min"] = roll.min()
        elif stat == "max":
            out["max"] = roll.max()
        elif stat == "last":
            out["last"] = series
        else:
            raise ValueError(f"unknown rolling stat {stat!r}")
    return out


def add_rolling_features(
    df: pd.DataFrame,
    columns: list[str],
    window_samples: int,
    stats: tuple[str, ...] = DEFAULT_STATS,
    suffix: str | None = None,
) -> pd.DataFrame:
    """Return a new DataFrame with `{col}_roll{suffix or window}_{stat}` columns
    appended for each column in `columns`. Does not mutate `df`.
    """
    tag = suffix if suffix is not None else str(window_samples)
    out = df.copy()
    for col in columns:
        stats_dict = rolling_stats(df[col], window_samples, stats)
        for stat, values in stats_dict.items():
            out[f"{col}_roll{tag}_{stat}"] = values
    return out
