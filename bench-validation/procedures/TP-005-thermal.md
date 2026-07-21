---
id: TP-005
version: "1.0"
title: Thermal — sustained TX at elevated ambient
criteria_digest: sha256:277d3d959d561eab2653d31f95ddbb4cf69bdae697ea5310a33bf247a97de31a
supersedes: null
---

# TP-005 — Thermal

## 1. Purpose

Establish that the telemetry board survives sustained transmission at the ambient
temperature it will actually see, and quantify how much thermal headroom it has.

The board lives in a sealed car body, in the sun, next to a battery pack, with no
airflow worth speaking of. Every other procedure in this repo is run at a
comfortable 22 °C, which is a temperature the device will never experience in
competition. This procedure exists because "it works on the bench" and "it works
in the car" differ by about 30 °C, and because temperature is the great
aggravator: marginal timing, marginal watchdogs and marginal RF all fail here
first.

## 2. Equipment

- Telemetry board under test, at its production firmware revision.
- **Thermal chamber** capable of holding 55 °C ± 2 °C, with the DUT mounted as it
  is in the car — same orientation, same standoffs, same lack of airflow. A board
  in free air in a chamber is not the board in the car.
- Receiver station outside the chamber, at nominal path attenuation.
- Bench supply at 3.30 V nominal.
- Die temperature readable from the device.
- Harness capabilities required: `PacketLink`, `RadioStateControl`,
  `ThermalSense`, `AmbientControl`.

## 3. Setup

1. Chamber setpoint 55 °C. This is the design ambient: roughly a closed car body
   in Australian sun. If your event is somewhere colder, this procedure is still
   the right test, run at your number, and you should bump the version and say
   so rather than quietly running it at 40 °C.
2. Device mounted as in the vehicle, powered off, soaking at setpoint for
   ≥ 30 minutes before the run starts. You are testing the device at 55 °C, not
   the device warming up.
3. Receiver and attenuator outside the chamber at room temperature — the chamber
   should heat the DUT, not the test equipment.

## 4. Steps

1. Record firmware version and SHA, harness SHA, chamber setpoint, and the die
   temperature at the moment TX begins.
2. Begin continuous TX at production packet rate and TX power, with
   harness-generated sequence numbers.
3. Sample die temperature at ≥ 1 Hz for the full run.
4. Run for at least 1 hour (3 600 s).
5. **Judge the criteria only after the thermal transient has settled.** The die
   rises for several minutes after TX starts; a peak taken during the transient
   under-reports the steady-state temperature, and a run stopped early will pass a
   test the device would have failed at minute 20. Settled means the die
   temperature has changed by less than 1 °C over 5 minutes.
6. Record every reset, with reason. A thermal shutdown is a hard fail; a watchdog
   reset at temperature is a finding worth cross-referencing against TP-002.
7. Compute headroom: the shutdown threshold minus the settled peak die
   temperature.

## 5. Pass / fail criteria

Written before the test is run. Never edited to match a result.

A note on C2, which is the criterion that earns this procedure its keep: **not
shutting down is not the same as having margin.** A board that settles at 84 °C
against an 85 °C shutdown threshold passes C1 and is one hot afternoon, one extra
degree of ambient, or one unit's manufacturing spread away from failing in the
car. C1 asks whether it survived today. C2 asks whether it will survive a day
slightly worse than today, which is the question that matters and the one a
pass/fail on shutdown alone will never ask.

<!-- BEGIN GENERATED CRITERIA — edit harness/procedures/tp005.py, then `python -m harness.tools.sync --write` -->
| ID | Criterion | Evaluated as | Notes |
|----|-----------|--------------|-------|
| TP-005-C1 | No thermal shutdown during sustained TX at 55 °C ambient | `thermal_shutdowns == 0` | a thermal reset here is a hard fail regardless of what the link did |
| TP-005-C2 | Peak die temperature at least 10 °C below the shutdown threshold | `thermal_headroom_c >= 10 °C` | not shutting down is not the same as having margin; measured after the thermal transient has settled |
| TP-005-C3 | Packet drop rate below 1% while hot | `drop_rate_pct < 1 %` | TP-001's bar must survive temperature, or TP-001 was measured in a fridge |
| TP-005-C4 | No unplanned resets while hot | `unplanned_resets == 0` | recorded here because temperature is the most likely aggravator of a marginal watchdog; TP-002 is where such a fault usually shows up first |
<!-- END GENERATED CRITERIA -->

## 6. Data recorded

- Die temperature series for the full run, at ≥ 1 Hz, with the settling point
  marked.
- Settled peak die temperature; thermal shutdown threshold; derived headroom.
- Chamber setpoint and any excursion from it.
- Full TP-001 link counter set, so drop rate at temperature is comparable
  directly against the room-temperature TP-001 run.
- Every reset with reason and timestamp.
- Provenance: firmware SHA, harness SHA, timestamp, chamber setpoint, mounting
  configuration.

## 7. Revision history

| Version | Change | Rationale |
|---------|--------|-----------|
| 1.0 | Initial | — |
