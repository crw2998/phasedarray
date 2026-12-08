//! One calibration session's processing, shared by the live server
//! (`server/src/state.rs`) and offline reprocessing (`pacal-reprocess`):
//! the array model in use, per-call detection + arrivals + direction with the
//! accept/reject rules, solver observations, the (final) solve with its
//! split-half check, and the coverage assessment.

use crate::coverage::{self, Check, Coverage, CoverageConfig};
use crate::direction::{self, ArrayModel, DirectionEstimate};
use crate::dsp::median;
use crate::geometry::Geometry;
use crate::pipeline;
use crate::report::CalibrationResult;
use crate::signals::CallSpec;
use crate::solver::{self, CallObs, Solution, SolveError, SolverConfig};
use crate::tdoa::{self, Arrivals};
use pacal_proto::CHANNELS;
use rustfft::FftPlanner;
use serde::{Deserialize, Serialize};

/// Re-solve after this many new accepted calls.
pub const SOLVE_EVERY: usize = 5;
pub const MIN_SOLVE_CALLS: usize = 12;
/// Model timing sigma before calibration (CAD tolerance), us.
pub const UNCALIBRATED_MODEL_SIGMA_US: f64 = 4.0;
/// Floor of the model sigma after calibration (unmodelled effects), us.
pub const CALIBRATED_MODEL_SIGMA_FLOOR_US: f64 = 0.5;
/// Prior sigma of the channel delays in session solves, us. All channels
/// share one PDM clock and identical decimation, so real inter-channel
/// delays are small (mic-to-mic group delay differences). A loose prior
/// (the solver's generic 25 us) lets the delays trade against the ports'
/// heights (z <-> delay degeneracy with sources above the array: a port
/// 1 mm higher looks like a channel ~2 us later): on three real sessions,
/// 2 us left the fit RMS unchanged, halved the split-half differences and
/// kept the intermediate models (live directions) honest.
pub const DELAY_PRIOR_US: f64 = 2.0;

// ------------------------------------------------------------- search window
//
// Each call (and each Returns probe) is searched for in a window of the
// stream around the emission time the phone reported. The window used to be
// fixed at -0.15 .. +0.45 s + the call, so a result could not appear before
// the stream covered emission + 0.5 s. Now the first attempt ends where a
// call can still be found complete: the latest plausible arrival
// (`ARRIVAL_LATE_S` after the reported emission, plus `PROPAGATION_MAX_S`),
// the call itself and `WINDOW_PAD_S` of audio after it. Arrival minus
// reported emission measured -45..+32 ms on the three hardware sessions of
// 2 Dec (phone output latency and clock-sync error; per session -40, -4 and
// +11 ms median), +20..+66 ms in the simulator. If that first window finds no
// call, or a call ending too close to its end (`needs_wide_window`), the call
// is searched again in the old wide window once the stream covers it, so a
// phone with an unusual latency still gets its calls detected, only later.

/// The call may reach the array this much before its reported emission, s.
pub const WINDOW_BEFORE_S: f64 = 0.15;
/// Latest arrival after the reported emission the first window allows for, s.
pub const ARRIVAL_LATE_S: f64 = 0.10;
/// Longest propagation path allowed for (3.4 m at 343 m/s), s.
pub const PROPAGATION_MAX_S: f64 = 0.010;
/// Audio kept after the latest possible call end in the first window, s.
pub const WINDOW_PAD_S: f64 = 0.020;
/// The wide (fallback) window's end after the reported emission, plus the call, s.
pub const WIDE_WINDOW_AFTER_S: f64 = 0.45;
/// Audio a calibration call needs after its end inside the window (the GCC
/// segment's margin, `pipeline::SEGMENT_MARGIN_S`, plus slack), s.
pub const CALL_TAIL_S: f64 = 0.008;

