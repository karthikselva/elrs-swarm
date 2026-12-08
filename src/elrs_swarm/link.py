"""Serial link from the PC to one ELRS TX module.

Wiring (see docs/hardware.md): a USB-UART adapter (or microcontroller bridge)
talks CRSF to the module's JR-bay / external-module pin 5, which is a single
half-duplex wire. The PC hears its own frames echoed back; those are dropped.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Sequence

import serial

from . import crsf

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
    ) -> None:
        self.port = port
        self.baud = baud
        self.period = 1.0 / rate_hz
        self.on_telemetry = on_telemetry
        self._channels = [crsf.CH_MID] * crsf.NUM_CHANNELS
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._serial: serial.Serial | None = None
        self._threads: list[threading.Thread] = []
        self._parser = crsf.FrameParser()
        self.frames_sent = 0
        self.frames_received = 0
        self.last_telemetry_time = 0.0
        self.telemetry: dict[type, object] = {}

    # -- lifecycle ---------------------------------------------------------

    def open(self) -> "TxLink":
        self._serial = serial.Serial(self.port, self.baud, timeout=0.01, write_timeout=0.1)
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
            frame = crsf.rc_channels_frame(self.get_channels())
            try:
                self._serial.write(frame)
                self.frames_sent += 1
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
            for frame in self._parser.feed(data):
                if frame.address == crsf.ADDR_TX_MODULE:
                    continue  # our own frame echoed on the half-duplex wire
                self.frames_received += 1
                self.last_telemetry_time = time.monotonic()
                decoded = crsf.decode(frame)
                if decoded is None:
                    continue
                self.telemetry[type(decoded)] = decoded
                if self.on_telemetry:
                    self.on_telemetry(decoded)
