//! pacal-reprocess: rerun a recorded calibration session with the current
//! code and compare with what the live server produced.
//!
//!   pacal-reprocess <session-dir> [--out DIR] [--surface-mm MM|none] [--priors 25,5,2,1,0] [--label NAME] [--label-model result.json] [--delay-prior US] [--range-prior MM[,LNSD]]
//!   pacal-reprocess cross <out-dir> <out-dir> [...]
//!
//! The session directory (`audio.pac`, `events.jsonl`, `detections.jsonl`,
//! `meta.json`, `result.json`) is only read. The replay feeds the raw packets
//! in order, maps each phone emit to a search window with the device clock
//! (SNTP stamps in the packets, the same lower-envelope fit as the server),
//! and processes each call as soon as its audio is complete, with the array
//! model the server would have had at that moment (re-solving every 5
//! accepted calls from 12 on). Like the server, each call is processed twice:
//! the early pass on the short search window (`session::search_window_us`,
//! what the phone sees first) and the final pass on the wide window (-0.15 ..
//! +0.45 s + call, stored and solved with, as before). The detections and
//! results are the final pass's; `report.json` → `early` (and stderr) say
//! how many early results agreed with them (decision, arrivals, direction),
//! how many calls had none (no complete call in the short window), the SNR
//! difference, and how soon after the call's end the short window closes. Then the final solve with its split-half
//! check, directions re-estimated with the final model, and coverage: all
//! with `pacal_core::session`, the code the server runs.
//!
//! Written to `--out` (default `./reprocess-<session id>`): `detections.jsonl`
//! and `result.json` in the server's formats, `report.md` (old against new),
//! `report.json` (the numbers, and per-station corrections for each delay
//! prior in `--priors`, solved from both the old and the new arrivals; 0 =
//! delays fixed at zero). `cross` compares those corrections between
//! sessions (per-station differences, z vs delay correlation).
//!
//! Pick studies: with PACAL_PICK_DIAG=1 the per-channel features of each
//! pick before geometric validation go to `pick-features.csv`, labelled by
//! their residual about the robustly fitted source with the final model (or
//! the model in `--label-model`, e.g. a clean run's result.json);
//! PACAL_GEO_CHECK=0 replays without the geometric validation.

use pacal_core::coverage::Coverage;
use pacal_core::direction::{self, ArrayModel, DirectionEstimate};
use pacal_core::geometry::{angle_between_deg, sound_speed_mm_per_us, unit_from_az_el, Geometry};
use pacal_core::report::{to_csv, CalibrationResult};
use pacal_core::session::{self, CallOutcome, MIN_SOLVE_CALLS, SOLVE_EVERY};
use pacal_core::signals::CallSpec;
use pacal_core::solver::{Solution, SolverConfig};
use pacal_core::tdoa::Arrivals;
use pacal_core::timebase::TimeBase;
use pacal_proto::CHANNELS;
use rustfft::FftPlanner;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::path::{Path, PathBuf};


/// `--range-prior MM[,LNSD]`: the solver's source-range prior (default 1000 mm, ln sd 1.5).
static RANGE_PRIOR: std::sync::OnceLock<(f64, f64)> = std::sync::OnceLock::new();

fn solver_cfg(c: f64, delay_prior: f64) -> SolverConfig {
    let d = SolverConfig::default();
    let (r, sd) = *RANGE_PRIOR.get().unwrap_or(&(d.range_prior_mm, d.range_prior_ln_sd));
    SolverConfig { c_mm_per_us: c, sigma_delay_prior_us: delay_prior, range_prior_mm: r, range_prior_ln_sd: sd, ..d }
}

fn die(m: impl std::fmt::Display) -> ! {
    eprintln!("pacal-reprocess: {m}");
    std::process::exit(2)
}

/// A detection as the server writes it (detections.jsonl).
#[derive(Clone, Debug, Serialize, Deserialize)]
struct Det {
    id: usize,
    emit_id: u64,
    emit_us: f64,
    ok: bool,
    reject: Option<String>,
    start_frame: f64,
    #[serde(default)]
    stream: (u32, u32),
    #[serde(default)]
    snr_db: f64,
    #[serde(default)]
    arrivals: Option<Arrivals>,
    #[serde(default)]
    direction: Option<DirectionEstimate>,
    #[serde(default)]
    calibrated: bool,
    #[serde(default = "one")]
    guard_weight: f64,
    /// Replay only: processing time of this call, ms.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    proc_ms: Option<f64>,
}

fn one() -> f64 {
    1.0
}

#[derive(Deserialize)]
struct Emit {
    id: u64,
    server_us: f64,
    call: CallSpec,
}

struct Audio {
    base: u64,
    end: u64,
    buf: Vec<i16>,
    gaps: Vec<(u64, u64)>,
    tb: TimeBase,
    stream: (u32, u32),
}

impl Audio {
    fn window(&self, f0: u64, f1: u64) -> Option<(Vec<Vec<f64>>, bool)> {
        if f0 < self.base || f1 > self.end || f1 <= f0 {
            return None;
        }
        let off = (f0 - self.base) as usize;
        let n = (f1 - f0) as usize;
        let chans = (0..CHANNELS).map(|c| (0..n).map(|f| self.buf[(off + f) * CHANNELS + c] as f64).collect()).collect();
        Some((chans, self.gaps.iter().any(|g| g.0 < f1 && g.1 > f0)))
    }
}

fn median(v: &[f64]) -> f64 {
    if v.is_empty() {
        return f64::NAN;
    }
    let mut s = v.to_vec();
    s.sort_by(|a, b| a.partial_cmp(b).unwrap());
    s[s.len() / 2]
}

fn pct(v: &[f64], p: f64) -> f64 {
    if v.is_empty() {
        return f64::NAN;
    }
    let mut s = v.to_vec();
    s.sort_by(|a, b| a.partial_cmp(b).unwrap());
    s[((s.len() - 1) as f64 * p).round() as usize]
}

/// Accepted calls in observation order (what the solver saw).
fn accepted(dets: &[Det]) -> Vec<&Det> {
    dets.iter().filter(|d| d.ok && d.arrivals.is_some() && d.direction.is_some()).collect()
}

fn obs_of(dets: &[&Det]) -> Vec<pacal_core::solver::CallObs> {
    let calls: Vec<(&Arrivals, &DirectionEstimate, f64)> = dets.iter().map(|d| (d.arrivals.as_ref().unwrap(), d.direction.as_ref().unwrap(), d.guard_weight)).collect();
    session::observations(&calls)
}

