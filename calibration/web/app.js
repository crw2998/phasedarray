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
function edges(t, d, edge) {
  if (t < 0 || t > d) return 0;
  if (t < edge) return 0.5 - 0.5 * Math.cos(Math.PI * t / edge);
  if (t > d - edge) return 0.5 - 0.5 * Math.cos(Math.PI * (d - t) / edge);
  return 1;
}
// Amplitude envelope (signals.rs `envelope`): edge tapers; per sweep for
// 'sweeps' (min(10 % of a sweep, 2 ms)); the whistle's gentle swell.
function envelope(spec, t) {
  const d = spec.dur;
  if (spec.kind === 'sweeps') {
    if (t < 0 || t > d) return 0;
    const ts = d / spec.count;
    const i = Math.min(Math.max(Math.floor(t / ts), 0), spec.count - 1);
    return edges(t - i * ts, ts, Math.min(0.1 * ts, 0.002));
  }
  const w = edges(t, d, Math.min(0.2 * d, 0.005));
  if (spec.kind === 'whistle') return w === 0 ? 0 : w * (0.6 + 0.4 * Math.sin(Math.PI * t / d));
  return w;
}
function callSample(spec, t, tones) {
  const w = envelope(spec, t);
  if (w === 0) return 0;
  switch (spec.kind) {
    case 'chirp': return w * Math.sin(2 * Math.PI * (spec.f0 * t + 0.5 * (spec.f1 - spec.f0) / spec.dur * t * t));
    case 'sweeps': {
      const ts = spec.dur / spec.count;
      const i = Math.min(Math.max(Math.floor(t / ts), 0), spec.count - 1);
      const tau = t - i * ts;
      return w * Math.sin(2 * Math.PI * (spec.f0 * tau + 0.5 * (spec.f1 - spec.f0) / ts * tau * tau));
    }
    case 'bird_sweep': {
      const ph = spec.f0 * t + (spec.f1 - spec.f0) * 0.5 * (t - spec.dur / Math.PI * Math.sin(Math.PI * t / spec.dur));
      return w * Math.sin(2 * Math.PI * ph);
    }
    case 'sibilant': {
      const k = 2 * Math.PI * spec.cycles / spec.dur;
      const ph = spec.fc * t + spec.dev / k * (1 - Math.cos(k * t));
      return w * Math.sin(2 * Math.PI * ph);
    }
    case 'warbler': {
      // The sibilant's FM with a start phase (dataset screen, randomized).
      const k = 2 * Math.PI * spec.cycles / spec.dur;
      const ph = spec.fc * t + spec.dev / k * (Math.cos(spec.phase) - Math.cos(k * t + spec.phase));
      return w * Math.sin(2 * Math.PI * ph);
    }
    case 'whistle': {
      const g = Math.log(spec.f1 / spec.f0) / spec.dur;
      const ph = 2 * Math.PI * spec.f0 * (Math.exp(g * t) - 1) / g;
      return w * (Math.sin(ph) + spec.harmonic * Math.sin(2 * ph));
    }
    default: {
      let s = 0;
      for (const [f, p] of tones) s += Math.cos(2 * Math.PI * f * t + p);
      return w * s / Math.sqrt(NOISE_TONES);
    }
  }
}
// Select values -> call specs (signals.rs `CallSpec::preset`; the noise
// calls get a random seed here).
function makeCall(kind) {
  const seed = () => (Math.random() * 4294967295) >>> 0;
  switch (kind) {
    case 'wide': return { kind: 'chirp', f0: 1000, f1: 11000, dur: 0.06 };
    case 'low': return { kind: 'chirp', f0: 1000, f1: 8000, dur: 0.08 };
    case 'noise': return { kind: 'noise', f0: 2000, f1: 10000, dur: 0.06, seed: seed() };
    case 'chirp90': return { kind: 'chirp', f0: 2000, f1: 10000, dur: 0.09 };
    case 'chirp150': return { kind: 'chirp', f0: 2000, f1: 10000, dur: 0.15 };
    case 'noise90': return { kind: 'noise', f0: 2000, f1: 10000, dur: 0.09, seed: seed() };
    case 'noise150': return { kind: 'noise', f0: 2000, f1: 10000, dur: 0.15, seed: seed() };
    case 'motion60': return { kind: 'sweeps', f0: 2000, f1: 10000, dur: 0.06, count: 3 };
    case 'motion90': return { kind: 'sweeps', f0: 2000, f1: 10000, dur: 0.09, count: 3 };
    case 'motion150': return { kind: 'sweeps', f0: 2000, f1: 10000, dur: 0.15, count: 3 };
    case 'bird': return { kind: 'bird_sweep', f0: 5000, f1: 7000, dur: 0.08 };
    case 'sibilant': return { kind: 'sibilant', fc: 6000, dev: 750, cycles: 4, dur: 0.1 };
    case 'thrush': return { kind: 'whistle', f0: 2000, f1: 3500, dur: 0.25, harmonic: 0.1 };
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
  ws.onopen = () => { S.wsReady = true; syncBurst(); if (window.Dataset) window.Dataset.connected(); };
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
  // Returns mode (web/returns.js) owns the probe_* messages.
  if (typeof m.t === 'string' && m.t.startsWith('probe')) { if (window.Returns) window.Returns.handle(m); return; }
  // The dataset screen (web/dataset.js) owns the dataset_* messages.
  if (typeof m.t === 'string' && m.t.startsWith('dataset_')) { if (window.Dataset) window.Dataset.handle(m); return; }
  switch (m.t) {
    case 'pong': onPong(m); break;
    case 'device': S.device = m; renderDevice(); break;
    case 'levels': S.levelsAt = performance.now(); setMeters(m.levels_dbfs, m.peak_dbfs); break;
    case 'snapshot':
      S.geometry = m.geometry || []; S.cells = m.cells || [];
      if (m.session) {
        S.session = m.session.meta; S.detections = m.session.detections || [];
        S.coverage = m.session.coverage; S.calibration = m.session.calibration;
        if (m.session.result_ready) showExports(S.session.id);
      } else { S.session = null; S.detections = []; S.coverage = null; S.calibration = null; }
      renderAll(); break;
    case 'detection': {
      // An early (provisional) result comes first; the final one may replace it (same id).
      S.detections = S.detections.filter((d) => d.id !== m.id); S.detections.push(m);
      if (m.direction) S.latest = m;
      if (S.run) {
        const prev = S.run.seen.get(m.id);
        if (prev === undefined) { S.run.detected++; if (m.ok) S.run.accepted++; } else if (prev !== m.ok) S.run.accepted += m.ok ? 1 : -1;
        S.run.seen.set(m.id, m.ok);
      }
      renderLatest(m); drawSky(); renderRun(); break;
    }
    case 'detection_final': {
      // The final pass agreed with the early result; only its SNR (wide window) differs.
      const d = S.detections.find((x) => x.id === m.id);
      if (d) { d.snr_db = m.snr_db; d.provisional = false; }
      if (S.latest && S.latest.id === m.id) { S.latest.snr_db = m.snr_db; renderLatest(S.latest); }
      break;
    }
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
  const tel = d.diag && d.diag.telemetry;
  const reporting = !!(tel && tel.fresh);
  const pill = $('devpill');
  pill.className = 'pill ' + (d.online ? 'on' : reporting ? 'idle' : 'off');
  pill.textContent = d.online ? 'device streaming' : reporting ? 'device idle' : 'device offline';
  // Meters: from the fast `levels` messages while they flow (up to 20 Hz), else from this 1 Hz status.
  if (!(S.levelsAt && performance.now() - S.levelsAt < 1500)) setMeters(d.online ? d.levels_dbfs : null, d.online ? d.peak_dbfs : null);
  if (d.online) {
    $('devdetail').textContent = `${d.label || ''} · ${(d.rate / 1000).toFixed(0)} kHz · ${d.kbps.toFixed(0)} kbit/s · ×${d.compression.toFixed(1)} · ${d.synced ? 'SNTP ok' : 'no SNTP'}${d.synced ? ` · clock ${d.clock_ppm.toFixed(0)} ppm` : ''}`;
  } else {
    $('devdetail').textContent = d.label ? `${d.label}: last data ${d.age_ms ? (d.age_ms / 1000).toFixed(0) + ' s ago' : 'never'}` : 'no data yet';
  }
  const w = [];
  if (d.dropped_frames) w.push(`${d.dropped_frames} frames dropped on the device (uplink too slow)`);
  if (d.dma_overflows) w.push(`${d.dma_overflows} capture restarts (DMA overflow)`);
  if (d.online && !d.synced) w.push('device has no SNTP time: using arrival times (less precise call matching)');
  if (!d.online && reporting && stopText(tel.data.stop_reason)) w.push('capture stopped: ' + stopText(tel.data.stop_reason));
  $('devwarn').textContent = w.join('; ');
  $('devwarn').classList.toggle('hidden', !w.length);
  renderDiag(d);
  renderCapture(d);
  renderAirTemp(d);
}

// ---------------------------------------------------------------- room temperature from the device (BMP388)
function deviceTempInUse() {
  const a = S.device && S.device.air;
  return $('tempdev').checked && !!a && typeof a.temp_c === 'number';
}
function renderAirTemp(d) {
  const a = d.air || {}, box = $('temp'), src = $('tempsrc'), use = $('tempdev').checked;
  const have = typeof a.temp_c === 'number';
  const sign = (v) => (v >= 0 ? '+' : '') + v.toFixed(1);
  if (use && have) {
    if (document.activeElement !== box) box.value = a.temp_c.toFixed(1);
    box.readOnly = true;
    src.textContent = `device ${a.raw_c.toFixed(1)} °C ${sign(a.offset_c)} offset` + (a.calibrated ? '' : ' (offset not set yet: use a room thermometer below)');
  } else {
    box.readOnly = false;
    src.textContent = have ? `(device reads ${a.raw_c.toFixed(1)} °C raw, ${a.temp_c.toFixed(1)} °C corrected)` : (use ? 'no device reading yet (firmware 0.3.1+ reports it); enter the temperature by hand' : '');
  }
}
try { if (localStorage.getItem('pacal.tempDevice') === '0') $('tempdev').checked = false; } catch (e) { /* storage unavailable */ }
$('tempdev').addEventListener('change', () => {
  try { localStorage.setItem('pacal.tempDevice', $('tempdev').checked ? '1' : '0'); } catch (e) { /* storage unavailable */ }
  renderAirTemp(S.device || {});
});
$('roomtempbtn').addEventListener('click', async () => {
  const v = parseFloat($('roomtemp').value);
  if (!isFinite(v)) { $('tempsrc').textContent = 'enter the thermometer reading first'; return; }
  const r = await fetch('/api/settings/room-temp', { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ room_c: v }) });
  const j = await r.json().catch(() => ({}));
  $('tempsrc').textContent = r.ok ? `offset set to ${(j.temp_offset_c >= 0 ? '+' : '') + j.temp_offset_c.toFixed(2)} °C` : ('failed: ' + (j.error || r.status));
});

