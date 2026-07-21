---
id: TP-003
version: "1.0"
title: Link margin — drop rate vs. attenuation sweep
criteria_digest: sha256:4512714593221175a5662631aa4023d4e79be2e4599af4b58e87984de200003c
supersedes: null
---

# TP-003 — Link margin

## 1. Purpose

Measure how much signal the link can lose before it stops working, by sweeping
attenuation and watching the drop rate.

TP-001 tells you the link works at nominal path loss. It does not tell you
whether it works because the design is sound or because you happened to test it
10 cm from the receiver. A car on the far side of a track has tens of dB less
signal than a bench. Margin is the difference between "it worked on the bench"
and "it will work at the far hairpin", and it is the number this procedure
exists to produce.

## 2. Equipment

- Telemetry board under test, at its production firmware revision.
- Receiver station.
- **Programmable step attenuator** in the RF path, calibrated, with at least
  30 dB of range in steps no coarser than 1 dB. This is bench equipment, not part
  of the DUT.
- Bench supply at 3.30 V nominal.
- Harness capabilities required: `PacketLink`, `RadioStateControl`,
  `AttenuatorControl`.

## 3. Setup

1. Conducted path if at all possible — attenuator in line between board and
   receiver — rather than over the air. An over-the-air sweep measures the room
   as much as the radio, and the room is not coming to the race.
2. Record the nominal path attenuation: the attenuator setting that reproduces
   the link budget the car is expected to see. All margin figures are relative to
   this point, so if it is wrong, every number below is wrong.
3. Device thermally settled, as in TP-001.

## 4. Steps

1. Record firmware version and SHA, harness SHA, attenuator calibration date,
   nominal path attenuation.
2. For each attenuation step from nominal to nominal + 30 dB, in 1 dB steps:
   1. Set the attenuator and allow the link to settle (≥ 2 s).
   2. Transmit a fixed number of packets (≥ 2 000) with harness-generated
      sequence numbers. **Use at least 10 000 unless you have a reason not to.**
      2 000 is a floor and it is not a sufficient one: loss is bursty, so the
      variance on a drop-rate estimate is roughly the mean burst length worse
      than you would get from independent coin flips. At 2 000 packets the
      2σ band on a healthy 0.3% link reaches ~1.1%, which means a link with
      8 dB of genuine margin can fail the 1% criterion on measurement noise
      alone — and the margin you compute from that curve is whatever the noise
      did that afternoon. At 10 000 the band is ~0.65% and the number means
      something. Budget the time: a sweep worth quoting takes a few hours.
   3. Record the full TP-001 counter set for that step.
3. Sweep in one direction only, low attenuation to high. A bidirectional sweep
   invites hysteresis in the receiver's AGC to be read as margin.
4. Compute drop rate per step.
5. Compute **link margin**: the attenuation at which the drop-rate curve first
   crosses 1%, linearly interpolated between the bracketing steps, minus the
   nominal path attenuation.

## 5. Pass / fail criteria

Written before the test is run. Never edited to match a result.

A note on C3, which checks the measurement rather than the device: drop rate must
rise monotonically as you take signal away. If it does not — if 12 dB is worse
than 14 dB — the sweep is measuring noise, or the steps are too short, or
something in the path is not what you think it is. A non-monotonic waterfall does
not mean the radio is interesting; it means the number you are about to quote is
not trustworthy, and the procedure should fail rather than hand you a margin
figure computed from a curve that wanders.

<!-- BEGIN GENERATED CRITERIA — edit harness/procedures/tp003.py, then `python -m harness.tools.sync --write` -->
| ID | Criterion | Evaluated as | Notes |
|----|-----------|--------------|-------|
| TP-003-C1 | At least 6 dB of link margin above the nominal path loss before drop rate reaches 1% | `link_margin_db >= 6 dB` | margin = attenuation at which the drop-rate curve crosses 1%, linearly interpolated between sweep steps, minus nominal path attenuation |
| TP-003-C2 | Drop rate below 1% at nominal path attenuation | `drop_rate_at_nominal_pct < 1 %` | the sweep must start from a link that already meets TP-001's bar |
| TP-003-C3 | Drop rate is monotonically non-decreasing across the attenuation sweep | `sweep_monotonic == true` | a non-monotonic waterfall means the sweep is measuring noise, not margin; this criterion checks the measurement, not the device |
<!-- END GENERATED CRITERIA -->

## 6. Data recorded

- Per attenuation step: attenuation, packets sent, full counter set, drop rate,
  mean RSSI.
- Derived: link margin in dB, drop rate at nominal, monotonicity check.
- The full waterfall curve, plotted, with the 1% crossing marked.
- **The shape of the knee, not only its location.** A link with 8 dB of margin
  that goes from 0.4% to 30% across 3 dB has margin, but past it there is a cliff
  rather than a slope — the car will not degrade, it will disappear. That is a
  materially different thing to hand a race engineer than a gentle roll-off, and
  the report should say which one it found.
- Provenance: firmware SHA, harness SHA, timestamp, attenuator calibration.

## 7. Revision history

| Version | Change | Rationale |
|---------|--------|-----------|
| 1.0 | Initial | — |
