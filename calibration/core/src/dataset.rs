//! Dataset building: real recordings of bird-like calls with ground-truth
//! directions, for developing and ablating localization methods offline (the
//! evaluation itself lives outside this repository's Rust code). File schema:
//! `calibration/DATASET.md`.
//!
//! **One sample** (the phone's "Dataset" screen; `server/src/dataset.rs`
//! drives it): the phone, held still or resting on something, plays the
//! reference chirp (the 2-10 kHz 50 ms calibration chirp), a gap, 1-3
//! randomized calls separated by gaps, a gap and the reference chirp again
//! ([`plan`]). Emission times are reported in server time, like calibration
//! emits and probes. The two reference chirps go through the calibration's
//! per-call pipeline (`session::process_call` with the current array model)
//! and give the **label** ([`record`]): the mean of their directions, their
//! mean near-field source position, their agreement, and a flag ("moved"
//! when they disagree by more than a threshold, "ref_rejected" when either
//! is rejected; flagged samples are kept).
//!
//! **Calls** ([`Generator`]): a thrush-like whistle (`CallSpec::Whistle`:
//! exponential glide of `span_hz`, gentle swell, faint second harmonic) whose
//! mean pitch, the arithmetic centre (f0 + f1) / 2, is uniform in a window;
//! a warbler (`CallSpec::Warbler`: phase-continuous sinusoidal FM, +-`dev_hz`)
//! whose carrier (mean pitch) is uniform in a window, whose number of FM
//! cycles over the call is log-uniform (or uniform) in a range, and whose FM
//! start phase is uniform. All draws come from `Mulberry32(seed)`; the seed
//! and every call's full `CallSpec` are stored with the sample.
//!
//! **Storage** `data_dir/datasets/<name>/`: `dataset.json`, `index.jsonl`
//! (one line per sample) and `samples/<sample_id>/{audio.pcm, input.json,
//! labels.json}`. `input.json` is the only file a model may read besides the
//! audio: it lists the bird calls' coarse windows (true extent plus 100-300 ms
//! of random padding on each side), never the reference chirps.

use crate::direction::{ArrayModel, DirectionEstimate};
use crate::geometry::{angle_between_deg, az_el_of, unit_from_az_el, Geometry};
use crate::session::{self, CallOutcome};
use crate::signals::{CallSpec, Mulberry32};
use pacal_proto::CHANNELS;
use rustfft::FftPlanner;
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;
use std::io::Write;
use std::path::{Path, PathBuf};

pub const SCHEMA: u32 = 1;
/// Audio kept before the first chirp's emission and after the last one's end, s.
pub const PRE_S: f64 = 0.3;
pub const POST_S: f64 = 0.6;
/// Random padding of the coarse call windows, ms (each side, uniform).
pub const PAD_MS: (f64, f64) = (100.0, 300.0);
/// The room needs ~0.6 s to settle after an item (a chirp's wide search
/// window ends 0.5 s after its emission; at RT60 0.6 s a 250 ms whistle's
/// reverberation is ~45 dB down by then). The gap between items is at least
/// that plus the largest window padding, so a call's coarse window never
/// reaches a reference chirp or its first 0.6 s of reverberation.
pub const SETTLE_S: f64 = 0.6;
pub const MIN_GAP_S: f64 = SETTLE_S + PAD_MS.1 * 1e-3;
pub const MAX_GAP_S: f64 = 2.5;
pub const DEFAULT_GAP_S: f64 = 1.0;
pub const MAX_CALLS: u32 = 3;
pub const DEFAULT_MOVED_DEG: f64 = 1.0;

pub const SPEC_FILE: &str = "dataset.json";
pub const INDEX_FILE: &str = "index.jsonl";
pub const SAMPLES_DIR: &str = "samples";
/// Deleted samples are moved here (with a `deleted.json` note), not erased;
/// they are not in index.jsonl, the summaries or the archive.
pub const DELETED_DIR: &str = "deleted";
pub const AUDIO_FILE: &str = "audio.pcm";
pub const INPUT_FILE: &str = "input.json";
pub const LABELS_FILE: &str = "labels.json";

/// The reference chirp at both ends of a sample (the calibration call).
pub fn reference_chirp() -> CallSpec {
    CallSpec::default()
}

/// Dataset names: lower-case letters, digits, '-' and '_', 1-40 characters,
/// starting with a letter or digit.
pub fn valid_name(name: &str) -> bool {
    let b = name.as_bytes();
    !b.is_empty() && b.len() <= 40 && b[0].is_ascii_alphanumeric() && b.iter().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || *c == b'-' || *c == b'_')
}

// ------------------------------------------------------------- generators

/// How the warbler's FM cycle count is drawn.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Spread {
    /// Uniform in log(cycles): as many calls at 3-6 cycles as at 25-50.
    LogUniform,
    Uniform,
}

fn arithmetic_centre() -> String {
    "arithmetic_centre".into()
}
fn carrier() -> String {
    "carrier".into()
}
fn uniform() -> String {
    "uniform".into()
}
fn uniform_2pi() -> String {
    "uniform_0_2pi".into()
}

/// Thrush-like whistle: an upward exponential glide spanning `span_hz`,
/// `dur_s` long, gentle swell, second harmonic at relative amplitude
/// `harmonic`; mean pitch = arithmetic centre (f0 + f1) / 2, uniform in
/// `mean_pitch_hz`. The descriptive strings are fixed (what the numbers mean).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ThrushGen {
    pub dur_s: f64,
    pub span_hz: f64,
    pub mean_pitch_hz: [f64; 2],
    #[serde(default = "arithmetic_centre")]
    pub mean_pitch: String,
    #[serde(default = "uniform")]
    pub mean_pitch_dist: String,
    pub harmonic: f64,
}

/// Warbler: sinusoidal FM of +-`dev_hz` around a carrier (the mean pitch)
/// uniform in `mean_pitch_hz`, `cycles` FM cycles over `dur_s` drawn per
/// `cycles_dist`, FM start phase uniform in 0..2 pi.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct WarblerGen {
    pub dur_s: f64,
    pub dev_hz: f64,
    pub mean_pitch_hz: [f64; 2],
    #[serde(default = "carrier")]
    pub mean_pitch: String,
    #[serde(default = "uniform")]
    pub mean_pitch_dist: String,
    pub cycles: [f64; 2],
    pub cycles_dist: Spread,
    #[serde(default = "uniform_2pi")]
    pub fm_phase_dist: String,
}

/// A dataset's call generator; serialized as `{"kind": ..., "generator": {...}}`
/// (the two keys of dataset.json).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "generator", rename_all = "snake_case")]
pub enum Generator {
    Thrush(ThrushGen),
    Warbler(WarblerGen),
}

impl Generator {
    /// The defaults: "thrush" (250 ms, 1.5 kHz glide, mean pitch 2.0-3.5 kHz,
    /// i.e. 1500 Hz around 2.75 kHz) and "warbler" (75 ms, +-750 Hz, mean
    /// pitch 5.25-6.75 kHz around 6 kHz, 3-50 FM cycles log-uniform).
    pub fn default_for(kind: &str) -> Option<Self> {
        Some(match kind {
            "thrush" => Generator::Thrush(ThrushGen { dur_s: 0.25, span_hz: 1500.0, mean_pitch_hz: [2000.0, 3500.0], mean_pitch: arithmetic_centre(), mean_pitch_dist: uniform(), harmonic: 0.1 }),
            "warbler" => Generator::Warbler(WarblerGen {
                dur_s: 0.075,
                dev_hz: 750.0,
                mean_pitch_hz: [5250.0, 6750.0],
                mean_pitch: carrier(),
                mean_pitch_dist: uniform(),
                cycles: [3.0, 50.0],
                cycles_dist: Spread::LogUniform,
                fm_phase_dist: uniform_2pi(),
            }),
            _ => return None,
        })
    }

