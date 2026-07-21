"""Live PCAN-USB reader.

`python-can` is an optional dependency (`pip install -e ".[can]"`). This
module must be importable with zero hardware and zero optional deps
installed, so the `can` import happens lazily inside `PcanSource`, never at
module scope.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from decode.frame import Frame
from sources.source import Source


class PcanSource(Source):
    """Reads live frames off a PCAN-USB adapter via `python-can`.

    Raises `RuntimeError` at construction time (not import time) if
    `python-can` isn't installed, with a clear instruction to install the
    `can` extra.
    """

    def __init__(self, channel: str = "PCAN_USBBUS1", bitrate: int = 500_000) -> None:
        try:
            import can  # intentionally lazy import; see module docstring
        except ImportError as exc:
            raise RuntimeError(
                "PcanSource requires python-can. Install it with: pip install -e \".[can]\""
            ) from exc

        self._can = can
        self._channel = channel
        self._bitrate = bitrate
        self._bus: Any | None = None

    def frames(self) -> Iterator[Frame]:
        bus = self._can.interface.Bus(
            interface="pcan", channel=self._channel, bitrate=self._bitrate
        )
        self._bus = bus
        try:
            for msg in bus:
                yield Frame(
                    arbitration_id=msg.arbitration_id,
                    dlc=msg.dlc,
                    data=bytes(msg.data),
                    timestamp=msg.timestamp,
                )
        finally:
            bus.shutdown()
