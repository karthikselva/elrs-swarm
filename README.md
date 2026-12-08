# elrs-swarm

Control drones from a PC over [ExpressLRS](https://www.expresslrs.org/). The PC talks CRSF directly to an ELRS TX module over serial, so no handset is needed.

**Current stage: one PC, one TX module, one drone.** The design has a swarm in mind (one `TxLink` per TX module, one `Drone` per link), but multi-drone support isn't built yet. See [docs/roadmap.md](docs/roadmap.md).

```
PC ──USB──► USB-UART adapter ──CRSF, half-duplex, 400 kbaud──► ELRS TX module ))) ELRS ))) receiver ──CRSF──► flight controller
```

## Quick start

```bash
pip install -e ".[dev]"
pytest

elrs-swarm ports                              # find the adapter's port
elrs-swarm monitor --port COM5                # disarmed, centre sticks, prints telemetry (RSSI, LQ, battery, mode)
elrs-swarm bench --port COM5 --channel 1      # sweeps CH1 while disarmed: watch Betaflight's Receiver tab
elrs-swarm ui --port COM4 --baud 460800       # web page: module settings + Bind button
```

### Module UI

`elrs-swarm ui` opens a local page (http://127.0.0.1:8765) that does what the ExpressLRS Lua script does on a handset: it pings the module, reads every setting (packet rate, telemetry ratio, power, switch mode, model match, WiFi...) with the CRSF parameter protocol and shows them as a form. A linked receiver shows up too. The **Bind** button sends the CRSF bind command. While connected, the page streams safe channels (throttle low, CH5/arm low).

`--via usb` (the default) talks to a module's own USB port: 460800 baud, frames start `0xC8`. `--via bay` talks to the bay CRSF pin through a USB-UART adapter: 400000 baud, frames start `0xEE`. Some modules accept commands on their USB port but don't reply there (the Vantac Lite: see [docs/modules.md](docs/modules.md)). Over that port, Bind works but the settings list stays empty. Use `--via bay` ([docs/hardware.md](docs/hardware.md)) to read and change settings. Questions and gotchas: [docs/faq.md](docs/faq.md).

Wiring and module setup: [docs/hardware.md](docs/hardware.md). FAQ: [docs/faq.md](docs/faq.md). Our modules: [docs/modules.md](docs/modules.md). Updating firmware: [docs/flashing.md](docs/flashing.md).

## From Python

```python
import time
from elrs_swarm import TxLink, Drone

with TxLink("COM5") as link:          # 400000 baud, 250 Hz by default
    drone = Drone(link)
    drone.arm()                        # CH5 high; refuses if throttle > 5%
    drone.set_sticks(throttle=0.1)
    time.sleep(2)
    drone.kill()                       # disarm, sticks to zero
    print(link.telemetry)
```

## Layout

| Path | What it is |
|---|---|
| `src/elrs_swarm/crsf.py` | CRSF frames: CRC8, 16×11-bit channel packing, stream parser, telemetry decoders |
| `src/elrs_swarm/link.py` | `TxLink`: one serial port to one TX module, a 250 Hz send thread and a telemetry receive thread |
| `src/elrs_swarm/drone.py` | `Drone`: AETR sticks plus arm on AUX1 (CH5), with an arming safety check |
| `src/elrs_swarm/params.py` | CRSF parameter protocol: device ping, read/write settings, commands, bind |
| `src/elrs_swarm/ui.py` | `elrs-swarm ui`: local web page to configure a module and bind |
| `src/elrs_swarm/cli.py` | `elrs-swarm` command: `ports`, `monitor`, `bench`, `ui` |
| `tests/` | Protocol and drone-logic tests (no hardware needed) |

## Safety

Always test with the **props off**. Set a failsafe on the receiver and flight controller (Betaflight: Stage 2 → Drop). If the PC program stops, the TX module stops getting frames and the drone goes to failsafe. Keep a way to disarm by hand.

## License

MIT
