# Flashing ExpressLRS on a TX module

How to update a TX module to the latest ExpressLRS from the command line, with no handset. The example is the [Vantac Lite](modules.md#frsky-vantac-lite-24-ghz-elrs-tx-a-friends-module).

Latest stable release as of 2026-12-08: **ExpressLRS 4.1.0** (released 2026-07-17). Check [GitHub releases](https://github.com/ExpressLRS/ExpressLRS/releases) for a newer one.

## Before you start

- **Major versions must match.** A TX on 4.x only links with receivers on 4.x. Plan to flash the drone's receiver to 4.1.0 as well.
- Use the binding phrase you will use on the receiver. The flash writes it into the firmware. If you leave it out, bind with the button or Lua instead.
- 2.4 GHz builds come in two variants: FCC (the default) and LBT (EU, `--lbt`). India uses FCC.

## Option A: command line over USB (what we use)

ExpressLRS publishes prebuilt firmware for every release. `binary_configurator.py` in the ExpressLRS source tree patches the target, binding phrase and options into the image, then flashes it with esptool.

1. Get the 4.1.0 source and the prebuilt firmware:

   ```bash
   git clone --depth 1 --branch 4.1.0 https://github.com/ExpressLRS/ExpressLRS.git elrs-4.1.0
   # Prebuilt images: commit a9d4a9cb5b5687c4c9d7e9e7fbdf44ad93651da6 (from https://artifactory.expresslrs.org/ExpressLRS/index.json)
   curl -LO https://artifactory.expresslrs.org/ExpressLRS/a9d4a9cb5b5687c4c9d7e9e7fbdf44ad93651da6/firmware.zip
   unzip firmware.zip -d fw-4.1.0      # unpacks to fw-4.1.0/firmware/{FCC,LBT,hardware}
   pip install pyserial jmespath
   ```

2. Connect the module to the PC with **USB-C only**: no battery, not in a radio. Find its COM port with `elrs-swarm ports`. The ESP32 enumerates as a CP210x or CH340 serial port.

3. Flash:

   ```bash
   PYTHONPATH=elrs-4.1.0/src/python/external/esptool \
   python elrs-4.1.0/src/python/binary_configurator.py \
       --dir fw-4.1.0/firmware --auto-wifi 60 \
       --tx --target vantac.tx_2400.lite \
       --flash uart --port COMx \
       --phrase "your binding phrase"
   ```

   `--target` is `vendor.band.device` from `hardware/targets.json` in the firmware bundle. Leave it out to pick from a menu. The script `cd`s into `--dir` and reads `FCC/` or `LBT/` from there, so don't also pass `--fdir`. `PYTHONPATH` makes the script use its bundled esptool. If a pip-installed esptool (5.x) is found first, it fails with `ImportError: cannot import name 'make_image'`. **Always pass `--auto-wifi 60`.** Without it, 4.x firmware never starts WiFi by itself (an unset `wifi-on-interval` means off). The GUI Configurator sets 60 s by default, but this script doesn't. If the bootloader won't start, hold the module's boot button while plugging in USB.

4. Check: esptool should end with `Hash of data verified.` On reboot, the serial log at 115200 baud says `/littlefs/options.json does not exist` the first time. That's normal and isn't an error. To see the version, power the module and open its WiFi page (SSID `ExpressLRS TX`, http://10.0.0.1). The page shows the version, and the target should read Vantac Lite. Record the version in [modules.md](modules.md).

## Option B: GUI

- [ExpressLRS Configurator](https://github.com/ExpressLRS/ExpressLRS-Configurator/releases): Device Category *Vantac 2.4 GHz*, Device *Vantac Lite 2.4GHz TX*, method *UART*, version 4.1.0.
- WiFi: for an older module, download the firmware file from the Configurator (method *WiFi*), start the module's WiFi (Lua menu or wait for auto-WiFi), browse to http://10.0.0.1 and upload the file. If the module is on 3.x, flash over UART: WiFi updates across major versions can refuse or need `--force`.

## Receiver: check the version and flash over WiFi

The receiver must be on the same major version as the TX (4.x with a 4.1.0 TX). Its own WiFi hotspot is the easiest way to check and update it: you don't need Betaflight passthrough.

### 1. Put the receiver in WiFi mode

1. Props off. Power the drone over the flight controller's USB, or from a battery. Leave the TX module off or unbound.
2. Wait about 60 s. A receiver that finds no transmitter starts a hotspot by itself (auto-WiFi). Its LED changes pattern.
3. Join the hotspot `ExpressLRS RX` (password `expresslrs`) from the PC.
4. Open http://10.0.0.1. The header shows the **firmware version** and **target name**. Note both: the target picks the firmware image.

If no hotspot appears, auto-WiFi may be off or the firmware may be very old (1.x/2.x). Flash it once through Betaflight passthrough instead (`--flash betaflight --port COMx` with the FC on USB), then use WiFi from then on.

### 2a. Flash from the PC (command line)

Stay connected to `ExpressLRS RX`. The PC has no internet while it's on the hotspot, so download the firmware bundle first (step 1 of Option A above).

```bash
PYTHONPATH=elrs-4.1.0/src/python/external/esptool \
python elrs-4.1.0/src/python/binary_configurator.py \
    --dir fw-4.1.0/firmware --auto-wifi 60 \
    --target <vendor>.rx_2400.<device> \
    --flash wifi --port 10.0.0.1
```

- Leave out `--tx`: that tells the script it's a receiver.
- Keep `--auto-wifi 60`. Without it the receiver never starts its hotspot again, and the next update has to go through Betaflight passthrough.
- Our BetaFPV Lite RX: `--target betafpv.rx_2400.lite`.
- Find `<vendor>.rx_2400.<device>` by matching the page's target name against `product_name` in `fw-4.1.0/firmware/hardware/targets.json`, or leave out `--target` to pick from a menu.
- Add `--phrase "..."` only if the TX has the same phrase. Our Vantac TX has none yet, so bind with the button or Lua.
- The script uploads with `curl` to `http://10.0.0.1/update`. ESP8285 receivers get a gzipped image (`firmware.bin.gz`), which the script makes itself.
- If the receiver refuses because the target name differs, check you picked the right hardware. Only then rerun with `--force`. A wrong target can leave the receiver unresponsive, and recovering it needs a wired flash.

### 2b. Flash from the browser

1. Build the file without flashing: the same command without `--flash` and `--port`. It writes the patched `firmware.bin` (plus `firmware.bin.gz` for ESP8285) into `fw-4.1.0/firmware/`. Or download it from the ExpressLRS Configurator with method *WiFi*.
2. On http://10.0.0.1, open **Update**, choose the file (the `.gz` for ESP8285 receivers), click **Update**.
3. Wait for the success message and the reboot. Don't cut power during the update.

### 3. Check

Reconnect to the hotspot (or wait for it to come back) and check the version on http://10.0.0.1. Record the receiver and its version in [modules.md](modules.md).

If a 3.x receiver's page won't accept a 4.x file, flash it once through Betaflight passthrough, then use WiFi from then on.

## After flashing

- Set packet rate 250 Hz and power 25–100 mW for bench tests (see [hardware.md](hardware.md)).
- Flash the receiver to the same version and binding phrase.
