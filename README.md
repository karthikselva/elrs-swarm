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
```

Wiring and module setup: [docs/hardware.md](docs/hardware.md). Our modules: [docs/modules.md](docs/modules.md). Updating firmware: [docs/flashing.md](docs/flashing.md).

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
| `src/elrs_swarm/cli.py` | `elrs-swarm` command: `ports`, `monitor`, `bench` |
| `tests/` | Protocol and drone-logic tests (no hardware needed) |

## Safety

Always test with the **props off**. Set a failsafe on the receiver and flight controller (Betaflight: Stage 2 → Drop). If the PC program stops, the TX module stops getting frames and the drone goes to failsafe. Keep a way to disarm by hand.

## License

MIT
