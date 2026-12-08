//! Dataset screen: record real samples of the randomized bird-like calls with
//! ground-truth directions (`pacal_core::dataset`), independent of
//! calibration runs.
//!
//! Protocol (phone WebSocket; every message `t` starts with "dataset_"):
//! * `dataset_list` -> `dataset_list {datasets: [{name, kind, generator,
//!   created_utc, counts: {total, ok, flagged}}]}`. The datasets "thrush" and
//!   "warbler" are created with their default generators on first start.
//! * `dataset_get {name}` -> `dataset_info {name, kind, generator,
//!   created_utc, counts, samples: [SampleSummary]}` (oldest first: the
//!   screen's sky plot and last sample).
//! * `dataset_save {name, kind, generator}`: create a dataset, or change the
//!   ranges of one that has no samples yet (a dataset's samples all come from
//!   one generator; for other ranges create another dataset) -> `dataset_list`,
//!   then `dataset_info`.
//! * `dataset_delete {name, sample_id, reason?}`: soft-delete a sample (moved
//!   to `deleted/<id>/`, out of the index, summaries and archive) ->
//!   `dataset_deleted {name, sample_id}`, then `dataset_list` and `dataset_info`.
//! * `dataset_plan {name, calls_per_sample?, gap_s?, moved_threshold_deg?}`:
//!   the server draws a seed and the calls -> `dataset_plan {plan_id, name,
//!   seed, protocol, items: [{role, index, call, offset_s}], total_s,
//!   queued}`. Refused (`dataset_error {code: "refused"}`) while a
//!   calibration run is chirping or without device audio, (`code:
//!   "bad_plan"`) for an unknown dataset or bad settings, and (`code:
//!   "busy"`) while `MAX_QUEUED` samples wait to be saved (ask again
//!   shortly). A phone recording continuously asks for the next plan while
//!   it plays the current one.
//! * The phone plays the items at their offsets and reports each item's
//!   emission in server time, once the sample has been played in full
//!   (a sample stopped part-way is never reported, and its plan expires):
//!   `dataset_emits {plan_id, emits: [server_us], temp_c?, temp_source?}` ->
//!   `dataset_ack {plan_id, sample_id, wait_s, queued}`.
//!   Once the device audio covers the sample (`PRE_S` before the first
//!   chirp's emission to `POST_S` after the last one's end), the loop cuts it
//!   and hands it to the file worker, which labels it
//!   (`pacal_core::dataset::record`: both chirps through
//!   `session::process_call` with the array model a probe would get), writes
//!   `data_dir/datasets/<name>/samples/<sample_id>/` plus its `index.jsonl`
//!   line, and answers that phone with `dataset_result {plan_id, name,
//!   sample: SampleSummary, counts, compute_ms}` (or `dataset_error {plan_id,
//!   error}`). The loop itself never waits on the disk (the app's data
//!   directory is a network file system, ~0.3 s per file operation), so
//!   plans and cuts keep flowing while earlier samples are being saved.
//!   Saves, deletes and dataset edits all go through the one worker, in order.
//!
//! Nothing here creates or touches a calibration session: it only reads the
//! running one to refuse while it chirps. File schema: `calibration/DATASET.md`.
//!
//! `GET /api/datasets/{name}/archive.tar` (signed-in user): `datasets/<name>/`
//! as is, as an uncompressed tar (paths `<name>/...`), streamed from disk.

use crate::returns::{self, choose_model, GeometryChoice};
use crate::returns_model::{self, SavedCalibration};
use crate::state::{format_utc, msg, now_us, Shared};
use axum::body::{Body, Bytes};
use axum::http::{header, StatusCode};
use axum::response::{IntoResponse, Response};
use pacal_core::dataset::{self as ds, Capture, DatasetSpec, Flag, Generator, Plan, Protocol, SampleSummary};
use serde::Deserialize;
use std::collections::{HashMap, VecDeque};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use tokio::sync::mpsc::{UnboundedReceiver, UnboundedSender};
use tokio::sync::Notify;

