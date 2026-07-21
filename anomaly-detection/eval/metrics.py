"""Row-level metrics. Deliberately excludes accuracy: with a <1% positive
class, a model that predicts "nominal" for every row scores >99% accuracy
and is worthless. PR-AUC and recall-at-fixed-FPR are what's reported.
"""

from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, roc_curve


def pr_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    y_true = np.asarray(y_true)
    if y_true.sum() == 0:
        return float("nan")
    return float(average_precision_score(y_true, scores))


def recall_at_fpr(y_true: np.ndarray, scores: np.ndarray, fpr_budget: float) -> float:
    """Best recall (TPR) achievable at or under `fpr_budget` false-positive rate."""
    y_true = np.asarray(y_true)
    if y_true.sum() == 0:
        return float("nan")
    fpr, tpr, _ = roc_curve(y_true, scores)
    valid = fpr <= fpr_budget
    if not valid.any():
        return 0.0
    return float(tpr[valid].max())


def threshold_at_fpr(y_true: np.ndarray, scores: np.ndarray, fpr_budget: float) -> float:
    """The score threshold that achieves <= `fpr_budget` false-positive rate,
    calibrated on `y_true`/`scores` (intended to be a val/calibration split,
    not the test split being reported on).

    Computed directly from the *negative*-class score distribution (an FPR
    is, by definition, only a function of how the model scores nominal rows)
    rather than via `sklearn.roc_curve`, which requires both classes present.
    That matters here: with only a couple of runs guaranteed per fault type,
    `data.loaders.split_by_run`'s stratified cut can leave the validation
    split with zero labeled positives, and calibrating an alert threshold
    should not require any -- it never conceptually needed the positive class
    at all.
    """
    y_true = np.asarray(y_true).astype(bool)
    scores = np.asarray(scores, dtype=float)
    negatives = np.sort(scores[~y_true])
    n = len(negatives)
    if n == 0:
        return float("nan")
    if fpr_budget <= 0:
        return float(np.nextafter(negatives[-1], np.inf))
    if fpr_budget >= 1:
        return float(-np.inf)
    # Largest index such that at most `fpr_budget` of negatives are >= negatives[idx].
    idx = min(int(np.ceil((1.0 - fpr_budget) * n)), n - 1)
    return float(negatives[idx])


def false_alarm_rate(y_true: np.ndarray, scores: np.ndarray, threshold: float) -> float:
    """Fraction of nominal rows that fire an alert at `threshold` -- the
    operational false-alarm rate this repo must always state alongside recall.
    """
    y_true = np.asarray(y_true)
    nominal = ~y_true.astype(bool)
    if nominal.sum() == 0:
        return float("nan")
    return float((scores[nominal] >= threshold).mean())
