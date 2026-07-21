"""Train one anomaly model and write a reproducible run directory.

Every run writes `runs/<name>/{config.yaml,metrics.json,model.<ext>}` --
config, metrics, and a git SHA, so no number in this repo is unreproducible.
The authoritative cross-model comparison (baseline vs. every model, on the
held-out test runs) lives in `eval.report`; this script's val-split metrics
are a quick per-experiment sanity check, not the headline result.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import yaml

from data.loaders import load_dataset, split_by_run
from eval.metrics import pr_auc, recall_at_fpr
from features.pipeline import build_dataset_features, feature_columns
from models.config import TrainConfig
from models.registry import MODEL_FILE_EXT, build_model

VAL_FPR_BUDGET = 0.01


def git_sha() -> str:
    try:
        return (
            subprocess.check_output(["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL)
            .decode()
            .strip()
        )
    except Exception:
        return "nogit"


def run_training(cfg: TrainConfig) -> Path:
    dataset = load_dataset(cfg.data_dir)
    train_ids, val_ids, _test_ids = split_by_run(
        dataset, cfg.train_frac, cfg.val_frac, cfg.split_seed
    )

    train_df = build_dataset_features(dataset, train_ids, cfg.rolling_window_samples)
    val_df = build_dataset_features(dataset, val_ids, cfg.rolling_window_samples)
    cols = feature_columns(train_df)

    model = build_model(cfg.model, cfg.params)
    model.fit(train_df, cols)
    val_scores = model.score(val_df, cols)

    n_val_pos = int(val_df["label"].sum())
    metrics = {
        "val_pr_auc": pr_auc(val_df["label"].to_numpy(), val_scores),
        "val_recall_at_fpr": recall_at_fpr(val_df["label"].to_numpy(), val_scores, VAL_FPR_BUDGET),
        "val_fpr_budget": VAL_FPR_BUDGET,
        "n_train_rows": len(train_df),
        "n_val_rows": len(val_df),
        "n_val_positive_rows": n_val_pos,
        "n_train_runs": len(train_ids),
        "n_val_runs": len(val_ids),
        "git_sha": git_sha(),
    }

    run_name = cfg.run_name or cfg.model
    run_dir = Path(cfg.runs_dir) / run_name
    run_dir.mkdir(parents=True, exist_ok=True)

    with open(run_dir / "config.yaml", "w") as f:
        yaml.safe_dump(cfg.model_dump(), f, sort_keys=False)
    with open(run_dir / "metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)
    model.save(run_dir / f"model.{MODEL_FILE_EXT[cfg.model]}")

    if n_val_pos == 0:
        # Expected, not a bug: `data.loaders.split_by_run` stratifies fault
        # runs so the (small) validation split isn't guaranteed any positive
        # events -- see its docstring. The headline numbers are the test-set
        # ones in `eval.report`, calibrated against this split's threshold.
        note = "n/a (val split has no labeled anomalies by design -- see split_by_run)"
        print(f"[{run_name}] val PR-AUC={note} -> {run_dir}")
    else:
        print(f"[{run_name}] val PR-AUC={metrics['val_pr_auc']:.4f} "
              f"recall@{VAL_FPR_BUDGET:.0%} FPR={metrics['val_recall_at_fpr']:.4f} "
              f"-> {run_dir}")
    return run_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=str, required=True, help="model name (registry key)")
    parser.add_argument("--config", type=str, required=True, help="path to a TrainConfig YAML")
    args = parser.parse_args()

    with open(args.config) as f:
        raw = yaml.safe_load(f)
    cfg = TrainConfig(**raw)
    if cfg.model != args.model:
        raise ValueError(f"--model {args.model!r} does not match config model {cfg.model!r}")

    run_training(cfg)


if __name__ == "__main__":
    main()
