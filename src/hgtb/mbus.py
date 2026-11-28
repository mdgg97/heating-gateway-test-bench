"""M-Bus-Codec nach EN 13757-2 (Rahmen) und EN 13757-3 (Anwendungsschicht).

Unterstützt wird die Teilmenge, die ein Gebäude-Energie-Gateway beim Auslesen
von Wärmemengenzählern braucht:

* Einzelzeichen (ACK, 0xE5), Kurzrahmen (0x10 ...) und Langrahmen (0x68 ...)
* Prüfsumme = arithmetische Summe über C-, A-, CI-Feld und Nutzdaten, mod 256
* Variable Datenstruktur (CI = 0x72) mit festem 12-Byte-Header
* Datensätze mit DIF/VIF für Energie, Volumen, Leistung, Durchfluss und
  Temperaturen (ganzzahlig vorzeichenbehaftet oder BCD)

DIFE/VIFE-Erweiterungen (Speichernummer, Tarif, Untereinheit) werden bewusst
abgelehnt statt still falsch interpretiert.
"""

from __future__ import annotations

from dataclasses import dataclass

ACK = 0xE5
START_SHORT = 0x10
START_LONG = 0x68
STOP = 0x16

C_SND_NKE = 0x40
C_REQ_UD2 = 0x5B
C_REQ_UD2_FCB = 0x7B
C_RSP_UD = 0x08
CI_RSP_VARIABLE = 0x72

ADDR_BROADCAST_REPLY = 0xFE
ADDR_BROADCAST_NOREPLY = 0xFF

MEDIUM_HEAT_OUTLET = 0x04

FIXED_HEADER_LEN = 12


class MBusError(Exception):
    """Basisklasse für alle Codec-Fehler."""


class FrameError(MBusError):
    """Rahmen ist strukturell ungültig (Start, Länge, Stoppzeichen)."""


class ChecksumError(MBusError):
    """Rahmen ist strukturell korrekt, aber die Prüfsumme stimmt nicht."""


def checksum(data: bytes | bytearray | list[int]) -> int:
    return sum(data) & 0xFF


# --------------------------------------------------------------------------- #
# Rahmen (Link Layer, EN 13757-2)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class AckFrame:
    def encode(self) -> bytes:
        return bytes([ACK])


@dataclass(frozen=True)
class ShortFrame:
    control: int
    address: int

    def encode(self) -> bytes:
        body = bytes([self.control, self.address])
        return bytes([START_SHORT]) + body + bytes([checksum(body), STOP])


@dataclass(frozen=True)
class LongFrame:
    control: int
    address: int
    ci: int
    data: bytes = b""

    def encode(self) -> bytes:
        body = bytes([self.control, self.address, self.ci]) + bytes(self.data)
        if len(body) > 255:
            raise FrameError(f"Nutzdaten zu lang: L={len(body)} > 255")
        length = len(body)
        return (
            bytes([START_LONG, length, length, START_LONG])
            + body
            + bytes([checksum(body), STOP])
        )


Frame = AckFrame | ShortFrame | LongFrame


def decode_frame(raw: bytes) -> Frame:
    raw = bytes(raw)
    if not raw:
        raise FrameError("leerer Rahmen")
    if raw == bytes([ACK]):
        return AckFrame()

    start = raw[0]
    if start == START_SHORT:
        if len(raw) != 5:
            raise FrameError(f"Kurzrahmen muss 5 Bytes haben, hat {len(raw)}")
        if raw[4] != STOP:
            raise FrameError("Stoppzeichen fehlt")
        if checksum(raw[1:3]) != raw[3]:
            raise ChecksumError(
                f"Prüfsumme 0x{raw[3]:02X}, erwartet 0x{checksum(raw[1:3]):02X}"
            )
        return ShortFrame(control=raw[1], address=raw[2])

    if start == START_LONG:
        if len(raw) < 9:
            raise FrameError("Langrahmen zu kurz")
        l1, l2 = raw[1], raw[2]
        if l1 != l2:
            raise FrameError(f"Längenfelder ungleich: {l1} != {l2}")
        if raw[3] != START_LONG:
            raise FrameError("zweites Startzeichen fehlt")
        if l1 < 3:
            raise FrameError("L-Feld kleiner als 3")
        if len(raw) != l1 + 6:
            raise FrameError(f"Rahmenlänge {len(raw)} passt nicht zu L={l1}")
        if raw[-1] != STOP:
            raise FrameError("Stoppzeichen fehlt")
        body = raw[4 : 4 + l1]
        expected = checksum(body)
        if raw[4 + l1] != expected:
            raise ChecksumError(f"Prüfsumme 0x{raw[4 + l1]:02X}, erwartet 0x{expected:02X}")
        return LongFrame(control=body[0], address=body[1], ci=body[2], data=bytes(body[3:]))

    raise FrameError(f"unbekanntes Startzeichen 0x{start:02X}")


# --------------------------------------------------------------------------- #
# Hilfsfunktionen: BCD und Herstellerkennung
# --------------------------------------------------------------------------- #


def int_to_bcd(value: int, length: int) -> bytes:
    """Ganzzahl -> BCD, niederwertiges Byte zuerst (wie auf dem Bus)."""
    if value < 0 or value >= 10 ** (2 * length):
        raise ValueError(f"{value} passt nicht in {length} BCD-Bytes")
    out = bytearray()
    for _ in range(length):
        lo = value % 10
        value //= 10
        hi = value % 10
        value //= 10
        out.append((hi << 4) | lo)
    return bytes(out)


