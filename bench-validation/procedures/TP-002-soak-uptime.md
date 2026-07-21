---
id: TP-002
version: "1.0"
title: Soak / uptime — 24 h continuous run
criteria_digest: sha256:1dda0521866f11bf639cbbfdefb53c72172236aee58d274d9438e37945bc4077
supersedes: null
---

# TP-002 — Soak / uptime

## 1. Purpose

Establish that the telemetry board runs continuously for 24 hours without
resetting, hanging, or degrading, and quantify its uptime.

This is the procedure behind the ">99% uptime" claim. Ten minutes of good
behaviour is not evidence of a day of good behaviour: the faults this catches —
watchdog hangs, slow memory exhaustion, thermal creep — are exactly the ones that
need hours to appear, which is why they reach the field. A race is longer than a
bench test's attention span, so the bench test has to be long enough to be
boring.

## 2. Equipment

- Telemetry board under test, at its production firmware revision.
- Receiver station at nominal separation, logging continuously for the full run.
- Bench supply at 3.30 V nominal. Log supply voltage for the duration; a soak
  failure caused by your bench supply drooping is not a device finding.
- Room ambient, logged. Uncontrolled but recorded.
- Harness capabilities required: `PacketLink`, `RadioStateControl`,
  `ThermalSense`.

## 3. Setup

1. Device configured exactly as for TP-001, at production channel and TX power.
2. Storage for a full run of frame records. A 24 h run at production packet rate
   is a lot of rows; confirm you have the space before you start, not at hour 19.
3. Nothing else sharing the supply. Nothing else on the channel.

## 4. Steps

1. Record firmware version and SHA, harness SHA, start timestamp, ambient,
   supply voltage.
2. Begin continuous TX at the production packet rate with harness-generated
   sequence numbers, as in TP-001.
3. Run for 24 hours (86 400 s) without intervention. **Do not power-cycle, do not
   reflash, do not touch it.** If you intervene, the run is void — restart it and
   say so.
4. Sample die temperature at least once per minute for the duration.
5. Record every reset the device experiences, with its reason and its timestamp.
6. At the end of the window, close the books after a 2 s settle period.

### On time compression

The automated harness can run this procedure against a *simulated* device with a
virtual clock (`--fast`), completing 24 hours of device time in about a minute.
That is legitimate for a simulated DUT — the model is discrete-event and has no
real dynamics to outrun — and it is useful for exercising the harness.

It is not a 24-hour run. A time-compressed run is marked
`evidence_class: engineering` in its report, never `qualification`, and it cannot
substitute for this procedure against real hardware. Against real hardware there
is no shortcut: 24 hours takes 24 hours.

## 5. Pass / fail criteria

Written before the test is run. Never edited to match a result.

A note on the uptime denominator, because this is where uptime figures usually go
soft: **the denominator is the entire observation window.** Every second between
the start and the end of the run is in it. Time spent down, rebooting, or hung
counts against uptime. This procedure grants **no exclusions of any kind** —
including for planned resets, of which it expects none, since step 3 forbids
intervention.

If a future revision of this procedure ever wishes to exclude something, it must
say so here, explicitly, and the report will carry a banner declaring the
exclusion. An uptime figure whose denominator you cannot see is a marketing
figure.

<!-- BEGIN GENERATED CRITERIA — edit harness/procedures/tp002.py, then `python -m harness.tools.sync --write` -->
| ID | Criterion | Evaluated as | Notes |
|----|-----------|--------------|-------|
| TP-002-C1 | System uptime above 99% across the full observation window | `uptime_pct > 99 %` | the denominator is the entire window; nothing is excluded. Planned resets count against uptime and this procedure does not exempt them |
| TP-002-C2 | No unplanned resets | `unplanned_resets == 0` | watchdog, brownout and thermal resets are all unplanned |
| TP-002-C3 | Packet drop rate below 1% sustained across the soak | `drop_rate_pct < 1 %` | the TP-001 bar, held for 24 h rather than 10 min |
<!-- END GENERATED CRITERIA -->

## 6. Data recorded

- Uptime: observation window, total down time, uptime percentage.
- Every reset: timestamp, reason (`watchdog` / `brownout` / `thermal` /
  `power_on` / `commanded`), planned or unplanned, boot duration.
- Full TP-001 link counters across the window, plus drop rate bucketed over time
  — a soak whose drop rate is climbing has failed even if it never crosses 1%.
- Die temperature series.
- Provenance: firmware SHA, harness SHA, start and end timestamps, wall-clock
  duration, and whether the run was time-compressed.

## 7. Revision history

| Version | Change | Rationale |
|---------|--------|-----------|
| 1.0 | Initial | — |
