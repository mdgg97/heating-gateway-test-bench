import pytest

from hgtb.heat_meter import HeatMeterSim
from hgtb.mbus import (
    ACK,
    C_REQ_UD2,
    C_REQ_UD2_FCB,
    C_RSP_UD,
    C_SND_NKE,
    LongFrame,
    ShortFrame,
    decode_frame,
    parse_rsp_ud,
)


def req(address, control=C_REQ_UD2):
    return ShortFrame(control, address).encode()


def test_snd_nke_is_acknowledged():
    meter = HeatMeterSim(address=3, serial=1)
    assert meter.handle(req(3, C_SND_NKE)) == bytes([ACK])


def test_req_ud2_returns_valid_rsp_ud():
    meter = HeatMeterSim(address=1, serial=87654321, energy_wh=1500.0, volume_l=2500.0)
    frame = decode_frame(meter.handle(req(1)))
    assert isinstance(frame, LongFrame) and frame.control == C_RSP_UD and frame.address == 1
    header, records = parse_rsp_ud(frame)
    values = {r.quantity: r.value for r in records}
    assert header.serial == 87654321 and header.manufacturer == "HGT"
    assert values["energy"] == pytest.approx(1500.0)
    assert values["volume"] == pytest.approx(2.5)
    assert values["flow_temp"] == pytest.approx(70.0)
    assert values["return_temp"] == pytest.approx(50.0)


def test_other_address_and_corrupted_request_get_no_answer():
    meter = HeatMeterSim(address=1, serial=1)
    assert meter.handle(req(2)) is None
    corrupted = bytearray(req(1))
    corrupted[3] ^= 0xFF
    assert meter.handle(bytes(corrupted)) is None


def test_energy_integration_matches_thermodynamics():
    # 500 l/h, 20 K Spreizung -> 500/3600 kg/s * 4186 J/kgK * 20 K = 11 627,8 W
    meter = HeatMeterSim(address=1, serial=1)
    assert meter.power_w() == pytest.approx(11627.78, rel=1e-4)
    meter.advance(3600)
    assert meter.energy_wh == pytest.approx(11627.78, rel=1e-4)
    assert meter.volume_l == pytest.approx(500.0)
    # Regression: Rückwärtsfluss lässt das Volumenzählwerk nicht rückwärts laufen
    meter.flow_lph = -100.0
    meter.advance(3600)
    assert meter.volume_l == pytest.approx(500.0) and meter.power_w() == 0.0
    # Regression: Energiezählwerk (8 BCD-Stellen) läuft über statt abzustürzen
    meter.energy_wh = 100_000_123.0
    values = {r.quantity: r.value for r in parse_rsp_ud(decode_frame(meter.handle(req(1))))[1]}
    assert values["energy"] == pytest.approx(123.0)


def test_access_number_increments_per_response():
    meter = HeatMeterSim(address=1, serial=1, access_no=254)
    controls = [C_REQ_UD2_FCB, C_REQ_UD2, C_REQ_UD2_FCB]  # FCB wechselt je Anfrage
    numbers = [parse_rsp_ud(decode_frame(meter.handle(req(1, c))))[0].access_no for c in controls]
    assert numbers == [255, 0, 1]
    # Regression: Wiederholung mit gleichem FCB -> identische Antwort (EN 13757-2)
    again = parse_rsp_ud(decode_frame(meter.handle(req(1, C_REQ_UD2_FCB))))[0].access_no
    assert again == 1
    # Nach SND_NKE wird das FCB-Gedächtnis zurückgesetzt
    meter.handle(req(1, C_SND_NKE))
    assert parse_rsp_ud(decode_frame(meter.handle(req(1, C_REQ_UD2_FCB))))[0].access_no == 2
