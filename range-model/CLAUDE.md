# CLAUDE.md — Battery Drain & Range Forecast

## What this is
A reconstruction of the predictive model I deployed on MSU Solar Car in-vehicle
telemetry to forecast battery drain within ~6% error — giving the team a known
range estimate to time charging stops against, which let us complete ~10% more
laps per charge.

Real data was the team's; this repo trains on a **synthetic vehicle energy
simulator** built from the actual physics (drag, rolling resistance, grade,
motor efficiency, solar input). README says reconstruction + synthetic.

The 6% figure came from the real deployment. Do not present this repo's numbers
as that number. Report what *this* model achieves on *this* data, and say so.

## The forecasting problem, stated precisely
> Given telemetry up to time `t` and a planned route/driving profile for
> `[t, t+H]`, predict state-of-charge at `t+H`.

Two things follow from that and shape every design decision:
- It is **conditional on a plan**, not a pure extrapolation. Future speed and
  grade are inputs, not unknowns.
- The horizon `H` is long (tens of minutes to hours). Error compounds. A
  per-step model that looks great at 1s ahead can be useless at 1 hour.

## Why a physics baseline comes first
Energy out of the pack is mostly determined by:

```
P_drive = (½ρ·Cd·A·v³) + (Crr·m·g·v) + (m·g·sin(θ)·v) + (m·a·v)
P_pack  = P_drive / η_motor  −  P_solar(irradiance, array_eff)
SoC(t+H) = SoC(t) − ∫ P_pack dt / E_pack
```

That model, with fitted `Cd·A`, `Crr`, and `η`, is the baseline. It is a
*strong* baseline. The ML model's job is to learn the residual — the part the
physics misses (temperature effects on pack capacity, MPPT tracking losses,
driver behavior). **Learn the residual, don't replace the physics.** A neural
net that ignores `v³` and rediscovers it from 40 runs of data is a worse model
and a worse story in an interview.

## Architecture
```
sim/
  vehicle.py        # physics forward model — also the data generator
  driving_profiles.py  # lap profiles, speed traces, grade
  solar.py          # irradiance → array power
physics/
  energy_model.py   # the baseline, with fittable parameters
  fit.py            # least-squares fit of Cd·A, Crr, eta on training runs
models/
  residual_gbm.py   # gradient boosting on physics residual
  seq_model.py      # optional: GRU over telemetry window
  horizon.py        # multi-horizon rollout + error accumulation
eval/
  metrics.py        # MAPE on SoC @ H ∈ {5, 15, 30, 60} min; calibration
  laps.py           # translate SoC error → "laps until you must charge"
tests/
```

## Invariants
1. **Split by run.** Same rule as the anomaly repo, same reason.
2. Evaluate at **multiple horizons** and report the error curve. A single MAPE
   number hides the compounding that matters operationally.
3. The physics baseline is in every results table. If the ML model doesn't beat
   it, say so.
4. Report the metric in **race units too**: "±X% SoC at 30 min ⇒ ±Y laps of
   uncertainty." That translation is the reason anyone built this.
5. Prediction intervals, not just point estimates. A range estimate you can't
   put error bars on is not something a strategist can plan a charging stop
   against.

## Build / run / test
```
uv sync
python -m sim.vehicle --runs 50 --out data/synthetic/
python -m physics.fit --data data/synthetic/ --out out/params.json
python -m models.train --model residual_gbm
python -m eval.report --horizons 5,15,30,60 --out docs/RESULTS.md
pytest
```

## Invariant tests worth writing
- Energy conservation in `sim/vehicle.py`: integrate power out, compare to SoC
  drop, assert closure within tolerance.
- Monotonicity: holding everything else fixed, higher average speed ⇒ higher
  energy per lap. If the model violates that, it learned noise.

## Conventions
- Python 3.11+, typed, ruff/mypy clean. SI units everywhere, in variable names.
- Every experiment writes config + metrics + git SHA to a run dir.
- `docs/RESULTS.md` is the deliverable, and it leads with the error-vs-horizon
  curve.


## Tasks I want help with
- Calibrated prediction intervals (quantile regression or conformal).
- The SoC-error → laps-of-uncertainty translation in `eval/laps.py`.
- An honest limitations section: what the synthetic generator can't capture,
  and why that means these numbers are optimistic.