/* Field Dashboard – klien Autel Bridge API (aplikasi terpisah dari bridge) */
'use strict';
let BRIDGE = (localStorage.getItem('acc_bridge') || window.BRIDGE_URL || '').replace(/\/$/, '');
const $ = id => document.getElementById(id);
const S = {
  token: sessionStorage.getItem('acc_token'), me: null, sel: null,
  devices: {}, osd: {}, progress: {}, live: {}, controllers: {}, drc: {}, broker: false,
  logN: 0, alertsActive: [], missions: [], mission: null, wps: [],
};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (v, d = 1) => (typeof v === 'number' && isFinite(v)) ? (+v.toFixed(d)).toString() : '–';
const tstr = t => t ? new Date(t * 1000).toLocaleString() : '–';
const hav = (a, b, c, d) => { const R = 6371000, r = Math.PI / 180, x = (c - a) * r, y = (d - b) * r;
  const h = Math.sin(x / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin(y / 2) ** 2; return 2 * R * Math.asin(Math.sqrt(h)); };

function toast(msg, kind = '') {
  const d = document.createElement('div'); d.className = 't ' + kind; d.textContent = msg;
  $('toast').appendChild(d); setTimeout(() => d.remove(), kind === 'bad' ? 8000 : 4000);
}

async function api(path, method = 'GET', body) {
  const r = await fetch(BRIDGE + path, { method, headers: { 'Content-Type': 'application/json', ...(S.token ? { Authorization: 'Bearer ' + S.token } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined });
  if (r.status === 401) { logout(); throw new Error('Sesi berakhir, silakan login lagi'); }
  const txt = await r.text(); let data; try { data = txt ? JSON.parse(txt) : null; } catch { data = txt; }
  if (!r.ok) { const d = data && data.detail; throw new Error(typeof d === 'string' ? d : (d && d.message) || JSON.stringify(d || data)); }
  return data;
}

// Kirim perintah ke remote terpilih + tampilkan hasil
async function cmd(path, body = {}, label = '') {
  if (!S.sel) { toast('Pilih remote dulu', 'warn'); return null; }
  try {
    const r = await api(`/api/v1/devices/${S.sel}${path}`, 'POST', body);
    if (r && r.timeout) toast(`${label || path}: remote tidak membalas`, 'warn');
    else if (r && r.result !== null && r.result !== undefined && r.result !== 0) toast(`${label || path}: ditolak, kode ${r.result}${r.result_text ? ' – ' + r.result_text : ''}`, 'bad');
    else if (label) toast(`${label}: OK`, 'ok');
    return r;
  } catch (e) { toast(`${label || path}: ${e.message}`, 'bad'); return null; }
}

// ================================================================ login
$('loginForm').onsubmit = async e => {
  e.preventDefault(); $('loginErr').textContent = '';
  BRIDGE = $('lb').value.trim().replace(/\/$/, ''); localStorage.setItem('acc_bridge', BRIDGE);
  try {
    const r = await api('/api/v1/auth/login', 'POST', { username: $('lu').value, password: $('lp').value });
    S.token = r.token; sessionStorage.setItem('acc_token', r.token); start();
  } catch (err) { $('loginErr').textContent = err.message; }
};
function logout() { sessionStorage.removeItem('acc_token'); S.token = null; location.reload(); }
$('logoutBtn').onclick = logout;

async function start() {
  try { S.me = await api('/api/v1/auth/me'); } catch { $('loginView').hidden = false; return; }
  $('loginView').hidden = true; $('appView').hidden = false;
  $('who').textContent = `${S.me.name} (${S.me.role})`;
  $('bridgeInfo').textContent = BRIDGE.replace(/^https?:\/\//, '');
  ['docsLink', 'docsLink2'].forEach(id => { if ($(id)) $(id).href = BRIDGE + '/api/docs'; });
  document.querySelectorAll('[data-role=admin]').forEach(el => el.hidden = S.me.role !== 'admin');
  if (S.me.role === 'viewer') document.querySelectorAll('.pilot-only').forEach(el => el.hidden = true);
  initMap(); connectWS(); pollDevices(); setInterval(pollDevices, 3000);
  loadActiveAlerts(); setInterval(loadActiveAlerts, 10000);
}

// ================================================================ nav
document.querySelectorAll('#nav a[data-view]').forEach(a => a.onclick = () => {
  document.querySelectorAll('#nav a').forEach(x => x.classList.remove('on')); a.classList.add('on');
  document.querySelectorAll('.view').forEach(v => v.hidden = true);
  $('view-' + a.dataset.view).hidden = false;
  ({ missions: openMissions, media: loadMedia, alerts: loadAlerts, audit: loadAudit, admin: loadAdmin })[a.dataset.view]?.();
  setTimeout(() => { map?.invalidateSize(); mmap?.invalidateSize(); }, 50);
});

// ================================================================ WebSocket
let ws, wsRetry = 0;
function connectWS() {
  ws = new WebSocket(`${BRIDGE.replace(/^http/, 'ws')}/api/v1/ws?token=${encodeURIComponent(S.token)}`);
  ws.onopen = () => { wsRetry = 0; pill('wsPill', 'live: tersambung', 'ok'); };
  ws.onclose = () => { pill('wsPill', 'live: terputus', 'bad'); setTimeout(connectWS, Math.min(10000, 1000 * ++wsRetry)); };
  ws.onmessage = ev => { try { onWS(JSON.parse(ev.data)); } catch (e) { console.error(e); } };
}
function pill(id, text, kind) { const el = $(id); el.textContent = text; el.className = 'pill ' + kind; }

function onWS(m) {
  switch (m.type) {
    case 'snapshot': {
      const d = m.data; S.broker = d.broker_connected; Object.assign(S.osd, d.osd); Object.assign(S.progress, d.progress);
      Object.assign(S.live, d.live); Object.assign(S.controllers, d.controllers); S.drc = d.drc || {}; Object.assign(S.routes, d.routes || {});
      for (const [g, i] of Object.entries(d.gateways)) S.devices[g] = { ...(S.devices[g] || {}), gateway_sn: g, drone_sn: i.drone_sn, online: i.online, last_seen: i.last_seen };
      renderAll(); break;
    }
    case 'broker': S.broker = m.connected; renderHeader(); break;
    case 'telemetry': S.osd[m.sn] = { data: m.data, t: m.t }; if (m.gateway) { S.devices[m.gateway] = { ...(S.devices[m.gateway] || {}), last_seen: m.t, online: true }; }
      if (m.gateway === S.sel || m.sn === selDrone()) renderTelemetry(); break;
    case 'device': S.devices[m.gateway] = { ...(S.devices[m.gateway] || {}), gateway_sn: m.gateway, drone_sn: m.info.drone_sn, online: true }; renderDevices(); break;
    case 'progress': S.progress[m.gateway] = { method: m.method, data: m.data, t: Date.now() / 1000 }; if (m.gateway === S.sel) renderTask(); if (m.method === 'flighttask_progress') loadRuns(); break;
    case 'live': S.live[m.gateway] = m.live; if (m.gateway === S.sel) renderVideo(); break;
    case 'controller': S.controllers[m.gateway] = m.controllers; if (m.gateway === S.sel) renderCtrl(); break;
    case 'drc':
      if (m.active === true) S.drc[m.gateway] = { owner: m.owner, latency_ms: null };
      if (m.active === false) delete S.drc[m.gateway];
      if (m.latency_ms !== undefined && S.drc[m.gateway]) S.drc[m.gateway].latency_ms = m.latency_ms;
      if (m.error) toast(`DRC ditolak (kode ${m.error})`, 'bad');
      if (m.invalid) toast('Joystick tidak berlaku: ' + JSON.stringify(m.invalid), 'warn');
      if (m.gateway === S.sel) renderDRC(); break;
    case 'alert': toast(`⚠ ${m.text}`, m.level === 2 ? 'bad' : 'warn'); loadActiveAlerts(); break;
    case 'alert_cleared': loadActiveAlerts(); break;
    case 'media': toast(`Media baru: ${m.file?.name || ''}`, 'ok'); break;
    case 'log': addLog([m.entry]); break;
    case 'detection': if (m.gateway === S.sel) renderDetection(m.data); break;
    case 'route': S.routes[m.gateway] = m.route; if (m.gateway === S.sel) renderRouteStatus(); break;
    case 'map_element': loadMarkers(); break;
  }
}

async function pollDevices() {
  try {
    const list = await api('/api/v1/devices');
    for (const d of list) { S.devices[d.gateway_sn] = d; if (d.controller) S.controllers[d.gateway_sn] = d.controller; if (d.live) S.live[d.gateway_sn] = d.live; if (d.route) S.routes[d.gateway_sn] = d.route; }
    const sys = await api('/api/v1/system'); S.broker = sys.broker_connected; S.sys = sys;
    renderAll();
  } catch (e) { /* diam */ }
}

// ================================================================ selectors
const selDev = () => S.devices[S.sel];
const selDrone = () => selDev()?.drone_sn;
const droneOsd = () => (S.osd[selDrone()] || {}).data || null;
function dronePos() { const o = droneOsd(); if (!o) return null; const la = o.latitude, lo = o.longitude;
  return (typeof la === 'number' && typeof lo === 'number' && !(la === 0 && lo === 0)) ? [la, lo] : null; }

// ================================================================ render
function renderAll() { renderHeader(); renderDevices(); renderTelemetry(); renderTask(); renderVideo(); renderCtrl(); renderDRC(); renderRouteStatus(); fillDeviceSelect(); }
function renderHeader() { pill('brokerPill', S.broker ? 'broker: terhubung' : 'broker: TERPUTUS', S.broker ? 'ok' : 'bad'); }

function renderDevices() {
  const list = Object.values(S.devices).filter(d => d.gateway_sn);
  if (!list.length) return;
  if (!S.sel || !S.devices[S.sel]) S.sel = (list.find(d => d.drone_sn && d.online) || list.find(d => d.drone_sn) || list[0]).gateway_sn;
  $('devList').innerHTML = list.map(d => {
    const on = d.online;
    return `<div class="dev ${d.gateway_sn === S.sel ? 'sel' : ''}" data-gw="${esc(d.gateway_sn)}">
      <div><b>${esc(d.gateway_sn)}</b> <span class="pill ${on ? 'ok' : 'warn'}">${on ? 'online' : 'diam'}</span></div>
      <div class="muted small-t">Drone: ${d.drone_sn ? esc(d.drone_sn) : '<span class="bad">belum terhubung</span>'}</div></div>`;
  }).join('');
  $('devList').querySelectorAll('.dev').forEach(el => el.onclick = () => { S.sel = el.dataset.gw; centered = false; trail.setLatLngs([]); renderAll(); });
  $('devList').classList.remove('muted');
}

let map, droneMarker, targetMarker, trail, planned, centered = false, routeLayer, routeLine, markerLayer, detLayer;
S.route = []; S.routes = {}; S.savedRoutes = [];
function initMap() {
  if (map) return;
  map = L.map('map').setView([-6.9147, 107.6098], 16);
  const sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, attribution: 'Esri' });
  const osm = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© OpenStreetMap' });
  sat.addTo(map); L.control.layers({ Satelit: sat, Jalan: osm }).addTo(map);
  trail = L.polyline([], { color: '#5b9cff', weight: 2 }).addTo(map);
  planned = L.polyline([], { color: '#f2b84b', weight: 3, dashArray: '6 6' }).addTo(map);
  routeLayer = L.layerGroup().addTo(map); routeLine = L.polyline([], { color: '#3ecf8e', weight: 3, dashArray: '4 6' }).addTo(map);
  markerLayer = L.layerGroup().addTo(map); detLayer = L.layerGroup().addTo(map);
  map.on('click', e => {
    const mode = $('clickMode').value, la = +e.latlng.lat.toFixed(7), lo = +e.latlng.lng.toFixed(7);
    if (mode === 'route') { const prev = S.route[S.route.length - 1]; S.route.push({ lat: la, lon: lo, height: prev ? prev.height : +$('tH').value || 30, speed: null, hover_s: null, photo: false, record: null }); renderRoute(); }
    else if (mode === 'marker') addMarker(la, lo);
    else setTarget(la, lo);
  });
  $('showMarkers').onchange = () => $('showMarkers').checked ? map.addLayer(markerLayer) : map.removeLayer(markerLayer);
  $('showDetections').onchange = () => $('showDetections').checked ? map.addLayer(detLayer) : map.removeLayer(detLayer);
  loadMarkers(); loadSavedRoutes();
  ['tLat', 'tLon'].forEach(id => $(id).onchange = () => { const la = +$('tLat').value, lo = +$('tLon').value; if (la && lo) setTarget(la, lo); });
}
function setTarget(lat, lon) {
  $('tLat').value = lat.toFixed(7); $('tLon').value = lon.toFixed(7);
  if (!targetMarker) targetMarker = L.marker([lat, lon], { draggable: true }).addTo(map).on('dragend', e => { const p = e.target.getLatLng(); setTarget(p.lat, p.lng); });
  else targetMarker.setLatLng([lat, lon]);
  updateDist();
}
function target() { const la = parseFloat($('tLat').value), lo = parseFloat($('tLon').value);
  return (isFinite(la) && isFinite(lo) && Math.abs(la) <= 90 && Math.abs(lo) <= 180 && !(la === 0 && lo === 0)) ? [la, lo] : null; }
function updateDist() { const p = dronePos(), t = target(); $('tDist').textContent = p && t ? `· ${Math.round(hav(p[0], p[1], t[0], t[1]))} m dari drone` : ''; }

function renderTelemetry() {
  const a = droneOsd() || {}, rc = (S.osd[S.sel] || {}).data || {}, t = (S.osd[selDrone()] || {}).t;
  if (!S.sel) return;
  const bat = a.battery?.capacity_percent ?? a.capacity_percent;
  $('telem').classList.remove('muted');
  $('telem').innerHTML = `<div>Update</div><div>${t ? Math.round(Date.now() / 1000 - t) + ' dtk lalu' : '–'}</div>
    <div>Lat / Lon</div><div>${fmt(a.latitude, 6)}, ${fmt(a.longitude, 6)}</div>
    <div>Ketinggian</div><div>${fmt(a.elevation)} m rel · ${fmt(a.height)} m abs</div>
    <div>Kecepatan</div><div>H ${fmt(a.horizontal_speed)} · V ${fmt(a.vertical_speed)} m/s</div>
    <div>Heading</div><div>${fmt(a.attitude_head)}°</div>
    <div>Baterai</div><div>drone ${bat ?? '–'}% · remote ${rc.capacity_percent ?? '–'}%</div>`;
  const cams = Object.keys(a).filter(k => /^\d+-\d+-\d+$/.test(k));
  if (cams.length && !$('payloadIndex').value) $('payloadIndex').value = cams[0];
  const p = dronePos();
  document.querySelectorAll('[data-act=takeoff],[data-act=flyto],[data-act=lookAt]').forEach(b => b.disabled = !p);
  if (p) {
    if (!droneMarker) droneMarker = L.marker(p, { icon: L.divIcon({ className: 'drone-icon', html: '<div id="arrow">➤</div>', iconSize: [22, 22], iconAnchor: [11, 11] }), zIndexOffset: 1000 }).addTo(map);
    else droneMarker.setLatLng(p);
    const ar = document.getElementById('arrow'); if (ar && typeof a.attitude_head === 'number') ar.style.transform = `rotate(${a.attitude_head - 90}deg)`;
    const pts = trail.getLatLngs(), last = pts[pts.length - 1];
    if (!last || hav(last.lat, last.lng, p[0], p[1]) > 1) trail.addLatLng(p);
    if (!centered) { map.setView(p, 18); centered = true; }
  }
  updateDist();
}

const ST = { wayline_progress: 'sedang terbang', wayline_ok: 'SAMPAI', wayline_failed: 'GAGAL', wayline_cancel: 'dibatalkan', task_ready: 'siap', task_finish: 'selesai',
  in_progress: 'berjalan', ok: 'SELESAI', failed: 'GAGAL', canceled: 'dibatalkan', paused: 'dijeda', sent: 'terkirim', pending: 'mulai', partially_done: 'sebagian', rejected: 'ditolak', timeout: 'timeout' };
function renderTask() {
  const pr = S.progress[S.sel]; if (!pr) { $('taskBox').textContent = '–'; return; }
  const x = pr.data || {};
  if (pr.method === 'flighttask_progress') {
    const o = x.output || {}, pg = o.progress || {}, ext = o.ext || {};
    $('taskBox').innerHTML = `<b>Misi</b>: ${esc(ST[o.status] || o.status)} · waypoint ${ext.current_waypoint_index ?? '–'} · langkah ${pg.current_step ?? '–'} (${pg.percent ?? 0}%)${x.result ? ` · <span class="bad">kode ${x.result}</span>` : ''}`;
  } else {
    const name = pr.method === 'takeoff_to_point_progress' ? 'Takeoff' : 'Flyto';
    $('taskBox').innerHTML = `<b>${name}</b>: ${esc(ST[x.status] || x.status)} · sisa ${fmt(x.remaining_distance)} m · ±${fmt(x.remaining_time, 0)} dtk${x.result ? ` · <span class="bad">kode ${x.result}</span>` : ''}`;
    if (Array.isArray(x.planned_path_points)) planned.setLatLngs(x.planned_path_points.map(q => [q.latitude, q.longitude]));
  }
}

let playerSrc = '';
function renderVideo() {
  const l = S.live[S.sel], d = selDrone();
  const urls = l?.urls || (d && S.sys ? { hls_player: `${S.sys.video.hls}/${d}`, webrtc_player: `${S.sys.video.webrtc}/${d}`, rtsp: `${S.sys.video.rtsp}/${d}` } : null);
  if (!urls) return;
  if (playerSrc !== urls.webrtc_player) { $('player').src = urls.webrtc_player; playerSrc = urls.webrtc_player; }
  $('streamLinks').innerHTML = `${l ? '<span class="ok">● live</span> ' + esc(l.lens) : 'tidak live'} · <a href="${esc(urls.webrtc_player)}" target="_blank">WebRTC</a> · <a href="${esc(urls.hls_player)}" target="_blank">HLS</a> · RTSP <code>${esc(urls.rtsp)}</code>`;
}
function renderCtrl() {
  const c = S.controllers[S.sel] || {};
  $('ctrlInfo').textContent = c.flight ? `kendali terbang: ${c.flight}` : 'kendali terbang: belum diambil';
}
function renderDRC() {
  const d = S.drc[S.sel];
  $('drcInfo').innerHTML = d ? `<span class="ok">aktif</span> oleh ${esc(d.owner)}${d.latency_ms != null ? ` · latensi ${d.latency_ms} ms` : ''}` : 'nonaktif';
}

// ================================================================ actions
function flightCheck() {
  const p = dronePos(); if (!p) { toast('GPS drone belum valid', 'warn'); return null; }
  const t = target(); if (!t) { toast('Klik titik target di peta', 'warn'); return null; }
  const h = +$('tH').value, s = +$('tS').value, dist = hav(p[0], p[1], t[0], t[1]);
  const lim = S.sys?.limits || {};
  if (lim.max_height && h > lim.max_height) { toast(`Tinggi maks ${lim.max_height} m`, 'warn'); return null; }
  if (lim.max_distance && dist > lim.max_distance) { toast(`Target ${Math.round(dist)} m, batas ${lim.max_distance} m`, 'warn'); return null; }
  return { lat: t[0], lon: t[1], height: h, speed: s, dist };
}
async function grab(path, label) {
  let r = await cmd(path, { takeover: false, payload_index: $('payloadIndex').value || null }, label);
  return r;
}
async function ctrlConflict(fn) {
  try { return await fn(false); } catch (e) {
    if (/dipegang oleh/.test(e.message) && confirm(e.message + '\n\nAmbil alih kendali?')) return fn(true);
    toast(e.message, 'bad');
  }
}
async function flightCmd(path, body, label) {
  return ctrlConflict(async takeover => {
    const r = await api(`/api/v1/devices/${S.sel}${path}`, 'POST', { ...body, takeover });
    if (r.timeout) toast(`${label}: remote tidak membalas`, 'warn');
    else if (r.result) toast(`${label}: ditolak, kode ${r.result}${r.result_text ? ' – ' + r.result_text : ''}`, 'bad'); else toast(`${label}: OK`, 'ok');
    return r;
  });
}
const pidx = () => ({ payload_index: $('payloadIndex').value || null });
const ACTS = {
  grab: () => flightCmd('/authority/flight', {}, 'Ambil kendali'),
  takeoff: () => { const c = flightCheck(); if (!c) return;
    if (confirm(`TAKEOFF OTOMATIS\n\nKe ${c.lat.toFixed(6)}, ${c.lon.toFixed(6)}\nTinggi ${c.height} m · kecepatan ${c.speed} m/s · jarak ±${Math.round(c.dist)} m\n\nArea sekitar drone kosong dan pilot siap mengambil alih?`))
      flightCmd('/takeoff', c, 'Takeoff'); },
  flyto: () => { const c = flightCheck(); if (!c) return;
    if (confirm(`TERBANG KE TITIK\n\n${c.lat.toFixed(6)}, ${c.lon.toFixed(6)} · tinggi ${c.height} m · ${c.speed} m/s · ±${Math.round(c.dist)} m\nLanjutkan?`))
      flightCmd('/flyto', c, 'Flyto'); },
  stop: () => cmd('/flyto/stop', {}, 'STOP'),
  rth: () => { if (confirm('Pulang ke titik home (RTH)?')) cmd('/rth', {}, 'RTH'); },
  rthcancel: () => flightCmd('/rth/cancel', {}, 'Batal RTH'),
  liveStart: async () => { const r = await cmd('/live/start', { lens: $('lens').value, quality: +$('quality').value }, 'Live'); if (r?.urls) { S.live[S.sel] = { urls: r.urls, lens: $('lens').value }; playerSrc = ''; renderVideo(); } },
  liveLens: () => cmd('/live/lens', { lens: $('lens').value }, 'Lensa'),
  liveStop: () => cmd('/live/stop', {}, 'Stop live'),
  grabPayload: () => cmd('/authority/payload', { ...pidx(), takeover: false }, 'Kendali kamera'),
  zoomSet: () => cmd('/camera/zoom', { ...pidx(), factor: +$('zoomF').value, camera_type: 'zoom' }, 'Zoom'),
  gCenter: () => cmd('/gimbal/reset', { ...pidx(), mode: 'center' }),
  gDownReset: () => cmd('/gimbal/reset', { ...pidx(), mode: 'down' }),
  lookAt: () => { const t = target(); if (!t) return toast('Pilih target', 'warn'); cmd('/camera/look-at', { lat: t[0], lon: t[1], height: 2 }, 'Lihat target'); },
  photo: () => cmd('/camera/photo', pidx(), 'Foto'),
  recStart: () => cmd('/camera/record/start', pidx(), 'Rekam'),
  recStop: () => cmd('/camera/record/stop', pidx(), 'Stop rekam'),
  modePhoto: () => cmd('/camera/mode', { ...pidx(), mode: 'photo' }, 'Mode foto'),
  modeVideo: () => cmd('/camera/mode', { ...pidx(), mode: 'video' }, 'Mode video'),
  storage: () => { const lenses = [...document.querySelectorAll('.stLens:checked')].map(x => x.value); if (!lenses.length) return toast('Pilih minimal satu lensa', 'warn');
    cmd('/camera/storage/photo', { ...pidx(), lenses }, 'Lensa foto'); cmd('/camera/storage/video', { ...pidx(), lenses }, 'Lensa video'); },
  aiStart: async () => { const r = await cmd('/ai/start', { lens: $('aiLens').value }, 'AI'); if (r && r.result === 0) $('aiInfo').innerHTML = '<span class="ok">aktif</span>'; },
  aiStop: async () => { const r = await cmd('/ai/stop', {}, 'AI mati'); if (r && r.result === 0) { $('aiInfo').textContent = 'mati'; detLayer.clearLayers(); } },
  drcEnter: () => { if (confirm('Aktifkan joystick (DRC)?\nDrone harus sudah terbang. Lepas semua tombol = drone berhenti.')) flightCmd('/drc/enter', { osd_hz: 10 }, 'DRC'); },
  drcExit: () => cmd('/drc/exit', {}, 'DRC nonaktif'),
  drcStop: () => cmd('/drc/emergency-stop', {}, 'Berhenti darurat'),
};
document.querySelectorAll('[data-act]').forEach(b => b.onclick = () => ACTS[b.dataset.act]?.());

const HOLD = {
  zoomIn: [() => cmd('/camera/zoom/continuous', { ...pidx(), action: 'in' }), () => cmd('/camera/zoom/continuous', { ...pidx(), action: 'stop' })],
  zoomOut: [() => cmd('/camera/zoom/continuous', { ...pidx(), action: 'out' }), () => cmd('/camera/zoom/continuous', { ...pidx(), action: 'stop' })],
  gUp: [() => cmd('/gimbal/move', { ...pidx(), pitch_speed: 15 }), () => cmd('/gimbal/move', { ...pidx(), pitch_speed: 0 })],
  gDown: [() => cmd('/gimbal/move', { ...pidx(), pitch_speed: -15 }), () => cmd('/gimbal/move', { ...pidx(), pitch_speed: 0 })],
};
document.querySelectorAll('[data-hold]').forEach(b => {
  let on = false; const [down, up] = HOLD[b.dataset.hold];
  const start = e => { e.preventDefault(); if (!on) { on = true; down(); } };
  const end = () => { if (on) { on = false; up(); } };
  b.addEventListener('pointerdown', start); b.addEventListener('pointerup', end); b.addEventListener('pointerleave', end);
});

document.addEventListener('keydown', e => {
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
  if (S.drc[S.sel] && STICK_KEYS[e.code]) { e.preventDefault(); keys.add(e.code); return; }
  if ((e.code === 'Space' || e.code === 'Escape') && !$('view-ops').hidden && S.me?.role !== 'viewer') { e.preventDefault(); ACTS.stop(); }
});
document.addEventListener('keyup', e => keys.delete(e.code));

// ================================================================ DRC stick loop
const STICK_KEYS = { KeyW: 'x+', KeyS: 'x-', KeyD: 'y+', KeyA: 'y-', KeyR: 'h+', KeyF: 'h-', KeyE: 'w+', KeyQ: 'w-', ArrowUp: 'x+', ArrowDown: 'x-', ArrowRight: 'y+', ArrowLeft: 'y-' };
const keys = new Set(), padDirs = new Set();
document.querySelectorAll('[data-stick]').forEach(b => {
  const on = e => { e.preventDefault(); padDirs.add(b.dataset.stick); b.classList.add('active'); };
  const off = () => { padDirs.delete(b.dataset.stick); b.classList.remove('active'); };
  b.addEventListener('pointerdown', on); b.addEventListener('pointerup', off); b.addEventListener('pointerleave', off);
});
$('drcSpeed').oninput = () => $('drcSpeedV').textContent = $('drcSpeed').value;
let lastNonZero = false;
setInterval(() => {
  const d = S.drc[S.sel]; if (!d || d.owner !== S.me?.name || !ws || ws.readyState !== 1) return;
  const v = +$('drcSpeed').value, st = { x: 0, y: 0, h: 0, w: 0 };
  const dirs = new Set([...padDirs, ...[...keys].map(k => STICK_KEYS[k])]);
  if (dirs.has('x+')) st.x += v; if (dirs.has('x-')) st.x -= v; if (dirs.has('y+')) st.y += v; if (dirs.has('y-')) st.y -= v;
  if (dirs.has('h+')) st.h += Math.min(v, 4); if (dirs.has('h-')) st.h -= Math.min(v, 3); if (dirs.has('w+')) st.w += 30; if (dirs.has('w-')) st.w -= 30;
  const gp = navigator.getGamepads ? [...navigator.getGamepads()].find(Boolean) : null;
  if (gp) { const dz = a => Math.abs(a) < 0.12 ? 0 : a;
    st.w += dz(gp.axes[0]) * 60; st.h += -dz(gp.axes[1]) * Math.min(v, 4); st.y += dz(gp.axes[2] ?? 0) * v; st.x += -dz(gp.axes[3] ?? 0) * v; }
  const nz = st.x || st.y || st.h || st.w;
  if (nz || lastNonZero) ws.send(JSON.stringify({ type: 'drc_stick', gateway: S.sel, ...st }));
  lastNonZero = !!nz;
  $('stickView').textContent = `${fmt(st.x)} · ${fmt(st.y)} · ${fmt(st.h)} · ${fmt(st.w, 0)}`;
}, 100);

// ================================================================ rute multi-titik
function renderRoute() {
  routeLayer.clearLayers();
  S.route.forEach((w, i) => L.marker([w.lat, w.lon], { draggable: true, icon: L.divIcon({ className: '', html: `<div class="wp-icon" style="background:#3ecf8e">${i + 1}</div>`, iconSize: [22, 22], iconAnchor: [11, 11] }) })
    .on('dragend', e => { const p = e.target.getLatLng(); w.lat = +p.lat.toFixed(7); w.lon = +p.lng.toFixed(7); renderRoute(); }).addTo(routeLayer));
  routeLine.setLatLngs(S.route.map(w => [w.lat, w.lon]));
  const num = (i, k, v) => `<input type="number" data-i="${i}" data-k="${k}" value="${v ?? ''}">`;
  $('rtTable').querySelector('tbody').innerHTML = S.route.map((w, i) => `<tr><td>${i + 1}</td><td class="small-t">${w.lat.toFixed(6)}</td><td class="small-t">${w.lon.toFixed(6)}</td>
    <td>${num(i, 'height', w.height)}</td><td>${num(i, 'speed', w.speed)}</td><td>${num(i, 'hover_s', w.hover_s)}</td>
    <td><input type="checkbox" data-i="${i}" data-k="photo" ${w.photo ? 'checked' : ''}></td>
    <td><select data-i="${i}" data-k="record"><option value="">–</option><option value="start" ${w.record === 'start' ? 'selected' : ''}>mulai</option><option value="stop" ${w.record === 'stop' ? 'selected' : ''}>stop</option></select></td>
    <td><button class="small" data-rdel="${i}">✕</button></td></tr>`).join('') || '<tr><td colspan=9 class="muted">Pilih "Tambah titik rute" lalu klik peta.</td></tr>';
  $('rtTable').querySelectorAll('[data-k]').forEach(el => el.onchange = () => { const w = S.route[+el.dataset.i], k = el.dataset.k;
    w[k] = el.type === 'checkbox' ? el.checked : el.tagName === 'SELECT' ? (el.value || null) : (el.value === '' ? null : +el.value); if (k === 'height' && w.height == null) w.height = 30; });
  $('rtTable').querySelectorAll('[data-rdel]').forEach(b => b.onclick = () => { S.route.splice(+b.dataset.rdel, 1); renderRoute(); });
}
function renderRouteStatus() {
  const r = S.routes[S.sel]; if (!r) { $('routeInfo').textContent = '–'; return; }
  const cls = { running: 'ok', paused: 'warn', failed: 'bad', stopped: 'muted', done: 'ok' }[r.status] || '';
  $('routeInfo').innerHTML = `<span class="${cls}">${esc(r.status)}</span> · ${esc(r.message)} · titik ${Math.min(r.index + 1, r.total)}/${r.total}${r.loops !== 1 ? ` · putaran ${r.loop}` : ''}`;
}
$('rtStart').onclick = async () => {
  if (S.route.length < 1) return toast('Tambahkan titik rute dulu', 'warn');
  const body = { name: 'Rute dashboard', points: S.route, speed: +$('rtSpeed').value, finish: $('rtFinish').value, loops: +$('rtLoops').value, takeoff_first: $('rtTakeoff').checked };
  if (!confirm(`JALANKAN RUTE ${S.route.length} titik\n${body.takeoff_first ? 'Takeoff otomatis ke titik pertama.\n' : 'Drone harus sudah di udara.\n'}Akhir: ${body.finish}${body.finish === 'loop' ? ` (${body.loops || '∞'} putaran)` : ''}\n\nPilot siap mengambil alih?`)) return;
  const r = await ctrlConflict(async takeover => api(`/api/v1/devices/${S.sel}/route`, 'POST', { ...body, takeover }));
  if (r?.ok) { S.routes[S.sel] = r.route; renderRouteStatus(); toast(`Rute dimulai (${r.length_m} m)`, 'ok'); }
};
const rtCtl = a => async () => { try { const r = await api(`/api/v1/devices/${S.sel}/route/${a}`, 'POST'); S.routes[S.sel] = r.route; renderRouteStatus(); } catch (e) { toast(e.message, 'bad'); } };
$('rtPause').onclick = rtCtl('pause'); $('rtResume').onclick = rtCtl('resume'); $('rtStop').onclick = rtCtl('stop');
$('rtClear').onclick = () => { S.route = []; renderRoute(); };
async function loadSavedRoutes() {
  try { S.savedRoutes = await api('/api/v1/routes');
    $('rtSaved').innerHTML = '<option value="">– rute tersimpan –</option>' + S.savedRoutes.map(r => `<option value="${r.id}">${esc(r.name)} (${r.points.length} titik)</option>`).join(''); } catch {}
}
$('rtLoad').onclick = () => { const r = S.savedRoutes.find(x => x.id === +$('rtSaved').value); if (!r) return;
  S.route = JSON.parse(JSON.stringify(r.points)); $('rtSpeed').value = r.settings.speed || 5; $('rtFinish').value = r.settings.finish || 'hover'; $('rtLoops').value = r.settings.loops ?? 1; renderRoute();
  if (S.route.length) map.fitBounds(S.route.map(w => [w.lat, w.lon]), { padding: [40, 40] }); };
$('rtSave').onclick = async () => { if (!S.route.length) return toast('Rute kosong', 'warn'); const name = prompt('Nama rute:'); if (!name) return;
  try { await api('/api/v1/routes', 'POST', { name, points: S.route, speed: +$('rtSpeed').value, finish: $('rtFinish').value, loops: +$('rtLoops').value }); toast('Rute tersimpan', 'ok'); loadSavedRoutes(); } catch (e) { toast(e.message, 'bad'); } };
$('rtDel').onclick = async () => { const id = +$('rtSaved').value; if (!id || !confirm('Hapus rute tersimpan ini?')) return; await api(`/api/v1/routes/${id}`, 'DELETE'); loadSavedRoutes(); };

// ================================================================ marker bersama (map elements)
async function loadMarkers() {
  try {
    const groups = await api('/api/v1/map/groups'); markerLayer.clearLayers();
    for (const g of groups) for (const el of g.elements) {
      const geom = el.resource?.content?.geometry; if (!geom) continue;
      const color = el.resource?.content?.properties?.color || (g.type === 2 ? '#19BE6B' : '#E23C39');
      const popup = `<b>${esc(el.name)}</b><br><span class="small-t">${esc(g.name)} · oleh ${esc(el.created_by || el.resource?.user_name || '')}</span><br>${esc(el.description || '')}` +
        (S.me.role !== 'viewer' ? `<br><button class="small" onclick="delMarker('${el.id}')">Hapus</button> <button class="small" onclick="markerTarget(${geom.type === 'Point' ? geom.coordinates[1] + ',' + geom.coordinates[0] : 'null,null'})">Jadikan target</button>` : '');
      if (geom.type === 'Point') L.circleMarker([geom.coordinates[1], geom.coordinates[0]], { radius: 8, color: '#000', weight: 2, fillColor: color, fillOpacity: .9 }).bindPopup(popup).addTo(markerLayer);
      else if (geom.type === 'LineString') L.polyline(geom.coordinates.map(c => [c[1], c[0]]), { color }).bindPopup(popup).addTo(markerLayer);
      else if (geom.type === 'Polygon') L.polygon(geom.coordinates[0].map(c => [c[1], c[0]]), { color }).bindPopup(popup).addTo(markerLayer);
    }
  } catch {}
}
async function addMarker(lat, lon) {
  const name = prompt('Nama marker (terlihat juga oleh pilot di app remote):'); if (!name) return;
  try { await api('/api/v1/map/elements', 'POST', { name, lat, lon }); toast('Marker dibuat', 'ok'); loadMarkers(); } catch (e) { toast(e.message, 'bad'); }
}
window.delMarker = async id => { if (!confirm('Hapus marker?')) return; try { await api(`/api/v1/map/elements/${id}`, 'DELETE'); loadMarkers(); } catch (e) { toast(e.message, 'bad'); } };
window.markerTarget = (lat, lon) => { if (lat != null) { setTarget(lat, lon); $('clickMode').value = 'target'; map.closePopup(); } };

// ================================================================ AI deteksi
const CLS = { 1: 'UAV', 2: 'orang', 11: 'hewan', 12: 'kapal', 13: 'mobil kecil', 15: 'pesepeda', 16: 'mobil besar', 35: 'asap', 36: 'api' };
function renderDetection(d) {
  if (!d) return; const objs = d.objs || [];
  $('aiInfo').innerHTML = `<span class="ok">aktif</span> · ${objs.length} objek`;
  $('aiList').innerHTML = objs.length ? objs.map(o => `<div>• ${esc(CLS[o.cls_id] || 'kelas ' + o.cls_id)} <span class="muted">#${esc(o.tracker_id)}</span>${o.pos ? ` · ${fmt(o.pos.lat, 6)}, ${fmt(o.pos.lng, 6)}` : ''}</div>`).join('') : 'Tidak ada objek.';
  detLayer.clearLayers();
  for (const o of objs) if (o.pos && o.pos.lat) L.circleMarker([o.pos.lat, o.pos.lng], { radius: 10, color: '#ef5a5a', weight: 3, fillOpacity: 0 }).bindTooltip(CLS[o.cls_id] || 'kelas ' + o.cls_id).addTo(detLayer);
}

// ================================================================ log
function addLog(entries) {
  const f = $('logFilter').value.toLowerCase(), box = $('log');
  for (const e of entries) {
    if (f && !`${e.method || ''} ${e.topic}`.toLowerCase().includes(f)) continue;
    const res = e.payload?.data?.result !== undefined ? ` · result=${e.payload.data.result}` : '';
    const d = document.createElement('div'); d.className = 'le';
    d.innerHTML = `<span class="muted">${new Date(e.t * 1000).toLocaleTimeString()}</span> <span class="${e.dir}">${e.dir === 'in' ? '⬇' : e.dir === 'out' ? '⬆' : '•'}</span> <b>${esc(e.method || '-')}</b>${res} <span class="muted">${esc(e.topic)}</span><pre></pre>`;
    d.querySelector('pre').textContent = JSON.stringify(e.payload, null, 2);
    d.onclick = () => d.classList.toggle('open'); box.prepend(d);
  }
  while (box.children.length > 400) box.lastChild.remove();
}
$('logClear').onclick = () => $('log').innerHTML = '';

// ================================================================ alerts
async function loadActiveAlerts() {
  try {
    const a = await api('/api/v1/alerts?active=true&limit=50');
    $('alertBadge').hidden = !a.length; $('alertBadge').textContent = a.length;
    const mine = a.filter(x => !S.sel || x.gateway === S.sel);
    $('activeAlerts').innerHTML = mine.length ? mine.map(x => `<div class="lvl${x.level}">• ${esc(x.text)}</div>`).join('') : 'Tidak ada.';
  } catch {}
}
async function loadAlerts() {
  const a = await api(`/api/v1/alerts?limit=300${$('alertActive').checked ? '&active=true' : ''}`);
  $('alertTable').querySelector('tbody').innerHTML = a.map(x => `<tr><td>${tstr(x.ts)}</td><td class="lvl${x.level}">${esc(x.level_text)}</td><td>${esc(x.text)}</td><td><code>${esc(x.code)}</code></td><td>${esc(x.device_type)}</td><td>${esc(x.gateway)}</td><td>${x.cleared ? 'teratasi ' + tstr(x.cleared) : '<b class="warn">aktif</b>'}</td></tr>`).join('') || '<tr><td colspan=7 class="muted">Belum ada peringatan.</td></tr>';
}
$('alertRefresh').onclick = loadAlerts; $('alertActive').onchange = loadAlerts;

// ================================================================ media
async function loadMedia() {
  const m = await api('/api/v1/media?limit=300');
  $('mediaTable').querySelector('tbody').innerHTML = m.map(x => {
    const md = x.metadata || {}, sp = md.shoot_position || {};
    return `<tr><td>${tstr(x.ts)}</td><td>${esc(x.name)}</td><td>${esc(x.gateway)}</td><td class="small-t">${esc((x.flight_id || '').slice(0, 8))}</td>
      <td>${sp.lat ? fmt(sp.lat, 6) + ', ' + fmt(sp.lng, 6) : '–'}</td><td>${fmt(md.relative_altitude)} m</td>
      <td><button class="small" data-dl="${x.id}">Unduh</button></td></tr>`;
  }).join('') || '<tr><td colspan=7 class="muted">Belum ada media.</td></tr>';
  $('mediaTable').querySelectorAll('[data-dl]').forEach(b => b.onclick = async () => {
    try { const r = await api(`/api/v1/media/${b.dataset.dl}/url`); window.open(r.url, '_blank'); } catch (e) { toast(e.message, 'bad'); } });
}
$('mediaRefresh').onclick = loadMedia;

// ================================================================ audit
async function loadAudit() {
  const qs = new URLSearchParams({ limit: 300 });
  if ($('auActor').value) qs.set('actor', $('auActor').value); if ($('auAction').value) qs.set('action', $('auAction').value); if ($('auTarget').value) qs.set('target', $('auTarget').value);
  const a = await api('/api/v1/audit?' + qs);
  $('auditTable').querySelector('tbody').innerHTML = a.map(x => `<tr><td>${tstr(x.ts)}</td><td>${esc(x.actor)}</td><td><b>${esc(x.action)}</b></td><td>${esc(x.target)}</td><td>${esc(x.result)}</td><td class="small-t"><code>${esc(typeof x.detail === 'string' ? x.detail : JSON.stringify(x.detail))}</code></td><td>${esc(x.ip)}</td></tr>`).join('');
}
$('auSearch').onclick = loadAudit;

// ================================================================ admin
async function loadAdmin() {
  const u = await api('/api/v1/users');
  $('userTable').querySelector('tbody').innerHTML = u.map(x => `<tr><td>${esc(x.username)}</td><td>${esc(x.full_name)}</td>
    <td><select data-uid="${x.id}" data-f="role">${['viewer', 'pilot', 'admin'].map(r => `<option ${r === x.role ? 'selected' : ''}>${r}</option>`).join('')}</select></td>
    <td><input type="checkbox" data-uid="${x.id}" data-f="active" ${x.active ? 'checked' : ''}></td>
    <td><button class="small" data-pw="${x.id}">Reset password</button></td></tr>`).join('');
  $('userTable').querySelectorAll('[data-f]').forEach(el => el.onchange = async () => {
    const body = el.dataset.f === 'role' ? { role: el.value } : { active: el.checked };
    try { await api(`/api/v1/users/${el.dataset.uid}`, 'PATCH', body); toast('Tersimpan', 'ok'); } catch (e) { toast(e.message, 'bad'); } });
  $('userTable').querySelectorAll('[data-pw]').forEach(b => b.onclick = async () => {
    const pw = prompt('Password baru (min 8 karakter):'); if (!pw) return;
    try { await api(`/api/v1/users/${b.dataset.pw}`, 'PATCH', { password: pw }); toast('Password diganti', 'ok'); } catch (e) { toast(e.message, 'bad'); } });
  const k = await api('/api/v1/api-keys');
  $('keyTable').querySelector('tbody').innerHTML = k.map(x => `<tr><td>${esc(x.name)}</td><td><code>${esc(x.prefix)}…</code></td><td>${esc(x.role)}</td><td>${tstr(x.last_used)}</td>
    <td>${x.active ? '<span class="ok">aktif</span>' : '<span class="muted">dicabut</span>'}</td><td>${x.active ? `<button class="small danger" data-rk="${x.id}">Cabut</button>` : ''}</td></tr>`).join('');
  $('keyTable').querySelectorAll('[data-rk]').forEach(b => b.onclick = async () => {
    if (!confirm('Cabut API key ini? Sistem yang memakainya akan langsung ditolak.')) return;
    await api(`/api/v1/api-keys/${b.dataset.rk}`, 'DELETE'); loadAdmin(); });
}
$('userForm').onsubmit = async e => { e.preventDefault();
  try { await api('/api/v1/users', 'POST', { username: $('nuName').value, full_name: $('nuFull').value, password: $('nuPass').value, role: $('nuRole').value });
    e.target.reset(); toast('Pengguna ditambahkan', 'ok'); loadAdmin(); } catch (err) { toast(err.message, 'bad'); } };
$('keyForm').onsubmit = async e => { e.preventDefault();
  try { const r = await api('/api/v1/api-keys', 'POST', { name: $('nkName').value, role: $('nkRole').value });
    $('newKey').hidden = false; $('newKey').innerHTML = `<b>Simpan key ini sekarang. Key tidak akan ditampilkan lagi.</b><br><code>${esc(r.key)}</code>`;
    e.target.reset(); loadAdmin(); } catch (err) { toast(err.message, 'bad'); } };

// ================================================================ missions
let mmap, wpLayer, wpLine;
function initMMap() {
  if (mmap) return;
  mmap = L.map('mmap').setView(dronePos() || [-6.9147, 107.6098], 17);
  const sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, attribution: 'Esri' });
  const osm = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© OpenStreetMap' });
  sat.addTo(mmap); L.control.layers({ Satelit: sat, Jalan: osm }).addTo(mmap);
  wpLayer = L.layerGroup().addTo(mmap); wpLine = L.polyline([], { color: '#f2b84b', weight: 3 }).addTo(mmap);
  mmap.on('click', e => { if (S.me.role === 'viewer') return;
    const prev = S.wps[S.wps.length - 1];
    S.wps.push({ lat: +e.latlng.lat.toFixed(7), lon: +e.latlng.lng.toFixed(7), height: prev ? prev.height : 30, speed: null, hover_s: null, gimbal_pitch: null, photo: false, record: null });
    renderWps(); });
}
async function openMissions() {
  initMMap(); fillDeviceSelect();
  S.missions = await api('/api/v1/missions');
  $('mList').innerHTML = S.missions.map(m => `<div class="mitem ${S.mission?.id === m.id ? 'sel' : ''}" data-mid="${m.id}"><b>${esc(m.name)}</b><div class="muted small-t">${m.waypoints.length} waypoint · ${tstr(m.updated)}</div></div>`).join('') || '<p class="muted">Belum ada misi.</p>';
  $('mList').querySelectorAll('.mitem').forEach(el => el.onclick = () => loadMission(S.missions.find(m => m.id === +el.dataset.mid)));
  loadRuns();
  if (!S.mission && !S.wps.length) newMission();
}
function newMission() { S.mission = null; S.wps = []; $('mName').value = ''; $('mTitle').textContent = '(baru)'; setSettings({}); renderWps(); }
$('mNew').onclick = newMission;
function loadMission(m) {
  S.mission = m; S.wps = JSON.parse(JSON.stringify(m.waypoints)); $('mName').value = m.name; $('mTitle').textContent = `#${m.id}`;
  setSettings(m.settings); renderWps();
  if (S.wps.length) mmap.fitBounds(S.wps.map(w => [w.lat, w.lon]), { padding: [40, 40] });
  openMissionsListOnly();
}
function openMissionsListOnly() { document.querySelectorAll('.mitem').forEach(el => el.classList.toggle('sel', +el.dataset.mid === S.mission?.id)); }
const SET = { sSpeed: 'speed', sTrans: 'transitional_speed', sToH: 'takeoff_security_height', sRth: 'rth_altitude', sFinish: 'finish_action', sRcLost: 'rc_lost', sRcAct: 'rc_lost_action', sHeading: 'heading_mode' };
const SET_DEF = { speed: 5, transitional_speed: 8, takeoff_security_height: 20, rth_altitude: 60, finish_action: 'goHome', rc_lost: 'goContinue', rc_lost_action: 'goBack', heading_mode: 'followWayline' };
function setSettings(s) { for (const [id, k] of Object.entries(SET)) $(id).value = s[k] ?? SET_DEF[k]; }
function getSettings() { const s = { fly_to_wayline_mode: 'safely' }; for (const [id, k] of Object.entries(SET)) s[k] = $(id).type === 'number' ? +$(id).value : $(id).value; return s; }
function renderWps() {
  wpLayer.clearLayers();
  S.wps.forEach((w, i) => {
    L.marker([w.lat, w.lon], { draggable: S.me.role !== 'viewer', icon: L.divIcon({ className: '', html: `<div class="wp-icon">${i + 1}</div>`, iconSize: [22, 22], iconAnchor: [11, 11] }) })
      .on('dragend', e => { const p = e.target.getLatLng(); w.lat = +p.lat.toFixed(7); w.lon = +p.lng.toFixed(7); renderWps(); }).addTo(wpLayer);
  });
  wpLine.setLatLngs(S.wps.map(w => [w.lat, w.lon]));
  const num = (i, k, v, step = 1) => `<input type="number" step="${step}" data-i="${i}" data-k="${k}" value="${v ?? ''}">`;
  $('wpTable').querySelector('tbody').innerHTML = S.wps.map((w, i) => `<tr><td>${i + 1}</td><td class="small-t">${w.lat.toFixed(6)}</td><td class="small-t">${w.lon.toFixed(6)}</td>
    <td>${num(i, 'height', w.height)}</td><td>${num(i, 'speed', w.speed)}</td><td>${num(i, 'hover_s', w.hover_s)}</td><td>${num(i, 'gimbal_pitch', w.gimbal_pitch)}</td>
    <td><input type="checkbox" data-i="${i}" data-k="photo" ${w.photo ? 'checked' : ''}></td>
    <td><select data-i="${i}" data-k="record"><option value="">–</option><option value="start" ${w.record === 'start' ? 'selected' : ''}>mulai</option><option value="stop" ${w.record === 'stop' ? 'selected' : ''}>stop</option></select></td>
    <td><button class="small" data-up="${i}">↑</button><button class="small" data-del="${i}">✕</button></td></tr>`).join('') || '<tr><td colspan=10 class="muted">Klik peta untuk menambah waypoint.</td></tr>';
  const tb = $('wpTable');
  tb.querySelectorAll('[data-k]').forEach(el => el.onchange = () => {
    const w = S.wps[+el.dataset.i], k = el.dataset.k;
    w[k] = el.type === 'checkbox' ? el.checked : el.tagName === 'SELECT' ? (el.value || null) : (el.value === '' ? null : +el.value);
    if (k === 'height' && w.height == null) w.height = 30; stats(); });
  tb.querySelectorAll('[data-del]').forEach(b => b.onclick = () => { S.wps.splice(+b.dataset.del, 1); renderWps(); });
  tb.querySelectorAll('[data-up]').forEach(b => b.onclick = () => { const i = +b.dataset.up; if (i > 0) { [S.wps[i - 1], S.wps[i]] = [S.wps[i], S.wps[i - 1]]; renderWps(); } });
  stats();
}
function stats() {
  let d = 0; for (let i = 1; i < S.wps.length; i++) d += hav(S.wps[i - 1].lat, S.wps[i - 1].lon, S.wps[i].lat, S.wps[i].lon);
  const sp = +$('sSpeed').value || 5, hover = S.wps.reduce((a, w) => a + (w.hover_s || 0), 0);
  $('mStats').textContent = S.wps.length ? `${S.wps.length} waypoint · panjang rute ${Math.round(d)} m · estimasi ±${Math.round((d / sp + hover) / 60 * 10) / 10} menit (tanpa takeoff/RTH) · foto di ${S.wps.filter(w => w.photo).length} titik` : '';
}
$('mSave').onclick = async () => {
  const body = { name: $('mName').value.trim() || 'Misi tanpa nama', waypoints: S.wps, settings: getSettings() };
  try {
    const m = S.mission ? await api(`/api/v1/missions/${S.mission.id}`, 'PUT', body) : await api('/api/v1/missions', 'POST', body);
    S.mission = m; toast('Misi tersimpan', 'ok'); openMissions(); $('mTitle').textContent = `#${m.id}`;
  } catch (e) { toast(e.message, 'bad'); }
};
$('mDelete').onclick = async () => { if (!S.mission || !confirm('Hapus misi ini?')) return; await api(`/api/v1/missions/${S.mission.id}`, 'DELETE'); newMission(); openMissions(); };
$('mKmz').onclick = async () => {
  if (!S.mission) return toast('Simpan misi dulu', 'warn');
  const r = await fetch(`${BRIDGE}/api/v1/missions/${S.mission.id}/kmz?payload=${encodeURIComponent($('payloadIndex').value || '')}`, { headers: { Authorization: 'Bearer ' + S.token } });
  const b = await r.blob(), a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = `mission-${S.mission.id}.kmz`; a.click();
};
function fillDeviceSelect() {
  const sel = $('mDevice'); if (!sel) return; const cur = sel.value;
  sel.innerHTML = Object.values(S.devices).filter(d => d.gateway_sn).map(d => `<option value="${esc(d.gateway_sn)}">${esc(d.gateway_sn)} ${d.online ? '' : '(diam)'}</option>`).join('');
  sel.value = cur || S.sel || '';
}
$('mExec').onclick = async () => {
  if (!S.mission) return toast('Simpan misi dulu', 'warn');
  const gw = $('mDevice').value; if (!gw) return toast('Pilih remote', 'warn');
  if (!confirm(`JALANKAN MISI "${S.mission.name}" (${S.mission.waypoints.length} waypoint) di ${gw}?\n\nDrone akan takeoff otomatis. Pastikan area aman dan pilot siap mengambil alih.`)) return;
  const go = async takeover => api(`/api/v1/devices/${gw}/missions/${S.mission.id}/execute`, 'POST', { takeover });
  try { const r = await ctrlConflict(go); if (r) { toast(r.ok ? 'Misi dijalankan' : `Eksekusi ditolak (kode ${r.execute?.result})`, r.ok ? 'ok' : 'bad'); loadRuns(); } }
  catch (e) { toast(e.message, 'bad'); }
};
const mctl = a => async () => { const gw = $('mDevice').value; if (!gw) return;
  if (a === 'cancel' && !confirm('Batalkan misi?')) return;
  try { const r = await api(`/api/v1/devices/${gw}/mission/${a}`, 'POST'); toast(`${a}: ${r.result === 0 ? 'OK' : 'kode ' + r.result}`, r.result === 0 ? 'ok' : 'bad'); } catch (e) { toast(e.message, 'bad'); } };
$('mPause').onclick = mctl('pause'); $('mResume').onclick = mctl('resume'); $('mCancel').onclick = mctl('cancel');
async function loadRuns() {
  try {
    const r = await api('/api/v1/mission-runs?limit=15');
    $('runList').innerHTML = r.map(x => `<div class="small-t" style="margin-bottom:6px"><b>${esc(x.mission_name || '#' + x.mission_id)}</b> · ${esc(x.gateway)}<br>
      <span class="muted">${tstr(x.started)} · oleh ${esc(x.started_by)}</span> · <b>${esc(ST[x.status] || x.status)}</b></div>`).join('') || 'Belum ada.';
    $('runList').classList.toggle('muted', !r.length);
  } catch {}
}
['sSpeed'].forEach(id => $(id).addEventListener('change', stats));

// ================================================================ boot
$('lb').value = BRIDGE;
if (S.token && BRIDGE) start(); else $('loginView').hidden = false;
