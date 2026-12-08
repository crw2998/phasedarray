//! Returns mode: single-chirp probes, independent of calibration runs.
//!
//! The phone plays one call and sends `{"t":"probe", id, server_us, call,
//! temp_c?, geometry?: "auto"|"nominal"}` (like `emit`). As soon as the device
//! audio covers the short search window (`session::search_window_us`: -0.15 s
//! .. the latest plausible arrival + call + 20 ms; the wide -0.15 .. +0.45 s +
//! call window only if that holds no complete call with the views' 14 ms
//! after it) the probe loop (woken by new audio, not polling) cuts it from the live stream, runs the calibration's per-call
//! processing on it (`pacal_core::returns::analyze_probe` calls
//! `pacal_core::session::process_call`, as the session does for every call:
//! detection, arrivals with the geometric validation, direction,
//! accept/reject; only the session-level duplicate check is not part of it)
//! with the array model a call would get (`State::model()`), and the returns
//! views, and sends `probe_result` to that WebSocket only. Nothing
//! here touches the calibration session; probes are refused only while a run
//! is actively chirping (its emit windows would hear the probe).
//!
//! The last `HISTORY` results stay in memory (`probe_list`, `probe_get {id}`).
//! Each probe's window audio and metadata are also written (by the session
//! writer thread) to `data_dir/probes/<id>.json` + `.pcm` (i16 LE interleaved;
//! only the newest 200 are kept)
//! for offline work with `pacal-returns --probe`.
//!
//! Messages to the phone: `probe_ack {id}`, `probe_result {...}`,
//! `probe_error {id, error}`, `probe_list {probes}`.
//!
//! **Motion view** (`pacal_core::motion`; the bias store is `motion_bias.rs`):
//! * `probe` takes two more optional fields: `motion_fraction` (0.1..0.5,
//!   default 1/3: the share of the call in each of the early and late parts)
//!   and `still` (true: "this chirp: holding still", a stationary-bias sample).
//!   `probe_result` adds `motion` (the estimate with the stationary bias of
//!   this call type and fraction subtracted: `motion.raw` before, `motion.delta`
//!   after, `motion.bias` what was subtracted; null if there is none),
//!   `motion_error` (why not), `motion_fraction` (used), `still` and
//!   `motion_bias` (summary of the still calls of this call type and fraction);
//!   `probe_list` entries add `still`.
//! * `{"t":"probe_motion", id, fraction}` re-analyses a stored probe at
//!   another fraction without chirping again (the raw window of the last
//!   `HISTORY` probes is kept in memory, older ones are read back from
//!   `probes/<id>`): reply `probe_motion {id, fraction, motion,
//!   motion_error, still, motion_bias}`.
//! * `{"t":"probe_motion_bias", call?, fraction?}`: reply `probe_motion_bias
//!   {groups: [summary...], total}` (summary: `{label, signature, fraction, n,
//!   d_deg, scatter_deg, angle_deg, se_deg}`).
//! * `{"t":"probe_motion_bias_clear", call?}`: forget the still samples (all,
//!   or that call type's); reply `probe_motion_bias`.
//! * `{"t":"probe_still", id, still}`: mark or unmark a stored probe as a
//!   still sample after the fact; reply `probe_motion_bias`, then a
//!   `probe_motion` for it at its last fraction.

use crate::motion_bias::{BiasStore, BiasSummary};
use crate::returns_model::{self, SavedCalibration};
use crate::state::{msg, now_us, Shared, MIN_SOLVE_CALLS};
use crate::writer::Writer;
use pacal_core::direction::ArrayModel;
use pacal_core::geometry::{sound_speed_mm_per_us, Geometry};
use pacal_core::motion::{self, MotionEstimate};
use pacal_core::returns::{analyze_probe, motion_of, payload, ProbeOutcome, ReturnsConfig};
use pacal_core::session::{self, CallOutcome};
use pacal_core::signals::CallSpec;
use pacal_core::CHANNELS;
use std::path::Path;
use serde::{Deserialize, Serialize};
use std::collections::VecDeque;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use tokio::sync::mpsc::UnboundedSender;

