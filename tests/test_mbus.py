import pytest

from hgtb.mbus import (
    ACK,
    C_REQ_UD2,
    C_RSP_UD,
    CI_RSP_VARIABLE,
    AckFrame,
    ChecksumError,
    FixedHeader,
    FrameError,
    LongFrame,
    MBusError,
    ShortFrame,
    bcd_to_int,
    build_rsp_ud,
    checksum,
    decode_frame,
    decode_manufacturer,
    encode_manufacturer,
    encode_record,
    int_to_bcd,
    parse_rsp_ud,
)


def test_checksum_is_sum_mod_256():
    assert checksum([0x5B, 0x01]) == 0x5C
    assert checksum([0xFF, 0xFF, 0x03]) == 0x01


def test_short_frame_matches_reference_bytes_and_roundtrips():
    raw = ShortFrame(C_REQ_UD2, 0x01).encode()
    assert raw == bytes([0x10, 0x5B, 0x01, 0x5C, 0x16])
    assert decode_frame(raw) == ShortFrame(C_REQ_UD2, 0x01)


def test_long_frame_roundtrip():
    frame = LongFrame(C_RSP_UD, 0x05, CI_RSP_VARIABLE, bytes(range(20)))
    raw = frame.encode()
    assert raw[0] == raw[3] == 0x68 and raw[1] == raw[2] == 23 and raw[-1] == 0x16
    assert decode_frame(raw) == frame


def test_single_character_ack():
    assert decode_frame(bytes([ACK])) == AckFrame()


def test_corrupted_checksum_raises_checksum_error():
    raw = bytearray(LongFrame(C_RSP_UD, 1, CI_RSP_VARIABLE, b"\x01\x02").encode())
    raw[-2] ^= 0x01
    with pytest.raises(ChecksumError):
        decode_frame(bytes(raw))


def test_structural_errors_raise_frame_error():
    good = LongFrame(C_RSP_UD, 1, CI_RSP_VARIABLE, b"\x01\x02").encode()
    bad_stop = good[:-1] + b"\x00"
    bad_len = good[:1] + b"\x09" + good[2:]
    truncated = good[:-3]
    for raw in (bad_stop, bad_len, truncated, b"", b"\x42\x00"):
        with pytest.raises(FrameError):
            decode_frame(raw)


def test_bcd_roundtrip_and_invalid_digit():
    assert int_to_bcd(12345678, 4) == bytes([0x78, 0x56, 0x34, 0x12])
    assert bcd_to_int(int_to_bcd(90817263, 4)) == 90817263
    with pytest.raises(MBusError):
        bcd_to_int(b"\x1A")
    with pytest.raises(ValueError):
        int_to_bcd(100, 1)


def test_manufacturer_code_roundtrip():
    # Kamstrup "KAM" = 0x2C2D laut Herstellerliste (FLAG Association)
    assert encode_manufacturer("KAM") == bytes([0x2D, 0x2C])
    assert decode_manufacturer(encode_manufacturer("HGT")) == "HGT"


def test_variable_data_structure_roundtrip_with_signed_values():
    header = FixedHeader(serial=12345678, manufacturer="HGT", version=2, medium=0x04, access_no=7)
    records = (
        encode_record(0x0C, 0x06, 4711)      # 4711 kWh, BCD
        + encode_record(0x04, 0x13, 123456)  # 123,456 m3
        + encode_record(0x02, 0x5A, -55)     # -5,5 °C
        + b"\x2F\x2F"                        # Füllbytes
    )
    head, recs = parse_rsp_ud(build_rsp_ud(0x01, header, records))
    assert head == header
    values = {r.quantity: (r.value, r.unit) for r in recs}
    assert values["energy"] == (pytest.approx(4_711_000.0), "Wh")
    assert values["volume"] == (pytest.approx(123.456), "m3")
    assert values["flow_temp"] == (pytest.approx(-5.5), "°C")
