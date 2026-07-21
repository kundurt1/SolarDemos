"""Invariant: no feature may use data from after the prediction timestamp.

Verified two ways: (1) behaviorally -- perturbing rows at/after some cutoff
must not change any engineered feature value at a row strictly before the
cutoff; (2) structurally -- `features.windows` must never call `.rolling`
with `center=True`, which is the one-line change that would silently break
causality.
"""

from __future__ import annotations

import inspect

import numpy as np

from data.config import GeneratorConfig
from data.generator import simulate_run
from features import windows as windows_mod
from features.pipeline import build_features_for_run, feature_columns

TINY_CFG = GeneratorConfig(seed=0, n_runs=1, dt_s=1.0, duration_min_s=300.0, duration_max_s=300.0)
TINY_CFG.pack.n_cells = 4
TINY_CFG.array.n_strings = 2
TINY_CFG.vehicle.mass_kg = 5.0
TINY_CFG.vehicle.v_max_mps = 5.0


def test_windows_module_never_centers_rolling():
    bad_flag = "center" + "=" + "True"  # split so this file's own docstrings don't self-trigger
    src = inspect.getsource(windows_mod.rolling_stats) + inspect.getsource(windows_mod.add_rolling_features)
    assert bad_flag not in src


def test_feature_pipeline_is_causal_under_future_perturbation():
    rng = np.random.default_rng(7)
    df = simulate_run("run_causal", TINY_CFG, rng, fault_choice=None).df
    dt_s = TINY_CFG.dt_s

    feat_a = build_features_for_run(df, dt_s)

    cutoff = 200
    df_b = df.copy()
    numeric_cols = [c for c in df_b.columns if c not in ("t_s", "label", "event_id")]
    perturb_rng = np.random.default_rng(99)
    for col in numeric_cols:
        df_b.loc[cutoff:, col] = df_b.loc[cutoff:, col] + perturb_rng.normal(0, 1000, len(df_b) - cutoff)

    feat_b = build_features_for_run(df_b, dt_s)

    cols = feature_columns(feat_a)
    before = feat_a.loc[: cutoff - 1, cols].to_numpy()
    after = feat_b.loc[: cutoff - 1, cols].to_numpy()
    np.testing.assert_array_equal(
        before, after, err_msg="a feature before the cutoff changed when only future rows were perturbed"
    )


def test_feature_pipeline_causal_under_truncation():
    """Truncating the run after some row shouldn't change any feature at or
    before that row -- a stronger version of the perturbation test above,
    since truncation also removes any possibility of a rolling window peeking
    past the end of the available (at prediction time) data.
    """
    rng = np.random.default_rng(11)
    df = simulate_run("run_causal2", TINY_CFG, rng, fault_choice=None).df
    dt_s = TINY_CFG.dt_s

    full_feat = build_features_for_run(df, dt_s)

    cutoff = 150
    truncated = df.iloc[: cutoff + 1].reset_index(drop=True)
    truncated_feat = build_features_for_run(truncated, dt_s)

    cols = feature_columns(full_feat)
    np.testing.assert_allclose(
        full_feat.loc[:cutoff, cols].to_numpy(),
        truncated_feat.loc[:cutoff, cols].to_numpy(),
        rtol=1e-10,
        atol=1e-10,
    )