/// Probes kept in memory for prev/next.
pub const HISTORY: usize = 20;
/// Give up if no audio covers the probe after this long, s.
pub const PROBE_TIMEOUT_S: f64 = 15.0;
/// A run that sent an emit within this many seconds is "chirping".
pub const RUN_ACTIVE_S: f64 = 4.0;
/// Re-read the latest saved calibration at most this often, s.
pub const CAL_RESCAN_S: f64 = 60.0;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum GeometryChoice {
    /// The running session's solution, else the latest saved result, else nominal.
    #[default]
    Auto,
    Nominal,
}

struct Pending {
    id: u64,
    server_us: f64,
    call: CallSpec,
    temp_c: f64,
    geometry: GeometryChoice,
    received_us: f64,
    reply: UnboundedSender<String>,
    /// The short window held no complete call: use the wide one.
    wide: bool,
    /// Motion view: fraction of the call per part; a still (bias) sample.
    fraction: f64,
    still: bool,
}

/// A probe's window and per-call result, kept for re-analysis.
pub struct RawProbe {
    /// i16 samples, interleaved by channel.
    pub interleaved: Vec<i16>,
    pub frames: usize,
    pub first_frame: f64,
    pub rate: f64,
    pub call: CallSpec,
    pub model: ArrayModel,
    pub outcome: Option<CallOutcome>,
}

impl RawProbe {
    fn chans(&self) -> Vec<Vec<f64>> {
        (0..CHANNELS).map(|c| (0..self.frames).map(|f| self.interleaved[f * CHANNELS + c] as f64).collect()).collect()
    }
}

struct Done {
    id: u64,
    summary: serde_json::Value,
    message: Arc<str>,
    raw: Option<Arc<RawProbe>>,
    call: CallSpec,
    /// Full call's direction (for marking it still afterwards).
    az_el: Option<(f64, f64)>,
    still: bool,
    /// Last fraction analysed and that estimate's raw sample.
    fraction: f64,
    sample: Option<motion::BiasSample>,
}

/// A request to re-run the motion analysis of a stored probe.
struct Reanalysis {
    id: u64,
    fraction: f64,
    reply: UnboundedSender<String>,
}

#[derive(Default)]
pub struct ProbeStore {
    incoming: Vec<Pending>,
    reanalyse: Vec<Reanalysis>,
    /// Ids accepted so far (pending or done), to ignore retries.
    seen: VecDeque<u64>,
    history: VecDeque<Done>,
    /// Stationary-bias samples (loaded by the probe loop at start).
    pub bias: BiasStore,
}

pub type Probes = Arc<Mutex<ProbeStore>>;

pub fn new_store() -> Probes {
    Arc::new(Mutex::new(ProbeStore::default()))
}

#[derive(Deserialize)]
#[serde(tag = "t", rename_all = "snake_case")]
enum ProbeMsg {
    Probe { id: u64, server_us: f64, call: Option<CallSpec>, temp_c: Option<f64>, geometry: Option<GeometryChoice>, motion_fraction: Option<f64>, still: Option<bool> },
    ProbeGet { id: u64 },
    ProbeList,
    ProbeMotion { id: u64, fraction: Option<f64> },
    ProbeMotionBias { call: Option<CallSpec>, fraction: Option<f64> },
    ProbeMotionBiasClear { call: Option<CallSpec> },
    ProbeStill { id: u64, still: bool },
}

/// The fraction a phone asked for (default 1/3, clamped to 0.1..0.5).
fn fraction_of(f: Option<f64>) -> f64 {
    f.filter(|x| x.is_finite()).unwrap_or(motion::DEFAULT_FRACTION).clamp(motion::MIN_FRACTION, motion::MAX_FRACTION)
}

/// `probe_motion_bias`: summaries of the still samples, optionally of one call type / fraction.
fn bias_msg(store: &BiasStore, call: Option<&CallSpec>, fraction: Option<f64>) -> String {
    let sig = call.map(|c| c.signature());
    let groups: Vec<BiasSummary> = match (&sig, fraction) {
        (Some(sg), Some(f)) => {
            let f = call.map(|c| motion::effective_fraction(c, f)).unwrap_or(f);
            store.summary(sg, f).into_iter().collect()
        }
        _ => store.groups().into_iter().filter(|g| sig.as_ref().map_or(true, |s| &g.signature == s)).collect(),
    };
    msg("probe_motion_bias", serde_json::json!({"groups": groups, "total": store.entries.len()}))
}

