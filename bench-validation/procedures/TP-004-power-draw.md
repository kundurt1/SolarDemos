---
id: TP-004
version: "1.0"
title: Power draw — current per radio state vs. datasheet
criteria_digest: sha256:8189f440bd351523bcf097c04d2885c66b918311239b1c1ba2bd62d36a8d8496
supersedes: null
---

# TP-004 — Power draw

## 1. Purpose

Measure current draw in each radio state and compare it against the vendor
datasheet.

On a solar car every milliamp is budgeted, and telemetry is a pure cost — it wins
no races, it only tells you how the race is going. But the deeper reason for this
procedure is diagnostic: a board drawing 30% more TX current than its datasheet
says is not merely expensive, it is *not the board you think it is*. Current draw
is the cheapest available check that the hardware matches its own documentation,
and it catches assembly faults, wrong parts, and firmware that never actually
enters sleep.

## 2. Equipment

- Telemetry board under test, at its production firmware revision.
- Current measurement in the supply line: a calibrated shunt plus instrumentation
  amplifier, or a source-measure unit. Must resolve at least 10 µA to make the
  sleep-state figure meaningful.
- Bench supply at 3.30 V nominal, logged.
- Vendor datasheet, revision recorded — the expectation is
  `procedures/data/datasheet-rev-a.toml`.
- Harness capabilities required: `PacketLink`, `RadioStateControl`,
  `CurrentSense`.

## 3. Setup

1. Device thermally settled at room ambient. Current is temperature-dependent;
   a warm board draws differently from a cold one.
2. Supply voltage measured **at the board**, not at the supply's front panel.
   Lead drop at 200 mA is not nothing, and it will make your figures wrong in the
   direction that flatters them.
3. Nothing else on the supply rail.

## 4. Steps

1. Record firmware version and SHA, harness SHA, datasheet revision, ambient,
   supply voltage at the board.
2. For each radio state — `sleep`, `idle`, `rx`, `tx` — in that order:
   1. Command the state and wait ≥ 5 s for it to settle.
   2. Sample current for ≥ 60 s at ≥ 10 Hz.
   3. Record mean, standard deviation, min, max.
3. For the `tx` state, transmit continuously at production packet rate and TX
   power while sampling. TX current measured while not actually transmitting is
   a number about nothing.
4. Compare each state's mean against the datasheet figure for that state.
5. Compute the deviation as a percentage of the datasheet figure, **absolute
   value**.

## 5. Pass / fail criteria

Written before the test is run. Never edited to match a result.

Two notes on how these bars are set.

**The deviation is absolute.** Drawing much *less* current than the datasheet
predicts is a finding, not a bonus. It usually means the state was never entered
— a radio that "sleeps" at 40 µA when the datasheet says 1.2 mA is not
efficient, it is broken in a way that will cost you the link.

**The sleep bar is looser than the others, on purpose.** Sleep current is small
enough that shunt and amplifier error are a large fraction of the reading. A 10%
bar there would be measuring the bench, not the board, and would fail runs for
reasons that have nothing to do with the device. Setting it at 20% is a statement
about the measurement's resolution, and it was made here, before any measurement,
rather than after one came in at 14%.

<!-- BEGIN GENERATED CRITERIA — edit harness/procedures/tp004.py, then `python -m harness.tools.sync --write` -->
| ID | Criterion | Evaluated as | Notes |
|----|-----------|--------------|-------|
| TP-004-C1 | Mean TX current within 10% of the datasheet figure | `current_tx_delta_pct <= 10 %` | absolute deviation; drawing far less than the datasheet is also a finding |
| TP-004-C2 | Mean RX current within 10% of the datasheet figure | `current_rx_delta_pct <= 10 %` | — |
| TP-004-C3 | Mean idle current within 10% of the datasheet figure | `current_idle_delta_pct <= 10 %` | — |
| TP-004-C4 | Mean sleep current within 20% of the datasheet figure | `current_sleep_delta_pct <= 20 %` | wider than the active states on purpose: sleep current is small enough that shunt measurement error dominates, and a tighter bar would be measuring the bench rather than the device |
<!-- END GENERATED CRITERIA -->

## 6. Data recorded

- Per radio state: mean, standard deviation, min, max current in mA; sample
  count; sample rate.
- Datasheet figure per state and the revision it came from.
- Derived: absolute percentage deviation per state.
- Measured vs. datasheet plotted per state with the tolerance band drawn, so the
  margin is visible rather than merely computed.
- Provenance: firmware SHA, harness SHA, timestamp, datasheet revision, ambient,
  supply voltage at the board.

## 7. Revision history

| Version | Change | Rationale |
|---------|--------|-----------|
| 1.0 | Initial | — |