/// Seconds after the reported emission at which the first search window ends.
pub fn window_after_s(call: &CallSpec) -> f64 {
    ARRIVAL_LATE_S + PROPAGATION_MAX_S + call.duration() + WINDOW_PAD_S
}

/// Seconds after the reported emission at which the wide window ends.
pub fn wide_window_after_s(call: &CallSpec) -> f64 {
    WIDE_WINDOW_AFTER_S + call.duration()
}

/// Search window (start, end) in the emitter's clock (us) for a call reported
/// at `emit_us`; `wide` selects the fallback window.
pub fn search_window_us(emit_us: f64, call: &CallSpec, wide: bool) -> (f64, f64) {
    let after = if wide { wide_window_after_s(call) } else { window_after_s(call) };
    (emit_us - WINDOW_BEFORE_S * 1e6, emit_us + after * 1e6)
}

/// Whether a call processed in the first window must be searched again in
/// the wide one: no call found there (or the window was too short), or the
/// detected call ends less than `tail_s` before the window's end (it may run
/// past it). `first_frame`/`frames`: the window that was processed.
pub fn needs_wide_window(o: Option<&CallOutcome>, first_frame: f64, frames: usize, fs: f64, call: &CallSpec, tail_s: f64) -> bool {
    match o {
        None => true,
        Some(o) => o.snr_db < pipeline::MIN_SNR_DB || (o.start_frame - first_frame) + (call.duration() + tail_s) * fs > frames as f64,
    }
}

/// Solver settings for a session's solves.
pub fn solver_config(c_mm_per_us: f64) -> SolverConfig {
    SolverConfig { c_mm_per_us, sigma_delay_prior_us: DELAY_PRIOR_US, ..Default::default() }
}

/// A port whose arrivals disagree with the array model in more than this
/// fraction of calls (at least `CHANNEL_CHECK_MIN_CALLS`) fails the "channels" check.
pub const CHANNEL_DROP_LIMIT: f64 = 0.5;
pub const CHANNEL_CHECK_MIN_CALLS: usize = 10;

/// The array model for direction finding and pick validation: the latest
/// solution once it rests on enough calls, else the nominal geometry.
///
/// The model sigma of a calibrated model combines the calibration's own
/// uncertainty with the solver's per-observation scatter (`sigma_us`): a new
/// call's arrivals scatter about the model by that much (diffraction, port
/// response, residual multipath), far more than their pair-closure sigma
/// says, so directions and pick validation must expect it.
pub fn array_model(geom: &Geometry, c_mm_per_us: f64, sol: Option<&Solution>) -> ArrayModel {
    if let Some(sol) = sol {
        if sol.n_calls_used >= MIN_SOLVE_CALLS {
            return ArrayModel {
                pos_mm: std::array::from_fn(|i| sol.mics[i].position_mm),
                delay_us: std::array::from_fn(|i| sol.mics[i].delay_us),
                c_mm_per_us,
                model_sigma_us: calibrated_model_sigma_us(sol.model_sigma_us, sol.sigma_us),
                calibrated: true,
            };
        }
    }
    ArrayModel { pos_mm: std::array::from_fn(|i| geom.mics[i].pos_mm), delay_us: [0.0; CHANNELS], c_mm_per_us, model_sigma_us: UNCALIBRATED_MODEL_SIGMA_US, calibrated: false }
}

/// Model sigma of a calibrated array model (see [`array_model`]) from a
/// solution's `model_sigma_us` and `sigma_us`.
pub fn calibrated_model_sigma_us(model_sigma_us: f64, sigma_us: f64) -> f64 {
    model_sigma_us.hypot(sigma_us).max(CALIBRATED_MODEL_SIGMA_FLOOR_US)
}

