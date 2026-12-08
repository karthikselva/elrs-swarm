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
| Config (2026-12-08) | Read over WiFi (`/config?export=1`): UID from MAC address (no phrase), max power index 2 (50 mW), model 0 packet-rate 4, telemetry-ratio 5, switch-mode 1. **Backpack telemetry turned on** (`telemetry-mode: 1`) so telemetry reaches USB (see [faq.md](faq.md#why-couldnt-we-read-telemetry-from-the-receiver-and-how-did-we-fix-it)) |
| Firmware now | **ExpressLRS 4.1.0** (confirmed by its web page, commit a9d4a9), FCC, flashed 2026-12-08 over USB-C (shows up as a CH340 on COM4), no binding phrase set yet. **Auto-WiFi is off** (flashed without `--auto-wifi`). Re-flash over USB with `--auto-wifi 60`. See [flashing.md](flashing.md) |

Notes:

- 250 mW is enough for this project. Use 25–100 mW for bench tests.
- The listing gives the module's specs but not the pin order for its Lite-bay connector. Before wiring it to the USB-UART adapter, find GND, VBAT and the CRSF signal pin with a multimeter: GND has continuity with the USB-C shell. The wiring in [hardware.md](hardware.md) (1 kΩ resistor on adapter TX, half-duplex CRSF) still applies. Only the connector is different.
- **Telemetry over USB:** works through backpack telemetry (MSP-wrapped CRSF), now turned on. On the bench: uplink LQ 100 %, RSSI about -45 dBm, SNR about 11 dB.
- **USB-C carries CRSF in, but no CRSF out.** The module reads CRSF from its USB port at **460800 baud**, so the PC can send it commands with no adapter. **Frames must start with `0xC8`**, not `0xEE`: frames starting `0xEE` are silently dropped (see [faq.md](faq.md#why-didnt-bind-work-at-first)). It never answers over USB, so `elrs-swarm ui --via usb` can **bind** but can't read settings. To read and change settings, use the CRSF pin on the Lite-bay connector through a USB-UART adapter (`--via bay`).
- LED (4.1.0): one orange blink, then a 1 s pause = no handset on the bay pin (normal on USB alone). It **doesn't change while binding**: only receivers show a bind pattern. Fast blink = radio failed.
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
| Bound to | The Vantac Lite TX, on 2026-12-08: bind command sent from the PC over the TX's USB-C (see [faq.md](faq.md#how-did-we-bind-the-receiver-from-the-pc-with-no-handset)) |
| Firmware now | **ExpressLRS 4.1.0** flashed over WiFi on 2026-12-08 (upload succeeded; binding to the 4.1.0 TX shows it's on 4.x). No binding phrase. **Auto-WiFi is off** (flashed without `--auto-wifi`), so the hotspot won't start by itself. Re-flash with `--auto-wifi 60` through Betaflight passthrough. |

