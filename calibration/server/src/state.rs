//! Server state: the device stream, the calibration session (emits,
//! detections, solution, coverage), persistence and the processing loop.

use crate::stream::Stream;
use pacal_core::coverage::{self, Coverage};
use pacal_core::direction::{self, ArrayModel, DirectionEstimate};
use pacal_core::geometry::{sound_speed_mm_per_us, Geometry};
use pacal_core::report::{self, CalibrationResult};
use pacal_core::session;
use pacal_core::signals::CallSpec;
use pacal_core::solver::{self, CallObs, Solution, SolverConfig};
use pacal_core::tdoa::Arrivals;
use pacal_proto::{Packet, CHANNELS};
use rustfft::FftPlanner;
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use tokio::sync::{broadcast, watch};

pub fn now_us() -> f64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_micros() as f64).unwrap_or(0.0)
}

/// Give up on an emit if no audio covers it after this long, seconds.
pub const EMIT_TIMEOUT_S: f64 = 30.0;
pub use session::{MIN_SOLVE_CALLS, SOLVE_EVERY};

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
    /// Where temp_c came from: "device" (BMP388 reading + offset) or "manual".
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub temp_source: Option<String>,
    /// Raw BMP388 reading at the start and the self-heating offset in force.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub device_temp_raw_c: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub temp_offset_c: Option<f64>,
}

/// Server settings persisted in `data_dir/settings.json`.
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Settings {
    /// Added to the device's BMP388 temperature to get room air temperature
    /// (negative: the board reads warm). Set from a room thermometer reading.
    #[serde(default)]
    pub temp_offset_c: f64,
    /// True once the offset was set from a thermometer reading.
    #[serde(default)]
    pub temp_offset_calibrated: bool,
}

impl Settings {
    pub fn load(data_dir: &std::path::Path) -> Self {
        std::fs::read(data_dir.join("settings.json")).ok().and_then(|b| serde_json::from_slice(&b).ok()).unwrap_or_default()
    }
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
    /// The first (short) search window found no complete call: search the
    /// wide one (`session::needs_wide_window`).
    #[serde(skip)]
    pub wide: bool,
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
    /// Early result (short search window), replaced by the final pass; never stored.
    #[serde(skip)]
    pub provisional: bool,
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
    /// Capture epochs that were replaced by a newer one: (boot_id, epoch,
    /// end_frame). Their packets, resent after a reconnect, are ignored.
    pub retired: Vec<(u32, u32, u64)>,
    /// Uplink counters, device telemetry and the diagnostics log.
    pub diag: crate::diag::Diag,
}

/// Finished epochs remembered for de-duplication.
const RETIRED_KEEP: usize = 16;
/// Fastest `levels` push to the phones (20 Hz).
pub const LEVELS_MIN_INTERVAL_MS: u64 = 50;

