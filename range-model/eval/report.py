"""python -m eval.report --horizons 5,15,30,60 --out docs/RESULTS.md

Evaluates the trained residual model (+ physics baseline) on the held-out
test split, at each requested horizon, and writes docs/RESULTS.md — the
project's deliverable. Leads with the error-vs-horizon curve (CLAUDE.md
invariant #2), always includes the physics baseline (#3), reports SoC error
in laps-of-uncertainty (#4) and calibrated intervals (#5), and ends with an
honest limitations section.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from common.rundir import git_sha  # noqa: E402
from common.types import PhysicsParams  # noqa: E402
from common.windows import Window, sample_windows  # noqa: E402
from eval.laps import laps_table  # noqa: E402
from eval.metrics import interval_calibration, per_horizon_metrics  # noqa: E402
from models.features import build_feature_table  # noqa: E402
from models.horizon import rollout_predictions  # noqa: E402
from models.residual_gbm import ResidualGBM  # noqa: E402
from physics.fit import FIT_STRIDE_S, load_runs  # noqa: E402
from sim.vehicle import DEFAULT_SPEC  # noqa: E402


def _df_to_markdown(df: pd.DataFrame, float_format: str = "{:.4f}") -> str:
    """Minimal markdown table formatter — avoids an extra dependency on `tabulate`."""
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for _, row in df.iterrows():
        cells = []
        for c in cols:
            v = row[c]
            cells.append(float_format.format(v) if isinstance(v, float) else str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _windows_for(
    runs: dict[str, pd.DataFrame], run_ids: list[str], horizons_s: list[float]
) -> list[Window]:
    rng = np.random.default_rng(0)
    windows: list[Window] = []
    for rid in run_ids:
        windows.extend(sample_windows(runs[rid], horizons_s, FIT_STRIDE_S, rng))
    return windows


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate and write docs/RESULTS.md")
    parser.add_argument(
        "--horizons", type=str, default="5,15,30,60", help="minutes, comma-separated"
    )
    parser.add_argument("--data", type=str, default="data/synthetic/")
    parser.add_argument("--params", type=str, default="out/params.json")
    parser.add_argument("--model-dir", type=str, default="out/")
    parser.add_argument("--out", type=str, default="docs/RESULTS.md")
    args = parser.parse_args()

    horizons_min = [float(h) for h in args.horizons.split(",")]
    horizons_s = [h * 60.0 for h in horizons_min]

    params_payload = json.loads(Path(args.params).read_text())
    physics_params = PhysicsParams.from_dict(params_payload["params"])
    fit_info = params_payload["fit_info"]
    test_ids = params_payload["split"]["test"]

    model_dir = Path(args.model_dir)
    gbm = ResidualGBM.load(model_dir / "residual_gbm.joblib")
    quantiles_raw = json.loads((model_dir / "conformal_quantiles.json").read_text())
    quantiles = {float(k): v for k, v in quantiles_raw.items()}
    missing_horizons = [h for h in horizons_s if h not in quantiles]
    if missing_horizons:
        raise KeyError(
            f"Requested horizons {missing_horizons} (s) have no calibrated conformal "
            "quantile — --horizons here must be a subset of the horizons models.train "
            "was run with (physics.fit.FIT_HORIZONS_S by default: 5,15,30,60 min)."
        )

    runs = load_runs(Path(args.data))
    test_windows = _windows_for(runs, test_ids, horizons_s)
    test_df = build_feature_table(test_windows, DEFAULT_SPEC, physics_params)

    predictions = rollout_predictions(test_df, gbm, quantiles)
    horizon_metrics = per_horizon_metrics(
        predictions, "actual_drop", "physics_pred_drop", "ml_pred_drop"
    )
    interval_df = interval_calibration(predictions, "actual_drop", "lower", "upper")

    raw_test_telemetry = pd.concat([runs[rid] for rid in test_ids], ignore_index=True)
    laps_df = laps_table(raw_test_telemetry, interval_df)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig_path = out_path.parent / "error_vs_horizon.png"

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot(
        horizon_metrics["horizon_min"],
        horizon_metrics["physics_mape_pct"],
        marker="o",
        label="Physics baseline",
    )
    ax.plot(
        horizon_metrics["horizon_min"],
        horizon_metrics["ml_mape_pct"],
        marker="o",
        label="Physics + residual GBM",
    )
    ax.set_xlabel("Horizon (minutes)")
    ax.set_ylabel("MAPE on SoC (%)")
    ax.set_title("SoC forecast error vs. horizon (test split)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(fig_path, dpi=150)
    plt.close(fig)

    ml_beats_physics = bool(
        (horizon_metrics["ml_mape_pct"] <= horizon_metrics["physics_mape_pct"]).all()
    )
    comparison_verdict = (
        "The residual model beats the physics baseline at every evaluated horizon."
        if ml_beats_physics
        else "The residual model does **not** beat the physics baseline at every horizon "
        "(see the table — reported as-is, per CLAUDE.md invariant #3)."
    )

    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    sha = git_sha()

    comparison_cols = [
        "horizon_min",
        "n",
        "physics_mape_pct",
        "physics_mae_soc",
        "ml_mape_pct",
        "ml_mae_soc",
    ]
    comparison_table_md = _df_to_markdown(horizon_metrics[comparison_cols])

    md = f"""# Battery Drain & Range Forecast — Results

