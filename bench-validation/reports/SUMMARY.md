# Campaign summary

Current status across all six procedures. Every row is generated, not written
by hand: `python -m harness.runner ... && python -m report.render --run ... --out reports/`,
then `python -m report.render --verify reports/<id>.json` to check the row
against its own content hash before trusting it here.

All runs below are against the **simulated** device
(`harness/sim_device.py`) — see the README's "what is real and what is
simulated" section. `evidence_class: engineering` on every row means these are
`--fast` time-compressed runs, not real-time qualification runs; the harness
refuses to label a compressed run `qualification` (`report/schema.py`).

## The passing campaign — healthy board, firmware 1.2.1, `nominal` profile

| ID | Title | Verdict | Headline result | Duration (device time) | Report |
|----|-------|---------|------------------|-------------------------|--------|
| TP-001 | Packet integrity | **PASS** | drop rate 0.475% (< 1%) | 10 m 2 s | [report](TP-001-20260721T173957Z-0000.md) |
| TP-002 | Soak / uptime | **PASS** | uptime 100.0% (> 99%), 0 unplanned resets | 24 h 0 m | [report](TP-002-20260721T174003Z-0000.md) |
| TP-003 | Link margin | **PASS** | margin 7.3 dB (>= 6 dB) | 4 h 19 m | [report](TP-003-20260721T174004Z-0000.md) |
| TP-004 | Power draw | **PASS** | TX current 0.39% off datasheet (<= 10%) | 4 m 20 s | [report](TP-004-20260721T174009Z-0000.md) |
| TP-005 | Thermal | **PASS** | 0 thermal shutdowns | 1 h 30 m | [report](TP-005-20260721T174009Z-0000.md) |
| TP-006 | Brownout recovery | **PASS** | 0 config corruptions across 50 dips | 7 m 16 s | [report](TP-006-20260721T174009Z-0000.md) |

Firmware SHA `sha256:3ad3a88be074263a2cc21ea7531ff0cdded59b4df608d3a24c92b3778ad2ccf3`
(model 1.2.1, `nominal` profile) · harness SHA `34c14fdb`.

## The committed failure and its fix — TP-006, `marginal-supply` vs. `fw-1.2.1`

The whole point of committing `reports/` at all: a reports directory with only
passes is a red flag. This pair is same procedure, same criteria digest, same
seed (`0x2f1a`) — only the firmware differs.

| Run | Firmware | Profile | Verdict | `config_corruptions` | `wrong_channel_boots` | Report |
|-----|----------|---------|---------|----------------------|------------------------|--------|
| TP-006-20260721T174018Z-2f1a | 1.2.0 (non-atomic config write) | marginal-supply | **FAIL** | 27 / 50 | 27 / 50 | [report](TP-006-20260721T174018Z-2f1a.md) |
| TP-006-20260721T174023Z-2f1a | 1.2.1 (A/B config slots, FU-001) | fw-1.2.1 | **PASS** | 0 / 50 | 0 / 50 | [report](TP-006-20260721T174023Z-2f1a.md) |

Root cause and fix: [FU-001 — torn config on brownout](FU-001-torn-config.md).

Note what does *not* change between the two rows: TP-006-C1 (recovery within
5 s) and TP-006-C3 (no dip left the device unresponsive) both pass in *both*
runs. The device recovers from every dip, on both firmwares — it just recovers
into the wrong state on 1.2.0. That's the reason TP-006 checks C2 and C4
separately from C1 rather than folding "did it come back" into one bar.

## Reproducing any row

```bash
python -m harness.runner --procedure TP-006 --device sim --duration 600 --fast \
    --sim-profile marginal-supply --seed 0x2f1a
python -m report.render --run out/runs/<id> --out reports/
python -m report.render --verify reports/<id>.json
```

Same procedure, profile, and seed reproduce the same counters bit-for-bit —
that is what makes the failure above checkable rather than a story
(`tests/test_report.py::test_tp006_failure_and_its_fix_share_a_criteria_digest`
and `tests/test_runner_e2e.py::test_a_run_is_reproducible_from_its_seed_and_profile`
pin this down).
