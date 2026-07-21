# Battery Drain & Range Forecast

A reconstruction of a predictive model originally deployed on MSU Solar Car
in-vehicle telemetry to forecast battery drain and give the team a known
range estimate to time charging stops against. **This repo trains and
evaluates on a synthetic vehicle energy simulator** (`sim/`) built from the
underlying physics (drag, rolling resistance, grade, motor efficiency, solar
input) — not the team's real telemetry. Numbers in `docs/RESULTS.md` describe
this model's performance on this synthetic data; they are not a claim about
the real deployment. See `docs/RESULTS.md`'s Limitations section for why real
performance would differ.

## The forecasting problem

> Given telemetry up to time `t` and a planned route/driving profile for
> `[t, t+H]`, predict state-of-charge at `t+H`.

This is conditional on a plan (future speed/grade are inputs, not unknowns to
extrapolate), and the horizon `H` is long (minutes to an hour) — error
compounds, so the model is evaluated as a curve across horizons, not a single
number.

## Approach

A physics energy-balance model (`physics/`) with a small set of fitted
parameters (Cd·A, Crr, motor efficiency, aux load) is the baseline. A gradient
boosted model (`models/residual_gbm.py`) is trained only on the *residual* —
what the physics baseline misses — using plan aggregates (mean/max speed,
climb, distance, irradiance stats) as features, so it can't simply
rediscover drag from scratch. Prediction intervals come from split conformal
calibration, per horizon. See `CLAUDE.md` for the full design rationale.

## Build / run / test

```
uv sync
python -m sim.vehicle --runs 50 --out data/synthetic/
python -m physics.fit --data data/synthetic/ --out out/params.json
python -m models.train --model residual_gbm
python -m eval.report --horizons 5,15,30,60 --out docs/RESULTS.md
pytest
```

`docs/RESULTS.md` is the deliverable: it leads with the error-vs-horizon
curve, includes the physics baseline in every table, reports SoC error
translated into laps-of-uncertainty, and ends with an honest limitations
section.

## Layout

```
sim/       physics forward simulator — also the synthetic data generator
physics/   the fittable physics baseline
models/    residual GBM + split-conformal intervals + multi-horizon rollout
eval/      metrics, SoC-error -> laps translation, docs/RESULTS.md generator
common/    shared types, constants, run-level train/cal/test split
tests/     invariant tests (energy conservation, monotonicity, split-by-run, ...)
```
