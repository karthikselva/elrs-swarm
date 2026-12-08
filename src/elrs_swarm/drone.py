"""High-level control of one drone over a TxLink.

Channel order follows the Betaflight/INAV default for ELRS: AETR
(roll, pitch, throttle, yaw), with AUX1 (CH5) as the arm switch.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import crsf
from .link import TxLink

ROLL, PITCH, THROTTLE, YAW, ARM = 0, 1, 2, 3, 4


def _axis(value: float) -> int:
    """-1..1 to CRSF ticks."""
    value = max(-1.0, min(1.0, value))
    return round(crsf.CH_MID + value * (crsf.CH_MAX - crsf.CH_MID))


def _throttle(value: float) -> int:
    """0..1 to CRSF ticks."""
    value = max(0.0, min(1.0, value))
    return round(crsf.CH_MIN + value * (crsf.CH_MAX - crsf.CH_MIN))


@dataclass
class Sticks:
    roll: float = 0.0  # -1..1
    pitch: float = 0.0  # -1..1
    throttle: float = 0.0  # 0..1
    yaw: float = 0.0  # -1..1


class Drone:
    def __init__(self, link: TxLink, name: str = "drone1") -> None:
        self.link = link
        self.name = name
        self.armed = False
        self.sticks = Sticks()
        self.aux = [crsf.CH_MIN] * (crsf.NUM_CHANNELS - 5)  # CH6..CH16
        self._push()

    def set_sticks(self, roll=None, pitch=None, throttle=None, yaw=None) -> None:
        s = self.sticks
        if roll is not None:
            s.roll = roll
        if pitch is not None:
            s.pitch = pitch
        if throttle is not None:
            s.throttle = throttle
        if yaw is not None:
            s.yaw = yaw
        self._push()

    def set_aux(self, channel: int, value: int) -> None:
        """Set CH6..CH16 (1-based channel number) to raw CRSF ticks."""
        if not 6 <= channel <= crsf.NUM_CHANNELS:
            raise ValueError("aux channels are 6..16; CH5 is arm")
        self.aux[channel - 6] = value
        self._push()

    def arm(self) -> None:
        if self.sticks.throttle > 0.05:
            raise RuntimeError("refusing to arm with throttle above 5%")
        self.armed = True
        self._push()

    def disarm(self) -> None:
        self.armed = False
        self._push()

    def kill(self) -> None:
        """Disarm and zero all sticks."""
        self.sticks = Sticks()
        self.disarm()

    def channels(self) -> list[int]:
        s = self.sticks
        return [
            _axis(s.roll),
            _axis(s.pitch),
            _throttle(s.throttle),
            _axis(s.yaw),
            crsf.CH_MAX if self.armed else crsf.CH_MIN,
            *self.aux,
        ]

    def _push(self) -> None:
        self.link.set_channels(self.channels())
