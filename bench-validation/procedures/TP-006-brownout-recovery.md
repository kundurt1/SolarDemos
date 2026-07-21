---
id: TP-006
version: "1.0"
title: Brownout recovery — supply dips below threshold
criteria_digest: sha256:eed1a00e508c2ce34d65499c8b10a4db04aa71daece9273a813d240b968a58a5
supersedes: null
---

# TP-006 — Brownout recovery

## 1. Purpose

Establish that the telemetry board recovers to a **known good state** after its
supply dips below the brownout threshold, with its configuration intact.

A solar car's 12 V rail is not a bench supply. Motor controller inrush, a
regulator that sags under a cloud, a connector that chatters over a kerb — the
telemetry board will brown out, repeatedly, and there is no design in which it
does not. The question is never whether it browns out. It is what it is like
afterwards.

The failure this procedure hunts is the specific one that a "does it come back
up?" test will never find: a board that comes back up **healthy and wrong**.
Configuration corrupted, defaults loaded, radio on the wrong channel, status LED
green. It passes TP-001 and TP-002 in that state, because those procedures
configure the radio themselves. In the car it is simply silent, and you will
spend a season chasing "telemetry cuts out at the far end of the track" instead
of finding a torn EEPROM write.

## 2. Equipment

- Telemetry board under test, at its production firmware revision.
- **Programmable supply** capable of commanded dips: settable to 2.80 V within
  1 ms, held for 20 ms, restored. Verify the edges on a scope before trusting the
  supply's front panel.
- Receiver station at nominal path attenuation.
- Oscilloscope on the board's supply rail, triggered on the dip, for at least the
  first few dips. The dip you commanded and the dip the board saw are not the
  same dip.
- Harness capabilities required: `PacketLink`, `RadioStateControl`,
  `SupplyControl`, `ConfigStore`.

## 3. Setup

1. Write a known, non-default configuration to the device — in particular a radio
   channel that is **not** the firmware default. This is essential: if you test
   with the default configuration, a device that loses its config and reverts to
   defaults is indistinguishable from a device that kept it. The whole procedure
   turns on this one setup step.
2. Record the expected configuration CRC.
3. Device thermally settled at room ambient, link established, TX running.

## 4. Steps

1. Record firmware version and SHA, harness SHA, expected config CRC, the
   configured (non-default) channel.
2. Repeat 50 times:
   1. Command a dip to 2.80 V for 20 ms. **Do not synchronise the dip to device
      activity.** Dip timing must be uncorrelated with what the firmware happens
      to be doing — the interesting failures are precisely the ones where the dip
      lands in the middle of something, and a dip that always arrives at a
      convenient moment tests nothing.
   2. Restore the supply.
   3. Wait for the device to become responsive, timing out at 5 s. Record the
      recovery time, from supply restored to first correctly-sequenced packet.
   4. Read back the device's configuration CRC and its active radio channel.
   5. Record: recovered yes/no, recovery time, CRC match yes/no, channel correct
      yes/no, reset reason reported.
3. Do not re-provision the configuration between dips. The device must hold it
   across all 50.

## 5. Pass / fail criteria

Written before the test is run. Never edited to match a result.

Note that C1 (recovers in time) and C2 (config intact) are **separate criteria on
purpose**, and this is the design decision the whole procedure rests on. A device
can pass C1 perfectly — back on its feet in 1.2 seconds, every time, 50 out of 50
— while failing C2, and that combination is the dangerous one. It looks like a
pass on any summary that reports only "did it recover". Recovering *fast* into
the *wrong state* is worse than recovering slowly into the right one, because the
fast one is the one you will not notice.

C4 is C2's consequence made explicit. If the config is gone, the radio is on the
default channel, and the device is invisible. Stating it as its own criterion
means the report says "came up on the wrong channel" rather than the more
forgiving "CRC mismatch" — one of those describes a checksum, the other describes
losing the car.

<!-- BEGIN GENERATED CRITERIA — edit harness/procedures/tp006.py, then `python -m harness.tools.sync --write` -->
| ID | Criterion | Evaluated as | Notes |
|----|-----------|--------------|-------|
| TP-006-C1 | Device recovers to a responsive state within 5 s of every supply dip | `max_recovery_time_s <= 5 s` | measured from supply restored to first correctly-sequenced packet received |
| TP-006-C2 | Stored configuration survives every dip intact | `config_corruptions == 0` | device-computed config CRC must match what the harness wrote. A device that boots to defaults after a dip is not recovered, it is merely running |
| TP-006-C3 | Device recovers from every dip — none left unresponsive | `failed_recoveries == 0` | a dip the device never came back from is distinct from a slow recovery |
| TP-006-C4 | Radio returns to the configured channel after every dip | `wrong_channel_boots == 0` | the failure mode this procedure exists to catch: a device that comes up healthy on the wrong channel looks fine on the bench and is silent on track |
<!-- END GENERATED CRITERIA -->

## 6. Data recorded

- Per dip: dip number, commanded voltage and duration, measured minimum rail
  voltage, recovered yes/no, recovery time in seconds, config CRC read back,
  CRC match yes/no, active channel after recovery, reset reason.
- Derived: max and mean recovery time, count of config corruptions, count of
  failed recoveries, count of wrong-channel boots.
- Supply rail trace with dips and recovery points marked, annotated with per-dip
  config CRC status — a plot on which a corrupted dip is visibly different from a
  clean one.
- Provenance: firmware SHA, harness SHA, timestamp, expected config CRC,
  configured channel.

## 7. Revision history

| Version | Change | Rationale |
|---------|--------|-----------|
| 1.0 | Initial | — |
