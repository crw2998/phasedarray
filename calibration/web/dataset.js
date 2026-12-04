// Dataset screen: record real samples of randomized bird-like calls with a
// ground-truth direction from two reference chirps (server/src/dataset.rs,
// core/src/dataset.rs; file schema in calibration/DATASET.md). One sample =
// reference chirp, gap, 1-3 calls drawn by the server, gap, reference chirp,
// played with the phone held still. Start records samples back to back (a
// pause to move the phone between them) until Pause; the server saves them
// in the background. No calibration session is involved.
// Uses app.js globals: S, $, send, syncBurst, ensureAudio, callBuffer,
// emissionPerfMs, serverUs, deviceTempInUse, proj, sector, conePath, css,
// fmt, escapeHtml.
'use strict';
(function () {
  const D = {
    list: [], // dataset_list entries
    name: load('pacal.dsName') || 'thrush',
    info: null, // dataset_info of the selected dataset
    last: null, // last sample summary shown
  };
  const DEFAULTS = {
    thrush: { dur_s: 0.25, span_hz: 1500, mean_pitch_hz: [2000, 3500], harmonic: 0.1 },
    warbler: { dur_s: 0.075, dev_hz: 750, mean_pitch_hz: [5250, 6750], cycles: [3, 50], cycles_dist: 'log_uniform' },
  };
  const FLAG_TXT = { ok: 'ok', moved: 'moved', ref_rejected: 'reference chirp rejected' };

  // Per-viewer conveniences only (selected dataset, capture settings).
  function load(k) { try { return window.localStorage ? window.localStorage.getItem(k) : null; } catch (e) { return null; } }
  function store(k, v) { try { if (window.localStorage) window.localStorage.setItem(k, String(v)); } catch (e) { /* private mode */ } }
  for (const [id, key] of [['dscalls', 'pacal.dsCalls'], ['dsgap', 'pacal.dsGap'], ['dsthr', 'pacal.dsThr'], ['dsvol', 'pacal.dsVol'], ['dsmove', 'pacal.dsMove']]) {
    const v = load(key);
    if (v !== null && v !== '') $(id).value = v;
    $(id).addEventListener('change', () => store(key, $(id).value));
  }
  if (load('pacal.dsCue') === '0') $('dscue').checked = false;
  $('dscue').addEventListener('change', () => store('pacal.dsCue', $('dscue').checked ? '1' : '0'));

  function status(t, cls) { const e = $('dsstate'); e.textContent = t; e.className = 'small ' + (cls || ''); }
  function note(t, cls) { const e = $('dsnote'); e.textContent = t || ''; e.className = 'small dsnote ' + (cls || ''); }
  function counts(c) { return c ? `${c.total} sample${c.total === 1 ? '' : 's'}: ${c.ok} ok, ${c.flagged} flagged` : ''; }
  const khz = (f) => (f / 1000).toFixed(2);

  function genText(kind, g) {
    if (!g) return '';
    if (kind === 'thrush') return `Thrush whistle: ${Math.round(g.dur_s * 1000)} ms exponential glide spanning ${g.span_hz} Hz, mean pitch (arithmetic centre) ${khz(g.mean_pitch_hz[0])}–${khz(g.mean_pitch_hz[1])} kHz uniform, harmonic ${g.harmonic}.`;
    return `Warbler: ${Math.round(g.dur_s * 1000)} ms sinusoidal FM ±${g.dev_hz} Hz, carrier (mean pitch) ${khz(g.mean_pitch_hz[0])}–${khz(g.mean_pitch_hz[1])} kHz uniform, ${g.cycles[0]}–${g.cycles[1]} FM cycles ${g.cycles_dist === 'uniform' ? 'uniform' : 'log-uniform'}, random FM start phase.`;
  }
  function callText(spec) {
    if (!spec) return '';
    if (spec.kind === 'whistle') return `thrush ${khz(spec.f0)}→${khz(spec.f1)} kHz (mean ${khz((spec.f0 + spec.f1) / 2)} kHz)`;
    if (spec.kind === 'warbler') return `warbler ${khz(spec.fc)} kHz ±${spec.dev} Hz, ${spec.cycles.toFixed(1)} FM cycles`;
    return spec.kind;
  }

  // ------------------------------------------------------------ list / info
  function renderList() {
    const sel = $('dsname');
    const names = D.list.map((d) => d.name);
    if (!names.includes(D.name) && names.length) D.name = names[0];
    sel.innerHTML = D.list.map((d) => `<option value="${escapeHtml(d.name)}">${escapeHtml(d.name)} (${d.kind}, ${d.counts.total})</option>`).join('');
    sel.value = D.name;
    const cur = D.list.find((d) => d.name === D.name);
    $('dsgen').textContent = cur ? genText(cur.kind, cur.generator) : '';
    $('dsdl').href = `/api/datasets/${encodeURIComponent(D.name)}/archive.tar`;
    $('dsdl').classList.toggle('hidden', !cur);
  }
  function select(name) {
    if (R.on) pause('Paused: switched dataset.');
    D.name = name; store('pacal.dsName', name);
    D.info = null; D.last = null;
    renderList(); render();
    send({ t: 'dataset_get', name });
  }
  $('dsname').addEventListener('change', () => select($('dsname').value));

  // ------------------------------------------------------------ new dataset / ranges
  function showKind() {
    const k = $('dskind').value;
    for (const el of document.querySelectorAll('#dsform [data-kind]')) el.classList.toggle('hidden', el.dataset.kind !== k);
  }
  function fillForm(name, kind, g) {
    $('dsnew').value = name || '';
    $('dskind').value = kind;
    const d = Object.assign({}, DEFAULTS[kind], g || {});
    $('dsdur').value = Math.round(d.dur_s * 1000);
    $('dspmin').value = d.mean_pitch_hz[0]; $('dspmax').value = d.mean_pitch_hz[1];
    if (kind === 'thrush') { $('dsspan').value = d.span_hz; $('dsharm').value = d.harmonic; }
    else { $('dsdev').value = d.dev_hz; $('dscmin').value = d.cycles[0]; $('dscmax').value = d.cycles[1]; $('dscdist').value = d.cycles_dist; }
    showKind();
  }
  $('dskind').addEventListener('change', () => fillForm($('dsnew').value, $('dskind').value, null));
  $('dsfill').addEventListener('click', () => {
    const cur = D.list.find((d) => d.name === D.name);
    if (cur) fillForm(cur.name, cur.kind, cur.generator);
  });
  $('dsform').addEventListener('submit', (e) => {
    e.preventDefault();
    const kind = $('dskind').value, num = (id) => parseFloat($(id).value);
    const g = { dur_s: num('dsdur') / 1000, mean_pitch_hz: [num('dspmin'), num('dspmax')] };
    if (kind === 'thrush') Object.assign(g, { span_hz: num('dsspan'), harmonic: num('dsharm') });
    else Object.assign(g, { dev_hz: num('dsdev'), cycles: [num('dscmin'), num('dscmax')], cycles_dist: $('dscdist').value });
    const name = $('dsnew').value.trim().toLowerCase();
    $('dsformerr').textContent = '';
    D.saving = name;
    send({ t: 'dataset_save', name, kind, generator: g });
  });
  fillForm('', 'thrush', null);

  // ------------------------------------------------------------ record (continuous)
  // Start plays samples back to back until Pause: [soft tick] chirp, call(s),
  // chirp, then the move time, then the next sample. The next plan is asked
  // for when the current sample starts, and scheduled on the audio clock
  // right away; a sample's emissions are reported once it has played in full,
  // so Pause simply drops the one playing (its plan expires on the server).
  // Results come back a few seconds later, while later samples play.
  const CUE_LEAD_S = 0.8; // the tick plays this long before the first chirp (outside every sample's audio)
  const R = {
    on: false, ctx: null, lock: null, timer: null,
    cur: null, next: null, // scheduled samples: {plan_id, items, t0, end, sources, sent}
    asked: 0, // performance.now() of an unanswered dataset_plan, or 0
    retryAt: 0, // performance.now() before which no plan is asked for (server busy)
    nextStart: 0, // earliest audio-clock time of the next sample's first chirp
    saving: new Set(), // plan ids reported, result not back yet
    phase: '', played: 0, saved: 0, busy: '',
  };
  const moveS = () => { const v = parseFloat($('dsmove').value); return isFinite(v) ? Math.min(15, Math.max(1.5, v)) : 2.5; };

  function askPlan() {
    R.asked = performance.now();
    send({ t: 'dataset_plan', name: D.name, calls_per_sample: parseInt($('dscalls').value, 10), gap_s: parseFloat($('dsgap').value), moved_threshold_deg: parseFloat($('dsthr').value) });
  }

  async function start() {
    const ctx = await ensureAudio();
    if (S.sync.offsetUs === null) { syncBurst(); status('Syncing the clock with the server… press Start again in a second.'); return; }
    if (S.run) { status('A calibration run is chirping; finish it first.', 'err'); return; }
    if (R.on) return;
    Object.assign(R, { on: true, ctx, cur: null, next: null, asked: 0, retryAt: 0, phase: '', played: 0, saved: 0, busy: '' });
    R.nextStart = ctx.currentTime + 1.2;
    note('');
    askPlan();
    R.timer = setInterval(tick, 100);
    try { if (navigator.wakeLock) R.lock = await navigator.wakeLock.request('screen'); } catch (e) { /* optional */ }
    renderButton();
    tick();
  }

  // Stop now: the sample playing (and the one queued behind it) are dropped.
  function pause(why, cls) {
    if (!R.on) return;
    if (R.cur && R.ctx.currentTime >= R.cur.end) report(R.cur); // finished: keep it
    for (const smp of [R.cur, R.next]) {
      if (!smp || smp.sent) continue;
      for (const src of smp.sources) { try { src.stop(); } catch (e) { /* */ } try { src.disconnect(); } catch (e) { /* */ } }
    }
    Object.assign(R, { on: false, cur: null, next: null, asked: 0 });
    clearInterval(R.timer); R.timer = null;
    if (R.lock) { try { R.lock.release(); } catch (e) { /* */ } R.lock = null; }
    $('dsphase').classList.add('hidden');
    $('dsbar').style.width = '0%';
    renderButton();
    const w = why || 'Paused.';
    status(w + (/[.!?…]$/.test(w) ? '' : '.') + stillSaving(), cls || '');
  }
  $('dsrec').addEventListener('click', () => (R.on ? pause('Paused.') : start()));
  document.addEventListener('visibilitychange', () => { if (document.hidden && R.on) pause('Paused: the app went to the background.', 'warn'); });

  function renderButton() {
    const b = $('dsrec');
    b.textContent = R.on ? 'Pause' : 'Start recording';
    b.classList.toggle('primary', !R.on);
  }
  const savingText = () => (R.saving.size ? ` · ${R.saving.size} saving` : '');
  const stillSaving = () => (R.saving.size ? ` ${R.saving.size} sample${R.saving.size === 1 ? '' : 's'} still saving.` : '');

  // A plan arrived: schedule it on the audio clock after the current sample and the move time.
  function schedule(m) {
    if (!R.on || !R.asked) return; // paused meanwhile: the plan expires
    R.asked = 0; R.busy = '';
    const ctx = R.ctx, vol = parseFloat($('dsvol').value), cue = $('dscue').checked;
    const t0 = Math.max(R.nextStart, ctx.currentTime + (cue ? CUE_LEAD_S + 0.15 : 0.3));
    const sources = [];
    for (const it of m.items) {
      const src = ctx.createBufferSource();
      src.buffer = callBuffer(ctx, it.call, vol);
      src.connect(ctx.destination);
      src.start(t0 + it.offset_s);
      sources.push(src);
    }
    if (cue) sources.push(cueTone(ctx, t0 - CUE_LEAD_S, vol));
    const smp = { plan_id: m.plan_id, items: m.items, t0, end: t0 + m.total_s, sources, sent: false };
    if (R.cur) R.next = smp; else R.cur = smp;
    R.nextStart = smp.end + moveS();
    tick();
  }
  // The soft tick: 60 ms at 1.2 kHz, well below the chirps' level.
  function cueTone(ctx, when, vol) {
    const osc = ctx.createOscillator(), g = ctx.createGain();
    osc.frequency.value = 1200;
    g.gain.setValueAtTime(0, when);
    g.gain.linearRampToValueAtTime(0.12 * vol, when + 0.008);
    g.gain.setValueAtTime(0.12 * vol, when + 0.05);
    g.gain.linearRampToValueAtTime(0, when + 0.06);
    osc.connect(g); g.connect(ctx.destination);
    osc.start(when); osc.stop(when + 0.07);
    return osc;
  }

  // Played in full: report its emissions (mapped with the current output
  // timestamp and clock sync); the server cuts it once the device audio covers it.
  function report(smp) {
    if (smp.sent) return;
    smp.sent = true;
    if (!S.wsReady) { note('A sample was not saved: no connection to the server.', 'warn'); return; }
    const t = parseFloat($('temp').value);
    const emits = smp.items.map((it) => serverUs(emissionPerfMs(R.ctx, smp.t0 + it.offset_s)));
    send({ t: 'dataset_emits', plan_id: smp.plan_id, emits, temp_c: isFinite(t) ? t : null, temp_source: deviceTempInUse() ? 'device' : 'manual' });
    R.saving.add(smp.plan_id);
    R.played++;
  }

  function tick() {
    if (!R.on) return;
    const now = R.ctx.currentTime, pnow = performance.now();
    if (R.cur && now >= R.cur.end + 0.05) { report(R.cur); R.cur = R.next; R.next = null; }
    // The next plan is wanted once the current sample starts (or when there is none).
    const want = !R.next && (!R.cur || now >= R.cur.t0 - CUE_LEAD_S);
    if (want && !R.asked && pnow >= R.retryAt) askPlan();
    if (R.asked && pnow - R.asked > 5000) askPlan(); // lost (reconnect): ask again
    // What the person should do now.
    let phase, big, sub, frac;
    const c = R.cur;
    if (c && now >= c.t0 - CUE_LEAD_S) {
      const t = now - c.t0;
      const it = c.items.find((x) => t >= x.offset_s - 0.05 && t <= x.offset_s + x.call.dur + 0.05);
      phase = 'hold'; big = 'Hold still';
      sub = `${it ? (it.role === 'chirp' ? 'reference chirp' : 'call') : (t < 0 ? 'starting' : 'quiet')} · ${Math.max(0, c.end - now).toFixed(1)} s`;
      frac = Math.max(0, t) / (c.end - c.t0);
    } else {
      const until = (c ? c.t0 : R.nextStart) - CUE_LEAD_S;
      const left = until - now;
      phase = 'move'; big = 'Move';
      sub = left > 0 ? `to a new spot · next sample in ${left.toFixed(1)} s` : (R.busy || 'waiting for the server…');
      frac = 1 - Math.max(0, left) / moveS();
    }
    if (phase !== R.phase) {
      R.phase = phase;
      try { if (navigator.vibrate) navigator.vibrate(phase === 'hold' ? 40 : [30, 60, 30]); } catch (e) { /* */ }
    }
    const el = $('dsphase');
    el.classList.remove('hidden');
    el.className = 'dsphase ' + phase;
    el.innerHTML = `${big}<span class="sub">${escapeHtml(sub)}</span>`;
    $('dsbar').style.width = (Math.min(1, Math.max(0, frac)) * 100).toFixed(1) + '%';
    status(`Recording · ${R.played} played this run, ${R.saved} saved${savingText()}`);
  }

  // ------------------------------------------------------------ messages
  function handle(m) {
    switch (m.t) {
      case 'dataset_list':
        D.list = m.datasets || [];
        renderList();
        if (!D.info || D.info.name !== D.name) send({ t: 'dataset_get', name: D.name });
        if (D.saving) { $('dsformerr').textContent = ''; select(D.saving); D.saving = null; }
        break;
      case 'dataset_info':
        if (m.name !== D.name) break;
        D.info = m;
        D.last = (m.samples || [])[(m.samples || []).length - 1] || null;
        render();
        break;
      case 'dataset_plan': schedule(m); break;
      case 'dataset_ack': break;
      case 'dataset_result': {
        if (D.info && D.info.name === m.name) { D.info.samples.push(m.sample); D.info.counts = m.counts; }
        const e = D.list.find((d) => d.name === m.name);
        if (e) { e.counts = m.counts; renderList(); }
        if (m.name === D.name) D.last = m.sample;
        if (R.saving.delete(m.plan_id)) R.saved++;
        const f = m.sample.flag;
        note(f === 'ok' ? `Saved ${m.sample.sample_id}: ok.` : `Saved ${m.sample.sample_id} but flagged: ${FLAG_TXT[f] || f}. Go back to that spot for another sample.`, f === 'ok' ? 'okc' : 'warn');
        if (!R.on && !$('dsstate').classList.contains('err')) status('Paused.' + stillSaving());
        render();
        break;
      }
      case 'dataset_deleted':
        if (m.name === D.name) note(`Deleted ${m.sample_id}. It is kept on the server (deleted/) and left out of the dataset.`, 'okc');
        break;
      case 'dataset_error':
        if (D.saving) { $('dsformerr').textContent = m.error; D.saving = null; break; }
        if (m.code === 'busy') {
          // The server is behind on saving: ask again shortly.
          if (R.on && R.asked) { R.asked = 0; R.retryAt = performance.now() + 1500; R.busy = m.error + '; waiting…'; }
          break;
        }
        if (m.code === 'refused' || m.code === 'bad_plan') {
          if (m.plan_id !== null && m.plan_id !== undefined) R.saving.delete(m.plan_id);
          if (R.on) pause('Paused: ' + m.error, 'err'); else status(m.error, 'err');
          break;
        }
        if (m.plan_id !== null && m.plan_id !== undefined && R.saving.delete(m.plan_id)) {
          note('A sample was not saved: ' + m.error, 'warn');
          if (!R.on && !$('dsstate').classList.contains('err')) status('Paused.' + stillSaving());
          break;
        }
        note(m.error, 'err');
        break;
    }
  }

  // ------------------------------------------------------------ view
  function render() {
    const info = D.info;
    const c = info && info.counts;
    $('dsbadge').textContent = c ? `${c.ok} ok · ${c.flagged} flagged` : '–';
    $('dsbadge').className = 'badge' + (c && c.total ? (c.flagged > c.ok ? ' almost' : ' good') : '');
    const samples = (info && info.samples) || [];
    const ok = samples.filter((s) => s.flag === 'ok' && typeof s.az_deg === 'number');
    const below = ok.filter((s) => s.el_deg < 0).length;
    const cells = cellCounts(ok);
    const covered = cells.filter((x) => x.n > 0).length;
    $('dscounts').textContent = c ? `${counts(c)} · sky cells covered ${covered}/${cells.length}${below ? ` · ${below} below the horizon (drawn on the rim)` : ''}` : 'Loading…';
    renderLast();
    renderRecent();
    drawSky(samples, cells);
  }
  function cellCounts(ok) {
    const cells = (S.cells || []).map((x) => Object.assign({}, x, { n: 0 }));
    for (const s of ok) {
      const az = ((s.az_deg % 360) + 360) % 360, el = Math.max(0, s.el_deg);
      const k = cells.find((x) => el >= x.el_lo && el < (x.el_hi >= 90 ? 90.01 : x.el_hi) && az >= x.az_lo && az < x.az_hi);
      if (k) k.n++;
    }
    return cells;
  }
  function renderLast() {
    const s = D.last, el = $('dslast');
    if (!s) { el.innerHTML = '<span class="muted">No samples yet.</span>'; return; }
    const ref = (r, i) => r.accepted
      ? `Chirp ${i + 1}: az ${fmt(r.az_deg)}°, el ${fmt(r.el_deg)}°, cone ±${fmt(r.cone95_deg, 1)}° (95%), SNR ${fmt(r.snr_db, 0)} dB`
      : `<span class="err">Chirp ${i + 1}: rejected (${escapeHtml(r.reject || '')})</span>${typeof r.snr_db === 'number' ? `, SNR ${fmt(r.snr_db, 0)} dB` : ''}`;
    const f = s.flag;
    const range = s.source_mm && S.geometry.length ? (() => {
      const c = [0, 1, 2].map((k) => S.geometry.reduce((a, m) => a + m.pos_mm[k], 0) / S.geometry.length);
      return Math.hypot(s.source_mm[0] - c[0], s.source_mm[1] - c[1], s.source_mm[2] - c[2]) / 1000;
    })() : null;
    el.innerHTML = `<div><span class="tag ${f === 'ok' ? '' : 'bad'}">${escapeHtml(FLAG_TXT[f] || f)}</span> <span class="muted">${escapeHtml(s.sample_id)}</span></div>`
      + `<div class="motionsum">${typeof s.az_deg === 'number' ? `az ${fmt(s.az_deg)}° · el ${fmt(s.el_deg)}°${range ? ` · ~${fmt(range, 2)} m` : ''}` : 'no direction'}`
      + `${typeof s.agreement_deg === 'number' ? `<span class="sub"> · chirps agree to ${fmt(s.agreement_deg, 2)}° (limit ${fmt(parseFloat($('dsthr').value), 1)}°)</span>` : ''}</div>`
      + (s.refs || []).map((r, i) => `<div>${ref(r, i)}</div>`).join('')
      + `<div class="muted">Call${(s.calls || []).length > 1 ? 's' : ''}: ${(s.calls || []).map(callText).map(escapeHtml).join('; ')}</div>`
      + `<div class="row gap"><button type="button" class="btn danger" data-del="${escapeHtml(s.sample_id)}">Delete this sample</button>`
      + `<span class="muted">e.g. a chirp aliased off the ceiling, or the phone moved</span></div>`;
  }
  function renderRecent() {
    const samples = ((D.info && D.info.samples) || []).slice(-10).reverse();
    $('dsrecent').innerHTML = samples.map((s) => `<li><span><span class="tag ${s.flag === 'ok' ? '' : 'bad'}">${escapeHtml(FLAG_TXT[s.flag] || s.flag)}</span> `
      + `${escapeHtml(s.sample_id)} <span class="muted">${typeof s.az_deg === 'number' ? `az ${fmt(s.az_deg)}° el ${fmt(s.el_deg)}°` : 'no direction'}</span></span>`
      + `<button type="button" class="btn" data-del="${escapeHtml(s.sample_id)}">Delete</button></li>`).join('') || '<li class="muted">No samples yet.</li>';
  }
  function deleteSample(id) {
    if (!id || !D.name) return;
    if (!confirm(`Delete sample ${id} from "${D.name}"? It is moved aside on the server, not erased.`)) return;
    status(`Deleting ${id}…`);
    send({ t: 'dataset_delete', name: D.name, sample_id: id, reason: 'deleted from the Dataset screen' });
  }
  for (const box of ['dslast', 'dsrecent']) {
    $(box).addEventListener('click', (e) => {
      const b = e.target.closest('button[data-del]');
      if (b) deleteSample(b.getAttribute('data-del'));
    });
  }
  function drawSky(samples, cells) {
    const cv = $('dssky');
    const dpr = window.devicePixelRatio || 1;
    const size = cv.clientWidth || 300;
    if (cv.width !== Math.round(size * dpr)) { cv.width = Math.round(size * dpr); cv.height = Math.round(size * dpr); }
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size, size);
    const geo = { cx: size / 2, cy: size / 2, R: size / 2 - 26 };
    ctx.fillStyle = css('--sky'); ctx.beginPath(); ctx.arc(geo.cx, geo.cy, geo.R, 0, 2 * Math.PI); ctx.fill();
    for (const c of cells) {
      sector(ctx, geo, c.el_lo, c.el_hi, c.az_lo, c.az_hi);
      if (c.n > 0) { ctx.fillStyle = css('--cellok'); ctx.globalAlpha = Math.min(1, 0.35 + 0.15 * c.n); ctx.fill(); ctx.globalAlpha = 1; }
      else { ctx.fillStyle = css('--cellmiss'); ctx.fill(); }
    }
    ctx.strokeStyle = css('--grid'); ctx.lineWidth = 1;
    for (const el of [0, 30, 55, 75]) { ctx.beginPath(); ctx.arc(geo.cx, geo.cy, (90 - el) / 90 * geo.R, 0, 2 * Math.PI); ctx.stroke(); }
    for (let az = 0; az < 360; az += 45) { const p = proj(geo, az, 0); ctx.beginPath(); ctx.moveTo(geo.cx, geo.cy); ctx.lineTo(p[0], p[1]); ctx.stroke(); }
    ctx.fillStyle = css('--muted'); ctx.font = '11px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText('rear +Y', geo.cx, 10); ctx.fillText('front −Y', geo.cx, size - 10);
    ctx.textAlign = 'right'; ctx.fillText('+X', size - 2, geo.cy); ctx.textAlign = 'left'; ctx.fillText('−X', 2, geo.cy);
    for (const el of [30, 55]) ctx.fillText(el + '°', geo.cx + 3, geo.cy - (90 - el) / 90 * geo.R + 7);
    // Label directions: ok filled, flagged hollow; the last sample with its chirps' cones.
    for (const s of samples) {
      if (typeof s.az_deg !== 'number' || s === D.last) continue;
      const p = proj(geo, s.az_deg, s.el_deg);
      ctx.beginPath(); ctx.arc(p[0], p[1], 3.2, 0, 2 * Math.PI);
      if (s.flag === 'ok') { ctx.fillStyle = css('--dotold'); ctx.fill(); } else { ctx.strokeStyle = css('--bad'); ctx.lineWidth = 1.5; ctx.stroke(); }
    }
    const L = D.last;
    if (L && typeof L.az_deg === 'number') {
      ctx.strokeStyle = L.flag === 'ok' ? css('--cone') : css('--bad'); ctx.lineWidth = 1.5;
      for (const r of L.refs || []) if (r.accepted && typeof r.cone95_deg === 'number') { conePath(ctx, geo, r.az_deg, r.el_deg, Math.max(0.6, Math.min(40, r.cone95_deg))); ctx.stroke(); }
      const p = proj(geo, L.az_deg, L.el_deg);
      ctx.beginPath(); ctx.arc(p[0], p[1], 5, 0, 2 * Math.PI);
      ctx.fillStyle = L.flag === 'ok' ? css('--dot') : css('--bad'); ctx.fill();
    }
  }
  window.addEventListener('resize', () => render());

  window.Dataset = {
    handle,
    // (Re)connected: refresh the list (and the selected dataset); a plan
    // asked for before the drop is asked for again.
    // Results of samples reported on the old connection come back to it, not
    // here: they show up in the refreshed list instead.
    connected() {
      D.info = null; send({ t: 'dataset_list' });
      R.saving.clear();
      if (R.on && R.asked) askPlan();
    },
  };
  render();
})();
