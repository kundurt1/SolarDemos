# Battery & Array Anomaly Detection

**This is a reconstruction.** It rebuilds an anomaly-detection model I
originally built on MSU Solar Car battery and solar-array telemetry, which
flagged high-temperature and current-spike signatures *before* they became
failures — letting the team replace degrading cells and catch overheating
packs during scheduled maintenance instead of mid-race.

The original training data was the team's real telemetry and is not
published. Everything in this repo runs against a **physics-informed
synthetic telemetry generator** (`data/generator.py`) with injectable fault
signatures (`data/faults.py`), so the entire pipeline — data, features,
models, evaluation — trains and evaluates end-to-end from a clean clone.
Any numbers in `docs/RESULTS.md` are therefore about this synthetic dataset,
not the real car.

## The problem this solves

This is a **maintenance-scheduling** problem, not a leaderboard:

- A **missed** anomaly means a failure mid-run — a DNF. Cost: enormous.
- A **false** anomaly means someone pulls a good cell during maintenance.
  Cost: about an hour.

So every model here is tuned for **high recall at an operationally
tolerable false-alarm rate**, and `docs/RESULTS.md` states exactly what that
rate costs in false alarms per hour of driving. The positive class is under
1% of all rows, so **accuracy is never reported** — a model that always
predicts "nominal" would score >99% accuracy and catch nothing.

## Failure signatures modeled

| Signature | What it looks like |
|---|---|
| Thermal runaway precursor | One cell's temperature drifts off the pack mean, slowly, over tens of minutes. Absolute temperature stays "fine" the whole time. |
| Current spike | A brief, high-magnitude pack-current excursion under load. *Is* the failure — there's no useful precursor, so its lead time is honestly near zero. |
| Cell divergence | One cell's internal resistance rises, so its voltage sags relative to its siblings under the same pack current. The classic degrading-cell tell. |
| Array string dropout | One MPPT string's current collapses while irradiance — inferred from the other strings — stays constant. |

## Architecture

```
data/
  generator.py     # nominal telemetry: driving profile -> pack behavior
  faults.py        # injectable fault signatures, labeled with onset/failure time
  loaders.py       # load runs, split by RUN (never by row)
features/
  windows.py       # trailing (causal) rolling aggregates
  residuals.py     # per-cell deviation from pack median -- the key feature
  thermal.py       # dT/dt, thermal gradient, rolling thermal residual
  pipeline.py       # assembles a run's full causal feature matrix
models/
  baseline.py           # fixed thresholds, calibrated from nominal data -- the bar every model must clear
  isolation_forest.py   # sklearn IsolationForest over the full feature vector
  residual_model.py      # predict expected value from operating point, flag large residuals
  tcn.py                 # small PyTorch GRU forecaster, flags large forecast error
eval/
  metrics.py       # PR-AUC, recall @ fixed false-alarm budget
  events.py        # per-event detection + lead time + false-alarm episodes/hour
  report.py        # writes docs/RESULTS.md and docs/figs/*
tests/
```

## Build / run / test

```bash
uv sync

python -m data.generator --config configs/data.yaml --out data/synthetic/

python -m models.train --model baseline         --config configs/baseline.yaml
python -m models.train --model isolation_forest --config configs/isoforest.yaml
python -m models.train --model residual         --config configs/residual.yaml
python -m models.train --model tcn              --config configs/tcn.yaml

python -m eval.report --out docs/RESULTS.md

pytest
ruff check .
mypy .
```

See [`docs/RESULTS.md`](docs/RESULTS.md) for the current numbers: PR-AUC,
recall at a stated false-alarm budget, the false-alarm rate that budget
actually costs (episodes/hour, not raw row FPR), per-event detection rate
broken down by fault type, and the lead-time distribution — plus whether
the ML models actually beat the fixed-threshold baseline, reported honestly
either way.

## Invariants (see `CLAUDE.md` for the full list)

1. Splits are by run, never by row — a random row split would leak across a
   rolling window and fake the numbers.
2. PR-AUC and recall @ a fixed false-alarm budget are headlined; accuracy on
   the <1% positive class never is.
3. Lead time is reported per-event (median minutes between the first true
   alert and the labeled failure), not per-row.
4. The fixed-threshold baseline is always in the results table.
5. Feature computation is causal — no feature may use data from after the
   prediction timestamp (`tests/test_causal.py` asserts this directly).
