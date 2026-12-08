"""Command line: list ports, watch telemetry, bench-test channels.

    elrs-swarm ports
    elrs-swarm monitor --port COM5
    elrs-swarm bench --port COM5 --channel 1
    elrs-swarm ui [--port COM4 --baud 460800]
"""

from __future__ import annotations

import argparse
import logging
import math
import time

from serial.tools import list_ports

from . import crsf
from .drone import Drone
from .link import DEFAULT_BAUD, DEFAULT_RATE_HZ, TxLink


def cmd_ports(args) -> None:
    ports = list(list_ports.comports())
    if not ports:
        print("no serial ports found")
    for p in ports:
        print(f"{p.device:10} {p.description}")


def _print_status(link: TxLink) -> None:
    t = link.telemetry
    parts = [f"tx={link.frames_sent} rx={link.frames_received}"]
    ls = t.get(crsf.LinkStatistics)
    if ls:
        parts.append(f"RSSI {ls.uplink_rssi_1}dBm LQ {ls.uplink_link_quality}% SNR {ls.uplink_snr}")
    bat = t.get(crsf.Battery)
    if bat:
        parts.append(f"bat {bat.voltage:.1f}V {bat.current:.1f}A")
    fm = t.get(crsf.FlightMode)
    if fm:
        parts.append(f"mode {fm.mode}")
    att = t.get(crsf.Attitude)
    if att:
        parts.append(
            f"att r{math.degrees(att.roll):+.0f} p{math.degrees(att.pitch):+.0f} "
            f"y{math.degrees(att.yaw):+.0f}"
        )
    print(" | ".join(parts), flush=True)


def cmd_monitor(args) -> None:
    """Stream centred sticks, disarmed, and print telemetry."""
    with TxLink(args.port, args.baud, args.rate) as link:
        Drone(link)  # pushes safe disarmed channels
        try:
            while True:
                time.sleep(0.5)
                _print_status(link)
        except KeyboardInterrupt:
            pass


def cmd_bench(args) -> None:
    """Sweep one channel slowly while DISARMED, to check the receiver sees it.

    Watch the Receiver tab in Betaflight Configurator. Props off.
    """
    if args.channel == 5:
        raise SystemExit("CH5 is the arm switch; bench won't sweep it")
    with TxLink(args.port, args.baud, args.rate) as link:
        drone = Drone(link)
        idx = args.channel - 1
        try:
            t0 = time.monotonic()
            while True:
                phase = math.sin((time.monotonic() - t0) * 2 * math.pi / args.period)
                ch = drone.channels()
                ch[idx] = round(crsf.CH_MID + phase * (crsf.CH_MAX - crsf.CH_MID))
                link.set_channels(ch)
                time.sleep(0.05)
                print(f"\rCH{args.channel} = {ch[idx]:4d}  ({crsf.crsf_to_us(ch[idx]):.0f} us)  "
                      f"rx={link.frames_received}", end="", flush=True)
        except KeyboardInterrupt:
            print()


def cmd_ui(args) -> None:
    """Web page to configure the TX module (and a linked receiver), with a Bind button."""
    from .ui import serve
    serve(args.port, args.baud, args.http_port, open_browser=not args.no_browser, via=args.via)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="elrs-swarm", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("ports", help="list serial ports").set_defaults(func=cmd_ports)

    def add_link_args(p):
        p.add_argument("--port", required=True, help="serial port, e.g. COM5 or /dev/ttyUSB0")
        p.add_argument("--baud", type=int, default=DEFAULT_BAUD)
        p.add_argument("--rate", type=float, default=DEFAULT_RATE_HZ, help="frames per second")

    p = sub.add_parser("monitor", help="send disarmed centre sticks, print telemetry")
    add_link_args(p)
    p.set_defaults(func=cmd_monitor)

    p = sub.add_parser("bench", help="sweep one channel while disarmed")
    add_link_args(p)
    p.add_argument("--channel", type=int, default=1, help="1-16 (not 5)")
    p.add_argument("--period", type=float, default=4.0, help="sweep period in seconds")
    p.set_defaults(func=cmd_bench)

    p = sub.add_parser("ui", help="web page to configure the TX module and bind")
    p.add_argument("--port", help="serial port to open at start (or pick it in the page)")
    p.add_argument("--via", choices=["usb", "bay"], default="usb",
                   help="usb: the module's own USB port (frames start 0xC8); "
                        "bay: the bay CRSF pin through a USB-UART adapter (frames start 0xEE)")
    p.add_argument("--baud", type=int, default=None,
                   help="default 460800 for usb, 400000 for bay")
    p.add_argument("--http-port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    p.set_defaults(func=cmd_ui)

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    args.func(args)


if __name__ == "__main__":
    main()
