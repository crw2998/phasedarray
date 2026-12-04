// Offline check of the Returns views without a browser: runs web/returns.js
// unchanged against a recording Canvas2D/DOM shim, feeds it a probe_result
// message (the `message` field of `pacal-returns --out` output, or a raw
// probe_result), renders every view/option combination at phone width, and
// writes the recorded drawing commands as JSON; tools/returns_render.py
// replays them to PNG with PIL.
//
//   node calibration/tools/returns_render.mjs <probe.json> <outdir> [--width 298] [--dpr 2] [--theme light|dark]
//        [--call motion90]     (the Returns card's call select, for the Motion view's bias line)
//        [--frac 33]           (the Motion view's fraction slider, %)
//        [--extra msgs.json]   (a JSON array of further messages fed after the probe_result,
//                               e.g. probe_motion_bias, probe_motion)
//   python3 calibration/tools/returns_render.py <outdir>/frames-<theme>.json <outdir>
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';

const here = path.dirname(new URL(import.meta.url).pathname);
const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf('--' + k); return i >= 0 ? args[i + 1] : d; };
const [inFile, outDir] = args.filter((a, i) => !a.startsWith('--') && !(i > 0 && args[i - 1].startsWith('--')));
if (!inFile || !outDir) { console.error('usage: returns_render.mjs <probe.json> <outdir> [--width W] [--dpr D] [--theme light|dark]'); process.exit(2); }
const W = Number(opt('width', '298')), DPR = Number(opt('dpr', '2')), THEME = opt('theme', 'light');
fs.mkdirSync(outDir, { recursive: true });

// Theme variables from style.css (light :root, then the dark media query's :root).
const cssText = fs.readFileSync(path.join(here, '../web/style.css'), 'utf8');
function vars(block) { const o = {}; for (const m of block.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) o[m[1]] = m[2].trim(); return o; }
const light = vars(cssText.slice(0, cssText.indexOf('@media')));
const darkBlock = cssText.slice(cssText.indexOf('@media (prefers-color-scheme: dark)'));
const dark = { ...light, ...vars(darkBlock.slice(0, darkBlock.indexOf('}\n}') + 1)) };
const theme = THEME === 'dark' ? dark : light;

let msg = JSON.parse(fs.readFileSync(inFile, 'utf8'));
if (msg.message) msg = msg.message;
if (msg.t !== 'probe_result') { console.error('not a probe_result'); process.exit(2); }