pub struct State {
    pub data_dir: PathBuf,
    pub settings: Settings,
    pub geom: Geometry,
    pub device: Device,
    pub session: Option<Session>,
    pub tx: broadcast::Sender<String>,
    /// Emits from phones, for a simulator following them (device-token API).
    pub emit_log: Vec<(u64, Emit)>,
    pub emit_seq: u64,
    pub writer: crate::writer::Writer,
    /// Bumped whenever new audio or a new emit arrives: wakes the processing,
    /// probe and level loops (event-driven instead of polling).
    pub wake: watch::Sender<u64>,
    /// Messages for the device's WebSocket(s) (`cmd`).
    pub device_tx: broadcast::Sender<String>,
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
        let (wake, _) = watch::channel(0u64);
        let (device_tx, _) = broadcast::channel(16);
        (
            Self {
                settings: Settings::load(&data_dir),
                data_dir,
                geom: Geometry::nominal(),
                device: Device { label: String::new(), stream: None, retired: Vec::new(), diag: Default::default() },
                session: None,
                tx,
                emit_log: Vec::new(),
                emit_seq: 0,
                writer: crate::writer::Writer::spawn(),
                wake,
                device_tx,
            },
            rx,
        )
    }

    pub fn broadcast(&self, s: String) {
        let _ = self.tx.send(s);
    }

    /// Wake the loops waiting for audio or emits.
    pub fn wake(&self) {
        self.wake.send_modify(|g| *g = g.wrapping_add(1));
    }

    /// Ingest decoded packets from the device (either transport).
    ///
    /// Idempotent: a packet the stream already holds, the overlapping part of
    /// one, or a packet of an epoch that was already replaced by a newer one
    /// (a resend after a reconnect) changes nothing and is counted in
    /// `diag.dup_packets`; only new audio is recorded to the session.
    /// Returns (packets with new audio, the stream's end frame).
    pub fn ingest(&mut self, label: &str, packets: &[(Packet, &[u8])]) -> (usize, u64) {
        let rx = now_us();
        let mut accepted = 0;
        self.device.label = label.to_string();
        for (p, raw) in packets {
            let h = &p.header;
            let new_stream = match &self.device.stream {
                Some(s) if s.boot_id == h.boot_id && s.epoch == h.epoch && s.rate == h.sample_rate => {
                    // Same boot/epoch but the frame counter jumped back by more
                    // than 30 s: a restart reusing the ids, not a retried packet.
                    h.first_frame + 30 * (h.sample_rate as u64) < s.end_frame
                }
                // An older epoch of the current boot, or one already replaced.
                Some(s) if (s.boot_id == h.boot_id && h.epoch < s.epoch) || self.device.retired.iter().any(|r| (r.0, r.1) == (h.boot_id, h.epoch)) => {
                    self.device.diag.dup_packets += 1;
                    continue;
                }
                _ => true,
            };
            if new_stream {
                if let Some(s) = self.device.stream.take() {
                    eprintln!("stream: new boot/epoch {:08x}/{} (was {:08x}/{})", h.boot_id, h.epoch, s.boot_id, s.epoch);
                    self.device.retired.retain(|r| (r.0, r.1) != (s.boot_id, s.epoch));
                    self.device.retired.push((s.boot_id, s.epoch, s.end_frame));
                    if self.device.retired.len() > RETIRED_KEEP {
                        self.device.retired.remove(0);
                    }
                }
                self.device.retired.retain(|r| (r.0, r.1) != (h.boot_id, h.epoch));
                self.device.diag.epoch_started(rx, h.boot_id, h.epoch);
                self.device.stream = Some(Stream::new(h.boot_id, h.epoch, h.sample_rate, h.first_frame));
            }
            let s = self.device.stream.as_mut().unwrap();
            if s.push(p, raw.len(), rx) {
                accepted += 1;
                if let Some((age, synced)) = s.last_age_ms {
                    self.device.diag.packet_age(rx, age, synced);
                }
                if let Some(sess) = self.session.as_ref() {
                    if sess.recording && sess.meta.stopped_us.map_or(true, |t| rx < t + 3e6) {
                        self.writer.append(sess.dir.join("audio.pac"), raw.to_vec());
                    }
                }
            } else {
                self.device.diag.dup_packets += 1;
            }
        }
        if accepted > 0 {
            self.wake();
        }
        (accepted, self.device.stream.as_ref().map(|s| s.end_frame).unwrap_or(0))
    }

    /// Frames of (boot_id, epoch) the server holds or will never need: the
    /// current stream's end frame, or a replaced epoch's last end frame.
    pub fn ack_for(&self, boot_id: u32, epoch: u32) -> Option<u64> {
        match &self.device.stream {
            Some(s) if (s.boot_id, s.epoch) == (boot_id, epoch) => Some(s.end_frame),
            _ => self.device.retired.iter().rev().find(|r| (r.0, r.1) == (boot_id, epoch)).map(|r| r.2),
        }
    }

    /// The fast level message (`levels`) for the audio added since the last
    /// one; None if there is none.
    pub fn take_levels(&mut self) -> Option<String> {
        let now = now_us();
        let s = self.device.stream.as_mut()?;
        let (lv, pk) = s.take_meter()?;
        let r1 = |v: [f64; CHANNELS]| v.map(|x| (x * 10.0).round() / 10.0);
        let age = s.audio_age_ms(now).or(s.last_age_ms.map(|a| a.0)).map(|a| a.round());
        let m = msg("levels", serde_json::json!({"levels_dbfs": r1(lv), "peak_dbfs": r1(pk), "online": true, "age_ms": age}));
        self.device.diag.levels_pushed(now);
        Some(m)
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
        let air = self.device.diag.air_temp_c(now).map(|(c, _)| c);
        let meta = SessionMeta {
            id: id.clone(),
            created_us: now,
            label: label.chars().take(80).collect(),
            temp_c,
            call,
            surface_mm,
            source: source.into(),
            stopped_us: None,
            temp_source: None,
            device_temp_raw_c: air,
            temp_offset_c: air.map(|_| self.settings.temp_offset_c),
        };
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
        let e = Emit { id, server_us, call, received_us: now, status: EmitStatus::Pending, wide: false };
        self.writer.append(s.dir.join("events.jsonl"), format!("{}\n", serde_json::to_string(&e).unwrap()).into_bytes());
        self.emit_seq += 1;
        self.emit_log.push((self.emit_seq, e.clone()));
        if self.emit_log.len() > 500 {
            self.emit_log.drain(..100);
        }
        self.session.as_mut().unwrap().emits.push(e);
        // Its audio may be here already.
        self.wake();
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
        session::array_model(&self.geom, sound_speed_mm_per_us(temp), self.session.as_ref().and_then(|s| s.solution.as_ref()))
    }

    pub fn device_status(&self) -> String {
        let now = now_us();
        let mut v = match &self.device.stream {
            Some(s) => serde_json::to_value(s.status(&self.device.label, now)).unwrap_or_default(),
            None => serde_json::json!({"online": false, "label": self.device.label}),
        };
        v["diag"] = self.device.diag.view(now);
        v["air"] = self.air_view(now);
        msg("device", v)
    }

    /// Room air temperature from the device's BMP388 plus the stored offset.
    pub fn air_view(&self, now_us: f64) -> serde_json::Value {
        let off = self.settings.temp_offset_c;
        match self.device.diag.air_temp_c(now_us) {
            Some((raw, age_ms)) => serde_json::json!({
                "raw_c": (raw * 100.0).round() / 100.0,
                "offset_c": off,
                "calibrated": self.settings.temp_offset_calibrated,
                "temp_c": ((raw + off) * 10.0).round() / 10.0,
                "age_ms": age_ms.round(),
            }),
            None => serde_json::json!({"offset_c": off, "calibrated": self.settings.temp_offset_calibrated, "temp_c": null}),
        }
    }

    /// Set the BMP388 self-heating offset from a room thermometer reading.
    pub fn set_room_temp(&mut self, room_c: f64) -> Result<Settings, String> {
        if !(-20.0..=50.0).contains(&room_c) {
            return Err("room temperature must be -20..50 C".into());
        }
        let Some((raw, _)) = self.device.diag.air_temp_c(now_us()) else {
            return Err("no fresh device temperature (firmware >= 0.3.1 with the BMP388)".into());
        };
        let off = ((room_c - raw) * 100.0).round() / 100.0;
        if !(-20.0..=5.0).contains(&off) {
            return Err(format!("offset {off:+.2} C looks wrong (device reads {raw:.2} C)"));
        }
        self.settings.temp_offset_c = off;
        self.settings.temp_offset_calibrated = true;
        self.writer.replace(self.data_dir.join("settings.json"), serde_json::to_vec_pretty(&self.settings).unwrap_or_default());
        eprintln!("settings: BMP388 offset {off:+.2} C (device {raw:.2} C, room {room_c:.2} C)");
        let s = self.device_status();
        self.broadcast(s);
        Ok(self.settings.clone())
    }

    /// Record where the running session's temperature came from.
    pub fn set_session_temp_source(&mut self, source: &str) {
        if let Some(sess) = &mut self.session {
            sess.meta.temp_source = Some(source.chars().take(16).collect());
            self.writer.replace(sess.dir.join("meta.json"), serde_json::to_vec_pretty(&sess.meta).unwrap_or_default());
        }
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
//
// Every call is analysed twice:
// * early, as soon as the stream covers its short search window
//   (`session::search_window_us(.., false)`, ~0.3 s sooner than before): the
//   result is pushed to the phones at once as a provisional `detection`;
// * final, once the stream covers the wide window (-0.15 .. +0.45 s + call,
//   the window every call used before): this is the detection that is
//   stored (detections.jsonl), solved with and shown from then on. It is
//   computed exactly as before, so stored results do not change.
// The early pass gives the same decision, arrivals and direction on every
// call of the recorded sessions; only its SNR differs (the short window's
// median includes the room's reverberation). The final replaces it with a
// small `detection_final` message, or with a full `detection` if anything
// else differs (counted in the diagnostics). If the short window holds no
// complete call (`session::needs_wide_window`) there is no early result.

struct Job {
    emit: Emit,
    /// The final (wide window) analysis; else the early one.
    final_pass: bool,
    chans: Vec<Vec<f64>>,
    first_frame: u64,
    rate: f64,
    stream: (u32, u32),
    gap: bool,
    model: ArrayModel,
    surface_mm: Option<f64>,
}

/// Frames [f0, f1) of the stream for a wall-clock window, once covered.
fn cut(s: &Stream, (t0, t1): (f64, f64)) -> Option<(Vec<Vec<f64>>, bool, u64)> {
    let (f0, f1) = (s.us_to_frame(t0)?, s.us_to_frame(t1)?);
    let (f0, f1) = (f0.max(0.0) as u64, f1.max(0.0) as u64);
    if f1 > s.end_frame {
        return None;
    }
    let f0 = f0.max(s.base_frame);
    let (chans, gap) = s.window(f0, f1)?;
    Some((chans, gap, f0))
}

/// Collect the emits whose next window the stream covers; time out the rest.
fn take_jobs(st: &mut State) -> Vec<Job> {
    let now = now_us();
    let Some(sess) = st.session.as_ref() else { return Vec::new() };
    if !sess.emits.iter().any(|e| e.status == EmitStatus::Pending) {
        return Vec::new();
    }
    let model = st.model();
    let writer = st.writer.clone();
    let Some(sess) = st.session.as_mut() else { return Vec::new() };
    let surface = sess.meta.surface_mm;
    let mut jobs = Vec::new();
    let mut timed_out = Vec::new();
    let mut finalize = Vec::new();
    for e in sess.emits.iter_mut().filter(|e| e.status == EmitStatus::Pending) {
        let mut ready = false;
        if let Some(s) = &st.device.stream {
            // The final pass as soon as the wide window is covered (an emit
            // reported late skips the early pass); else the early pass.
            let job = match cut(s, session::search_window_us(e.server_us, &e.call, true)) {
                Some(c) => Some((c, true)),
                None if !e.wide => cut(s, session::search_window_us(e.server_us, &e.call, false)).map(|c| (c, false)),
                None => None,
            };
            if let Some(((chans, gap, first_frame), final_pass)) = job {
                jobs.push(Job { emit: e.clone(), final_pass, chans, first_frame, rate: s.rate as f64, stream: (s.boot_id, s.epoch), gap, model: model.clone(), surface_mm: surface });
                e.status = EmitStatus::Working;
                ready = true;
            }
        }
        if !ready && now - e.received_us > EMIT_TIMEOUT_S * 1e6 {
            if e.wide {
                // Early result shown, but the wide window never arrived: it stays.
                e.status = EmitStatus::Done;
                finalize.push(e.id);
            } else {
                e.status = EmitStatus::NoAudio;
                timed_out.push(e.id);
            }
        }
    }
    for id in finalize {
        if !finalize_provisional(sess, &writer, Some(id)) {
            // No early result either (its short window held no complete call).
            if let Some(e) = sess.emits.iter_mut().find(|e| e.id == id) {
                e.status = EmitStatus::NoAudio;
            }
            timed_out.push(id);
        }
    }
    for id in timed_out {
        let _ = st.tx.send(msg("no_audio", serde_json::json!({"emit_id": id, "reason": "no device audio covers this call (is the device streaming?)"})));
    }
    jobs
}

/// Store provisional detections as they are (all, or that emit's): their
/// final pass cannot run (the stream stopped). Returns whether any was found.
fn finalize_provisional(sess: &mut Session, writer: &crate::writer::Writer, emit_id: Option<u64>) -> bool {
    let mut any = false;
    for d in sess.detections.iter_mut().filter(|d| d.provisional && emit_id.map_or(true, |id| d.emit_id == id)) {
        d.provisional = false;
        any = true;
        writer.append(sess.dir.join("detections.jsonl"), format!("{}\n", serde_json::to_string(&*d).unwrap()).into_bytes());
    }
    any
}

struct JobOut {
    emit: Emit,
    final_pass: bool,
    /// None: the early pass found no complete call (wait for the final).
    detection: Option<Detection>,
    compute_ms: f64,
}

/// Process one call in the job's window.
fn run_job(planner: &mut FftPlanner<f64>, j: Job) -> JobOut {
    let t = std::time::Instant::now();
    let out = session::process_call(planner, &j.chans, j.first_frame as f64, j.rate, &j.emit.call, &j.model, j.surface_mm, j.gap);
    let frames = j.chans.first().map_or(0, Vec::len);
    let skip = !j.final_pass && session::needs_wide_window(out.as_ref(), j.first_frame as f64, frames, j.rate, &j.emit.call, session::CALL_TAIL_S);
    let detection = (!skip).then(|| {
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
            calibrated: j.model.calibrated,
            guard_weight: 1.0,
            provisional: !j.final_pass,
        };
        match out {
            None => d.reject = Some("window too short".into()),
            Some(o) => {
                d.ok = o.ok;
                d.reject = o.reject;
                d.start_frame = o.start_frame;
                d.snr_db = o.snr_db;
                d.level_dbfs = o.level_dbfs;
                d.clipped = o.clipped;
                d.arrivals = o.arrivals;
                d.direction = o.direction;
                d.calibrated = o.calibrated;
                d.guard_weight = o.guard_weight;
            }
        }
        d
    });
    JobOut { emit: j.emit, final_pass: j.final_pass, detection, compute_ms: t.elapsed().as_secs_f64() * 1e3 }
}

