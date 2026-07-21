"""Learned residual model: predict each channel's expected value from the
pack operating point (current, its recent rolling stats, ambient, speed) and
a channel index -- deliberately *without* looking at sibling channels -- then
flag large standardized residuals.

This is complementary to the hand-rolled cross-sectional residuals in
`features.residuals` (which compare a channel to its siblings at the same
instant): this model instead asks "given how hard the pack is being driven
right now, what should this channel's value be?" and flags channels that
drift from that expectation even if the whole pack is moving together (e.g.
a slow pack-wide thermal trend would not show up as a sibling residual, but
would show up here if it outpaces what current+ambient explain).

One regressor is shared across all channels within a family (cell_temp,
cell_voltage, mppt_current) rather than one-per-channel, both for speed and
so the model can generalize the "expected value" function across channels
that see the same physics.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from models.base import AnomalyModel

FAMILY_PATTERNS = {
    "cell_temp": re.compile(r"^cell_temp_\d+$"),
    "cell_voltage": re.compile(r"^cell_voltage_\d+$"),
    "mppt_current": re.compile(r"^mppt_current_\d+$"),
}

CONTEXT_COLS = [
    "pack_current_a",
    "pack_current_a_roll_mean",
    "pack_current_a_roll_std",
    "ambient_c",
    "speed_mps",
]


class ResidualModel(AnomalyModel):
    name = "residual_model"

    def __init__(
        self,
        max_iter: int = 80,
        max_depth: int = 4,
        learning_rate: float = 0.1,
        random_state: int = 0,
    ):
        self.max_iter = max_iter
        self.max_depth = max_depth
        self.learning_rate = learning_rate
        self.random_state = random_state
        self.families_: dict[str, list[str]] = {}
        self.regressors_: dict[str, HistGradientBoostingRegressor] = {}
        self.resid_std_: dict[str, float] = {}

    def _context(self, X: pd.DataFrame) -> pd.DataFrame:
        return X[CONTEXT_COLS]

    def _melt(self, X: pd.DataFrame, cols: list[str]) -> tuple[np.ndarray, np.ndarray]:
        ctx = self._context(X).to_numpy()
        n = len(X)
        n_ch = len(cols)
        feat = np.zeros((n * n_ch, ctx.shape[1] + 1))
        target = np.zeros(n * n_ch)
        for idx, col in enumerate(cols):
            lo, hi = idx * n, (idx + 1) * n
            feat[lo:hi, :-1] = ctx
            feat[lo:hi, -1] = idx / max(n_ch - 1, 1)
            target[lo:hi] = X[col].to_numpy()
        return feat, target

    def fit(self, X: pd.DataFrame, feature_cols: list[str]) -> ResidualModel:
        nominal = X.loc[~X["label"]]
        for fam, pattern in FAMILY_PATTERNS.items():
            cols = sorted(c for c in X.columns if pattern.match(c))
            if not cols:
                continue
            self.families_[fam] = cols
            feat, target = self._melt(nominal, cols)
            reg = HistGradientBoostingRegressor(
                max_iter=self.max_iter,
                max_depth=self.max_depth,
                learning_rate=self.learning_rate,
                random_state=self.random_state,
            )
            reg.fit(feat, target)
            resid = target - reg.predict(feat)
            self.resid_std_[fam] = float(np.std(resid)) or 1e-6
            self.regressors_[fam] = reg
        return self

    def score(self, X: pd.DataFrame, feature_cols: list[str]) -> np.ndarray:
        n = len(X)
        overall_max = np.zeros(n)
        ctx = self._context(X).to_numpy()
        for fam, cols in self.families_.items():
            reg = self.regressors_[fam]
            std = self.resid_std_[fam]
            fam_max = np.zeros(n)
            n_ch = len(cols)
            for idx, col in enumerate(cols):
                feat = np.concatenate([ctx, np.full((n, 1), idx / max(n_ch - 1, 1))], axis=1)
                pred = reg.predict(feat)
                z = np.abs(X[col].to_numpy() - pred) / std
                fam_max = np.maximum(fam_max, z)
            overall_max = np.maximum(overall_max, fam_max)
        return overall_max

    def get_config(self) -> dict[str, Any]:
        return {
            "max_iter": self.max_iter,
            "max_depth": self.max_depth,
            "learning_rate": self.learning_rate,
            "random_state": self.random_state,
        }

    def save(self, path: Path) -> None:
        joblib.dump(
            {
                "config": self.get_config(),
                "families": self.families_,
                "regressors": self.regressors_,
                "resid_std": self.resid_std_,
            },
            path,
        )

    @classmethod
    def load(cls, path: Path) -> ResidualModel:
        state = joblib.load(path)
        model = cls(**state["config"])
        model.families_ = state["families"]
        model.regressors_ = state["regressors"]
        model.resid_std_ = state["resid_std"]
        return model
