// End-to-end check of the Returns mode against a local server, playing the
// phone: for every call `pacal-sim probe-device` announces in its schedule
// file, send a `probe` over the WebSocket (as the page does, before the call
// plays) and record the `probe_result`. Then check history (probe_list,
// probe_get). Writes one probe_result JSON per call to <outdir> (input for
// tools/returns_render.mjs) and a summary.json.
//
//   server:  PACAL_DEV_NO_AUTH=1 PACAL_BIND=127.0.0.1:8093 PACAL_DATA_DIR=/tmp/x pacal-server
//   device:  pacal-sim probe-device --url http://127.0.0.1:8093 --token-file T --schedule /tmp/x/sched.jsonl --calls 5
//   phone:   node calibration/tools/returns_e2e.mjs ws://127.0.0.1:8093/ws /tmp/x/sched.jsonl <outdir> [--calls 5]
import fs from 'node:fs';
import path from 'node:path';

const [url, schedFile, outDir] = process.argv.slice(2);
const want = Number((process.argv.indexOf('--calls') > 0 && process.argv[process.argv.indexOf('--calls') + 1]) || 5);
fs.mkdirSync(outDir, { recursive: true });
const ws = new WebSocket(url, { headers: { Origin: 'http://127.0.0.1' } });
const sent = new Map(); // id -> {at_ms, entry}
const results = [];
const others = [];
let schedPos = 0;
let pending = '';
const angle = (a1, e1, a2, e2) => {
  const u = (a, e) => [Math.cos(e) * Math.cos(a), Math.cos(e) * Math.sin(a), Math.sin(e)].map((x) => x);
  const r = Math.PI / 180, p = u(a1 * r, e1 * r), q = u(a2 * r, e2 * r);
  return Math.acos(Math.max(-1, Math.min(1, p[0] * q[0] + p[1] * q[1] + p[2] * q[2]))) / r;
};

function poll() {
  if (!fs.existsSync(schedFile)) return;
  const buf = fs.readFileSync(schedFile, 'utf8');
  pending += buf.slice(schedPos); schedPos = buf.length;
  const lines = pending.split('\n'); pending = lines.pop();
  for (const l of lines) {
    if (!l.trim()) continue;
    const e = JSON.parse(l);
    // Like the phone: report the emission time (a little early, as output latency does).
    ws.send(JSON.stringify({ t: 'probe', id: e.id, server_us: e.emit_us - 30000, call: e.call, temp_c: 21, geometry: 'nominal' }));
    sent.set(e.id, { at_ms: Date.now(), entry: e });
    console.log(`probe ${e.id} sent (${((e.emit_us / 1000) - Date.now()).toFixed(0)} ms before it plays)`);
  }
}

ws.onopen = () => { console.log('ws open'); setInterval(poll, 50); };
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.t === 'probe_ack') { console.log(`ack ${m.id}`); return; }
  if (m.t === 'probe_error') { console.log(`error ${m.id}: ${m.error}`); results.push({ id: m.id, error: m.error }); }
  if (m.t === 'probe_list' || (m.t === 'probe_result' && others.length)) { others.push(m); return; }
  if (m.t === 'probe_result') {
    const s = sent.get(m.id);
    const after_emit_ms = Date.now() - s.entry.emit_us / 1000;
    const bytes = Buffer.byteLength(ev.data);
    fs.writeFileSync(path.join(outDir, `probe-${m.id}.json`), ev.data);
    const r = m.returns;
    const bad = r ? r.ch.filter((c) => c.flag !== 'ok').map((c) => `${c.port}:${c.flag}:${c.pick_us}`) : [];
    const err = m.direction ? angle(m.direction.az_deg, m.direction.el_deg, s.entry.az, s.entry.el) : null;
    const res = {
      id: m.id, accepted: m.accepted, reject: m.reject, latency_ms: m.latency_ms, compute_ms: m.compute_ms, bytes,
      result_after_emission_ms: after_emit_ms, dir_err_deg: err, truth: [s.entry.az, s.entry.el, s.entry.range_mm],
      fit: r && r.fit, fit_vs_srp_deg: r && r.fit_vs_srp_deg, flags: bad,
      srp: r && r.srp.slices.map((x) => `${x.t0_ms}-${x.t1_ms}: ${x.level_db} dB @ ${x.az}/${x.el} coh ${x.coh}`),
    };
    results.push(res);
    console.log(JSON.stringify(res));
    if (results.length >= want) finish();
  }
};
ws.onerror = (e) => { console.error('ws error', e.message || e); process.exit(1); };

function finish() {
  // History: list, then fetch the first probe back.
  ws.send(JSON.stringify({ t: 'probe_list' }));
  const first = results.find((r) => !r.error);
  setTimeout(() => { if (first) ws.send(JSON.stringify({ t: 'probe_get', id: first.id })); }, 300);
  setTimeout(() => {
    const list = others.find((m) => m.t === 'probe_list');
    const got = others.find((m) => m.t === 'probe_result');
    const summary = {
      results,
      history: list ? list.probes.map((p) => p.id) : null,
      probe_get_ok: !!(got && first && got.id === first.id && Buffer.byteLength(JSON.stringify(got)) > 1000),
    };
    fs.writeFileSync(path.join(outDir, 'summary.json'), JSON.stringify(summary, null, 1));
    console.log(`history ${JSON.stringify(summary.history)}; probe_get ok: ${summary.probe_get_ok}`);
    process.exit(results.every((r) => !r.error) && summary.probe_get_ok ? 0 : 1);
  }, 1500);
}
setTimeout(() => { console.error('timeout'); finish(); }, 120000);