// ---------------------------------------------------------------- canvas shim
function mul(m, n) { return [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]]; }
class Ctx {
  constructor(cv) {
    this.cv = cv;
    this.st = { fillStyle: '#000', strokeStyle: '#000', lineWidth: 1, globalAlpha: 1, font: '10px sans-serif', textAlign: 'start', textBaseline: 'alphabetic', dash: [], m: [1, 0, 0, 1, 0, 0], clip: null };
    this.stack = []; this.path = []; this.imageSmoothingEnabled = true;
  }
  T(x, y) { const m = this.st.m; return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]; }
  get scale() { const m = this.st.m; return Math.sqrt(Math.abs(m[0] * m[3] - m[1] * m[2])); }
  setTransform(a, b, c, d, e, f) { this.st.m = [a, b, c, d, e, f]; }
  translate(x, y) { this.st.m = mul(this.st.m, [1, 0, 0, 1, x, y]); }
  rotate(t) { this.st.m = mul(this.st.m, [Math.cos(t), Math.sin(t), -Math.sin(t), Math.cos(t), 0, 0]); }
  scale_(x, y) { this.st.m = mul(this.st.m, [x, 0, 0, y, 0, 0]); }
  save() { this.stack.push(JSON.parse(JSON.stringify(this.st))); }
  restore() { if (this.stack.length) this.st = this.stack.pop(); }
  setLineDash(d) { this.st.dash = d.slice(); }
  clearRect(x, y, w, h) { if (x <= 0 && y <= 0 && w * this.scale >= this.cv.width - 1) this.cv.ops = []; else this.cv.ops.push({ op: 'clear', pts: this.rectPts(x, y, w, h) }); }
  rectPts(x, y, w, h) { return [this.T(x, y), this.T(x + w, y), this.T(x + w, y + h), this.T(x, y + h)]; }
  base() { return { alpha: this.st.globalAlpha, clip: this.st.clip }; }
  fillRect(x, y, w, h) { this.cv.ops.push({ op: 'fill', color: this.st.fillStyle, paths: [this.rectPts(x, y, w, h)], ...this.base() }); }
  beginPath() { this.path = []; }
  moveTo(x, y) { this.path.push([this.T(x, y)]); }
  lineTo(x, y) { if (!this.path.length) this.path.push([]); this.path[this.path.length - 1].push(this.T(x, y)); }
  closePath() { const p = this.path[this.path.length - 1]; if (p && p.length) p.closed = true; }
  rect(x, y, w, h) { const p = this.rectPts(x, y, w, h); p.closed = true; this.path.push(p); }
  arc(cx, cy, r, a0, a1, ccw) {
    let span = a1 - a0; if (ccw) span = -(((a0 - a1) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI) || -2 * Math.PI;
    const n = Math.max(8, Math.ceil(Math.abs(span) / (2 * Math.PI) * 64));
    const pts = [];
    for (let i = 0; i <= n; i++) { const a = a0 + span * i / n; pts.push(this.T(cx + r * Math.cos(a), cy + r * Math.sin(a))); }
    if (!this.path.length) this.path.push([]);
    this.path[this.path.length - 1].push(...pts);
  }
  fill() { this.cv.ops.push({ op: 'fill', color: this.st.fillStyle, paths: this.path.map((p) => p.slice()), ...this.base() }); }
  stroke() { this.cv.ops.push({ op: 'stroke', color: this.st.strokeStyle, width: this.st.lineWidth * this.scale, dash: this.st.dash.map((d) => d * this.scale), paths: this.path.map((p) => Object.assign(p.slice(), { closed: !!p.closed })), ...this.base() }); }
  clip() { this.st.clip = this.path.map((p) => p.slice()); }
  fillText(text, x, y) {
    const m = this.st.m, size = parseFloat((this.st.font.match(/([\d.]+)px/) || [0, 10])[1]);
    this.cv.ops.push({ op: 'text', text: String(text), at: this.T(x, y), size: size * this.scale, bold: /^(600|650|700|bold)/.test(this.st.font), align: this.st.textAlign, baseline: this.st.textBaseline, rot: Math.atan2(m[1], m[0]), color: this.st.fillStyle, ...this.base() });
  }
  createImageData(w, h) { return { width: w, height: h, data: new Uint8ClampedArray(w * h * 4) }; }
  putImageData(id) { this.cv.pixels = id; }
  drawImage(img, ...a) {
    const [sx, sy, sw, sh, dx, dy, dw, dh] = a.length === 8 ? a : [0, 0, img.width, img.height, ...a];
    const px = img.pixels || this.createImageData(img.width, img.height);
    this.cv.ops.push({ op: 'image', w: px.width, h: px.height, rgba: Buffer.from(px.data.buffer).toString('base64'), src: [sx, sy, sw, sh], dst: [this.T(dx, dy), this.T(dx + dw, dy + dh)], smooth: this.imageSmoothingEnabled, ...this.base() });
  }
}
for (const k of ['fillStyle', 'strokeStyle', 'lineWidth', 'globalAlpha', 'font', 'textAlign', 'textBaseline']) {
  Object.defineProperty(Ctx.prototype, k, { get() { return this.st[k]; }, set(v) { this.st[k] = v; } });
}
function makeCanvas(w, h) {
  const cv = { _w: w || 300, _h: h || 150, ops: [], pixels: null, style: {}, clientWidth: 0, onclick: null };
  Object.defineProperty(cv, 'width', { get() { return this._w; }, set(v) { this._w = v; this.ops = []; } });
  Object.defineProperty(cv, 'height', { get() { return this._h; }, set(v) { this._h = v; this.ops = []; } });
  cv.getContext = () => (cv._ctx ||= new Ctx(cv));
  cv.getBoundingClientRect = () => ({ left: 0, top: 0, width: cv.clientWidth, height: parseFloat(cv.style.height) || 0 });
  return cv;
}