fn error(id: u64, e: &str) -> String {
    msg("probe_error", serde_json::json!({"id": id, "error": e}))
}

fn list_msg(store: &ProbeStore) -> String {
    msg("probe_list", serde_json::json!({"probes": store.history.iter().map(|d| d.summary.clone()).collect::<Vec<_>>()}))
}

/// Handle a WebSocket text message if it belongs to this mode (`t` starts
/// with "probe"): Some(optional immediate reply); None if it is not ours.
pub fn ws_message(probes: &Probes, st: &Shared, text: &str, reply: &UnboundedSender<String>) -> Option<Option<String>> {
    let v: serde_json::Value = serde_json::from_str(text).ok()?;
    if !v.get("t")?.as_str()?.starts_with("probe") {
        return None;
    }
    let m = match serde_json::from_value::<ProbeMsg>(v) {
        Ok(m) => m,
        Err(e) => return Some(Some(msg("probe_error", serde_json::json!({"error": format!("bad message: {e}")})))),
    };
    Some(match m {
        ProbeMsg::Probe { id, server_us, call, temp_c, geometry, motion_fraction, still } => {
            let call = call.unwrap_or_default();
            let temp_c = temp_c.unwrap_or(21.0);
            let now = now_us();
            if let Err(e) = call.validate() {
                return Some(Some(error(id, &e)));
            }
            if !(-20.0..=50.0).contains(&temp_c) {
                return Some(Some(error(id, "temperature must be -20..50 C")));
            }
            if (server_us - now).abs() > 900e6 {
                return Some(Some(error(id, "emission time too far from server time (clock not synced?)")));
            }
            {
                let s = st.lock().unwrap();
                if let Some(sess) = s.session.as_ref().filter(|x| x.meta.stopped_us.is_none()) {
                    if sess.emits.last().is_some_and(|e| now - e.received_us < RUN_ACTIVE_S * 1e6) {
                        return Some(Some(error(id, "a calibration run is chirping; finish or pause it first")));
                    }
                }
            }
            let mut p = probes.lock().unwrap();
            if p.seen.contains(&id) {
                return Some(None); // retry
            }
            p.seen.push_back(id);
            while p.seen.len() > 200 {
                p.seen.pop_front();
            }
            let fraction = motion::effective_fraction(&call, fraction_of(motion_fraction));
            p.incoming.push(Pending { id, server_us, call, temp_c, geometry: geometry.unwrap_or_default(), received_us: now, reply: reply.clone(), wide: false, fraction, still: still.unwrap_or(false) });
            drop(p);
            st.lock().unwrap().wake();
            Some(msg("probe_ack", serde_json::json!({"id": id})))
        }
        ProbeMsg::ProbeGet { id } => {
            let p = probes.lock().unwrap();
            Some(match p.history.iter().find(|d| d.id == id) {
                Some(d) => d.message.to_string(),
                None => error(id, "no longer in memory"),
            })
        }
        ProbeMsg::ProbeList => Some(list_msg(&probes.lock().unwrap())),
        ProbeMsg::ProbeMotion { id, fraction } => {
            probes.lock().unwrap().reanalyse.push(Reanalysis { id, fraction: fraction_of(fraction), reply: reply.clone() });
            st.lock().unwrap().wake();
            None
        }
        ProbeMsg::ProbeMotionBias { call, fraction } => Some(bias_msg(&probes.lock().unwrap().bias, call.as_ref(), fraction)),
        ProbeMsg::ProbeMotionBiasClear { call } => {
            let (dir, writer) = {
                let s = st.lock().unwrap();
                (s.data_dir.clone(), s.writer.clone())
            };
            let mut p = probes.lock().unwrap();
            p.bias.clear(call.as_ref());
            for d in p.history.iter_mut() {
                if call.as_ref().map_or(true, |c| c.signature() == d.call.signature()) {
                    d.still = false;
                    d.summary["still"] = serde_json::json!(false);
                }
            }
            writer.replace(BiasStore::path(&dir), p.bias.to_bytes());
            Some(bias_msg(&p.bias, call.as_ref(), None))
        }
        ProbeMsg::ProbeStill { id, still } => {
            let (dir, writer) = {
                let s = st.lock().unwrap();
                (s.data_dir.clone(), s.writer.clone())
            };
            let mut guard = probes.lock().unwrap();
            let p = &mut *guard;
            let Some(d) = p.history.iter_mut().find(|d| d.id == id) else { return Some(Some(error(id, "no longer in memory"))) };
            d.still = still;
            d.summary["still"] = serde_json::json!(still);
            let (call, az_el, fraction, sample) = (d.call.clone(), d.az_el, d.fraction, d.sample.clone());
            if still {
                let Some((az, el)) = az_el else { return Some(Some(error(id, "this probe has no direction"))) };
                p.bias.mark(id, &call, az, el);
                if let Some(smp) = sample {
                    p.bias.add(id, &call, az, el, fraction, smp);
                }
            } else {
                p.bias.remove(id);
            }
            writer.replace(BiasStore::path(&dir), p.bias.to_bytes());
            p.reanalyse.push(Reanalysis { id, fraction, reply: reply.clone() });
            let m = bias_msg(&p.bias, Some(&call), Some(fraction));
            drop(guard);
            st.lock().unwrap().wake();
            Some(m)
        }
    })
}

