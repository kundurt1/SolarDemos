# SolarDemos

Five reconstructed telemetry and embedded systems from MSU Solar Car, rebuilt
as standalone demonstrators. Each one is a faithful reconstruction of private
production code — the actual systems that validated hardware, decoded the CAN
bus, forecast range, watched for battery faults, and coordinated subsystems on
the real car — but none of them touch real race data or real hardware here.
Every demo ships its own **synthetic data or simulated hardware layer**, so it
clones and runs end-to-end with no external dependency on anything that never
left the team.

That distinction matters more than it sounds: the point of publishing any of
this is to show the *method* — criteria written before a test runs, splits
that don't leak, features that can't rediscover the answer they're supposed to
predict, contracts that make a subsystem's safety logic testable without a
board. The numbers below are honest about being synthetic-data numbers. None
of them are a claim about what shipped on the actual car.

## At a glance

| Demo | What it does | Stack | Headline result |
|---|---|---|---|
| [`bench-validation`](bench-validation/) | Hardware bench test procedures + harness | Python | 6/6 procedures pass on the healthy board; one real failure (TP-006) committed with its root-cause fix |
| [`anomaly-detection`](anomaly-detection/) | Battery/array anomaly detection for maintenance scheduling | Python, PyTorch, scikit-learn | PR-AUC 0.503 vs. 0.335 baseline; detects 4/4 fault types |
| [`range-model`](range-model/) | Battery drain / range forecast for race strategy | Python, scikit-learn | SoC MAPE 0.056%–0.576% across 5–60 min horizons, beats physics baseline at every horizon |
| [`can-decoder`](can-decoder/) | Raw CAN frame → named telemetry signal decoding | Python | Property-tested bitfield round-trip across Intel/Motorola endianness |
| [`node-framework`](node-framework/) | Manager/worker embedded framework with fault arbitration | C11, FreeRTOS | 10 ms cycle budget met, 25 unit tests, 3 fault-injection scenarios |

## How to run any of them

The four Python demos use [`uv`](https://docs.astral.sh/uv/):
```bash
cd <demo>/
uv sync
pytest
```
Each demo's own README has the exact commands to regenerate its data and
results; nothing here needs a shared setup step. `node-framework` is a C
project built with `make` (see its section below) and needs a local
FreeRTOS-Kernel checkout for the host build/test targets.

---

## `bench-validation`

**What it is.** Bench test procedures for telemetry hardware — packet
integrity, 24h soak/uptime, link margin, power draw, thermal, and brownout
recovery — plus an automated harness that executes them against a device
(simulated here) and emits a signed, timestamped report. The whole point is
making "we validated it" a checkable claim instead of an assertion: pass/fail
criteria are frozen in code and hashed *before* a run produces a number.

**Results.** The nominal (healthy, firmware 1.2.1) campaign passes all six
procedures:

| Procedure | Result | Bar |
|---|---|---|
| TP-001 Packet integrity | drop rate 0.475% | < 1% |
| TP-002 Soak / uptime | uptime 100.0%, 0 unplanned resets | > 99% |
| TP-003 Link margin | 7.3 dB margin | ≥ 6 dB |
| TP-004 Power draw | TX current 0.39% off datasheet | ≤ 10% |
| TP-005 Thermal | 0 thermal shutdowns | 0 |
| TP-006 Brownout recovery | 0 config corruptions across 50 dips | 0 |

Alongside the passing campaign, the repo commits a **real failure and its
fix**: TP-006 against a `marginal-supply` profile (firmware 1.2.0's
non-atomic EEPROM config write) fails with 27/50 torn configs and 27/50 boots
on the wrong radio channel — while still recovering from every single dip.
The root-cause follow-up (`FU-001`) traces it to a ~120 ms non-atomic write
window (6% of every 2 s cycle) and verifies the fix (A/B config slots, fw
1.2.1) closes it: 0/50 on the same seed, same criteria digest.

**What it means.** A reports directory with only passes is a red flag to
anyone who has run a real test campaign — so this one keeps a genuine failure
alongside its diagnosis, and every report carries firmware SHA, harness SHA,
and tree-cleanliness so a reviewer can check what produced a number rather
than trust it.

**How it's implemented.** Criteria are declared once in code, rendered into
the procedure's markdown, and hashed into an append-only lock file
(`procedures/CRITERIA_LOCK.json`) — editing a criterion in place fails the
test suite. `harness/runner.py` drives a device (real over serial, or
`harness/sim_device.py`'s Gilbert-Elliott loss / thermal RC / supply-drift
model) through preflight → execution → verdict, and hashes the verdict into
`run.json` before anything is rendered. `report/render.py` turns a run into
markdown + plots + a tamper-evident content-hash signature
(`report/schema.py` also refuses, at validation time, a time-compressed run
mislabeled as qualification evidence).

```bash
python -m harness.runner --procedure TP-001 --device sim --duration 600
python -m report.render --run out/runs/<id> --out reports/
```

See [`reports/SUMMARY.md`](bench-validation/reports/SUMMARY.md) for the full
campaign table and [`reports/FU-001-torn-config.md`](bench-validation/reports/FU-001-torn-config.md)
for the failure writeup.

---

## `anomaly-detection`

**What it is.** A battery/solar-array anomaly detector that flags
high-temperature and current-spike signatures before they become failures —
so a team can pull a degrading cell during scheduled maintenance instead of
mid-race. Trains and evaluates against a physics-informed synthetic telemetry
generator with injectable fault signatures.

**Results.** Four models compared on 40 synthetic runs (70,199 rows, 0.974%
positive rate), thresholds calibrated to a 1% row-level false-positive budget:

| Model | PR-AUC | Recall @ 1% FPR | False alarms/hr | Fault types detected |
|---|---|---|---|---|
| baseline (fixed thresholds) | 0.335 | 31% | 4.75 | 2/4 (50%) |
| **GRU forecaster** (`tcn`) | **0.503** | **55%** | 13.73 | **4/4 (100%)** |
| residual model | 0.356 | 33% | 3.17 | 3/4 (75%) |
| isolation forest | 0.042 | 11% | 8.10 | 2/4 (50%) |

**What it means.** The metrics are chosen for the actual cost structure: a
missed anomaly can mean a mid-run failure (DNF-level cost); a false alarm
costs about an hour of maintenance pulling a healthy cell. Accuracy is
deliberately never reported — on a <1% positive class, an always-"nominal"
model scores over 99% and catches nothing. Lead time (time between first
alert and failure) is reported honestly near-zero for the current-spike fault,
which has no useful precursor by design.

**How it's implemented.** Causal, trailing-window features only (rolling
aggregates, per-cell deviation from pack median, thermal gradients) — no
future leakage, and splits are by *run*, never by row, so a rolling window
can't smuggle test data into training. The best model (`models/tcn.py`) is
actually a small single-layer PyTorch GRU forecaster despite its filename:
predicts a pack-level signal from a trailing window, scores anomalies by
standardized forecast error. Every run stamps its config, metrics, and git SHA.

