# FAQ

Answers to things that cost us time. Firmware references are to ExpressLRS 4.1.0.

## How did we bind the receiver from the PC, with no handset?

The TX module (Vantac Lite) was on the PC by USB-C only. The receiver (BetaFPV Lite RX) was in bind mode: two quick blue blinks, because it had no binding phrase. We sent the TX module the standard CRSF "bind" command over USB, and the receiver bound (its LED went solid).

The command is one 9-byte frame:

```
c8 07 32 ee ea 10 01 14 eb
│  │  │  │  │  │  │  │  └ CRC-8/DVB-S2 over bytes 3..8
│  │  │  │  │  │  │  └ inner command CRC (poly 0xBA); ELRS doesn't check it
│  │  │  │  │  └──┴ sub-command 0x10 (RX), 0x01 (bind)
│  │  │  │  └ origin: 0xEA, the handset
│  │  │  └ destination: 0xEE, the TX module
│  │  └ frame type 0x32: COMMAND
│  └ length (type + payload + CRCs)
└ start byte: 0xC8 on the module's USB port (see below)
```

With `elrs-swarm ui` (USB connection) it's the **Bind** button. In Python:

```python
from elrs_swarm import crsf
frame = crsf.with_sync(crsf.bind_command_frame(), crsf.SYNC_USB)  # c8 07 32 ee ea 10 01 14 eb
# write `frame` to the module's COM port at 460800 baud, with DTR and RTS low
```

Order matters: **put the receiver in bind mode first**, then send Bind. The TX only sends bind packets for a few seconds.

## Why didn't Bind work at first?

Every frame started with **`0xEE`**, and the module dropped all of them.

