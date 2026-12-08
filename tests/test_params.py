"""CRSF parameter protocol: frame builders, parsers and the client, against a fake module."""

import struct
import threading

import pytest

from elrs_swarm import crsf, params


def test_bind_frame_layout():
    # ELRS (TXModuleEndpoint::handleMessage) needs: type 0x32, frame_size >= 6,
    # payload 0x10 0x01. It does not check the inner command CRC.
    f = crsf.bind_command_frame()
    assert f[:7] == bytes([0xEE, 0x07, 0x32, 0xEE, 0xEA, 0x10, 0x01])
    assert f[1] >= 6 and len(f) == f[1] + 2
    assert f[7] == crsf.crc8_ba(f[2:7])
    assert f[-1] == crsf.crc8(f[2:-1])


def test_device_ping_frame():
    f = crsf.device_ping_frame()
    assert f[:5] == bytes([0xEE, 0x04, 0x28, 0x00, 0xEA])
    assert f[-1] == crsf.crc8(f[2:-1])


def _device_info_payload(name=b"Vantac Lite 2G4", fields=30):
    return bytes([0xEA, 0xEE]) + name + b"\x00" + struct.pack(">III", 0x454C5253, 0, 0x00040100) + bytes([fields, 0])


def test_parse_device_info():
    d = params.parse_device_info(_device_info_payload())
    assert d.address == 0xEE and d.name == "Vantac Lite 2G4"
    assert d.is_elrs and d.version == "4.1.0" and d.field_count == 30


def _select_body(parent=0, name=b"Packet Rate", opts=b"50Hz;150Hz;250Hz;500Hz", value=2, unit=b""):
    return bytes([parent, params.SELECT]) + name + b"\x00" + opts + b"\x00" + bytes([value, 0, 3, 0]) + unit + b"\x00"


def test_parse_select():
    p = params.parse_parameter(1, _select_body())
    assert p.type == params.SELECT and p.name == "Packet Rate"
    assert p.options == ["50Hz", "150Hz", "250Hz", "500Hz"] and p.value == 2
    assert p.display_value() == "250Hz"


def test_parse_int_and_signed():
    body = bytes([3, params.INT8]) + b"Offset\x00" + bytes([0xFE, 0xF6, 0x0A, 0x00]) + b"dB\x00"
    p = params.parse_parameter(7, body)
    assert (p.value, p.min, p.max, p.unit) == (-2, -10, 10, "dB")
    assert p.parent == 3 and p.signed


def test_parse_float():
    vals = struct.pack(">iiii", 125, 0, 500, 100)
    body = bytes([0, params.FLOAT]) + b"Gain\x00" + vals + bytes([2]) + struct.pack(">i", 5) + b"x\x00"
    p = params.parse_parameter(4, body)
    assert p.value == 1.25 and p.max == 5.0 and p.step == 0.05 and p.unit == "x"
    assert p.display_value() == "1.25x"


def test_parse_command_folder_info_hidden():
    cmd = params.parse_parameter(9, bytes([0, params.COMMAND]) + b"Bind\x00" + bytes([0, 200]) + b"\x00")
    assert cmd.type == params.COMMAND and cmd.timeout == 200 and cmd.status == 0
    folder = params.parse_parameter(3, bytes([0, params.FOLDER | 0x80]) + b"WiFi Connectivity\x00")
    assert folder.type == params.FOLDER and folder.hidden
    info = params.parse_parameter(12, bytes([0, params.INFO]) + b"Version\x00" + b"4.1.0\x00")
    assert info.value == "4.1.0"


def test_parse_elrs_status():
    st = params.parse_elrs_status(bytes([0xEA, 0xEE, 3, 0x00, 0xC8, 0x01]) + b"Model Mismatch\x00")
    assert st.bad_packets == 3 and st.good_packets == 200 and st.connected
    assert st.message == "Model Mismatch"


class FakeModule:
    """Stands in for a TxLink: answers pings and parameter reads like an ELRS TX."""

    CHUNK = 12  # small, to exercise reassembly

    def __init__(self, bodies):
        self.bodies = bodies  # id -> settings entry body
        self.listeners = []
        self.sent = []
        self.written = {}

    def add_listener(self, fn):
        self.listeners.append(fn)

    def remove_listener(self, fn):
        self.listeners.remove(fn)

    def _reply(self, ftype, payload):
        frame = crsf.Frame(crsf.ADDR_RADIO, ftype, payload)
        threading.Timer(0.01, lambda: [fn(frame) for fn in self.listeners]).start()

    def send(self, frame):
        self.sent.append(frame)
        ftype, dest, orig, rest = frame[2], frame[3], frame[4], frame[5:-1]
        if ftype == crsf.TYPE_DEVICE_PING:
            self._reply(crsf.TYPE_DEVICE_INFO, _device_info_payload(fields=len(self.bodies)))
        elif ftype == crsf.TYPE_PARAMETER_READ:
            fid, chunk = rest[0], rest[1]
            body = self.bodies[fid]
            parts = [body[i:i + self.CHUNK] for i in range(0, len(body), self.CHUNK)]
            remaining = len(parts) - 1 - chunk
            self._reply(crsf.TYPE_PARAMETER_SETTINGS_ENTRY,
                        bytes([orig, dest, fid, remaining]) + parts[chunk])
        elif ftype == crsf.TYPE_PARAMETER_WRITE:
            if rest[0] == 0:
                self._reply(crsf.TYPE_ELRS_STATUS, bytes([orig, dest, 0, 0, 10, 0]) + b"\x00")
            else:
                self.written[rest[0]] = bytes(rest[1:])


@pytest.fixture
def module():
    return FakeModule({
        1: _select_body(name=b"Packet Rate", opts=b"50Hz(-115dBm);150Hz(-112dBm);250Hz(-108dBm)"),
        2: bytes([0, params.FOLDER]) + b"TX Power\x00",
        3: bytes([2, params.UINT8]) + b"Max Power\x00" + bytes([25, 10, 250, 25]) + b"mW\x00",
        4: bytes([0, params.COMMAND]) + b"Bind\x00" + bytes([0, 200]) + b"\x00",
    })


def test_client_ping_read_write(module):
    c = params.ParamClient(module, timeout=0.3)
    devs = c.ping(wait=0.2)
    assert [d.name for d in devs] == ["Vantac Lite 2G4"]

    ps = c.read_all(0xEE, devs[0].field_count)
    assert [p.name for p in ps] == ["Packet Rate", "TX Power", "Max Power", "Bind"]
    assert ps[0].options[2] == "250Hz(-108dBm)"  # reassembled across several chunks
    assert ps[2].parent == 2 and ps[2].value == 25

    c.write(0xEE, ps[0], 1)
    c.write(0xEE, ps[2], 100)
    assert module.written == {1: b"\x01", 3: b"\x64"}

    st = c.elrs_status()
    assert st.good_packets == 10 and not st.connected

    c.bind()
    assert module.sent[-1] == crsf.bind_command_frame()


def test_client_read_times_out():
    silent = FakeModule({})
    silent.send = lambda frame: None
    c = params.ParamClient(silent, timeout=0.05, retries=1)
    with pytest.raises(params.ParamError):
        c.read(0xEE, 1)


def test_with_sync_keeps_crc_valid():
    f = crsf.bind_command_frame()
    usb = crsf.with_sync(f, crsf.SYNC_USB)
    assert usb[0] == 0xC8 and usb[1:] == f[1:]
    parsed = list(crsf.FrameParser().feed(usb))
    assert parsed and parsed[0].type == crsf.TYPE_COMMAND
