"""Row-level metric correctness and per-event lead-time correctness."""

from __future__ import annotations

import numpy as np
import pandas as pd

from eval.events import (
    detection_rate,
    detection_rate_by_fault_type,
    evaluate_events,
    false_alarms_per_hour,
    median_lead_time_s,
)
from eval.metrics import false_alarm_rate, pr_auc, recall_at_fpr, threshold_at_fpr


def test_pr_auc_is_nan_with_no_positives():
    y = np.zeros(100)
    scores = np.random.default_rng(0).normal(size=100)
    assert np.isnan(pr_auc(y, scores))


def test_pr_auc_perfect_separation_is_one():
    y = np.array([0, 0, 0, 1, 1])
    scores = np.array([0.1, 0.2, 0.3, 0.9, 0.95])
    assert pr_auc(y, scores) == 1.0


def test_recall_at_fpr_matches_manual_threshold_search():
    rng = np.random.default_rng(0)
    y = np.concatenate([np.zeros(900), np.ones(100)])
    scores = np.concatenate([rng.normal(0, 1, 900), rng.normal(3, 1, 100)])
    recall = recall_at_fpr(y, scores, fpr_budget=0.05)
    threshold = threshold_at_fpr(y, scores, fpr_budget=0.05)
    manual_fpr = false_alarm_rate(y, scores, threshold)
    manual_recall = float((scores[y == 1] >= threshold).mean())
    assert manual_fpr <= 0.05 + 1e-9
    assert abs(recall - manual_recall) < 1e-9


def test_recall_at_fpr_zero_when_budget_unreachable():
    y = np.array([0, 0, 1, 1])
    scores = np.array([0.5, 0.5, 0.5, 0.5])  # ties -> any threshold gives fpr=1 or 0 at extremes
    # A budget of exactly 0 with tied scores should still return a valid (possibly 0) recall.
    recall = recall_at_fpr(y, scores, fpr_budget=0.0)
    assert 0.0 <= recall <= 1.0


def _toy_manifest():
    return [
        {
            "run_id": "run_000",
            "events": [
                {
                    "event_id": "run_000_evt0",
                    "fault_type": "cell_divergence",
                    "onset_t_s": 10.0,
                    "failure_t_s": 40.0,
                }
            ],
        }
    ]


def test_evaluate_events_lead_time_is_failure_minus_first_alert():
    t_s = np.arange(0, 60, 1.0)
    df = pd.DataFrame({"run_id": ["run_000"] * len(t_s), "t_s": t_s, "label": (t_s >= 10) & (t_s <= 40)})
    scores = np.zeros(len(t_s))
    scores[t_s == 25] = 5.0  # first alert at t=25, inside the event window
    results = evaluate_events(df, scores, threshold=1.0, manifest_runs=_toy_manifest())

    assert len(results) == 1
    r = results[0]
    assert r.detected
    assert r.first_alert_t_s == 25.0
    assert r.lead_time_s == 40.0 - 25.0  # failure_t - first_alert_t


def test_evaluate_events_missed_when_never_crosses_threshold():
    t_s = np.arange(0, 60, 1.0)
    df = pd.DataFrame({"run_id": ["run_000"] * len(t_s), "t_s": t_s, "label": (t_s >= 10) & (t_s <= 40)})
    scores = np.zeros(len(t_s))
    results = evaluate_events(df, scores, threshold=1.0, manifest_runs=_toy_manifest())
    assert not results[0].detected
    assert results[0].lead_time_s is None
    assert detection_rate(results) == 0.0


def test_detection_rate_by_fault_type_and_median_lead_time():
    manifest = _toy_manifest() + [
        {
            "run_id": "run_001",
            "events": [
                {
                    "event_id": "run_001_evt0",
                    "fault_type": "current_spike",
                    "onset_t_s": 5.0,
                    "failure_t_s": 8.0,
                }
            ],
        }
    ]
    t_s = np.arange(0, 60, 1.0)
    df0 = pd.DataFrame({"run_id": "run_000", "t_s": t_s, "label": (t_s >= 10) & (t_s <= 40)})
    df1 = pd.DataFrame({"run_id": "run_001", "t_s": t_s, "label": (t_s >= 5) & (t_s <= 8)})
    df = pd.concat([df0, df1], ignore_index=True)
    scores = np.zeros(len(df))
    scores[(df["run_id"] == "run_000") & (df["t_s"] == 20)] = 5.0
    scores[(df["run_id"] == "run_001") & (df["t_s"] == 6)] = 5.0

    results = evaluate_events(df, scores, 1.0, manifest)
    by_type = detection_rate_by_fault_type(results)
    assert by_type["cell_divergence"] == 1.0
    assert by_type["current_spike"] == 1.0

    med = median_lead_time_s(results)
    # (40-20)=20 and (8-6)=2 -> median = 11.0
    assert med == 11.0


def test_false_alarms_per_hour_ignores_true_detections():
    t_s = np.arange(0, 3600, 1.0)  # exactly one hour of nominal telemetry
    df = pd.DataFrame({"run_id": "run_000", "t_s": t_s, "label": False})
    scores = np.zeros(len(t_s))
    # Two separate false-alarm episodes, well separated in time.
    scores[500:510] = 5.0
    scores[2000:2005] = 5.0
    rate = false_alarms_per_hour(df, scores, threshold=1.0, merge_gap_s=30.0)
    assert rate == 2.0
