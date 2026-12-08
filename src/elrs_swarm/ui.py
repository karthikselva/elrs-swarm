"""Local web UI to configure an ELRS TX module (and a linked receiver).

    elrs-swarm ui                     # pick the port in the page
    elrs-swarm ui --port COM4         # module's own USB port (460800 baud, 0xC8 frames)
    elrs-swarm ui --port COM5 --via bay   # bay CRSF pin through a USB-UART adapter

Opens http://127.0.0.1:8765. Everything the ExpressLRS Lua script shows
(packet rate, telemetry ratio, power, model match, WiFi, bind...) is read
from the module with the CRSF parameter protocol and shown as a form.

While connected the PC streams RC frames with every channel safe:
sticks centred, throttle low, CH5 (arm) low.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import webbrowser
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from serial.tools import list_ports

from . import crsf
from .link import TxLink
from .params import (CMD_ASK_CONFIRM, CMD_CANCEL, CMD_CLICK, CMD_CONFIRMED, COMMAND,
                     DEVICE_NAMES, ParamClient, ParamError)

log = logging.getLogger(__name__)

BAUDS = [400000, 420000, 460800, 115200, 921600, 1870000]
VIAS = {"usb": crsf.SYNC_USB, "bay": crsf.SYNC_BAY}
DEFAULT_BAUD = {"usb": 460800, "bay": 400000}


def default_port(ports) -> str | None:
    """Prefer a USB-serial chip over boards like an Arduino."""
    for p in ports:
        d = (p.description or "").lower()
        if any(k in d for k in ("ch340", "cp210", "ftdi", "ft232", "usb-serial", "uart")):
            return p.device
    return ports[0].device if ports else None


def safe_channels() -> list[int]:
    ch = [crsf.CH_MID] * crsf.NUM_CHANNELS
    ch[2] = crsf.CH_MIN  # throttle low
    ch[4] = crsf.CH_MIN  # CH5 / AUX1 arm switch low = disarmed
    return ch


class Controller:
    """Owns the link and all module state; the HTTP handler only calls into this."""

    def __init__(self) -> None:
        self.link: TxLink | None = None
        self.client: ParamClient | None = None
        self.devices: dict[int, dict] = {}  # address -> {"info": {...}, "params": {id: {...}}}
        self.status: dict | None = None
        self.busy = ""  # what the worker is doing, "" when idle
        self.progress = (0, 0)
        self.messages: deque[str] = deque(maxlen=60)
        self._jobs: list = []
        self._jobs_cv = threading.Condition()
        self._lock = threading.RLock()
        threading.Thread(target=self._worker, name="ui-worker", daemon=True).start()
        threading.Thread(target=self._status_loop, name="ui-status", daemon=True).start()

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
            except Exception as e:  # report, keep the worker alive
                log.exception(label)
                self.say(f"{label} failed: {e}")
            finally:
                self.busy = ""
                self.progress = (0, 0)

    def _status_loop(self) -> None:
        while True:
            time.sleep(1.0)
            client = self.client
            if client and not self.busy and crsf.ADDR_TX_MODULE in self.devices:
                try:
                    st = client.elrs_status(crsf.ADDR_TX_MODULE)
                except Exception:
                    st = None
                if st:
                    self.status = {"bad": st.bad_packets, "good": st.good_packets,
                                   "flags": st.flags, "connected": st.connected,
                                   "message": st.message}

    # -- connection ----------------------------------------------------------

    def connect(self, port: str, baud: int, via: str = "usb") -> None:
        self.disconnect()
        link = TxLink(port, baud, sync=VIAS[via])
        link.set_channels(safe_channels())
        link.open()
        with self._lock:
            self.link = link
            self.client = ParamClient(link)
        self.via = via
        self.say(f"Opened {port} at {baud} baud via {via} (streaming safe, disarmed channels)")
        self.submit("Finding devices", self._discover)

    def disconnect(self) -> None:
        with self._lock:
            if self.client:
                self.client.close()
            if self.link:
                self.link.close()
                self.say(f"Closed {self.link.port}")
            self.link = self.client = None
            self.devices = {}
            self.status = None

    # -- jobs (run on the worker thread) --------------------------------------

    def _discover(self) -> None:
        client = self.client
        if not client:
            return
        devices = client.ping(wait=1.5)
        if not devices:
            self.say("No device answered the ping. Some modules (e.g. Vantac Lite) accept commands "
                     "on their own USB port but never answer there: Bind still works, but to read "
                     "settings wire the bay CRSF pin through a USB-UART adapter (via: bay). "
                     "Otherwise check the port and baud.")
            return
        for d in devices:
            self.devices[d.address] = {"info": {
                "address": d.address, "name": d.name, "version": d.version,
                "is_elrs": d.is_elrs, "field_count": d.field_count,
                "role": DEVICE_NAMES.get(d.address, hex(d.address))}, "params": {}}
            self.say(f"Found {DEVICE_NAMES.get(d.address, hex(d.address))}: {d.name} "
                     f"v{d.version}, {d.field_count} parameters")
        for d in devices:
            self._load_device(d.address)

    def _load_device(self, address: int) -> None:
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
        self.say(f"Loaded {len(params)}/{count} parameters from {dev['info']['name']}")

    def _reload_param(self, address: int, fid: int) -> dict | None:
        client, dev = self.client, self.devices.get(address)
        if not client or not dev:
            return None
        p = client.read(address, fid).to_dict()
        dev["params"][fid] = p
        return p

    def _write(self, address: int, fid: int, value) -> None:
        client, dev = self.client, self.devices.get(address)
        if not client or not dev:
            return
        p = client.read(address, fid)
        client.write(address, p, value)
        time.sleep(0.3)
        # One change can alter other parameters (e.g. packet rate -> telemetry ratio
        # options, power limits), so reload the whole device.
        self._load_device(address)
        self.say(f"Set {p.name} on {dev['info']['name']}: "
                 f"{dev['params'].get(fid, {}).get('display', value)}")

    def _command(self, address: int, fid: int, step: int) -> None:
        client, dev = self.client, self.devices.get(address)
        if not client or not dev:
            return
        name = dev["params"].get(fid, {}).get("name", fid)
        client.command(address, fid, step)
        self.say(f"{name}: sent {'run' if step == CMD_CLICK else 'confirm' if step == CMD_CONFIRMED else 'cancel'}")
        # Poll until the command finishes or asks for confirmation.
        end = time.monotonic() + 5
        while time.monotonic() < end:
            time.sleep(0.3)
            try:
                p = self._reload_param(address, fid)
            except ParamError:
                continue  # e.g. module rebooting into WiFi
            if p and p["info"]:
                self.say(f"{name}: {p['info']}")
            if p and p["status"] in (0, CMD_ASK_CONFIRM):
                break

    def _bind(self) -> None:
        if self.client:
            self.client.bind()
            self.say("Sent bind command; the TX binds for a few seconds. The receiver must already "
                     "be in bind mode (two quick blinks); its LED goes solid when bound. The TX "
                     "LED doesn't change.")

    # -- API -----------------------------------------------------------------

    def snapshot(self) -> dict:
        link = self.link
        tele = {}
        if link:
            ls = link.telemetry.get(crsf.LinkStatistics)
            if ls:
                tele = {"rssi": ls.uplink_rssi_1, "lq": ls.uplink_link_quality,
                        "snr": ls.uplink_snr, "tx_power": ls.uplink_tx_power,
                        "age": round(link.telemetry_age, 1)}
        ports = list(list_ports.comports())
        return {
            "default_port": default_port(ports),
            "vias": list(VIAS),
            "via": getattr(self, "via", None) if link else None,
            "ports": [{"device": p.device, "description": p.description}
                      for p in ports],
            "bauds": BAUDS,
            "connected": link is not None,
            "port": link.port if link else None,
            "baud": link.baud if link else None,
            "frames": {"sent": link.frames_sent, "received": link.frames_received} if link else None,
            "devices": [{"info": d["info"], "params": list(d["params"].values())}
                        for d in self.devices.values()],
            "status": self.status,
            "telemetry": tele,
            "busy": self.busy,
            "progress": self.progress,
            "messages": list(self.messages),
        }

    def handle(self, action: str, body: dict) -> None:
        if action == "connect":
            self.connect(body["port"], int(body["baud"]), body.get("via", "usb"))
        elif action == "disconnect":
            self.disconnect()
        elif not self.client:
            raise ValueError("not connected")
        elif action == "refresh":
            self.devices = {}
            self.submit("Finding devices", self._discover)
        elif action == "set":
            self.submit("Writing", self._write, int(body["device"]), int(body["id"]), body["value"])
        elif action == "command":
            step = {"run": CMD_CLICK, "confirm": CMD_CONFIRMED, "cancel": CMD_CANCEL}[body["step"]]
            self.submit("Running command", self._command, int(body["device"]), int(body["id"]), step)
        elif action == "bind":
            self.submit("Binding", self._bind)
        else:
            raise ValueError(f"unknown action {action}")


def make_handler(ctl: Controller):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # keep the console quiet
            log.debug(fmt, *args)

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json")

        def _local(self) -> bool:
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
            # Only accept requests from this page (no cross-site posts to the radio).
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
        server.server_close()
        ctl.disconnect()


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ELRS module</title>
<style>
  :root { --bg:#f6f7f9; --card:#fff; --ink:#1d2330; --muted:#667085; --line:#e3e6ec;
          --accent:#2457d6; --ok:#1a7f4b; --warn:#b54708; --bad:#b42318; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#14171d; --card:#1c2029; --ink:#e7eaf0; --muted:#98a2b3; --line:#2c3240;
            --accent:#6d93ff; --ok:#4cc38a; --warn:#f5a524; --bad:#f97066; }
  }
  * { box-sizing: border-box; }
  body { margin:0; font:14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif;
         background:var(--bg); color:var(--ink); }
  header { display:flex; flex-wrap:wrap; gap:12px; align-items:center; padding:12px 20px;
           background:var(--card); border-bottom:1px solid var(--line); position:sticky; top:0; z-index:1; }
  header h1 { font-size:16px; margin:0 12px 0 0; }
  main { max-width:980px; margin:0 auto; padding:20px; display:grid; gap:16px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; }
  .card h2 { font-size:14px; margin:0 0 12px; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); }
  select, input, button { font:inherit; color:inherit; }
  select, input { background:var(--bg); border:1px solid var(--line); border-radius:6px; padding:6px 8px; }
  button { border:1px solid var(--line); background:var(--card); border-radius:6px; padding:6px 12px; cursor:pointer; }
  button.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
  button:disabled { opacity:.5; cursor:default; }
  .pill { display:inline-block; padding:2px 10px; border-radius:999px; font-size:12px; border:1px solid var(--line); }
  .pill.ok { color:var(--ok); border-color:var(--ok); } .pill.bad { color:var(--bad); border-color:var(--bad); }
  .pill.warn { color:var(--warn); border-color:var(--warn); }
  .row { display:grid; grid-template-columns: minmax(160px, 1fr) minmax(200px, 1.4fr); gap:12px;
         align-items:center; padding:8px 0; border-top:1px solid var(--line); }
  .row:first-child { border-top:0; }
  .row .name { font-weight:500; } .row .hint { color:var(--muted); font-size:12px; }
  details { border-top:1px solid var(--line); padding:6px 0; }
  details > summary { cursor:pointer; font-weight:600; padding:6px 0; }
  details .rows { padding-left:14px; }
  .bind { display:flex; gap:16px; align-items:center; flex-wrap:wrap; }
  .bind button { font-size:16px; padding:10px 22px; }
  .stats { display:flex; gap:24px; flex-wrap:wrap; }
  .stat b { display:block; font-size:20px; font-variant-numeric: tabular-nums; }
  .stat span { color:var(--muted); font-size:12px; }
  #log { font:12px/1.5 ui-monospace, Consolas, monospace; max-height:180px; overflow:auto; white-space:pre-wrap; color:var(--muted); }
  .muted { color:var(--muted); }
  .inline { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  progress { width:180px; }
</style>
</head>
<body>
<header>
  <h1>ELRS module</h1>
  <label class="inline">Port <select id="port"></select></label>
  <label class="inline">Via <select id="via">
    <option value="usb">module USB port</option><option value="bay">bay pin (adapter)</option></select></label>
  <label class="inline">Baud <select id="baud"></select></label>
  <button id="connect" class="primary">Connect</button>
  <button id="refresh">Reload settings</button>
  <span id="conn" class="pill">disconnected</span>
  <span id="busy" class="muted"></span>
</header>
<main>
  <section class="card">
    <h2>Bind</h2>
    <div class="bind">
      <button id="bind" class="primary">Bind</button>
      <div class="muted">First put the receiver in bind mode (two quick blinks: an unbound receiver
        boots into it, or power-cycle it 3 times). Then press Bind: the TX sends bind packets for a
        few seconds and the receiver LED goes solid. The TX LED doesn't change. With the same binding
        phrase on both, no binding is needed.</div>
    </div>
  </section>

  <section class="card">
    <h2>Link</h2>
    <div class="stats" id="stats"></div>
    <div id="flags" style="margin-top:10px"></div>
  </section>

  <div id="devices"></div>

  <section class="card">
    <h2>Activity</h2>
    <div id="log"></div>
  </section>
</main>
<script>
const $ = s => document.querySelector(s);
let state = null, editing = false;

async function post(action, body = {}) {
  const r = await fetch('/api/' + action, {method: 'POST', headers: {'Content-Type': 'application/json'},
                                          body: JSON.stringify(body)});
  const j = await r.json();
  if (j.error) console.warn(j.error);
  poll();
}

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'text') e.textContent = v;
    else e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}

function control(dev, p) {
  const addr = dev.info.address;
  const set = v => post('set', {device: addr, id: p.id, value: v});
  const T = p.type_name;
  if (T === 'select') {
    const s = el('select', {onchange: e => set(+e.target.value), onfocus: () => editing = true, onblur: () => editing = false});
    p.options.forEach((o, i) => { if (o !== '') s.append(el('option', {value: i, text: o + (p.unit || '')})); });
    s.value = p.value;
    if (p.options.filter(o => o !== '').length <= 1) s.disabled = true;
    return s;
  }
  if (['uint8','int8','uint16','int16','float'].includes(T)) {
    const step = T === 'float' ? (p.step || Math.pow(10, -p.precision)) : 1;
    const i = el('input', {type: 'number', min: p.min, max: p.max, step, value: p.value,
                           onfocus: () => editing = true, onblur: () => editing = false,
                           onchange: e => set(e.target.value)});
    return el('span', {class: 'inline'}, i, el('span', {class: 'muted', text: (p.unit || '') + `  (${p.min}–${p.max})`}));
  }
  if (T === 'command') {
    const wrap = el('span', {class: 'inline'});
    if (p.status === 3) {
      wrap.append(el('button', {class: 'primary', text: 'Confirm', onclick: () => post('command', {device: addr, id: p.id, step: 'confirm'})}),
                  el('button', {text: 'Cancel', onclick: () => post('command', {device: addr, id: p.id, step: 'cancel'})}));
    } else {
      wrap.append(el('button', {text: p.name, onclick: () => post('command', {device: addr, id: p.id, step: 'run'})}));
    }
    if (p.info) wrap.append(el('span', {class: 'muted', text: p.info}));
    return wrap;
  }
  return el('span', {text: p.display || String(p.value ?? '')});
}

function renderDevice(dev) {
  const card = el('section', {class: 'card'});
  const i = dev.info;
  card.append(el('h2', {text: `${i.role}: ${i.name}`}),
              el('div', {class: 'muted', text: `Firmware ${i.version}${i.is_elrs ? ' (ExpressLRS)' : ''} · ${i.field_count} parameters · address 0x${i.address.toString(16)}`}));
  const byParent = {};
  for (const p of dev.params) if (!p.hidden) (byParent[p.parent] ??= []).push(p);
  const build = (parent, into) => {
    const rows = el('div', {class: 'rows'});
    for (const p of byParent[parent] || []) {
      if (p.type_name === 'folder') {
        const d = el('details', {'data-key': i.address + ':' + p.id}, el('summary', {text: p.name}));
        if (openFolders.has(i.address + ':' + p.id)) d.open = true;
        d.addEventListener('toggle', () => d.open ? openFolders.add(d.dataset.key) : openFolders.delete(d.dataset.key));
        build(p.id, d);
        rows.append(d);
      } else {
        rows.append(el('div', {class: 'row'}, el('div', {class: 'name', text: p.type_name === 'command' ? '' : p.name}), control(dev, p)));
      }
    }
    into.append(rows);
  };
  if (dev.params.length) build(0, card);
  else card.append(el('div', {class: 'muted', text: 'Loading parameters…'}));
  return card;
}
const openFolders = new Set();

function render() {
  const s = state;
  const port = $('#port'), baud = $('#baud');
  if (document.activeElement !== port) {
    const cur = port.value || s.port || s.default_port;
    port.replaceChildren(...s.ports.map(p => el('option', {value: p.device, text: `${p.device} – ${p.description}`})));
    if (cur) port.value = cur;
  }
  if (!baud.options.length) {
    s.bauds.forEach(b => baud.append(el('option', {value: b, text: b})));
    baud.value = 460800;
    $('#via').onchange = e => baud.value = e.target.value === 'usb' ? 460800 : 400000;
  }
  if (s.connected) { port.value = s.port; baud.value = s.baud; $('#via').value = s.via; }
  port.disabled = baud.disabled = $('#via').disabled = s.connected;
  $('#connect').textContent = s.connected ? 'Disconnect' : 'Connect';
  $('#refresh').disabled = $('#bind').disabled = !s.connected;
  const c = $('#conn');
  c.textContent = s.connected ? `connected ${s.port} @ ${s.baud}` : 'disconnected';
  c.className = 'pill ' + (s.connected ? 'ok' : '');
  $('#busy').textContent = s.busy ? s.busy + (s.progress[1] ? ` ${s.progress[0]}/${s.progress[1]}` : '') + '…' : '';

  const st = s.status, t = s.telemetry;
  const stat = (v, l) => el('div', {class: 'stat'}, el('b', {text: v}), el('span', {text: l}));
  $('#stats').replaceChildren(
    stat(s.frames ? s.frames.sent : '–', 'frames sent'),
    stat(s.frames ? s.frames.received : '–', 'frames received'),
    stat(st ? (st.connected ? 'linked' : 'no link') : '–', 'receiver link'),
    stat(st ? `${st.good}/${st.bad}` : '–', 'good / bad packets'),
    stat(t.rssi != null ? t.rssi + ' dBm' : '–', 'RSSI'),
    stat(t.lq != null ? t.lq + ' %' : '–', 'link quality'));
  $('#flags').replaceChildren(st && st.message ? el('span', {class: 'pill warn', text: st.message}) : '');

  if (!editing) $('#devices').replaceChildren(...s.devices.map(renderDevice));
  const lg = $('#log');
  lg.textContent = s.messages.slice().reverse().join('\n');
}

async function poll() {
  try { state = await (await fetch('/api/state')).json(); render(); } catch (e) { }
}
$('#connect').onclick = () => state && state.connected ? post('disconnect')
                         : post('connect', {port: $('#port').value, baud: +$('#baud').value, via: $('#via').value});
$('#refresh').onclick = () => post('refresh');
$('#bind').onclick = () => post('bind');
poll(); setInterval(poll, 700);
</script>
</body>
</html>
"""