function setMeters(levels, peaks) {
  if (!$('meters').children.length) {
    for (let c = 0; c < CH; c++) {
      const el = document.createElement('div'); el.className = 'meter';
      el.innerHTML = `<div class="bar"><div class="fill" id="m${c}"></div></div><div>${PORTS[c]}</div>`;
      $('meters').appendChild(el);
    }
  }
  for (let c = 0; c < CH; c++) {
    const lv = levels ? levels[c] : -120;
    const pk = peaks ? peaks[c] : -120;
    const f = $('m' + c);
    f.style.height = Math.max(0, Math.min(100, (lv + 100) / 100 * 100)) + '%';
    f.classList.toggle('hot', pk > -1);
  }
}

// ---------------------------------------------------------------- remote start / stop
// On the WebSocket uplink (firmware >= 0.3.0) the command is pushed at once; over POST it
// rides on the device's next telemetry post (every ~2 s; firmware >= 0.2.5).
function renderCapture(d) {
  const g = d.diag || {}, tel = g.telemetry, t = (tel && tel.data) || {}, cmd = g.command || {};
  const reporting = !!(tel && tel.fresh);
  const running = d.online || !!t.run;
  const btn = $('capbtn'), note = $('capnote');
  btn.dataset.cmd = running ? 'stop' : 'start';
  btn.className = 'btn ' + (running ? 'danger' : 'primary');
  let label = running ? 'Stop capture' : 'Start capture', disabled = false, msg = '';
  if (cmd.pending) {
    label = cmd.pending.name === 'start' ? 'Starting…' : 'Stopping…';
    disabled = true;
    const ws = g.server && g.server.ws && g.server.ws.open > 0;
    msg = `sent ${ago(cmd.pending.age_ms)}; waiting for the device${ws ? '' : ' (it checks in every ~2 s)'}`;
  } else if (!reporting) {
    disabled = true;
    msg = tel ? 'device not reporting: power it and check Wi-Fi' : 'no device reports yet';
  } else if (!cmd.supported) {
    disabled = true;
    msg = 'remote start needs firmware 0.2.5 or newer';
  } else if (cmd.last && cmd.last.age_ms < 60000) {
    msg = cmd.last.outcome === 'ok' ? `${cmd.last.name} done ${ago(cmd.last.age_ms)}` : `${cmd.last.name}: ${cmd.last.outcome}`;
    if (cmd.last.outcome === 'ok' && cmd.last.name === 'start' && !t.run && t.stop_reason) msg += ` · stopped again: ${stopText(t.stop_reason)}`;
  }
  btn.textContent = label;
  btn.disabled = disabled;
  note.textContent = msg;
}
$('capbtn').addEventListener('click', async () => {
  const btn = $('capbtn'), want = btn.dataset.cmd;
  if (!want) return;
  if (want === 'stop' && S.session && !S.session.stopped_us && !confirm('A calibration run is in progress. Stop capture anyway?')) return;
  btn.disabled = true;
  try {
    const r = await fetch('/api/device/command', { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ cmd: want }) });
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      $('capnote').textContent = 'failed: ' + (j.error || r.status);
      btn.disabled = false;
    }
  } catch (e) {
    $('capnote').textContent = 'failed: ' + e.message;
    btn.disabled = false;
  }
});

