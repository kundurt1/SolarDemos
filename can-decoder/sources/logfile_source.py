"""Replay a captured `.asc` (Vector ASCII log), `.log` (candump), or `.csv`
capture file as a stream of `Frame`s, using the timestamps recorded in the
file. Format is chosen by file extension.

Supported line shapes:
    .asc  "<timestamp> <channel> <id_hex>x Rx d <dlc> <b0> <b1> ... <bN>"
    .log  "(<timestamp>) <iface> <id_hex>#<data_hex>"
    .csv  header "timestamp,id,dlc,data_hex"; id may be decimal or 0x-prefixed hex.

Unrecognized lines (headers, comments, blanks) are skipped rather than
treated as fatal -- this is a replay source, not a validator of foreign
capture tools' output.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterator
from pathlib import Path

from decode.frame import Frame
from sources.source import Source

_ASC_LINE_RE = re.compile(
    r"^\s*(?P<ts>\d+\.\d+)\s+\S+\s+(?P<id>[0-9A-Fa-f]+)x?\s+Rx\s+d\s+(?P<dlc>\d+)\s*(?P<data>(?:[0-9A-Fa-f]{2}\s*)*)$"
)
_LOG_LINE_RE = re.compile(
    r"^\((?P<ts>\d+\.\d+)\)\s+\S+\s+(?P<id>[0-9A-Fa-f]+)#(?P<data>[0-9A-Fa-f]*)$"
)


def _parse_int_id(text: str) -> int:
    """Parse a CSV `id` field: 0x-prefixed hex, or plain decimal."""
    return int(text, 16) if text.lower().startswith("0x") else int(text, 10)


class LogfileSource(Source):
    """Replays a capture file, yielding frames in the timestamps it recorded."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        suffix = self._path.suffix.lower()
        if suffix not in {".asc", ".log", ".csv"}:
            raise ValueError(
                f"unsupported capture format: {suffix!r} (expected .asc, .log, or .csv)"
            )
        self._suffix = suffix

    def frames(self) -> Iterator[Frame]:
        if self._suffix == ".asc":
            yield from self._read_asc()
        elif self._suffix == ".log":
            yield from self._read_log()
        else:
            yield from self._read_csv()

    def _read_asc(self) -> Iterator[Frame]:
        with self._path.open() as fh:
            for line in fh:
                match = _ASC_LINE_RE.match(line)
                if match is None:
                    continue
                timestamp = float(match.group("ts"))
                frame_id = int(match.group("id"), 16)
                dlc = int(match.group("dlc"))
                data = bytes.fromhex(match.group("data").strip())
                yield Frame(frame_id, dlc, data, timestamp)

    def _read_log(self) -> Iterator[Frame]:
        with self._path.open() as fh:
            for line in fh:
                match = _LOG_LINE_RE.match(line.strip())
                if match is None:
                    continue
                timestamp = float(match.group("ts"))
                frame_id = int(match.group("id"), 16)
                data = bytes.fromhex(match.group("data"))
                yield Frame(frame_id, len(data), data, timestamp)

    def _read_csv(self) -> Iterator[Frame]:
        with self._path.open(newline="") as fh:
            for row in csv.DictReader(fh):
                timestamp = float(row["timestamp"])
                frame_id = _parse_int_id(row["id"])
                data = bytes.fromhex(row["data_hex"])
                dlc = int(row["dlc"]) if row.get("dlc") else len(data)
                yield Frame(frame_id, dlc, data, timestamp)