/// The numbers the report compares, for one (detections, solution) pair.
#[derive(Clone, Debug, Serialize, Deserialize, Default)]
struct Summary {
    emits: usize,
    detections: usize,
    accepted: usize,
    rejected: usize,
    reject_reasons: BTreeMap<String, usize>,
    calls_used: usize,
    call_rms_median_us: f64,
    call_rms_p90_us: f64,
    calls_rms_over_10us: usize,
    frac_rms_over_10us: f64,
    outlier_fraction: f64,
    sigma_us: f64,
    rms_us: f64,
    max_sigma_pos_mm: f64,
    max_sigma_delay_us: f64,
    split_half_pos_mm: Option<f64>,
    split_half_delay_us: Option<f64>,
    gating_shift_median_us: f64,
    layer_shift_median_us: f64,
    surface_echo_calls: usize,
    surface_echo_median: f64,
    surface_echo_h_mm: f64,
    reflections_check: String,
    verdict: String,
    failed_checks: Vec<String>,
    /// Live direction (as shown on the phone) vs the final solved source.
    live_err_median_deg: f64,
    live_err_p90_deg: f64,
    live_err_over_10deg: usize,
    live_below_horizon: usize,
    live_cone95_median_deg: f64,
    live_cone95_median_good_deg: f64,
    live_cone95_median_bad_deg: f64,
    /// Fraction of accepted calls whose solved source lies in the live 95% cone.
    live_cone95_covers: f64,
    live_err_median_bad_deg: f64,
    /// Channels dropped / re-picked by the geometric validation (new only).
    channels_dropped: usize,
    channels_repicked: usize,
    proc_ms_median: Option<f64>,
    proc_ms_p90: Option<f64>,
    proc_ms_max: Option<f64>,
    stations: Vec<StationRow>,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
struct StationRow {
    station: u32,
    port: String,
    channel: usize,
    delta_mm: [f64; 3],
    sigma_mm: [f64; 3],
    delay_us: f64,
    sigma_delay_us: f64,
    corr_z_delay: f64,
    residual_rms_us: f64,
}

fn stations(sol: &Solution) -> Vec<StationRow> {
    let mut v: Vec<StationRow> = sol
        .mics
        .iter()
        .map(|m| StationRow {
            station: m.station,
            port: m.port.clone(),
            channel: m.channel,
            delta_mm: m.delta_mm,
            sigma_mm: m.sigma_mm,
            delay_us: m.delay_us,
            sigma_delay_us: m.sigma_delay_us,
            corr_z_delay: m.corr_z_delay,
            residual_rms_us: m.residual_rms_us,
        })
        .collect();
    v.sort_by_key(|r| r.station);
    v
}

fn summarize(emits: usize, dets: &[Det], sol: &Solution, cov: &Coverage, split: Option<(f64, f64)>, geom: &Geometry) -> Summary {
    let mut s = Summary { emits, detections: dets.len(), ..Default::default() };
    for d in dets {
        if d.ok {
            s.accepted += 1;
        } else {
            s.rejected += 1;
            let r = d.reject.clone().unwrap_or_else(|| "?".into());
            // Group numeric variants ("pair lags inconsistent (37.2 us)").
            let key = r.split(" (").next().unwrap_or(&r).to_string();
            *s.reject_reasons.entry(key).or_default() += 1;
        }
    }
    let acc = accepted(dets);
    s.calls_used = sol.n_calls_used;
    let rms: Vec<f64> = sol.call_rms_us.clone();
    s.call_rms_median_us = median(&rms);
    s.call_rms_p90_us = pct(&rms, 0.9);
    s.calls_rms_over_10us = rms.iter().filter(|&&r| r > 10.0).count();
    s.frac_rms_over_10us = s.calls_rms_over_10us as f64 / rms.len().max(1) as f64;
    s.outlier_fraction = sol.outlier_fraction;
    s.sigma_us = sol.sigma_us;
    s.rms_us = sol.rms_us;
    s.max_sigma_pos_mm = sol.max_sigma_pos_mm;
    s.max_sigma_delay_us = sol.max_sigma_delay_us;
    s.split_half_pos_mm = split.map(|x| x.0);
    s.split_half_delay_us = split.map(|x| x.1);
    s.gating_shift_median_us = median(&acc.iter().map(|d| d.arrivals.as_ref().unwrap().gating_shift_us).collect::<Vec<_>>());
    s.layer_shift_median_us = median(&acc.iter().map(|d| d.arrivals.as_ref().unwrap().layer_shift_us.abs()).collect::<Vec<_>>());
    let echoes: Vec<(f64, f64)> = acc.iter().filter_map(|d| d.arrivals.as_ref().unwrap().surface_echo).collect();
    s.surface_echo_calls = echoes.len();
    s.surface_echo_median = median(&echoes.iter().map(|e| e.1).collect::<Vec<_>>());
    s.surface_echo_h_mm = median(&echoes.iter().map(|e| e.0).collect::<Vec<_>>());
    s.reflections_check = cov.checks.iter().find(|c| c.name == "reflections").map(|c| format!("{} ({})", if c.ok { "ok" } else { "FAIL" }, c.detail)).unwrap_or_default();
    s.verdict = format!("{:?}", cov.verdict);
    s.failed_checks = cov.checks.iter().filter(|c| !c.ok).map(|c| format!("{}: {}", c.name, c.detail)).collect();
    let cen = geom.centroid();
    let (mut errs, mut cones, mut good_c, mut bad_c, mut bad_e) = (vec![], vec![], vec![], vec![], vec![]);
    let mut covered = 0;
    for (k, d) in acc.iter().enumerate() {
        let dir = d.direction.as_ref().unwrap();
        if dir.el_deg < 0.0 {
            s.live_below_horizon += 1;
        }
        let Some(src) = sol.sources_mm.get(k) else { continue };
        let u = [src[0] - cen[0], src[1] - cen[1], src[2] - cen[2]];
        let e = angle_between_deg(unit_from_az_el(dir.az_deg, dir.el_deg), u);
        errs.push(e);
        cones.push(dir.cone95_deg);
        if e <= dir.cone95_deg {
            covered += 1;
        }
        if sol.call_rms_us.get(k).copied().unwrap_or(0.0) > 10.0 {
            bad_c.push(dir.cone95_deg);
            bad_e.push(e);
        } else {
            good_c.push(dir.cone95_deg);
        }
        let a = d.arrivals.as_ref().unwrap();
        s.channels_dropped += a.dropped.iter().filter(|&&x| x).count();
        s.channels_repicked += a.repicked.iter().filter(|&&x| x).count();
    }
    s.live_err_median_deg = median(&errs);
    s.live_err_p90_deg = pct(&errs, 0.9);
    s.live_err_over_10deg = errs.iter().filter(|&&e| e > 10.0).count();
    s.live_cone95_median_deg = median(&cones);
    s.live_cone95_median_good_deg = median(&good_c);
    s.live_cone95_median_bad_deg = median(&bad_c);
    s.live_err_median_bad_deg = median(&bad_e);
    s.live_cone95_covers = covered as f64 / errs.len().max(1) as f64;
    let pm: Vec<f64> = dets.iter().filter_map(|d| d.proc_ms).collect();
    if !pm.is_empty() {
        s.proc_ms_median = Some(median(&pm));
        s.proc_ms_p90 = Some(pct(&pm, 0.9));
        s.proc_ms_max = Some(pm.iter().cloned().fold(0.0, f64::max));
    }
    s.stations = stations(sol);
    s
}

#[derive(Clone, Debug, Serialize, Deserialize)]
struct PriorRun {
    prior_us: f64,
    picks: String,
    ok: bool,
    sigma_us: f64,
    rms_us: f64,
    outlier_fraction: f64,
    calls_used: usize,
    split_half_pos_mm: Option<f64>,
    split_half_delay_us: Option<f64>,
    max_sigma_pos_mm: f64,
    max_sigma_z_mm: f64,
    max_sigma_delay_us: f64,
    mean_abs_corr_z_delay: f64,
    stations: Vec<StationRow>,
}

fn prior_runs(geom: &Geometry, c: f64, priors: &[f64], sets: &[(&str, Vec<&Det>)]) -> Vec<PriorRun> {
    let mut out = Vec::new();
    for &p in priors {
        for (name, dets) in sets {
            let cfg = solver_cfg(c, if p <= 0.0 { 1e-3 } else { p });
            let obs = obs_of(dets);
            let (sol, split) = session::solve(geom, &obs, &cfg, true);
            match sol {
                Ok(sol) => out.push(PriorRun {
                    prior_us: p,
                    picks: name.to_string(),
                    ok: true,
                    sigma_us: sol.sigma_us,
                    rms_us: sol.rms_us,
                    outlier_fraction: sol.outlier_fraction,
                    calls_used: sol.n_calls_used,
                    split_half_pos_mm: split.map(|x| x.0),
                    split_half_delay_us: split.map(|x| x.1),
                    max_sigma_pos_mm: sol.max_sigma_pos_mm,
                    max_sigma_z_mm: sol.mics.iter().map(|m| m.sigma_mm[2]).fold(0.0, f64::max),
                    max_sigma_delay_us: sol.max_sigma_delay_us,
                    mean_abs_corr_z_delay: sol.mics.iter().map(|m| m.corr_z_delay.abs()).sum::<f64>() / CHANNELS as f64,
                    stations: stations(&sol),
                }),
                Err(e) => {
                    eprintln!("prior {p} ({name}): {e}");
                    out.push(PriorRun {
                        prior_us: p,
                        picks: name.to_string(),
                        ok: false,
                        sigma_us: f64::NAN,
                        rms_us: f64::NAN,
                        outlier_fraction: f64::NAN,
                        calls_used: 0,
                        split_half_pos_mm: None,
                        split_half_delay_us: None,
                        max_sigma_pos_mm: f64::NAN,
                        max_sigma_z_mm: f64::NAN,
                        max_sigma_delay_us: f64::NAN,
                        mean_abs_corr_z_delay: f64::NAN,
                        stations: vec![],
                    })
                }
            }
        }
    }
    out
}

struct Replay {
    dets: Vec<Det>,
    sol: Solution,
    split: Option<(f64, f64)>,
    cov: Coverage,
    model: ArrayModel,
    early: EarlyCheck,
}

/// The early pass (short window) against the final pass (wide window).
#[derive(Default, Serialize)]
struct EarlyCheck {
    /// Calls with a final detection.
    calls: usize,
    /// Calls with an early result, and how many of those agreed with the
    /// final one in decision, reject reason, arrivals and direction.
    early: usize,
    agree: usize,
    /// Emit ids whose early result differed.
    differ: Vec<u64>,
    /// No complete call in the short window (the phone waits for the wide one).
    wide_only: usize,
    /// SNR of the early pass minus the final's, dB (median, min, max).
    snr_diff_db: Option<(f64, f64, f64)>,
    /// Short window end minus the call's end at the array (mapped arrival +
    /// duration), ms, median over calls (the wait the window imposes; the
    /// wide window's is ~320 ms longer).
    short_end_after_call_ms: Option<f64>,
}

fn read_jsonl<T: for<'a> Deserialize<'a>>(p: &Path) -> Vec<T> {
    let text = std::fs::read_to_string(p).unwrap_or_else(|e| die(format!("{}: {e}", p.display())));
    text.lines().filter(|l| !l.trim().is_empty()).map(|l| serde_json::from_str(l).unwrap_or_else(|e| die(format!("{}: {e}", p.display())))).collect()
}

fn replay(dir: &Path, geom: &Geometry, temp_c: f64, surface_mm: Option<f64>, emits: &[Emit], old: &[Det], delay_prior: f64) -> Replay {
    let c = sound_speed_mm_per_us(temp_c);
    let raw = std::fs::read(dir.join("audio.pac")).unwrap_or_else(|e| die(format!("audio.pac: {e}")));
    let mut audio: Option<Audio> = None;
    // (emit index, early pass done)
    let mut pending: Vec<(usize, bool)> = (0..emits.len()).map(|i| (i, false)).collect();
    // Early outcomes by emit index (None: no complete call in the short window).
    let mut early: BTreeMap<usize, Option<CallOutcome>> = BTreeMap::new();
    let mut early_wait_ms: Vec<f64> = Vec::new();
    // Per final detection: (emit id, None = no early pass ran, Some(None) = the
    // short window held no complete call, Some(Some((agree, snr diff)))).
    let mut checks: Vec<(u64, Option<Option<(bool, f64)>>)> = Vec::new();
    let mut dets: Vec<Det> = Vec::new();
    let mut sol: Option<Solution> = None;
    let mut last_solve_n = 0usize;
    let mut planner = FftPlanner::new();
    let mut b: &[u8] = &raw;
    let mut unsynced = 0usize;
    let mut packets = 0usize;
    let fallback: BTreeMap<u64, f64> = old.iter().map(|d| (d.emit_id, d.start_frame)).collect();
    #[allow(clippy::too_many_arguments)]
    let process = |a: &Audio,
                   pending: &mut Vec<(usize, bool)>,
                   dets: &mut Vec<Det>,
                   sol: &mut Option<Solution>,
                   last_solve_n: &mut usize,
                   planner: &mut FftPlanner<f64>,
                   flush: bool,
                   early: &mut BTreeMap<usize, Option<CallOutcome>>,
                   early_wait_ms: &mut Vec<f64>,
                   checks: &mut Vec<(u64, Option<Option<(bool, f64)>>)>| {
        let mut keep = Vec::new();
        for &(ei, early_done) in pending.iter() {
            let e = &emits[ei];
            let dur = e.call.duration();
            let rate = a.tb.nominal_rate;
            let synced = a.tb.ready() && a.tb.synced;
            let (f0, f1) = if synced {
                let (t0, t1) = session::search_window_us(e.server_us, &e.call, true);
                (a.tb.us_to_frame(t0), a.tb.us_to_frame(t1))
            } else if let Some(&sf) = fallback.get(&e.id) {
                // Unsynced stream: centre the window on the old detection.
                (sf - 0.25 * rate, sf + (0.35 + dur) * rate)
            } else {
                keep.push((ei, early_done));
                continue;
            };
            let (f0, f1) = (f0.max(0.0) as u64, f1.max(0.0) as u64);
            if f1 > a.end && !flush {
                // The early pass, as the server runs it once the short window is covered.
                if synced && !early_done {
                    let (t0, t1) = session::search_window_us(e.server_us, &e.call, false);
                    let (g0, g1) = (a.tb.us_to_frame(t0).max(0.0) as u64, a.tb.us_to_frame(t1).max(0.0) as u64);
                    if g1 <= a.end {
                        let model = session::array_model(geom, c, sol.as_ref());
                        let g0 = g0.max(a.base);
                        let out = a.window(g0, g1).and_then(|(chans, gap)| session::process_call(planner, &chans, g0 as f64, rate, &e.call, &model, surface_mm, gap));
                        let skip = session::needs_wide_window(out.as_ref(), g0 as f64, (g1 - g0) as usize, rate, &e.call, session::CALL_TAIL_S);
                        if let Some(o) = out.as_ref().filter(|_| !skip) {
                            early_wait_ms.push((t1 - (a.tb.frame_to_us(o.start_frame) + dur * 1e6)) / 1000.0);
                        }
                        early.insert(ei, if skip { None } else { out });
                        keep.push((ei, true));
                        continue;
                    }
                }
                keep.push((ei, early_done));
                continue;
            }
            let model = session::array_model(geom, c, sol.as_ref());
            let t = std::time::Instant::now();
            let out: Option<CallOutcome> = a.window(f0.max(a.base), f1.min(a.end)).and_then(|(chans, gap)| session::process_call(planner, &chans, f0.max(a.base) as f64, rate, &e.call, &model, surface_mm, gap));
            let ms = t.elapsed().as_secs_f64() * 1e3;
            let mut d = Det {
                id: dets.len(),
                emit_id: e.id,
                emit_us: e.server_us,
                ok: false,
                reject: Some("no device audio covers this call".into()),
                start_frame: 0.0,
                stream: a.stream,
                snr_db: 0.0,
                arrivals: None,
                direction: None,
                calibrated: model.calibrated,
                guard_weight: 1.0,
                proc_ms: Some(ms),
            };
            // Early against final, before the session's duplicate check (as on the server).
            let same = |x: &Option<CallOutcome>| -> Option<(bool, f64)> {
                let (x, y) = (x.as_ref()?, out.as_ref()?);
                let agree = x.ok == y.ok && x.reject == y.reject && json_of(&x.arrivals) == json_of(&y.arrivals) && json_of(&x.direction) == json_of(&y.direction);
                Some((agree, x.snr_db - y.snr_db))
            };
            checks.push((e.id, early.get(&ei).map(same)));
            if let Some(o) = out {
                d.ok = o.ok;
                d.reject = o.reject;
                d.start_frame = o.start_frame;
                d.snr_db = o.snr_db;
                d.arrivals = o.arrivals;
                d.direction = o.direction;
                d.guard_weight = o.guard_weight;
            }
            if d.ok && dets.iter().any(|o| o.ok && (o.start_frame - d.start_frame).abs() < 2400.0) {
                d.ok = false;
                d.reject = Some("duplicate of an earlier call".into());
            }
            dets.push(d);
            let n_ok = dets.iter().filter(|d| d.ok).count();
            if n_ok >= MIN_SOLVE_CALLS && n_ok >= *last_solve_n + SOLVE_EVERY {
                let acc = accepted(dets);
                *last_solve_n = acc.len();
                let cfg = solver_cfg(c, delay_prior);
                if let (Ok(s), _) = session::solve(geom, &obs_of(&acc), &cfg, false) {
                    *sol = Some(s);
                }
            }
        }
        *pending = keep;
    };
    while !b.is_empty() {
        let (p, used) = match pacal_proto::packet::parse(b) {
            Ok(x) => x,
            Err(e) => {
                eprintln!("audio.pac: stopping at a bad packet after {packets} packets: {e:?}");
                break;
            }
        };
        b = &b[used..];
        packets += 1;
        let h = &p.header;
        let a = audio.get_or_insert_with(|| Audio { base: h.first_frame, end: h.first_frame, buf: Vec::new(), gaps: Vec::new(), tb: TimeBase::new(h.sample_rate as f64, true), stream: (h.boot_id, h.epoch) });
        if (h.boot_id, h.epoch) != a.stream {
            die("the session spans several capture epochs; not supported by this tool yet");
        }
        if h.first_frame < a.end {
            continue;
        }
        if h.first_frame > a.end {
            a.gaps.push((a.end, h.first_frame));
            a.buf.extend(std::iter::repeat(0i16).take((h.first_frame - a.end) as usize * CHANNELS));
        }
        a.buf.extend_from_slice(&p.samples);
        a.end = h.first_frame + h.frames as u64;
        if h.synced() && h.unix_us > 0 {
            a.tb.add(a.end, h.unix_us as f64);
        } else {
            unsynced += 1;
        }
        process(a, &mut pending, &mut dets, &mut sol, &mut last_solve_n, &mut planner, false, &mut early, &mut early_wait_ms, &mut checks);
    }
    let Some(a) = audio else { die("no audio packets") };
    if unsynced > 0 {
        eprintln!("note: {unsynced} packets without SNTP time; their calls use windows around the old detections");
    }
    process(&a, &mut pending, &mut dets, &mut sol, &mut last_solve_n, &mut planner, true, &mut early, &mut early_wait_ms, &mut checks);
    // Final solve with the split-half check, then every direction re-estimated
    // with the final model (as the server does after each solve; the live
    // directions in `dets` are kept as shown on the phone).
    let acc = accepted(&dets);
    let cfg = solver_cfg(c, delay_prior);
    let (s, split) = session::solve(geom, &obs_of(&acc), &cfg, true);
    let sol = s.unwrap_or_else(|e| die(format!("final solve: {e}")));
    let model = session::array_model(geom, c, Some(&sol));
    let final_dirs: Vec<(usize, DirectionEstimate)> = dets.iter().filter_map(|d| d.arrivals.as_ref().map(|a| (d.id, direction::estimate(&model, a)))).collect();
    let mut final_dets = dets.clone();
    for (id, dir) in final_dirs {
        final_dets[id].direction = Some(dir);
    }
    let calls: Vec<(&Arrivals, &DirectionEstimate)> = final_dets.iter().filter(|d| d.ok).filter_map(|d| Some((d.arrivals.as_ref()?, d.direction.as_ref()?))).collect();
    let all: Vec<&Arrivals> = final_dets.iter().filter_map(|d| d.arrivals.as_ref()).collect();
    let mut cov = session::assess_coverage(geom, c, &calls, &all, Some(&sol));
    if let Some(e) = emits.first() {
        session::add_call_check(&mut cov, &e.call);
    }
    let mut ec = EarlyCheck { calls: checks.len(), ..Default::default() };
    let mut snr = Vec::new();
    for (id, ch) in &checks {
        match ch {
            Some(Some((agree, ds))) => {
                ec.early += 1;
                if *agree {
                    ec.agree += 1;
                } else {
                    ec.differ.push(*id);
                }
                snr.push(*ds);
            }
            Some(None) => ec.wide_only += 1,
            None => {}
        }
    }
    if !snr.is_empty() {
        ec.snr_diff_db = Some((median(&snr), snr.iter().cloned().fold(f64::INFINITY, f64::min), snr.iter().cloned().fold(f64::NEG_INFINITY, f64::max)));
    }
    if !early_wait_ms.is_empty() {
        ec.short_end_after_call_ms = Some(median(&early_wait_ms));
    }
    eprintln!(
        "early pass (short window): {} of {} calls had an early result, {} agreed with the final pass (decision, arrivals, direction){}; {} needed the wide window; SNR early - final median {:.1} dB; short window closes {:.0} ms after the call ends (median)",
        ec.early,
        ec.calls,
        ec.agree,
        if ec.differ.is_empty() { String::new() } else { format!(", differed: emits {:?}", ec.differ) },
        ec.wide_only,
        ec.snr_diff_db.map_or(f64::NAN, |x| x.0),
        ec.short_end_after_call_ms.unwrap_or(f64::NAN)
    );
    Replay { dets, sol, split, cov, model, early: ec }
}

/// JSON of a value, for comparing results field by field.
fn json_of<T: Serialize>(v: &T) -> Option<Value> {
    serde_json::to_value(v).ok()
}

fn f(x: f64, p: usize) -> String {
    if x.is_finite() {
        format!("{x:.p$}")
    } else {
        "-".into()
    }
}
fn fo(x: Option<f64>, p: usize) -> String {
    x.map(|v| f(v, p)).unwrap_or_else(|| "-".into())
}

fn report_md(id: &str, label: &str, old: &Summary, new: &Summary, runs: &[PriorRun], surface: Option<f64>, delay_prior: f64) -> String {
    let mut s = String::new();
    let _ = writeln!(s, "# Reprocessing {id}{}\n", if label.is_empty() { String::new() } else { format!(" ({label})") });
    let _ = writeln!(s, "Surface option for the replay: {}. Solver delay prior: {delay_prior} us.\n", surface.map(|h| format!("{h:.0} mm")).unwrap_or_else(|| "none (40 cm or more)".into()));
    let _ = writeln!(s, "| | old (live server) | new (this code) |\n|---|---|---|");
    let rows: Vec<(&str, String, String)> = vec![
        ("emits / detections", format!("{} / {}", old.emits, old.detections), format!("{} / {}", new.emits, new.detections)),
        ("accepted / rejected", format!("{} / {}", old.accepted, old.rejected), format!("{} / {}", new.accepted, new.rejected)),
        ("reject reasons", reasons(&old.reject_reasons), reasons(&new.reject_reasons)),
        ("calls used by the solver", old.calls_used.to_string(), new.calls_used.to_string()),
        ("per-call RMS median / p90, us", format!("{} / {}", f(old.call_rms_median_us, 2), f(old.call_rms_p90_us, 1)), format!("{} / {}", f(new.call_rms_median_us, 2), f(new.call_rms_p90_us, 1))),
        ("calls with RMS > 10 us", format!("{} ({:.0}%)", old.calls_rms_over_10us, 100.0 * old.frac_rms_over_10us), format!("{} ({:.0}%)", new.calls_rms_over_10us, 100.0 * new.frac_rms_over_10us)),
        ("outlier arrivals", format!("{:.1}%", 100.0 * old.outlier_fraction), format!("{:.1}%", 100.0 * new.outlier_fraction)),
        ("solver sigma / inlier RMS, us", format!("{} / {}", f(old.sigma_us, 2), f(old.rms_us, 2)), format!("{} / {}", f(new.sigma_us, 2), f(new.rms_us, 2))),
        ("stated max sigma, mm / us", format!("{} / {}", f(old.max_sigma_pos_mm, 3), f(old.max_sigma_delay_us, 2)), format!("{} / {}", f(new.max_sigma_pos_mm, 3), f(new.max_sigma_delay_us, 2))),
        ("split-half, mm / us", format!("{} / {}", fo(old.split_half_pos_mm, 3), fo(old.split_half_delay_us, 2)), format!("{} / {}", fo(new.split_half_pos_mm, 3), fo(new.split_half_delay_us, 2))),
        ("reflections metric (median gating shift), us", f(old.gating_shift_median_us, 2), f(new.gating_shift_median_us, 2)),
        ("low-minus-high port gating shift, median abs, us", f(old.layer_shift_median_us, 2), f(new.layer_shift_median_us, 2)),
        ("surface echo under the ports: median amplitude at median height (calls)", "-".into(), format!("{} at {} mm ({})", f(new.surface_echo_median, 2), f(new.surface_echo_h_mm, 0), new.surface_echo_calls)),
        ("reflections check", old.reflections_check.clone(), new.reflections_check.clone()),
        ("verdict", old.verdict.clone(), new.verdict.clone()),
        ("live direction vs solved source: median / p90, deg", format!("{} / {}", f(old.live_err_median_deg, 2), f(old.live_err_p90_deg, 1)), format!("{} / {}", f(new.live_err_median_deg, 2), f(new.live_err_p90_deg, 1))),
        ("live direction > 10 deg off", old.live_err_over_10deg.to_string(), new.live_err_over_10deg.to_string()),
        ("live direction below the horizon", old.live_below_horizon.to_string(), new.live_below_horizon.to_string()),
        ("live cone95 median, deg (calls RMS <= 10 / > 10 us)", format!("{} ({} / {})", f(old.live_cone95_median_deg, 2), f(old.live_cone95_median_good_deg, 2), f(old.live_cone95_median_bad_deg, 2)), format!("{} ({} / {})", f(new.live_cone95_median_deg, 2), f(new.live_cone95_median_good_deg, 2), f(new.live_cone95_median_bad_deg, 2))),
        ("live direction error on calls RMS > 10 us, median deg", f(old.live_err_median_bad_deg, 1), f(new.live_err_median_bad_deg, 1)),
        ("solved source inside live cone95", format!("{:.0}%", 100.0 * old.live_cone95_covers), format!("{:.0}%", 100.0 * new.live_cone95_covers)),
        ("channels re-picked / dropped by geometry", "-".into(), format!("{} / {}", new.channels_repicked, new.channels_dropped)),
        ("processing per call median / p90 / max, ms", "-".into(), format!("{} / {} / {}", fo(new.proc_ms_median, 0), fo(new.proc_ms_p90, 0), fo(new.proc_ms_max, 0))),
    ];
    for (k, a, b) in rows {
        let _ = writeln!(s, "| {k} | {a} | {b} |");
    }
    let _ = writeln!(s, "\nFailed checks (new): {}\n", if new.failed_checks.is_empty() { "none".into() } else { new.failed_checks.join("; ") });
    let _ = writeln!(s, "## Corrections per station (old -> new)\n");
    let _ = writeln!(s, "| station | port | dx mm | dy mm | dz mm | sigma xyz mm | delay us | sigma us | corr(z, delay) |\n|---|---|---|---|---|---|---|---|---|");
    for (o, n) in old.stations.iter().zip(&new.stations) {
        let _ = writeln!(
            s,
            "| {} | {} | {:+.2} -> {:+.2} | {:+.2} -> {:+.2} | {:+.2} -> {:+.2} | {:.2},{:.2},{:.2} -> {:.2},{:.2},{:.2} | {:+.2} -> {:+.2} | {:.2} -> {:.2} | {:+.2} |",
            n.station, n.port, o.delta_mm[0], n.delta_mm[0], o.delta_mm[1], n.delta_mm[1], o.delta_mm[2], n.delta_mm[2], o.sigma_mm[0], o.sigma_mm[1], o.sigma_mm[2], n.sigma_mm[0], n.sigma_mm[1], n.sigma_mm[2], o.delay_us, n.delay_us, o.sigma_delay_us, n.sigma_delay_us, n.corr_z_delay
        );
    }
    if !runs.is_empty() {
        let _ = writeln!(s, "\n## Delay prior study (same calls, solver sigma_delay_prior_us varied; 0 = delays fixed)\n");
        let _ = writeln!(s, "| picks | prior us | calls used | sigma / RMS us | outliers | split-half mm / us | max sigma pos / z mm, delay us | mean abs corr(z, delay) |\n|---|---|---|---|---|---|---|---|");
        for r in runs {
            let _ = writeln!(
                s,
                "| {} | {} | {} | {} / {} | {:.1}% | {} / {} | {} / {}, {} | {} |",
                r.picks,
                r.prior_us,
                r.calls_used,
                f(r.sigma_us, 2),
                f(r.rms_us, 2),
                100.0 * r.outlier_fraction,
                fo(r.split_half_pos_mm, 3),
                fo(r.split_half_delay_us, 2),
                f(r.max_sigma_pos_mm, 3),
                f(r.max_sigma_z_mm, 3),
                f(r.max_sigma_delay_us, 2),
                f(r.mean_abs_corr_z_delay, 2)
            );
        }
    }
    s
}

fn reasons(m: &BTreeMap<String, usize>) -> String {
    if m.is_empty() {
        return "-".into();
    }
    m.iter().map(|(k, v)| format!("{v}x {k}")).collect::<Vec<_>>().join("; ")
}

fn run_session(args: &[String]) {
    let dir = PathBuf::from(&args[0]);
    let mut out: Option<PathBuf> = None;
    let mut surface_arg: Option<Option<f64>> = None;
    let mut priors: Vec<f64> = vec![25.0, 5.0, 2.0, 1.0, 0.0];
    let mut label = String::new();
    let mut label_model: Option<PathBuf> = None;
    let mut delay_prior = session::DELAY_PRIOR_US;
    let mut i = 1;
    while i < args.len() {
        let v = args.get(i + 1).cloned().unwrap_or_default();
        match args[i].as_str() {
            "--out" => out = Some(PathBuf::from(v)),
            "--surface-mm" => surface_arg = Some(if v == "none" { None } else { Some(v.parse().unwrap_or_else(|_| die("--surface-mm MM|none"))) }),
            "--priors" => priors = if v == "none" { vec![] } else { v.split(',').map(|x| x.parse().unwrap_or_else(|_| die("--priors a,b,c"))).collect() },
            "--label" => label = v,
            "--label-model" => label_model = Some(PathBuf::from(v)),
            "--delay-prior" => delay_prior = v.parse().unwrap_or_else(|_| die("--delay-prior US")),
            "--range-prior" => {
                let x: Vec<f64> = v.split(',').map(|x| x.parse().unwrap_or_else(|_| die("--range-prior MM[,LNSD]"))).collect();
                let _ = RANGE_PRIOR.set((x[0], x.get(1).copied().unwrap_or(1.5)));
            }
            o => die(format!("unknown option {o}")),
        }
        i += 2;
    }
    let meta: Value = serde_json::from_slice(&std::fs::read(dir.join("meta.json")).unwrap_or_else(|e| die(format!("meta.json: {e}")))).unwrap_or_else(|e| die(e));
    let id = meta["id"].as_str().unwrap_or("session").to_string();
    let temp_c = meta["temp_c"].as_f64().unwrap_or(20.0);
    let surface = surface_arg.unwrap_or_else(|| meta["surface_mm"].as_f64());
    let out = out.unwrap_or_else(|| PathBuf::from(format!("reprocess-{id}")));
    std::fs::create_dir_all(&out).unwrap_or_else(|e| die(format!("{}: {e}", out.display())));
    let geom = Geometry::nominal();
    let c = sound_speed_mm_per_us(temp_c);
    let emits: Vec<Emit> = read_jsonl(&dir.join("events.jsonl"));
    let old: Vec<Det> = read_jsonl(&dir.join("detections.jsonl"));
    let old_result: CalibrationResult = serde_json::from_slice(&std::fs::read(dir.join("result.json")).unwrap_or_else(|e| die(format!("result.json: {e}")))).unwrap_or_else(|e| die(format!("result.json: {e}")));
    let old_json: Value = serde_json::from_slice(&std::fs::read(dir.join("result.json")).unwrap()).unwrap();
    let old_split = old_json.get("split_half").and_then(|v| Some((v["pos_rms_mm"].as_f64()?, v["delay_rms_us"].as_f64()?)));
    let t = std::time::Instant::now();
    let r = replay(&dir, &geom, temp_c, surface, &emits, &old, delay_prior);
    eprintln!("{id}: replayed {} calls in {:.1} s", r.dets.len(), t.elapsed().as_secs_f64());
    let old_sum = summarize(emits.len(), &old, &old_result.solution, &old_result.coverage, old_split, &geom);
    let new_sum = summarize(emits.len(), &r.dets, &r.sol, &r.cov, r.split, &geom);
    let old_acc = accepted(&old);
    let new_acc = accepted(&r.dets);
    let runs = prior_runs(&geom, c, &priors, &[("old", old_acc), ("new", new_acc)]);
    // Files.
    let mut jl = String::new();
    for d in &r.dets {
        jl.push_str(&serde_json::to_string(d).unwrap());
        jl.push('\n');
    }
    std::fs::write(out.join("detections.jsonl"), jl).unwrap();
    let result = session::calibration_result(&id, "reprocessed".into(), temp_c, r.dets.iter().filter(|d| d.ok).count(), &r.sol, &r.cov, r.split);
    let mut v = serde_json::to_value(&result).unwrap();
    if let Some((p, d)) = r.split {
        v["split_half"] = json!({"pos_rms_mm": p, "delay_rms_us": d});
    }
    std::fs::write(out.join("result.json"), serde_json::to_vec_pretty(&v).unwrap()).unwrap();
    std::fs::write(out.join("result.csv"), to_csv(&result)).unwrap();
    if r.dets.iter().any(|d| d.arrivals.as_ref().is_some_and(|a| a.diag.is_some())) {
        let lm = label_model.map(|f| {
            let res: CalibrationResult = serde_json::from_slice(&std::fs::read(&f).unwrap_or_else(|e| die(format!("{}: {e}", f.display())))).unwrap_or_else(|e| die(e));
            session::array_model(&geom, c, Some(&res.solution))
        });
        std::fs::write(out.join("pick-features.csv"), pick_features(&r, lm.as_ref())).unwrap();
    }
    let report = json!({"session": id, "label": label, "delay_prior_us": delay_prior, "surface_mm": surface, "old": old_sum, "new": new_sum, "priors": runs, "model_sigma_us": r.model.model_sigma_us, "early": r.early});
    std::fs::write(out.join("report.json"), serde_json::to_vec_pretty(&report).unwrap()).unwrap();
    let md = report_md(&id, &label, &old_sum, &new_sum, &runs, surface, delay_prior);
    std::fs::write(out.join("report.md"), &md).unwrap();
    println!("{md}");
    eprintln!("wrote {}", out.display());
}

/// One row per (call, channel) with the pre-validation pick features
/// (PACAL_PICK_DIAG=1) and a label from the final solved model: the pick's
/// residual about the source most channels agree with (robust fit).
fn pick_features(r: &Replay, label_model: Option<&ArrayModel>) -> String {
    let mut s = String::from("call,emit_id,ch,ok,calibrated,pre_valid,label_resid_us,label,live_geo_resid_us,live_geo_inlier,height_db,local_max_ratio_db,earlier_ratio_db,band_level_db,sub0_us,sub1_us,sub2_us,sub3_us,subband_spread_us,coherence,final_valid,repicked,dropped,final_resid_us,diag_ms,reject\n");
    let m = label_model.unwrap_or(&r.model);
    for d in &r.dets {
        let Some(a) = &d.arrivals else { continue };
        let Some(g) = &a.diag else { continue };
        let var = [m.model_sigma_us.powi(2) + 0.04; CHANNELS];
        let thr = [15.0f64.max(5.0 * var[0].sqrt()); CHANNELS];
        let lab = pacal_core::geofit::robust_fit(m, &g.pre_a_us, &var, &g.pre_valid, &thr);
        let fin = a.valid.iter().filter(|&&v| v).count().ge(&4).then(|| pacal_core::geofit::robust_fit(m, &a.a_us, &var, &a.valid, &thr)).flatten();
        for c in 0..CHANNELS {
            if !g.pre_valid[c] && !a.valid[c] {
                continue;
            }
            let lr = lab.as_ref().map(|f| f.resid_us[c]);
            let label = match lr {
                Some(x) if x.abs() > 20.0 => "1",
                Some(x) if x.abs() < 6.0 => "0",
                Some(_) => "amb",
                None => "nofit",
            };
            let _ = writeln!(
                s,
                "{},{},{},{},{},{},{},{},{:.2},{},{:.2},{:.2},{:.2},{:.2},{:.2},{:.2},{:.2},{:.2},{:.2},{:.3},{},{},{},{},{:.2},\"{}\"",
                d.id,
                d.emit_id,
                c,
                d.ok as u8,
                d.calibrated as u8,
                g.pre_valid[c] as u8,
                lr.map(|x| format!("{x:.2}")).unwrap_or_default(),
                label,
                g.geo_resid_us[c],
                g.geo_inlier[c] as u8,
                g.height_db[c],
                g.local_max_ratio_db[c],
                g.earlier_ratio_db[c],
                g.band_level_db[c],
                g.subband_us[c][0],
                g.subband_us[c][1],
                g.subband_us[c][2],
                g.subband_us[c][3],
                g.subband_spread_us[c],
                g.coherence[c],
                a.valid[c] as u8,
                a.repicked[c] as u8,
                a.dropped[c] as u8,
                fin.as_ref().filter(|_| a.valid[c]).map(|f| format!("{:.2}", f.resid_us[c])).unwrap_or_default(),
                g.ms,
                d.reject.clone().unwrap_or_default().replace('"', "'")
            );
        }
    }
    s
}

fn cross(dirs: &[String]) {
    let reps: Vec<Value> = dirs.iter().map(|d| serde_json::from_slice(&std::fs::read(Path::new(d).join("report.json")).unwrap_or_else(|e| die(format!("{d}: {e}")))).unwrap()).collect();
    let name = |r: &Value| format!("{}{}", r["session"].as_str().unwrap_or("?"), r["label"].as_str().filter(|l| !l.is_empty()).map(|l| format!(" ({l})")).unwrap_or_default());
    let runs: Vec<Vec<PriorRun>> = reps.iter().map(|r| serde_json::from_value(r["priors"].clone()).unwrap_or_default()).collect();
    let mut s = String::new();
    let _ = writeln!(s, "# Cross-session consistency\n");
    for (i, r) in reps.iter().enumerate() {
        let _ = writeln!(s, "- S{}: {}", i + 1, name(r));
    }
    let _ = writeln!(s, "\nPer pair of sessions: RMS over the 8 stations of the correction difference (horizontal = |(dx, dy)|, z, 3-D) and of the delay difference; r and slope of the regression of delta-delay on delta-z across stations (the z <-> delay degeneracy).\n");
    let _ = writeln!(s, "| picks | delay prior us | pair | horizontal mm | z mm | 3-D mm | delay us | r(dz, dd) | slope us/mm |\n|---|---|---|---|---|---|---|---|---|");
    let mut keys: Vec<(String, f64)> = Vec::new();
    for r in &runs[0] {
        keys.push((r.picks.clone(), r.prior_us));
    }
    let mut summary: Vec<(String, f64, f64, f64, f64)> = Vec::new();
    for (picks, prior) in &keys {
        let get = |i: usize| runs[i].iter().find(|r| &r.picks == picks && r.prior_us == *prior && r.ok);
        let (mut hh, mut zz, mut dd) = (vec![], vec![], vec![]);
        for i in 0..reps.len() {
            for j in i + 1..reps.len() {
                let (Some(a), Some(b)) = (get(i), get(j)) else { continue };
                let (mut h2, mut z2, mut d2) = (0.0, 0.0, 0.0);
                let (mut xs, mut ys) = (vec![], vec![]);
                for (sa, sb) in a.stations.iter().zip(&b.stations) {
                    let dx = sa.delta_mm[0] - sb.delta_mm[0];
                    let dy = sa.delta_mm[1] - sb.delta_mm[1];
                    let dz = sa.delta_mm[2] - sb.delta_mm[2];
                    let ddl = sa.delay_us - sb.delay_us;
                    h2 += dx * dx + dy * dy;
                    z2 += dz * dz;
                    d2 += ddl * ddl;
                    xs.push(dz);
                    ys.push(ddl);
                }
                let n = a.stations.len().max(1) as f64;
                let (mx, my) = (xs.iter().sum::<f64>() / n, ys.iter().sum::<f64>() / n);
                let sxy: f64 = xs.iter().zip(&ys).map(|(x, y)| (x - mx) * (y - my)).sum();
                let sxx: f64 = xs.iter().map(|x| (x - mx).powi(2)).sum();
                let syy: f64 = ys.iter().map(|y| (y - my).powi(2)).sum();
                let rr = sxy / (sxx * syy).sqrt().max(1e-12);
                let slope = sxy / sxx.max(1e-12);
                let (h, z, d) = ((h2 / n).sqrt(), (z2 / n).sqrt(), (d2 / n).sqrt());
                hh.push(h);
                zz.push(z);
                dd.push(d);
                let _ = writeln!(s, "| {picks} | {prior} | S{}-S{} | {h:.2} | {z:.2} | {:.2} | {d:.2} | {rr:+.2} | {slope:+.2} |", i + 1, j + 1, ((h2 + z2) / n).sqrt());
            }
        }
        let m = |v: &Vec<f64>| v.iter().sum::<f64>() / v.len().max(1) as f64;
        summary.push((picks.clone(), *prior, m(&hh), m(&zz), m(&dd)));
    }
    let _ = writeln!(s, "\n## Mean over session pairs\n\n| picks | delay prior us | horizontal mm | z mm | delay us |\n|---|---|---|---|---|");
    for (p, pr, h, z, d) in &summary {
        let _ = writeln!(s, "| {p} | {pr} | {h:.2} | {z:.2} | {d:.2} |");
    }
    let _ = writeln!(s, "\n## Per run\n\n| session | picks | delay prior us | sigma / RMS us | outliers | split-half mm / us | max sigma z mm | mean abs corr(z, delay) |\n|---|---|---|---|---|---|---|---|");
    for (i, rs) in runs.iter().enumerate() {
        for r in rs {
            let _ = writeln!(
                s,
                "| S{} | {} | {} | {} / {} | {:.1}% | {} / {} | {} | {} |",
                i + 1,
                r.picks,
                r.prior_us,
                f(r.sigma_us, 2),
                f(r.rms_us, 2),
                100.0 * r.outlier_fraction,
                fo(r.split_half_pos_mm, 3),
                fo(r.split_half_delay_us, 2),
                f(r.max_sigma_z_mm, 3),
                f(r.mean_abs_corr_z_delay, 2)
            );
        }
    }
    // Default-prior per-station differences, old vs new picking.
    let _ = writeln!(s, "\n## Per-station corrections at the default prior (25 us)\n");
    for picks in ["old", "new"] {
        let _ = writeln!(s, "\n{picks} picks: station: dx, dy, dz mm / delay us per session\n");
        let _ = writeln!(s, "| station | {} |\n|---|{}", (1..=reps.len()).map(|i| format!("S{i}")).collect::<Vec<_>>().join(" | "), "---|".repeat(reps.len()));
        for st in 0..CHANNELS {
            let mut row = Vec::new();
            for rs in &runs {
                match rs.iter().find(|r| r.picks == picks && r.prior_us == 25.0 && r.ok).and_then(|r| r.stations.get(st)) {
                    Some(m) => row.push(format!("{:+.2}, {:+.2}, {:+.2} / {:+.1}", m.delta_mm[0], m.delta_mm[1], m.delta_mm[2], m.delay_us)),
                    None => row.push("-".into()),
                }
            }
            let stn = runs[0].iter().find(|r| r.ok).and_then(|r| r.stations.get(st)).map(|m| format!("{} ({})", m.station, m.port)).unwrap_or_default();
            let _ = writeln!(s, "| {stn} | {} |", row.join(" | "));
        }
    }
    println!("{s}");
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        None | Some("-h") | Some("--help") => {
            eprintln!("usage: pacal-reprocess <session-dir> [--out DIR] [--surface-mm MM|none] [--priors 25,5,2,1,0|none] [--label NAME] [--label-model result.json] [--delay-prior US] [--range-prior MM[,LNSD]]\n       pacal-reprocess cross <out-dir> <out-dir> [...]");
            std::process::exit(2);
        }
        Some("cross") => cross(&args[1..]),
        Some(_) => run_session(&args),
    }
}