- On the **module bay pin**, a handset sends frames starting with `0xEE` (the module's address). The module's handset code expects that, so `0xEE` is right there.
- On the module's **own USB port**, 4.1.0 uses its generic CRSF parser (`CRSFParser::processByte`). That parser only starts a frame on `0xC8` (the CRSF sync byte), `0xEA` or `0xEC`, and skips everything else, `0xEE` included. No error, no reply: the frames just vanish.

Changing the first byte to `0xC8` fixed it. The CRC doesn't cover the first byte, so nothing else changes. The code now has two values for this: `crsf.SYNC_USB` (`0xC8`) and `crsf.SYNC_BAY` (`0xEE`). `TxLink(..., sync=...)` and `elrs-swarm ui --via usb|bay` pick one.

## Why does the UI show no settings over USB?

On the Vantac Lite, USB and the debug/backpack port share UART0. In 4.1.0, `TXUSBConnector::forwardMessage` only writes replies to USB when those ports are separate, so this module **never answers over USB**. Commands that need no reply work (Bind). Anything that reads back doesn't: the device ping, parameter reads, the link status. To read and change settings, connect a USB-UART adapter to the CRSF pin on the module's bay connector and use `elrs-swarm ui --via bay` (400000 baud, frames start `0xEE`).

## Why couldn't we read telemetry from the receiver, and how did we fix it?

The receiver was sending telemetry, and the TX received it. The TX sends received telemetry to all its connections: the bay pin, where a handset would read it, and USB. On the Vantac Lite, **USB output is switched off** because USB shares UART0 with the backpack/debug port (`TXUSBConnector::forwardMessage`).

But the TX also **copies every telemetry frame, plus its own link statistics (~every 240 ms), to the backpack port as MSP v2 packets** (function `0x11`, `MSP_ELRS_BACKPACK_CRSF_TLM`, payload = the whole CRSF frame). It only does this when backpack telemetry is on (`sendCRSFTelemetryToBackpack` in `devBackpack.cpp`). On this module the backpack port *is* USB-C. So:

1. Send the TX **Enable WiFi** over USB: setting 16, CLICK then CONFIRM, as `0xC8`-led frames. Hotspot `ExpressLRS TX`, password `expresslrs`.
2. Join it. `GET http://10.0.0.1/config?export=1` shows the whole config. On a TX, settings are changed through **`/import`**, not `/config`, which only handles buttons. We turned backpack telemetry on with:
   ```
   curl -H "Content-Type: application/json" -d '{"backpack":{"telemetry-mode":1}}' http://10.0.0.1/import
   ```
   then `POST /reboot`. The setting is saved on the TX, so this is a one-time step.
3. `TxLink` unwraps the MSP packets (`src/elrs_swarm/msp.py`) and decodes link statistics, flight mode, attitude, battery and GPS as usual.

Windows may drop the hotspot after a few seconds because it has no internet. Reconnect with `netsh wlan connect name="ExpressLRS TX"`.

## Why is there no link after the TX module reboots?

With no handset on the bay pin, the TX boots into "no handset" mode (`noCrossfire`). In that mode it doesn't transmit, and its main loop skips link statistics and telemetry. RC frames over USB don't count as a handset. What does start it: a **bind command**. When binding finishes, `ExitBindingMode()` calls `UARTconnected()` and the TX starts transmitting. A receiver that's already bound ignores the bind packets, so the link comes up in about 2 s. `elrs-swarm ui --via usb` does this automatically on connect, and has a **Start radio link** button.

## Why did RSSI show -203 dBm?

The CRSF spec sends RSSI as dBm × -1 (53 means -53 dBm). ELRS instead sends the negative dBm as a signed byte (203 means -53 dBm). The decoder handles both (`crsf._rssi`).

## How can the UI change settings if the module never answers?

ELRS numbers its settings in the order the firmware registers them. That order is fixed for a given firmware version and hardware layout, so we worked the IDs out from the 4.1.0 source for the Vantac Lite TX and the BetaFPV Lite RX (`src/elrs_swarm/catalog.py`). For example, Packet Rate = 1, Max Power = 7, Enable Rx WiFi = 17, Bind = 19 on the TX. A write is a PARAMETER_WRITE frame to that ID. The module applies it but can't confirm it, so the UI shows what it last sent. Writes addressed to the receiver (`0xEC`) are forwarded by the TX over the air. **The tables are only right for 4.1.0 on these two targets.** For other firmware or hardware, re-derive them, or use the bay-pin connection, where everything is read live.

Some settings only apply while the receiver is **not** linked (Switch Mode, Link Mode); the firmware ignores them otherwise.

## Why did the TX LED not change when binding?

In 4.1.0, the bind blink pattern exists only on **receivers** (`devRGB.cpp`, inside `#if defined(TARGET_RX)`). A TX module with no handset shows **one orange blink, then a 1 s pause**, whether or not it's binding. Watch the receiver instead: two quick blinks means waiting to bind, solid means bound and linked.

## Why does the receiver never start its WiFi hotspot?

It was flashed with `binary_configurator.py` without `--auto-wifi`. In 4.x, an unset `wifi-on-interval` means **auto-WiFi off** (the GUI Configurator sets 60 s for you). Always pass `--auto-wifi 60`; see [flashing.md](flashing.md). To recover without the flight controller: bind, then run the receiver's **Enable WiFi** command through the TX (needs the bay-pin adapter so the settings can be read), or flash it through Betaflight passthrough.

## Why did opening the port reset the TX module?

The USB-serial chip on ESP32 modules wires DTR/RTS to the chip's EN/IO0 pins. pyserial raises both lines when it opens a port, which resets the module, or puts it in the bootloader. `TxLink` opens the port with DTR and RTS held low.

## "could not open port 'COM3': Access is denied"

That's another device (here an Arduino Mega), already open in another program or not a serial port we can use. Pick the ELRS module's port. On this PC it's a **USB-SERIAL CH340**, COM4. The UI now picks USB-serial chips (CH340, CP210x, FTDI) first by default.

## The flasher fails with `ImportError: cannot import name 'make_image'`

ExpressLRS's flasher imports its own bundled esptool, but a pip-installed esptool 5.x got imported first. Put the bundled copy first: `PYTHONPATH=<ExpressLRS>/src/python/external/esptool`. See [flashing.md](flashing.md).
