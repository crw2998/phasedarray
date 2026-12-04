//! Per-call TDOA estimation.
//!
//! 1. Pulse compression per channel (phase-only matched filter), then
//!    GCC-PHAT on all 28 channel pairs of the compressed pulses within one
//!    common window around the direct sound (0.8 ms before to 1.6 ms after
//!    the earliest strong peak of the summed pulse power; the same for every
//!    channel, so it biases no TDOA, and it keeps the room's later
//!    reverberation out); each pair keeps its strongest correlation peaks
//!    within the physical lag limit.
//! 2. Robust least-squares fit of 8 relative arrival times to the pair lags
//!    (consensus initialisation, then IRLS with per-pair peak re-selection:
//!    a peak consistent with the other pairs wins over a stronger wrong one).
//! 3. Reflection gating: a chirp is ~50 ms long, so the table reflection
//!    (0.1-0.7 ms later) overlaps the direct sound in time and its
//!    cross-terms bias plain GCC by up to a few us. Each channel is pulse-
//!    compressed with the call template (matched filter -> ~1/B wide pulse),
//!    gated with a Hann window centred on that channel's direct arrival (the
//!    earliest strong aligned arrival: the direct path precedes its echoes),
//!    and GCC-PHAT is repeated on the gated pulses; twice, re-centring the
//!    gates.
//! 4. Geometric validation against the current array model
//!    ([`crate::geofit::robust_fit`]). Pair closure cannot see a channel
//!    whose whole pulse was picked one carrier cycle off (PHAT side lobe,
//!    ~120-170 us) or on an echo: every pair with that channel is shifted
//!    alike. A point source fitted to the channels that agree predicts each
//!    arrival to a few us (the model sigma), so a disagreeing channel is
//!    re-gated at its predicted arrival and re-picked within
//!    +-(4 us + 3 sigma) of it by GCC against the agreeing channels. If no
//!    coherent peak is there, the channel is dropped (a re-picked channel
//!    gets an arrival sigma of at least 3 us). All arrivals are then refined
//!    once more with narrow lag windows and the fit is re-checked; a call
//!    that still does not fit one source (a channel out after dropping down
//!    to 6, or chi^2/dof > 25) is rejected. For narrowband calls (bandwidth
//!    < 0.8 x centre frequency: the bird-like test calls) the source's basin
//!    is chosen jointly with each channel's compressed-pulse envelope peak
//!    (`geofit::anchored_fit`): picks slipped by whole carrier cycles on
//!    several channels at once can fit a side lobe or the mirror below the
//!    array exactly; the envelope cannot slip a cycle.
//! 5. Validity: a channel needs >= 3 consistent pairs; a call needs >= 6
//!    channels, >= 12 consistent pairs, a pair-closure RMS <= 15 us and at
//!    least 5 channels agreeing with one source.
//! 6. Surface echo ([`Arrivals::surface_echo`]): a matched detector for the
//!    echo of a plane under the ports, coherent over the ports; it feeds the
//!    coverage "reflections" check.
//! 7. Reflection metric (diagnostic): the same pairs on pulses gated wider, from one
//!    gate half-width before each arrival to 0.8 ms after it (where the echo
//!    of a surface 10-25 cm under the ports falls, but not the walls'),
//!    searched near the final lags, give "near-field" arrivals; the gating
//!    shift is the largest per-channel difference to the final arrivals
//!    after removing the call's common shift (median over channels).
//!    Source-side multipath (phone body, hand) is common to all channels and
//!    cancels in TDOAs; a reflector close under the ports delays its echo
//!    differently for low and tall ports. (Against the whole ungated segment
//!    instead, real rooms' reverberation alone gave 4-8 us.)

use crate::direction::ArrayModel;
use crate::dsp::{fft_real, ifft, median, next_pow2, tukey, Gcc, Peak};
use crate::geofit;
use crate::geometry::dist;
use crate::linalg::{solve_spd, Mat};
use pacal_proto::CHANNELS;
use rustfft::{num_complex::Complex64, FftPlanner};
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Arrivals {
    /// Relative arrival time per channel, microseconds; mean over valid = 0.
    pub a_us: [f64; CHANNELS],
    pub valid: [bool; CHANNELS],
    /// Robust std of one pairwise TDOA (pair-closure residual), us.
    pub pair_sigma_us: f64,
    /// Approximate std of each arrival time, us.
    pub sigma_us: [f64; CHANNELS],
    pub inlier_pairs: usize,
    pub mean_coherence: f64,
    /// Largest change of an arrival time due to reflection gating, us, after
    /// removing the call's common shift (median over valid channels).
    pub gating_shift_us: f64,
    /// The removed common shift (gated minus ungated, median), us.
    #[serde(default)]
    pub common_shift_us: f64,
    /// Mean gating shift of the low ports minus that of the high ports
    /// (split at the array's mid-height), us: the signature of a surface
    /// parallel to the array, whose echo trails each port by a delay that
    /// grows with the port's height above it.
    #[serde(default)]
    pub layer_shift_us: f64,
    /// Coherent echo of a plane parallel to the array below the ports: the
    /// height (mm below the lowest ports) that best explains energy trailing
    /// the direct sound, and that echo's amplitude relative to the direct
    /// sound, averaged coherently over the ports. `None` if the call's
    /// geometry does not separate such an echo from the direct pulse.
    #[serde(default)]
    pub surface_echo: Option<(f64, f64)>,
    /// Channels re-picked at the arrival the array model predicts.
    #[serde(default)]
    pub repicked: [bool; CHANNELS],
    /// Channels dropped because they disagree with the array model and have
    /// no coherent peak at the predicted arrival.
    #[serde(default)]
    pub dropped: [bool; CHANNELS],
    /// RMS of the valid arrivals about the best-fitting point source with the
    /// array model used for validation, us.
    #[serde(default)]
    pub fit_rms_us: f64,
    /// The same fit's chi^2 per degree of freedom, with each arrival's
    /// variance = arrival variance + model variance.
    #[serde(default)]
    pub fit_chi2_dof: f64,
    /// Per-channel features of the picks before the geometric validation
    /// (only with `TdoaConfig::diagnostics`; offline studies).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub diag: Option<PickDiag>,
}