// ---------------------------------------------------------------- diagnostics
const CC_HIST = { seen: -1, pts: [] };
function ago(ms) {
  if (ms === null || ms === undefined || !isFinite(ms)) return '–';
  if (ms < 1500) return 'now';
  if (ms < 90000) return (ms / 1000).toFixed(0) + ' s ago';
  if (ms < 5400000) return (ms / 60000).toFixed(0) + ' min ago';
  return (ms / 3600000).toFixed(1) + ' h ago';
}
function num(v, d = 0) { return (typeof v === 'number' && isFinite(v)) ? v.toFixed(d) : '–'; }
function kb(v) { return typeof v === 'number' ? (v >= 1e6 ? (v / 1e6).toFixed(1) + ' MB' : (v / 1e3).toFixed(0) + ' kB') : '–'; }
function dur(ms) {
  if (typeof ms !== 'number') return '–';
  const s = Math.floor(ms / 1000), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  return h ? `${h} h ${m} min` : m ? `${m} min ${s % 60} s` : `${s} s`;
}
const STOP_TEXT = {
  none: '', stop: 'stop requested', dma_overflow: 'DMA receive overflow', dma_overflow_at_start: 'DMA overflow at start',
  queue_full: 'processing queue full', read_error: 'PDM read error', start_error: 'capture start error', supply_gate: 'USB supply check failed',
};
function stopText(r) { return r === undefined || r === null ? '' : (r in STOP_TEXT ? STOP_TEXT[r] : String(r)); }
function timingText(tm) {
  const out = [], rest = { ...tm }, take = (k) => { const v = rest[k]; delete rest[k]; return v; };
  const ms = (us) => (typeof us === 'number' ? (us / 1000).toFixed(us < 10000 ? 1 : 0) + ' ms' : '–');
  const gap = take('read_gap_max_us'), pmax = take('proc_max_us'), busy = take('proc_busy_us'), win = take('window_ms');
  const qmax = take('queue_max'), qcap = take('queue_cap'), qint = take('queue_internal');
  if (typeof gap === 'number') out.push('longest read gap ' + ms(gap));
  if (typeof pmax === 'number') out.push('longest processing step ' + ms(pmax));
  if (typeof busy === 'number' && win > 0) out.push(`processor load ${Math.round(busy / (win * 10))}%`);
  if (typeof qmax === 'number') out.push(`queue peak ${qmax}/${qcap ?? '?'} blocks${typeof qint === 'number' ? ` (${qint} internal)` : ''}`);
  const n = take('pkt_n');
  const pk = [];
  for (const [name, label] of [['decim', 'filter'], ['encode', 'encode'], ['crc', 'CRC'], ['ring', 'ring']]) {
    const a = take(`pkt_${name}_us_avg`), m = take(`pkt_${name}_us_max`);
    if (typeof a === 'number' || typeof m === 'number') pk.push(`${label} ${ms(a)}/${ms(m)}`);
  }
  const step = take('pkt_step_max_us');
  if (typeof step === 'number') pk.push('longest encode step ' + ms(step));
  if (pk.length) out.push(`per packet${typeof n === 'number' ? ` (${n} pkts)` : ''}, avg/max: ` + pk.join(', '));
  if (typeof win === 'number') out.push(`window ${(win / 1000).toFixed(0)} s`);
  for (const [k, v] of Object.entries(rest)) out.push(`${k} ${typeof v === 'number' ? +v.toFixed(2) : v}`);
  return out.join(' · ');
}
function ccWindow(t) { return Array.isArray(t.cc_window_mv) && t.cc_window_mv.length === 2 ? t.cc_window_mv : [380, 1000]; }
function ccGauge(cc, win) {
  const span = 1200, pct = (v) => Math.max(0, Math.min(100, v / span * 100));
  const lo = cc.lo_mv, hi = cc.hi_mv ?? lo;
  const bad = cc.ok === false || lo < win[0] || hi > win[1];
  return `<div class="gauge" title="0–${span} mV; shaded = allowed window ${win[0]}–${win[1]} mV">`
    + `<div class="win" style="left:${pct(win[0])}%;width:${pct(win[1]) - pct(win[0])}%"></div>`
    + `<div class="rng${bad ? ' bad' : ''}" style="left:${pct(lo)}%;width:${pct(hi) - pct(lo)}%"></div></div>`;
}
function ccSpark(win) {
  const pts = CC_HIST.pts;
  if (pts.length < 2) return '';
  const W = 300, H = 44;
  let y0 = Math.min(win[0] - 30, ...pts.map((p) => p.lo - 15)), y1 = Math.max(win[0] + 120, ...pts.map((p) => p.hi + 15));
  const x = (i) => (i / (pts.length - 1) * (W - 2) + 1).toFixed(1);
  const y = (v) => (H - (v - y0) / (y1 - y0) * H).toFixed(1);
  const band = pts.map((p, i) => `${x(i)},${y(p.hi)}`).join(' ') + ' ' + pts.map((p, i) => `${x(i)},${y(p.lo)}`).reverse().join(' ');
  const mid = pts.map((p, i) => `${x(i)},${y(typeof p.med === 'number' ? p.med : (p.lo + p.hi) / 2)}`).join(' ');
  let lim = '';
  for (const v of win) if (v > y0 && v < y1) lim += `<line class="lim" x1="0" x2="${W}" y1="${y(v)}" y2="${y(v)}"/><text x="2" y="${Math.max(9, +y(v) - 2)}">${v} mV</text>`;
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-label="USB CC voltage history">${lim}<polygon class="band" points="${band}"/><polyline class="line" points="${mid}"/></svg>`;
}
function renderDiag(d) {
  const g = d.diag || {}, sv = g.server || {}, tel = g.telemetry, t = (tel && tel.data) || {};
  const reporting = !!(tel && tel.fresh);
  // CC history (one point per telemetry report, ~2 s each; last ~5 min).
  if (t.cc && typeof t.cc.lo_mv === 'number' && sv.telemetry_posts !== CC_HIST.seen) {
    CC_HIST.seen = sv.telemetry_posts;
    CC_HIST.pts.push({ lo: t.cc.lo_mv, hi: t.cc.hi_mv ?? t.cc.lo_mv, med: t.cc.med_mv });
    if (CC_HIST.pts.length > 150) CC_HIST.pts.shift();
  }
  let sum;
  if (d.online) sum = '· streaming';
  else if (reporting) sum = t.run ? '· capture requested, not running' : '· stopped' + (stopText(t.stop_reason) ? ': ' + stopText(t.stop_reason) : '');
  else if (tel) sum = '· device last reported ' + ago(tel.age_ms);
  else sum = '· no device reports yet (firmware without telemetry)';
  if (sv.posts_rejected && sv.last_reject && sv.last_reject.age_ms < 60000) sum += ' · uploads being rejected';
  $('diagsum').textContent = sum;
  if (!$('diag').open) return;

  const rows = [];
  const sec = (name) => rows.push(`<div class="sec">${escapeHtml(name)}</div>`);
  const row = (k, v, cls = '', raw = false) => rows.push(`<div class="k">${escapeHtml(k)}</div><div class="v ${cls}">${raw ? v : escapeHtml(v)}</div>`);
  const known = new Set(['fw', 'boot_id', 'uptime_ms', 'run', 'capturing', 'stop_reason', 'epoch', 'dma_overflows', 'dropped_frames', 'queued', 'sent', 'sent_bytes', 'ring_used', 'ring_cap', 'http_last', 'failed_posts', 'sntp', 'wifi', 'cc', 'cc_window_mv', 'fault_ok', 'heap_free', 'heap_min', 'psram_free', 'timing', 'queue_overflows', 'rejected', 'cc_outliers', 'supply_mode',
    'uplink_transport', 'ws_connects', 'ws_failures', 'ws_rtt_ms', 'ring_age_ms', 'pkt_ms', 'cmd_ack', 'cmd_result']);

  if (tel) {
    sec(`Device report (${ago(tel.age_ms)})`);
    const win = ccWindow(t);
    if (t.cc) {
      // Firmware >= 0.2.4 judges in-capture checks by the median (cc.ok); older ones by every sample.
      const cc = t.cc, hasMed = typeof cc.med_mv === 'number';
      const bad = cc.ok === false || (cc.ok === undefined && (cc.lo_mv < win[0] || cc.hi_mv > win[1]));
      const range = `${num(cc.lo_mv)}–${num(cc.hi_mv ?? cc.lo_mv)} mV`;
      const txt = `${hasMed ? `median ${num(cc.med_mv)} mV (range ${range})` : range}${cc.phase ? ' · ' + cc.phase : ''}${typeof cc.age_ms === 'number' ? ' · ' + ago(cc.age_ms) : ''} (allowed ${win[0]}–${win[1]}${t.supply_mode ? ', ' + t.supply_mode : ''})`;
      row('USB CC', escapeHtml(txt) + ccGauge(cc, win) + ccSpark(win), bad ? 'bad' : 'ok', true);
    }
    if (t.env && typeof t.env.temp_c === 'number') {
      const e = t.env, air = d.air || {};
      row('Air (BMP388)', `${e.temp_c.toFixed(2)} °C raw · ${(e.pressure_pa / 100).toFixed(1)} hPa · at boot ${typeof e.temp_boot_c === 'number' ? e.temp_boot_c.toFixed(2) + ' °C' : '–'}` + (typeof air.temp_c === 'number' ? ` · room ${air.temp_c.toFixed(1)} °C (offset ${air.offset_c >= 0 ? '+' : ''}${air.offset_c.toFixed(2)}${air.calibrated ? '' : ', not set'})` : ''));
    } else if ('env' in t) row('Air (BMP388)', 'no reading (sensor missing or failing)', 'warn');
    if ('cc_outliers' in t) row('CC outliers', `${t.cc_outliers} single-sample dips since boot (ignored by the median check)`);
    if ('fault_ok' in t) row('Power /FAULT', t.fault_ok ? 'ok' : 'FAULT asserted', t.fault_ok ? 'ok' : 'bad');
    const state = t.capturing ? 'capturing' : t.run ? 'requested, not capturing' : 'stopped';
    row('Capture', state, t.capturing ? 'ok' : t.run ? 'warn' : '');
    if (stopText(t.stop_reason)) row('Last stop', stopText(t.stop_reason), t.capturing || t.stop_reason === 'stop' ? '' : 'warn');
    if ('epoch' in t) row('Epoch', String(t.epoch));
    if ('dma_overflows' in t) row('DMA overflows', `${t.dma_overflows} since boot`, t.dma_overflows ? 'warn' : '');
    if ('queue_overflows' in t) row('Queue overflows', `${t.queue_overflows} since boot`, t.queue_overflows ? 'warn' : '');
    if ('dropped_frames' in t) row('Dropped frames', String(t.dropped_frames), t.dropped_frames ? 'warn' : '');
    if ('ring_used' in t) row('Upload ring', `${t.ring_used} / ${t.ring_cap ?? '?'} packets${typeof t.ring_age_ms === 'number' ? ` · oldest ${num(t.ring_age_ms)} ms` : ''}${typeof t.pkt_ms === 'number' ? ` · ${t.pkt_ms} ms packets` : ''}`, (t.ring_cap && t.ring_used > t.ring_cap * 0.5) || t.ring_age_ms > 1000 ? 'warn' : '');
    if ('uplink_transport' in t || 'ws_rtt_ms' in t) {
      // Firmware >= 0.3.0: WebSocket uplink with POST fallback.
      const parts = [t.uplink_transport === 'ws' ? 'WebSocket' : t.uplink_transport === 'post' ? 'HTTPS POST (fallback)' : String(t.uplink_transport ?? '–')];
      if (typeof t.ws_rtt_ms === 'number') parts.push(`round trip ${num(t.ws_rtt_ms)} ms`);
      if ('ws_connects' in t) parts.push(`${t.ws_connects} connects`);
      if (t.ws_failures) parts.push(`${t.ws_failures} failures`);
      row('Transport', parts.join(' · '), t.uplink_transport === 'ws' ? '' : 'warn');
    }
    if ('sent' in t || 'queued' in t) row('Packets', `${t.queued ?? '–'} queued · ${t.sent ?? '–'} sent · ${kb(t.sent_bytes)}`);
    if ('http_last' in t || 'failed_posts' in t) row('Uplink', `last HTTP ${t.http_last ?? '–'} · ${t.failed_posts ?? 0} failed posts${'rejected' in t ? ` · ${t.rejected} packets rejected by server` : ''}`, (t.http_last && t.http_last !== 200) || t.failed_posts || t.rejected ? 'warn' : '');
    if (t.wifi) {
      const w = t.wifi;
      const parts = [w.connected === false ? 'disconnected' : 'connected'];
      if (typeof w.rssi === 'number') parts.push(`RSSI ${w.rssi} dBm`);
      if (w.channel) parts.push(`ch ${w.channel}`);
      if (w.auth) parts.push(String(w.auth));
      row('Wi-Fi', parts.join(' · '), w.connected === false ? 'bad' : typeof w.rssi === 'number' && w.rssi < -75 ? 'warn' : '');
      if (w.disconnect_reason !== undefined && w.disconnect_reason !== null && w.disconnect_reason !== '') row('Last disconnect', String(w.disconnect_reason));
    }
    if ('sntp' in t) row('SNTP time', t.sntp ? 'synced' : 'not synced', t.sntp ? '' : 'warn');
    if ('heap_free' in t || 'psram_free' in t) row('Memory', `internal ${kb(t.heap_free)} free (min ${kb(t.heap_min)}) · PSRAM ${kb(t.psram_free)} free`);
    if (t.timing && typeof t.timing === 'object') row('Timing', timingText(t.timing), (t.timing.read_gap_max_us > 60000 || (t.timing.queue_cap && t.timing.queue_max > t.timing.queue_cap * 0.5)) ? 'warn' : '');
    if (t.fw || t.boot_id !== undefined || t.uptime_ms !== undefined) row('Firmware', [t.fw, t.boot_id !== undefined ? 'boot ' + Number(t.boot_id).toString(16).padStart(8, '0') : null, t.uptime_ms !== undefined ? 'up ' + dur(t.uptime_ms) : null].filter(Boolean).join(' · '));
    for (const [k, v] of Object.entries(t)) if (!known.has(k)) row(k, typeof v === 'object' ? JSON.stringify(v) : String(v));
  }
  sec('Server view');
  row('Audio', d.online ? `streaming · last packet ${ago(d.age_ms)}` : (d.age_ms ? `no audio · last packet ${ago(d.age_ms)}` : 'no audio yet'), d.online ? 'ok' : 'warn');
  const ws = sv.ws || {};
  if (sv.transport || ws.connects) {
    const tr = sv.transport === 'ws' ? 'WebSocket' : sv.transport === 'post' ? 'HTTPS POST' : 'none';
    const wsTxt = ws.open ? `connected for ${dur(ws.connected_ms)}${ws.open > 1 ? ` (${ws.open} sockets)` : ''} · ${ws.packets ?? ws.frames} packets · ${ws.acks} acks${ws.rejected ? ` · ${ws.rejected} rejected` : ''}${ws.cmd_pushes ? ` · ${ws.cmd_pushes} commands pushed` : ''}`
      : (ws.last_close ? `WebSocket closed ${ago(ws.last_close.age_ms)}: ${ws.last_close.reason}` : '');
    row('Uplink', [tr, wsTxt, sv.dup_packets ? `${sv.dup_packets} duplicate packets ignored` : ''].filter(Boolean).join(' · '), sv.transport === 'ws' ? 'ok' : '');
  }
  const L = g.latency || {};
  const pct = (x, unit = 'ms') => x ? `p50 ${num(x.p50)} · p90 ${num(x.p90)} · max ${num(x.max)} ${unit} (${x.n})` : '–';
  if (L.packet_age_ms) row('Packet age', `${pct(L.packet_age_ms)}${L.packet_age_synced === false ? ' · relative (no SNTP)' : ''} · last 10 s`, L.packet_age_ms.p90 > 1000 ? 'warn' : '');
  if (L.calls_ms) row('Call results', `${pct(L.calls_ms)} after the call · compute ${num(L.calls_ms.compute_p50)} ms${L.calls_wide ? ` · ${L.calls_wide} needed the wide window` : ''}${L.calls_early_changed ? ` · ${L.calls_early_changed} early results corrected` : ''}`);
  if (L.probes_ms) row('Probe results', `${pct(L.probes_ms)} after the call · compute ${num(L.probes_ms.compute_p50)} ms`);
  if (typeof L.levels_hz === 'number') row('Level updates', `${num(L.levels_hz, 1)} per second`);
  if (sv.posts_ok || sv.posts_rejected || !ws.open) row(ws.connects ? 'POST uploads' : 'Uploads', `${sv.posts_ok ?? 0} accepted (${sv.packets_ok ?? 0} packets) · ${sv.posts_rejected ?? 0} rejected · last ${ago(sv.last_post_age_ms)}`, sv.posts_rejected ? 'warn' : '');
  if (sv.last_reject) row('Last rejection', `${ago(sv.last_reject.age_ms)}: ${sv.last_reject.error}`, sv.last_reject.age_ms < 60000 ? 'bad' : 'warn');
  row('Capture restarts', `${sv.epochs_last_min ?? 0} in the last minute · ${sv.epochs_total ?? 0} since server start`, sv.epochs_last_min > 1 ? 'warn' : '');
  if (d.boot_id !== undefined) row('Stream', `boot ${Number(d.boot_id).toString(16).padStart(8, '0')} · epoch ${d.epoch} · ${num(d.seconds, 1)} s buffered`);
  $('diaggrid').innerHTML = rows.join('');

  const now = Date.now();
  const log = (g.log || []).slice().reverse();
  const box = $('diaglog'), keep = box.scrollTop;
  box.innerHTML = log.map((l) => {
    const at = new Date(now - (l.age_ms || 0)).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    return `<li class="lv-${escapeHtml(l.level)}"><span class="src">${at} ${l.src === 'server' ? 'srv' : 'dev'}</span> ${escapeHtml(l.msg)}</li>`;
  }).join('') || '<li class="muted">Nothing yet.</li>';
  box.scrollTop = keep;
}
try { if (localStorage.getItem('pacal.diagClosed') === '1') $('diag').open = false; } catch (e) { /* storage unavailable */ }
$('diag').addEventListener('toggle', () => {
  try { localStorage.setItem('pacal.diagClosed', $('diag').open ? '0' : '1'); } catch (e) { /* storage unavailable */ }
  renderDiag(S.device || {});
});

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
    send({ t: 'start', temp_c: parseFloat($('temp').value), temp_source: deviceTempInUse() ? 'device' : 'manual', call: makeCall(kind), surface_mm: surface ? parseFloat(surface) : null, label: 'phone ' + kind });
    S.detections = []; S.latest = null; S.calibration = null; renderCalibration();
  }
  S.nextEmitId = Date.now() % 1000000000;
  const interval = runInterval(kind).interval;
  const durMs = Math.max(0.5, parseFloat($('duration').value) || 4) * 60000;
  S.run = { start: performance.now(), end: performance.now() + durMs, interval, kind, sent: 0, detected: 0, accepted: 0, noAudio: 0, timer: null, seen: new Map() };
  try { if (navigator.wakeLock) S.run.lock = await navigator.wakeLock.request('screen'); } catch (e) { /* optional */ }
  $('startbtn').classList.add('hidden'); $('stopbtn').classList.remove('hidden');
  $('exports').classList.add('hidden');
  scheduleNext(1.0);
});
// Interval between calls: at least 1 s, and long enough that one search
// window (-0.15 .. +0.45 s + the call) never holds two calls even with the
// scheduler's -25 % jitter: (duration + 0.55 s) / 0.75 (1.07 s for the 250 ms
// thrush whistle). Returns {interval, raised, floor}.
function runInterval(kind) {
  const want = parseFloat($('interval').value) || 1.5;
  const spec = makeCall(kind);
  const floor = Math.max(1.0, (spec.dur + 0.55) / 0.75);
  return { interval: Math.max(want, floor), raised: want < floor, floor };
}
function renderIntervalNote() {
  const r = runInterval($('calltype').value);
  $('intnote').textContent = r.raised ? `raised to ${r.floor.toFixed(2)} s for this call (each search window must hold one call)` : '';
}
for (const id of ['calltype', 'interval']) { $(id).addEventListener('change', renderIntervalNote); $(id).addEventListener('input', renderIntervalNote); }
renderIntervalNote();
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
