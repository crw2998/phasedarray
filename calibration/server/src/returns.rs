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

use crate::returns_model::{self, SavedCalibration};
use crate::state::{msg, now_us, Shared, MIN_SOLVE_CALLS};
use pacal_core::geometry::{sound_speed_mm_per_us, Geometry};
use pacal_core::returns::{analyze_probe, payload, ProbeOutcome, ReturnsConfig};
use pacal_core::session;
use pacal_core::signals::CallSpec;
use pacal_core::CHANNELS;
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
const RUN_ACTIVE_S: f64 = 4.0;
/// Re-read the latest saved calibration at most this often, s.
const CAL_RESCAN_S: f64 = 60.0;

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
}

struct Done {
    id: u64,
    summary: serde_json::Value,
    message: Arc<str>,
}

#[derive(Default)]
pub struct ProbeStore {
    incoming: Vec<Pending>,
    /// Ids accepted so far (pending or done), to ignore retries.
    seen: VecDeque<u64>,
    history: VecDeque<Done>,
}

pub type Probes = Arc<Mutex<ProbeStore>>;

pub fn new_store() -> Probes {
    Arc::new(Mutex::new(ProbeStore::default()))
}

#[derive(Deserialize)]
#[serde(tag = "t", rename_all = "snake_case")]
enum ProbeMsg {
    Probe { id: u64, server_us: f64, call: Option<CallSpec>, temp_c: Option<f64>, geometry: Option<GeometryChoice> },
    ProbeGet { id: u64 },
    ProbeList,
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
        ProbeMsg::Probe { id, server_us, call, temp_c, geometry } => {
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
            p.incoming.push(Pending { id, server_us, call, temp_c, geometry: geometry.unwrap_or_default(), received_us: now, reply: reply.clone(), wide: false });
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
            let (job, out) = match tokio::task::spawn_blocking(move || run(job)).await {
                Ok(x) => x,
                Err(_) => continue,
            };
            let compute_ms = t0.elapsed().as_secs_f64() * 1e3;
            let frames = job.chans.first().map_or(0, Vec::len);
            if !job.p.wide && session::needs_wide_window(out.call.as_ref(), job.first_frame as f64, frames, job.rate, &job.p.call, probe_tail_s()) {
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

/// Cut the windows of pending probes whose audio has arrived; time out the rest.
fn take_jobs(st: &Shared, pending: &mut Vec<Pending>, cache: &CalCache) -> Vec<Job> {
    let s = st.lock().unwrap();
    let now = now_us();
    // Model: a live session solution (as State::model), else the latest saved one.
    let live = s.session.as_ref().and_then(|x| x.solution.as_ref().filter(|sol| sol.n_calls_used >= MIN_SOLVE_CALLS).map(|_| x.meta.id.clone()));
    let live_model = live.as_ref().map(|_| s.model());
    let mut jobs = Vec::new();
    let mut keep = Vec::new();
    for p in pending.drain(..) {
        let (model, geometry) = match (p.geometry, &live_model, &cache.cal) {
            (GeometryChoice::Auto, Some(m), _) => {
                let mut m = m.clone();
                m.c_mm_per_us = sound_speed_mm_per_us(p.temp_c);
                (m, format!("calibration of the running session {}", live.as_deref().unwrap_or("")))
            }
            (GeometryChoice::Auto, None, Some(cal)) => (returns_model::calibrated_model(cal, p.temp_c), format!("calibration of session {}", cal.session)),
            _ => (returns_model::nominal_model(&s.geom, p.temp_c), "nominal (CAD)".to_string()),
        };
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

fn run(job: Job) -> (Job, ProbeOutcome) {
    let mut planner = rustfft::FftPlanner::new();
    let out = analyze_probe(&mut planner, &job.chans, job.first_frame as f64, job.rate, &job.p.call, &job.model, job.gap, &ReturnsConfig::default());
    (job, out)
}

/// Send the result and remember it. Returns (sent at, arrival, reported
/// emission), server us.
fn finish(probes: &Probes, writer: &crate::writer::Writer, dir: &std::path::Path, geom: &Geometry, job: Job, out: ProbeOutcome, compute_ms: f64) -> (f64, Option<f64>, f64) {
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
    });
    let message: Arc<str> = msg("probe_result", &body).into();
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
    {
        let mut st = probes.lock().unwrap();
        st.history.push_back(Done { id: p.id, summary, message });
        while st.history.len() > HISTORY {
            st.history.pop_front();
        }
    }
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
    });
    let n = job.chans.first().map(|c| c.len()).unwrap_or(0);
    let mut pcm = Vec::with_capacity(n * CHANNELS * 2);
    for f in 0..n {
        for ch in &job.chans {
            pcm.extend_from_slice(&(ch[f].round().clamp(-32768.0, 32767.0) as i16).to_le_bytes());
        }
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