/// Features of each channel's pick before geometric validation, for
/// studying which ones flag a wrong peak (see `pacal-reprocess`).
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct PickDiag {
    /// Arrivals and validity after gating, before validation (own time base).
    pub pre_a_us: [f64; CHANNELS],
    pub pre_valid: [bool; CHANNELS],
    /// Residuals of the robust source fit with the live model, us, and
    /// whether the channel agreed.
    pub geo_resid_us: [f64; CHANNELS],
    pub geo_inlier: [bool; CHANNELS],
    /// Compressed-pulse envelope at the pick, dB relative to the median over
    /// valid channels.
    pub height_db: [f64; CHANNELS],
    /// Envelope at the pick over the largest envelope within +-0.6 ms, dB (<= 0).
    pub local_max_ratio_db: [f64; CHANNELS],
    /// Largest envelope 0.1-0.6 ms before the pick over the envelope at the pick, dB.
    pub earlier_ratio_db: [f64; CHANNELS],
    /// In-band energy of the segment, dB relative to the median channel.
    pub band_level_db: [f64; CHANNELS],
    /// Delay offset in the 2-4, 4-6, 6-8, 8-10 kHz sub-bands relative to the
    /// full-band pick (median over pairs with the other channels), us.
    pub subband_us: [[f64; 4]; CHANNELS],
    /// Max minus min of `subband_us`, us.
    pub subband_spread_us: [f64; CHANNELS],
    /// Mean gated PHAT coherence of the pairs with this channel.
    pub coherence: [f64; CHANNELS],
    /// Processing time of these features, ms.
    pub ms: f64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum Reject {
    TooFewChannels(usize),
    TooFewPairs(usize),
    Inconsistent(f64),
    NoSignal,
    /// Arrivals do not fit one point source: (channels agreeing, channels with arrivals, fit RMS us).
    Geometry(usize, usize, f64),
    /// The channels' pulses give no consistent fine peaks near the agreed arrivals.
    Unresolved,
}

impl std::fmt::Display for Reject {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Reject::TooFewChannels(n) => write!(f, "only {n} channels usable"),
            Reject::TooFewPairs(n) => write!(f, "only {n} consistent mic pairs"),
            Reject::Inconsistent(s) => write!(f, "pair lags inconsistent ({s:.1} us)"),
            Reject::NoSignal => write!(f, "no call found"),
            Reject::Unresolved => write!(f, "arrivals inconsistent with a single source (no consistent fine peaks)"),
            Reject::Geometry(k, n, rms) => {
                if *rms > 0.0 {
                    write!(f, "arrivals inconsistent with a single source ({k} of {n} channels agree, residual {rms:.0} us)")
                } else {
                    write!(f, "arrivals inconsistent with a single source ({k} of {n} channels agree)")
                }
            }
        }
    }
}

pub struct TdoaConfig {
    /// Extra lag search beyond the nominal geometric limit (position and delay
    /// uncertainty), us.
    pub lag_margin_us: f64,
    /// Fine lag grid before Newton refinement, us.
    pub lag_step_us: f64,
    pub min_channels: usize,
    pub min_pairs: usize,
    pub max_pair_sigma_us: f64,
    /// Reflection gating passes (0 disables gating).
    pub gate_passes: usize,
    /// Correlation peaks kept per pair in the raw pass.
    pub raw_peaks: usize,
    /// Geometric validation: a channel disagrees with the model if its
    /// residual exceeds max(geo_min_us, geo_k x its sigma), sigma^2 =
    /// arrival variance + model variance.
    pub geo_min_us: f64,
    pub geo_k: f64,
    /// Re-pick window: +-(repick_base_us + repick_k x sigma) around the
    /// predicted arrival.
    pub repick_base_us: f64,
    pub repick_k: f64,
    /// A re-picked peak needs a median PHAT coherence with the agreeing
    /// channels of at least max(repick_min_abs, repick_min_rel x the call's
    /// mean coherence).
    pub repick_min_abs: f64,
    pub repick_min_rel: f64,
    /// Channels that must agree with one source before any re-picking.
    pub min_agree: usize,
    /// After re-picking, a call whose fit chi^2/dof still exceeds this
    /// (residual RMS > 5x the expected noise) is rejected.
    pub max_chi2_dof: f64,
    /// Geometric validation (default on; environment PACAL_GEO_CHECK=0
    /// turns it off, for comparisons).
    pub geo_check: bool,
    /// Compute [`PickDiag`] (default: environment PACAL_PICK_DIAG=1).
    pub diagnostics: bool,
}

impl Default for TdoaConfig {
    fn default() -> Self {
        Self {
            lag_margin_us: 80.0,
            lag_step_us: 5.0,
            min_channels: 6,
            min_pairs: 12,
            max_pair_sigma_us: 15.0,
            gate_passes: 2,
            raw_peaks: 3,
            geo_min_us: 15.0,
            geo_k: 5.0,
            repick_base_us: 4.0,
            repick_k: 3.0,
            repick_min_abs: 0.25,
            repick_min_rel: 0.5,
            min_agree: 5,
            max_chi2_dof: 25.0,
            geo_check: std::env::var("PACAL_GEO_CHECK").map_or(true, |v| v != "0"),
            diagnostics: std::env::var("PACAL_PICK_DIAG").is_ok_and(|v| v == "1"),
        }
    }
}

type Pairs = Vec<(usize, usize, Vec<Peak>)>;

/// Gate half-width in pulse widths (1/B).
pub const GATE_WIDTHS: f64 = 1.6;
/// Pass-1 window around the direct sound, ms before and after its earliest
/// strong summed peak (the array spans < 0.5 ms; echoes up to ~1 ms later
/// stay in, so a weak direct sound is not cut off).
pub const DIRECT_BEFORE_MS: f64 = 0.8;
pub const DIRECT_AFTER_MS: f64 = 1.6;
/// Arrival sigma given to a re-picked channel, us.
pub const REPICK_SIGMA_US: f64 = 3.0;
/// Reflection metric: the reference gate runs from one gate half-width
/// before each arrival to this long after it, so it holds the echo of a
/// surface up to ~15-25 cm under the ports but not the room's walls.
pub const NEAR_AFTER_MS: f64 = 0.8;

#[allow(clippy::too_many_arguments)]
fn pair_peaks(
    gcc: &Gcc,
    specs: &[Vec<Complex64>],
    usable: &[bool; CHANNELS],
    pos: &[[f64; 3]],
    c: f64,
    margin_us: f64,
    around: Option<(&[f64; CHANNELS], f64)>,
    k: usize,
) -> Pairs {
    let mut pairs = Vec::new();
    for i in 0..CHANNELS {
        for j in i + 1..CHANNELS {
            if !(usable[i] && usable[j]) {
                continue;
            }
            let limit = dist(pos[i], pos[j]) / c + margin_us;
            let mut pk = gcc.peaks(&specs[i], &specs[j], limit, k);
            if let Some((a, w)) = around {
                let pred = a[i] - a[j];
                pk.retain(|p| (p.lag_us - pred).abs() <= w);
            }
            if !pk.is_empty() {
                pairs.push((i, j, pk));
            }
        }
    }
    pairs
}

