"""Evaluate every trained model on held-out test runs and write docs/RESULTS.md
plus docs/figs/*.png -- a reviewer should see the precision-recall curve and
lead-time distribution without running anything themselves.

Split parameters here (data dir, train/val/test fractions, split seed,
rolling window) must match `configs/*.yaml` -- all training configs in this
repo share these same values, so the test runs scored here are the same test
runs each model never trained or was threshold-calibrated on.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_curve

from data.loaders import load_dataset, split_by_run
from eval.events import (
    detection_rate,
    detection_rate_by_fault_type,
    evaluate_events,
    false_alarms_per_hour,
    lead_times_s,
    median_lead_time_s,
)
from eval.metrics import pr_auc, recall_at_fpr, threshold_at_fpr
from features.pipeline import build_dataset_features, feature_columns
from models.base import AnomalyModel
from models.registry import MODEL_FILE_EXT, MODEL_REGISTRY
from models.train import git_sha

DATA_DIR = "data/synthetic"
TRAIN_FRAC = 0.6
VAL_FRAC = 0.2
SPLIT_SEED = 0
ROLLING_WINDOW = 60
RUNS_DIR = "runs"
FPR_BUDGET = 0.01  # row-level FPR used to calibrate each model's alert threshold
FAULT_TYPES = ("thermal_runaway", "current_spike", "cell_divergence", "string_dropout")
BASELINE_NAME = "baseline"


def load_all_models(runs_dir: str) -> dict:
    models = {}
    for name, cls in MODEL_REGISTRY.items():
        path = Path(runs_dir) / name / f"model.{MODEL_FILE_EXT[name]}"
        if not path.exists():
            print(f"warning: no trained model for {name!r} at {path}, skipping")
            continue
        models[name] = cls.load(path)
    return models


def evaluate_model(
    name: str,
    model: AnomalyModel,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    cols: list[str],
    manifest_runs: list[dict],
    fpr_budget: float,
) -> tuple[dict, tuple[np.ndarray, np.ndarray], np.ndarray]:
    val_scores = model.score(val_df, cols)
    test_scores = model.score(test_df, cols)

    threshold = threshold_at_fpr(val_df["label"].to_numpy(), val_scores, fpr_budget)
    test_labels = test_df["label"].to_numpy()

    events = evaluate_events(test_df, test_scores, threshold, manifest_runs)
    med_lead_s = median_lead_time_s(events)

    row = {
        "model": name,
        "pr_auc": pr_auc(test_labels, test_scores),
        "recall_at_fpr": recall_at_fpr(test_labels, test_scores, fpr_budget),
        "false_alarms_per_hour": false_alarms_per_hour(test_df, test_scores, threshold),
        "event_detection_rate": detection_rate(events),
        "median_lead_time_min": med_lead_s / 60.0 if not np.isnan(med_lead_s) else float("nan"),
        "detection_by_fault_type": detection_rate_by_fault_type(events),
        "threshold": threshold,
    }
    precision, recall, _ = precision_recall_curve(test_labels, test_scores)
    lead_minutes = lead_times_s(events) / 60.0
    return row, (recall, precision), lead_minutes


def make_pr_curve_fig(pr_curves: dict, out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6, 5))
    for name, (recall, precision) in pr_curves.items():
        style = "--" if name == BASELINE_NAME else "-"
        ax.plot(recall, precision, style, label=name)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_title("Precision-Recall (test runs)")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.02)
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def make_lead_time_fig(lead_times: dict, out_path: Path) -> None:
    models_with_data = {k: v for k, v in lead_times.items() if len(v) > 0}
    fig, ax = plt.subplots(figsize=(6, 5))
    if models_with_data:
        all_vals = np.concatenate(list(models_with_data.values()))
        lo, hi = float(np.min(all_vals)), float(np.max(all_vals))
        bins = np.linspace(min(lo, -1), max(hi, 1), 25).tolist()
        for name, vals in models_with_data.items():
            ax.hist(vals, bins=bins, alpha=0.5, label=f"{name} (n={len(vals)})")
    ax.axvline(0, color="black", linewidth=1, linestyle=":")
    ax.set_xlabel("Lead time (minutes) -- positive = alerted before failure")
    ax.set_ylabel("Detected events")
    ax.set_title("Lead-time distribution (test runs)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def render_markdown(
    rows: list[dict],
    dataset_summary: dict,
    fpr_budget: float,
    figs_rel_dir: str,
) -> str:
    rows_sorted = sorted(rows, key=lambda r: (r["model"] != BASELINE_NAME, -r["pr_auc"]))

    def fmt(x: float, spec: str = "{:.3f}") -> str:
        return "n/a" if isinstance(x, float) and np.isnan(x) else spec.format(x)

    lines = []
    lines.append("# Results\n")
    lines.append(
        f"Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')} "
        f"at git SHA `{git_sha()}`.\n"
    )
    lines.append(
        "**This is a reconstruction of an anomaly-detection model built on MSU Solar "
        "Car telemetry, evaluated here on synthetic data** (see README) -- real "
        "battery/array telemetry was never published.\n"
    )
    lines.append(
        f"Dataset: {dataset_summary['n_runs']} runs, "
        f"{dataset_summary['total_rows']} rows, "
        f"positive rate {dataset_summary['positive_rate']:.3%}. "
        f"Split by run: {dataset_summary['n_train']} train / "
        f"{dataset_summary['n_val']} val / {dataset_summary['n_test']} test runs.\n"
    )
    lines.append(
        f"**Small-sample caveat:** the test split has only "
        f"{dataset_summary['n_test_events']} labeled fault events (one per fault "
        f"type, by construction -- see `data.loaders.split_by_run`). Event "
        f"detection rate, per-fault-type breakdown, and the lead-time plot below "
        f"are each based on that many points -- read them as directional, not as "
        f"tight statistical estimates. Regenerate with more runs "
        f"(`configs/data.yaml`: `n_runs`, `fault_counts`) for tighter ones.\n"
    )
    lines.append(
        f"**False-alarm budget:** every model's alert threshold is calibrated on the "
        f"validation runs to a row-level false-positive rate of {fpr_budget:.1%}. "
        f"The table's \"False Alarms/hr\" column is what that budget costs in practice "
        f"on held-out test runs: distinct alert episodes (not rows -- one sustained "
        f"alarm counts once) per hour of nominal telemetry. This is the number that "
        f"should be sized against \"an hour of maintenance per false alarm.\"\n"
    )

    header = (
        "| Model | PR-AUC | Recall@{:.0%}FPR | False Alarms/hr | Event Detection Rate | "
        "Median Lead Time (min) | " + " | ".join(FAULT_TYPES) + " |"
    ).format(fpr_budget)
    sep = "|" + "---|" * (6 + len(FAULT_TYPES))
    lines.append(header)
    lines.append(sep)
    for r in rows_sorted:
        by_type = r["detection_by_fault_type"]
        type_cells = " | ".join(fmt(by_type.get(ft, float("nan")), "{:.0%}") for ft in FAULT_TYPES)
        lines.append(
            f"| {r['model']} | {fmt(r['pr_auc'])} | {fmt(r['recall_at_fpr'], '{:.0%}')} | "
            f"{fmt(r['false_alarms_per_hour'], '{:.2f}')} | "
            f"{fmt(r['event_detection_rate'], '{:.0%}')} | "
            f"{fmt(r['median_lead_time_min'], '{:.1f}')} | {type_cells} |"
        )
    lines.append("")

    baseline_row = next((r for r in rows if r["model"] == BASELINE_NAME), None)
    best_ml = max(
        (r for r in rows if r["model"] != BASELINE_NAME),
        key=lambda r: (r["pr_auc"] if not np.isnan(r["pr_auc"]) else -1),
        default=None,
    )
    if baseline_row and best_ml:
        beats = best_ml["pr_auc"] > baseline_row["pr_auc"]
        verdict = (
            f"**{best_ml['model']}** beats the fixed-threshold baseline on PR-AUC "
            f"({fmt(best_ml['pr_auc'])} vs {fmt(baseline_row['pr_auc'])})."
            if beats
            else f"No ML model beats the fixed-threshold baseline on PR-AUC here "
            f"(best: {best_ml['model']} at {fmt(best_ml['pr_auc'])} vs "
            f"baseline at {fmt(baseline_row['pr_auc'])}) -- reported as-is, "
            f"per this repo's invariant that a non-improvement is itself the finding."
        )
        lines.append(f"**Finding:** {verdict}\n")

    lines.append(f"![Precision-Recall curves]({figs_rel_dir}/pr_curves.png)\n")
    lines.append(f"![Lead-time distribution]({figs_rel_dir}/lead_time_hist.png)\n")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=str, default=DATA_DIR)
    parser.add_argument("--runs-dir", type=str, default=RUNS_DIR)
    parser.add_argument("--out", type=str, default="docs/RESULTS.md")
    parser.add_argument("--figs-dir", type=str, default="docs/figs")
    parser.add_argument("--fpr-budget", type=float, default=FPR_BUDGET)
    args = parser.parse_args()

    dataset = load_dataset(args.data_dir)
    train_ids, val_ids, test_ids = split_by_run(dataset, TRAIN_FRAC, VAL_FRAC, SPLIT_SEED)
    val_df = build_dataset_features(dataset, val_ids, ROLLING_WINDOW)
    test_df = build_dataset_features(dataset, test_ids, ROLLING_WINDOW)
    cols = feature_columns(test_df)

    models = load_all_models(args.runs_dir)
    if BASELINE_NAME not in models:
        raise RuntimeError(
            f"No trained baseline found in {args.runs_dir}/{BASELINE_NAME}/ -- the baseline "
            "must always be in the results table. Run `python -m models.train --model baseline "
            "--config configs/baseline.yaml` first."
        )

    rows, pr_curves, lead_times = [], {}, {}
    for name, model in models.items():
        row, pr_curve, lt = evaluate_model(
            name, model, val_df, test_df, cols, dataset.manifest["runs"], args.fpr_budget
        )
        rows.append(row)
        pr_curves[name] = pr_curve
        lead_times[name] = lt

    figs_dir = Path(args.figs_dir)
    figs_dir.mkdir(parents=True, exist_ok=True)
    make_pr_curve_fig(pr_curves, figs_dir / "pr_curves.png")
    make_lead_time_fig(lead_times, figs_dir / "lead_time_hist.png")

    manifest_summary = dataset.manifest["summary"]
    n_test_events = sum(len(dataset.events_for(rid)) for rid in test_ids)
    dataset_summary = {
        "n_runs": len(dataset.run_ids),
        "total_rows": manifest_summary["total_rows"],
        "positive_rate": manifest_summary["positive_rate"],
        "n_train": len(train_ids),
        "n_val": len(val_ids),
        "n_test": len(test_ids),
        "n_test_events": n_test_events,
    }

    out_path = Path(args.out)
    figs_rel_dir = "figs" if figs_dir.name == "figs" else str(figs_dir)
    markdown = render_markdown(rows, dataset_summary, args.fpr_budget, figs_rel_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(markdown)

    metrics_json = {"fpr_budget": args.fpr_budget, "dataset": dataset_summary, "models": rows}
    metrics_path = out_path.parent / "results_metrics.json"
    metrics_path.write_text(json.dumps(metrics_json, indent=2, default=str))

    print(f"Wrote {out_path} and figures to {figs_dir}/")


if __name__ == "__main__":
    main()