struct Job {
    p: Pending,
    chans: Vec<Vec<f64>>,
    first_frame: u64,
    rate: f64,
    gap: bool,
    stream: (u32, u32),
    /// Linear frame -> unix us mapping at job time: (frame, us, us per frame).
    clock: Option<(f64, f64, f64)>,
    model: pacal_core::direction::ArrayModel,
    geometry: String,
}

/// Latest saved calibration, re-read at most every CAL_RESCAN_S.
struct CalCache {
    at_us: f64,
    cal: Option<SavedCalibration>,
}

/// Background loop: wait for audio, analyse, reply, remember.
pub async fn probe_loop(st: Shared, probes: Probes) {
    let (data_dir, writer) = {
        let s = st.lock().unwrap();
        (s.data_dir.clone(), s.writer.clone())
    };
    let probe_dir = data_dir.join("probes");
    {
        let d = probe_dir.clone();
        let _ = tokio::task::spawn_blocking(move || std::fs::create_dir_all(d)).await;
    }
    {
        let d = data_dir.clone();
        let store = tokio::task::spawn_blocking(move || BiasStore::load(&d)).await.unwrap_or_default();
        probes.lock().unwrap().bias = store;
    }
    let mut cache = CalCache { at_us: f64::NEG_INFINITY, cal: None };
    let mut pending: Vec<Pending> = Vec::new();
    // Woken by new audio and new probes (State::wake); the tick only times out
    // probes whose audio never comes.
    let mut wake = st.lock().unwrap().wake.subscribe();
    let mut tick = tokio::time::interval(std::time::Duration::from_millis(500));
    tick.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
    loop {
        tokio::select! {
            _ = tick.tick() => {}
            r = wake.changed() => {
                if r.is_err() {
                    tick.tick().await;
                }
            }
        }
        pending.extend(probes.lock().unwrap().incoming.drain(..));
        let requests: Vec<Reanalysis> = probes.lock().unwrap().reanalyse.drain(..).collect();
        for r in requests {
            let (pr, dd, w) = (probes.clone(), data_dir.clone(), writer.clone());
            let _ = tokio::task::spawn_blocking(move || reanalyse(&pr, &dd, &w, r)).await;
        }
        if pending.is_empty() {
            continue;
        }
        let now = now_us();
        if now - cache.at_us > CAL_RESCAN_S * 1e6 {
            let dir = data_dir.join("sessions");
            cache.cal = tokio::task::spawn_blocking(move || returns_model::latest_saved(&dir)).await.unwrap_or(None);
            cache.at_us = now;
        }
        let jobs = take_jobs(&st, &mut pending, &cache);
        for job in jobs {
            let t0 = std::time::Instant::now();
            let geom = st.lock().unwrap().geom.clone();
            let (pr, dd, w) = (probes.clone(), data_dir.clone(), writer.clone());
            let (job, out) = match tokio::task::spawn_blocking(move || run(job, &pr, &dd, &w)).await {
                Ok(x) => x,
                Err(_) => continue,
            };
            let compute_ms = t0.elapsed().as_secs_f64() * 1e3;
            let frames = job.chans.first().map_or(0, Vec::len);
            if !job.p.wide && session::needs_wide_window(out.0.call.as_ref(), job.first_frame as f64, frames, job.rate, &job.p.call, probe_tail_s()) {
                // No complete call (with the views' margin) in the short window: the wide one.
                let mut p = job.p;
                p.wide = true;
                pending.push(p);
                continue;
            }
            let call_dur_us = job.p.call.duration() * 1e6;
            let (sent_us, arrival_us, emit_us) = finish(&probes, &writer, &probe_dir, &geom, job, out, compute_ms);
            // Detection latency: call end at the array -> result sent.
            let call_end = arrival_us.unwrap_or(emit_us + 3000.0) + call_dur_us;
            st.lock().unwrap().device.diag.probe_latency(sent_us, (sent_us - call_end) / 1000.0, compute_ms);
        }
    }
}