/// Consensus initialisation: for each reference channel r, a_i = tau_ir from
/// the strongest peaks; keep the one most pairs agree with.
fn consensus_init(pairs: &Pairs, usable: &[bool; CHANNELS]) -> Option<[f64; CHANNELS]> {
    let mut best: Option<([f64; CHANNELS], usize, f64)> = None;
    for r in 0..CHANNELS {
        if !usable[r] {
            continue;
        }
        let mut a = [0.0; CHANNELS];
        let mut ok = true;
        for i in 0..CHANNELS {
            if i == r || !usable[i] {
                continue;
            }
            match pairs.iter().find(|(pi, pj, _)| (*pi == i && *pj == r) || (*pi == r && *pj == i)) {
                Some((pi, _, pk)) => a[i] = if *pi == i { pk[0].lag_us } else { -pk[0].lag_us },
                None => ok = false,
            }
        }
        if !ok {
            continue;
        }
        let (mut agree, mut score) = (0, 0.0);
        for (i, j, pk) in pairs {
            let pred = a[*i] - a[*j];
            if pk.iter().any(|p| (p.lag_us - pred).abs() < 12.0) {
                agree += 1;
                score += pk[0].value;
            }
        }
        if best.as_ref().map_or(true, |b| (agree, score) > (b.1, b.2)) {
            best = Some((a, agree, score));
        }
    }
    best.map(|b| b.0)
}

struct Fit {
    a: [f64; CHANNELS],
    sigma: f64,
    chosen: Vec<Option<Peak>>,
}

/// IRLS fit of relative arrivals with per-pair peak re-selection.
fn robust_fit(pairs: &Pairs, usable: &[bool; CHANNELS], init: [f64; CHANNELS], iters: usize, start_sigma: f64) -> Option<Fit> {
    let mut a = init;
    let mut sigma: f64 = start_sigma;
    let mut chosen: Vec<Option<Peak>> = vec![None; pairs.len()];
    for iter in 0..iters {
        let gate = (4.0 * sigma).max(if iter < 2 { 15.0 } else { 6.0 });
        for (k, (i, j, pk)) in pairs.iter().enumerate() {
            let pred = a[*i] - a[*j];
            chosen[k] = pk
                .iter()
                .filter(|p| (p.lag_us - pred).abs() < gate)
                .min_by(|x, y| {
                    let sx = (x.lag_us - pred).abs() / gate - x.value;
                    let sy = (y.lag_us - pred).abs() / gate - y.value;
                    sx.partial_cmp(&sy).unwrap()
                })
                .copied();
        }
        let mut deg = [0usize; CHANNELS];
        for (k, (i, j, _)) in pairs.iter().enumerate() {
            if chosen[k].is_some() {
                deg[*i] += 1;
                deg[*j] += 1;
            }
        }
        let mut h = Mat::zeros(CHANNELS, CHANNELS);
        let mut b = vec![0.0; CHANNELS];
        for (k, (i, j, _)) in pairs.iter().enumerate() {
            if deg[*i] < 2 || deg[*j] < 2 {
                continue;
            }
            if let Some(p) = chosen[k] {
                let res = p.lag_us - (a[*i] - a[*j]);
                let huber = if res.abs() <= 1.5 * sigma { 1.0 } else { 1.5 * sigma / res.abs() };
                let w = huber * p.value.max(0.05).powi(2);
                h[(*i, *i)] += w;
                h[(*j, *j)] += w;
                h[(*i, *j)] -= w;
                h[(*j, *i)] -= w;
                b[*i] += w * p.lag_us;
                b[*j] -= w * p.lag_us;
            }
        }
        let active: Vec<bool> = (0..CHANNELS).map(|c| usable[c] && deg[c] >= 2).collect();
        let wsum: f64 = (0..CHANNELS).filter(|&c| active[c]).map(|c| h[(c, c)]).sum::<f64>().max(1e-9);
        for r in 0..CHANNELS {
            if !active[r] {
                h[(r, r)] += 1e6;
                b[r] = 0.0;
                continue;
            }
            for s in 0..CHANNELS {
                if active[s] {
                    h[(r, s)] += wsum / (CHANNELS * CHANNELS) as f64;
                }
            }
        }
        let sol = solve_spd(&h, &b)?;
        a.copy_from_slice(&sol);
        let res: Vec<f64> = pairs.iter().zip(&chosen).filter_map(|((i, j, _), p)| p.map(|p| p.lag_us - (a[*i] - a[*j]))).collect();
        if res.len() >= 3 {
            let mad = crate::dsp::median(&res.iter().map(|r| r.abs()).collect::<Vec<_>>());
            sigma = (1.4826 * mad).max(0.1);
        }
    }
    Some(Fit { a, sigma, chosen })
}

fn finalize(pairs: &Pairs, fit: &Fit, usable: &[bool; CHANNELS], cfg: &TdoaConfig) -> Result<Arrivals, Reject> {
    let mut a = fit.a;
    let gate = (3.5 * fit.sigma).max(3.0);
    let mut deg = [0usize; CHANNELS];
    let mut res_in = Vec::new();
    let mut coh = Vec::new();
    for (k, (i, j, _)) in pairs.iter().enumerate() {
        if let Some(p) = fit.chosen[k] {
            let r = p.lag_us - (a[*i] - a[*j]);
            if r.abs() <= gate {
                deg[*i] += 1;
                deg[*j] += 1;
                res_in.push(r);
                coh.push(p.value);
            }
        }
    }
    let mut valid = [false; CHANNELS];
    for c in 0..CHANNELS {
        valid[c] = usable[c] && deg[c] >= 3;
    }
    let nvalid = valid.iter().filter(|&&v| v).count();
    if nvalid < cfg.min_channels {
        return Err(Reject::TooFewChannels(nvalid));
    }
    if res_in.len() < cfg.min_pairs {
        return Err(Reject::TooFewPairs(res_in.len()));
    }
    let dof = res_in.len() as f64 - (nvalid as f64 - 1.0);
    let rms = (res_in.iter().map(|r| r * r).sum::<f64>() / dof.max(1.0)).sqrt();
    if rms > cfg.max_pair_sigma_us {
        return Err(Reject::Inconsistent(rms));
    }
    let mean = (0..CHANNELS).filter(|&c| valid[c]).map(|c| a[c]).sum::<f64>() / nvalid as f64;
    let mut sig = [0.0; CHANNELS];
    for c in 0..CHANNELS {
        if valid[c] {
            a[c] -= mean;
            sig[c] = rms.max(0.05) * (1.0 / deg[c] as f64 + 1.0 / nvalid as f64).sqrt();
        } else {
            a[c] = 0.0;
        }
    }
    Ok(Arrivals {
        a_us: a,
        valid,
        pair_sigma_us: rms.max(0.05),
        sigma_us: sig,
        inlier_pairs: res_in.len(),
        mean_coherence: coh.iter().sum::<f64>() / coh.len().max(1) as f64,
        gating_shift_us: 0.0,
        common_shift_us: 0.0,
        layer_shift_us: 0.0,
        surface_echo: None,
        repicked: [false; CHANNELS],
        dropped: [false; CHANNELS],
        fit_rms_us: 0.0,
        fit_chi2_dof: 0.0,
        diag: None,
    })
}

