// Returns mode: play one call and show what the eight microphones received
// (echogram, sub-band correlogram, spatial echogram), and the experimental
// Motion view (direction of the call's first part vs its last part, see
// core/src/motion.rs). Separate from the calibration run: the server
// analyses the probe and answers this page only.
// Uses app.js globals: S, $, send, syncBurst, ensureAudio, makeCall,
// callBuffer, emissionPerfMs, serverUs, css, fmt, escapeHtml.
'use strict';
(function () {
  const HISTORY = 20;
  const R = {
    list: [], // summaries {id, server_us, accepted, reject, snr_db, az, el}, oldest first
    cache: new Map(), // id -> probe_result message
    id: null, // shown probe
    pending: null, // {id, at}
    view: 'echo',
    echoWin: 'std', filter: 'plain', floor: -40,
    cgMic: null, cgWin: 'std', cgNorm: false,
    cgRange: 20, srpRange: 10, srpSel: null,
    lastWs: null,
    // Motion view: segment fraction (slider %, 33 = exactly 1/3), "holding
    // still" for the next chirps, results per (probe, fraction), bias store.
    fracPct: clampPct(Number(load('pacal.motionFracPct')) || 33),
    still: load('pacal.motionStill') === '1',
    motion: new Map(), // `${id}|${fkey}` -> {motion, error, still, bias, fraction, gen}
    motionReq: new Map(), // id -> {key, at}: probe_motion requests in flight
    stillOf: new Map(), // id -> bool
    bias: null, // last probe_motion_bias {groups, total}
    biasGen: 0, // bumped whenever the still samples change (bias-corrected results go stale)
    biasDirty: false,
    fracTimer: null,
    helpOpen: false,
  };
  const FLAG_TXT = { ok: 'ok', warn: '5–30 µs off', bad: 'aliased?', none: 'no pick' };

  // Per-viewer conveniences only (fraction, "holding still"); never required.
  function load(k) { try { return window.localStorage ? window.localStorage.getItem(k) : null; } catch (e) { return null; } }
  function store(k, v) { try { if (window.localStorage) window.localStorage.setItem(k, String(v)); } catch (e) { /* private mode */ } }
  function clampPct(p) { return Math.min(50, Math.max(10, Math.round(p))); }
  // Fraction actually requested for a call: 33 % means exactly 1/3; a
  // 'sweeps' call snaps to its sweep boundaries within 1 % (signals.rs).
  function effFrac(spec, pct) {
    let f = pct === 33 ? 1 / 3 : pct / 100;
    f = Math.min(0.5, Math.max(0.1, f));
    if (spec && spec.kind === 'sweeps' && spec.count > 0) {
      const k = Math.round(f * spec.count);
      if (k >= 1 && Math.abs(f - k / spec.count) <= 0.01 + 1e-9) return k / spec.count;
    }
    return f;
  }
  const fkey = (f) => Number(f).toFixed(4);
  function onSweepBoundary(spec, f) { return !!spec && spec.kind === 'sweeps' && Math.abs(f * spec.count - Math.round(f * spec.count)) < 1e-6; }
  // CallSpec::label() (core/src/signals.rs), to find a call type's bias group.
  function callLabel(spec) {
    if (!spec || !spec.kind) return '';
    const khz = (f) => String(Math.round(f / 100) / 10);
    const lo = spec.kind === 'sibilant' ? spec.fc - Math.abs(spec.dev) : Math.min(spec.f0, spec.f1);
    const hi = spec.kind === 'sibilant' ? spec.fc + Math.abs(spec.dev) : Math.max(spec.f0, spec.f1);
    const b = `${khz(lo)}-${khz(hi)} kHz`, ms = `${Math.round(spec.dur * 1000)} ms`;
    switch (spec.kind) {
      case 'chirp': return `chirp ${b} ${ms}`;
      case 'noise': return `noise ${b} ${ms}`;
      case 'sweeps': return `${spec.count} sweeps ${b} ${ms}`;
      case 'bird_sweep': return `bird sweep ${b} ${ms}`;
      case 'sibilant': return `sibilant ${b} ${spec.cycles} FM cycles ${ms}`;
      case 'whistle': return `whistle ${b} ${ms}`;
      default: return '';
    }
  }
  function selectedCall() { try { return makeCall($('retcall').value) || null; } catch (e) { return null; } }

  // ------------------------------------------------------------ decoding
  function u8(s) {
    const b = atob(s), a = new Uint8Array(b.length);
    for (let i = 0; i < b.length; i++) a[i] = b.charCodeAt(i);
    return a;
  }
  function dec(m) {
    if (m._dec) return m._dec;
    const r = m.returns;
    const d = { echo: {}, detail: {}, cg: {}, srp: [] };
    for (const f of ['plain', 'phat']) {
      d.echo[f] = r.echo[f].map(u8);
      d.detail[f] = r.echo.detail[f].map(u8);
      d.detail[f + '_re'] = r.echo.detail[f + '_re'].map(u8);
    }
    d.cg.coarse = r.cg.coarse.img.map(u8);
    d.cg.fine = r.cg.fine.img.map(u8);
    d.srp = r.srp.slices.map((s) => u8(s.img));
    m._dec = d;
    return d;
  }
  // u8 = 255 * (1 - dB / floor): 255 = 0 dB, 0 = at or below the floor.
  const toDb = (v, floor) => floor * (1 - v / 255);

  // Colour map (viridis stops) for the correlogram and SRP maps; readable on both themes.
  const LUT = (() => {
    const stops = ['440154', '482878', '3e4989', '31688e', '26828e', '1f9e89', '35b779', '6ece58', 'b5de2b', 'fde725'].map((h) => [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)));
    const out = new Uint8ClampedArray(256 * 3);
    for (let i = 0; i < 256; i++) {
      const x = i / 255 * (stops.length - 1), k = Math.min(stops.length - 2, Math.floor(x)), f = x - k;
      for (let c = 0; c < 3; c++) out[i * 3 + c] = stops[k][c] * (1 - f) + stops[k + 1][c] * f;
    }
    return out;
  })();

  // ------------------------------------------------------------ chirp
  async function chirp() {
    const ctx = await ensureAudio();
    if (S.sync.offsetUs === null) { syncBurst(); status('Syncing the clock with the server… press Chirp again in a second.'); return; }
    if (S.run) { status('A calibration run is chirping; finish it first.', 'err'); return; }
    const spec = makeCall($('retcall').value);
    const src = ctx.createBufferSource();
    src.buffer = callBuffer(ctx, spec, parseFloat($('retvol').value));
    src.connect(ctx.destination);
    const when = ctx.currentTime + 0.12;
    src.start(when);
    const id = Date.now();
    send({ t: 'probe', id, server_us: serverUs(emissionPerfMs(ctx, when)), call: spec, temp_c: parseFloat($('temp').value) || 21, geometry: $('retgeom').value, motion_fraction: effFrac(spec, R.fracPct), still: R.still });
    R.pending = { id, at: performance.now() };
    // One search window spans -0.15..+0.45 s + the call: keep probes apart.
    $('retchirp').disabled = true;
    setTimeout(() => { $('retchirp').disabled = false; }, Math.max(1200, (spec.dur + 0.95) * 1000));
    status(R.still ? 'Chirped (holding still: a bias sample); waiting for the device audio…' : 'Chirped; waiting for the device audio…');
  }

  function status(t, cls) { const e = $('retstate'); e.textContent = t; e.className = 'small ' + (cls || ''); }

  // ------------------------------------------------------------ messages
  function handle(m) {
    switch (m.t) {
      case 'probe_ack': if (R.pending && m.id === R.pending.id) status('Waiting for the device audio…'); break;
      case 'probe_error':
        if (m.id === undefined || (R.pending && m.id === R.pending.id)) { status('Probe: ' + m.error, 'err'); R.pending = null; }
        else if (m.id === R.id) status('Probe ' + m.id + ': ' + m.error, 'err');
        break;
      case 'probe_list': {
        const have = new Set(R.list.map((x) => x.id));
        for (const p of m.probes || []) { if (!have.has(p.id)) R.list.push(p); if (p.still !== undefined) R.stillOf.set(p.id, !!p.still); }
        R.list.sort((a, b) => a.id - b.id);
        R.list = R.list.slice(-HISTORY);
        if (R.id === null && R.list.length) show(R.list[R.list.length - 1].id);
        else renderNav();
        break;
      }
      case 'probe_result': {
        R.cache.set(m.id, m);
        while (R.cache.size > HISTORY) R.cache.delete(R.cache.keys().next().value);
        const fresh = !R.stillOf.has(m.id);
        if (m.still !== undefined) R.stillOf.set(m.id, !!m.still);
        // A new still probe changes every other probe's bias correction.
        if (m.still && fresh) R.biasGen++;
        if ('motion' in m || 'motion_error' in m) putMotion(m, m.motion_fraction != null ? m.motion_fraction : m.motion && m.motion.fraction, false);
        if (m.still && fresh) requestBias();
        const sum = { id: m.id, server_us: m.server_us, accepted: m.accepted, reject: m.reject, snr_db: m.snr_db, az: m.direction && m.direction.az_deg, el: m.direction && m.direction.el_deg, still: !!m.still };
        R.list = R.list.filter((x) => x.id !== m.id).concat([sum]).sort((a, b) => a.id - b.id).slice(-HISTORY);
        const mine = R.pending && R.pending.id === m.id;
        if (mine) R.pending = null;
        if (mine || R.id === m.id || R.id === null) show(m.id);
        else renderNav();
        break;
      }
      case 'probe_motion': {
        if (m.still !== undefined) R.stillOf.set(m.id, !!m.still);
        putMotion(m, m.fraction, true);
        if (m.id === R.id) {
          const pm = R.cache.get(R.id);
          if (pm) renderStatus(pm);
          renderNav();
          if (R.view === 'motion') render(); else updateMotionOpts();
        }
        break;
      }
      case 'probe_motion_bias': {
        R.bias = m;
        if (R.biasDirty) { R.biasDirty = false; R.biasGen++; }
        if (R.view === 'motion') render(); else updateMotionOpts();
        break;
      }
    }
  }

  // Store a motion result under every fraction key it answers: the one it
  // reports and (for a probe_motion) the one this page asked for.
  function putMotion(m, f, reply) {
    const e = { motion: m.motion || null, error: m.motion_error || null, still: !!m.still, bias: m.motion_bias || null, fraction: f, gen: R.biasGen };
    const keys = new Set();
    if (f != null) keys.add(fkey(f));
    if (m.motion && m.motion.fraction != null) keys.add(fkey(m.motion.fraction));
    const req = R.motionReq.get(m.id);
    if (reply && req) { keys.add(req.key); R.motionReq.delete(m.id); }
    for (const k of keys) R.motion.set(m.id + '|' + k, e);
    // Keep the map bounded (20 probes x a few fractions).
    while (R.motion.size > 120) R.motion.delete(R.motion.keys().next().value);
  }
  function motionFor(id, spec) {
    const f = effFrac(spec, R.fracPct);
    return { f, key: fkey(f), e: R.motion.get(id + '|' + fkey(f)) };
  }
  // Ask the server to re-analyse a stored probe at the current fraction
  // (once per probe and fraction, unless 5 s pass without an answer).
  function requestMotion(id, f) {
    const key = fkey(f), now = performance.now(), q = R.motionReq.get(id);
    if (q && q.key === key && now - q.at < 5000) return;
    R.motionReq.set(id, { key, at: now });
    send({ t: 'probe_motion', id, fraction: f });
  }
  function requestBias() {
    const call = selectedCall();
    const msg = { t: 'probe_motion_bias' };
    if (call) { msg.call = call; msg.fraction = effFrac(call, R.fracPct); }
    send(msg);
  }

  function show(id) {
    R.id = id;
    const m = R.cache.get(id);
    if (!m) { send({ t: 'probe_get', id }); status('Loading probe…'); renderNav(); return; }
    if (R.cgMic === null && m.returns) {
      // Open the correlogram on the worst channel (a re-picked or dropped one counts as suspect).
      const order = { bad: 3, warn: 2, ok: 1, none: 0 };
      const score = (c) => (order[c.flag] || 0) + (c.repicked || c.dropped ? 1.5 : 0);
      R.cgMic = m.returns.ch.reduce((a, b) => (score(b) > score(a) ? b : a)).c;
    }
    renderStatus(m);
    renderNav();
    render();
  }

  function renderNav() {
    const i = R.list.findIndex((x) => x.id === R.id);
    $('retpos').textContent = R.list.length ? `${i + 1} / ${R.list.length}${R.stillOf.get(R.id) ? ' · still' : ''}` : '–';
    $('retprev').disabled = i <= 0;
    $('retnext').disabled = i < 0 || i >= R.list.length - 1;
    const b = $('retbadge');
    const m = R.cache.get(R.id);
    if (!m) { b.textContent = R.list.length ? 'probe' : 'no probe'; b.className = 'badge'; return; }
    b.textContent = m.accepted ? 'pipeline would accept' : 'pipeline would reject';
    b.className = 'badge ' + (m.accepted ? 'good' : 'bad');
  }

  function renderStatus(m) {
    const e = $('retstate');
    const t = new Date(m.server_us / 1000).toLocaleTimeString();
    const parts = [];
    if (!m.accepted) parts.push(`<span class="err">Rejected: ${escapeHtml(m.reject || '?')}</span>`);
    const d = m.direction;
    if (d) parts.push(`Direction az ${fmt(d.az_deg)}°, el ${fmt(d.el_deg)}°, ~${fmt(d.range_mm / 1000, 2)} m · cone ±${fmt(d.cone68_deg, 2)}° (68%) / ±${fmt(d.cone95_deg, 2)}° (95%)${d.ambiguous ? ' · <span class="err">ambiguous</span>' : ''} · fit ${fmt(d.residual_rms_us, 1)} µs`);
    parts.push(`SNR ${fmt(m.snr_db, 0)} dB${m.latency_ms != null ? ` · latency ${fmt(m.latency_ms, 0)} ms` : ''} · ${escapeHtml(t)} · ${escapeHtml(m.geometry || '')} · computed in ${fmt(m.compute_ms, 0)} ms${R.stillOf.get(m.id) ? ' · <span class="tag" title="Recorded holding the phone still: a bias-calibration sample for the Motion view">still</span>' : ''}`);
    const r = m.returns;
    if (r && r.fit) {
      const name = (c) => `S${c.station} ${c.port}`;
      const bad = r.ch.filter((c) => c.flag === 'bad').map(name), warn = r.ch.filter((c) => c.flag === 'warn').map(name);
      let s = `Robust re-fit (${escapeHtml(r.fit_source)}): az ${fmt(r.fit.az)}°, el ${fmt(r.fit.el)}°, rms ${fmt(r.fit.rms_us, 1)} µs, ${r.fit.inliers}/${r.fit.observed} inliers`;
      if (r.fit_source === 'raw picks') parts.push('<span class="err">The geometric validation rejected these picks (they do not fit one source); shown as picked before it.</span>');
      if (r.fit_vs_pipeline_deg != null) s += ` · ${fmt(r.fit_vs_pipeline_deg)}° from the pipeline's`;
      if (r.fit_vs_srp_deg != null) s += ` · direct-slice SRP peak ${fmt(r.fit_vs_srp_deg)}° away`;
      if (r.fit_vs_env_deg != null) s += ` · envelope-only fit ${fmt(r.fit_vs_env_deg)}° away`;
      parts.push(s);
      if (r.first_arrival_us != null) parts.push(`<span class="err">The first strong arrival is ${fmt(-r.first_arrival_us / 1000, 2)} ms before the picks: the pipeline locked onto a later arrival (a reflection louder than the direct sound).</span>`);
      if (bad.length) parts.push(`<span class="err">Picks &gt; 30 µs off the geometry (aliasing?): ${bad.join(', ')}</span>`);
      if (warn.length) parts.push(`<span class="warn">Picks 5–30 µs off: ${warn.join(', ')}</span>`);
      // What the pipeline's geometric validation did (the picks above are the ones it kept).
      const was = (c) => (c.raw_us != null ? ` (was ${c.raw_us > 0 ? '+' : ''}${fmt(c.raw_us, 0)} µs)` : '');
      const rep = r.ch.filter((c) => c.repicked).map((c) => name(c) + was(c)), drop = r.ch.filter((c) => c.dropped).map((c) => name(c) + was(c));
      if (rep.length) parts.push(`<span class="warn">Re-picked at the array model's prediction: ${rep.join(', ')}</span>`);
      if (drop.length) parts.push(`<span class="warn">Dropped (no coherent peak where the array model puts it): ${drop.join(', ')}</span>`);
    }
    e.className = 'small';
    e.innerHTML = parts.join('<br>');
  }

  // ------------------------------------------------------------ view controls
  function seg(name, items, cur) {
    return `<div class="seg" data-opt="${name}">` + items.map(([v, l]) => `<button type="button" data-v="${v}" class="${String(v) === String(cur) ? 'on' : ''}">${l}</button>`).join('') + '</div>';
  }
  function renderOpts(m) {
    const o = $('retopts');
    let h = '';
    $('retmotionopts').classList.toggle('hidden', R.view !== 'motion');
    if (R.view === 'motion') updateMotionOpts();
    if (R.view === 'motion') {
      // Controls are static (index.html #retmotionopts) so the slider survives re-renders.
    } else if (R.view === 'echo') {
      h = seg('echoWin', [['detail', '±1 ms'], ['std', '−0.5–5 ms'], ['room', '0–10 ms']], R.echoWin)
        + seg('filter', [['plain', 'Matched'], ['phat', 'PHAT']], R.filter)
        + seg('floor', [[-30, '30 dB'], [-40, '40 dB'], [-60, '60 dB']], R.floor);
    } else if (R.view === 'cg') {
      const chs = m && m.returns ? [...m.returns.ch].sort((a, b) => a.station - b.station) : [];
      h = '<div class="seg mics" data-opt="cgMic">' + chs.map((c) => `<button type="button" data-v="${c.c}" class="${c.c === R.cgMic ? 'on' : ''} fl-${c.flag}" title="${c.port}">S${c.station}</button>`).join('') + '</div>'
        + seg('cgWin', [['fine', '±0.5 ms'], ['std', '−0.5–5 ms'], ['room', '0–10 ms']], R.cgWin)
        + seg('cgNorm', [[false, 'Coefficient'], [true, 'Per band']], R.cgNorm)
        + seg('cgRange', [[10, '10 dB'], [20, '20 dB'], [40, '40 dB']], R.cgRange);
    } else {
      h = seg('srpRange', [[10, '10 dB'], [20, '20 dB'], [30, '30 dB']], R.srpRange);
      if (R.srpSel !== null && m && m.returns) {
        const n = m.returns.srp.slices.length;
        h += `<label class="slider">Slice<input id="retslice" type="range" min="0" max="${n - 1}" step="1" value="${R.srpSel}"></label><button type="button" class="btn" id="retgrid">All slices</button>`;
      }
    }
    o.innerHTML = h;
    for (const g of o.querySelectorAll('.seg')) {
      const name = g.dataset.opt;
      for (const b of g.querySelectorAll('button')) {
        b.addEventListener('click', () => {
          const v = b.dataset.v;
          R[name] = (name === 'cgMic' || name === 'floor' || name === 'srpRange' || name === 'cgRange') ? Number(v) : name === 'cgNorm' ? v === 'true' : v;
          render();
        });
      }
    }
    const sl = $('retslice');
    if (sl) sl.addEventListener('input', () => { R.srpSel = Number(sl.value); render(); });
    const gb = $('retgrid');
    if (gb) gb.addEventListener('click', () => { R.srpSel = null; render(); });
  }

  // ------------------------------------------------------------ canvas helpers
  function canvas(heightFor) {
    const cv = $('retcanvas');
    const dpr = window.devicePixelRatio || 1;
    const w = cv.clientWidth || (cv.parentNode && cv.parentNode.clientWidth) || 320;
    const h = Math.round(heightFor(w));
    cv.style.height = h + 'px';
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return { ctx, w, h };
  }
  function flagColor(f) { return f === 'bad' ? css('--bad') : f === 'warn' ? css('--warn') : f === 'ok' ? css('--ok') : css('--muted'); }
  function niceStep(span, target) {
    const raw = span / target, p = Math.pow(10, Math.floor(Math.log10(raw)));
    for (const k of [1, 2, 2.5, 5, 10]) if (k * p >= raw) return k * p;
    return 10 * p;
  }
  function timeAxis(ctx, x0, x1, y, t0, t1) {
    const step = niceStep(t1 - t0, 6);
    ctx.fillStyle = css('--muted'); ctx.strokeStyle = css('--grid'); ctx.lineWidth = 1; ctx.font = '10px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    for (let t = Math.ceil(t0 / step) * step; t <= t1 + 1e-9; t += step) {
      const x = x0 + (t - t0) / (t1 - t0) * (x1 - x0);
      ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x, y + 3); ctx.stroke();
      ctx.fillText((t / 1000).toFixed(step < 100 ? 2 : step < 1000 ? 1 : 0), x, y + 4);
    }
    ctx.textAlign = 'right'; ctx.fillText('ms', x0 - 6, y + 15);
  }
  function tri(ctx, x, y, s) { ctx.beginPath(); ctx.moveTo(x - s, y); ctx.lineTo(x + s, y); ctx.lineTo(x, y + s * 1.4); ctx.closePath(); ctx.fill(); }
  // Hollow: a pick before the geometric validation (re-picked or dropped channel).
  function triO(ctx, x, y, s) { ctx.beginPath(); ctx.moveTo(x - s, y); ctx.lineTo(x + s, y); ctx.lineTo(x, y + s * 1.4); ctx.closePath(); ctx.lineWidth = 1.3; ctx.stroke(); }
  const rawFlag = (t) => (Math.abs(t) > 30 ? 'bad' : Math.abs(t) > 5 ? 'warn' : 'ok');

  // ------------------------------------------------------------ A. echogram
  const ECHO_WIN = { detail: [-1000, 1000], std: [-500, 5000], room: [0, 10000] };
  // Start earlier when the first strong arrival precedes the picks.
  function win(table, key, r) {
    const w = table[key].slice();
    if (key === 'std' && r.first_arrival_us != null) w[0] = Math.max(-2000, Math.min(w[0], r.first_arrival_us - 300));
    return w;
  }
  function drawEcho(m) {
    const r = m.returns, d = dec(m);
    const rows = [...r.ch].sort((a, b) => a.station - b.station);
    const { ctx, w, h } = canvas((w) => Math.max(330, Math.min(520, w * 1.15)));
    const L = 46, Rm = 6, T = 14, B = 30;
    const rh = (h - T - B) / rows.length;
    const [t0, t1] = win(ECHO_WIN, R.echoWin, r);
    const X = (t) => L + (t - t0) / (t1 - t0) * (w - L - Rm);
    const detail = R.echoWin === 'detail';
    const g = detail ? r.echo.detail : r.echo;
    const fl = r.echo.floor_db, floor = R.floor, fi = R.filter === 'plain' ? 0 : 1;
    // Each row's 0 is its geometry-predicted direct arrival.
    ctx.strokeStyle = css('--muted'); ctx.setLineDash([3, 3]); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(X(0), T - 2); ctx.lineTo(X(0), h - B); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = css('--muted'); ctx.font = '10px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'bottom';
    ctx.fillText('predicted direct', Math.min(Math.max(X(0), L + 40), w - 40), T - 2);
    rows.forEach((c, i) => {
      const y0 = T + i * rh, yb = y0 + rh - 2;
      const Y = (db) => yb - Math.max(0, Math.min(1, (db - floor) / -floor)) * (rh - 6);
      const flagged = c.flag === 'bad' || c.flag === 'warn';
      // Row label, tinted by the pick's flag (amber if the validation dropped the channel).
      ctx.fillStyle = flagged ? flagColor(c.flag) : c.dropped ? css('--warn') : css('--bg');
      ctx.globalAlpha = flagged || c.dropped ? 0.25 : 1;
      ctx.fillRect(0, y0 + 1, L - 4, rh - 2); ctx.globalAlpha = 1;
      ctx.fillStyle = c.used ? css('--ink') : css('--muted'); ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.font = '600 11px system-ui';
      ctx.fillText('S' + c.station, 3, y0 + rh * 0.36);
      ctx.font = '10px system-ui'; ctx.fillStyle = css('--muted'); ctx.fillText(c.port + (c.used ? '' : ' ✕'), 3, y0 + rh * 0.72);
      ctx.strokeStyle = css('--grid'); ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(L, yb + 1); ctx.lineTo(w - Rm, yb + 1); ctx.stroke();
      // Envelope (filled).
      const env = (detail ? d.detail : d.echo)[R.filter][c.c];
      const k0 = Math.max(0, Math.floor((t0 - g.t0_us) / g.dt_us)), k1 = Math.min(g.n - 1, Math.ceil((t1 - g.t0_us) / g.dt_us));
      ctx.beginPath(); ctx.moveTo(X(g.t0_us + k0 * g.dt_us), yb);
      for (let k = k0; k <= k1; k++) ctx.lineTo(X(g.t0_us + k * g.dt_us), Y(toDb(env[k], fl)));
      ctx.lineTo(X(g.t0_us + k1 * g.dt_us), yb); ctx.closePath();
      ctx.fillStyle = `rgba(${css('--heat')},0.30)`; ctx.fill();
      ctx.beginPath();
      for (let k = k0; k <= k1; k++) { const x = X(g.t0_us + k * g.dt_us), y = Y(toDb(env[k], fl)); if (k === k0) ctx.moveTo(x, y); else ctx.lineTo(x, y); }
      ctx.strokeStyle = css('--accent'); ctx.lineWidth = 1.2; ctx.stroke();
      // ±1 ms: the waveform (real part); a slipped pick sits on a neighbouring crest.
      if (detail) {
        const re = d.detail[R.filter + '_re'][c.c], mid = y0 + rh / 2;
        ctx.beginPath();
        for (let k = k0; k <= k1; k++) { const x = X(g.t0_us + k * g.dt_us), y = mid - (re[k] - 127.5) / 127 * (rh * 0.42); if (k === k0) ctx.moveTo(x, y); else ctx.lineTo(x, y); }
        ctx.strokeStyle = css('--muted'); ctx.globalAlpha = 0.7; ctx.lineWidth = 0.8; ctx.stroke(); ctx.globalAlpha = 1;
      }
      // Other peaks.
      ctx.fillStyle = css('--ink');
      for (const [t, db] of c.peaks[fi]) {
        if (t < t0 || t > t1 || db < floor) continue;
        ctx.beginPath(); ctx.arc(X(t), Y(db), 2.2, 0, 2 * Math.PI); ctx.fill();
      }
      // Envelope peak of the direct sound (hollow) and the pipeline's pick (triangle).
      if (c.env_us != null && c.env_us >= t0 && c.env_us <= t1) {
        const ke = Math.max(0, Math.min(g.n - 1, Math.round((c.env_us - g.t0_us) / g.dt_us)));
        ctx.strokeStyle = css('--ink'); ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(X(c.env_us), Y(toDb(env[ke], fl)), 3.5, 0, 2 * Math.PI); ctx.stroke();
      }
      if (c.raw_us != null) {
        const t = Math.max(t0, Math.min(t1, c.raw_us)), right = X(t) > w - 90;
        ctx.strokeStyle = flagColor(rawFlag(c.raw_us)); triO(ctx, X(t), y0 + 2, 4.5);
        ctx.fillStyle = flagColor(rawFlag(c.raw_us)); ctx.font = '600 10px system-ui'; ctx.textAlign = right ? 'right' : 'left'; ctx.textBaseline = 'top';
        ctx.fillText(`${c.dropped ? 'dropped' : 're-picked'}, was ${c.raw_us > 0 ? '+' : ''}${fmt(c.raw_us, 0)} µs`, X(t) + (right ? -7 : 7), y0 + 1);
      } else if (c.dropped) {
        ctx.fillStyle = css('--warn'); ctx.font = '600 10px system-ui'; ctx.textAlign = 'left'; ctx.textBaseline = 'top';
        ctx.fillText('dropped', L + 4, y0 + 1);
      }
      if (c.pick_us != null) {
        const t = Math.max(t0, Math.min(t1, c.pick_us));
        ctx.fillStyle = flagColor(c.flag);
        tri(ctx, X(t), y0 + 2, 4.5);
        if (flagged && c.raw_us == null) {
          const right = X(t) > w - 70;
          ctx.font = '600 10px system-ui'; ctx.textAlign = right ? 'right' : 'left'; ctx.textBaseline = 'top';
          ctx.fillText(`${c.pick_us > 0 ? '+' : ''}${fmt(c.pick_us, 1)} µs`, X(t) + (right ? -7 : 7), y0 + 1);
        }
      }
    });
    timeAxis(ctx, L, w - Rm, h - B + 2, t0, t1);
    renderEchoTable(r);
  }

  function renderEchoTable(r) {
    const fi = R.filter === 'plain' ? 0 : 1;
    const v = (x, d = 1) => (x == null ? '–' : fmt(x, d));
    const rows = [...r.ch].sort((a, b) => a.station - b.station).map((c) => {
      const pk = c.peaks[fi].slice(0, 2).map(([t, db]) => `${(t / 1000).toFixed(2)} ms ${fmt(db - c.direct_db[fi], 0)} dB`).join('<br>');
      const was = c.raw_us != null ? `, was ${c.raw_us > 0 ? '+' : ''}${fmt(c.raw_us, 0)}` : '';
      const note = c.repicked ? `re-picked${was}` : c.dropped ? `dropped${was}` : FLAG_TXT[c.flag] || '';
      return `<tr><td>S${c.station} · ${c.port}${c.used ? '' : ' <span class="muted">(unused)</span>'}</td><td class="fl-${c.dropped ? 'warn' : c.flag}">${v(c.pick_us)}<span class="pm">${note}</span></td><td>${v(c.pipe_res_us)}</td><td>${v(c.env_us)}</td><td>${v(c.snr_db, 0)}</td><td class="peaks">${pk || '–'}</td></tr>`;
    }).join('');
    $('retinfo').innerHTML = `<div class="tablewrap"><table class="rettable"><tr><th>Station · port</th><th>pick − pred µs</th><th>pipeline res µs</th><th>env − pred µs</th><th>SNR dB</th><th>strongest other peaks</th></tr>${rows}</table></div>`
      + `<p class="small muted">One row per microphone; 0 = its direct arrival predicted from the robust re-fit of the source. ▼ the pipeline's pick (green ok, amber 5–30 µs off, red &gt; 30 µs: a cycle slip, i.e. aliasing), ▽ where a channel's pick was before the pipeline's geometric validation re-picked it at the array model's prediction or dropped it, ○ the envelope peak, • the strongest other peaks (echoes, or pulse sidelobes near −31 dB; the pulse is ~${fmt(2 * r.pulse_us, 0)} µs to its first null). dB re the loudest channel's direct sound. "pipeline res" is the pick against the pipeline's own (least-squares) direction fit. ±1 ms adds the waveform.</p>`;
  }

  // ------------------------------------------------------------ B. correlogram
  const CG_WIN = { fine: [-500, 500], std: [-500, 5000], room: [0, 10000] };
  function drawCg(m) {
    const r = m.returns, d = dec(m);
    const ch = r.ch.find((c) => c.c === R.cgMic) || r.ch[0];
    const nb = r.cg.bands.length;
    const { ctx, w, h } = canvas((w) => Math.max(260, Math.min(420, w * 0.85)));
    const L = 40, Rm = 18, T = 16, B = 30;
    const g = R.cgWin === 'fine' ? r.cg.fine : r.cg.coarse;
    const img = (R.cgWin === 'fine' ? d.cg.fine : d.cg.coarse)[ch.c];
    const [t0, t1] = win(CG_WIN, R.cgWin, r);
    const k0 = Math.max(0, Math.round((t0 - g.t0_us) / g.dt_us)), k1 = Math.min(g.n - 1, Math.round((t1 - g.t0_us) / g.dt_us));
    const ncol = k1 - k0 + 1, fl = r.cg.floor_db;
    const off = document.createElement('canvas'); off.width = ncol; off.height = nb;
    const octx = off.getContext('2d'), id = octx.createImageData(ncol, nb);
    for (let b = 0; b < nb; b++) {
      let rowMax = 0;
      if (R.cgNorm) for (let k = k0; k <= k1; k++) rowMax = Math.max(rowMax, img[b * g.n + k]);
      for (let k = k0; k <= k1; k++) {
        // dB (re a perfect copy, or re the band's peak), shown over the chosen range.
        const db = toDb(img[b * g.n + k], fl) - (R.cgNorm ? toDb(rowMax, fl) : 0);
        const v = Math.round(255 * Math.max(0, Math.min(1, 1 + db / R.cgRange)));
        const p = ((nb - 1 - b) * ncol + (k - k0)) * 4; // band 0 at the bottom
        id.data[p] = LUT[v * 3]; id.data[p + 1] = LUT[v * 3 + 1]; id.data[p + 2] = LUT[v * 3 + 2]; id.data[p + 3] = 255;
      }
    }
    octx.putImageData(id, 0, 0);
    const pw = w - L - Rm, ph = h - T - B;
    const X = (t) => L + (t - t0) / (t1 - t0) * pw;
    // Columns are samples: stretch so their centres land on their times.
    const colW = pw / Math.max(1, ncol - 1);
    ctx.save(); ctx.beginPath(); ctx.rect(L, T, pw, ph); ctx.clip();
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(off, 0, 0, ncol, nb, L - colW / 2, T, pw + colW, ph);
    ctx.restore();
    const Yb = (b) => T + (nb - 1 - b + 0.5) / nb * ph;
    // Prediction, pick and each band's ridge peak.
    ctx.strokeStyle = '#ffffff'; ctx.setLineDash([3, 3]); ctx.lineWidth = 1; ctx.globalAlpha = 0.8;
    ctx.beginPath(); ctx.moveTo(X(0), T); ctx.lineTo(X(0), T + ph); ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1;
    if (ch.raw_us != null && ch.raw_us >= t0 && ch.raw_us <= t1) { ctx.strokeStyle = flagColor(rawFlag(ch.raw_us)); triO(ctx, X(ch.raw_us), T - 7, 4.5); }
    if (ch.pick_us != null && ch.pick_us >= t0 && ch.pick_us <= t1) { ctx.fillStyle = flagColor(ch.flag); tri(ctx, X(ch.pick_us), T - 7, 4.5); }
    ch.band_us.forEach((t, b) => {
      if (t == null || t < t0 || t > t1) return;
      ctx.beginPath(); ctx.arc(X(t), Yb(b), 3, 0, 2 * Math.PI);
      ctx.fillStyle = '#ffffff'; ctx.fill(); ctx.strokeStyle = '#000000'; ctx.lineWidth = 1; ctx.stroke();
    });
    // Axes and colour bar.
    ctx.fillStyle = css('--muted'); ctx.font = '10px system-ui'; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
    r.cg.bands.forEach(([lo, hi], b) => { if (b % 2 === 0 || nb <= 8) ctx.fillText(((lo + hi) / 2000).toFixed(1), L - 4, Yb(b)); });
    ctx.save(); ctx.translate(8, T + ph / 2); ctx.rotate(-Math.PI / 2); ctx.textAlign = 'center'; ctx.fillText('kHz', 0, 0); ctx.restore();
    timeAxis(ctx, L, L + pw, T + ph + 2, t0, t1);
    for (let i = 0; i < ph; i++) { const v = Math.round(255 * (1 - i / ph)); ctx.fillStyle = `rgb(${LUT[v * 3]},${LUT[v * 3 + 1]},${LUT[v * 3 + 2]})`; ctx.fillRect(w - 12, T + i, 8, 1.5); }
    ctx.fillStyle = css('--muted'); ctx.textAlign = 'right'; ctx.textBaseline = 'bottom'; ctx.fillText('0 dB', w, T - 2);
    ctx.textBaseline = 'top'; ctx.fillText('−' + R.cgRange, w, T + ph + 2);
    renderCgInfo(r, ch);
  }

  function renderCgInfo(r, ch) {
    const v = (x) => (x == null ? '–' : fmt(x, 0));
    const all = [...r.ch].sort((a, b) => a.station - b.station).map((c) => `<tr class="${c.c === ch.c ? 'sel' : ''}"><td>S${c.station} · ${c.port}</td><td>${v(c.spread_us)}</td><td>${v(c.spread_rel_us)}</td><td>${v(c.band_delay_us)}</td></tr>`).join('');
    const res = 2000 / ((r.band[1] - r.band[0]) / (r.cg.bands.length + 1)); // ridge half-width to first null, ms
    $('retinfo').innerHTML = `<p class="small"><b>S${ch.station} · ${ch.port}</b>: sub-band arrival spread ${ch.spread_us == null ? '–' : fmt(ch.spread_us, 0) + ' µs'} (${ch.spread_rel_us == null ? '–' : fmt(ch.spread_rel_us, 0) + ' µs'} after removing the array median per band).</p>`
      + `<div class="tablewrap"><table class="rettable"><tr><th>Station · port</th><th>spread µs</th><th>vs array µs</th><th>mean µs</th></tr>${all}</table></div>`
      + `<p class="small muted">Frequency (${r.cg.bands.length} bands, low at the bottom) against delay re the predicted direct arrival; colour = normalised correlation with the call, 0 dB = a perfect delayed copy ("Per band" shifts each band's peak to 0 dB). A clean direct path is a vertical ridge at 0 (○ = each band's ridge peak). An echo more than ~${fmt(res, 1)} ms later is a second ridge; a nearer echo, interference or a side-lobe lock bends or breaks the ridge. Spread = weighted spread of the ○ positions.</p>`;
  }

  // ------------------------------------------------------------ C. spatial
  function drawSrp(m) {
    const r = m.returns, d = dec(m), s = r.srp;
    const single = R.srpSel !== null;
    const cw0 = $('retcanvas').clientWidth || 320;
    const cols = single ? 1 : (cw0 >= 520 ? 3 : 2);
    const rows = single ? 1 : Math.ceil(s.slices.length / cols);
    // An odd last map sits in the middle of its row.
    const { ctx, w, h } = canvas((w) => (single ? Math.min(w, 520) + 34 : rows * (w / cols + 30)));
    const cw = w / cols, chh = single ? h : h / rows;
    const rmax = (90 - s.el_min) / 90;
    const fit = r.fit;
    const idx = single ? [R.srpSel] : s.slices.map((_, i) => i);
    idx.forEach((si, n) => {
      const sl = s.slices[si], img = d.srp[si];
      const inRow = Math.min(cols, idx.length - Math.floor(n / cols) * cols);
      const cx = (n % cols) * cw + cw / 2 + (cols - inRow) * cw / 2, top = Math.floor(n / cols) * chh;
      const Rd = Math.min(cw, chh - 30) / 2 - 4, cy = top + 30 + Rd, Rh = Rd / rmax;
      // Same projection as drawSky(), extended below the horizon: r = (90 - el) / 90 * Rh.
      const P = (az, el) => { const rr = (90 - el) / 90 * Rh, a = az * Math.PI / 180; return [cx + rr * Math.cos(a), cy - rr * Math.sin(a)]; };
      ctx.fillStyle = css('--ink'); ctx.font = '600 11px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      ctx.fillText(sl.t0_ms < 0 ? `direct ±${Math.abs(sl.t0_ms)} ms` : `+${sl.t0_ms}–${sl.t1_ms} ms`, cx, top + 1);
      ctx.font = '10px system-ui'; ctx.fillStyle = css('--muted');
      ctx.fillText(`${sl.t0_ms < 0 ? 'ref.' : fmt(sl.level_db, 0) + ' dB'} · ${fmt(sl.az, 0)}°/${fmt(sl.el, 0)}° · ${fmt(sl.coh, 2)}`, cx, top + 14);
      // Map: u8 -> colour over the chosen range; transparent below it.
      const px = s.px, off = document.createElement('canvas'); off.width = px; off.height = px;
      const octx = off.getContext('2d'), id = octx.createImageData(px, px);
      for (let i = 0; i < px * px; i++) {
        const db = toDb(img[i], s.floor_db);
        if (img[i] === 0 || db < -R.srpRange) continue;
        const v = Math.round(255 * (1 + db / R.srpRange));
        id.data[i * 4] = LUT[v * 3]; id.data[i * 4 + 1] = LUT[v * 3 + 1]; id.data[i * 4 + 2] = LUT[v * 3 + 2]; id.data[i * 4 + 3] = 235;
      }
      octx.putImageData(id, 0, 0);
      ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, Rd, 0, 2 * Math.PI); ctx.fillStyle = css('--sky'); ctx.fill(); ctx.clip();
      // A slice more than 30 dB below the direct sound holds nothing worth a colour scale: fade it.
      ctx.globalAlpha = sl.t0_ms >= 0 && sl.level_db < -30 ? 0.3 : 1;
      ctx.imageSmoothingEnabled = true; ctx.drawImage(off, cx - Rd, cy - Rd, 2 * Rd, 2 * Rd);
      ctx.restore();
      // Grid: horizon solid; 60, 30 and -20 deg dashed; outer edge = el_min.
      ctx.strokeStyle = css('--grid'); ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.arc(cx, cy, Rh, 0, 2 * Math.PI); ctx.stroke();
      ctx.setLineDash([2, 3]); ctx.lineWidth = 1;
      for (const el of [60, 30, -20]) { if (el <= s.el_min) continue; ctx.beginPath(); ctx.arc(cx, cy, (90 - el) / 90 * Rh, 0, 2 * Math.PI); ctx.stroke(); }
      ctx.setLineDash([]);
      ctx.beginPath(); ctx.arc(cx, cy, Rd, 0, 2 * Math.PI); ctx.stroke();
      // Fitted direct direction (+) and this slice's peak (o).
      if (fit) {
        const [x, y] = P(fit.az, fit.el);
        ctx.beginPath(); ctx.moveTo(x - 6, y); ctx.lineTo(x + 6, y); ctx.moveTo(x, y - 6); ctx.lineTo(x, y + 6);
        ctx.strokeStyle = '#ffffff'; ctx.lineWidth = 3.5; ctx.stroke();
        ctx.strokeStyle = css('--bad'); ctx.lineWidth = 1.6; ctx.stroke();
      }
      if (sl.t0_ms >= 0) {
        const [x, y] = P(sl.az, sl.el);
        ctx.strokeStyle = '#ffffff'; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(x, y, 5, 0, 2 * Math.PI); ctx.stroke();
      }
      if (n === 0) {
        ctx.fillStyle = css('--muted'); ctx.font = '9px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'bottom';
        ctx.fillText('rear +Y', cx, cy - Rh - 1); ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillText('+X', cx + Rh + 2, cy);
      }
    });
    // Tap a map to enlarge it; tap again to go back to all slices.
    $('retcanvas').onclick = (ev) => {
      if (R.view !== 'srp') return;
      if (single) { R.srpSel = null; render(); return; }
      const b = $('retcanvas').getBoundingClientRect();
      const row = Math.floor((ev.clientY - b.top) / chh);
      const inRow = Math.min(cols, s.slices.length - row * cols);
      const i = row * cols + Math.floor((ev.clientX - b.left - (cols - inRow) * cw / 2) / cw);
      if (i >= row * cols && i < Math.min(s.slices.length, (row + 1) * cols)) { R.srpSel = i; render(); }
    };
    $('retinfo').innerHTML = `<p class="small muted">Steered response power (delay-and-sum of the whitened matched-filter outputs, ${s.channels} microphones) in time slices after the direct sound, in the Directions plot's projection: centre = straight up, solid ring = horizon, outer edge = ${s.el_min}°, top = rear (+Y). Each map is scaled to its own peak (top ${R.srpRange} dB shown); the subtitle gives that peak re the direct sound, its azimuth/elevation and its coherence (how much of the slice's power one direction explains, 0–1). + = fitted direct direction, ○ = the slice's peak. Reflections show as spots in later slices: a ceiling near the centre, walls near the horizon, a floor or table below it. The later slices have the direct pulse (±${fmt(2 * r.pulse_us, 0)} µs) nulled; slices more than 30 dB below the direct sound are faded. Tap a map to enlarge it.</p>`;
  }


  // ------------------------------------------------------------ D. motion
  // Early vs late part of the call (core/src/motion.rs). The sky plot is the
  // Directions plot's projection (azimuthal equidistant, centre = zenith,
  // +Y up, +X right, extended below the horizon like the spatial maps),
  // magnified around the call's direction: the displacement is 0.01-10 deg.

  // Sky-plot coordinates in degrees (r = 90 - el; +X right, +Y up).
  function skyXY(az, el) { const r = 90 - el, a = az * Math.PI / 180; return [r * Math.cos(a), r * Math.sin(a)]; }
  // A tangent-plane step at (az, el) (d1 along increasing azimuth x cos el,
  // d2 along increasing elevation; deg) on the sky plot (deg): the local
  // Jacobian of the projection (motion.rs `delta_of`).
  function tanToSky(az, el, d1, d2) {
    const a = az * Math.PI / 180, eps = (90 - el) * Math.PI / 180;
    const k = Math.abs(Math.sin(eps)) > 1e-9 ? eps / Math.sin(eps) : 1;
    return [-d2 * Math.cos(a) - k * d1 * Math.sin(a), -d2 * Math.sin(a) + k * d1 * Math.cos(a)];
  }
  // 1-sigma ellipse of a 2x2 covariance (deg^2): {major, minor, angle deg from axis 1 toward axis 2}.
  function eig2(c) {
    const a = c[0][0], b = 0.5 * (c[0][1] + c[1][0]), d = c[1][1];
    const tr = 0.5 * (a + d), det = Math.sqrt(Math.max(0, 0.25 * (a - d) * (a - d) + b * b));
    const l1 = tr + det, l2 = tr - det;
    const ang = Math.abs(b) < 1e-30 && a >= d ? 0 : Math.atan2(l1 - a, b || 1e-30) * 180 / Math.PI;
    return { major: Math.sqrt(Math.max(0, l1)), minor: Math.sqrt(Math.max(0, l2)), angle: ang };
  }
  function dfmt(x) {
    // Degrees with sensible precision for 0.001..20 deg.
    if (x == null || !isFinite(x)) return '–';
    const a = Math.abs(x);
    return x.toFixed(a >= 10 ? 1 : a >= 1 ? 2 : a >= 0.1 ? 3 : 4);
  }
  // A grid or scale value with as many decimals as its step needs.
  function gfmt(x, step) {
    let d = Math.max(0, Math.ceil(-Math.log10(step) - 1e-9));
    if (Math.abs(step * Math.pow(10, d) - Math.round(step * Math.pow(10, d))) > 1e-6) d++;
    return x.toFixed(Math.min(4, d));
  }
  function arrow(ctx, x0, y0, x1, y1, head) {
    const L = Math.hypot(x1 - x0, y1 - y0);
    ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
    if (L < 2) return;
    const ux = (x1 - x0) / L, uy = (y1 - y0) / L, h = Math.min(head, 0.45 * L);
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x1 - h * ux + 0.5 * h * uy, y1 - h * uy - 0.5 * h * ux); ctx.lineTo(x1 - h * ux - 0.5 * h * uy, y1 - h * uy + 0.5 * h * ux); ctx.closePath(); ctx.fill();
  }

  function drawMotion(m, E) {
    const M = E.motion;
    const { ctx, w, h } = canvas((w) => Math.min(w, 460) + 62);
    const top = 46, size = h - top - 16, cx = w / 2, cy = top + size / 2;
    const az0 = M.az_deg, el0 = M.el_deg;
    const [se, sl] = M.segments;
    const pE = skyXY(se.az_deg, se.el_deg), pL = skyXY(sl.az_deg, sl.el_deg);
    const raw = M.raw, del = M.delta, b = M.bias;
    const add = (p, v) => [p[0] + v[0], p[1] + v[1]];
    // Bias-corrected late direction: the late one minus the bias.
    const pC = b ? add(pL, tanToSky(az0, el0, -b.d_deg[0], -b.d_deg[1])) : null;
    const tip = pC || pL;
    const tipEll = eig2(del.cov_deg2);
    // Window: everything drawn, with margin; at least +-0.02 deg.
    const kmax = (() => { const eps = (90 - el0) * Math.PI / 180; return Math.abs(Math.sin(eps)) > 1e-9 ? Math.max(1, eps / Math.sin(eps)) : 1; })();
    const pts = [[pE, 2 * se.ellipse.major_deg * kmax], [pL, 2 * sl.ellipse.major_deg * kmax], [tip, 2 * tipEll.major * kmax]];
    if (pC) pts.push([pL, 0]);
    const mx = 0.5 * (Math.min(...pts.map((q) => q[0][0])) + Math.max(...pts.map((q) => q[0][0])));
    const my = 0.5 * (Math.min(...pts.map((q) => q[0][1])) + Math.max(...pts.map((q) => q[0][1])));
    let hw = 0.02;
    for (const [p, ext] of pts) hw = Math.max(hw, 1.18 * (Math.max(Math.abs(p[0] - mx), Math.abs(p[1] - my)) + ext));
    const sc = (size / 2) / hw; // px per plot degree
    const X = (p) => cx + sc * (p[0] - mx), Y = (p) => cy - sc * (p[1] - my);
    // Frame and grid (clipped to the square).
    const x0 = cx - size / 2, y0 = top;
    ctx.save(); ctx.beginPath(); ctx.rect(x0, y0, size, size); ctx.fillStyle = css('--sky'); ctx.fill(); ctx.clip();
    const g = niceStep(2 * hw, 5);
    const r0 = 90 - el0;
    ctx.strokeStyle = css('--grid'); ctx.lineWidth = 1; ctx.fillStyle = css('--muted'); ctx.font = '9px system-ui';
    // Elevation circles (arcs near the view) and azimuth radials.
    const dAz = Math.min(180, (2.2 * hw / Math.max(r0 - 1.5 * hw, 1e-6)) * 180 / Math.PI);
    let nEl = 0;
    // Labels sit ~0.8 window half-widths from the data: elevation labels on
    // the left side, azimuth labels on the lower side.
    const side = Math.min(170, (0.8 * hw / Math.max(r0, 1e-6)) * 180 / Math.PI);
    for (let el = Math.ceil((el0 - 1.6 * hw) / g) * g; el <= el0 + 1.6 * hw + 1e-9 && nEl < 40; el += g, nEl++) {
      if (el > 90 + 1e-9 || el < -90) continue;
      ctx.setLineDash(Math.abs(el) < 1e-9 ? [] : [2, 3]);
      ctx.lineWidth = Math.abs(el) < 1e-9 ? 1.4 : 1;
      ctx.beginPath();
      for (let i = 0; i <= 96; i++) { const p = skyXY(az0 - dAz + 2 * dAz * i / 96, el); if (i === 0) ctx.moveTo(X(p), Y(p)); else ctx.lineTo(X(p), Y(p)); }
      ctx.stroke();
      const [a, b] = [skyXY(az0 - side, el), skyXY(az0 + side, el)];
      const lp = X(a) < X(b) ? a : b;
      ctx.textAlign = 'left'; ctx.textBaseline = 'bottom';
      ctx.fillText(`el ${gfmt(el, g)}°`, Math.max(x0 + 2, X(lp) + 3), Y(lp) - 1);
    }
    const ga = niceStep(Math.min(90, (2 * hw / Math.max(r0, 2 * hw)) * 180 / Math.PI), 4);
    let nAz = 0;
    for (let az = Math.ceil((az0 - dAz) / ga) * ga; az <= az0 + dAz + 1e-9 && nAz < 40; az += ga, nAz++) {
      const a = skyXY(az, Math.min(90, el0 + 3 * hw)), z = skyXY(az, el0 - 3 * hw);
      ctx.setLineDash([2, 3]); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(X(a), Y(a)); ctx.lineTo(X(z), Y(z)); ctx.stroke();
      const [a1, a2] = [skyXY(az, Math.min(90, el0 + 0.8 * hw)), skyXY(az, el0 - 0.8 * hw)];
      const lp = Y(a1) > Y(a2) ? a1 : a2;
      ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      if (nAz % 2 === 0 && r0 > 2 * hw) ctx.fillText(`az ${gfmt(((az % 360) + 360) % 360, ga)}°`, Math.min(x0 + size - 32, Math.max(x0 + 32, X(lp))), Y(lp) + 2);
    }
    ctx.setLineDash([]);
    if (r0 < 2 * hw) { const z = [0, 0]; ctx.fillStyle = css('--muted'); ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillRect(X(z) - 2, Y(z) - 0.5, 4, 1); ctx.fillRect(X(z) - 0.5, Y(z) - 2, 1, 4); ctx.fillText('zenith', X(z) + 4, Y(z)); }
    // Ellipses in the tangent plane at the call's direction -> sky plot.
    const ellipse = (p, major, minor, angDeg, k) => {
      const a = angDeg * Math.PI / 180;
      ctx.beginPath();
      for (let i = 0; i <= 64; i++) {
        const t = 2 * Math.PI * i / 64;
        const d1 = k * (major * Math.cos(t) * Math.cos(a) - minor * Math.sin(t) * Math.sin(a));
        const d2 = k * (major * Math.cos(t) * Math.sin(a) + minor * Math.sin(t) * Math.cos(a));
        const q = add(p, tanToSky(az0, el0, d1, d2));
        if (i === 0) ctx.moveTo(X(q), Y(q)); else ctx.lineTo(X(q), Y(q));
      }
      ctx.closePath();
    };
    // The difference's 1-sigma ellipse at the tip (all terms: noise x chi^2, range, array model, bias).
    ellipse(tip, tipEll.major, tipEll.minor, tipEll.angle, 1);
    ctx.fillStyle = `rgba(${css('--heat')},0.14)`; ctx.fill(); ctx.strokeStyle = css('--cone'); ctx.lineWidth = 1; ctx.setLineDash([4, 3]); ctx.stroke(); ctx.setLineDash([]);
    const segColor = [css('--accent'), css('--warn')];
    [se, sl].forEach((sg, i) => {
      const p = i ? pL : pE;
      ctx.strokeStyle = segColor[i];
      ellipse(p, sg.ellipse.major_deg, sg.ellipse.minor_deg, sg.ellipse.angle_deg, 2); ctx.globalAlpha = 0.45; ctx.lineWidth = 1; ctx.setLineDash([2, 3]); ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1;
      ellipse(p, sg.ellipse.major_deg, sg.ellipse.minor_deg, sg.ellipse.angle_deg, 1); ctx.lineWidth = 1.6; ctx.stroke();
    });
    // Arrows: raw early -> late; bias-corrected (dashed) and the bias (dotted).
    const head = 9;
    if (pC) {
      ctx.strokeStyle = css('--muted'); ctx.fillStyle = css('--muted'); ctx.lineWidth = 1; ctx.setLineDash([1.5, 2.5]);
      ctx.beginPath(); ctx.moveTo(X(pC), Y(pC)); ctx.lineTo(X(pL), Y(pL)); ctx.stroke(); ctx.setLineDash([]);
    }
    ctx.strokeStyle = css('--ink'); ctx.fillStyle = css('--ink'); ctx.lineWidth = 1.8;
    arrow(ctx, X(pE), Y(pE), X(pL), Y(pL), head);
    if (pC) { ctx.strokeStyle = css('--ok'); ctx.fillStyle = css('--ok'); ctx.lineWidth = 2; ctx.setLineDash([5, 3]); arrow(ctx, X(pE), Y(pE), X(pC), Y(pC), head); ctx.setLineDash([]); }
    [pE, pL].forEach((p, i) => { ctx.fillStyle = segColor[i]; ctx.beginPath(); ctx.arc(X(p), Y(p), 3.6, 0, 2 * Math.PI); ctx.fill(); ctx.strokeStyle = css('--card'); ctx.lineWidth = 1; ctx.stroke(); });
    ctx.restore();
    ctx.strokeStyle = css('--line'); ctx.lineWidth = 1; ctx.beginPath(); ctx.rect(x0, y0, size, size); ctx.stroke();
    // Scale bar (bottom left) in plot degrees: 1 deg of elevation = 1 deg here.
    const L = niceStep(hw * 0.9, 2), lx = x0 + 10, ly = y0 + size - 12;
    ctx.strokeStyle = css('--ink'); ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(lx, ly); ctx.lineTo(lx + L * sc, ly); ctx.moveTo(lx, ly - 4); ctx.lineTo(lx, ly + 4); ctx.moveTo(lx + L * sc, ly - 4); ctx.lineTo(lx + L * sc, ly + 4); ctx.stroke();
    ctx.fillStyle = css('--ink'); ctx.font = '600 10px system-ui'; ctx.textAlign = 'left'; ctx.textBaseline = 'bottom';
    ctx.fillText(`${gfmt(L, L)}°`, lx, ly - 5);
    // Locator: the whole sky (horizon ring), the zoom window marked.
    const ri = Math.max(18, Math.min(30, size * 0.09)), ix = x0 + size - ri - 6, iy = y0 + ri + 6, Rh = ri / (130 / 90);
    ctx.fillStyle = css('--card'); ctx.beginPath(); ctx.arc(ix, iy, ri + 4, 0, 2 * Math.PI); ctx.fill();
    ctx.strokeStyle = css('--grid'); ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(ix, iy, Rh, 0, 2 * Math.PI); ctx.stroke();
    ctx.beginPath(); ctx.arc(ix, iy, ri, 0, 2 * Math.PI); ctx.setLineDash([1.5, 2]); ctx.stroke(); ctx.setLineDash([]);
    const c0 = skyXY(az0, el0), q = Rh / 90, bx = ix + c0[0] * q, by = iy - c0[1] * q, bs = Math.max(3, hw * q);
    ctx.strokeStyle = css('--bad'); ctx.lineWidth = 1.4; ctx.beginPath(); ctx.rect(bx - bs, by - bs, 2 * bs, 2 * bs); ctx.stroke();
    ctx.fillStyle = css('--muted'); ctx.font = '8px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'bottom'; ctx.fillText('+Y', ix, iy - ri - 1);
    // Legend and headline above the plot.
    const khz = (bnd) => `${fmt(bnd[0] / 1000, 1)}–${fmt(bnd[1] / 1000, 1)} kHz`;
    ctx.font = '600 12px system-ui'; ctx.textAlign = 'left'; ctx.textBaseline = 'top'; ctx.fillStyle = css('--ink');
    ctx.fillText(`Δ ${dfmt(del.angle_deg)}° ± ${dfmt(del.sigma_deg)}° · ${fmt(del.rate_deg_s, del.rate_deg_s < 10 ? 2 : 1)} ± ${fmt(del.rate_sigma_deg_s, del.rate_sigma_deg_s < 10 ? 2 : 1)} °/s · Δ/σ ${fmt(del.significance, 1)}`, 2, 2);
    ctx.font = '10px system-ui';
    ctx.fillStyle = segColor[0]; ctx.fillText(`● early ${fmt(se.t0_ms, 0)}–${fmt(se.t1_ms, 0)} ms · ${khz(se.band_hz)}`, 2, 18);
    ctx.fillStyle = segColor[1]; ctx.fillText(`● late ${fmt(sl.t0_ms, 0)}–${fmt(sl.t1_ms, 0)} ms · ${khz(sl.band_hz)}`, 2, 31);
    ctx.textAlign = 'right'; ctx.fillStyle = css('--muted');
    ctx.fillText(b ? '→ raw  ⇢ bias-corrected' : '→ early to late', w - 2, 18);
    ctx.fillText('shaded: 1σ of Δ', w - 2, 31);
  }

  function renderMotionInfo(m, E, pending) {
    const v = (x, d) => (x == null ? '–' : fmt(x, d));
    if (!E || !E.motion) {
      const err = E && E.error ? escapeHtml(E.error) : pending ? 'Re-analysing this probe at the new fraction…' : 'No motion estimate for this probe.';
      $('retinfo').innerHTML = `<p class="small ${E && E.error ? 'err' : 'muted'}">${err}</p>` + motionHelp();
      bindHelp();
      return;
    }
    const M = E.motion, d = M.delta, r = M.raw, b = M.bias;
    const [se, sl] = M.segments;
    const rate = (x, s) => `${v(x, Math.abs(x) < 10 ? 2 : 1)} ± ${v(s, Math.abs(s) < 10 ? 2 : 1)}`;
    const p = d.p_value < 0.001 ? 'p &lt; 0.001' : `p = ${v(d.p_value, 3)}`;
    const verdict = d.mahalanobis > 2.45 ? '<span class="warn">moved (p &lt; 5 %)</span>' : '<span class="muted">consistent with a still source</span>';
    const bearing = d.bearing_sigma_deg >= 90 ? 'undetermined' : `${v(d.bearing_deg, 0)}° ± ${v(d.bearing_sigma_deg, 0)}°`;
    let h = `<div class="motionsum">Δ ${dfmt(d.angle_deg)}° ± ${dfmt(d.sigma_deg)}° · ${rate(d.rate_deg_s, d.rate_sigma_deg_s)} °/s<div class="sub">Δ/σ ${v(d.significance, 2)} · ${p} · ${verdict}${b ? ' · bias-corrected' : ''}</div></div>`;
    if (M.note) h += `<p class="small warn">${escapeHtml(M.note)}</p>`;
    if (E.still) h += '<p class="small"><span class="tag">still</span> This probe is a bias-calibration sample (recorded holding still).</p>';
    const rows = [
      ['Angle early → late', `${dfmt(d.angle_deg)}° ± ${dfmt(d.sigma_deg)}° <span class="pm">noise alone ± ${dfmt(d.sigma_noise_deg)}°</span>`],
      ['Angular speed', `${rate(d.rate_deg_s, d.rate_sigma_deg_s)} °/s`],
      ['along azimuth (× cos el)', `${rate(d.rate_az_deg_s, d.rate_az_sigma_deg_s)} °/s <span class="pm">Δaz·cos el ${dfmt(d.d_deg[0])}°</span>`],
      ['along elevation', `${rate(d.rate_el_deg_s, d.rate_el_sigma_deg_s)} °/s <span class="pm">Δel ${dfmt(d.d_deg[1])}°</span>`],
      ['Travel on the sky plot', `${bearing} <span class="pm">clockwise from up (+Y, rear)</span>`],
      ['Significance', `Δ/σ ${v(d.significance, 2)} · Mahalanobis ${v(d.mahalanobis, 2)} · ${p}`],
      ['Arrival differences', `χ²/dof ${v(M.chi2_dof, 2)} (${M.dof} dof)${M.chi2_dof > 1 ? ' <span class="pm">σ scaled by √(χ²/dof)</span>' : ''}`],
      ['Time between parts', `${v(M.dt_ms, 1)} ms <span class="pm">timing centres; nominal (1 − f)·duration ${v(M.dt_nominal_ms, 1)} ms</span>`],
      ['Same spectrum in both parts', M.same_spectrum ? '<span class="ok">yes</span>' : '<span class="warn">no</span>'],
      ['Range (shared)', `${v(M.range_mm / 1000, 2)} m`],
    ];
    if (b) {
      rows.push(['Raw (before bias)', `${dfmt(r.angle_deg)}° ± ${dfmt(r.sigma_deg)}° · ${rate(r.rate_deg_s, r.rate_sigma_deg_s)} °/s · Δ/σ ${v(r.significance, 2)}`]);
      rows.push(['Bias subtracted', `Δaz·cos el ${dfmt(b.d_deg[0])}°, Δel ${dfmt(b.d_deg[1])}° (|${dfmt(b.angle_deg)}°|) <span class="pm">mean of ${b.n} still call${b.n === 1 ? '' : 's'} ${b.near ? 'within 25° of this direction' : 'of this call type (none near this direction)'}; their scatter ${dfmt(b.scatter_deg[0])}° / ${dfmt(b.scatter_deg[1])}°</span>`]);
    } else {
      rows.push(['Bias subtracted', '<span class="muted">none (no still calls of this call type and fraction yet)</span>']);
    }
    h += `<div class="tablewrap"><table class="rettable motion">${rows.map(([k, x]) => `<tr><td>${k}</td><td>${x}</td></tr>`).join('')}</table></div>`;
    const seg = (s) => [
      `${v(s.t0_ms, 1)}–${v(s.t1_ms, 1)} ms <span class="pm">centre ${v(s.centre_ms, 1)} ms</span>`,
      `${v(s.band_hz[0] / 1000, 2)}–${v(s.band_hz[1] / 1000, 2)} kHz <span class="pm">RMS ${v(s.rms_hz / 1000, 2)} kHz</span>`,
      `${v(s.snr_db, 0)} dB`,
      `${s.channels}`,
      `${v(s.az_deg, 2)}° / ${v(s.el_deg, 2)}°`,
      `±${dfmt(s.cone68_deg)}° / ±${dfmt(s.cone95_deg)}°`,
      `${v(s.rms_us, 2)} µs`,
    ];
    const names = ['Part of the call', 'Band', 'SNR (correlation)', 'Channels', 'Direction az / el', 'Cone 68 / 95 % (noise)', 'Fit residual RMS'];
    const a = seg(se), c = seg(sl);
    h += `<div class="tablewrap"><table class="rettable motion"><tr><th></th><th>Early</th><th>Late</th></tr>${names.map((n, i) => `<tr><td>${n}</td><td>${a[i]}</td><td>${c[i]}</td></tr>`).join('')}</table></div>`;
    h += `<p class="small muted">${escapeHtml(M.call)} · f = ${v(100 * M.fraction, 1)} % · computed in ${v(M.compute_ms, 0)} ms. Sky plot: the Directions plot's projection magnified around this call (scale bar in degrees; the small disc shows where); ● early and late directions with their 1σ (solid) and 2σ (dotted) ellipses from arrival noise alone (the array model's error moves both alike and cancels in their difference); the shaded ellipse is the difference's 1σ with everything included.</p>`;
    $('retinfo').innerHTML = h + motionHelp();
    bindHelp();
  }
  function motionHelp() {
    return `<details id="rethelp" class="small"${R.helpOpen ? ' open' : ''}><summary>How the Motion view works</summary>
<p><b>What it measures.</b> The direction of the first f of the call against that of the last f (f = 10–50 %, default one third). Each part's arrival at each microphone is found with that part of the call as the matched filter, anchored on the calibration pipeline's validated picks (so no part can slip a carrier cycle); both parts are fitted with the same channels, weights and range, so the array model's own error cancels in their difference. Angular speed = angle / time between the parts' timing centres. σ: arrival noise (measured before the call), scaled by √(χ²/dof) of the arrival differences, plus the range and array-model uncertainty (which grow with the angle), plus the bias's own uncertainty.</p>
<p><b>Reading it.</b> For a still source Δ/σ is about 1.25 on average and above 2.45 in 5 % of calls; above ~2.5 suggests real motion. The angle is never negative, so tiny "motions" are mostly noise. Birds move 2–5 °/s: 0.1–0.75° per call, at or below what this array resolves; swing the phone (tens of °/s) to see clear motion.</p>
<p><b>Frequency confound.</b> A chirp's first and last thirds are different bands (2–4.7 vs 7.3–10 kHz for the 2–10 kHz chirp), so anything frequency-dependent (diffraction by the towers, the board's reflection a few cm under the ports, the microphones' phase) looks like motion. The Motion calls repeat one 2–10 kHz sweep three times, so at f = 33 % both parts are the same sweep (the "2 up + 1 down" variant plays the last sweep time-reversed: the same spectrum, but the room's reverberation of the earlier sweeps, which arrives exactly one or two sweeps later, no longer lines up with it); the noise burst's parts have statistically the same spectrum. The bird tests are narrowband and their parts cover different frequencies.</p>
<p><b>Bias calibration.</b> Tick "holding still" and take at least 5 chirps per call type and fraction with the phone held still, from the directions you will test. The server stores each still call's early→late difference and subtracts the mean of the still calls within 25° of a probe's direction (else of all still calls of that call type and fraction), adding its uncertainty. "Mark this probe as still" adds a probe after the fact; "Clear still calls" starts over for the selected call type.</p></details>`;
  }
  function bindHelp() {
    const info = $('retinfo');
    const d = info.querySelector ? info.querySelector('#rethelp') : null;
    if (d && d.addEventListener) d.addEventListener('toggle', () => { R.helpOpen = d.open; });
  }

  // Motion controls (static in index.html): fraction label and alignment,
  // still checkbox, the bias estimate of the selected call type, buttons.
  function updateMotionOpts() {
    const m = R.cache.get(R.id);
    const spec = (m && m.call) || selectedCall();
    const f = effFrac(spec, R.fracPct);
    $('retfracval').textContent = R.fracPct === 33 || Math.abs(f - 1 / 3) < 1e-9 ? '33 %' : `${R.fracPct} %`;
    let note;
    if (!spec) note = '';
    else if (spec.kind === 'sweeps') note = onSweepBoundary(spec, f) ? `f = ${fmt(100 * f, 0)} % (aligned with the sweeps: both parts are the same sweep)` : `f = ${fmt(100 * f, 0)} % is not on a sweep boundary (every ${fmt(100 / spec.count, 1)} %): the parts differ in frequency`;
    else if (spec.kind === 'noise') note = `f = ${fmt(100 * f, 0)} %: the noise burst's parts have statistically the same spectrum`;
    else note = `f = ${fmt(100 * f, 0)} %: this call's parts cover different frequencies (frequency confound; use the bias calibration)`;
    const E = m ? motionFor(m.id, m.call).e : null;
    if (E && E.motion && E.motion.note && !(spec && spec.kind === 'sweeps' && onSweepBoundary(spec, f))) note = E.motion.note;
    $('retfracnote').textContent = note;
    $('retstill').checked = R.still;
    // Bias of the selected call type at this fraction.
    const call = selectedCall();
    const cf = effFrac(call, R.fracPct);
    const groups = (R.bias && R.bias.groups) || [];
    const label = callLabel(call);
    let gi = groups.find((x) => x.label === label && Math.abs(x.fraction - cf) < 0.002);
    if (!gi && groups.length === 1 && Math.abs(groups[0].fraction - cf) < 0.002 && !groups[0].label) gi = groups[0];
    let bh;
    if (!R.bias) bh = '<span class="muted">Bias estimate: asking the server…</span>';
    else if (!gi || !gi.n) bh = `<span class="muted">No still calls yet for ${escapeHtml(label || 'this call type')} at f = ${fmt(100 * cf, 0)} % (take ≥ 5 holding the phone still).</span>`;
    else {
      bh = `<b>Still-call bias</b> for ${escapeHtml(gi.label || label)}, f = ${fmt(100 * gi.fraction, 0)} %: n = ${gi.n}${gi.n < 5 ? ' <span class="warn">(fewer than 5)</span>' : ''} · Δaz·cos el ${dfmt(gi.d_deg[0])}°, Δel ${dfmt(gi.d_deg[1])}° · |mean| ${dfmt(gi.angle_deg)}° ± ${dfmt(gi.se_deg)}° · scatter ${dfmt(gi.scatter_deg[0])}° / ${dfmt(gi.scatter_deg[1])}°`;
    }
    if (R.bias && R.bias.total != null) bh += ` <span class="muted">· ${R.bias.total} still probe${R.bias.total === 1 ? '' : 's'} stored</span>`;
    $('retbias').innerHTML = bh;
    const ms = $('retmarkstill');
    ms.disabled = R.id === null;
    ms.textContent = R.stillOf.get(R.id) ? 'Unmark: not still' : 'Mark this probe as still';
  }

  // ------------------------------------------------------------ render
  function render() {
    for (const b of $('retviews').querySelectorAll('button')) b.classList.toggle('on', b.dataset.v === R.view);
    const m = R.cache.get(R.id);
    renderOpts(m);
    const cv = $('retcanvas');
    if (R.view !== 'srp') cv.onclick = null;
    if (R.view === 'motion' && m) {
      const { f, e } = motionFor(m.id, m.call);
      // Missing or stale (the still samples changed since): ask for it.
      const stale = !e || e.gen !== R.biasGen;
      if (stale && m.snr_db != null) requestMotion(m.id, f);
      try {
        if (e && e.motion) drawMotion(m, e);
        else {
          const { ctx, w, h } = canvas(() => 110);
          ctx.fillStyle = css('--muted'); ctx.font = '13px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
          ctx.fillText(e && e.error ? 'No motion estimate: ' + e.error : stale ? 'Re-analysing at f = ' + fmt(100 * f, 0) + ' %…' : 'No motion estimate for this probe', w / 2, h / 2);
        }
        renderMotionInfo(m, e, stale);
      } catch (err) {
        $('retinfo').textContent = 'Drawing failed: ' + err.message;
        throw err;
      }
      return;
    }
    if (!m || !m.returns) {
      const { ctx, w, h } = canvas(() => 110);
      ctx.fillStyle = css('--muted'); ctx.font = '13px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(m ? 'No returns for this probe (' + (m.reject || 'no call found') + ')' : 'Press Chirp to see the returns of one call.', w / 2, h / 2);
      $('retinfo').innerHTML = '';
      cv.onclick = null;
      return;
    }
    try {
      if (R.view === 'echo') drawEcho(m);
      else if (R.view === 'cg') drawCg(m);
      else drawSrp(m);
    } catch (e) {
      $('retinfo').textContent = 'Drawing failed: ' + e.message;
      throw e;
    }
  }

  // ------------------------------------------------------------ wiring
  $('retchirp').addEventListener('click', chirp);
  $('retprev').addEventListener('click', () => { const i = R.list.findIndex((x) => x.id === R.id); if (i > 0) show(R.list[i - 1].id); });
  $('retnext').addEventListener('click', () => { const i = R.list.findIndex((x) => x.id === R.id); if (i >= 0 && i < R.list.length - 1) show(R.list[i + 1].id); });
  for (const b of $('retviews').querySelectorAll('button')) b.addEventListener('click', () => { R.view = b.dataset.v; render(); });
  // Motion controls.
  $('retfrac').value = String(R.fracPct);
  $('retfrac').addEventListener('input', () => {
    R.fracPct = clampPct(Number($('retfrac').value));
    $('retfracval').textContent = `${R.fracPct} %`;
    clearTimeout(R.fracTimer);
    R.fracTimer = setTimeout(() => { store('pacal.motionFracPct', R.fracPct); requestBias(); render(); }, 300);
  });
  $('retstill').addEventListener('change', () => { R.still = !!$('retstill').checked; store('pacal.motionStill', R.still ? '1' : '0'); });
  $('retcall').addEventListener('change', () => { requestBias(); updateMotionOpts(); });
  $('retbiasclear').addEventListener('click', () => {
    const call = selectedCall();
    if (typeof confirm === 'function' && !confirm(`Clear the still calls of ${callLabel(call) || 'this call type'}?`)) return;
    R.biasDirty = true;
    send(call ? { t: 'probe_motion_bias_clear', call } : { t: 'probe_motion_bias_clear' });
  });
  $('retmarkstill').addEventListener('click', () => {
    if (R.id === null) return;
    R.biasDirty = true;
    send({ t: 'probe_still', id: R.id, still: !R.stillOf.get(R.id) });
  });
  window.addEventListener('resize', () => render());
  try { window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => render()); } catch (e) { /* old browsers */ }
  // After every (re)connect, fetch the server's probe history.
  setInterval(() => { if (S.wsReady && S.ws !== R.lastWs) { R.lastWs = S.ws; send({ t: 'probe_list' }); requestBias(); } }, 500);
  window.Returns = { handle, render, state: R };
  render();
})();