    pub fn kind(&self) -> &'static str {
        match self {
            Generator::Thrush(_) => "thrush",
            Generator::Warbler(_) => "warbler",
        }
    }

    /// The call at given uniform draws (mean pitch, cycles, phase; 0..1).
    fn at(&self, u_pitch: f64, u_cycles: f64, u_phase: f64) -> CallSpec {
        match self {
            Generator::Thrush(g) => {
                let c = g.mean_pitch_hz[0] + (g.mean_pitch_hz[1] - g.mean_pitch_hz[0]) * u_pitch;
                CallSpec::Whistle { f0: c - 0.5 * g.span_hz, f1: c + 0.5 * g.span_hz, dur: g.dur_s, harmonic: g.harmonic }
            }
            Generator::Warbler(g) => {
                let c = g.mean_pitch_hz[0] + (g.mean_pitch_hz[1] - g.mean_pitch_hz[0]) * u_pitch;
                let n = match g.cycles_dist {
                    Spread::Uniform => g.cycles[0] + (g.cycles[1] - g.cycles[0]) * u_cycles,
                    Spread::LogUniform => (g.cycles[0].ln() + (g.cycles[1].ln() - g.cycles[0].ln()) * u_cycles).exp(),
                };
                CallSpec::Warbler { fc: c, dev: g.dev_hz, cycles: n, dur: g.dur_s, phase: 2.0 * PI * u_phase }
            }
        }
    }

    /// One call: three uniform draws from `rng` (mean pitch, cycles, phase;
    /// the thrush uses only the first but consumes all three).
    pub fn draw(&self, rng: &mut Mulberry32) -> CallSpec {
        let (a, b, c) = (rng.next_f64(), rng.next_f64(), rng.next_f64());
        self.at(a, b, c)
    }

    /// Ranges ordered and inside the calls' limits: every corner of the
    /// ranges must give a valid call (`CallSpec::validate`).
    pub fn validate(&self) -> Result<(), String> {
        let ordered = |r: [f64; 2], what: &str| -> Result<(), String> {
            if r[0].is_finite() && r[1].is_finite() && r[0] <= r[1] {
                Ok(())
            } else {
                Err(format!("{what}: need min <= max ({} .. {})", r[0], r[1]))
            }
        };
        match self {
            Generator::Thrush(g) => {
                ordered(g.mean_pitch_hz, "mean pitch")?;
                if !(g.span_hz > 0.0) {
                    return Err("span must be > 0".into());
                }
            }
            Generator::Warbler(g) => {
                ordered(g.mean_pitch_hz, "mean pitch")?;
                ordered(g.cycles, "FM cycles")?;
                if !(g.cycles[0] > 0.0 && g.dev_hz > 0.0) {
                    return Err("FM cycles and deviation must be > 0".into());
                }
            }
        }
        for u in [0.0, 1.0] {
            for v in [0.0, 1.0] {
                self.at(u, v, 0.0).validate().map_err(|e| format!("{} generator out of range: {e}", self.kind()))?;
            }
        }
        Ok(())
    }
}

/// Mean pitch of a dataset call, Hz: the whistle's arithmetic centre, the
/// warbler's carrier.
pub fn mean_pitch_hz(c: &CallSpec) -> Option<f64> {
    match *c {
        CallSpec::Whistle { f0, f1, .. } => Some(0.5 * (f0 + f1)),
        CallSpec::Warbler { fc, .. } => Some(fc),
        _ => None,
    }
}

/// Capture settings of one sample (chosen on the screen).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Protocol {
    /// Randomized calls between the two chirps (1..3).
    pub calls_per_sample: u32,
    /// Silence between items, s (`MIN_GAP_S`..`MAX_GAP_S`).
    pub gap_s: f64,
    /// Chirp disagreement above which a sample is flagged "moved", deg.
    pub moved_threshold_deg: f64,
}

impl Default for Protocol {
    fn default() -> Self {
        Self { calls_per_sample: 1, gap_s: DEFAULT_GAP_S, moved_threshold_deg: DEFAULT_MOVED_DEG }
    }
}

impl Protocol {
    pub fn validate(&self) -> Result<(), String> {
        if !(1..=MAX_CALLS).contains(&self.calls_per_sample) {
            return Err(format!("calls per sample: 1..{MAX_CALLS}"));
        }
        if !(MIN_GAP_S - 1e-9..=MAX_GAP_S).contains(&self.gap_s) {
            return Err(format!("gap {} s: need {MIN_GAP_S:.1}..{MAX_GAP_S:.1} s (the room settles, and the call windows' padding must not reach a reference chirp)", self.gap_s));
        }
        if !(0.1..=20.0).contains(&self.moved_threshold_deg) {
            return Err("moved threshold: 0.1..20 deg".into());
        }
        Ok(())
    }
}

/// `dataset.json`.
#[derive(Clone, Debug, PartialEq)]
pub struct DatasetSpec {
    pub name: String,
    pub generator: Generator,
    pub created_utc: String,
}

#[derive(Serialize, Deserialize)]
struct DatasetFile {
    schema: u32,
    name: String,
    kind: String,
    generator: serde_json::Value,
    created_utc: String,
}

impl DatasetSpec {
    pub fn to_json(&self) -> Vec<u8> {
        let g = serde_json::to_value(&self.generator).unwrap_or_default();
        let f = DatasetFile { schema: SCHEMA, name: self.name.clone(), kind: self.generator.kind().into(), generator: g["generator"].clone(), created_utc: self.created_utc.clone() };
        serde_json::to_vec_pretty(&f).unwrap_or_default()
    }

    pub fn from_json(b: &[u8]) -> Result<Self, String> {
        let f: DatasetFile = serde_json::from_slice(b).map_err(|e| e.to_string())?;
        if f.schema != SCHEMA {
            return Err(format!("schema {} (want {SCHEMA})", f.schema));
        }
        let generator: Generator = serde_json::from_value(serde_json::json!({"kind": f.kind, "generator": f.generator})).map_err(|e| e.to_string())?;
        Ok(Self { name: f.name, generator, created_utc: f.created_utc })
    }
}