/// The parts of a detection the phone shows and the solver uses, apart from
/// the SNR: equal for an early and a final pass that agree.
fn same_result(a: &Detection, b: &Detection) -> bool {
    a.ok == b.ok && a.reject == b.reject && serde_json::to_value(&a.arrivals).ok() == serde_json::to_value(&b.arrivals).ok() && serde_json::to_value(&a.direction).ok() == serde_json::to_value(&b.direction).ok()
}

/// A detection message for the phones (provisional ones say so).
fn detection_msg(d: &Detection) -> String {
    let mut v = serde_json::to_value(d).unwrap_or_default();
    if d.provisional {
        v["provisional"] = true.into();
    }
    msg("detection", v)
}

/// Apply one job's result: push it, store it, update the emit.
fn apply(st: &mut State, r: JobOut) {
    let emit = r.emit;
    let Some(mut d) = r.detection else {
        // No complete call in the short window: only the final pass.
        if let Some(e) = st.session.as_mut().and_then(|s| s.emits.iter_mut().find(|e| e.id == emit.id)) {
            e.status = EmitStatus::Pending;
            e.wide = true;
        }
        return;
    };
    let mapped = st.device.stream.as_ref().filter(|s| (s.boot_id, s.epoch) == d.stream).and_then(|s| s.frame_to_us(d.start_frame));
    d.arrival_us = mapped;
    d.latency_ms = mapped.map(|a| (a - d.emit_us) / 1000.0);
    let tx = st.tx.clone();
    let writer = st.writer.clone();
    let Some(sess) = st.session.as_mut() else { return };
    let early = sess.detections.iter().position(|o| o.emit_id == d.emit_id && o.provisional);
    // Two emits matching the same sound (e.g. a retried event): keep one.
    if d.ok && sess.detections.iter().enumerate().any(|(i, o)| Some(i) != early && o.ok && o.stream == d.stream && (o.start_frame - d.start_frame).abs() < 2400.0) {
        d.ok = false;
        d.reject = Some("duplicate of an earlier call".into());
    }
    let first_push = early.is_none();
    if let Some(e) = sess.emits.iter_mut().find(|e| e.id == d.emit_id) {
        e.status = if r.final_pass { EmitStatus::Done } else { EmitStatus::Pending };
        e.wide = true;
    }
    let mut changed = false;
    match early {
        Some(i) => {
            d.id = sess.detections[i].id;
            changed = !same_result(&sess.detections[i], &d);
            let _ = tx.send(if changed {
                detection_msg(&d)
            } else {
                msg("detection_final", serde_json::json!({"id": d.id, "emit_id": d.emit_id, "snr_db": d.snr_db, "level_dbfs": d.level_dbfs}))
            });
            sess.detections[i] = d.clone();
        }
        None => {
            d.id = sess.detections.len();
            let _ = tx.send(detection_msg(&d));
            sess.detections.push(d.clone());
        }
    }
    if r.final_pass {
        writer.append(sess.dir.join("detections.jsonl"), format!("{}\n", serde_json::to_string(&d).unwrap()).into_bytes());
    }
    // Detection latency: the call's end at the array (its mapped arrival +
    // duration; else the reported emission + duration + 3 ms of flight) to
    // the first push of its result.
    let now = now_us();
    if first_push {
        let dur_us = emit.call.duration() * 1e6;
        let call_end = mapped.map(|a| a + dur_us).unwrap_or(d.emit_us + dur_us + 3000.0);
        st.device.diag.call_latency(now, (now - call_end) / 1000.0, r.compute_ms, r.final_pass);
    } else if changed {
        st.device.diag.early_changed += 1;
        eprintln!("processing: call {} (emit {}): the final pass changed the early result", d.id, d.emit_id);
    }
}

