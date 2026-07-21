"""Sample (t, t+H) telemetry windows from a run's full trace.

Shared by physics/fit.py (fits baseline params against actual SoC drop over
these windows) and models/features.py (builds residual-model training rows
from the same windows) so both stages see identical, consistently-defined
horizons.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray


@dataclass(frozen=True)
class Window:
    run_id: str
    t0_s: float
    horizon_s: float
    dt_s: float
    v_mps: NDArray[np.float64]
    a_mps2: NDArray[np.float64]
    theta_rad: NDArray[np.float64]
    irradiance_w_m2: NDArray[np.float64]
    soc0: float
    soc_h: float
    t_pack0_k: float


def sample_windows(
    df: pd.DataFrame,
    horizons_s: list[float],
    stride_s: float,
    rng: np.random.Generator,
) -> list[Window]:
    """Slide a grid of start points across the run; emit one Window per (t0, horizon)."""
    t = df["t_s"].to_numpy()
    dt_s = float(t[1] - t[0])
    n = len(t)
    stride_steps = max(int(round(stride_s / dt_s)), 1)
    offset = int(rng.integers(0, stride_steps))

    v = df["v_mps"].to_numpy()
    a = df["a_mps2"].to_numpy()
    theta = df["theta_rad"].to_numpy()
    irr = df["irradiance_w_m2"].to_numpy()
    soc = df["soc"].to_numpy()
    t_pack = df["t_pack_k"].to_numpy()
    run_id = str(df["run_id"].iloc[0])

    windows = []
    for i0 in range(offset, n, stride_steps):
        for h in horizons_s:
            i1 = i0 + int(round(h / dt_s))
            if i1 >= n:
                continue
            windows.append(
                Window(
                    run_id=run_id,
                    t0_s=float(t[i0]),
                    horizon_s=h,
                    dt_s=dt_s,
                    v_mps=v[i0:i1],
                    a_mps2=a[i0:i1],
                    theta_rad=theta[i0:i1],
                    irradiance_w_m2=irr[i0:i1],
                    soc0=float(soc[i0]),
                    soc_h=float(soc[i1]),
                    t_pack0_k=float(t_pack[i0]),
                )
            )
    return windows
