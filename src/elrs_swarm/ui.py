"""Local web UI: configure an ELRS TX module and its receiver, bind, and drive channels.

    elrs-swarm ui                         # pick the port in the page
    elrs-swarm ui --port COM4             # module's own USB port (460800 baud, 0xC8 frames)
    elrs-swarm ui --port COM5 --via bay   # bay CRSF pin through a USB-UART adapter

Opens http://127.0.0.1:8765.

Settings: if the module answers the CRSF device ping, every setting the
ExpressLRS Lua script shows is read live from the TX and from a linked
receiver. If it doesn't answer (e.g. Vantac Lite over USB), the page uses the
known parameter tables in catalog.py and writes to them blind: changes are
applied, but values can't be read back, so the page shows what it last sent.

Channels: the page drives all 16 channels. On connect, and whenever the page
stops polling for WATCHDOG_S seconds, channels go back to safe: sticks
centred, throttle low, CH5 (arm) low. Arming needs throttle low and an
explicit "props are off" confirmation.
"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
import webbrowser
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from serial.tools import list_ports

from . import crsf
from .catalog import CATALOGS, CONFIRM_WHEN_CONNECTED, RUN_ON_QUERY
from .link import TxLink
from .params import (CMD_ASK_CONFIRM, CMD_CANCEL, CMD_CLICK, CMD_CONFIRMED, CMD_QUERY, COMMAND,
                     DEVICE_NAMES, INFO, ParamClient, ParamError)
from .ui_page import PAGE

log = logging.getLogger(__name__)

BAUDS = [400000, 420000, 460800, 115200, 921600, 1870000]
VIAS = {"usb": crsf.SYNC_USB, "bay": crsf.SYNC_BAY}
DEFAULT_BAUD = {"usb": 460800, "bay": 400000}
WATCHDOG_S = 1.5  # page silent this long -> safe channels, disarmed
ARM_CH, THROTTLE_CH = 4, 2  # 0-based: CH5, CH3
ARM_MAX_THROTTLE_US = 1050
SENT_FILE = Path.home() / ".elrs-swarm" / "sent-settings.json"


def default_port(ports) -> str | None:
    """Prefer a USB-serial chip over boards like an Arduino."""
    for p in ports:
        d = (p.description or "").lower()
        if any(k in d for k in ("ch340", "cp210", "ftdi", "ft232", "usb-serial", "uart")):
            return p.device
    return ports[0].device if ports else None


def safe_channels() -> list[int]:
    ch = [crsf.CH_MID] * crsf.NUM_CHANNELS
    ch[THROTTLE_CH] = crsf.CH_MIN
    ch[ARM_CH] = crsf.CH_MIN
    for i in range(5, crsf.NUM_CHANNELS):  # AUX2..AUX12 low
        ch[i] = crsf.CH_MIN
    return ch


def _load_sent() -> dict:
    try:
        return json.loads(SENT_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _save_sent(data: dict) -> None:
    try:
        SENT_FILE.parent.mkdir(parents=True, exist_ok=True)
        SENT_FILE.write_text(json.dumps(data, indent=1))
    except OSError as e:
        log.warning("could not save %s: %s", SENT_FILE, e)


class Controller:
    """Owns the link and all state; the HTTP handler only calls into this."""

    def __init__(self) -> None:
        self.link: TxLink | None = None
        self.client: ParamClient | None = None
        self.via = "usb"
        # address -> {"info": {...}, "params": {id: dict}, "blind": bool, "catalog": name}
        self.devices: dict[int, dict] = {}
        self.status: dict | None = None
        self.busy = ""
        self.progress = (0, 0)
        self.messages: deque[str] = deque(maxlen=80)
        self.sent = _load_sent()  # catalog name -> {param id: value}
        self.channels = safe_channels()
        self.armed = False
        self.last_poll = 0.0
        self._jobs: list = []
        self._jobs_cv = threading.Condition()
        self._lock = threading.RLock()
        threading.Thread(target=self._worker, name="ui-worker", daemon=True).start()
        threading.Thread(target=self._status_loop, name="ui-status", daemon=True).start()
        threading.Thread(target=self._watchdog, name="ui-watchdog", daemon=True).start()

    # -- helpers -------------------------------------------------------------

    def say(self, msg: str) -> None:
        log.info(msg)
        self.messages.append(time.strftime("%H:%M:%S ") + msg)

    def submit(self, label: str, fn, *args) -> None:
        with self._jobs_cv:
            self._jobs.append((label, fn, args))
            self._jobs_cv.notify()

    def _worker(self) -> None:
        while True:
            with self._jobs_cv:
                while not self._jobs:
                    self._jobs_cv.wait()
                label, fn, args = self._jobs.pop(0)
            self.busy = label
            try:
                fn(*args)
            except Exception as e:
                log.exception(label)
                self.say(f"{label} failed: {e}")
            finally:
                self.busy = ""
                self.progress = (0, 0)

    def _status_loop(self) -> None:
        while True:
            time.sleep(1.0)
            client, tx = self.client, self.devices.get(crsf.ADDR_TX_MODULE)
            if client and tx and not tx["blind"] and not self.busy:
                try:
                    st = client.elrs_status(crsf.ADDR_TX_MODULE)
                except Exception:
                    st = None
                if st:
                    self.status = {"bad": st.bad_packets, "good": st.good_packets,
                                   "flags": st.flags, "connected": st.connected,
                                   "message": st.message}

    def _watchdog(self) -> None:
        while True:
            time.sleep(0.25)
            if self.link and time.monotonic() - self.last_poll > WATCHDOG_S:
                if self.armed or self.channels != safe_channels():
                    self.make_safe("page stopped responding")

    # -- channels ------------------------------------------------------------

    def _push_channels(self) -> None:
        if self.link:
            self.link.set_channels(self.channels)

    def make_safe(self, why: str = "") -> None:
        with self._lock:
            was_armed = self.armed
            self.armed = False
            self.channels = safe_channels()
            self._push_channels()
        if why or was_armed:
            self.say(f"Channels safe, DISARMED{': ' + why if why else ''}")

    def set_channels(self, values: dict) -> None:
        with self._lock:
            for k, us in values.items():
                i = int(k)
                if not 0 <= i < crsf.NUM_CHANNELS or i == ARM_CH:
                    continue  # CH5 only through arm()
                self.channels[i] = crsf.us_to_crsf(max(988.0, min(2012.0, float(us))))
            self._push_channels()

    def arm(self, on: bool, props_off: bool) -> None:
        with self._lock:
            if not on:
                self.armed = False
                self.channels[ARM_CH] = crsf.CH_MIN
                self._push_channels()
                self.say("Disarmed (CH5 low)")
                return
            if not props_off:
                raise ValueError("confirm the props are off before arming")
            if crsf.crsf_to_us(self.channels[THROTTLE_CH]) > ARM_MAX_THROTTLE_US:
                raise ValueError(f"throttle must be at or below {ARM_MAX_THROTTLE_US} us to arm")
            self.armed = True
            self.channels[ARM_CH] = crsf.CH_MAX
            self._push_channels()
            self.say("ARMED (CH5 high). Kill or closing the page disarms.")

    # -- connection ----------------------------------------------------------

    def connect(self, port: str, baud: int, via: str = "usb") -> None:
        self.disconnect()
        link = TxLink(port, baud, sync=VIAS[via])
        self.channels, self.armed = safe_channels(), False
        link.set_channels(self.channels)
        link.open()
        with self._lock:
            self.link, self.via = link, via
            self.client = ParamClient(link)
        self.last_poll = time.monotonic()
        self.say(f"Opened {port} at {baud} baud via {via}; channels safe, disarmed")
        self.submit("Finding devices", self._discover)

    def disconnect(self) -> None:
        with self._lock:
            if self.client:
                self.client.close()
            if self.link:
                self.link.close()
                self.say(f"Closed {self.link.port}")
            self.link = self.client = None
            self.devices, self.status, self.armed = {}, None, False

    # -- settings jobs (worker thread) ---------------------------------------

    def _discover(self) -> None:
        client = self.client
        if not client:
            return
        found = client.ping(wait=1.5)
        self.devices = {}
        for d in found:
            self.devices[d.address] = {"info": {
                "address": d.address, "name": d.name, "version": d.version, "is_elrs": d.is_elrs,
                "field_count": d.field_count, "role": DEVICE_NAMES.get(d.address, hex(d.address))},
                "params": {}, "blind": False, "catalog": None}
            self.say(f"Found {DEVICE_NAMES.get(d.address, hex(d.address))}: {d.name} "
                     f"v{d.version}, {d.field_count} parameters")
        if found:
            for d in found:
                self._load_live(d.address)
            return
        self.say("The module doesn't answer here, so settings come from the known tables for "
                 "ELRS 4.1.0 and are written blind (applied, but not read back). Values shown "
                 "are the ones this page last sent.")
        if self.via == "usb":
            # With no handset on the bay pin the TX sits in 'no handset' mode and
            # doesn't transmit. Finishing a bind starts it (ExitBindingMode ->
            # UARTconnected); an already-bound receiver ignores the bind packets.
            client.bind()
            self.say("Started the TX radio with a bind command (needed on USB: there's no "
                     "handset to start it). A bound receiver ignores it and links in ~2 s.")
        for addr, (name, table) in CATALOGS.items():
            sent = self.sent.get(name, {})
            params = {}
            for p in table:
                d = p.to_dict()
                d["note"], d["info"] = p.info, ""
                d["value"] = sent.get(str(p.id))
                d["display"] = ""
                params[p.id] = d
            self.devices[addr] = {"info": {"address": addr, "name": name, "version": "4.1.0",
                                           "is_elrs": True, "field_count": len(table),
                                           "role": DEVICE_NAMES[addr]},
                                  "params": params, "blind": True, "catalog": name}

    def _load_live(self, address: int) -> None:
        client, dev = self.client, self.devices.get(address)
        if not client or not dev:
            return
        count = dev["info"]["field_count"]
        params = {}
        for fid in range(1, count + 1):
            self.progress = (fid, count)
            try:
                params[fid] = client.read(address, fid).to_dict()
            except ParamError as e:
                self.say(str(e))
        dev["params"] = params
        self.say(f"Loaded {len(params)}/{count} settings from {dev['info']['name']}")

    def _catalog_param(self, address: int, fid: int):
        _, table = CATALOGS[address]
        for p in table:
            if p.id == fid:
                return p
        raise ValueError(f"no parameter {fid} in the table for {hex(address)}")

    def _write(self, address: int, fid: int, value) -> None:
        client, dev = self.client, self.devices.get(address)
        if not client or not dev:
            return
        if dev["blind"]:
            p = self._catalog_param(address, fid)
            client.write(address, p, value)
            shown = p.options[int(value)] if p.options else value
            self.sent.setdefault(dev["catalog"], {})[str(fid)] = value
            _save_sent(self.sent)
            dev["params"][fid]["value"] = value
            self.say(f"Sent {p.name} = {shown}{p.unit} to {DEVICE_NAMES[address]} (not read back)")
            return
        p = client.read(address, fid)
        client.write(address, p, value)
        time.sleep(0.3)
        self._load_live(address)  # one change can alter others (rate -> switch modes)
        self.say(f"Set {p.name} on {dev['info']['name']}: "
                 f"{dev['params'].get(fid, {}).get('display', value)}")

    def _command(self, address: int, fid: int, step: int) -> None:
        client, dev = self.client, self.devices.get(address)
        if not client or not dev:
            return
        name = dev["params"].get(fid, {}).get("name", fid)
        if dev["blind"]:
            client.command(address, fid, CMD_CLICK)
            if (address, fid) in CONFIRM_WHEN_CONNECTED:
                time.sleep(0.2)
                client.command(address, fid, CMD_CONFIRMED)
            if (address, fid) in RUN_ON_QUERY:
                time.sleep(0.2)
                client.command(address, fid, CMD_QUERY)
            self.say(f"Sent '{name}' to {DEVICE_NAMES[address]} (no reply over this port)")
            return
        client.command(address, fid, step)
        label = {CMD_CLICK: "run", CMD_CONFIRMED: "confirm", CMD_CANCEL: "cancel"}[step]
        self.say(f"{name}: sent {label}")
        end = time.monotonic() + 5
        while time.monotonic() < end:
            time.sleep(0.3)
            try:
                p = self.client.read(address, fid).to_dict()
            except ParamError:
                continue
            dev["params"][fid] = p
            if p["info"]:
                self.say(f"{name}: {p['info']}")
            if p["status"] in (0, CMD_ASK_CONFIRM):
                break

    def _bind(self) -> None:
        if self.client:
            self.client.bind()
            self.say("Sent bind command; the TX binds for a few seconds. The receiver must "
                     "already be in bind mode (two quick blinks); it goes solid when bound. "
                     "The TX LED doesn't change.")

    # -- API -----------------------------------------------------------------

    def snapshot(self) -> dict:
        self.last_poll = time.monotonic()
        link = self.link
        tele = {}
        if link:
            t = link.telemetry
            tele["age"] = None if link.telemetry_age == float("inf") else round(link.telemetry_age, 1)
            tele["msp"] = link.msp_telemetry
            if ls := t.get(crsf.LinkStatistics):
                tele.update(rssi=ls.uplink_rssi_1, lq=ls.uplink_link_quality, snr=ls.uplink_snr,
                            dl_rssi=ls.downlink_rssi, dl_lq=ls.downlink_link_quality,
                            dl_snr=ls.downlink_snr)
            if b := t.get(crsf.Battery):
                tele.update(volt=b.voltage, amp=b.current, mah=b.capacity)
            if fm := t.get(crsf.FlightMode):
                tele["mode"] = fm.mode
            if a := t.get(crsf.Attitude):
                tele.update(roll=round(math.degrees(a.roll)), pitch=round(math.degrees(a.pitch)),
                            yaw=round(math.degrees(a.yaw)))
        ports = list(list_ports.comports())
        return {
            "ports": [{"device": p.device, "description": p.description} for p in ports],
            "default_port": default_port(ports),
            "bauds": BAUDS,
            "connected": link is not None,
            "port": link.port if link else None,
            "baud": link.baud if link else None,
            "via": self.via if link else None,
            "frames": {"sent": link.frames_sent, "received": link.frames_received} if link else None,
            "devices": [{"info": d["info"], "blind": d["blind"],
                         "params": [p for p in d["params"].values()]}
                        for d in self.devices.values()],
            "status": self.status,
            "telemetry": tele,
            "channels_us": [round(crsf.crsf_to_us(c)) for c in self.channels],
            "armed": self.armed,
            "busy": self.busy,
            "progress": self.progress,
            "messages": list(self.messages),
        }

    def handle(self, action: str, body: dict) -> None:
        if action == "connect":
            self.connect(body["port"], int(body["baud"]), body.get("via", "usb"))
        elif action == "disconnect":
            self.disconnect()
        elif not self.link:
            raise ValueError("not connected")
        elif action == "refresh":
            self.submit("Finding devices", self._discover)
        elif action == "set":
            self.submit("Writing", self._write, int(body["device"]), int(body["id"]), body["value"])
        elif action == "command":
            step = {"run": CMD_CLICK, "confirm": CMD_CONFIRMED, "cancel": CMD_CANCEL}[body["step"]]
            self.submit("Running command", self._command, int(body["device"]), int(body["id"]), step)
        elif action == "bind":
            self.submit("Binding", self._bind)
        elif action == "start":
            self.client.bind()
            self.say("Sent start (bind command) to the TX radio")
        elif action == "channels":
            self.set_channels(body["values"])
        elif action == "arm":
            self.arm(bool(body["on"]), bool(body.get("props_off")))
        elif action == "kill":
            self.make_safe("kill pressed")
        else:
            raise ValueError(f"unknown action {action}")


def make_handler(ctl: Controller):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass  # browser went away mid-reply

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json")

        def _local(self) -> bool:
            # Reject other sites reaching us through DNS rebinding.
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if host in ("127.0.0.1", "localhost"):
                return True
            self._send(HTTPStatus.FORBIDDEN, b"forbidden", "text/plain")
            return False

        def do_GET(self):
            if not self._local():
                return
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif self.path == "/api/state":
                self._json(ctl.snapshot())
            else:
                self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")

        def do_POST(self):
            if not self._local():
                return
            if not self.path.startswith("/api/"):
                return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
            # JSON-only forces a CORS preflight, so other sites can't post here.
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self._json({"error": "JSON only"}, 415)
            n = int(self.headers.get("Content-Length", 0))
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                ctl.handle(self.path[len("/api/"):], body)
                self._json({"ok": True})
            except Exception as e:
                ctl.say(f"Error: {e}")
                self._json({"error": str(e)}, 400)

    return Handler


def serve(port: str | None = None, baud: int | None = None, http_port: int = 8765,
          open_browser: bool = True, via: str = "usb") -> None:
    ctl = Controller()
    if port:
        try:
            ctl.connect(port, baud or DEFAULT_BAUD[via], via)
        except Exception as e:
            ctl.say(f"Could not open {port}: {e}")
    server = ThreadingHTTPServer(("127.0.0.1", http_port), make_handler(ctl))
    url = f"http://127.0.0.1:{http_port}/"
    print(f"ELRS module UI on {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        ctl.make_safe()
        time.sleep(0.1)  # let a few safe frames go out
        server.server_close()
        ctl.disconnect()