/// Give up on a sample whose audio has not arrived this long after its end, s.
pub const CAPTURE_TIMEOUT_S: f64 = 20.0;
/// A plan not played within this long is forgotten, s.
const PLAN_TTL_S: f64 = 120.0;
/// Reported emissions may differ from the plan's offsets by this much, s.
const OFFSET_TOLERANCE_S: f64 = 0.03;
/// Samples cut and waiting for the file worker beyond which new plans are
/// refused ("busy"); each holds its audio in memory (~15 MB at 48 kHz).
pub const MAX_QUEUED: usize = 6;

#[derive(Deserialize)]
#[serde(tag = "t", rename_all = "snake_case")]
enum DatasetMsg {
    DatasetList,
    DatasetGet { name: String },
    DatasetSave { name: String, kind: String, generator: serde_json::Value },
    DatasetPlan { name: String, calls_per_sample: Option<u32>, gap_s: Option<f64>, moved_threshold_deg: Option<f64> },
    DatasetEmits { plan_id: u64, emits: Vec<f64>, temp_c: Option<f64>, temp_source: Option<String> },
    DatasetDelete { name: String, sample_id: String, reason: Option<String> },
}

struct Op {
    msg: DatasetMsg,
    reply: UnboundedSender<String>,
}

struct PendingPlan {
    plan_id: u64,
    name: String,
    plan: Plan,
    protocol: Protocol,
    created_us: f64,
}

struct CaptureReq {
    p: PendingPlan,
    sample: String,
    emits: Vec<f64>,
    temp_c: Option<f64>,
    temp_source: Option<String>,
    reply: UnboundedSender<String>,
    start_us: f64,
    end_us: f64,
}

#[derive(Default)]
pub struct Hub {
    ops: VecDeque<Op>,
    pub notify: Arc<Notify>,
}

pub type Datasets = Arc<Mutex<Hub>>;

pub fn new_hub() -> Datasets {
    Arc::new(Mutex::new(Hub::default()))
}

fn error(plan_id: Option<u64>, e: &str) -> String {
    msg("dataset_error", serde_json::json!({"plan_id": plan_id, "error": e}))
}

/// An error with a `code` the phone acts on: "refused" / "bad_plan" (stop
/// recording), "busy" (ask again shortly).
fn error_code(plan_id: Option<u64>, code: &str, e: &str) -> String {
    msg("dataset_error", serde_json::json!({"plan_id": plan_id, "code": code, "error": e}))
}

/// Handle a phone message if it is ours (`t` starts with "dataset_"): the
/// reply comes from the loop on `reply`; Some(Some(error)) for a bad message.
pub fn ws_message(hub: &Datasets, text: &str, reply: &UnboundedSender<String>) -> Option<Option<String>> {
    let v: serde_json::Value = serde_json::from_str(text).ok()?;
    if !v.get("t")?.as_str()?.starts_with("dataset_") {
        return None;
    }
    let m = match serde_json::from_value::<DatasetMsg>(v) {
        Ok(m) => m,
        Err(e) => return Some(Some(error(None, &format!("bad message: {e}")))),
    };
    let mut h = hub.lock().unwrap();
    h.ops.push_back(Op { msg: m, reply: reply.clone() });
    h.notify.notify_one();
    Some(None)
}

/// The datasets in memory: spec and sample summaries (oldest first).
struct Loaded {
    data_dir: PathBuf,
    specs: HashMap<String, DatasetSpec>,
    samples: HashMap<String, Vec<SampleSummary>>,
    plans: Vec<PendingPlan>,
    /// Reported samples waiting for their audio.
    captures: Vec<CaptureReq>,
    /// Cut samples handed to the file worker and not yet saved: (plan_id, dataset).
    queued: Vec<(u64, String)>,
    jobs: UnboundedSender<Job>,
    done: UnboundedSender<Done>,
    cal: Option<SavedCalibration>,
    cal_at_us: f64,
    /// A rescan of the latest saved calibration is running.
    cal_scanning: bool,
}

/// Work for the file worker (one at a time, in order).
enum Job {
    Sample(Box<(CaptureReq, Cut)>),
    Delete { name: String, sample_id: String, reason: Option<String>, reply: UnboundedSender<String> },
    Save { spec: DatasetSpec, reply: UnboundedSender<String> },
}

