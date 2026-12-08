"""CRSF parameter protocol: read and change settings on ELRS devices.

This is what the ExpressLRS Lua script on a handset does (src/lua/elrs.lua in
the ExpressLRS repo), done from the PC:

* DEVICE_PING (0x28) -> each device answers DEVICE_INFO (0x29): name, version,
  number of parameters.
* PARAMETER_READ (0x2C) for id 1..N -> PARAMETER_SETTINGS_ENTRY (0x2B), sent
  in chunks, describing one parameter (folder, selection, number, command...).
* PARAMETER_WRITE (0x2D) changes a value or runs a command.
* A write to parameter 0 makes an ELRS TX answer ELRS_STATUS (0x2E): good/bad
  packet counts, flags and a warning message.

The TX module is device 0xEE. When a receiver is linked it shows up as 0xEC
and can be configured the same way (e.g. its "Enable WiFi" command).
"""

from __future__ import annotations

import queue
import struct
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from . import crsf

HANDSET = crsf.ADDR_RADIO  # we act as the handset (0xEA)

# Parameter types (low 7 bits of the type byte; bit 7 = hidden)
UINT8, INT8, UINT16, INT16 = 0, 1, 2, 3
FLOAT = 8
SELECT = 9
STRING = 10
FOLDER = 11
INFO = 12
COMMAND = 13

TYPE_NAMES = {UINT8: "uint8", INT8: "int8", UINT16: "uint16", INT16: "int16", FLOAT: "float",
              SELECT: "select", STRING: "string", FOLDER: "folder", INFO: "info",
              COMMAND: "command"}

# Command steps (written as the value of a COMMAND parameter)
CMD_IDLE, CMD_CLICK, CMD_EXECUTING, CMD_ASK_CONFIRM, CMD_CONFIRMED, CMD_CANCEL, CMD_QUERY = range(7)
CMD_STATUS_NAMES = {0: "idle", 1: "started", 2: "running", 3: "confirm?", 4: "confirmed",
                    5: "cancelled", 6: "query"}

DEVICE_NAMES = {crsf.ADDR_TX_MODULE: "TX module", crsf.ADDR_RECEIVER: "Receiver",
                crsf.ADDR_FLIGHT_CONTROLLER: "Flight controller"}


class ParamError(Exception):
    pass


def _cstr(data: bytes, offset: int) -> tuple[str, int]:
    """Read a NUL-terminated string; return it and the offset after the NUL."""
    end = data.find(b"\x00", offset)
    if end < 0:
        end = len(data)
    text = data[offset:end].decode("latin-1")
    # EdgeTX arrow glyphs used in some option names
    text = text.replace("\xc0", "↑").replace("\xc1", "↓")
    return text, end + 1


def _uint(data: bytes, offset: int, size: int) -> int:
    return int.from_bytes(data[offset:offset + size], "big")


def _signed(v: int, size: int) -> int:
    bit = 1 << (8 * size - 1)
    return v - 2 * bit if v & bit else v


@dataclass
class DeviceInfo:
    address: int
    name: str
    serial: int
    hardware_version: int
    software_version: int
    field_count: int
    parameter_version: int

    @property
    def is_elrs(self) -> bool:
        return self.serial == 0x454C5253  # 'ELRS'

    @property
    def version(self) -> str:
        v = self.software_version
        return f"{(v >> 16) & 0xFF}.{(v >> 8) & 0xFF}.{v & 0xFF}"


def parse_device_info(payload: bytes) -> DeviceInfo:
    """payload = [dest, orig, name\\0, serial u32, hw u32, sw u32, count u8, version u8]."""
    name, off = _cstr(payload, 2)
    if len(payload) < off + 13:
        raise ParamError("short DEVICE_INFO")
    serial, hw, sw = struct.unpack(">III", payload[off:off + 12])
    return DeviceInfo(payload[1], name, serial, hw, sw, payload[off + 12],
                      payload[off + 13] if len(payload) > off + 13 else 0)


