"""IsolationForest anomaly scorer over the full engineered feature vector."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from models.base import AnomalyModel


class IsolationForestModel(AnomalyModel):
    name = "isolation_forest"

    def __init__(
        self,
        n_estimators: int = 200,
        max_samples: str | int = "auto",
        contamination: str | float = "auto",
        random_state: int = 0,
    ):
        self.n_estimators = n_estimators
        self.max_samples = max_samples
        self.contamination = contamination
        self.random_state = random_state
        self.model_ = IsolationForest(
            n_estimators=n_estimators,
            max_samples=max_samples,
            contamination=contamination,
            random_state=random_state,
        )
        self.feature_cols_: list[str] = []

    def fit(self, X: pd.DataFrame, feature_cols: list[str]) -> IsolationForestModel:
        self.feature_cols_ = list(feature_cols)
        nominal = X.loc[~X["label"]]
        self.model_.fit(nominal[self.feature_cols_].to_numpy())
        return self

    def score(self, X: pd.DataFrame, feature_cols: list[str]) -> np.ndarray:
        # score_samples: lower = more abnormal, so negate for higher = more anomalous.
        return np.asarray(-self.model_.score_samples(X[self.feature_cols_].to_numpy()))

    def get_config(self) -> dict[str, Any]:
        return {
            "n_estimators": self.n_estimators,
            "max_samples": self.max_samples,
            "contamination": self.contamination,
            "random_state": self.random_state,
        }

    def save(self, path: Path) -> None:
        state = {
            "model": self.model_,
            "feature_cols": self.feature_cols_,
            "config": self.get_config(),
        }
        joblib.dump(state, path)

    @classmethod
    def load(cls, path: Path) -> IsolationForestModel:
        state = joblib.load(path)
        model = cls(**state["config"])
        model.model_ = state["model"]
        model.feature_cols_ = state["feature_cols"]
        return model