/// What the file worker did, applied by the loop.
enum Done {
    Sample { plan_id: u64, name: String, reply: UnboundedSender<String>, out: Result<SampleSummary, String>, label_ms: f64, file_ms: f64 },
    Deleted { name: String, sample_id: String, reason: Option<String>, reply: UnboundedSender<String>, out: Result<(), String> },
    Saved { spec: DatasetSpec, reply: UnboundedSender<String>, out: Result<(), String> },
    Cal(Option<SavedCalibration>),
}

impl Job {
    /// The answer if the job dies (a panic in the blocking task).
    fn failed(&self) -> Done {
        let e = || "processing failed".to_string();
        match self {
            Job::Sample(b) => Done::Sample { plan_id: b.0.p.plan_id, name: b.0.p.name.clone(), reply: b.0.reply.clone(), out: Err(e()), label_ms: 0.0, file_ms: 0.0 },
            Job::Delete { name, sample_id, reason, reply } => Done::Deleted { name: name.clone(), sample_id: sample_id.clone(), reason: reason.clone(), reply: reply.clone(), out: Err(e()) },
            Job::Save { spec, reply } => Done::Saved { spec: spec.clone(), reply: reply.clone(), out: Err(e()) },
        }
    }

    /// Run it (blocking: labels and files).
    fn run(self, data_dir: &std::path::Path) -> Done {
        match self {
            Job::Sample(b) => {
                let (c, x) = *b;
                let dir = ds::datasets_dir(data_dir).join(&c.p.name);
                let t0 = std::time::Instant::now();
                let mut planner = rustfft::FftPlanner::new();
                let geom = pacal_core::geometry::Geometry::nominal();
                let cap = Capture {
                    dataset: &c.p.name,
                    sample_id: c.sample.clone(),
                    chans: x.chans,
                    fs: x.fs,
                    first_frame: x.first_frame as f64,
                    start_unix_us: x.start_unix_us,
                    emit_us: c.emits.clone(),
                    emit_frames: x.emit_frames,
                    plan: &c.p.plan,
                    moved_threshold_deg: c.p.protocol.moved_threshold_deg,
                    geometry: &geom,
                    model: x.model,
                    calibration: x.calibration,
                    temp_c: Some(x.temp_c),
                    temp_source: x.temp_source,
                    gaps: x.gaps,
                    firmware: x.firmware,
                    server_version: server_version(),
                };
                let rec = ds::record(&mut planner, &cap);
                let label_ms = t0.elapsed().as_secs_f64() * 1e3;
                let t1 = std::time::Instant::now();
                let out = ds::write_sample(&dir, &rec).map(|_| SampleSummary::of(&rec.labels)).map_err(|e| format!("cannot write the sample: {e}"));
                Done::Sample { plan_id: c.p.plan_id, name: c.p.name.clone(), reply: c.reply, out, label_ms, file_ms: t1.elapsed().as_secs_f64() * 1e3 }
            }
            Job::Delete { name, sample_id, reason, reply } => {
                let out = ds::delete_sample(&ds::datasets_dir(data_dir).join(&name), &sample_id, reason.as_deref(), &now_utc()).map_err(|e| format!("cannot delete {sample_id}: {e}"));
                Done::Deleted { name, sample_id, reason, reply, out }
            }
            Job::Save { spec, reply } => {
                let out = ds::save_spec(&ds::datasets_dir(data_dir).join(&spec.name), &spec).map_err(|e| format!("cannot save: {e}"));
                Done::Saved { spec, reply, out }
            }
        }
    }
}

/// The file worker: runs the jobs one at a time on the blocking pool.
async fn file_worker(data_dir: PathBuf, mut jobs: UnboundedReceiver<Job>, done: UnboundedSender<Done>) {
    while let Some(job) = jobs.recv().await {
        let failed = job.failed();
        let dd = data_dir.clone();
        let d = tokio::task::spawn_blocking(move || job.run(&dd)).await.unwrap_or(failed);
        if done.send(d).is_err() {
            return;
        }
    }
}

fn counts(v: &[SampleSummary]) -> serde_json::Value {
    let ok = v.iter().filter(|s| s.flag == Flag::Ok).count();
    serde_json::json!({"total": v.len(), "ok": ok, "flagged": v.len() - ok})
}

