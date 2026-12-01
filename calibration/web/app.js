// Phased-array calibration phone app. Plays calibration calls with Web Audio,
// reports their emission time in server time (WebSocket ping sync), and shows
// detections, error cones, coverage and the calibration result live.
'use strict';

const $ = (id) => document.getElementById(id);
const CH = 8;
const PORTS = ['1A', '1B', '2A', '2B', '3A', '3B', '4A', '4B'];

// ---------------------------------------------------------------- calls
// Must match calibration/core/src/signals.rs exactly.
const NOISE_TONES = 64;
function mulberry32(a) {
  return function () {
    a |= 0; a = a + 0x6D2B79F5 | 0;
    let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}
function noiseTones(spec) {
  const rng = mulberry32(spec.seed);
  const out = [];
  for (let m = 0; m < NOISE_TONES; m++) {
    const jitter = rng() - 0.5;
    const phase = 2 * Math.PI * rng();
    out.push([spec.f0 + (spec.f1 - spec.f0) * (m + 0.5 + 0.8 * jitter) / NOISE_TONES, phase]);
  }
  return out;
}
function taper(spec, t) {
  const d = spec.dur, edge = Math.min(0.2 * d, 0.005);
  if (t < 0 || t > d) return 0;
  if (t < edge) return 0.5 - 0.5 * Math.cos(Math.PI * t / edge);
  if (t > d - edge) return 0.5 - 0.5 * Math.cos(Math.PI * (d - t) / edge);
  return 1;
}
function callSample(spec, t, tones) {
  const w = taper(spec, t);
  if (w === 0) return 0;
  if (spec.kind === 'chirp') return w * Math.sin(2 * Math.PI * (spec.f0 * t + 0.5 * (spec.f1 - spec.f0) / spec.dur * t * t));
  let s = 0;
  for (const [f, p] of tones) s += Math.cos(2 * Math.PI * f * t + p);
  return w * s / Math.sqrt(NOISE_TONES);
}
function makeCall(kind) {
  switch (kind) {
    case 'wide': return { kind: 'chirp', f0: 1000, f1: 11000, dur: 0.06 };
    case 'low': return { kind: 'chirp', f0: 1000, f1: 8000, dur: 0.08 };
    case 'noise': return { kind: 'noise', f0: 2000, f1: 10000, dur: 0.06, seed: (Math.random() * 4294967295) >>> 0 };
    default: return { kind: 'chirp', f0: 2000, f1: 10000, dur: 0.05 };
  }
}
function callBuffer(ctx, spec, volume) {
  const fs = ctx.sampleRate;
  const n = Math.ceil(spec.dur * fs) + 1;
  const buf = ctx.createBuffer(1, n, fs);
  const d = buf.getChannelData(0);
  const tones = spec.kind === 'noise' ? noiseTones(spec) : [];
  let peak = 1e-12;
  for (let i = 0; i < n; i++) { d[i] = callSample(spec, i / fs, tones); peak = Math.max(peak, Math.abs(d[i])); }
  const g = 0.98 * volume / peak;
  for (let i = 0; i < n; i++) d[i] *= g;
  return buf;
}

// ---------------------------------------------------------------- state
const S = {
  ws: null, wsReady: false, geometry: [], cells: [], session: null,
  detections: [], coverage: null, calibration: null, latest: null,
  sync: { offsetUs: null, rtt: Infinity, samples: [] },
  run: null, ctx: null, device: null, nextEmitId: 1, me: null,
};

// ---------------------------------------------------------------- sign-in
async function boot() {
  let r;
  try { r = await fetch('/api/me', { credentials: 'same-origin' }); } catch (e) { setTimeout(boot, 3000); return; }
  if (r.status === 401) {
    const j = await r.json().catch(() => ({}));
    $('signin').classList.remove('hidden');
    if (j.oidc) $('oidcbtn').classList.remove('hidden');
    if (j.access_key) $('codeform').classList.remove('hidden');
    return;
  }
  S.me = await r.json();
  $('app').classList.remove('hidden');
  connect();
  loadTokens();
  loadSessions();
}
$('codeform').addEventListener('submit', async (e) => {
  e.preventDefault();
  $('codeerr').textContent = '';
  const r = await fetch('/auth/code', { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ code: $('code').value }) });
  if (r.ok) { location.reload(); return; }
  const j = await r.json().catch(() => ({}));
  $('codeerr').textContent = j.error || 'sign-in failed';
});
$('logout').addEventListener('click', async (e) => {
  e.preventDefault();
  await fetch('/auth/logout', { method: 'POST', credentials: 'same-origin' });
  location.reload();
});