Generated {generated_at} · git `{sha}`

> **This is a reconstruction trained and evaluated entirely on a synthetic
> vehicle energy simulator (`sim/`), not the original MSU Solar Car
> telemetry.** The real deployment achieved ~6% SoC forecast error; that
> figure came from real data and real driving and is **not reproduced here**.
> Every number below is this model's performance on this repo's synthetic
> data — see [Limitations](#limitations) for what the simulator can't
> capture and why that makes these numbers optimistic relative to a real
> deployment.

## Error vs. Horizon

![SoC error vs. horizon](error_vs_horizon.png)

A single MAPE number hides how error compounds over a long horizon. The
curve above is the headline result: forecast error at 5, 15, 30, and 60
minutes ahead, physics baseline vs. physics + residual GBM.

## Baseline vs. Residual Model, by Horizon

{comparison_table_md}

{comparison_verdict}

## Prediction Interval Calibration

90% split-conformal intervals, calibrated per horizon on the calibration
split (held out from both the physics fit and the GBM's training data).
Empirical coverage on the test split should track the 90% target.

{_df_to_markdown(interval_df)}

## SoC Uncertainty in Race Units

CLAUDE.md invariant #4: the reason anyone built this is to turn a SoC error
band into a charging-stop decision. `soc_per_lap` is the test split's average
SoC consumed per completed lap; `laps_of_uncertainty` is the interval
half-width divided by that.

{_df_to_markdown(laps_df)}

## Physics Baseline Fit

Fit on the training split only ({fit_info["n_runs"]} runs, {fit_info["n_windows"]} windows):

| param | value |
| --- | --- |
| Cd·A (m²) | {physics_params.cda_m2:.4f} |
| Crr | {physics_params.crr:.5f} |
| eta_motor (constant) | {physics_params.eta_motor:.4f} |
| P_aux (W, known — not fit) | {DEFAULT_SPEC.p_aux_w:.1f} |

Fit RMSE on SoC drop (fraction): {fit_info["rmse_soc_drop"]:.5f}
MAE: {fit_info["mae_soc_drop"]:.5f}.
This baseline is included in every table above — the residual model's job is
only to close the remaining gap.

## Limitations

The synthetic generator (`sim/vehicle.py`) includes several effects on
purpose so there is a real residual to learn, but it is still a simplified
model of a real vehicle and real racing. Numbers above are almost certainly
optimistic relative to a real deployment, for reasons including:

- **No regenerative braking and no driver interaction beyond the sampled
  speed/grade profile.** Real drivers react to real-time strategist calls,
  traffic, and weather in ways this generator's fixed per-run parameters
  don't represent.
- **The residual's structure is known.** The GBM is trained on data drawn
  from the same generator distribution it's evaluated on — same efficiency
  map shape, same thermal model, same MPPT loss model, just different
  random draws. A real deployment faces genuine distribution shift (new
  track, new weather regime, pack aging) that this split can't simulate.
- **Single vehicle, single pack chemistry.** `VehicleSpec`/`GeneratorParams`
  are fixed constants for every run; there's no manufacturing variance,
  cell-to-cell imbalance, or pack aging across a season.
- **Grade, irradiance-forecast, and speed-plan inputs are treated as exactly
  known over the horizon** (the "conditional on a plan" framing in
  CLAUDE.md). Real route grade is close to exactly known, but a real
  strategist's speed plan and especially irradiance forecast carry their own
  uncertainty that would need to be propagated through, not assumed away.
- **Conformal intervals are marginal per horizon, not conditional on route
  or weather regime.** Coverage holds on average across the test set; a
  specific unusual run (e.g. a passing storm) can still be miscalibrated.

## Reproduce

```
uv sync
python -m sim.vehicle --runs 50 --out data/synthetic/
python -m physics.fit --data data/synthetic/ --out out/params.json
python -m models.train --model residual_gbm
python -m eval.report --horizons {args.horizons} --out {args.out}
```
"""
    out_path.write_text(md)
    print(f"Wrote {out_path} (+ {fig_path.name})")


if __name__ == "__main__":
    main()