impl Loaded {
    /// Apply what the file worker did and answer the phone that asked.
    fn finish(&mut self, d: Done) {
        match d {
            Done::Sample { plan_id, name, reply, out, label_ms, file_ms } => {
                self.queued.retain(|q| q.0 != plan_id);
                let ms = label_ms + file_ms;
                match out {
                    Ok(sum) => {
                        eprintln!("dataset: {name}/{} {:?} in {ms:.0} ms (labels {label_ms:.0} ms, files {file_ms:.0} ms; {} more queued)", sum.sample_id, sum.flag, self.queued.len());
                        let list = self.samples.entry(name.clone()).or_default();
                        list.push(sum.clone());
                        let _ = reply.send(msg("dataset_result", serde_json::json!({"plan_id": plan_id, "name": name, "sample": sum, "counts": counts(list), "compute_ms": ms.round(), "queued": self.queued.len()})));
                    }
                    Err(e) => {
                        eprintln!("dataset: {name}: {e}");
                        let _ = reply.send(error(Some(plan_id), &e));
                    }
                }
            }
            Done::Deleted { name, sample_id, reason, reply, out } => match out {
                Ok(()) => {
                    if let Some(list) = self.samples.get_mut(&name) {
                        list.retain(|s| s.sample_id != sample_id);
                    }
                    eprintln!("dataset: {name}/{sample_id} deleted ({})", reason.as_deref().unwrap_or("no reason given"));
                    let _ = reply.send(msg("dataset_deleted", serde_json::json!({"name": name, "sample_id": sample_id})));
                    let _ = reply.send(self.list_msg());
                    let _ = reply.send(self.info_msg(&name));
                }
                Err(e) => {
                    let _ = reply.send(error(None, &e));
                }
            },
            Done::Saved { spec, reply, out } => match out {
                Ok(()) => {
                    let name = spec.name.clone();
                    eprintln!("dataset: saved {name} ({})", spec.generator.kind());
                    self.samples.entry(name.clone()).or_default();
                    self.specs.insert(name.clone(), spec);
                    let _ = reply.send(self.list_msg());
                    let _ = reply.send(self.info_msg(&name));
                }
                Err(e) => {
                    let _ = reply.send(error(None, &e));
                }
            },
            Done::Cal(cal) => {
                self.cal = cal;
                self.cal_at_us = now_us();
                self.cal_scanning = false;
            }
        }
    }

    /// Re-read the latest saved calibration in the background (it lists the
    /// sessions on the network disk, seconds on the app).
    fn rescan_cal(&mut self) {
        if self.cal_scanning || now_us() - self.cal_at_us <= returns::CAL_RESCAN_S * 1e6 {
            return;
        }
        self.cal_scanning = true;
        let (dir, done) = (self.data_dir.join("sessions"), self.done.clone());
        tokio::spawn(async move {
            let cal = tokio::task::spawn_blocking(move || returns_model::latest_saved(&dir)).await.unwrap_or(None);
            let _ = done.send(Done::Cal(cal));
        });
    }

    fn list_msg(&self) -> String {
        let mut names: Vec<&String> = self.specs.keys().collect();
        names.sort();
        let v: Vec<serde_json::Value> = names
            .iter()
            .map(|n| {
                let s = &self.specs[*n];
                let mut v = serde_json::to_value(&s.generator).unwrap_or_default();
                v["name"] = s.name.clone().into();
                v["created_utc"] = s.created_utc.clone().into();
                v["counts"] = counts(self.samples.get(*n).map(Vec::as_slice).unwrap_or(&[]));
                v
            })
            .collect();
        msg("dataset_list", serde_json::json!({"datasets": v}))
    }

    fn info_msg(&self, name: &str) -> String {
        match self.specs.get(name) {
            Some(spec) => {
                let samples = self.samples.get(name).map(Vec::as_slice).unwrap_or(&[]);
                let mut v = serde_json::to_value(&spec.generator).unwrap_or_default();
                v["name"] = name.into();
                v["created_utc"] = spec.created_utc.clone().into();
                v["counts"] = counts(samples);
                v["samples"] = serde_json::to_value(samples).unwrap_or_default();
                msg("dataset_info", v)
            }
            None => error(None, &format!("no dataset named {name}")),
        }
    }
}

