// Latency check against a local server, playing a phone (node >= 22): watch
// the phone WebSocket while a simulated device streams a calibration run
// (`pacal-sim stream`, POST or --ws) and report, from the phone's side,
// * detection latency: when each call's first `detection` arrives minus the
//   call's end at the array (the server's mapped arrival + call duration; the
//   simulator's clock is this machine's),
// * level meter cadence (`levels` messages; older servers only send the 1 Hz
//   `device` status),
// and the server's own numbers from the last `device` status (diag.latency:
// packet age, detection latency, levels rate; diag.server: transport).
//
//   server:  PACAL_DEV_NO_AUTH=1 PACAL_BIND=127.0.0.1:8094 PACAL_DATA_DIR=/tmp/x pacal-server
//   device:  pacal-sim stream --url http://127.0.0.1:8094 --token-file T --calls 20 --ws --packet-ms 20
//   phone:   node calibration/tools/latency_e2e.mjs ws://127.0.0.1:8094/ws <out.json> [--seconds 60]
import fs from 'node:fs';

const [url, outFile] = process.argv.slice(2);
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
const seconds = Number(arg('--seconds', 60));
const ws = new WebSocket(url, { headers: { Origin: 'http://127.0.0.1' } });
const levels = [], devices = [], dets = new Map(), finals = [];
let callDur = 0.05, lastDevice = null, started = null;

const pct = (xs, p) => { if (!xs.length) return null; const s = [...xs].sort((a, b) => a - b); return s[Math.round((s.length - 1) * p)]; };
const stats = (xs) => xs.length ? { n: xs.length, min: +Math.min(...xs).toFixed(1), p50: +pct(xs, 0.5).toFixed(1), p90: +pct(xs, 0.9).toFixed(1), max: +Math.max(...xs).toFixed(1) } : null;

ws.onopen = () => { started = Date.now(); console.log('ws open'); };
ws.onmessage = (ev) => {
  const now = Date.now();
  const m = JSON.parse(ev.data);
  switch (m.t) {
    case 'snapshot': if (m.session && m.session.meta && m.session.meta.call) callDur = m.session.meta.call.dur || callDur; break;
    case 'levels': levels.push(now); break;
    case 'device': devices.push(now); lastDevice = m; break;
    case 'detection': {
      if (dets.has(m.id)) { dets.get(m.id).updates++; break; }
      const end = m.arrival_us != null ? m.arrival_us / 1000 + callDur * 1000 : null;
      const lat = end != null ? now - end : null;
      dets.set(m.id, { id: m.id, ok: m.ok, provisional: !!m.provisional, latency_ms: lat, snr_db: m.snr_db, updates: 0 });
      console.log(`detection ${m.id} ${m.ok ? 'ok' : 'rejected: ' + m.reject}${m.provisional ? ' (early)' : ''}: ${lat != null ? lat.toFixed(0) + ' ms after the call ended' : 'no arrival'}`);
      break;
    }
    case 'detection_final': finals.push(m.id); break;
    case 'final': console.log('session final:', m.ok ? 'ok' : m.error); setTimeout(finish, 500); break;
  }
};
ws.onerror = (e) => { console.error('ws error', e.message || e); process.exit(1); };

function finish() {
  const span = (ts) => ts.length > 1 ? (ts[ts.length - 1] - ts[0]) / 1000 : null;
  const iv = (ts) => ts.slice(1).map((t, i) => t - ts[i]);
  const lat = [...dets.values()].map((d) => d.latency_ms).filter((x) => x != null);
  const g = lastDevice && lastDevice.diag;
  const summary = {
    url,
    seconds: (Date.now() - started) / 1000,
    detections: dets.size,
    early_results: [...dets.values()].filter((d) => d.provisional).length,
    detection_final_msgs: finals.length,
    full_updates: [...dets.values()].reduce((a, d) => a + d.updates, 0),
    detection_latency_ms: stats(lat),
    levels: levels.length ? { n: levels.length, hz: +((levels.length - 1) / span(levels)).toFixed(2), interval_ms: stats(iv(levels)) } : null,
    device_status: devices.length ? { n: devices.length, hz: +((devices.length - 1) / span(devices)).toFixed(2) } : null,
    server_latency: g ? g.latency || null : null,
    server_transport: g && g.server ? { transport: g.server.transport, ws: g.server.ws, posts_ok: g.server.posts_ok, packets_ok: g.server.packets_ok, dup_packets: g.server.dup_packets } : null,
  };
  fs.writeFileSync(outFile, JSON.stringify(summary, null, 1));
  console.log(JSON.stringify(summary, null, 1));
  process.exit(0);
}
setTimeout(finish, seconds * 1000);