/// Everything the per-call processing decides about one call.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CallOutcome {
    pub ok: bool,
    pub reject: Option<String>,
    /// Absolute stream frame at which the call starts.
    pub start_frame: f64,
    pub snr_db: f64,
    /// Matched-filter SNR per channel, dB.
    #[serde(default)]
    pub channel_snr_db: Vec<f64>,
    pub level_dbfs: [f64; CHANNELS],
    pub clipped: [bool; CHANNELS],
    pub arrivals: Option<Arrivals>,
    pub direction: Option<DirectionEstimate>,
    pub calibrated: bool,
    pub guard_weight: f64,
}

/// Detect the call in `chans` (frames from `first_frame`), estimate and
/// validate its arrivals against `model`, estimate its direction, and decide
/// whether it is accepted. `gap`: the window contains an upload gap.
/// `None` if the window is too short to search.
#[allow(clippy::too_many_arguments)]
pub fn process_call(
    planner: &mut FftPlanner<f64>,
    chans: &[Vec<f64>],
    first_frame: f64,
    fs: f64,
    call: &CallSpec,
    model: &ArrayModel,
    surface_mm: Option<f64>,
    gap: bool,
) -> Option<CallOutcome> {
    let an = pipeline::analyze(planner, chans, first_frame, fs, call, model, [false; CHANNELS])?;
    let mut d = CallOutcome {
        ok: false,
        reject: an.reject.clone(),
        start_frame: an.start_frame,
        snr_db: an.snr_db,
        channel_snr_db: an.channel_snr_db.clone(),
        level_dbfs: an.level_dbfs,
        clipped: an.clipped,
        arrivals: None,
        direction: None,
        calibrated: model.calibrated,
        guard_weight: 1.0,
    };
    if gap {
        d.reject.get_or_insert_with(|| "audio gap (device upload overflow) in this call".into());
    }
    if let Some(a) = an.arrivals {
        let dir = direction::estimate(model, &a);
        if let Some(h) = surface_mm {
            d.guard_weight = solver::reflection_guard_weight(h, dir.el_deg, call.band(), model.c_mm_per_us);
        }
        if d.reject.is_none() && dir.ambiguous {
            d.reject = Some("ambiguous direction (strong reflection or noise?)".into());
        }
        d.ok = d.reject.is_none();
        d.direction = Some(dir);
        d.arrivals = Some(a);
    }
    Some(d)
}

/// Solver observations from accepted calls' arrivals, directions (initial
/// source) and reflection-guard weights; weights relative to the median
/// pair-closure noise.
pub fn observations(calls: &[(&Arrivals, &DirectionEstimate, f64)]) -> Vec<CallObs> {
    let sig: Vec<f64> = calls.iter().map(|c| c.0.pair_sigma_us).collect();
    let med = median(&sig).max(0.05);
    calls
        .iter()
        .map(|(a, d, guard)| CallObs { a_us: a.a_us, valid: a.valid, weight: (med / a.pair_sigma_us).powi(2).clamp(0.25, 4.0) * guard, init_source_mm: d.source_mm })
        .collect()
}