// ------------------------------------------------------------- plan

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Role {
    Chirp,
    Call,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PlanItem {
    pub role: Role,
    /// Index among the items of this role (chirp 0/1, call 0..).
    pub index: usize,
    pub call: CallSpec,
    /// Start relative to the first chirp's start, s.
    pub offset_s: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Plan {
    pub seed: u32,
    pub items: Vec<PlanItem>,
    /// Start of the first item to the end of the last, s.
    pub total_s: f64,
}

/// The sample's items: chirp, gap, call (gap, call)..., gap, chirp; the calls
/// drawn from `Mulberry32(seed)` in order.
pub fn plan(gen: &Generator, proto: &Protocol, seed: u32) -> Plan {
    let chirp = reference_chirp();
    let mut rng = Mulberry32(seed);
    let mut items = vec![PlanItem { role: Role::Chirp, index: 0, call: chirp.clone(), offset_s: 0.0 }];
    let mut t = chirp.duration() + proto.gap_s;
    for k in 0..proto.calls_per_sample.clamp(1, MAX_CALLS) as usize {
        let call = gen.draw(&mut rng);
        let d = call.duration();
        items.push(PlanItem { role: Role::Call, index: k, call, offset_s: t });
        t += d + proto.gap_s;
    }
    items.push(PlanItem { role: Role::Chirp, index: 1, call: chirp.clone(), offset_s: t });
    Plan { seed, items, total_s: t + chirp.duration() }
}

/// Window paddings (before, after) in ms, one pair per call, from the seed.
pub fn window_pads_ms(seed: u32, n_calls: usize) -> Vec<[f64; 2]> {
    let mut rng = Mulberry32(seed ^ 0x5BD1_E995);
    let (lo, hi) = PAD_MS;
    (0..n_calls).map(|_| [lo + (hi - lo) * rng.next_f64(), lo + (hi - lo) * rng.next_f64()]).collect()
}

// ------------------------------------------------------------- input.json / labels.json

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct InputGeometry {
    /// Array model positions by channel, mm (fixture CAD frame).
    pub mics_mm: Vec<[f64; 3]>,
    pub delays_us: Vec<f64>,
    pub model_sigma_us: f64,
    /// Calibration session id, or "nominal".
    pub source: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct InputCall {
    pub index: usize,
    /// [start_frame, end_frame) in audio.pcm.
    pub window: [u64; 2],
}

/// `input.json`: the only file a model may read besides audio.pcm.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Input {
    pub schema: u32,
    pub sample_id: String,
    pub dataset: String,
    /// Sample rate, Hz (an integer: 24000).
    pub fs: u32,
    pub channels: usize,
    pub frames: u64,
    /// Device wall clock of frame 0 (unix us), if the stream has a clock fit.
    pub start_unix_us: Option<f64>,
    pub channel_ports: Vec<String>,
    pub channel_stations: Vec<u32>,
    pub geometry: InputGeometry,
    pub temp_c: Option<f64>,
    /// "device" (BMP388 + offset), "manual" (the screen's value), "default".
    pub temp_source: String,
    /// Zero-filled stream gaps, [start_frame, end_frame).
    pub gaps: Vec<[u64; 2]>,
    pub calls: Vec<InputCall>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct LabelCall {
    pub index: usize,
    /// Reported emission (server time) mapped through the stream clock to a
    /// frame of audio.pcm (fractional).
    pub emit_frame: f64,
    pub emit_unix_us: f64,
    /// Full CallSpec (kind and all parameters) plus the sample's `seed` and
    /// the call's mean pitch `mean_hz` (see [`mean_pitch_hz`]).
    pub spec: serde_json::Value,
    pub pad_before_ms: f64,
    pub pad_after_ms: f64,
    /// (Addition to the requested schema.) Estimated start of the call at
    /// the array: `emit_frame` + the reference chirps' mean detected
    /// (arrival - emission) offset (phone output latency, clock sync,
    /// propagation); the window's "true extent" starts here.
    pub arrival_frame: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct LabelRef {
    pub emit_frame: f64,
    pub accepted: bool,
    pub reject: Option<String>,
    pub az_deg: Option<f64>,
    pub el_deg: Option<f64>,
    pub source_mm: Option<[f64; 3]>,
    pub cone95_deg: Option<f64>,
    pub snr_db: Option<f64>,
    /// (Addition to the requested schema.) Detected start of the chirp in
    /// audio.pcm (matched filter), if a call was found there.
    pub arrival_frame: Option<f64>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Flag {
    Ok,
    Moved,
    RefRejected,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Label {
    pub az_deg: Option<f64>,
    pub el_deg: Option<f64>,
    pub source_mm: Option<[f64; 3]>,
    pub agreement_deg: Option<f64>,
    pub flag: Flag,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Versions {
    pub firmware: Option<String>,
    pub server: String,
    /// Calibration session id of the array model, or "nominal".
    pub calibration: String,
}

/// `labels.json`.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Labels {
    pub schema: u32,
    pub sample_id: String,
    pub calls: Vec<LabelCall>,
    pub refs: Vec<LabelRef>,
    pub label: Label,
    pub versions: Versions,
}

/// `index.jsonl` line.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct IndexLine {
    pub sample_id: String,
    pub flag: Flag,
    pub n_calls: usize,
}

/// Everything about one captured sample that [`record`] needs.
pub struct Capture<'a> {
    pub dataset: &'a str,
    pub sample_id: String,
    /// Channels (i16 values as f64) of audio.pcm.
    pub chans: Vec<Vec<f64>>,
    pub fs: f64,
    /// Absolute stream frame of `chans[..][0]` (process_call's frame base).
    pub first_frame: f64,
    pub start_unix_us: Option<f64>,
    /// Per plan item: reported emission (server us) and its frame in `chans`.
    pub emit_us: Vec<f64>,
    pub emit_frames: Vec<f64>,
    pub plan: &'a Plan,
    pub moved_threshold_deg: f64,
    pub geometry: &'a Geometry,
    pub model: ArrayModel,
    /// Calibration session id of `model` (None: nominal).
    pub calibration: Option<String>,
    pub temp_c: Option<f64>,
    pub temp_source: String,
    /// Stream gaps, frames of `chans` [start, end).
    pub gaps: Vec<[u64; 2]>,
    pub firmware: Option<String>,
    pub server_version: String,
}

pub struct Recorded {
    pub input: Input,
    pub labels: Labels,
    pub pcm: Vec<u8>,
}

fn ref_label(o: Option<&CallOutcome>, first_frame: f64, emit_frame: f64) -> LabelRef {
    let d: Option<&DirectionEstimate> = o.and_then(|o| o.direction.as_ref());
    let found = o.filter(|o| o.snr_db >= crate::pipeline::MIN_SNR_DB);
    LabelRef {
        emit_frame,
        accepted: o.is_some_and(|o| o.ok),
        reject: match o {
            Some(o) if o.ok => None,
            Some(o) => Some(o.reject.clone().unwrap_or_else(|| "no direction".into())),
            None => Some("window too short".into()),
        },
        az_deg: d.map(|d| d.az_deg),
        el_deg: d.map(|d| d.el_deg),
        source_mm: d.map(|d| d.source_mm),
        cone95_deg: d.map(|d| d.cone95_deg),
        snr_db: o.map(|o| o.snr_db),
        arrival_frame: found.map(|o| o.start_frame - first_frame),
    }
}

/// The label from the two reference chirps: mean direction (of the unit
/// vectors) and mean source position of the accepted ones, their angle, and
/// the flag ("ref_rejected" if either is rejected, else "moved" above the
/// threshold, else "ok"). With one accepted chirp: its direction, no
/// source position.
pub fn combine(refs: &[LabelRef], moved_threshold_deg: f64) -> Label {
    let acc: Vec<&LabelRef> = refs.iter().filter(|r| r.accepted && r.az_deg.is_some()).collect();
    let all = acc.len() == refs.len() && !refs.is_empty();
    let unit = |r: &LabelRef| unit_from_az_el(r.az_deg.unwrap(), r.el_deg.unwrap());
    let (mut az, mut el, mut src, mut agree) = (None, None, None, None);
    if !acc.is_empty() {
        let mut u = [0.0; 3];
        for r in &acc {
            let v = unit(r);
            (0..3).for_each(|k| u[k] += v[k]);
        }
        let (a, e) = az_el_of(u);
        (az, el) = (Some(a), Some(e));
    }
    if all && acc.len() == 2 {
        agree = Some(angle_between_deg(unit(acc[0]), unit(acc[1])));
        if let (Some(a), Some(b)) = (acc[0].source_mm, acc[1].source_mm) {
            src = Some(std::array::from_fn(|k| 0.5 * (a[k] + b[k])));
        }
    }
    let flag = if !all {
        Flag::RefRejected
    } else if agree.is_some_and(|a| a > moved_threshold_deg) {
        Flag::Moved
    } else {
        Flag::Ok
    };
    Label { az_deg: az, el_deg: el, source_mm: src, agreement_deg: agree, flag }
}

/// Label one captured sample and build its files: each reference chirp
/// through `session::process_call` (its wide search window, -0.15 ..
/// +0.45 s + the chirp around the reported emission, cut from the sample's
/// audio as the server cuts calls), the combined label, the calls' coarse
/// windows (true extent + random padding, clipped so they never overlap a
/// reference chirp), and the raw audio.
pub fn record(planner: &mut FftPlanner<f64>, cap: &Capture) -> Recorded {
    let fs = cap.fs;
    let frames = cap.chans.first().map_or(0, Vec::len);
    let gap_in = |lo: usize, hi: usize| cap.gaps.iter().any(|g| (g[0] as usize) < hi && (g[1] as usize) > lo);
    let mut refs = Vec::new();
    for (k, it) in cap.plan.items.iter().enumerate().filter(|(_, it)| it.role == Role::Chirp) {
        let ef = cap.emit_frames[k];
        let lo = (ef - session::WINDOW_BEFORE_S * fs).floor().max(0.0) as usize;
        let hi = ((ef + session::wide_window_after_s(&it.call) * fs).ceil().max(0.0) as usize).min(frames);
        let out = if hi > lo + 16 {
            let slice: Vec<Vec<f64>> = cap.chans.iter().map(|c| c[lo..hi].to_vec()).collect();
            session::process_call(planner, &slice, cap.first_frame + lo as f64, fs, &it.call, &cap.model, None, gap_in(lo, hi))
        } else {
            None
        };
        refs.push(ref_label(out.as_ref(), cap.first_frame, ef));
    }
    let label = combine(&refs, cap.moved_threshold_deg);
    // Emission -> arrival offset (output latency, clock sync, propagation),
    // common to all items of the sample (one audio clock on the phone).
    let offs: Vec<f64> = refs.iter().filter_map(|r| r.arrival_frame.map(|a| a - r.emit_frame)).collect();
    let offset = if offs.is_empty() { 0.0 } else { offs.iter().sum::<f64>() / offs.len() as f64 };
    // The chirps' extents at the array: no call window may overlap them.
    let chirp_ext: Vec<(f64, f64)> = cap.plan.items.iter().enumerate().filter(|(_, it)| it.role == Role::Chirp).map(|(k, it)| (cap.emit_frames[k] + offset, cap.emit_frames[k] + offset + it.call.duration() * fs)).collect();
    let pads = window_pads_ms(cap.plan.seed, cap.plan.items.iter().filter(|i| i.role == Role::Call).count());
    let mut in_calls = Vec::new();
    let mut lab_calls = Vec::new();
    for (k, it) in cap.plan.items.iter().enumerate().filter(|(_, it)| it.role == Role::Call) {
        let p = pads[it.index];
        let arrival = cap.emit_frames[k] + offset;
        let end = arrival + it.call.duration() * fs;
        let mut a = (arrival - p[0] * 1e-3 * fs).floor().max(0.0);
        let mut b = (end + p[1] * 1e-3 * fs).ceil().min(frames as f64);
        for &(c0, c1) in &chirp_ext {
            if c1 <= arrival {
                a = a.max(c1.ceil());
            } else if c0 >= end {
                b = b.min(c0.floor());
            }
        }
        in_calls.push(InputCall { index: it.index, window: [a.max(0.0) as u64, b.max(a).max(0.0) as u64] });
        let mut spec = serde_json::to_value(&it.call).unwrap_or_default();
        spec["seed"] = cap.plan.seed.into();
        if let Some(m) = mean_pitch_hz(&it.call) {
            spec["mean_hz"] = m.into();
        }
        lab_calls.push(LabelCall { index: it.index, emit_frame: cap.emit_frames[k], emit_unix_us: cap.emit_us[k], spec, pad_before_ms: p[0], pad_after_ms: p[1], arrival_frame: arrival });
    }
    let input = Input {
        schema: SCHEMA,
        sample_id: cap.sample_id.clone(),
        dataset: cap.dataset.into(),
        fs: fs.round() as u32,
        channels: CHANNELS,
        frames: frames as u64,
        start_unix_us: cap.start_unix_us,
        channel_ports: cap.geometry.mics.iter().map(|m| m.port.clone()).collect(),
        channel_stations: cap.geometry.mics.iter().map(|m| m.station).collect(),
        geometry: InputGeometry {
            mics_mm: cap.model.pos_mm.to_vec(),
            delays_us: cap.model.delay_us.to_vec(),
            model_sigma_us: cap.model.model_sigma_us,
            source: cap.calibration.clone().unwrap_or_else(|| "nominal".into()),
        },
        temp_c: cap.temp_c,
        temp_source: cap.temp_source.clone(),
        gaps: cap.gaps.clone(),
        calls: in_calls,
    };
    let labels = Labels {
        schema: SCHEMA,
        sample_id: cap.sample_id.clone(),
        calls: lab_calls,
        refs,
        label,
        versions: Versions { firmware: cap.firmware.clone(), server: cap.server_version.clone(), calibration: cap.calibration.clone().unwrap_or_else(|| "nominal".into()) },
    };
    let mut pcm = Vec::with_capacity(frames * CHANNELS * 2);
    for f in 0..frames {
        for ch in &cap.chans {
            pcm.extend_from_slice(&(ch[f].round().clamp(-32768.0, 32767.0) as i16).to_le_bytes());
        }
    }
    Recorded { input, labels, pcm }
}

/// A stored sample, read back as [`record`] saw it: its audio, the plan
/// rebuilt from labels.json (chirp, calls by index, chirp; the calls' specs
/// without the added `seed` / `mean_hz`) and the emission frames and times.
pub struct Stored {
    pub input: Input,
    pub labels: Labels,
    pub chans: Vec<Vec<f64>>,
    pub plan: Plan,
    pub emit_frames: Vec<f64>,
    pub emit_us: Vec<f64>,
}

pub fn load_stored(sample_dir: &Path) -> Result<Stored, String> {
    let input = load_input(sample_dir)?;
    let labels = load_labels(sample_dir)?;
    let chans = read_pcm(&sample_dir.join(AUDIO_FILE), input.channels)?;
    if labels.refs.len() != 2 {
        return Err(format!("{}: expected 2 reference chirps", labels.sample_id));
    }
    let fs = input.fs as f64;
    let mut calls = labels.calls.clone();
    calls.sort_by_key(|c| c.index);
    let seed = calls.first().and_then(|c| c.spec.get("seed")).and_then(|v| v.as_u64()).unwrap_or(0) as u32;
    let chirp = reference_chirp();
    let at_us = |frame: f64| input.start_unix_us.map_or(0.0, |t| t + frame / fs * 1e6);
    let e0 = labels.refs[0].emit_frame;
    let mut items = vec![PlanItem { role: Role::Chirp, index: 0, call: chirp.clone(), offset_s: 0.0 }];
    let (mut emit_frames, mut emit_us) = (vec![e0], vec![at_us(e0)]);
    for c in &calls {
        let mut spec = c.spec.clone();
        if let Some(o) = spec.as_object_mut() {
            o.remove("seed");
            o.remove("mean_hz");
        }
        let call: CallSpec = serde_json::from_value(spec).map_err(|e| format!("{}: call {}: {e}", labels.sample_id, c.index))?;
        items.push(PlanItem { role: Role::Call, index: c.index, call, offset_s: (c.emit_frame - e0) / fs });
        emit_frames.push(c.emit_frame);
        emit_us.push(c.emit_unix_us);
    }
    let e1 = labels.refs[1].emit_frame;
    items.push(PlanItem { role: Role::Chirp, index: 1, call: chirp.clone(), offset_s: (e1 - e0) / fs });
    emit_frames.push(e1);
    emit_us.push(at_us(e1));
    let plan = Plan { seed, items, total_s: (e1 - e0) / fs + chirp.duration() };
    Ok(Stored { input, labels, chans, plan, emit_frames, emit_us })
}

/// Label a stored sample again with another array model (e.g. a later
/// calibration): the same [`record`] as at capture time, on the stored audio
/// and emission frames, so the input's array model, the chirps' results, the
/// label and the calls' arrivals and windows are what that model would have
/// given. `server_version` goes to labels.json `versions.server`.
pub fn relabel(planner: &mut FftPlanner<f64>, st: &Stored, model: ArrayModel, calibration: Option<String>, moved_threshold_deg: f64, server_version: String) -> Recorded {
    let geom = Geometry::nominal();
    let cap = Capture {
        dataset: &st.input.dataset,
        sample_id: st.input.sample_id.clone(),
        chans: st.chans.clone(),
        fs: st.input.fs as f64,
        first_frame: 0.0,
        start_unix_us: st.input.start_unix_us,
        emit_us: st.emit_us.clone(),
        emit_frames: st.emit_frames.clone(),
        plan: &st.plan,
        moved_threshold_deg,
        geometry: &geom,
        model,
        calibration,
        temp_c: st.input.temp_c,
        temp_source: st.input.temp_source.clone(),
        gaps: st.input.gaps.clone(),
        firmware: st.labels.versions.firmware.clone(),
        server_version,
    };
    record(planner, &cap)
}

/// Replace a sample's input.json and labels.json (labels last, as when it
/// was written); the audio is unchanged. The caller rewrites index.jsonl.
pub fn rewrite_labels(dataset_dir: &Path, rec: &Recorded) -> std::io::Result<()> {
    let dir = dataset_dir.join(SAMPLES_DIR).join(&rec.labels.sample_id);
    write_atomic(&dir.join(INPUT_FILE), &serde_json::to_vec_pretty(&rec.input).map_err(std::io::Error::other)?)?;
    write_atomic(&dir.join(LABELS_FILE), &serde_json::to_vec_pretty(&rec.labels).map_err(std::io::Error::other)?)
}

/// index.jsonl from the samples' labels (after [`rewrite_labels`]).
pub fn rewrite_index(dataset_dir: &Path) -> std::io::Result<()> {
    let text: String = list_samples(dataset_dir)
        .iter()
        .filter_map(|s| load_labels(&dataset_dir.join(SAMPLES_DIR).join(s)).ok())
        .map(|l| format!("{}\n", serde_json::to_string(&IndexLine { sample_id: l.sample_id.clone(), flag: l.label.flag, n_calls: l.calls.len() }).unwrap_or_default()))
        .collect();
    write_atomic(&dataset_dir.join(INDEX_FILE), text.as_bytes())
}

// ------------------------------------------------------------- files

pub fn datasets_dir(data_dir: &Path) -> PathBuf {
    data_dir.join("datasets")
}

fn write_atomic(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("file");
    let tmp = path.with_file_name(format!(".{name}.part"));
    std::fs::write(&tmp, bytes)?;
    std::fs::rename(&tmp, path)
}

/// Write `samples/<id>/` (audio and input first, labels last: a sample is
/// complete once labels.json exists, so only labels.json goes through a
/// `.part` name; every file operation is slow on the app's network data
/// directory), then append its index.jsonl line.
pub fn write_sample(dataset_dir: &Path, rec: &Recorded) -> std::io::Result<PathBuf> {
    let dir = dataset_dir.join(SAMPLES_DIR).join(&rec.labels.sample_id);
    std::fs::create_dir_all(&dir)?;
    std::fs::write(dir.join(AUDIO_FILE), &rec.pcm)?;
    std::fs::write(dir.join(INPUT_FILE), serde_json::to_vec_pretty(&rec.input).map_err(std::io::Error::other)?)?;
    write_atomic(&dir.join(LABELS_FILE), &serde_json::to_vec_pretty(&rec.labels).map_err(std::io::Error::other)?)?;
    let line = IndexLine { sample_id: rec.labels.sample_id.clone(), flag: rec.labels.label.flag, n_calls: rec.labels.calls.len() };
    let mut f = std::fs::OpenOptions::new().create(true).append(true).open(dataset_dir.join(INDEX_FILE))?;
    f.write_all(format!("{}\n", serde_json::to_string(&line).map_err(std::io::Error::other)?).as_bytes())?;
    Ok(dir)
}

pub fn save_spec(dataset_dir: &Path, spec: &DatasetSpec) -> std::io::Result<()> {
    std::fs::create_dir_all(dataset_dir.join(SAMPLES_DIR))?;
    write_atomic(&dataset_dir.join(SPEC_FILE), &spec.to_json())
}

pub fn load_spec(dataset_dir: &Path) -> Result<DatasetSpec, String> {
    let p = dataset_dir.join(SPEC_FILE);
    DatasetSpec::from_json(&std::fs::read(&p).map_err(|e| format!("{}: {e}", p.display()))?).map_err(|e| format!("{}: {e}", p.display()))
}

/// Datasets under `data_dir/datasets` (directories with a dataset.json), by name.
pub fn list_datasets(data_dir: &Path) -> Vec<DatasetSpec> {
    let mut v: Vec<DatasetSpec> = std::fs::read_dir(datasets_dir(data_dir)).map(|rd| rd.flatten().filter_map(|e| load_spec(&e.path()).ok()).collect()).unwrap_or_default();
    v.sort_by(|a, b| a.name.cmp(&b.name));
    v
}

/// Create the default datasets ("thrush", "warbler") if they are missing.
pub fn ensure_defaults(data_dir: &Path, now_utc: &str) -> std::io::Result<()> {
    for kind in ["thrush", "warbler"] {
        let dir = datasets_dir(data_dir).join(kind);
        if !dir.join(SPEC_FILE).exists() {
            save_spec(&dir, &DatasetSpec { name: kind.into(), generator: Generator::default_for(kind).unwrap(), created_utc: now_utc.into() })?;
        }
    }
    Ok(())
}

/// Complete samples (labels.json written), sorted by id (= time).
pub fn list_samples(dataset_dir: &Path) -> Vec<String> {
    let mut v: Vec<String> = std::fs::read_dir(dataset_dir.join(SAMPLES_DIR))
        .map(|rd| rd.flatten().filter(|e| e.path().join(LABELS_FILE).is_file()).filter_map(|e| e.file_name().to_str().map(String::from)).collect())
        .unwrap_or_default();
    v.sort();
    v
}

fn read_json<T: serde::de::DeserializeOwned>(p: &Path) -> Result<T, String> {
    serde_json::from_slice(&std::fs::read(p).map_err(|e| format!("{}: {e}", p.display()))?).map_err(|e| format!("{}: {e}", p.display()))
}

pub fn load_input(sample_dir: &Path) -> Result<Input, String> {
    read_json(&sample_dir.join(INPUT_FILE))
}

pub fn load_labels(sample_dir: &Path) -> Result<Labels, String> {
    read_json(&sample_dir.join(LABELS_FILE))
}

/// audio.pcm as channels of i16 values.
pub fn read_pcm(path: &Path, channels: usize) -> Result<Vec<Vec<f64>>, String> {
    let pcm = std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let frames = pcm.len() / (2 * channels);
    Ok((0..channels).map(|c| (0..frames).map(|f| i16::from_le_bytes([pcm[(f * channels + c) * 2], pcm[(f * channels + c) * 2 + 1]]) as f64).collect()).collect())
}

/// A sample as the screen shows it (from labels.json).
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SampleSummary {
    pub sample_id: String,
    pub flag: Flag,
    pub az_deg: Option<f64>,
    pub el_deg: Option<f64>,
    pub source_mm: Option<[f64; 3]>,
    pub agreement_deg: Option<f64>,
    pub refs: Vec<LabelRef>,
    /// The calls (CallSpec + seed) for display.
    pub calls: Vec<serde_json::Value>,
}

impl SampleSummary {
    pub fn of(l: &Labels) -> Self {
        Self {
            sample_id: l.sample_id.clone(),
            flag: l.label.flag,
            az_deg: l.label.az_deg,
            el_deg: l.label.el_deg,
            source_mm: l.label.source_mm,
            agreement_deg: l.label.agreement_deg,
            refs: l.refs.clone(),
            calls: l.calls.iter().map(|c| c.spec.clone()).collect(),
        }
    }
}

/// Soft-delete a sample: move `samples/<id>/` to `deleted/<id>/` with a
/// `deleted.json` note (when, why), then rewrite index.jsonl from the
/// remaining samples. Undo by moving the directory back.
pub fn delete_sample(dataset_dir: &Path, sample_id: &str, reason: Option<&str>, now_utc: &str) -> Result<(), String> {
    if sample_id.is_empty() || sample_id.len() > 64 || !sample_id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_') {
        return Err("bad sample id".into());
    }
    let from = dataset_dir.join(SAMPLES_DIR).join(sample_id);
    if !from.join("labels.json").exists() {
        return Err(format!("no sample {sample_id}"));
    }
    let to_dir = dataset_dir.join(DELETED_DIR);
    std::fs::create_dir_all(&to_dir).map_err(|e| e.to_string())?;
    let to = to_dir.join(sample_id);
    std::fs::rename(&from, &to).map_err(|e| e.to_string())?;
    let note = serde_json::json!({"sample_id": sample_id, "deleted_utc": now_utc, "reason": reason});
    if let Err(e) = write_atomic(&to.join("deleted.json"), &serde_json::to_vec_pretty(&note).unwrap_or_default()) {
        eprintln!("dataset: cannot write the deletion note for {sample_id}: {e}");
    }
    // index.jsonl without it (its other lines as they are: re-reading every
    // sample's labels.json, as summaries() does, is slow on a network disk).
    let idx = dataset_dir.join(INDEX_FILE);
    let text: String = std::fs::read_to_string(&idx)
        .unwrap_or_default()
        .lines()
        .filter(|l| !l.trim().is_empty() && serde_json::from_str::<IndexLine>(l).map_or(true, |x| x.sample_id != sample_id))
        .map(|l| format!("{l}\n"))
        .collect();
    if let Err(e) = write_atomic(&idx, text.as_bytes()) {
        eprintln!("dataset: cannot rewrite {}: {e}", idx.display());
    }
    Ok(())
}

/// Summaries of every complete sample; rewrites index.jsonl if it does not
/// list exactly those samples (a write interrupted between the sample and
/// its index line).
pub fn summaries(dataset_dir: &Path) -> Vec<SampleSummary> {
    let labels: Vec<Labels> = list_samples(dataset_dir).iter().filter_map(|s| load_labels(&dataset_dir.join(SAMPLES_DIR).join(s)).ok()).collect();
    let index: Vec<String> = std::fs::read_to_string(dataset_dir.join(INDEX_FILE)).unwrap_or_default().lines().filter_map(|l| serde_json::from_str::<IndexLine>(l).ok()).map(|l| l.sample_id).collect();
    if index != labels.iter().map(|l| l.sample_id.clone()).collect::<Vec<_>>() {
        let text: String = labels.iter().map(|l| format!("{}\n", serde_json::to_string(&IndexLine { sample_id: l.sample_id.clone(), flag: l.label.flag, n_calls: l.calls.len() }).unwrap_or_default())).collect();
        if let Err(e) = write_atomic(&dataset_dir.join(INDEX_FILE), text.as_bytes()) {
            eprintln!("dataset: cannot rewrite {}: {e}", dataset_dir.join(INDEX_FILE).display());
        }
    }
    labels.iter().map(SampleSummary::of).collect()
}

// ------------------------------------------------------------- tar archive

/// Every file under the dataset directory as is (but not half-written
/// `.part` files), for its archive: (path inside the archive = `<name>/...`,
/// file, size), sorted.
pub fn archive_entries(dataset_dir: &Path, name: &str) -> Vec<(String, PathBuf, u64)> {
    fn walk(dir: &Path, rel: &str, out: &mut Vec<(String, PathBuf, u64)>) {
        let Ok(rd) = std::fs::read_dir(dir) else { return };
        let mut es: Vec<_> = rd.flatten().collect();
        es.sort_by_key(|e| e.file_name());
        for e in es {
            let Some(n) = e.file_name().to_str().map(String::from) else { continue };
            if !rel.contains('/') && n == DELETED_DIR {
                continue; // soft-deleted samples stay on the server only
            }
            let p = e.path();
            let Ok(m) = std::fs::metadata(&p) else { continue };
            if m.is_dir() {
                walk(&p, &format!("{rel}/{n}"), out);
            } else if m.is_file() && !n.ends_with(".part") {
                out.push((format!("{rel}/{n}"), p, m.len()));
            }
        }
    }
    let mut v = Vec::new();
    walk(dataset_dir, name, &mut v);
    v
}

/// A ustar header block for a regular file (`name` up to 100 bytes, or a
/// prefix of up to 155 bytes split at a '/').
pub fn tar_header(name: &str, size: u64, mtime: u64) -> Result<[u8; 512], String> {
    let mut h = [0u8; 512];
    let (prefix, base) = if name.len() <= 100 {
        ("", name)
    } else {
        let cut = name[..name.len().min(156)].rfind('/').ok_or_else(|| format!("path too long for tar: {name}"))?;
        (&name[..cut], &name[cut + 1..])
    };
    if base.len() > 100 || prefix.len() > 155 {
        return Err(format!("path too long for tar: {name}"));
    }
    let put = |h: &mut [u8; 512], off: usize, s: &[u8]| h[off..off + s.len()].copy_from_slice(s);
    put(&mut h, 0, base.as_bytes());
    put(&mut h, 100, b"0000644\0");
    put(&mut h, 108, b"0000000\0");
    put(&mut h, 116, b"0000000\0");
    put(&mut h, 124, format!("{size:011o}\0").as_bytes());
    put(&mut h, 136, format!("{:011o}\0", mtime.min(0o77777777777)).as_bytes());
    put(&mut h, 148, b"        ");
    h[156] = b'0';
    put(&mut h, 257, b"ustar\0");
    put(&mut h, 263, b"00");
    put(&mut h, 345, prefix.as_bytes());
    let sum: u32 = h.iter().map(|&b| b as u32).sum();
    put(&mut h, 148, format!("{sum:06o}\0 ").as_bytes());
    Ok(h)
}

/// Zero bytes after a file of `size` bytes to the next 512-byte block.
pub fn tar_padding(size: u64) -> usize {
    ((512 - size % 512) % 512) as usize
}

/// Total archive size for `entries` (headers, data, padding, end blocks).
pub fn tar_size(entries: &[(String, PathBuf, u64)]) -> u64 {
    entries.iter().map(|e| 512 + e.2 + tar_padding(e.2) as u64).sum::<u64>() + 1024
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn generators_draw_in_range_and_reproducibly() {
        for kind in ["thrush", "warbler"] {
            let g = Generator::default_for(kind).unwrap();
            g.validate().unwrap();
            let mut pitches = Vec::new();
            let mut cycles = Vec::new();
            for seed in 0..400u32 {
                let proto = Protocol { calls_per_sample: 2, ..Protocol::default() };
                let p = plan(&g, &proto, seed);
                assert_eq!(serde_json::to_string(&p).unwrap(), serde_json::to_string(&plan(&g, &proto, seed)).unwrap());
                assert_eq!(p.items.len(), 4);
                assert_eq!((p.items[0].role, p.items[3].role), (Role::Chirp, Role::Chirp));
                for it in p.items.iter().filter(|i| i.role == Role::Call) {
                    it.call.validate().unwrap();
                    let m = mean_pitch_hz(&it.call).unwrap();
                    pitches.push(m);
                    match it.call {
                        CallSpec::Whistle { f0, f1, dur, .. } => assert!((f1 - f0 - 1500.0).abs() < 1e-9 && (2000.0..=3500.0).contains(&m) && dur == 0.25),
                        CallSpec::Warbler { cycles: n, dur, phase, dev, .. } => {
                            assert!((3.0..=50.0).contains(&n) && (0.0..2.0 * PI).contains(&phase) && dur == 0.075 && dev == 750.0 && (5250.0..=6750.0).contains(&m));
                            cycles.push(n);
                        }
                        _ => panic!("unexpected call"),
                    }
                }
                for w in p.items.windows(2) {
                    assert!((w[1].offset_s - w[0].offset_s - w[0].call.duration() - DEFAULT_GAP_S).abs() < 1e-12);
                }
            }
            let (lo, hi) = pitches.iter().fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), &c| (a.min(c), b.max(c)));
            assert!(hi - lo > 1400.0, "{lo}..{hi}");
            if !cycles.is_empty() {
                // Log-uniform 3..50: median ~ sqrt(3 * 50) = 12.2.
                cycles.sort_by(|a, b| a.partial_cmp(b).unwrap());
                let med = cycles[cycles.len() / 2];
                assert!((9.5..15.5).contains(&med), "median cycles {med}");
            }
            // dataset.json round trip, with the requested top-level keys.
            let spec = DatasetSpec { name: kind.into(), generator: g.clone(), created_utc: "2026-12-02T00:00:00Z".into() };
            let v: serde_json::Value = serde_json::from_slice(&spec.to_json()).unwrap();
            let mut keys: Vec<&str> = v.as_object().unwrap().keys().map(String::as_str).collect();
            keys.sort();
            assert_eq!(keys, ["created_utc", "generator", "kind", "name", "schema"]);
            assert_eq!(v["kind"], kind);
            assert_eq!(DatasetSpec::from_json(&spec.to_json()).unwrap(), spec);
        }
        let mut w = Generator::default_for("warbler").unwrap();
        if let Generator::Warbler(g) = &mut w {
            g.cycles = [3.0, 80.0];
        }
        assert!(w.validate().is_err());
        let mut t = Generator::default_for("thrush").unwrap();
        if let Generator::Thrush(g) = &mut t {
            g.mean_pitch_hz = [3500.0, 2000.0];
        }
        assert!(t.validate().is_err());
        assert!(Protocol { gap_s: 0.6, ..Protocol::default() }.validate().is_err());
        assert!(Protocol { gap_s: 0.9, ..Protocol::default() }.validate().is_ok());
        assert!(Protocol { calls_per_sample: 4, ..Protocol::default() }.validate().is_err());
        assert!(valid_name("thrush") && valid_name("warbler-2") && !valid_name("../x") && !valid_name("") && !valid_name("A"));
    }

    #[test]
    fn combine_flags() {
        let r = |az: f64, ok: bool| LabelRef { emit_frame: 0.0, accepted: ok, reject: (!ok).then(|| "x".into()), az_deg: Some(az), el_deg: Some(30.0), source_mm: Some([az, 0.0, 0.0]), cone95_deg: Some(2.0), snr_db: Some(30.0), arrival_frame: Some(1.0) };
        let l = combine(&[r(10.0, true), r(10.5, true)], 1.0);
        assert_eq!(l.flag, Flag::Ok);
        assert!((l.az_deg.unwrap() - 10.25).abs() < 0.01 && l.source_mm.unwrap()[0] == 10.25);
        assert_eq!(combine(&[r(10.0, true), r(12.0, true)], 1.0).flag, Flag::Moved);
        let l = combine(&[r(10.0, true), r(12.0, false)], 1.0);
        assert_eq!(l.flag, Flag::RefRejected);
        assert!(l.az_deg == Some(10.0) && l.source_mm.is_none() && l.agreement_deg.is_none());
    }

    /// A sample rendered analytically (each channel = the call formula at
    /// its exact delay from a point source, plus noise), labelled by
    /// `record`, written and read back: the label matches the source, the
    /// call windows hold the calls and never a reference chirp, input.json
    /// carries no label information, and a source that moves between the
    /// chirps is flagged.
    #[test]
    fn record_write_read_round_trip() {
        use crate::geometry::sound_speed_mm_per_us;
        let geom = Geometry::nominal();
        let c = sound_speed_mm_per_us(21.0);
        let model = session::array_model(&geom, c, None);
        let cen = model.centroid();
        let fs = 24_000.0;
        let gen = Generator::default_for("thrush").unwrap();
        let proto = Protocol { calls_per_sample: 2, ..Protocol::default() };
        let pl = plan(&gen, &proto, 99);
        let at = |az: f64, el: f64| {
            let u = unit_from_az_el(az, el);
            [cen[0] + 1500.0 * u[0], cen[1] + 1500.0 * u[1], cen[2] + 1500.0 * u[2]]
        };
        let render = |moved_deg: f64| -> (Vec<Vec<f64>>, Vec<f64>, Vec<f64>) {
            let frames = ((PRE_S + pl.total_s + POST_S) * fs) as usize;
            let mut chans = vec![vec![0.0; frames]; CHANNELS];
            let mut rng = Mulberry32(5);
            for ch in chans.iter_mut() {
                for v in ch.iter_mut() {
                    *v = 6.0 * (rng.next_f64() + rng.next_f64() + rng.next_f64() - 1.5);
                }
            }
            let mut emit_frames = Vec::new();
            let mut true_start = Vec::new();
            for (k, it) in pl.items.iter().enumerate() {
                let src = if k == pl.items.len() - 1 { at(60.0 + moved_deg, 40.0) } else { at(60.0, 40.0) };
                let t_emit = PRE_S + it.offset_s + 0.02; // the phone reports 20 ms early
                emit_frames.push((t_emit - 0.02) * fs);
                let d0 = (0..CHANNELS).map(|m| crate::geometry::dist(src, model.pos_mm[m]) / c * 1e-6).fold(f64::INFINITY, f64::min);
                true_start.push((t_emit + d0) * fs);
                for (m, ch) in chans.iter_mut().enumerate() {
                    let t0 = t_emit + crate::geometry::dist(src, model.pos_mm[m]) / c * 1e-6;
                    let (a, b) = ((t0 * fs) as usize, (((t0 + it.call.duration()) * fs) as usize + 2).min(frames));
                    for (n, v) in ch.iter_mut().enumerate().take(b).skip(a) {
                        *v += 2000.0 * it.call.sample(n as f64 / fs - t0, &[]);
                    }
                }
            }
            (chans, emit_frames, true_start)
        };
        let capture = |chans: Vec<Vec<f64>>, emit_frames: Vec<f64>| Capture {
            dataset: "thrush",
            sample_id: "20261202-120000-ab12".into(),
            chans,
            fs,
            first_frame: 1_000_000.0,
            start_unix_us: Some(1.7e15),
            emit_us: emit_frames.iter().map(|f| 1.7e15 + f / fs * 1e6).collect(),
            emit_frames,
            plan: &pl,
            moved_threshold_deg: 1.0,
            geometry: &geom,
            model: model.clone(),
            calibration: None,
            temp_c: Some(21.0),
            temp_source: "manual".into(),
            gaps: vec![],
            firmware: Some("0.3.3".into()),
            server_version: "test".into(),
        };
        let mut planner = FftPlanner::new();
        let (chans, emit_frames, true_start) = render(0.0);
        let rec = record(&mut planner, &capture(chans.clone(), emit_frames.clone()));
        let l = &rec.labels;
        assert!(l.refs.iter().all(|r| r.accepted), "{:?}", l.refs);
        assert_eq!(l.label.flag, Flag::Ok);
        let err = angle_between_deg(unit_from_az_el(l.label.az_deg.unwrap(), l.label.el_deg.unwrap()), unit_from_az_el(60.0, 40.0));
        assert!(err < 1.0 && l.label.agreement_deg.unwrap() < 0.2, "label {err} deg off, agreement {:?}", l.label.agreement_deg);
        let s = l.label.source_mm.unwrap();
        assert!((crate::geometry::dist(s, cen) - 1500.0).abs() < 300.0, "range {}", crate::geometry::dist(s, cen));
        // Calls: arrival estimated from the chirps; windows = arrival - pad .. end + pad, clear of the chirps.
        let chirp_starts: Vec<f64> = l.refs.iter().map(|r| r.arrival_frame.unwrap()).collect();
        for (i, call) in l.calls.iter().enumerate() {
            let k = i + 1; // plan item of this call
            assert!((call.arrival_frame - true_start[k]).abs() < 6.0, "arrival {} vs {}", call.arrival_frame, true_start[k]);
            assert_eq!(call.spec["seed"], 99);
            let m = call.spec["mean_hz"].as_f64().unwrap();
            assert!((m - 0.5 * (call.spec["f0"].as_f64().unwrap() + call.spec["f1"].as_f64().unwrap())).abs() < 1e-9 && (2000.0..=3500.0).contains(&m));
            let w = rec.input.calls[i].window;
            assert!((w[0] as f64 - (call.arrival_frame - call.pad_before_ms * 24.0)).abs() <= 1.0);
            assert!((w[1] as f64 - (call.arrival_frame + 0.25 * fs + call.pad_after_ms * 24.0)).abs() <= 1.0);
            assert!((100.0..=300.0).contains(&call.pad_before_ms) && (100.0..=300.0).contains(&call.pad_after_ms));
            for &cs in &chirp_starts {
                assert!(cs + 0.05 * fs + SETTLE_S * fs <= w[0] as f64 || cs - SETTLE_S * fs >= w[1] as f64 - 0.25 * fs, "window {w:?} near a chirp at {cs}");
            }
        }
        // Write, read back.
        let dir = std::env::temp_dir().join(format!("pacal-dataset-rt-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let sdir = write_sample(&dir, &rec).unwrap();
        assert_eq!(sdir, dir.join("samples").join("20261202-120000-ab12"));
        assert_eq!(list_samples(&dir), ["20261202-120000-ab12"]);
        // The files hold exactly what was recorded (serde_json's default float
        // parser may differ in the last digit on reading, so compare the bytes).
        assert_eq!(std::fs::read(sdir.join(INPUT_FILE)).unwrap(), serde_json::to_vec_pretty(&rec.input).unwrap());
        assert_eq!(std::fs::read(sdir.join(LABELS_FILE)).unwrap(), serde_json::to_vec_pretty(&rec.labels).unwrap());
        let (li, ll) = (load_input(&sdir).unwrap(), load_labels(&sdir).unwrap());
        assert_eq!((li.frames, li.calls.len(), li.calls[1].window), (rec.input.frames, 2, rec.input.calls[1].window));
        assert_eq!((ll.label.flag, ll.calls[1].spec.clone(), ll.refs.len()), (Flag::Ok, rec.labels.calls[1].spec.clone(), 2));
        let pcm = read_pcm(&sdir.join(AUDIO_FILE), CHANNELS).unwrap();
        assert_eq!(pcm[3].len(), chans[3].len());
        assert!(pcm.iter().zip(&chans).all(|(a, b)| a.iter().zip(b).all(|(x, y)| (x - y.round().clamp(-32768.0, 32767.0)).abs() < 1e-9)));
        let input_text = std::fs::read_to_string(sdir.join(INPUT_FILE)).unwrap();
        for leak in ["seed", "emit", "whistle", "spec", "pad", "refs", "label", "arrival", "az_deg"] {
            assert!(!input_text.contains(leak), "input.json mentions {leak}");
        }
        let input: serde_json::Value = serde_json::from_str(&input_text).unwrap();
        let mut keys: Vec<&str> = input.as_object().unwrap().keys().map(String::as_str).collect();
        keys.sort();
        assert_eq!(keys, ["calls", "channel_ports", "channel_stations", "channels", "dataset", "frames", "fs", "gaps", "geometry", "sample_id", "schema", "start_unix_us", "temp_c", "temp_source"]);
        assert_eq!(std::fs::read_to_string(dir.join(INDEX_FILE)).unwrap(), "{\"sample_id\":\"20261202-120000-ab12\",\"flag\":\"ok\",\"n_calls\":2}\n");
        assert_eq!(summaries(&dir).len(), 1);
        let ar = archive_entries(&dir, "thrush");
        assert_eq!(ar.iter().map(|e| e.0.as_str()).collect::<Vec<_>>(), ["thrush/index.jsonl", "thrush/samples/20261202-120000-ab12/audio.pcm", "thrush/samples/20261202-120000-ab12/input.json", "thrush/samples/20261202-120000-ab12/labels.json"]);
        // Soft delete: out of samples/, the index, the summaries and the archive; kept in deleted/.
        assert!(delete_sample(&dir, "../samples", None, "t").is_err());
        assert!(delete_sample(&dir, "20261202-120000-zzzz", None, "t").is_err());
        delete_sample(&dir, "20261202-120000-ab12", Some("ceiling alias"), "2026-12-03T03:00:00Z").unwrap();
        assert!(list_samples(&dir).is_empty() && summaries(&dir).is_empty());
        assert_eq!(std::fs::read_to_string(dir.join(INDEX_FILE)).unwrap(), "");
        assert_eq!(archive_entries(&dir, "thrush").iter().map(|e| e.0.as_str()).collect::<Vec<_>>(), ["thrush/index.jsonl"]);
        let kept = dir.join(DELETED_DIR).join("20261202-120000-ab12");
        assert!(kept.join(LABELS_FILE).exists() && kept.join(AUDIO_FILE).exists());
        assert!(std::fs::read_to_string(kept.join("deleted.json")).unwrap().contains("ceiling alias"));
        let _ = std::fs::remove_dir_all(&dir);
        // PACAL_DATASET_EXAMPLE_DIR=<dir>: keep a copy (the examples in DATASET.md).
        if let Ok(ex) = std::env::var("PACAL_DATASET_EXAMPLE_DIR") {
            let d = Path::new(&ex).join("thrush");
            save_spec(&d, &DatasetSpec { name: "thrush".into(), generator: gen.clone(), created_utc: "2026-12-02T21:00:00Z".into() }).unwrap();
            write_sample(&d, &rec).unwrap();
        }
        // The source moved 3 deg before the second chirp: flagged.
        let (chans, emit_frames, _) = render(3.0);
        let rec = record(&mut planner, &capture(chans, emit_frames));
        assert_eq!(rec.labels.label.flag, Flag::Moved, "agreement {:?}", rec.labels.label.agreement_deg);
        assert!((rec.labels.label.agreement_deg.unwrap() - 3.0 * 40f64.to_radians().cos()).abs() < 0.5);
    }

    #[test]
    fn tar_headers_are_valid_ustar() {
        let h = tar_header("thrush/samples/20261202-120000-abcd/labels.json", 1234, 1_700_000_000).unwrap();
        assert_eq!(&h[257..263], b"ustar\0");
        let sum: u32 = h.iter().enumerate().map(|(i, &b)| if (148..156).contains(&i) { b' ' as u32 } else { b as u32 }).sum();
        assert_eq!(sum, u32::from_str_radix(std::str::from_utf8(&h[148..154]).unwrap(), 8).unwrap());
        assert_eq!(u64::from_str_radix(std::str::from_utf8(&h[124..135]).unwrap(), 8).unwrap(), 1234);
        assert_eq!(tar_padding(1234), 512 * 3 - 1234);
        assert_eq!(tar_padding(1024), 0);
        let long = format!("{}/{}", "d".repeat(120), "f".repeat(90));
        assert_eq!(&tar_header(&long, 1, 0).unwrap()[345..465], "d".repeat(120).as_bytes());
    }
}
