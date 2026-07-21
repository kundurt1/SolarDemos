# CLAUDE.md — Solar Car CAN Decoder

## What this is
A reconstruction of the CAN bus decoding layer I built for MSU Solar Car:
raw frames off the bus (captured with PCAN tooling) parsed into structured,
named telemetry signals that gave the pit live visibility into battery and
motor state.

Original decoding ran against the team's private DBC and real vehicle traffic.
This repo ships a **synthetic DBC and synthetic capture files** so it runs
end-to-end for anyone who clones it. Real vehicle logs are not published here.

Label it a reconstruction in the README. Do not imply these are real race captures.

## The problem it solves
A CAN frame is 11-bit ID + up to 8 bytes. Meaning lives entirely in the DBC:
which bits are which signal, scale factor, offset, unit, valid range. Without
that layer, telemetry is a hex dump. With it, you get `pack_temp_c = 41.2`.

## Architecture
```
dbc/
  solarcar.dbc         # synthetic but structurally realistic
  parser.py            # DBC → message/signal model
decode/
  frame.py             # raw frame model (id, dlc, data, timestamp)
  bitfield.py          # bit extraction: endianness, signedness, scale/offset
  decoder.py           # frame + DBC → named signals
sources/
  source.py            # abstract: yields frames
  pcan_source.py       # live PCAN-USB reader (guarded import)
  logfile_source.py    # replay a .log / .asc / .csv capture
  synthetic_source.py  # generates a plausible vehicle run
sinks/
  timeseries.py        # signals → tidy DataFrame / Parquet
  stdout_sink.py       # human-readable live tail
data/
  captures/            # synthetic captures, committed, small
tests/
```

## Signals to model (matches the 4 subsystems)
- BMS: `cell_voltage_[0..N]`, `pack_current_a`, `pack_temp_c`, `soc_pct`, `bms_fault`
- MPPT: `string_[0..2]_v`, `string_[0..2]_i`, `mppt_state`
- Motor: `rpm`, `motor_temp_c`, `bus_current_a`, `controller_fault`
- Driver: `throttle_pct`, `brake_pct`, `drive_mode`

## Invariants
1. Decoding is **pure**: `(frame, dbc) → signals`. No I/O in `decode/`.
2. Bit extraction must handle both Intel (little) and Motorola (big) endian
   signal layouts. This is the #1 source of silent, wrong-value bugs — it gets
   property-based tests, not just examples.
3. An unknown CAN ID is logged and counted, never dropped silently and never
   raised as a fatal error. A real bus always has frames you don't own.
4. Every decoded signal carries a monotonic timestamp. Downstream analysis is
   worthless without it.
5. `pcan_source` imports `python-can` lazily. The repo must run with zero
   hardware and zero optional deps installed.

## Build / run / test
```
uv sync                       # or: pip install -e ".[dev]"
pytest                        # includes hypothesis round-trip tests
python -m decode.cli --source synthetic --duration 30 --tail
python -m decode.cli --source logfile --path data/captures/run_01.asc \
                     --out out/run_01.parquet
```

## Key test: encode/decode round-trip
For every signal in the DBC, for random values in its valid range: encode into
a frame, decode it back, assert the value survives within quantization error.
If that property holds, the bitfield layer is correct. Everything else is
plumbing.

## Conventions
- Python 3.11+, full type hints, `ruff` + `mypy --strict` clean.
- No pandas inside `decode/` — it stays dependency-light and importable from
  anything. Pandas lives in `sinks/`.
- Timestamps are floats, seconds, monotonic, never `datetime.now()` mid-parse.

## Tasks I want help with
- Hypothesis strategies for round-trip tests across signal layouts.
- A `--stats` mode: frames/sec by ID, unknown-ID count, decode error rate.
- Support for multiplexed signals in the DBC parser (real DBCs use them).