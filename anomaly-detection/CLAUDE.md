# CLAUDE.md — Battery & Array Anomaly Detection

## What this is
A reconstruction of the Python anomaly detection model I built on MSU Solar Car
battery and solar array telemetry — flagging high-temperature and current-spike
signatures *before* they became failures, so the team replaced degrading cells
and caught overheating packs during scheduled maintenance instead of mid-run.

Real training data was the team's telemetry and is not published. This repo
ships a **physics-informed synthetic telemetry generator** with injectable
fault signatures, so the whole pipeline trains and evaluates from a clean clone.

README: reconstruction, synthetic data, and say so plainly.

## The actual operational problem
This is *not* a leaderboard problem. It is a maintenance-scheduling problem:

- A **missed** anomaly = a failure mid-run = a DNF. Cost: enormous.
- A **false** anomaly = someone pulls a good cell during maintenance. Cost: an hour.

So the model is tuned for **high recall at an operationally tolerable false
alarm rate**, and the repo must say what that rate is. Anyone who optimizes
this for accuracy has misunderstood the problem — the positive class is <1%
and accuracy is meaningless.

## Failure signatures to model
- **Thermal runaway precursor** — one cell's temp drifting off the pack mean,
  slowly, over tens of minutes. Absolute temp still "fine."
- **Current spike** — brief, high-magnitude pack current excursions under load.
- **Cell divergence** — one cell's voltage sagging relative to siblings under
  the same load. The classic degrading-cell tell.
- **Array string dropout** — one MPPT string's current collapsing while
  irradiance (inferred from sibling strings) stays constant.

Each is a generator in `data/faults.py` with a tunable severity and onset time.

## Architecture
```
data/
  generator.py     # nominal telemetry: driving profile → pack behavior
  faults.py        # injectable fault signatures, labeled with onset time
  loaders.py
features/
  windows.py       # rolling windows — this is a time-series problem
  residuals.py     # per-cell deviation from pack mean/median (the key feature)
  thermal.py       # temp gradient, dT/dt, thermal residual
models/
  baseline.py      # fixed thresholds — the bar every model must clear
  isolation_forest.py
  residual_model.py  # predict expected value, flag large residuals
eval/
  metrics.py       # PR-AUC, recall @ fixed FPR, *lead time before failure*
  report.py
tests/
```

## Invariants
1. **Splits are by run, never by row.** Random row splits leak across a rolling
   window and produce fake scores. This is the single easiest way to make this
   repo worthless.
2. Report **PR-AUC and recall @ a fixed false-alarm budget**. Never headline
   accuracy on a <1% positive class.
3. Report **lead time**: median minutes between first true alert and the labeled
   failure onset. An alert 10 seconds before failure has no operational value —
   that is the number a race engineer actually cares about.
4. The fixed-threshold baseline is always in the results table. If the ML model
   doesn't beat it, the honest finding is that it doesn't, and that goes in
   `docs/RESULTS.md`.
5. Feature computation is causal. No feature may use data from after the
   prediction timestamp. Assert this in tests.

## Build / run / test
```
uv sync
python -m data.generator --runs 40 --out data/synthetic/
python -m models.train --model residual --config configs/residual.yaml
python -m eval.report --out docs/RESULTS.md
pytest
```

## Conventions
- Python 3.11+, typed, `ruff` + `mypy` clean. Configs in YAML, not argparse sprawl.
- Every experiment writes a run dir: config, metrics, plots, git SHA. No
  unreproducible numbers.
- Plots go to `docs/figs/` and are committed. A reviewer should see the
  precision-recall curve without running anything.

## Tasks I want help with
- Make `data/generator.py` physically plausible: pack current follows a driving
  profile, cell temp lags current with realistic thermal mass.
- Implement lead-time metric properly (per-event, not per-row).
- `docs/RESULTS.md`: baseline vs. models, with the false-alarm budget stated
  and the lead-time distribution plotted.