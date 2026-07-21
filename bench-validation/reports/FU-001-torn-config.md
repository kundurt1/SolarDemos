# FU-001 — torn config on brownout (fw 1.2.0)

**Status:** fixed in fw 1.2.1. **Opened by:** TP-006 on the `marginal-supply`
profile. **Closed by:** TP-006 re-run on `fw-1.2.1`, same rail, same seed,
same criteria digest.

## Symptom

[TP-006-20260721T174018Z-2f1a](TP-006-20260721T174018Z-2f1a.md) — Brownout
recovery, 50 commanded supply dips to 2.80 V (brownout threshold 2.95 V),
`marginal-supply` profile, seed `0x2f1a`:

- **TP-006-C1** (recover within 5 s): **PASS** — every dip recovered in 0.80 s.
- **TP-006-C3** (no dip left it unresponsive): **PASS** — 0 failed recoveries.
- **TP-006-C2** (config survives intact): **FAIL** — 27 of 50 config CRCs
  did not match what the harness wrote.
- **TP-006-C4** (radio returns to configured channel): **FAIL** — 27 of 50
  boots came up on the default channel (11) instead of the configured one (42).

The device is not crashing, hanging, or refusing to come back — it recovers
every single time, on schedule, into the wrong state. A campaign that checked
only "did it come back" (C1/C3) would have shipped this. That's the reason
C2/C4 are their own criteria rather than folded into C1.

## Timeline

The report's event log ([full table](TP-006-20260721T174018Z-2f1a.md#events))
shows dips 1–23 recovering with a CRC match and the correct channel. Dip 24 is
the first `dip_config_corrupt` event, and every dip after it — 24 through
50, all 27 — is also corrupt, on the same wrong channel. One tear event
(`extra.tear_events == 1`), not 27 independent ones: the config record breaks
once and firmware never repairs it, so every subsequent boot reads the same
torn record.

## Root cause

Firmware writes its config block to a single EEPROM page on a fixed
`config_write_interval_s = 2.0 s` cadence. The write is not atomic
(`config_atomic = false` in the `marginal-supply` profile) and takes
`config_write_window_s = 0.12 s` to complete — 6% of every 2-second cycle. A
brownout landing inside that window tears the page: the CRC firmware computes
over what's left no longer matches what the harness wrote, so on next boot
firmware falls back to defaults — default channel 11, not the configured 42.

6% is exactly the shape of defect that survives casual testing and reaches the
field: small enough that a short run, or an unlucky handful of dips, misses it
outright — the first 23 dips here did — and large enough that over 50 dips
(`0.94^50 ≈ 4.5%` chance of avoiding it entirely) it is a near-certainty
over the length of a real session. A bench check that stops after a few dips
looks clean. A season on track does not.

## Fix (fw 1.2.1)

A/B config slots with a monotonic counter and a per-slot CRC
(`harness/sim/profiles/fw-1.2.1.toml`, `[supply]` section): firmware alternates
which slot it writes, so a torn write can only damage the slot currently being
written, never the other one. Boot reads whichever slot has the higher
counter *and* a passing CRC. There is no longer a window a brownout can land in
that costs the device its configuration — the previous good slot is always
available. The rail itself is unchanged (`fw-1.2.1`'s `[supply]` block is
identical to `marginal-supply` apart from `config_atomic`): this is a firmware
fix, not a hardware one, and the profile pair is set up to make that
comparison exact.

## Verification

[TP-006-20260721T174023Z-2f1a](TP-006-20260721T174023Z-2f1a.md) — same
procedure, same 50 dips, same seed `0x2f1a`, `fw-1.2.1` profile:

- **TP-006-C2**: `config_corruptions == 0` — **PASS**.
- **TP-006-C4**: `wrong_channel_boots == 0` — **PASS**.
- Criteria digest is identical to the failing run's
  (`tests/test_report.py::test_tp006_failure_and_its_fix_share_a_criteria_digest`
  pins this down) — the bar did not move between the failure and the retest.

The regression is also load-bearing in CI:
`tests/test_runner_e2e.py::test_tp006_fails_on_marginal_supply` and
`::test_tp006_passes_on_fw_121_against_the_same_bar` fail the suite if either
side of this pair stops reproducing.
