"""Fixed-threshold baseline -- the bar every other model must clear.

Thresholds are calibrated once from nominal training data (a high percentile
of each interpretable signal, e.g. 99.5th) and then frozen: at score time this
is a pure fixed-threshold rule, exactly what a race engineer would hand-tune
from a season of clean telemetry. The score is the worst (max) normalized
exceedance across signals, so it stays continuous (useful for PR-AUC) even
though the underlying idea is "trip any one alarm."
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from models.base import AnomalyModel

DEFAULT_FEATURES = (
    "max_abs_temp_resid",
    "max_abs_dTdt",
    "max_abs_voltage_resid",
    "max_abs_mppt_resid",
    "pack_current_a",
)


class BaselineModel(AnomalyModel):
    name = "baseline"

    def __init__(self, percentile: float = 99.5, features: tuple[str, ...] = DEFAULT_FEATURES):
        self.percentile = percentile
        self.features = features
        self.thresholds_: dict[str, float] = {}

    def fit(self, X: pd.DataFrame, feature_cols: list[str]) -> BaselineModel:
        nominal = X.loc[~X["label"]]
        for col in self.features:
            if col not in X.columns:
                raise KeyError(f"baseline feature {col!r} not in feature frame")
            self.thresholds_[col] = float(np.percentile(nominal[col].abs(), self.percentile))
        return self

    def score(self, X: pd.DataFrame, feature_cols: list[str]) -> np.ndarray:
        if not self.thresholds_:
            raise RuntimeError("BaselineModel.fit must be called before score")
        exceedances = np.zeros((len(X), len(self.features)))
        for i, col in enumerate(self.features):
            thresh = self.thresholds_[col]
            exceedances[:, i] = X[col].abs().to_numpy() / max(thresh, 1e-9)
        return exceedances.max(axis=1)

    def get_config(self) -> dict[str, Any]:
        return {"percentile": self.percentile, "features": list(self.features)}

    def save(self, path: Path) -> None:
        state = {
            "percentile": self.percentile,
            "features": self.features,
            "thresholds_": self.thresholds_,
        }
        joblib.dump(state, path)

    @classmethod
    def load(cls, path: Path) -> BaselineModel:
        state = joblib.load(path)
        model = cls(percentile=state["percentile"], features=state["features"])
        model.thresholds_ = state["thresholds_"]
        return model
