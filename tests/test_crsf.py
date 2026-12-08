import struct

import pytest

from elrs_swarm import crsf
from elrs_swarm.drone import Drone


def test_crc8_check_value():
    # CRC-8/DVB-S2 standard check value
    assert crsf.crc8(b"123456789") == 0xBC


def test_channel_pack_roundtrip():
    chans = [crsf.CH_MIN + i * 100 for i in range(16)]
    packed = crsf.pack_channels(chans)
    assert len(packed) == 22
    assert crsf.unpack_channels(packed) == chans


def test_all_mid_packing():
    packed = crsf.pack_channels([crsf.CH_MID] * 16)
    assert crsf.unpack_channels(packed) == [crsf.CH_MID] * 16


def test_rc_frame_layout():
    frame = crsf.rc_channels_frame([crsf.CH_MID] * 16)
    assert len(frame) == 26
    assert frame[0] == crsf.ADDR_TX_MODULE
    assert frame[1] == 24  # type + 22 payload + crc
    assert frame[2] == crsf.TYPE_RC_CHANNELS_PACKED
    assert frame[-1] == crsf.crc8(frame[2:-1])


def test_pack_rejects_bad_input():
    with pytest.raises(ValueError):
        crsf.pack_channels([992] * 15)
    with pytest.raises(ValueError):
        crsf.pack_channels([992] * 15 + [4096])


def test_us_conversion():
    assert crsf.us_to_crsf(1500) == crsf.CH_MID
    assert crsf.us_to_crsf(1000) == 192
    assert crsf.us_to_crsf(2000) == 1792
    assert round(crsf.crsf_to_us(crsf.CH_MID)) == 1500


def test_parser_handles_noise_split_and_bad_crc():
    good = crsf.build_frame(crsf.TYPE_FLIGHT_MODE, b"ACRO\x00", crsf.ADDR_RADIO)
    bad = bytearray(good)
    bad[-1] ^= 0xFF
    stream = b"\x01\x02\xff" + bytes(bad) + good
    parser = crsf.FrameParser()
    frames = list(parser.feed(stream[:7])) + list(parser.feed(stream[7:]))
    assert len(frames) == 1
    assert crsf.decode(frames[0]) == crsf.FlightMode("ACRO")
    assert parser.crc_errors == 1


def test_decode_link_stats():
    payload = struct.pack("<BBBbBBBBBb", 60, 62, 100, 9, 0, 7, 2, 55, 98, 7)
    f = crsf.Frame(crsf.ADDR_RADIO, crsf.TYPE_LINK_STATISTICS, payload)
    ls = crsf.decode(f)
    assert ls.uplink_rssi_1 == -60
    assert ls.uplink_link_quality == 100
    assert ls.downlink_rssi == -55


def test_decode_battery():
    payload = struct.pack(">hh", 168, 52) + (1234).to_bytes(3, "big") + bytes([80])
    bat = crsf.decode(crsf.Frame(crsf.ADDR_RADIO, crsf.TYPE_BATTERY, payload))
    assert bat == crsf.Battery(16.8, 5.2, 1234, 80)


class FakeLink:
    def __init__(self):
        self.channels = None

    def set_channels(self, ch):
        self.channels = list(ch)


def test_drone_channels_and_arm_safety():
    link = FakeLink()
    d = Drone(link)
    assert link.channels[:5] == [crsf.CH_MID, crsf.CH_MID, crsf.CH_MIN, crsf.CH_MID, crsf.CH_MIN]
    d.set_sticks(throttle=0.5)
    with pytest.raises(RuntimeError):
        d.arm()
    d.set_sticks(throttle=0, roll=1)
    d.arm()
    assert link.channels[0] == crsf.CH_MAX
    assert link.channels[4] == crsf.CH_MAX
    d.kill()
    assert link.channels[4] == crsf.CH_MIN
    assert link.channels[0] == crsf.CH_MID


def test_linkstats_rssi_both_encodings():
    # ELRS: negative dBm as signed byte (203 = -53); spec: dBm * -1 (53 = -53)
    for raw in (203, 53):
        payload = bytes([raw, 0, 100, 10, 0, 4, 1, raw, 99, 9])
        frame = crsf.Frame(crsf.ADDR_RADIO, crsf.TYPE_LINK_STATISTICS, payload)
        ls = crsf.decode(frame)
        assert ls.uplink_rssi_1 == -53 and ls.downlink_rssi == -53
