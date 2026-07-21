"""Shared fixtures. `synthetic_runs` generates a small, fast dataset once per
session — coarser dt and shorter duration than the real pipeline (which uses
--dt-s 1.0 --duration-s 5400), but the same generator, so every invariant
tested against it is representative of the real pipeline's behavior.
"""

from __future__ import annotations

import pandas as pd
import pytest

from sim.vehicle import sample_run_configs, simulate_run


@pytest.fixture(scope="session")
def synthetic_runs() -> dict[str, pd.DataFrame]:
    configs = sample_run_configs(n_runs=15, seed=42, duration_s=1800.0, dt_s=2.0)
    return {c.run_id: simulate_run(c) for c in configs}
