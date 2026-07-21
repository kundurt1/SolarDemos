"""Small PyTorch GRU forecaster used as a temporal anomaly scorer.

Predicts a compact pack-level signal vector at time `t` from a trailing
window ending at `t-1` -- causal by construction, since the window never
touches step `t`. The anomaly score is the standardized forecast error at
`t`. Windows are built per run (never crossing a run boundary) from the
*full* contiguous sequence, and only windows whose target row is nominal
(label==False) contribute to the training loss -- this is what lets the
model train on "known nominal" data without deleting rows and breaking
time-contiguity (see `models.base` for why that distinction matters).

Deliberately tiny: one GRU layer, a few dozen hidden units, a handful of
epochs on CPU. This project is not capacity-constrained -- the failure
signatures are slow and low-dimensional -- so a bigger model would mostly
buy overfitting risk and non-reproducibility, not better recall.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from torch import nn

from models.base import AnomalyModel

TARGET_COLS = [
    "pack_current_a",
    "pack_voltage_v",
    "ambient_c",
    "speed_mps",
    "max_abs_temp_resid",
    "max_abs_voltage_resid",
    "max_abs_mppt_resid",
    "max_abs_dTdt",
]


class _GRUForecaster(nn.Module):
    def __init__(self, n_features: int, hidden: int = 32, n_layers: int = 1):
        super().__init__()
        self.gru = nn.GRU(n_features, hidden, n_layers, batch_first=True)
        self.head = nn.Linear(hidden, n_features)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.gru(x)
        result: torch.Tensor = self.head(out[:, -1, :])
        return result


def _run_windows(
    values: np.ndarray, labels: np.ndarray, window: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """All (input, target) windows for one run's contiguous sequence, plus a
    boolean mask of which targets are nominal.
    """
    n = len(values)
    if n <= window:
        empty_f = np.empty((0, window, values.shape[1]))
        return empty_f, np.empty((0, values.shape[1])), np.empty((0,), dtype=bool)
    inputs = np.stack([values[i - window : i] for i in range(window, n)])
    targets = values[window:n]
    nominal_mask = ~labels[window:n]
    return inputs, targets, nominal_mask


class TCNModel(AnomalyModel):
    name = "tcn"

    def __init__(
        self,
        window: int = 30,
        hidden: int = 32,
        epochs: int = 8,
        lr: float = 1e-3,
        batch_size: int = 256,
        random_state: int = 0,
    ):
        self.window = window
        self.hidden = hidden
        self.epochs = epochs
        self.lr = lr
        self.batch_size = batch_size
        self.random_state = random_state
        self.mean_: np.ndarray | None = None
        self.std_: np.ndarray | None = None
        self.resid_std_: np.ndarray | None = None
        self.model_: _GRUForecaster | None = None

    def fit(self, X: pd.DataFrame, feature_cols: list[str]) -> TCNModel:
        torch.manual_seed(self.random_state)
        nominal = X.loc[~X["label"]]
        self.mean_ = nominal[TARGET_COLS].mean().to_numpy()
        self.std_ = nominal[TARGET_COLS].std().replace(0, 1.0).to_numpy()
        self.std_ = np.where(self.std_ < 1e-6, 1.0, self.std_)

        all_inputs, all_targets = [], []
        for _, g in X.groupby("run_id", sort=False):
            g = g.sort_values("t_s")
            values = (g[TARGET_COLS].to_numpy() - self.mean_) / self.std_
            labels = g["label"].to_numpy()
            inputs, targets, nominal_mask = _run_windows(values, labels, self.window)
            if len(inputs) == 0:
                continue
            all_inputs.append(inputs[nominal_mask])
            all_targets.append(targets[nominal_mask])

        X_train = np.concatenate(all_inputs, axis=0)
        y_train = np.concatenate(all_targets, axis=0)

        self.model_ = _GRUForecaster(n_features=len(TARGET_COLS), hidden=self.hidden)
        optimizer = torch.optim.Adam(self.model_.parameters(), lr=self.lr)
        loss_fn = nn.MSELoss()
        x_t = torch.tensor(X_train, dtype=torch.float32)
        y_t = torch.tensor(y_train, dtype=torch.float32)
        n = len(x_t)
        rng = np.random.default_rng(self.random_state)

        self.model_.train()
        for _epoch in range(self.epochs):
            perm = rng.permutation(n)
            for start in range(0, n, self.batch_size):
                idx = perm[start : start + self.batch_size]
                optimizer.zero_grad()
                pred = self.model_(x_t[idx])
                loss = loss_fn(pred, y_t[idx])
                loss.backward()
                optimizer.step()

        self.model_.eval()
        with torch.no_grad():
            pred = self.model_(x_t).numpy()
        resid = y_train - pred
        self.resid_std_ = resid.std(axis=0)
        self.resid_std_ = np.where(self.resid_std_ < 1e-6, 1.0, self.resid_std_)
        return self

    def score(self, X: pd.DataFrame, feature_cols: list[str]) -> np.ndarray:
        assert self.model_ is not None
        scores = pd.Series(0.0, index=X.index)
        self.model_.eval()
        for _, g in X.groupby("run_id", sort=False):
            g = g.sort_values("t_s")
            values = (g[TARGET_COLS].to_numpy() - self.mean_) / self.std_
            labels = g["label"].to_numpy()
            inputs, targets, _ = _run_windows(values, labels, self.window)
            if len(inputs) == 0:
                continue
            with torch.no_grad():
                pred = self.model_(torch.tensor(inputs, dtype=torch.float32)).numpy()
            resid = targets - pred
            z = np.abs(resid) / self.resid_std_
            row_scores = z.max(axis=1)
            full = np.zeros(len(g))
            full[self.window :] = row_scores
            scores.loc[g.index] = full
        return scores.to_numpy()

    def get_config(self) -> dict[str, Any]:
        return {
            "window": self.window,
            "hidden": self.hidden,
            "epochs": self.epochs,
            "lr": self.lr,
            "batch_size": self.batch_size,
            "random_state": self.random_state,
        }

    def save(self, path: Path) -> None:
        torch.save(
            {
                "config": self.get_config(),
                "mean": self.mean_,
                "std": self.std_,
                "resid_std": self.resid_std_,
                "state_dict": self.model_.state_dict() if self.model_ is not None else None,
            },
            path,
        )

    @classmethod
    def load(cls, path: Path) -> TCNModel:
        state = torch.load(path, weights_only=False)
        model = cls(**state["config"])
        model.mean_ = state["mean"]
        model.std_ = state["std"]
        model.resid_std_ = state["resid_std"]
        model.model_ = _GRUForecaster(n_features=len(TARGET_COLS), hidden=model.hidden)
        model.model_.load_state_dict(state["state_dict"])
        model.model_.eval()
        return model