/// Pairs searched only near given lags: for every pair of `usable`
/// channels, the strongest peak within `a_i - a_j +- half_us`.
fn pairs_near(gcc: &Gcc, specs: &[Vec<Complex64>], usable: &[bool; CHANNELS], a: &[f64; CHANNELS], half_us: &[f64; CHANNELS]) -> Pairs {
    let mut pairs = Vec::new();
    for i in 0..CHANNELS {
        for j in i + 1..CHANNELS {
            if !(usable[i] && usable[j]) {
                continue;
            }
            if let Some(p) = gcc.peak_near(&specs[i], &specs[j], a[i] - a[j], half_us[i].max(half_us[j])) {
                pairs.push((i, j, vec![p]));
            }
        }
    }
    pairs
}

/// Hann gate of a compressed (analytic) pulse train around `centre`
/// (samples), returned as its spectrum.
fn gate(planner: &mut FftPlanner<f64>, compressed: &[Complex64], centre: f64, half: f64) -> Vec<Complex64> {
    let n = compressed.len();
    let mut g: Vec<Complex64> = vec![Complex64::new(0.0, 0.0); n];
    let lo = (centre - half).floor().max(0.0) as usize;
    let hi = ((centre + half).ceil().max(0.0) as usize).min(n - 1);
    for (t, gv) in g.iter_mut().enumerate().take(hi + 1).skip(lo) {
        let x = (t as f64 - centre) / half;
        if x.abs() < 1.0 {
            *gv = compressed[t] * (0.5 + 0.5 * (PI * x).cos());
        }
    }
    planner.plan_fft_forward(n).process(&mut g);
    g
}

/// Tukey window of a compressed pulse train over samples `lo..hi` (cosine
/// tapers of `taper` samples inside), returned as its spectrum.
fn window_spec(planner: &mut FftPlanner<f64>, y: &[Complex64], lo: f64, hi: f64, taper: f64) -> Vec<Complex64> {
    let mut g: Vec<Complex64> = y
        .iter()
        .enumerate()
        .map(|(t, v)| {
            let t = t as f64;
            let w = if t < lo || t > hi {
                0.0
            } else if t < lo + taper {
                0.5 - 0.5 * (PI * (t - lo) / taper).cos()
            } else if t > hi - taper {
                0.5 - 0.5 * (PI * (hi - t) / taper).cos()
            } else {
                1.0
            };
            v * w
        })
        .collect();
    planner.plan_fft_forward(y.len()).process(&mut g);
    g
}

fn count(v: &[bool; CHANNELS]) -> usize {
    v.iter().filter(|&&b| b).count()
}