/// Audio a probe needs after the call's end: the views' segment margin
/// (`ReturnsConfig::post_ms`) plus 2 ms, s.
fn probe_tail_s() -> f64 {
    ReturnsConfig::default().post_ms * 1e-3 + 0.002
}

/// The array model a probe (or a dataset sample) gets: with `Auto`, the
/// running session's solution (as `State::model`), else the latest saved
/// calibration (`cal`), else nominal; at the sound speed of `temp_c`.
/// Returns (model, description, calibration session id).
pub fn choose_model(s: &crate::state::State, cal: Option<&SavedCalibration>, choice: GeometryChoice, temp_c: f64) -> (ArrayModel, String, Option<String>) {
    let live = s.session.as_ref().and_then(|x| x.solution.as_ref().filter(|sol| sol.n_calls_used >= MIN_SOLVE_CALLS).map(|_| x.meta.id.clone()));
    match (choice, live, cal) {
        (GeometryChoice::Auto, Some(id), _) => {
            let mut m = s.model();
            m.c_mm_per_us = sound_speed_mm_per_us(temp_c);
            (m, format!("calibration of the running session {id}"), Some(id))
        }
        (GeometryChoice::Auto, None, Some(cal)) => (returns_model::calibrated_model(cal, temp_c), format!("calibration of session {}", cal.session), Some(cal.session.clone())),
        _ => (returns_model::nominal_model(&s.geom, temp_c), "nominal (CAD)".to_string(), None),
    }
}

/// Cut the windows of pending probes whose audio has arrived; time out the rest.
fn take_jobs(st: &Shared, pending: &mut Vec<Pending>, cache: &CalCache) -> Vec<Job> {
    let s = st.lock().unwrap();
    let now = now_us();
    let mut jobs = Vec::new();
    let mut keep = Vec::new();
    for p in pending.drain(..) {
        let (model, geometry, _) = choose_model(&s, cache.cal.as_ref(), p.geometry, p.temp_c);
        let mut cut = None;
        if let Some(stream) = &s.device.stream {
            let (t0, t1) = session::search_window_us(p.server_us, &p.call, p.wide);
            if let (Some(f0), Some(f1)) = (stream.us_to_frame(t0), stream.us_to_frame(t1)) {
                let (f0, f1) = (f0.max(0.0) as u64, f1.max(0.0) as u64);
                if f1 <= stream.end_frame {
                    let f0 = f0.max(stream.base_frame);
                    if let Some((chans, gap)) = stream.window(f0, f1) {
                        let rate = stream.rate as f64;
                        let clock = match (stream.frame_to_us(f0 as f64), stream.frame_to_us(f0 as f64 + rate)) {
                            (Some(a), Some(b)) => Some((f0 as f64, a, (b - a) / rate)),
                            _ => None,
                        };
                        cut = Some((chans, gap, f0, rate, (stream.boot_id, stream.epoch), clock));
                    }
                }
            }
        }
        match cut {
            Some((chans, gap, first_frame, rate, stream, clock)) => jobs.push(Job { p, chans, first_frame, rate, gap, stream, clock, model, geometry }),
            None if now - p.received_us > PROBE_TIMEOUT_S * 1e6 => {
                let _ = p.reply.send(error(p.id, "no device audio covers this call (is the device streaming?)"));
            }
            None => keep.push(p),
        }
    }
    *pending = keep;
    jobs
}