@dataclass
class Parameter:
    id: int
    parent: int
    type: int
    hidden: bool
    name: str
    value: Any = None
    min: Any = None
    max: Any = None
    default: Any = None
    unit: str = ""
    options: list[str] = field(default_factory=list)
    precision: int = 0  # FLOAT: decimal places
    step: float = 0
    size: int = 1  # bytes for integer writes
    signed: bool = False
    status: int = 0  # COMMAND
    timeout: int = 0  # COMMAND, in 10 ms units
    info: str = ""  # COMMAND
    maxlen: int = 0  # STRING

    @property
    def type_name(self) -> str:
        return TYPE_NAMES.get(self.type, f"type{self.type}")

    def display_value(self) -> str:
        if self.value is None and self.type != COMMAND:
            return ""
        if self.type == SELECT:
            opt = self.options[self.value] if 0 <= self.value < len(self.options) else "?"
            return opt + self.unit
        if self.type == FLOAT:
            return f"{self.value:.{self.precision}f}{self.unit}"
        if self.type in (UINT8, INT8, UINT16, INT16):
            return f"{self.value}{self.unit}"
        if self.type in (STRING, INFO):
            return str(self.value)
        if self.type == COMMAND:
            return self.info or CMD_STATUS_NAMES.get(self.status, "")
        return ""

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in (
            "id", "parent", "type", "hidden", "name", "value", "min", "max", "unit", "options",
            "precision", "step", "status", "timeout", "info")}
        d["type_name"] = self.type_name
        d["display"] = self.display_value()
        return d


def parse_parameter(field_id: int, data: bytes) -> Parameter:
    """Decode the reassembled body of PARAMETER_SETTINGS_ENTRY chunks.

    data = [parent, type, name\\0, type-specific ...]
    """
    if len(data) < 3:
        raise ParamError(f"parameter {field_id}: too short")
    ptype = data[1] & 0x7F
    p = Parameter(id=field_id, parent=data[0], type=ptype, hidden=bool(data[1] & 0x80), name="")
    p.name, off = _cstr(data, 2)

    if ptype in (UINT8, INT8, UINT16, INT16):
        size = ptype // 2 + 1
        signed = ptype % 2 == 1
        vals = [_uint(data, off + i * size, size) for i in range(4)]
        if signed:
            vals = [_signed(v, size) for v in vals]
        p.value, p.min, p.max, p.default = vals
        p.unit, _ = _cstr(data, off + 4 * size)
        p.size, p.signed = size, signed
    elif ptype == FLOAT:
        vals = [_signed(_uint(data, off + i * 4, 4), 4) for i in range(4)]
        p.precision = min(data[off + 16], 3)
        scale = 10 ** p.precision
        p.value, p.min, p.max, p.default = (v / scale for v in vals)
        p.step = _uint(data, off + 17, 4) / scale
        p.unit, _ = _cstr(data, off + 21)
        p.size, p.signed = 4, True
    elif ptype == SELECT:
        opts, off = _cstr(data, off)
        p.options = opts.split(";")
        p.value = data[off]
        p.min, p.max, p.default = data[off + 1], data[off + 2], data[off + 3]
        p.unit, _ = _cstr(data, off + 4)
    elif ptype in (STRING, INFO):
        p.value, off = _cstr(data, off)
        if off < len(data):
            p.maxlen = data[off]
    elif ptype == COMMAND:
        p.status, p.timeout = data[off], data[off + 1]
        p.info, _ = _cstr(data, off + 2)
    return p


@dataclass
class ElrsStatus:
    bad_packets: int
    good_packets: int
    flags: int
    message: str

    @property
    def connected(self) -> bool:
        return bool(self.flags & 1)


def parse_elrs_status(payload: bytes) -> ElrsStatus:
    """payload = [dest, orig, bad u8, good u16, flags u8, message\\0]."""
    msg, _ = _cstr(payload, 6)
    return ElrsStatus(payload[2], _uint(payload, 3, 2), payload[5], msg)


