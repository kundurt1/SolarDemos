"""Command-line entry point: source -> decode -> sink(s).

    python -m decode.cli --source synthetic --duration 30 --tail
    python -m decode.cli --source logfile --path data/captures/run_01.asc \\
                         --out out/run_01.parquet
    python -m decode.cli --source synthetic --duration 10 --stats
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dbc import parser as dbc_parser
from decode.decoder import decode_frame
from decode.stats import DecodeStats
from sinks.stdout_sink import StdoutSink
from sinks.timeseries import TimeseriesSink
from sources.logfile_source import LogfileSource
from sources.source import Source
from sources.synthetic_source import SyntheticSource

_DEFAULT_DBC = Path(__file__).resolve().parent.parent / "dbc" / "solarcar.dbc"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m decode.cli",
        description="Decode CAN frames from a source (synthetic run, capture file, or live PCAN) "
        "into named signals.",
    )
    parser.add_argument(
        "--source",
        required=True,
        choices=["synthetic", "logfile", "pcan"],
        help="Where frames come from.",
    )
    parser.add_argument(
        "--dbc", default=str(_DEFAULT_DBC), help="Path to the DBC file (default: dbc/solarcar.dbc)."
    )
    parser.add_argument(
        "--duration", type=float, default=30.0, help="Synthetic run length, seconds."
    )
    parser.add_argument(
        "--seed", type=int, default=0, help="Synthetic run RNG seed (deterministic)."
    )
    parser.add_argument("--path", help="Capture file path (required for --source logfile).")
    parser.add_argument("--channel", default="PCAN_USBBUS1", help="PCAN channel (--source pcan).")
    parser.add_argument(
        "--bitrate", type=int, default=500_000, help="Bus bitrate, bps (--source pcan)."
    )
    parser.add_argument("--out", help="Write decoded signals to this Parquet file.")
    parser.add_argument(
        "--tail", action="store_true", help="Print a live human-readable tail to stdout."
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print frames/sec, unknown-ID, and error stats at the end.",
    )
    return parser


def _build_source(args: argparse.Namespace, db: dbc_parser.Database) -> Source:
    if args.source == "synthetic":
        return SyntheticSource(db, duration=args.duration, seed=args.seed)
    if args.source == "logfile":
        if not args.path:
            raise SystemExit("--path is required for --source logfile")
        return LogfileSource(args.path)
    # --source pcan
    from sources.pcan_source import PcanSource  # lazy: avoid importing python-can unless needed

    return PcanSource(channel=args.channel, bitrate=args.bitrate)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    db = dbc_parser.load(args.dbc)
    source = _build_source(args, db)

    stats = DecodeStats() if args.stats else None
    stdout_sink = StdoutSink() if args.tail else None
    ts_sink = TimeseriesSink() if args.out else None

    if stdout_sink is None and ts_sink is None and stats is None:
        print(
            "warning: no --tail, --out, or --stats given; frames will be decoded and discarded",
            file=sys.stderr,
        )

    for frame in source:
        decoded = decode_frame(frame, db, stats=stats)
        if decoded is None:
            continue
        if stdout_sink is not None:
            stdout_sink.write(decoded)
        if ts_sink is not None:
            ts_sink.write(decoded)

    if ts_sink is not None:
        ts_sink.to_parquet(args.out)
        print(f"wrote {args.out}")

    if stats is not None:
        print(stats.summary(db))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