/// The probe's analysis, then the stationary-bias correction of its motion
/// estimate: `(job, outcome, bias summary)`.
fn run(job: Job, probes: &Probes, data_dir: &Path, writer: &Writer) -> (Job, (ProbeOutcome, Option<BiasSummary>)) {
    let mut planner = rustfft::FftPlanner::new();
    let cfg = ReturnsConfig { motion_fraction: job.p.fraction, ..ReturnsConfig::default() };
    let mut out = analyze_probe(&mut planner, &job.chans, job.first_frame as f64, job.rate, &job.p.call, &job.model, job.gap, &cfg);
    let summary = match out.motion.as_mut() {
        Some(est) => apply_bias(probes, data_dir, writer, job.p.id, &job.p.call, job.p.still, est),
        None => {
            if job.p.still {
                // A still probe without an estimate (yet): remember it, its
                // sample is computed if a later fraction works.
                if let Some(d) = out.direction() {
                    probes.lock().unwrap().bias.mark(job.p.id, &job.p.call, d.az_deg, d.el_deg);
                }
            }
            probes.lock().unwrap().bias.summary(&job.p.call.signature(), job.p.fraction)
        }
    };
    (job, (out, summary))
}

/// The motion estimate of probe `id` at fraction `f`, from its raw window
/// (memory, else `data_dir/probes/<id>`): `(call, estimate)`.
fn motion_for_probe(probes: &Probes, data_dir: &Path, id: u64, f: f64) -> Result<(CallSpec, MotionEstimate), String> {
    let mut planner = rustfft::FftPlanner::new();
    let raw = probes.lock().unwrap().history.iter().find(|d| d.id == id).and_then(|d| d.raw.clone());
    if let Some(r) = raw {
        let o = r.outcome.as_ref().ok_or("no call found")?;
        return motion_of(&mut planner, &r.chans(), r.first_frame, r.rate, &r.call, &r.model, o, f).map(|e| (r.call.clone(), e));
    }
    let sp = returns_model::load_probe(&data_dir.join("probes").join(format!("{id}.json")))?;
    let model = sp.model.clone().unwrap_or_else(|| returns_model::nominal_model(&Geometry::nominal(), sp.temp_c));
    let o = session::process_call(&mut planner, &sp.chans, sp.first_frame, sp.rate, &sp.call, &model, None, sp.gap).ok_or("window too short")?;
    motion_of(&mut planner, &sp.chans, sp.first_frame, sp.rate, &sp.call, &model, &o, f).map(|e| (sp.call.clone(), e))
}

/// Subtract the stationary bias of this call type and fraction from `est`
/// (the other still probes' samples; missing ones are computed from their
/// raw windows first), record `est` as a still sample if `still`, persist
/// the store if it changed, and return the call type's bias summary.
fn apply_bias(probes: &Probes, data_dir: &Path, writer: &Writer, id: u64, call: &CallSpec, still: bool, est: &mut MotionEstimate) -> Option<BiasSummary> {
    let sig = call.signature();
    let f = est.fraction;
    let missing: Vec<u64> = probes.lock().unwrap().bias.missing(&sig, f).into_iter().filter(|&m| m != id).collect();
    let mut changed = false;
    for m in missing {
        if let Ok((c, e)) = motion_for_probe(probes, data_dir, m, f) {
            let mut p = probes.lock().unwrap();
            let (az, el) = p.bias.entries.iter().find(|x| x.id == m).map_or((e.az_deg, e.el_deg), |x| (x.az_deg, x.el_deg));
            p.bias.add(m, &c, az, el, f, e.sample.clone());
            changed = true;
        }
    }
    let mut p = probes.lock().unwrap();
    let samples = p.bias.samples(&sig, f, Some(id));
    motion::apply_bias(est, motion::bias_from(&samples, est.az_deg, est.el_deg));
    if still {
        p.bias.add(id, call, est.az_deg, est.el_deg, f, est.sample.clone());
        changed = true;
    }
    if changed {
        writer.replace(BiasStore::path(data_dir), p.bias.to_bytes());
    }
    p.bias.summary(&sig, f)
}

