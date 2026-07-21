---
id: TP-001
version: "1.0"
title: Packet integrity — sustained TX drop rate
criteria_digest: sha256:a116ebeb1c2a3fbf0289cea7e2325d40574341073ed0b86a705d9adecdbfd436
supersedes: null
---

# TP-001 — Packet integrity

## 1. Purpose

Establish the packet drop rate of the telemetry link under sustained
transmission at nominal range, on the bench, before anyone tries to interpret
telemetry from a moving car.

This is the procedure behind the "<1% packet drop" claim. It exists because that
claim is otherwise unfalsifiable: a link that drops 1 packet in 5 looks fine on
a dashboard that only plots the packets that arrived. The only way to know what
you lost is to count what you sent.

## 2. Equipment

- Telemetry board under test, at its production firmware revision.
- Receiver station, fixed at nominal bench separation with nominal path
  attenuation (see TP-003 for the attenuation reference).
- Bench supply at 3.30 V nominal, current-limited to 500 mA.
- Harness capabilities required: `PacketLink`, `RadioStateControl`.

## 3. Setup

1. Device at room ambient (20–25 °C), powered and idle for at least 5 minutes so
   the die is at a steady temperature. A cold start measures the transient, not
   the link.
2. Radio on the configured production channel, at the production TX power.
3. Receiver logging every frame handed up by its PHY, **including frames that
   fail CRC**. A receiver that silently discards corrupt frames will make this
   procedure report a better number than the link deserves.
4. No other traffic on the channel. If you cannot guarantee that, record the
   spectrum and say so in the report.

## 4. Steps

1. Record firmware version and SHA, harness SHA, ambient temperature, supply
   voltage.
2. Configure the radio for continuous TX at the production packet rate, with a
   64-byte payload.
3. **The harness generates the sequence numbers.** Each packet carries a
   monotonically increasing sequence number originated by the test harness, not
   by the device. This is what makes the measurement independent of the device's
   own opinion of how it is doing.
4. Transmit continuously for at least 10 minutes (600 s).
5. At the receiver, record for every frame: sequence number, CRC pass/fail,
   arrival time, RSSI.
6. At the end of the run, allow a settle period of at least 2 s before closing
   the books, so that in-flight frames are not counted as lost.
7. Compute drop rate as **packets sent minus distinct CRC-good arrivals, divided
   by packets sent**. Do not compute it from any counter reported by the device.

## 5. Pass / fail criteria

Written before the test is run. Never edited to match a result.

A note on what "dropped" means here, because it is the whole procedure: a packet
is dropped if it was sent and never arrived intact. A packet that arrives late or
out of sequence **arrived** — it is not a drop, and counting it as one would
flatter nothing and hide nothing, but counting it as a success while ignoring the
disorder would hide a real problem. So reordering gets its own criterion, and the
drop rate stays a statement about loss only.

<!-- BEGIN GENERATED CRITERIA — edit harness/procedures/tp001.py, then `python -m harness.tools.sync --write` -->
| ID | Criterion | Evaluated as | Notes |
|----|-----------|--------------|-------|
| TP-001-C1 | Packet drop rate below 1% over sustained transmission | `drop_rate_pct < 1 %` | drop = packets sent minus distinct CRC-good arrivals, counted against harness-generated sequence numbers; a reordered packet is not a dropped packet |
| TP-001-C2 | Out-of-order delivery below 0.5% of packets sent | `out_of_order_pct < 0.5 %` | reordering is reported separately rather than folded into the drop rate |
| TP-001-C3 | CRC failures below 0.5% of frames received | `crc_fail_pct < 0.5 %` | a corrupt frame arrived but delivered nothing; tracked apart from silent loss |
<!-- END GENERATED CRITERIA -->

## 6. Data recorded

- Raw counters: `sent`, `frames_seen`, `crc_fail`, `delivered_unique`,
  `delivered_in_order`, `out_of_order`, `duplicates`, `late_beyond_window`,
  `max_reorder_depth`, `first_seq`, `last_seq`.
- Derived: drop rate, in-order rate, out-of-order rate, duplicate rate, CRC
  failure rate.
- Drop rate bucketed at 30 s, so that a burst is distinguishable from a steady
  trickle. Two links with the same 0.4% average are not the same link if one lost
  everything in a 3-second hole.
- Provenance: firmware SHA, harness SHA, timestamp, duration, ambient, supply.

## 7. Revision history

| Version | Change | Rationale |
|---------|--------|-----------|
| 1.0 | Initial | — |