// ---------------------------------------------------------------- websocket + time sync
function connect() {
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
  S.ws = ws;
  ws.onopen = () => { S.wsReady = true; syncBurst(); };
  ws.onclose = () => { S.wsReady = false; setTimeout(connect, 1500); };
  ws.onmessage = (ev) => { let m; try { m = JSON.parse(ev.data); } catch (e) { return; } handle(m); };
}
function send(o) { if (S.ws && S.wsReady) S.ws.send(JSON.stringify(o)); }
function syncBurst() { for (let i = 0; i < 8; i++) setTimeout(() => send({ t: 'ping', c: performance.now() }), i * 120); }
setInterval(() => { if (S.wsReady) syncBurst(); }, 15000);
function onPong(m) {
  const t3 = performance.now();
  const rtt = t3 - m.c;
  const off = m.s - (m.c + t3) / 2 * 1000;
  S.sync.samples.push({ rtt, off, at: t3 });
  S.sync.samples = S.sync.samples.filter((x) => t3 - x.at < 120000).slice(-40);
  const best = S.sync.samples.reduce((a, b) => (b.rtt < a.rtt ? b : a));
  S.sync.offsetUs = best.off; S.sync.rtt = best.rtt;
  $('sync').textContent = `clock sync: best round trip ${best.rtt.toFixed(0)} ms (±${(best.rtt / 2).toFixed(0)} ms)`;
}
const serverUs = (perfMs) => perfMs * 1000 + S.sync.offsetUs;

// ---------------------------------------------------------------- messages
function handle(m) {
  switch (m.t) {
    case 'pong': onPong(m); break;
    case 'device': S.device = m; renderDevice(); break;
    case 'snapshot':
      S.geometry = m.geometry || []; S.cells = m.cells || [];
      if (m.session) {
        S.session = m.session.meta; S.detections = m.session.detections || [];
        S.coverage = m.session.coverage; S.calibration = m.session.calibration;
        if (m.session.result_ready) showExports(S.session.id);
      } else { S.session = null; S.detections = []; S.coverage = null; S.calibration = null; }
      renderAll(); break;
    case 'detection':
      S.detections = S.detections.filter((d) => d.id !== m.id); S.detections.push(m);
      if (m.direction) S.latest = m;
      if (S.run) { S.run.detected++; if (m.ok) S.run.accepted++; }
      renderLatest(m); drawSky(); renderRun(); break;
    case 'no_audio': if (S.run) S.run.noAudio++; renderRun(); $('latest').textContent = 'Call ' + m.emit_id + ': ' + m.reason; break;
    case 'coverage': S.coverage = m; renderCoverage(); drawSky(); break;
    case 'directions': {
      const latestId = S.latest ? S.latest.id : null;
      S.detections = m.detections;
      if (latestId != null) { const d = S.detections.find((x) => x.id === latestId); if (d) S.latest = d; }
      drawSky(); break;
    }
    case 'calibration': S.calibration = m; renderCalibration(); break;
    case 'solving': $('calmeta').textContent = m.final ? 'final solve…' : `solving with ${m.n} calls…`; break;
    case 'solve_error': $('calmeta').textContent = 'solver: ' + m.error; break;
    case 'final':
      if (m.ok) { S.calibration = m.calibration; S.coverage = m.coverage; renderAll(); showExports(m.session); loadSessions(); }
      $('runstate').textContent = m.ok ? 'Run finished. Result saved.' : ('Run finished: ' + (m.error || 'no result'));
      if (m.split_half) $('calmeta').textContent += ` · split-half check ${m.split_half.pos_rms_mm.toFixed(3)} mm / ${m.split_half.delay_rms_us.toFixed(2)} µs`;
      break;
    case 'error': $('runstate').textContent = 'Server: ' + m.error; break;
  }
}