class ParamClient:
    """Request/response on top of a TxLink. One request at a time."""

    def __init__(self, link, handset: int = HANDSET, timeout: float = 0.5, retries: int = 3):
        self.link = link
        self.handset = handset
        self.timeout = timeout
        self.retries = retries
        self._inbox: queue.Queue[crsf.Frame] = queue.Queue()
        self._lock = threading.Lock()
        link.add_listener(self._on_frame)

    def close(self) -> None:
        self.link.remove_listener(self._on_frame)

    def _on_frame(self, frame: crsf.Frame) -> None:
        if frame.type in (crsf.TYPE_DEVICE_INFO, crsf.TYPE_PARAMETER_SETTINGS_ENTRY,
                          crsf.TYPE_ELRS_STATUS):
            self._inbox.put(frame)

    def _drain(self) -> None:
        while not self._inbox.empty():
            self._inbox.get_nowait()

    def _wait(self, match, timeout: float):
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return None
            try:
                frame = self._inbox.get(timeout=left)
            except queue.Empty:
                return None
            if match(frame):
                return frame

    # -- requests ----------------------------------------------------------

    def ping(self, wait: float = 1.0) -> list[DeviceInfo]:
        """Broadcast a device ping and collect every DEVICE_INFO for `wait` seconds."""
        with self._lock:
            self._drain()
            self.link.send(crsf.device_ping_frame(self.handset))
            found: dict[int, DeviceInfo] = {}
            end = time.monotonic() + wait
            while (left := end - time.monotonic()) > 0:
                f = self._wait(lambda f: f.type == crsf.TYPE_DEVICE_INFO, left)
                if f is None:
                    break
                try:
                    info = parse_device_info(f.payload)
                except ParamError:
                    continue
                found[info.address] = info
            return sorted(found.values(), key=lambda d: d.address != crsf.ADDR_TX_MODULE)

    def read(self, device: int, field_id: int) -> Parameter:
        """Read one parameter, reassembling its chunks."""
        with self._lock:
            data = bytearray()
            chunk = 0
            expect = None
            tries = 0
            while True:
                self._drain()
                self.link.send(crsf.build_ext_frame(
                    crsf.TYPE_PARAMETER_READ, device, self.handset, bytes([field_id, chunk])))
                f = self._wait(lambda f: f.type == crsf.TYPE_PARAMETER_SETTINGS_ENTRY
                               and len(f.payload) >= 4 and f.payload[1] == device
                               and f.payload[2] == field_id, self.timeout)
                if f is None:
                    tries += 1
                    if tries > self.retries:
                        raise ParamError(f"no answer for parameter {field_id} chunk {chunk}")
                    continue
                remaining = f.payload[3]
                if expect is not None and remaining != expect:
                    data, chunk, expect = bytearray(), 0, None  # out of step: start over
                    continue
                data += f.payload[4:]
                if remaining == 0:
                    return parse_parameter(field_id, bytes(data))
                chunk += 1
                expect = remaining - 1

    def read_all(self, device: int, count: int) -> list[Parameter]:
        params = []
        for fid in range(1, count + 1):
            params.append(self.read(device, fid))
        return params

    def write(self, device: int, param: Parameter, value) -> None:
        """Write a new value. For SELECT, value is the option index."""
        if param.type == FLOAT:
            raw = round(float(value) * 10 ** param.precision)
        else:
            raw = int(value)
        size = param.size if param.type != SELECT else 1
        if raw < 0:
            raw += 1 << (8 * size)
        payload = bytes([param.id]) + raw.to_bytes(size, "big")
        with self._lock:
            self.link.send(crsf.build_ext_frame(crsf.TYPE_PARAMETER_WRITE, device,
                                                self.handset, payload))

    def command(self, device: int, param_id: int, step: int = CMD_CLICK) -> None:
        """Run (CMD_CLICK), confirm (CMD_CONFIRMED), cancel or query a COMMAND."""
        with self._lock:
            self.link.send(crsf.build_ext_frame(crsf.TYPE_PARAMETER_WRITE, device,
                                                self.handset, bytes([param_id, step])))

    def elrs_status(self, device: int = crsf.ADDR_TX_MODULE) -> ElrsStatus | None:
        with self._lock:
            self._drain()
            self.link.send(crsf.build_ext_frame(crsf.TYPE_PARAMETER_WRITE, device,
                                                self.handset, bytes([0, 0])))
            f = self._wait(lambda f: f.type == crsf.TYPE_ELRS_STATUS
                           and len(f.payload) >= 6, self.timeout)
            return parse_elrs_status(f.payload) if f else None

    def bind(self) -> None:
        """Put the TX module in bind mode with the CRSF bind command.

        Works even where the module can't answer (e.g. Vantac Lite over USB).
        The TX LED doesn't change (4.1.0 only shows a bind pattern on
        receivers); a receiver in bind mode goes solid when it binds.
        """
        self.link.send(crsf.bind_command_frame(crsf.ADDR_TX_MODULE, self.handset))