// ---------------------------------------------------------------- DOM shim
const els = {};
function mkEl(id) {
  const e = { id, value: '', textContent: '', innerHTML: '', className: '', disabled: false, style: {}, dataset: {}, classList: { toggle() {}, add() {}, remove() {} }, addEventListener() {}, querySelectorAll: () => [] };
  return e;
}
const views = ['echo', 'cg', 'srp', 'motion'].map((v) => Object.assign(mkEl('view-' + v), { dataset: { v } }));
function $(id) {
  if (els[id]) return els[id];
  if (id === 'retcanvas') { const cv = makeCanvas(); cv.clientWidth = W; cv.parentNode = { clientWidth: W }; return (els[id] = cv); }
  const e = mkEl(id);
  if (id === 'retviews') e.querySelectorAll = () => views;
  if (id === 'retcall') e.value = 'chirp';
  if (id === 'retvol') e.value = '1';
  if (id === 'retgeom') e.value = 'auto';
  if (id === 'temp') e.value = '21';
  return (els[id] = e);
}
function fmt(v, d = 1) { return (v === null || v === undefined || !isFinite(v)) ? '–' : v.toFixed(d); }
function escapeHtml(s) { return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
const sent = [];
const ctx = vm.createContext({
  console, atob: (s) => Buffer.from(s, 'base64').toString('latin1'), Math, Number, String, Array, Map, Set, Uint8Array, Uint8ClampedArray, JSON, Date, parseFloat, parseInt, isFinite,
  setInterval: () => 0, setTimeout: () => 0, performance: { now: () => 0 },
  document: { createElement: () => makeCanvas() },
  S: { sync: { offsetUs: 0 }, run: null, wsReady: false, ws: null },
  $, send: (o) => sent.push(o), syncBurst() {}, ensureAudio: async () => null, makeCall() {}, callBuffer() {}, emissionPerfMs() {}, serverUs() {},
  css: (n) => theme[n] || '#f0f', fmt, escapeHtml,
});
ctx.window = ctx;
ctx.window.devicePixelRatio = DPR;
ctx.window.addEventListener = () => {};
ctx.window.matchMedia = () => ({ addEventListener() {} });
// The phone's call definitions (app.js, from `const NOISE_TONES` to `function callBuffer`): makeCall.
{
  const app = fs.readFileSync(path.join(here, '../web/app.js'), 'utf8');
  const a = app.indexOf('const NOISE_TONES'), b = app.indexOf('function callBuffer');
  if (a >= 0 && b > a) vm.runInContext(app.slice(a, b) + '\nthis.makeCall = makeCall;', ctx, { filename: 'app-calls.js' });
}
if (opt('call')) $('retcall').value = opt('call');
vm.runInContext(fs.readFileSync(path.join(here, '../web/returns.js'), 'utf8'), ctx, { filename: 'returns.js' });
const Rt = ctx.window.Returns;
if (opt('frac')) Rt.state.fracPct = Number(opt('frac'));
Rt.handle(msg);
if (opt('extra')) for (const m of JSON.parse(fs.readFileSync(opt('extra'), 'utf8'))) Rt.handle(m);

// ---------------------------------------------------------------- frames
const frames = [];
const cv = $('retcanvas');
function snap(name) {
  frames.push({
    name, width: cv.width, height: cv.height, bg: theme['--card'], ops: cv.ops, info: $('retinfo').innerHTML, status: $('retstate').innerHTML || $('retstate').textContent, opts: $('retopts').innerHTML,
    motion_opts: { frac: $('retfracval').textContent, note: $('retfracnote').textContent, bias: $('retbias').innerHTML, mark: $('retmarkstill').textContent },
  });
}
const R = Rt.state;
const worst = R.cgMic;
const combos = [
  ['echo-std-plain', { view: 'echo', echoWin: 'std', filter: 'plain', floor: -40 }],
  ['echo-detail-plain', { view: 'echo', echoWin: 'detail', filter: 'plain', floor: -40 }],
  ['echo-detail-phat', { view: 'echo', echoWin: 'detail', filter: 'phat', floor: -40 }],
  ['echo-room-phat', { view: 'echo', echoWin: 'room', filter: 'phat', floor: -60 }],
  ['cg-std', { view: 'cg', cgWin: 'std', cgNorm: false, cgMic: worst }],
  ['cg-fine', { view: 'cg', cgWin: 'fine', cgNorm: false, cgMic: worst }],
  ['cg-fine-norm', { view: 'cg', cgWin: 'fine', cgNorm: true, cgMic: worst }],
  ['cg-room', { view: 'cg', cgWin: 'room', cgNorm: false, cgMic: worst }],
  ['srp-grid', { view: 'srp', srpRange: 20, srpSel: null }],
  ['srp-single', { view: 'srp', srpRange: 20, srpSel: 4 }],
  ['motion', { view: 'motion' }],
];
let failures = 0;
for (const [name, st] of combos) {
  Object.assign(R, st);
  try { Rt.render(); snap(name); } catch (e) { failures++; console.error(`${name}: ${e.stack}`); }
}
const out = path.join(outDir, `frames-${THEME}.json`);
fs.writeFileSync(out, JSON.stringify({ theme: THEME, frames }));
console.log(`${frames.length} frames (${failures} failed) -> ${out}; ops per frame: ${frames.map((f) => f.ops.length).join(' ')}; sent ${JSON.stringify(sent)}`);
process.exit(failures ? 1 : 0);