// ---------------------------------------------------------------- device panel
function renderDevice() {
  const d = S.device || {};
  const pill = $('devpill');
  pill.className = 'pill ' + (d.online ? 'on' : 'off');
  pill.textContent = d.online ? 'device streaming' : 'device offline';
  if (!$('meters').children.length) {
    for (let c = 0; c < CH; c++) {
      const el = document.createElement('div'); el.className = 'meter';
      el.innerHTML = `<div class="bar"><div class="fill" id="m${c}"></div></div><div>${PORTS[c]}</div>`;
      $('meters').appendChild(el);
    }
  }
  for (let c = 0; c < CH; c++) {
    const lv = d.levels_dbfs ? d.levels_dbfs[c] : -120;
    const pk = d.peak_dbfs ? d.peak_dbfs[c] : -120;
    const f = $('m' + c);
    f.style.height = Math.max(0, Math.min(100, (lv + 100) / 100 * 100)) + '%';
    f.classList.toggle('hot', pk > -1);
  }
  if (d.online) {
    $('devdetail').textContent = `${d.label || ''} · ${(d.rate / 1000).toFixed(0)} kHz · ${d.kbps.toFixed(0)} kbit/s · ×${d.compression.toFixed(1)} · ${d.synced ? 'SNTP ok' : 'no SNTP'}${d.synced ? ` · clock ${d.clock_ppm.toFixed(0)} ppm` : ''}`;
  } else {
    $('devdetail').textContent = d.label ? `${d.label}: last data ${d.age_ms ? (d.age_ms / 1000).toFixed(0) + ' s ago' : 'never'}` : 'no data yet';
  }
  const w = [];
  if (d.dropped_frames) w.push(`${d.dropped_frames} frames dropped on the device (uplink too slow)`);
  if (d.dma_overflows) w.push(`${d.dma_overflows} capture restarts (DMA overflow)`);
  if (d.online && !d.synced) w.push('device has no SNTP time: using arrival times (less precise call matching)');
  $('devwarn').textContent = w.join('; ');
  $('devwarn').classList.toggle('hidden', !w.length);
}

