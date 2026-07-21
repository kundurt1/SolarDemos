from dbc.parser import Database
from decode.decoder import decode_frame, encode_message
from decode.frame import Frame
from decode.stats import DecodeStats


def test_decodes_known_frame_to_named_signals(db: Database) -> None:
    message = db.by_name["BMS_PACK"]
    values = {
        "pack_voltage_v": 118.5,
        "pack_current_a": -12.3,
        "pack_temp_c": 41.0,
        "soc_pct": 76.5,
        "bms_fault": 0.0,
    }
    data = bytes(encode_message(message, values))
    frame = Frame(message.frame_id, len(data), data, timestamp=12.34)

    decoded = decode_frame(frame, db)

    assert decoded is not None
    assert decoded.name == "BMS_PACK"
    assert decoded.frame_id == message.frame_id
    for name, expected in values.items():
        signal = decoded.get(name)
        assert signal is not None
        assert signal.timestamp == 12.34
        assert abs(signal.value - expected) < 0.2


def test_multiplexing_selects_only_the_active_string(db: Database) -> None:
    message = db.by_name["MPPT_STRING_DETAIL"]
    values = {"mppt_state": 1.0, "string_1_v": 72.5, "string_1_i": 3.2}
    data = bytes(encode_message(message, values))
    frame = Frame(message.frame_id, len(data), data, timestamp=0.0)

    decoded = decode_frame(frame, db)

    assert decoded is not None
    names = {s.name for s in decoded.signals}
    assert names == {"mppt_state", "string_1_v", "string_1_i"}
    assert "string_0_v" not in names
    assert "string_2_v" not in names


def test_unknown_id_returns_none_and_is_counted_not_raised(db: Database) -> None:
    stats = DecodeStats()
    unknown_frame = Frame(arbitration_id=0x7DF, dlc=8, data=bytes(8), timestamp=1.0)

    result = decode_frame(unknown_frame, db, stats=stats)

    assert result is None
    assert stats.unknown_count == 1
    assert stats.unknown_by_id[0x7DF] == 1
    assert stats.total_frames == 1


def test_stats_records_successful_decodes(db: Database) -> None:
    stats = DecodeStats()
    message = db.by_name["MOTOR_STATUS"]
    data = bytes(encode_message(message, {"rpm": 3000.0}))
    frame = Frame(message.frame_id, len(data), data, timestamp=0.5)

    decode_frame(frame, db, stats=stats)

    assert stats.total_frames == 1
    assert stats.frames_by_id[message.frame_id] == 1
    assert stats.unknown_count == 0
