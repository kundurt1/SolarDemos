# Telemetry Hardware Bench Validation

Bench test procedures and an automated harness for MSU Solar Car telemetry
hardware — the validation campaign that stood behind the team's "<1% packet
drop, >99% uptime" numbers before the hardware went in the car.

## Read this first: what is real and what is simulated

Being precise about this is the entire point of the repo, so it goes at the top
rather than in a footnote.

**Real:**

- The **procedures** in `procedures/`. These are the human-executable test
  procedures, with pass/fail criteria fixed before a test is run. They are the
  actual artifact — the thing you would print, hand to someone, and have them
  follow at a bench with real hardware.
- The **harness** in `harness/` and `report/`. The sequence-number accounting,
  the criteria evaluation, the uptime math, the report schema and provenance
  are all real working code.
- The **method**. Criteria written first, frozen, and provably not edited to
  match a result.

**Simulated:**

- The **device under test**. `harness/sim_device.py` is a model, not hardware.
  It has a physically-motivated fault model (Gilbert–Elliott burst loss over an
  SNR curve, a first-order thermal RC, supply drift into brownout, a
  temperature-aggravated watchdog), but it is a model. Numbers produced against
  it are numbers about the model.
- Therefore **every committed report in `reports/` is simulated-DUT evidence**,
  and says so on its face. `harness/serial_device.py` drives real hardware over
  a serial link, and is the path a real run would take; the committed reports
  did not take it.

A report generated against the simulator is labelled `firmware_kind:
simulated` and its "firmware SHA" is a hash of the model's version and profile.
It is never dressed up as a real build hash.

## Why bother publishing a test harness

Almost nobody does, which is why "we validated it" is usually an unfalsifiable
claim. A bench result is only worth something if you can show the bar was set
before the number existed. This repo is an attempt to make that showable rather
than assertable.

## The procedures

| ID | Title | Headline criterion |
|----|-------|--------------------|
| TP-001 | Packet integrity | drop rate < 1% |
| TP-002 | Soak / uptime | uptime > 99%, no unplanned resets |
| TP-003 | Link margin | drop rate vs. attenuation sweep |
| TP-004 | Power draw | mA per radio state vs. datasheet |
| TP-005 | Thermal | sustained TX at elevated ambient, no thermal shutdown |
| TP-006 | Brownout recovery | recover to a known state, no corrupted config |

See [`reports/SUMMARY.md`](reports/SUMMARY.md) for current campaign status
across all six, and `procedures/` for the procedures themselves.

## The invariants this repo is built to keep

1. **Pass/fail criteria are written before the test runs and are never edited to
   match a result.** Criteria are declared once in code, generated into the
   procedure document, and frozen in an append-only `procedures/CRITERIA_LOCK.json`.
   Changing a criterion in place fails the test suite; the only legal move is a
   new procedure version with a written rationale. Git history is the evidence:
   the commit that introduced all six procedures contains no device, no runner,
   and no report — nothing in the tree at that commit could produce a number.
2. **Every report carries its provenance**: firmware SHA, harness SHA, whether
   the harness tree was clean, timestamp, duration, raw counters, sim profile
   and seed. A report without provenance is worthless.
3. **Failed runs are committed too.** `reports/` contains real failures with
   written root-cause follow-ups. A reports directory with only passes is a red
   flag to anyone who has run a test campaign.
4. **Drop rate is measured with sequence numbers**, not by trusting the
   receiver's own count. The harness generates the sequence numbers and owns
   `sent`; the device is never asked how many packets it thinks it got. A
   reordered packet is not a dropped packet, and reordering is reported
   separately rather than laundered into the drop rate.
5. **Uptime excludes nothing.** The denominator is the full observation window.
   Planned resets count against uptime unless a procedure explicitly says
   otherwise — and no procedure currently does.

## Install and run

```bash
uv sync

# a 10-minute packet integrity run against the simulator
python -m harness.runner --procedure TP-001 --device sim --duration 600

# the 24h soak, time-compressed so you can actually run it
python -m harness.runner --procedure TP-002 --device sim --duration 86400 --fast

# turn a run into a signed report with plots
python -m report.render --run out/runs/<id> --out reports/

# re-verify a committed report's content hash
python -m report.render --verify reports/<id>.json

pytest
```

Real hardware needs the optional extra: `uv sync --extra hardware`, then
`--device serial --port /dev/tty.usbserial-XXXX`.

### About `--fast`

`--fast` runs the procedure against a virtual clock, so a 24-hour soak completes
in about a minute. The simulator is a discrete-event model and never sleeps, so
compressed and real-time runs produce the same statistics — this is a legitimate
shortcut, not a different experiment.

It is still not a 24-hour run, and the report never pretends otherwise. A
compressed run is marked `evidence_class: engineering` rather than
`qualification`, carries a banner above every result, and renders its duration
as `24 h 0 m (simulated; 47.2 s wall clock, 1832x)` — never as a bare "24
hours". The report schema *rejects* a compressed run labelled real-time, so the
lie is unrepresentable rather than merely discouraged.

`--fast` with `--device serial` is refused. You cannot compress real hardware.

## About the report "signature"

Every report carries a `signature` block. To be precise about what it is:

> This is a **tamper-evident content hash, not a cryptographic signature.** It
> detects accidental or casual modification of a report after generation, when
> checked against an independent record of the hash — here, git history. It does
> **not** prove authorship: anyone who edits the report can recompute a valid
> hash. Authenticity rests on the git history, not on this field.

## Layout

```
procedures/     the procedures themselves, TP-001..TP-006, plus CRITERIA_LOCK.json
harness/        device protocols, simulator, clock, counters, criteria, runner
report/         versioned schema, content hashing, markdown + plot rendering
reports/        committed example outputs — passes and failures — plus follow-ups
tests/          including the tests that enforce the invariants above
```

## License

MIT — see [LICENSE](LICENSE).