// ---------------------------------------------------------------- run control
async function ensureAudio() {
  if (!S.ctx) {
    try { if (navigator.audioSession) navigator.audioSession.type = 'playback'; } catch (e) { /* iOS 17+: ignore silent switch */ }
    S.ctx = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: 'interactive' });
  }
  if (S.ctx.state !== 'running') await S.ctx.resume();
  return S.ctx;
}
// Emission time of a buffer started at context time `when`, in performance.now() ms.
function emissionPerfMs(ctx, when) {
  if (ctx.getOutputTimestamp) {
    const ts = ctx.getOutputTimestamp();
    if (ts && ts.performanceTime > 0) return ts.performanceTime + (when - ts.contextTime) * 1000;
  }
  return performance.now() + (when - ctx.currentTime) * 1000 + ((ctx.outputLatency || ctx.baseLatency || 0) * 1000);
}
function playCall(spec, report) {
  const ctx = S.ctx;
  const src = ctx.createBufferSource();
  src.buffer = callBuffer(ctx, spec, parseFloat($('volume').value));
  src.connect(ctx.destination);
  const when = ctx.currentTime + 0.12;
  src.start(when);
  if (report && S.sync.offsetUs !== null) {
    const id = S.nextEmitId++;
    send({ t: 'emit', id, server_us: serverUs(emissionPerfMs(ctx, when)), call: spec });
    return id;
  }
  return null;
}
$('testbtn').addEventListener('click', async () => { await ensureAudio(); playCall(makeCall($('calltype').value), false); });
$('startbtn').addEventListener('click', async () => {
  await ensureAudio();
  if (S.sync.offsetUs === null) { syncBurst(); $('runstate').textContent = 'Syncing clock with the server… try again in a second.'; return; }
  const surface = $('surface').value;
  const kind = $('calltype').value;
  const resuming = S.session && !S.session.stopped_us;
  if (!resuming) {
    send({ t: 'start', temp_c: parseFloat($('temp').value), call: makeCall(kind), surface_mm: surface ? parseFloat(surface) : null, label: 'phone ' + kind });
    S.detections = []; S.latest = null; S.calibration = null; renderCalibration();
  }
  S.nextEmitId = Date.now() % 1000000000;
  // >= 1 s so one search window (-0.15..+0.5 s) never holds two calls.
  const interval = Math.max(1.0, parseFloat($('interval').value) || 1.5);
  const durMs = Math.max(0.5, parseFloat($('duration').value) || 4) * 60000;
  S.run = { start: performance.now(), end: performance.now() + durMs, interval, kind, sent: 0, detected: 0, accepted: 0, noAudio: 0, timer: null };
  try { if (navigator.wakeLock) S.run.lock = await navigator.wakeLock.request('screen'); } catch (e) { /* optional */ }
  $('startbtn').classList.add('hidden'); $('stopbtn').classList.remove('hidden');
  $('exports').classList.add('hidden');
  scheduleNext(1.0);
});
function scheduleNext(delayS) {
  if (!S.run) return;
  S.run.timer = setTimeout(() => {
    if (!S.run) return;
    if (performance.now() >= S.run.end) { finishRun(); return; }
    playCall(makeCall(S.run.kind), true);
    S.run.sent++; renderRun();
    // +-25 % jitter so calls never line up with periodic echoes.
    scheduleNext(S.run.interval * (0.75 + 0.5 * Math.random()));
  }, delayS * 1000);
}
function finishRun() {
  if (S.run) {
    clearTimeout(S.run.timer);
    if (S.run.lock) { try { S.run.lock.release(); } catch (e) { /* */ } }
  }
  S.run = null;
  $('startbtn').classList.remove('hidden'); $('stopbtn').classList.add('hidden');
  $('runstate').textContent = 'Finishing: waiting for the last calls, then the final solve…';
  setTimeout(() => send({ t: 'stop' }), 1500);
}
$('stopbtn').addEventListener('click', finishRun);
function renderRun() {
  const r = S.run;
  if (!r) return;
  const left = Math.max(0, (r.end - performance.now()) / 1000);
  $('runstate').textContent = `${r.sent} calls sent · ${r.detected} heard · ${r.accepted} accepted${r.noAudio ? ` · ${r.noAudio} without audio` : ''} · ${Math.floor(left / 60)}:${String(Math.floor(left % 60)).padStart(2, '0')} left`;
}
setInterval(renderRun, 1000);

