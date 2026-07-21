"""Bit-level extraction and encoding for CAN signals.

This is the layer that has to get Intel vs. Motorola byte order right --
per CLAUDE.md, it's the #1 source of silent, wrong-value bugs. Everything
here is integer-only (no scale/offset); those live in `decode/decoder.py`.

Bit numbering follows the standard DBC convention: for an N-byte payload,
bits are numbered 0..8N-1 where byte `n`, bit position `p` (p=0 is that
byte's LSB, p=7 is its MSB) maps to global DBC bit number `8*n + p`.

- Intel / little-endian ("@1") signals: `start_bit` is the *least*
  significant bit of the signal, in DBC numbering. The signal's bits run
  contiguously upward from there in the little-endian integer formed by
  the whole payload -- i.e. `(int.from_bytes(data, "little") >> start_bit)
  & mask`.

- Motorola / big-endian ("@0") signals: `start_bit` is the *most*
  significant bit of the signal, in DBC numbering. Bit numbers "sawtooth"
  across byte boundaries as significance decreases, which is exactly what
  you get by locating that same bit inside `int.from_bytes(data, "big")`
  and walking downward: `msb_pos = (nbytes-1 - start_bit//8)*8 +
  start_bit%8`, `lsb_pos = msb_pos - length + 1`,
  `(int.from_bytes(data, "big") >> lsb_pos) & mask`.

`encode` is the exact inverse of `extract`: mask out the field's bits in
the payload integer and OR in the new value at the same position.
"""

from __future__ import annotations

from typing import Literal

ByteOrder = Literal["little", "big"]


def _validate(nbytes: int, start_bit: int, length: int) -> None:
    if length <= 0:
        raise ValueError(f"signal length must be positive, got {length}")
    total_bits = nbytes * 8
    if not (0 <= start_bit < total_bits):
        raise ValueError(f"start_bit {start_bit} out of range for {nbytes}-byte payload")


def _big_endian_lsb_pos(nbytes: int, start_bit: int, length: int) -> int:
    """Position (0 = LSB) of the signal's least significant bit within
    `int.from_bytes(data, "big")`, for a Motorola-ordered signal whose
    DBC start_bit (the MSB, in DBC sawtooth numbering) is given."""
    msb_pos = (nbytes - 1 - start_bit // 8) * 8 + (start_bit % 8)
    lsb_pos = msb_pos - length + 1
    if lsb_pos < 0:
        raise ValueError(
            f"Motorola signal (start_bit={start_bit}, length={length}) "
            f"overruns a {nbytes}-byte payload"
        )
    return lsb_pos


def extract(
    data: bytes, start_bit: int, length: int, byte_order: ByteOrder, is_signed: bool
) -> int:
    """Extract a raw (unscaled) integer value for one signal from a frame payload."""
    nbytes = len(data)
    _validate(nbytes, start_bit, length)
    mask = (1 << length) - 1

    if byte_order == "little":
        payload_int = int.from_bytes(data, "little")
        raw = (payload_int >> start_bit) & mask
    else:
        payload_int = int.from_bytes(data, "big")
        lsb_pos = _big_endian_lsb_pos(nbytes, start_bit, length)
        raw = (payload_int >> lsb_pos) & mask

    if is_signed and (raw & (1 << (length - 1))):
        raw -= 1 << length
    return raw


def encode(value: int, data: bytearray, start_bit: int, length: int, byte_order: ByteOrder) -> None:
    """Write a raw (unscaled) integer value for one signal into a frame payload,
    in place. `value` may be negative; it is truncated to `length` bits
    two's-complement, same as `extract` would read back."""
    nbytes = len(data)
    _validate(nbytes, start_bit, length)
    mask = (1 << length) - 1
    uvalue = value & mask

    if byte_order == "little":
        payload_int = int.from_bytes(bytes(data), "little")
        payload_int &= ~(mask << start_bit)
        payload_int |= uvalue << start_bit
        data[:] = payload_int.to_bytes(nbytes, "little")
    else:
        payload_int = int.from_bytes(bytes(data), "big")
        lsb_pos = _big_endian_lsb_pos(nbytes, start_bit, length)
        payload_int &= ~(mask << lsb_pos)
        payload_int |= uvalue << lsb_pos
        data[:] = payload_int.to_bytes(nbytes, "big")