```bash
make data && make train && make report
```

See [`docs/RESULTS.md`](anomaly-detection/docs/RESULTS.md) for the full table
and caveats, and [`docs/figs/`](anomaly-detection/docs/figs/) for the
committed PR-curve and lead-time plots.

---

## `range-model`

**What it is.** A battery drain and range forecast: given telemetry up to now
and a planned route, predict state-of-charge at a future horizon so the team
knows how much slack to leave before a mandatory charging stop. Trained and
evaluated entirely against a physics-based synthetic energy simulator.

**Results.** A physics energy-balance model (least-squares fit: drag, rolling
resistance, motor efficiency) plus a gradient-boosted residual model beats the
physics baseline alone at every horizon:

| Horizon | Physics-only MAPE | Physics + GBM MAPE |
|---|---|---|
| 5 min | 0.083% | **0.056%** |
| 15 min | 0.217% | **0.119%** |
| 30 min | 0.419% | **0.235%** |
| 60 min | 0.801% | **0.576%** |

90% split-conformal prediction intervals come out well-calibrated (empirical
coverage 0.96–1.00), which translates to **0.34 to 3.27 laps of uncertainty**
at 5 through 60 minutes out.

**What it means.** A strategist plans in laps, not SoC percent — an interval
you can't put error bars on can't be planned against. The compounding-error
curve is the real message: short-horizon forecasts are tight (±0.34 laps),
but an hour-ahead plan carries ±3.3 laps of slack, which is what actually
drives when to call a charging stop.

**How it's implemented.** The residual GBM is trained only on the gap between
actual and physics-predicted SoC drop, using **plan-aggregate features**
(horizon, mean/max speed, mean |accel|, total climb, irradiance mean/std) —
deliberately not the raw speed trace, so it learns *why* physics is wrong
(driver aggressiveness, heat, cloud volatility) rather than re-deriving drag.
Splits are by run so windows never leak across train/cal/test.

```bash
python -m sim.vehicle --runs 50 --out data/synthetic/
python -m physics.fit --data data/synthetic/ --out out/params.json
python -m models.train --model residual_gbm
python -m eval.report --horizons 5,15,30,60 --out docs/RESULTS.md
```

See [`docs/RESULTS.md`](range-model/docs/RESULTS.md) — including its
Limitations section, which is upfront that these synthetic numbers are
optimistic (no distribution shift between train and test, single vehicle/pack,
plan inputs assumed exactly known).

---

## `can-decoder`