// ---------------------------------------------------------------- sky plot
// Azimuthal equidistant, seen from above: centre = zenith, edge = horizon,
// +Y (rear) up, +X right. Azimuth counter-clockwise from +X.
function unit(az, el) { const a = az * Math.PI / 180, e = el * Math.PI / 180; return [Math.cos(e) * Math.cos(a), Math.cos(e) * Math.sin(a), Math.sin(e)]; }
function azel(v) { const h = Math.hypot(v[0], v[1]); return [((Math.atan2(v[1], v[0]) * 180 / Math.PI) + 360) % 360, Math.atan2(v[2], h) * 180 / Math.PI]; }
function proj(geo, az, el) {
  const r = (90 - Math.max(0, Math.min(90, el))) / 90 * geo.R;
  const a = az * Math.PI / 180;
  return [geo.cx + r * Math.cos(a), geo.cy - r * Math.sin(a)];
}
function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
function sector(ctx, geo, el0, el1, az0, az1) {
  ctx.beginPath();
  const steps = Math.max(4, Math.ceil((az1 - az0) / 3));
  for (let i = 0; i <= steps; i++) { const p = proj(geo, az0 + (az1 - az0) * i / steps, el0); if (i === 0) ctx.moveTo(p[0], p[1]); else ctx.lineTo(p[0], p[1]); }
  for (let i = steps; i >= 0; i--) { const p = proj(geo, az0 + (az1 - az0) * i / steps, el1); ctx.lineTo(p[0], p[1]); }
  ctx.closePath();
}
function conePath(ctx, geo, az, el, radiusDeg) {
  const u = unit(az, el);
  const a = az * Math.PI / 180, e = el * Math.PI / 180;
  const e1 = [-Math.sin(a), Math.cos(a), 0];
  const e2 = [-Math.sin(e) * Math.cos(a), -Math.sin(e) * Math.sin(a), Math.cos(e)];
  const t = radiusDeg * Math.PI / 180;
  ctx.beginPath();
  for (let i = 0; i <= 48; i++) {
    const ph = 2 * Math.PI * i / 48;
    const v = [0, 1, 2].map((k) => Math.cos(t) * u[k] + Math.sin(t) * (Math.cos(ph) * e1[k] + Math.sin(ph) * e2[k]));
    const [aa, ee] = azel(v);
    const p = proj(geo, aa, ee);
    if (i === 0) ctx.moveTo(p[0], p[1]); else ctx.lineTo(p[0], p[1]);
  }
  ctx.closePath();
}
function drawSky() {
  const cv = $('sky');
  const dpr = window.devicePixelRatio || 1;
  const size = cv.clientWidth || 300;
  if (cv.width !== Math.round(size * dpr)) { cv.width = Math.round(size * dpr); cv.height = Math.round(size * dpr); }
  const ctx = cv.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, size, size);
  const geo = { cx: size / 2, cy: size / 2, R: size / 2 - 26 };
  ctx.fillStyle = css('--sky'); ctx.beginPath(); ctx.arc(geo.cx, geo.cy, geo.R, 0, 2 * Math.PI); ctx.fill();
  // Coverage cells.
  const cells = (S.coverage && S.coverage.cells) || S.cells || [];
  for (const c of cells) {
    sector(ctx, geo, c.el_lo, c.el_hi, c.az_lo, c.az_hi);
    if (c.count > 0) { ctx.fillStyle = css('--cellok'); ctx.globalAlpha = Math.min(1, 0.45 + 0.25 * c.count); ctx.fill(); ctx.globalAlpha = 1; }
    else { ctx.fillStyle = css('--cellmiss'); ctx.fill(); }
  }
  // Grid.
  ctx.strokeStyle = css('--grid'); ctx.lineWidth = 1;
  for (const el of [0, 30, 55, 75]) { ctx.beginPath(); ctx.arc(geo.cx, geo.cy, (90 - el) / 90 * geo.R, 0, 2 * Math.PI); ctx.stroke(); }
  for (let az = 0; az < 360; az += 45) { const p = proj(geo, az, 0); ctx.beginPath(); ctx.moveTo(geo.cx, geo.cy); ctx.lineTo(p[0], p[1]); ctx.stroke(); }
  ctx.fillStyle = css('--muted'); ctx.font = '11px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText('rear +Y', geo.cx, 10); ctx.fillText('front −Y', geo.cx, size - 10);
  ctx.textAlign = 'right'; ctx.fillText('+X', size - 2, geo.cy); ctx.textAlign = 'left'; ctx.fillText('−X', 2, geo.cy);
  ctx.textAlign = 'left';
  for (const el of [30, 55]) { ctx.fillText(el + '°', geo.cx + 3, geo.cy - (90 - el) / 90 * geo.R + 7); }
  // Array footprint (to scale, enlarged), for orientation.
  if (S.geometry.length) {
    const sc = geo.R * 0.0016;
    ctx.fillStyle = css('--muted');
    for (const m of S.geometry) { ctx.beginPath(); ctx.arc(geo.cx + m.pos_mm[0] * sc, geo.cy - m.pos_mm[1] * sc, 1.6, 0, 2 * Math.PI); ctx.fill(); }
  }
  // Latest probability map.
  const L = S.latest && S.latest.direction;
  if (L && L.map && L.map.length) {
    for (const [ai, ei, lv] of L.map) {
      sector(ctx, geo, ei * 2, ei * 2 + 2, ai * 2, ai * 2 + 2);
      ctx.fillStyle = `rgba(${css('--heat')},${(0.15 + 0.75 * lv / 255).toFixed(3)})`; ctx.fill();
    }
  }
  // Detections: cone (95 %) and dot; older ones muted.
  const ds = S.detections.filter((d) => d.direction);
  ds.forEach((d, i) => {
    const dir = d.direction;
    const isLatest = S.latest && d.id === S.latest.id;
    ctx.strokeStyle = d.ok ? (isLatest ? css('--dot') : css('--cone')) : css('--bad');
    ctx.lineWidth = isLatest ? 2 : 1;
    ctx.globalAlpha = isLatest ? 1 : 0.5;
    conePath(ctx, geo, dir.az_deg, dir.el_deg, Math.max(0.6, Math.min(40, dir.cone95_deg)));
    ctx.stroke();
    const p = proj(geo, dir.az_deg, dir.el_deg);
    ctx.fillStyle = d.ok ? (isLatest ? css('--dot') : css('--dotold')) : css('--bad');
    ctx.beginPath(); ctx.arc(p[0], p[1], isLatest ? 4.5 : 3, 0, 2 * Math.PI); ctx.fill();
    ctx.globalAlpha = 1;
  });
}
window.addEventListener('resize', drawSky);

