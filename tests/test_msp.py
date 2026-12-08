from elrs_swarm import crsf, msp


def _linkstats_frame():
    payload = bytes([60, 0, 100, 10, 0, 4, 2, 70, 100, 8])
    return crsf.build_frame(crsf.TYPE_LINK_STATISTICS, payload, crsf.ADDR_FLIGHT_CONTROLLER)


def test_roundtrip_and_resync():
    inner = _linkstats_frame()
    pkt = msp.build_packet(msp.MSP_ELRS_BACKPACK_CRSF_TLM, inner)
    p = msp.MspParser()
    noisy = b"\x00\xc8garbage$" + pkt[:5]
    assert list(p.feed(noisy)) == []
    out = list(p.feed(pkt[5:] + pkt))
    assert out == [(0x11, inner), (0x11, inner)]


def test_bad_crc_dropped():
    pkt = bytearray(msp.build_packet(0x11, b"abc"))
    pkt[-1] ^= 0xFF
    p = msp.MspParser()
    assert list(p.feed(bytes(pkt))) == [] and p.crc_errors == 1


def test_wrapped_linkstats_decodes():
    pkt = msp.build_packet(msp.MSP_ELRS_BACKPACK_CRSF_TLM, _linkstats_frame())
    (_, inner), = msp.MspParser().feed(pkt)
    (frame,) = crsf.FrameParser().feed(inner)
    ls = crsf.decode(frame)
    assert ls.uplink_rssi_1 == -60 and ls.uplink_link_quality == 100
