# Solar Car CAN Decoder

A **reconstruction** of the CAN bus decoding layer originally built for MSU
Solar Car: raw frames off the bus (captured with PCAN tooling) parsed into
structured, named telemetry signals that gave the pit live visibility into
battery and motor state.

The original decoding ran against the team's private DBC and real vehicle
traffic. **This repo ships a synthetic DBC and synthetic capture files** so it
runs end-to-end for anyone who clones it — nothing here is a real race
capture, and the DBC (`dbc/solarcar.dbc`) is a structurally realistic
stand-in, not the team's actual signal set.

## The problem it solves

A CAN frame is an 11-bit ID plus up to 8 bytes. All meaning lives in a
separate DBC file: which bits are which signal, scale factor, offset, unit,
valid range. Without that layer, a capture is just a hex dump. With it, you
get `pack_temp_c = 41.2`.

## Architecture

```
dbc/
  solarcar.dbc         # synthetic but structurally realistic
  parser.py            # DBC -> message/signal model (hand-rolled, stdlib only)
decode/
  frame.py             # raw frame model (id, dlc, data, timestamp)
  bitfield.py           # bit extraction: endianness, signedness, scale/offset
  decoder.py            # frame + DBC -> named signals
  stats.py              # frames/sec by ID, unknown-ID count, decode error rate
  cli.py                # python -m decode.cli
sources/
  source.py             # abstract: yields frames
  pcan_source.py         # live PCAN-USB reader (guarded, lazy python-can import)
  logfile_source.py      # replay a .asc / .log / .csv capture
  synthetic_source.py    # generates a plausible vehicle run
sinks/
  timeseries.py          # signals -> tidy DataFrame / Parquet
  stdout_sink.py          # human-readable live tail
data/
  captures/run_01.asc    # small synthetic capture, committed
tests/
```

## Invariants

1. Decoding is **pure**: `(frame, dbc) -> signals`. No I/O in `decode/`.
2. Bit extraction handles both Intel (little) and Motorola (big) endian
   signal layouts — the #1 source of silent, wrong-value bugs. Covered by a
   hypothesis property test, not just hand-picked examples.
3. An unknown CAN ID is logged and counted, never dropped silently and never
   raised as a fatal error. A real bus always has frames you don't own.
4. Every decoded signal carries a monotonic timestamp.
5. `pcan_source` imports `python-can` lazily. The repo runs with zero
   hardware and zero optional dependencies installed.

## Signals modeled (4 subsystems)

- **BMS**: `cell_voltage_0..3`, `pack_voltage_v`, `pack_current_a`,
  `pack_temp_c`, `soc_pct`, `bms_fault`
- **MPPT**: `string_0..2_v`, `string_0..2_i`, `mppt_state` (multiplexed —
  `mppt_state` selects which string's detail is present in a given frame)
- **Motor**: `rpm`, `motor_temp_c`, `bus_current_a`, `controller_fault`
- **Driver**: `throttle_pct`, `brake_pct`, `drive_mode`

## Quickstart

```
uv sync --extra dev              # or: pip install -e ".[dev]"
uv run pytest                    # includes the hypothesis round-trip test
uv run python -m decode.cli --source synthetic --duration 30 --tail
uv run python -m decode.cli --source logfile --path data/captures/run_01.asc \
                     --out out/run_01.parquet
uv run python -m decode.cli --source synthetic --duration 10 --stats
```

(Drop `uv run` if you've activated the virtualenv yourself.)

Live PCAN-USB reads are opt-in: `pip install -e ".[can]"` then
`python -m decode.cli --source pcan --tail`.

## Key test: encode/decode round-trip

For every signal in the DBC, for random values across its valid range:
encode into a frame, decode it back, assert the value survives within
quantization error (`tests/test_bitfield_roundtrip.py`). If that property
holds, the bitfield layer is correct — everything else is plumbing.

## Conventions

- Python 3.11+, full type hints, `ruff` + `mypy --strict` clean.
- No pandas inside `decode/` — it stays dependency-light and importable from
  anywhere. Pandas/pyarrow live in `sinks/`.
- Timestamps are floats, seconds, monotonic, never `datetime.now()` mid-parse.

```
uv run ruff check .
uv run mypy --strict .
```
