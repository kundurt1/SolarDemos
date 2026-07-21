"""python -m models.train --model residual_gbm

Loads synthetic telemetry + the fitted physics baseline (physics/fit.py's
output), builds windowed features on the train split, trains the residual
GBM, calibrates split-conformal intervals on the calibration split, and
persists the model + calibration + a run manifest (config, metrics, git SHA).

Must be run after `python -m physics.fit` — this reuses its train/cal/test
split (out/params.json) so the physics fit and the residual model never see
data from the same runs differently (CLAUDE.md invariant #1).
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from common.rundir import write_run_manifest
from common.types import PhysicsParams
from common.windows import Window, sample_windows
from models.conformal import conformal_quantiles
from models.features import build_feature_table
from models.residual_gbm import ResidualGBM
from physics.fit import FIT_HORIZONS_S, FIT_STRIDE_S, load_runs
from sim.vehicle import DEFAULT_SPEC


def _windows_for(runs: dict, run_ids: list[str], rng: np.random.Generator) -> list[Window]:
    windows: list[Window] = []
    for rid in run_ids:
        windows.extend(sample_windows(runs[rid], FIT_HORIZONS_S, FIT_STRIDE_S, rng))
    return windows


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the residual model on physics leftovers.")
    parser.add_argument("--model", choices=["residual_gbm"], default="residual_gbm")
    parser.add_argument("--data", type=str, default="data/synthetic/")
    parser.add_argument("--params", type=str, default="out/params.json")
    parser.add_argument("--out", type=str, default="out/")
    parser.add_argument("--coverage", type=float, default=0.9)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    params_payload = json.loads(Path(args.params).read_text())
    physics_params = PhysicsParams.from_dict(params_payload["params"])
    train_ids = params_payload["split"]["train"]
    cal_ids = params_payload["split"]["cal"]

    runs = load_runs(Path(args.data))
    rng = np.random.default_rng(args.seed)

    train_windows = _windows_for(runs, train_ids, rng)
    cal_windows = _windows_for(runs, cal_ids, rng)

    train_df = build_feature_table(train_windows, DEFAULT_SPEC, physics_params)
    cal_df = build_feature_table(cal_windows, DEFAULT_SPEC, physics_params)

    gbm = ResidualGBM(random_state=args.seed).fit(train_df)

    cal_pred = cal_df.assign(residual_pred=gbm.predict_residual(cal_df))
    cal_pred["ml_pred_drop"] = cal_pred["physics_pred_drop"] + cal_pred["residual_pred"]
    quantiles = conformal_quantiles(cal_pred, "ml_pred_drop", "actual_drop", coverage=args.coverage)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    gbm.save(out_dir / "residual_gbm.joblib")
    (out_dir / "conformal_quantiles.json").write_text(
        json.dumps({str(k): v for k, v in quantiles.items()}, indent=2)
    )

    metrics = {
        "train_windows": len(train_df),
        "cal_windows": len(cal_df),
        "coverage_target": args.coverage,
        "conformal_quantiles": {str(k): v for k, v in quantiles.items()},
    }
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    write_run_manifest(out_dir / "runs" / f"train_{ts}", config=vars(args), metrics=metrics)

    print(f"Trained {args.model} on {len(train_df)} windows; calibrated on {len(cal_df)} windows.")
    print(f"Conformal half-widths (SoC fraction) by horizon: {quantiles}")


if __name__ == "__main__":
    main()
