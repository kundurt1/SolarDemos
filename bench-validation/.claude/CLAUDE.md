# CLAUDE.md — Telemetry Hardware Bench Validation

## What this is
A reconstruction of the bench test procedures I wrote and executed for MSU Solar
Car telemetry hardware before field deployment — the ones that validated a
packet drop rate under 1% and system uptime above 99%.

This is the least flashy of the solar car repos and possibly the most
convincing one, because almost nobody publishes their test harness. It shows
you know that "it works on my bench" is a claim requiring evidence.

The procedures are real in structure. The hardware here is **simulated** (or
optionally a real device behind a serial/CAN adapter). README says so.

## What this repo actually is
1. **Written procedures** (`procedures/`) — human-executable, versioned, with
   pass/fail criteria stated *before* the test is run.
2. **An automated harness** (`harness/`) that executes them against a device
   (real or simulated) and emits a signed, timestamped report.
3. **Committed example reports** (`reports/`) so a reviewer sees the output
   without owning the hardware.

## The procedures
Each lives in `procedures/` as a markdown file with a fixed template:
`purpose → equipment → setup → steps → pass/fail criteria → data recorded`.

- `TP-001` Packet integrity — sustained TX, measure drop rate. **Pass: <1%**
- `TP-002` Soak / uptime — 24h continuous run. **Pass: uptime >99%, no unplanned resets**
- `TP-003` Link margin — drop rate vs. attenuation sweep
- `TP-004` Power draw — mA in each radio state vs. datasheet expectation
- `TP-005` Thermal — sustained TX at elevated ambient, no thermal shutdown
- `TP-006` Brownout recovery — supply dips below threshold, device must recover
  to a known state with no corrupted config

## Invariants — the whole credibility of this repo rests here
1. **Pass/fail criteria are written before the test runs and are never edited
   to match a result.** If a criterion was wrong, that's a new revision of the
   procedure with a rationale, in git history, not a silent edit.
2. Every report records: firmware SHA, harness SHA, timestamp, duration, raw
   counters. A report without provenance is worthless.
3. **Failed runs are committed too.** A `reports/` directory with only passes
   is a red flag to anyone who has run a real test campaign. Keep at least one
   real failure with the follow-up.
4. Drop rate is measured with sequence numbers, not by trusting the receiver's
   own count. Count what was *sent* vs. what *arrived in order*.
5. Uptime excludes nothing. Planned resets count against it unless the procedure
   explicitly says otherwise, and then it says so in the report.

## Architecture
```
procedures/          # the human-readable procedures, TP-001..TP-006
harness/
  device.py          # abstract: a device under test
  serial_device.py   # real hardware over serial (guarded import)
  sim_device.py      # simulated DUT with configurable fault rates
  runner.py          # executes a procedure, collects counters
  counters.py        # sent/received/ooo/crc_fail/resets/uptime
report/
  render.py          # counters + metadata → markdown + plot
  schema.py          # report schema; a report that doesn't validate isn't a report
reports/             # committed example outputs, passes AND failures
tests/
```

## Build / run / test
```
uv sync
python -m harness.runner --procedure TP-001 --device sim --duration 600
python -m harness.runner --procedure TP-002 --device sim --duration 86400 --fast
python -m report.render --run out/runs/<id> --out reports/
pytest
```
`--fast` time-compresses the soak test so a reviewer can run the 24h procedure
in a minute. The report says clearly that it was time-compressed. It does not
quietly claim 24 hours.

## Conventions
- Python 3.11+, typed, ruff/mypy clean.
- The report schema is versioned. Old reports must still parse.
- Procedure IDs are immutable. Revisions bump a version suffix, never reuse an ID.

## Tasks I want help with
- `sim_device.py` with realistic, configurable failure modes (burst loss,
  slow drift into brownout, watchdog reset).
- A `reports/SUMMARY.md` table across all procedures — the thing you'd actually
  hand a race engineer.
- One committed failing report with a written root-cause follow-up, showing the
  loop closing.