/// Re-run the motion analysis of a stored probe at another fraction and
/// answer `probe_motion` (or `probe_error`).
fn reanalyse(probes: &Probes, data_dir: &Path, writer: &Writer, r: Reanalysis) {
    let t0 = std::time::Instant::now();
    let still = probes.lock().unwrap().bias.is_still(r.id);
    let call = probes.lock().unwrap().history.iter().find(|d| d.id == r.id).map(|d| d.call.clone());
    let (motion, err, summary, f) = match motion_for_probe(probes, data_dir, r.id, r.fraction) {
        Ok((c, mut e)) => {
            let s = apply_bias(probes, data_dir, writer, r.id, &c, still, &mut e);
            let f = e.fraction;
            (Some(e), None, s, f)
        }
        Err(e) => {
            if e.contains("No such file") && call.is_none() {
                let _ = r.reply.send(error(r.id, "no longer in memory, and not saved"));
                return;
            }
            let f = call.as_ref().map_or(r.fraction, |c| motion::effective_fraction(c, r.fraction));
            let s = call.as_ref().and_then(|c| probes.lock().unwrap().bias.summary(&c.signature(), f));
            (None, Some(e), s, f)
        }
    };
    {
        let mut p = probes.lock().unwrap();
        if let Some(d) = p.history.iter_mut().find(|d| d.id == r.id) {
            d.fraction = f;
            d.sample = motion.as_ref().map(|m| m.sample.clone());
            d.still = still;
        }
    }
    eprintln!("probe {}: motion at f = {f:.3} in {:.0} ms{}", r.id, t0.elapsed().as_secs_f64() * 1e3, err.as_deref().map(|e| format!(" ({e})")).unwrap_or_default());
    let _ = r.reply.send(msg("probe_motion", serde_json::json!({"id": r.id, "fraction": f, "motion": motion, "motion_error": err, "still": still, "motion_bias": summary})));
}

