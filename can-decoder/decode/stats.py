"""Decode statistics: frames/sec by ID, unknown-ID tracking, decode error rate.

Pure bookkeeping -- no I/O. Fed by `decode.decoder.decode_frame` as frames
stream through, and rendered by `decode.cli --stats` (or anything else) at
the end of a run.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from decode.frame import Frame

if TYPE_CHECKING:
    from dbc.parser import Database


@dataclass
class DecodeStats:
    """Accumulates counts as frames are decoded. Not thread-safe."""

    total_frames: int = 0
    decode_errors: int = 0
    frames_by_id: Counter[int] = field(default_factory=Counter)
    unknown_by_id: Counter[int] = field(default_factory=Counter)
    _first_timestamp: float | None = field(default=None, repr=False)
    _last_timestamp: float | None = field(default=None, repr=False)

    def _touch(self, timestamp: float) -> None:
        if self._first_timestamp is None or timestamp < self._first_timestamp:
            self._first_timestamp = timestamp
        if self._last_timestamp is None or timestamp > self._last_timestamp:
            self._last_timestamp = timestamp

    def record_decoded(self, frame: Frame) -> None:
        self.total_frames += 1
        self.frames_by_id[frame.arbitration_id] += 1
        self._touch(frame.timestamp)

    def record_unknown(self, frame: Frame) -> None:
        self.total_frames += 1
        self.unknown_by_id[frame.arbitration_id] += 1
        self._touch(frame.timestamp)

    def record_error(self) -> None:
        self.decode_errors += 1

    @property
    def unknown_count(self) -> int:
        return sum(self.unknown_by_id.values())

    @property
    def duration_s(self) -> float:
        if self._first_timestamp is None or self._last_timestamp is None:
            return 0.0
        return self._last_timestamp - self._first_timestamp

    @property
    def decode_error_rate(self) -> float:
        if self.total_frames == 0:
            return 0.0
        return self.decode_errors / self.total_frames

    def summary(self, db: Database | None = None) -> str:
        """Render a human-readable summary. If `db` is given, known IDs are
        shown with their message name; otherwise raw hex IDs are used."""
        lines = [
            f"frames: {self.total_frames} over {self.duration_s:.2f}s "
            f"({self._rate(self.total_frames):.1f} fps)",
            "by ID:",
        ]
        for frame_id, count in sorted(self.frames_by_id.items(), key=lambda kv: -kv[1]):
            label = self._label(frame_id, db)
            lines.append(f"  {label:>28}: {count:6d} ({self._rate(count):.1f} fps)")
        lines.append(
            f"unknown IDs: {self.unknown_count} across {len(self.unknown_by_id)} distinct ID(s)"
        )
        for frame_id, count in sorted(self.unknown_by_id.items(), key=lambda kv: -kv[1]):
            lines.append(f"  {frame_id:#06x}: {count}")
        lines.append(
            f"decode errors: {self.decode_errors} ({self.decode_error_rate:.2%} of frames)"
        )
        return "\n".join(lines)

    def _rate(self, count: int) -> float:
        return count / self.duration_s if self.duration_s > 0 else 0.0

    def _label(self, frame_id: int, db: Database | None) -> str:
        if db is not None:
            message = db.get(frame_id)
            if message is not None:
                return f"{message.name} ({frame_id:#06x})"
        return f"{frame_id:#06x}"
