"""MSP v2 framing, as an ELRS TX module writes it to its backpack port.

With backpack telemetry turned on, an ELRS TX copies every CRSF telemetry
frame it receives (and its own link statistics) to the backpack port as MSP v2
packets of function MSP_ELRS_BACKPACK_CRSF_TLM, with the whole CRSF frame as
the payload. On modules whose USB port is the backpack port (Vantac Lite),
this is the only way telemetry reaches the PC over USB.

Packet: '$' 'X' '<'|'>' flags(u8) function(u16 LE) size(u16 LE) payload crc8
where crc8 is CRC-8/DVB-S2 over flags..payload (ELRS src/lib/MSP/msp.cpp).
"""

from __future__ import annotations

import struct
from typing import Iterator

from .crsf import crc8

MSP_ELRS_BACKPACK_CRSF_TLM = 0x11
_HEADER = 8  # '$X<' + flags + function(2) + size(2)


def build_packet(function: int, payload: bytes, flags: int = 0, direction: bytes = b"<") -> bytes:
    body = struct.pack("<BHH", flags, function, len(payload)) + payload
    return b"$X" + direction + body + bytes([crc8(body)])


class MspParser:
    """Incremental MSP v2 parser: feed raw bytes, get (function, payload) pairs."""

    MAX_PAYLOAD = 512

    def __init__(self) -> None:
        self._buf = bytearray()
        self.crc_errors = 0

    def feed(self, data: bytes) -> Iterator[tuple[int, bytes]]:
        buf = self._buf
        buf.extend(data)
        while True:
            start = buf.find(b"$X")
            if start < 0:
                del buf[:max(0, len(buf) - 1)]  # keep a trailing '$'
                return
            if start:
                del buf[:start]
            if len(buf) < _HEADER:
                return
            if buf[2] not in (ord("<"), ord(">")):
                del buf[:2]
                continue
            _, function, size = struct.unpack_from("<BHH", buf, 3)
            if size > self.MAX_PAYLOAD:
                del buf[:2]
                continue
            total = _HEADER + size + 1
            if len(buf) < total:
                return
            body = bytes(buf[3:_HEADER + size])
            if crc8(body) != buf[total - 1]:
                self.crc_errors += 1
                del buf[:2]
                continue
            payload = body[5:]
            del buf[:total]
            yield function, payload