fn now_utc() -> String {
    format_utc((now_us() / 1e6) as u64)
}

/// `pacal-server <version> (binary sha256 <16 hex>)`, computed once.
fn server_version() -> String {
    static V: std::sync::OnceLock<String> = std::sync::OnceLock::new();
    V.get_or_init(|| {
        use sha2::{Digest, Sha256};
        let sha = std::env::current_exe().and_then(std::fs::read).map(|b| Sha256::digest(&b).iter().take(8).map(|x| format!("{x:02x}")).collect::<String>()).unwrap_or_else(|_| "unknown".into());
        format!("pacal-server {} (binary sha256 {sha})", env!("CARGO_PKG_VERSION"))
    })
    .clone()
}

fn random_u32() -> u32 {
    let mut b = [0u8; 4];
    getrandom::fill(&mut b).expect("OS random source");
    u32::from_le_bytes(b)
}

fn sample_id() -> String {
    let t = (now_us() / 1e6) as u64;
    let hex: String = (0..2).map(|_| format!("{:02x}", random_u32() as u8)).collect();
    format!("{}-{hex}", format_utc(t).replace([':', '-'], "").replace('T', "-").trim_end_matches('Z'))
}

/// Background loop: load the datasets, answer requests, capture samples
/// once their audio has arrived (woken by new audio and new requests).
pub async fn dataset_loop(st: Shared, hub: Datasets) {
    let data_dir = st.lock().unwrap().data_dir.clone();
    let loaded = {
        let d = data_dir.clone();
        let now = now_utc();
        tokio::task::spawn_blocking(move || {
            if let Err(e) = ds::ensure_defaults(&d, &now) {
                eprintln!("dataset: cannot create the default datasets: {e}");
            }
            let specs = ds::list_datasets(&d);
            let samples: HashMap<String, Vec<SampleSummary>> = specs.iter().map(|s| (s.name.clone(), ds::summaries(&ds::datasets_dir(&d).join(&s.name)))).collect();
            let cal = returns_model::latest_saved(&d.join("sessions"));
            (specs, samples, cal)
        })
        .await
    };
    let (specs, samples, cal) = loaded.unwrap_or_default();
    eprintln!("dataset: {} datasets, {} samples", specs.len(), samples.values().map(Vec::len).sum::<usize>());
    let (jobs, jobs_rx) = tokio::sync::mpsc::unbounded_channel();
    let (done, mut done_rx) = tokio::sync::mpsc::unbounded_channel();
    tokio::spawn(file_worker(data_dir.clone(), jobs_rx, done.clone()));
    let mut ld = Loaded {
        data_dir,
        specs: specs.into_iter().map(|s| (s.name.clone(), s)).collect(),
        samples,
        plans: Vec::new(),
        captures: Vec::new(),
        queued: Vec::new(),
        jobs,
        done,
        cal,
        cal_at_us: now_us(),
        cal_scanning: false,
    };
    let notify = hub.lock().unwrap().notify.clone();
    let mut wake = st.lock().unwrap().wake.subscribe();
    let mut tick = tokio::time::interval(std::time::Duration::from_millis(500));
    tick.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
    loop {
        let ops: Vec<Op> = hub.lock().unwrap().ops.drain(..).collect();
        for op in ops {
            handle(&st, &mut ld, op);
        }
        if !ld.captures.is_empty() {
            ld.rescan_cal();
            captures(&st, &mut ld);
        }
        let now = now_us();
        ld.plans.retain(|p| now - p.created_us < PLAN_TTL_S * 1e6);
        tokio::select! {
            _ = tick.tick() => {}
            _ = notify.notified() => {}
            Some(d) = done_rx.recv() => ld.finish(d),
            r = wake.changed() => {
                if r.is_err() {
                    tick.tick().await;
                }
            }
        }
    }
}

