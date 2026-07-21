"""Hand-computed extraction examples, fixed against the hypothesis property
test in test_bitfield_roundtrip.py. If these break, the bug is in the
bitfield layer itself, not in randomized input."""

from decode.bitfield import encode, extract


def test_intel_low_nibble() -> None:
    # 0xAB = 0b1010_1011 -- low nibble (bits 0-3) is 0xB.
    assert extract(b"\xab", start_bit=0, length=4, byte_order="little", is_signed=False) == 0xB


def test_intel_high_nibble() -> None:
    # High nibble (bits 4-7) is 0xA. Intel start_bit is the LSB of the signal.
    assert extract(b"\xab", start_bit=4, length=4, byte_order="little", is_signed=False) == 0xA


def test_intel_16bit_spans_two_bytes() -> None:
    # Little-endian: byte0 is least significant -> value is 0x1234.
    raw = extract(b"\x34\x12", start_bit=0, length=16, byte_order="little", is_signed=False)
    assert raw == 0x1234


def test_intel_signed_negative_one() -> None:
    assert extract(b"\xff", start_bit=0, length=8, byte_order="little", is_signed=True) == -1


def test_motorola_high_nibble() -> None:
    # 0xAB = 0b1010_1011. Motorola start_bit is the MSB of the signal, in DBC
    # sawtooth numbering -- for byte 0, bit 7 (the physical MSB) is start_bit=7.
    assert extract(b"\xab", start_bit=7, length=4, byte_order="big", is_signed=False) == 0xA


def test_motorola_low_nibble() -> None:
    # Low nibble's MSB (physical bit 3) is DBC start_bit=3.
    assert extract(b"\xab", start_bit=3, length=4, byte_order="big", is_signed=False) == 0xB


def test_motorola_16bit_spans_two_bytes() -> None:
    # Whole 2-byte payload as one big-endian signal: MSB is byte0's bit 7 -> start_bit=7.
    assert extract(b"\x12\x34", start_bit=7, length=16, byte_order="big", is_signed=False) == 0x1234


def test_motorola_16bit_across_an_8byte_frame() -> None:
    # Same 16-bit field, but living in bytes 0-1 of an 8-byte frame: start_bit
    # is still 7 (MSB of byte0), matching cell_voltage_0 in dbc/solarcar.dbc.
    data = b"\x10\x04\x00\x00\x00\x00\x00\x00"
    assert extract(data, start_bit=7, length=16, byte_order="big", is_signed=False) == 0x1004


def test_motorola_signed_negative_one() -> None:
    assert extract(b"\xff\xff", start_bit=7, length=16, byte_order="big", is_signed=True) == -1


def test_motorola_signed_min_value() -> None:
    assert extract(b"\x80\x00", start_bit=7, length=16, byte_order="big", is_signed=True) == -32768


def test_motorola_signed_positive() -> None:
    assert extract(b"\x7f\xff", start_bit=7, length=16, byte_order="big", is_signed=True) == 32767


def test_encode_is_inverse_of_extract_intel() -> None:
    data = bytearray(2)
    encode(0x1234, data, start_bit=0, length=16, byte_order="little")
    assert bytes(data) == b"\x34\x12"
    raw = extract(bytes(data), start_bit=0, length=16, byte_order="little", is_signed=False)
    assert raw == 0x1234


def test_encode_is_inverse_of_extract_motorola() -> None:
    data = bytearray(8)
    encode(0x1004, data, start_bit=7, length=16, byte_order="big")
    assert bytes(data)[:2] == b"\x10\x04"
    assert extract(bytes(data), start_bit=7, length=16, byte_order="big", is_signed=False) == 0x1004


def test_encode_negative_value_two_complement() -> None:
    data = bytearray(2)
    encode(-1, data, start_bit=0, length=16, byte_order="little")
    assert bytes(data) == b"\xff\xff"
    assert extract(bytes(data), start_bit=0, length=16, byte_order="little", is_signed=True) == -1


def test_encode_does_not_disturb_neighboring_bits() -> None:
    # Two adjacent 4-bit fields in one byte must not clobber each other.
    data = bytearray(1)
    encode(0xA, data, start_bit=4, length=4, byte_order="little")
    encode(0xB, data, start_bit=0, length=4, byte_order="little")
    assert bytes(data) == b"\xab"
