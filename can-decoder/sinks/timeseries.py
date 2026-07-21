"""Decoded signals -> a tidy (long-format) pandas DataFrame, and Parquet.

Pandas/pyarrow live here and only here -- `decode/` stays importable from
anywhere with nothing beyond the standard library.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from decode.decoder import DecodedFrame

COLUMNS = ["timestamp", "message", "signal", "value", "unit"]


def to_dataframe(decoded_frames: Iterable[DecodedFrame]) -> pd.DataFrame:
    """One row per (timestamp, signal): tidy/long format, easy to filter,
    pivot, or join downstream."""
    rows = [
        {
            "timestamp": signal.timestamp,
            "message": decoded.name,
            "signal": signal.name,
            "value": signal.value,
            "unit": signal.unit,
        }
        for decoded in decoded_frames
        for signal in decoded.signals
    ]
    return pd.DataFrame(rows, columns=COLUMNS)


class TimeseriesSink:
    """Accumulates decoded frames in memory and flushes them to Parquet."""

    def __init__(self) -> None:
        self._frames: list[DecodedFrame] = []

    def write(self, decoded: DecodedFrame) -> None:
        self._frames.append(decoded)

    def to_dataframe(self) -> pd.DataFrame:
        return to_dataframe(self._frames)

    def to_parquet(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.to_dataframe().to_parquet(path, index=False)
