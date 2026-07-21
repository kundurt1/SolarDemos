"""The key property test (per CLAUDE.md): for every signal in the DBC, for
random values in its valid range, encode into a frame and decode it back --
the value must survive within quantization error. If this holds across every
signal layout (Intel/Motorola, signed/unsigned, muxed/unmuxed), the bitfield
layer is correct and everything else is plumbing."""

from hypothesis import given, settings
from hypothesis import strategies as st

from dbc.parser import Database, Message, Signal
from decode.decoder import decode_frame, encode_message
from decode.frame import Frame


def _collect(db: Database) -> list[tuple[Message, Signal]]:
    return [(message, signal) for message in db.messages for signal in message.signals]


def _quantization_tolerance(signal: Signal) -> float:
    # Encoding rounds `value` to the nearest raw integer step, so the largest
    # possible error is half a scale step (plus float slop).
    return signal.scale / 2 + 1e-6


def test_every_signal_round_trips(db: Database) -> None:
    for message, signal in _collect(db):
        _check_round_trip(message, signal, signal.minimum)
        _check_round_trip(message, signal, signal.maximum)
        _check_round_trip(message, signal, (signal.minimum + signal.maximum) / 2)


def _check_round_trip(message: Message, signal: Signal, value: float) -> None:
    values = {signal.name: value}
    if signal.multiplexer_id is not None:
        assert message.multiplexor_signal is not None
        values[message.multiplexor_signal.name] = float(signal.multiplexer_id)

    data = bytes(encode_message(message, values))
    frame = Frame(message.frame_id, len(data), data, timestamp=0.0)
    decoded = decode_frame(frame, message_db_of(message))

    assert decoded is not None
    decoded_signal = decoded.get(signal.name)
    assert decoded_signal is not None
    assert abs(decoded_signal.value - value) <= _quantization_tolerance(signal)


def message_db_of(message: Message) -> Database:
    # decode_frame needs a Database to look up the message by frame_id; a
    # single-message Database is sufficient and keeps this test decoupled
    # from needing the full session fixture inside a plain assertion helper.
    return Database(messages=(message,))


@given(data=st.data())
@settings(max_examples=200, deadline=None)
def test_signal_round_trip_property(db: Database, data: st.DataObject) -> None:
    """Hypothesis-driven version of the same property: pick a random signal,
    then a random value in its valid range, and assert the round trip."""
    message, signal = data.draw(st.sampled_from(_collect(db)), label="message, signal")
    value = data.draw(
        st.floats(
            min_value=signal.minimum,
            max_value=signal.maximum,
            allow_nan=False,
            allow_infinity=False,
        ),
        label="value",
    )
    _check_round_trip(message, signal, value)