/// Estimate arrivals from a call segment (`chans[c]` samples at `fs`, the
/// call starting a few ms into the segment). `template` is the call at `fs`.
/// `usable[c]` excludes channels known to be bad (clipped, dead). `model` is
/// the current array model (nominal before calibration), used for the lag
/// limits and the geometric validation.
#[allow(clippy::too_many_arguments)]
pub fn estimate(
    planner: &mut FftPlanner<f64>,
    chans: &[Vec<f64>],
    usable: [bool; CHANNELS],
    fs: f64,
    template: &[f64],
    band: (f64, f64),
    model: &ArrayModel,
    cfg: &TdoaConfig,
) -> Result<Arrivals, Reject> {
    let usable_count = count(&usable);
    if usable_count < cfg.min_channels {
        return Err(Reject::TooFewChannels(usable_count));
    }
    let c_mm_per_us = model.c_mm_per_us;
    let len = chans[0].len();
    let n = next_pow2(len + template.len() + 64);
    let win = tukey(len, 0.1);
    let specs: Vec<Vec<Complex64>> = chans
        .iter()
        .map(|x| {
            let xw: Vec<f64> = x.iter().zip(&win).map(|(a, b)| a * b).collect();
            fft_real(planner, &xw, n)
        })
        .collect();
    let pos: Vec<[f64; 3]> = model.pos_mm.to_vec();
    let mut aperture: f64 = 0.0;
    for i in 0..CHANNELS {
        for j in i + 1..CHANNELS {
            aperture = aperture.max(dist(pos[i], pos[j]));
        }
    }
    let max_geo = aperture / c_mm_per_us;
    let gcc = Gcc::new(n, fs, band, max_geo + cfg.lag_margin_us + 10.0, cfg.lag_step_us);

    // Pulse compression: analytic matched-filter output per channel.
    let tspec = fft_real(planner, template, n);
    let df = fs / n as f64;
    let compressed: Vec<Vec<Complex64>> = specs
        .iter()
        .map(|xs| {
            let mut y = vec![Complex64::new(0.0, 0.0); n];
            // Hann spectral window over the band: low, fast-decaying pulse
            // sidelobes, so an echo a few pulse widths away does not leak
            // into the gate.
            for k in 1..n / 2 {
                let f = k as f64 * df;
                if f > band.0 && f < band.1 {
                    let w = (PI * (f - band.0) / (band.1 - band.0)).sin().powi(2);
                    let t = tspec[k];
                    // Matched filter with magnitude whitening of the template (phase-only).
                    y[k] = xs[k] * t.conj() / (t.norm() + 1e-12) * (2.0 * w);
                }
            }
            ifft(planner, y)
        })
        .collect();
    let valid_lag = len.saturating_sub(template.len() / 2).max(1);

    // Pass 1: GCC-PHAT on the compressed pulses within one common window
    // around the direct sound (earliest strong peak of the summed pulse
    // power, from DIRECT_BEFORE_MS before it to DIRECT_AFTER_MS after). The
    // window is the same for every channel, so it biases no TDOA, and it
    // leaves out the room's later reverberation, which biases GCC over the
    // whole 50 ms segment by tens of us in a reverberant room.
    let summed: Vec<f64> = (0..valid_lag.min(n)).map(|t| (0..CHANNELS).filter(|&c| usable[c]).map(|c| compressed[c][t].norm_sqr()).sum()).collect();
    let smax = summed.iter().cloned().fold(0.0, f64::max);
    let first = (1..summed.len().saturating_sub(1)).find(|&t| summed[t] >= 0.3 * smax && summed[t] >= summed[t - 1] && summed[t] >= summed[t + 1]);
    let pass1_specs: Vec<Vec<Complex64>> = match first {
        Some(t1) => {
            let lo = t1 as f64 - DIRECT_BEFORE_MS * 1e-3 * fs;
            let hi = t1 as f64 + DIRECT_AFTER_MS * 1e-3 * fs;
            compressed.iter().map(|y| window_spec(planner, y, lo, hi, 0.2e-3 * fs)).collect()
        }
        None => specs.clone(),
    };
    let pairs = pair_peaks(&gcc, &pass1_specs, &usable, &pos, c_mm_per_us, cfg.lag_margin_us, None, cfg.raw_peaks);
    if pairs.len() < cfg.min_pairs {
        return Err(Reject::TooFewPairs(pairs.len()));
    }
    let init = consensus_init(&pairs, &usable).ok_or(Reject::TooFewPairs(0))?;
    let fit = robust_fit(&pairs, &usable, init, 8, 6.0).ok_or(Reject::TooFewPairs(0))?;
    let mut result = finalize(&pairs, &fit, &usable, cfg)?;
    if cfg.gate_passes == 0 {
        return Ok(result);
    }

    // Absolute alignment: earliest strong peak of the sum of power aligned by
    // the relative arrivals (the direct path is aligned, reflections are not).
    let shift = |c: usize, a: &[f64; CHANNELS]| (a[c] * 1e-6 * fs).round() as isize;
    let aligned: Vec<f64> = (0..valid_lag)
        .map(|t| {
            (0..CHANNELS)
                .filter(|&c| result.valid[c])
                .map(|c| {
                    let idx = t as isize + shift(c, &result.a_us);
                    if idx >= 0 && (idx as usize) < n {
                        compressed[c][idx as usize].norm_sqr()
                    } else {
                        0.0
                    }
                })
                .sum()
        })
        .collect();
    let amax = aligned.iter().cloned().fold(0.0, f64::max);
    let mut t0 = None;
    for t in 1..aligned.len().saturating_sub(1) {
        if aligned[t] >= 0.3 * amax && aligned[t] >= aligned[t - 1] && aligned[t] >= aligned[t + 1] {
            t0 = Some(t as f64);
            break;
        }
    }
    let Some(t0) = t0 else { return Ok(result) };
    // Gate half-width: GATE_WIDTHS pulse widths.
    let half_us = (GATE_WIDTHS * 1e6 / (band.1 - band.0)).clamp(100.0, 600.0);
    let half = half_us * 1e-6 * fs;
    let mut a = result.a_us;
    let valid = result.valid;
    for _pass in 0..cfg.gate_passes {
        let gated: Vec<Vec<Complex64>> = (0..CHANNELS).map(|c| gate(planner, &compressed[c], t0 + a[c] * 1e-6 * fs, half)).collect();
        let pairs_g = pair_peaks(&gcc, &gated, &valid, &pos, c_mm_per_us, cfg.lag_margin_us, Some((&a, 40.0)), 3);
        if pairs_g.len() < cfg.min_pairs {
            break;
        }
        let Some(fit_g) = robust_fit(&pairs_g, &valid, a, 5, result.pair_sigma_us.max(1.0)) else { break };
        match finalize(&pairs_g, &fit_g, &valid, cfg) {
            Ok(r) => {
                a = r.a_us;
                result = r;
            }
            Err(_) => break,
        }
    }
    let diag = cfg.diagnostics.then(|| pick_diag(planner, &gcc, &specs, &compressed, &result, t0, half, fs, band, model, cfg));
    if cfg.geo_check {
        result = validate(planner, &gcc, &compressed, &usable, &result, t0, half, fs, band, model, cfg)?;
    }
    if is_narrowband(band) {
        // An echo within about one pulse width (1/B: 0.5-0.7 ms for the
        // bird-like calls) cannot be gated off and shifts the picks
        // coherently by up to tens of us; pair closure does not see it.
        let extra = narrowband_sigma_us(band);
        for c in 0..CHANNELS {
            if result.valid[c] {
                result.sigma_us[c] = result.sigma_us[c].hypot(extra);
            }
        }
    }
    result.diag = diag;
    reflection_metric(planner, &gcc, &compressed, t0, half, fs, &mut result, model, cfg);
    Ok(result)
}

fn debug() -> bool {
    static D: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *D.get_or_init(|| std::env::var("PACAL_DEBUG_PICKS").is_ok_and(|v| v == "1"))
}

