"""Parse a (subset of) DBC syntax into a message/signal model.

Hand-rolled on purpose -- kept dependency-light so `decode/` and `dbc/` can be
imported from anywhere with nothing beyond the standard library. Supports the
lines that matter for telemetry decoding:

    BO_ <id> <name>: <dlc> <sender>
     SG_ <name> [M|m<N>] : <start>|<len>@<endian><sign> (<scale>,<offset>)
                           [<min>|<max>] "<unit>" <receivers>

`@1` is Intel/little-endian, `@0` is Motorola/big-endian; `+`/`-` is
unsigned/signed. A bare `M` marks a signal as the message's multiplexor;
`m<N>` marks a signal as present only when the multiplexor's value is `N`.

Anything else -- `CM_` comments, `BA_` attributes, `VAL_` value tables,
`BU_`/`NS_`/`VERSION` header lines, blank lines -- is skipped rather than
treated as an error, since real DBCs are full of it and none of it affects
decoding. A line that *does* start with `SG_` but fails to match the expected
shape raises `DbcParseError` immediately: that indicates a genuine signal
definition the decoder doesn't understand, not incidental noise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Literal

ByteOrder = Literal["little", "big"]


class DbcParseError(ValueError):
    """Raised when a line that must be understood (e.g. SG_) can't be parsed."""


@dataclass(frozen=True)
class Signal:
    """One named signal within a CAN message."""

    name: str
    start_bit: int
    length: int
    byte_order: ByteOrder
    is_signed: bool
    scale: float
    offset: float
    minimum: float
    maximum: float
    unit: str
    is_multiplexor: bool = False
    multiplexer_id: int | None = None


@dataclass(frozen=True)
class Message:
    """One CAN message: an arbitration ID and the signals packed into it."""

    frame_id: int
    name: str
    length: int  # DLC in bytes
    sender: str
    signals: tuple[Signal, ...]

    @cached_property
    def multiplexor_signal(self) -> Signal | None:
        for sig in self.signals:
            if sig.is_multiplexor:
                return sig
        return None

    @property
    def is_multiplexed(self) -> bool:
        return self.multiplexor_signal is not None


@dataclass(frozen=True)
class Database:
    """A parsed DBC: all messages, indexed by arbitration ID."""

    messages: tuple[Message, ...] = field(default_factory=tuple)

    @cached_property
    def by_frame_id(self) -> dict[int, Message]:
        return {m.frame_id: m for m in self.messages}

    @cached_property
    def by_name(self) -> dict[str, Message]:
        return {m.name: m for m in self.messages}

    def get(self, frame_id: int) -> Message | None:
        return self.by_frame_id.get(frame_id)


_BO_RE = re.compile(r"^BO_\s+(\d+)\s+(\w+)\s*:\s*(\d+)\s+(\S+)")

_SG_RE = re.compile(
    r"^\s*SG_\s+(\w+)\s*(M|m\d+)?\s*:\s*"
    r"(\d+)\|(\d+)@([01])([+-])\s*"
    r"\(([^,]+),([^)]+)\)\s*"
    r"\[([^|\]]*)\|([^\]]*)\]\s*"
    r'"([^"]*)"'
)


def _parse_signal(match: re.Match[str]) -> Signal:
    mux_token = match.group(2)
    byte_order: ByteOrder = "little" if match.group(5) == "1" else "big"
    is_multiplexor = mux_token == "M"
    multiplexer_id = int(mux_token[1:]) if mux_token and mux_token.startswith("m") else None
    return Signal(
        name=match.group(1),
        start_bit=int(match.group(3)),
        length=int(match.group(4)),
        byte_order=byte_order,
        is_signed=match.group(6) == "-",
        scale=float(match.group(7)),
        offset=float(match.group(8)),
        minimum=float(match.group(9)),
        maximum=float(match.group(10)),
        unit=match.group(11),
        is_multiplexor=is_multiplexor,
        multiplexer_id=multiplexer_id,
    )


def loads(text: str) -> Database:
    """Parse DBC source text into a `Database`."""
    messages: list[Message] = []
    current: dict[str, object] | None = None
    current_signals: list[Signal] = []

    def flush() -> None:
        nonlocal current, current_signals
        if current is not None:
            messages.append(
                Message(
                    frame_id=current["frame_id"],  # type: ignore[arg-type]
                    name=current["name"],  # type: ignore[arg-type]
                    length=current["length"],  # type: ignore[arg-type]
                    sender=current["sender"],  # type: ignore[arg-type]
                    signals=tuple(current_signals),
                )
            )
        current = None
        current_signals = []

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            continue

        bo_match = _BO_RE.match(line)
        if bo_match:
            flush()
            current = {
                "frame_id": int(bo_match.group(1)),
                "name": bo_match.group(2),
                "length": int(bo_match.group(3)),
                "sender": bo_match.group(4),
            }
            continue

        stripped = line.strip()
        is_signal_line = line[:1].isspace() and stripped.split(None, 1)[0] == "SG_"
        if is_signal_line:
            if current is None:
                raise DbcParseError(f"SG_ line with no preceding BO_ message: {line!r}")
            sg_match = _SG_RE.match(line)
            if sg_match is None:
                raise DbcParseError(f"failed to parse signal line: {line!r}")
            current_signals.append(_parse_signal(sg_match))
            continue

        # Anything else -- a top-level non-BO_ line (CM_, BA_, VAL_, BU_, NS_,
        # BS_, VERSION, ...) or a stray indented line -- ends the current
        # message run (if any) and is otherwise ignored.
        if not line[:1].isspace():
            flush()

    flush()
    return Database(messages=tuple(messages))


def load(path: str | Path) -> Database:
    """Parse a DBC file into a `Database`."""
    return loads(Path(path).read_text())
