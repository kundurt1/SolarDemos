# Battery Drain & Range Forecast — Results

Generated 2026-07-21 18:01 UTC · git `nogit`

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

| horizon_min | n | physics_mape_pct | physics_mae_soc | ml_mape_pct | ml_mae_soc |
| --- | --- | --- | --- | --- | --- |
| 5.0000 | 426.0000 | 0.0832 | 0.0008 | 0.0563 | 0.0005 |
| 15.0000 | 376.0000 | 0.2170 | 0.0021 | 0.1194 | 0.0011 |
| 30.0000 | 300.0000 | 0.4190 | 0.0040 | 0.2349 | 0.0022 |
| 60.0000 | 150.0000 | 0.8011 | 0.0077 | 0.5760 | 0.0054 |

The residual model beats the physics baseline at every evaluated horizon.

## Prediction Interval Calibration

90% split-conformal intervals, calibrated per horizon on the calibration
split (held out from both the physics fit and the GBM's training data).
Empirical coverage on the test split should track the 90% target.

| horizon_s | horizon_min | empirical_coverage | mean_interval_width_soc |
| --- | --- | --- | --- |
| 300.0000 | 5.0000 | 0.9765 | 0.0035 |
| 900.0000 | 15.0000 | 0.9574 | 0.0059 |
| 1800.0000 | 30.0000 | 1.0000 | 0.0169 |
| 3600.0000 | 60.0000 | 1.0000 | 0.0338 |

## SoC Uncertainty in Race Units

CLAUDE.md invariant #4: the reason anyone built this is to turn a SoC error
band into a charging-stop decision. `soc_per_lap` is the test split's average
SoC consumed per completed lap; `laps_of_uncertainty` is the interval
half-width divided by that.

| horizon_s | horizon_min | empirical_coverage | mean_interval_width_soc | soc_per_lap | laps_of_uncertainty |
| --- | --- | --- | --- | --- | --- |
| 300.0000 | 5.0000 | 0.9765 | 0.0035 | 0.0052 | 0.3411 |
| 900.0000 | 15.0000 | 0.9574 | 0.0059 | 0.0052 | 0.5660 |
| 1800.0000 | 30.0000 | 1.0000 | 0.0169 | 0.0052 | 1.6357 |
| 3600.0000 | 60.0000 | 1.0000 | 0.0338 | 0.0052 | 3.2713 |

## Physics Baseline Fit

Fit on the training split only (30 runs, 3744 windows):

| param | value |
| --- | --- |
| Cd·A (m²) | 0.0783 |
| Crr | 0.00100 |
| eta_motor (constant) | 0.6276 |
| P_aux (W, known — not fit) | 60.0 |

Fit RMSE on SoC drop (fraction): 0.00614
MAE: 0.00399.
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
python -m eval.report --horizons 5,15,30,60 --out docs/RESULTS.md
```