/// Why a sample cannot be recorded now (calibration chirping, no audio).
fn refuse(st: &Shared) -> Option<String> {
    let s = st.lock().unwrap();
    let now = now_us();
    if let Some(sess) = s.session.as_ref().filter(|x| x.meta.stopped_us.is_none()) {
        if sess.emits.last().is_some_and(|e| now - e.received_us < returns::RUN_ACTIVE_S * 1e6) {
            return Some("a calibration run is chirping; finish or pause it first".into());
        }
    }
    match &s.device.stream {
        Some(x) if now - x.last_rx_us < 5e6 => None,
        _ => Some("no device audio: start the capture first".into()),
    }
}

fn handle(st: &Shared, ld: &mut Loaded, op: Op) {
    let reply = op.reply;
    let send = |m: String| {
        let _ = reply.send(m);
    };
    match op.msg {
        DatasetMsg::DatasetList => send(ld.list_msg()),
        DatasetMsg::DatasetGet { name } => send(ld.info_msg(&name)),
        DatasetMsg::DatasetDelete { name, sample_id, reason } => {
            if !ld.specs.contains_key(&name) {
                send(error(None, &format!("no dataset named {name}")));
                return;
            }
            let _ = ld.jobs.send(Job::Delete { name, sample_id, reason, reply: reply.clone() });
        }
        DatasetMsg::DatasetSave { name, kind, generator } => {
            let generator: Generator = match serde_json::from_value(serde_json::json!({"kind": kind, "generator": generator})) {
                Ok(g) => g,
                Err(e) => return send(error(None, &format!("generator: {e}"))),
            };
            if !ds::valid_name(&name) {
                return send(error(None, "dataset names: lower-case letters, digits, '-' and '_' (up to 40)"));
            }
            if let Err(e) = generator.validate() {
                return send(error(None, &e));
            }
            let pending = ld.queued.iter().any(|q| q.1 == name) || ld.captures.iter().any(|c| c.p.name == name) || ld.plans.iter().any(|p| p.name == name);
            if (pending || ld.samples.get(&name).is_some_and(|v| !v.is_empty())) && ld.specs.get(&name).is_some_and(|s| s.generator != generator) {
                return send(error(None, &format!("{name} already has samples, all from its current ranges: create a new dataset for other ranges")));
            }
            let spec = DatasetSpec { name: name.clone(), generator, created_utc: ld.specs.get(&name).map_or_else(now_utc, |s| s.created_utc.clone()) };
            let _ = ld.jobs.send(Job::Save { spec, reply: reply.clone() });
        }
        DatasetMsg::DatasetPlan { name, calls_per_sample, gap_s, moved_threshold_deg } => {
            let Some(spec) = ld.specs.get(&name) else { return send(error_code(None, "bad_plan", &format!("no dataset named {name}"))) };
            let d = Protocol::default();
            let protocol = Protocol {
                calls_per_sample: calls_per_sample.unwrap_or(d.calls_per_sample),
                gap_s: gap_s.unwrap_or(d.gap_s),
                moved_threshold_deg: moved_threshold_deg.unwrap_or(d.moved_threshold_deg),
            };
            if let Err(e) = protocol.validate() {
                return send(error_code(None, "bad_plan", &e));
            }
            if let Some(e) = refuse(st) {
                return send(error_code(None, "refused", &e));
            }
            if ld.queued.len() >= MAX_QUEUED {
                return send(error_code(None, "busy", &format!("the server is still saving {} samples", ld.queued.len())));
            }
            let seed = random_u32();
            let plan = ds::plan(&spec.generator, &protocol, seed);
            let plan_id = ((now_us() / 1000.0) as u64).max(ld.plans.last().map_or(0, |p| p.plan_id + 1));
            let items: Vec<serde_json::Value> = plan.items.iter().map(|it| serde_json::json!({"role": it.role, "index": it.index, "call": it.call, "offset_s": it.offset_s})).collect();
            send(msg("dataset_plan", serde_json::json!({"plan_id": plan_id, "name": name, "seed": seed, "protocol": protocol, "items": items, "total_s": plan.total_s, "queued": ld.queued.len()})));
            ld.plans.push(PendingPlan { plan_id, name, plan, protocol, created_us: now_us() });
        }
        DatasetMsg::DatasetEmits { plan_id, emits, temp_c, temp_source } => {
            let Some(i) = ld.plans.iter().position(|p| p.plan_id == plan_id) else {
                // A retry of an emits message already taken is ignored.
                if ld.captures.iter().any(|c| c.p.plan_id == plan_id) {
                    return;
                }
                return send(error(Some(plan_id), "unknown or expired plan: record the sample again"));
            };
            let p = &ld.plans[i];
            let n = p.plan.items.len();
            let now = now_us();
            if emits.len() != n || emits.iter().any(|e| !e.is_finite()) {
                return send(error(Some(plan_id), &format!("expected {n} emission times")));
            }
            if (emits[0] - now).abs() > 900e6 {
                return send(error(Some(plan_id), "emission time too far from server time (clock not synced?)"));
            }
            if let Some((k, _)) = p.plan.items.iter().enumerate().find(|(k, it)| ((emits[*k] - emits[0]) * 1e-6 - it.offset_s).abs() > OFFSET_TOLERANCE_S) {
                return send(error(Some(plan_id), &format!("item {k} was not played at its planned offset")));
            }
            if let Some(t) = temp_c {
                if !(-20.0..=50.0).contains(&t) {
                    return send(error(Some(plan_id), "temperature must be -20..50 C"));
                }
            }
            if let Some(e) = refuse(st) {
                return send(error_code(Some(plan_id), "refused", &e));
            }
            let p = ld.plans.remove(i);
            let chirp = ds::reference_chirp();
            let start_us = emits[0] - ds::PRE_S * 1e6;
            let end_us = emits[n - 1] + (chirp.duration() + ds::POST_S) * 1e6;
            let sample = sample_id();
            send(msg("dataset_ack", serde_json::json!({"plan_id": plan_id, "sample_id": sample, "wait_s": ((end_us - now) * 1e-6).max(0.0), "queued": ld.queued.len()})));
            ld.captures.push(CaptureReq { p, sample, emits, temp_c, temp_source, reply: reply.clone(), start_us, end_us });
        }
    }
}

