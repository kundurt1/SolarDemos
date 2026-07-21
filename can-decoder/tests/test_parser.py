from dbc.parser import Database, DbcParseError, loads


def test_parses_all_expected_messages(db: Database) -> None:
    names = {m.name for m in db.messages}
    assert names == {
        "BMS_PACK",
        "BMS_CELLS",
        "MPPT_STRING_DETAIL",
        "MOTOR_STATUS",
        "DRIVER_INPUT",
    }


def test_by_frame_id_and_by_name_agree(db: Database) -> None:
    for message in db.messages:
        assert db.get(message.frame_id) is message
        assert db.by_name[message.name] is message


def test_unknown_frame_id_returns_none(db: Database) -> None:
    assert db.get(0x7DF) is None


def test_endianness_and_signedness_parsed_correctly(db: Database) -> None:
    bms_pack = db.by_name["BMS_PACK"]
    signals = {s.name: s for s in bms_pack.signals}
    assert signals["pack_voltage_v"].byte_order == "little"
    assert signals["pack_voltage_v"].is_signed is False
    assert signals["pack_current_a"].is_signed is True

    bms_cells = db.by_name["BMS_CELLS"]
    assert all(s.byte_order == "big" for s in bms_cells.signals)

    driver = db.by_name["DRIVER_INPUT"]
    driver_signals = {s.name: s for s in driver.signals}
    assert driver_signals["throttle_pct"].byte_order == "big"
    assert driver_signals["drive_mode"].byte_order == "little"


def test_multiplexing_parsed_correctly(db: Database) -> None:
    mppt = db.by_name["MPPT_STRING_DETAIL"]
    assert mppt.is_multiplexed
    assert mppt.multiplexor_signal is not None
    assert mppt.multiplexor_signal.name == "mppt_state"

    by_name = {s.name: s for s in mppt.signals}
    assert by_name["string_0_v"].multiplexer_id == 0
    assert by_name["string_1_v"].multiplexer_id == 1
    assert by_name["string_2_i"].multiplexer_id == 2
    assert by_name["mppt_state"].multiplexer_id is None

    motor = db.by_name["MOTOR_STATUS"]
    assert not motor.is_multiplexed
    assert motor.multiplexor_signal is None


def test_scale_offset_and_range_parsed(db: Database) -> None:
    pack_temp = {s.name: s for s in db.by_name["BMS_PACK"].signals}["pack_temp_c"]
    assert pack_temp.scale == 1.0
    assert pack_temp.offset == -40.0
    assert pack_temp.minimum == -40.0
    assert pack_temp.maximum == 120.0
    assert pack_temp.unit == "degC"


def test_comment_and_metadata_lines_are_tolerated() -> None:
    text = """
VERSION ""

NS_ :
    NS_DESC_
    SG_MUL_VAL_

BS_:

BU_: A B

BO_ 1 M1: 1 A
 SG_ x : 0|8@1+ (1,0) [0|255] "" B

CM_ BO_ 1 "a comment";
BA_ "SomeAttr" BO_ 1 1;
VAL_ 1 x 0 "off" 1 "on" ;
"""
    parsed = loads(text)
    assert len(parsed.messages) == 1
    assert parsed.messages[0].signals[0].name == "x"


def test_malformed_signal_line_raises() -> None:
    text = """
BO_ 1 M1: 1 A
 SG_ this is not a valid signal line
"""
    try:
        loads(text)
    except DbcParseError:
        pass
    else:
        raise AssertionError("expected DbcParseError for malformed SG_ line")
