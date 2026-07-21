"""Optional sequence model (GRU over the raw telemetry window) — an alternative
to the residual GBM's hand-built aggregate features (models/residual_gbm.py).

**Not implemented in this build, by design** (confirmed with the project
owner): it requires `torch`, a heavy dependency for what the aggregate-feature
GBM already handles adequately here, and would slow down `uv sync` and the
test suite for every contributor. This module exists so the interface and the
dependency boundary are explicit rather than silently absent.

To pick this up: `uv sync --extra seq` (see the `[project.optional-dependencies]`
"seq" extra in pyproject.toml), then implement `GRUResidualModel.fit`/`.predict`
following the same contract as `models.residual_gbm.ResidualGBM` — consume a
raw `(t0, t0+H)` telemetry window per example instead of `models.features`'
aggregates, output a predicted residual, and it slots into
`models/train.py --model seq_gru` and `models/horizon.rollout_predictions`
unchanged.
"""

from __future__ import annotations

from typing import Any


class SeqModelUnavailableError(RuntimeError):
    """Raised when models.seq_model is used without its optional torch dependency,
    or before it has been implemented."""


class GRUResidualModel:
    """Sketch of a GRU-over-telemetry-window residual model. Requires torch; unimplemented."""

    def __init__(self, hidden_size: int = 32, num_layers: int = 1) -> None:
        try:
            import torch  # noqa: F401
        except ImportError as exc:
            raise SeqModelUnavailableError(
                "models.seq_model requires torch (`uv sync --extra seq`). This is "
                "documented future work — models.residual_gbm.ResidualGBM is the "
                "default, supported model for this project."
            ) from exc
        self.hidden_size = hidden_size
        self.num_layers = num_layers

    def fit(self, *args: Any, **kwargs: Any) -> GRUResidualModel:
        raise NotImplementedError(
            "GRUResidualModel is a documented stub (see CLAUDE.md 'Architecture' and "
            "this module's docstring) — not implemented in this build."
        )

    def predict(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("See GRUResidualModel.fit().")