/// Everything cut from the live state for one sample.
struct Cut {
    chans: Vec<Vec<f64>>,
    first_frame: u64,
    fs: f64,
    start_unix_us: Option<f64>,
    emit_frames: Vec<f64>,
    gaps: Vec<[u64; 2]>,
    model: pacal_core::direction::ArrayModel,
    calibration: Option<String>,
    temp_c: f64,
    temp_source: String,
    firmware: Option<String>,
}

/// Cut every reported sample whose audio has arrived and hand it to the
/// file worker; give up on those whose audio never came.
fn captures(st: &Shared, ld: &mut Loaded) {
    let now = now_us();
    let mut keep = Vec::new();
    for c in std::mem::take(&mut ld.captures) {
        match cut(st, &c, ld.cal.as_ref()) {
            Some(x) => {
                ld.queued.push((c.p.plan_id, c.p.name.clone()));
                let _ = ld.jobs.send(Job::Sample(Box::new((c, x))));
            }
            None if now > c.end_us + CAPTURE_TIMEOUT_S * 1e6 => {
                let _ = c.reply.send(error(Some(c.p.plan_id), "no device audio covers this sample (is the device streaming?)"));
            }
            None => keep.push(c),
        }
    }
    ld.captures = keep;
}

/// Cut a sample's audio once the stream covers it (None: not yet / never).
fn cut(st: &Shared, c: &CaptureReq, cal: Option<&SavedCalibration>) -> Option<Cut> {
    let s = st.lock().unwrap();
    let stream = s.device.stream.as_ref()?;
    let (f0, f1) = (stream.us_to_frame(c.start_us)?, stream.us_to_frame(c.end_us)?);
    let (f0, f1) = (f0.max(0.0) as u64, f1.max(0.0) as u64);
    if f1 > stream.end_frame || f0 < stream.base_frame {
        return None;
    }
    let (chans, _gap) = stream.window(f0, f1)?;
    let fs = stream.rate as f64;
    let emit_frames: Vec<f64> = c.emits.iter().map(|&e| stream.us_to_frame(e).map(|f| f - f0 as f64)).collect::<Option<Vec<f64>>>()?;
    let gaps: Vec<[u64; 2]> = stream.gaps.iter().filter(|g| g.0 < f1 && g.1 > f0).map(|g| [g.0.max(f0) - f0, g.1.min(f1) - f0]).collect();
    // Room air: the screen's value if it was typed in ("manual"); else the
    // device's BMP388 plus the stored offset while fresh ("device"); else the
    // screen's value; else 21 C ("default").
    let manual = c.temp_source.as_deref() == Some("manual");
    let (temp_c, temp_source) = match (s.device.diag.air_temp_c(now_us()), c.temp_c) {
        (_, Some(t)) if manual => (t, "manual"),
        (Some((raw, _)), _) => (raw + s.settings.temp_offset_c, "device"),
        (None, Some(t)) => (t, "manual"),
        (None, None) => (21.0, "default"),
    };
    let (model, _, calibration) = choose_model(&s, cal, GeometryChoice::Auto, temp_c);
    Some(Cut { chans, first_frame: f0, fs, start_unix_us: stream.frame_to_us(f0 as f64), emit_frames, gaps, model, calibration, temp_c, temp_source: temp_source.into(), firmware: s.device.diag.firmware() })
}

