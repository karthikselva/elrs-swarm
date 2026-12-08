"""CRSF (Crossfire) protocol: frame building, parsing and telemetry decoding.

Frame layout on the wire::

    [sync/address] [length] [type] [payload ...] [crc8]

``length`` counts type + payload + crc. The CRC is CRC-8/DVB-S2 (poly 0xD5)
over type + payload.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Iterator, Sequence

# Addresses
ADDR_BROADCAST = 0x00
ADDR_FLIGHT_CONTROLLER = 0xC8
ADDR_RADIO = 0xEA  # what the TX module addresses telemetry to
ADDR_RECEIVER = 0xEC
ADDR_TX_MODULE = 0xEE  # what a handset addresses RC frames to

# Frame types
TYPE_GPS = 0x02
TYPE_BATTERY = 0x08
TYPE_LINK_STATISTICS = 0x14
TYPE_RC_CHANNELS_PACKED = 0x16
TYPE_ATTITUDE = 0x1E
TYPE_FLIGHT_MODE = 0x21
TYPE_RADIO_ID = 0x3A

# Channel values (CRSF ticks). 1000/1500/2000 us map to 172/992/1811.
CH_MIN = 172
CH_MID = 992
CH_MAX = 1811
NUM_CHANNELS = 16
MAX_FRAME_LEN = 64  # whole frame incl. address and length bytes


def _make_crc_table() -> list[int]:
    table = []
    for i in range(256):
        crc = i
        for _ in range(8):
            crc = ((crc << 1) ^ 0xD5) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
        table.append(crc)
    return table


_CRC_TABLE = _make_crc_table()


def crc8(data: bytes) -> int:
    """CRC-8/DVB-S2, as used by CRSF."""
    crc = 0
    for b in data:
        crc = _CRC_TABLE[crc ^ b]
    return crc


def us_to_crsf(us: float) -> int:
    """Convert a pulse width in microseconds (1000-2000) to CRSF ticks."""
    val = round((us - 1500) * 1.6 + CH_MID)
    return max(0, min(2047, val))


def crsf_to_us(val: int) -> float:
    return (val - CH_MID) / 1.6 + 1500


# First byte of frames we send. On the module bay a handset uses the module's
# address (0xEE). On an ELRS module's own USB port the firmware uses its generic
# CRSF parser, which only starts a frame on 0xC8 (CRSF sync), 0xEA or 0xEC, so
# frames starting 0xEE are silently dropped there.
SYNC_BAY = ADDR_TX_MODULE  # 0xEE
SYNC_USB = ADDR_FLIGHT_CONTROLLER  # 0xC8, the CRSF sync byte


def with_sync(frame: bytes, sync: int) -> bytes:
    """Same frame with a different first byte (the CRC doesn't cover it)."""
    return bytes([sync]) + frame[1:]


def build_frame(frame_type: int, payload: bytes, address: int = ADDR_TX_MODULE) -> bytes:
    body = bytes([frame_type]) + payload
    frame = bytes([address, len(body) + 1]) + body + bytes([crc8(body)])
    if len(frame) > MAX_FRAME_LEN:
        raise ValueError(f"frame too long: {len(frame)} bytes")
    return frame


# --- Extended frames (device ping, parameters, commands) -------------------
#
# Frame types 0x28 and up carry a destination and origin address before the
# payload:  [sync] [len] [type] [dest] [orig] [payload ...] [crc8]

TYPE_DEVICE_PING = 0x28
TYPE_DEVICE_INFO = 0x29
TYPE_PARAMETER_SETTINGS_ENTRY = 0x2B
TYPE_PARAMETER_READ = 0x2C
TYPE_PARAMETER_WRITE = 0x2D
TYPE_ELRS_STATUS = 0x2E  # ELRS-specific reply to a write of parameter 0
TYPE_COMMAND = 0x32

COMMAND_SUBCMD_RX = 0x10
COMMAND_SUBCMD_RX_BIND = 0x01


def crc8_ba(data: bytes) -> int:
    """CRC-8 with poly 0xBA, used for the inner CRC of CRSF command frames."""
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0xBA) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def build_ext_frame(frame_type: int, dest: int, orig: int, payload: bytes = b"",
                    address: int = ADDR_TX_MODULE) -> bytes:
    return build_frame(frame_type, bytes([dest, orig]) + payload, address)


def device_ping_frame(orig: int = ADDR_RADIO) -> bytes:
    return build_ext_frame(TYPE_DEVICE_PING, ADDR_BROADCAST, orig)


def bind_command_frame(dest: int = ADDR_TX_MODULE, orig: int = ADDR_RADIO) -> bytes:
    """CRSF 'enter bind mode' command, as EdgeTX sends it to an ELRS TX module."""
    body = bytes([TYPE_COMMAND, dest, orig, COMMAND_SUBCMD_RX, COMMAND_SUBCMD_RX_BIND])
    return build_frame(TYPE_COMMAND, body[1:] + bytes([crc8_ba(body)]))


