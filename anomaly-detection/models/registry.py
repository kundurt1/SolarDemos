"""Name -> model class mapping shared by `models.train` and `eval.report`."""

from __future__ import annotations

from models.base import AnomalyModel
from models.baseline import BaselineModel
from models.isolation_forest import IsolationForestModel
from models.residual_model import ResidualModel
from models.tcn import TCNModel

MODEL_REGISTRY: dict[str, type[AnomalyModel]] = {
    "baseline": BaselineModel,
    "isolation_forest": IsolationForestModel,
    "residual": ResidualModel,
    "tcn": TCNModel,
}

MODEL_FILE_EXT: dict[str, str] = {
    "baseline": "joblib",
    "isolation_forest": "joblib",
    "residual": "joblib",
    "tcn": "pt",
}


def build_model(name: str, params: dict) -> AnomalyModel:
    if name not in MODEL_REGISTRY:
        raise KeyError(f"unknown model {name!r}; available: {sorted(MODEL_REGISTRY)}")
    return MODEL_REGISTRY[name](**params)
