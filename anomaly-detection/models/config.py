"""Pydantic-validated training configuration (one YAML file per experiment)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class TrainConfig(BaseModel):
    model: str
    params: dict[str, Any] = Field(default_factory=dict)
    data_dir: str = "data/synthetic"
    rolling_window_samples: int = 60
    train_frac: float = 0.6
    val_frac: float = 0.2
    split_seed: int = 0
    run_name: str | None = None
    runs_dir: str = "runs"