/// Send the result and remember it. Returns (sent at, arrival, reported
/// emission), server us.
fn finish(probes: &Probes, writer: &crate::writer::Writer, dir: &std::path::Path, geom: &Geometry, job: Job, result: (ProbeOutcome, Option<BiasSummary>), compute_ms: f64) -> (f64, Option<f64>, f64) {
    let (out, bias_summary) = result;
    let p = &job.p;
    let an = out.call.as_ref();
    let arrival_us = match (an, job.clock) {
        (Some(a), Some((f, us, per))) => Some(us + (a.start_frame - f) * per),
        _ => None,
    };
    let latency_ms = arrival_us.map(|a| (a - p.server_us) / 1000.0);
    let direction = returns_model::direction_json(&out);
    let arrivals = returns_model::arrivals_json(&out);
    let summary = serde_json::json!({
        "id": p.id,
        "server_us": p.server_us,
        "accepted": out.accepted,
        "reject": out.reject,
        "snr_db": an.map(|a| a.snr_db),
        "az": out.direction().map(|d| d.az_deg),
        "el": out.direction().map(|d| d.el_deg),
        "flags": out.returns.as_ref().map(|r| r.channels.iter().filter(|c| matches!(c.flag, pacal_core::returns::Flag::Bad)).count()),
        "still": p.still,
    });
    let body = serde_json::json!({
        "id": p.id,
        "server_us": p.server_us,
        "call": p.call,
        "temp_c": p.temp_c,
        "geometry": job.geometry,
        "accepted": out.accepted,
        "reject": out.reject,
        "snr_db": an.map(|a| a.snr_db),
        "channel_snr_db": an.map(|a| a.channel_snr_db.clone()),
        "level_dbfs": an.map(|a| a.level_dbfs),
        "clipped": an.map(|a| a.clipped),
        "latency_ms": latency_ms,
        "direction": direction,
        "arrivals": arrivals,
        "compute_ms": compute_ms.round(),
        "returns": out.returns.as_ref().map(|r| payload(r, geom)),
        "motion": out.motion,
        "motion_error": out.motion_error,
        "motion_fraction": out.motion.as_ref().map_or(p.fraction, |m| m.fraction),
        "still": p.still,
        "motion_bias": bias_summary,
    });
    let message: Arc<str> = msg("probe_result", &body).into();
    // Remember it before answering, so a `probe_list` right after the result finds it.
    let n = job.chans.first().map(|c| c.len()).unwrap_or(0);
    let mut interleaved = Vec::with_capacity(n * CHANNELS);
    for f in 0..n {
        for ch in &job.chans {
            interleaved.push(ch[f].round().clamp(-32768.0, 32767.0) as i16);
        }
    }
    {
        let raw = RawProbe { interleaved: interleaved.clone(), frames: n, first_frame: job.first_frame as f64, rate: job.rate, call: p.call.clone(), model: job.model.clone(), outcome: out.call.clone() };
        let mut st = probes.lock().unwrap();
        st.history.push_back(Done {
            id: p.id,
            summary,
            message: message.clone(),
            raw: Some(Arc::new(raw)),
            call: p.call.clone(),
            az_el: out.direction().map(|d| (d.az_deg, d.el_deg)),
            still: p.still,
            fraction: out.motion.as_ref().map_or(p.fraction, |m| m.fraction),
            sample: out.motion.as_ref().map(|m| m.sample.clone()),
        });
        while st.history.len() > HISTORY {
            st.history.pop_front();
        }
    }
    let _ = p.reply.send(message.to_string());
    let sent_us = now_us();
    eprintln!(
        "probe {}: {} in {:.0} ms ({} bytes){}",
        p.id,
        if out.accepted { "accepted".to_string() } else { format!("rejected: {}", out.reject.as_deref().unwrap_or("")) },
        compute_ms,
        message.len(),
        latency_ms.map(|l| format!(", latency {l:.0} ms")).unwrap_or_default()
    );
    // Keep the raw window for offline analysis (writer thread; never a session dir).
    let meta = serde_json::json!({
        "format": "pacal-probe-v1",
        "id": p.id,
        "server_us": p.server_us,
        "received_us": p.received_us,
        "call": p.call,
        "temp_c": p.temp_c,
        "geometry": job.geometry,
        "model": job.model,
        "first_frame": job.first_frame,
        "rate": job.rate,
        "frames": job.chans.first().map(|c| c.len()).unwrap_or(0),
        "channels": CHANNELS,
        "stream": job.stream,
        "gap": job.gap,
        "accepted": out.accepted,
        "reject": out.reject,
        "latency_ms": latency_ms,
        "direction": body["direction"].clone(),
        "motion_fraction": body["motion_fraction"].clone(),
        "still": p.still,
        "motion": out.motion.as_ref().map(|m| serde_json::json!({"angle_deg": m.raw.angle_deg, "sigma_deg": m.raw.sigma_deg, "d_deg": m.raw.d_deg, "rate_deg_s": m.raw.rate_deg_s})),
    });
    let mut pcm = Vec::with_capacity(n * CHANNELS * 2);
    for v in &interleaved {
        pcm.extend_from_slice(&v.to_le_bytes());
    }
    let base: PathBuf = dir.join(format!("{}", p.id));
    writer.replace(base.with_extension("pcm"), pcm);
    writer.replace(base.with_extension("json"), serde_json::to_vec_pretty(&meta).unwrap_or_default());
    prune_probe_dir(dir, KEEP_SAVED_PROBES);
    (sent_us, arrival_us, p.server_us)
}

/// Saved probes kept on disk (about 250 KB each); older ones are deleted.
const KEEP_SAVED_PROBES: usize = 200;

/// Keep only the newest `keep` probes (by modification time) in `dir`.
fn prune_probe_dir(dir: &std::path::Path, keep: usize) {
    let Ok(rd) = std::fs::read_dir(dir) else { return };
    let mut stems: std::collections::HashMap<String, std::time::SystemTime> = std::collections::HashMap::new();
    for e in rd.flatten() {
        let path = e.path();
        let (Some(stem), Some(ext)) = (path.file_stem().and_then(|s| s.to_str()), path.extension().and_then(|s| s.to_str())) else { continue };
        if ext != "json" && ext != "pcm" {
            continue;
        }
        let t = e.metadata().and_then(|m| m.modified()).unwrap_or(std::time::UNIX_EPOCH);
        let slot = stems.entry(stem.to_string()).or_insert(t);
        *slot = (*slot).max(t);
    }
    if stems.len() <= keep {
        return;
    }
    let mut v: Vec<_> = stems.into_iter().collect();
    v.sort_by_key(|(_, t)| std::cmp::Reverse(*t));
    for (stem, _) in v.into_iter().skip(keep) {
        for ext in ["json", "pcm"] {
            let _ = std::fs::remove_file(dir.join(format!("{stem}.{ext}")));
        }
    }
}

#[cfg(test)]
mod tests;
