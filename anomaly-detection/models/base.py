"""Common interface every anomaly-scoring model implements.

All models score *rows* (one timestamp within one run) with a single float:
higher = more anomalous. There is no fixed convention on scale or range
across models -- `eval.metrics` only ever uses rank ordering (PR-AUC,
recall @ FPR) or a per-model calibrated threshold, never a raw score
compared across models.

Unsupervised models (`isolation_forest`, `residual_model`, `tcn`) train on
label==False rows only, i.e. "known nominal" behavior -- with a <1% positive
rate, this costs almost no training data and keeps the setup honest: none of
them see a labeled anomaly during training. `baseline` needs no fitting; its
thresholds are calibrated from nominal data too.

`fit(X, feature_cols)` receives the *full* per-split feature frame, including
the `label` column, rather than a pre-filtered nominal-only frame -- each
model filters internally. This matters for `tcn`, which builds temporally
contiguous windows per run: deleting labeled rows before windowing would
splice together timestamps that were never adjacent. Row-independent models
(`baseline`, `isolation_forest`, `residual_model`) filter to `~X["label"]`
as their first step and are otherwise unaffected.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


class AnomalyModel(ABC):
    name: str = "base"

    @abstractmethod
    def fit(self, X: pd.DataFrame, feature_cols: list[str]) -> AnomalyModel:
        """Fit on nominal-only rows of `X` (caller filters label==False)."""

    @abstractmethod
    def score(self, X: pd.DataFrame, feature_cols: list[str]) -> np.ndarray:
        """Return one anomaly score per row of `X`, higher = more anomalous."""

    def save(self, path: Path) -> None:
        raise NotImplementedError

    @classmethod
    def load(cls, path: Path) -> AnomalyModel:
        raise NotImplementedError

    def get_config(self) -> dict[str, Any]:
        return {}
