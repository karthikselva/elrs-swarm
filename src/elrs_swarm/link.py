"""Serial link from the PC to one ELRS TX module.

Wiring (see docs/hardware.md): a USB-UART adapter (or microcontroller bridge)
talks CRSF to the module's JR-bay / external-module pin 5, which is a single
half-duplex wire. The PC hears its own frames echoed back; those are dropped.

Some ESP32 modules also accept CRSF on their own USB port (e.g. Vantac Lite at
460800 baud), but may not answer there; see docs/modules.md.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Callable, Sequence

import serial

from . import crsf, msp

log = logging.getLogger(__name__)

DEFAULT_BAUD = 400_000
DEFAULT_RATE_HZ = 250


class TxLink:
    """Streams RC channel frames at a fixed rate and collects telemetry.

    One TxLink = one TX module = one serial port. A swarm will hold several.
    """

    def __init__(
        self,
        port: str,
        baud: int = DEFAULT_BAUD,
        rate_hz: float = DEFAULT_RATE_HZ,
        on_telemetry: Callable[[object], None] | None = None,
        sync: int = crsf.SYNC_BAY,
    ) -> None:
        self.port = port
        self.baud = baud
        self.period = 1.0 / rate_hz
        self.on_telemetry = on_telemetry
        self.sync = sync  # first byte of every frame we send (see crsf.SYNC_*)
        self._channels = [crsf.CH_MID] * crsf.NUM_CHANNELS
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._serial: serial.Serial | None = None
        self._threads: list[threading.Thread] = []
        self._parser = crsf.FrameParser()
        # Telemetry copied to the backpack port as MSP (see msp.py): on modules
        # whose USB is the backpack port, that's how telemetry reaches us.
        self._msp = msp.MspParser()
        self._tlm_parser = crsf.FrameParser()
        self.msp_telemetry = False  # True once telemetry has arrived wrapped in MSP
        self.frames_sent = 0
        self.frames_received = 0
        self.last_telemetry_time = 0.0
        self.telemetry: dict[type, object] = {}
        self._outbox: queue.Queue[bytes] = queue.Queue()
        self._listeners: list[Callable[[crsf.Frame], None]] = []

    # -- lifecycle ---------------------------------------------------------

    def open(self) -> "TxLink":
        # Keep DTR/RTS low: on ESP32 modules with a USB-serial chip they drive
        # EN/IO0, and pyserial's default (asserted) resets the module.
        ser = serial.Serial()
        ser.port, ser.baudrate = self.port, self.baud
        ser.timeout, ser.write_timeout = 0.01, 0.1
        ser.dtr = ser.rts = False
        ser.open()
        self._serial = ser
        self._stop.clear()
        self._threads = [
            threading.Thread(target=self._tx_loop, name=f"crsf-tx-{self.port}", daemon=True),
            threading.Thread(target=self._rx_loop, name=f"crsf-rx-{self.port}", daemon=True),
        ]
        for t in self._threads:
            t.start()
        log.info("opened %s at %d baud, %.0f Hz", self.port, self.baud, 1 / self.period)
        return self

    def close(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=1)
        if self._serial:
            self._serial.close()
            self._serial = None

    def __enter__(self) -> "TxLink":
        return self.open()

    def __exit__(self, *exc) -> None:
        self.close()

    # -- channels ----------------------------------------------------------

    def set_channels(self, channels: Sequence[int]) -> None:
        if len(channels) != crsf.NUM_CHANNELS:
            raise ValueError(f"need {crsf.NUM_CHANNELS} channels")
        with self._lock:
            self._channels = [max(crsf.CH_MIN, min(crsf.CH_MAX, int(c))) for c in channels]

    def get_channels(self) -> list[int]:
        with self._lock:
            return list(self._channels)

    # -- other frames ------------------------------------------------------

    def send(self, frame: bytes) -> None:
        """Queue a frame to go out between RC frames (one per RC period)."""
        self._outbox.put(crsf.with_sync(frame, self.sync))

    def add_listener(self, fn: Callable[[crsf.Frame], None]) -> None:
        """Call fn(frame) for every frame received from the module."""
        self._listeners.append(fn)

    def remove_listener(self, fn: Callable[[crsf.Frame], None]) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    @property
    def telemetry_age(self) -> float:
        """Seconds since the last telemetry frame (inf if none yet)."""
        if not self.last_telemetry_time:
            return float("inf")
        return time.monotonic() - self.last_telemetry_time

    # -- threads -----------------------------------------------------------

    def _tx_loop(self) -> None:
        next_t = time.perf_counter()
        while not self._stop.is_set():
            frame = crsf.rc_channels_frame(self.get_channels(), self.sync)
            try:
                self._serial.write(frame)
                self.frames_sent += 1
                try:
                    self._serial.write(self._outbox.get_nowait())
                except queue.Empty:
                    pass
            except serial.SerialException as e:
                log.error("write failed: %s", e)
                self._stop.set()
                break
            next_t += self.period
            delay = next_t - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.perf_counter()  # fell behind; don't burst

    def _rx_loop(self) -> None:
        while not self._stop.is_set():
            try:
                data = self._serial.read(256)
            except serial.SerialException as e:
                log.error("read failed: %s", e)
                self._stop.set()
                break
            if not data:
                continue
            frames = [f for f in self._parser.feed(data) if f.address != crsf.ADDR_TX_MODULE]
            wrapped = []
            for function, payload in self._msp.feed(data):
                if function == msp.MSP_ELRS_BACKPACK_CRSF_TLM:
                    wrapped.extend(self._tlm_parser.feed(payload))
            if wrapped:
                self.msp_telemetry = True
            if self.msp_telemetry:
                # The CRSF frame inside each MSP packet also parses as a bare frame;
                # once MSP telemetry is flowing, take frames only from MSP.
                frames = wrapped
            for frame in frames:  # (0xEE frames are our own, echoed on the half-duplex wire)
                self.frames_received += 1
                self.last_telemetry_time = time.monotonic()
                for fn in list(self._listeners):
                    try:
                        fn(frame)
                    except Exception:  # a bad listener must not kill the link
                        log.exception("frame listener failed")
                decoded = crsf.decode(frame)
                if decoded is None:
                    continue
                self.telemetry[type(decoded)] = decoded
                if self.on_telemetry:
                    self.on_telemetry(decoded)
