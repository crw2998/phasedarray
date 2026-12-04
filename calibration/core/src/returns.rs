//! Acoustic returns of one call (the web app's "Returns" mode): what the
//! eight microphones received during and after the direct sound, in three
//! views, plus a robust re-fit that makes aliased picks stand out.
//!
//! * **A. Echogram.** Per channel the analytic matched-filter envelope in dB
//!   against time relative to that channel's geometry-predicted direct arrival,
//!   either plain (x * template) or PHAT-whitened (unit-magnitude cross-
//!   spectrum with the template). Both use a Hann window over the call band
//!   (pulse sidelobes -31 dB), like the pipeline's reflection gating. Markers:
//!   the pipeline's pick, the prediction (0 by construction), the envelope
//!   peak and the strongest other peaks.
//! * **B. Sub-band correlogram.** The call band split into `bands` Hann bands
//!   (50 % overlap, spacing B / (bands + 1)); per channel and band the
//!   normalised correlation coefficient with the template (0 dB = a perfect
//!   delayed copy; whitened like C so all bands have the same shape) against
//!   delay. Per band the ridge position (envelope peak)
//!   and its spread. A ridge is ~1 / spacing wide (1.6 ms for 2-10 kHz), so
//!   echoes nearer than that show as interference (bent, broken or
//!   modulated ridges) rather than as a separate ridge.
//! * **C. Spatial echogram.** Steered response power: delay-and-sum of the
//!   whitened analytic matched-filter outputs (cross terms only, so the
//!   incoherent floor is zero-mean), over the sphere down to `srp_el_min_deg`,
//!   for time slices after the direct arrival. The whitening divides by the
//!   array-mean spectrum (smoothed), not per channel as PHAT does, so echo
//!   levels stay linear. Each slice is focused at the image-source range
//!   R' = R_direct + c * t (near field). Slices starting at t >= 0 have the
//!   direct sound's pulse (+-2/B) removed by a spatial null on its direction.
//!
//! Picks and predictions: the call goes through the calibration's own per-call
//! processing ([`session::process_call`]: detection, arrivals with the
//! geometric validation that re-picks or drops channels disagreeing with the
//! array model, direction, accept/reject), so the picks shown are the ones a
//! calibration call would get. When the validation re-picked or dropped a
//! channel, or rejected the call's arrivals altogether, the picks before it
//! ("raw") are recomputed for display (see [`raw_arrivals`]).
//! The predicted direct arrivals come from a robust re-fit of the source to
//! the picks ([`pick_fit`]: the validation's own [`geofit::robust_fit`] for
//! validated picks; for the raw picks of a rejected call
//! [`geofit::anchored_fit`], its basin anchored on the matched-filter
//! envelope peaks, which cannot slip a carrier cycle), or to the envelope
//! peaks alone when there are no picks.
//!
//! Time bases: the pipeline's arrivals `a_us` are relative (mean zero over
//! the valid channels). The re-fit gives a source s and an emission time t_e
//! in that base, so the prediction for channel c is t_e + |s - m_c| / c + d_c.
//! The offset between that base and the audio samples is found by aligning the
//! PHAT envelopes of all channels on their predictions.

use crate::direction::{ArrayModel, DirectionEstimate};
use crate::dsp::{fft_real, median, next_pow2};
use crate::geofit;
use crate::geometry::{angle_between_deg, dist, unit_from_az_el, Geometry};
use crate::motion::{self, MotionConfig, MotionEstimate};
use crate::pipeline::{self, MIN_CHANNEL_SNR_DB, MIN_SNR_DB};
use crate::session::{self, CallOutcome};
use crate::signals::CallSpec;
use crate::tdoa::{self, Arrivals, TdoaConfig};
use pacal_proto::CHANNELS;
use rustfft::{num_complex::Complex64, FftPlanner};
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ReturnsConfig {
    /// Fine time grid: `upsample` x the stream rate (8 -> 5.2 us at 24 kHz).
    pub upsample: usize,
    /// Echogram window relative to the direct arrival, ms (covers all display modes).
    pub echo_ms: (f64, f64),
    /// Echogram sample step in fine samples (2 -> 10.4 us).
    pub echo_step: usize,
    /// Half-width of the detail echogram (envelope and real part on the fine grid), ms.
    pub detail_ms: f64,
    /// Sub-bands of the call band.
    pub bands: usize,
    /// Correlogram time grid: upsampling, coarse step (in its samples), fine half-width ms and step.
    pub cg_upsample: usize,
    pub cg_step: usize,
    pub cg_fine_ms: f64,
    pub cg_fine_step: usize,
    /// Sub-band arrivals are searched within +- this of the prediction, us.
    pub cg_search_us: f64,
    /// SRP time slices relative to the direct arrival at the array centroid, ms.
    pub slices_ms: Vec<(f64, f64)>,
    /// SRP image size (pixels per side) and lowest elevation shown.
    pub srp_px: usize,
    pub srp_el_min_deg: f64,
    /// Other peaks reported per channel and filter.
    pub n_peaks: usize,
    /// |pick - prediction| above these is flagged warn / bad (aliasing), us.
    pub warn_us: f64,
    pub bad_us: f64,
    /// Segment margins around the call, ms.
    pub pre_ms: f64,
    pub post_ms: f64,
    /// Motion view: fraction of the call in each of the early and late parts.
    #[serde(default = "default_fraction")]
    pub motion_fraction: f64,
}

fn default_fraction() -> f64 {
    motion::DEFAULT_FRACTION
}

impl Default for ReturnsConfig {
    fn default() -> Self {
        Self {
            upsample: 8,
            echo_ms: (-2.0, 10.0),
            echo_step: 2,
            detail_ms: 1.0,
            bands: 12,
            cg_upsample: 4,
            cg_step: 8,
            cg_fine_ms: 0.5,
            cg_fine_step: 1,
            cg_search_us: 400.0,
            slices_ms: vec![(-0.1, 0.1), (0.1, 0.3), (0.3, 0.6), (0.6, 1.2), (1.2, 2.5), (2.5, 5.0), (5.0, 10.0)],
            srp_px: 48,
            srp_el_min_deg: -40.0,
            n_peaks: 4,
            warn_us: 5.0,
            bad_us: 30.0,
            pre_ms: 6.0,
            post_ms: 14.0,
            motion_fraction: motion::DEFAULT_FRACTION,
        }
    }
}

/// Which matched filter.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Filter {
    Plain,
    Phat,
}

