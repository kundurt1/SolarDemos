"""Physical plausibility and reproducibility of the synthetic generator."""

from __future__ import annotations

import numpy as np

from data import faults as flt
from data.config import GeneratorConfig
from data.generator import simulate_run

TINY_CFG = GeneratorConfig(
    seed=0,
    n_runs=1,
    dt_s=1.0,
    duration_min_s=120.0,
    duration_max_s=120.0,
)
TINY_CFG.pack.n_cells = 4
TINY_CFG.array.n_strings = 2
# A 4-cell pack has a much lower nominal voltage than the real 32-cell config;
# scale the vehicle's power demand down to match, or the same driving profile
# would force unrealistically high current through this tiny pack.
TINY_CFG.vehicle.mass_kg = 5.0
TINY_CFG.vehicle.v_max_mps = 5.0


def test_shapes_and_columns():
    rng = np.random.default_rng(1)
    result = simulate_run("run_test", TINY_CFG, rng, fault_choice=None)
    df = result.df
    assert len(df) == 120
    for c in range(TINY_CFG.pack.n_cells):
        assert f"cell_temp_{c:02d}" in df.columns
        assert f"cell_voltage_{c:02d}" in df.columns
    for s in range(TINY_CFG.array.n_strings):
        assert f"mppt_current_{s:02d}" in df.columns
    assert "label" in df.columns and "event_id" in df.columns
    assert df["label"].dtype == bool


def test_deterministic_given_seed():
    rng1 = np.random.default_rng(42)
    rng2 = np.random.default_rng(42)
    df1 = simulate_run("a", TINY_CFG, rng1, fault_choice=None).df
    df2 = simulate_run("a", TINY_CFG, rng2, fault_choice=None).df
    for col in ["pack_current_a", "cell_temp_00", "cell_voltage_00"]:
        np.testing.assert_array_equal(df1[col].to_numpy(), df2[col].to_numpy())


def test_different_seeds_differ():
    rng1 = np.random.default_rng(1)
    rng2 = np.random.default_rng(2)
    df1 = simulate_run("a", TINY_CFG, rng1, fault_choice=None).df
    df2 = simulate_run("a", TINY_CFG, rng2, fault_choice=None).df
    assert not np.allclose(df1["pack_current_a"].to_numpy(), df2["pack_current_a"].to_numpy())


def test_temperature_stays_physically_plausible():
    rng = np.random.default_rng(3)
    df = simulate_run("a", TINY_CFG, rng, fault_choice=None).df
    temp_cols = [c for c in df.columns if c.startswith("cell_temp_")]
    # Cells shouldn't run away to absurd temperatures over a 2-minute nominal run,
    # and shouldn't sit far below ambient either.
    for c in temp_cols:
        assert df[c].min() > df["ambient_c"].min() - 5.0
        assert df[c].max() < df["ambient_c"].max() + 30.0


def test_current_tracks_driving_profile():
    rng = np.random.default_rng(4)
    df = simulate_run("a", TINY_CFG, rng, fault_choice=None).df
    # Current shouldn't be constant -- it should respond to the (varying) speed profile.
    assert df["pack_current_a"].std() > 0.5
    assert df["speed_mps"].std() > 0.0


def test_fault_injection_labels_some_rows():
    rng = np.random.default_rng(5)
    result = simulate_run("a", TINY_CFG, rng, fault_choice=flt.CELL_DIVERGENCE)
    assert result.df["label"].any()
    assert len(result.events) == 1
    assert result.events[0].fault_type == flt.CELL_DIVERGENCE