/// Solve; with `split`, also solve the odd and even calls separately and
/// return the RMS difference of positions (mm) and delays (us), scaled to
/// the full set's expected error.
pub fn solve(geom: &Geometry, obs: &[CallObs], cfg: &SolverConfig, split: bool) -> (Result<Solution, SolveError>, Option<(f64, f64)>) {
    let sol = if obs.len() >= cfg.min_calls { solver::solve(geom, obs, cfg) } else { Err(SolveError::TooFewCalls(obs.len())) };
    let split = if split && obs.len() >= 2 * cfg.min_calls + 4 {
        let a: Vec<CallObs> = obs.iter().step_by(2).cloned().collect();
        let b: Vec<CallObs> = obs.iter().skip(1).step_by(2).cloned().collect();
        match (solver::solve(geom, &a, cfg), solver::solve(geom, &b, cfg)) {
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
    (sol, split)
}

/// Coverage assessment of the accepted calls. `calls`: (arrivals, direction)
/// of accepted calls in order; `all`: arrivals of every call that got
/// arrivals (for the per-channel check).
pub fn assess_coverage(geom: &Geometry, c_mm_per_us: f64, calls: &[(&Arrivals, &DirectionEstimate)], all: &[&Arrivals], sol: Option<&Solution>) -> Coverage {
    let dirs: Vec<(f64, f64)> = calls.iter().map(|c| (c.1.az_deg, c.1.el_deg)).collect();
    let sources: Vec<[f64; 3]> = calls.iter().map(|c| c.1.source_mm).collect();
    let sigma = sol
        .map(|s| s.sigma_us)
        .unwrap_or_else(|| {
            let v: Vec<f64> = calls.iter().map(|c| c.0.pair_sigma_us).collect();
            median(&v)
        })
        .max(0.5);
    let pred = if sources.len() >= 8 {
        solver::predicted_precision(geom, &sources, sigma, &solver_config(c_mm_per_us)).map(|p| (p.0, p.1))
    } else {
        None
    };
    // Reflections: the coherent surface-echo detector (the gating shift is
    // reported alongside; on real hardware it is dominated by the fixture's
    // own scattering, 2-3 us without any surface close by).
    let mut cov = coverage::assess(&dirs, dirs.last().copied(), pred, sol.map(|s| s.outlier_fraction), None, &CoverageConfig::default());
    let echoes: Vec<(f64, f64)> = calls.iter().filter_map(|c| c.0.surface_echo).collect();
    let shift = (calls.len() >= 8).then(|| median(&calls.iter().map(|c| c.0.gating_shift_us).collect::<Vec<_>>()));
    let extra: Vec<Check> = [coverage::surface_check(&echoes, shift), channel_check(geom, all)].into_iter().flatten().collect();
    if !extra.is_empty() {
        cov.checks.extend(extra);
        coverage::rejudge(&mut cov, &CoverageConfig::default());
    }
    cov
}

/// A narrowband call (the bird-like test calls) cannot calibrate the array:
/// its picks can slip whole carrier cycles and an echo within its 0.5-0.7 ms
/// pulse cannot be gated off, so in simulation the positions come out 1-4 mm
/// wrong with a stated sigma that covers that a third of the time. Such a
/// run gets a failing "call" check (never "good").
pub fn add_call_check(cov: &mut Coverage, call: &CallSpec) {
    if tdoa::is_narrowband(call.band()) {
        cov.checks.push(Check {
            name: "call".into(),
            ok: false,
            detail: format!("{} is a narrowband test call (bird-like), not a calibration call: its directions have wide cones and a solve with it is not trustworthy (1-4 mm off in simulation). Calibrate with a chirp.", call.label()),
        });
        coverage::rejudge(cov, &CoverageConfig::default());
    }
}

/// Per-port share of calls in which the port disagreed with the array model
/// and had no coherent peak where the model puts it (dropped).
pub fn channel_drop_fraction(all: &[&Arrivals]) -> [f64; CHANNELS] {
    let n = all.len().max(1) as f64;
    std::array::from_fn(|c| all.iter().filter(|a| a.dropped[c]).count() as f64 / n)
}

fn channel_check(geom: &Geometry, all: &[&Arrivals]) -> Option<Check> {
    if all.len() < CHANNEL_CHECK_MIN_CALLS {
        return None;
    }
    let frac = channel_drop_fraction(all);
    let bad: Vec<String> = (0..CHANNELS).filter(|&c| frac[c] > CHANNEL_DROP_LIMIT).map(|c| format!("{} ({:.0}%)", geom.mics[c].port, 100.0 * frac[c])).collect();
    let worst = frac.iter().cloned().fold(0.0, f64::max);
    Some(if bad.is_empty() {
        Check { name: "channels".into(), ok: true, detail: format!("every port agrees with the array model (worst: dropped in {:.0}% of calls)", 100.0 * worst) }
    } else {
        Check {
            name: "channels".into(),
            ok: false,
            detail: format!("port {} disagrees with the array model in most calls: check its wiring and the port map (`set portmap`), or that board", bad.join(", ")),
        }
    })
}

/// The exported calibration result (the server adds `split_half` to the JSON).
pub fn calibration_result(session_id: &str, created_utc: String, temp_c: f64, n_calls_detected: usize, sol: &Solution, cov: &Coverage, split: Option<(f64, f64)>) -> CalibrationResult {
    let mut notes = vec![
        "Positions are acoustic port centres in the fixture CAD frame (mm); corrections have no net translation or rotation relative to the CAD nominal (gauge).".to_string(),
        "Delays are per stream channel, zero mean across channels (us); a common delay is unobservable.".to_string(),
        "Uncertainties are 1-sigma statistical (robust Gauss-Newton); see split_half for an empirical check.".to_string(),
    ];
    if let Some((p, d)) = split {
        notes.push(format!("split-half consistency: positions {p:.3} mm RMS, delays {d:.2} us RMS (estimated error of the full solution)"));
    }
    notes.extend(sol.warnings.iter().cloned());
    CalibrationResult {
        format: "pacal-calibration-v1".into(),
        session_id: session_id.into(),
        created_utc,
        temperature_c: temp_c,
        sound_speed_m_s: sol.c_mm_per_us * 1000.0,
        geometry_source: "mechanical/optimized-fixtures-v9 variants/long-05 as-built-microphone-coordinates.csv (da116f5 frame, real boards)".into(),
        frame: "fixture CAD frame, mm; +Z up; azimuth from +X toward +Y".into(),
        gauge: "sum of corrections = 0, net linearised rotation about nominal centroid = 0, mean delay = 0".into(),
        n_calls_detected,
        solution: sol.clone(),
        coverage: cov.clone(),
        notes,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn outcome(start_frame: f64, snr_db: f64) -> CallOutcome {
        CallOutcome {
            ok: snr_db >= pipeline::MIN_SNR_DB,
            reject: None,
            start_frame,
            snr_db,
            channel_snr_db: vec![],
            level_dbfs: [0.0; CHANNELS],
            clipped: [false; CHANNELS],
            arrivals: None,
            direction: None,
            calibrated: false,
            guard_weight: 1.0,
        }
    }

    #[test]
    fn search_window_and_wide_retry() {
        let call = CallSpec::default();
        let fs = 24_000.0;
        let (t0, t1) = search_window_us(1e15, &call, false);
        assert_eq!(t0, 1e15 - 150_000.0);
        // 0.10 + 0.01 + call + 0.02 s: about 0.32 s sooner than the wide window.
        assert!((t1 - 1e15 - (0.13 + call.duration()) * 1e6).abs() < 1e-3, "{}", t1 - 1e15);
        let (_, w1) = search_window_us(1e15, &call, true);
        assert!((w1 - t1 - 0.32e6).abs() < 1.0);
        // The first window holds frames [first, first + n).
        let first = 1000.0;
        let n = ((t1 - t0) * 1e-6 * fs) as usize;
        // A call arriving at the latest expected time (0.11 s late) is complete and stays.
        let late = first + (0.15 + 0.11) * fs;
        assert!(!needs_wide_window(Some(&outcome(late, 30.0)), first, n, fs, &call, CALL_TAIL_S));
        // One ending within CALL_TAIL_S of the end, a missing call, or none at all: wide.
        let edge = first + n as f64 - (call.duration() + 0.004) * fs;
        assert!(needs_wide_window(Some(&outcome(edge, 30.0)), first, n, fs, &call, CALL_TAIL_S));
        assert!(needs_wide_window(Some(&outcome(late, 9.0)), first, n, fs, &call, CALL_TAIL_S));
        assert!(needs_wide_window(None, first, n, fs, &call, CALL_TAIL_S));
    }
}
