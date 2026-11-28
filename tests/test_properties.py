"""Property-based Tests (Hypothesis): Eigenschaften, die für ALLE Eingaben gelten."""

import hashlib

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from hgtb.bus import SimulatedBus
from hgtb.controller import REGISTER_MAP, HeatingControllerSim, IllegalDataValue
from hgtb.faults import FaultType
from hgtb.gateway import Gateway
from hgtb.heat_meter import HeatMeterSim
from hgtb.mbus import (
    FixedHeader,
    LongFrame,
    MBusError,
    ShortFrame,
    bcd_to_int,
    build_rsp_ud,
    decode_frame,
    decode_manufacturer,
    decode_records,
    encode_manufacturer,
    encode_record,
    int_to_bcd,
    parse_rsp_ud,
)
from hgtb.release_gate import DeviceState, FirmwareManifest, Version, evaluate_release

byte = st.integers(0, 255)
long_frames = st.builds(LongFrame, byte, byte, byte, st.binary(max_size=252))
letters = st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=3, max_size=3)
INT_DIFS = {0x01: 1, 0x02: 2, 0x03: 3, 0x04: 4, 0x06: 6, 0x07: 8}
VIF_EXPONENT = {0x03: 0, 0x06: 3, 0x13: -3, 0x2B: 0, 0x3B: -3, 0x5A: -1, 0x5E: -1, 0x61: -2}
VIFS = sorted(VIF_EXPONENT)


# -- Codec ------------------------------------------------------------------- #


@given(byte, byte)
def test_prop_short_frame_roundtrip(c, a):
    assert decode_frame(ShortFrame(c, a).encode()) == ShortFrame(c, a)


@given(long_frames)
def test_prop_long_frame_roundtrip(frame):
    assert decode_frame(frame.encode()) == frame


@given(long_frames, st.data())
def test_prop_every_single_byte_error_is_detected(frame, data):
    raw = bytearray(frame.encode())
    pos = data.draw(st.integers(0, len(raw) - 1))
    delta = data.draw(st.integers(1, 255))
    raw[pos] ^= delta
    with pytest.raises(MBusError):
        decode_frame(bytes(raw))


@given(st.binary(max_size=300))
def test_prop_decoder_never_crashes_on_garbage(raw):
    try:
        frame = decode_frame(raw)
        if isinstance(frame, LongFrame):
            parse_rsp_ud(frame)
    except MBusError:
        pass


@given(st.integers(1, 6).flatmap(lambda n: st.tuples(st.just(n), st.integers(0, 10 ** (2 * n) - 1))))
def test_prop_bcd_roundtrip(n_value):
    n, value = n_value
    assert bcd_to_int(int_to_bcd(value, n)) == value


@given(letters)
def test_prop_manufacturer_roundtrip(code):
    assert decode_manufacturer(encode_manufacturer(code)) == code


@given(st.sampled_from(sorted(INT_DIFS)), st.sampled_from(VIFS), st.data())
def test_prop_integer_record_roundtrip(dif, vif, data):
    bits = 8 * INT_DIFS[dif]
    raw = data.draw(st.integers(-(2 ** (bits - 1)), 2 ** (bits - 1) - 1))
    (record,) = decode_records(encode_record(dif, vif, raw))
    assert record.value == pytest.approx(raw * 10.0 ** VIF_EXPONENT[vif], rel=1e-9, abs=1e-9)


@given(
    st.integers(0, 99_999_999), letters, byte, byte, byte, byte,
    st.lists(st.tuples(st.sampled_from([0x02, 0x04]), st.sampled_from(VIFS), st.integers(-30000, 30000)),
             max_size=10),
)
def test_prop_rsp_ud_roundtrip(serial, manu, version, medium, access, status, recs):
    header = FixedHeader(serial, manu, version, medium, access, status)
    payload = b"".join(encode_record(d, v, x) for d, v, x in recs)
    head, records = parse_rsp_ud(decode_frame(build_rsp_ud(1, header, payload).encode()))
    assert head == header and len(records) == len(recs)


# -- Versionen und Release-Gate --------------------------------------------- #

nums = st.integers(0, 50)
pre = st.none() | st.lists(st.integers(0, 20).map(str) | st.sampled_from(["alpha", "beta", "rc"]),
                           min_size=1, max_size=3).map(".".join)
versions = st.builds(Version, nums, nums, nums, pre)


@given(versions)
def test_prop_version_parse_str_roundtrip(v):
    assert Version.parse(str(v)) == v


@given(versions, versions, versions)
def test_prop_version_order_is_total_and_transitive(a, b, c):
    assert (a < b) + (b < a) + (a == b) == 1
    if a <= b and b <= c:
        assert a <= c