**What it is.** Turns raw CAN bus frames (11-bit ID + up to 8 data bytes)
into structured, named telemetry signals — `pack_temp_c`, `soc_pct`,
`motor_temp_c`, `throttle_pct`, and more — using a DBC signal-layout
definition, across four subsystems (BMS, MPPT, motor, driver).

**Results.** The correctness claim is a property test, not a fixed example
set: for every signal in the DBC, `hypothesis` generates random values across
its valid range, encodes them into a frame, decodes them back, and asserts
the round trip survives within quantization error — across both Intel
(little-endian) and Motorola (big-endian) signal layouts. A `--stats` mode
reports frames/sec by ID, unknown-ID counts, and decode error rate on live or
replayed traffic.

**What it means.** Endianness bugs in bitfield extraction are, per the
project's own framing, the number one source of silent, plausible-looking,
wrong telemetry — a temperature reading that looks fine but isn't. Proving the
bitfield layer round-trips correctly for every signal, in both byte orders, is
what lets the pit actually trust a live number. Unknown CAN IDs are counted
and logged rather than dropped or treated as fatal, because a real bus always
carries frames you don't own.

**How it's implemented.** `decode/` is a pure `(frame, dbc) -> signals`
function with no I/O; `dbc/parser.py` is a hand-rolled, stdlib-only DBC parser
supporting multiplexed signals; `sources/` plugs in synthetic, logfile
(.asc/.log/.csv replay), or live PCAN input (lazily imported, so the repo has
zero hardware dependency by default); `sinks/` handles pandas/Parquet output
and a live stdout tail.

```bash
uv run python -m decode.cli --source synthetic --duration 30 --tail
uv run python -m decode.cli --source synthetic --duration 10 --stats
```

A committed synthetic capture lives at
[`data/captures/run_01.asc`](can-decoder/data/captures/run_01.asc) (440 frames).

---

## `node-framework`

**What it is.** A manager/worker embedded framework in C11 on FreeRTOS: a
fixed-period manager polls four simulated STM32 worker subsystems (BMS, MPPT,
motor, driver), aggregates them into one vehicle snapshot, arbitrates faults
by fixed precedence, and forces the vehicle into a SAFE state when required —
rebuilt against a simulated hardware layer so it builds and runs on a laptop
with no board attached.

**Results.** A 10 ms manager cycle budget is instrumented end-to-end: the
scheduler tracks worst observed cycle time and a deadline-miss count, printed
in a live status line. Fault precedence is fixed
(`BMS_CRITICAL > MOTOR_FAULT > MPPT_FAULT > DRIVER_FAULT`); three consecutive
missed reports mark a worker DEAD and can force SAFE. Three fault-injection
scenarios exercise this directly (`bms-dropout`, `mppt-brownout`,
`driver-babble`), and a 25-test Unity suite covers the arbitrator, scheduler,
fault logic, and simulated CAN bus, entirely host-side. The build is
`-Wall -Wextra -Werror` with no dynamic allocation after init.

**What it means.** Four independently-developed subsystems integrate through
one generic worker contract — the manager never knows "what a BMS is," so
adding a fifth subsystem is filling in one struct and registering it. The
fault precedence, dead-worker detection, and SAFE-mode logic are the
safety-critical guarantees a race car actually depends on, and they're
unit-tested and reproducible on a laptop, not only discoverable on a bench.

**How it's implemented.** The `worker_node_t` contract exposes
`init`/`poll`/`apply`/`on_timeout`, structurally prevented from blocking,
allocating, or taking a low-priority mutex — `poll`/`apply` only touch a
CAN interface backed by zero-timeout overwrite/peek queues. `scheduler.c` has
no FreeRTOS dependency at all, which is what makes it host-testable;
`rtos/tasks.c` is the one place stack sizes, priorities, and static task
creation live.

```bash
make host                    # builds ./build/vehicle_sim (needs FreeRTOS-Kernel checked out)
./build/vehicle_sim --duration 60
make test                    # 25 Unity tests, host-side, no board needed
./build/vehicle_sim --duration 3 --scenario bms-dropout
```

See [`docs/ARCHITECTURE.md`](node-framework/docs/ARCHITECTURE.md) for a
Mermaid sequence diagram and a table of which invariant is enforced where.

---

## Repo layout

```
SolarDemos/
  bench-validation/     bench test procedures + harness + signed reports
  anomaly-detection/    battery/array anomaly detection, synthetic telemetry
  range-model/          SoC/range forecast, physics model + residual GBM
  can-decoder/          CAN frame -> telemetry signal decoding
  node-framework/        manager/worker C framework on FreeRTOS
```

Each demo keeps its own `README.md`, `CLAUDE.md`, and test suite — this file
is the map; the demo directories are the territory.