/// Background loop: detections, solves, device status. Event-driven: it runs
/// whenever audio or an emit arrives (`State::wake`), so a call is processed
/// as soon as the stream covers its window; a 200 ms tick remains for
/// timeouts and the 1 s device status.
pub async fn processing_loop(shared: Shared) {
    let mut wake = shared.lock().unwrap().wake.subscribe();
    let mut tick = tokio::time::interval(std::time::Duration::from_millis(200));
    tick.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
    let mut last_status = std::time::Instant::now();
    let mut planner_slot: Option<FftPlanner<f64>> = Some(FftPlanner::new());
    loop {
        tokio::select! {
            _ = tick.tick() => {}
            r = wake.changed() => {
                if r.is_err() {
                    tick.tick().await;
                }
            }
        }
        let jobs = {
            let mut st = shared.lock().unwrap();
            if last_status.elapsed() >= std::time::Duration::from_secs(1) {
                last_status = std::time::Instant::now();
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
            // Early passes first (they are the ones a phone is waiting for).
            let mut jobs = jobs;
            jobs.sort_by_key(|j| j.final_pass);
            // One job per blocking task, so each result is pushed as soon as it is ready.
            for j in jobs {
                // The FFT planner (and its cached plans) moves to the blocking thread and back.
                let mut planner = planner_slot.take().unwrap_or_else(FftPlanner::new);
                let Ok((r, p)) = tokio::task::spawn_blocking(move || {
                    let r = run_job(&mut planner, j);
                    (r, planner)
                })
                .await
                else {
                    continue;
                };
                planner_slot = Some(p);
                let mut st = shared.lock().unwrap();
                apply(&mut st, r);
                update_coverage(&mut st);
            }
            if t_jobs.elapsed().as_millis() > 1000 {
                eprintln!("processing: {n_jobs} calls took {} ms", t_jobs.elapsed().as_millis());
            }
        }
        maybe_solve(&shared).await;
    }
}

/// Fast level meters: a `levels` message to the phones whenever new audio
/// arrives, at most every `LEVELS_MIN_INTERVAL_MS` (20 Hz); audio arriving
/// in between is folded into the next message (peaks are kept).
pub async fn levels_loop(shared: Shared) {
    let mut wake = shared.lock().unwrap().wake.subscribe();
    let min = std::time::Duration::from_millis(LEVELS_MIN_INTERVAL_MS);
    let mut last = tokio::time::Instant::now() - min;
    loop {
        if wake.changed().await.is_err() {
            return;
        }
        let since = last.elapsed();
        if since < min {
            tokio::time::sleep(min - since).await;
        }
        let m = shared.lock().unwrap().take_levels();
        if let Some(m) = m {
            last = tokio::time::Instant::now();
            shared.lock().unwrap().broadcast(m);
        }
    }
}

fn update_coverage(st: &mut State) {
    let geom = st.geom.clone();
    let tx = st.tx.clone();
    let Some(sess) = st.session.as_mut() else { return };
    let calls: Vec<(&Arrivals, &DirectionEstimate)> = sess.detections.iter().filter(|d| d.ok).filter_map(|d| Some((d.arrivals.as_ref()?, d.direction.as_ref()?))).collect();
    let all: Vec<&Arrivals> = sess.detections.iter().filter_map(|d| d.arrivals.as_ref()).collect();
    let mut cov = session::assess_coverage(&geom, sound_speed_mm_per_us(sess.meta.temp_c), &calls, &all, sess.solution.as_ref());
    session::add_call_check(&mut cov, &sess.meta.call);
    let _ = tx.send(msg("coverage", &cov));
    sess.coverage = Some(cov);
}

fn observations(sess: &Session) -> (Vec<CallObs>, Vec<usize>) {
    let ok: Vec<&Detection> = sess.detections.iter().filter(|d| d.ok && !d.provisional && d.arrivals.is_some() && d.direction.is_some()).collect();
    let calls: Vec<(&Arrivals, &DirectionEstimate, f64)> = ok.iter().map(|d| (d.arrivals.as_ref().unwrap(), d.direction.as_ref().unwrap(), d.guard_weight)).collect();
    (session::observations(&calls), ok.iter().map(|d| d.id).collect())
}

async fn maybe_solve(shared: &Shared) {
    let (obs, ids, geom, cfg, finalizing, meta, pending) = {
        let mut st = shared.lock().unwrap();
        let writer = st.writer.clone();
        let geom = st.geom.clone();
        let Some(sess) = st.session.as_mut() else { return };
        if sess.solving {
            return;
        }
        // Solves use final detections only (as stored), so they match an offline replay.
        let n_ok = sess.detections.iter().filter(|d| d.ok && !d.provisional).count();
        let pending = sess.emits.iter().any(|e| matches!(e.status, EmitStatus::Pending | EmitStatus::Working));
        let finalizing = sess.finalizing && (!pending || now_us() - sess.meta.stopped_us.unwrap_or(0.0) > 8e6);
        let due = n_ok >= MIN_SOLVE_CALLS && n_ok >= sess.last_solve_n + SOLVE_EVERY;
        if !(due || finalizing) {
            return;
        }
        if finalizing {
            // Calls whose wide window never arrived keep their early result.
            finalize_provisional(sess, &writer, None);
        }
        let (obs, ids) = observations(sess);
        let cfg: SolverConfig = session::solver_config(sound_speed_mm_per_us(sess.meta.temp_c));
        (obs, ids, geom, cfg, finalizing, sess.meta.clone(), pending)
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
        // Split-half consistency on the final solve.
        let (sol, split) = session::solve(&geom, &obs, &cfg, finalizing);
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
                let result: CalibrationResult =
                    session::calibration_result(&s.meta.id, format_utc((now_us() / 1e6) as u64), s.meta.temp_c, s.detections.iter().filter(|d| d.ok).count(), sol, cov, split);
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
