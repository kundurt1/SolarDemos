# Results

Generated 2026-07-21 18:20 UTC at git SHA `nogit`.

**This is a reconstruction of an anomaly-detection model built on MSU Solar Car telemetry, evaluated here on synthetic data** (see README) -- real battery/array telemetry was never published.

Dataset: 40 runs, 70199 rows, positive rate 0.974%. Split by run: 23 train / 6 val / 11 test runs.

**Small-sample caveat:** the test split has only 4 labeled fault events (one per fault type, by construction -- see `data.loaders.split_by_run`). Event detection rate, per-fault-type breakdown, and the lead-time plot below are each based on that many points -- read them as directional, not as tight statistical estimates. Regenerate with more runs (`configs/data.yaml`: `n_runs`, `fault_counts`) for tighter ones.

**False-alarm budget:** every model's alert threshold is calibrated on the validation runs to a row-level false-positive rate of 1.0%. The table's "False Alarms/hr" column is what that budget costs in practice on held-out test runs: distinct alert episodes (not rows -- one sustained alarm counts once) per hour of nominal telemetry. This is the number that should be sized against "an hour of maintenance per false alarm."

| Model | PR-AUC | Recall@1%FPR | False Alarms/hr | Event Detection Rate | Median Lead Time (min) | thermal_runaway | current_spike | cell_divergence | string_dropout |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.335 | 31% | 4.75 | 50% | -0.2 | 0% | 100% | 0% | 100% |
| tcn | 0.503 | 55% | 13.73 | 100% | 0.7 | 100% | 100% | 100% | 100% |
| residual | 0.356 | 33% | 3.17 | 75% | 0.1 | 0% | 100% | 100% | 100% |
| isolation_forest | 0.042 | 11% | 8.10 | 50% | 0.2 | 0% | 100% | 100% | 0% |

**Finding:** **tcn** beats the fixed-threshold baseline on PR-AUC (0.503 vs 0.335).

![Precision-Recall curves](figs/pr_curves.png)

![Lead-time distribution](figs/lead_time_hist.png)
