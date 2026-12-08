# Roadmap

## Stage 1: one PC, one TX, one drone (now)
- [x] CRSF frame encoding, parsing and telemetry decoding
- [x] `TxLink`: 250 Hz channel stream plus telemetry thread
- [x] `Drone`: sticks, arm/disarm/kill
- [x] CLI: `ports`, `monitor`, `bench`
- [ ] Verify on real hardware (baud, echo handling, telemetry)
- [ ] Sync to the module's timing frames (`0x3A` RADIO_ID / OpenTX sync) instead of a free-running 250 Hz
- [ ] Gamepad / keyboard manual control
- [ ] Link-loss watchdog: auto-kill when telemetry goes stale

## To do (hardware)
- [ ] Flash the RadioMaster long-range TX module (2 W, OLED on the back) on the handset to ELRS 4.x. The drone's receiver is now on 4.1.0, so **the handset won't link to the drone until this is done**. Do it before flying the drone with the handset. Not started: record the exact model and current version in [modules.md](modules.md) first, then follow [flashing.md](flashing.md) with `--auto-wifi 60`.

## Stage 2: swarm
- [ ] `Swarm`: many `Drone`s, one `TxLink` (one TX module and serial port) each
- [ ] Config file listing drones → port, binding phrase, channel map
- [ ] One kill switch that disarms every drone
- [ ] Choose between one TX module per drone (simple, more hardware) and time-multiplexing one TX across several model-matched receivers

## Stage 3: autonomy
- [ ] Position source (GPS telemetry, mocap or vision)
- [ ] Formation and waypoint control loops on the PC
