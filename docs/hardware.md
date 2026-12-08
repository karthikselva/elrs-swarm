# Hardware: one PC → one TX module → one drone

## Parts

- An ELRS TX module that takes CRSF on its external-module pin: a JR-, Lite- or nano-bay module (e.g. RadioMaster Ranger, BetaFPV Micro/Nano TX, FrSky Vantac Lite), powered on its own. See [modules.md](modules.md) for the modules we have.
- A USB-UART adapter that can run at 400000 baud: CP2102, CH340 or FT232, at 3.3 V logic.
- A drone with an ELRS receiver on a Betaflight or INAV flight controller (serial RX, CRSF).

## Wiring (JR bay)

JR bay pinout, top to bottom: 1 PPM/unused, 2 VBAT, 3 GND, 4 unused, 5 CRSF/S.Port.

| Adapter | Module |
|---|---|
| TX → **1 kΩ resistor** → | pin 5 |
| RX → | pin 5 (direct) |
| GND → | pin 3 |
| — | pin 2: 7–13 V from a 2S/3S LiPo or bench supply. **Not from USB.** |

CRSF on pin 5 is one half-duplex wire. The resistor stops the adapter's TX from overpowering the module's replies. The PC receives its own frames back; `TxLink` drops them because they're addressed to `0xEE`.

Check pin 3 for continuity with the antenna connector shell before powering up. Pin 5 must idle at 3.3 V or less.

## Module and receiver setup

- Flash the TX and RX with the same ELRS major version and binding phrase. See [flashing.md](flashing.md).
- On the TX module (WiFi page or Lua): packet rate 250 Hz to start, power 25–100 mW for bench tests.
- If 400000 baud doesn't link, try `--baud 115200` or `--baud 921600`. ELRS auto-detects the baud on the external-module port.
- Flight controller: Ports tab → Serial RX on the receiver's UART. Receiver → CRSF. Modes → ARM on AUX1, high range.
- Channel order: AETR (Betaflight default `AETR1234`).

## First test

1. Props off. Battery on the drone and the module.
2. `elrs-swarm monitor --port COMx`. RSSI, LQ and battery should start printing once the module links to the receiver.
3. `elrs-swarm bench --port COMx --channel 1`. In Betaflight's Receiver tab, roll should sweep from 1000 to 2000.