function fmt(v, d = 1) { return (v === null || v === undefined || !isFinite(v)) ? '–' : v.toFixed(d); }
function renderLatest(d) {
  const el = $('latest');
  if (!d.direction) { el.innerHTML = `<span class="err">Call ${d.emit_id}: ${d.reject || 'not found'}</span>`; return; }
  const x = d.direction;
  el.innerHTML = `${d.ok ? '' : '<span class="err">rejected: ' + (d.reject || '') + '</span><br>'}` +
    `Latest: azimuth ${fmt(x.az_deg)}°, elevation ${fmt(x.el_deg)}°, ~${fmt(x.range_mm / 1000, 2)} m · cone ±${fmt(x.cone68_deg, 2)}° (68%) / ±${fmt(x.cone95_deg, 2)}° (95%)` +
    ` · SNR ${fmt(d.snr_db, 0)} dB · fit ${fmt(x.residual_rms_us, 2)} µs${d.latency_ms != null ? ` · latency ${fmt(d.latency_ms, 0)} ms` : ''}`;
}
function renderCoverage() {
  const c = S.coverage;
  const v = $('verdict');
  if (!c) { v.textContent = 'no data'; v.className = 'badge'; $('checks').innerHTML = ''; $('hint').textContent = ''; return; }
  v.textContent = { good: 'good sample', almost: 'almost there', collecting: 'collecting' }[c.verdict] || c.verdict;
  v.className = 'badge ' + c.verdict;
  $('scorebar').style.width = Math.round(c.score) + '%';
  $('hint').textContent = c.verdict === 'good' ? 'Good sample: you can press Finish (or keep going for more precision).'
    : (c.next_hint ? 'Next: move the phone ' + c.next_hint + '.' : '') + (c.calls_needed ? ` Keep going: about ${c.calls_needed} calls in total reach the precision target at this noise level.` : '');
  $('checks').innerHTML = c.checks.map((k) => `<li class="${k.ok ? 'ok' : ''}">${k.detail}</li>`).join('');
}
function renderCalibration() {
  const c = S.calibration;
  $('resultcard').classList.toggle('hidden', !c);
  if (!c) return;
  $('calmeta').textContent = `${c.n_calls_used} calls · noise ${fmt(c.sigma_us, 2)} µs · outliers ${fmt(100 * c.outlier_fraction, 0)}%`;
  const rows = [...c.mics].sort((a, b) => a.station - b.station).map((m) => {
    const pm = (v, s, d = 2) => `${fmt(v, d)}<span class="pm"> ±${fmt(s, d)}</span>`;
    return `<tr><td>${m.station} · ${m.port}</td><td>${pm(m.delta_mm[0], m.sigma_mm[0])}</td><td>${pm(m.delta_mm[1], m.sigma_mm[1])}</td><td>${pm(m.delta_mm[2], m.sigma_mm[2])}</td><td>${pm(m.delay_us, m.sigma_delay_us)}</td></tr>`;
  }).join('');
  $('caltable').innerHTML = `<tr><th>Station · port</th><th>dx mm</th><th>dy mm</th><th>dz mm</th><th>delay µs</th></tr>${rows}`;
  $('calwarn').innerHTML = (c.warnings || []).map((w) => `<li>${w}</li>`).join('');
}
function showExports(id) {
  $('exports').classList.remove('hidden');
  $('dljson').href = `/api/sessions/${id}/result.json`;
  $('dlcsv').href = `/api/sessions/${id}/result.csv`;
}
function renderAll() {
  renderCoverage(); renderCalibration(); drawSky(); if (S.latest) renderLatest(S.latest);
  const running = S.session && !S.session.stopped_us;
  $('startbtn').textContent = running && !S.run ? 'Resume chirping' : 'Start';
  if (running && !S.run) { $('runstate').textContent = `Run ${S.session.id} is in progress (${S.detections.filter((d) => d.ok).length} accepted calls). Resume chirping or Finish.`; $('stopbtn').classList.remove('hidden'); }
}