def pack_channels(channels: Sequence[int]) -> bytes:
    """Pack 16 channels of 11 bits each, LSB first, into 22 bytes."""
    if len(channels) != NUM_CHANNELS:
        raise ValueError(f"need {NUM_CHANNELS} channels, got {len(channels)}")
    bits = 0
    for i, ch in enumerate(channels):
        if not 0 <= ch <= 2047:
            raise ValueError(f"channel {i + 1} out of range: {ch}")
        bits |= ch << (11 * i)
    return bits.to_bytes(22, "little")


def unpack_channels(payload: bytes) -> list[int]:
    bits = int.from_bytes(payload[:22], "little")
    return [(bits >> (11 * i)) & 0x7FF for i in range(NUM_CHANNELS)]


def rc_channels_frame(channels: Sequence[int], address: int = ADDR_TX_MODULE) -> bytes:
    return build_frame(TYPE_RC_CHANNELS_PACKED, pack_channels(channels), address)


@dataclass
class Frame:
    address: int
    type: int
    payload: bytes


class FrameParser:
    """Incremental parser: feed it raw bytes, iterate over valid frames."""

    VALID_ADDRESSES = {ADDR_FLIGHT_CONTROLLER, ADDR_RADIO, ADDR_RECEIVER, ADDR_TX_MODULE}

    def __init__(self) -> None:
        self._buf = bytearray()
        self.crc_errors = 0

    def feed(self, data: bytes) -> Iterator[Frame]:
        self._buf.extend(data)
        buf = self._buf
        while len(buf) >= 2:
            if buf[0] not in self.VALID_ADDRESSES:
                del buf[0]
                continue
            length = buf[1]
            if length < 2 or length > MAX_FRAME_LEN - 2:
                del buf[0]
                continue
            total = length + 2
            if len(buf) < total:
                break
            body = bytes(buf[2 : total - 1])
            if crc8(body) != buf[total - 1]:
                self.crc_errors += 1
                del buf[0]
                continue
            frame = Frame(buf[0], body[0], body[1:])
            del buf[:total]
            yield frame


# --- Telemetry decoding ---------------------------------------------------


@dataclass
class LinkStatistics:
    uplink_rssi_1: int  # dBm (negative)
    uplink_rssi_2: int
    uplink_link_quality: int  # %
    uplink_snr: int  # dB
    active_antenna: int
    rf_mode: int
    uplink_tx_power: int  # enum index
    downlink_rssi: int
    downlink_link_quality: int
    downlink_snr: int


@dataclass
class Battery:
    voltage: float  # V
    current: float  # A
    capacity: int  # mAh used
    remaining: int  # %


@dataclass
class Attitude:
    pitch: float  # rad
    roll: float
    yaw: float


@dataclass
class Gps:
    latitude: float  # deg
    longitude: float
    groundspeed: float  # km/h
    heading: float  # deg
    altitude: int  # m
    satellites: int


@dataclass
class FlightMode:
    mode: str


def _rssi(raw: int) -> int:
    """RSSI byte to dBm. The CRSF spec sends dBm * -1 (53 = -53 dBm); ELRS sends the
    negative dBm as a signed byte (203 = -53 dBm). Values >= 128 are the ELRS form."""
    return raw - 256 if raw >= 128 else -raw


def decode(frame: Frame):
    """Decode a telemetry frame into a dataclass, or return None if unknown."""
    p = frame.payload
    t = frame.type
    if t == TYPE_LINK_STATISTICS and len(p) >= 10:
        v = struct.unpack("<BBBbBBBBBb", p[:10])
        return LinkStatistics(_rssi(v[0]), _rssi(v[1]), v[2], v[3], v[4], v[5], v[6],
                              _rssi(v[7]), v[8], v[9])
    if t == TYPE_BATTERY and len(p) >= 8:
        volt, cur = struct.unpack(">hh", p[:4])
        cap = int.from_bytes(p[4:7], "big")
        return Battery(volt / 10, cur / 10, cap, p[7])
    if t == TYPE_ATTITUDE and len(p) >= 6:
        pitch, roll, yaw = struct.unpack(">hhh", p[:6])
        return Attitude(pitch / 10000, roll / 10000, yaw / 10000)
    if t == TYPE_GPS and len(p) >= 15:
        lat, lon, spd, hdg, alt, sats = struct.unpack(">iiHHHB", p[:15])
        return Gps(lat / 1e7, lon / 1e7, spd / 10, hdg / 100, alt - 1000, sats)
    if t == TYPE_FLIGHT_MODE:
        return FlightMode(p.split(b"\x00", 1)[0].decode("ascii", "replace"))
    return None
