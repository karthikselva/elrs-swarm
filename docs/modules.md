# Radio hardware

TX modules and receivers we have used or plan to use with `elrs-swarm`.

# TX modules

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
| Firmware now | **ExpressLRS 4.1.0**, FCC, flashed 2026-12-08 over USB-C (shows up as a CH340 on COM4), no binding phrase set yet. **Auto-WiFi is off** (flashed without `--auto-wifi`). Re-flash over USB with `--auto-wifi 60`. See [flashing.md](flashing.md) |

Notes:

- 250 mW is enough for this project. Use 25–100 mW for bench tests.
- The listing gives the module's specs but not the pin order for its Lite-bay connector. Before wiring it to the USB-UART adapter, find GND, VBAT and the CRSF signal pin with a multimeter: GND has continuity with the USB-C shell. The wiring in [hardware.md](hardware.md) (1 kΩ resistor on adapter TX, half-duplex CRSF) still applies. Only the connector is different.
- **USB-C carries CRSF, one way.** The module reads CRSF from its USB port at **460800 baud** (UART0 is shared between USB and the debug/backpack port), so the PC can send it frames over USB alone, with no adapter. But it never answers there: in 4.1.0, `TXUSBConnector::forwardMessage` only writes replies when USB and the backpack port are separate. So over USB, `elrs-swarm ui` can **bind** (the LED switches to a double blink) but can't read settings. To read and change settings, use the CRSF pin on the Lite-bay connector through a USB-UART adapter, or the module's WiFi page.
- LED (4.1.0): one blink, then a 1 s pause = no handset on the bay pin (normal on USB alone). Double blink = binding. Fast blink = radio failed.
- The receiver on the drone must also run ELRS **4.x**. A 4.x TX does not link with a 3.x receiver.

# Receivers

## BetaFPV ELRS Lite RX 2.4 GHz (in the friend's drone)

Product page: [betafpv.com: ELRS Lite Receiver](https://betafpv.com/products/elrs-lite-receiver).

| | |
|---|---|
| Maker | BetaFPV |
| Band | 2.4 GHz |
| MCU | ESP8285 (no USB port on the receiver) |
| ELRS target | `BETAFPV 2.4GHz Lite RX` (`betafpv.rx_2400.lite`); firmware image `Unified_ESP8285_2400_RX`; hardware layout `Generic 2400.json`. The 4.1.0 target list has a single Lite RX entry, so we assume it covers both antenna versions (flat and ceramic). |
| Upload methods | `wifi` (gzipped image, `firmware.bin.gz`), `betaflight` passthrough, `uart` |
| Firmware on arrival | **3.0.1 (2470fc)**, reported as target `DIY_2400_RX_ESP8285_SX1280` (the old name for this receiver) |
| Firmware now | **ExpressLRS 4.1.0** flashed over WiFi on 2026-12-08 (upload succeeded, version not read back yet). No binding phrase. **Auto-WiFi is off** (flashed without `--auto-wifi`), so the hotspot won't start by itself. Re-flash with `--auto-wifi 60` through Betaflight passthrough. |