/// A local maximum of an envelope: time re the channel's prediction (us),
/// level dB re the strongest direct peak of all channels (same filter).
#[derive(Clone, Copy, Debug, Serialize, Deserialize)]
pub struct EchoPeak {
    pub t_us: f64,
    pub db: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SourceFit {
    pub az_deg: f64,
    pub el_deg: f64,
    pub range_mm: f64,
    pub source_mm: [f64; 3],
    /// In the time base of the fitted arrivals, us.
    pub emission_us: f64,
    /// Observed minus predicted arrival per channel, us (None: no observation).
    pub residual_us: [Option<f64>; CHANNELS],
    /// 1 for the channels the fit used (inliers), else 0.
    pub weight: [f64; CHANNELS],
    /// RMS of the inlier residuals, us.
    pub rms_us: f64,
    pub inliers: usize,
    pub observed: usize,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Flag {
    /// No pick for this channel.
    None,
    Ok,
    Warn,
    Bad,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ChannelReturns {
    pub channel: usize,
    /// Usable for SRP and alignment (SNR, not clipped, not dead).
    pub used: bool,
    pub snr_db: f64,
    pub level_dbfs: f64,
    pub clipped: bool,
    /// Pipeline pick minus the robust-fit prediction, us: the validated pick
    /// (`Returns::fit_source` "picks"), or the pick before validation of a
    /// call whose arrivals the validation rejected ("raw picks").
    pub pick_us: Option<f64>,
    /// Pipeline pick minus the pipeline-fit prediction (direction::estimate), us.
    pub pipeline_res_us: Option<f64>,
    pub flag: Flag,
    /// The geometric validation re-picked this channel at the arrival the
    /// array model predicts.
    pub repicked: bool,
    /// The geometric validation dropped this channel (no coherent peak where
    /// the array model puts it).
    pub dropped: bool,
    /// For a re-picked or dropped channel: its pick before the validation,
    /// re the same prediction as `pick_us`, us.
    pub raw_us: Option<f64>,
    pub fit_weight: f64,
    /// Envelope peak (whitened) of the direct sound minus the prediction, us.
    pub env_us: Option<f64>,
    /// Direct peak level (max within +-0.3 ms) per filter, dB re the strongest channel.
    pub direct_db: [f64; 2],
    /// Strongest other peaks per filter [plain, phat].
    pub peaks: [Vec<EchoPeak>; 2],
    /// Per band ridge position re prediction (us) and peak coefficient (dB).
    pub band_arrival_us: Vec<Option<f64>>,
    pub band_peak_db: Vec<f64>,
    /// Weighted spread of the band arrivals, us; and after removing the
    /// array median per band (common speaker/template group delay).
    pub band_spread_us: Option<f64>,
    pub band_spread_rel_us: Option<f64>,
    /// Weighted mean band arrival re prediction, us.
    pub band_delay_us: Option<f64>,
}

/// Uniform time grid: t_k = t0_us + k * dt_us, k < n.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Grid {
    pub t0_us: f64,
    pub dt_us: f64,
    pub n: usize,
}

impl Grid {
    fn new(t0_us: f64, t1_us: f64, dt_us: f64) -> Self {
        Self { t0_us, dt_us, n: ((t1_us - t0_us) / dt_us).round() as usize + 1 }
    }
    pub fn t(&self, k: usize) -> f64 {
        self.t0_us + k as f64 * self.dt_us
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Echogram {
    pub grid: Grid,
    /// [filter][channel][k]: envelope dB re the strongest direct peak (same filter).
    pub db: [Vec<Vec<f32>>; 2],
    pub detail: Grid,
    pub detail_db: [Vec<Vec<f32>>; 2],
    /// Real part of the analytic output, normalised by the row's direct peak.
    pub detail_re: [Vec<Vec<f32>>; 2],
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Correlogram {
    /// Nominal band edges, Hz (band b's Hann window spans twice this width).
    pub bands_hz: Vec<(f64, f64)>,
    pub coarse: Grid,
    pub fine: Grid,
    /// [channel][band][k]: normalised correlation magnitude, dB (0 = perfect copy).
    pub coarse_db: Vec<Vec<Vec<f32>>>,
    pub fine_db: Vec<Vec<Vec<f32>>>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SrpSlice {
    pub t0_ms: f64,
    pub t1_ms: f64,
    /// Focus (image-source) range from the array centroid, mm.
    pub range_mm: f64,
    /// Peak cross power re the direct slice's peak, dB.
    pub level_db: f64,
    pub peak_az_deg: f64,
    pub peak_el_deg: f64,
    /// Cross power / ((N-1) x self power) at the peak: 1 = one coherent plane wave.
    pub peak_coherence: f64,
    /// The direct sound's pulse was nulled (slices starting at t >= 0).
    pub direct_suppressed: bool,
    /// Row-major px x px, dB re this slice's peak (NaN outside the map).
    pub img_db: Vec<f32>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Srp {
    pub px: usize,
    pub el_min_deg: f64,
    pub slices: Vec<SrpSlice>,
    pub channels_used: usize,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Returns {
    pub fs: f64,
    pub band_hz: (f64, f64),
    /// Nominal pulse width 1/B, us.
    pub pulse_us: f64,
    pub c_mm_per_us: f64,
    /// Where the predictions come from: "picks" (robust fit to the pipeline's
    /// validated picks), "raw picks" (to the picks before validation, which
    /// rejected them), "envelope" (robust fit to envelope peaks; no picks) or
    /// "none".
    pub fit_source: String,
    pub fit: Option<SourceFit>,
    /// Independent fit to the envelope peaks (immune to cycle skips).
    pub env_fit: Option<SourceFit>,
    /// Angle between the robust fit and the pipeline's direction, deg.
    pub fit_vs_pipeline_deg: Option<f64>,
    pub fit_vs_env_deg: Option<f64>,
    /// Angle between the direct slice's SRP peak (no picks involved) and the fit, deg.
    pub fit_vs_srp_deg: Option<f64>,
    /// Set when the first strong arrival (median envelope peak) comes more than
    /// two pulse widths before the predictions: the picks are on a later
    /// arrival (a reflection louder than the direct sound). Time re prediction, us.
    pub first_arrival_us: Option<f64>,
    pub channels: Vec<ChannelReturns>,
    pub echogram: Echogram,
    pub correlogram: Correlogram,
    pub srp: Srp,
    /// Absolute stream frame of the direct arrival at the array centroid.
    pub direct_frame: f64,
}

// ------------------------------------------------------------------ helpers

/// Fine-grid analytic signal over a lag range: value at lag L (segment
/// samples) is `at(L)`; stored for fine indices [j_lo, j_lo + len).
struct Fine {
    up: f64,
    j_lo: i64,
    v: Vec<Complex64>,
}

impl Fine {
    fn at(&self, lag: f64) -> Complex64 {
        let x = lag * self.up - self.j_lo as f64;
        if x < 0.0 {
            return Complex64::new(0.0, 0.0);
        }
        let i = x.floor() as usize;
        if i + 1 >= self.v.len() {
            return Complex64::new(0.0, 0.0);
        }
        let f = x - i as f64;
        self.v[i] * (1.0 - f) + self.v[i + 1] * f
    }
    fn abs_at(&self, lag: f64) -> f64 {
        self.at(lag).norm()
    }
}

/// Inverse FFT of positive-frequency bins `z` (length n) upsampled by `up`,
/// cropped to fine indices [j_lo, j_hi). Values are sum_k z[k] e^{j 2 pi k L / n}.
fn upsampled(planner: &mut FftPlanner<f64>, z: &[Complex64], up: usize, j_lo: i64, j_hi: i64) -> Fine {
    let n = z.len();
    let big = n * up;
    let mut buf = vec![Complex64::new(0.0, 0.0); big];
    buf[1..n / 2].copy_from_slice(&z[1..n / 2]);
    planner.plan_fft_inverse(big).process(&mut buf);
    let lo = j_lo.max(0) as usize;
    let hi = (j_hi.max(0) as usize).min(big);
    let mut v = vec![Complex64::new(0.0, 0.0); (j_hi - j_lo).max(0) as usize];
    for j in lo..hi {
        v[j - j_lo as usize] = buf[j];
    }
    Fine { up: up as f64, j_lo, v }
}

fn hann_band(f: f64, lo: f64, hi: f64) -> f64 {
    if f <= lo || f >= hi {
        0.0
    } else {
        (PI * (f - lo) / (hi - lo)).sin().powi(2)
    }
}

/// Parabolic refinement of a peak at index i of `v`: (offset in -0.5..0.5, value).
fn parabolic(v: &[f64], i: usize) -> (f64, f64) {
    if i == 0 || i + 1 >= v.len() {
        return (0.0, v[i]);
    }
    let (a, b, c) = (v[i - 1], v[i], v[i + 1]);
    let den = a - 2.0 * b + c;
    if den >= 0.0 {
        return (0.0, b);
    }
    let d = (0.5 * (a - c) / den).clamp(-0.5, 0.5);
    (d, b - 0.25 * (a - c) * d)
}

fn db20(x: f64) -> f64 {
    20.0 * x.max(1e-12).log10()
}

/// Geometric arrival of a source at mic c, us (without emission time).
fn geo_us(model: &ArrayModel, s: [f64; 3], c: usize) -> f64 {
    dist(s, model.pos_mm[c]) / model.c_mm_per_us + model.delay_us[c]
}

// ---------------------------------------------------------------- robust fit

/// Envelope-peak times do not alias, but early reflections inside the pulse
/// bias them by up to ~15 us: their sigma in the fits.
pub const ENV_SIGMA_US: f64 = 15.0;
/// Inlier threshold for envelope-peak times (envelope fit and anchor), us:
/// 3 sigma, still well under one carrier cycle (~170 us at 6 kHz).
pub const ENV_THR_US: f64 = 45.0;

fn as_set(t: &[Option<f64>; CHANNELS]) -> ([f64; CHANNELS], [bool; CHANNELS]) {
    let cand: [bool; CHANNELS] = std::array::from_fn(|c| t[c].is_some_and(f64::is_finite));
    (std::array::from_fn(|c| if cand[c] { t[c].unwrap() } else { 0.0 }), cand)
}

/// View summary of a [`geofit`] fit to the arrival times `t_us`.
fn summarize(model: &ArrayModel, f: &geofit::SourceFit, t_us: &[Option<f64>; CHANNELS]) -> SourceFit {
    let (az, el) = f.az_el(model);
    let (_, observed) = as_set(t_us);
    SourceFit {
        az_deg: az,
        el_deg: el,
        range_mm: dist(f.source_mm, model.centroid()),
        source_mm: f.source_mm,
        emission_us: f.emission_us,
        residual_us: std::array::from_fn(|c| observed[c].then_some(f.resid_us[c])),
        weight: std::array::from_fn(|c| if f.used[c] { 1.0 } else { 0.0 }),
        rms_us: f.rms_us(),
        inliers: f.used.iter().filter(|&&u| u).count(),
        observed: observed.iter().filter(|&&o| o).count(),
    }
}

/// Robust fit to the envelope peaks alone ([`geofit::robust_fit`]).
pub fn envelope_fit(model: &ArrayModel, env: &[Option<f64>; CHANNELS]) -> Option<SourceFit> {
    let (a, cand) = as_set(env);
    let f = geofit::robust_fit(model, &a, &[ENV_SIGMA_US * ENV_SIGMA_US; CHANNELS], &cand, &[ENV_THR_US; CHANNELS])?;
    Some(summarize(model, &f, env))
}

/// The fit used for the predictions, with the pipeline's per-channel
/// variances and inlier thresholds (as its geometric validation).
///
/// * Validated picks (`anchor` None) fit one source by construction:
///   [`geofit::robust_fit`], the validation's own fit, so the views show the
///   picks the calibration uses. If those are all on a reflection (an image
///   source), the envelope peaks and the SRP direct peak disagree with this
///   fit, and `Returns::first_arrival_us` flags the earlier direct sound.
/// * Picks from before a validation that rejected them (`anchor` = the
///   envelope peaks): [`geofit::anchored_fit`], the basin chosen jointly with
///   the envelope peaks (four mutually consistent but slipped picks fit
///   *some* source exactly and could win alone), the fit on the picks alone;
///   if fewer than 4 picks agree there, the picks' own robust fit.
pub fn pick_fit(model: &ArrayModel, arr: &Arrivals, anchor: Option<&[Option<f64>; CHANNELS]>) -> Option<SourceFit> {
    let var = tdoa::channel_var(arr, model);
    let tc = TdoaConfig::default();
    let thr: [f64; CHANNELS] = std::array::from_fn(|c| tc.geo_min_us.max(tc.geo_k * var[c].sqrt()));
    let anchored = anchor.and_then(|env| {
        let (ea, ecand) = as_set(env);
        geofit::anchored_fit(model, &arr.a_us, &var, &arr.valid, &thr, &ea, &ecand, &[ENV_THR_US; CHANNELS])
    });
    let f = anchored.or_else(|| geofit::robust_fit(model, &arr.a_us, &var, &arr.valid, &thr))?;
    let picks: [Option<f64>; CHANNELS] = std::array::from_fn(|c| arr.valid[c].then_some(arr.a_us[c]));
    Some(summarize(model, &f, &picks))
}

// ------------------------------------------------------------------ compute

/// Everything `compute` needs about one call.
pub struct ReturnsInput<'a> {
    /// The search window (channel samples, i16 units), as given to `session::process_call`.
    pub chans: &'a [Vec<f64>],
    pub first_frame: f64,
    pub fs: f64,
    pub call: &'a CallSpec,
    pub model: &'a ArrayModel,
    /// The calibration's processing of this call (picks, direction, decision).
    pub outcome: &'a CallOutcome,
    /// Arrivals before the geometric validation ([`raw_arrivals`]), if it
    /// changed or rejected them.
    pub raw: Option<&'a Arrivals>,
}

/// Channels the pipeline would use (not clipped, per-channel SNR, not dead).
pub fn usable_channels(o: &CallOutcome) -> [bool; CHANNELS] {
    let med = median(&o.level_dbfs.to_vec());
    std::array::from_fn(|c| !o.clipped[c] && o.channel_snr_db.get(c).copied().unwrap_or(0.0) >= MIN_CHANNEL_SNR_DB && o.level_dbfs[c] >= med - 20.0)
}

pub fn compute(planner: &mut FftPlanner<f64>, inp: &ReturnsInput, cfg: &ReturnsConfig) -> Returns {
    let fs = inp.fs;
    let model = inp.model;
    let (blo, bhi) = inp.call.band();
    let template = inp.call.synth(fs);
    let tlen = template.len();
    let win_len = inp.chans.first().map(|c| c.len()).unwrap_or(0);
    let ms = |x: f64| x * 1e-3 * fs; // ms -> samples
    let us = |x: f64| x * 1e-6 * fs; // us -> samples

    // Segment around the call (zero outside the window): call start at `pre`.
    let start = inp.outcome.start_frame - inp.first_frame;
    let pre = ms(cfg.pre_ms).round();
    let s0 = start.floor() as i64 - pre as i64;
    let seg_len = (pre + tlen as f64 + ms(cfg.post_ms)).ceil() as usize;
    let pre_seg = start - s0 as f64; // call start in segment samples (~pre)
    let taper = ms(2.0).max(1.0);
    let used = usable_channels(inp.outcome);
    let n = next_pow2(seg_len + tlen + 16);
    let mut specs: Vec<Vec<Complex64>> = Vec::with_capacity(CHANNELS);
    for c in 0..CHANNELS {
        let mut x = vec![0.0; seg_len];
        let mut sum = 0.0;
        let mut cnt = 0usize;
        for (i, xi) in x.iter_mut().enumerate() {
            let w = s0 + i as i64;
            if w >= 0 && (w as usize) < win_len {
                *xi = inp.chans[c][w as usize];
                sum += *xi;
                cnt += 1;
            }
        }
        let mean = if cnt > 0 { sum / cnt as f64 } else { 0.0 };
        for (i, xi) in x.iter_mut().enumerate() {
            let w = s0 + i as i64;
            if w >= 0 && (w as usize) < win_len {
                *xi -= mean;
            }
            let d = (i as f64).min((seg_len - 1 - i) as f64);
            if d < taper {
                *xi *= 0.5 - 0.5 * (PI * d / taper).cos();
            }
        }
        specs.push(fft_real(planner, &x, n));
    }
    let tspec = fft_real(planner, &template, n);
    let df = fs / n as f64;

    // Fine analytic matched-filter outputs over the lags we need.
    let up = cfg.upsample;
    // Display origins lie within ~+-1.7 ms of the call start (alignment search
    // +-1.2 ms plus the array's +-0.5 ms spread).
    let lag_lo = pre_seg + ms(cfg.echo_ms.0.min(-cfg.detail_ms) - 2.5);
    let lag_hi = pre_seg + ms(cfg.echo_ms.1 + 2.5);
    let (j_lo, j_hi) = ((lag_lo * up as f64).floor() as i64, (lag_hi * up as f64).ceil() as i64 + 2);
    let mut fine: [Vec<Fine>; 2] = [Vec::new(), Vec::new()];
    let wband: Vec<f64> = (0..n).map(|k| if k < n / 2 { hann_band(k as f64 * df, blo, bhi) } else { 0.0 }).collect();
    let cross: Vec<Vec<Complex64>> = (0..CHANNELS).map(|c| (0..n).map(|k| specs[c][k] * tspec[k].conj()).collect()).collect();
    for c in 0..CHANNELS {
        let maxmag = (1..n / 2).filter(|&k| wband[k] > 0.0).map(|k| cross[c][k].norm()).fold(0.0, f64::max);
        let eps = 1e-3 * maxmag + 1e-30;
        let plain: Vec<Complex64> = (0..n).map(|k| cross[c][k] * (2.0 * wband[k] / n as f64)).collect();
        let phat: Vec<Complex64> = (0..n).map(|k| cross[c][k] * (2.0 * wband[k] / (cross[c][k].norm() + eps) / n as f64)).collect();
        fine[0].push(upsampled(planner, &plain, up, j_lo, j_hi));
        fine[1].push(upsampled(planner, &phat, up, j_lo, j_hi));
    }
    // Common-mode whitening for the SRP, alignment and envelope peaks: divide
    // by the array-mean cross-spectrum magnitude smoothed over +-250 Hz. That
    // removes the speaker/template colouring (shared by all channels) but,
    // unlike per-channel PHAT, keeps echoes linear (PHAT halves a weak echo
    // and adds a mirror "pre-echo" of the same size).
    // `whiten[k]` = 1 / that smoothed magnitude (also used by the correlogram).
    let whiten: Vec<f64> = {
        let mean: Vec<f64> = (0..n).map(|k| (0..CHANNELS).filter(|&c| used[c]).map(|c| cross[c][k].norm()).sum::<f64>()).collect();
        let half = (250.0 / df).round().max(1.0) as usize;
        let mut pre_sum = vec![0.0; n + 1];
        for k in 0..n {
            pre_sum[k + 1] = pre_sum[k] + mean[k];
        }
        let smooth: Vec<f64> = (0..n)
            .map(|k| {
                let (a, b) = (k.saturating_sub(half), (k + half + 1).min(n));
                (pre_sum[b] - pre_sum[a]) / (b - a) as f64
            })
            .collect();
        let smax = (1..n / 2).filter(|&k| wband[k] > 0.0).map(|k| smooth[k]).fold(0.0, f64::max);
        let eps = 1e-3 * smax + 1e-30;
        smooth.iter().map(|m| 1.0 / (m + eps)).collect()
    };
    let fine_w: Vec<Fine> = (0..CHANNELS)
        .map(|c| {
            let z: Vec<Complex64> = (0..n).map(|k| cross[c][k] * (2.0 * wband[k] * whiten[k] / n as f64)).collect();
            upsampled(planner, &z, up, j_lo, j_hi)
        })
        .collect();

    // Envelope peaks of the direct sound (whitened), relative to the segment's call start.
    let step_f = 1.0 / up as f64;
    let mut env_t: [Option<f64>; CHANNELS] = [None; CHANNELS];
    for c in 0..CHANNELS {
        if !used[c] {
            continue;
        }
        let k_lo = ((pre_seg - ms(1.0)) * up as f64).floor() as i64;
        let k_hi = ((pre_seg + ms(1.0)) * up as f64).ceil() as i64;
        let v: Vec<f64> = (k_lo..=k_hi).map(|k| fine_w[c].abs_at(k as f64 * step_f)).collect();
        let vmax = v.iter().cloned().fold(0.0, f64::max);
        if vmax <= 0.0 {
            continue;
        }
        let i = (1..v.len().saturating_sub(1)).find(|&i| v[i] >= 0.5 * vmax && v[i] >= v[i - 1] && v[i] >= v[i + 1]);
        if let Some(i) = i {
            let (d, _) = parabolic(&v, i);
            let lag = (k_lo as f64 + i as f64 + d) * step_f;
            env_t[c] = Some((lag - pre_seg) / fs * 1e6);
        }
    }

    // Robust fits: to the pipeline's picks (the validated ones, else those
    // before a validation that rejected them) and to the envelope peaks.
    let direction = inp.outcome.direction.as_ref();
    let (pick_arr, pick_source) = match (inp.outcome.arrivals.as_ref(), inp.raw) {
        (Some(a), _) => (Some(a), "picks"),
        (None, Some(r)) => (Some(r), "raw picks"),
        _ => (None, "none"),
    };
    let picks: [Option<f64>; CHANNELS] = match pick_arr {
        Some(a) => std::array::from_fn(|c| a.valid[c].then_some(a.a_us[c])),
        None => [None; CHANNELS],
    };
    let env_fit = envelope_fit(model, &env_t);
    let pick_fit = pick_arr.and_then(|a| pick_fit(model, a, (pick_source == "raw picks").then_some(&env_t)));
    let (fit, fit_source) = match (&pick_fit, &env_fit) {
        (Some(f), _) => (Some(f.clone()), pick_source),
        (None, Some(e)) => (Some(e.clone()), "envelope"),
        _ => (None, "none"),
    };
    let have_picks = fit_source == "picks" || fit_source == "raw picks";
    // Predicted direct arrival per channel in the fitted time base.
    let pred: [f64; CHANNELS] = match &fit {
        Some(f) => std::array::from_fn(|c| f.emission_us + geo_us(model, f.source_mm, c)),
        None => {
            let m = median(&env_t.iter().flatten().copied().collect::<Vec<_>>());
            std::array::from_fn(|c| env_t[c].unwrap_or(m))
        }
    };

    // Align that time base with the segment: maximise the summed PHAT power
    // of all used channels at their predicted arrivals.
    let align = |l0: f64| -> f64 { (0..CHANNELS).filter(|&c| used[c]).map(|c| fine_w[c].at(l0 + us(pred[c])).norm_sqr()).sum() };
    let mean_pred = (0..CHANNELS).map(|c| pred[c]).sum::<f64>() / CHANNELS as f64;
    let base = pre_seg - us(mean_pred);
    let half = ms(1.2);
    let k_lo = ((base - half) * up as f64).floor() as i64;
    let k_hi = ((base + half) * up as f64).ceil() as i64;
    let av: Vec<f64> = (k_lo..=k_hi).map(|k| align(k as f64 * step_f)).collect();
    let imax = (0..av.len()).max_by(|&a, &b| av[a].partial_cmp(&av[b]).unwrap()).unwrap_or(0);
    let (d, _) = parabolic(&av, imax);
    let l0 = (k_lo as f64 + imax as f64 + d) * step_f;
    // Per-channel display origin (segment lag of the predicted direct arrival).
    let origin: [f64; CHANNELS] = std::array::from_fn(|c| l0 + us(pred[c]));
    let env_rel: [Option<f64>; CHANNELS] = std::array::from_fn(|c| env_t[c].map(|t| (pre_seg + us(t) - origin[c]) / fs * 1e6));

    // ---------------------------------------------------------- A. echogram
    let dt_fine = 1e6 / (fs * up as f64);
    let grid = Grid::new(cfg.echo_ms.0 * 1000.0, cfg.echo_ms.1 * 1000.0, dt_fine * cfg.echo_step as f64);
    let detail = Grid::new(-cfg.detail_ms * 1000.0, cfg.detail_ms * 1000.0, dt_fine);
    let mut direct_peak = [[0.0f64; CHANNELS]; 2];
    let mut direct_t = [[0.0f64; CHANNELS]; 2];
    for f in 0..2 {
        for c in 0..CHANNELS {
            let k0 = (-300.0 / dt_fine).floor() as i64;
            let k1 = (300.0 / dt_fine).ceil() as i64;
            let v: Vec<f64> = (k0..=k1).map(|k| fine[f][c].abs_at(origin[c] + us(k as f64 * dt_fine))).collect();
            let i = (0..v.len()).max_by(|&a, &b| v[a].partial_cmp(&v[b]).unwrap()).unwrap();
            let (d, val) = parabolic(&v, i);
            direct_peak[f][c] = val;
            direct_t[f][c] = (k0 as f64 + i as f64 + d) * dt_fine;
        }
    }
    let refv: [f64; 2] = std::array::from_fn(|f| (0..CHANNELS).filter(|&c| used[c]).map(|c| direct_peak[f][c]).fold(1e-30, f64::max));
    let mut db: [Vec<Vec<f32>>; 2] = [Vec::new(), Vec::new()];
    let mut detail_db: [Vec<Vec<f32>>; 2] = [Vec::new(), Vec::new()];
    let mut detail_re: [Vec<Vec<f32>>; 2] = [Vec::new(), Vec::new()];
    let mut peaks: [Vec<Vec<EchoPeak>>; 2] = [Vec::new(), Vec::new()];
    for f in 0..2 {
        for c in 0..CHANNELS {
            let env: Vec<f64> = (0..grid.n).map(|k| fine[f][c].abs_at(origin[c] + us(grid.t(k)))).collect();
            db[f].push(env.iter().map(|v| db20(v / refv[f]) as f32).collect());
            let dv: Vec<Complex64> = (0..detail.n).map(|k| fine[f][c].at(origin[c] + us(detail.t(k)))).collect();
            detail_db[f].push(dv.iter().map(|v| db20(v.norm() / refv[f]) as f32).collect());
            let rowpk = direct_peak[f][c].max(1e-30);
            detail_re[f].push(dv.iter().map(|v| (v.re / rowpk) as f32).collect());
            // Other peaks: local maxima outside the direct main lobe.
            let mut pk: Vec<EchoPeak> = Vec::new();
            for k in 1..grid.n - 1 {
                let t = grid.t(k);
                if t < -500.0 || (t - direct_t[f][c]).abs() < 0.8 * 1e6 / (bhi - blo) {
                    continue;
                }
                if env[k] > env[k - 1] && env[k] >= env[k + 1] {
                    let (d, val) = parabolic(&env, k);
                    pk.push(EchoPeak { t_us: t + d * grid.dt_us, db: db20(val / refv[f]) });
                }
            }
            pk.sort_by(|a, b| b.db.partial_cmp(&a.db).unwrap());
            pk.truncate(cfg.n_peaks);
            peaks[f].push(pk);
        }
    }

    // --------------------------------------------------- B. sub-band correlogram
    // `nb` identical Hann windows of full width 2 * bw, centres bw apart, all
    // inside the call band (no truncated edge bands).
    let nb = cfg.bands.max(1);
    let bw = (bhi - blo) / (nb + 1) as f64;
    let centre = |b: usize| blo + (b + 1) as f64 * bw;
    let bands_hz: Vec<(f64, f64)> = (0..nb).map(|b| (centre(b) - 0.5 * bw, centre(b) + 0.5 * bw)).collect();
    let cup = cfg.cg_upsample;
    let dt_cg = 1e6 / (fs * cup as f64);
    let coarse = Grid::new(cfg.echo_ms.0 * 1000.0, cfg.echo_ms.1 * 1000.0, dt_cg * cfg.cg_step as f64);
    let fine_g = Grid::new(-cfg.cg_fine_ms * 1000.0, cfg.cg_fine_ms * 1000.0, dt_cg * cfg.cg_fine_step as f64);
    let (cj_lo, cj_hi) = ((lag_lo * cup as f64).floor() as i64, (lag_hi * cup as f64).ceil() as i64 + 2);
    let mut coarse_db = vec![Vec::with_capacity(nb); CHANNELS];
    let mut fine_db = vec![Vec::with_capacity(nb); CHANNELS];
    let mut band_arr = vec![vec![None; nb]; CHANNELS];
    let mut band_pk = vec![vec![f64::NEG_INFINITY; nb]; CHANNELS];
    for b in 0..nb {
        let fc = centre(b);
        let wb: Vec<f64> = (0..n)
            .map(|k| {
                let f = k as f64 * df;
                if k >= n / 2 || (f - fc).abs() >= bw {
                    0.0
                } else {
                    (PI * (f - fc) / (2.0 * bw)).cos().powi(2)
                }
            })
            .collect();
        // Whitened weights: every band has the same Hann shape whatever the
        // speaker and the chirp's end tapers do. Cauchy-Schwarz with weights v
        // keeps the coefficient <= 1 (1 = a delayed copy, flat speaker).
        let v: Vec<f64> = (0..n).map(|k| wb[k] * whiten[k]).collect();
        let et: f64 = (0..n).map(|k| tspec[k].norm_sqr() * v[k]).sum();
        for c in 0..CHANNELS {
            let ex: f64 = (0..n).map(|k| specs[c][k].norm_sqr() * v[k]).sum();
            let norm = (ex * et).sqrt().max(1e-30);
            let z: Vec<Complex64> = (0..n).map(|k| cross[c][k] * (v[k] / norm)).collect();
            let fz = upsampled(planner, &z, cup, cj_lo, cj_hi);
            coarse_db[c].push((0..coarse.n).map(|k| db20(fz.abs_at(origin[c] + us(coarse.t(k)))) as f32).collect::<Vec<f32>>());
            fine_db[c].push((0..fine_g.n).map(|k| db20(fz.abs_at(origin[c] + us(fine_g.t(k)))) as f32).collect::<Vec<f32>>());
            // Ridge position near the prediction.
            let ks = (cfg.cg_search_us / dt_cg).ceil() as i64;
            let v: Vec<f64> = (-ks..=ks).map(|k| fz.abs_at(origin[c] + us(k as f64 * dt_cg))).collect();
            let i = (0..v.len()).max_by(|&a, &b| v[a].partial_cmp(&v[b]).unwrap()).unwrap();
            let (d, val) = parabolic(&v, i);
            band_pk[c][b] = db20(val);
            // Only interior maxima are ridge positions.
            if i > 0 && i + 1 < v.len() {
                band_arr[c][b] = Some((i as f64 - ks as f64 + d) * dt_cg);
            }
        }
    }
    // Spread of band arrivals per channel (weights: coefficient^2, bands within 10 dB of the best).
    let spread = |c: usize, vals: &dyn Fn(usize) -> Option<f64>| -> (Option<f64>, Option<f64>) {
        let best = band_pk[c].iter().cloned().fold(f64::NEG_INFINITY, f64::max);
        let pts: Vec<(f64, f64)> = (0..nb).filter(|&b| band_pk[c][b] >= best - 10.0).filter_map(|b| vals(b).map(|t| (t, 10f64.powf(band_pk[c][b] / 10.0)))).collect();
        if pts.len() < 3 {
            return (None, None);
        }
        let sw: f64 = pts.iter().map(|p| p.1).sum();
        let mean = pts.iter().map(|p| p.0 * p.1).sum::<f64>() / sw;
        let var = pts.iter().map(|p| p.1 * (p.0 - mean).powi(2)).sum::<f64>() / sw;
        (Some(var.sqrt()), Some(mean))
    };
    let band_med: Vec<f64> = (0..nb).map(|b| median(&(0..CHANNELS).filter(|&c| used[c]).filter_map(|c| band_arr[c][b]).collect::<Vec<_>>())).collect();

    // ----------------------------------------------------------- C. SRP
    let srp_ch: Vec<usize> = (0..CHANNELS).filter(|&c| used[c]).collect();
    let cen = model.centroid();
    let (src, emis) = match &fit {
        Some(f) => (f.source_mm, f.emission_us),
        None => {
            let u = unit_from_az_el(0.0, 90.0);
            ([cen[0] + 1000.0 * u[0], cen[1] + 1000.0 * u[1], cen[2] + 1000.0 * u[2]], mean_pred - 1000.0 / model.c_mm_per_us)
        }
    };
    let r_d = dist(src, cen);
    // Segment lag of the direct arrival at the centroid.
    let t_cen = l0 + us(emis + r_d / model.c_mm_per_us);
    let px = cfg.srp_px.max(8);
    let rmax = (90.0 - cfg.srp_el_min_deg) / 90.0;
    let pix_dir = |i: usize, j: usize| -> Option<(f64, f64)> {
        let x = ((j as f64 + 0.5) / px as f64 * 2.0 - 1.0) * rmax;
        let y = (1.0 - (i as f64 + 0.5) / px as f64 * 2.0) * rmax;
        let r = x.hypot(y);
        (r <= rmax).then(|| (y.atan2(x).to_degrees().rem_euclid(360.0), 90.0 - 90.0 * r))
    };
    let dt_srp = dt_fine * 2.0;
    // Direct-path suppression for the later slices: the direct pulse is
    // ~2/B wide (Hann), so its tail fills the first slices after it. In the
    // frame aligned on each channel's direct arrival the direct sound is the
    // same pulse m(t) on every channel (times a complex gain g_c), so
    // subtracting g_c m(t) is a spatial null on the direct direction. It is
    // applied only within the pulse's support (|t| <= 2/B, cos^2 taper to 4/B):
    // later sound from near the direct direction (e.g. a wall behind the
    // phone) is kept.
    let pulse_us = 1e6 / (bhi - blo);
    let fine_sup: Vec<Fine> = {
        let a: Vec<Complex64> = (0..CHANNELS).map(|c| if used[c] { fine_w[c].at(origin[c]) } else { Complex64::new(0.0, 0.0) }).collect();
        let aref = ((0..CHANNELS).filter(|&c| used[c]).map(|c| a[c].norm_sqr()).sum::<f64>() / srp_ch.len().max(1) as f64).sqrt().max(1e-30);
        let g: Vec<Complex64> = a.iter().map(|x| x / aref).collect();
        let gg: f64 = srp_ch.iter().map(|&c| g[c].norm_sqr()).sum::<f64>().max(1e-30);
        let (t_in, t_out) = (us(2.0 * pulse_us), us(4.0 * pulse_us));
        let km = (t_out * up as f64).ceil() as i64;
        // Common pulse on the fine grid, t = k / up samples from the direct arrival.
        let mpulse: Vec<Complex64> = (-km..=km)
            .map(|k| srp_ch.iter().map(|&c| g[c].conj() * fine_w[c].at(origin[c] + k as f64 * step_f)).sum::<Complex64>() / gg)
            .collect();
        (0..CHANNELS)
            .map(|c| {
                let mut v = fine_w[c].v.clone();
                if used[c] {
                    for (i, x) in v.iter_mut().enumerate() {
                        let t = (fine_w[c].j_lo + i as i64) as f64 * step_f - origin[c];
                        if t.abs() >= t_out {
                            continue;
                        }
                        let w = if t.abs() <= t_in { 1.0 } else { (0.5 * PI * (t.abs() - t_in) / (t_out - t_in)).cos().powi(2) };
                        let xk = t * up as f64 + km as f64;
                        let k0 = xk.floor() as usize;
                        let f = xk - k0 as f64;
                        if k0 + 1 < mpulse.len() {
                            *x -= g[c] * (mpulse[k0] * (1.0 - f) + mpulse[k0 + 1] * f) * w;
                        }
                    }
                }
                Fine { up: fine_w[c].up, j_lo: fine_w[c].j_lo, v }
            })
            .collect()
    };
    let srp_power = |u: [f64; 3], rng: f64, ta: f64, tb: f64| -> (f64, f64) {
        let sig = if ta >= 0.0 { &fine_sup } else { &fine_w };
        let sp = [cen[0] + rng * u[0], cen[1] + rng * u[1], cen[2] + rng * u[2]];
        let offs: Vec<f64> = srp_ch.iter().map(|&c| us((dist(sp, model.pos_mm[c]) - rng) / model.c_mm_per_us + model.delay_us[c])).collect();
        let m = ((tb - ta) / dt_srp).round().max(1.0) as usize;
        let (mut p, mut s) = (0.0, 0.0);
        for k in 0..m {
            let t = t_cen + us(ta + (k as f64 + 0.5) * dt_srp);
            let mut z = Complex64::new(0.0, 0.0);
            for (i, &c) in srp_ch.iter().enumerate() {
                let v = sig[c].at(t + offs[i]);
                z += v;
                s += v.norm_sqr();
            }
            p += z.norm_sqr();
        }
        (p - s, s)
    };
    let mut slices = Vec::new();
    let mut direct_level = None;
    for &(a, b) in &cfg.slices_ms {
        let (ta, tb) = (a * 1000.0, b * 1000.0);
        let rng = (r_d + model.c_mm_per_us * 0.5 * (ta + tb)).max(100.0);
        let mut img = vec![f32::NAN; px * px];
        let mut cross = vec![f64::NAN; px * px];
        let mut best = (f64::NEG_INFINITY, 0.0, 0.0, 0.0);
        for i in 0..px {
            for j in 0..px {
                if let Some((az, el)) = pix_dir(i, j) {
                    let (cp, sp) = srp_power(unit_from_az_el(az, el), rng, ta, tb);
                    cross[i * px + j] = cp;
                    if cp > best.0 {
                        best = (cp, az, el, sp);
                    }
                }
            }
        }
        // Refine the peak on a 1 deg grid around the best pixel.
        let (mut bc, mut baz, mut bel, mut bs) = best;
        let (az0, el0) = (best.1, best.2);
        for da in -5..=5 {
            for de in -5..=5 {
                let el = (el0 + de as f64).clamp(cfg.srp_el_min_deg, 90.0);
                let az = az0 + da as f64 / el.to_radians().cos().max(0.2);
                let (cp, sp) = srp_power(unit_from_az_el(az, el), rng, ta, tb);
                if cp > bc {
                    (bc, baz, bel, bs) = (cp, az.rem_euclid(360.0), el, sp);
                }
            }
        }
        let peak = bc.max(1e-30);
        for (v, cp) in img.iter_mut().zip(&cross) {
            if cp.is_finite() {
                *v = (10.0 * (cp.max(peak * 1e-6) / peak).log10()) as f32;
            }
        }
        let dl = *direct_level.get_or_insert(peak);
        let nch = srp_ch.len().max(2) as f64;
        slices.push(SrpSlice {
            t0_ms: a,
            t1_ms: b,
            range_mm: rng,
            level_db: if bc > 0.0 { 10.0 * (bc / dl).log10() } else { -60.0 },
            peak_az_deg: baz,
            peak_el_deg: bel,
            peak_coherence: if bs > 0.0 { bc / ((nch - 1.0) * bs) } else { 0.0 },
            direct_suppressed: ta >= 0.0,
            img_db: img,
        });
    }

    // ---------------------------------------------------------- channels
    let pipe_res: [Option<f64>; CHANNELS] = match (direction, inp.outcome.arrivals.as_ref()) {
        (Some(d), Some(a)) => std::array::from_fn(|c| a.valid[c].then(|| a.a_us[c] - d.emission_us - geo_us(model, d.source_mm, c))),
        _ => [None; CHANNELS],
    };
    // What the geometric validation did, and where re-picked or dropped
    // channels' picks were before it (raw arrivals are in their own time
    // base: offset by the median difference over the channels it kept as
    // they were).
    let (repicked, dropped) = match inp.outcome.arrivals.as_ref() {
        Some(a) => (a.repicked, a.dropped),
        None => ([false; CHANNELS], [false; CHANNELS]),
    };
    let raw_us: [Option<f64>; CHANNELS] = match (inp.outcome.arrivals.as_ref(), inp.raw) {
        (Some(a), Some(r)) if fit_source == "picks" => {
            let same: Vec<f64> = (0..CHANNELS).filter(|&c| a.valid[c] && r.valid[c] && !a.repicked[c]).map(|c| r.a_us[c] - a.a_us[c]).collect();
            let off = median(&same);
            std::array::from_fn(|c| ((a.repicked[c] || a.dropped[c]) && r.valid[c] && !same.is_empty()).then(|| r.a_us[c] - off - pred[c]))
        }
        _ => [None; CHANNELS],
    };
    let channels: Vec<ChannelReturns> = (0..CHANNELS)
        .map(|c| {
            let pick = if have_picks { picks[c].map(|t| t - pred[c]) } else { None };
            let flag = match pick {
                None => Flag::None,
                Some(r) if r.abs() > cfg.bad_us => Flag::Bad,
                Some(r) if r.abs() > cfg.warn_us => Flag::Warn,
                Some(_) => Flag::Ok,
            };
            let (sp, mean) = spread(c, &|b| band_arr[c][b]);
            let (sp_rel, _) = spread(c, &|b| band_arr[c][b].map(|t| t - band_med[b]));
            ChannelReturns {
                channel: c,
                used: used[c],
                snr_db: inp.outcome.channel_snr_db.get(c).copied().unwrap_or(0.0),
                level_dbfs: inp.outcome.level_dbfs[c],
                clipped: inp.outcome.clipped[c],
                pick_us: pick,
                pipeline_res_us: pipe_res[c],
                flag,
                repicked: repicked[c],
                dropped: dropped[c],
                raw_us: raw_us[c],
                fit_weight: fit.as_ref().map(|f| f.weight[c]).unwrap_or(0.0),
                env_us: env_rel[c],
                direct_db: [db20(direct_peak[0][c] / refv[0]), db20(direct_peak[1][c] / refv[1])],
                peaks: [peaks[0][c].clone(), peaks[1][c].clone()],
                band_arrival_us: band_arr[c].clone(),
                band_peak_db: band_pk[c].clone(),
                band_spread_us: sp,
                band_spread_rel_us: sp_rel,
                band_delay_us: mean,
            }
        })
        .collect();

    let dir_of = |f: &SourceFit| unit_from_az_el(f.az_deg, f.el_deg);
    Returns {
        fs,
        band_hz: (blo, bhi),
        pulse_us: 1e6 / (bhi - blo),
        c_mm_per_us: model.c_mm_per_us,
        fit_source: fit_source.into(),
        fit_vs_pipeline_deg: match (&fit, direction) {
            (Some(f), Some(d)) => Some(angle_between_deg(dir_of(f), unit_from_az_el(d.az_deg, d.el_deg))),
            _ => None,
        },
        fit_vs_env_deg: match (&fit, &env_fit) {
            (Some(f), Some(e)) => Some(angle_between_deg(dir_of(f), dir_of(e))),
            _ => None,
        },
        first_arrival_us: {
            let e: Vec<f64> = (0..CHANNELS).filter(|&c| used[c]).filter_map(|c| env_rel[c]).collect();
            let m = median(&e);
            (e.len() >= 4 && m < -2.0 * pulse_us).then_some(m)
        },
        fit_vs_srp_deg: match (&fit, slices.first()) {
            (Some(f), Some(d)) if d.t0_ms < 0.0 => Some(angle_between_deg(dir_of(f), unit_from_az_el(d.peak_az_deg, d.peak_el_deg))),
            _ => None,
        },
        fit,
        env_fit,
        channels,
        echogram: Echogram { grid, db, detail, detail_db, detail_re },
        correlogram: Correlogram { bands_hz, coarse, fine: fine_g, coarse_db, fine_db },
        srp: Srp { px, el_min_deg: cfg.srp_el_min_deg, slices, channels_used: srp_ch.len() },
        direct_frame: inp.first_frame + s0 as f64 + t_cen,
    }
}

// ------------------------------------------------------------- one probe

/// What the calibration's per-call processing makes of one call, plus its returns.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ProbeOutcome {
    /// [`session::process_call`] on the window, exactly as for a calibration
    /// call (picks, validation, direction, accept/reject); `None` if the
    /// window is too short.
    pub call: Option<CallOutcome>,
    /// Arrivals before the geometric validation ([`raw_arrivals`]), when it
    /// re-picked or dropped a channel or rejected the call's arrivals.
    pub raw_arrivals: Option<Arrivals>,
    /// Would the calibration pipeline accept this call?
    pub accepted: bool,
    pub reject: Option<String>,
    pub returns: Option<Returns>,
    /// Early vs late part of the call ([`motion::estimate`], raw: no
    /// stationary bias subtracted), or why there is none.
    #[serde(default)]
    pub motion: Option<MotionEstimate>,
    #[serde(default)]
    pub motion_error: Option<String>,
}

impl ProbeOutcome {
    pub fn direction(&self) -> Option<&DirectionEstimate> {
        self.call.as_ref().and_then(|o| o.direction.as_ref())
    }
    pub fn arrivals(&self) -> Option<&Arrivals> {
        self.call.as_ref().and_then(|o| o.arrivals.as_ref())
    }
}

/// Run the calibration's per-call processing on one search window
/// ([`session::process_call`], the function the server's session and
/// `pacal-reprocess` run for every call; only the session-level duplicate
/// check and the solve are not part of it), then `compute`. No surface
/// height: it only sets the solver weight of a call, which a probe has no use
/// for.
#[allow(clippy::too_many_arguments)]
pub fn analyze_probe(planner: &mut FftPlanner<f64>, chans: &[Vec<f64>], first_frame: f64, fs: f64, call: &CallSpec, model: &ArrayModel, gap: bool, cfg: &ReturnsConfig) -> ProbeOutcome {
    let Some(o) = session::process_call(planner, chans, first_frame, fs, call, model, None, gap) else {
        return ProbeOutcome { call: None, raw_arrivals: None, accepted: false, reject: Some("window too short".into()), returns: None, motion: None, motion_error: Some("window too short".into()) };
    };
    let raw = raw_arrivals(planner, chans, first_frame, fs, call, model, &o);
    let returns = compute(planner, &ReturnsInput { chans, first_frame, fs, call, model, outcome: &o, raw: raw.as_ref() }, cfg);
    let (motion, motion_error) = match motion_of(planner, chans, first_frame, fs, call, model, &o, cfg.motion_fraction) {
        Ok(m) => (Some(m), None),
        Err(e) => (None, Some(e)),
    };
    ProbeOutcome { accepted: o.ok, reject: o.reject.clone(), call: Some(o), raw_arrivals: raw, returns: Some(returns), motion, motion_error }
}

/// The Motion view's estimate for an analysed call at fraction `f`
/// ([`motion::estimate`] with the default settings).
#[allow(clippy::too_many_arguments)]
pub fn motion_of(planner: &mut FftPlanner<f64>, chans: &[Vec<f64>], first_frame: f64, fs: f64, call: &CallSpec, model: &ArrayModel, o: &CallOutcome, f: f64) -> Result<MotionEstimate, String> {
    if o.snr_db < MIN_SNR_DB {
        return Err("no call found".into());
    }
    motion::estimate(planner, chans, first_frame, fs, call, model, o, &MotionConfig { fraction: f, ..MotionConfig::default() })
}

/// The call's arrivals before the geometric validation: the same pipeline
/// with the validation off, which is identical up to that step. Only
/// computed when it matters: the validation re-picked or dropped a channel,
/// or a detected call ended without arrivals (the validation rejected them;
/// if an earlier step failed, this finds none either).
pub fn raw_arrivals(planner: &mut FftPlanner<f64>, chans: &[Vec<f64>], first_frame: f64, fs: f64, call: &CallSpec, model: &ArrayModel, o: &CallOutcome) -> Option<Arrivals> {
    let wanted = match &o.arrivals {
        Some(a) => a.repicked.iter().chain(&a.dropped).any(|&x| x),
        None => o.snr_db >= MIN_SNR_DB,
    };
    if !wanted {
        return None;
    }
    let cfg = TdoaConfig { geo_check: false, diagnostics: false, ..TdoaConfig::default() };
    pipeline::analyze_with(planner, chans, first_frame, fs, call, model, [false; CHANNELS], &cfg)?.arrivals
}

// ------------------------------------------------------------- payload

/// Standard base64 (RFC 4648, with padding).
pub fn base64(bytes: &[u8]) -> String {
    const A: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut s = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for ch in bytes.chunks(3) {
        let b = [ch[0], *ch.get(1).unwrap_or(&0), *ch.get(2).unwrap_or(&0)];
        let v = (b[0] as u32) << 16 | (b[1] as u32) << 8 | b[2] as u32;
        s.push(A[(v >> 18) as usize & 63] as char);
        s.push(A[(v >> 12) as usize & 63] as char);
        s.push(if ch.len() > 1 { A[(v >> 6) as usize & 63] as char } else { '=' });
        s.push(if ch.len() > 2 { A[v as usize & 63] as char } else { '=' });
    }
    s
}

/// dB (floor..0) -> 0..255; NaN -> 0.
fn q_db(v: f32, floor: f64) -> u8 {
    if !v.is_finite() {
        return 0;
    }
    (255.0 * (1.0 - v as f64 / floor)).round().clamp(0.0, 255.0) as u8
}

fn b64_db(rows: &[Vec<f32>], floor: f64) -> Vec<String> {
    rows.iter().map(|r| base64(&r.iter().map(|&v| q_db(v, floor)).collect::<Vec<u8>>())).collect()
}

fn r1(x: f64) -> f64 {
    (x * 10.0).round() / 10.0
}
fn r2(x: f64) -> f64 {
    (x * 100.0).round() / 100.0
}

#[derive(Clone, Debug, Serialize)]
pub struct PayloadChannel {
    pub c: usize,
    pub port: String,
    pub station: u32,
    pub used: bool,
    pub snr_db: f64,
    pub level_dbfs: f64,
    pub clipped: bool,
    pub pick_us: Option<f64>,
    pub pipe_res_us: Option<f64>,
    pub flag: Flag,
    /// Re-picked / dropped by the geometric validation; `raw_us`: the pick
    /// before it (re the prediction), for those channels.
    pub repicked: bool,
    pub dropped: bool,
    pub raw_us: Option<f64>,
    pub weight: f64,
    pub env_us: Option<f64>,
    /// Direct peak dB [plain, phat].
    pub direct_db: [f64; 2],
    /// [[t_us, db], ...] per filter.
    pub peaks: [Vec<[f64; 2]>; 2],
    pub band_us: Vec<Option<f64>>,
    pub band_db: Vec<f64>,
    pub spread_us: Option<f64>,
    pub spread_rel_us: Option<f64>,
    pub band_delay_us: Option<f64>,
}

#[derive(Clone, Debug, Serialize)]
pub struct PayloadFit {
    pub az: f64,
    pub el: f64,
    pub range_mm: f64,
    pub rms_us: f64,
    pub inliers: usize,
    pub observed: usize,
}

/// Time grid of a payload image or trace.
#[derive(Clone, Debug, Serialize)]
pub struct PayloadGrid {
    pub t0_us: f64,
    pub dt_us: f64,
    pub n: usize,
}

impl From<&Grid> for PayloadGrid {
    fn from(g: &Grid) -> Self {
        Self { t0_us: r2(g.t0_us), dt_us: g.dt_us, n: g.n }
    }
}

/// Echogram rows: per channel (index = stream channel) base64 of u8 =
/// 255 * (1 - dB / floor_db) (0 = at or below the floor).
#[derive(Clone, Debug, Serialize)]
pub struct PayloadEcho {
    #[serde(flatten)]
    pub grid: PayloadGrid,
    pub floor_db: f64,
    pub plain: Vec<String>,
    pub phat: Vec<String>,
    pub detail: PayloadDetail,
}

/// Fine +-detail_ms rows: envelope as above, real part as u8 = 127.5 + 127 x
/// (re / the row's direct peak), clamped.
#[derive(Clone, Debug, Serialize)]
pub struct PayloadDetail {
    #[serde(flatten)]
    pub grid: PayloadGrid,
    pub plain: Vec<String>,
    pub phat: Vec<String>,
    pub plain_re: Vec<String>,
    pub phat_re: Vec<String>,
}

/// Correlogram images per channel: `bands` rows of `n` u8 (band 0 = lowest
/// frequency first), dB re a perfect copy over floor_db.
#[derive(Clone, Debug, Serialize)]
pub struct PayloadImages {
    #[serde(flatten)]
    pub grid: PayloadGrid,
    pub img: Vec<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct PayloadCg {
    pub bands: Vec<[f64; 2]>,
    pub floor_db: f64,
    pub coarse: PayloadImages,
    pub fine: PayloadImages,
}

#[derive(Clone, Debug, Serialize)]
pub struct PayloadSlice {
    pub t0_ms: f64,
    pub t1_ms: f64,
    pub range_mm: f64,
    pub level_db: f64,
    pub az: f64,
    pub el: f64,
    pub coh: f64,
    /// px x px row-major u8, dB re the slice peak over floor_db; pixel (i, j)
    /// is at x = ((j + 0.5) / px * 2 - 1) r_max, y = (1 - (i + 0.5) / px * 2) r_max
    /// in sky-plot units (horizon = 1, r_max = (90 - el_min) / 90, +Y up).
    pub img: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct PayloadSrp {
    pub px: usize,
    pub el_min: f64,
    pub floor_db: f64,
    pub channels: usize,
    pub slices: Vec<PayloadSlice>,
}

/// Compact form for the phone: u8 images in base64, rounded numbers.
#[derive(Clone, Debug, Serialize)]
pub struct ReturnsPayload {
    pub band: [f64; 2],
    pub pulse_us: f64,
    pub fit_source: String,
    pub fit: Option<PayloadFit>,
    pub env_fit: Option<PayloadFit>,
    pub fit_vs_pipeline_deg: Option<f64>,
    pub fit_vs_env_deg: Option<f64>,
    pub fit_vs_srp_deg: Option<f64>,
    pub first_arrival_us: Option<f64>,
    pub ch: Vec<PayloadChannel>,
    pub echo: PayloadEcho,
    pub cg: PayloadCg,
    pub srp: PayloadSrp,
}

pub const ECHO_FLOOR_DB: f64 = -60.0;
pub const CG_FLOOR_DB: f64 = -40.0;
pub const SRP_FLOOR_DB: f64 = -30.0;

pub fn payload(r: &Returns, geom: &Geometry) -> ReturnsPayload {
    let pf = |f: &SourceFit| PayloadFit { az: r2(f.az_deg), el: r2(f.el_deg), range_mm: f.range_mm.round(), rms_us: r2(f.rms_us), inliers: f.inliers, observed: f.observed };
    let e = &r.echogram;
    let q_re = |rows: &[Vec<f32>]| -> Vec<String> { rows.iter().map(|row| base64(&row.iter().map(|&v| (127.5 + 127.0 * (v as f64).clamp(-1.0, 1.0)).round() as u8).collect::<Vec<u8>>())).collect() };
    let echo = PayloadEcho {
        grid: (&e.grid).into(),
        floor_db: ECHO_FLOOR_DB,
        plain: b64_db(&e.db[0], ECHO_FLOOR_DB),
        phat: b64_db(&e.db[1], ECHO_FLOOR_DB),
        detail: PayloadDetail {
            grid: (&e.detail).into(),
            plain: b64_db(&e.detail_db[0], ECHO_FLOOR_DB),
            phat: b64_db(&e.detail_db[1], ECHO_FLOOR_DB),
            plain_re: q_re(&e.detail_re[0]),
            phat_re: q_re(&e.detail_re[1]),
        },
    };
    let cg = &r.correlogram;
    let img = |data: &Vec<Vec<Vec<f32>>>| -> Vec<String> {
        data.iter().map(|bands| base64(&bands.iter().flat_map(|row| row.iter().map(|&v| q_db(v, CG_FLOOR_DB))).collect::<Vec<u8>>())).collect()
    };
    let cgv = PayloadCg {
        bands: cg.bands_hz.iter().map(|b| [b.0.round(), b.1.round()]).collect(),
        floor_db: CG_FLOOR_DB,
        coarse: PayloadImages { grid: (&cg.coarse).into(), img: img(&cg.coarse_db) },
        fine: PayloadImages { grid: (&cg.fine).into(), img: img(&cg.fine_db) },
    };
    let srp = PayloadSrp {
        px: r.srp.px,
        el_min: r.srp.el_min_deg,
        floor_db: SRP_FLOOR_DB,
        channels: r.srp.channels_used,
        slices: r
            .srp
            .slices
            .iter()
            .map(|s| PayloadSlice {
                t0_ms: s.t0_ms,
                t1_ms: s.t1_ms,
                range_mm: s.range_mm.round(),
                level_db: r1(s.level_db),
                az: r1(s.peak_az_deg),
                el: r1(s.peak_el_deg),
                coh: r2(s.peak_coherence),
                img: base64(&s.img_db.iter().map(|&v| q_db(v, SRP_FLOOR_DB)).collect::<Vec<u8>>()),
            })
            .collect(),
    };
    ReturnsPayload {
        band: [r.band_hz.0, r.band_hz.1],
        pulse_us: r1(r.pulse_us),
        fit_source: r.fit_source.clone(),
        fit: r.fit.as_ref().map(pf),
        env_fit: r.env_fit.as_ref().map(pf),
        fit_vs_pipeline_deg: r.fit_vs_pipeline_deg.map(r2),
        fit_vs_env_deg: r.fit_vs_env_deg.map(r2),
        fit_vs_srp_deg: r.fit_vs_srp_deg.map(r2),
        first_arrival_us: r.first_arrival_us.map(r1),
        ch: r
            .channels
            .iter()
            .map(|c| PayloadChannel {
                c: c.channel,
                port: geom.mics.get(c.channel).map(|m| m.port.clone()).unwrap_or_default(),
                station: geom.mics.get(c.channel).map(|m| m.station).unwrap_or(0),
                used: c.used,
                snr_db: r1(c.snr_db),
                level_dbfs: r1(c.level_dbfs),
                clipped: c.clipped,
                pick_us: c.pick_us.map(r2),
                pipe_res_us: c.pipeline_res_us.map(r2),
                flag: c.flag,
                repicked: c.repicked,
                dropped: c.dropped,
                raw_us: c.raw_us.map(r2),
                weight: r2(c.fit_weight),
                env_us: c.env_us.map(r2),
                direct_db: [r1(c.direct_db[0]), r1(c.direct_db[1])],
                peaks: [c.peaks[0].iter().map(|p| [r1(p.t_us), r1(p.db)]).collect(), c.peaks[1].iter().map(|p| [r1(p.t_us), r1(p.db)]).collect()],
                band_us: c.band_arrival_us.iter().map(|v| v.map(r1)).collect(),
                band_db: c.band_peak_db.iter().map(|v| r1(v.max(-99.0))).collect(),
                spread_us: c.band_spread_us.map(r1),
                spread_rel_us: c.band_spread_rel_us.map(r1),
                band_delay_us: c.band_delay_us.map(r1),
            })
            .collect(),
        echo,
        cg: cgv,
        srp,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::direction;
    use crate::dsp::ifft;
    use crate::geometry::sound_speed_mm_per_us;

    const FS: f64 = 24_000.0;
    const FIRST: f64 = 100_000.0;

    /// Plane reflector n . x = d (n unit) with amplitude coefficient.
    #[derive(Clone, Copy)]
    struct Plane {
        n: [f64; 3],
        d: f64,
        coef: f64,
    }

    fn image(s: [f64; 3], p: &Plane) -> [f64; 3] {
        let k = 2.0 * (p.n[0] * s[0] + p.n[1] * s[1] + p.n[2] * s[2] - p.d);
        [s[0] - k * p.n[0], s[1] - k * p.n[1], s[2] - k * p.n[2]]
    }

    fn model() -> ArrayModel {
        let g = Geometry::nominal();
        ArrayModel { pos_mm: std::array::from_fn(|i| g.mics[i].pos_mm), delay_us: [0.0; CHANNELS], c_mm_per_us: sound_speed_mm_per_us(21.0), model_sigma_us: 4.0, calibrated: false }
    }

    fn at(cen: [f64; 3], az: f64, el: f64, r: f64) -> [f64; 3] {
        let u = unit_from_az_el(az, el);
        [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]]
    }

    /// 0.65 s window at 24 kHz: the call emitted at 0.125 s from `src`, direct
    /// path plus one first-order image per plane, 1/r spreading, exact
    /// fractional delays, white noise.
    fn render(m: &ArrayModel, call: &CallSpec, src: [f64; 3], planes: &[Plane], noise: f64, seed: u64) -> Vec<Vec<f64>> {
        let len = 15_600;
        let n = next_pow2(len + 64);
        let mut p = FftPlanner::new();
        let tspec = fft_real(&mut p, &call.synth(FS), n);
        let mut rng = seed | 1;
        let mut gauss = move || {
            let mut u = || {
                rng ^= rng >> 12;
                rng ^= rng << 25;
                rng ^= rng >> 27;
                (rng.wrapping_mul(0x2545_F491_4F6C_DD1D) >> 11) as f64 / (1u64 << 53) as f64
            };
            let (a, b) = (u() + 1e-300, u());
            (-2.0 * a.ln()).sqrt() * (2.0 * PI * b).cos()
        };
        let mut paths = vec![(src, 1.0)];
        paths.extend(planes.iter().map(|pl| (image(src, pl), pl.coef)));
        (0..CHANNELS)
            .map(|c| {
                let mut y = vec![Complex64::new(0.0, 0.0); n];
                for &(s, coef) in &paths {
                    let r = dist(s, m.pos_mm[c]);
                    let delay = 3000.0 + r / m.c_mm_per_us * 1e-6 * FS;
                    let amp = 2000.0 * coef * 1000.0 / r;
                    for k in 0..n {
                        let f = if k <= n / 2 { k as f64 } else { k as f64 - n as f64 };
                        let ph = -2.0 * PI * f * delay / n as f64;
                        y[k] += tspec[k] * Complex64::new(ph.cos(), ph.sin()) * amp;
                    }
                }
                y[n / 2] = Complex64::new(0.0, 0.0);
                ifft(&mut p, y)[..len].iter().map(|v| v.re + noise * gauss()).collect()
            })
            .collect()
    }

    struct Run {
        o: CallOutcome,
        dir: DirectionEstimate,
        r: Returns,
    }

    /// The call through `session::process_call` (accepted), its picks then
    /// edited (e.g. slipped by a carrier cycle: what the geometric validation
    /// catches) and its direction re-estimated, then `compute`.
    fn run(m: &ArrayModel, chans: &[Vec<f64>], call: &CallSpec, edit: impl Fn(&mut Arrivals)) -> Run {
        let mut p = FftPlanner::new();
        let mut o = session::process_call(&mut p, chans, FIRST, FS, call, m, None, false).unwrap();
        assert!(o.ok, "{:?}", o.reject);
        edit(o.arrivals.as_mut().unwrap());
        let dir = direction::estimate(m, o.arrivals.as_ref().unwrap());
        o.direction = Some(dir.clone());
        let r = compute(&mut p, &ReturnsInput { chans, first_frame: FIRST, fs: FS, call, model: m, outcome: &o, raw: None }, &ReturnsConfig::default());
        Run { o, dir, r }
    }

    fn dir_err(az: f64, el: f64, truth: [f64; 3], cen: [f64; 3]) -> f64 {
        angle_between_deg(unit_from_az_el(az, el), [truth[0] - cen[0], truth[1] - cen[1], truth[2] - cen[2]])
    }

    /// A ceiling echo and (separately) a wall echo show up at the right delay
    /// in the echogram and the correlogram of every channel, and at the right
    /// direction and level in the spatial slices. (Each echo is > 1.6 ms after
    /// the direct sound: sub-band ridges are ~1/band spacing wide, so nearer
    /// echoes show as interference in B rather than as a separate ridge.)
    #[test]
    fn echoes_appear_in_all_views() {
        let m = model();
        let cen = m.centroid();
        let call = CallSpec::default();
        let src = at(cen, 30.0, 25.0, 1200.0);
        let ceiling = Plane { n: [0.0, 0.0, 1.0], d: cen[2] + 1025.0, coef: 0.6 };
        let wall = Plane { n: [1.0, 0.0, 0.0], d: cen[0] - 700.0, coef: 0.5 };
        for (pl, name) in [(&ceiling, "ceiling"), (&wall, "wall")] {
            let chans = render(&m, &call, src, &[*pl], 2.0, 7);
            let Run { r, .. } = run(&m, &chans, &call, |_| {});
            assert_eq!(r.fit_source, "picks");
            let fit = r.fit.as_ref().unwrap();
            assert!(dir_err(fit.az_deg, fit.el_deg, src, cen) < 1.0, "fit {} {}", fit.az_deg, fit.el_deg);
            let c = m.c_mm_per_us;
            let img = image(src, pl);
            for ch in &r.channels {
                assert_eq!(ch.flag, Flag::Ok, "channel {} pick {:?}", ch.channel, ch.pick_us);
                let mp = m.pos_mm[ch.channel];
                let want_t = (dist(img, mp) - dist(src, mp)) / c;
                let want_db = 20.0 * (pl.coef * dist(src, mp) / dist(img, mp)).log10();
                for f in 0..2 {
                    // A: the strongest other peak is the echo (both filters; PHAT
                    // roughly halves a weak echo, so its level is not checked).
                    let pk = ch.peaks[f][0];
                    assert!((pk.t_us - want_t).abs() < 5.0, "{name} ch {} filter {f}: peak {:?}, want {want_t:.1} us", ch.channel, ch.peaks[f]);
                    let rel = pk.db - ch.direct_db[f];
                    assert!(f == 1 || (rel - want_db).abs() < 1.5, "{name} ch {} level {rel:.1} dB, want {want_db:.1}", ch.channel);
                }
                // B: (nearly) every band has a ridge (local maximum) there. Its
                // position is good to ~+-100 us: the direct ridge's first
                // sidelobe (-31 dB) still overlaps an echo 2 ms later.
                let g = &r.correlogram.coarse;
                let k = ((want_t - g.t0_us) / g.dt_us).round() as usize;
                let mut misses = Vec::new();
                for b in 0..r.correlogram.bands_hz.len() {
                    let row: Vec<f64> = r.correlogram.coarse_db[ch.channel][b].iter().map(|&v| v as f64).collect();
                    let (lo, hi) = (k - 3, k + 3);
                    let imax = (lo..=hi).max_by(|&a, &b| row[a].partial_cmp(&row[b]).unwrap()).unwrap();
                    let (d, vmax) = parabolic(&row, imax);
                    let t_ridge = g.t(imax) + d * g.dt_us;
                    if std::env::var("RET_DEBUG").is_ok() {
                        eprintln!("{name} ch {} band {b}: ridge {t_ridge:.0} want {want_t:.0} edge {} v {vmax:.1} want {want_db:.1}", ch.channel, imax == lo || imax == hi);
                        continue;
                    }
                    if !(imax > lo && imax < hi && (t_ridge - want_t).abs() <= 150.0 && (vmax - want_db).abs() < 3.0) {
                        misses.push((b, t_ridge.round(), (vmax * 10.0).round() / 10.0));
                    }
                }
                assert!(misses.len() <= 1, "{name} ch {}: want {want_t:.0} us {want_db:.1} dB; bands off: {misses:?}", ch.channel);
                // The direct ridge is straight and the envelope peak on the prediction.
                assert!(ch.band_spread_rel_us.unwrap() < 10.0, "ch {} spread {:?}", ch.channel, ch.band_spread_rel_us);
                assert!(ch.env_us.unwrap().abs() < 5.0, "ch {} env {:?}", ch.channel, ch.env_us);
            }
            // C: the slice holding the echo peaks at the image direction, at the echo's level.
            let t_cen = (dist(img, cen) - dist(src, cen)) / c / 1000.0;
            let s = r.srp.slices.iter().find(|s| s.t0_ms <= t_cen && t_cen < s.t1_ms).unwrap();
            let err = dir_err(s.peak_az_deg, s.peak_el_deg, img, cen);
            let want_db = 20.0 * (pl.coef * dist(src, cen) / dist(img, cen)).log10();
            assert!(err < 4.0, "{name}: slice {}-{} ms peak az {:.1} el {:.1}, {err:.1} deg off", s.t0_ms, s.t1_ms, s.peak_az_deg, s.peak_el_deg);
            assert!((s.level_db - want_db).abs() < 2.0, "{name}: level {:.1} dB, want {want_db:.1}", s.level_db);
            assert!(s.peak_coherence > 0.7, "{name}: coherence {}", s.peak_coherence);
            let d = &r.srp.slices[0];
            assert!(dir_err(d.peak_az_deg, d.peak_el_deg, src, cen) < 2.0, "direct slice peak {} {}", d.peak_az_deg, d.peak_el_deg);
            assert!(d.level_db.abs() < 1e-9 && d.peak_coherence > 0.8);
            // Slices without an echo stay well below.
            for o in r.srp.slices.iter().skip(1).filter(|o| !std::ptr::eq(*o, s)) {
                assert!(o.level_db < want_db - 6.0, "{name}: slice {}-{} ms at {:.1} dB", o.t0_ms, o.t1_ms, o.level_db);
            }
        }
    }

    /// A pick one carrier cycle off (what GCC aliasing does) is flagged on its
    /// own channel; the robust fit is not dragged along like the pipeline's.
    #[test]
    fn aliased_pick_stands_out() {
        let m = model();
        let cen = m.centroid();
        let call = CallSpec::default();
        let src = at(cen, 200.0, 40.0, 900.0);
        let chans = render(&m, &call, src, &[], 2.0, 11);
        let cycle = 1e6 / 6000.0;
        let Run { r, dir, o } = run(&m, &chans, &call, |a| a.a_us[5] += cycle);
        assert!(o.arrivals.as_ref().unwrap().valid.iter().all(|&v| v));
        let fit = r.fit.as_ref().unwrap();
        assert!(dir_err(fit.az_deg, fit.el_deg, src, cen) < 1.0);
        for ch in &r.channels {
            let p = ch.pick_us.unwrap();
            if ch.channel == 5 {
                assert_eq!(ch.flag, Flag::Bad);
                assert!((p - cycle).abs() < 5.0, "pick {p}");
                assert!(ch.fit_weight < 0.01);
            } else {
                assert_eq!(ch.flag, Flag::Ok, "ch {} pick {p}", ch.channel);
            }
            // The envelope does not alias.
            assert!(ch.env_us.unwrap().abs() < 5.0, "ch {} env {:?}", ch.channel, ch.env_us);
        }
        // The pipeline's (least-squares) fit spreads the error over all channels.
        let spread = r.channels.iter().filter(|c| c.channel != 5).map(|c| c.pipeline_res_us.unwrap().abs()).fold(0.0, f64::max);
        assert!(spread > 8.0, "pipeline residuals {spread}");
        assert!(dir.residual_rms_us > 10.0);
        assert!(r.fit_vs_env_deg.unwrap() < 1.0);
    }

    /// The call through `session::process_call` (accepted), then turned into
    /// one whose arrivals the geometric validation rejected: no picks or
    /// direction of its own, its picks from before the validation (edited)
    /// given as raw arrivals; then `compute`.
    fn run_rejected(m: &ArrayModel, chans: &[Vec<f64>], call: &CallSpec, edit: impl Fn(&mut Arrivals)) -> Returns {
        let mut p = FftPlanner::new();
        let mut o = session::process_call(&mut p, chans, FIRST, FS, call, m, None, false).unwrap();
        assert!(o.ok, "{:?}", o.reject);
        let mut raw = o.arrivals.take().unwrap();
        edit(&mut raw);
        (o.ok, o.direction, o.reject) = (false, None, Some("arrivals inconsistent with a single source".into()));
        compute(&mut p, &ReturnsInput { chans, first_frame: FIRST, fs: FS, call, model: m, outcome: &o, raw: Some(&raw) }, &ReturnsConfig::default())
    }

    /// Three of eight picks slipped by different cycles (what the validation
    /// rejects or repairs, so the views get such picks as the raw picks of a
    /// rejected call): five consistent picks remain, but four picks (any
    /// four) fit some wrong source exactly. The envelope peaks keep the fit
    /// in the right basin, and the slipped picks are flagged.
    #[test]
    fn three_aliased_picks() {
        let m = model();
        let cen = m.centroid();
        let call = CallSpec::default();
        for (k, &(az, el)) in [(40.0, 15.0), (160.0, 50.0), (290.0, 30.0), (230.0, 75.0)].iter().enumerate() {
            let src = at(cen, az, el, 1100.0);
            let chans = render(&m, &call, src, &[], 2.0, 21 + k as u64);
            let slips = [(1usize, 166.7), (4, -166.7), (6, 333.3)];
            let r = run_rejected(&m, &chans, &call, |a| {
                for &(c, d) in &slips {
                    a.a_us[c] += d;
                }
            });
            assert_eq!(r.fit_source, "raw picks");
            let fit = r.fit.as_ref().unwrap();
            assert!(dir_err(fit.az_deg, fit.el_deg, src, cen) < 1.0, "az {az} el {el}: fit {:.1} {:.1}", fit.az_deg, fit.el_deg);
            assert!(r.fit_vs_srp_deg.unwrap() < 3.0, "srp {:?}", r.fit_vs_srp_deg);
            assert!(r.fit_vs_pipeline_deg.is_none());
            for ch in &r.channels {
                assert!(!ch.repicked && !ch.dropped && ch.raw_us.is_none() && ch.pipeline_res_us.is_none());
                match slips.iter().find(|s| s.0 == ch.channel) {
                    Some(&(_, d)) => assert!(ch.flag == Flag::Bad && (ch.pick_us.unwrap() - d).abs() < 5.0, "ch {} {:?}", ch.channel, ch.pick_us),
                    None => assert_eq!(ch.flag, Flag::Ok, "ch {} {:?}", ch.channel, ch.pick_us),
                }
            }
            let pl = payload(&r, &Geometry::nominal());
            assert_eq!(pl.fit_source, "raw picks");
        }
    }

    /// Validated picks that all sit on a reflection fit one (image) source:
    /// the views still show them (predictions from that fit, all picks ok),
    /// and the envelope peaks, which stay on the direct sound, disagree.
    #[test]
    fn consistent_picks_on_a_reflection_are_shown() {
        let m = model();
        let cen = m.centroid();
        let call = CallSpec::default();
        let src = at(cen, 70.0, 65.0, 1000.0);
        let chans = render(&m, &call, src, &[], 2.0, 13);
        let wall = Plane { n: [1.0, 0.0, 0.0], d: cen[0] - 600.0, coef: 0.5 };
        let img = image(src, &wall);
        let Run { r, .. } = run(&m, &chans, &call, |a| {
            for c in 0..CHANNELS {
                a.a_us[c] = dist(img, m.pos_mm[c]) / m.c_mm_per_us - 3000.0;
            }
        });
        assert_eq!(r.fit_source, "picks");
        let fit = r.fit.as_ref().unwrap();
        assert_eq!(fit.inliers, CHANNELS);
        assert!(dir_err(fit.az_deg, fit.el_deg, img, cen) < 1.0, "fit {:.1} {:.1}", fit.az_deg, fit.el_deg);
        assert!(r.fit_vs_pipeline_deg.unwrap() < 1.0);
        assert!(r.fit_vs_env_deg.unwrap() > 20.0, "envelope fit {:?} deg away", r.fit_vs_env_deg);
        assert!(r.channels.iter().all(|c| c.flag == Flag::Ok && c.pick_us.is_some()));
    }

    /// A hard surface just under the ports interferes with the direct sound
    /// inside every sub-band: the ridge bends (larger sub-band spread).
    #[test]
    fn near_reflection_bends_the_ridge() {
        let m = model();
        let cen = m.centroid();
        let call = CallSpec::default();
        let src = at(cen, 120.0, 30.0, 1000.0);
        let clean = run(&m, &render(&m, &call, src, &[], 2.0, 3), &call, |_| {}).r;
        let table = Plane { n: [0.0, 0.0, 1.0], d: -60.0, coef: 0.8 };
        let near = run(&m, &render(&m, &call, src, &[table], 2.0, 3), &call, |_| {}).r;
        let worst = |r: &Returns| r.channels.iter().filter_map(|c| c.band_spread_us).fold(0.0, f64::max);
        let (a, b) = (worst(&clean), worst(&near));
        assert!(a < 10.0 && b > 3.0 * a.max(5.0), "clean {a:.1} us, table {b:.1} us");
        // C: with the direct pulse nulled, the first slice after it shows the
        // table's image below the horizon (mirror of the source).
        let img = image(src, &table);
        let s = &near.srp.slices[1];
        assert!(s.direct_suppressed);
        let err = dir_err(s.peak_az_deg, s.peak_el_deg, img, cen);
        assert!(err < 8.0 && s.peak_el_deg < -15.0, "table: slice peak az {:.1} el {:.1} ({err:.1} deg off)", s.peak_az_deg, s.peak_el_deg);
        let c0 = &clean.srp.slices[1];
        assert!(c0.level_db < s.level_db - 6.0, "clean slice {:.1} dB vs table {:.1} dB", c0.level_db, s.level_db);
    }

    #[test]
    fn base64_and_payload() {
        assert_eq!(base64(b"foobar"), "Zm9vYmFy");
        assert_eq!(base64(b"fooba"), "Zm9vYmE=");
        assert_eq!(base64(b"f"), "Zg==");
        let m = model();
        let call = CallSpec::default();
        let src = at(m.centroid(), 300.0, 60.0, 700.0);
        let chans = render(&m, &call, src, &[], 2.0, 5);
        let mut p = FftPlanner::new();
        let out = analyze_probe(&mut p, &chans, FIRST, FS, &call, &m, false, &ReturnsConfig::default());
        assert!(out.accepted, "{:?}", out.reject);
        let r = out.returns.unwrap();
        let pl = payload(&r, &Geometry::nominal());
        assert_eq!(pl.ch.len(), CHANNELS);
        assert_eq!(pl.ch[0].port, "1A");
        assert_eq!(pl.echo.plain[0].len(), r.echogram.grid.n.div_ceil(3) * 4);
        assert_eq!(pl.cg.coarse.img[0].len(), (r.correlogram.coarse.n * 12).div_ceil(3) * 4);
        assert_eq!(pl.srp.slices.len(), 7);
        // The u8 quantisation keeps the direct peak at full scale.
        assert_eq!(q_db(0.0, ECHO_FLOOR_DB), 255);
        assert_eq!(q_db(-60.0, ECHO_FLOOR_DB), 0);
        assert_eq!(q_db(f32::NAN, ECHO_FLOOR_DB), 0);
    }
}