@given(versions)
def test_prop_prerelease_sorts_before_release(v):
    assume(v.prerelease is not None)
    assert v < Version(v.major, v.minor, v.patch)


@given(st.binary(min_size=1, max_size=2048), st.data())
def test_prop_any_bit_flip_in_image_is_rejected(image, data):
    manifest = FirmwareManifest("HGW-100", "2.0.0", hashlib.sha256(image).hexdigest(), len(image))
    device = DeviceState("HGW-100", "1.0.0")
    assert evaluate_release(image, manifest, device).passed
    pos = data.draw(st.integers(0, len(image) - 1))
    bit = data.draw(st.integers(0, 7))
    flipped = bytearray(image)
    flipped[pos] ^= 1 << bit
    result = evaluate_release(bytes(flipped), manifest, device)
    assert not result.passed and [c.name for c in result.failures] == ["sha256"]


@given(versions, versions)
def test_prop_gate_accepts_only_strict_upgrades(new, installed):
    image = b"fw"
    manifest = FirmwareManifest("HGW-100", str(new), hashlib.sha256(image).hexdigest())
    result = evaluate_release(image, manifest, DeviceState("HGW-100", str(installed)), allow_prerelease=True)
    assert result.passed is (new > installed)


# -- Simulatoren ------------------------------------------------------------- #

writable = st.sampled_from([r for r in REGISTER_MAP if r.writable])


@given(writable, st.data())
def test_prop_register_write_read_roundtrip_in_range(reg, data):
    steps = round((reg.maximum - reg.minimum) / reg.scale)
    value = reg.minimum + data.draw(st.integers(0, steps)) * reg.scale
    ctrl = HeatingControllerSim()
    ctrl.write(reg.name, value)
    assert ctrl.read(reg.name) == pytest.approx(value, abs=reg.scale / 2)


@given(writable, st.floats(1.0, 1000.0), st.booleans())
def test_prop_register_out_of_range_always_rejected(reg, distance, below):
    value = reg.minimum - distance if below else reg.maximum + distance
    with pytest.raises(IllegalDataValue):
        HeatingControllerSim().write(reg.name, value)


@given(st.lists(st.tuples(st.floats(0, 3600), st.floats(-200, 3000), st.floats(5, 95), st.floats(5, 95)),
                max_size=30))
def test_prop_meter_counters_never_decrease(steps):
    meter = HeatMeterSim(address=1, serial=1)
    for seconds, flow, t_flow, t_return in steps:
        e0, v0 = meter.energy_wh, meter.volume_l
        meter.flow_lph, meter.flow_temp_c, meter.return_temp_c = flow, t_flow, t_return
        meter.advance(seconds)
        assert meter.energy_wh >= e0 and meter.volume_l >= v0
        assert meter.power_w() >= 0


@given(st.floats(-30, 25), st.floats(0.2, 3.5), st.floats(30, 90), st.floats(-10, 10))
def test_prop_flow_setpoint_stays_within_safe_band(outdoor, slope, max_flow, offset):
    ctrl = HeatingControllerSim()
    ctrl.outdoor_temp_c = outdoor
    ctrl.write("curve_slope", round(slope, 2))
    ctrl.write("max_flow_temp", round(max_flow, 1))
    ctrl.write("flow_offset", round(offset, 1))
    sp = ctrl.flow_setpoint()
    assert sp == 0.0 or ctrl.room_setpoint() <= sp <= ctrl.read("max_flow_temp")


@given(st.lists(st.tuples(st.sampled_from(list(FaultType)), st.none() | st.integers(1, 5)), max_size=6),
       st.integers(1, 6))
def test_prop_gateway_never_raises_and_result_is_consistent(faults, polls):
    meter = HeatMeterSim(address=1, serial=1)
    for fault, count in faults:
        meter.faults.inject(fault, count)
    gw = Gateway(SimulatedBus([meter]))
    for _ in range(polls):
        meter.advance(60)
        result = gw.poll(1)
        assert 1 <= result.attempts <= gw.retries + 1
        if result.reading is None:
            assert len(result.alarms) == 1


class _Fixed:
    def __init__(self, response):
        self.response = response

    def handle(self, raw):
        return self.response


@given(st.lists(st.binary(min_size=1, max_size=40), min_size=2, max_size=4))
def test_prop_collision_is_bitwise_and_with_idle_mark(responses):
    """Gefunden per Mutationstest: Kollisionsmodell (Space dominant = UND) war ungetestet."""
    out = SimulatedBus([_Fixed(r) for r in responses]).transact(b"\x10\x5b\x01\x5c\x16")
    length = max(map(len, responses))
    for i in range(length):
        expected = 0xFF
        for r in responses:
            expected &= r[i] if i < len(r) else 0xFF  # kürzere Antwort: Ruhepegel Mark = 1
        assert out[i] == expected
