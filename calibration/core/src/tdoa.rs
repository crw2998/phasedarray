//! Per-call TDOA estimation.
//!
//! 1. GCC-PHAT on all 28 channel pairs of the raw call segment; each pair
//!    keeps its 3 strongest correlation peaks within the physical lag limit.
//! 2. Robust least-squares fit of 8 relative arrival times to the pair lags
//!    (consensus initialisation, then IRLS with per-pair peak re-selection:
//!    a peak consistent with the other pairs wins over a stronger wrong one).
//! 3. Reflection gating: a chirp is ~50 ms long, so the table reflection
//!    (0.1-0.7 ms later) overlaps the direct sound in time and its
//!    cross-terms bias plain GCC by up to a few us. Each channel is pulse-
//!    compressed with the call template (matched filter -> ~1/B wide pulse),
//!    gated with a Hann window centred on that channel's direct arrival, and
//!    GCC-PHAT is repeated on the gated pulses; twice, re-centring the gates.
//!    The compressed pulse shape (speaker response) is common to all channels
//!    and the gates are symmetric about each arrival, so the gating itself is
//!    common-mode.
//! 4. Validity: a channel needs >= 3 consistent pairs; a call needs >= 6
//!    channels, >= 12 consistent pairs and a pair-closure RMS <= 15 us.

use crate::dsp::{fft_real, ifft, next_pow2, tukey, Gcc, Peak};
use crate::geometry::{dist, Geometry};
use crate::linalg::{solve_spd, Mat};
use pacal_proto::CHANNELS;
use rustfft::{num_complex::Complex64, FftPlanner};
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

#[derive(Clone, Debug, Serialize, Deserialize)]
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
    /// Largest change of an arrival time due to reflection gating, us.
    pub gating_shift_us: f64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum Reject {
    TooFewChannels(usize),
    TooFewPairs(usize),
    Inconsistent(f64),
    NoSignal,
}

impl std::fmt::Display for Reject {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Reject::TooFewChannels(n) => write!(f, "only {n} channels usable"),
            Reject::TooFewPairs(n) => write!(f, "only {n} consistent mic pairs"),
            Reject::Inconsistent(s) => write!(f, "pair lags inconsistent ({s:.1} us)"),
            Reject::NoSignal => write!(f, "no call found"),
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
}

impl Default for TdoaConfig {
    fn default() -> Self {
        Self { lag_margin_us: 80.0, lag_step_us: 5.0, min_channels: 6, min_pairs: 12, max_pair_sigma_us: 15.0, gate_passes: 2 }
    }
}

type Pairs = Vec<(usize, usize, Vec<Peak>)>;

/// Gate half-width in pulse widths (1/B).
pub const GATE_WIDTHS: f64 = 1.6;

fn pair_peaks(
    gcc: &Gcc,
    specs: &[Vec<Complex64>],
    usable: &[bool; CHANNELS],
    pos: &[[f64; 3]],
    c: f64,
    margin_us: f64,
    around: Option<(&[f64; CHANNELS], f64)>,
) -> Pairs {
    let mut pairs = Vec::new();
    for i in 0..CHANNELS {
        for j in i + 1..CHANNELS {
            if !(usable[i] && usable[j]) {
                continue;
            }
            let limit = dist(pos[i], pos[j]) / c + margin_us;
            let mut pk = gcc.peaks(&specs[i], &specs[j], limit, 3);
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
    })
}

/// Estimate arrivals from a call segment (`chans[c]` samples at `fs`, the
/// call starting a few ms into the segment). `template` is the call at `fs`.
/// `usable[c]` excludes channels known to be bad (clipped, dead).
#[allow(clippy::too_many_arguments)]
pub fn estimate(
    planner: &mut FftPlanner<f64>,
    chans: &[Vec<f64>],
    usable: [bool; CHANNELS],
    fs: f64,
    template: &[f64],
    band: (f64, f64),
    geom: &Geometry,
    c_mm_per_us: f64,
    cfg: &TdoaConfig,
) -> Result<Arrivals, Reject> {
    let usable_count = usable.iter().filter(|&&u| u).count();
    if usable_count < cfg.min_channels {
        return Err(Reject::TooFewChannels(usable_count));
    }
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
    let pos = geom.positions();
    let max_geo = geom.aperture_mm() / c_mm_per_us;
    let gcc = Gcc::new(n, fs, band, max_geo + cfg.lag_margin_us + 10.0, cfg.lag_step_us);

    // Pass 1: raw GCC-PHAT.
    let pairs = pair_peaks(&gcc, &specs, &usable, &pos, c_mm_per_us, cfg.lag_margin_us, None);
    if pairs.len() < cfg.min_pairs {
        return Err(Reject::TooFewPairs(pairs.len()));
    }
    let init = consensus_init(&pairs, &usable).ok_or(Reject::TooFewPairs(0))?;
    let fit = robust_fit(&pairs, &usable, init, 8, 6.0).ok_or(Reject::TooFewPairs(0))?;
    let mut result = finalize(&pairs, &fit, &usable, cfg)?;
    if cfg.gate_passes == 0 {
        return Ok(result);
    }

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
    // Absolute alignment: earliest strong peak of the sum of power aligned by
    // the relative arrivals (the direct path is aligned, reflections are not).
    let valid_lag = len.saturating_sub(template.len() / 2).max(1);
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
    // Gate half-width: ~1.2 pulse widths.
    let half_us = (GATE_WIDTHS * 1e6 / (band.1 - band.0)).clamp(100.0, 600.0);
    let half = half_us * 1e-6 * fs;
    let a_start = result.a_us;
    let mut a = result.a_us;
    let valid = result.valid;
    for _pass in 0..cfg.gate_passes {
        let gated: Vec<Vec<Complex64>> = (0..CHANNELS)
            .map(|c| {
                let centre = t0 + a[c] * 1e-6 * fs;
                let mut g: Vec<Complex64> = vec![Complex64::new(0.0, 0.0); n];
                let lo = (centre - half).floor().max(0.0) as usize;
                let hi = ((centre + half).ceil() as usize).min(n - 1);
                for (t, gv) in g.iter_mut().enumerate().take(hi + 1).skip(lo) {
                    let x = (t as f64 - centre) / half;
                    if x.abs() < 1.0 {
                        *gv = compressed[c][t] * (0.5 + 0.5 * (PI * x).cos());
                    }
                }
                planner.plan_fft_forward(n).process(&mut g);
                g
            })
            .collect();
        let pairs_g = pair_peaks(&gcc, &gated, &valid, &pos, c_mm_per_us, cfg.lag_margin_us, Some((&a, 40.0)));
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
    result.gating_shift_us = (0..CHANNELS).filter(|&c| result.valid[c]).map(|c| (result.a_us[c] - a_start[c]).abs()).fold(0.0, f64::max);
    Ok(result)
}
