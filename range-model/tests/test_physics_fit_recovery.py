"""Physics fit quality (CLAUDE.md, "Invariant tests worth writing").

Note on identifiability: Cd*A (the v^3 term) and Crr (the v term) are
strongly collinear over the realistic driving-speed ranges this project's
lap-based profiles produce (correlation ~0.99 between window-mean v and
window-mean v^3) — real vehicle testing separates them with dedicated
coast-down runs at deliberately varied speed, independent of load, which nothing
here attempts. So this test does *not* require recovering the individual
generator parameters (a fit can land far from the true Cd*A/Crr individually
while still predicting SoC drop accurately — see physics/fit.py's docstring).
It checks what actually matters for "strong baseline": (a) the fit converges
to physically sane, positive values, and (b) it predicts SoC drop accurately
on *held-out* runs (the calibration split, never seen during fitting).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from common.splits import split_run_ids
from common.windows import sample_windows
from physics.energy_model import predict_soc_drop
from physics.fit import FIT_HORIZONS_S, FIT_STRIDE_S, fit_physics_params
from sim.vehicle import DEFAULT_SPEC


def test_fit_produces_accurate_and_physically_sane_baseline(
    synthetic_runs: dict[str, pd.DataFrame],
) -> None:
    train_ids, cal_ids, _ = split_run_ids(list(synthetic_runs.keys()), seed=1234)
    train_runs = {rid: synthetic_runs[rid] for rid in train_ids}

    fitted, info = fit_physics_params(train_runs, DEFAULT_SPEC, seed=0)
    assert info["success"]
    assert fitted.cda_m2 > 0
    assert fitted.crr > 0
    assert 0.0 < fitted.eta_motor <= 1.0

    rng = np.random.default_rng(1)
    cal_windows = []
    for rid in cal_ids:
        cal_windows.extend(sample_windows(synthetic_runs[rid], FIT_HORIZONS_S, FIT_STRIDE_S, rng))
    actual = np.array([w.soc0 - w.soc_h for w in cal_windows])
    predicted = np.array(
        [
            predict_soc_drop(
                w.v_mps, w.a_mps2, w.theta_rad, w.irradiance_w_m2, w.dt_s, DEFAULT_SPEC, fitted
            )
            for w in cal_windows
        ]
    )
    mae = float(np.mean(np.abs(actual - predicted)))
    mean_abs_actual = float(np.mean(np.abs(actual)))

    # A "strong baseline" means it explains most of the held-out SoC-drop
    # variation, not that its individual coefficients match the generator.
    assert mae / mean_abs_actual < 0.4, (
        f"held-out MAE ({mae:.5f}) is too large relative to typical SoC drop "
        f"({mean_abs_actual:.5f}) for this to be called a strong baseline"
    )
