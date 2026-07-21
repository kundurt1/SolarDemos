"""Raw CAN frame model.

Pure data only -- no I/O, no clock reads. Sources are responsible for
producing `Frame` instances with correctly-assigned monotonic timestamps.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Frame:
    """A single raw CAN frame as it comes off the bus (or out of a capture file).

    Attributes:
        arbitration_id: 11-bit (or 29-bit extended) CAN identifier.
        dlc: Data length code, i.e. the number of valid bytes in `data`.
        data: Up to 8 raw payload bytes.
        timestamp: Monotonic seconds, as a float. Never wall-clock time
            assigned mid-parse -- it must come from the source (bus timestamp,
            capture-file timestamp, or a synthetic monotonic clock).
    """

    arbitration_id: int
    dlc: int
    data: bytes
    timestamp: float

    def __post_init__(self) -> None:
        if not (0 <= self.arbitration_id <= 0x1FFFFFFF):
            raise ValueError(f"arbitration_id out of range: {self.arbitration_id:#x}")
        if len(self.data) > 8:
            raise ValueError(f"CAN payload cannot exceed 8 bytes, got {len(self.data)}")
        if self.dlc != len(self.data):
            raise ValueError(f"dlc={self.dlc} does not match len(data)={len(self.data)}")
