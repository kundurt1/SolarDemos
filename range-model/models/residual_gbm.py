"""Gradient boosting on the physics residual. This is the default, supported
model (models/train.py --model residual_gbm). See models/seq_model.py for the
optional (unimplemented) sequence-model alternative.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from numpy.typing import NDArray
from sklearn.ensemble import GradientBoostingRegressor

from models.features import FEATURE_NAMES


class ResidualGBM:
    """Predicts `residual = actual_soc_drop - physics_pred_drop` from plan features."""

    def __init__(self, **kwargs: Any) -> None:
        params: dict[str, Any] = dict(
            n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8, random_state=0
        )
        params.update(kwargs)
        self.model = GradientBoostingRegressor(**params)

    def fit(self, df: pd.DataFrame) -> ResidualGBM:
        x = df[FEATURE_NAMES].to_numpy()
        y = df["residual"].to_numpy()
        self.model.fit(x, y)
        return self

    def predict_residual(self, df: pd.DataFrame) -> NDArray[np.float64]:
        x = df[FEATURE_NAMES].to_numpy()
        return self.model.predict(x)  # type: ignore[no-any-return]

    def predict_soc_drop(self, df: pd.DataFrame) -> NDArray[np.float64]:
        """Corrected prediction = physics baseline + predicted residual."""
        return df["physics_pred_drop"].to_numpy() + self.predict_residual(df)

    def save(self, path: str | Path) -> None:
        joblib.dump(self.model, path)

    @classmethod
    def load(cls, path: str | Path) -> ResidualGBM:
        obj = cls.__new__(cls)
        obj.model = joblib.load(path)
        return obj
