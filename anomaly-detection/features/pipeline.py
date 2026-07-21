"""Assemble a run's causal feature matrix.

Each run is processed independently -- rolling windows must never see across
a run boundary, so `build_dataset_features` computes every run's features
before concatenating, rather than concatenating raw signals first.
"""

from __future__ import annotations

import re

import pandas as pd

from data.loaders import Dataset
from features import residuals as residuals_mod
from features import thermal as thermal_mod
from features import windows as windows_mod

DEFAULT_ROLLING_WINDOW_SAMPLES = 60

NON_FEATURE_COLS = {"t_s", "label", "event_id", "run_id"}


def _select_cols(df: pd.DataFrame, prefix: str) -> list[str]:
    pattern = re.compile(rf"^{re.escape(prefix)}\d+$")
    return sorted(c for c in df.columns if pattern.match(c))


def build_features_for_run(
    df: pd.DataFrame,
    dt_s: float,
    rolling_window_samples: int = DEFAULT_ROLLING_WINDOW_SAMPLES,
) -> pd.DataFrame:
    """Build the full causal feature frame for one run's raw telemetry.

    Returns one row per timestamp with: raw pack-level signals, rolling
    pack-current stats, per-cell thermal features (dT/dt, residual-from-pack,
    rolling residual), per-cell voltage residuals, per-string current
    residuals, and a few summary scalars (worst-case residual/derivative
    across siblings) that the fixed-threshold baseline uses directly.
    """
    cell_temp_cols = _select_cols(df, "cell_temp_")
    cell_voltage_cols = _select_cols(df, "cell_voltage_")
    mppt_cols = _select_cols(df, "mppt_current_")
    w = rolling_window_samples

    base_cols = [
        "t_s", "label", "event_id",
        "pack_current_a", "pack_voltage_v", "ambient_c", "speed_mps",
    ]
    base = df[base_cols]

    stats = ("mean", "std", "max")
    pack_roll_cols = [f"pack_current_a_roll{w}_{stat}" for stat in stats]
    pack_roll = windows_mod.add_rolling_features(df, ["pack_current_a"], w, stats=stats)
    pack_roll = pack_roll[pack_roll_cols].rename(columns=lambda c: c.replace(f"roll{w}", "roll"))

    thermal = thermal_mod.add_thermal_features(df, cell_temp_cols, dt_s, rolling_window=w)
    volt = residuals_mod.add_residual_features(df, cell_voltage_cols, rolling_window=w)
    mppt = residuals_mod.add_residual_features(df, mppt_cols, rolling_window=w)

    dTdt_cols = [f"{c}_dTdt" for c in cell_temp_cols]
    summary = pd.DataFrame(
        {
            "max_abs_temp_resid": residuals_mod.max_abs_residual(df, cell_temp_cols),
            "max_abs_voltage_resid": residuals_mod.max_abs_residual(df, cell_voltage_cols),
            "max_abs_mppt_resid": residuals_mod.max_abs_residual(df, mppt_cols),
            "max_abs_dTdt": thermal[dTdt_cols].abs().max(axis=1),
        }
    )

    # Raw per-channel values, carried through alongside the engineered features.
    # `models.residual_model` needs these as regression targets; `models.tcn`
    # and `models.isolation_forest` are free to use them as extra inputs too.
    raw_cols = [*cell_temp_cols, *cell_voltage_cols, *mppt_cols]

    # One concat assembles the whole frame -- avoids fragmenting it across
    # dozens of individual column assignments.
    return pd.concat([base, pack_roll, thermal, volt, mppt, summary, df[raw_cols]], axis=1)


def build_dataset_features(
    dataset: Dataset,
    run_ids: list[str],
    rolling_window_samples: int = DEFAULT_ROLLING_WINDOW_SAMPLES,
) -> pd.DataFrame:
    """Build and concatenate features across multiple runs, each computed
    independently so no rolling window crosses a run boundary.
    """
    frames = []
    for rid in run_ids:
        df = dataset.runs[rid]
        dt_s = dataset.dt_s_for(rid)
        feat = build_features_for_run(df, dt_s, rolling_window_samples)
        # Assigned via concat (not `feat["run_id"] = rid`) to avoid re-fragmenting
        # a frame that was just assembled from several concatenated pieces.
        feat = pd.concat([feat, pd.Series(rid, index=feat.index, name="run_id")], axis=1)
        frames.append(feat)
    return pd.concat(frames, ignore_index=True)


def feature_columns(df: pd.DataFrame) -> list[str]:
    """Numeric feature columns (excludes bookkeeping columns)."""
    return [c for c in df.columns if c not in NON_FEATURE_COLS]
