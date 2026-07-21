"""Human-readable live tail of decoded signals. No pandas."""

from __future__ import annotations

import sys
from typing import TextIO

from decode.decoder import DecodedFrame


class StdoutSink:
    """Prints each decoded signal as it arrives, one line per signal."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream if stream is not None else sys.stdout

    def write(self, decoded: DecodedFrame) -> None:
        for signal in decoded.signals:
            unit = f" {signal.unit}" if signal.unit else ""
            print(
                f"[{signal.timestamp:9.2f}s] {decoded.name:>22}.{signal.name:<20}"
                f" = {signal.value:10.3f}{unit}",
                file=self._stream,
            )
