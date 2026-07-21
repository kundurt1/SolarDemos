"""Frame + DBC -> named telemetry signals. Pure: no I/O, no clock reads.

This is the layer CLAUDE.md's invariants are about:
  - an unknown CAN ID is counted, never dropped silently, never fatal.
  - every decoded signal carries the frame's monotonic timestamp.
"""

from __future__ import annotations

from dataclasses import dataclass

from dbc.parser import Database, Message, Signal
from decode import bitfield
from decode.frame import Frame
from decode.stats import DecodeStats


@dataclass(frozen=True, slots=True)
class DecodedSignal:
    """One named, scaled signal value decoded from a frame."""

    name: str
    value: float
    unit: str
    timestamp: float


@dataclass(frozen=True, slots=True)
class DecodedFrame:
    """All signals decoded out of a single frame."""

    frame_id: int
    name: str
    signals: tuple[DecodedSignal, ...]
    timestamp: float

    def get(self, signal_name: str) -> DecodedSignal | None:
        for sig in self.signals:
            if sig.name == signal_name:
                return sig
        return None


def _active_mux_value(frame: Frame, message: Message) -> int | None:
    """Raw (unscaled) value of the message's multiplexor signal, if any."""
    mux_sig = message.multiplexor_signal
    if mux_sig is None:
        return None
    return bitfield.extract(
        frame.data, mux_sig.start_bit, mux_sig.length, mux_sig.byte_order, mux_sig.is_signed
    )


def decode_frame(
    frame: Frame, db: Database, stats: DecodeStats | None = None
) -> DecodedFrame | None:
    """Decode one raw frame using `db`.

    Returns `None` for an unknown arbitration ID -- the caller should treat
    that as "nothing to do", not an error. If `stats` is given, unknown IDs,
    successful decodes, and any per-signal extraction errors are all
    recorded there rather than raised.
    """
    message = db.get(frame.arbitration_id)
    if message is None:
        if stats is not None:
            stats.record_unknown(frame)
        return None

    try:
        mux_value = _active_mux_value(frame, message)
    except ValueError:
        if stats is not None:
            stats.record_error()
        return None

    decoded_signals: list[DecodedSignal] = []
    for sig in message.signals:
        if sig.multiplexer_id is not None and sig.multiplexer_id != mux_value:
            continue
        try:
            raw = bitfield.extract(
                frame.data, sig.start_bit, sig.length, sig.byte_order, sig.is_signed
            )
        except ValueError:
            if stats is not None:
                stats.record_error()
            continue
        value = raw * sig.scale + sig.offset
        decoded_signals.append(
            DecodedSignal(name=sig.name, value=value, unit=sig.unit, timestamp=frame.timestamp)
        )

    decoded = DecodedFrame(
        frame_id=frame.arbitration_id,
        name=message.name,
        signals=tuple(decoded_signals),
        timestamp=frame.timestamp,
    )
    if stats is not None:
        stats.record_decoded(frame)
    return decoded


def encode_signal_into(data: bytearray, signal: Signal, value: float) -> None:
    """Encode a physical `value` for `signal` into `data`, in place.

    Inverse of the scaling `decode_frame` applies: `raw = round((value -
    offset) / scale)`, then written via `bitfield.encode`. Shared by the
    synthetic source and the round-trip tests so there is exactly one encode
    path to keep in sync with `decode_frame`'s decode path.
    """
    raw = round((value - signal.offset) / signal.scale)
    bitfield.encode(raw, data, signal.start_bit, signal.length, signal.byte_order)


def encode_message(message: Message, values: dict[str, float]) -> bytearray:
    """Build a full `message.length`-byte payload from a `{signal_name: physical_value}`
    mapping. Handles multiplexing: if `message` has a multiplexor signal, its value
    must be in `values`, and only signals matching that multiplexer_id (or unmuxed
    signals) are encoded -- others are left as zero bytes. Signals absent from
    `values` are simply left unset (zero).

    Used by the synthetic source to build plausible frames, and by tests to build
    frames without duplicating the decode-side bit-layout logic.
    """
    data = bytearray(message.length)
    mux_sig = message.multiplexor_signal
    mux_value: int | None = None
    if mux_sig is not None:
        if mux_sig.name not in values:
            raise KeyError(
                f"multiplexor signal {mux_sig.name!r} value required "
                f"to encode message {message.name!r}"
            )
        encode_signal_into(data, mux_sig, values[mux_sig.name])
        mux_value = round((values[mux_sig.name] - mux_sig.offset) / mux_sig.scale)

    for sig in message.signals:
        if sig is mux_sig:
            continue
        if sig.multiplexer_id is not None and sig.multiplexer_id != mux_value:
            continue
        if sig.name not in values:
            continue
        encode_signal_into(data, sig, values[sig.name])

    return data
