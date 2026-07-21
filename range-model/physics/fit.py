"""Least-squares fit of the physics baseline's Cd*A, Crr, eta_motor on training
runs only (CLAUDE.md invariant #1: split by run). Aux/hotel load is treated as
a known constant (VehicleSpec.p_aux_w), not fit — see common/types.py.

Fits against actual SoC drop over sampled (t, t+H) windows at the same
horizons used downstream in eval (5/15/30/60 min), so the fit is optimized for
exactly the task the model will be judged on.

A caveat worth knowing before reading fitted Cd*A/Crr values literally: over
realistic driving-speed ranges, the v^3 drag term and the v rolling-resistance
term are strongly collinear (window-mean v and window-mean v^3 correlate
~0.99 here) — the classic reason real vehicle testing uses dedicated
coast-down runs at deliberately varied speed to separate them, which typical
lap driving doesn't provide. This fit can therefore land on a Cd*A/Crr pair
some distance from the generator's true values while still predicting SoC
drop accurately (tests/test_physics_fit_recovery.py checks predictive
accuracy on held-out runs, not individual-parameter recovery, for exactly
this reason).
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scipy.optimize import least_squares

from common.rundir import write_run_manifest
from common.splits import split_run_ids
from common.types import PhysicsParams, VehicleSpec
from common.windows import sample_windows
from physics.energy_model import predict_soc_drop
from sim.vehicle import DEFAULT_SPEC

FIT_HORIZONS_S = [300.0, 900.0, 1800.0, 3600.0]  # 5, 15, 30, 60 min
FIT_STRIDE_S = 120.0


def load_runs(data_dir: Path) -> dict[str, pd.DataFrame]:
    runs = {}
    for csv_path in sorted(data_dir.glob("run_*.csv")):
        df = pd.read_csv(csv_path)
        runs[str(df["run_id"].iloc[0])] = df
    if not runs:
        raise FileNotFoundError(f"No run_*.csv files found under {data_dir}")
    return runs


def fit_physics_params(
    train_runs: dict[str, pd.DataFrame], spec: VehicleSpec, seed: int = 0
) -> tuple[PhysicsParams, dict[str, float | int | bool]]:
    rng = np.random.default_rng(seed)
    windows = []
    for df in train_runs.values():
        windows.extend(sample_windows(df, FIT_HORIZONS_S, FIT_STRIDE_S, rng))
    if not windows:
        raise ValueError("No training windows available to fit physics parameters.")

    actual = np.array([w.soc0 - w.soc_h for w in windows], dtype=np.float64)

    def residuals(x: NDArray[np.float64]) -> NDArray[np.float64]:
        cda, crr, eta = x
        params = PhysicsParams(cda_m2=cda, crr=crr, eta_motor=eta)
        pred = np.array(
            [
                predict_soc_drop(
                    w.v_mps, w.a_mps2, w.theta_rad, w.irradiance_w_m2, w.dt_s, spec, params
                )
                for w in windows
            ],
            dtype=np.float64,
        )
        return pred - actual

    x0 = np.array([0.15, 0.006, 0.85])
    bounds = ([0.02, 0.001, 0.4], [1.0, 0.03, 0.999])
    result = least_squares(residuals, x0, bounds=bounds)
    fitted = PhysicsParams(
        cda_m2=float(result.x[0]),
        crr=float(result.x[1]),
        eta_motor=float(result.x[2]),
    )

    resid = residuals(result.x)
    fit_info = {
        "n_windows": len(windows),
        "n_runs": len(train_runs),
        "rmse_soc_drop": float(np.sqrt(np.mean(resid**2))),
        "mae_soc_drop": float(np.mean(np.abs(resid))),
        "cost": float(result.cost),
        "success": bool(result.success),
    }
    return fitted, fit_info


def main() -> None:
    parser = argparse.ArgumentParser(description="Fit the physics baseline's parameters.")
    parser.add_argument("--data", type=str, default="data/synthetic/")
    parser.add_argument("--out", type=str, default="out/params.json")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    runs = load_runs(Path(args.data))
    train_ids, cal_ids, test_ids = split_run_ids(list(runs.keys()))
    train_runs = {rid: runs[rid] for rid in train_ids}

    fitted, fit_info = fit_physics_params(train_runs, DEFAULT_SPEC, seed=args.seed)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "params": fitted.to_dict(),
        "vehicle_spec": asdict(DEFAULT_SPEC),
        "fit_info": fit_info,
        "split": {"train": train_ids, "cal": cal_ids, "test": test_ids},
    }
    out_path.write_text(json.dumps(payload, indent=2))

    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    write_run_manifest(out_path.parent / "runs" / f"fit_{ts}", config=vars(args), metrics=fit_info)

    print(f"Fitted physics params: {fitted.to_dict()}")
    print(f"Fit RMSE (SoC drop, fraction): {fit_info['rmse_soc_drop']:.5f}")
    print(f"Split — train: {len(train_ids)} runs, cal: {len(cal_ids)}, test: {len(test_ids)}")


if __name__ == "__main__":
    main()