/// Features of the pre-validation picks (see [`PickDiag`]).
#[allow(clippy::too_many_arguments)]
fn pick_diag(
    planner: &mut FftPlanner<f64>,
    gcc: &Gcc,
    specs: &[Vec<Complex64>],
    compressed: &[Vec<Complex64>],
    result: &Arrivals,
    t0: f64,
    half: f64,
    fs: f64,
    band: (f64, f64),
    model: &ArrayModel,
    cfg: &TdoaConfig,
) -> PickDiag {
    let t_start = std::time::Instant::now();
    let n = compressed[0].len();
    let a = result.a_us;
    let valid = result.valid;
    let mut d = PickDiag { pre_a_us: a, pre_valid: valid, ..Default::default() };
    let var = channel_var(result, model);
    let thr: [f64; CHANNELS] = std::array::from_fn(|c| cfg.geo_min_us.max(cfg.geo_k * var[c].sqrt()));
    if let Some(rf) = geofit::robust_fit(model, &a, &var, &valid, &thr) {
        d.geo_resid_us = rf.resid_us;
        d.geo_inlier = rf.used;
    }
    let env = |c: usize, t: f64| -> f64 {
        let i = t.floor();
        if i < 0.0 || i as usize + 1 >= n {
            return 0.0;
        }
        let f = t - i;
        compressed[c][i as usize].norm() * (1.0 - f) + compressed[c][i as usize + 1].norm() * f
    };
    let ms = 1e-3 * fs;
    let mut h = [0.0; CHANNELS];
    for c in 0..CHANNELS {
        let tp = t0 + a[c] * 1e-6 * fs;
        h[c] = env(c, tp).max(1e-12);
        let (mut mx, mut early) = (0.0f64, 0.0f64);
        let mut t = tp - 0.6 * ms;
        while t <= tp + 0.6 * ms {
            let v = env(c, t);
            mx = mx.max(v);
            if t <= tp - 0.1 * ms {
                early = early.max(v);
            }
            t += 0.25;
        }
        d.local_max_ratio_db[c] = 20.0 * (h[c] / mx.max(1e-12)).log10();
        d.earlier_ratio_db[c] = 20.0 * (early.max(1e-12) / h[c]).log10();
    }
    let vh: Vec<f64> = (0..CHANNELS).filter(|&c| valid[c]).map(|c| 20.0 * h[c].log10()).collect();
    let mh = median(&vh);
    let df = fs / n as f64;
    let lvl: Vec<f64> = specs.iter().map(|x| 10.0 * (1..n / 2).filter(|&k| (k as f64 * df) > band.0 && (k as f64 * df) < band.1).map(|k| x[k].norm_sqr()).sum::<f64>().max(1e-30).log10()).collect();
    let ml = median(&(0..CHANNELS).filter(|&c| valid[c]).map(|c| lvl[c]).collect::<Vec<_>>());
    for c in 0..CHANNELS {
        d.height_db[c] = 20.0 * h[c].log10() - mh;
        d.band_level_db[c] = lvl[c] - ml;
    }
    // Gated pulses at the picks; coherence and sub-band delays per pair.
    let gated: Vec<Vec<Complex64>> = (0..CHANNELS).map(|c| if valid[c] { gate(planner, &compressed[c], t0 + a[c] * 1e-6 * fs, half) } else { Vec::new() }).collect();
    const SUB: [(f64, f64); 4] = [(2000.0, 4000.0), (4000.0, 6000.0), (6000.0, 8000.0), (8000.0, 10000.0)];
    let subs: Vec<Gcc> = SUB.iter().map(|&b| Gcc::new(n, fs, b, 600.0, 5.0)).collect();
    let mut coh: Vec<Vec<f64>> = vec![Vec::new(); CHANNELS];
    let mut sub: Vec<Vec<Vec<f64>>> = vec![vec![Vec::new(); 4]; CHANNELS];
    for i in 0..CHANNELS {
        for j in i + 1..CHANNELS {
            if !(valid[i] && valid[j]) {
                continue;
            }
            let centre = a[i] - a[j];
            if let Some(p) = gcc.peak_near(&gated[i], &gated[j], centre, 10.0) {
                coh[i].push(p.value);
                coh[j].push(p.value);
            }
            for (b, g) in subs.iter().enumerate() {
                let fc = 0.5 * (SUB[b].0 + SUB[b].1);
                if let Some(p) = g.peak_near(&gated[i], &gated[j], centre, 0.45e6 / fc) {
                    let dlt = p.lag_us - centre;
                    sub[i][b].push(dlt);
                    sub[j][b].push(-dlt);
                }
            }
        }
    }
    for c in 0..CHANNELS {
        if !valid[c] {
            continue;
        }
        d.coherence[c] = coh[c].iter().sum::<f64>() / coh[c].len().max(1) as f64;
        for b in 0..4 {
            d.subband_us[c][b] = median(&sub[c][b]);
        }
        let (lo, hi) = d.subband_us[c].iter().fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), &v| (l.min(v), h.max(v)));
        d.subband_spread_us[c] = hi - lo;
    }
    d.ms = t_start.elapsed().as_secs_f64() * 1e3;
    d
}

/// Per-channel arrival variance (floored) plus the model variance: the
/// expected scatter of each arrival about the array model's prediction.
pub fn channel_var(result: &Arrivals, model: &ArrayModel) -> [f64; CHANNELS] {
    std::array::from_fn(|c| {
        let s = if result.valid[c] { result.sigma_us[c] } else { result.pair_sigma_us };
        s.max(0.2).powi(2) + model.model_sigma_us.powi(2)
    })
}

/// Calls narrower than this fraction of their centre frequency (the bird-like
/// test calls; not the chirps, noise or sweeps) get their geometric
/// validation anchored on envelope peaks (see [`validate`]).
pub const NARROWBAND_FRACTION: f64 = 0.8;

pub fn is_narrowband(band: (f64, f64)) -> bool {
    band.1 - band.0 < NARROWBAND_FRACTION * 0.5 * (band.0 + band.1)
}

/// Extra arrival sigma of a narrowband call's picks, us: `NARROWBAND_SIGMA_K`
/// pulse widths (1/B) for early reflections that cannot be gated off.
pub const NARROWBAND_SIGMA_K: f64 = 0.025;

pub fn narrowband_sigma_us(band: (f64, f64)) -> f64 {
    NARROWBAND_SIGMA_K * 1e6 / (band.1 - band.0).max(1.0)
}

/// Envelope peak of each valid channel's compressed pulse within +-1.2 pulse
/// widths (1/B) of its pick, in the picks' time base (us).
fn envelope_times(compressed: &[Vec<Complex64>], a: &[f64; CHANNELS], valid: &[bool; CHANNELS], t0: f64, fs: f64, band: (f64, f64)) -> ([f64; CHANNELS], [bool; CHANNELS]) {
    let to_s = 1e-6 * fs;
    let w = 1.2e6 / (band.1 - band.0) * to_s;
    let mut env = [0.0; CHANNELS];
    let mut ok = [false; CHANNELS];
    for c in 0..CHANNELS {
        if !valid[c] {
            continue;
        }
        let y = &compressed[c];
        let centre = t0 + a[c] * to_s;
        let lo = (centre - w).floor().max(1.0) as usize;
        let hi = ((centre + w).ceil() as usize).min(y.len().saturating_sub(2));
        let Some(i) = (lo..=hi).max_by(|&x, &z| y[x].norm().partial_cmp(&y[z].norm()).unwrap()) else { continue };
        let (l, m, r) = (y[i - 1].norm(), y[i].norm(), y[i + 1].norm());
        let den = l - 2.0 * m + r;
        let d = if den < 0.0 { (0.5 * (l - r) / den).clamp(-0.5, 0.5) } else { 0.0 };
        env[c] = (i as f64 + d - t0) / to_s;
        ok[c] = true;
    }
    (env, ok)
}

