"""The single HTML page served by ui.py (no external assets)."""

PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ELRS control</title>
<style>
  :root { --bg:#f6f7f9; --card:#fff; --ink:#1d2330; --muted:#667085; --line:#e3e6ec;
          --accent:#2457d6; --ok:#1a7f4b; --warn:#b54708; --bad:#b42318; --track:#d9dde5; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#14171d; --card:#1c2029; --ink:#e7eaf0; --muted:#98a2b3; --line:#2c3240;
            --accent:#6d93ff; --ok:#4cc38a; --warn:#f5a524; --bad:#f97066; --track:#353c4b; }
  }
  * { box-sizing: border-box; }
  body { margin:0; font:14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; background:var(--bg); color:var(--ink); }
  header { display:flex; flex-wrap:wrap; gap:12px; align-items:center; padding:12px 20px; background:var(--card);
           border-bottom:1px solid var(--line); position:sticky; top:0; z-index:2; }
  header h1 { font-size:16px; margin:0 12px 0 0; }
  main { max-width:1100px; margin:0 auto; padding:20px; display:grid; gap:16px; grid-template-columns: 1fr 1fr; }
  .wide { grid-column: 1 / -1; }
  @media (max-width: 900px) { main { grid-template-columns: 1fr; } }
  .card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; min-width:0; }
  .card h2 { font-size:13px; margin:0 0 12px; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); }
  select, input, button { font:inherit; color:inherit; }
  select, input[type=number] { background:var(--bg); border:1px solid var(--line); border-radius:6px; padding:5px 8px; max-width:100%; }
  button { border:1px solid var(--line); background:var(--card); border-radius:6px; padding:6px 12px; cursor:pointer; }
  button.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
  button.danger { background:var(--bad); border-color:var(--bad); color:#fff; }
  button:disabled, select:disabled, input:disabled { opacity:.5; cursor:default; }
  .pill { display:inline-block; padding:2px 10px; border-radius:999px; font-size:12px; border:1px solid var(--line); }
  .pill.ok { color:var(--ok); border-color:var(--ok); } .pill.bad { color:var(--bad); border-color:var(--bad); }
  .pill.warn { color:var(--warn); border-color:var(--warn); }
  .muted { color:var(--muted); } .small { font-size:12px; }
  .inline { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  .row { display:grid; grid-template-columns: minmax(130px, 1fr) minmax(170px, 1.3fr); gap:10px; align-items:center;
         padding:7px 0; border-top:1px solid var(--line); }
  .rows > .row:first-child { border-top:0; }
  .row .name { font-weight:500; } .hint { color:var(--muted); font-size:12px; grid-column: 1 / -1; margin-top:-4px; }
  details { border-top:1px solid var(--line); padding:4px 0; }
  details > summary { cursor:pointer; font-weight:600; padding:6px 0; }
  details .rows { padding-left:14px; }
  .banner { background:color-mix(in srgb, var(--warn) 12%, transparent); border:1px solid var(--warn); border-radius:8px;
            padding:8px 12px; margin:8px 0 4px; font-size:13px; }
  .stats { display:flex; gap:22px; flex-wrap:wrap; }
  .stat b { display:block; font-size:19px; font-variant-numeric: tabular-nums; } .stat span { color:var(--muted); font-size:12px; }
  #log { font:12px/1.5 ui-monospace, Consolas, monospace; max-height:200px; overflow:auto; white-space:pre-wrap; color:var(--muted); }
  /* channels */
  .ch { display:grid; grid-template-columns: 92px 1fr 56px; gap:10px; align-items:center; padding:3px 0; }
  .ch label { font-variant-numeric: tabular-nums; } .ch output { text-align:right; font-variant-numeric: tabular-nums; }
  input[type=range] { width:100%; accent-color: var(--accent); }
  .armbar { display:flex; gap:12px; align-items:center; flex-wrap:wrap; padding:10px 12px; border-radius:8px;
            border:1px solid var(--line); margin-bottom:10px; }
  .armbar.armed { border-color:var(--bad); background:color-mix(in srgb, var(--bad) 10%, transparent); }
  .armstate { font-weight:700; letter-spacing:.04em; }
  .chgrid { display:grid; grid-template-columns: 1fr 1fr; gap:0 28px; }
  @media (max-width: 700px) { .chgrid { grid-template-columns: 1fr; } }
  .group-title { font-weight:600; margin:8px 0 2px; color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
</style>
</head>
<body>
<header>
  <h1>ELRS control</h1>
  <label class="inline">Port <select id="port"></select></label>
  <label class="inline">Via <select id="via"><option value="usb">module USB port</option><option value="bay">bay pin (adapter)</option></select></label>
  <label class="inline">Baud <select id="baud"></select></label>
  <button id="connect" class="primary">Connect</button>
  <button id="refresh">Reload settings</button>
  <span id="conn" class="pill">disconnected</span>
  <span id="busy" class="muted"></span>
</header>
<main>
  <section class="card">
    <h2>Bind</h2>
    <div class="inline" style="gap:16px">
      <button id="bind" class="primary" style="font-size:16px;padding:10px 22px">Bind</button>
      <div class="muted small" style="flex:1;min-width:220px">Put the receiver in bind mode first (two quick blinks:
        an unbound receiver boots into it, or power-cycle it 3 times). Then press Bind: the receiver LED goes
        solid. The TX LED doesn't change.</div>
    </div>
  </section>

  <section class="card">
    <h2>Link</h2>
    <div class="stats" id="stats"></div>
    <div class="stats" id="stats2" style="margin-top:10px"></div>
    <div class="inline" style="margin-top:10px"><button id="start">Start radio link</button>
      <span class="muted small">Over USB the TX waits for a handset after it boots; this starts it (sends a bind command, which a bound receiver ignores).</span></div>
    <div id="flags" style="margin-top:8px"></div>
  </section>

  <section class="card wide">
    <h2>Channels</h2>
    <div class="armbar" id="armbar">
      <span class="armstate" id="armstate">DISARMED</span>
      <label class="inline small"><input type="checkbox" id="propsoff"> Props are off / drone is safe to arm</label>
      <button id="arm" class="danger">Arm (CH5 high)</button>
      <button id="disarm">Disarm</button>
      <button id="kill" class="danger">KILL: all safe</button>
      <span class="muted small">Arming needs throttle at or below 1050&nbsp;µs. Closing this page, or no contact for 1.5&nbsp;s, disarms.</span>
    </div>
    <div class="inline" style="margin-bottom:6px">
      <button id="center">Centre sticks</button>
      <button id="thr0">Throttle to 0</button>
      <button id="auxlow">All AUX low</button>
    </div>
    <div class="chgrid">
      <div><div class="group-title">Sticks (AETR)</div><div id="sticks"></div></div>
      <div><div class="group-title">Aux (CH6–CH16)</div><div id="aux"></div></div>
    </div>
  </section>

  <div id="devices" class="wide" style="display:grid;gap:16px;grid-template-columns:1fr 1fr"></div>

  <section class="card wide">
    <h2>Activity</h2>
    <div id="log"></div>
  </section>
</main>
<script>
const $ = s => document.querySelector(s);
let state = null, editing = false;
const CH_NAMES = ['CH1 Roll', 'CH2 Pitch', 'CH3 Throttle', 'CH4 Yaw', 'CH5 Arm',
  ...Array.from({length: 11}, (_, i) => `CH${i + 6} AUX${i + 2}`)];

async function post(action, body = {}) {
  const r = await fetch('/api/' + action, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const j = await r.json().catch(() => ({}));
  if (j.error) flash(j.error);
  poll();
  return j;
}
function flash(msg) { const f = $('#flags'); f.replaceChildren(el('span', {class: 'pill bad', text: msg})); }

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'text') e.textContent = v;
    else if (v !== undefined && v !== null) e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}

/* ---------------- channels ---------------- */
const sliders = {};
let pending = {}, sendTimer = null;
function queueChannel(i, us) {
  pending[i] = us;
  if (!sendTimer) sendTimer = setTimeout(() => { const v = pending; pending = {}; sendTimer = null; post('channels', {values: v}); }, 40);
}
function buildChannels() {
  const mk = (i, into) => {
    const out = el('output', {text: '1500'});
    const r = el('input', {type: 'range', min: 988, max: 2012, step: 1, value: 1500});
    r.addEventListener('input', e => { out.textContent = e.target.value; queueChannel(i, +e.target.value); });
    r.addEventListener('pointerdown', () => r.dataset.drag = '1');
    r.addEventListener('pointerup', () => delete r.dataset.drag);
    sliders[i] = {r, out};
    into.append(el('div', {class: 'ch'}, el('label', {text: CH_NAMES[i]}), r, out));
  };
  [0, 1, 2, 3].forEach(i => mk(i, $('#sticks')));
  const arm = el('div', {class: 'ch'}, el('label', {text: CH_NAMES[4]}), el('span', {class: 'muted small', text: 'set by Arm / Disarm'}), el('output', {id: 'ch5'}));
  $('#sticks').append(arm);
  for (let i = 5; i < 16; i++) mk(i, $('#aux'));
}
function renderChannels(s) {
  s.channels_us.forEach((us, i) => {
    const sl = sliders[i];
    if (sl && !sl.r.dataset.drag && !(i in pending)) { sl.r.value = us; sl.out.textContent = us; }
  });
  $('#ch5').textContent = s.channels_us[4];
  const armed = s.armed;
  $('#armbar').classList.toggle('armed', armed);
  $('#armstate').textContent = armed ? 'ARMED' : 'DISARMED';
  $('#armstate').style.color = armed ? 'var(--bad)' : 'var(--ok)';
  for (const id of ['#arm', '#disarm', '#kill', '#center', '#thr0', '#auxlow']) $(id).disabled = !s.connected;
  $('#arm').disabled = !s.connected || armed;
  Object.values(sliders).forEach(sl => sl.r.disabled = !s.connected);
}
$('#arm').onclick = () => post('arm', {on: true, props_off: $('#propsoff').checked});
$('#disarm').onclick = () => post('arm', {on: false});
$('#kill').onclick = () => { $('#propsoff').checked = false; post('kill'); };
$('#center').onclick = () => post('channels', {values: {0: 1500, 1: 1500, 3: 1500}});
$('#thr0').onclick = () => post('channels', {values: {2: 988}});
$('#auxlow').onclick = () => { const v = {}; for (let i = 5; i < 16; i++) v[i] = 988; post('channels', {values: v}); };
document.addEventListener('keydown', e => { if (e.key === 'Escape') { $('#propsoff').checked = false; post('kill'); } });

/* ---------------- settings ---------------- */
const openFolders = new Set(['238:6', '238:15']);
function control(dev, p) {
  const addr = dev.info.address;
  const set = v => post('set', {device: addr, id: p.id, value: v});
  const T = p.type_name;
  const focus = {onfocus: () => editing = true, onblur: () => editing = false};
  if (T === 'select') {
    const s = el('select', {onchange: e => { editing = false; set(+e.target.value); }, ...focus});
    if (p.value === null || p.value === undefined) s.append(el('option', {value: '', text: dev.blind ? '— not sent yet —' : '?'}));
    p.options.forEach((o, i) => { if (o !== '') s.append(el('option', {value: i, text: o + (p.unit || '')})); });
    s.value = p.value ?? '';
    return s;
  }
  if (['uint8','int8','uint16','int16','float'].includes(T)) {
    const step = T === 'float' ? (p.step || Math.pow(10, -p.precision)) : 1;
    const i = el('input', {type: 'number', min: p.min, max: p.max, step, value: p.value ?? '', placeholder: dev.blind ? 'not sent yet' : '',
                           ...focus, onchange: e => { editing = false; set(e.target.value); }});
    return el('span', {class: 'inline'}, i, el('span', {class: 'muted small', text: (p.unit || '') + (p.min != null ? `  ${p.min}–${p.max}` : '')}));
  }
  if (T === 'command') {
    const wrap = el('span', {class: 'inline'});
    if (p.status === 3) {
      wrap.append(el('button', {class: 'primary', text: 'Confirm', onclick: () => post('command', {device: addr, id: p.id, step: 'confirm'})}),
                  el('button', {text: 'Cancel', onclick: () => post('command', {device: addr, id: p.id, step: 'cancel'})}));
    } else {
      wrap.append(el('button', {text: p.name, onclick: () => post('command', {device: addr, id: p.id, step: 'run'})}));
    }
    if (p.info) wrap.append(el('span', {class: 'muted small', text: p.info}));
    return wrap;
  }
  return el('span', {class: 'muted', text: p.display || String(p.value ?? (dev.blind ? 'not readable here' : ''))});
}
function renderDevice(dev) {
  const i = dev.info;
  const card = el('section', {class: 'card'});
  card.append(el('h2', {text: i.role}), el('div', {style: 'font-weight:600', text: i.name}),
              el('div', {class: 'muted small', text: `Firmware ${i.version} · ${i.field_count} settings · address 0x${i.address.toString(16)}`}));
  if (dev.blind) card.append(el('div', {class: 'banner', text:
    i.address === 0xEC
      ? 'Sent through the TX over the air, blind: the receiver must be bound and powered. Values shown are what this page last sent.'
      : 'This module doesn\'t answer over this port. Changes are applied but can\'t be read back; values shown are what this page last sent.'}));
  const byParent = {};
  for (const p of dev.params) if (!p.hidden) (byParent[p.parent] ??= []).push(p);
  const build = (parent, into) => {
    const rows = el('div', {class: 'rows'});
    for (const p of byParent[parent] || []) {
      if (p.type_name === 'folder') {
        const key = i.address + ':' + p.id;
        const d = el('details', {}, el('summary', {text: p.name}));
        d.open = openFolders.has(key);
        d.addEventListener('toggle', () => d.open ? openFolders.add(key) : openFolders.delete(key));
        build(p.id, d);
        rows.append(d);
      } else {
        const row = el('div', {class: 'row'}, el('div', {class: 'name', text: p.type_name === 'command' ? '' : p.name}), control(dev, p));
        if (p.note) row.append(el('div', {class: 'hint', text: p.note}));
        rows.append(row);
      }
    }
    into.append(rows);
  };
  if (dev.params.length) build(0, card); else card.append(el('div', {class: 'muted', text: 'Loading settings…'}));
  return card;
}

/* ---------------- page ---------------- */
function render() {
  const s = state;
  const port = $('#port'), baud = $('#baud'), via = $('#via');
  if (document.activeElement !== port) {
    const cur = port.value || s.port || s.default_port;
    port.replaceChildren(...s.ports.map(p => el('option', {value: p.device, text: `${p.device} – ${p.description}`})));
    if (cur) port.value = cur;
  }
  if (!baud.options.length) {
    s.bauds.forEach(b => baud.append(el('option', {value: b, text: b})));
    baud.value = 460800;
    via.onchange = e => baud.value = e.target.value === 'usb' ? 460800 : 400000;
  }
  if (s.connected) { port.value = s.port; baud.value = s.baud; via.value = s.via; }
  port.disabled = baud.disabled = via.disabled = s.connected;
  $('#connect').textContent = s.connected ? 'Disconnect' : 'Connect';
  $('#refresh').disabled = $('#bind').disabled = !s.connected;
  const c = $('#conn');
  c.textContent = s.connected ? `connected ${s.port} @ ${s.baud} (${s.via})` : 'disconnected';
  c.className = 'pill ' + (s.connected ? 'ok' : '');
  $('#busy').textContent = s.busy ? s.busy + (s.progress[1] ? ` ${s.progress[0]}/${s.progress[1]}` : '') + '…' : '';

  const st = s.status, t = s.telemetry;
  const stat = (v, l) => el('div', {class: 'stat'}, el('b', {text: v}), el('span', {text: l}));
  const fresh = t.age != null && t.age < 1.5;
  const linked = fresh && t.lq > 0;
  const v = (x, unit = '') => fresh && x != null ? x + unit : '–';
  $('#stats').replaceChildren(
    stat(s.connected ? (linked ? 'linked' : fresh ? 'no link' : 'no telemetry') : '–', 'receiver link'),
    stat(v(t.lq, ' %'), 'uplink LQ'),
    stat(v(t.rssi, ' dBm'), 'uplink RSSI'),
    stat(v(t.snr, ' dB'), 'uplink SNR'),
    stat(v(t.dl_lq, ' %'), 'downlink LQ'),
    stat(v(t.dl_rssi, ' dBm'), 'downlink RSSI'));
  $('#stats2').replaceChildren(
    stat(v(t.mode), 'flight mode'),
    stat(v(t.volt != null ? t.volt.toFixed(1) : null, ' V'), 'battery'),
    stat(fresh && t.roll != null ? `${t.roll}° / ${t.pitch}° / ${t.yaw}°` : '–', 'roll / pitch / yaw'),
    stat(s.frames ? s.frames.received : '–', 'frames received'));
  $('#start').disabled = !s.connected;
  if (st && st.message) $('#flags').replaceChildren(el('span', {class: 'pill warn', text: st.message}));
  else if (s.connected && !fresh) $('#flags').replaceChildren(el('span', {class: 'muted small',
      text: 'No telemetry. Over USB the TX must have backpack telemetry on (see docs/faq.md) and its radio started (Start radio link).'}));
  else $('#flags').replaceChildren();

  renderChannels(s);
  if (!editing) $('#devices').replaceChildren(...s.devices.map(renderDevice));
  $('#log').textContent = s.messages.slice().reverse().join('\n');
}
async function poll() {
  try { state = await (await fetch('/api/state')).json(); render(); } catch (e) { }
}
$('#connect').onclick = () => state && state.connected ? post('disconnect')
  : post('connect', {port: $('#port').value, baud: +$('#baud').value, via: $('#via').value});
$('#refresh').onclick = () => post('refresh');
$('#bind').onclick = () => post('bind');
$('#start').onclick = () => post('start');
buildChannels();
poll(); setInterval(poll, 400);
</script>
</body>
</html>
"""