// ---------------------------------------------------------------- tokens, sessions
async function loadTokens() {
  const r = await fetch('/api/tokens', { credentials: 'same-origin' });
  if (!r.ok) return;
  const ts = await r.json();
  $('toklist').innerHTML = ts.map((t) => `<li><span>${escapeHtml(t.label)} <span class="muted">(${t.kind === 'access' ? 'sign-in key' : 'device'} ${t.id}, last used ${t.last_used_s ? new Date(t.last_used_s * 1000).toLocaleString() : 'never'})</span></span><button class="btn" data-id="${t.id}">Revoke</button></li>`).join('') || '<li class="muted">No tokens yet.</li>';
  for (const b of $('toklist').querySelectorAll('button[data-id]')) {
    b.addEventListener('click', async () => {
      if (!confirm('Revoke this token? The device using it stops uploading.')) return;
      await fetch('/api/tokens/' + b.dataset.id, { method: 'DELETE', credentials: 'same-origin' });
      loadTokens();
    });
  }
}
$('tokbtn').addEventListener('click', async () => {
  const r = await fetch('/api/tokens', { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ label: $('toklabel').value }) });
  const j = await r.json();
  const box = $('newtok');
  box.classList.remove('hidden');
  if (!r.ok) { box.textContent = j.error || 'failed'; return; }
  box.innerHTML = `<div>Copy this now; it is not shown again:</div><div id="toktext">${escapeHtml(j.token)}</div><button class="btn" id="tokcopy">Copy</button>`;
  $('tokcopy').addEventListener('click', () => navigator.clipboard && navigator.clipboard.writeText(j.token));
  loadTokens();
});
async function loadSessions() {
  const r = await fetch('/api/sessions', { credentials: 'same-origin' });
  if (!r.ok) return;
  const ss = await r.json();
  $('sesslist').innerHTML = ss.slice(0, 30).map((s) => {
    const m = s.meta;
    const links = s.result ? `<a href="/api/sessions/${m.id}/result.json">json</a> · <a href="/api/sessions/${m.id}/result.csv">csv</a>` : '<span class="muted">no result</span>';
    return `<li><span>${new Date(m.created_us / 1000).toLocaleString()} · ${escapeHtml(m.label)}</span><span>${links}</span></li>`;
  }).join('') || '<li class="muted">None yet.</li>';
}
function escapeHtml(s) { return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }

boot();