/// Step 4 of the module doc: geometric validation, re-picking and the final
/// narrow-window refinement.
#[allow(clippy::too_many_arguments)]
fn validate(
    planner: &mut FftPlanner<f64>,
    gcc: &Gcc,
    compressed: &[Vec<Complex64>],
    usable: &[bool; CHANNELS],
    result: &Arrivals,
    t0: f64,
    half: f64,
    fs: f64,
    band: (f64, f64),
    model: &ArrayModel,
    cfg: &TdoaConfig,
) -> Result<Arrivals, Reject> {
    let var = channel_var(result, model);
    let thr: [f64; CHANNELS] = std::array::from_fn(|c| cfg.geo_min_us.max(cfg.geo_k * var[c].sqrt()));
    let win: [f64; CHANNELS] = std::array::from_fn(|c| cfg.repick_base_us + cfg.repick_k * var[c].sqrt());
    let nvalid = count(&result.valid);
    // A narrowband call's picks can be off by whole carrier cycles on several
    // channels at once and still fit *some* source (a side lobe, the mirror
    // below the array plane). Its source basin is then chosen jointly with the
    // compressed pulses' envelope peaks, which cannot slip a cycle.
    let fit = if is_narrowband(band) {
        let (env, env_ok) = envelope_times(compressed, &result.a_us, &result.valid, t0, fs, band);
        let env_thr = (0.15e6 / (band.1 - band.0)).max(45.0);
        geofit::anchored_fit(model, &result.a_us, &var, &result.valid, &thr, &env, &env_ok, &[env_thr; CHANNELS])
    } else {
        geofit::robust_fit(model, &result.a_us, &var, &result.valid, &thr)
    };
    let Some(rf) = fit else {
        return Err(Reject::Geometry(0, nvalid, 0.0));
    };
    let agree = count(&rf.used);
    if agree < cfg.min_agree {
        return Err(Reject::Geometry(agree, nvalid, 0.0));
    }
    let mut a = result.a_us;
    let mut valid = rf.used;
    let mut repicked = [false; CHANNELS];
    let mut dropped = [false; CHANNELS];
    let to_samples = 1e-6 * fs;
    let inliers: Vec<usize> = (0..CHANNELS).filter(|&c| rf.used[c]).collect();
    let gated_in: Vec<(usize, Vec<Complex64>)> = inliers.iter().map(|&j| (j, gate(planner, &compressed[j], t0 + a[j] * to_samples, half))).collect();
    let min_value = cfg.repick_min_abs.max(cfg.repick_min_rel * result.mean_coherence);
    for c in 0..CHANNELS {
        if !usable[c] || rf.used[c] {
            continue;
        }
        // Predicted arrival in the arrivals' time base.
        let pred = rf.emission_us + dist(rf.source_mm, model.pos_mm[c]) / model.c_mm_per_us + model.delay_us[c];
        let g = gate(planner, &compressed[c], t0 + pred * to_samples, half);
        let mut est = Vec::new();
        let mut vals = Vec::new();
        for (j, gj) in &gated_in {
            if let Some(p) = gcc.peak_near(&g, gj, pred - a[*j], win[c]) {
                est.push(p.lag_us + a[*j]);
                vals.push(p.value);
            }
        }
        let enough = est.len() >= 3 && 2 * est.len() >= gated_in.len();
        if enough && median(&vals) >= min_value {
            a[c] = median(&est);
            valid[c] = true;
            repicked[c] = true;
        } else if result.valid[c] {
            dropped[c] = true;
        }
    }
    if count(&valid) < cfg.min_channels {
        return Err(Reject::Geometry(agree, nvalid, 0.0));
    }
    // Final refinement of all valid arrivals with narrow lag windows (the
    // carrier cycle is settled; only the sub-cycle position is refined).
    let gated: Vec<Vec<Complex64>> = (0..CHANNELS).map(|c| if valid[c] { gate(planner, &compressed[c], t0 + a[c] * to_samples, half) } else { Vec::new() }).collect();
    let refine = |w: &[f64; CHANNELS]| {
        let pairs = pairs_near(gcc, &gated, &valid, &a, w);
        (robust_fit(&pairs, &valid, a, 5, result.pair_sigma_us.max(1.0)).map(|f| finalize(&pairs, &f, &valid, cfg)), pairs)
    };
    let (mut refined, mut pairs) = refine(&win);
    if !matches!(refined, Some(Ok(_))) {
        // Wider, still well inside one carrier cycle of the band centre.
        let wide = (0.4e6 / (0.5 * (band.0 + band.1))).max(win.iter().cloned().fold(0.0, f64::max));
        (refined, pairs) = refine(&[wide; CHANNELS]);
    }
    let mut out = match refined {
        Some(Ok(r)) => r,
        other => {
            if debug() {
                for i in 0..CHANNELS {
                    for j in i + 1..CHANNELS {
                        if valid[i] && valid[j] {
                            let pk = gcc.peaks(&gated[i], &gated[j], 600.0, 3);
                            let near = gcc.peak_near(&gated[i], &gated[j], a[i] - a[j], win[i].max(win[j]));
                            eprintln!("  pair {i}-{j}: centre {:.1} near {:?} top {:?}", a[i] - a[j], near.map(|p| (p.lag_us, p.value)), pk.iter().map(|p| ((p.lag_us * 10.0).round() / 10.0, (p.value * 100.0).round() / 100.0)).collect::<Vec<_>>());
                        }
                    }
                }
                eprintln!("geo: refinement failed: {:?}; pairs {} valid {:?} win {:?} rf resid {:?}", other.map(|r| r.err()), pairs.len(), valid, win.map(|w| w.round()), rf.resid_us.map(|r| r.round()));
            }
            return Err(Reject::Unresolved);
        }
    };
    // Re-check against the model; drop the worst channel while any is out.
    let var = channel_var(&out, model);
    let mut init = rf.source_mm;
    let fit = loop {
        let f = geofit::fit_source(model, &out.a_us, &var, &out.valid, init);
        init = f.source_mm;
        let worst = (0..CHANNELS).filter(|&c| out.valid[c]).max_by(|&x, &y| (f.resid_us[x].abs() / thr[x]).partial_cmp(&(f.resid_us[y].abs() / thr[y])).unwrap());
        match worst {
            Some(w) if f.resid_us[w].abs() > thr[w] => {
                if debug() {
                    eprintln!("geo: drop ch{w} resid {:.1} thr {:.1}; resid {:?}; pre-refine resid {:?} repicked {:?}", f.resid_us[w], thr[w], f.resid_us.map(|r| r.round()), rf.resid_us.map(|r| r.round()), repicked);
                }
                out.valid[w] = false;
                dropped[w] = true;
                repicked[w] = false;
                if count(&out.valid) < cfg.min_channels {
                    return Err(Reject::Geometry(count(&out.valid), nvalid, f.rms_us()));
                }
            }
            _ => break f,
        }
    };
    if fit.chi2_dof() > cfg.max_chi2_dof {
        return Err(Reject::Geometry(count(&out.valid), nvalid, fit.rms_us()));
    }
    out.surface_echo = surface_echo(planner, compressed, &out.a_us, &out.valid, t0, half, fs, band, model, fit.source_mm);
    // Re-centre to zero mean over the final valid set.
    let mean = (0..CHANNELS).filter(|&c| out.valid[c]).map(|c| out.a_us[c]).sum::<f64>() / count(&out.valid) as f64;
    for c in 0..CHANNELS {
        if out.valid[c] {
            out.a_us[c] -= mean;
        } else {
            out.a_us[c] = 0.0;
            out.sigma_us[c] = 0.0;
        }
    }
    out.repicked = std::array::from_fn(|c| repicked[c] && out.valid[c]);
    // A re-picked arrival was found next to a stronger echo or side lobe
    // that distorts its pulse: give it a larger arrival sigma, so it weighs
    // less in the direction and widens the cone if it does not fit.
    for c in 0..CHANNELS {
        if out.repicked[c] {
            out.sigma_us[c] = out.sigma_us[c].max(REPICK_SIGMA_US);
        }
    }
    out.dropped = dropped;
    out.fit_rms_us = fit.rms_us();
    out.fit_chi2_dof = fit.chi2_dof();
    Ok(out)
}

