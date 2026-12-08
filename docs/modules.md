# TX modules

Modules we have used or plan to use with `elrs-swarm`.

## FrSky Vantac Lite 2.4 GHz ELRS TX (a friend's module)

Product page: [Quadkart listing](https://www.quadkart.in/frsky-vantac-2-4ghz-expresslrs-elrs-long-range-lite-tx-module/). Official flashing guide: [expresslrs.org: Vantac 2400 TX](https://www.expresslrs.org/quick-start/transmitters/tx-vantac-2400/).

| | |
|---|---|
| Maker | FrSky (Vantac line) |
| Band | 2.4 GHz ISM |
| Form factor | **Lite bay** (FrSky X-Lite / X9 Lite style), not a full-size JR bay |
| Output power | 10 / 25 / 50 / 100 / **250** / 500 mW, set in the Lua script or on the WiFi page |
| Packet rates | 25 / 50 / 150 / 250 / 500 Hz |
| Input voltage | 5–12 V |
| USB | Type-C (used for flashing) |
| Other | RGB LED, built-in WiFi for updates |
| MCU | ESP32 |
| ELRS target | `Vantac Lite 2.4GHz TX` (vendor `vantac`, `tx_2400/lite`); firmware image `Unified_ESP32_2400_TX`; hardware layout `Vantac Lite.json` |
| Upload methods | `uart` (USB-C) or `wifi` |
| Firmware on arrival | Unknown and probably old: the module has been in storage. Record the version here after flashing. |
| Firmware now | **ExpressLRS 4.1.0**, FCC, flashed 2026-12-08 over USB-C (shows up as a CH340 on COM4), no binding phrase set yet (see [flashing.md](flashing.md)) |

Notes:

- 250 mW is enough for this project. Use 25–100 mW for bench tests.
- The listing gives the module's specs but not the pin order for its Lite-bay connector. Before wiring it to the USB-UART adapter, find GND, VBAT and the CRSF signal pin with a multimeter: GND has continuity with the USB-C shell. The wiring in [hardware.md](hardware.md) (1 kΩ resistor on adapter TX, half-duplex CRSF) still applies. Only the connector is different.
- The receiver on the drone must also run ELRS **4.x**. A 4.x TX does not link with a 3.x receiver.