def bcd_to_int(data: bytes) -> int:
    result = 0
    for byte in reversed(data):
        hi, lo = byte >> 4, byte & 0x0F
        if hi > 9 or lo > 9:
            raise MBusError(f"ungültige BCD-Ziffer in 0x{byte:02X}")
        result = result * 100 + hi * 10 + lo
    return result


def encode_manufacturer(code: str) -> bytes:
    code = code.upper()
    if len(code) != 3 or not all("A" <= c <= "Z" for c in code):
        raise ValueError(f"Herstellerkennung muss aus 3 Buchstaben bestehen: {code!r}")
    value = ((ord(code[0]) - 64) << 10) | ((ord(code[1]) - 64) << 5) | (ord(code[2]) - 64)
    return value.to_bytes(2, "little")


def decode_manufacturer(data: bytes) -> str:
    value = int.from_bytes(data[:2], "little")
    return "".join(chr(((value >> shift) & 0x1F) + 64) for shift in (10, 5, 0))


# --------------------------------------------------------------------------- #
# Anwendungsschicht (EN 13757-3)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class FixedHeader:
    serial: int
    manufacturer: str
    version: int
    medium: int
    access_no: int
    status: int = 0

    def encode(self) -> bytes:
        return (
            int_to_bcd(self.serial, 4)
            + encode_manufacturer(self.manufacturer)
            + bytes([self.version & 0xFF, self.medium & 0xFF, self.access_no & 0xFF, self.status & 0xFF])
            + b"\x00\x00"  # Signatur, unverschlüsselt
        )

    @classmethod
    def decode(cls, data: bytes) -> FixedHeader:
        if len(data) < FIXED_HEADER_LEN:
            raise MBusError("fester Header unvollständig")
        return cls(
            serial=bcd_to_int(data[0:4]),
            manufacturer=decode_manufacturer(data[4:6]),
            version=data[6],
            medium=data[7],
            access_no=data[8],
            status=data[9],
        )


@dataclass(frozen=True)
class DataRecord:
    quantity: str
    value: float
    unit: str


# (Basis-VIF, Anzahl Werte, Exponent-Offset, Größe, Einheit)
_VIF_TABLE: tuple[tuple[int, int, int, str, str], ...] = (
    (0x00, 8, -3, "energy", "Wh"),
    (0x10, 8, -6, "volume", "m3"),
    (0x28, 8, -3, "power", "W"),
    (0x38, 8, -6, "volume_flow", "m3/h"),
    (0x58, 4, -3, "flow_temp", "°C"),
    (0x5C, 4, -3, "return_temp", "°C"),
    (0x60, 4, -3, "temp_diff", "K"),
)

# DIF-Datenfeld (unteres Nibble) -> (Länge in Bytes, BCD?)
_DIF_CODING: dict[int, tuple[int, bool]] = {
    0x1: (1, False),
    0x2: (2, False),
    0x3: (3, False),
    0x4: (4, False),
    0x6: (6, False),
    0x7: (8, False),
    0x9: (1, True),
    0xA: (2, True),
    0xB: (3, True),
    0xC: (4, True),
    0xE: (6, True),
}


def _lookup_vif(vif: int) -> tuple[str, str, int]:
    for base, count, offset, quantity, unit in _VIF_TABLE:
        if base <= vif < base + count:
            return quantity, unit, (vif - base) + offset
    raise MBusError(f"VIF 0x{vif:02X} nicht unterstützt")


def encode_record(dif: int, vif: int, raw: int) -> bytes:
    if dif & 0x80 or vif & 0x80:
        raise MBusError("DIFE/VIFE nicht unterstützt")
    _lookup_vif(vif)
    coding = _DIF_CODING.get(dif & 0x0F)
    if coding is None:
        raise MBusError(f"DIF 0x{dif:02X} nicht unterstützt")
    length, is_bcd = coding
    payload = int_to_bcd(raw, length) if is_bcd else raw.to_bytes(length, "little", signed=True)
    return bytes([dif, vif]) + payload


def decode_records(data: bytes) -> list[DataRecord]:
    records: list[DataRecord] = []
    i = 0
    while i < len(data):
        dif = data[i]
        if dif == 0x2F:  # Füllbyte
            i += 1
            continue
        if dif in (0x0F, 0x1F):  # herstellerspezifische Daten bis Rahmenende
            break
        if dif & 0x80:
            raise MBusError("DIFE nicht unterstützt")
        if i + 1 >= len(data):
            raise MBusError("VIF fehlt")
        vif = data[i + 1]
        if vif & 0x80:
            raise MBusError("VIFE nicht unterstützt")
        coding = _DIF_CODING.get(dif & 0x0F)
        if coding is None:
            raise MBusError(f"DIF 0x{dif:02X} nicht unterstützt")
        length, is_bcd = coding
        start, end = i + 2, i + 2 + length
        if end > len(data):
            raise MBusError("Datensatz abgeschnitten")
        chunk = data[start:end]
        raw = bcd_to_int(chunk) if is_bcd else int.from_bytes(chunk, "little", signed=True)
        quantity, unit, exponent = _lookup_vif(vif)
        records.append(DataRecord(quantity, round(raw * 10.0**exponent, 9), unit))
        i = end
    return records


def build_rsp_ud(address: int, header: FixedHeader, records: bytes) -> LongFrame:
    return LongFrame(C_RSP_UD, address, CI_RSP_VARIABLE, header.encode() + records)


def parse_rsp_ud(frame: LongFrame) -> tuple[FixedHeader, list[DataRecord]]:
    if frame.ci != CI_RSP_VARIABLE:
        raise MBusError(f"CI 0x{frame.ci:02X} ist keine variable Datenstruktur")
    header = FixedHeader.decode(frame.data)
    return header, decode_records(frame.data[FIXED_HEADER_LEN:])