/// Matched detector for a reflecting plane parallel to the array, `h` mm
/// under the lowest ports (see [`Arrivals::surface_echo`]). For each port,
/// the pulse train after the direct sound is correlated with that port's own
/// gated direct pulse at the image source's extra delay; the complex
/// amplitudes are averaged over the ports (a specular echo is coherent, room
/// clutter is not) and the largest |average| over h is returned with its h.
/// Only delays of 0.25-1.6 ms are used (clear of the direct pulse's main
/// lobe), on at least 4 ports.
#[allow(clippy::too_many_arguments)]
fn surface_echo(
    planner: &mut FftPlanner<f64>,
    compressed: &[Vec<Complex64>],
    a: &[f64; CHANNELS],
    valid: &[bool; CHANNELS],
    t0: f64,
    half: f64,
    fs: f64,
    band: (f64, f64),
    model: &ArrayModel,
    src: [f64; 3],
) -> Option<(f64, f64)> {
    let n = compressed[0].len();
    let df = fs / n as f64;
    let k0 = (band.0 / df).ceil() as usize;
    let k1 = ((band.1 / df).floor() as usize).min(n / 2 - 1);
    let ms = 1e-3 * fs;
    let zlow = model.pos_mm.iter().map(|p| p[2]).fold(f64::INFINITY, f64::min);
    let c = model.c_mm_per_us;
    // Per port: cross-spectrum of the trailing window with the direct pulse.
    let mut xs: Vec<Option<(Vec<Complex64>, f64)>> = vec![None; CHANNELS];
    for ch in 0..CHANNELS {
        if !valid[ch] {
            continue;
        }
        let p = t0 + a[ch] * 1e-6 * fs;
        let g = gate(planner, &compressed[ch], p, half);
        let w = window_spec(planner, &compressed[ch], p + 0.15 * ms, p + 1.8 * ms, 0.1 * ms);
        let eg: f64 = (k0..=k1).map(|k| g[k].norm_sqr()).sum();
        if eg <= 0.0 {
            continue;
        }
        xs[ch] = Some(((k0..=k1).map(|k| w[k] * g[k].conj()).collect(), eg));
    }
    let eval = |x: &[Complex64], tau_samples: f64| -> Complex64 {
        let dw = 2.0 * PI / n as f64 * tau_samples;
        let mut e = Complex64::new((dw * k0 as f64).cos(), (dw * k0 as f64).sin());
        let rot = Complex64::new(dw.cos(), dw.sin());
        let mut acc = Complex64::new(0.0, 0.0);
        for v in x {
            acc += v * e;
            e *= rot;
        }
        acc
    };
    let mut best: Option<(f64, f64)> = None;
    let mut h = 50.0;
    while h <= 400.0 {
        let zp = zlow - h;
        let img = [src[0], src[1], 2.0 * zp - src[2]];
        let mut sum = Complex64::new(0.0, 0.0);
        let mut used = 0;
        for ch in 0..CHANNELS {
            let Some((x, eg)) = &xs[ch] else { continue };
            let tau = (dist(img, model.pos_mm[ch]) - dist(src, model.pos_mm[ch])) / c;
            if !(250.0..=1600.0).contains(&tau) {
                continue;
            }
            sum += eval(x, tau * 1e-6 * fs) / *eg;
            used += 1;
        }
        if used >= 4 {
            let v = sum.norm() / used as f64;
            if best.map_or(true, |b| v > b.1) {
                best = Some((h, v));
            }
        }
        h += 5.0;
    }
    best
}

/// Step 6 of the module doc. Leaves the metric at 0 if the wide-gate fit fails.
#[allow(clippy::too_many_arguments)]
fn reflection_metric(planner: &mut FftPlanner<f64>, gcc: &Gcc, compressed: &[Vec<Complex64>], t0: f64, half: f64, fs: f64, result: &mut Arrivals, model: &ArrayModel, cfg: &TdoaConfig) {
    let valid = result.valid;
    let a = result.a_us;
    let wide: Vec<Vec<Complex64>> = (0..CHANNELS)
        .map(|c| {
            if !valid[c] {
                return Vec::new();
            }
            let centre = t0 + a[c] * 1e-6 * fs;
            window_spec(planner, &compressed[c], centre - half, centre + NEAR_AFTER_MS * 1e-3 * fs, 0.5 * half)
        })
        .collect();
    let pairs = pairs_near(gcc, &wide, &valid, &a, &[40.0; CHANNELS]);
    let Some(Ok(raw)) = robust_fit(&pairs, &valid, a, 5, result.pair_sigma_us.max(1.0)).map(|f| finalize(&pairs, &f, &valid, cfg)) else { return };
    let both: Vec<usize> = (0..CHANNELS).filter(|&c| valid[c] && raw.valid[c]).collect();
    if both.len() < 3 {
        return;
    }
    let diff: Vec<f64> = both.iter().map(|&c| a[c] - raw.a_us[c]).collect();
    let common = median(&diff);
    result.common_shift_us = common;
    result.gating_shift_us = diff.iter().map(|d| (d - common).abs()).fold(0.0, f64::max);
    let (zmin, zmax) = model.pos_mm.iter().fold((f64::INFINITY, f64::NEG_INFINITY), |(l, h), p| (l.min(p[2]), h.max(p[2])));
    let mid = 0.5 * (zmin + zmax);
    let layer = |low: bool| -> Option<f64> {
        let v: Vec<f64> = both.iter().zip(&diff).filter(|(&c, _)| (model.pos_mm[c][2] < mid) == low).map(|(_, d)| *d).collect();
        (!v.is_empty()).then(|| v.iter().sum::<f64>() / v.len() as f64)
    };
    if let (Some(lo), Some(hi)) = (layer(true), layer(false)) {
        if zmax - zmin > 5.0 {
            result.layer_shift_us = lo - hi;
        }
    }
}
