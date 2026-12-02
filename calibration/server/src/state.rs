//! Server state: the device stream, the calibration session (emits,
//! detections, solution, coverage), persistence and the processing loop.

use crate::stream::Stream;
use pacal_core::coverage::{self, Coverage, CoverageConfig};
use pacal_core::direction::{self, ArrayModel, DirectionEstimate};
use pacal_core::geometry::{sound_speed_mm_per_us, Geometry};
use pacal_core::pipeline;
use pacal_core::report::{self, CalibrationResult};
use pacal_core::signals::CallSpec;
use pacal_core::solver::{self, CallObs, Solution, SolverConfig};
use pacal_core::tdoa::Arrivals;
use pacal_proto::{Packet, CHANNELS};
use rustfft::FftPlanner;
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use tokio::sync::broadcast;

pub fn now_us() -> f64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_micros() as f64).unwrap_or(0.0)
}

/// Search window around a reported emission time, seconds.
pub const WINDOW_BEFORE_S: f64 = 0.15;
pub const WINDOW_AFTER_S: f64 = 0.45;
/// Give up on an emit if no audio covers it after this long, seconds.
pub const EMIT_TIMEOUT_S: f64 = 30.0;
/// Re-solve after this many new accepted calls.
pub const SOLVE_EVERY: usize = 5;
pub const MIN_SOLVE_CALLS: usize = 12;
/// Model timing sigma before calibration (CAD tolerance), us.
pub const UNCALIBRATED_MODEL_SIGMA_US: f64 = 4.0;
/// Floor of the model sigma after calibration (unmodelled effects), us.
pub const CALIBRATED_MODEL_SIGMA_FLOOR_US: f64 = 0.5;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SessionMeta {
    pub id: String,
    pub created_us: f64,
    pub label: String,
    pub temp_c: f64,
    pub call: CallSpec,
    /// Height of the lowest ports above the nearest hard surface below, mm
    /// (None = "40 cm or more": no reflection guard).
    pub surface_mm: Option<f64>,
    pub source: String,
    pub stopped_us: Option<f64>,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum EmitStatus {
    Pending,
    Working,
    Done,
    NoAudio,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Emit {
    pub id: u64,
    pub server_us: f64,
    pub call: CallSpec,
    pub received_us: f64,
    pub status: EmitStatus,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Detection {
    pub id: usize,
    pub emit_id: u64,
    pub emit_us: f64,
    pub ok: bool,
    pub reject: Option<String>,
    pub start_frame: f64,
    pub stream: (u32, u32),
    /// Estimated wall-clock time the call reached the array, us.
    pub arrival_us: Option<f64>,
    /// Arrival minus reported emission (phone output latency + sync), ms.
    pub latency_ms: Option<f64>,
    pub snr_db: f64,
    pub level_dbfs: [f64; CHANNELS],
    pub clipped: [bool; CHANNELS],
    pub arrivals: Option<Arrivals>,
    pub direction: Option<DirectionEstimate>,
    pub calibrated: bool,
    pub guard_weight: f64,
}

pub struct Session {
    pub meta: SessionMeta,
    pub emits: Vec<Emit>,
    pub detections: Vec<Detection>,
    pub solution: Option<Solution>,
    pub coverage: Option<Coverage>,
    pub result: Option<CalibrationResult>,
    /// Final result files as written (also served from memory: the writer
    /// thread may not have reached the disk yet).
    pub result_files: Option<(Vec<u8>, Vec<u8>)>,
    pub solving: bool,
    pub last_solve_n: usize,
    pub dir: PathBuf,
    recording: bool,
    pub finalizing: bool,
}

pub struct Device {
    pub label: String,
    pub stream: Option<Stream>,
    /// Uplink counters, device telemetry and the diagnostics log.
    pub diag: crate::diag::Diag,
}

pub struct State {
    pub data_dir: PathBuf,
    pub geom: Geometry,
    pub device: Device,
    pub session: Option<Session>,
    pub tx: broadcast::Sender<String>,
    /// Emits from phones, for a simulator following them (device-token API).
    pub emit_log: Vec<(u64, Emit)>,
    pub emit_seq: u64,
    pub writer: crate::writer::Writer,
}

pub type Shared = Arc<Mutex<State>>;

#[derive(Serialize)]
struct Msg<'a, T: Serialize> {
    t: &'a str,
    #[serde(flatten)]
    body: T,
}

pub fn msg<T: Serialize>(t: &str, body: T) -> String {
    serde_json::to_string(&Msg { t, body }).unwrap_or_default()
}

impl State {
    pub fn new(data_dir: PathBuf) -> (Self, broadcast::Receiver<String>) {
        let (tx, rx) = broadcast::channel(512);
        let _ = std::fs::create_dir_all(data_dir.join("sessions"));
        (Self { data_dir, geom: Geometry::nominal(), device: Device { label: String::new(), stream: None, diag: Default::default() }, session: None, tx, emit_log: Vec::new(), emit_seq: 0, writer: crate::writer::Writer::spawn() }, rx)
    }

    pub fn broadcast(&self, s: String) {
        let _ = self.tx.send(s);
    }

    /// Ingest decoded packets from the device.
    pub fn ingest(&mut self, label: &str, packets: &[(Packet, &[u8])]) -> (usize, u64) {
        let rx = now_us();
        let mut accepted = 0;
        self.device.label = label.to_string();
        for (p, raw) in packets {
            let h = &p.header;
            let new_stream = match &self.device.stream {
                // Same boot/epoch but the frame counter jumped back by more
                // than 30 s: a restart reusing the ids, not a retried packet.
                Some(s) => {
                    s.boot_id != h.boot_id
                        || s.epoch != h.epoch
                        || s.rate != h.sample_rate
                        || h.first_frame + 30 * (h.sample_rate as u64) < s.end_frame
                }
                None => true,
            };
            if new_stream {
                if let Some(s) = &self.device.stream {
                    eprintln!("stream: new boot/epoch {:08x}/{} (was {:08x}/{})", h.boot_id, h.epoch, s.boot_id, s.epoch);
                }
                self.device.diag.epoch_started(rx, h.boot_id, h.epoch);
                self.device.stream = Some(Stream::new(h.boot_id, h.epoch, h.sample_rate, h.first_frame));
            }
            let s = self.device.stream.as_mut().unwrap();
            if s.push(p, raw.len(), rx) {
                accepted += 1;
                if let Some(sess) = self.session.as_ref() {
                    if sess.recording && sess.meta.stopped_us.map_or(true, |t| rx < t + 3e6) {
                        self.writer.append(sess.dir.join("audio.pac"), raw.to_vec());
                    }
                }
            }
        }
        (accepted, self.device.stream.as_ref().map(|s| s.end_frame).unwrap_or(0))
    }

    pub fn start_session(&mut self, label: &str, temp_c: f64, call: CallSpec, surface_mm: Option<f64>, source: &str) -> Result<String, String> {
        call.validate()?;
        if !(-20.0..=50.0).contains(&temp_c) {
            return Err("temperature must be -20..50 C".into());
        }
        if let Some(s) = &mut self.session {
            if s.meta.stopped_us.is_none() {
                return Err(format!("session {} is still running; stop it first", s.meta.id));
            }
        }
        let now = now_us();
        let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_secs();
        let id = format!("{}-{}", format_utc(t).replace([':', '-'], "").replace('T', "-").trim_end_matches('Z'), &crate::auth::random_token(3)[..4]);
        let dir = self.data_dir.join("sessions").join(&id);
        std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
        let meta = SessionMeta { id: id.clone(), created_us: now, label: label.chars().take(80).collect(), temp_c, call, surface_mm, source: source.into(), stopped_us: None };
        self.writer.replace(dir.join("meta.json"), serde_json::to_vec_pretty(&meta).unwrap());
        self.session = Some(Session {
            meta,
            emits: Vec::new(),
            detections: Vec::new(),
            solution: None,
            coverage: None,
            result: None,
            result_files: None,
            solving: false,
            last_solve_n: 0,
            dir,
            recording: true,
            finalizing: false,
        });
        eprintln!("session: started {id} ({source})");
        self.broadcast(self.snapshot());
        Ok(id)
    }

    pub fn add_emit(&mut self, id: u64, server_us: f64, call: Option<CallSpec>) -> Result<(), String> {
        let Some(s) = self.session.as_mut() else { return Err("no session running".into()) };
        if s.meta.stopped_us.is_some() {
            return Err("session stopped".into());
        }
        if s.emits.iter().any(|e| e.id == id) {
            return Ok(()); // retry
        }
        let now = now_us();
        if (server_us - now).abs() > 900e6 {
            return Err("emit time too far from server time (clock not synced?)".into());
        }
        let call = call.unwrap_or_else(|| s.meta.call.clone());
        call.validate()?;
        let e = Emit { id, server_us, call, received_us: now, status: EmitStatus::Pending };
        self.writer.append(s.dir.join("events.jsonl"), format!("{}\n", serde_json::to_string(&e).unwrap()).into_bytes());
        self.emit_seq += 1;
        self.emit_log.push((self.emit_seq, e.clone()));
        if self.emit_log.len() > 500 {
            self.emit_log.drain(..100);
        }
        self.session.as_mut().unwrap().emits.push(e);
        Ok(())
    }

    pub fn stop_session(&mut self) -> Result<(), String> {
        let Some(s) = self.session.as_mut() else { return Err("no session".into()) };
        if s.meta.stopped_us.is_none() {
            s.meta.stopped_us = Some(now_us());
            s.finalizing = true;
            self.writer.replace(s.dir.join("meta.json"), serde_json::to_vec_pretty(&s.meta).unwrap());
            eprintln!("session: stopping {}", s.meta.id);
        }
        Ok(())
    }

    pub fn model(&self) -> ArrayModel {
        let temp = self.session.as_ref().map(|s| s.meta.temp_c).unwrap_or(20.0);
        let c = sound_speed_mm_per_us(temp);
        if let Some(sol) = self.session.as_ref().and_then(|s| s.solution.as_ref()) {
            if sol.n_calls_used >= MIN_SOLVE_CALLS {
                return ArrayModel {
                    pos_mm: std::array::from_fn(|i| sol.mics[i].position_mm),
                    delay_us: std::array::from_fn(|i| sol.mics[i].delay_us),
                    c_mm_per_us: c,
                    model_sigma_us: sol.model_sigma_us.max(CALIBRATED_MODEL_SIGMA_FLOOR_US),
                };
            }
        }
        ArrayModel {
            pos_mm: std::array::from_fn(|i| self.geom.mics[i].pos_mm),
            delay_us: [0.0; CHANNELS],
            c_mm_per_us: c,
            model_sigma_us: UNCALIBRATED_MODEL_SIGMA_US,
        }
    }

    pub fn device_status(&self) -> String {
        let now = now_us();
        let mut v = match &self.device.stream {
            Some(s) => serde_json::to_value(s.status(&self.device.label, now)).unwrap_or_default(),
            None => serde_json::json!({"online": false, "label": self.device.label}),
        };
        v["diag"] = self.device.diag.view(now);
        msg("device", v)
    }

    /// Everything a (re)connecting phone needs.
    pub fn snapshot(&self) -> String {
        let geom: Vec<_> = self.geom.mics.iter().map(|m| serde_json::json!({"channel": m.channel, "port": m.port, "station": m.station, "pos_mm": m.pos_mm})).collect();
        let sess = self.session.as_ref().map(|s| {
            serde_json::json!({
                "meta": s.meta,
                "n_emits": s.emits.len(),
                "detections": s.detections.iter().map(slim_detection).collect::<Vec<_>>(),
                "coverage": s.coverage,
                "calibration": s.solution.as_ref().map(calibration_view),
                "result_ready": s.result.is_some(),
                "solving": s.solving,
                "finalizing": s.finalizing,
            })
        });
        msg("snapshot", serde_json::json!({"server_us": now_us(), "geometry": geom, "session": sess, "cells": coverage::make_cells()}))
    }
}

/// Detection without the probability map (for lists); the map goes with the live message.
pub fn slim_detection(d: &Detection) -> serde_json::Value {
    let mut v = serde_json::to_value(d).unwrap_or_default();
    if let Some(dir) = v.get_mut("direction").and_then(|x| x.as_object_mut()) {
        dir.remove("map");
    }
    if let Some(o) = v.as_object_mut() {
        o.remove("arrivals");
    }
    v
}

pub fn calibration_view(s: &Solution) -> serde_json::Value {
    serde_json::json!({
        "mics": s.mics,
        "sigma_us": s.sigma_us,
        "rms_us": s.rms_us,
        "n_calls_used": s.n_calls_used,
        "max_sigma_pos_mm": s.max_sigma_pos_mm,
        "max_sigma_delay_us": s.max_sigma_delay_us,
        "outlier_fraction": s.outlier_fraction,
        "warnings": s.warnings,
        "converged": s.converged,
    })
}

pub fn format_utc(secs: u64) -> String {
    // Civil date from days since epoch (Howard Hinnant's algorithm).
    let days = (secs / 86400) as i64;
    let rem = secs % 86400;
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = if m <= 2 { y + 1 } else { y };
    format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}Z", rem / 3600, (rem / 60) % 60, rem % 60)
}

// ------------------------------------------------------------- processing

struct Job {
    emit: Emit,
    chans: Vec<Vec<f64>>,
    first_frame: u64,
    rate: f64,
    stream: (u32, u32),
    gap: bool,
    model: ArrayModel,
    c: f64,
    geom: Geometry,
    surface_mm: Option<f64>,
}

/// Collect emits whose audio has arrived; time out the rest.
fn take_jobs(st: &mut State) -> Vec<Job> {
    let model = st.model();
    let now = now_us();
    let geom = st.geom.clone();
    let Some(sess) = st.session.as_mut() else { return Vec::new() };
    let c = sound_speed_mm_per_us(sess.meta.temp_c);
    let surface = sess.meta.surface_mm;
    let mut jobs = Vec::new();
    let mut timed_out = Vec::new();
    for e in sess.emits.iter_mut().filter(|e| e.status == EmitStatus::Pending) {
        let mut ready = false;
        if let Some(s) = &st.device.stream {
            let dur = e.call.duration();
            let t0 = e.server_us - WINDOW_BEFORE_S * 1e6;
            let t1 = e.server_us + (WINDOW_AFTER_S + dur) * 1e6;
            if let (Some(f0), Some(f1)) = (s.us_to_frame(t0), s.us_to_frame(t1)) {
                let (f0, f1) = (f0.max(0.0) as u64, f1.max(0.0) as u64);
                if f1 <= s.end_frame {
                    if let Some((chans, gap)) = s.window(f0.max(s.base_frame), f1) {
                        jobs.push(Job {
                            emit: e.clone(),
                            chans,
                            first_frame: f0.max(s.base_frame),
                            rate: s.rate as f64,
                            stream: (s.boot_id, s.epoch),
                            gap,
                            model: model.clone(),
                            c,
                            geom: geom.clone(),
                            surface_mm: surface,
                        });
                        e.status = EmitStatus::Working;
                        ready = true;
                    }
                }
            }
        }
        if !ready && now - e.received_us > EMIT_TIMEOUT_S * 1e6 {
            e.status = EmitStatus::NoAudio;
            timed_out.push(e.id);
        }
    }
    for id in timed_out {
        let _ = st.tx.send(msg("no_audio", serde_json::json!({"emit_id": id, "reason": "no device audio covers this call (is the device streaming?)"})));
    }
    jobs
}

fn run_job(planner: &mut FftPlanner<f64>, j: &Job) -> Detection {
    let an = pipeline::analyze(planner, &j.chans, j.first_frame as f64, j.rate, &j.emit.call, &j.geom, j.c, [false; CHANNELS]);
    let mut d = Detection {
        id: 0,
        emit_id: j.emit.id,
        emit_us: j.emit.server_us,
        ok: false,
        reject: None,
        start_frame: 0.0,
        stream: j.stream,
        arrival_us: None,
        latency_ms: None,
        snr_db: 0.0,
        level_dbfs: [f64::NEG_INFINITY; CHANNELS],
        clipped: [false; CHANNELS],
        arrivals: None,
        direction: None,
        calibrated: j.model.model_sigma_us < UNCALIBRATED_MODEL_SIGMA_US,
        guard_weight: 1.0,
    };
    let Some(an) = an else {
        d.reject = Some("window too short".into());
        return d;
    };
    d.start_frame = an.start_frame;
    d.snr_db = an.snr_db;
    d.level_dbfs = an.level_dbfs;
    d.clipped = an.clipped;
    d.reject = an.reject.clone();
    if j.gap {
        d.reject.get_or_insert_with(|| "audio gap (device upload overflow) in this call".into());
    }
    if let Some(a) = an.arrivals {
        let dir = direction::estimate(&j.model, &a);
        if let Some(h) = j.surface_mm {
            d.guard_weight = solver::reflection_guard_weight(h, dir.el_deg, j.emit.call.band(), j.c);
        }
        d.ok = d.reject.is_none() && !dir.ambiguous;
        if dir.ambiguous && d.reject.is_none() {
            d.reject = Some("ambiguous direction (strong reflection or noise?)".into());
        }
        d.direction = Some(dir);
        d.arrivals = Some(a);
    }
    d
}

/// Background loop: detections, solves, device status.
pub async fn processing_loop(shared: Shared) {
    let mut tick = tokio::time::interval(std::time::Duration::from_millis(200));
    let mut n = 0u64;
    loop {
        tick.tick().await;
        n += 1;
        let jobs = {
            let mut st = shared.lock().unwrap();
            if n % 5 == 0 {
                let now = now_us();
                let online = st.device.stream.as_ref().is_some_and(|s| now - s.last_rx_us < 5e6);
                st.device.diag.note_audio(now, online);
                let s = st.device_status();
                st.broadcast(s);
            }
            take_jobs(&mut st)
        };
        if !jobs.is_empty() {
            let t_jobs = std::time::Instant::now();
            let n_jobs = jobs.len();
            let results = tokio::task::spawn_blocking(move || {
                let mut planner = FftPlanner::new();
                jobs.iter().map(|j| run_job(&mut planner, j)).collect::<Vec<_>>()
            })
            .await
            .unwrap_or_default();
            if t_jobs.elapsed().as_millis() > 1000 {
                eprintln!("processing: {n_jobs} calls took {} ms", t_jobs.elapsed().as_millis());
            }
            let mut st = shared.lock().unwrap();
            for mut d in results {
                let mapped = st.device.stream.as_ref().filter(|s| (s.boot_id, s.epoch) == d.stream).and_then(|s| s.frame_to_us(d.start_frame));
                d.arrival_us = mapped;
                d.latency_ms = mapped.map(|a| (a - d.emit_us) / 1000.0);
                let tx = st.tx.clone();
                let writer = st.writer.clone();
                let Some(sess) = st.session.as_mut() else { continue };
                // Two emits matching the same sound (e.g. a retried event): keep one.
                if d.ok && sess.detections.iter().any(|o| o.ok && o.stream == d.stream && (o.start_frame - d.start_frame).abs() < 2400.0) {
                    d.ok = false;
                    d.reject = Some("duplicate of an earlier call".into());
                }
                d.id = sess.detections.len();
                if let Some(e) = sess.emits.iter_mut().find(|e| e.id == d.emit_id) {
                    e.status = EmitStatus::Done;
                }
                writer.append(sess.dir.join("detections.jsonl"), format!("{}\n", serde_json::to_string(&d).unwrap()).into_bytes());
                let _ = tx.send(msg("detection", &d));
                sess.detections.push(d);
            }
            update_coverage(&mut st);
        }
        maybe_solve(&shared).await;
    }
}

fn accepted_dirs(sess: &Session) -> Vec<(f64, f64)> {
    sess.detections.iter().filter(|d| d.ok).filter_map(|d| d.direction.as_ref().map(|x| (x.az_deg, x.el_deg))).collect()
}

fn update_coverage(st: &mut State) {
    let geom = st.geom.clone();
    let tx = st.tx.clone();
    let Some(sess) = st.session.as_mut() else { return };
    let dirs = accepted_dirs(sess);
    let sources: Vec<[f64; 3]> = sess.detections.iter().filter(|d| d.ok).filter_map(|d| d.direction.as_ref().map(|x| x.source_mm)).collect();
    let c = sound_speed_mm_per_us(sess.meta.temp_c);
    let sigma = sess
        .solution
        .as_ref()
        .map(|s| s.sigma_us)
        .unwrap_or_else(|| {
            let v: Vec<f64> = sess.detections.iter().filter(|d| d.ok).filter_map(|d| d.arrivals.as_ref().map(|a| a.pair_sigma_us)).collect();
            pacal_core::dsp::median(&v)
        })
        .max(0.5);
    let pred = if sources.len() >= 8 {
        solver::predicted_precision(&geom, &sources, sigma, &SolverConfig { c_mm_per_us: c, ..Default::default() }).map(|p| (p.0, p.1))
    } else {
        None
    };
    let ok_arr: Vec<&pacal_core::tdoa::Arrivals> = sess.detections.iter().filter(|d| d.ok).filter_map(|d| d.arrivals.as_ref()).collect();
    let reflection = (ok_arr.len() >= 8).then(|| {
        let shift: Vec<f64> = ok_arr.iter().map(|a| a.gating_shift_us).collect();
        let ps: Vec<f64> = ok_arr.iter().map(|a| a.pair_sigma_us).collect();
        (pacal_core::dsp::median(&shift), pacal_core::dsp::median(&ps))
    });
    let cov = coverage::assess(&dirs, dirs.last().copied(), pred, sess.solution.as_ref().map(|s| s.outlier_fraction), reflection, &CoverageConfig::default());
    let _ = tx.send(msg("coverage", &cov));
    sess.coverage = Some(cov);
}

fn observations(sess: &Session) -> (Vec<CallObs>, Vec<usize>) {
    let ok: Vec<&Detection> = sess.detections.iter().filter(|d| d.ok && d.arrivals.is_some() && d.direction.is_some()).collect();
    let sig: Vec<f64> = ok.iter().map(|d| d.arrivals.as_ref().unwrap().pair_sigma_us).collect();
    let med = pacal_core::dsp::median(&sig).max(0.05);
    let obs = ok
        .iter()
        .map(|d| {
            let a = d.arrivals.as_ref().unwrap();
            CallObs {
                a_us: a.a_us,
                valid: a.valid,
                weight: (med / a.pair_sigma_us).powi(2).clamp(0.25, 4.0) * d.guard_weight,
                init_source_mm: d.direction.as_ref().unwrap().source_mm,
            }
        })
        .collect();
    (obs, ok.iter().map(|d| d.id).collect())
}

async fn maybe_solve(shared: &Shared) {
    let (obs, ids, geom, cfg, finalizing, meta, pending) = {
        let st = shared.lock().unwrap();
        let Some(sess) = st.session.as_ref() else { return };
        if sess.solving {
            return;
        }
        let n_ok = sess.detections.iter().filter(|d| d.ok).count();
        let pending = sess.emits.iter().any(|e| matches!(e.status, EmitStatus::Pending | EmitStatus::Working));
        let finalizing = sess.finalizing && (!pending || now_us() - sess.meta.stopped_us.unwrap_or(0.0) > 8e6);
        let due = n_ok >= MIN_SOLVE_CALLS && n_ok >= sess.last_solve_n + SOLVE_EVERY;
        if !(due || finalizing) {
            return;
        }
        let (obs, ids) = observations(sess);
        let cfg = SolverConfig { c_mm_per_us: sound_speed_mm_per_us(sess.meta.temp_c), ..Default::default() };
        (obs, ids, st.geom.clone(), cfg, finalizing, sess.meta.clone(), pending)
    };
    let _ = pending;
    {
        let mut st = shared.lock().unwrap();
        if let Some(s) = st.session.as_mut() {
            s.solving = true;
            s.last_solve_n = obs.len();
        }
        st.broadcast(msg("solving", serde_json::json!({"n": obs.len(), "final": finalizing})));
    }
    let n_obs = obs.len();
    let out = tokio::task::spawn_blocking(move || {
        let t = std::time::Instant::now();
        let sol = if obs.len() >= cfg.min_calls { solver::solve(&geom, &obs, &cfg) } else { Err(solver::SolveError::TooFewCalls(obs.len())) };
        // Split-half consistency on the final solve.
        let split = if finalizing && obs.len() >= 2 * cfg.min_calls + 4 {
            let a: Vec<CallObs> = obs.iter().step_by(2).cloned().collect();
            let b: Vec<CallObs> = obs.iter().skip(1).step_by(2).cloned().collect();
            match (solver::solve(&geom, &a, &cfg), solver::solve(&geom, &b, &cfg)) {
                (Ok(sa), Ok(sb)) => {
                    let mut dp = 0.0;
                    let mut dd = 0.0;
                    for i in 0..CHANNELS {
                        for k in 0..3 {
                            dp += (sa.mics[i].delta_mm[k] - sb.mics[i].delta_mm[k]).powi(2);
                        }
                        dd += (sa.mics[i].delay_us - sb.mics[i].delay_us).powi(2);
                    }
                    // Each half has ~sqrt(2) the full-set error; the difference sqrt(2) more.
                    Some(((dp / 24.0).sqrt() / 2.0, (dd / 8.0).sqrt() / 2.0))
                }
                _ => None,
            }
        } else {
            None
        };
        eprintln!("solve: {} calls in {:.2} s: {}", obs.len(), t.elapsed().as_secs_f64(), match &sol {
            Ok(s) => format!("sigma {:.2} us, max pos sigma {:.3} mm", s.sigma_us, s.max_sigma_pos_mm),
            Err(e) => e.to_string(),
        });
        (sol, split)
    })
    .await;
    let Ok((sol, split)) = out else { return };
    // Re-estimate every direction with the new model (blocking work outside the lock).
    let model_and_arrivals = {
        let mut st = shared.lock().unwrap();
        if let Some(s) = st.session.as_mut() {
            s.solving = false;
            match &sol {
                Ok(sol) => s.solution = Some(sol.clone()),
                Err(e) => {
                    let _ = st.tx.send(msg("solve_error", serde_json::json!({"error": e.to_string(), "n": n_obs})));
                }
            }
        }
        let model = st.model();
        st.session.as_ref().map(|s| (model, s.detections.iter().map(|d| (d.id, d.arrivals.clone())).collect::<Vec<_>>()))
    };
    if let (Ok(_), Some((model, arrs))) = (&sol, model_and_arrivals) {
        let surface = meta.surface_mm;
        let band = meta.call.band();
        let dirs = tokio::task::spawn_blocking(move || {
            arrs.into_iter().filter_map(|(id, a)| a.map(|a| (id, direction::estimate(&model, &a)))).collect::<Vec<_>>()
        })
        .await
        .unwrap_or_default();
        let mut st = shared.lock().unwrap();
        let c = sound_speed_mm_per_us(meta.temp_c);
        if let Some(s) = st.session.as_mut() {
            for (id, dir) in dirs {
                if let Some(d) = s.detections.get_mut(id) {
                    if let Some(h) = surface {
                        d.guard_weight = solver::reflection_guard_weight(h, dir.el_deg, band, c);
                    }
                    d.direction = Some(dir);
                    d.calibrated = true;
                }
            }
        }
        update_coverage(&mut st);
        let tx = st.tx.clone();
        if let Some(s) = st.session.as_ref() {
            let _ = tx.send(msg("directions", serde_json::json!({"detections": s.detections.iter().map(slim_detection).collect::<Vec<_>>()})));
            if let Some(sol) = &s.solution {
                let _ = tx.send(msg("calibration", calibration_view(sol)));
            }
        }
    }
    let _ = &ids;
    if finalizing {
        let mut st = shared.lock().unwrap();
        let tx = st.tx.clone();
        let writer = st.writer.clone();
        let Some(s) = st.session.as_mut() else { return };
        s.finalizing = false;
        s.recording = false;
        for f in ["audio.pac", "events.jsonl", "detections.jsonl"] {
            writer.close(s.dir.join(f));
        }
        match (&s.solution, &s.coverage) {
            (Some(sol), Some(cov)) => {
                let mut notes = vec![
                    "Positions are acoustic port centres in the fixture CAD frame (mm); corrections have no net translation or rotation relative to the CAD nominal (gauge).".to_string(),
                    "Delays are per stream channel, zero mean across channels (us); a common delay is unobservable.".to_string(),
                    "Uncertainties are 1-sigma statistical (robust Gauss-Newton); see split_half for an empirical check.".to_string(),
                ];
                if let Some((p, d)) = split {
                    notes.push(format!("split-half consistency: positions {p:.3} mm RMS, delays {d:.2} us RMS (estimated error of the full solution)"));
                }
                notes.extend(sol.warnings.iter().cloned());
                let result = CalibrationResult {
                    format: "pacal-calibration-v1".into(),
                    session_id: s.meta.id.clone(),
                    created_utc: format_utc((now_us() / 1e6) as u64),
                    temperature_c: s.meta.temp_c,
                    sound_speed_m_s: sound_speed_mm_per_us(s.meta.temp_c) * 1000.0,
                    geometry_source: "mechanical/optimized-fixtures-v9 variants/long-05 as-built-microphone-coordinates.csv (da116f5 frame, real boards)".into(),
                    frame: "fixture CAD frame, mm; +Z up; azimuth from +X toward +Y".into(),
                    gauge: "sum of corrections = 0, net linearised rotation about nominal centroid = 0, mean delay = 0".into(),
                    n_calls_detected: s.detections.iter().filter(|d| d.ok).count(),
                    solution: sol.clone(),
                    coverage: cov.clone(),
                    notes,
                };
                let mut v = serde_json::to_value(&result).unwrap();
                if let Some((p, d)) = split {
                    v["split_half"] = serde_json::json!({"pos_rms_mm": p, "delay_rms_us": d});
                }
                let json = serde_json::to_vec_pretty(&v).unwrap();
                let csv = report::to_csv(&result).into_bytes();
                writer.replace(s.dir.join("result.json"), json.clone());
                writer.replace(s.dir.join("result.csv"), csv.clone());
                s.result_files = Some((json, csv));
                s.result = Some(result);
                eprintln!("session: {} finished, result written", s.meta.id);
                let _ = tx.send(msg("final", serde_json::json!({"session": s.meta.id, "ok": true, "split_half": split.map(|(p, d)| serde_json::json!({"pos_rms_mm": p, "delay_rms_us": d})), "calibration": calibration_view(sol), "coverage": cov})));
            }
            _ => {
                eprintln!("session: {} finished without a solution", s.meta.id);
                let _ = tx.send(msg("final", serde_json::json!({"session": s.meta.id, "ok": false, "error": "not enough good calls to calibrate"})));
            }
        }
    }
}
