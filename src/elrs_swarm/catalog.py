"""Known parameter tables, for modules that accept settings but can't report them.

ELRS numbers its parameters in the order the firmware registers them, and
which ones it registers depends on the hardware layout. A module that never
answers (the Vantac Lite over its own USB port) can still be configured by
writing to these IDs blind: the value is applied, we just can't read it back.

Each table was derived by hand from ExpressLRS 4.1.0:

* TX: lib/tx-crsf/TXModuleParameters.cpp, registerParameters()
* RX: lib/rx-crsf/RXParameters.cpp, RXEndpoint::registerParameters()

with the target's hardware layout deciding the optional entries. Re-derive
them for another firmware version or target: an ID off by one writes the
wrong setting.
"""

from __future__ import annotations

from . import crsf
from .params import COMMAND, FOLDER, INFO, SELECT, UINT8, Parameter

# SX128x packet rate list. The index written is the position in this list
# (the TX maps it to rate enum RATE_MAX - 1 - index).
SX128X_RATES = ["50Hz (-115dBm)", "100Hz Full (-112dBm)", "150Hz (-112dBm)", "250Hz (-108dBm)",
                "333Hz Full (-105dBm)", "500Hz (-105dBm)", "D250 (-104dBm)", "D500 (-104dBm)",
                "F500 (-104dBm)", "F1000 (-104dBm)"]
TLM_RATIOS = ["Std", "Off", "1:128", "1:64", "1:32", "1:16", "1:8", "1:4", "1:2", "Race"]
AUX_UPDOWN = [f"AUX{n}{a}" for n in range(1, 11) for a in ("↑", "↓")]


def _p(id, name, type, parent=0, options=None, min=None, max=None, unit="", note=""):
    p = Parameter(id=id, parent=parent, type=type, hidden=False, name=name,
                  options=list(options or []), min=min, max=max, unit=unit)
    p.info = note  # shown as a hint in the UI
    return p


# Vantac Lite 2.4GHz TX (vantac.tx_2400.lite), ExpressLRS 4.1.0.
# Layout: SX1280, single radio (no antenna mode), no fan, no backpack
# (no use_backpack), not an airport; ESP32 so BLE Joystick is registered.
VANTAC_LITE_TX_410 = [
    _p(1, "Packet Rate", SELECT, options=SX128X_RATES,
       note="Higher rates = lower latency, shorter range. 'Full' and F/D rates change the switch modes."),
    _p(2, "Telem Ratio", SELECT, options=TLM_RATIOS, note="How often the receiver sends telemetry back."),
    _p(3, "Switch Mode", SELECT,
       options=["Wide (std rates) / 8ch (Full rates)", "Hybrid (std) / 16ch Rate/2 (Full)",
                "- (std) / 12ch Mixed (Full)"],
       note="Only applied while the receiver is NOT connected."),
    _p(4, "Link Mode", SELECT, options=["Normal", "MAVLink"],
       note="Only applied while the receiver is NOT connected."),
    _p(5, "Model Match", SELECT, options=["Off", "On"]),
    _p(6, "TX Power", FOLDER),
    _p(7, "Max Power", SELECT, parent=6, options=["10", "25", "50", "100", "250", "500"], unit="mW",
       note="Module range 10-500 mW."),
    _p(8, "Dynamic", SELECT, parent=6, options=["Off", "Dyn", "AUX9", "AUX10", "AUX11", "AUX12"],
       note="Dynamic power: lower power when the link is strong."),
    _p(9, "VTX Administrator", FOLDER),
    _p(10, "Band/Enable", SELECT, parent=9, options=["Disabled", "A", "B", "E", "F", "R", "L"]),
    _p(11, "Channel", UINT8, parent=9, min=1, max=8),
    _p(12, "Pwr Lvl", SELECT, parent=9, options=["-", "1", "2", "3", "4", "5", "6", "7", "8"]),
    _p(13, "Pitmode", SELECT, parent=9, options=["Off", "On"] + AUX_UPDOWN),
    _p(14, "Send VTx", COMMAND, parent=9, note="Sends the VTX settings to the drone."),
    _p(15, "WiFi Connectivity", FOLDER),
    _p(16, "Enable WiFi", COMMAND, parent=15,
       note="TX module starts its WiFi hotspot 'ExpressLRS TX' (http://10.0.0.1)."),
    _p(17, "Enable Rx WiFi", COMMAND, parent=15,
       note="Tells the linked receiver to start its hotspot 'ExpressLRS RX'. Receiver must be linked and disarmed."),
    _p(18, "BLE Joystick", COMMAND,
       note="TX becomes a Bluetooth gamepad (for simulators). Power-cycle to leave."),
    _p(19, "Bind", COMMAND, note="Same as the Bind button."),
    _p(20, "Version", INFO),
]

# BetaFPV 2.4GHz Lite RX (betafpv.rx_2400.lite), ExpressLRS 4.1.0.
# Layout 'Generic 2400': ESP8285, no antenna switch/group, power_min ==
# power_max (so no Tlm Power), no PWM/servo outputs.
BETAFPV_LITE_RX_410 = [
    _p(1, "Protocol", SELECT,
       options=["CRSF", "Inverted CRSF", "SBUS", "Inverted SBUS", "SUMD", "DJI RS Pro",
                "HoTT Telemetry", "MAVLink", "DisplayPort", "GPS"],
       note="Output to the flight controller. Betaflight with serial RX expects CRSF."),
    _p(2, "SBUS failsafe", SELECT, options=["No Pulses", "Last Pos"]),
    _p(3, "Target SysID", UINT8, min=1, max=255, note="MAVLink only."),
    _p(4, "Source SysID", UINT8, min=1, max=255, note="MAVLink only."),
    _p(5, "Team Race", FOLDER),
    _p(6, "Channel", SELECT, parent=5,
       options=["AUX2", "AUX3", "AUX4", "AUX5", "AUX6", "AUX7", "AUX8", "AUX9", "AUX10", "AUX11", "AUX12"]),
    _p(7, "Position", SELECT, parent=5, options=["Disabled", "1/Low", "2", "3", "Mid", "4", "5", "6/High"]),
    _p(8, "Bind Storage", SELECT, options=["Persistent", "Volatile", "Returnable", "Administered"]),
    _p(9, "Enter Bind Mode", COMMAND, note="Receiver drops the link and waits to bind."),
    _p(10, "Model Id", INFO),
    _p(11, "Version", INFO),
]

# Which table to use when a module doesn't answer, by device address.
CATALOGS = {
    crsf.ADDR_TX_MODULE: ("Vantac Lite 2.4GHz TX (ELRS 4.1.0)", VANTAC_LITE_TX_410),
    crsf.ADDR_RECEIVER: ("BetaFPV Lite 2.4GHz RX (ELRS 4.1.0)", BETAFPV_LITE_RX_410),
}

# Commands that ask for confirmation while the link is up: send CLICK, then
# CONFIRMED. (A blind client can't see the "confirm?" step.)
CONFIRM_WHEN_CONNECTED = {(crsf.ADDR_TX_MODULE, 16), (crsf.ADDR_TX_MODULE, 18)}
# Commands that only run when polled with QUERY after CLICK.
RUN_ON_QUERY = {(crsf.ADDR_RECEIVER, 9)}