/// `GET /api/datasets/{name}/archive.tar`: the dataset as a tar, streamed
/// from disk by a blocking task (the caller checked the sign-in).
pub async fn archive_response(data_dir: PathBuf, name: String) -> Response {
    let err = |code: StatusCode, m: &str| (code, axum::Json(serde_json::json!({"error": m}))).into_response();
    if !ds::valid_name(&name) {
        return err(StatusCode::BAD_REQUEST, "bad dataset name");
    }
    let dir = ds::datasets_dir(&data_dir).join(&name);
    let n2 = name.clone();
    let entries = tokio::task::spawn_blocking(move || if dir.join(ds::SPEC_FILE).is_file() { Some(ds::archive_entries(&dir, &n2)) } else { None }).await.ok().flatten();
    let Some(entries) = entries else { return err(StatusCode::NOT_FOUND, "no such dataset") };
    let total = ds::tar_size(&entries);
    let (tx, rx) = tokio::sync::mpsc::channel::<Result<Bytes, std::io::Error>>(4);
    let mtime = (now_us() / 1e6) as u64;
    tokio::task::spawn_blocking(move || stream_tar(&entries, mtime, &tx));
    let body = Body::from_stream(futures_util::stream::unfold(rx, |mut rx| async move { rx.recv().await.map(|x| (x, rx)) }));
    let file = format!("pacal-dataset-{name}-{}.tar", format_utc(mtime).replace([':', '-'], "").replace('T', "-").trim_end_matches('Z'));
    (
        [
            (header::CONTENT_TYPE, "application/x-tar".to_string()),
            (header::CONTENT_DISPOSITION, format!("attachment; filename=\"{file}\"")),
            (header::CONTENT_LENGTH, total.to_string()),
            (header::CACHE_CONTROL, "no-store".to_string()),
        ],
        body,
    )
        .into_response()
}

fn stream_tar(entries: &[(String, PathBuf, u64)], mtime: u64, tx: &tokio::sync::mpsc::Sender<Result<Bytes, std::io::Error>>) {
    use std::io::Read;
    let send = |b: Vec<u8>| tx.blocking_send(Ok(Bytes::from(b))).is_ok();
    for (rel, path, size) in entries {
        let fail = |e: String| {
            eprintln!("dataset archive: {e}");
            let _ = tx.blocking_send(Err(std::io::Error::other(e)));
        };
        let Ok(h) = ds::tar_header(rel, *size, mtime) else { return fail(format!("{rel}: path too long")) };
        if !send(h.to_vec()) {
            return;
        }
        let mut f = match std::fs::File::open(path) {
            Ok(f) => f,
            Err(e) => return fail(format!("{}: {e}", path.display())),
        };
        let mut left = *size;
        while left > 0 {
            let mut buf = vec![0u8; (256 * 1024).min(left as usize)];
            if let Err(e) = f.read_exact(&mut buf) {
                return fail(format!("{}: {e}", path.display()));
            }
            left -= buf.len() as u64;
            if !send(buf) {
                return;
            }
        }
        if !send(vec![0u8; ds::tar_padding(*size)]) {
            return;
        }
    }
    let _ = send(vec![0u8; 1024]);
}

#[cfg(test)]
mod tests;
