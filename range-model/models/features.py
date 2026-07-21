"""Build residual-model training rows from sampled (t, t+H) windows.

Target = actual SoC drop - physics-predicted SoC drop over the window (i.e.
what the physics baseline missed). Features are deliberately *aggregates* of
the plan over the window (mean/max speed, total climb, distance, irradiance
stats) plus state at t (SoC, pack temperature) — not the raw v(t) trace. The
physics model already owns the v^3 drag relationship; handing the GBM plan
aggregates lets it learn *why* physics is wrong (driver aggressiveness, heat
buildup, cloud volatility) rather than re-deriving drag from scratch.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from common.types import PhysicsParams, VehicleSpec
from common.windows import Window
from physics.energy_model import predict_soc_drop

FEATURE_NAMES = [
    "horizon_s",
    "soc0",
    "t_pack0_k",
    "mean_v_mps",
    "max_v_mps",
    "mean_abs_a_mps2",
    "distance_m",
    "total_climb_m",
    "mean_irradiance_w_m2",
    "std_irradiance_w_m2",
]


def window_features(w: Window) -> dict[str, float]:
    distance_m = float(np.sum(w.v_mps) * w.dt_s)
    climb_component = np.clip(w.v_mps * np.sin(w.theta_rad), 0.0, None)
    total_climb_m = float(np.sum(climb_component) * w.dt_s)
    return {
        "horizon_s": w.horizon_s,
        "soc0": w.soc0,
        "t_pack0_k": w.t_pack0_k,
        "mean_v_mps": float(np.mean(w.v_mps)),
        "max_v_mps": float(np.max(w.v_mps)),
        "mean_abs_a_mps2": float(np.mean(np.abs(w.a_mps2))),
        "distance_m": distance_m,
        "total_climb_m": total_climb_m,
        "mean_irradiance_w_m2": float(np.mean(w.irradiance_w_m2)),
        "std_irradiance_w_m2": float(np.std(w.irradiance_w_m2)),
    }


def build_feature_table(
    windows: list[Window], spec: VehicleSpec, params: PhysicsParams
) -> pd.DataFrame:
    """One row per window: features + physics baseline prediction + actual + residual."""
    rows: list[dict[str, float | str]] = []
    for w in windows:
        feats = window_features(w)
        physics_pred_drop = predict_soc_drop(
            w.v_mps, w.a_mps2, w.theta_rad, w.irradiance_w_m2, w.dt_s, spec, params
        )
        actual_drop = w.soc0 - w.soc_h
        row: dict[str, float | str] = {**feats}
        row.update(
            {
                "run_id": w.run_id,
                "t0_s": w.t0_s,
                "physics_pred_drop": physics_pred_drop,
                "actual_drop": actual_drop,
                "residual": actual_drop - physics_pred_drop,
            }
        )
        rows.append(row)
    return pd.DataFrame(rows)
